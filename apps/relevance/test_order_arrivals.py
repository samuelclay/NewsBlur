"""The relevance order beyond a folder's first opening (apps/relevance/order.py): one site in relevance order, new
stories fetched by hash joining the open list at the top of their tier, the background ranking of the stories an
opening couldn't rank, a person's first opening of the day, and the measuring command's view of a list's order."""

import datetime
import io
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase

from apps.analyzer.models import MClassifierText
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.relevance import order
from apps.relevance.models import (
    RELEVANCE_ACCOUNTS_KEY,
    MRelevanceProfile,
    opened_key,
    ranking_lease_key,
    scored_sites_key,
    scores_key,
    snapshot_key,
    snapshots_key,
)
from apps.relevance.test_order import OrderMixin
from apps.search.models import MUserSearch

# apps/relevance/test_order_arrivals.py: each class's own block of account, site and team ids.
SITE_IDS = (("auth_user", 914700), ("feeds", 991004700), ("team_team", 914700))
ARRIVAL_IDS = (("auth_user", 914800), ("feeds", 991004800), ("team_team", 914800))
BACKGROUND_IDS = (("auth_user", 914900), ("feeds", 991004900), ("team_team", 914900))
MEASURE_IDS = (("auth_user", 914950), ("feeds", 991004950), ("team_team", 914950))


class Test_RelevanceSingleSite(OrderMixin, TestCase):
    first_ids = SITE_IDS

    def site_pages(self, user, feed, **params):
        """Every page of one site in relevance order, following each page's cursor."""
        path = "feed/%s" % feed.pk
        answers = [self.reader_get(user, path, order="relevance", **params)]
        while answers[-1].get("relevance_cursor"):
            self.assertLess(len(answers), 20)
            answers.append(
                self.reader_get(
                    user,
                    path,
                    order="relevance",
                    relevance_snapshot=answers[0]["relevance_snapshot"],
                    relevance_cursor=answers[-1]["relevance_cursor"],
                    **params,
                )
            )
        return answers

    def test_one_site_pages_in_relevance_order_with_nothing_hidden_and_its_read_stories_when_all_are_asked(
        self,
    ):
        user, site = self.solo["archive"]
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        self.train_title(user, site, "gossip", -2)
        stories = {
            title: self.story(site, title, days_ago=days)
            for title, days in (
                ("Gala one", 1),
                ("Plain one", 1.5),
                ("Crime one", 2),
                ("Gala two", 3),
                ("Gossip", 4),
            )
        }

        unread = self.site_pages(user, site, read_filter="unread", limit=2, include_hidden="false")
        self.assertEqual(
            self.listed(unread),
            [("Gala one", 2), ("Gala two", 2), ("Plain one", 0), ("Crime one", -2), ("Gossip", -2)],
        )
        self.assertEqual([len(answer["stories"]) for answer in unread], [2, 2, 1])
        for answer in unread:
            self.assertEqual(answer["order"], "relevance")
            self.assertEqual(answer["hidden_stories_removed"], 0)
            self.assertEqual(answer["relevance_counts"], {"2": 2, "1": 0, "0": 1, "-1": 0, "-2": 2})
            self.assertEqual(answer["relevance_hidden"], 2)

        self.mark_read(user, stories["Plain one"])
        every = self.site_pages(user, site, read_filter="all", limit=10)
        self.assertEqual(
            self.listed(every),
            [("Gala one", 2), ("Gala two", 2), ("Plain one", 0), ("Crime one", -2), ("Gossip", -2)],
        )
        self.assertEqual(
            {story["story_title"]: story["read_status"] for story in every[0]["stories"]},
            {"Gala one": 0, "Gala two": 0, "Plain one": 1, "Crime one": 0, "Gossip": 0},
        )
        self.assertEqual(every[0]["relevance_counts"]["0"], 0)

    def test_a_team_site_ranks_by_the_teams_taste_for_every_teammate_and_an_account_without_the_plan_by_date(
        self,
    ):
        self.unread(self.owner)
        self.train_title(self.owner, self.harbor, "regatta", 1)
        self.train_title(self.owner, None, "harbor", -1, scope="global")
        self.story(self.harbor, "Harbor plain", days_ago=1)
        self.story(self.harbor, "Regatta win", days_ago=2)

        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                answers = self.site_pages(user, self.harbor, read_filter="unread")
                self.assertEqual(self.listed(answers), [("Regatta win", 2), ("Harbor plain", 0)])
        self.assertEqual(self.r.hlen(scores_key(self.owner.pk, self.team_scope, self.harbor.pk)), 2)
        for user in (self.owner, self.rosa, self.tomas):
            self.assertFalse(self.r.exists(scores_key(user.pk, "personal", self.harbor.pk)))

        premium, premium_site = self.solo["premium"]
        self.unread(premium)
        self.train_title(premium, premium_site, "gala", 1)
        self.story(premium_site, "Plain newer", days_ago=1)
        self.story(premium_site, "Gala older", days_ago=3)
        answer = self.reader_get(
            premium, "feed/%s" % premium_site.pk, order="relevance", read_filter="unread"
        )
        self.assertEqual(answer["order"], "newest")
        self.assertEqual(self.titles(answer["stories"]), ["Plain newer", "Gala older"])
        self.assertFalse([key for key in answer if key.startswith("relevance_")])


