"""On an active team the team pays for X feeds as it pays for natural language classifiers (apps/team/x_feeds.py): a
teammate's X feeds and the X sites in the team's folders spend the owner's credits, and past them the owner's usage
billing, each fetch charged once for the whole team, and each teammate's share of what the team spent on feeds the
owner doesn't follow is kept under the owner's month without naming the feed. An account on no team pays for its own X
feeds as it always has (utils/twitter_fetcher.py, apps/analyzer/ai_credits.py)."""

import datetime
import uuid
from decimal import Decimal
from unittest.mock import MagicMock, call, patch

import redis
import stripe
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.analyzer import ai_credits
from apps.analyzer.test_ai_credits import DEC_10, at, isolate_ai_credits
from apps.profile.models import Profile
from apps.profile.tasks import ChargeAICreditOverage, EmailAICreditsPaused
from apps.reader import views as reader_views
from apps.reader.models import UserSubscription
from apps.rss_feeds import models as rss_feeds_models
from apps.rss_feeds.fake_redis import FakeRedis
from apps.rss_feeds.models import Feed
from apps.rss_feeds.test_x_api import (
    BASE_X_SETTINGS,
    _make_response,
    _sample_tweet,
    _sample_user_body,
)
from apps.social.models import MActivity
from apps.team import credits as team_credits
from apps.team import months, x_feeds
from apps.team.grants import deactivate_team
from apps.team.models import Team, TeamFolder, TeamMember, TeamMonthlyReader
from apps.team.sites import add_team_site
from apps.team.tests import TeamProMixin, utc_time
from utils import json_functions as json
from utils.twitter_fetcher import (
    TwitterFetcher,
    _load_feed_state,
    charge_x_feed_commit,
    commit_x_feed_state,
    preload_x_fetch_options,
)
from utils.x_api import XApiBudget, XApiClient

# apps/team/test_x_feeds.py: the ids these tests give accounts, sites and teams, a block no other test uses, since an X
# feed's state and its readers' credits are kept under them in the Redis the dev server and other test runs share.
FIRST_USER_ID, LAST_USER_ID = 966000, 966999
FIRST_FEED_ID, LAST_FEED_ID = 993066000, 993066999
FIRST_IDS = (("auth_user", FIRST_USER_ID), ("feeds", FIRST_FEED_ID), ("team_team", FIRST_USER_ID))
WRITTEN_REDIS_POOLS = ("REDIS_POOL", "REDIS_STORY_HASH_POOL", "REDIS_FEED_SUB_POOL", "REDIS_FEED_UPDATE_POOL")

# apps/team/test_x_feeds.py: a fetch's first page, ten posts at a credit each; its profile lookup is free
# (apps/analyzer/ai_credits.py X_POST_CREDITS).
FIRST_FETCH_CREDITS = 10 * 1


