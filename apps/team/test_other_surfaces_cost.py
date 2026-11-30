"""The other places that read a person's sites, read state or training (the briefing, Listen, search indexing, IFTTT,
the archive assistant, blurblogs, the global shared stories list, clustering and trending) cost an account on no
team exactly what they cost before they read team sites through the team owner's account: every SQL query, Redis
command and Mongo command of each request or task is compared with a recording made on the commit before."""

import datetime
import json as stdlib_json
import os
import time
from unittest.mock import MagicMock, patch

import celery
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.http.response import HttpResponseBase
from django.test import TestCase

from apps.analyzer.models import MClassifierTitle
from apps.briefing.models import MBriefing, MBriefingPreferences
from apps.clustering.models import CLUSTER_TIER_RELATED, cluster_mode_prefixes
from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.search.models import MUserSearch, SearchStory
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from apps.social.rglobal import RGlobalSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_reading import IN_LIST
from apps.team.test_team_extras_cost import ExtrasRecordingMixin
from utils import json_functions as json

# apps/team/test_other_surfaces_cost.py: what each request or task ran, command by command, for an account on no team
# on the commit before these places read team sites through the team owner's account (Test_OtherSurfacesCostOnNoTeam).
# Written by running that test with RECORD_OTHER_SURFACES_COMMANDS=1 on that commit.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_other_surfaces_commands.json")

# apps/team/test_other_surfaces_cost.py: the first account, site and team ids these tests get, a block of their own
# so a run of another part's tests at the same moment never shares one with them.
OTHER_SURFACES_FIRST_IDS = (("auth_user", 922500), ("feeds", 992002500), ("team_team", 922500))

# apps/team/test_other_surfaces_cost.py: the site wide story lists these tests fill in place of the dev server's own
# (apps/statistics/rtrending.py RTrendingStory, apps/social/rglobal.py RGlobalSharedStory), which no test may touch.
TRENDING_LIST_KEYS = (
    "WELL_READ_KEY",
    "LONG_READS_KEY",
    "GOOD_READS_KEY",
    "WELL_READ_DIVERSE_KEY",
    "LONG_READS_DIVERSE_KEY",
    "GOOD_READS_DIVERSE_KEY",
)
GLOBAL_SHARED_TEST_KEY = "test:other-surfaces:global_shared:curated"

# apps/team/test_other_surfaces_cost.py: the briefing's summary as the model would write it, with a widely covered
# section naming a story, which apps/briefing/summary.py inject_widely_covered_clusters fills with its cluster.
SUMMARY_HTML = (
    '<div><h3 data-section="widely_covered">Widely covered</h3>'
    '<p><a class="NB-briefing-story-link" data-story-hash="%s">%s</a> is everywhere.</p></div>'
)


