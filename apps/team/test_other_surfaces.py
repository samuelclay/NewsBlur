"""The other places that read a person's sites, read state or training treat a team site the person sees as one of
their own, read through the team owner's account (apps/team/accounts.py): the briefing, Listen, search, IFTTT, the
archive assistant, blurblogs and the global shared stories, clustering and trending. Each gives a team site's stories
with the team's read state, the team's training and the team's names, and gives a team site in a folder the person
cannot see exactly what it gives for a site they do not follow."""

import datetime
import zlib
from types import SimpleNamespace
from unittest.mock import patch

import elasticsearch
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierFeed, MClassifierTitle
from apps.archive_assistant.models import (
    MArchiveAssistantUsage,
    MArchiveConversation,
    MArchiveQuery,
)
from apps.briefing.models import MBriefing
from apps.briefing.scoring import select_briefing_stories, select_global_section_stories
from apps.briefing.summary import inject_widely_covered_clusters
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.search.models import MUserSearch, SearchStory
from apps.social.models import (
    MActivity,
    MInteraction,
    MSharedStory,
    MSocialSubscription,
)
from apps.team.story_comments import MTeamComment
from apps.team.story_state import MTeamStory
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_folder_callers import CITY_HALL
from apps.team.test_marking import MarkingMixin
from apps.team.test_other_surfaces_cost import SUMMARY_HTML, OtherSurfacesMixin
from utils import json_functions as json


class ModelTurn:
    """apps/team/test_other_surfaces.py: one streamed turn of the model, as client.messages.stream() gives it: its
    events, then its final message."""

    def __init__(self, events, final_message):
        self.events = events
        self.final_message = final_message

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_message(self):
        return self.final_message


# apps/team/test_other_surfaces.py: two paragraphs, so Listen has text to read aloud.
SPOKEN = "<p>The council met on Tuesday.</p><p>It voted on the harbor budget.</p>"


class OtherSurfacesTeamMixin(OtherSurfacesMixin, MarkingMixin):
    """apps/team/test_other_surfaces.py: Harbor Dispatch as MarkingMixin has it: the owner, marta, a manager, and rosa
    and tomas, members. City Hall (city) and harbor are seen by everyone, and Competitors (rival) by marta and the
    owner only; the owner files weather in Desk of their own. The team calls harbor "Harbor Desk" and city "City
    Desk". Only the owner follows city. rosa files column of her own and harbor too, whose copy rests while it is a team site. solo is a
    Premium Pro account on no team with solo-site.

    The team's training hides "dredging" on harbor, likes "budget" in City Hall and likes "scoop" on rival. The owner's
    global training hides "storm" and rosa's hides "ferry", and neither touches a team story. tomas read Harbor fair
    and marta read Rival scoop, both for the team. tomas saved City budget vote for the team with the tag port.
    """

    def setUp(self):
        super().setUp()
        self.column, self.solo_site = self.site("column"), self.site("solo-site")
        self.own_folders(self.rosa, [self.column.pk, self.harbor.pk])
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.own_folders(self.solo, [self.solo_site.pk])
        for user in (self.rosa, self.solo):
            UserSubscription.objects.filter(user=user).update(unread_count_neutral=1)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            user_title="Harbor Desk", is_trained=True
        )
        UserSubscription.objects.filter(user=self.owner, feed=self.city).update(user_title="City Desk")
        UserSubscription.objects.filter(user=self.owner, feed=self.rival).update(is_trained=True)
        Feed.objects.filter(pk=self.city.pk).update(num_subscribers=1)
        self.city.num_subscribers = 1
        self.train(self.owner, self.harbor, "dredging", -2)
        self.train(self.owner, self.rival, "scoop", 1)
        self.train_folder(self.owner, CITY_HALL, "budget", 1)
        self.train(self.owner, None, "storm", -2)
        self.train(self.rosa, None, "ferry", -2)

        self.fair = self.story(self.harbor, "Harbor fair", days_ago=1)
        self.dredging = self.story(self.harbor, "Harbor dredging", days_ago=1.2)
        self.storm = self.story(self.harbor, "Harbor ferry storm", days_ago=1.4)
        self.budget = self.story(self.city, "City budget vote", days_ago=1.1)
        self.scoop = self.story(self.rival, "Rival scoop", days_ago=1.3)
        self.column_ferry = self.story(self.column, "Column ferry", days_ago=1.5)
        self.column_note = self.story(self.column, "Column note", days_ago=1.6)
        self.solo_story = self.story(self.solo_site, "Solo story", days_ago=1)
        self.mark_read(self.tomas, self.fair)
        self.mark_read(self.marta, self.scoop)
        self.save_for(self.tomas, self.budget, user_tags=["port"])
        self.messages.clear()

    def train(self, user, feed, title, score):
        """Training on a site, or with no site everywhere, as the trainer saves it."""
        if feed:
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=feed.pk, social_user_id=0, title=title, score=score
            )
        else:
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=0, social_user_id=0, title=title, score=score, scope="global"
            )
            Profile.objects.filter(user=user).update(has_scoped_classifiers=True)

    def save_for(self, user, story, **data):
        saved = self.reader_post(user, "mark_story_hash_as_starred", story_hash=story.story_hash, **data)
        self.assertEqual(saved["code"], 1, saved)

    def as_task_has_it(self, user):
        """The account as the briefing and archive assistant tasks have it."""
        return User.objects.select_related("profile").get(pk=user.pk)

    def by_title(self, stories, *fields):
        """{title: (field, ...)} of story payloads."""
        return {
            story["story_title"]: tuple(story.get(field) for field in fields)
            if len(fields) > 1
            else story.get(fields[0])
            for story in stories
        }


