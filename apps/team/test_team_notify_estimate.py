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
(apps/team/test_team_extras_cost.py, apps/team/test_team_notify_send_cost.py) pass as they were.

What a Focus estimate names, and the trainer's Focus marks (apps/team/training.py FocusRules), can fail by:
- naming a rule that puts nothing in Focus there: a disliked or hidden one, one on a site outside the place, the
  owner's global or own folder rule, a teammate's own rule, an AI filter the team's credits can't run;
- leaving out a liked rule of a folder holding the place, or one on a site inside a folder inside it;
- naming a rule on a site inside the place that has a rule of its own;
- changing an every answer, or reading more for a Focus estimate than for an every one;
- giving a team site a focus_rule that is an every or Off rule, or a Focus rule above its own Off one, or on a folder
  the person doesn't see; leaving it out of one of the three trainer answers, the one the apps read among them;
- reading the rule map for a team that has never had a rule, or more than once for all the sites listed."""

import collections
from unittest.mock import PropertyMock, patch

import redis
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo import monitoring

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.notifications.models import MUserFeedNotification
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from apps.team import notify_estimate
from apps.team.models import Team, TeamFolder
from apps.team.test_folder_callers import CITY_HALL
from apps.team.test_team_notify_send import NotifySendMixin
from utils import json_functions as json

# apps/team/test_team_notify_estimate.py: this file's block of account, site and team ids, which no other test file
# uses. Team ids are in it too, since a rule's map and markers are kept under its team's id in the Redis and Mongo the
# dev server shares, and the cleanup below removes them for the whole block.
ESTIMATE_IDS = (("auth_user", 953000), ("feeds", 994013000), ("team_team", 953000))
FIRST_TEAM_ID = 953000
LAST_TEAM_ID = FIRST_TEAM_ID + 999
# apps/team/test_team_notify_estimate.py: the block of the Focus words' and marks' tests, apart from the estimate's.
FOCUS_IDS = (("auth_user", 962000), ("feeds", 994022000), ("team_team", 962000))
FIRST_FOCUS_TEAM_ID = 962000
LAST_FOCUS_TEAM_ID = FIRST_FOCUS_TEAM_ID + 999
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

    def estimate_cost(self, trigger="focus"):
        """(what one estimate of Wire's Focus, or of the trigger given, ran, its answer), after one more estimate
        first, so caches a change emptied are filled again as every estimate after the first finds them. Redis
        commands leave out the keys of UNMEASURED_KEYS."""
        self.estimate(self.owner, self.wire, trigger)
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
            answer = self.estimate(self.owner, self.wire, trigger)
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

    def test_a_focus_estimate_names_what_the_team_likes_with_nothing_read_beyond_what_an_every_estimate_reads(
        self,
    ):
        site = self.split_sites[0]
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=site.pk, prompt="budget news", classifier_type="focus"
        )
        # test_team_notify_estimate.py: the fetch's verdicts on the site's stories, so the estimate asks for none.
        story_hashes = self.r.zrange("zF:%s" % site.pk, 0, -1)
        MClassifierPrompt.set_cached_scores(
            self.owner.pk, str(prompt.pk), site.pk, {story_hash: 0 for story_hash in story_hashes}
        )
        self.patch(MClassifierPrompt, "classify_stories", side_effect=AssertionError("a filter was run"))

        focus, focus_answer = self.estimate_cost("focus")
        every, every_answer = self.estimate_cost("every")

        self.assertEqual(focus, every)
        self.assertEqual(
            (focus_answer["liked"][0], focus_answer["liked_rule_count"]),
            ({"kind": "prompt", "value": prompt.prompt, "is_regex": False}, 4),
        )
        self.assertNotIn("liked", every_answer)


class FocusWordsMixin(EstimateMixin):
    """apps/team/test_team_notify_estimate.py: Harbor Dispatch as EstimateMixin has it, in a block of ids of its own,
    with the kinds of training no other mixin removes removed."""

    first_ids = FOCUS_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_rule_kinds)

    def delete_rule_state(self):
        MUserFeedNotification.objects(
            user_id__lte=-FIRST_FOCUS_TEAM_ID, user_id__gte=-LAST_FOCUS_TEAM_ID
        ).delete()
        for pattern in ("team:nmap:v1:962[0-9][0-9][0-9]:*", "team:nsync:962[0-9][0-9][0-9]"):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def delete_rule_kinds(self):
        for document in (MClassifierTag, MClassifierText, MClassifierUrl):
            document.objects(user_id__gte=FOCUS_IDS[0][1], user_id__lte=FOCUS_IDS[0][1] + 999).delete()

    def rule_of(self, model, user, feed, score=1, **fields):
        """A rule of a kind on a site, or on no site for a folder or all sites, with its subscription marked trained
        as the trainer marks it."""
        rule = model.objects.create(
            user_id=user.pk, feed_id=feed.pk if feed else 0, social_user_id=0, score=score, **fields
        )
        if feed:
            UserSubscription.objects.filter(user=user, feed=feed).update(is_trained=True)
        else:
            Profile.objects.filter(user=user).update(has_scoped_classifiers=True)
        return rule


class Test_TeamRuleEstimateFocusWords(FocusWordsMixin, TestCase):
    def test_a_focus_estimate_names_the_teams_liked_rules_there_newest_first_and_nothing_that_puts_no_story_in_focus(
        self,
    ):
        council, wire = self.site("council"), self.site("wire")
        self.team_folder("Council", parent=self.city_hall, feeds=[council])
        self.add_sites(self.city_hall, wire)
        self.rule(wire, trigger="every", phone=True)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.city.pk]}])
        self.follow(self.rosa, self.city)
        # test_team_notify_estimate.py: what puts no story of City Hall in Focus for the team, made first so that
        # a mistake would show at the front of the newest.
        self.rule_of(MClassifierTitle, self.owner, self.city, score=-1, title="parade")
        self.rule_of(MClassifierTitle, self.owner, self.harbor, title="ferry")
        self.rule_of(MClassifierTitle, self.owner, wire, title="wire story")
        self.rule_of(MClassifierTitle, self.owner, None, title="storm", scope="global")
        self.rule_of(MClassifierTitle, self.owner, None, title="desk", scope="folder", folder_name="Desk")
        self.rule_of(MClassifierTitle, self.rosa, self.city, title="rosa's own")
        MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=self.city.pk, prompt="hidden prompt", classifier_type="hidden"
        )
        # test_team_notify_estimate.py: and what the team likes there, oldest first.
        self.rule_of(MClassifierTitle, self.owner, self.city, title="port expansion")
        self.rule_of(MClassifierAuthor, self.owner, council, author="Ana Ruiz")
        self.rule_of(MClassifierTag, self.owner, None, tag="zoning", scope="folder", folder_name=CITY_HALL)
        self.rule_of(MClassifierTitle, self.owner, self.city, title="^Budget", is_regex=True)
        self.rule_of(MClassifierUrl, self.owner, council, url="/hearings/")
        MClassifierPrompt.objects.create(
            user_id=self.owner.pk,
            feed_id=self.city.pk,
            prompt="zoning decisions",
            classifier_type="focus",
            include_images=True,
        )
        # test_team_notify_estimate.py: City Hall's sites have no stories, so no verdict is cached, and none is asked.
        self.patch(MClassifierPrompt, "classify_stories", side_effect=AssertionError("a filter was run"))

        focus = self.estimate(self.rosa, self.city_hall, "focus")
        every = self.estimate(self.rosa, self.city_hall, "every")
        off = self.estimate(self.rosa, self.city_hall, "off")
        with patch.object(Profile, "can_use_ai_classifiers", new_callable=PropertyMock, return_value=False):
            without_credits = self.estimate(self.rosa, self.city_hall, "focus")

        self.assertEqual(
            focus["liked"],
            [
                {"kind": "image_prompt", "value": "zoning decisions", "is_regex": False},
                {"kind": "url", "value": "/hearings/", "is_regex": False},
                {"kind": "title", "value": "^Budget", "is_regex": True},
                {"kind": "tag", "value": "zoning", "is_regex": False},
                {"kind": "author", "value": "Ana Ruiz", "is_regex": False},
            ],
        )
        self.assertEqual(focus["liked_rule_count"], 6)
        self.assertEqual(
            ([liked["value"] for liked in without_credits["liked"]], without_credits["liked_rule_count"]),
            (["/hearings/", "^Budget", "zoning", "Ana Ruiz", "port expansion"], 5),
        )
        for answer in (every, off):
            self.assertNotIn("liked", answer)
            self.assertNotIn("liked_rule_count", answer)


class Test_TrainerFocusRules(FocusWordsMixin, TestCase):
    """Harbor Dispatch's rules: Focus on its top level folder, every story on City Hall, Off on Council inside City
    Hall, Focus on dock, a site of City Hall, and Focus on Competitors, which only marta and the owner see. scoop is in
    City Hall and in Competitors. The team trains each site, City Hall and the top level folder."""

    def setUp(self):
        super().setUp()
        self.council, self.dock, self.scoop = self.site("council"), self.site("dock"), self.site("scoop")
        self.council_folder = self.team_folder("Council", parent=self.city_hall, feeds=[self.council])
        self.add_sites(self.city_hall, self.dock, self.scoop)
        self.add_sites(self.competitors, self.scoop)
        UserSubscription.objects.filter(user=self.owner, feed=self.dock).update(user_title="Dock desk")
        self.sites = (self.harbor, self.city, self.council, self.dock, self.scoop, self.rival)
        for feed in self.sites:
            self.rule_of(MClassifierTitle, self.owner, feed, title="liked on %s" % feed.feed_title)
        for folder_name in ("Harbor Dispatch", CITY_HALL):
            self.rule_of(
                MClassifierTitle, self.owner, None, title=folder_name, scope="folder", folder_name=folder_name
            )

    def make_rules(self):
        self.top_rule = self.rule(self.root, trigger="focus", phone=True)
        self.rule(self.city_hall, trigger="every", phone=True)
        self.rule(self.council_folder, trigger="off")
        self.dock_rule = self.rule(self.dock, trigger="focus", phone=True)
        self.competitors_rule = self.rule(self.competitors, trigger="focus", phone=True)

    def answers(self, user):
        """{feed title: (the focus_rule of each of the three trainer answers)} of every site the person sees, and the
        listing's team folder rules' focus_places by their titles."""
        listing = self.reader_get(user, "all_classifiers")
        listed = {feed["feed_id"]: feed for folder in listing["folders"] for feed in folder["feeds"]}
        answers = {}
        for feed in self.sites:
            if feed.pk not in listed:
                continue
            trainer = self.reader_get(user, "feeds_trainer", feed_id=feed.pk)
            site = json.decode(self.client_for(user).get("/classifier/%s" % feed.pk).content)
            answers[feed.feed_title] = (
                trainer[0].get("focus_rule"),
                site.get("focus_rule"),
                listed[feed.pk].get("focus_rule"),
            )
        places = {
            entry["title"]: [place["title"] for place in entry.get("focus_places", [])]
            for entry in listing["scoped_classifiers"]["titles"]
        }
        return answers, places

    def rule_map_commands(self, user, path, data=None):
        _, commands = self.record(user, path, data or {})
        return [command for command in commands if any("team:nmap" in part for part in command)]

    def test_each_trainer_answer_names_the_focus_rule_a_team_sites_training_sends_and_no_other_rule(self):
        self.make_rules()

        rosa, rosa_places = self.answers(self.rosa)
        marta, marta_places = self.answers(self.marta)

        top = {
            "rule_id": self.top_rule.pk,
            "place": {"kind": "folder", "folder_id": self.root.pk, "folder_path": []},
            "title": "Harbor Dispatch",
        }
        dock = {
            "rule_id": self.dock_rule.pk,
            "place": {
                "kind": "site",
                "feed_id": self.dock.pk,
                "feed_title": "dock",
                "folder_ids": [self.city_hall.pk],
            },
            "title": "Dock desk",
        }
        competitors = {
            "rule_id": self.competitors_rule.pk,
            "place": {"kind": "folder", "folder_id": self.competitors.pk, "folder_path": ["Competitors"]},
            "title": "Competitors",
        }
        self.assertEqual(
            rosa,
            {
                "harbor": (top,) * 3,
                "city": (None,) * 3,
                "council": (None,) * 3,
                "dock": (dock,) * 3,
                "scoop": (None,) * 3,
            },
        )
        self.assertEqual(marta["scoop"], (competitors,) * 3)
        self.assertEqual(marta["rival"], (competitors,) * 3)
        self.assertEqual(rosa_places, {"Harbor Dispatch": ["Harbor Dispatch"], CITY_HALL: ["Dock desk"]})
        self.assertEqual(marta_places[CITY_HALL], ["Dock desk", "Competitors"])

    def test_the_trainer_reads_the_rule_map_once_for_every_site_and_not_at_all_for_a_team_that_never_had_a_rule(
        self,
    ):
        self.assertIsNone(Team.objects.get(pk=self.team.pk).notifications_version)
        never = {
            path: self.rule_map_commands(self.rosa, path, data)
            for path, data in (
                ("/reader/all_classifiers", {}),
                ("/reader/feeds_trainer", {"feed_id": self.dock.pk}),
                ("/classifier/%s" % self.dock.pk, {}),
            )
        }
        self.assertEqual(never, {path: [] for path in never})

        self.make_rules()
        self.answers(self.rosa)
        # test_team_notify_estimate.py: the trainer's site by site list holds the sites it has yet to train.
        UserSubscription.objects.filter(user=self.owner).update(is_trained=False)
        Feed.objects.filter(pk__in=[feed.pk for feed in self.sites]).update(stories_last_month=5)
        trainer = self.reader_get(self.rosa, "feeds_trainer")

        self.assertEqual(len(trainer), 5)
        self.assertEqual(len(self.rule_map_commands(self.rosa, "/reader/all_classifiers")), 1)
        self.assertEqual(len(self.rule_map_commands(self.rosa, "/reader/feeds_trainer")), 1)
