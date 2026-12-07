"""The rule editor's volume estimate (apps/team/notify_estimate.py), each test through GET
/team/notifications/estimate.

Ways this can fail, listed before the code:
- Focus counts differ from what the sender would send for the same stories: the owner's global or own folder training
  counts, or the team's folder training doesn't, or a cached AI filter verdict is left out;
- a site liked as a whole is not named, or its stored count is not taken whole without its stories being read;
- a story the team's training hides is counted under every;
- the per check limit, the hours or "how often" are ignored, or the hour limit named is not the one that binds;
- a member gets an estimate for a folder they don't get, or one that counts or names a site of a folder inside it
  they don't see;
- a folder inside the place with its own rule, or a site with its own rule, is counted in the outer rule's estimate;
- a site with more stories than are read is answered as counted, or is not scaled to its stored count;
- the cost grows with the place or the team;
- a place with no sites errors, or a Focus rule where the team's training likes nothing answers anything but 0;
- a refused estimate isn't refused as a rule save is: no seat, both places or neither, a trigger or "how often" a
  rule doesn't take, a lapsed team.
An account on no team runs nothing new: nothing but this endpoint reads the estimate, and the recorded comparisons
(apps/team/test_team_extras_cost.py, apps/team/test_team_notify_send_cost.py) pass as they were."""

import collections
from unittest.mock import PropertyMock, patch

import redis
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo import monitoring

from apps.analyzer.models import MClassifierFeed, MClassifierPrompt, MClassifierTitle
from apps.notifications.models import MUserFeedNotification
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from apps.team import notify_estimate
from apps.team.models import Team, TeamFolder
from apps.team.test_folder_callers import CITY_HALL
from apps.team.test_team_notify_send import NotifySendMixin

# apps/team/test_team_notify_estimate.py: this file's block of account, site and team ids, which no other test file
# uses. Team ids are in it too, since a rule's map and markers are kept under its team's id in the Redis and Mongo the
# dev server shares, and the cleanup below removes them for the whole block.
ESTIMATE_IDS = (("auth_user", 953000), ("feeds", 994013000), ("team_team", 953000))
FIRST_TEAM_ID = 953000
LAST_TEAM_ID = FIRST_TEAM_ID + 999
MONGO_DATA_COMMANDS = ("find", "getMore", "insert", "update", "delete", "aggregate", "count", "distinct")
# apps/team/test_team_notify_estimate.py: keys a request writes beside what it measures, the request profiler's
# (whose count depends on how long queries took) and the address rate tracker's.
UNMEASURED_KEYS = ("DB:", "ipr:")


class EstimateMixin(NotifySendMixin):
    """apps/team/test_team_notify_estimate.py: Harbor Dispatch as NotifySendMixin has it: harbor in the team's top
    level folder, city in City Hall, which everyone sees, and rival in Competitors, which marta and the owner see.
    """

    first_ids = ESTIMATE_IDS

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).delete()
        for pattern in ("team:nmap:v1:953[0-9][0-9][0-9]:*", "team:nsync:953[0-9][0-9][0-9]"):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def estimate(self, user, place, trigger="every", frequency=None):
        params = {"team_id": self.team.pk, "trigger": trigger}
        params["folder_id" if isinstance(place, TeamFolder) else "feed_id"] = place.pk
        if frequency:
            params["frequency"] = frequency
        return self.get(user, "notifications/estimate", **params)

    def stored(self, feed, stories_last_month, check_minutes=30):
        """What the fetcher keeps of a site: its stories of the last 30 days, and how many minutes apart it is
        fetched."""
        Feed.objects.filter(pk=feed.pk).update(
            stories_last_month=stories_last_month, min_to_decay=check_minutes
        )

    def like_site(self, feed, score=1):
        """The whole site liked, or disliked, by the team's training, with its subscription marked trained, as the
        trainer saves it."""
        MClassifierFeed.objects.create(user_id=self.owner.pk, feed_id=feed.pk, social_user_id=0, score=score)
        UserSubscription.objects.filter(user=self.owner, feed=feed).update(is_trained=True)

    def add_stories(self, feed, *titles):
        """Stories of a site, the first a day old and each next one a day older."""
        return [self.story(feed, title, days_ago=1 + index) for index, title in enumerate(titles)]

    def list_scores(self, user, feed):
        """{title: score} of every story of a site as the person's story list scores it."""
        stories = self.reader_get(
            user, "feed/%s" % feed.pk, read_filter="all", include_hidden="true", limit=50
        )["stories"]
        return {story["story_title"]: story["score"] for story in stories}

    def per_site(self, answer):
        return {site["feed_title"]: (site["stories"], site["per_day"]) for site in answer["sites"]}


