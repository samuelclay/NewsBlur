"""An account single sign-on made is closed when its seat ends (apps/team/sso_accounts.py): inactive, its sites and
folders kept, its secret token put aside, and open again only with a seat on the team that closed it. Every request
goes through its real view and the real middleware; the provider is the one apps/team/test_team_sso_oidc.py stands in
for, and no test reaches the network, sends real mail or queues a real task (a task's body runs in place).

Ways this can fail, listed before the code (the brief's list, the worst first):
- an account that existed before joining is closed when its teammate is removed or leaves;
- an account single sign-on made stays open after a manager removes it or after it leaves;
- a closed account gets in: by its password (web, /api/login), Apple or Google, single sign-on in a browser or an app's
  handoff, an old autologin link, a cookie or an app's session from before, an OAuth token made before or refreshed
  since, the secret_token parameter, a feed address, the share extension's address or the newsletter address;
- a payment, a trial, activate_free or a team's grant makes a closed account active;
- Join by someone who left doesn't open it; opening leaves it inactive, its old addresses dead, or gives a seat
  without ending the lock; a seat on another team opens it; it holds a session before it holds the seat;
- its closing is seen without the seat's end or the other way round; it happens for a removal or leave refused or
  rolled back, on a Premium Team, on an Enterprise team with no provider, or when a whole team ends;
- the closed sentence is read by someone who didn't prove the account, or the forgot password page tells a closed
  account from any other;
- closing a second time errors, makes a second row, or loses the token it should keep;
- an active account's sign in or signed in request makes an added query; the payload of a team the rule doesn't name
  makes one;
- a closed account that is deleted leaves its lock row or errors."""

import datetime
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from bson import ObjectId
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.db import DatabaseError, transaction
from django.test import RequestFactory, TestCase
from django.utils.html import escape
from oauth2_provider.models import AccessToken, Grant, RefreshToken

