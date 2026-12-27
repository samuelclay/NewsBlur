"""Team sites read through the team owner's account (apps/team/accounts.py). A teammate's feed lists and counts hold
the owner's subscriptions to the team sites they can see and nothing else of the owner's, their own copy of a team
site rests while it is one, and teammates' visits keep the owner's team sites counted and fetched."""

import datetime
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache.backends.locmem import LocMemCache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, UserSubscription
from apps.rss_feeds.models import Feed, MFeedIcon
from apps.team.accounts import site_accounts
from apps.team.models import TeamMember
from apps.team.sites import remove_team_site
from apps.team.tasks import TeamOwnerSeen
from apps.team.test_folder_callers import CITY_HALL, FIRST_FEED_ID, TeamFolderCallersMixin
from apps.team.test_folders import RECEIPTS

# apps/team/test_accounts.py: what marks the one query that reads a seat (apps/team/folders.py active_seat), which
# joins the team's owner.
SEAT_QUERY = 'ON ("team_team"."owner_id" = "auth_user"."id")'


class SiteAccountsMixin(TeamFolderCallersMixin):
    """apps/team/test_accounts.py: Harbor Dispatch as TeamFolderCallersMixin makes it, with City Hall (city) and
    harbor held on the owner's account, one unread story counted on each, and the owner's own Desk (weather). Every
    count starts settled, so a feed list counts again only what a test marks."""

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: MFeedIcon.objects(feed_id__gte=FIRST_FEED_ID).delete())
        UserSubscription.objects.update(needs_unread_recalc=False)

    def row(self, user, feed):
        return UserSubscription.objects.get(user=user, feed=feed)

    def listed(self, response):
        """{feed_id: entry} of the feeds in a feed list or count response."""
        return {int(feed_id): feed for feed_id, feed in response["feeds"].items()}

    def flat_list(self, user, **params):
        return self.reader_get(user, "feeds", flat="true", **params)

    def counts(self, user, **data):
        return self.listed(self.reader_post(user, "refresh_feeds", **data))

    def seat_of(self, user):
        return TeamMember.objects.get(team=self.team, user=user)