class Test_TrendingStories(OtherSurfacesTeamMixin, TestCase):
    def test_trending_stories_read_and_score_a_team_site_as_the_team_has_it(self):
        self.trending(
            "WELL_READ_KEY", self.fair, self.dredging, self.storm, self.budget, self.scoop, self.column_ferry
        )

        expected = {
            # apps/team/test_other_surfaces.py: (read, score, saved) for everyone who sees the team's sites.
            "Harbor fair": (1, 0, None),
            "Harbor dredging": (0, -2, None),
            "Harbor ferry storm": (0, 0, None),
            "City budget vote": (0, 1, True),
        }
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                trending = self.reader_get(user, "trending_stories", trending_type="well_read")
                states = self.by_title(trending["stories"], "read_status", "score", "starred")
                self.assertEqual({title: states[title] for title in expected}, expected)
                unread = self.reader_get(
                    user, "trending_stories", trending_type="well_read", read_filter="unread"
                )
                self.assertNotIn("Harbor fair", self.titles(unread["stories"]))
                self.assertNotIn(self.harbor.pk, [feed["id"] for feed in trending["feeds"]])

        # apps/team/test_other_surfaces.py: rival is a site rosa doesn't follow: her own read state, none of the
        # team's training, listed among the sites she doesn't follow. Her own column story keeps her own training.
        rosa = self.reader_get(self.rosa, "trending_stories", trending_type="well_read")
        self.assertEqual(self.by_title(rosa["stories"], "read_status", "score")["Rival scoop"], (0, 0))
        self.assertEqual(self.by_title(rosa["stories"], "score")["Column ferry"], -2)
        self.assertIn(self.rival.pk, [feed["id"] for feed in rosa["feeds"]])
        marta = self.reader_get(self.marta, "trending_stories", trending_type="well_read")
        self.assertEqual(self.by_title(marta["stories"], "read_status", "score")["Rival scoop"], (1, 1))
        self.assertEqual(
            self.by_title(rosa["stories"], "team_saved_by")["City budget vote"],
            {"user_id": self.tomas.pk, "username": "tomas"},
        )
        solo = self.reader_get(self.solo, "trending_stories", trending_type="well_read")
        self.assertEqual(
            self.by_title(solo["stories"], "read_status", "score", "starred"),
            dict.fromkeys(
                [
                    "Harbor fair",
                    "Harbor dredging",
                    "Harbor ferry storm",
                    "City budget vote",
                    "Rival scoop",
                    "Column ferry",
                ],
                (0, 0, None),
            ),
        )


