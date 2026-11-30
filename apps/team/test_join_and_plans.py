"""Joining a team by its link, what the join screen is told about the person who opens it, and what the reader's page
tells the upgrade dialog's team cards (apps/team/views.py join and invite_preview, templates/base.html). An account
on no team gets the page it got before, with no new query, unless a store may bill its own plan."""

import datetime
import re
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core import mail
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.profile.models import PaymentHistory, Profile
from apps.profile.tasks import CleanupUser
from apps.social.models import MSocialProfile
from apps.team.models import Team, TeamInvite, TeamMember
from apps.team.tests import PLANS, TeamProMixin
from utils import json_functions as json

# apps/team/test_join_and_plans.py: the ids these tests give accounts, a block no other test uses. The reader's page
# keeps each account's social profile in the Mongo the dev server and other test runs share.
FIRST_USER_ID = 920000
LAST_USER_ID = 920999


class JoinAndPlansMixin(TeamProMixin):
    """apps/team/test_join_and_plans.py: TeamProMixin's comped team, owner's Newsroom, with accounts numbered from
    FIRST_USER_ID."""

    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_get_serial_sequence('auth_user', 'id')")
            sequence = cursor.fetchone()[0]
            cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
            self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
            self.set_sequence(sequence, FIRST_USER_ID, False)
        self.addCleanup(
            lambda: MSocialProfile.objects(user_id__gte=FIRST_USER_ID, user_id__lte=LAST_USER_ID).delete()
        )
        super().setUp()
        # apps/team/test_join_and_plans.py: a visit after an hour away cleans up the account in a task, kept off the
        # dev broker.
        self.patch(CleanupUser, "delay")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def join_path_target(self, user, token):
        """Where /team/join/<token> sends user, or a signed out visitor for None: (path, query)."""
        response = self.client_for(user).get("/team/join/%s" % token)
        self.assertEqual(response.status_code, 302)
        location = urlparse(response["Location"])
        return location.path, parse_qs(location.query)


class Test_TeamJoinLink(JoinAndPlansMixin, TestCase):
    def test_the_join_path_sends_everyone_and_every_token_to_the_join_screen_alike(self):
        link_token = self.token
        self.post(self.owner, "invite", team_id=self.team.pk, emails="ana@example.com")
        email_token = self.invite_tokens_from_mail()["ana@example.com"]
        member = self.reader("member")
        self.join(member)
        outsider = self.reader("outsider")

        for token in (link_token, email_token, "no-such-invite", "a+b&c=d"):
            for user in (None, outsider, member):
                with self.subTest(token=token, user=user and user.username):
                    path, query = self.join_path_target(user, token)
                    self.assertEqual(path, reverse("index"))
                    self.assertEqual(query, {"next": ["team_join"], "team_invite": [token]})

        # What the join screen then asks about each token.
        self.assertEqual(
            self.get(None, "invite_preview", token=email_token)["invite"]["team_name"], "Newsroom"
        )
        self.assertEqual(
            self.get(None, "invite_preview", token="no-such-invite")["reason"], "invite_not_found"
        )

    def test_every_invite_link_is_the_join_path(self):
        domain = Site.objects.get_current().domain
        self.post(self.owner, "invite", team_id=self.team.pk, emails="ana@example.com")
        [email] = [message for message in mail.outbox if message.to == ["ana@example.com"]]
        email_link = "https://%s/team/join/%s" % (
            domain,
            TeamInvite.objects.get(email="ana@example.com").token,
        )
        join_link = self.get(self.owner, "")["team"]["join_link"]["url"]

        self.assertIn(email_link, email.body)
        self.assertIn(email_link, email.alternatives[0][0])
        self.assertEqual(join_link, "https://%s/team/join/%s" % (domain, self.token))
        followed = Client().get(urlparse(join_link).path)
        self.assertEqual(parse_qs(urlparse(followed["Location"]).query)["team_invite"], [self.token])

    def test_signing_up_on_the_welcome_page_goes_on_to_a_page_of_this_site_its_form_names(self):
        join_screen = "/?next=team_join&team_invite=%s" % self.token

        def sign_up(username, next_url):
            response = Client(HTTP_USER_AGENT="Mozilla/5.0").post(
                reverse("welcome-signup"),
                {
                    "signup-username": username,
                    "signup-password": "password",
                    "signup-email": "%s@example.com" % username,
                    "next": next_url,
                },
            )
            self.assertEqual(response.status_code, 302)
            self.assertTrue(User.objects.filter(username=username).exists())
            return response["Location"]

        self.assertEqual(sign_up("invitee", join_screen), join_screen)
        for username, elsewhere in (
            ("offsite", "https://elsewhere.example/"),
            ("schemeless", "//elsewhere.example/"),
            ("nowhere", ""),
        ):
            with self.subTest(next=elsewhere):
                self.assertEqual(sign_up(username, elsewhere), reverse("index"))