class Test_SiteAccountsFeedList(SiteAccountsMixin, TestCase):
    def test_a_teammate_who_follows_nothing_sees_the_team_sites_as_the_owner_keeps_them_in_both_feed_lists(
        self,
    ):
        tide = self.site("tide")
        self.add_sites(self.city_hall, tide)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            user_title="Harbor Desk", unread_count_neutral=3, unread_count_positive=2
        )
        UserSubscription.objects.filter(user=self.owner, feed=self.city).update(active=False)
        UserSubscription.objects.filter(user=self.owner, feed=tide).update(
            active=False,
            needs_unread_recalc=False,
            mute_expires_at=datetime.datetime.now() - datetime.timedelta(hours=1),
        )

        nested = self.feed_list(self.rosa)

        feeds = self.listed(nested)
        self.assertEqual(set(feeds), {self.harbor.pk, self.city.pk, tide.pk})
        self.assertEqual(
            (feeds[self.harbor.pk]["feed_title"], feeds[self.harbor.pk]["nt"], feeds[self.harbor.pk]["ps"]),
            ("Harbor Desk", 3, 2),
        )
        self.assertFalse(feeds[self.city.pk]["active"])
        # apps/team/test_accounts.py: the team's timed mute ran out, and the first teammate's load ends it for all.
        self.assertTrue(feeds[tide.pk]["active"])
        self.assertTrue(self.row(self.owner, tide).active)
        self.assertIsNone(nested["categories"])

        flat = self.flat_list(self.rosa, include_inactive="true")

        self.assertEqual(set(self.listed(flat)), {self.harbor.pk, tide.pk})
        self.assertEqual(set(map(int, flat["inactive_feeds"])), {self.city.pk})
        self.assertEqual(flat["flat_folders"]["Harbor Dispatch"], [self.harbor.pk])
        self.assertEqual(flat["flat_folders"][CITY_HALL], [tide.pk])
        self.assertEqual(flat["flat_folders_with_inactive"][CITY_HALL], [self.city.pk, tide.pk])
        self.assertIsNone(flat["categories"])

    def mute_until_an_hour_ago(self, user, feed):
        UserSubscription.objects.filter(user=user, feed=feed).update(
            active=False,
            needs_unread_recalc=False,
            mute_expires_at=datetime.datetime.now() - datetime.timedelta(hours=1),
        )

    def test_a_timed_mute_that_runs_out_on_a_flat_feed_list_is_listed_only_with_the_active_sites(self):
        tide, own = self.site("tide"), self.site("own")
        self.add_sites(self.city_hall, tide)
        self.own_folders(self.rosa, [{"Mine": [own.pk]}])
        self.mute_until_an_hour_ago(self.owner, tide)
        self.mute_until_an_hour_ago(self.rosa, own)

        flat = self.flat_list(self.rosa, include_inactive="true")

        self.assertEqual(set(self.listed(flat)), {self.harbor.pk, self.city.pk, tide.pk, own.pk})
        self.assertEqual(flat["inactive_feeds"], {})
        self.assertTrue(self.row(self.owner, tide).active)
        self.assertTrue(self.row(self.rosa, own).active)

    def test_the_teams_timed_mutes_run_out_for_a_teammate_with_folders_and_no_active_site_of_their_own(self):
        tide = self.site("tide")
        self.add_sites(self.city_hall, tide)
        self.mute_until_an_hour_ago(self.owner, tide)
        self.own_folders(self.rosa, [{"Mine": []}])

        flat = self.flat_list(self.rosa)

        self.assertEqual(set(self.listed(flat)), {self.harbor.pk, self.city.pk, tide.pk})
        self.assertEqual(flat["flat_folders"][CITY_HALL], [self.city.pk, tide.pk])
        self.assertTrue(self.row(self.owner, tide).active)

    def test_a_site_in_a_folder_hidden_from_a_teammate_reaches_them_through_no_feed_list_or_count(self):
        rival = self.site("rival")
        self.team_folder("Competitors", audience=[self.marta], feeds=[rival])
        UserSubscription.objects.filter(user=self.owner, feed=rival).update(
            unread_count_neutral=5, needs_unread_recalc=True
        )
        own = self.site("own")
        self.follow(self.rosa, own, self.harbor)
        for feed in (self.harbor, self.city, rival):
            MFeedIcon(feed_id=feed.pk, data="icon-%s" % feed.pk).save()
        self.patch(Feed, "update", autospec=True, side_effect=lambda feed, **kwargs: feed)

        nested, flat = self.both_feed_lists(self.rosa)
        favicons = self.reader_get(self.rosa, "favicons")
        self.assertEqual(
            self.client_for(self.rosa).get("/reader/refresh_feed/%s" % rival.pk).status_code, 200
        )

        for response in (nested, flat):
            self.assertEqual(set(self.listed(response)), {own.pk, self.harbor.pk, self.city.pk})
        self.assertNotIn(
            rival.pk, [feed_id for feed_ids in flat["flat_folders"].values() for feed_id in feed_ids]
        )
        self.assertEqual(set(self.counts(self.rosa)), {own.pk, self.harbor.pk, self.city.pk})
        self.assertEqual(self.counts(self.rosa, feed_id=[rival.pk]), {})
        self.assertEqual(self.reader_get(self.rosa, "feed_unread_count", feed_id=rival.pk)["feeds"], {})
        self.assertEqual(
            {int(feed_id) for feed_id in favicons if feed_id.isdigit()}, {self.harbor.pk, self.city.pk}
        )
        self.assertTrue(self.row(self.owner, rival).needs_unread_recalc)
        dashboard = self.client_for(self.rosa).get("/")
        self.assertEqual(dashboard.context["feed_count"], 3)
        # apps/team/test_accounts.py: marta is in the folder's audience.
        self.assertIn(rival.pk, self.listed(self.feed_list(self.marta)))

    def test_a_teammates_own_copy_of_a_team_site_rests_while_it_is_one_and_comes_back_with_its_own_state(
        self,
    ):
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk, self.city.pk]}])
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(user_title="My Harbor")
        UserSubscription.objects.filter(user=self.rosa, feed=self.city).update(user_title="My City")
        UserSubscription.objects.filter(user=self.rosa).update(
            unread_count_neutral=7, needs_unread_recalc=True
        )

        nested, flat = self.both_feed_lists(self.rosa)
        counted = self.counts(self.rosa)

        for feeds in (self.listed(nested), self.listed(flat), counted):
            self.assertEqual(
                {feed_id: feed["nt"] for feed_id, feed in feeds.items()}, {self.harbor.pk: 1, self.city.pk: 1}
            )
        self.assertEqual(self.listed(nested)[self.harbor.pk]["feed_title"], "harbor")
        self.assertEqual(flat["flat_folders"]["Mine"], [self.harbor.pk, self.city.pk])
        # apps/team/test_accounts.py: her own rows were left as they were, unread recount and all.
        for feed in (self.harbor, self.city):
            row = self.row(self.rosa, feed)
            self.assertEqual((row.unread_count_neutral, row.needs_unread_recalc), (7, True))

        UserSubscription.objects.filter(user=self.rosa).update(needs_unread_recalc=False)
        self.assertIsNone(remove_team_site(self.seat_of(self.owner), None, self.harbor))

        harbor = self.listed(self.feed_list(self.rosa))[self.harbor.pk]
        self.assertEqual((harbor["feed_title"], harbor["nt"]), ("My Harbor", 7))

        self.leave(self.rosa)

        # apps/team/test_accounts.py: leaving counts her copy afresh from her own reading (apps/team/lifecycle.py
        # seat_ended), and city has no story she hasn't read.
        city = self.listed(self.feed_list(self.rosa))[self.city.pk]
        self.assertEqual((city["feed_title"], city["nt"]), ("My City", 0))

    def test_a_removed_seat_or_a_lapsed_team_serves_nothing_of_the_owners_on_the_next_request(self):
        # apps/team/test_accounts.py: kofi and lena pay for Premium Pro on their own and keep it once their seat or
        # the team ends, so only the seat and the team's status keep the owner's sites away.
        kofi = self.reader("kofi", "pro", premium_expire=self.now + self.days(30))
        lena = self.reader("lena", "pro", premium_expire=self.now + self.days(30))
        for user in (kofi, lena):
            self.join(user)
            self.assertEqual(set(self.listed(self.feed_list(user))), {self.harbor.pk, self.city.pk})

        self.assertEqual(
            self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=kofi.pk)["code"], 1
        )

        self.assertEqual(self.plan_of(kofi), "pro")
        self.assertEqual(self.listed(self.flat_list(kofi)), {})
        self.assertEqual(self.counts(kofi, feed_id=[self.harbor.pk]), {})

        self.lapse(self.owner)

        self.assertEqual(self.plan_of(lena), "pro")
        self.assertEqual(self.listed(self.flat_list(lena)), {})
        self.assertEqual(self.counts(lena), {})
        self.assertEqual(self.reader_get(lena, "feed_unread_count", feed_id=self.city.pk)["feeds"], {})

    def test_team_site_readers_are_everyone_who_shares_its_read_state_through_any_folder(self):
        scoop = self.site("scoop")
        self.team_folder("Wire", audience=[self.rosa], feeds=[scoop])
        self.team_folder("Competitors", audience=[self.marta], feeds=[scoop])
        self.team_folder("Briefs", read_mode=RECEIPTS, feeds=[scoop])
        everyone = sorted([self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk])

        for response in self.both_feed_lists(self.rosa):
            readers = response["team_site_readers"]
            self.assertEqual(readers[str(scoop.pk)], sorted([self.owner.pk, self.marta.pk, self.rosa.pk]))
            self.assertEqual(readers[str(self.harbor.pk)], everyone)
        # apps/team/test_accounts.py: tomas sees scoop only in a read receipts folder, so his read state of it is his.
        tomas = self.feed_list(self.tomas)
        self.assertEqual(tomas["team_sites"][str(scoop.pk)], RECEIPTS)
        self.assertNotIn(str(scoop.pk), tomas["team_site_readers"])


