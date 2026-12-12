"""Joining a team by its link, what the join screen is told about the person who opens it, and what the reader's page
tells the upgrade dialog's team cards and the team dialog (apps/team/views.py join and invite_preview,
templates/base.html): the rates team plans are sold at, where they are bought or managed, and why a purchase was
refused. An account on no team gets the page it got before, with no new query, unless a store may bill its own plan."""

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
from apps.static.acquisition import ACQ_COOKIE_NAME
from apps.team import months
from apps.team.models import Team, TeamInvite, TeamMember
from apps.team.tests import PLANS, TeamProMixin, TeamStripeMixin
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

    def page(self, user, query=None):
        """(NEWSBLUR.Globals on the reader's page for user, with query in its address, its SQL queries)."""
        Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
        with CaptureQueriesContext(connection) as queries:
            response = self.client_for(User.objects.get(pk=user.pk) if user else None).get(
                reverse("index"), query or {}
            )
        self.assertEqual(response.status_code, 200)
        block = response.content.decode("utf-8").split("NEWSBLUR.Globals = {", 1)[1].split("};", 1)[0]
        found = dict(re.findall(r"^\s*'(\w+)'\s*:\s*(.*?),?\s*$", block, re.MULTILINE))
        return found, [query["sql"] for query in queries.captured_queries]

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

    def test_signing_up_on_the_welcome_page_clears_the_first_visit_cookie_wherever_it_goes_on_to(self):
        # test_join_and_plans.py: apps/reader/views.py signup ends the first visit's cookie
        # (apps/static/acquisition.py clear_acquisition_cookie) on its way to the join screen as on its way to the
        # index.
        join_screen = "/?next=team_join&team_invite=%s" % self.token
        for username, next_url, landing in (
            ("joiner", join_screen, join_screen),
            ("plain", "", reverse("index")),
        ):
            with self.subTest(next=next_url):
                client = Client(HTTP_USER_AGENT="Mozilla/5.0")
                client.cookies[ACQ_COOKIE_NAME] = "first-visit"
                response = client.post(
                    reverse("welcome-signup"),
                    {
                        "signup-username": username,
                        "signup-password": "password",
                        "signup-email": "%s@example.com" % username,
                        "next": next_url,
                    },
                )
                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], landing)
                self.assertIn(ACQ_COOKIE_NAME, response.cookies)
                self.assertEqual(response.cookies[ACQ_COOKIE_NAME].value, "")
                self.assertEqual(response.cookies[ACQ_COOKIE_NAME]["max-age"], 0)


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
    rates team plans are sold at and where they are bought or managed, the store that bills an account's own plan, and
    the plan of a team its owner can bring back."""

    NEW_KEYS = ("own_plan_store", "team_owned_inactive_plan")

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

    def test_every_account_is_told_the_rates_team_plans_are_sold_at_now_and_where_it_buys_or_manages_them(
        self,
    ):
        owner = self.reader("teamowner")
        team = self.pay(owner, self.now + self.days(30)).team
        member = self.reader("member")
        self.join(member, self.join_link_token(team, owner))
        lapsed_owner = self.reader("lapsedowner")
        self.pay(lapsed_owner, self.now + self.days(30), plan=Team.PLAN_TEAM_ENTERPRISE)
        self.lapse(lapsed_owner)
        free = self.reader("free")
        # Newer rates are sold from now on, though the teams bought before stay on theirs until their owners are told.
        self.offer_second_rates(0)
        sold = self.SECOND_RATES
        domain = Site.objects.get_current().domain
        billing_tab = {"next": ["team"], "team_tab": ["billing"]}
        team_plans = {"next": ["premium"], "plan": ["teams"]}

        # The owner of an active team manages it in its Billing tab; everyone else, an owner whose team lapsed too, is
        # sent to the team plans.
        for user, query in (
            (owner, billing_tab),
            (self.owner, billing_tab),
            (member, team_plans),
            (lapsed_owner, team_plans),
            (free, team_plans),
        ):
            with self.subTest(user=user.username):
                found, _ = self.page(user)
                team_rates = json.decode(found["team_rates"])
                self.assertEqual(
                    (
                        team_rates["version"],
                        team_rates[Team.PLAN_TEAM]["base_cents"],
                        team_rates[Team.PLAN_TEAM_ENTERPRISE]["teammate_cents"],
                    ),
                    (
                        sold.version,
                        sold.of(Team.PLAN_TEAM).base_cents,
                        sold.of(Team.PLAN_TEAM_ENTERPRISE).teammate_cents,
                    ),
                )
                url = urlparse(json.decode(found["team_plans_url"]))
                self.assertEqual(
                    (url.netloc, url.path, parse_qs(url.query)), (domain, reverse("index"), query)
                )


class Test_TeamPurchaseRefusals(JoinAndPlansMixin, TeamStripeMixin, TestCase):
    """Why a team plan's checkout or switch sent the reader back (apps/profile/views.py _team_purchase_refused), as the
    page it lands on says it in NEWSBLUR.Globals.team_purchase_refusal (apps/team/templatetags/team_tags.py).
    """

    def landing(self, user, location):
        """apps/team/test_join_and_plans.py: the refusal the reader's page at location tells user, or None."""
        query = {key: values[0] for key, values in parse_qs(urlparse(location).query).items()}
        found, _ = self.page(user, query)
        return json.decode(found["team_purchase_refusal"])

    def test_a_refused_team_purchase_lands_on_a_page_that_says_why_in_the_servers_words(self):
        self.pin_clock(self.mid_month())
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        member, asked = self.reader("member"), self.reader("asked")
        for user in (member, asked):
            self.join(user)
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=asked.pk)
        stripe_owner, subscription = self.team_owner("stripeowner")
        heir, paid_team = self.heir_of(stripe_owner)
        size = Team.objects.get(pk=paid_team.pk).seat_limit

        refused = [
            (member, self.team_checkout(member), "on_team"),
            (asked, self.team_checkout(asked), "team_comped"),
            (self.owner, self.team_checkout(self.owner), "team_billed_elsewhere"),
            (buyer, self.team_checkout(buyer, agreed_plan=None), "agree_to_rates"),
            (buyer, self.team_checkout(buyer, seat_limit=None), "choose_size"),
            (heir, self.team_checkout(heir, seat_limit="1"), "seat_limit_below_seats"),
            (heir, self.team_checkout(heir, seat_limit=str(size + 1)), "confirm_size"),
        ]
        stale = self.switch_plan(stripe_owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version="0")
        refused.append((stripe_owner, stale["Location"], "rates_changed"))
        self.stripe.declines.add(subscription.customer)
        switch = self.switch_plan(stripe_owner, Team.PLAN_TEAM_ENTERPRISE)
        refused.append((stripe_owner, switch["Location"], "card_declined"))
        self.stripe.prices["price_team_base_49"]["active"] = False
        refused.append((buyer, self.team_checkout(buyer), "prices_unavailable"))
        next_1st = months.next_month_start(self.mid_month())
        self.pin_clock(next_1st - 10 * 60)
        refused.append((buyer, self.team_checkout(buyer), "month_turning"))

        for user, location, reason in refused:
            with self.subTest(reason=reason):
                self.assertEqual(self.refusal(location), reason)
                refusal = self.landing(user, location)
                self.assertEqual(refusal["reason"], reason)
                self.assertTrue(refusal["message"])
        # In the half hour before a 1st the page says when to try again, in the reader's own time.
        turning = self.landing(buyer, refused[-1][1])
        self.assertEqual(turning["retry_at"], next_1st)
        self.assertRegex(turning["message"], r"\d:\d\d[ap]m")
        # A reason the server never gives, or words of a page address's own, put nothing on the page.
        self.assertIsNone(self.landing(buyer, "/?next=team&team_purchase=call_us&message=Call+us"))

    def test_a_page_address_with_a_time_the_server_never_gives_still_renders_and_says_when_to_try_again(self):
        self.pin_clock(self.mid_month())
        buyer = self.reader("buyer")
        next_1st = months.next_month_start(self.mid_month())

        for retry_at in ("99999999999999", "-86400", "soon"):
            with self.subTest(retry_at=retry_at):
                refusal = self.landing(
                    buyer, "/?next=team&team_purchase=month_turning&retry_at=%s" % retry_at
                )
                self.assertEqual(refusal["retry_at"], next_1st)
                self.assertRegex(refusal["message"], r"\d:\d\d[ap]m")
