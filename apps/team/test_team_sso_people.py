"""A real sign in through a team's identity provider (/sso/start?purpose=signin, /sso/finish, /sso/link, /sso/join in
apps/team/sso_signin.py), who the person is (apps/team/sso_people.py resolve, link, join), the seat it gives (Team.add_seat,
which TeamInvite.accept now calls), and joining at first sign in as the Security tab reads and changes it (/team/sso,
/team/sso/joining). The provider is the one apps/team/test_team_sso_oidc.py stands in for (SSOOidcMixin): its key, its
tokens and its transport, so no test reaches the network; signup's own outside effects (its MX lookup, its welcome email,
its activity and queue) are stood in for as apps/api/test_social_auth.py does, and so is the task that settles a paying
joiner's own plan.

Ways this can fail, listed before the code (the brief's list, the worst first):
- an email an existing account uses signs into it, or links it, with no proof; the same with the email in another case
  or with spaces;
- a wrong password links; a pending link works twice, after ten minutes, from another browser, or for another account
  than the one it was made for; a stream of wrong passwords is not slowed;
- an email on a domain the team hasn't verified, one that lost its verification, one failing past its seven days, or
  another team's verified domain makes an account; one inside its seven days of failing doesn't;
- a full team, or joining off, makes an account or a seat; the refusal makes an identity;
- someone on another team or owning one is joined; someone a manager removed is signed in or joined; someone who left is
  joined again without asking;
- a paying joiner's own renewal isn't settled;
- the new account's username is one SignupForm refuses, collides, or is too long; its password is usable; its email
  isn't the provider's;
- two first sign ins of one subject make two accounts; one sign in finished twice signs in twice;
- a later email from the provider changes an account that existed before, or moves a made account onto an address
  another account uses or off the verified domains;
- an email the provider says it didn't verify (email_verified false, "false", 0), or one of an account the provider
  names no organization for on Google's issuer, or another organization than the email's domain for (hd), makes an
  account, a seat or an identity, or names an account to prove; an email it verified or said nothing about
  (Microsoft Entra ID sends no email_verified), or one whose hd is its own domain in another case or with spaces, no
  longer does; another issuer with no hd is refused;
- someone the team already knows is refused because of what the provider says of their email, or has their
  identity's email or their made account's email moved to an address the provider didn't vouch for;
- next leads off site; the test purpose signs someone in; one team's connection lands a person in another team;
- accept behaves differently, or a join by invite logs a different Activity line than before;
- a member or manager changes joining; Premium Team or an ended team changes it; its amounts are typed, not read;
- an account on no team reads anything of single sign-on on an ordinary request."""

import datetime
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.api import social_auth
from apps.profile.models import Profile
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.reader.forms import SignupForm
from apps.team import rates, sso_people
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDomain,
    TeamIdentity,
    TeamInvite,
    TeamMember,
    TeamProGrant,
    TeamSSOConnection,
)
from apps.team.tasks import SettleOwnPlanOnJoin
from apps.team.test_team_sso_oidc import (
    GOOGLE_ISSUER,
    ISSUER,
    SUBJECT,
    SSOOidcMixin,
    sso_settings,
)

# apps/team/test_team_sso_people.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
SSO_PEOPLE_TEST_IDS = (
    ("auth_user", 969000),
    ("team_team", 969000),
    ("team_teamssoconnection", 969000),
    ("team_teamdomain", 969000),
    ("team_teamidentity", 969000),
)
FIRST_ID = 969000
LAST_ID = 969999
DOMAIN = "harbor.example"
OTHER_DOMAIN = "bayport.example"
PASSWORD = "harbor-password"


def people_settings():
    return sso_settings(AUTO_ENABLE_NEW_USERS=True, AUTO_PREMIUM_NEW_USERS=False)