class Test_BlurblogsAndGlobalSharedStories(OtherSurfacesTeamMixin, TestCase):
    def setUp(self):
        super().setUp()
        for story in (self.fair, self.scoop, self.column_note):
            self.share(self.solo, story)
        for user in (self.rosa, self.marta):
            self.follow_blurblog(user, self.solo)
        self.globally_shared(self.fair, self.budget, self.scoop, self.column_note)

    def blurblog_counts(self, user):
        socialsub = MSocialSubscription.objects.get(user_id=user.pk, subscription_user_id=self.solo.pk)
        socialsub.calculate_feed_scores(force=True)
        return socialsub.unread_count_neutral + socialsub.unread_count_positive

    def test_a_shared_story_of_a_team_site_shows_as_the_team_has_read_it_and_blurblog_counts_stay_personal(
        self,
    ):
        for user, scoop_read in ((self.rosa, 0), (self.marta, 1)):
            with self.subTest(user=user.username):
                blurblog = self.client_for(user).get(
                    "/social/stories/%s/%s" % (self.solo.pk, self.solo.username), {"read_filter": "all"}
                )
                self.assertEqual(
                    self.by_title(json.decode(blurblog.content)["stories"], "read_status"),
                    {"Harbor fair": 1, "Rival scoop": scoop_read, "Column note": 0},
                )
                river = self.client_for(user).get(
                    "/social/river_stories", {"social_user_ids": [self.solo.pk], "read_filter": "all"}
                )
                self.assertEqual(
                    self.by_title(json.decode(river.content)["stories"], "read_status"),
                    {"Harbor fair": 1, "Rival scoop": scoop_read, "Column note": 0},
                )
                global_unread = self.client_for(user).get(
                    "/social/river_stories", {"global_feed": "true", "read_filter": "unread"}
                )
                self.assertEqual(
                    sorted(self.titles(json.decode(global_unread.content)["stories"])),
                    ["City budget vote", "Column note"] + ([] if scoop_read else ["Rival scoop"]),
                )
        # apps/team/test_other_surfaces.py: what the team read is still unread in rosa's count of the blurblog, which
        # leaves out what she read on her own account, here a story the blurblog didn't share.
        self.mark_read(self.rosa, self.column_ferry)
        self.assertEqual(self.blurblog_counts(self.rosa), 3)
        solo_global = self.client_for(self.solo).get(
            "/social/river_stories", {"global_feed": "true", "read_filter": "all"}
        )
        self.assertEqual(
            set(self.by_title(json.decode(solo_global.content)["stories"], "read_status").values()), {0}
        )

    def test_a_team_comment_reaches_no_blurblog_public_comment_activity_or_interaction(self):
        self.addCleanup(lambda: MTeamComment.objects(team_id=self.team.pk).delete())
        self.addCleanup(lambda: MTeamStory.objects(team_id=self.team.pk).delete())
        # apps/team/test_other_surfaces.py: rosa shares Harbor fair on her blurblog with a comment of her own, which solo
        # follows, and talks it over with the team, mentioning tomas, who answers her.
        MSharedStory(
            user_id=self.rosa.pk,
            story_feed_id=self.fair.story_feed_id,
            story_guid=self.fair.story_guid,
            story_title=self.fair.story_title,
            story_date=self.fair.story_date,
            story_permalink=self.fair.story_permalink,
            story_content=self.fair.story_title,
            shared_date=datetime.datetime.utcnow() - datetime.timedelta(hours=1),
            comments="Worth the trip.",
            has_comments=True,
        ).save()
        self.follow_blurblog(self.solo, self.rosa)
        people = [user.pk for user in (self.owner, self.marta, self.rosa, self.tomas, self.solo)]
        public = (MSharedStory, MActivity, MInteraction)
        kept_before = [document.objects(user_id__in=people).count() for document in public]

        written = self.post(
            self.rosa,
            "stories/comment",
            story_hash=self.fair.story_hash,
            text="Team only: the fair is moving.",
            highlight="Harbor fair",
            **{"mentions[]": [str(self.tomas.pk)]}
        )
        self.assertEqual(written["code"], 1, written)
        edited = self.post(
            self.rosa,
            "stories/comment/edit",
            comment_id=written["comment"]["id"],
            text="Team only: the fair moved to Saturday.",
            **{"mentions[]": [str(self.tomas.pk)]}
        )
        self.assertEqual(edited["code"], 1, edited)
        answer = self.post(
            self.tomas,
            "stories/comment",
            story_hash=self.fair.story_hash,
            text="Team only: noted.",
            **{"mentions[]": [str(self.rosa.pk)]}
        )
        self.assertEqual(answer["code"], 1, answer)

        self.assertEqual([document.objects(user_id__in=people).count() for document in public], kept_before)
        surfaces = (
            ("blurblog stories", self.solo, "/social/stories/%s/rosa" % self.rosa.pk, {}),
            (
                "blurblog river",
                self.solo,
                "/social/river_stories",
                {"social_user_ids": [self.rosa.pk], "read_filter": "all"},
            ),
            (
                "public comments",
                self.solo,
                "/social/public_comments",
                {"feed_id": self.harbor.pk, "story_id": self.fair.story_guid},
            ),
            ("blurblog page", None, "/social/page/%s/rosa" % self.rosa.pk, {}),
            ("blurblog feed", None, "/social/rss/%s/rosa" % self.rosa.pk, {}),
            ("public activity", self.solo, "/social/activities", {"user_id": self.rosa.pk}),
            ("own activity", self.rosa, "/social/activities", {}),
            ("mentioned interactions", self.tomas, "/social/interactions", {}),
            ("answered interactions", self.rosa, "/social/interactions", {}),
        )
        for name, user, path, data in surfaces:
            with self.subTest(surface=name):
                response = self.client_for(user).get(path, data)
                self.assertEqual(response.status_code, 200)
                page = response.content.decode()
                self.assertNotIn("Team only", page)
                if "blurblog" in name or "comments" in name:
                    self.assertIn("Worth the trip.", page)

    def test_reading_a_team_story_through_a_blurblog_reads_it_for_the_team(self):
        self.share(self.solo, self.budget)
        self.r.sadd("F:%s:F" % self.rosa.pk, self.solo.pk)
        self.reader_post(
            self.rosa,
            "mark_social_stories_as_read",
            users_feeds_stories=json.encode(
                {str(self.solo.pk): {str(self.city.pk): [self.budget.story_hash]}}
            ),
        )

        global_all = self.client_for(self.tomas).get(
            "/social/river_stories", {"global_feed": "true", "read_filter": "all"}
        )
        self.assertEqual(
            self.by_title(json.decode(global_all.content)["stories"], "read_status")["City budget vote"], 1
        )


