"""A team site is indexed for search for the teammates who search (apps/team/search_indexing.py): a site that joins the
team by any path, and the team's sites someone comes to see by joining, by a folder shared with them or moved, or by
the team coming back after a lapse, are queued for indexing when someone who sees them has searched and nobody has
indexed them, off the request, a few sites a task.

Ways this can fail, listed before the code:
- a site added to a team folder, moved to the team or left on another feed by an exception fix is never indexed, so a
  teammate who searches never finds its stories;
- someone who searched before joining, or before a folder was shared with them, never finds the team's sites;
- sites are queued when nobody who sees them searches, or for a folder only people who don't search can see;
- a site already indexed is queued again;
- the work grows with the team in the request, or in one task;
- a lapsed team's sites are queued, or a team that comes back never has them queued."""

from django.db import connection
from django.test import TestCase

from apps.rss_feeds import models as rss_feed_models
from apps.rss_feeds import views as rss_feed_views
from apps.rss_feeds.models import Feed
from apps.search.models import MUserSearch, SearchStory
from apps.search.tasks import IndexFeedsForSearch, IndexSubscriptionsForSearch
from apps.team.grants import activate_team, deactivate_team
from apps.team.tasks import IndexTeamSitesForSearch
from apps.team.test_folder_edits import TeamFolderEditsMixin
from apps.team.test_reading import ReadingMixin
from apps.team.test_team_extras_cost import ExtrasRecordingMixin
from utils import json_functions as json


class TeamSearchIndexingMixin(TeamFolderEditsMixin, ReadingMixin):
    """apps/team/test_team_search_indexing.py: Harbor Dispatch as TeamFolderEditsMixin makes it, in this file's block
    of ids, with Competitors (rival) seen by marta and the owner. The search index is stood in for by a dictionary of
    the stories indexed, which a search reads as Elasticsearch would answer it, and the indexing a team change queues
    runs in place, each task's sites kept in queued. City Hall's and harbor's stories were indexed before each test;
    rival's were not."""

    first_ids = (("auth_user", 931000), ("feeds", 993001000), ("team_team", 931000))

    def setUp(self):
        super().setUp()
        self.rival = self.site("rival")
        self.competitors = self.team_folder("Competitors", audience=[self.marta], feeds=[self.rival])
        Feed.objects.filter(pk__in=[self.city.pk, self.harbor.pk]).update(search_indexed=True)
        self.indexed = {}
        self.queued = []
        self.addCleanup(lambda: MUserSearch.objects(user_id__gte=931000, user_id__lt=931300).delete())
        self.patch(SearchStory, "create_elasticsearch_mapping")
        self.patch(SearchStory, "index", side_effect=self.index_story)
        self.patch(SearchStory, "query", side_effect=self.found)
        self.patch(IndexSubscriptionsForSearch, "apply_async")
        self.index_for_search.side_effect = lambda team_id: IndexTeamSitesForSearch.apply(
            kwargs=dict(team_id=team_id)
        ).get()
        self.patch(IndexFeedsForSearch, "apply_async", side_effect=self.index_feeds)

    def index_story(self, story_hash, story_title, story_feed_id, **fields):
        self.indexed[story_hash] = (story_feed_id, story_title)

    def found(self, feed_ids, query, **kwargs):
        """Elasticsearch's answer, stood in for: the indexed stories of these sites whose titles hold the query."""
        return [
            story_hash
            for story_hash, (feed_id, title) in self.indexed.items()
            if feed_id in feed_ids and query.lower() in title.lower()
        ]

    def index_feeds(self, kwargs, **options):
        self.queued.append(kwargs["feed_ids"])
        IndexFeedsForSearch.apply(kwargs=kwargs).get()

    def searched(self, *users):
        """These accounts searched before, and their first search's indexing is done."""
        for user in users:
            MUserSearch.objects.create(user_id=user.pk, subscriptions_indexed=True)

    def search(self, user, *feeds, query):
        stories = self.river(user, *feeds, query=query, read_filter="all")["stories"]
        return sorted(self.titles(stories))

    def committed(self, change):
        """change(), then what it queued to run once its transaction commits, as the commit at the end of a real
        request or task would. Django 3.1's TestCase never commits."""
        queued = len(connection.run_on_commit)
        result = change()
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return result