class Test_TeamRuleEstimateCounts(EstimateMixin, TestCase):
    def test_focus_counts_what_the_teams_story_list_puts_in_focus_and_every_leaves_out_what_its_training_hides(
        self,
    ):
        # test_team_notify_estimate.py: the owner's own Desk holds city too, so their own folder's training could
        # reach it, as could their global training. Neither is the team's.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.city.pk]}])
        self.train_folder(self.owner, CITY_HALL, "budget")
        self.train_folder(self.owner, "Desk", "zoning")
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=0, social_user_id=0, title="ferry", score=1, scope="global"
        )
        self.like_title(self.owner, self.city, "leak", score=-1)
        self.like_title(self.owner, self.city, "parade", score=-1)
        self.add_stories(
            self.city, "Budget vote", "Budget hearing", "Budget leak", "Parade route", "Zoning board", "Ferry"
        )

        focus = self.estimate(self.rosa, self.city_hall, "focus")
        every = self.estimate(self.rosa, self.city_hall, "every")

        scores = self.list_scores(self.rosa, self.city)
        self.assertEqual(len(scores), 6)
        self.assertEqual(focus["stories"], len([score for score in scores.values() if score > 0]))
        self.assertEqual(every["stories"], len([score for score in scores.values() if score >= 0]))
        # test_team_notify_estimate.py: the three budget stories, the leak's like beating its dislike; everything but
        # the parade, which the team's training hides.
        self.assertEqual((focus["stories"], every["stories"]), (3, 5))
        self.assertEqual((focus["approximate"], every["approximate"]), (False, False))

    def test_a_site_liked_as_a_whole_is_named_with_its_share_and_counted_from_its_stored_count(self):
        self.like_site(self.harbor)
        self.stored(self.harbor, 270)
        self.stored(self.city, 90)

        focus = self.estimate(self.rosa, self.root, "focus")
        every = self.estimate(self.rosa, self.root, "every")

        harbor = {"feed_id": self.harbor.pk, "feed_title": "harbor", "stories": 270, "per_day": 9.0}
        self.assertEqual(focus["liked_sites"], [harbor])
        self.assertEqual(
            (focus["per_day"], focus["stories"], focus["liked_site_count"], focus["approximate"]),
            (9.0, 270, 1, False),
        )
        self.assertEqual((every["per_day"], every["stories"], every["liked_sites"]), (12.0, 360, [harbor]))
        self.assertEqual(self.per_site(every), {"harbor": (270, 9.0), "city": (90, 3.0)})

    def test_only_the_ai_filter_verdicts_already_cached_count(self):
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=self.city.pk, folder_id="", prompt="votes", classifier_type="focus"
        )
        vote, council, parade, _ = self.add_stories(
            self.city, "Budget vote", "Council vote", "Parade route", "Zoning"
        )
        # test_team_notify_estimate.py: the fetch found the filter in two stories and not in the parade; the zoning
        # story has no verdict yet.
        MClassifierPrompt.set_cached_scores(
            self.owner.pk,
            str(prompt.pk),
            self.city.pk,
            {vote.story_hash: 1, council.story_hash: 1, parade.story_hash: 0},
        )

        with patch.object(MClassifierPrompt, "classify_stories") as classify:
            focus = self.estimate(self.rosa, self.city_hall, "focus")

        self.assertEqual((focus["stories"], focus["approximate"]), (2, False))
        self.assertFalse(classify.called)

    def test_a_site_with_more_stories_than_are_read_is_scaled_to_its_stored_count_and_the_answer_says_approximate(
        self,
    ):
        self.patch(notify_estimate, "READ_SITES", new=1)
        self.patch(notify_estimate, "READ_STORIES_PER_SITE", new=4)
        self.like_title(self.owner, self.city, "budget")
        self.like_title(self.owner, self.harbor, "budget")
        self.stored(self.city, 60)
        self.stored(self.harbor, 20)
        self.add_stories(
            self.city, "Budget vote", "Parade", "Budget hearing", "Zoning", "Budget leak", "Ferry"
        )

        focus = self.estimate(self.owner, self.root, "focus")

        # test_team_notify_estimate.py: city's newest four are read and two of them are Focus, so half of its 60;
        # harbor, the quieter, is not read, and takes the share of every story read.
        self.assertEqual(self.per_site(focus), {"city": (30, 1.0), "harbor": (10, 0.3)})
        self.assertTrue(focus["approximate"])

        self.patch(notify_estimate, "READ_STORIES_PER_SITE", new=10)
        city = self.estimate(self.owner, self.city, "focus")
        self.assertEqual((city["stories"], city["approximate"]), (3, False))