class Test_TeamClusters(OtherSurfacesTeamMixin, TestCase):
    def members(self, user, *feeds):
        """(title, {member title: (read, site name, score)}) of the story leading a cluster in a river over these
        sites, every story shown."""
        river = self.river(user, *feeds, read_filter="all")
        lead = next((story for story in river["stories"] if story.get("cluster_stories")), None)
        if lead is None:
            return None, {}
        return lead["story_title"], {
            member["story_title"]: (member["read_status"], member["feed_title"], member["score"])
            for member in lead["cluster_stories"]
        }

    def test_a_teammates_clusters_hold_the_team_sites_they_see_with_the_teams_state_training_and_names(self):
        talks = self.story(self.column, "Budget strike talks", days_ago=0.5)
        team_strike = self.story(self.city, "City budget ferry storm strike", days_ago=0.6)
        rival_strike = self.story(self.rival, "Rival budget strike", days_ago=0.7)
        self.cluster(talks, team_strike, rival_strike)
        self.mark_read(self.tomas, team_strike)

        # apps/team/test_other_surfaces.py: the team's City Hall training likes "budget", and neither the owner's
        # global "storm" nor rosa's global "ferry" touches the team's story.
        self.assertEqual(
            self.members(self.rosa, self.column),
            ("Budget strike talks", {"City budget ferry storm strike": (1, "City Desk", 1)}),
        )
        self.assertEqual(
            self.members(self.marta, self.city),
            ("City budget ferry storm strike", {"Rival budget strike": (0, "rival", 0)}),
        )

    def test_a_story_of_a_teammates_own_site_off_a_team_sites_page_keeps_their_own_state_and_name(self):
        pier = self.story(self.harbor, "Harbor pier strike", days_ago=0.5)
        column_pier = self.story(self.column, "Column budget pier strike", days_ago=0.6)
        self.cluster(pier, column_pier)
        UserSubscription.objects.filter(user=self.rosa, feed=self.column).update(user_title="My Column")

        self.assertEqual(
            self.members(self.rosa, self.harbor),
            ("Harbor pier strike", {"Column budget pier strike": (0, "My Column", 0)}),
        )
        self.mark_read(self.rosa, column_pier)
        self.assertEqual(
            self.members(self.rosa, self.harbor),
            ("Harbor pier strike", {"Column budget pier strike": (1, "My Column", 0)}),
        )

        self.assertEqual(
            self.members(self.rosa, self.column),
            ("Column budget pier strike", {"Harbor pier strike": (0, "Harbor Desk", 0)}),
        )
        # apps/team/test_other_surfaces.py: muted for the team, harbor leaves rosa's clusters as any muted site does,
        # though her own copy of it, resting while it is a team site, is active.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(active=False)
        self.assertEqual(self.members(self.rosa, self.column), (None, {}))


class Test_TeamBriefing(OtherSurfacesTeamMixin, TestCase):
    def test_a_teammates_briefing_takes_the_team_sites_they_see_as_their_own(self):
        now = datetime.datetime.now()
        selected = select_briefing_stories(
            self.rosa.pk,
            now - datetime.timedelta(days=7),
            now,
            max_stories=20,
            include_read=True,
            user=self.as_task_has_it(self.rosa),
        )
        by_hash = {story["story_hash"]: story for story in selected}
        titles = {
            story.story_hash: story.story_title for story in MStory.objects(story_hash__in=list(by_hash))
        }
        picked = {
            titles[story_hash]: (story["is_read"], story["classifier_matches"])
            for story_hash, story in by_hash.items()
        }

        self.assertEqual(
            picked,
            {
                "Harbor fair": (True, []),
                "Harbor ferry storm": (False, []),
                "City budget vote": (False, ["title:budget"]),
                "Column note": (False, []),
            },
        )

        marta = select_briefing_stories(
            self.marta.pk,
            now - datetime.timedelta(days=7),
            now,
            max_stories=20,
            include_read=True,
            user=self.as_task_has_it(self.marta),
        )
        marta_titles = {
            story.story_title for story in MStory.objects(story_hash__in=[s["story_hash"] for s in marta])
        }
        self.assertIn("Rival scoop", marta_titles)

    def test_a_teammates_focus_briefing_takes_the_sites_the_team_likes_and_not_those_they_liked_alone(self):
        self.addCleanup(lambda: MClassifierFeed.objects(user_id__in=[self.owner.pk, self.rosa.pk]).delete())
        for user, feed in ((self.owner, self.city), (self.rosa, self.harbor), (self.rosa, self.column)):
            MClassifierFeed.objects.create(user_id=user.pk, feed_id=feed.pk, social_user_id=0, score=1)

        now = datetime.datetime.now()
        selected = select_briefing_stories(
            self.rosa.pk,
            now - datetime.timedelta(days=7),
            now,
            max_stories=20,
            read_filter="focus",
            include_read=True,
            user=self.as_task_has_it(self.rosa),
        )

        picked = MStory.objects(story_hash__in=[story["story_hash"] for story in selected])
        self.assertEqual(sorted(story.story_title for story in picked), ["City budget vote", "Column note"])

    def test_a_team_sites_opens_are_weighed_against_the_teams_other_sites(self):
        story_date = datetime.datetime.now() - datetime.timedelta(hours=12)
        own, team = self.story(self.column, "Column dawn"), self.story(self.harbor, "Harbor dawn")
        for story in (own, team):
            MStory.objects(story_hash=story.story_hash).update(story_date=story_date)
            self.r.zadd("zF:%s" % story.story_feed_id, {story.story_hash: int(story_date.timestamp())})
        UserSubscription.objects.filter(user=self.rosa, feed=self.column).update(feed_opens=2)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(feed_opens=40)

        now = datetime.datetime.now()
        selected = select_briefing_stories(
            self.rosa.pk,
            now - datetime.timedelta(days=1),
            now,
            max_stories=20,
            user=self.as_task_has_it(self.rosa),
        )
        scores = {story["story_hash"]: story["score"] for story in selected}
        self.assertAlmostEqual(scores[own.story_hash], scores[team.story_hash])

    def test_the_briefing_task_its_global_sections_and_its_page_read_team_sites_through_the_owner(self):
        self.cluster(self.budget, self.storm, self.scoop)
        # apps/team/test_other_surfaces.py: a story of city, a team site rosa doesn't follow herself, in a cluster
        # with one of her briefing's stories.
        recount = self.story(self.city, "City recount", days_ago=2)
        self.cluster(self.fair, recount)
        self.trending("WELL_READ_KEY", self.fair, self.budget, self.scoop)
        for user in (self.rosa, self.marta):
            self.briefing_feed(user)
            self.weekly_briefing(user)

        global_sections = select_global_section_stories(self.rosa.pk, user=self.as_task_has_it(self.rosa))
        self.assertEqual(
            {story["story_hash"] for story in global_sections if story["category"] == "widely_read"},
            {self.budget.story_hash, self.scoop.story_hash},
        )

        made = self.generate_briefing(self.rosa.pk, self.budget)
        summary, curated = made.args[2], made.args[4]
        self.assertIn(self.budget.story_hash, curated)
        self.assertNotIn(self.dredging.story_hash, curated)
        # apps/team/test_other_surfaces.py: the widely covered story's cluster, of the sites rosa reads.
        self.assertIn(self.storm.story_hash, summary)
        self.assertNotIn(self.scoop.story_hash, summary)
        marta_summary = self.generate_briefing(self.marta.pk, self.budget).args[2]
        self.assertIn(self.scoop.story_hash, marta_summary)

        MBriefing(
            user_id=self.rosa.pk,
            curated_story_hashes=[self.budget.story_hash, self.fair.story_hash, self.column_note.story_hash],
            briefing_date=datetime.datetime.utcnow() - datetime.timedelta(days=10),
            status="complete",
        ).save()
        page = json.decode(self.client_for(self.rosa).get("/briefing/stories").content)
        stories = page["briefings"][0]["curated_stories"]
        self.assertEqual(
            self.by_title(stories, "read_status", "feed_title"),
            {
                "City budget vote": (0, "City Desk"),
                "Harbor fair": (1, "Harbor Desk"),
                "Column note": (0, "column"),
            },
        )
        self.assertEqual(
            {
                title: [(member["story_title"], member["feed_title"]) for member in members or []]
                for title, members in self.by_title(stories, "cluster_stories").items()
            },
            {
                "City budget vote": [("Harbor ferry storm", "Harbor Desk")],
                "Harbor fair": [("City recount", "City Desk")],
                "Column note": [],
            },
        )

    def test_widely_covered_clusters_hold_the_team_sites_a_teammate_sees_and_no_others(self):
        self.cluster(self.budget, self.fair, self.scoop)
        summary = SUMMARY_HTML % (self.budget.story_hash, self.budget.story_title)
        scored = [{"story_hash": self.budget.story_hash}]

        for user, members in ((self.rosa, {self.fair}), (self.marta, {self.fair, self.scoop})):
            with self.subTest(user=user.username):
                html, extras = inject_widely_covered_clusters(
                    summary, scored, user.pk, user=self.as_task_has_it(user)
                )
                self.assertEqual(
                    {extra["story_hash"] for extra in extras}, {story.story_hash for story in members}
                )
        html, extras = inject_widely_covered_clusters(
            summary, scored, self.solo.pk, user=self.as_task_has_it(self.solo)
        )
        self.assertEqual(extras, [])


