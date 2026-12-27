"""A team's natural language classifiers spend one account's monthly credits, its owner's (apps/profile/models.py
Profile.credits_profile, apps/analyzer/ai_credits.py). A team is one Premium Pro account, so the month, the pause, usage
billing past the plan and the email and charges that come with them are the owner's, and only the owner manages that
billing. Each teammate's share stays recorded on the cost rows, and each person's free daily tests stay their own."""

import datetime
import threading
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, call, patch

import redis
import stripe
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from mongoengine.context_managers import switch_db

from apps.analyzer import ai_credits
from apps.analyzer.models import MClassifierPrompt
from apps.analyzer.test_ai_credits import DEC_10, JAN_1, FakeStripeInvoices, at, isolate_ai_credits
from apps.analyzer.test_jev import FakeJev, NoWaitTime, fake_jev
from apps.analyzer.views import TEST_PROMPT_DAILY_LIMIT, _test_prompt_count_key
from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.profile.tasks import ChargeAICreditOverage, EmailAICreditsPaused
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.social.models import MSharedStory, MSocialProfile
from apps.statistics.rllm_costs import RLLMCosts
from apps.team import credits as team_credits
from apps.team import months
from apps.team.accounts import site_accounts
from apps.team.grants import deactivate_team
from apps.team.models import Team, TeamMember, TeamMonthlyReader
from apps.team.test_active_teammates import ActiveTeammatesMixin
from apps.team.tests import TeamProMixin, utc_time
from utils import json_functions as json
from utils.llm_costs import LLMCostTracker

# apps/team/test_credits.py: the ids these tests give accounts, sites and teams, a block no other test uses. Free test
# counts and classifier verdicts are kept under these ids in the Redis the dev server and other test runs share.
FIRST_USER_ID, LAST_USER_ID = 936000, 936999
FIRST_FEED_ID, LAST_FEED_ID = 993006000, 993006999
FIRST_IDS = (("auth_user", FIRST_USER_ID), ("feeds", FIRST_FEED_ID), ("team_team", FIRST_USER_ID))
WRITTEN_REDIS_POOLS = ("REDIS_POOL", "REDIS_STORY_HASH_POOL", "REDIS_FEED_SUB_POOL")