class Test_TeamInvitePreviewViewer(JoinAndPlansMixin, TestCase):
    """What the join screen is told about whoever opens an invite, signed in: whether an email invite went to another
    address, and where they stand with the team, as accepting it would judge."""

    def preview(self, user, token=None):
        response = self.client_for(user).get("/team/invite_preview", {"token": token or self.token})
        return json.decode(response.content), response.content.decode("utf-8")

    def test_the_preview_says_only_whether_an_email_invite_went_to_another_address(self):
        self.post(self.owner, "invite", team_id=self.team.pk, emails="ana@example.com")
        email_token = self.invite_tokens_from_mail()["ana@example.com"]
        ana = self.reader("ana")
        User.objects.filter(pk=ana.pk).update(email="Ana@Example.com")
        bo = self.reader("bo")
        no_email = self.reader("noemail")
        User.objects.filter(pk=no_email.pk).update(email="")

        for user, token, other in (
            (ana, email_token, False),
            (bo, email_token, True),
            (no_email, email_token, False),
            (bo, self.token, False),
        ):
            with self.subTest(user=user.username, kind="email" if token == email_token else "link"):
                answer, content = self.preview(User.objects.get(pk=user.pk), token)
                self.assertIs(answer["invite"]["sent_to_other_email"], other)
                self.assertNotIn("ana@example.com", content.lower())
        answer, _ = self.preview(None, email_token)
        self.assertNotIn("sent_to_other_email", answer["invite"])
        self.assertNotIn("relation", answer["invite"])

    def test_the_preview_says_where_the_viewer_stands_with_the_team_as_accepting_would_judge(self):
        manager, member, leaver, removed, outsider = (
            self.reader(name) for name in ("manager", "member", "leaver", "removed", "outsider")
        )
        for user in (manager, member, leaver, removed):
            self.join(user)
        self.post(self.owner, "change_role", team_id=self.team.pk, user_id=manager.pk, role="manager")
        self.leave(leaver)
        self.post(manager, "remove_member", team_id=self.team.pk, user_id=removed.pk)
        rival_owner, rival_member, lapsed_owner = (
            self.reader(name) for name in ("rivalowner", "rivalmember", "lapsedowner")
        )
        rival = self.create_team(rival_owner, "Lantern Works")
        self.join(rival_member, self.join_link_token(rival, rival_owner))
        self.pay(lapsed_owner, self.now + self.days(30), plan=Team.PLAN_TEAM_ENTERPRISE)
        Team.objects.filter(owner=lapsed_owner).update(name="Old Desk")
        self.lapse(lapsed_owner)

        expected = {
            outsider: ({"kind": "none"}, None),
            leaver: ({"kind": "none"}, None),
            self.owner: ({"kind": "this_team", "role": "owner"}, "already_member"),
            manager: ({"kind": "this_team", "role": "manager"}, "already_member"),
            member: ({"kind": "this_team", "role": "member"}, "already_member"),
            removed: ({"kind": "removed"}, "removed_by_team"),
            rival_member: (
                {"kind": "other_team", "role": "member", "team_name": "Lantern Works", "team_active": True},
                "already_on_team",
            ),
            lapsed_owner: (
                {"kind": "owns_team", "role": "owner", "team_name": "Old Desk", "team_active": False},
                "already_on_team",
            ),
        }
        for user, (relation, refusal) in expected.items():
            with self.subTest(user=user.username):
                answer, _ = self.preview(user)
                self.assertEqual(answer["invite"]["relation"], relation)
                self.assertEqual(answer["invite"]["team_name"], "Newsroom")
                if refusal:
                    self.assertEqual(self.post(user, "accept_invite", token=self.token)["reason"], refusal)

        # Only a newer email invite brings back someone a manager removed.
        mail.outbox = []
        self.post(self.owner, "invite", team_id=self.team.pk, emails="removed@example.com")
        new_invite = self.invite_tokens_from_mail()["removed@example.com"]
        self.assertEqual(self.preview(removed, new_invite)[0]["invite"]["relation"], {"kind": "none"})
        self.assertEqual(self.post(removed, "accept_invite", token=new_invite)["code"], 1)