class XFeedsMixin(TeamProMixin):
    """TeamProMixin's comped team, whose owner holds Premium Pro's credits for everyone on it, with the X API
    configured and stood in for, and every credit counted under keys of the test's own."""

    def setUp(self):
        # apps/team/test_x_feeds.py: a sequence keeps its place through a test's rollback, so it goes back to where it
        # was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in FIRST_IDS:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        self.addCleanup(self.delete_written_state)
        x_settings = override_settings(**BASE_X_SETTINGS)
        x_settings.enable()
        self.addCleanup(x_settings.disable)
        super().setUp()
        isolate_ai_credits(self)
        self.paused_emails = self.patch(EmailAICreditsPaused, "delay")
        self.patch(ChargeAICreditOverage, "delay")
        clock = at(DEC_10)
        clock.__enter__()
        self.addCleanup(clock.__exit__, None, None, None)
        self.patch(reader_views, "validate_public_url")
        self.patch(rss_feeds_models, "validate_public_url")
        # apps/team/test_x_feeds.py: a site's fetch on being followed reaches the network, which no test here may.
        self.patch(Feed, "update", autospec=True, side_effect=lambda feed, **kwargs: feed)
        self.patch(Feed, "setup_feed_for_premium_subscribers")
        self.patch(Feed, "schedule_feed_fetch_immediately")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_written_state(self):
        ids = {str(written_id) for written_id in range(FIRST_USER_ID, LAST_USER_ID + 1)}
        ids |= {str(written_id) for written_id in range(FIRST_FEED_ID, LAST_FEED_ID + 1)}
        for pool in WRITTEN_REDIS_POOLS:
            r = redis.Redis(connection_pool=getattr(settings, pool))
            # apps/team/test_x_feeds.py: every key naming one of these ids after a colon, an X feed's state
            # (xapi:feed:<feed id>) among them.
            for key in r.scan_iter(match="*:9[0-9][0-9][0-9][0-9][0-9]*", count=1000):
                text = key.decode() if isinstance(key, bytes) else key
                if ids & set(text.split(":")):
                    r.delete(key)
        MActivity.objects(user_id__gte=FIRST_USER_ID, user_id__lte=LAST_USER_ID).delete()

    def billing(self, user, on=True, limit=None):
        """apps/team/test_x_feeds.py: user's usage billing on a card of theirs, as it is before any request reads it."""
        Profile.objects.filter(user=user).update(
            is_usage_billing=on, stripe_id="cus_%s" % user.username, usage_billing_limit=limit
        )

    def teammate(self, username, plan="premium", role=TeamMember.ROLE_MEMBER):
        """apps/team/test_x_feeds.py: an account on a plan of its own, paid well past this test, that joins the team."""
        user = self.outsider(username, plan)
        self.join(user)
        if role != TeamMember.ROLE_MEMBER:
            self.post(self.owner, "change_role", team_id=self.team.pk, user_id=user.pk, role=role)
        return user

    def outsider(self, username, plan="premium"):
        return self.reader(username, plan, premium_expire=self.now + self.days(200))

    def x_site(self, name):
        return Feed.objects.create(
            feed_address="https://x.com/%s" % name, feed_title="@%s on X" % name, fetched_once=False
        )

    def follow(self, user, *feeds, active=True):
        for feed in feeds:
            UserSubscription.objects.create(user=user, feed=feed, active=active)

    def fetched(self, feed, posts=10, lookups=1, requesting_user_id=None, charge_id=None):
        """apps/team/test_x_feeds.py: the charge for a fetch of feed once its stories are kept, as the feed fetcher
        makes it (utils/feed_fetcher.py charge_x_feed_commit). Returns {charged user id: microdollars}."""
        billing = {
            "posts": posts,
            "lookups": lookups,
            "requesting_user_id": requesting_user_id,
            "charge_id": charge_id or uuid.uuid4().hex,
        }
        return charge_x_feed_commit(feed.pk, {"billing": billing})

    def fetch(self, feed, user=None, posts=10):
        """apps/team/test_x_feeds.py: a fetch of feed with the X API stood in for (utils/x_api.py), a refresh user asks
        for or else a scheduled one, charged once its stories are kept as the feed fetcher charges it. Returns the HTTP
        status the fetch ended on and how many calls it made to X."""
        fake_redis = FakeRedis()
        client = XApiClient(budget=XApiBudget(r=fake_redis, now=datetime.datetime(2026, 12, 6, 12, 0)))
        username = feed.feed_address.rsplit("/", 1)[-1]
        tweets = [_sample_tweet(str(7000 + number)) for number in range(posts)]
        responses = [
            _make_response(200, _sample_user_body(username=username)),
            _make_response(200, {"data": tweets}),
        ]
        options = {"reader_requested": True, "requesting_user_id": user.pk} if user else {}
        with patch("utils.x_api.requests.get", side_effect=responses) as x_api:
            fetcher = TwitterFetcher(feed, options=options, client=client, r=fake_redis)
            fetched = fetcher.fetch()
        if fetched is None:
            return fetcher.http_error_status, x_api.call_count
        pending = dict(fetcher.pending_state_commit)
        self.assertTrue(commit_x_feed_state(feed.pk, pending, r=fake_redis))
        charge_x_feed_commit(feed.pk, pending)
        return 200, x_api.call_count

    def own_x(self, *users):
        """apps/team/test_x_feeds.py: this month's X credits counted on each account's own keys, by username."""
        return {
            user.username: ai_credits.state(Profile.objects.get(user=user))["x_feeds"]["used"]
            for user in users
        }

    def shown(self, user):
        """apps/team/test_x_feeds.py: the credits tab's answer to user (apps/profile/views.py usage_billing_history)."""
        return json.decode(self.client_for(user).get("/profile/usage_billing_history").content)

    def unmute(self, user, feed):
        return json.decode(
            self.client_for(user).post("/reader/set_feed_mute", {"feed_id": feed.pk, "mute": "false"}).content
        )

    def add_url(self, user, url, **data):
        return json.decode(
            self.client_for(user).post("/reader/add_url", dict(url=url, skip_fetch="true", **data)).content
        )