class Test_TeamRuleEstimatePlaces(EstimateMixin, TestCase):
    def test_a_member_gets_no_estimate_for_a_folder_they_dont_get_nor_counts_or_names_a_site_inside_one_they_do(
        self,
    ):
        self.like_site(self.rival)
        self.stored(self.rival, 300)
        self.stored(self.harbor, 30)

        self.assertEqual(self.estimate(self.rosa, self.competitors, "focus")["reason"], "not_found")
        self.assertEqual(self.estimate(self.rosa, self.rival, "focus")["reason"], "not_found")
        rosa = self.estimate(self.rosa, self.root, "every")
        marta = self.estimate(self.marta, self.root, "every")

        self.assertEqual((rosa["per_day"], rosa["site_count"], rosa["liked_sites"]), (1.0, 2, []))
        self.assertNotIn("rival", self.per_site(rosa))
        self.assertEqual((marta["per_day"], marta["site_count"], marta["liked_site_count"]), (11.0, 3, 1))

    def test_a_folder_inside_with_its_own_rule_and_a_site_with_its_own_rule_are_left_out_of_the_outer_rules_estimate(
        self,
    ):
        council = self.site("council")
        council_folder = self.team_folder("Council", parent=self.city_hall, feeds=[council])
        self.stored(self.harbor, 30)
        self.stored(self.city, 60)
        self.stored(council, 90)
        self.assertEqual(self.estimate(self.owner, self.root)["per_day"], 6.0)

        # test_team_notify_estimate.py: the nearest rule wins, an Off one too.
        self.rule(council_folder, trigger="off")
        self.rule(self.city, trigger="focus", phone=True)
        self.rule(self.root, phone=True)

        self.assertEqual(self.estimate(self.owner, self.root)["per_day"], 1.0)
        self.assertEqual(self.estimate(self.owner, self.city)["per_day"], 2.0)
        self.assertEqual(self.estimate(self.owner, council_folder)["per_day"], 3.0)

    def test_a_place_with_no_sites_an_off_rule_and_a_focus_rule_where_the_team_likes_nothing_answer_zero(
        self,
    ):
        empty = self.team_folder("Empty")
        self.stored(self.city, 90)

        for place, trigger in ((empty, "every"), (self.city_hall, "off"), (self.city_hall, "focus")):
            with self.subTest(place=place.title, trigger=trigger):
                answer = self.estimate(self.rosa, place, trigger)
                self.assertEqual(answer["code"], 1)
                self.assertEqual(
                    (answer["per_day"], answer["stories"], answer["approximate"], answer["limited_by"]),
                    (0.0, 0, False, []),
                )
                self.assertEqual((answer["liked_sites"], answer["sites"]), ([], []))

    def test_a_refused_estimate_says_why_as_a_rule_save_does(self):
        def refusal(user, **params):
            return self.get(user, "notifications/estimate", team_id=self.team.pk, **params)["reason"]

        city_hall, city = self.city_hall.pk, self.city.pk
        self.assertEqual(refusal(self.solo, folder_id=city_hall, trigger="every"), "not_found")
        self.assertEqual(
            refusal(self.rosa, folder_id=city_hall, feed_id=city, trigger="every"), "invalid_rule"
        )
        self.assertEqual(refusal(self.rosa, trigger="every"), "invalid_rule")
        self.assertEqual(refusal(self.rosa, folder_id=city_hall), "invalid_rule")
        self.assertEqual(refusal(self.rosa, folder_id=city_hall, trigger="sometimes"), "invalid_rule")
        self.assertEqual(
            refusal(self.rosa, folder_id=city_hall, trigger="every", frequency="hour_2"), "invalid_rule"
        )

        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(refusal(self.rosa, folder_id=city_hall, trigger="every"), "notifications_inactive")