class Test_TeamPlanGlobals(JoinAndPlansMixin, TestCase):
    """What the reader's page tells the upgrade dialog's team cards in NEWSBLUR.Globals (templates/base.html): the
    store that bills an account's own plan, and the plan of a team its owner can bring back."""

    NEW_KEYS = ("own_plan_store", "team_owned_inactive_plan")

    def page(self, user):
        """(NEWSBLUR.Globals on the reader's page for user, its SQL queries)."""
        Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
        with CaptureQueriesContext(connection) as queries:
            response = self.client_for(User.objects.get(pk=user.pk) if user else None).get(reverse("index"))
        self.assertEqual(response.status_code, 200)
        block = response.content.decode("utf-8").split("NEWSBLUR.Globals = {", 1)[1].split("};", 1)[0]
        found = dict(re.findall(r"^\s*'(\w+)'\s*:\s*(.*?),?\s*$", block, re.MULTILINE))
        return found, [query["sql"] for query in queries.captured_queries]

    def payment_lookups(self, sql):
        return len([query for query in sql if '"profile_paymenthistory"' in query])

    def team_lookups(self, sql):
        return len([query for query in sql if '"team_' in query])

    def store_payment(self, user, provider, days_ago=30, **fields):
        PaymentHistory.objects.create(
            user=user,
            payment_date=self.now - self.days(days_ago),
            payment_amount=36,
            payment_provider=provider,
            **fields,
        )

    def test_the_store_that_bills_an_accounts_own_plan_is_named_on_no_team_and_nowhere_else(self):
        app_store = self.reader("appstore", "premium", premium_expire=self.now + self.days(335))
        self.store_payment(app_store, "ios-subscription")
        play = self.reader("play", "archive", premium_expire=self.now + self.days(300))
        Profile.objects.filter(user=play).update(premium_renewal=True, active_provider="google-play")
        self.store_payment(play, "android-subscription", days_ago=65)
        # A team member's own App Store plan is theirs to cancel, which their join already told them.
        member = self.reader("member", "premium", premium_expire=self.now + self.days(335))
        self.store_payment(member, "ios-subscription")
        self.join(member)
        # A plan given as a gift, after paying for a team in the App Store whose payments are the team's.
        former_owner = self.reader("formerowner", "premium", premium_expire=self.now + self.days(200))
        self.store_payment(former_owner, "ios-subscription", plan=Team.PLAN_TEAM)

        self.assertEqual(self.page(app_store)[0]["own_plan_store"], '"app_store"')
        self.assertEqual(self.page(play)[0]["own_plan_store"], '"play"')
        for user in (member, former_owner):
            with self.subTest(user=user.username):
                self.assertNotIn("own_plan_store", self.page(user)[0])

    def test_an_account_on_no_team_gets_the_globals_it_got_before_with_no_new_query(self):
        free = self.reader("free")
        trial = self.reader("trial", "trial", premium_expire=self.now + self.days(20))
        lifetime = self.reader("lifetime", "archive")
        web_archive = self.reader("webarchive", "archive", premium_expire=self.now + self.days(200))
        web_pro = self.reader("webpro", "pro", premium_expire=self.now + self.days(20))
        Profile.objects.filter(user__in=[web_archive, web_pro]).update(premium_renewal=True)
        Profile.objects.filter(user=web_archive).update(active_provider="stripe")
        Profile.objects.filter(user=web_pro).update(active_provider="paypal")
        for user in (free, trial, lifetime, web_archive, web_pro):
            self.store_payment(user, "stripe")

        # apps/team/test_join_and_plans.py: the page's lookups of a seat before these globals: none without Pro, and
        # three with it (the site count, the reader's team menus and the team plan's own fields).
        for user, team_lookups in ((free, 0), (trial, 0), (lifetime, 0), (web_archive, 0), (web_pro, 3)):
            with self.subTest(user=user.username):
                found, sql = self.page(user)
                self.assertEqual([key for key in self.NEW_KEYS if key in found], [])
                self.assertEqual(found["team_plan"], "null")
                self.assertEqual(self.payment_lookups(sql), 0)
                self.assertEqual(self.team_lookups(sql), team_lookups)
        found, sql = self.page(None)
        self.assertEqual([key for key in self.NEW_KEYS if key in found], [])
        self.assertEqual(self.payment_lookups(sql), 0)

        # A paid plan that runs out with nothing renewing it on the web may be a store's, so that account alone
        # looks, once.
        gift = self.reader("gift", "premium", premium_expire=self.now + self.days(200))
        found, sql = self.page(gift)
        self.assertNotIn("own_plan_store", found)
        self.assertEqual(self.payment_lookups(sql), 1)

    def test_the_owner_of_a_lapsed_team_is_told_the_plan_it_had_and_nobody_else_is(self):
        owner = self.reader("teamowner")
        team = self.pay(owner, self.now + self.days(30), plan=Team.PLAN_TEAM_ENTERPRISE).team
        member = self.reader("member", "pro", premium_expire=self.now + self.days(200))
        self.join(member, self.join_link_token(team, owner))
        active_owner = self.reader("activeowner")
        self.pay(active_owner, self.now + self.days(30))
        solo_pro = self.reader("solopro", "pro", premium_expire=self.now + self.days(20))
        self.assertNotIn("team_owned_inactive_plan", self.page(owner)[0])

        self.lapse(owner)

        found, owner_sql = self.page(owner)
        self.assertEqual(found["team_owned_inactive_plan"], '"team_enterprise"')
        self.assertEqual(found["team_plan"], "null")
        # One lookup, as for any Pro account on no team.
        self.assertEqual(self.team_lookups(owner_sql), self.team_lookups(self.page(solo_pro)[1]))
        self.assertEqual(self.plan_of(member), "pro")
        for user in (member, active_owner, solo_pro, self.owner):
            with self.subTest(user=user.username):
                self.assertNotIn("team_owned_inactive_plan", self.page(user)[0])

        # Buying its plan again brings the team back, and the key goes.
        self.pay(owner, self.now + self.days(60), plan=Team.PLAN_TEAM_ENTERPRISE)
        found, _ = self.page(owner)
        self.assertNotIn("team_owned_inactive_plan", found)
        self.assertEqual(found["team_plan"], '"team_enterprise"')