class OtherSurfacesMixin(ExtrasRecordingMixin):
    """apps/team/test_other_surfaces_cost.py: this part's block of ids, the site wide story lists kept in keys of
    their own, and the stories, clusters, shares and briefings the surfaces read."""

    first_ids = OTHER_SURFACES_FIRST_IDS

    def setUp(self):
        super().setUp()
        # apps/team/test_other_surfaces_cost.py: every test of this block starts its teams at the same id and folders
        # version, so the team folders one test cached in the tests' local cache (apps/team/test_folders.py
        # LOCAL_CACHE) go with it, while that cache is still the one in use.
        self.addCleanup(cache.clear)
        self.statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        for name in TRENDING_LIST_KEYS:
            key = "test:other-surfaces:%s" % name
            self.patch(RTrendingStory, name, new=key)
            self.addCleanup(self.statistics.delete, key)
        self.patch(RGlobalSharedStory, "CURATED_KEY", new=GLOBAL_SHARED_TEST_KEY)
        self.addCleanup(self.statistics.delete, GLOBAL_SHARED_TEST_KEY)
        self.pubsub = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        self.addCleanup(self.delete_surface_state)
        # apps/team/test_other_surfaces_cost.py: indexing for search writes to Elasticsearch and queues its chunks on
        # the broker, neither of which a test may reach.
        self.patch(SearchStory, "create_elasticsearch_mapping")
        self.chords = self.patch(celery, "chord")

    def patch_path(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def delete_surface_state(self):
        user_ids = list(User.objects.filter(pk__gte=922500, pk__lt=923000).values_list("pk", flat=True))
        for user_id in user_ids:
            self.pubsub.delete("briefing:generate_user:%s" % user_id)
        for document in (MBriefing, MBriefingPreferences, MSocialSubscription, MSocialProfile, MUserSearch):
            document.objects(user_id__in=user_ids).delete()
        MSharedStory.objects(user_id__in=user_ids).delete()

    def trending(self, key_name, *stories):
        """Stories on a site wide trending list, newest first as the list is kept."""
        key = getattr(RTrendingStory, key_name)
        self.statistics.zadd(
            key, {story.story_hash: time.mktime(story.story_date.timetuple()) for story in stories}
        )

    def globally_shared(self, *stories):
        self.statistics.zadd(
            GLOBAL_SHARED_TEST_KEY,
            {story.story_hash: time.mktime(story.story_date.timetuple()) for story in stories},
        )

    def cluster(self, *stories):
        """The stories clustered as apps/clustering/models.py store_clusters_to_redis clusters them, under the first
        story's site, so the cleanup of the sites' keys takes the cluster too."""
        story_key, members_key = cluster_mode_prefixes(CLUSTER_TIER_RELATED)
        cluster_id = "%s" % stories[0].story_feed_id
        members_key = "%s:%s" % (members_key, cluster_id)
        for story in stories:
            self.r.set("%s:%s" % (story_key, story.story_hash), cluster_id, ex=600)
            self.r.zadd(members_key, {story.story_hash: 1})
            self.addCleanup(self.r.delete, "%s:%s" % (story_key, story.story_hash))
        self.addCleanup(self.r.delete, members_key)

    def share(self, sharer, story, hours_ago=1):
        """A story shared on sharer's blurblog."""
        MSharedStory(
            user_id=sharer.pk,
            story_feed_id=story.story_feed_id,
            story_guid=story.story_guid,
            story_title=story.story_title,
            story_date=story.story_date,
            story_permalink=story.story_permalink,
            story_content=story.story_title,
            shared_date=datetime.datetime.utcnow() - datetime.timedelta(hours=hours_ago),
            comments="",
        ).save()

    def follow_blurblog(self, user, sharer):
        MSocialProfile.get_user(sharer.pk)
        MSocialSubscription.objects.create(
            user_id=user.pk,
            subscription_user_id=sharer.pk,
            mark_read_date=datetime.datetime.utcnow() - datetime.timedelta(days=30),
        )

    def briefing_feed(self, user):
        """The person's briefing site, made as apps/briefing/models.py ensure_briefing_feed makes it, so a briefing
        finds it and never makes or fetches one."""
        feed = Feed.objects.create(
            feed_address="daily-briefing:%s" % user.pk, feed_link="", feed_title="Daily Briefing"
        )
        UserSubscription.objects.create(user=user, feed=feed)
        return feed

    def weekly_briefing(self, user):
        """The person's briefing preferences, weekly, so every story of the last week is a candidate."""
        preferences = MBriefingPreferences.get_or_create(user.pk)
        preferences.frequency = "weekly"
        preferences.save()

    def generate_briefing(self, user_id, lead_story):
        """apps/briefing/tasks.py GenerateUserBriefing run in place, with the model's summary written here and the
        briefing story it would make left unmade."""
        from apps.briefing.tasks import GenerateUserBriefing

        summary = SUMMARY_HTML % (lead_story.story_hash, lead_story.story_title)
        made = MagicMock(story_hash="briefing")
        with patch(
            "apps.briefing.summary.generate_briefing_summary",
            return_value=(summary, {"display_name": "Model", "input_tokens": 1, "output_tokens": 1}),
        ), patch("apps.briefing.models.create_briefing_story", return_value=(MagicMock(), made)) as create:
            GenerateUserBriefing(user_id)
        return create.call_args

    def as_requested(self, user):
        """The account as a request has it by the time Listen opens a story, its profile read with it
        (apps/listen/views.py listen_manifest counts its usage first)."""
        return User.objects.select_related("profile").get(pk=user.pk)

    def searched_feed_ids(self, search):
        """The sites a search asks Elasticsearch about, standing in for it."""
        with patch.object(SearchStory, "query", return_value=[]) as query:
            search()
        return sorted(query.call_args.kwargs["feed_ids"]) if query.call_args else []

    def mongo_value(self, value, names):
        """ExtrasRecordingMixin.mongo_value, with the ids of an $in list in order, since some lists are made from sets
        whose order changes from one run to the next."""
        if isinstance(value, dict):
            return {
                str(key): (
                    sorted((self.mongo_value(entry, names) for entry in item), key=str)
                    if key == "$in" and isinstance(item, list)
                    else self.mongo_value(item, names)
                )
                for key, item in value.items()
            }
        return super().mongo_value(value, names)

    def unordered_in_lists(self, sql):
        """The SQL queries with the ids of each IN list in order, as Test_ReadingCostOnNoTeam compares them."""
        return sorted(
            IN_LIST.sub(lambda ids: "IN (%s)" % ", ".join(sorted(ids.group(1).split(", "))), query)
            for query in sql
        )


class Test_OtherSurfacesCostOnNoTeam(OtherSurfacesMixin, TestCase):
    """Every account reads trending stories, blurblogs and the global shared stories, has a briefing made, listens,
    has its sites indexed for search, runs IFTTT triggers and asks the archive assistant, and almost none is on a
    team. A Premium Archive account runs exactly the SQL queries, Redis commands and Mongo commands it ran before these
    read team sites, with the same response keys, and a Pro account on no team the same with at most its one seat
    lookup on top. The account files near at its top level and far in Desk, trains near and Desk, sets Desk's auto mark
    read, has read one story, saved two, one of which its site no longer keeps, and follows a blurblog that shared a
    story of its own and one of a site it doesn't follow."""

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in ("archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            elsewhere = self.site("elsewhere-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, is_trained=False, needs_unread_recalc=False
            )
            UserSubscription.objects.filter(user=user, feed=near).update(is_trained=True)
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=near.pk, social_user_id=0, title="ferry", score=1
            )
            self.train_folder(user, "Desk", "storm", score=-1)
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 20)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            ferry = self.story(near, "Ferry delays", days_ago=1)
            fair = self.story(near, "Harbor fair", days_ago=2)
            storm = self.story(far, "Storm ferry watch", days_ago=1.5)
            self.story(far, "Pier repairs", days_ago=3.5)
            news = self.story(elsewhere, "Elsewhere news", days_ago=1)
            self.mark_read(user, fair)
            self.save(user, ferry)
            lost = MStarredStory.objects.create(
                user_id=user.pk,
                story_feed_id=near.pk,
                story_guid="%s-lost" % near.pk,
                story_title="Lost story",
                story_content="<p>A council vote.</p><p>A second paragraph.</p>",
                story_date=datetime.datetime.now() - datetime.timedelta(days=2),
                starred_date=datetime.datetime.now(),
            )
            self.cluster(ferry, storm)
            self.trending("WELL_READ_KEY", ferry, storm, news)
            self.trending("LONG_READS_KEY", fair, storm, news)
            self.globally_shared(ferry, fair, news)
            sharer = self.reader("sharer-%s" % plan, "premium", premium_expire=self.now + self.days(30))
            self.follow_blurblog(user, sharer)
            self.share(sharer, fair, hours_ago=2)
            self.share(sharer, news, hours_ago=1)
            self.briefing_feed(user)
            self.weekly_briefing(user)
            MBriefing(
                user_id=user.pk,
                curated_story_hashes=[ferry.story_hash, news.story_hash],
                briefing_date=datetime.datetime.utcnow() - datetime.timedelta(days=10),
                status="complete",
            ).save()
            self.accounts[plan] = dict(user=user, near=near, ferry=ferry, news=news, lost=lost, sharer=sharer)

    def steps(self, account):
        """(name, how) of each step: a request (method, path, data), an IFTTT request (path, body) or a call."""
        user, near, sharer = account["user"], account["near"], account["sharer"]
        ferry, news, lost = account["ferry"], account["news"], account["lost"]

        # apps/team/test_other_surfaces_cost.py: logged in before anything is recorded, as record_request does.
        client = self.client_for(User.objects.get(pk=user.pk))

        def ifttt(path, **body):
            return lambda: client.post(
                "/oauth/%s" % path, data=json.encode(body), content_type="application/json"
            )

        from apps.archive_assistant.tools import execute_tool
        from apps.listen.views import _readable_story as readable_story

        return (
            ("trending", ("get", "/reader/trending_stories", {"trending_type": "well_read"})),
            (
                "trending unread",
                ("get", "/reader/trending_stories", {"trending_type": "long_reads", "read_filter": "unread"}),
            ),
            (
                "global shared unread",
                ("get", "/social/river_stories", {"global_feed": "true", "read_filter": "unread"}),
            ),
            (
                "blurblog",
                ("get", "/social/stories/%s/%s" % (sharer.pk, sharer.username), {"read_filter": "all"}),
            ),
            (
                "blurblog river",
                ("get", "/social/river_stories", {"social_user_ids": [sharer.pk], "read_filter": "all"}),
            ),
            (
                "river with a cluster",
                ("get", "/reader/river_stories", {"feeds": [near.pk], "read_filter": "all"}),
            ),
            ("briefing stories", ("get", "/briefing/stories", {})),
            ("briefing", lambda: self.generate_briefing(user.pk, ferry)),
            ("listen to a story", lambda: readable_story(self.as_requested(user), ferry.story_hash)),
            ("listen to a story elsewhere", lambda: readable_story(self.as_requested(user), news.story_hash)),
            ("listen to a saved story", lambda: readable_story(self.as_requested(user), lost.story_hash)),
            ("index for search", lambda: MUserSearch.get_user(user.pk).index_subscriptions_for_search()),
            ("ifttt account", ("get", "/oauth/user/info/", {})),
            ("ifttt sites", ifttt("triggers/new-unread-story/fields/feed_or_folder/options")),
            ("ifttt folders", ifttt("actions/add-site/fields/folder/options")),
            ("ifttt tags", ifttt("triggers/new-saved-story/fields/story_tag/options")),
            (
                "ifttt unread site",
                ifttt("triggers/new-unread-story", triggerFields={"feed_or_folder": str(near.pk)}),
            ),
            (
                "ifttt unread folder",
                ifttt("triggers/new-unread-story", triggerFields={"feed_or_folder": "Desk"}),
            ),
            ("ifttt unread", ifttt("triggers/new-unread-story", triggerFields={"feed_or_folder": "all"})),
            (
                "ifttt focus",
                ifttt("triggers/new-unread-focus-story", triggerFields={"feed_or_folder": "all"}),
            ),
            ("ifttt saved", ifttt("triggers/new-saved-story", triggerFields={"story_tag": "all"})),
            (
                "archive assistant search",
                lambda: self.searched_feed_ids(
                    lambda: execute_tool("search_feed_stories", {"query": "ferry"}, user.pk)
                ),
            ),
        )

    def recordings(self, plan):
        account = self.accounts[plan]
        user = account["user"]
        recorded = {}
        for name, step in self.steps(account):
            if callable(step):
                sql, commands, mongo_commands, result = self.record_commands(step)
                if isinstance(result, HttpResponseBase):
                    self.assertEqual(result.status_code, 200, name)
                    decoded = stdlib_json.loads(result.content)
                    keys = sorted(decoded) if isinstance(decoded, dict) else None
                else:
                    keys = None
                recorded[name] = (sql, commands, mongo_commands, keys)
            else:
                recorded[name] = self.record_request(user, *step)
        return recorded

    def test_an_account_on_no_team_reads_everywhere_else_with_the_commands_it_ran_before(self):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_OTHER_SURFACES_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("archive", "pro"):
            for name, (sql, commands, mongo_commands, keys) in recorded[plan].items():
                with self.subTest(account=plan, step=name):
                    before_sql, before_commands, before_mongo, before_keys = before[plan][name]
                    if plan == "pro":
                        self.assertLessEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                        sql = [query for query in sql if SEAT_QUERY not in query]
                        before_sql = [query for query in before_sql if SEAT_QUERY not in query]
                    self.assertEqual(self.unordered_in_lists(sql), self.unordered_in_lists(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(keys, before_keys)