class Test_SiteAccountsCounts(SiteAccountsMixin, TestCase):
    def test_the_owners_stale_counts_are_counted_again_when_a_teammate_lists_them_however_long_the_owner_is_away(
        self,
    ):
        self.story(self.harbor, "Storm")
        # apps/team/test_accounts.py: the owner keeps 30 days of unread stories and was last seen twice that ago.
        Profile.objects.filter(user=self.owner).update(
            days_of_unread=30, last_seen_on=datetime.datetime.now() - datetime.timedelta(days=60)
        )

        for name, listing in (
            ("feeds", lambda: self.listed(self.feed_list(self.rosa))),
            ("flat", lambda: self.listed(self.flat_list(self.rosa))),
            ("refresh_feeds", lambda: self.counts(self.rosa)),
            (
                "feed_unread_count",
                lambda: self.listed(self.reader_get(self.rosa, "feed_unread_count", feed_id=self.harbor.pk)),
            ),
        ):
            UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
                unread_count_neutral=0, needs_unread_recalc=True
            )
            with self.subTest(listing=name):
                self.assertEqual(listing()[self.harbor.pk]["nt"], 1)
                row = self.row(self.owner, self.harbor)
                self.assertEqual((row.unread_count_neutral, row.needs_unread_recalc), (1, False))

        # apps/team/test_accounts.py: a count older than the owner's window is counted again, however long rosa's
        # own window is.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            unread_count_neutral=5, unread_count_updated=datetime.datetime.now() - datetime.timedelta(days=40)
        )
        self.assertEqual(self.counts(self.rosa)[self.harbor.pk]["nt"], 1)

    def test_a_request_looks_a_seat_up_once_and_a_recount_reads_the_folders_once(self):
        Profile.objects.filter(user=self.owner).update(has_scoped_classifiers=True)
        self.train_folder(self.owner, CITY_HALL, "budget")
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, CITY_HALL, 14)
        self.story(self.city, "Budget hearing")
        team_sites = UserSubscription.objects.filter(user=self.owner, feed__in=[self.city, self.harbor])

        def queries(user):
            team_sites.update(needs_unread_recalc=True)
            client = self.client_for(User.objects.get(pk=user.pk))
            with CaptureQueriesContext(connection) as captured:
                self.assertEqual(client.get("/reader/feeds").status_code, 200)
            self.assertFalse(team_sites.filter(needs_unread_recalc=True).exists())
            return [query["sql"] for query in captured.captured_queries]

        owner = queries(self.owner)
        self.assertEqual(len([query for query in owner if SEAT_QUERY in query]), 1)
        # apps/team/test_accounts.py: the feed list reads the owner's folders once itself, and recounting city and
        # harbor, the owner's team sites, reads them once each.
        self.assertEqual(
            len([query for query in owner if 'FROM "reader_usersubscriptionfolders"' in query]), 3
        )
        # apps/team/test_accounts.py: rosa's seat, then the owner's for counting their sites as them, once for both.
        rosa = queries(self.rosa)
        self.assertEqual(len([query for query in rosa if SEAT_QUERY in query]), 2)


