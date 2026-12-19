"""More like this and Less like this (apps/relevance/feedback.py, apps/relevance/views.py): who may press, where a
press is kept, who sees it in their story lists, its history, and what story lists cost for each kind of account."""

import copy
import datetime
import threading
import time
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import baseconv
from pymongo.collection import Collection
from pymongo.errors import AutoReconnect, DuplicateKeyError

from apps.analyzer.models import MClassifierTitle
from apps.profile.models import Profile
from apps.relevance import feedback
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.feedback import (
    HISTORY_CURSOR_SECONDS,
    HISTORY_PAGE_SIZE,
    _save_press,
)
from apps.relevance.models import (
    SCOPE_PERSONAL,
    MRelevanceFeedback,
    MRelevanceProfile,
    cleared_presses_key,
    delete_account_relevance,
)
from apps.relevance.test_access import RelevanceMixin
from apps.rss_feeds.models import MStarredStory, MStory
from apps.team.tests import PLANS
from utils import json_functions as json


class FeedbackMixin(RelevanceMixin):
    def relevance(self, user, path, method="post", client=None, **data):
        client = client or self.client_for(User.objects.get(pk=user.pk))
        response = getattr(client, method)("/relevance/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def press(self, user, story, value, **data):
        story_hash = story if isinstance(story, str) else story.story_hash
        return self.relevance(user, "feedback", story_hash=story_hash, value=value, **data)

    def pressed(self, user, story, value):
        response = self.press(user, story, value)
        self.assertEqual(response["code"], 1, response)
        return response

    def history(self, user, **params):
        return self.relevance(user, "history", method="get", **params)

    def presses(self, story):
        """{(account, scope): (value, who pressed)} of every press on a story."""
        return {
            (press.account_id, press.scope): (press.value, press.user_id)
            for press in MRelevanceFeedback.objects(story_hash=story.story_hash)
        }

    def votes(self, stories):
        return {
            story["story_title"]: story["relevance_vote"] for story in stories if "relevance_vote" in story
        }

    def river_votes(self, user, *feeds):
        return self.votes(self.river(user, *feeds, read_filter="all")["stories"])

    def site_votes(self, user, feed):
        return self.votes(self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"])

    def votes_by_hash(self, user, *stories):
        return self.votes(
            self.reader_get(user, "river_stories", h=[story.story_hash for story in stories])["stories"]
        )


class Test_RelevanceFeedback(FeedbackMixin, TestCase):
    def test_an_account_without_relevance_is_refused_before_anything_is_asked(self):
        for plan in ("free", "premium"):
            user, site = self.solo[plan]
            story = self.story(site, "Story %s" % plan)
            for path, method, data in (
                ("feedback", "post", {"story_hash": story.story_hash, "value": 1}),
                ("history", "get", {"scope": "personal"}),
            ):
                client = self.client_for(user)
                session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
                with self.subTest(
                    plan=plan, path=path
                ), self.mongo_calls() as calls, self.redis_commands() as commands, CaptureQueriesContext(
                    connection
                ) as queries:
                    response = self.relevance(user, path, method=method, client=client, **data)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_allowed"))
                self.assertEqual(calls, [])
                # apps/relevance/test_feedback.py: only the session, the account and its plan are read, as every
                # request reads them.
                self.assertEqual([command for command in commands if session_key not in command], [])
                self.assertEqual(
                    [
                        query["sql"]
                        for query in queries.captured_queries
                        if not any(
                            table in query["sql"]
                            for table in ('"auth_user"', '"django_session"', '"profile_profile"')
                        )
                    ],
                    [],
                )
        self.assertEqual(MRelevanceFeedback.objects(account_id__gte=self.owner.pk).count(), 0)

    def test_a_press_saves_a_second_replaces_and_zero_clears_and_nothing_else_changes(self):
        user, site = self.solo["archive"]
        story = self.story(site, "Ferry delays")
        MStory.objects(story_hash=story.story_hash).update(set__story_author_name="Jane Doe")
        key = (user.pk, SCOPE_PERSONAL)

        pressed = self.pressed(user, story, 1)
        self.assertEqual(
            (pressed["story_hash"], pressed["value"], pressed["scope"]), (story.story_hash, 1, "personal")
        )
        self.assertEqual(self.presses(story), {key: (1, user.pk)})
        press = MRelevanceFeedback.objects.get(story_hash=story.story_hash)
        self.assertEqual(
            (
                press.story_feed_id,
                press.story_title,
                press.story_permalink,
                press.story_author,
                press.story_date,
            ),
            (
                site.pk,
                "Ferry delays",
                story.story_permalink,
                "Jane Doe",
                MStory.objects.get(story_hash=story.story_hash).story_date,
            ),
        )
        self.assertEqual(
            list(MRelevanceProfile.objects(account_id=user.pk).values_list("scope")), ["personal"]
        )
        self.assertEqual(self.using_relevance(), {user.pk})
        self.assertEqual(self.river_votes(user, site), {"Ferry delays": 1})
        self.assertEqual(self.site_votes(user, site), {"Ferry delays": 1})

        self.pressed(user, story, -1)
        self.assertEqual(self.presses(story), {key: (-1, user.pk)})
        self.assertEqual(self.site_votes(user, site), {"Ferry delays": -1})

        self.pressed(user, story, 0)
        self.assertEqual(self.presses(story), {})
        self.assertEqual(self.river_votes(user, site), {})

        # apps/relevance/test_feedback.py: a press trains nothing, reads nothing and saves nothing.
        self.pressed(user, story, -1)
        river = self.river(user, site, read_filter="unread")["stories"]
        self.assertEqual([(s["story_title"], s["read_status"]) for s in river], [("Ferry delays", 0)])
        self.assertEqual(MClassifierTitle.objects(user_id=user.pk).count(), 0)
        self.assertEqual(MStarredStory.objects(user_id=user.pk).count(), 0)

    def test_a_malformed_or_unknown_story_or_choice_is_refused(self):
        user, site = self.solo["archive"]
        story = self.story(site, "Ferry delays")
        for story_hash, value, reason in (
            ("ferry", 1, "invalid"),
            ("%s:abc" % site.pk, 1, "invalid"),
            ("%s\n" % story.story_hash, 1, "invalid"),
            (story.story_hash, 2, "invalid"),
            (story.story_hash, "true", "invalid"),
            (story.story_hash, "", "invalid"),
            ("%s:ffffff" % site.pk, 1, "not_found"),
            ("%s:ffffff" % site.pk, 0, "not_found"),
        ):
            with self.subTest(story_hash=story_hash, value=value):
                response = self.press(user, story_hash, value)
                self.assertEqual((response["code"], response["reason"]), (-1, reason))
        self.assertEqual(MRelevanceFeedback.objects(account_id=user.pk).count(), 0)
        self.assertEqual(MRelevanceProfile.objects(account_id=user.pk).count(), 0)
        self.assertEqual(self.using_relevance(), set())

    def test_a_press_on_a_site_the_person_does_not_read_is_refused(self):
        archive = self.solo["archive"][0]
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop")
        for user, story in ((archive, fair), (self.rosa, scoop), (self.tomas, scoop)):
            with self.subTest(user=user.username, story=story.story_title):
                response = self.press(user, story, 1)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_readable"))
        self.assertEqual(MRelevanceFeedback.objects(account_id__gte=self.owner.pk).count(), 0)

        self.assertEqual(self.pressed(self.marta, scoop, 1)["scope"], "team")
        self.assertEqual(self.presses(scoop), {(self.owner.pk, self.team_scope): (1, self.marta.pk)})

    def test_a_press_on_a_team_site_is_the_teams_and_shows_to_everyone_who_sees_the_site(self):
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop", 2)
        storm, column = self.story(self.weather, "Storm watch", 3), self.story(self.hers, "Her column", 4)
        team = (self.owner.pk, self.team_scope)

        self.assertEqual(self.pressed(self.rosa, fair, 1)["scope"], "team")
        self.assertEqual(self.presses(fair), {team: (1, self.rosa.pk)})
        self.pressed(self.marta, scoop, -1)
        self.pressed(self.owner, storm, 1)
        self.pressed(self.rosa, column, -1)
        self.assertEqual(self.presses(storm), {(self.owner.pk, SCOPE_PERSONAL): (1, self.owner.pk)})
        self.assertEqual(self.presses(column), {(self.rosa.pk, SCOPE_PERSONAL): (-1, self.rosa.pk)})

        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.river_votes(user, self.harbor)["Harbor fair"], 1)
                self.assertEqual(self.site_votes(user, self.harbor), {"Harbor fair": 1})
        # apps/relevance/test_feedback.py: the owner's list mixes their own site and the team's, each with its press.
        self.assertEqual(
            self.river_votes(self.owner, self.weather, self.harbor, self.rival),
            {"Harbor fair": 1, "Rival scoop": -1, "Storm watch": 1},
        )
        self.assertEqual(self.river_votes(self.marta, self.rival), {"Rival scoop": -1})
        self.assertEqual(
            self.votes_by_hash(self.rosa, fair, scoop, storm, column), {"Harbor fair": 1, "Her column": -1}
        )
        self.assertEqual(self.votes_by_hash(self.tomas, fair, scoop, storm, column), {"Harbor fair": 1})
        self.assertEqual(self.votes_by_hash(self.solo["archive"][0], fair, scoop, storm, column), {})

        # apps/relevance/test_feedback.py: any teammate who sees the site switches or clears the team's press.
        self.pressed(self.tomas, fair, -1)
        self.assertEqual(self.presses(fair), {team: (-1, self.tomas.pk)})
        self.pressed(self.marta, fair, 0)
        self.assertEqual(self.presses(fair), {})

    def test_two_teammates_pressing_one_story_at_once_end_with_one_press_and_who_made_it(self):
        fair = self.story(self.harbor, "Harbor fair")
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        self.pressed(self.rosa, fair, 1)
        self.pressed(self.tomas, fair, -1)
        self.assertEqual(self.presses(fair), {team: (-1, self.tomas.pk)})
        MRelevanceFeedback.objects(story_hash=fair.story_hash).delete()

        presses = [(1, self.rosa.pk), (-1, self.tomas.pk)] * 5
        start, failures = threading.Barrier(len(presses)), []

        def press(value, user_id):
            start.wait()
            try:
                _save_press(team, fair.story_hash, value, user_id, fair)
            except Exception as error:
                failures.append(error)

        threads = [threading.Thread(target=press, args=pressed) for pressed in presses]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(failures, [])
        self.assertIn(list(self.presses(fair).items()), [[(team, pressed)] for pressed in set(presses)])

    def test_two_first_presses_on_one_story_at_once_end_as_one_press_without_an_error(self):
        fair = self.story(self.harbor, "Harbor fair")
        team = (self.owner.pk, self.team_scope)
        update_one = Collection.update_one
        raced = []

        def another_press_first(collection, query, update, *args, **kwargs):
            """The first upsert of the press and of its profile each find another press's insert just ahead of
            theirs, and the database refuses the second insert as it does."""
            if kwargs.get("upsert") and collection.name not in raced:
                raced.append(collection.name)
                competing = copy.deepcopy(update)
                if "value" in competing.get("$set", {}):
                    competing["$set"].update(value=-1, user_id=self.tomas.pk)
                update_one(collection, query, competing, *args, **kwargs)
                raise DuplicateKeyError("E11000 duplicate key error collection: %s" % collection.name, 11000)
            return update_one(collection, query, update, *args, **kwargs)

        with patch.object(Collection, "update_one", another_press_first):
            self.pressed(self.rosa, fair, 1)

        self.assertEqual(sorted(raced), ["relevance_feedback", "relevance_profile"])
        self.assertEqual(self.presses(fair), {team: (1, self.rosa.pk)})
        self.assertEqual(
            MRelevanceProfile.objects(account_id=self.owner.pk, scope=self.team_scope).count(), 1
        )

    def test_a_press_in_a_persons_own_history_is_switched_and_cleared_there_after_its_site_joins_a_team_folder(
        self,
    ):
        column, scoop = self.story(self.hers, "Her column"), self.story(self.rival, "Rival scoop")
        team, rosas = (self.owner.pk, self.team_scope), (self.rosa.pk, SCOPE_PERSONAL)
        self.pressed(self.rosa, column, 1)
        self.add_sites(self.root, self.hers)
        self.assertEqual(self.pressed(self.tomas, column, -1)["scope"], "team")
        self.assertEqual(self.presses(column), {rosas: (1, self.rosa.pk), team: (-1, self.tomas.pk)})
        listed = self.history(self.rosa, scope="personal")["presses"]
        self.assertEqual([(press["story_title"], press["value"]) for press in listed], [("Her column", 1)])

        switched = self.press(self.rosa, column, -1, scope="personal")
        self.assertEqual((switched["code"], switched["scope"]), (1, "personal"))
        self.assertEqual(self.presses(column), {rosas: (-1, self.rosa.pk), team: (-1, self.tomas.pk)})
        self.assertEqual(self.press(self.rosa, column, 0, scope="personal")["code"], 1)
        self.assertEqual(self.presses(column), {team: (-1, self.tomas.pk)})
        for user in (self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.site_votes(user, self.hers), {"Her column": -1})

        # apps/relevance/test_feedback.py: a person's own profile makes no new press on a site the team ranks, and
        # the team's changes nothing on a site in a folder hidden from them, a press already there included.
        self.pressed(self.marta, scoop, 1)
        for story, value, scope in ((column, 1, "personal"), (scoop, 0, "team")):
            with self.subTest(story=story.story_title, scope=scope):
                response = self.press(self.rosa, story, value, scope=scope)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_readable"))
        for scope in (self.team_scope, "everyone"):
            with self.subTest(scope=scope):
                response = self.press(self.rosa, column, 0, scope=scope)
                self.assertEqual((response["code"], response["reason"]), (-1, "invalid_scope"))
        self.assertEqual(self.presses(column), {team: (-1, self.tomas.pk)})
        self.assertEqual(self.presses(scoop), {team: (1, self.marta.pk)})

    def test_a_press_on_a_story_that_expires_is_still_listed_and_can_be_switched_and_cleared(self):
        user, site = self.solo["archive"]
        story = self.story(site, "Ferry delays")
        self.pressed(user, story, 1)
        MStory.objects(story_hash=story.story_hash).delete()

        def listed():
            return [(p["story_title"], p["value"]) for p in self.history(user, scope="personal")["presses"]]

        self.assertEqual(listed(), [("Ferry delays", 1)])
        self.pressed(user, story.story_hash, -1)
        self.assertEqual(listed(), [("Ferry delays", -1)])
        self.pressed(user, story.story_hash, 0)
        self.assertEqual(listed(), [])
        # apps/relevance/test_feedback.py: pressing it again, the undo of the clear, makes it again from what it kept.
        self.pressed(user, story.story_hash, 1)
        self.assertEqual(listed(), [("Ferry delays", 1)])
        never = "%s:abcdef" % site.pk
        response = self.press(user, never, 1)
        self.assertEqual((response["code"], response["reason"]), (-1, "not_found"))

        # apps/relevance/test_feedback.py: a press of their own stays theirs to change after they stop following.
        followed = self.story(site, "Pier repairs")
        self.pressed(user, followed, 1)
        user.subscriptions.all().delete()
        self.pressed(user, followed, -1)
        self.assertEqual(self.presses(followed), {(user.pk, SCOPE_PERSONAL): (-1, user.pk)})


class Test_RelevanceHistory(FeedbackMixin, TestCase):
    def test_the_history_pages_newest_first_with_a_cursor_only_for_its_account_and_list(self):
        user, site = self.solo["archive"]
        now = datetime.datetime.utcnow()
        # apps/relevance/test_feedback.py: presses at one moment, and an older one, so paging must break ties.
        for number in range(HISTORY_PAGE_SIZE + 2):
            self.press_document(user, SCOPE_PERSONAL, user, "%s:%06x" % (site.pk, number), updated_date=now)
        self.press_document(
            user, SCOPE_PERSONAL, user, "%s:ffffff" % site.pk, updated_date=now - self.days(1)
        )

        first = self.history(user, scope="personal")
        self.assertEqual(len(first["presses"]), HISTORY_PAGE_SIZE)
        second = self.history(user, scope="personal", cursor=first["next_cursor"])
        self.assertIsNone(second["next_cursor"])
        listed = [press["story_hash"] for press in first["presses"] + second["presses"]]
        self.assertEqual(len(set(listed)), HISTORY_PAGE_SIZE + 3)
        self.assertEqual(listed[-1], "%s:ffffff" % site.pk)
        self.assertEqual(first["feeds"][str(site.pk)]["feed_title"], site.feed_title)
        self.assertEqual({press["username"] for press in first["presses"]}, {user.username})

        self.press_document(self.owner, SCOPE_PERSONAL, self.owner, "%s:aaaaaa" % self.weather.pk)
        for number in range(HISTORY_PAGE_SIZE + 1):
            self.press_document(self.owner, self.team_scope, self.rosa, "%s:%06x" % (self.harbor.pk, number))
        owners = self.history(self.owner, scope="team")["next_cursor"]
        rosas = self.history(self.rosa, scope="team")["next_cursor"]
        for who, params in (
            (self.solo["pro"][0], {"scope": "personal", "cursor": first["next_cursor"]}),
            (self.owner, {"scope": "personal", "cursor": owners}),
            (self.tomas, {"scope": "team", "cursor": rosas}),
            (user, {"scope": "personal", "cursor": first["next_cursor"][:-2]}),
        ):
            with self.subTest(user=who.username, params=params):
                response = self.history(who, **params)
                self.assertEqual((response["code"], response["reason"]), (-1, "cursor_expired"))
        self.assertEqual(len(self.history(self.owner, scope="team", cursor=owners)["presses"]), 1)

        # apps/relevance/test_feedback.py: a cursor given out more than an hour ago.
        stamped = baseconv.base62.encode(int(time.time()) - HISTORY_CURSOR_SECONDS - 60)
        with patch.object(signing.TimestampSigner, "timestamp", return_value=stamped):
            stale = self.history(user, scope="personal")["next_cursor"]
        response = self.history(user, scope="personal", cursor=stale)
        self.assertEqual((response["code"], response["reason"]), (-1, "cursor_expired"))
        response = self.history(user, scope="team")
        self.assertEqual((response["code"], response["reason"]), (-1, "no_team"))

    def test_a_teammates_team_history_lists_only_presses_on_sites_they_see_and_who_made_each(self):
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop", 2)
        self.pressed(self.marta, scoop, -1)
        self.pressed(self.marta, fair, 1)
        self.pressed(self.owner, self.story(self.weather, "Storm watch", 3), 1)

        def listed(user, scope="team"):
            return [
                (press["story_title"], press["value"], press["username"])
                for press in self.history(user, scope=scope)["presses"]
            ]

        both = [("Harbor fair", 1, "marta"), ("Rival scoop", -1, "marta")]
        self.assertEqual(listed(self.owner), both)
        self.assertEqual(listed(self.marta), both)
        self.assertEqual(listed(self.rosa), [("Harbor fair", 1, "marta")])
        self.assertEqual(listed(self.owner, "personal"), [("Storm watch", 1, "owner")])
        self.assertEqual(listed(self.marta, "personal"), [])


class Test_RelevanceVoteCost(FeedbackMixin, TestCase):
    """What relevance adds to a story list: nothing for an account without it, one Redis command for whether its
    profiles' accounts use relevance, and once one does, one query for the presses on the page."""

    def relevance_cost(self, user, path, **data):
        """(the Redis commands on the accounts that use relevance, the queries for presses) of one story list."""
        with self.mongo_calls() as calls, self.redis_commands() as commands:
            self.reader_get(user, path, read_filter="all", **data)
        return (
            [command for command in commands if "RLVa" in command],
            [call for call in calls if call[0] == MRelevanceFeedback._get_collection_name()],
        )

    def lists(self, user, *feeds):
        return (
            ("river", "river_stories", {"feeds": [feed.pk for feed in feeds]}),
            ("site", "feed/%s" % feeds[0].pk, {}),
        )

    def test_an_account_pays_for_relevance_only_once_it_has_it_and_queries_presses_only_once_it_pressed(self):
        for plan in ("free", "premium", "archive", "pro"):
            user, site = self.solo[plan]
            self.story(site, "Story %s" % plan)
            for name, path, data in self.lists(user, site):
                with self.subTest(plan=plan, list=name):
                    commands, queries = self.relevance_cost(user, path, **data)
                    expected = [] if plan in ("free", "premium") else [["ZMSCORE", "RLVa", str(user.pk)]]
                    self.assertEqual((commands, queries), (expected, []))

        archive, site = self.solo["archive"]
        self.pressed(archive, MStory.objects(story_feed_id=site.pk).first(), 1)
        for name, path, data in self.lists(archive, site):
            with self.subTest(plan="archive that pressed", list=name):
                commands, queries = self.relevance_cost(archive, path, **data)
                self.assertEqual(len(commands), 1)
                self.assertEqual(queries, [("relevance_feedback", "find")])

        # apps/relevance/test_feedback.py: one lookup and one query for a list of her own site and the team's.
        self.pressed(self.rosa, self.story(self.hers, "Her column"), 1)
        self.pressed(self.rosa, self.story(self.harbor, "Harbor fair"), 1)
        commands, queries = self.relevance_cost(
            self.rosa, "river_stories", feeds=[self.hers.pk, self.harbor.pk]
        )
        self.assertEqual(commands, [["ZMSCORE", "RLVa", str(self.owner.pk), str(self.rosa.pk)]])
        self.assertEqual(queries, [("relevance_feedback", "find")])

        # apps/relevance/test_feedback.py: an account that leaves Premium Archive keeps its presses and pays nothing.
        Profile.objects.filter(user=archive).update(**PLANS["premium"])
        for name, path, data in self.lists(archive, site):
            with self.subTest(plan="archive that left", list=name):
                self.assertEqual(self.relevance_cost(archive, path, **data), ([], []))
                self.assertEqual(self.site_votes(archive, site), {})


# apps/relevance/test_feedback.py: the history's counts and gone stories, in an id block of their own.
HISTORY_COUNTS_IDS = (("auth_user", 924300), ("feeds", 992004300), ("team_team", 924300))


class Test_RelevanceHistoryCounts(FeedbackMixin, TestCase):
    first_ids = HISTORY_COUNTS_IDS

    def test_the_first_page_counts_the_lists_presses_and_the_persons_own_and_mine_lists_only_theirs(self):
        user, site = self.solo["archive"]
        for number in range(3):
            self.press_document(user, SCOPE_PERSONAL, user, "%s:%06x" % (site.pk, number))
        own = self.history(user, scope="personal")
        self.assertEqual((own["press_count"], own["own_press_count"]), (3, 3))

        now = datetime.datetime.utcnow()
        # apps/relevance/test_feedback.py: the team's presses, rosa's interleaved with marta's on harbor, which
        # everyone sees, and one of marta's on Competitors, which only marta and the owner see.
        for number in range(HISTORY_PAGE_SIZE + 1):
            self.press_document(
                self.owner,
                self.team_scope,
                self.rosa,
                "%s:a%05x" % (self.harbor.pk, number),
                updated_date=now - datetime.timedelta(minutes=2 * number),
            )
            self.press_document(
                self.owner,
                self.team_scope,
                self.marta,
                "%s:b%05x" % (self.harbor.pk, number),
                updated_date=now - datetime.timedelta(minutes=2 * number + 1),
            )
        self.press_document(self.owner, self.team_scope, self.marta, "%s:c00000" % self.rival.pk)
        everyone = 2 * (HISTORY_PAGE_SIZE + 1)

        for who, counts in (
            (self.rosa, (everyone, HISTORY_PAGE_SIZE + 1)),
            (self.marta, (everyone + 1, HISTORY_PAGE_SIZE + 2)),
            (self.owner, (everyone + 1, 0)),
            (self.tomas, (everyone, 0)),
        ):
            with self.subTest(user=who.username):
                first = self.history(who, scope="team")
                self.assertEqual((first["press_count"], first["own_press_count"]), counts)
                self.assertNotIn("press_count", self.history(who, scope="team", cursor=first["next_cursor"]))

        mine = [self.history(self.rosa, scope="team", mine="1")]
        self.assertEqual(
            (mine[0]["press_count"], mine[0]["own_press_count"]), (everyone, HISTORY_PAGE_SIZE + 1)
        )
        mine.append(self.history(self.rosa, scope="team", mine="1", cursor=mine[0]["next_cursor"]))
        self.assertIsNone(mine[1]["next_cursor"])
        listed = [press for page in mine for press in page["presses"]]
        self.assertEqual(len(listed), HISTORY_PAGE_SIZE + 1)
        self.assertEqual({press["username"] for press in listed}, {"rosa"})
        # apps/relevance/test_feedback.py: a cursor of one list pages only that list.
        every = self.history(self.rosa, scope="team")
        for params in ({"cursor": mine[0]["next_cursor"]}, {"cursor": every["next_cursor"], "mine": "1"}):
            with self.subTest(params=params):
                response = self.history(self.rosa, scope="team", **params)
                self.assertEqual((response["code"], response["reason"]), (-1, "cursor_expired"))

        # apps/relevance/test_feedback.py: the counts cost one aggregate whatever their number.
        with self.mongo_calls() as calls:
            self.history(self.marta, scope="team")
        self.assertEqual(calls.count(("relevance_feedback", "aggregate")), 1)

    def test_a_press_says_when_its_story_is_gone_and_its_clear_can_be_undone_within_the_hour(self):
        user, site = self.solo["archive"]
        kept, gone = self.story(site, "Pier repairs"), self.story(site, "Ferry delays", 2)
        self.pressed(user, kept, 1)
        self.pressed(user, gone, -1)
        MStory.objects(story_hash=gone.story_hash).delete()

        def listed():
            return {
                press["story_title"]: (press["value"], press["story_gone"])
                for press in self.history(user, scope="personal")["presses"]
            }

        self.assertEqual(listed(), {"Pier repairs": (1, False), "Ferry delays": (-1, True)})

        def snapshot():
            press = MRelevanceFeedback.objects.get(account_id=user.pk, story_hash=gone.story_hash)
            return (press.story_title, press.story_permalink, press.story_author, press.story_date)

        before = snapshot()
        self.pressed(user, gone.story_hash, 0)
        self.assertEqual(listed(), {"Pier repairs": (1, False)})
        self.pressed(user, gone.story_hash, -1)
        self.assertEqual(listed(), {"Pier repairs": (1, False), "Ferry delays": (-1, True)})
        self.assertEqual(snapshot(), before)

        # apps/relevance/test_feedback.py: the undo of a press on a site the person stopped following.
        user.subscriptions.all().delete()
        self.pressed(user, gone.story_hash, 0)
        self.pressed(user, gone.story_hash, 1)
        self.assertEqual(listed()["Ferry delays"], (1, True))

        # apps/relevance/test_feedback.py: past the hour what the press kept is gone too.
        self.pressed(user, gone.story_hash, 0)
        with patch("apps.relevance.feedback.CLEARED_PRESS_SECONDS", 0):
            response = self.press(user, gone.story_hash, 1)
        self.assertEqual((response["code"], response["reason"]), (-1, "not_found"))
        self.assertEqual(listed(), {"Pier repairs": (1, False)})

        # apps/relevance/test_feedback.py: deleting the account forgets what its cleared presses kept.
        MStory.objects(story_hash=kept.story_hash).delete()
        self.pressed(user, kept, 0)
        held = cleared_presses_key(user.pk, SCOPE_PERSONAL)
        self.assertTrue(self.relevance_redis.hexists(held, kept.story_hash))
        delete_account_relevance(user.pk)
        self.assertFalse(self.relevance_redis.exists(held))

    def cleared_on_a_gone_story(self, user, site):
        """A press of the person's, cleared once its story was gone, and the hash holding what it kept."""
        gone = self.story(site, "Ferry delays", 2)
        self.pressed(user, gone, -1)
        MStory.objects(story_hash=gone.story_hash).delete()
        self.pressed(user, gone.story_hash, 0)
        return gone.story_hash, cleared_presses_key(user.pk, SCOPE_PERSONAL)

    def test_an_undo_whose_press_fails_to_save_keeps_what_the_press_kept_and_pressing_again_restores_it(self):
        user, site = self.solo["archive"]
        story_hash, held = self.cleared_on_a_gone_story(user, site)
        entry = self.relevance_redis.hget(held, story_hash)
        self.assertTrue(entry)
        save = feedback._save_press
        failed = []

        def failing_once(*args):
            if not failed:
                failed.append(args)
                raise AutoReconnect("the press was not saved")
            return save(*args)

        with patch.object(feedback, "_save_press", side_effect=failing_once):
            with self.assertRaises(AutoReconnect):
                self.press(user, story_hash, -1)
            self.assertEqual(self.relevance_redis.hget(held, story_hash), entry)
            self.pressed(user, story_hash, -1)

        press = MRelevanceFeedback.objects.get(
            account_id=user.pk, scope=SCOPE_PERSONAL, story_hash=story_hash
        )
        self.assertEqual((press.value, press.story_title), (-1, "Ferry delays"))
        self.assertFalse(self.relevance_redis.hexists(held, story_hash))

    def test_a_clear_made_while_an_undo_saves_its_press_keeps_the_newer_entry(self):
        user, site = self.solo["archive"]
        story_hash, held = self.cleared_on_a_gone_story(user, site)
        first_entry = self.relevance_redis.hget(held, story_hash)
        save = feedback._save_press
        newer = []

        def another_undo_and_clear_first(*args):
            if not newer:
                newer.append(None)
                # apps/relevance/test_feedback.py: another undo of the clear, saved whole, and its press cleared
                # again, after this undo read what the press kept and before it saves.
                self.pressed(user, story_hash, 1)
                self.pressed(user, story_hash, 0)
                newer[0] = self.relevance_redis.hget(held, story_hash)
            return save(*args)

        with patch.object(feedback, "_save_press", side_effect=another_undo_and_clear_first):
            self.pressed(user, story_hash, -1)

        self.assertTrue(newer[0])
        self.assertNotEqual(newer[0], first_entry)
        self.assertEqual(self.relevance_redis.hget(held, story_hash), newer[0])
        press = MRelevanceFeedback.objects.get(
            account_id=user.pk, scope=SCOPE_PERSONAL, story_hash=story_hash
        )
        self.assertEqual(press.value, -1)