class Test_TeamListen(OtherSurfacesTeamMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.patch_path("apps.listen.elevenlabs.is_configured", return_value=True)
        self.manifests = []
        self.addCleanup(self.delete_manifests)

    def delete_manifests(self):
        for manifest_id in self.manifests:
            self.pubsub.delete("listen:manifest:%s" % manifest_id)
        for user in (self.owner, self.marta, self.rosa, self.tomas, self.solo):
            for key in self.pubsub.scan_iter(match="listen:*:%s:*" % user.pk):
                self.pubsub.delete(key)

    def listen(self, user, story):
        answer = json.decode(
            self.client_for(user).post("/listen/manifest", {"story_hash": story.story_hash}).content
        )
        if answer.get("manifest_id"):
            self.manifests.append(answer["manifest_id"])
        return answer.get("code"), answer.get("reason")

    def spoken(self, feed, title):
        """A story with text to read aloud, its full text kept, so building its manifest never fetches its page."""
        story = self.story(feed, title)
        MStory.objects(story_hash=story.story_hash).update(
            story_content=None,
            story_content_z=zlib.compress(SPOKEN.encode()),
            original_text_z=zlib.compress(SPOKEN.encode()),
        )
        return story

    def test_a_teammate_listens_to_a_team_site_only_the_owner_follows_and_to_the_teams_saves(self):
        council, memo = self.spoken(self.city, "Council meets"), self.spoken(self.rival, "Rival memo")
        Feed.objects.filter(pk=self.rival.pk).update(num_subscribers=1)
        kept, kept_rival = self.spoken(self.harbor, "Harbor kept"), self.spoken(self.rival, "Rival kept")
        self.save_for(self.tomas, kept)
        self.save_for(self.marta, kept_rival)
        # apps/team/test_other_surfaces.py: the sites no longer keep these two; the team's saves are what is left.
        MStory.objects(story_hash__in=[kept.story_hash, kept_rival.story_hash]).delete()

        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.listen(user, council), (1, None))
                self.assertEqual(self.listen(user, kept), (1, None))
        for user, allowed in ((self.marta, True), (self.rosa, False), (self.solo, False)):
            with self.subTest(user=user.username):
                expected = (1, None) if allowed else (-1, "not_found")
                self.assertEqual(self.listen(user, memo), expected)
                self.assertEqual(self.listen(user, kept_rival), expected)
        self.assertEqual(self.listen(self.solo, council), (-1, "not_found"))