from apps.api import social_auth
from apps.newsletters.models import EmailNewsletter
from apps.profile import test_session_index
from apps.profile.models import Profile
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.reader.models import UserSubscriptionFolders
from apps.social.models import MActivity, MCommentReply, MSharedStory, MSocialProfile
from apps.team import sso_accounts, sso_people
from apps.team.grants import grant_team_pro
from apps.team.models import (
    Team,
    TeamAccountLock,
    TeamActivity,
    TeamDomain,
    TeamIdentity,
    TeamInvite,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.test_team_sso_oidc import ISSUER
from apps.team.test_team_sso_require import PASSWORD, require_settings
from apps.team.test_team_sso_sessions import REDIRECT_URI, SessionsMixin
from utils.user_functions import get_user

# apps/team/test_team_sso_accounts.py: the block of ids these tests give accounts, teams, connections, domains,
# identities and locks, which nobody else's tests use.
ACCOUNTS_TEST_IDS = (
    ("auth_user", 972000),
    ("team_team", 972000),
    ("team_teamssoconnection", 972000),
    ("team_teamdomain", 972000),
    ("team_teamidentity", 972000),
    ("team_teamaccountlock", 972000),
)
FIRST_ID = 972000
LAST_ID = 972499
# apps/team/test_team_sso_accounts.py: SSOPeopleMixin stands in for Profile.activate_free; the real one, kept here
# before any test starts, is what a closed account must survive.
REAL_ACTIVATE_FREE = Profile.activate_free
APP_VERIFIER = "app-verifier"


class AccountsMixin(SessionsMixin):
    """apps/team/test_team_sso_accounts.py: S8's Harbor Dispatch (Premium Team Enterprise, provider saved), Bayport
    Courier (Enterprise, no provider) and Tidewater (Premium Team), with accounts Harbor's single sign-on makes.
    """

    test_ids = ACCOUNTS_TEST_IDS

    def setUp(self):
        super().setUp()
        # apps/team/test_team_sso_accounts.py: the sign in steps' limit by client address, which every test client
        # shares, is stood in for; apps/team/test_team_sso_oidc.py tests it.
        self.patch(social_auth, "rate_limited", return_value=False)

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def made(self, name, password=None):
        """An account Harbor's single sign-on made at its person's first sign in, which took its seat, and the browser
        that sign in signed in. With password, the person set one since."""
        browser = self.client_for(None)
        self.sign_in_through(browser, sub="subject-%s" % name, email="%s@harbor.example" % name)
        user = User.objects.get(pk=self.signed_in_as(browser))
        self.assertEqual(self.identities()[-1], (self.team.pk, "subject-%s" % name, user.pk, True))
        if password:
            user.set_password(password)
            user.save()
        return user, browser

    def existed(self, name):
        """A teammate whose account existed before they joined, linked to Harbor's provider."""
        user = self.teammate(name, email="%s@harbor.example" % name)
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-%s" % name, user=user, email=user.email
        )
        return user

    def again(self, user, browser=None, **more):
        """A sign in through Harbor's provider as user's identity."""
        name = TeamIdentity.objects.get(team=self.team, user=user).subject
        return self.sign_in_through(browser or self.client_for(None), sub=name, email=user.email, **more)

    def app_again(self, user):
        name = TeamIdentity.objects.get(team=self.team, user=user).subject
        return self.app_sso_sign_in(sub=name, email=user.email)

    def removed(self, name):
        """An account Harbor's single sign-on made, closed by a manager's removal, and the address its sign ins vouch
        for."""
        user, _ = self.made(name)
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        return user, "%s@harbor.example" % name

    def left(self, name):
        """An account Harbor's single sign-on made, closed by its person leaving, and the address its sign ins vouch
        for."""
        user, _ = self.made(name)
        self.assertEqual(self.leave(user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        return user, "%s@harbor.example" % name

    def refused_joins(self, user):
        return TeamActivity.objects.filter(
            team=self.team, actor=user, action=sso_people.SSO_JOIN_REFUSED
        ).count()

    def invite_for(self, address, team=None, kind=TeamInvite.KIND_EMAIL, **fields):
        """An invite on team (Harbor's), sent now unless created_date says otherwise, as the team's views make one."""
        now = datetime.datetime.now()
        team = team or self.team
        values = dict(
            team=team,
            kind=kind,
            email=address if kind == TeamInvite.KIND_EMAIL else "",
            token=TeamInvite.new_token(),
            created_by=team.owner,
            created_date=now,
            expire_date=(
                now + datetime.timedelta(days=TeamInvite.EMAIL_INVITE_DAYS)
                if kind == TeamInvite.KIND_EMAIL
                else None
            ),
        )
        values.update(fields)
        return TeamInvite.objects.create(**values)

    def sign_in_as(self, user, address, browser=None, **more):
        """A sign in through Harbor's provider as user's identity, its provider saying address."""
        subject = TeamIdentity.objects.get(team=self.team, user=user).subject
        return self.sign_in_through(browser or self.client_for(None), sub=subject, email=address, **more)

    def app_sign_in_as(self, user, address, **claims):
        subject = TeamIdentity.objects.get(team=self.team, user=user).subject
        return self.app_sso_sign_in(sub=subject, email=address, **claims)

    def unused(self, invite):
        return TeamInvite.objects.get(pk=invite.pk).accepted_date is None

    def leave(self, user, team=None):
        return self.post(user, "leave", team_id=(team or self.team).pk)

    def token_of(self, user):
        return Profile.objects.get(user=user).secret_token

    def lock_of(self, user):
        return TeamAccountLock.objects.filter(user=user).first()

    def is_closed(self, user):
        user = User.objects.get(pk=user.pk)
        lock = self.lock_of(user)
        return not user.is_active and lock is not None and lock.unlocked_date is None

    def is_open(self, user):
        user = User.objects.get(pk=user.pk)
        lock = self.lock_of(user)
        return user.is_active and (lock is None or lock.unlocked_date is not None)

    def anonymous(self, client):
        """Whether a request of client's reaches no account (apps/team/views.py load_team is for one signed in)."""
        return client.get("/team/").status_code == 403

    def closed_sentence(self, team_name="Harbor Dispatch"):
        return (
            "This account was made by %s's single sign-on and closed when you left the team. Your sites and folders "
            "are kept." % team_name
        )

    def landing_handoff(self, location):
        parts = urlsplit(location)
        self.assertEqual((parts.scheme, parts.netloc), ("newsblur-auth", "sso"), location)
        return parse_qs(parts.query)["handoff"][0]

    def not_now(self, browser, page):
        found = re.search(r'class="NB-static-card-altlink" href="([^"]*)"', page.content.decode("utf-8"))
        self.assertIsNotNone(found)
        href = found.group(1).replace("&amp;", "&")
        response = browser.get(href)
        return response.get("Location", href)

    def complete(self, handoff):
        app = self.client_for(None, app=True)
        response = self.committed(
            lambda: app.post("/api/sso/complete", {"handoff": handoff, "verifier": APP_VERIFIER})
        )
        return app, response.status_code, response.json()

    def app_of_made(self, user):
        """An app signed in by single sign-on as user."""
        _, page = self.app_again(user)
        app, status, answer = self.complete(self.landing_handoff(page["Location"]))
        self.assertEqual(status, 200, answer)
        self.assertEqual(self.signed_in_as(app), user.pk)
        return app


@require_settings()
class Test_ClosingWithTheSeat(AccountsMixin, TestCase):
    def test_a_removal_closes_an_account_single_sign_on_made_keeping_its_sites_and_signing_it_out(self):
        user, browser = self.made("harbormade")
        app = self.app_of_made(user)
        old_token = self.token_of(user)
        folders = UserSubscriptionFolders.objects.filter(user=user).count()

        answer = self.remove_teammate(self.manager, user)
        self.assertEqual(answer["code"], 1, answer)
        self.assertTrue(self.is_closed(user))
        lock = self.lock_of(user)
        self.assertEqual((lock.team_id, lock.kept_secret_token), (self.team.pk, old_token))
        fresh = self.token_of(user)
        self.assertNotEqual(fresh, old_token)
        self.assertRegex(fresh, r"^\w{12}$")
        self.assertEqual(UserSubscriptionFolders.objects.filter(user=user).count(), folders)
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_REMOVED)
        removed = TeamActivity.objects.filter(team=self.team, action="member_removed").latest("pk")
        self.assertTrue(removed.details["account_closed"])
        self.assertEqual((self.signed_in_as(browser), self.signed_in_as(app)), (None, None))
        self.assertEqual(listed_sessions(user.pk), {})

    def test_leaving_closes_it_and_signs_it_out_everywhere(self):
        user, browser = self.made("harborleaver")
        tokens = self.grants_by_session(user)
        self.assertEqual(self.leave(user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        left = TeamActivity.objects.filter(team=self.team, action="member_left").latest("pk")
        self.assertEqual(left.details, {"account_closed": True})
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(listed_sessions(user.pk), {})
        self.assertFalse(self.app_reaches(tokens))

    def grants_by_session(self, user):
        """A connected app's tokens for user, given through /oauth/authorize/ in a browser signed in by single
        sign-on, as an account with no password gets them."""
        browser = self.client_for(None)
        self.again(user, browser)
        return self.exchange(self.code_from(browser)).json()

    def test_an_account_that_existed_before_is_never_closed(self):
        removed, left = self.existed("harborremoved"), self.existed("harborleft")
        tokens = {user.pk: self.token_of(user) for user in (removed, left)}
        self.assertEqual(self.remove_teammate(self.manager, removed)["code"], 1)
        self.assertEqual(self.leave(left)["code"], 1)
        for user in (removed, left):
            self.assertTrue(self.is_open(user), user.username)
            self.assertIsNone(self.lock_of(user), user.username)
            self.assertEqual(self.token_of(user), tokens[user.pk], user.username)
        for action in ("member_removed", "member_left"):
            entry = TeamActivity.objects.filter(team=self.team, action=action).latest("pk")
            self.assertNotIn("account_closed", entry.details)
        browser = self.browser_of(left)
        self.assertEqual(self.signed_in_as(browser), left.pk)

    def test_nothing_is_closed_where_the_rule_does_not_name_it(self):
        refused, _ = self.made("harborrefused")
        kept, _ = self.made("harborkept")
        switched, _ = self.made("harborswitched")
        unsaved, _ = self.made("harborunsaved")
        ended, _ = self.made("harborended")

        def rolled_back():
            manager_seat = TeamMember.objects.get(team=self.team, user=self.manager)
            seat = TeamMember.objects.get(team=self.team, user=kept)
            with self.assertRaises(DatabaseError):
                with transaction.atomic():
                    self.assertIsNone(self.team.remove_member(manager_seat, seat))
                    raise DatabaseError("a later write in the same transaction failed")
            return {"code": 1}

        def on_premium_team():
            Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM)
            try:
                return self.remove_teammate(self.manager, switched)
            finally:
                Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM_ENTERPRISE)

        def no_provider():
            TeamSSOConnection.objects.filter(pk=self.connection.pk).update(oidc_issuer="")
            try:
                return self.leave(unsaved)
            finally:
                TeamSSOConnection.objects.filter(pk=self.connection.pk).update(oidc_issuer=ISSUER)

        def team_ended():
            Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
            try:
                return self.remove_teammate(self.manager, ended)
            finally:
                Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE)

        for case, user, act, reason in (
            (
                "refused",
                refused,
                lambda: self.post(self.member, "remove_member", team_id=self.team.pk, user_id=refused.pk),
                "not_allowed",
            ),
            ("rolled back", kept, lambda: self.committed(rolled_back), None),
            ("Premium Team", switched, on_premium_team, None),
            ("Enterprise with no provider", unsaved, no_provider, None),
            ("a team no longer active", ended, team_ended, None),
        ):
            with self.subTest(case):
                token = self.token_of(user)
                self.assertEqual(act().get("reason"), reason)
                self.assertTrue(self.is_open(user))
                self.assertIsNone(self.lock_of(user))
                self.assertEqual(self.token_of(user), token)
        self.assertEqual(self.seat(kept).status, TeamMember.STATUS_ACTIVE)
        self.assertEqual(self.seat(refused).status, TeamMember.STATUS_ACTIVE)

    def test_a_failure_while_closing_ends_neither_the_seat_nor_the_account(self):
        user, _ = self.made("harborfailing")
        token = self.token_of(user)
        manager_seat = TeamMember.objects.get(team=self.team, user=self.manager)
        with patch.object(
            TeamAccountLock, "save", side_effect=DatabaseError("the lock row couldn't be written")
        ):
            with self.assertRaises(DatabaseError):
                self.team.remove_member(manager_seat, self.seat(user))
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
        self.assertTrue(self.is_open(user))
        self.assertEqual(self.token_of(user), token)

    def test_closing_again_after_opening_reuses_its_row_and_keeps_the_accounts_own_token(self):
        user, _ = self.made("harboragain")
        own_token = self.token_of(user)
        for round_trip in range(2):
            with self.subTest(round_trip=round_trip):
                self.assertEqual(self.leave(user)["code"], 1)
                self.assertTrue(self.is_closed(user))
                self.assertEqual(TeamAccountLock.objects.filter(user=user).count(), 1)
                self.assertEqual(self.lock_of(user).kept_secret_token, own_token)
                browser = self.client_for(None)
                self.press_join(browser, self.again(user, browser))
                self.assertTrue(self.is_open(user))
                self.assertEqual(self.token_of(user), own_token)

    def test_a_closed_account_that_is_deleted_takes_its_lock_row_with_it(self):
        user, _ = self.made("harbordeleted")
        self.assertEqual(self.leave(user)["code"], 1)
        lock = self.lock_of(user)
        User.objects.get(pk=user.pk).delete()
        self.assertFalse(TeamAccountLock.objects.filter(pk=lock.pk).exists())