class Test_SiteAccountsAccess(SiteAccountsMixin, TestCase):
    """The rule itself, for what reads and marks stories will ask of it: which account serves each site, and who
    hears of a change to it."""

    def test_only_the_team_sites_a_teammate_sees_are_served_by_the_owner_and_changes_reach_who_shares_them(
        self,
    ):
        scoop, rival, own = self.site("scoop"), self.site("rival"), self.site("own")
        self.team_folder("Wire", audience=[self.rosa], feeds=[scoop])
        self.team_folder("Competitors", audience=[self.marta], feeds=[scoop, rival])
        self.team_folder("Briefs", read_mode=RECEIPTS, feeds=[scoop])
        self.follow(self.rosa, own, rival)
        self.follow(self.owner, own)
        rosa = site_accounts(User.objects.get(pk=self.rosa.pk))
        tomas = site_accounts(User.objects.get(pk=self.tomas.pk))

        self.assertEqual(rosa.subscription(scoop).user_id, self.owner.pk)
        self.assertEqual(rosa.subscription(rival).user_id, self.rosa.pk)
        self.assertEqual(rosa.subscription(own).user_id, self.rosa.pk)
        self.assertIsNone(tomas.subscription(rival))
        self.assertEqual((rosa.read_user_id(scoop.pk), rosa.state_user_id(scoop.pk)), (self.owner.pk,) * 2)
        self.assertEqual(
            (tomas.read_user_id(scoop.pk), tomas.state_user_id(scoop.pk)), (self.tomas.pk, self.owner.pk)
        )
        self.assertEqual(
            rosa.split(["%s:a" % scoop.pk, "%s:b" % rival.pk, "%s:c" % own.pk]),
            {self.owner.pk: ["%s:a" % scoop.pk], self.rosa.pk: ["%s:b" % rival.pk, "%s:c" % own.pk]},
        )
        self.assertEqual(rosa.read_channels([scoop.pk]), ["marta", "owner", "rosa"])
        self.assertEqual(rosa.state_channels([scoop.pk]), ["marta", "owner", "rosa", "tomas"])
        self.assertEqual(rosa.read_channels([rival.pk, own.pk]), ["rosa"])
        self.assertEqual(tomas.read_channels([scoop.pk]), ["tomas"])