class Test_TeamSearchIndexing(TeamSearchIndexingMixin, TestCase):
    def test_a_site_added_to_a_team_folder_is_found_by_a_teammate_who_has_searched(self):
        self.searched(self.rosa)
        tide = self.site("tide")
        self.story(tide, "Tide tables")

        added = self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=tide.pk)

        self.assertEqual(added["code"], 1)
        self.assertEqual(self.queued, [[tide.pk]])
        self.assertEqual(self.search(self.rosa, tide, self.city, query="tide"), ["Tide tables"])

        # apps/team/test_team_search_indexing.py: indexed once, it is indexed for everyone, and adding it to another
        # folder queues nothing more.
        self.edit(self.marta, "add_site", folder_id=self.competitors.pk, feed_id=tide.pk)
        self.assertEqual(self.queued, [[tide.pk]])

    def test_sites_moved_to_the_team_or_left_on_a_new_feed_by_a_fix_are_indexed_for_a_teammate_who_searched(
        self,
    ):
        self.searched(self.tomas)
        courts, appeals = self.site("courts"), self.site("appeals")
        self.story(courts, "Court ruling")
        self.own_folders(self.marta, [{"Legal": [courts.pk, appeals.pk]}])

        moved = self.post(
            self.marta, "folders/move_to_team", team_id=self.team.pk, folder_path=json.encode(["Legal"])
        )

        self.assertEqual(moved["code"], 1)
        self.assertEqual(self.queued, [sorted([courts.pk, appeals.pk])])
        self.assertEqual(self.search(self.tomas, courts, appeals, query="ruling"), ["Court ruling"])

        # apps/team/test_team_search_indexing.py: a manager's exception fix leaves harbor on a new feed of its own,
        # fetched as it is.
        self.patch(rss_feed_views, "validate_public_url")
        self.patch(rss_feed_models, "validate_public_url")
        self.patch(Feed, "update", autospec=True, side_effect=lambda feed, *args, **kwargs: feed)
        self.patch(Feed, "schedule_feed_fetch_immediately")
        self.patch(Feed, "update_all_statistics")
        self.queued.clear()

        fixed = self.committed(
            lambda: self.client_for(self.marta).post(
                "/rss_feeds/exception_change_feed_address",
                {"feed_id": self.harbor.pk, "feed_address": "https://harbor.example/new.xml"},
            )
        )

        new_feed = Feed.objects.get(feed_address="https://harbor.example/new.xml")
        self.assertEqual(json.decode(fixed.content)["new_feed_id"], new_feed.pk)
        self.assertEqual(self.queued, [[new_feed.pk]])
        self.assertTrue(Feed.objects.get(pk=new_feed.pk).search_indexed)

    def test_the_team_sites_a_person_comes_to_see_are_queued_when_someone_who_sees_them_has_searched(self):
        Feed.objects.filter(pk__in=[self.city.pk, self.harbor.pk]).update(search_indexed=False)
        noor = self.reader("noor")
        self.searched(noor)

        # apps/team/test_team_search_indexing.py: noor searched before joining. She sees City Hall and harbor, and
        # never Competitors, which only marta and the owner see, and neither of them has searched.
        self.join(noor)

        self.assertEqual(self.queued, [[self.city.pk, self.harbor.pk]])

        # apps/team/test_team_search_indexing.py: Competitors shared with rosa, who has searched, has rival queued.
        self.queued.clear()
        self.searched(self.rosa)
        shared = self.edit(
            self.marta,
            "audience",
            folder_id=self.competitors.pk,
            audience="chosen",
            user_ids=[self.marta.pk, self.rosa.pk],
        )
        self.assertEqual(shared["code"], 1)
        self.assertEqual(self.queued, [[self.rival.pk]])

        # apps/team/test_team_search_indexing.py: Inner, everyone's folder inside Desk notes, which only marta gets, is
        # moved to the top level, where everyone gets it. Desk notes' own site stays unseen by anyone who searches.
        self.queued.clear()
        notes, inner = self.site("notes"), self.site("inner")
        desk_notes = self.team_folder("Desk notes", audience=[self.marta], feeds=[notes])
        inner_folder = self.team_folder("Inner", parent=desk_notes, feeds=[inner])

        self.edit(self.marta, "move", folder_id=inner_folder.pk, parent_id="")

        self.assertEqual(self.queued, [[inner.pk]])

        # apps/team/test_team_search_indexing.py: Desk notes' site moved into City Hall is seen by rosa now.
        self.queued.clear()
        self.edit(
            self.marta,
            "move_site",
            from_folder_id=desk_notes.pk,
            to_folder_id=self.city_hall.pk,
            feed_id=notes.pk,
        )
        self.assertEqual(self.queued, [[notes.pk]])

    def test_a_teammate_who_takes_the_team_over_has_the_folders_they_had_not_seen_queued(self):
        self.searched(self.rosa)

        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk)
        accepted = self.post(self.rosa, "accept_transfer", team_id=self.team.pk)

        self.assertEqual((asked["code"], accepted["code"]), (1, 1))
        self.assertEqual(self.queued, [[self.rival.pk]])

    def test_nothing_is_queued_while_nobody_who_sees_a_site_has_searched(self):
        Feed.objects.filter(pk__in=[self.city.pk, self.harbor.pk]).update(search_indexed=False)
        tide = self.site("tide")
        # apps/team/test_team_search_indexing.py: casey's first search is still indexing what she follows, which
        # takes in the team sites she sees when it runs, as for anyone whose first search is under way.
        casey = self.reader("casey")
        MUserSearch.objects.create(user_id=casey.pk, subscriptions_indexing=True)
        # apps/team/test_team_search_indexing.py: tomas has only used Discover, which keeps a record of its own there.
        MUserSearch.objects.create(user_id=self.tomas.pk, discover_indexed=True)
        self.index_for_search.reset_mock()

        self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=tide.pk)
        self.join(casey)
        self.edit(self.owner, "audience", folder_id=self.competitors.pk, audience="everyone")

        self.assertEqual(self.index_for_search.call_count, 3)
        self.assertEqual(self.queued, [])

    def test_a_lapsed_team_queues_nothing_and_coming_back_queues_its_sites_for_whoever_searched_meanwhile(
        self,
    ):
        Feed.objects.filter(pk__in=[self.city.pk, self.harbor.pk]).update(search_indexed=False)
        self.committed(lambda: deactivate_team(self.team))
        self.searched(self.rosa)
        IndexTeamSitesForSearch.apply(kwargs=dict(team_id=self.team.pk)).get()
        self.assertEqual(self.queued, [])

        self.committed(lambda: activate_team(self.team))

        self.assertEqual(self.queued, [[self.city.pk, self.harbor.pk]])