class Test_TeamCredits(TeamProMixin, TestCase):
    """TeamProMixin's comped team, whose owner holds Premium Pro's 1,000 credits a month for everyone on it."""

    def setUp(self):
        # apps/team/test_credits.py: a sequence keeps its place through a test's rollback, so it goes back to where it
        # was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in FIRST_IDS:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        self.addCleanup(self.delete_written_state)
        super().setUp()
        isolate_ai_credits(self)
        # apps/team/test_credits.py: cost rows go to the test database instead of the shared analytics one.
        analytics = switch_db(MLLMCost, "default")
        analytics.__enter__()
        self.addCleanup(analytics.__exit__, None, None, None)
        self.addCleanup(lambda: MLLMCost.objects.delete())
        self.patch(RLLMCosts, "record")
        self.paused_emails = self.patch(EmailAICreditsPaused, "delay")
        self.immediate_charges = self.patch(ChargeAICreditOverage, "delay")
        Profile.objects.filter(user=self.owner).update(stripe_id="cus_owner")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_written_state(self):
        ids = {str(written_id) for written_id in range(FIRST_USER_ID, LAST_USER_ID + 1)}
        ids |= {str(written_id) for written_id in range(FIRST_FEED_ID, LAST_FEED_ID + 1)}
        for pool in WRITTEN_REDIS_POOLS:
            r = redis.Redis(connection_pool=getattr(settings, pool))
            # apps/team/test_credits.py: every key naming one of these ids after a colon, a person's free test count
            # (AIT:<user id>:<day>) and a classifier's verdicts (AIC:<user id>:<prompt>:<feed id>) among them.
            for key in r.scan_iter(match="*:9[0-9][0-9][0-9][0-9][0-9]*", count=1000):
                if ids & set(key.split(":")):
                    r.delete(key)
        for document in (MClassifierPrompt, MSocialProfile, MSharedStory):
            document.objects(user_id__gte=FIRST_USER_ID, user_id__lte=LAST_USER_ID).delete()
        MStory.objects(story_feed_id__gte=FIRST_FEED_ID, story_feed_id__lte=LAST_FEED_ID).delete()

    def teammate(self, username, plan="free", role=TeamMember.ROLE_MEMBER):
        """apps/team/test_credits.py: an account on a plan of its own, paid well past this test, that joins the team."""
        user = self.reader(username, plan, premium_expire=self.now + self.days(200))
        self.join(user)
        if role != TeamMember.ROLE_MEMBER:
            self.post(self.owner, "change_role", team_id=self.team.pk, user_id=user.pk, role=role)
        return user

    def spend(self, user, credits, feature="story_classification"):
        """apps/team/test_credits.py: one request of user's costing this many credits (cents), recorded as the server
        records every model request (utils/llm_costs.py record_usage): a classifier request reads enough stories at
        its feature's flat price (apps/analyzer/ai_credits.py STORY_MICRODOLLARS)."""
        per_credit = (
            ai_credits.IMAGE_STORIES_PER_CREDIT
            if feature == "vision_classification"
            else ai_credits.TEXT_STORIES_PER_CREDIT
        )
        LLMCostTracker.record_usage(
            provider="anthropic",
            model="claude-sonnet-5-5",
            feature=feature,
            input_tokens=100,
            user_id=user.pk,
            metadata={"story_count": round(credits * per_credit)},
        )

    def own_site(self, user):
        """apps/team/test_credits.py: a site user follows on their own, with a natural language classifier on it."""
        feed = Feed.objects.create(feed_address="https://%s.example/feed" % user.username)
        UserSubscription.objects.create(user=user, feed=feed, active=True, is_trained=True)
        MClassifierPrompt.objects.create(
            user_id=user.pk, feed_id=feed.pk, prompt="sports", classifier_type="hidden"
        )
        return feed

    def jev_requests(self, user, site):
        """apps/team/test_credits.py: how many Jev requests a fetch with one new story on site makes for user's
        classifiers (MClassifierPrompt.classify_stories, which the feed fetcher runs for each subscriber), each
        request's cost recorded and spent as on the server (FakeJev answers about 2 credits' worth)."""
        api = FakeJev(probability=0.02)
        story = {
            "story_hash": "%s:%s" % (site.pk, uuid.uuid4().hex[:6]),
            "story_feed_id": site.pk,
            "story_title": "Dodgers win in the 10th",
            "story_content": "<p>Baseball.</p>",
            "image_urls": [],
        }
        with override_settings(OPENROUTER_API_KEY="test-openrouter-key"), patch(
            "apps.analyzer.jev.requests.post", side_effect=api.post
        ), patch("apps.analyzer.jev.time", NoWaitTime()), patch(
            "apps.analyzer.jev.describe_filter", side_effect=lambda text, *args, **kwargs: text
        ):
            MClassifierPrompt.classify_stories(user.pk, [story], feed_ids=[site.pk])
        return len(api.requests)

    def counted(self, *users):
        """apps/team/test_credits.py: this month's credits counted on each account's own keys, by username."""
        return {user.username: ai_credits.state(Profile.objects.get(user=user))["used"] for user in users}

    def places(self, team, seat_limit):
        """apps/team/test_credits.py: the team's maximum size, which its owner sets, raised past a comp's default."""
        Team.objects.filter(pk=team.pk).update(seat_limit=seat_limit)

    def reads_in(self, user, year, month, day=15):
        """apps/team/test_credits.py: user opens a story at noon UTC on that day, which makes a teammate active in that
        UTC month as every way of reading does (apps/team/accounts.py TeamAccounts.note_reading), with what it left for
        after its commit run as the commit runs it."""
        self.pin_clock(utc_time(year, month, day, 12))
        self.committed(site_accounts(User.objects.get(pk=user.pk)).note_reading)

    def shares(self, user, title):
        """apps/team/test_credits.py: user shares a page of a site of their own through the bookmarklet, a new share,
        which is their reading of it (apps/api/views.py share_story), with what it left for after its commit run as
        the commit runs it."""
        site = Feed.objects.create(feed_address="https://%s.example/shared" % user.username)
        response = self.committed(
            self.client_for(user).post,
            "/api/share_story",
            {
                "story_url": "https://%s.example/%s" % (user.username, title),
                "title": title,
                "content": title,
                "comments": "",
                "feed_id": site.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(MSharedStory.objects(user_id=user.pk).count(), 1)

    def included(self, user):
        """apps/team/test_credits.py: the credits user's month includes as they are shown them, on a team its
        owner's, each time from an account loaded afresh as every request loads it."""
        return Profile.objects.get(user=user).ai_credits_state()["included"]

    def test_the_team_holds_100_credits_for_each_person_active_in_the_month_and_never_fewer_than_1000(
        self,
    ):
        self.places(self.team, 20)
        teammates = [self.teammate("mate%s" % number) for number in range(11)]
        outsider = self.reader("outsider", "pro", premium_expire=self.now + self.days(200))
        seen = []

        with at(DEC_10):
            for user in teammates[:4]:
                self.reads_in(user, 2026, 11)
            seen.append(self.included(self.owner))
            for user in teammates[:9]:
                self.reads_in(user, 2026, 12)
            # apps/team/test_credits.py: the owner reading, and a teammate's second story, make nobody more active.
            self.reads_in(self.owner, 2026, 12)
            self.reads_in(teammates[0], 2026, 12, day=20)
            seen.append(self.included(self.owner))
            # apps/team/test_credits.py: a teammate who read and then left was active in the month all the same.
            self.reads_in(teammates[9], 2026, 12)
            self.leave(teammates[9])
            seen.append(self.included(teammates[3]))
            self.reads_in(teammates[10], 2026, 12)
            seen.append(self.included(self.owner))
            seen.append(self.included(teammates[10]))
            seen.append(self.included(outsider))

        self.assertEqual(seen, [1_000, 1_000, 1_100, 1_200, 1_200, 1_000])

    def test_a_teammate_first_reading_after_the_teams_credits_ran_out_starts_its_filters_again_at_once(self):
        self.places(self.team, 20)
        teammates = [self.teammate("mate%s" % number) for number in range(11)]
        site = self.own_site(teammates[0])

        with at(DEC_10):
            for user in teammates[:10]:
                self.reads_in(user, 2026, 12)
            self.spend(teammates[1], 1_100)
            paused = (self.jev_requests(teammates[0], site), self.included(self.owner))
            # apps/team/test_credits.py: the eleventh reads by sharing a page, whose transaction records her month.
            self.shares(teammates[10], "pier-lights")
            resumed = (self.jev_requests(teammates[0], site), self.included(self.owner))

        self.assertEqual(paused, (0, 1_100))
        self.assertEqual(resumed, (1, 1_200))
        self.assertEqual(self.paused_emails.call_args_list, [call(self.owner.pk, "credits")])

    def test_the_credits_never_drop_when_the_utc_month_turns_inside_the_owners_own_month_east_or_west_of_utc(
        self,
    ):
        self.places(self.team, 20)
        teammates = [self.teammate("mate%s" % number) for number in range(12)]
        # apps/team/test_credits.py: twelve teammates are active in October 2026 and in January 2027, and two or three
        # in the UTC months after each.
        for year, month, active in (
            (2026, 10, 12),
            (2026, 11, 2),
            (2026, 12, 3),
            (2027, 1, 12),
            (2027, 2, 2),
        ):
            for user in teammates[:active]:
                self.reads_in(user, year, month)
        for user in teammates[:3]:
            self.reads_in(user, 2027, 3)

        def included_at(zone, local_time):
            Profile.objects.filter(user=self.owner).update(timezone=zone)
            with at(local_time):
                return self.included(self.owner)

        # apps/team/test_credits.py: an owner at UTC+14, whose December begins at 10:00 UTC on November 30: in their
        # December before and after the UTC month turns (18:00 UTC on November 30, then on December 1), then in their
        # January.
        east = [
            included_at("Pacific/Kiritimati", local_time)
            for local_time in (
                datetime.datetime(2026, 12, 1, 8, 0),
                datetime.datetime(2026, 12, 2, 8, 0),
                datetime.datetime(2027, 1, 1, 8, 0),
            )
        ]
        # apps/team/test_credits.py: an owner at UTC-11, whose February begins at 11:00 UTC on February 1: on their last
        # day of February before and after the UTC month turns (23:00 UTC on February 28, then 01:00 UTC on March 1),
        # then in their March.
        west = [
            included_at("Pacific/Pago_Pago", local_time)
            for local_time in (
                datetime.datetime(2027, 2, 28, 12, 0),
                datetime.datetime(2027, 2, 28, 14, 0),
                datetime.datetime(2027, 3, 1, 12, 0),
            )
        ]

        self.assertEqual(east, [1_300, 1_300, 1_000])
        self.assertEqual(west, [1_300, 1_300, 1_000])

    def test_an_owner_whose_team_lapsed_has_their_own_plans_credits_again(self):
        owner = self.reader("proowner", "pro", premium_expire=self.now + self.days(200))
        team = self.create_team(owner, name="Pro desk")
        self.places(team, 20)
        token = self.join_link_token(team, owner)
        teammates = [self.reader("mate%s" % number) for number in range(11)]
        for user in teammates:
            self.join(user, token)

        with at(DEC_10):
            for user in teammates:
                self.reads_in(user, 2026, 12)
            on_the_team = self.included(owner)
            deactivate_team(Team.objects.get(pk=team.pk))
            lapsed = (self.included(owner), self.included(teammates[0]))

        self.assertEqual(on_the_team, 1_200)
        self.assertEqual(lapsed, (1_000, 0))

    def test_after_a_hand_over_its_new_owner_counts_once_and_its_former_owner_as_a_teammate(self):
        self.places(self.team, 20)
        heir = self.teammate("heir")
        teammates = [self.teammate("mate%s" % number) for number in range(9)]

        with at(DEC_10):
            for user in teammates + [heir]:
                self.reads_in(user, 2026, 12, day=5)
            before = self.included(self.owner)
            self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=heir.pk)
            self.post(heir, "accept_transfer", team_id=self.team.pk)
            self.reads_in(self.owner, 2026, 12, day=20)
            after = (self.included(heir), self.included(self.owner))

        self.assertEqual(before, 1_100)
        self.assertEqual(after, (1_100, 1_100))

    def test_a_teammates_requests_spend_the_owners_month_and_never_their_own(self):
        member = self.teammate("member", "premium")
        manager = self.teammate("manager", role=TeamMember.ROLE_MANAGER)
        outsider = self.reader("outsider", "premium", premium_expire=self.now + self.days(200))
        site = self.own_site(member)

        with at(DEC_10):
            self.spend(member, 30)
            # apps/team/test_credits.py: writing a classifier's description spends no one's credits
            # (apps/analyzer/ai_credits.py STORY_MICRODOLLARS), so its row names no owner either.
            self.spend(manager, 20, feature="classifier_description")
            self.spend(self.owner, 10, feature="vision_classification")
            self.spend(outsider, 0.4)
            # apps/team/test_credits.py: Ask AI is no classifier request and spends no one's credits.
            self.spend(member, 0.5, feature="ask_ai")
            self.assertEqual(self.jev_requests(member, site), 1)
            counted = self.counted(self.owner, member, manager, outsider)

        # apps/team/test_credits.py: the Jev request read one story, 0.02 credits.
        self.assertEqual(counted, {"owner": 40.02, "member": 0, "manager": 0, "outsider": 0.4})
        # apps/team/test_credits.py: each row keeps who made the request, and a teammate's names the owner whose
        # credits it spent. Every other row has no billed_user_id at all, which the release before teams reads.
        rows = [
            (row["user_id"], row.get("billed_user_id", "none"), row["feature"])
            for row in MLLMCost._get_collection().find().sort("_id", 1)
        ]
        self.assertEqual(
            rows,
            [
                (member.pk, self.owner.pk, "story_classification"),
                (manager.pk, "none", "classifier_description"),
                (self.owner.pk, "none", "vision_classification"),
                (outsider.pk, "none", "story_classification"),
                (member.pk, "none", "ask_ai"),
                (member.pk, self.owner.pk, "story_classification"),
            ],
        )

    def test_the_team_pauses_for_everyone_once_the_owners_credits_are_used(self):
        member = self.teammate("member", "premium")
        manager = self.teammate("manager", role=TeamMember.ROLE_MANAGER)
        outsider = self.reader("outsider", "premium", premium_expire=self.now + self.days(200))
        everyone = (self.owner, member, manager, outsider)
        sites = {user.username: self.own_site(user) for user in everyone}

        def requests():
            return {user.username: self.jev_requests(user, sites[user.username]) for user in everyone}

        with at(DEC_10):
            # apps/team/test_credits.py: 1,000 credits a month for the whole team, not for each seat.
            self.spend(member, 600)
            self.spend(manager, 390)
            self.assertEqual(requests(), {"owner": 1, "member": 1, "manager": 1, "outsider": 1})
            self.spend(manager, 20)
            self.assertEqual(requests(), {"owner": 0, "member": 0, "manager": 0, "outsider": 1})
            self.assertEqual(
                ai_credits.state(Profile.objects.get(user=self.owner))["pause_reason"], "credits"
            )
        self.assertEqual(self.paused_emails.call_args_list, [call(self.owner.pk, "credits")])
        with at(JAN_1):
            self.assertEqual(requests(), {"owner": 1, "member": 1, "manager": 1, "outsider": 1})

    def test_with_the_owners_usage_billing_the_team_runs_past_the_plan_on_the_owners_card(self):
        from apps.profile.tasks import ChargeMonthlyAICreditOverage

        Profile.objects.filter(user=self.owner).update(
            is_usage_billing=True, usage_billing_limit=Decimal("16.00")
        )
        member = self.reader("member", "premium", premium_expire=self.now + self.days(200))
        Profile.objects.filter(user=member).update(stripe_id="cus_member", is_usage_billing=True)
        site = self.own_site(member)
        self.immediate_charges.side_effect = lambda user_id, minimum: ChargeAICreditOverage(user_id, minimum)

        with FakeStripeInvoices().installed() as invoices:
            with at(DEC_10):
                # apps/team/test_credits.py: before joining, credits past their own plan's on their own card: $5 at
                # once, an account's first immediate charge (apps/analyzer/ai_credits.py immediate_charge_millicents),
                # then $6 that waits for the month's end, under the $10 of every later one.
                self.spend(member, 10 + 500)
                self.spend(member, 600)
                self.join(member)
                # apps/team/test_credits.py: on the team, $10 past the owner's plan is charged to the owner right
                # away, and the team keeps running.
                self.spend(member, 1_000 + 1_000)
                self.assertEqual(self.jev_requests(member, site), 1)
                # apps/team/test_credits.py: the owner's $16 limit pauses the team and caps the owner's bill.
                self.spend(member, 600)
                self.assertEqual(self.jev_requests(member, site), 0)
                owner = Profile.objects.get(user=self.owner)
                self.assertEqual(ai_credits.state(owner)["pause_reason"], "limit")
                unbilled = {
                    "owner": ai_credits.unbilled_millicents(owner),
                    "member": ai_credits.unbilled_millicents(Profile.objects.get(user=member)),
                }
            with at(JAN_1):
                ChargeMonthlyAICreditOverage()

        self.assertEqual(unbilled, {"owner": 600_000, "member": 600_000})
        self.assertEqual(
            self.immediate_charges.call_args_list,
            [
                call(member.pk, ai_credits.FIRST_IMMEDIATE_CHARGE_MILLICENTS),
                call(self.owner.pk, ai_credits.FIRST_IMMEDIATE_CHARGE_MILLICENTS),
            ],
        )
        self.assertEqual(self.paused_emails.call_args_list, [call(self.owner.pk, "limit")])
        # apps/team/test_credits.py: what the team ran up is the owner's to pay, the member's own credits from before
        # joining stay theirs, each on its own card.
        self.assertEqual(
            sorted(zip([invoice["customer"] for invoice in invoices.created], invoices.charged)),
            [("cus_member", 500), ("cus_member", 600), ("cus_owner", 600), ("cus_owner", 1000)],
        )

    def test_any_active_teammate_changes_the_teams_usage_billing(self):
        member = self.teammate("member", "premium")
        Profile.objects.filter(user=member).update(
            stripe_id="cus_member", is_usage_billing=True, usage_billing_limit=Decimal("5.00")
        )
        checkout = self.patch(
            stripe.checkout.Session,
            "create",
            return_value=MagicMock(url="https://checkout.stripe.com/c/team"),
        )
        portal = self.patch(
            stripe.billing_portal.Session,
            "create",
            return_value=MagicMock(url="https://billing.stripe.com/p/team"),
        )

        def billing_requests(user, limit="50"):
            client = self.client_for(user)
            answers = {}
            for path in ("setup_usage_billing", "manage_usage_billing"):
                web = client.post("/profile/%s/" % path)
                answers[path + " web"] = web["Location"]
                answers[path + " app"] = json.decode(
                    client.post("/profile/%s/" % path, {"platform": "ios"}).content
                )
            answers["cancel"] = json.decode(client.post("/profile/cancel_usage_billing").content)
            answers["limit"] = json.decode(
                client.post("/profile/save_usage_billing_limit", {"limit": limit}).content
            )
            return answers

        # apps/team/test_credits.py: flat-team principle — an active teammate manages the team's usage billing on
        # the owner's Stripe customer and profile, leaving their own personal usage billing untouched.
        answers = billing_requests(member, limit="50")
        self.assertEqual(answers["setup_usage_billing web"], "https://checkout.stripe.com/c/team")
        self.assertEqual(
            answers["setup_usage_billing app"], {"code": 0, "url": "https://checkout.stripe.com/c/team"}
        )
        self.assertEqual(answers["manage_usage_billing web"], "https://billing.stripe.com/p/team")
        self.assertEqual(
            answers["manage_usage_billing app"], {"code": 0, "url": "https://billing.stripe.com/p/team"}
        )
        self.assertEqual((answers["cancel"]["code"], answers["limit"]["code"]), (0, 1))
        self.assertEqual(
            [kwargs["customer"] for _, kwargs in checkout.call_args_list], ["cus_owner", "cus_owner"]
        )
        self.assertEqual(
            [kwargs["metadata"]["newsblur_user_id"] for _, kwargs in checkout.call_args_list],
            [self.owner.pk, self.owner.pk],
        )
        self.assertEqual(
            [kwargs["customer"] for _, kwargs in portal.call_args_list], ["cus_owner", "cus_owner"]
        )
        self.assertEqual(Profile.objects.get(user=self.owner).usage_billing_limit, Decimal("50.00"))
        self.assertEqual(
            Profile.objects.filter(user=member)
            .values_list("is_usage_billing", "usage_billing_limit")
            .first(),
            (True, Decimal("5.00")),
        )

        # Turning off usage billing as a teammate disables the owner's usage billing, not the teammate's own.
        Profile.objects.filter(user=self.owner).update(is_usage_billing=True)
        cancelled = json.decode(self.client_for(member).post("/profile/cancel_usage_billing").content)
        self.assertEqual(cancelled["code"], 0)
        self.assertFalse(Profile.objects.get(user=self.owner).is_usage_billing)
        self.assertTrue(Profile.objects.get(user=member).is_usage_billing)

        answers = billing_requests(self.owner, limit="75")
        self.assertEqual(answers["setup_usage_billing web"], "https://checkout.stripe.com/c/team")
        self.assertEqual(answers["manage_usage_billing app"]["url"], "https://billing.stripe.com/p/team")
        self.assertEqual((answers["cancel"]["code"], answers["limit"]["code"]), (0, 1))
        self.assertEqual(Profile.objects.get(user=self.owner).usage_billing_limit, Decimal("75.00"))

        # Once a teammate leaves, usage billing changes act on their own account again, not the team owner's.
        self.assertEqual(self.post(member, "leave", team_id=self.team.pk)["code"], 1)
        portal.reset_mock()
        after_leave = self.client_for(member).post("/profile/manage_usage_billing/", {"platform": "ios"})
        self.assertEqual(json.decode(after_leave.content)["url"], "https://billing.stripe.com/p/team")
        self.assertEqual([kwargs["customer"] for _, kwargs in portal.call_args_list], ["cus_member"])
        own_limit = json.decode(
            self.client_for(member).post("/profile/save_usage_billing_limit", {"limit": "12"}).content
        )
        self.assertEqual(own_limit["code"], 1)
        self.assertEqual(Profile.objects.get(user=member).usage_billing_limit, Decimal("12.00"))
        self.assertEqual(Profile.objects.get(user=self.owner).usage_billing_limit, Decimal("75.00"))

    def test_a_teammate_reads_and_manages_the_teams_credits(self):
        Profile.objects.filter(user=self.owner).update(
            is_usage_billing=True, usage_billing_limit=Decimal("20.00")
        )
        member = self.teammate("member", "premium")
        Profile.objects.filter(user=member).update(
            stripe_id="cus_member", usage_billing_limit=Decimal("5.00")
        )
        outsider = self.reader("outsider", "premium", premium_expire=self.now + self.days(200))
        invoices = self.patch(stripe.Invoice, "list", return_value=MagicMock(data=[]))

        def seen(user):
            """What every surface that shows credits answers this account: the trainer's, the credits tab's, the
            apps' profile and the web page's globals, which all carry the same credits."""
            client = self.client_for(user)
            trainer = json.decode(client.get("/classifier/ai_classifier_usage").content)
            history = json.decode(client.get("/profile/usage_billing_history").content)
            profile = Profile.objects.get(user=user)
            canonical = profile.canonical()
            page = json.decode(profile.usage_credits_json)
            # apps/team/test_credits.py: the credits tab alone also lists the month's X feeds site by site
            # (apps/profile/views.py usage_billing_history), and only on an account's own credits.
            history_credits = dict(
                history["usage_credits"], x_feeds=dict(history["usage_credits"]["x_feeds"])
            )
            x_feed_sites = history_credits["x_feeds"].pop("feeds", None)
            self.assertEqual(
                [history_credits, canonical["usage_credits"], page], [trainer["usage_credits"]] * 3
            )
            credits = trainer["usage_credits"]
            return {
                "lists_x_feed_sites": x_feed_sites is not None,
                "used": credits["used"],
                "included": credits["included"],
                "is_usage_billing": (credits["is_usage_billing"], canonical["is_usage_billing"]),
                "monthly_limit": (credits["monthly_limit"], canonical["usage_billing_limit"]),
                "is_managed_by_team_owner": credits["is_managed_by_team_owner"],
                "can_manage_usage_billing": credits["can_manage_usage_billing"],
                "upgrade_credits": credits["upgrade_credits"],
                "charges": len(history["invoices"]),
            }

        with at(DEC_10):
            self.spend(member, 20)
            self.spend(outsider, 0.3)
            seen_by = {user.username: seen(user) for user in (self.owner, member, outsider)}

        # apps/team/test_credits.py: a team is Premium Pro, so nobody on it is offered an upgrade, whatever plan of
        # their own a teammate keeps beside it.
        team = dict(
            used=20,
            included=1_000,
            is_usage_billing=(True, True),
            monthly_limit=(20.0, 20.0),
            upgrade_credits=None,
            charges=0,
        )
        # apps/team/test_credits.py: the X feeds the owner's credits paid for are the owner's own subscriptions, so a
        # teammate isn't shown them.
        self.assertEqual(
            seen_by,
            {
                "owner": dict(
                    team,
                    is_managed_by_team_owner=False,
                    can_manage_usage_billing=True,
                    lists_x_feed_sites=True,
                ),
                "member": dict(
                    team,
                    is_managed_by_team_owner=True,
                    can_manage_usage_billing=True,
                    lists_x_feed_sites=False,
                ),
                "outsider": dict(
                    used=0.3,
                    included=10,
                    is_usage_billing=(False, False),
                    monthly_limit=(None, None),
                    is_managed_by_team_owner=False,
                    can_manage_usage_billing=True,
                    upgrade_credits=100,
                    charges=0,
                    lists_x_feed_sites=True,
                ),
            },
        )
        # apps/team/test_credits.py: flat-team principle — every active teammate reads the team's invoices on the
        # owner's Stripe customer, never the member's personal customer.
        self.assertEqual(
            [kwargs["customer"] for _, kwargs in invoices.call_args_list], ["cus_owner", "cus_owner"]
        )

    def test_the_free_tests_are_each_persons_own_and_counted_while_the_team_is_paused(self):
        member = self.teammate("member", "premium")
        manager = self.teammate("manager", role=TeamMember.ROLE_MANAGER)
        story = MStory(
            story_feed_id=FIRST_FEED_ID,
            story_date=datetime.datetime(2026, 11, 19, 12, 0),
            story_title="Dodgers win the World Series",
            story_content="<p>Baseball.</p>",
            story_guid="team-credits-%s" % uuid.uuid4().hex,
            story_permalink="https://example.com/dodgers",
        )
        story.save()

        def test_prompt(user):
            response = self.client_for(user).post(
                "/classifier/test_prompt", {"story_hash": story.story_hash, "prompt": "sports"}
            )
            return json.decode(response.content)

        def counts():
            r = redis.Redis(connection_pool=settings.REDIS_POOL)
            return {
                user.username: int(r.get(_test_prompt_count_key(user)) or 0)
                for user in (self.owner, member, manager)
            }

        with at(DEC_10):
            with fake_jev(probability=0.9):
                self.assertEqual(test_prompt(member)["code"], 0)
            self.assertEqual(counts(), {"owner": 0, "member": 0, "manager": 0})

            self.spend(manager, 1_000)
            with fake_jev(probability=0.9):
                answers = [test_prompt(member)["code"] for _ in range(TEST_PROMPT_DAILY_LIMIT)]
                refused = test_prompt(member)
                others = [test_prompt(manager)["code"], test_prompt(self.owner)["code"]]

        self.assertEqual(answers, [0] * TEST_PROMPT_DAILY_LIMIT)
        self.assertTrue(refused["test_limit_reached"])
        self.assertEqual(others, [0, 0])
        self.assertEqual(counts(), {"owner": 1, "member": TEST_PROMPT_DAILY_LIMIT, "manager": 1})

    def test_a_seat_that_ends_spends_the_persons_own_credits_from_that_moment(self):
        leaver = self.teammate("leaver", "pro")
        removed = self.teammate("removed", "premium")
        lapsed = self.teammate("lapsed", "premium")

        with at(DEC_10):
            for user in (leaver, removed, lapsed):
                self.spend(user, 10)
            self.leave(leaver)
            self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=removed.pk)
            self.spend(leaver, 2)
            self.spend(removed, 0.3)
            deactivate_team(self.team)
            self.spend(lapsed, 0.4)
            counted = self.counted(self.owner, leaver, removed, lapsed)
            included = {
                user.username: ai_credits.state(Profile.objects.get(user=user).credits_profile)["included"]
                for user in (leaver, removed, lapsed)
            }

        # apps/team/test_credits.py: what they spent on the team stays counted on the owner's account.
        self.assertEqual(counted, {"owner": 30, "leaver": 2, "removed": 0.3, "lapsed": 0.4})
        self.assertEqual(included, {"leaver": 1_000, "removed": 10, "lapsed": 10})

    def test_after_a_hand_over_the_new_owners_credits_are_asked_and_spent(self):
        heir = self.teammate("heir", "premium")
        member = self.teammate("member")

        with at(DEC_10):
            self.spend(member, 40)
            self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=heir.pk)
            self.post(heir, "accept_transfer", team_id=self.team.pk)
            self.spend(member, 6)
            self.spend(heir, 1)
            counted = self.counted(self.owner, heir, member)
            member_sees = Profile.objects.get(user=member).ai_credits_state()

        # apps/team/test_credits.py: nothing carries over at the flip. What the team spent before it stays on the
        # previous owner's month.
        self.assertEqual(counted, {"owner": 40, "heir": 7, "member": 0})
        self.assertEqual((member_sees["used"], member_sees["included"]), (7, 1_000))