class Test_SiteAccountsOwnersActivity(SiteAccountsMixin, TestCase):
    def test_a_teammate_coming_back_counts_as_the_owners_visit_at_most_once_an_hour(self):
        premium = self.reader("premium", "premium", premium_expire=self.now + self.days(30))
        two_hours_ago = datetime.datetime.utcnow() - datetime.timedelta(hours=2)
        Profile.objects.filter(user__in=[premium, self.rosa]).update(last_seen_on=two_hours_ago)
        for user in (premium, self.rosa):
            self.feed_list(user)
        self.assertEqual([call.kwargs["user_id"] for call in self.owner_seen.call_args_list], [self.rosa.pk])

        r = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        a_month_ago = datetime.datetime.utcnow() - datetime.timedelta(days=30)
        Profile.objects.filter(user=self.owner).update(last_seen_on=a_month_ago)

        TeamOwnerSeen(user_id=self.rosa.pk)

        last_seen_on = Profile.objects.get(user=self.owner).last_seen_on
        self.assertGreater(last_seen_on, datetime.datetime.utcnow() - datetime.timedelta(minutes=1))
        self.assertEqual(r.zscore("s:%s" % self.harbor.pk, self.owner.pk), int(last_seen_on.strftime("%s")))

        r.zadd("s:%s" % self.harbor.pk, {self.owner.pk: 0})
        TeamOwnerSeen(user_id=self.tomas.pk)

        self.assertEqual(Profile.objects.get(user=self.owner).last_seen_on, last_seen_on)
        self.assertEqual(r.zscore("s:%s" % self.harbor.pk, self.owner.pk), 0)