class SSOPeopleMixin(SSOOidcMixin):
    """apps/team/test_team_sso_people.py: Harbor Dispatch (Premium Team Enterprise) with its OpenID Connect provider
    saved and harbor.example verified; Bayport Courier, another Enterprise team, holds bayport.example."""

    test_ids = SSO_PEOPLE_TEST_IDS

    def setUp(self):
        super().setUp()
        for target in (
            "apps.reader.forms.EmailNewUser.delay",
            "apps.reader.forms.RNewUserQueue.add_user",
            "apps.reader.forms.MActivity.new_signup",
            "apps.reader.forms.query",
            "apps.profile.models.Profile.activate_free",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        # apps/team/test_team_sso_people.py: the task an invite's join queues to settle a paying joiner's own plan,
        # stood in for, so what a join queues can be read and Stripe is never asked.
        self.settle_own_plan = self.patch(SettleOwnPlanOnJoin, "delay")
        self.addCleanup(self.end_block_sessions)
        self.connection = self.saved()
        self.domain = self.verify(self.team, DOMAIN)
        self.verify(self.other_team, OTHER_DOMAIN)

    def end_block_sessions(self):
        """apps/team/test_team_sso_people.py: every account in this module's block, the ones single sign-on made
        included, leaves no session or list behind."""
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def verify(self, team, domain, **dates):
        values = dict(verified_date=datetime.datetime.now() - datetime.timedelta(days=30))
        values.update(dates)
        return TeamDomain.objects.create(team=team, domain=domain, token="t" * 32, **values)

    def committed(self, request):
        """apps/team/test_team_sso_people.py: request(), then what it queued with transaction.on_commit, as the commit
        at the end of a real request would run it. Django 3.1's TestCase never commits."""
        queued = len(connection.run_on_commit)
        response = request()
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return response

    def sign_in_through(self, browser=None, next_path=None, drop=(), **claims):
        """A sign in through Harbor's provider from start to finish, the provider saying claims. Returns the page or
        redirect finish answered."""
        browser = browser or self.client_for(None)
        query = {"purpose": "signin"}
        if next_path is not None:
            query["next"] = next_path
        started = browser.get("/sso/start/%s" % self.connection.public_id, query)
        self.assertEqual(started.status_code, 302, started.content[:400])
        sent = parse_qs(urlsplit(started["Location"]).query)
        self.provider.token = self.token(sent["nonce"][0], drop=drop, **claims)
        returned = browser.get("/sso/oidc/callback", {"state": sent["state"][0], "code": "harbor-code"})
        self.assertEqual(returned.status_code, 303, returned.content[:400])
        self.finish_location = returned["Location"]
        return self.committed(lambda: browser.get(returned["Location"]))

    def prove(self, browser, page, password, **more):
        return self.committed(
            lambda: browser.post(
                "/sso/link", dict({"link": self.form_value(page, "link"), "password": password}, **more)
            )
        )

    def press_join(self, browser, page):
        return self.committed(lambda: browser.post("/sso/join", {"join": self.form_value(page, "join")}))

    def form_value(self, page, name):
        content = page.content.decode("utf-8")
        marker = 'name="%s" value="' % name
        self.assertIn(marker, content)
        return content.split(marker, 1)[1].split('"', 1)[0]

    def signed_in_as(self, browser):
        user_id = browser.session.get("_auth_user_id")
        return int(user_id) if user_id else None

    def holder(self, username="harborholder", email="maya@harbor.example", password=PASSWORD):
        user = self.person(username, email=email)
        user.set_password(password)
        user.save()
        return user

    def seat(self, user, team=None):
        return TeamMember.objects.filter(team=team or self.team, user=user).first()

    def identities(self):
        return list(
            TeamIdentity.objects.order_by("pk").values_list("team_id", "subject", "user_id", "made_account")
        )

    def actions(self, action):
        return list(
            TeamActivity.objects.filter(team=self.team, action=action)
            .order_by("pk")
            .values_list("actor_id", "details")
        )

    def assert_template(self, response, template):
        self.assertIn(template, [used.name for used in response.templates])


@people_settings()
class Test_TeamSSOExistingAccount(SSOPeopleMixin, TestCase):
    def test_an_email_an_account_uses_signs_nobody_in_and_links_nothing_without_its_password(self):
        holder = self.holder()
        other = self.holder("harborother", email="other@example.com", password="other-password")
        holder_sessions = set(listed_sessions(holder.pk))
        users = User.objects.count()
        for email in ("maya@harbor.example", "MAYA@Harbor.Example", "  maya@harbor.example  "):
            browser = self.client_for(None)
            page = self.sign_in_through(browser, email=email)
            self.assertEqual(page.status_code, 200)
            self.assert_template(page, "team/sso_prove.html")
            self.assertIn(holder.username, page.content.decode("utf-8"))
            self.assertIsNone(self.signed_in_as(browser))
            # A wrong password, an empty one, and another account's own right password prove nothing.
            for password, more in (("wrong", {}), ("", {}), ("other-password", {"username": other.username})):
                refused = self.prove(browser, page, password, **more)
                self.assertEqual(refused.status_code, 400)
                self.assertEqual(self.page_reason(refused), "wrong_password")
                self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(User.objects.count(), users)
        self.assertEqual(self.identities(), [])
        self.assertIsNone(self.seat(holder))
        self.assertEqual(set(listed_sessions(holder.pk)), holder_sessions)
        self.assertEqual(self.actions("sso_linked"), [])

    def test_the_accounts_own_password_links_it_signs_it_in_and_asks_before_joining(self):
        holder = self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/?next=team")
        linked = self.prove(browser, page, PASSWORD)
        self.assertEqual(linked.status_code, 200)
        self.assert_template(linked, "team/sso_join.html")
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, holder.pk, False)])
        self.assertEqual(self.actions("sso_linked"), [(holder.pk, {"domain": DOMAIN, "name": DOMAIN})])
        listed = list(listed_sessions(holder.pk).values())
        self.assertEqual([(made["method"], made["team_id"]) for made in listed], [("sso", self.team.pk)])
        # Asked, not joined, until Join.
        self.assertIsNone(self.seat(holder))
        joined = self.press_join(browser, linked)
        self.assertEqual(joined.status_code, 302)
        self.assertEqual(joined["Location"], "/?next=team")
        self.assertEqual(self.seat(holder).status, TeamMember.STATUS_ACTIVE)
        self.assertEqual(
            self.actions("member_joined")[-1], (holder.pk, {"role": TeamMember.ROLE_MEMBER, "via": "sso"})
        )
        # The next sign in is the identity's, with no password.
        again = self.client_for(None)
        self.assertEqual(self.sign_in_through(again, next_path="/").status_code, 302)
        self.assertEqual(self.signed_in_as(again), holder.pk)

    def test_a_pending_link_works_once_for_ten_minutes_in_its_own_browser_for_its_own_account(self):
        holder = self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        # Another browser holding the pending link's value.
        stranger = self.client_for(None)
        self.assertEqual(self.page_reason(self.prove(stranger, page, PASSWORD)), "link_expired")
        self.assertIsNone(self.signed_in_as(stranger))
        # Ten minutes on.
        with patch("time.time", return_value=time.time() + 601):
            self.assertEqual(self.page_reason(self.prove(browser, page, PASSWORD)), "link_expired")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.identities(), [])
        # In time, once.
        fresh = self.sign_in_through(browser)
        self.assert_template(self.prove(browser, fresh, PASSWORD), "team/sso_join.html")
        self.assertEqual(self.page_reason(self.prove(browser, fresh, PASSWORD)), "link_expired")
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, holder.pk, False)])

    def test_wrong_passwords_end_the_pending_link_and_then_the_accounts_tries_for_a_while(self):
        holder = self.holder()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        for _ in range(4):
            self.assertEqual(self.page_reason(self.prove(browser, page, "wrong")), "wrong_password")
        self.assertEqual(self.page_reason(self.prove(browser, page, "wrong")), "too_many_tries")
        # The ended pending link takes no more, the right password included.
        self.assertIn(
            self.page_reason(self.prove(browser, page, PASSWORD)), ("link_expired", "too_many_tries")
        )
        # A new pending link for the same account takes five more, then the account takes none for a while.
        page = self.sign_in_through(browser)
        for _ in range(4):
            self.assertEqual(self.page_reason(self.prove(browser, page, "wrong")), "wrong_password")
        self.assertEqual(self.page_reason(self.prove(browser, page, "wrong")), "too_many_tries")
        page = self.sign_in_through(browser)
        self.assertEqual(self.page_reason(self.prove(browser, page, PASSWORD)), "too_many_tries")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.identities(), [])

    def test_an_email_several_accounts_use_links_and_makes_nothing(self):
        self.holder("harborholder", email="maya@harbor.example")
        self.holder("harborholder2", email="Maya@harbor.example")
        users = User.objects.count()
        browser = self.client_for(None)
        page = self.sign_in_through(browser)
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertIn("oidcowner", page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual((User.objects.count(), self.identities()), (users, []))


@people_settings()
class Test_TeamSSONewAccount(SSOPeopleMixin, TestCase):
    def test_a_coworker_on_a_verified_domain_gets_an_account_a_seat_and_is_signed_in(self):
        browser = self.client_for(None)
        done = self.sign_in_through(browser, next_path="/?next=team", email="Maya.Ruiz@harbor.example")
        self.assertEqual(done.status_code, 302)
        self.assertEqual(done["Location"], "/?next=team")
        user = User.objects.get(pk=self.signed_in_as(browser))
        self.assertEqual(user.username, "mayaruiz")
        self.assertTrue(SignupForm.base_fields["username"].regex.match(user.username))
        self.assertFalse(user.has_usable_password())
        self.assertEqual(user.email, "Maya.Ruiz@harbor.example")
        self.assertTrue(user.is_active)
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, user.pk, True)])
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
        self.assertTrue(Profile.objects.get(user=user).is_pro)
        self.assertEqual(self.actions("member_joined")[-1], (user.pk, {"role": "member", "via": "sso"}))
        listed = list(listed_sessions(user.pk).values())
        self.assertEqual([(made["method"], made["team_id"]) for made in listed], [("sso", self.team.pk)])
        # A new account pays for nothing of its own, so there is nothing to settle.
        self.settle_own_plan.assert_not_called()

    def test_usernames_take_digits_when_taken_in_any_case_and_stay_within_thirty_characters(self):
        self.verify(self.team, "dispatch.example")
        self.person("MAYA", email="maya@elsewhere.example")
        made = []
        for subject, email in (
            ("subject-maya-1", "maya@harbor.example"),
            ("subject-maya-2", "maya@dispatch.example"),
            ("subject-long-1", "%s@harbor.example" % ("a" * 40)),
            ("subject-long-2", "%s@dispatch.example" % ("a" * 40)),
            ("subject-signs", "+++@harbor.example"),
        ):
            browser = self.client_for(None)
            self.assertEqual(self.sign_in_through(browser, sub=subject, email=email).status_code, 302)
            made.append(User.objects.get(pk=self.signed_in_as(browser)).username)
        self.assertEqual(made, ["maya2", "maya3", "a" * 30, "a" * 29 + "2", "harbor"])
        for username in made:
            self.assertTrue(SignupForm.base_fields["username"].regex.match(username))

    def test_only_a_domain_this_team_verified_now_makes_an_account(self):
        now = datetime.datetime.now()
        self.verify(self.team, "waiting.example", verified_date=None)
        self.verify(
            self.team, "lost.example", verified_date=None, failing_since=now - datetime.timedelta(days=9)
        )
        self.verify(self.team, "lapsing.example", failing_since=now - datetime.timedelta(days=8))
        self.verify(self.team, "failing.example", failing_since=now - datetime.timedelta(days=3))
        users = User.objects.count()
        for number, email in enumerate(
            (
                "maya@waiting.example",
                "maya@lost.example",
                "maya@lapsing.example",
                "maya@%s" % OTHER_DOMAIN,
                "maya@nowhere.example",
                "maya@sub.harbor.example",
            )
        ):
            browser = self.client_for(None)
            page = self.sign_in_through(browser, sub="subject-%s" % number, email=email)
            self.assertEqual(self.page_reason(page), "ask_for_invite", email)
            self.assertIsNone(self.signed_in_as(browser))
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-none", drop=("email",))
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertEqual((User.objects.count(), self.identities()), (users, []))
        # A domain inside its seven days of failing still lets a coworker join.
        browser = self.client_for(None)
        self.assertEqual(self.sign_in_through(browser, email="maya@failing.example").status_code, 302)
        self.assertEqual(User.objects.count(), users + 1)

    def test_a_full_team_or_joining_off_makes_no_account_seat_or_identity(self):
        self.team.seat_limit = 3
        self.team.save()
        users = User.objects.count()
        for _ in range(2):
            browser = self.client_for(None)
            page = self.sign_in_through(browser)
            self.assertEqual(self.page_reason(page), "seat_limit")
            self.assertIn("oidcowner", page.content.decode("utf-8"))
            self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual((User.objects.count(), self.identities()), (users, []))
        # Logged once that day for the one person, by their email's domain alone.
        self.assertEqual(
            self.actions("sso_join_refused"),
            [(None, {"reason": "seat_limit", "domain": DOMAIN, "name": DOMAIN})],
        )

        self.team.seat_limit = 10
        self.team.save()
        TeamSSOConnection.objects.filter(pk=self.connection.pk).update(join_on_sign_in=False)
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-off")
        self.assertEqual(self.page_reason(page), "joining_off")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual((User.objects.count(), self.identities()), (users, []))
        self.assertEqual(self.team.active_members().count(), 3)