class Test_TeamCreditsAtOnce(ActiveTeammatesMixin, TransactionTestCase):
    """apps/team/test_credits.py: Harbor Dispatch, a comp, whose owner's credits another request counts while rosa's
    first read of the month commits. Ten teammates who have since left it read this month, so the team holds 1,100
    credits until rosa first reads and 1,200 from then."""

    # apps/team/test_credits.py: ids of this file's own block, apart from Test_TeamCredits's.
    first_ids = (("auth_user", 936500), ("feeds", 993006500), ("team_team", 936500))

    def setUp(self):
        super().setUp()
        self.set_up_ways_of_reading()
        # apps/team/test_credits.py: shares are dated by the real clock, so team billing's stays in this month, which
        # the owner's credit month counts whatever day it is.
        self.pin_clock(self.mid_month())
        month = months.as_datetime(months.month_start(self.billing_clock))
        TeamMonthlyReader.objects.bulk_create(
            [
                TeamMonthlyReader(
                    team=self.team,
                    user_id=936900 + number,
                    username="former%s" % number,
                    span_start=month,
                    first_read_date=month,
                )
                for number in range(10)
            ]
        )

    def credits(self):
        """apps/team/test_credits.py: the credits the owner's month includes, asked in a request of its own."""
        return ai_credits.monthly_credits(Profile.objects.get(user=self.owner))

    def test_a_first_read_through_a_share_raises_the_credits_once_it_commits_whoever_counted_them_while_it_ran(
        self,
    ):
        in_the_share, carry_on, sharing, shared = threading.Event(), threading.Event(), [], []
        save = MSharedStory.save

        def save_slowly(story, *args, **kwargs):
            """apps/team/test_credits.py: the share is saved inside the transaction that records rosa's month, after
            her record is written, and waits there until the other request has counted the credits."""
            if threading.current_thread() is sharing[0]:
                in_the_share.set()
                carry_on.wait(timeout=10)
            return save(story, *args, **kwargs)

        def share():
            try:
                self.share_by_bookmarklet("pier-lights")
                shared.append(True)
            finally:
                connection.close()

        before = self.credits()
        with patch.object(MSharedStory, "save", save_slowly):
            sharing.append(threading.Thread(target=share))
            sharing[0].start()
            self.assertTrue(in_the_share.wait(timeout=10))
            while_sharing = self.credits()
            carry_on.set()
            sharing[0].join(timeout=10)

        self.assertEqual(shared, [True])
        self.assertEqual((before, while_sharing, self.credits()), (1_100, 1_100, 1_200))

    def test_credits_counted_while_a_first_read_commits_are_never_served_after_it(self):
        set_many = team_credits.cache.set_many
        read = []

        def rosa_reads_first(*args, **kwargs):
            """apps/team/test_credits.py: rosa's first read of the month commits, and retires the month's readers,
            after this count read the database and before it keeps what it read."""
            if not read:
                read.append(True)
                site_accounts(User.objects.get(pk=self.rosa.pk)).note_reading()
            return set_many(*args, **kwargs)

        with patch.object(team_credits.cache, "set_many", side_effect=rosa_reads_first):
            counted_while_she_read = self.credits()

        self.assertEqual(read, [True])
        self.assertEqual((counted_while_she_read, self.credits()), (1_100, 1_200))