class Test_TeamRuleEstimateLimits(EstimateMixin, TestCase):
    def test_the_per_check_limit_cuts_a_site_with_more_stories_a_check_than_it_lets_through(self):
        # test_team_notify_estimate.py: 96 stories a day, two in each half hour's check.
        self.stored(self.harbor, 2880)
        unlimited = self.estimate(self.owner, self.harbor)
        self.set_limits(notify_fetch_limit=1)
        limited = self.estimate(self.owner, self.harbor)
        # test_team_notify_estimate.py: a site fetched hourly is fetched every half hour once a rule covers it.
        self.stored(self.harbor, 2880, check_minutes=60)
        hourly = self.estimate(self.owner, self.harbor)

        self.assertEqual((unlimited["per_day"], unlimited["limited_by"]), (96.0, []))
        self.assertEqual(
            (limited["per_day"], limited["limited_by"]), (48.0, [{"limit": "notify_fetch_limit", "value": 1}])
        )
        self.assertEqual(hourly["per_day"], 48.0)

    def test_the_hours_hold_what_is_past_them_into_one_summary_a_site_an_hour_and_name_the_limit_that_binds(
        self,
    ):
        # test_team_notify_estimate.py: 600 stories a day, 25 an hour, from a site checked every 5 minutes.
        self.stored(self.harbor, 18000, check_minutes=5)
        rule_hour = self.estimate(self.owner, self.harbor)
        self.set_limits(notify_hourly_limit=5)
        teammate_hour = self.estimate(self.owner, self.harbor)

        # test_team_notify_estimate.py: 12 an hour at once and the rest of each hour in one summary.
        self.assertEqual(
            (rule_hour["per_day"], rule_hour["limited_by"]),
            (312.0, [{"limit": "source_hourly_limit", "value": 12}]),
        )
        self.assertEqual(
            (teammate_hour["per_day"], teammate_hour["limited_by"]),
            (144.0, [{"limit": "notify_hourly_limit", "value": 5}]),
        )

    def test_how_often_sends_one_summary_a_window_for_a_site_busier_than_it_and_each_story_of_a_quieter_one(
        self,
    ):
        self.stored(self.harbor, 2880)
        self.stored(self.city, 60)

        answers = {
            frequency: self.estimate(self.owner, self.root, frequency=frequency)
            for frequency in ("hour_1", "hour_6", "hour_24")
        }

        # test_team_notify_estimate.py: harbor's 96 a day make a summary each window; city's 2 a day are each sent at
        # once while they come further apart than a window.
        self.assertEqual(
            {frequency: answer["per_day"] for frequency, answer in answers.items()},
            {"hour_1": 26.0, "hour_6": 6.0, "hour_24": 2.0},
        )
        self.assertEqual(answers["hour_1"]["limited_by"], [{"limit": "frequency", "value": "hour_1"}])
        self.assertEqual(self.per_site(answers["hour_24"]), {"harbor": (2880, 1.0), "city": (60, 1.0)})