class Test_TeamSearchIndexingCost(TeamSearchIndexingMixin, ExtrasRecordingMixin, TestCase):
    first_ids = (("auth_user", 931100), ("feeds", 993001100), ("team_team", 931100))

    def setUp(self):
        super().setUp()
        self.patch(
            IndexFeedsForSearch,
            "apply_async",
            side_effect=lambda kwargs, **options: self.queued.append(kwargs["feed_ids"]),
        )

    def cost(self):
        """(SQL queries, Mongo commands, sites in each task queued) of the team's indexing task."""
        self.queued.clear()
        sql, _, mongo_commands, _ = self.record_commands(
            lambda: IndexTeamSitesForSearch.apply(kwargs=dict(team_id=self.team.pk)).get()
        )
        return len(sql), len(mongo_commands), [len(chunk) for chunk in self.queued]

    def test_the_teams_indexing_costs_the_same_however_many_sites_and_teammates_the_team_has(self):
        self.searched(self.rosa)
        Feed.objects.filter(pk=self.rival.pk).update(search_indexed=True)
        indexed = self.cost()
        Feed.objects.filter(pk__in=[self.city.pk, self.harbor.pk]).update(search_indexed=False)
        small = self.cost()
        for number in range(2):
            self.join(self.reader("newcomer%s" % number))
            self.team_folder(
                "Beat %s" % number, feeds=[self.site("beat-%s-%s" % (number, site)) for site in range(3)]
            )
        large = self.cost()

        # apps/team/test_team_search_indexing.py: the team and its sites not indexed yet, and only when there are any,
        # who sees each site, four queries read once a folders version (apps/team/folders.py team_site_map), and one
        # Mongo query for which of them search. The sites go six to a task.
        self.assertEqual(indexed, (2, 0, []))
        self.assertEqual(small, (6, 1, [2]))
        self.assertEqual(large, (6, 1, [6, 2]))