@require_settings()
class Test_ClosedAccountHasNoWayIn(AccountsMixin, TestCase):
    def closed(self, name, password=PASSWORD, by="removal"):
        user, _ = self.made(name, password=password)
        old_token = self.token_of(user)
        answer = self.remove_teammate(self.manager, user) if by == "removal" else self.leave(user)
        self.assertEqual(answer["code"], 1, answer)
        self.assertTrue(self.is_closed(user))
        return user, old_token

    def test_its_right_password_reads_the_closed_sentence_and_signs_nothing_in(self):
        user, _ = self.closed("harborpassword")
        web = self.client_for(None)
        page = self.web_login(web, user)
        self.assertIn(escape(self.closed_sentence()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(web))

        old_app = self.client_for(None, app=True)
        answer = self.old_app_login(old_app, user)
        # apps/team/test_team_sso_accounts.py: the way to ask for its sites rides along (apps/team/sso_recovery.py).
        self.assertTrue(answer.pop("closed_sites_key"))
        self.assertEqual(answer, {"code": -1, "message": self.closed_sentence()})
        app = self.client_for(None, app=True)
        answer = self.app_login(app, user)
        self.assertEqual((answer["code"], answer["errors"]), (-1, {"__all__": [self.closed_sentence()]}))
        by_email = self.client_for(None, app=True)
        answer = by_email.post("/api/login", {"username": user.email, "password": PASSWORD}).json()
        self.assertEqual(answer["errors"], {"__all__": [self.closed_sentence()]})
        connected_apps = self.client_for(None)
        page = self.account_login(connected_apps, user)
        self.assertIn(escape(self.closed_sentence()), page.content.decode("utf-8"))
        for client in (old_app, app, by_email, connected_apps):
            self.assertIsNone(self.signed_in_as(client))
        self.assertEqual(listed_sessions(user.pk), {})

    def test_a_wrong_password_or_another_inactive_account_reads_as_any_account_does(self):
        user, _ = self.closed("harborwrong")
        turned_off = self.person("harborturnedoff")
        User.objects.filter(pk=turned_off.pk).update(is_active=False)
        anyone = self.person("harboranyone")
        for account, password in (
            (user, "not-the-password"),
            (turned_off, PASSWORD),
            (anyone, "not-the-password"),
        ):
            with self.subTest(account.username):
                answer = self.app_login(self.client_for(None, app=True), account, password=password)
                self.assertEqual(answer["errors"], {"__all__": ["Whoopsy-daisy, wrong password. Try again."]})

    def test_apple_and_google_sign_in_nothing(self):
        user, _ = self.made("harborsocial", password=PASSWORD)
        identity = self.social_identity(user, "apple")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        app = self.client_for(None, app=True)
        answer = self.app_provider(app, identity)
        self.assertEqual(answer.status_code, 403)
        self.assertIsNone(self.signed_in_as(app))
        web = self.client_for(None)
        self.web_provider(web, identity)
        self.assertIsNone(self.signed_in_as(web))
        self.assertEqual(listed_sessions(user.pk), {})

    def test_single_sign_on_tells_the_person_who_proved_it_and_signs_nothing_in(self):
        user, _ = self.closed("harborsso")
        browser = self.client_for(None)
        page = self.again(user, browser)
        self.assertEqual((page.status_code, self.page_reason(page)), (403, "account_closed"))
        self.assertIn(escape(self.closed_sentence()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))

        browser, page = self.app_again(user)
        self.assertEqual((page.status_code, self.page_reason(page)), (403, "account_closed"))
        self.assertNotIn("handoff", page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(listed_sessions(user.pk), {})

    def test_an_apps_handoff_from_before_the_closing_finishes_into_the_closed_sentence(self):
        user, _ = self.made("harborhandoff")
        browser, page = self.app_again(user)
        handoff = self.landing_handoff(page["Location"])
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        app, status, answer = self.complete(handoff)
        # apps/team/test_team_sso_accounts.py: the way to ask for its sites rides along (apps/team/sso_recovery.py).
        self.assertTrue(answer.pop("closed_sites_key"))
        self.assertEqual(
            (status, answer),
            (403, {"code": -1, "reason": "account_closed", "message": self.closed_sentence()}),
        )
        self.assertIsNone(self.signed_in_as(app))
        self.assertEqual(listed_sessions(user.pk), {})

    def test_sessions_and_links_from_before_reach_nothing(self):
        user, browser = self.made("harborbefore")
        old_token = self.token_of(user)
        app = self.app_of_made(user)
        self.assertFalse(self.anonymous(browser) or self.anonymous(app))
        # apps/team/test_team_sso_accounts.py: the session server fails at the closing, so S8's sign out leaves the
        # sessions to its retry; the account being inactive keeps them from reaching it meanwhile.
        with self.session_server_down():
            self.assertEqual(self.leave(user)["code"], 1)
        self.assertTrue(self.is_closed(user))
        self.assertNotEqual(listed_sessions(user.pk), {})
        self.assertTrue(self.anonymous(browser))
        self.assertTrue(self.anonymous(app))
        old_link = self.client_for(None)
        self.assertEqual(
            old_link.get("/reader/autologin/%s/%s/" % (user.username, old_token)).status_code, 403
        )
        self.assertIsNone(self.signed_in_as(old_link))

    def test_its_connected_apps_tokens_codes_and_refreshes_act_as_nobody(self):
        user, _ = self.made("harborapps")
        browser = self.client_for(None)
        self.again(user, browser)
        code = self.code_from(browser)
        self.assertEqual(self.leave(user)["code"], 1)
        # apps/team/test_team_sso_accounts.py: what S8's disconnect would delete, made again as if it hadn't yet.
        access = AccessToken.objects.create(
            user=user,
            application=self.application,
            token="closed-access",
            expires=datetime.datetime.now() + datetime.timedelta(days=1),
            scope="read",
        )
        RefreshToken.objects.create(
            user=user, application=self.application, token="closed-refresh", access_token=access
        )
        Grant.objects.create(
            user=user,
            application=self.web_application,
            code="closed-code",
            expires=datetime.datetime.now() + datetime.timedelta(minutes=5),
            redirect_uri=REDIRECT_URI,
            scope="read",
        )
        tokens = {"access_token": "closed-access", "refresh_token": "closed-refresh"}
        self.assertFalse(self.app_reaches(tokens))
        self.assertEqual(self.refresh(tokens).status_code, 400)
        self.assertEqual(self.exchange("closed-code").status_code, 400)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.assertEqual(self.password_grant(self.application, user).status_code, 400)

    def test_every_address_made_with_its_token_finds_nobody(self):
        user, old_token = self.closed("harboraddresses")
        reader = self.client_for(None)
        self.assertEqual(reader.get("/reader/starred_rss/%s/%s/" % (user.pk, old_token)).status_code, 404)
        # The share extension's addresses (apps/api/views.py add_site, share_story, save_story) look a profile up by
        # the token alone, as every address does, and would fetch the page they're given, so no profile answering
        # the old token stands for them here.
        self.assertFalse(Profile.objects.filter(secret_token=old_token).exists())
        request = RequestFactory().get("/reader/feeds", {"secret_token": old_token})
        request.user = type("Anonymous", (), {"is_anonymous": True})()
        self.assertNotEqual(get_user(request).pk, user.pk)
        address = "%s+%s@newsletters.newsblur.com" % (user.username, old_token)
        self.assertIsNone(EmailNewsletter()._user_from_email(address))

    def test_a_reply_or_a_reshare_mails_the_rest_of_the_thread_and_not_it(self):
        user, _ = self.closed("harborsharer")
        thread, replier = self.person("harborthread"), self.person("harborreplier")
        user_ids = [user.pk, thread.pk, replier.pk]
        # apps/team/test_team_sso_accounts.py: a share's save also writes the blurblog's Redis sets and its Activity,
        # none of which these emails read, so they're stood in for; each social profile is made already following
        # itself, so its save writes no follow either. No shared Redis key is written.
        for owner, name in ((MSharedStory, "sync_redis"), (MActivity, "new_shared_story")):
            patcher = patch.object(owner, name)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(lambda: MSharedStory.objects(user_id__in=user_ids).delete())
        self.addCleanup(lambda: MSocialProfile.objects(user_id__in=user_ids).delete())
        for account in (user, thread, replier):
            MSocialProfile.objects.create(
                user_id=account.pk, username=account.username, following_user_ids=[account.pk]
            )
        now = datetime.datetime.now()
        story = dict(
            shared_date=now,
            story_date=now,
            story_feed_id=FIRST_ID,
            story_guid="harbor-closing-thread",
            story_title="Harbor closing",
            story_content="A story the closed account shared before its seat ended.",
        )
        shared = MSharedStory.objects.create(user_id=user.pk, comments="kept", has_comments=True, **story)
        earlier = MCommentReply(reply_id=ObjectId(), user_id=thread.pk, publish_date=now, comments="first")
        newest = MCommentReply(reply_id=ObjectId(), user_id=replier.pk, publish_date=now, comments="second")
        shared.replies = [earlier, newest]
        shared.save()

        mail.outbox = []
        shared.send_emails_for_new_reply(newest.reply_id)
        self.assertEqual([message.to for message in mail.outbox], [["%s <%s>" % (thread, thread.email)]])
        reshare = MSharedStory.objects.create(user_id=replier.pk, source_user_id=user.pk, **story)
        mail.outbox = []
        reshare.send_email_for_reshare()
        self.assertEqual(mail.outbox, [])

    def test_forgot_password_sends_nothing_and_answers_as_for_any_account(self):
        user, _ = self.closed("harborforgot")
        anyone = self.person("harborforgetful", email="forgetful@harbor.example")
        mail.outbox = []
        answers = [
            self.client_for(None).post("/profile/forgot_password", {"email": account.email})
            for account in (user, anyone)
        ]
        self.assertEqual([answer.status_code for answer in answers], [302, 302])
        self.assertEqual(answers[0]["Location"], answers[1]["Location"])
        self.assertEqual([message.to for message in mail.outbox], [["%s <%s>" % (anyone, anyone.email)]])

    def test_no_email_tells_the_fresh_token(self):
        mail.outbox = []
        user, old_token = self.closed("harboremail")
        fresh = self.token_of(user)
        ended = [message for message in mail.outbox if user.email in message.to[0]]
        self.assertEqual(len(ended), 1)
        body = ended[0].body + ended[0].alternatives[0][0]
        self.assertIn("so it is closed now. Your sites and folders are kept.", body)
        for token in (fresh, old_token):
            self.assertNotIn(token, body)
            self.assertNotIn(token, str(ended[0].extra_headers))
        self.assertNotIn("List-Unsubscribe", ended[0].extra_headers)
        profile = Profile.objects.get(user=user)
        self.assertNotIn(fresh, profile.autologin_url(next="premium"))
        self.assertIsNone(profile.email_optout_url())


@require_settings()
class Test_NeverOpenedByAccident(AccountsMixin, TestCase):
    def test_a_payment_a_trial_activate_free_or_a_grant_leaves_it_closed(self):
        user, _ = self.made("harborpaying")
        self.assertEqual(self.leave(user)["code"], 1)
        # apps/team/test_team_sso_accounts.py: every task and email a plan's start queues, stood in for.
        for target in (
            "apps.profile.models.SchedulePremiumSetup.apply_async",
            "apps.profile.tasks.EmailNewPremiumTrial.delay",
            "apps.profile.tasks.EmailNewPremium.delay",
            "apps.profile.tasks.EmailNewPremiumPro.delay",
            "apps.profile.tasks.EmailStaffPremiumUpgrade.delay",
            "apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user",
            "apps.reader.models.UserSubscription.queue_new_feeds",
            "apps.profile.models.Profile.send_new_user_queue_email",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        # A free account that never had a trial, which is the one a trial starts for.
        Profile.objects.filter(user=user).update(is_premium=False, is_premium_trial=None)
        profile = Profile.objects.get(user=user)
        for case, act in (
            ("trial", lambda: self.assertIsNot(profile.start_premium_trial(), False)),
            ("premium", lambda: profile.activate_premium(never_expire=True)),
            ("archive", lambda: profile.activate_archive(never_expire=True)),
            ("pro", lambda: profile.activate_pro(never_expire=True)),
            ("free", lambda: REAL_ACTIVATE_FREE(profile)),
        ):
            with self.subTest(case):
                act()
                self.assertTrue(self.is_closed(user))
        seat = self.add_member(self.other_team, user)
        grant_team_pro(seat)
        self.assertTrue(self.is_closed(user))

    def test_a_seat_on_another_team_is_refused_and_leaves_it_closed(self):
        user, _ = self.made("harborelsewhere")
        token = self.token_of(user)
        self.assertEqual(self.leave(user)["code"], 1)
        fresh = self.token_of(user)
        # apps/team/test_team_sso_accounts.py: client_for's force_login stands for a signed in request, which no door
        # gives a closed account, so the other team's join link reaches Team.add_seat.
        elsewhere = self.client_for(User.objects.get(pk=user.pk))
        link = self.join_link_token(self.other_team, self.other_owner)
        answer = self.committed(lambda: elsewhere.post("/team/accept_invite", {"token": link})).json()
        self.assertEqual(
            {key: answer[key] for key in ("code", "reason", "message")},
            {
                "code": -1,
                "reason": "account_closed",
                "message": "This account was made by a team's single sign-on and closed when you left the team. "
                "Your sites and folders are kept.",
            },
        )
        self.assertIsNone(self.seat(user, team=self.other_team))
        self.assertTrue(self.is_closed(user))
        self.assertEqual((self.token_of(user), self.lock_of(user).kept_secret_token), (fresh, token))


@require_settings()
class Test_OpeningWithTheSeat(AccountsMixin, TestCase):
    def test_someone_who_left_joins_again_before_anything_signs_them_in(self):
        user, _ = self.made("harborreturns")
        old_token = self.token_of(user)
        self.assertEqual(self.leave(user)["code"], 1)
        browser = self.client_for(None)
        page = self.again(user, browser, next_path="/?next=team")
        self.assert_template(page, "team/sso_join.html")
        content = page.content.decode("utf-8")
        self.assertIn(escape(self.closed_sentence()), content)
        self.assertIn(escape("so leaving closes it."), content)
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(listed_sessions(user.pk), {})
        self.assertTrue(self.is_closed(user))

        joined = self.press_join(browser, page)
        self.assertEqual(joined["Location"], "/?next=team")
        self.assertEqual(self.signed_in_as(browser), user.pk)
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
        self.assertTrue(self.is_open(user))
        self.assertEqual(self.token_of(user), old_token)
        self.assertIsNone(self.lock_of(user).kept_secret_token)
        feed = self.client_for(None).get("/reader/starred_rss/%s/%s/" % (user.pk, old_token))
        self.assertEqual(feed.status_code, 200)

    def test_not_now_leaves_it_closed_and_signed_in_to_nothing(self):
        user, _ = self.made("harbornotnow")
        self.assertEqual(self.leave(user)["code"], 1)
        browser = self.client_for(None)
        page = self.again(user, browser, next_path="/?next=team")
        self.assertEqual(self.not_now(browser, page), "/?next=team")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.is_closed(user))
        # Its join step is taken only in the browser that showed it.
        elsewhere = self.client_for(None)
        elsewhere.get("/")
        refused = self.press_join(elsewhere, page)
        self.assertEqual(self.page_reason(refused), "other_browser")
        self.assertTrue(self.is_closed(user))

    def test_someone_who_left_joins_again_from_an_app_whose_handoff_signs_it_in_only_after(self):
        user, _ = self.made("harborappreturns")
        self.assertEqual(self.leave(user)["code"], 1)
        browser, page = self.app_again(user)
        self.assert_template(page, "team/sso_join.html")
        declined = self.landing_handoff(self.not_now(browser, page))
        app, status, answer = self.complete(declined)
        self.assertEqual((status, answer["reason"]), (403, "account_closed"))
        self.assertIsNone(self.signed_in_as(app))
        self.assertTrue(self.is_closed(user))

        browser, page = self.app_again(user)
        joined = self.landing_handoff(self.press_join(browser, page)["Location"])
        self.assertTrue(self.is_open(user))
        app, status, answer = self.complete(joined)
        self.assertEqual(status, 200, answer)
        self.assertEqual(self.signed_in_as(app), user.pk)
        self.assertIsNone(self.signed_in_as(browser))

    def test_a_failure_while_joining_leaves_it_closed(self):
        user, _ = self.made("harborjoinfails")
        token = self.token_of(user)
        self.assertEqual(self.leave(user)["code"], 1)
        browser = self.client_for(None)
        page = self.again(user, browser)
        with patch(
            "apps.team.grants.grant_team_pro", side_effect=DatabaseError("the grant couldn't be written")
        ):
            with self.assertRaises(DatabaseError):
                self.press_join(browser, page)
        self.assertTrue(self.is_closed(user))
        self.assertNotEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
        self.assertEqual(self.lock_of(user).kept_secret_token, token)
        self.assertIsNone(self.signed_in_as(browser))

    def test_someone_a_manager_removed_reads_the_closed_sentence_at_a_sign_in(self):
        user, _ = self.made("harborremovedmade")
        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        browser = self.client_for(None)
        page = self.again(user, browser)
        self.assertEqual(self.page_reason(page), "account_closed")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.is_closed(user))


@require_settings()
class Test_ComingBackByInvite(AccountsMixin, TestCase):
    def test_a_newer_invite_to_the_address_this_sign_in_vouches_for_opens_it_at_join_and_only_then(self):
        user, address = self.removed("harborinvited")
        own_token = self.lock_of(user).kept_secret_token
        # The invite is the manager's own act, so neither the team's joining nor its domains gate it.
        TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=False)
        TeamDomain.objects.filter(team=self.team).update(verified_date=None)
        removed_date = self.seat(user).removed_date
        earlier = self.invite_for(address, created_date=removed_date + datetime.timedelta(minutes=1))
        # Addressed in other letters: the case is ignored.
        newest = self.invite_for(
            address.upper(),
            role=TeamMember.ROLE_MANAGER,
            created_date=removed_date + datetime.timedelta(minutes=2),
        )

        browser = self.client_for(None)
        page = self.sign_in_as(user, address, browser, next_path="/?next=team")
        self.assert_template(page, "team/sso_join.html")
        self.assertIn(escape(self.closed_sentence()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.not_now(browser, page), "/?next=team")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.is_closed(user))
        self.assertTrue(self.unused(earlier) and self.unused(newest))
        self.assertEqual(listed_sessions(user.pk), {})

        page = self.sign_in_as(user, address, browser, next_path="/?next=team")
        self.assertIsNone(self.signed_in_as(browser))
        joined = self.press_join(browser, page)
        self.assertEqual(joined["Location"], "/?next=team")
        self.assertEqual(self.signed_in_as(browser), user.pk)
        self.assertTrue(self.is_open(user))
        self.assertEqual(self.token_of(user), own_token)
        seat = self.seat(user)
        self.assertEqual((seat.status, seat.role), (TeamMember.STATUS_ACTIVE, TeamMember.ROLE_MANAGER))
        self.assertEqual(TeamInvite.objects.get(pk=newest.pk).accepted_by_id, user.pk)
        self.assertTrue(self.unused(earlier))
        joined_entry = TeamActivity.objects.filter(team=self.team, action="member_joined").latest("pk")
        self.assertEqual((joined_entry.actor_id, joined_entry.details["via"]), (user.pk, "email"))

    def test_from_an_app_not_now_leaves_the_invite_and_join_ends_at_the_handoff(self):
        user, address = self.removed("harborappinvited")
        invite = self.invite_for(address)
        browser, page = self.app_sign_in_as(user, address)
        self.assert_template(page, "team/sso_join.html")
        app, status, answer = self.complete(self.landing_handoff(self.not_now(browser, page)))
        self.assertEqual((status, answer["reason"]), (403, "account_closed"))
        self.assertIsNone(self.signed_in_as(app))
        self.assertTrue(self.is_closed(user) and self.unused(invite))

        browser, page = self.app_sign_in_as(user, address)
        joined = self.landing_handoff(self.press_join(browser, page)["Location"])
        self.assertTrue(self.is_open(user))
        self.assertFalse(self.unused(invite))
        self.assertIsNone(self.signed_in_as(browser))
        app, status, answer = self.complete(joined)
        self.assertEqual(status, 200, answer)
        self.assertEqual(self.signed_in_as(app), user.pk)

    def test_no_other_invite_takes_it_back(self):
        user, address = self.removed("harboruninvited")
        removed_date = self.seat(user).removed_date
        stranger = self.person("harborstranger")
        stored = "stored@harbor.example"
        cases = (
            ("a join link", address, {}, lambda: self.invite_for("", kind=TeamInvite.KIND_LINK)),
            (
                "an invite older than the removal",
                address,
                {},
                lambda: self.invite_for(address, created_date=removed_date - datetime.timedelta(days=1)),
            ),
            ("an invite to another address", address, {}, lambda: self.invite_for("other@harbor.example")),
            ("another team's invite", address, {}, lambda: self.invite_for(address, team=self.other_team)),
            (
                "an expired invite",
                address,
                {},
                lambda: self.invite_for(
                    address, expire_date=datetime.datetime.now() - datetime.timedelta(minutes=1)
                ),
            ),
            (
                "a revoked invite",
                address,
                {},
                lambda: self.invite_for(address, revoked_date=datetime.datetime.now()),
            ),
            (
                "a used invite",
                address,
                {},
                lambda: self.invite_for(address, accepted_by=stranger, accepted_date=datetime.datetime.now()),
            ),
            # The account's own email was never proven to be the person's, so it claims nothing.
            ("the account's email, another vouched", address, {}, lambda: self.invite_for(stored)),
            (
                "the account's email, none vouched",
                stored,
                {"email_verified": False},
                lambda: self.invite_for(stored),
            ),
        )
        User.objects.filter(pk=user.pk).update(email=stored)
        for case, said, claims, make in cases:
            with self.subTest(case):
                invite = make()
                browser = self.client_for(None)
                page = self.sign_in_as(user, said, browser, **claims)
                self.assertEqual(self.page_reason(page), "account_closed")
                self.assertIsNone(self.signed_in_as(browser))
                _, sheet = self.app_sign_in_as(user, said, **claims)
                self.assertEqual(self.page_reason(sheet), "account_closed")
                self.assertTrue(self.is_closed(user))
                self.assertEqual(self.seat(user).status, TeamMember.STATUS_REMOVED)
                self.assertEqual(TeamInvite.objects.get(pk=invite.pk).accepted_by_id, invite.accepted_by_id)
        self.assertEqual(listed_sessions(user.pk), {})

    def test_join_checks_the_invite_again_and_refuses_as_any_join_is_refused(self):
        user, address = self.removed("harborrecheck")
        invite = self.invite_for(address)
        browser = self.client_for(None)
        page = self.sign_in_as(user, address, browser)
        invite.revoke(self.manager)
        refused = self.press_join(browser, page)
        self.assertEqual(self.page_reason(refused), "account_closed")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.is_closed(user))

        again = self.invite_for(address)
        page = self.sign_in_as(user, address, browser)
        held = TeamMember.objects.filter(team=self.team, status=TeamMember.STATUS_ACTIVE).count()
        Team.objects.filter(pk=self.team.pk).update(seat_limit=held)
        refused = self.press_join(browser, page)
        self.assertEqual(self.page_reason(refused), "seat_limit")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.is_closed(user) and self.unused(again))

    def test_someone_who_left_comes_back_by_an_invite_where_the_sign_in_rule_would_refuse_them(self):
        def joining_off(name):
            TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=False)
            return "%s@harbor.example" % name

        def on_no_verified_domain(name):
            return "%s@elsewhere.example" % name

        for name, refusing in (("harborleftoff", joining_off), ("harborleftdomain", on_no_verified_domain)):
            with self.subTest(refusing.__name__):
                TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=True)
                user, _ = self.left(name)
                said = refusing(name)
                invite = self.invite_for(said, role=TeamMember.ROLE_MANAGER)
                browser = self.client_for(None)
                page = self.sign_in_as(user, said, browser)
                self.assert_template(page, "team/sso_join.html")
                self.assertIsNone(self.signed_in_as(browser))
                self.assertTrue(self.is_closed(user))
                self.press_join(browser, page)
                self.assertEqual(self.signed_in_as(browser), user.pk)
                self.assertTrue(self.is_open(user))
                seat = self.seat(user)
                self.assertEqual(
                    (seat.status, seat.role), (TeamMember.STATUS_ACTIVE, TeamMember.ROLE_MANAGER)
                )
                self.assertEqual(TeamInvite.objects.get(pk=invite.pk).accepted_by_id, user.pk)
                self.assertEqual(self.refused_joins(user), 0)

    def test_someone_who_left_the_sign_in_rule_would_take_back_comes_back_by_the_invite(self):
        user, address = self.left("harborleftinvited")
        invite = self.invite_for(address, role=TeamMember.ROLE_MANAGER)
        browser = self.client_for(None)
        page = self.sign_in_as(user, address, browser)
        self.assertIsNone(self.signed_in_as(browser))
        self.press_join(browser, page)
        self.assertEqual(self.signed_in_as(browser), user.pk)
        self.assertEqual(self.seat(user).role, TeamMember.ROLE_MANAGER)
        self.assertEqual(TeamInvite.objects.get(pk=invite.pk).accepted_by_id, user.pk)
        joined_entry = TeamActivity.objects.filter(team=self.team, action="member_joined").latest("pk")
        self.assertEqual((joined_entry.actor_id, joined_entry.details["via"]), (user.pk, "email"))

    def test_someone_who_left_the_sign_in_rule_refuses_needs_an_invite_to_the_vouched_address(self):
        user, address = self.left("harborleftrefused")
        TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=False)
        cases = (
            ("no invite", lambda: None),
            ("an invite to another address", lambda: self.invite_for("other@harbor.example")),
            ("only a join link", lambda: self.invite_for("", kind=TeamInvite.KIND_LINK)),
        )
        for case, make in cases:
            with self.subTest(case):
                make()
                browser = self.client_for(None)
                page = self.sign_in_as(user, address, browser)
                self.assertEqual(self.page_reason(page), "account_closed")
                self.assertIsNone(self.signed_in_as(browser))
                _, sheet = self.app_sign_in_as(user, address)
                self.assertEqual(self.page_reason(sheet), "account_closed")
                self.assertTrue(self.is_closed(user))
                self.assertEqual(self.seat(user).status, TeamMember.STATUS_REMOVED)
        self.assertFalse(TeamInvite.objects.filter(team=self.team, accepted_by=user).exists())
        self.assertEqual(listed_sessions(user.pk), {})