class Test_TeamPaysForXFeeds(XFeedsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.invoices = self.patch(stripe.Invoice, "list", return_value=MagicMock(data=[]))

    def test_a_teammate_follows_unmutes_and_refreshes_x_on_the_owners_usage_billing_and_the_owner_pays(self):
        self.billing(self.owner)
        member = self.teammate("member")

        added = self.add_url(member, "https://x.com/harborwire")
        feed = Feed.objects.get(feed_address="https://x.com/harborwire")
        self.client_for(member).post("/reader/set_feed_mute", {"feed_id": feed.pk, "mute": "true"})
        unmuted = self.unmute(member, feed)
        refreshed = self.fetch(feed, user=member)

        self.assertEqual((added["code"], unmuted["code"], refreshed), (1, 1, (200, 2)))
        self.assertTrue(UserSubscription.objects.get(user=member, feed=feed).active)
        self.assertEqual(self.own_x(self.owner, member), {"owner": FIRST_FETCH_CREDITS, "member": 0})

    def test_while_the_owners_usage_billing_is_off_a_teammate_is_refused_and_their_own_billing_never_pays(
        self,
    ):
        member = self.outsider("member")
        # apps/team/test_x_feeds.py: usage billing of their own, and an X feed they followed with it, from before
        # they joined.
        self.billing(member)
        feed = self.x_site("harborwire")
        self.follow(member, feed)
        muted = self.x_site("tidewire")
        self.follow(member, muted, active=False)
        self.join(member)

        added = self.add_url(member, "https://x.com/otherwire")
        unmuted = self.unmute(member, muted)
        refreshed = self.fetch(feed, user=member)
        scheduled = self.fetch(feed)
        charged = self.fetched(feed)

        self.assertEqual((added["code"], added["x_billing_reason"]), (-1, "team_billing_off"))
        self.assertNotIn("requires_usage_billing", added)
        for message in (added["message"], unmuted["message"]):
            self.assertIn("team's owner manages usage billing", message)
            self.assertNotIn("Turn on usage billing", message)
        self.assertFalse(Feed.objects.filter(feed_address="https://x.com/otherwire").exists())
        self.assertEqual(unmuted["code"], -1)
        self.assertFalse(UserSubscription.objects.get(user=member, feed=muted).active)
        # apps/team/test_x_feeds.py: neither a refresh they ask for nor the schedule reaches X for a feed nobody can
        # pay for, and nothing is charged to anyone.
        self.assertEqual((refreshed, scheduled, charged), ((403, 0), (403, 0), {}))
        self.assertEqual(self.own_x(self.owner, member), {"owner": 0, "member": 0})
        self.assertEqual(ai_credits.unbilled_millicents(Profile.objects.get(user=member)), 0)

    def test_one_fetch_for_the_owner_and_two_teammates_is_one_charge_listed_under_the_feed(self):
        self.billing(self.owner)
        alpha = self.teammate("alpha")
        bravo = self.teammate("bravo", role=TeamMember.ROLE_MANAGER)
        feed = self.x_site("harborwire")
        self.follow(self.owner, feed)
        self.follow(alpha, feed)
        self.follow(bravo, feed)

        charged = self.fetched(feed)
        credits = self.shown(self.owner)["usage_credits"]

        self.assertEqual(charged, {self.owner.pk: FIRST_FETCH_CREDITS * 10_000})
        self.assertEqual(self.own_x(self.owner, alpha, bravo), {"owner": 10, "alpha": 0, "bravo": 0})
        self.assertEqual(
            [(row["feed_id"], row["credits"]) for row in credits["x_feeds"]["feeds"]], [(feed.pk, 10)]
        )
        self.assertNotIn("teammates", credits["x_feeds"])

    @override_settings(X_API_PRICE_MULTIPLIER=1.0002)
    def test_a_feed_only_teammates_follow_is_split_between_their_shares_and_never_named_to_the_owner(self):
        # apps/team/test_x_feeds.py: a post costs a credit, 10,000 microdollars, whatever markup is set
        # (apps/analyzer/ai_credits.py x_charge_microdollars), so two split it evenly.
        self.billing(self.owner)
        alpha = self.teammate("alpha")
        bravo = self.teammate("bravo")
        both = self.x_site("privatewire")
        bravo_only = self.x_site("quietwire")
        self.follow(alpha, both)
        self.follow(bravo, both, bravo_only)

        charges = [self.fetched(both, posts=1, lookups=0), self.fetched(bravo_only, posts=1, lookups=0)]
        owner_sees = self.shown(self.owner)
        alpha_sees = self.shown(alpha)

        self.assertEqual(charges, [{self.owner.pk: 10_000}, {self.owner.pk: 10_000}])
        # apps/team/test_x_feeds.py: whole microdollars each, the remainder to the lowest user id.
        self.assertEqual(
            x_feeds.x_shares(self.owner.pk, "2026-12"), {alpha.pk: (5_000, 1), bravo.pk: (5_000 + 10_000, 1)}
        )
        credits = owner_sees["usage_credits"]
        self.assertEqual(credits["x_feeds"]["feeds"], [])
        self.assertEqual(
            credits["x_feeds"]["teammates"],
            [
                {"user_id": bravo.pk, "username": "bravo", "credits": 1.5, "usd": 0.015, "posts": 1},
                {"user_id": alpha.pk, "username": "alpha", "credits": 0.5, "usd": 0.005, "posts": 1},
            ],
        )
        self.assertEqual(credits["x_used"], 2)
        # apps/team/test_x_feeds.py: the payload of iOS and Android builds that count 1,000 credits to the cent carries
        # the same shares in its own unit, millicents.
        self.assertEqual(
            owner_sees["ai_credits"]["x_feeds"]["teammates"],
            [
                {"user_id": bravo.pk, "username": "bravo", "credits": 1_500, "usd": 0.015, "posts": 1},
                {"user_id": alpha.pk, "username": "alpha", "credits": 500, "usd": 0.005, "posts": 1},
            ],
        )
        answer = json.encode(owner_sees)
        for feed in (both, bravo_only):
            for detail in (feed.feed_title, feed.feed_address, str(feed.pk)):
                self.assertNotIn(detail, answer)
        # apps/team/test_x_feeds.py: a teammate's answer stays the team's totals, with no sites and no shares.
        self.assertEqual(alpha_sees["usage_credits"]["x_used"], 2)
        self.assertNotIn("feeds", alpha_sees["usage_credits"]["x_feeds"])
        self.assertNotIn("teammates", alpha_sees["usage_credits"]["x_feeds"])

    def test_a_charge_split_between_three_teammates_adds_up_to_exactly_what_the_owner_was_charged(self):
        self.billing(self.owner)
        teammates = [self.teammate(name) for name in ("alpha", "bravo", "charlie")]
        feed = self.x_site("threewire")
        for teammate in teammates:
            self.follow(teammate, feed)

        charged = self.fetched(feed, posts=1, lookups=0)[self.owner.pk]
        shares = x_feeds.x_shares(self.owner.pk, "2026-12")

        self.assertNotEqual(charged % len(teammates), 0, "a charge that three can't split evenly")
        self.assertEqual(sorted(shares), sorted(teammate.pk for teammate in teammates))
        micro = [share_micro for share_micro, _ in shares.values()]
        self.assertEqual(sum(micro), charged)
        self.assertLessEqual(max(micro) - min(micro), 1)
        self.assertEqual(sum(posts for _, posts in shares.values()), 1)

    def test_an_x_site_in_a_team_folder_is_charged_once_to_the_owner_and_listed_under_it_whoever_reads_it(
        self,
    ):
        self.billing(self.owner)
        alpha = self.teammate("alpha")
        bravo = self.teammate("bravo")
        feed = self.x_site("harborwire")
        folder = TeamFolder.objects.create(
            team=self.team, parent=TeamFolder.root_of(self.team), title="Wires"
        )
        seat = TeamMember.objects.get(team=self.team, user=alpha)
        self.assertIsNone(self.committed(add_team_site, seat, folder, feed))
        self.follow(bravo, feed)

        refreshed = self.fetch(feed, user=alpha)
        scheduled = self.fetched(feed)
        credits = self.shown(self.owner)["usage_credits"]

        self.assertEqual(refreshed, (200, 2))
        self.assertEqual(scheduled, {self.owner.pk: FIRST_FETCH_CREDITS * 10_000})
        self.assertEqual(
            [(row["feed_id"], row["credits"]) for row in credits["x_feeds"]["feeds"]],
            [(feed.pk, 2 * FIRST_FETCH_CREDITS)],
        )
        self.assertNotIn("teammates", credits["x_feeds"])
        self.assertEqual(self.own_x(alpha, bravo), {"alpha": 0, "bravo": 0})

    def test_a_retried_charge_is_never_charged_twice_on_a_team_or_off_one(self):
        self.billing(self.owner)
        alpha = self.teammate("alpha")
        bravo = self.teammate("bravo")
        outsider = self.outsider("outsider", "archive")
        self.billing(outsider)
        team_feed = self.x_site("harborwire")
        own_feed = self.x_site("tidewire")
        self.follow(alpha, team_feed)
        self.follow(bravo, team_feed)
        self.follow(outsider, own_feed)

        charges = [
            self.fetched(team_feed, charge_id="team-fetch"),
            self.fetched(team_feed, charge_id="team-fetch"),
            self.fetched(own_feed, charge_id="own-fetch"),
            self.fetched(own_feed, charge_id="own-fetch"),
        ]

        self.assertEqual(
            charges,
            [{self.owner.pk: 100_000}, {}, {outsider.pk: 100_000}, {}],
        )
        self.assertEqual(self.own_x(self.owner, outsider), {"owner": 10, "outsider": 10})

    def test_a_teammate_and_an_outsider_on_one_feed_are_each_charged_on_their_own_account(self):
        self.billing(self.owner)
        alpha = self.teammate("alpha")
        outsider = self.outsider("outsider", "archive")
        self.billing(outsider)
        feed = self.x_site("harborwire")
        self.follow(alpha, feed)
        self.follow(outsider, feed)

        bravo = self.teammate("bravo")

        charged = self.fetched(feed)
        # apps/team/test_x_feeds.py: a refresh a teammate who doesn't follow the feed asks for is theirs to share.
        refreshed = self.fetched(feed, requesting_user_id=bravo.pk)

        self.assertEqual(charged, {self.owner.pk: 100_000, outsider.pk: 100_000})
        self.assertEqual(refreshed, {self.owner.pk: 100_000, outsider.pk: 100_000})
        self.assertEqual(
            self.own_x(self.owner, alpha, bravo, outsider),
            {"owner": 20, "alpha": 0, "bravo": 0, "outsider": 20},
        )
        self.assertEqual(
            x_feeds.x_shares(self.owner.pk, "2026-12"), {alpha.pk: (150_000, 15), bravo.pk: (50_000, 5)}
        )
        self.assertEqual(
            [row["feed_id"] for row in self.shown(outsider)["usage_credits"]["x_feeds"]["feeds"]], [feed.pk]
        )

    def test_the_owners_limit_reached_by_a_teammates_feed_pauses_x_for_the_whole_team(self):
        # apps/team/test_x_feeds.py: the team's 1,000 credits, then a cent of usage billing past them.
        self.billing(self.owner, limit=Decimal("0.01"))
        alpha = self.teammate("alpha")
        bravo = self.teammate("bravo")
        feed = self.x_site("harborwire")
        own_feed = self.x_site("tidewire")
        self.follow(alpha, feed)
        self.follow(bravo, own_feed)

        first = self.fetched(feed, posts=1_002, lookups=0)
        after = [self.fetched(feed), self.fetched(own_feed)]
        added = self.add_url(bravo, "https://x.com/otherwire")
        refreshed = self.fetch(own_feed, user=bravo)
        owner_added = self.add_url(self.owner, "https://x.com/otherwire")

        self.assertEqual(first, {self.owner.pk: 1_002 * 10_000})
        self.assertEqual(after, [{}, {}])
        self.assertEqual(refreshed, (403, 0))
        self.assertEqual(self.paused_emails.call_args_list, [call(self.owner.pk, "limit")])
        self.assertEqual(
            (added["x_billing_reason"], owner_added["x_billing_reason"]), ("team_limit", "limit")
        )
        self.assertIn("$0.01 monthly limit its owner set", added["message"])
        self.assertNotIn("team", owner_added["message"])

    def test_a_seat_that_ends_pays_for_x_on_the_persons_own_billing_or_not_at_all(self):
        self.billing(self.owner)
        leaver = self.teammate("leaver")
        removed = self.teammate("removed")
        lapsed = self.teammate("lapsed")
        for user in (leaver, lapsed):
            self.billing(user)
        feeds = {user.username: self.x_site("%swire" % user.username) for user in (leaver, removed, lapsed)}
        for user in (leaver, removed, lapsed):
            self.follow(user, feeds[user.username])

        on_the_team = [self.fetched(feeds[name], lookups=0) for name in ("leaver", "removed", "lapsed")]
        self.leave(leaver)
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=removed.pk)
        off_the_team = [self.fetched(feeds[name], lookups=0) for name in ("leaver", "removed")]
        deactivate_team(Team.objects.get(pk=self.team.pk))
        lapsed_team = self.fetched(feeds["lapsed"], lookups=0)

        self.assertEqual(on_the_team, [{self.owner.pk: 100_000}] * 3)
        self.assertEqual(off_the_team, [{leaver.pk: 100_000}, {}])
        self.assertEqual(lapsed_team, {lapsed.pk: 100_000})
        # apps/team/test_x_feeds.py: what the team spent stays on the owner's month.
        self.assertEqual(
            self.own_x(self.owner, leaver, removed, lapsed),
            {"owner": 30, "leaver": 10, "removed": 0, "lapsed": 10},
        )

    def test_after_a_hand_over_x_charges_go_to_the_new_owners_month(self):
        self.billing(self.owner)
        heir = self.teammate("heir")
        self.billing(heir)
        member = self.teammate("member")
        feed = self.x_site("harborwire")
        self.follow(member, feed)

        before = self.fetched(feed, lookups=0)
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=heir.pk)
        self.post(heir, "accept_transfer", team_id=self.team.pk)
        after = self.fetched(feed, lookups=0)

        self.assertEqual((before, after), ({self.owner.pk: 100_000}, {heir.pk: 100_000}))
        self.assertEqual(self.own_x(self.owner, heir, member), {"owner": 10, "heir": 10, "member": 0})

    def test_turning_on_a_team_x_site_follows_the_teams_x_access(self):
        member = self.teammate("member")
        folder = TeamFolder.objects.create(
            team=self.team, parent=TeamFolder.root_of(self.team), title="Wires"
        )
        Team.bump_folders_version(self.team.pk)
        seat = TeamMember.objects.get(team=self.team, user=member)
        site = self.x_site("harborwire")
        added_site = self.x_site("tidewire")
        feed_state = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)

        def team_subscription(feed):
            return UserSubscription.objects.filter(user=self.owner, feed=feed).first()

        def muted_for_the_team(expires_at=None):
            UserSubscription.objects.filter(user=self.owner, feed=site).update(
                active=False, mute_expires_at=expires_at
            )

        def turned_on(billing_on):
            """Each way a teammate turns a muted team X site on, and adds one, with the owner's usage billing on or
            off: what each answered and whether the site is on for the team after it."""
            self.billing(self.owner, on=billing_on)
            results = {}
            muted_for_the_team()
            results["unmute"] = (self.unmute(member, site), team_subscription(site).active)
            muted_for_the_team()
            chooser = self.client_for(member).post("/reader/save_feed_chooser", {"approved_feeds": [site.pk]})
            results["chooser"] = (json.decode(chooser.content), team_subscription(site).active)
            muted_for_the_team(datetime.datetime.now() - datetime.timedelta(minutes=5))
            self.client_for(member).get("/reader/feeds")
            results["timed mute"] = team_subscription(site).active
            refusal = self.committed(add_team_site, seat, folder, added_site)
            results["add"] = (
                refusal,
                bool(team_subscription(added_site) and team_subscription(added_site).active),
            )
            return results

        self.billing(self.owner)
        self.assertIsNone(self.committed(add_team_site, seat, folder, site))
        off = turned_on(False)
        on = turned_on(True)

        sentence = "team's owner manages usage billing"
        self.assertEqual((off["unmute"][0]["code"], off["unmute"][1]), (-1, False))
        self.assertIn(sentence, off["unmute"][0]["message"])
        self.assertIn(sentence, off["chooser"][0]["message"])
        self.assertFalse(off["chooser"][1])
        self.assertFalse(off["timed mute"])
        self.assertEqual(off["add"], ("team_billing_off", False))
        self.assertEqual((on["unmute"][0]["code"], on["unmute"][1]), (1, True))
        self.assertTrue(on["chooser"][1])
        self.assertNotIn("message", on["chooser"][0])
        self.assertTrue(on["timed mute"])
        self.assertEqual(on["add"], (None, True))
        # apps/team/test_x_feeds.py: a site added to a team folder is enabled for scheduled fetches as a personal add
        # enables it (apps/reader/models.py add_subscription).
        self.assertTrue(_load_feed_state(feed_state, added_site.pk).get("enabled"))