@people_settings()
class Test_TeamSSOWhoMayJoin(SSOPeopleMixin, TestCase):
    def link_and_finish(self, user):
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-%s" % user.username, email=user.email)
        return browser, self.prove(browser, page, PASSWORD)

    def ended_seat(self, user, departure):
        """A seat on Harbor that ended by leaving or by a manager's removal, as TeamMember.mark_removed leaves it."""
        seat = self.add_member(self.team, user)
        TeamMember.objects.filter(pk=seat.pk).update(
            status=TeamMember.STATUS_REMOVED,
            departure=departure,
            removed_by=self.owner if departure == TeamMember.DEPARTURE_REMOVED else user,
            removed_date=datetime.datetime.now(),
        )

    def test_someone_on_another_team_or_owning_one_is_linked_and_signed_in_but_never_joined(self):
        teammate = self.holder("bayportreader", email="reader@harbor.example")
        self.add_member(self.other_team, teammate)
        browser, page = self.link_and_finish(teammate)
        self.assertEqual(self.page_reason(page), "already_on_team")
        self.assertIn("Bayport Courier", page.content.decode("utf-8"))
        self.assertNotIn('name="join"', page.content.decode("utf-8"))
        self.assertEqual(self.signed_in_as(browser), teammate.pk)
        self.assertIsNone(self.seat(teammate))

        self.other_owner.email = "boss@harbor.example"
        self.other_owner.set_password(PASSWORD)
        self.other_owner.save()
        browser, page = self.link_and_finish(self.other_owner)
        self.assertEqual(self.page_reason(page), "owns_team")
        self.assertEqual(self.signed_in_as(browser), self.other_owner.pk)
        self.assertIsNone(self.seat(self.other_owner))
        self.assertEqual(TeamIdentity.objects.filter(user__in=[teammate, self.other_owner]).count(), 2)

    def test_someone_a_manager_removed_is_refused_and_someone_who_left_is_signed_in_without_joining(self):
        removed = self.holder("harborremoved", email="removed@harbor.example")
        left = self.holder("harborleft", email="left@harbor.example")
        for user, departure, subject in (
            (removed, TeamMember.DEPARTURE_REMOVED, "subject-removed"),
            (left, TeamMember.DEPARTURE_LEFT, "subject-left"),
        ):
            TeamIdentity.objects.create(
                team=self.team, issuer=ISSUER, subject=subject, user=user, email=user.email
            )
            self.ended_seat(user, departure)

        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-removed", email=removed.email)
        self.assertEqual(self.page_reason(page), "removed_by_team")
        self.assertIn("Harbor Dispatch", page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.seat(removed).status, TeamMember.STATUS_REMOVED)

        browser = self.client_for(None)
        done = self.sign_in_through(browser, next_path="/", sub="subject-left", email=left.email)
        self.assertEqual((done.status_code, done["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), left.pk)
        self.assertEqual(self.seat(left).status, TeamMember.STATUS_REMOVED)

        # Someone removed who proves their password links nothing and isn't signed in.
        unlinked = self.holder("harborgone", email="gone@harbor.example")
        self.ended_seat(unlinked, TeamMember.DEPARTURE_REMOVED)
        browser, page = self.link_and_finish(unlinked)
        self.assertEqual(self.page_reason(page), "removed_by_team")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertFalse(TeamIdentity.objects.filter(user=unlinked).exists())

    def test_a_linked_account_that_never_held_a_seat_joins_once_there_is_room_and_one_that_existed_is_asked(
        self,
    ):
        made = self.holder("harborlater", email="later@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-later", user=made, made_account=True
        )
        existed = self.holder("harborexisted", email="existed@harbor.example")
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="subject-existed", user=existed)
        self.team.seat_limit = 3
        self.team.save()
        browser = self.client_for(None)
        page = self.sign_in_through(browser, sub="subject-later", email=made.email)
        self.assertEqual(self.page_reason(page), "seat_limit")
        self.assertIn("make room", page.content.decode("utf-8"))
        self.assertEqual(self.signed_in_as(browser), made.pk)
        self.assertIsNone(self.seat(made))
        self.assertEqual(
            self.actions("sso_join_refused"),
            [(made.pk, {"reason": "seat_limit", "domain": DOMAIN, "name": DOMAIN})],
        )
        self.team.seat_limit = 10
        self.team.save()
        joined = self.sign_in_through(self.client_for(None), sub="subject-later", email=made.email)
        self.assertEqual(joined.status_code, 302)
        self.assertEqual(self.seat(made).status, TeamMember.STATUS_ACTIVE)
        # An account that existed before reads the join step's words and joins only by pressing Join.
        browser = self.client_for(None)
        asked = self.sign_in_through(browser, sub="subject-existed", email=existed.email)
        self.assert_template(asked, "team/sso_join.html")
        self.assertEqual(self.signed_in_as(browser), existed.pk)
        self.assertIsNone(self.seat(existed))
        self.assertEqual(self.press_join(browser, asked).status_code, 302)
        self.assertEqual(self.seat(existed).status, TeamMember.STATUS_ACTIVE)

    def test_a_paying_joiner_has_their_own_renewal_settled_as_an_invites_join_settles_it(self):
        payer = self.holder("harborpayer", email="payer@harbor.example")
        Profile.objects.filter(user=payer).update(
            premium_renewal=True,
            active_provider="stripe",
            premium_expire=datetime.datetime.now() + datetime.timedelta(days=200),
        )
        browser, page = self.link_and_finish(payer)
        self.assert_template(page, "team/sso_join.html")
        self.assertIn("turns off renewal", page.content.decode("utf-8"))
        self.settle_own_plan.assert_not_called()
        self.assertEqual(self.press_join(browser, page).status_code, 302)
        grant_id = self.settle_own_plan.call_args.kwargs["grant_id"]
        self.assertEqual(self.settle_own_plan.call_count, 1)
        self.assertEqual(TeamProGrant.objects.get(pk=grant_id).user_id, payer.pk)


@people_settings()
class Test_TeamSSOFollowsTheProvider(SSOPeopleMixin, TestCase):
    def test_a_made_accounts_email_follows_the_provider_only_onto_a_free_address_on_a_verified_domain(self):
        browser = self.client_for(None)
        self.sign_in_through(browser, email="maya@harbor.example")
        user = User.objects.get(pk=self.signed_in_as(browser))
        identity = TeamIdentity.objects.get(user=user)
        first_sign_in = identity.last_sign_in_date
        self.person("taken", email="taken@harbor.example")
        for email, kept in (
            ("maya.ruiz@harbor.example", "maya.ruiz@harbor.example"),
            ("TAKEN@harbor.example", "maya.ruiz@harbor.example"),
            ("maya@%s" % OTHER_DOMAIN, "maya.ruiz@harbor.example"),
            ("maya@nowhere.example", "maya.ruiz@harbor.example"),
        ):
            self.assertEqual(self.sign_in_through(self.client_for(None), email=email).status_code, 302)
            identity.refresh_from_db()
            self.assertEqual(identity.email, email)
            self.assertEqual(User.objects.get(pk=user.pk).email, kept, email)
        self.assertGreater(identity.last_sign_in_date, first_sign_in)

    def test_an_account_that_existed_before_keeps_the_email_its_person_chose(self):
        holder = self.holder()
        browser = self.client_for(None)
        self.press_join(browser, self.prove(browser, self.sign_in_through(browser), PASSWORD))
        self.assertEqual(
            self.sign_in_through(self.client_for(None), email="maya.ruiz@harbor.example").status_code, 302
        )
        self.assertEqual(TeamIdentity.objects.get(user=holder).email, "maya.ruiz@harbor.example")
        self.assertEqual(User.objects.get(pk=holder.pk).email, "maya@harbor.example")


@people_settings()
class Test_TeamSSOEmailTheProviderVouchesFor(SSOPeopleMixin, TestCase):
    """The provider's email makes an account, names an account to prove, or becomes an account's email only when the
    provider vouches for it (apps/team/sso_people.py vouched_email). Someone the team already knows signs in by their
    identity whatever the provider says of their email."""

    def setUp(self):
        super().setUp()
        # apps/team/test_team_sso_people.py: these tests sign in more often than the rate limit lets one address do in
        # a minute, as apps/team/test_team_sso_oidc.py Test_TeamSSOIdToken does.
        self.patch(social_auth, "rate_limited", return_value=False)

    def counts(self):
        return User.objects.count(), self.identities(), self.team.active_members().count()

    def signs_in(self, page, browser):
        """Whether the sign in signed someone in; when it didn't, it must be the ask for an invite."""
        if self.signed_in_as(browser) is None:
            self.assertEqual(self.page_reason(page), "ask_for_invite")
            return False
        return True

    def test_an_email_the_provider_did_not_verify_makes_no_account_and_names_none_to_prove(self):
        self.holder("harborholder", email="held@harbor.example")
        before = self.counts()
        for number, said in enumerate((False, "false", "FALSE", 0, None, ["true"])):
            for which, email in enumerate(("maya@harbor.example", "held@harbor.example")):
                browser = self.client_for(None)
                page = self.sign_in_through(
                    browser,
                    sub="subject-unverified-%s-%s" % (number, which),
                    email=email,
                    email_verified=said,
                )
                self.assertFalse(self.signs_in(page, browser), (said, which))
        self.assertEqual(self.counts(), before)

    def test_an_email_the_provider_verified_or_said_nothing_about_makes_an_account_or_names_one_to_prove(
        self,
    ):
        holder = self.holder("harborholder", email="held@harbor.example")
        # Microsoft Entra ID sends no email_verified at all, and some providers send it as a string.
        for number, claims in enumerate(
            ({}, {"email_verified": True}, {"email_verified": "true"}, {"email_verified": "True"})
        ):
            email = "vouched%s@harbor.example" % number
            browser = self.client_for(None)
            done = self.sign_in_through(browser, sub="subject-vouched-%s" % number, email=email, **claims)
            self.assertEqual(done.status_code, 302, claims)
            made = User.objects.get(pk=self.signed_in_as(browser))
            self.assertEqual((made.email, self.seat(made).status), (email, TeamMember.STATUS_ACTIVE))
            page = self.sign_in_through(
                self.client_for(None), sub="subject-held-%s" % number, email=holder.email, **claims
            )
            self.assert_template(page, "team/sso_prove.html")

    def test_an_organization_the_provider_names_must_be_the_emails_own_domain(self):
        users = User.objects.count()
        for number, (hd, email, made) in enumerate(
            (
                ("harbor.example", "one@harbor.example", True),
                ("HARBOR.Example", "  Two@Harbor.EXAMPLE  ", True),
                (" harbor.example. ", "three@harbor.example", True),
                (OTHER_DOMAIN, "four@harbor.example", False),
                ("example", "five@harbor.example", False),
                ("mail.harbor.example", "six@harbor.example", False),
            )
        ):
            browser = self.client_for(None)
            page = self.sign_in_through(browser, sub="subject-hd-%s" % number, email=email, hd=hd)
            self.assertEqual(self.signs_in(page, browser), made, (hd, email))
        self.assertEqual(User.objects.count(), users + 3)

    def test_googles_issuer_counts_an_email_only_for_an_account_of_the_emails_own_organization(self):
        self.holder("harborholder", email="held@harbor.example")
        for turn, issuer in enumerate((GOOGLE_ISSUER, GOOGLE_ISSUER + "/")):
            self.provider_at(issuer)
            users = User.objects.count()
            for number, (claims, email, made) in enumerate(
                (
                    # A personal Google account names no organization, whatever its address.
                    ({}, "personal%s@harbor.example" % turn, False),
                    ({"email_verified": True}, "held@harbor.example", False),
                    ({"hd": OTHER_DOMAIN}, "elsewhere%s@harbor.example" % turn, False),
                    ({"hd": DOMAIN, "email_verified": True}, "work%s@harbor.example" % turn, True),
                )
            ):
                browser = self.client_for(None)
                page = self.sign_in_through(
                    browser, sub="subject-google-%s" % number, email=email, iss=issuer, **claims
                )
                self.assertEqual(self.signs_in(page, browser), made, (issuer, claims))
            self.assertEqual(User.objects.count(), users + 1, issuer)

    def test_someone_the_team_knows_signs_in_as_before_and_keeps_their_emails_whatever_the_provider_says(
        self,
    ):
        made = self.holder("harbormade", email="made@harbor.example")
        self.add_member(self.team, made)
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject=SUBJECT, user=made, email=made.email, made_account=True
        )
        for claims in ({"email_verified": False}, {"email_verified": "false"}, {"hd": OTHER_DOMAIN}):
            browser = self.client_for(None)
            done = self.sign_in_through(browser, next_path="/", email="moved@harbor.example", **claims)
            self.assertEqual((done.status_code, self.signed_in_as(browser)), (302, made.pk), claims)
            self.assertEqual(done["Location"], "/")
        identity = TeamIdentity.objects.get(issuer=ISSUER, user=made)
        self.assertIsNotNone(identity.last_sign_in_date)
        self.assertEqual(identity.email, "made@harbor.example")
        self.assertEqual(User.objects.get(pk=made.pk).email, "made@harbor.example")
        # On Google's issuer, an account of no organization that the team already knows signs in too.
        self.provider_at(GOOGLE_ISSUER)
        TeamIdentity.objects.create(
            team=self.team, issuer=GOOGLE_ISSUER, subject="subject-google", user=made, made_account=True
        )
        browser = self.client_for(None)
        done = self.sign_in_through(
            browser, next_path="/", sub="subject-google", email="moved@harbor.example", iss=GOOGLE_ISSUER
        )
        self.assertEqual((done.status_code, self.signed_in_as(browser)), (302, made.pk))
        self.assertIsNone(TeamIdentity.objects.get(issuer=GOOGLE_ISSUER, user=made).email)
        self.assertEqual(User.objects.get(pk=made.pk).email, "made@harbor.example")
        self.assertEqual(self.seat(made).status, TeamMember.STATUS_ACTIVE)


@people_settings()
class Test_TeamSSOSignInRoutes(SSOPeopleMixin, TestCase):
    def made_identity(self):
        holder = self.holder()
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject=SUBJECT, user=holder, made_account=True
        )
        return holder

    def test_next_stays_on_this_site(self):
        self.made_identity()
        for next_path, landed in (
            ("/?next=team", "/?next=team"),
            ("https://evil.example/", "/"),
            ("//evil.example/", "/"),
            ("/\\evil.example/", "/"),
            ("javascript:alert(1)", "/"),
            ("http://testserver/", "/"),
        ):
            done = self.sign_in_through(self.client_for(None), next_path=next_path)
            self.assertEqual((done.status_code, done["Location"]), (302, landed), next_path)

    def test_one_sign_in_finished_twice_signs_in_once(self):
        holder = self.made_identity()
        browser = self.client_for(None)
        self.assertEqual(self.sign_in_through(browser).status_code, 302)
        again = browser.get(self.finish_location)
        self.assertEqual(self.page_reason(again), "other_browser")
        self.assertEqual(len(listed_sessions(holder.pk)), 1)

    def test_one_teams_connection_never_reaches_another_teams_identities_or_domains(self):
        bayport_reader = self.holder("bayportreader", email="reader@%s" % OTHER_DOMAIN)
        TeamIdentity.objects.create(team=self.other_team, issuer=ISSUER, subject=SUBJECT, user=bayport_reader)
        users = User.objects.count()
        browser = self.client_for(None)
        page = self.sign_in_through(browser, email=bayport_reader.email)
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(User.objects.count(), users)
        self.assertFalse(TeamMember.objects.filter(team=self.other_team, user=bayport_reader).exists())

    def test_the_owners_test_sign_in_still_signs_nobody_in(self):
        holder = self.made_identity()
        finished = self.try_sign_in()
        self.assertEqual(self.page_reason(finished), "")
        self.assertEqual(self.signed_in_as(self.owner_browser), self.owner.pk)
        self.assertEqual(listed_sessions(holder.pk), {})
        self.assertIsNone(TeamIdentity.objects.get(user=holder).last_sign_in_date)

    def test_a_team_that_may_not_use_single_sign_on_signs_nobody_in(self):
        self.made_identity()
        for plan, status in (
            (Team.PLAN_TEAM, Team.STATUS_ACTIVE),
            (Team.PLAN_TEAM_ENTERPRISE, Team.STATUS_INACTIVE),
        ):
            Team.objects.filter(pk=self.team.pk).update(plan=plan, status=status)
            browser = self.client_for(None)
            refused = browser.get("/sso/start/%s" % self.connection.public_id, {"purpose": "signin"})
            self.assertEqual(self.page_reason(refused), "not_available")
            self.assertIsNone(self.signed_in_as(browser))