@require_settings()
class Test_TellingPeople(AccountsMixin, TestCase):
    def test_the_payload_names_whose_removal_or_whose_leaving_closes_their_account(self):
        made, _ = self.made("harborpayload")
        existed = self.existed("harborexisted")
        removal = (
            "Their account was made by your single sign-on, so removing them also closes it. Their sites and folders "
            "are kept."
        )
        leaving = (
            "This account was made by Harbor Dispatch's single sign-on, so leaving closes it. Your sites and folders "
            "are kept."
        )
        for viewer in (self.owner, self.manager):
            team = self.get(viewer, "")["team"]
            self.assertEqual(team["removal_closes_account"], {"user_ids": [made.pk], "message": removal})
        self.assertNotIn("removal_closes_account", self.get(made, "")["team"])
        self.assertEqual(self.get(made, "")["team"]["leaving_closes_account"], leaving)
        for viewer in (existed, self.member, self.manager, self.owner):
            self.assertIsNone(self.get(viewer, "")["team"]["leaving_closes_account"], viewer.username)

    def test_where_the_rule_does_not_apply_the_payload_says_nothing_and_reads_nothing_more(self):
        # Harbor's single sign-on has made an account, which no other team's payload names.
        self.made("harborunnamed")
        bayport = self.teammate("bayportreader", team=self.other_team)
        plain = self.teammate("tidewaterreader", team=self.plain_team)
        for viewer in (self.other_owner, bayport, self.plain_owner, plain):
            with self.subTest(viewer.username):
                sql, _, _ = test_session_index.Test_SessionListCost.record(self, lambda: self.get(viewer, ""))
                team = self.get(viewer, "")["team"]
                self.assertIsNone(team.get("removal_closes_account"))
                self.assertIsNone(team["leaving_closes_account"])
                self.assertFalse([query for query in sql if "team_teamidentity" in query])
                connection_reads = [query for query in sql if "team_teamssoconnection" in query]
                if viewer in (self.plain_owner, plain):
                    self.assertEqual(connection_reads, [])
                elif viewer == self.other_owner:
                    # apps/team/sso_sessions.py removal_sign_out_message already reads it for the owner, once.
                    self.assertEqual(len(connection_reads), 1)