class Test_TeamRuleEstimateCost(EstimateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.patch(notify_estimate, "READ_SITES", new=2)
        self.patch(notify_estimate, "READ_STORIES_PER_SITE", new=3)
        self.wire = self.team_folder("Wire")
        self.add_wire_sites(split=3, plain=1)
        # test_team_notify_estimate.py: the two busiest sites whose training splits their stories have more stories
        # than are read of each.
        for site in self.split_sites[:2]:
            self.add_stories(site, "Budget vote", "Parade", "Budget hearing", "Zoning", "Budget leak")

    def add_wire_sites(self, split, plain):
        """Sites in Wire, each split by a title the team likes, the busier the earlier, or trained on nothing."""
        self.split_sites = getattr(self, "split_sites", [])
        for _ in range(split):
            site = self.site("split%s" % len(self.split_sites))
            self.add_sites(self.wire, site)
            self.like_title(self.owner, site, "budget")
            self.stored(site, 150 - 10 * len(self.split_sites))
            self.split_sites.append(site)
        for index in range(plain):
            site = self.site("plain%s-%s" % (len(self.split_sites), index))
            self.add_sites(self.wire, site)
            self.stored(site, 60)

    def join_more(self, *usernames):
        token = self.join_link_token(self.team, self.owner)
        for username in usernames:
            self.join(self.reader(username), token=token)

    def estimate_cost(self):
        """(what one estimate of Wire's Focus ran, its answer), after one more estimate first, so caches a change
        emptied are filled again as every estimate after the first finds them. Redis commands leave out the keys of
        UNMEASURED_KEYS."""
        self.estimate(self.owner, self.wire, "focus")
        cost = collections.Counter()

        def measured(command):
            return not (len(command) > 1 and str(command[1]).startswith(UNMEASURED_KEYS))

        def direct(original):
            def call(client, *args, **options):
                if measured(args):
                    cost["redis round trips"] += 1
                    cost["redis commands"] += 1
                return original(client, *args, **options)

            return call

        def pipelined(original):
            def call(pipe, *args, **options):
                commands = [queued[0] for queued in pipe.command_stack if measured(queued[0])]
                if commands:
                    cost["redis round trips"] += 1
                    cost["redis commands"] += len(commands)
                return original(pipe, *args, **options)

            return call

        def mongo_started(listeners, command, *args, **kwargs):
            if next(iter(command)) in MONGO_DATA_COMMANDS:
                cost["mongo commands"] += 1

        format_stories = Feed.format_stories

        def formatted(stories_db, *args, **kwargs):
            stories = format_stories(stories_db, *args, **kwargs)
            cost["stories read"] += len(stories)
            return stories

        with patch.object(redis.Redis, "execute_command", direct(redis.Redis.execute_command)), patch.object(
            redis.client.Pipeline, "execute", pipelined(redis.client.Pipeline.execute)
        ), patch.object(
            monitoring._EventListeners, "enabled_for_commands", new_callable=PropertyMock, return_value=True
        ), patch.object(
            monitoring._EventListeners, "publish_command_start", mongo_started
        ), patch.object(
            Feed, "format_stories", side_effect=formatted
        ), CaptureQueriesContext(
            connection
        ) as queries:
            answer = self.estimate(self.owner, self.wire, "focus")
        cost["sql queries"] = len(queries.captured_queries)
        return dict(cost), answer

    def test_an_estimate_reads_the_same_for_a_bigger_place_and_a_bigger_team(self):
        small, small_answer = self.estimate_cost()
        self.add_wire_sites(split=8, plain=8)
        big, big_answer = self.estimate_cost()
        self.join_more("ines", "jonah", "kofi")
        bigger_team, _ = self.estimate_cost()

        self.assertEqual((small_answer["site_count"], big_answer["site_count"]), (4, 20))
        self.assertEqual(big, small)
        self.assertEqual(bigger_team, small)
        self.assertEqual(small["stories read"], 6)
        self.assertTrue(big_answer["approximate"])