class Test_TeamSearch(OtherSurfacesTeamMixin, TestCase):
    def found(self, feed_ids, query, **kwargs):
        """Elasticsearch's answer, stood in for: the stories of these sites whose titles hold the query."""
        return [
            story.story_hash
            for story in MStory.objects(story_feed_id__in=feed_ids)
            if query.lower() in story.story_title.lower()
        ]

    def indexed_sites(self, user):
        self.chords.reset_mock()
        MUserSearch.get_user(user.pk).index_subscriptions_for_search()
        (chunks,), _ = self.chords.call_args
        return {feed_id for chunk in chunks for feed_id in chunk.kwargs["feed_ids"]}

    def test_a_teammates_first_search_indexes_and_searches_the_team_sites_they_see(self):
        Feed.objects.filter(pk=self.rival.pk).update(num_subscribers=1)
        rosa_sites = {self.column.pk, self.harbor.pk, self.city.pk}
        self.assertEqual(self.indexed_sites(self.rosa), rosa_sites)
        self.assertEqual(self.indexed_sites(self.marta), {self.harbor.pk, self.city.pk, self.rival.pk})
        self.assertEqual(self.indexed_sites(self.solo), {self.solo_site.pk})

        # apps/team/test_other_surfaces.py: a search over the team's folders, as the web sends their sites, and over
        # one team site. The team's training hides Harbor dredging.
        with patch.object(SearchStory, "query", side_effect=self.found):
            folder = self.river(self.rosa, self.city, self.harbor, self.rival, query="o", read_filter="all")
            site = self.reader_get(self.rosa, "feed/%s" % self.harbor.pk, query="harbor", read_filter="all")
            hidden = self.client_for(self.rosa).get("/reader/feed/%s" % self.rival.pk, {"query": "rival"})
            marta = self.river(
                self.marta, self.city, self.harbor, self.rival, query="rival", read_filter="all"
            )

        self.assertEqual(
            self.by_title(folder["stories"], "read_status"),
            {"Harbor fair": 1, "Harbor ferry storm": 0, "City budget vote": 0},
        )
        self.assertEqual(
            self.by_title(site["stories"], "read_status"), {"Harbor fair": 1, "Harbor ferry storm": 0}
        )
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(self.titles(marta["stories"]), ["Rival scoop"])

    def test_a_team_comment_is_never_sent_to_the_search_index(self):
        self.addCleanup(lambda: MTeamComment.objects(team_id=self.team.pk).delete())
        self.addCleanup(lambda: MTeamStory.objects(team_id=self.team.pk).delete())
        requests = []
        self.patch(
            elasticsearch.Transport,
            "perform_request",
            side_effect=lambda *args, **kwargs: requests.append(args),
        )

        written = self.post(
            self.rosa,
            "stories/comment",
            story_hash=self.fair.story_hash,
            text="Team only: the fair is moving.",
        )
        self.assertEqual(written["code"], 1, written)
        comment_id = written["comment"]["id"]
        edited = self.post(self.rosa, "stories/comment/edit", comment_id=comment_id, text="Team only: moved.")
        self.assertEqual(edited["code"], 1, edited)
        deleted = self.post(self.marta, "stories/comment/delete", comment_id=comment_id)
        self.assertEqual(deleted["code"], 1, deleted)

        self.assertEqual(requests, [])


class Test_TeamIFTTT(OtherSurfacesTeamMixin, TestCase):
    def unread(self, user, feed_or_folder, trigger="new-unread-story"):
        entries = self.ifttt(user, "triggers/%s" % trigger, triggerFields={"feed_or_folder": feed_or_folder})
        return sorted(entry["StoryTitle"] for entry in entries)

    def test_ifttt_lists_triggers_on_and_counts_the_team_sites_a_teammate_sees(self):
        def site_labels(user):
            options = self.ifttt(user, "triggers/new-unread-story/fields/feed_or_folder/options")
            return {
                option["value"]: option["label"]
                for option in options
                if "optgroup" not in option and option["value"] != "all"
            }

        rosa_sites = site_labels(self.rosa)
        self.assertEqual(
            {
                value: rosa_sites.get(value)
                for value in map(str, (self.harbor.pk, self.city.pk, self.rival.pk))
            },
            {str(self.harbor.pk): "Harbor Desk", str(self.city.pk): "City Desk", str(self.rival.pk): None},
        )
        self.assertEqual(site_labels(self.marta)[str(self.rival.pk)], "rival")
        self.assertEqual(site_labels(self.owner)[str(self.harbor.pk)], "Harbor Desk")
        self.assertEqual(site_labels(self.solo), {str(self.solo_site.pk): "solo-site"})

        info = json.decode(self.client_for(self.rosa).get("/oauth/user/info/").content)["data"]
        self.assertEqual(info["feed_count"], 3)

        tags = self.ifttt(self.rosa, "triggers/new-saved-story/fields/story_tag/options")
        self.assertEqual([tag["value"] for tag in tags], ["all", "port"])

    def test_ifttt_triggers_give_team_sites_with_the_teams_read_state_and_training(self):
        self.story(self.rival, "Rival memo")
        # apps/team/test_other_surfaces.py: the team's City Hall training dislikes "recall", on a site nobody trained.
        self.train_folder(self.owner, CITY_HALL, "recall", -1)
        self.story(self.city, "City recall notice")
        team_stories = ["City budget vote", "Harbor ferry storm"]
        for user in (self.owner, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.unread(user, str(self.harbor.pk)), ["Harbor ferry storm"])
                self.assertEqual(self.unread(user, CITY_HALL), ["City budget vote"])
                self.assertEqual(
                    self.unread(user, str(self.city.pk), trigger="new-unread-focus-story"),
                    ["City budget vote"],
                )
        self.assertEqual(
            self.unread(self.rosa, "all"), sorted(team_stories + ["Column ferry", "Column note"])
        )
        self.assertEqual(self.unread(self.rosa, str(self.rival.pk)), [])
        self.assertEqual(self.unread(self.marta, str(self.rival.pk)), ["Rival memo"])
        self.assertEqual(self.unread(self.solo, "all"), ["Solo story"])

        self.save_for(self.marta, self.scoop, user_tags=["rivals"])
        for user, titles in (
            (self.rosa, ["City budget vote"]),
            (self.marta, ["City budget vote", "Rival scoop"]),
            (self.solo, []),
        ):
            with self.subTest(user=user.username):
                saved = self.ifttt(user, "triggers/new-saved-story", triggerFields={"story_tag": "all"})
                self.assertEqual(sorted(entry["StoryTitle"] for entry in saved), titles)