class Test_XFeedsCostOnNoTeam(XFeedsMixin, TestCase):
    """apps/team/test_x_feeds.py: what an account on no team costs is what it cost before the team paid for X feeds.
    The numbers are those the code before it made, counted with this test."""

    def cost(self, run):
        """The queries and Redis commands run() makes, leaving out what every request writes about itself and the
        session list its client's sign in writes (apps/profile/session_index.py)."""
        commands = []

        def counting(original):
            def call(connection_self, *args, **options):
                key = args[1] if len(args) > 1 else b""
                key = key.decode() if isinstance(key, bytes) else str(key)
                if not key.startswith(("DB:", "ipr:", "usersessions:")):
                    commands.append(args[0])
                return original(connection_self, *args, **options)

            return call

        with patch.object(
            redis.Redis, "execute_command", counting(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", counting(redis.client.Pipeline.execute_command)
        ), CaptureQueriesContext(
            connection
        ) as queries:
            run()
        return len(queries.captured_queries), len(commands)

    def x_spender(self, username, plan):
        """apps/team/test_x_feeds.py: an account on no team with usage billing on, charged for one fetch of an X site
        it follows, 10 credits."""
        reader = self.outsider(username, plan)
        self.billing(reader)
        feed = self.x_site(username)
        self.follow(reader, feed)
        self.fetched(feed)
        return reader

    def scrape(self):
        """apps/team/test_x_feeds.py: the queries one scrape of the X metrics makes
        (apps/monitor/views/newsblur_x_api.py), with no team's readers in the cache (apps/team/credits.py), as once
        they run out, and what it reports readers spent on X this month."""
        team_credits.cache.clear()
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get("/monitor/x-api")
        figures = {}
        for line in response.content.decode().splitlines():
            for metric in ("users_spending_x_month", "billed_x_cents", "billed_x_overage_cents"):
                prefix = 'x_api{metric="%s"} ' % metric
                if line.strip().startswith(prefix):
                    figures[metric] = line.strip()[len(prefix) :]
        return len(queries.captured_queries), figures

    def test_the_x_metrics_scrape_asks_for_the_teams_of_however_many_premium_pro_accounts_at_once(self):
        costs = {}
        for username in ("archive1", "archive2"):
            self.x_spender(username, "archive")
        costs["no pro"] = self.scrape()

        # apps/team/test_x_feeds.py: twelve people active on the team this month, its owner and eleven with a reader
        # row, so it holds 1,200 credits (apps/team/credits.py active_people), more than Premium Pro's 1,000.
        for number in range(11):
            TeamMonthlyReader.objects.create(
                team=self.team,
                user_id=LAST_USER_ID - number,
                username="reader%s" % number,
                span_start=months.as_datetime(utc_time(2026, 12, 1)),
                first_read_date=months.as_datetime(utc_time(2026, 12, 2, 12)),
            )
        self.billing(self.owner)
        mate = self.teammate("mate")
        self.billing(mate)
        owners_feed = self.x_site("ownerwire")
        mates_feed = self.x_site("matewire")
        self.follow(self.owner, owners_feed)
        self.follow(mate, mates_feed)
        self.fetched(owners_feed, posts=765)
        self.fetched(mates_feed, posts=765)
        for number in range(2):
            self.x_spender("pro%s" % number, "pro")
        costs["two pro on no team"] = self.scrape()
        for number in range(2, 6):
            self.x_spender("pro%s" % number, "pro")
        costs["six pro on no team"] = self.scrape()

        # apps/team/test_x_feeds.py: (queries, figures). Past its own two queries, for the accounts with usage billing
        # and their X sites, the scrape asks for the seats of all its Premium Pro accounts in one query
        # (apps/team/x_feeds.py x_payers), the owner and the teammate with usage billing of their own among them, and
        # for the team's people once, for its owner. Both of the team's fetches, 765 credits each, are counted once,
        # under the owner, 330 credits past the team's 1,200. Each account on no team spent 10 credits, inside its
        # plan's.
        self.maxDiff = None
        self.assertEqual(
            costs,
            {
                "no pro": (
                    2,
                    {
                        "users_spending_x_month": "2",
                        "billed_x_cents": "20.00",
                        "billed_x_overage_cents": "0.00",
                    },
                ),
                "two pro on no team": (
                    2 + 2,
                    {
                        "users_spending_x_month": "5",
                        "billed_x_cents": "1570.00",
                        "billed_x_overage_cents": "330.00",
                    },
                ),
                "six pro on no team": (
                    2 + 2,
                    {
                        "users_spending_x_month": "9",
                        "billed_x_cents": "1610.00",
                        "billed_x_overage_cents": "330.00",
                    },
                ),
            },
        )

    def test_a_fetch_of_an_x_feed_no_teammate_follows_costs_what_it_did(self):
        archive_feed = self.x_site("archivewire")
        pro_feed = self.x_site("prowire")
        for username in ("archive1", "archive2"):
            reader = self.outsider(username, "archive")
            self.billing(reader)
            self.follow(reader, archive_feed)
        billed_pro = self.outsider("billedpro", "pro")
        self.billing(billed_pro)
        self.follow(billed_pro, pro_feed)
        self.follow(self.outsider("unbilledpro", "pro"), pro_feed)

        costs = {
            "preload, archive": self.cost(lambda: preload_x_fetch_options(archive_feed, {})),
            "charge, archive": self.cost(lambda: self.fetched(archive_feed)),
            "preload, pro": self.cost(lambda: preload_x_fetch_options(pro_feed, {})),
            "charge, pro": self.cost(lambda: self.fetched(pro_feed)),
        }

        # apps/team/test_x_feeds.py: (queries, Redis commands). A feed a Premium Pro account follows makes one query
        # for who of its followers holds a seat (apps/team/x_feeds.py x_payers), where each billed Pro follower was
        # asked for their team one at a time before. Each account charged also costs the two Redis commands that add
        # it to the month's X spenders (apps/analyzer/ai_credits.py spend_x, _x_spenders_key).
        self.assertEqual(
            costs,
            {
                "preload, archive": (1, 2),
                "charge, archive": (3, 30),
                "preload, pro": (2, 1),
                "charge, pro": (4, 15),
            },
        )

    def test_an_account_on_no_team_is_asked_about_x_with_what_it_cost_before(self):
        costs = {}
        for name, plan, billed in (
            ("archivebilled", "archive", True),
            ("archiveunbilled", "archive", False),
            ("probilled", "pro", True),
            ("prounbilled", "pro", False),
        ):
            reader = self.outsider(name, plan)
            if billed:
                self.billing(reader)
            feed = self.x_site(name)
            self.follow(reader, feed, active=False)
            costs[name + " unmute"] = self.cost(lambda: self.unmute(reader, feed))
            if not billed:
                costs[name + " add"] = self.cost(lambda: self.add_url(reader, "https://x.com/otherwire"))

        # apps/team/test_x_feeds.py: (queries, Redis commands). A Premium Pro account without usage billing of its own
        # is asked for its team once (apps/profile/models.py Profile.credits_team, the lookup every Pro account makes
        # for its credits), since a seat would let it follow X on the team's usage billing. A Pro account with usage
        # billing made that lookup for its month's credits already.
        self.assertEqual(
            costs,
            {
                "archivebilled unmute": (22, 35),
                "archiveunbilled unmute": (10, 10),
                "archiveunbilled add": (4, 10),
                "probilled unmute": (25, 35),
                "prounbilled unmute": (12 + 1, 10),
                "prounbilled add": (4 + 1, 10),
            },
        )