@override_settings(AI_CREDITS_USAGE_BILLING=False, STRIPE_PRICE_TEXT_CLASSIFICATION="")
class Test_SiteAccountsCost(SiteAccountsMixin, TestCase):
    """The feed lists and refresh_feeds run for every account many times a day, and almost none is on a team. The
    counts on the commit before team sites were read through the owner, with this setup: SQL queries, Redis commands
    (but for the request profiler's own, whose number follows how long the request's queries took) and cache reads.

    - Premium: feed list 29, 13, 2; flat feed list 29, 13, 2; refresh_feeds 6, 13, 2.
    - Premium Pro on no team: 32, 13, 2; 32, 13, 2; 6, 13, 2.
    - A teammate following two sites of their own, on a team with two sites: 33, 13, 3; 33, 13, 3; 6, 13, 2.

    Since then a Pro account's refresh_feeds looks its team up, the one lookup its feed list makes. A teammate pays
    that lookup and one cache read in each, and one query for the owner's subscriptions wherever the request lists
    subscriptions, twice in refresh_feeds. The team's two sites are now in the teammate's feed lists, where each adds
    the one query every listed site makes for its similar sites (Feed.canonical). A teammate's feed list also reads how
    the team opens its sites and folders (apps/team/view_settings.py), one query, and their count of the team's saves
    kept from the last feed list with the version it was counted at (apps/team/saves.py team_counts), one read of two
    keys, one command on the Redis cache, which this test's cache counts as a read of each. And the credits it shows,
    the owner's, which grow with who read in this UTC month and the one before (apps/team/credits.py), one more read
    of four keys: each month's readers and the version they are kept at.

    The rate limiter has since come to count a request and check its limit in one step (utils/ratelimit.py), which on
    this test's cache is one read fewer for every account in each of the three requests. Live team presence
    (apps/team/presence.py) adds one Redis HGETALL for teammates on feeds and flat."""

    COSTS = {
        "premium": {"feeds": (15, 13, 1), "flat": (15, 13, 1), "refresh": (6, 13, 1)},
        "pro": {"feeds": (18, 13, 1), "flat": (18, 13, 1), "refresh": (7, 13, 1)},
        "teammate": {"feeds": (23, 14, 8), "flat": (22, 14, 8), "refresh": (9, 13, 2)},
    }

    def measure(self, user, method, path, data):
        """(SQL queries, Redis commands, cache reads) of one request, and how many of the queries read a seat."""
        client = self.client_for(User.objects.get(pk=user.pk))
        counted = {"redis": 0, "cache": 0}

        def counting(original, kind):
            def call(*args, **kwargs):
                # apps/team/test_accounts.py: the request profiler's time per database is written only when the time
                # it measured rounds above zero (apps/profile/middleware.py _save_times), so it is left uncounted,
                # as apps/team/test_reading.py leaves it.
                if not (kind == "redis" and len(args) > 2 and str(args[2]).startswith("DB:")):
                    counted[kind] += 1
                return original(*args, **kwargs)

            return call

        with patch.object(
            redis.Redis, "execute_command", counting(redis.Redis.execute_command, "redis")
        ), patch.object(
            redis.client.Pipeline, "execute_command", counting(redis.client.Pipeline.execute_command, "redis")
        ), patch.object(
            LocMemCache, "get", counting(LocMemCache.get, "cache")
        ), CaptureQueriesContext(
            connection
        ) as queries:
            response = getattr(client, method)(path, data)
        self.assertEqual(response.status_code, 200)
        sql = [query["sql"] for query in queries.captured_queries]
        seats = len([query for query in sql if SEAT_QUERY in query])
        return (len(sql), counted["redis"], counted["cache"]), seats

    def test_no_account_pays_more_than_its_seat_lookup_and_a_teammate_one_query_for_the_owners_rows(self):
        premium = self.reader("premium", "premium", premium_expire=self.now + self.days(30))
        pro = self.reader("pro", "pro", premium_expire=self.now + self.days(30))
        folders = [self.site("own-a").pk, {"Local": [self.site("own-b").pk]}]
        for user in (premium, pro, self.rosa):
            self.own_folders(user, folders)
        UserSubscription.objects.update(needs_unread_recalc=False)

        for name, user in (("premium", premium), ("pro", pro), ("teammate", self.rosa)):
            for request, method, path, data in (
                ("feeds", "get", "/reader/feeds", {"flat": "false"}),
                ("flat", "get", "/reader/feeds", {"flat": "true"}),
                ("refresh", "post", "/reader/refresh_feeds", {}),
            ):
                # apps/team/test_accounts.py: the first request fills the team folders' cache.
                self.measure(user, method, path, data)
                counts, seats = self.measure(user, method, path, data)
                with self.subTest(account=name, request=request):
                    self.assertEqual(counts, self.COSTS[name][request])
                    self.assertEqual(seats, 0 if name == "premium" else 1)