@require_settings()
class Test_ClosedAccountCost(AccountsMixin, TestCase):
    def record(self, run):
        return test_session_index.Test_SessionListCost.record(self, run)

    def test_an_active_accounts_sign_in_and_signed_in_requests_read_no_lock(self):
        browser = self.client_for(None)
        sql, _, _ = self.record(lambda: self.web_login(browser, self.member))
        self.assertEqual(self.signed_in_as(browser), self.member.pk)
        self.assertFalse([query for query in sql if "team_teamaccountlock" in query])
        app = self.client_for(None, app=True)
        sql, _, _ = self.record(lambda: self.app_login(app, self.member))
        self.assertFalse([query for query in sql if "team_teamaccountlock" in query])
        for client, path in ((browser, "/reader/feeds"), (app, "/reader/refresh_feeds")):
            with self.subTest(path):
                client.get(path)
                sql, _, _ = self.record(lambda: client.get(path))
                self.assertFalse([query for query in sql if "team_teamaccountlock" in query])
        # A connected app's bearer token, read on every request it makes (apps/oauth/validators.py).
        AccessToken.objects.create(
            user=self.member,
            application=self.application,
            token="active-access",
            expires=datetime.datetime.now() + datetime.timedelta(days=1),
            scope="read",
        )
        reached = []
        sql, _, _ = self.record(lambda: reached.append(self.app_reaches({"access_token": "active-access"})))
        self.assertEqual(reached, [True])
        self.assertFalse([query for query in sql if "team_teamaccountlock" in query])