class Test_RelevanceArrivals(OrderMixin, TestCase):
    first_ids = ARRIVAL_IDS

    def test_a_new_story_fetched_by_hash_joins_the_top_of_its_tier_and_nothing_listed_moves(self):
        user, site = self.solo["archive"]
        other = self.site("other")
        self.follow(user, other)
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        for title, days in (
            ("Gala one", 1),
            ("Gala two", 2),
            ("Plain one", 1.5),
            ("Plain two", 2.5),
            ("Crime one", 3),
        ):
            self.story(site, title, days_ago=days)
        first = self.open_list(user, site, limit=2)
        self.assertEqual(self.titles(first["stories"]), ["Gala one", "Gala two"])
        self.assertEqual(first["relevance_counts"], {"2": 2, "1": 0, "0": 2, "-1": 0, "-2": 1})
        snapshot = first["relevance_snapshot"]
        listed_before = dict(self.r.zrange(snapshot_key(user.pk, snapshot), 0, -1, withscores=True))

        arrivals = [
            self.story(site, title, days_ago=days)
            for title, days in (("Gala new", 0.1), ("Plain new", 0.2), ("Crime new", 0.3), ("Plain late", 9))
        ]
        elsewhere = self.story(other, "Elsewhere", days_ago=0.1)
        plain_one = next(hash_ for hash_, title in self.story_titles.items() if title == "Plain one")
        arrived = self.river(
            user,
            h=[story.story_hash for story in arrivals] + [plain_one, elsewhere.story_hash],
            order="relevance",
            relevance_snapshot=snapshot,
        )

        places = {
            story["story_title"]: (story.get("relevance_tier"), story.get("relevance_rank"))
            for story in arrived["stories"]
        }
        self.assertEqual(
            {title: tier for title, (tier, _) in places.items()},
            {
                "Gala new": 2,
                "Plain new": 0,
                "Crime new": -2,
                "Plain late": 0,
                "Plain one": 0,
                "Elsewhere": None,
            },
        )
        # apps/relevance/test_order_arrivals.py: a story the snapshot held keeps its rank, and every one already
        # listed keeps its place.
        self.assertEqual(places["Plain one"][1], int(listed_before[plain_one]))
        listed_after = dict(self.r.zrange(snapshot_key(user.pk, snapshot), 0, -1, withscores=True))
        self.assertEqual({key: listed_after[key] for key in listed_before}, listed_before)
        self.assertNotIn(elsewhere.story_hash, listed_after)
        self.assertEqual(arrived["relevance_counts"], {"2": 3, "1": 0, "0": 4, "-1": 0, "-2": 2})
        self.assertEqual(arrived["relevance_hidden"], 2)
        self.assertNotIn("relevance_cursor", arrived)

        # apps/relevance/test_order_arrivals.py: the next page starts below the cursor, at the top of Neutral, where
        # the new stories joined above those already there, the newest highest.
        rest = [first]
        while rest[-1].get("relevance_cursor"):
            rest.append(
                self.open_list(
                    user,
                    site,
                    limit=2,
                    relevance_snapshot=snapshot,
                    relevance_cursor=rest[-1]["relevance_cursor"],
                )
            )
        self.assertEqual(
            [title for title, _ in self.listed(rest)],
            [
                "Gala one",
                "Gala two",
                "Plain new",
                "Plain late",
                "Plain one",
                "Plain two",
                "Crime new",
                "Crime one",
            ],
        )
        self.assertGreater(places["Gala new"][1], max(story["relevance_rank"] for story in first["stories"]))

        refused = self.river(
            user, h=[elsewhere.story_hash], order="relevance", relevance_snapshot="0123456789"
        )
        self.assertEqual(refused["code"], -1)
        self.assertEqual(refused["relevance_reason"], "snapshot_expired")
        self.assertEqual(self.titles(refused["stories"]), ["Elsewhere"])

    def arrive(self, user, snapshot, *stories, **params):
        """The answer to new stories asked for by hash in the snapshot's list, {title: (tier, rank)} of its stories."""
        answer = self.river(
            user,
            h=[story.story_hash for story in stories],
            order="relevance",
            relevance_snapshot=snapshot,
            **params,
        )
        return answer, {
            story["story_title"]: (story.get("relevance_tier"), story.get("relevance_rank"))
            for story in answer["stories"]
        }

    def dated(self, feed, story):
        """The story's date as the list's candidates carry it, a Unix time."""
        return int(self.r.zscore("zF:%s" % feed.pk, story.story_hash))

    def test_every_page_answers_the_date_of_the_newest_story_its_snapshot_holds_which_newer_arrivals_raise(
        self,
    ):
        user, site = self.solo["archive"]
        second = self.site("second")
        self.own_folders(user, [{"Desk": [site.pk, second.pk]}])
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        # apps/relevance/test_order_arrivals.py: the top group holds only older stories, and the newest is lower.
        stories = {
            title: self.story(feed, title, days_ago=days)
            for title, feed, days in (
                ("Gala old", site, 3),
                ("Gala older", site, 4),
                ("Plain new", second, 0.5),
            )
        }
        first = self.open_list(user, site, second, limit=1)
        self.assertEqual(self.listed([first]), [("Gala old", 2)])
        self.assertEqual(first["relevance_newest"], self.dated(second, stories["Plain new"]))

        def next_page():
            return self.open_list(
                user,
                site,
                second,
                limit=1,
                relevance_snapshot=first["relevance_snapshot"],
                relevance_cursor=first["relevance_cursor"],
            )

        newer = self.story(second, "Plain newer", days_ago=0.1)
        arrived, _ = self.arrive(user, first["relevance_snapshot"], newer)
        self.assertEqual(arrived["relevance_newest"], self.dated(second, newer))
        self.assertEqual(next_page()["relevance_newest"], self.dated(second, newer))
        self.arrive(user, first["relevance_snapshot"], self.story(site, "Plain late", days_ago=9))
        self.assertEqual(next_page()["relevance_newest"], self.dated(second, newer))

        # apps/relevance/test_order_arrivals.py: the same list by date answers no such key.
        self.assertNotIn("relevance_newest", self.river(user, site, second, order="newest"))

    def test_a_date_filtered_list_answers_the_newest_story_inside_its_dates(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        stories = {
            title: self.story(site, title, days_ago=days)
            for title, days in (("Fresh plain", 0.5), ("Gala inside", 5), ("Plain inside", 4))
        }
        # apps/relevance/test_order_arrivals.py: from the start of the day a week back to the end of the day two days
        # back, where the account is, which holds the stories four and five days old at any hour, and not the fresh one.
        account_now = datetime.datetime.now(Profile.objects.get(user=user).timezone)
        opened = self.open_list(
            user,
            site,
            limit=1,
            date_filter_start=(account_now - datetime.timedelta(days=7)).strftime("%Y-%m-%d"),
            date_filter_end=(account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d"),
        )
        self.assertEqual(self.listed([opened]), [("Gala inside", 2)])
        self.assertEqual(opened["relevance_newest"], self.dated(site, stories["Plain inside"]))

    def test_a_new_story_two_requests_bring_at_once_joins_once_in_one_place(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        self.story(site, "Gala one", days_ago=1)
        self.story(site, "Plain one", days_ago=2)
        snapshot = self.open_list(user, site)["relevance_snapshot"]
        new = self.story(site, "Gala new", days_ago=0.1)

        # apps/relevance/test_order_arrivals.py: the second request is answered between the first's reading of the
        # snapshot and its change to it.
        change = order.RelevanceList._change
        meanwhile = []

        def change_after_another(listing, taken_off, arrivals):
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = self.arrive(user, snapshot, new)
            return change(listing, taken_off, arrivals)

        with patch.object(order.RelevanceList, "_change", change_after_another):
            first = self.arrive(user, snapshot, new)
        second = meanwhile[0]

        self.assertEqual(first[1]["Gala new"], second[1]["Gala new"])
        self.assertEqual(first[1]["Gala new"][0], 2)
        for answer, _ in (first, second):
            self.assertEqual(answer["relevance_counts"], {"2": 2, "1": 0, "0": 1, "-1": 0, "-2": 0})
        listed = dict(self.r.zrange(snapshot_key(user.pk, snapshot), 0, -1, withscores=True))
        self.assertEqual(len(listed), 3)
        self.assertEqual(int(listed[new.story_hash]), first[1]["Gala new"][1])

    def test_a_list_naming_no_sites_takes_new_stories_of_every_site_read_and_a_folder_only_of_its_own(self):
        user, site = self.solo["archive"]
        quiet, other = self.site("quiet"), self.site("other")
        self.follow(user, quiet, other)
        self.unread(user)
        # apps/relevance/test_order_arrivals.py: a site with nothing unread when the lists open.
        UserSubscription.objects.filter(user=user, feed=quiet).update(
            unread_count_neutral=0, needs_unread_recalc=False
        )
        self.story(site, "Plain one", days_ago=1)

        everything = self.open_list(user, limit=5)
        self.assertEqual(self.listed([everything]), [("Plain one", 0)])
        top = everything["stories"][0]["relevance_rank"]
        arrived, places = self.arrive(
            user,
            everything["relevance_snapshot"],
            self.story(site, "Plain new", days_ago=0.1),
            self.story(quiet, "Quiet new", days_ago=0.2),
        )
        self.assertEqual(
            {title: tier for title, (tier, _) in places.items()}, {"Plain new": 0, "Quiet new": 0}
        )
        self.assertGreater(places["Plain new"][1], places["Quiet new"][1])
        self.assertGreater(places["Quiet new"][1], top)
        self.assertEqual(arrived["relevance_counts"]["0"], 3)

        folder = self.open_list(user, site, quiet, limit=5)
        arrived, places = self.arrive(
            user,
            folder["relevance_snapshot"],
            self.story(quiet, "Quiet late", days_ago=0.05),
            self.story(other, "Elsewhere", days_ago=0.05),
        )
        self.assertEqual(places, {"Quiet late": (0, places["Quiet late"][1]), "Elsewhere": (None, None)})
        self.assertEqual(arrived["relevance_counts"]["0"], 3)

    def test_a_new_story_outside_the_lists_dates_gets_no_place(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.story(site, "Last week", days_ago=4)
        # apps/relevance/test_order_arrivals.py: from the start of the day a week back to the end of the day two days
        # back, where the account is: a story a tenth of a day old is after it at any hour, one four and a half days
        # old inside it.
        account_now = datetime.datetime.now(Profile.objects.get(user=user).timezone)
        dates = {
            "date_filter_start": (account_now - datetime.timedelta(days=7)).strftime("%Y-%m-%d"),
            "date_filter_end": (account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d"),
        }
        opened = self.open_list(user, site, **dates)
        self.assertEqual(self.listed([opened]), [("Last week", 0)])

        arrived, places = self.arrive(
            user,
            opened["relevance_snapshot"],
            self.story(site, "Today", days_ago=0.1),
            self.story(site, "Inside", days_ago=4.5),
        )
        self.assertEqual({title: tier for title, (tier, _) in places.items()}, {"Today": None, "Inside": 0})
        self.assertEqual(arrived["relevance_counts"]["0"], 2)

    def test_a_new_story_is_scored_with_its_text_whatever_the_client_asked_to_be_sent(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.addCleanup(lambda: MClassifierText.objects(user_id=user.pk).delete())
        for text, score in (("regatta", 1), ("scandal", -2)):
            MClassifierText.objects.create(
                user_id=user.pk, feed_id=site.pk, social_user_id=0, text=text, score=score
            )
        UserSubscription.objects.filter(user=user, feed=site).update(is_trained=True)
        self.story(site, "Plain one", days_ago=1)
        opened = self.open_list(user, site)

        arrivals = {}
        for title, text in (
            ("Quiet arrival", "the regatta results"),
            ("Calm arrival", "a scandal at the pier"),
        ):
            arrivals[title] = self.story(site, title, days_ago=0.1)
            arrivals[title].story_content = text
            arrivals[title].save()
        arrived, places = self.arrive(
            user, opened["relevance_snapshot"], *arrivals.values(), include_story_content="false"
        )

        self.assertFalse([story for story in arrived["stories"] if story.get("story_content")])
        self.assertEqual(
            {title: tier for title, (tier, _) in places.items()}, {"Quiet arrival": 2, "Calm arrival": -2}
        )
        self.assertEqual(arrived["relevance_hidden"], 1)
        kept = scores_key(user.pk, "personal", site.pk)
        self.assertEqual(
            {title: self.r.hget(kept, story.story_hash).split("|")[::2] for title, story in arrivals.items()},
            {"Quiet arrival": ["2", "T+text"], "Calm arrival": ["-2", "H-text"]},
        )


class Test_RelevanceBackground(OrderMixin, TestCase):
    first_ids = BACKGROUND_IDS

    def test_stories_an_opening_could_not_rank_are_ranked_once_for_two_openings_and_the_list_is_told(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        stories = [self.story(site, "Gala %s" % number, days_ago=1 + number) for number in range(6)]
        # apps/relevance/test_order_arrivals.py: the oldest kept from another revision of the profile.
        self.r.hset(scores_key(user.pk, "personal", site.pk), stories[5].story_hash, "0|0.0000|N|7")
        self.r.expire(scores_key(user.pk, "personal", site.pk), 3600)
        listener = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pubsub()
        listener.subscribe(user.username)
        self.addCleanup(listener.close)

        with patch.object(order, "SCORED_IN_REQUEST", 2):
            first = self.pages(user, site, limit=10)
            again = self.pages(user, site, limit=10)

        self.assertEqual(
            self.listed(first),
            [("Gala 0", 2), ("Gala 1", 2), ("Gala 2", 0), ("Gala 3", 0), ("Gala 4", 0), ("Gala 5", 0)],
        )
        self.assertEqual((first[0]["relevance_unranked"], first[0]["relevance_ranking"]), (3, 4))
        self.assertEqual(self.rankings.call_count, 1)
        queued = self.rankings.call_args.kwargs["kwargs"]
        self.assertEqual(
            queued["profiles"],
            [[user.pk, "personal", [story.story_hash for story in stories[2:]]]],
        )
        lease = ranking_lease_key(user.pk, queued["signature"])
        self.assertEqual(self.r.get(lease), again[0]["relevance_snapshot"])

        from apps.relevance.tasks import RankRelevanceList

        self.assertEqual(RankRelevanceList(**queued), 4)

        self.assertFalse(self.r.exists(lease))
        told = []
        deadline = time.time() + 5
        while time.time() < deadline and not told:
            message = listener.get_message(timeout=0.5)
            data = message and message["data"]
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            if message and message["type"] == "message" and data.startswith("relevance:ranked:"):
                told.append(data)
        self.assertEqual(told, ["relevance:ranked:%s" % again[0]["relevance_snapshot"]])
        # apps/relevance/test_order_arrivals.py: the open snapshot keeps its order; the next opening sorts them.
        reread = self.open_list(user, site, limit=10, relevance_snapshot=first[0]["relevance_snapshot"])
        self.assertEqual(self.listed([reread]), self.listed(first))
        sorted_again = self.pages(user, site, limit=10)
        self.assertEqual({tier for _, tier in self.listed(sorted_again)}, {2})
        self.assertEqual(
            (sorted_again[0]["relevance_unranked"], sorted_again[0]["relevance_ranking"]), (0, 0)
        )
        self.assertEqual(self.rankings.call_count, 1)

    def test_a_persons_first_opening_of_the_day_queues_what_relevance_needs_on_their_sites_once(self):
        user, site = self.solo["archive"]
        second = self.site("second")
        self.follow(user, second)
        self.unread(user)
        self.story(site, "Plain", days_ago=1)
        self.story(second, "Other", days_ago=1)
        self.addCleanup(lambda: MUserSearch.objects(user_id=user.pk).delete())

        self.open_list(user, site)
        self.open_list(user, second)
        self.assertEqual(self.startings.call_count, 1)
        started = self.startings.call_args.kwargs["kwargs"]
        self.assertEqual(started, {"user_id": user.pk, "account_id": user.pk, "scope": "personal"})
        # apps/relevance/test_order_arrivals.py: the request made the profile and counted it used.
        self.assertTrue(MRelevanceProfile.objects(account_id=user.pk, scope="personal", used_date__ne=None))
        self.assertIn(str(user.pk), self.r.zrange(RELEVANCE_ACCOUNTS_KEY, 0, -1))

        from apps.relevance.tasks import StartRelevance

        with patch.object(MUserSearch, "schedule_remaining_discover_feeds", autospec=True) as schedule:
            StartRelevance(**started)
        self.assertEqual(sorted(schedule.call_args.args[1]), sorted([site.pk, second.pk]))

        # apps/relevance/test_order_arrivals.py: the next day's first opening queues it again.
        self.r.delete(opened_key(user.pk))
        self.open_list(user, site)
        self.assertEqual(self.startings.call_count, 2)


class Test_RelevanceMeasureOrder(OrderMixin, TestCase):
    first_ids = MEASURE_IDS

    def test_the_measure_prints_a_lists_order_page_by_page_and_writes_only_its_snapshot(self):
        user, site = self.solo["archive"]
        second = self.site("second")
        self.own_folders(user, [{"Desk": [site.pk, second.pk]}])
        self.unread(user)
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        for title, feed, days in (
            ("Gala night", site, 1),
            ("Plain one", second, 2),
            ("Crime watch", site, 3),
        ):
            self.story(feed, title, days_ago=days)

        output = io.StringIO()
        with self.redis_commands() as commands, self.mongo_calls() as calls:
            call_command("relevance_measure", user.username, "--order", "Desk", "--limit", "2", stdout=output)

        lines = output.getvalue().splitlines()
        self.assertIn("relevance order of Desk, 2 sites, unread", lines[0])
        self.assertIn(
            "Highly relevant 1, Likely relevant 0, Neutral 1, Less relevant 0, Not at all relevant 1",
            lines[1],
        )
        self.assertIn("1 hidden by training", lines[1])
        self.assertEqual(
            [line.strip() for line in lines if line.strip().startswith("page")], ["page 1", "page 2"]
        )
        printed = [line.split() for line in lines if line.startswith("    ")]
        self.assertEqual(
            [(words[0], words[-2:]) for words in printed],
            [
                ("+2", ["Gala", "night"]),
                ("+0", ["Plain", "one"]),
                ("-2", ["Crime", "watch"]),
            ],
        )
        self.assertEqual(printed[0][4], "T+title")

        # apps/relevance/test_order_arrivals.py: of relevance's own keys only the snapshot was written, beside the
        # candidates merged and deleted at once, no profile or press, nothing queued.
        written = {
            command[1].split(":")[0]
            for command in commands
            if command[0] not in order_reads and command[1].startswith("RLV")
        }
        self.assertEqual(written, {"RLVs", "RLVi", "RLVn", "RLVm"})
        self.assertFalse(
            [command for command in commands if command[1].startswith("RLVm") and self.r.exists(command[1])]
        )
        self.assertFalse([call for call in calls if call[0].startswith("relevance_") and call[1] != "find"])
        self.assertFalse(self.r.exists(scored_sites_key(user.pk, "personal"), opened_key(user.pk)))
        self.assertNotIn(str(user.pk), self.r.zrange(RELEVANCE_ACCOUNTS_KEY, 0, -1))
        self.assertTrue(self.r.exists(snapshots_key(user.pk)))
        self.assertFalse(self.startings.called or self.rankings.called)

        everything = io.StringIO()
        call_command("relevance_measure", user.username, "--order", "everything", stdout=everything)
        self.assertIn("relevance order of everything, 2 sites", everything.getvalue().splitlines()[0])
        Profile.objects.filter(user=user).update(is_archive=False, is_pro=False)
        without = io.StringIO()
        call_command("relevance_measure", user.username, "--order", "Desk", stdout=without)
        self.assertIn("has no relevance", without.getvalue())


# apps/relevance/test_order_arrivals.py: the Redis commands that only read.
order_reads = {
    "EXISTS",
    "GET",
    "HGET",
    "HGETALL",
    "HMGET",
    "SISMEMBER",
    "SMEMBERS",
    "ZMSCORE",
    "ZRANGE",
    "ZRANGEBYSCORE",
    "ZREVRANGE",
    "ZREVRANGEBYSCORE",
    "ZSCORE",
    "TTL",
}