class Test_TeamArchiveAssistant(OtherSurfacesTeamMixin, TestCase):
    def test_the_archive_assistant_task_hands_its_tools_the_account_with_its_profile(self):
        from apps.archive_assistant import tasks

        conversation = MArchiveConversation.objects.create(user_id=self.rosa.pk)
        query = MArchiveQuery.objects.create(
            user_id=self.rosa.pk, conversation_id=conversation.id, query_text="harbor"
        )
        self.addCleanup(lambda: MArchiveConversation.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MArchiveQuery.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MArchiveAssistantUsage.objects(user_id=self.rosa.pk).delete())
        usage = SimpleNamespace(input_tokens=1, output_tokens=1)
        tool_use = SimpleNamespace(
            type="tool_use", id="toolu_1", name="search_feed_stories", input={"query": "harbor"}
        )
        turns = [
            ModelTurn(
                [
                    SimpleNamespace(
                        type="content_block_start",
                        content_block=SimpleNamespace(
                            type="tool_use", name="search_feed_stories", id="toolu_1"
                        ),
                    ),
                    SimpleNamespace(
                        type="content_block_delta", delta=SimpleNamespace(partial_json='{"query": "harbor"}')
                    ),
                    SimpleNamespace(type="content_block_stop"),
                ],
                SimpleNamespace(content=[tool_use], usage=usage),
            ),
            ModelTurn(
                [
                    SimpleNamespace(type="content_block_start", content_block=SimpleNamespace(type="text")),
                    SimpleNamespace(type="content_block_delta", delta=SimpleNamespace(text="Found it.")),
                    SimpleNamespace(type="content_block_stop"),
                ],
                SimpleNamespace(content=[SimpleNamespace(type="text", text="Found it.")], usage=usage),
            ),
        ]
        handed = []

        def execute_tool(name, tool_input, user_id, user=None):
            handed.append((name, user_id, user))
            return {"count": 0, "stories": []}

        # apps/team/test_other_surfaces.py: the model's two turns, stood in for; no model is called.
        with patch.object(tasks.anthropic, "Anthropic") as client_class, patch.object(
            tasks, "execute_tool", side_effect=execute_tool
        ), patch("apps.ask_ai.providers.AnthropicProvider.is_configured", return_value=True), patch.object(
            tasks.LLMCostTracker, "record_usage"
        ):
            client_class.return_value.messages.stream.side_effect = turns
            tasks.process_archive_query(self.rosa.pk, str(conversation.id), str(query.id), "harbor")

        ((name, user_id, user),) = handed
        self.assertEqual(
            (name, user_id, user and user.pk), ("search_feed_stories", self.rosa.pk, self.rosa.pk)
        )
        with self.assertNumQueries(0):
            self.assertTrue(user.profile.is_pro)

    def test_the_archive_assistant_searches_the_team_sites_a_teammate_sees_and_nothing_else_of_the_team(self):
        from apps.archive_assistant.tools import execute_tool

        for user, sites in (
            (self.rosa, {self.column.pk, self.harbor.pk, self.city.pk}),
            (self.marta, {self.harbor.pk, self.city.pk, self.rival.pk}),
            (self.solo, {self.solo_site.pk}),
        ):
            with self.subTest(user=user.username):
                searched = self.searched_feed_ids(
                    lambda: execute_tool(
                        "search_feed_stories", {"query": "harbor"}, user.pk, user=self.as_task_has_it(user)
                    )
                )
                self.assertEqual(set(searched), sites)

        # apps/team/test_other_surfaces.py: the saved story tools keep to the person's own saves.
        saved = execute_tool("get_starred_summary", {}, self.rosa.pk, user=self.as_task_has_it(self.rosa))
        self.assertEqual(saved["total_starred"], 0)

    def test_an_account_on_no_team_searches_its_sites_with_the_one_query_it_made_before(self):
        from apps.archive_assistant.tools import execute_tool

        for plan in ("archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            self.own_folders(user, [self.site("own-%s" % plan).pk])
            with self.subTest(plan=plan):
                tasks_user = self.as_task_has_it(user)
                with CaptureQueriesContext(connection) as queries:
                    self.searched_feed_ids(
                        lambda: execute_tool("search_feed_stories", {"query": "x"}, user.pk, user=tasks_user)
                    )
                sql = [query["sql"] for query in queries.captured_queries]
                self.assertEqual(
                    len([query for query in sql if SEAT_QUERY in query]), 1 if plan == "pro" else 0
                )
                self.assertEqual(
                    [query for query in sql if SEAT_QUERY not in query],
                    [
                        'SELECT "reader_usersubscription"."feed_id" FROM "reader_usersubscription" WHERE '
                        '"reader_usersubscription"."user_id" = %s' % user.pk
                    ],
                )


class Test_OtherSurfacesTeammateCost(OtherSurfacesTeamMixin, TestCase):
    """What reading these places costs a teammate on top of what they cost a person on no team is a fixed number of
    queries, whatever number of team sites they see: the seat lookup, one cache read of the team folders they see,
    one query for the owner's subscriptions where the place lists the person's sites, and where it scores with the
    team's training, the owner's folders and classifiers once. So three more team sites change no place's count.
    """

    def setUp(self):
        super().setUp()
        for story in (self.fair, self.scoop, self.column_note):
            self.share(self.solo, story)
        self.follow_blurblog(self.rosa, self.solo)
        self.globally_shared(self.fair, self.budget, self.scoop)
        self.trending("WELL_READ_KEY", self.fair, self.budget, self.scoop, self.column_note)
        self.cluster(self.column_note, self.budget, self.scoop)
        self.briefing_feed(self.rosa)
        MBriefing(
            user_id=self.rosa.pk,
            curated_story_hashes=[self.budget.story_hash, self.column_note.story_hash],
            briefing_date=datetime.datetime.utcnow() - datetime.timedelta(days=10),
            status="complete",
        ).save()
        self.save_for(self.tomas, self.storm)

    def count(self, run):
        with CaptureQueriesContext(connection) as queries:
            run()
        return len(queries.captured_queries)

    def costs(self):
        from apps.archive_assistant.tools import execute_tool
        from apps.listen.views import _readable_story as readable_story

        client = self.client_for(User.objects.get(pk=self.rosa.pk))
        now = datetime.datetime.now()

        def ifttt(path, **body):
            return lambda: client.post(
                "/oauth/%s" % path, data=json.encode(body), content_type="application/json"
            )

        steps = {
            "trending": lambda: client.get("/reader/trending_stories", {"trending_type": "well_read"}),
            "global shared": lambda: client.get(
                "/social/river_stories", {"global_feed": "true", "read_filter": "unread"}
            ),
            "blurblog": lambda: client.get(
                "/social/stories/%s/%s" % (self.solo.pk, self.solo.username), {"read_filter": "all"}
            ),
            "blurblog river": lambda: client.get(
                "/social/river_stories", {"social_user_ids": [self.solo.pk], "read_filter": "all"}
            ),
            "river with a cluster": lambda: client.get(
                "/reader/river_stories", {"feeds": [self.column.pk], "read_filter": "all"}
            ),
            "briefing": lambda: select_briefing_stories(
                self.rosa.pk, now - datetime.timedelta(days=7), now, user=self.as_task_has_it(self.rosa)
            ),
            "briefing stories": lambda: client.get("/briefing/stories"),
            "listen": lambda: readable_story(self.as_task_has_it(self.rosa), self.budget.story_hash),
            "index for search": lambda: MUserSearch.get_user(self.rosa.pk).index_subscriptions_for_search(),
            "ifttt sites": ifttt("triggers/new-unread-story/fields/feed_or_folder/options"),
            "ifttt unread": ifttt("triggers/new-unread-story", triggerFields={"feed_or_folder": "all"}),
            "ifttt saved": ifttt("triggers/new-saved-story", triggerFields={"story_tag": "all"}),
            "archive assistant": lambda: self.searched_feed_ids(
                lambda: execute_tool(
                    "search_feed_stories", {"query": "x"}, self.rosa.pk, user=self.as_task_has_it(self.rosa)
                )
            ),
        }
        return {name: self.count(step) for name, step in steps.items()}

    def test_three_more_team_sites_cost_a_teammate_nothing_more_than_three_sites_of_their_own(self):
        before = self.costs()
        more = [self.site("more-%s" % number) for number in range(3)]
        self.add_sites(self.city_hall, *more)
        for site in more:
            self.story(site, "More news %s" % site.pk)
        with_team_sites = self.costs()
        own = [self.site("own-%s" % number) for number in range(3)]
        self.own_folders(self.rosa, [self.column.pk, self.harbor.pk] + [site.pk for site in own])
        with_own_sites = self.costs()

        # apps/team/test_other_surfaces.py: the IFTTT site list reads each listed site's similar sites, a team
        # site's as a site of the person's own; every other place costs the same whatever sites the team adds.
        self.assertEqual(
            with_team_sites["ifttt sites"] - before["ifttt sites"],
            with_own_sites["ifttt sites"] - with_team_sites["ifttt sites"],
        )
        del before["ifttt sites"], with_team_sites["ifttt sites"]
        self.assertEqual(with_team_sites, before)