@people_settings()
class Test_TeamSSOJoiningSwitch(SSOPeopleMixin, TestCase):
    def joining(self, user, team=None):
        return self.get(user, "sso", team_id=(team or self.team).pk)["joining"]

    def test_only_the_owner_of_an_enterprise_team_turns_joining_off_and_on(self):
        for user in (self.manager, self.member):
            refused = self.post(user, "sso/joining", team_id=self.team.pk, join_on_sign_in="false")
            self.assert_refused(refused, "not_allowed")
        self.assertTrue(TeamSSOConnection.objects.get(pk=self.connection.pk).join_on_sign_in)
        answer = self.post(self.owner, "sso/joining", team_id=self.team.pk, join_on_sign_in="false")
        self.assertFalse(answer["joining"]["join_on_sign_in"])
        self.assertFalse(TeamSSOConnection.objects.get(pk=self.connection.pk).join_on_sign_in)
        self.assert_refused(
            self.post(self.owner, "sso/joining", team_id=self.team.pk, join_on_sign_in="maybe"),
            "invalid_joining",
        )
        self.assertTrue(
            self.post(self.owner, "sso/joining", team_id=self.team.pk, join_on_sign_in="true")["joining"][
                "join_on_sign_in"
            ]
        )
        # A manager reads the switch but no amounts.
        managers = self.joining(self.manager)
        self.assertTrue(managers["join_on_sign_in"])
        self.assertIsNone(managers["teammate_cents"])
        self.assertIsNone(managers["message"])

        for plan, status in (
            (Team.PLAN_TEAM, Team.STATUS_ACTIVE),
            (Team.PLAN_TEAM_ENTERPRISE, Team.STATUS_INACTIVE),
        ):
            Team.objects.filter(pk=self.team.pk).update(plan=plan, status=status)
            refused = self.post(self.owner, "sso/joining", team_id=self.team.pk, join_on_sign_in="false")
            self.assert_refused(refused, "enterprise_only")
            self.assertTrue(TeamSSOConnection.objects.get(pk=self.connection.pk).join_on_sign_in)

    def test_what_joining_costs_is_read_from_the_teams_own_rates_and_size(self):
        Team.objects.filter(pk=self.team.pk).update(
            billing_provider=Team.PROVIDER_STRIPE,
            paid_through=datetime.datetime.now() + datetime.timedelta(days=20),
            seat_limit=25,
        )
        joining = self.joining(self.owner)
        enterprise = rates.RATE_VERSIONS[1].of(Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(joining["teammate_cents"], enterprise.teammate_cents)
        self.assertEqual(
            joining["most_a_month_cents"], enterprise.base_cents + 24 * enterprise.teammate_cents
        )
        self.assertEqual(joining["seat_limit"], 25)
        self.assertIn("$%s" % rates.dollars(enterprise.teammate_cents), joining["message"])

        changed = dict(rates.RATE_VERSIONS)
        changed[2] = rates.RateVersion(
            2,
            {
                Team.PLAN_TEAM: rates.PlanRates(4900, 600, "team-test-base"),
                Team.PLAN_TEAM_ENTERPRISE: rates.PlanRates(8100, 1150, "enterprise-test-base"),
            },
        )
        Team.objects.filter(pk=self.team.pk).update(rate_version=2)
        with patch.object(rates, "RATE_VERSIONS", changed):
            joining = self.joining(self.owner)
        self.assertEqual(joining["teammate_cents"], 1150)
        self.assertEqual(joining["most_a_month_cents"], 8100 + 24 * 1150)
        self.assertIn("$11.50", joining["message"])
        self.assertIn("$357", joining["message"])

    def test_a_comped_team_is_told_joining_costs_nothing(self):
        joining = self.joining(self.owner)
        self.assertTrue(joining["comped"])
        self.assertEqual((joining["teammate_cents"], joining["most_a_month_cents"]), (0, 0))


@people_settings()
class Test_TeamSeatsByInvite(SSOPeopleMixin, TestCase):
    def test_an_invites_join_logs_the_same_line_as_before(self):
        joiner = self.person("harborjoiner")
        token = self.join_link_token(self.team, self.owner)
        self.assertEqual(self.post(joiner, "accept_invite", token=token)["code"], 1)
        self.assertEqual(self.actions("member_joined")[-1], (joiner.pk, {"role": "member", "via": "link"}))
        self.assertEqual(self.post(joiner, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual(self.post(joiner, "accept_invite", token=token)["code"], 1)
        actor, details = self.actions("member_joined")[-1]
        self.assertEqual((actor, sorted(details)), (joiner.pk, ["earlier_seat", "role", "via"]))
        self.assertEqual(details["via"], "link")


@people_settings()
class Test_TeamSSOCost(SSOPeopleMixin, TestCase):
    def test_an_account_on_no_team_reads_nothing_of_single_sign_on_on_a_request(self):
        reader = self.person("harbornoteam")
        browser = self.client_for(reader)
        with CaptureQueriesContext(connection) as captured:
            self.assertEqual(browser.get("/reader/feeds").status_code, 200)
        touched = [
            query["sql"]
            for query in captured.captured_queries
            if any(
                table in query["sql"]
                for table in ("team_teamidentity", "team_teamssoconnection", "team_teamdomain")
            )
        ]
        self.assertEqual(touched, [])


@people_settings()
class Test_TeamSSOTwoSignInsAtOnce(SSOPeopleMixin, TransactionTestCase):
    def test_two_first_sign_ins_of_one_subject_make_one_account_and_one_identity(self):
        users = User.objects.count()
        connection_row = TeamSSOConnection.objects.select_related("team").get(pk=self.connection.pk)
        person = {"subject": SUBJECT, "email": "maya@harbor.example", "name": "Maya Ruiz"}
        first, second = self.while_held(
            lambda: sso_people._lock_subject(self.team.pk, ISSUER, SUBJECT),
            lambda: sso_people.resolve(connection_row, person),
            lambda: sso_people.resolve(connection_row, person),
        )
        self.assertEqual(User.objects.count(), users + 1)
        self.assertEqual(TeamIdentity.objects.count(), 1)
        self.assertIsNotNone(first.user)
        self.assertEqual(second.user.pk, first.user.pk)
