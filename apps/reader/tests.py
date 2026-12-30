import datetime
import re
import threading
import time
from unittest.mock import MagicMock, call, patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.test import TestCase
from django.test.client import Client
from django.urls import reverse

from apps.briefing.models import MBriefingPreferences
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStarredStoryCounts, MStory
from apps.social.models import MActivity
from utils import json_functions as json

# Real time.sleep captured before any test patches apps.reader.models.time.sleep.
# Because apps.reader.models does `import time`, patching apps.reader.models.time.sleep
# replaces sleep on the shared global time module, which would send background daemon
# threads (e.g. pymongo's PeriodicExecutor busy-wait loop) into a full-speed spin. Tests
# route those threads' sleeps back to the real implementation to keep them well-behaved.
_REAL_SLEEP = time.sleep


class Test_ReaderPreferencesBootstrap(TestCase):
    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="prefstest", password="testpass", email="prefs@test.com"
        )
        MBriefingPreferences.objects(user_id=self.user.pk).delete()
        self.client.login(username="prefstest", password="testpass")

    def tearDown(self):
        MBriefingPreferences.objects(user_id=self.user.pk).delete()
        super().tearDown()

    def test_daily_briefing_preference_defaults_true_in_reader_bootstrap(self):
        response = self.client.get(reverse("index"))
        content = response.content.decode("utf-8")

        self.assertRegex(content, re.compile(r"['\"]briefing_enabled['\"]\s*:\s*true"))

    def test_briefing_generation_preference_is_bootstrapped_on_reload(self):
        MBriefingPreferences(user_id=self.user.pk, enabled=True).save()

        response = self.client.get(reverse("index"))
        content = response.content.decode("utf-8")

        preferences_match = re.search(
            r"_\.extend\(NEWSBLUR\.Preferences,\s*JSON\.parse\('([^']*)'\)\)", content
        )
        self.assertIsNotNone(preferences_match)
        serialized_preferences = json.decode('"' + preferences_match.group(1) + '"')
        preferences = json.decode(serialized_preferences)
        self.assertIs(preferences["briefing_enabled"], True)


class Test_IndexSubdomain(TestCase):
    """index() in apps/reader/views.py serves a blurblog only for a subdomain of the Site's domain."""

    def set_site_domain(self, domain):
        Site.objects.update_or_create(pk=settings.SITE_ID, defaults={"domain": domain, "name": domain})
        self.addCleanup(Site.objects.clear_cache)

    def test_self_hosted_apex_domain_serves_the_reader(self):
        self.set_site_domain("newsblur.example.com")

        response = self.client.get(reverse("index"), HTTP_HOST="newsblur.example.com")

        self.assertEqual(response.status_code, 200, response.get("Location"))

    def test_self_hosted_apex_domain_with_a_port_serves_the_reader(self):
        self.set_site_domain("news.example.org:8443")

        response = self.client.get(reverse("index"), HTTP_HOST="news.example.org:8443")

        self.assertEqual(response.status_code, 200, response.get("Location"))

    def test_user_subdomain_of_the_www_site_serves_that_blurblog(self):
        self.set_site_domain("www.newsblur.com")
        User.objects.create_user(username="samuel", password="password")

        response = self.client.get(reverse("index"), HTTP_HOST="samuel.newsblur.com")

        self.assertTemplateUsed(response, "social/social_page.xhtml")


class Test_RenameStarredTag(TestCase):
    """Tests for renaming starred story tags."""

    def setUp(self):
        self.client = Client()
        # Create test user
        self.user = User.objects.create_user(username="testuser", password="testpass", email="test@test.com")
        self.client.login(username="testuser", password="testpass")

        # Clear any existing starred stories for this user
        MStarredStory.objects(user_id=self.user.pk).delete()
        MStarredStoryCounts.objects(user_id=self.user.pk).delete()

        # Create some starred stories with tags
        self.story1 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 1",
            story_guid="guid1",
            user_tags=["oldtag", "othertag"],
        )
        self.story1.save()

        self.story2 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 2",
            story_guid="guid2",
            user_tags=["oldtag"],
        )
        self.story2.save()

        self.story3 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 3",
            story_guid="guid3",
            user_tags=["anothertag"],
        )
        self.story3.save()

        # Count tags to create the counts entries
        MStarredStoryCounts.count_for_user(self.user.pk)

    def tearDown(self):
        MStarredStory.objects(user_id=self.user.pk).delete()
        MStarredStoryCounts.objects(user_id=self.user.pk).delete()

    def test_rename_tag_updates_all_stories(self):
        """Verify all stories with old tag now have new tag."""
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "newtag"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # Check stories were updated
        story1 = MStarredStory.objects.get(user_id=self.user.pk, story_guid="guid1")
        story2 = MStarredStory.objects.get(user_id=self.user.pk, story_guid="guid2")

        self.assertIn("newtag", story1.user_tags)
        self.assertNotIn("oldtag", story1.user_tags)
        self.assertIn("othertag", story1.user_tags)  # Other tags preserved

        self.assertIn("newtag", story2.user_tags)
        self.assertNotIn("oldtag", story2.user_tags)

    def test_rename_tag_updates_counts(self):
        """Verify MStarredStoryCounts updated correctly."""
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "newtag"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # Old tag count should not exist
        old_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="oldtag").first()
        self.assertIsNone(old_count)

        # New tag count should exist with correct count
        new_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="newtag").first()
        self.assertIsNotNone(new_count)
        self.assertEqual(new_count.count, 2)

    def test_rename_tag_merge_existing(self):
        """If new tag already exists, counts should merge."""
        # Create a story with the new tag already
        story4 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 4",
            story_guid="guid4",
            user_tags=["existingtag"],
        )
        story4.save()

        # Recount to include the new story
        MStarredStoryCounts.count_for_user(self.user.pk)

        # Verify initial counts
        old_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="oldtag").first()
        existing_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="existingtag").first()
        self.assertEqual(old_count.count, 2)
        self.assertEqual(existing_count.count, 1)

        # Rename oldtag to existingtag (should merge)
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "existingtag"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # Old tag should not exist
        old_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="oldtag").first()
        self.assertIsNone(old_count)

        # Merged tag should have combined count (2 + 1 = 3)
        merged_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="existingtag").first()
        self.assertIsNotNone(merged_count)
        self.assertEqual(merged_count.count, 3)

    def test_rename_tag_case_insensitive(self):
        """'News' renamed to 'news' should update casing, not create duplicate."""
        # First rename to 'News' (capitalized)
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "News"},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], 1)

        # Now rename 'News' to 'news' (lowercase) - should be same tag, different case
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "News", "new_tag_name": "news"},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], 1)

        # Should only have one count entry for 'news'
        news_counts = list(MStarredStoryCounts.objects(user_id=self.user.pk, tag__iexact="news"))
        self.assertEqual(len(news_counts), 1)
        self.assertEqual(news_counts[0].tag, "news")

    def test_rename_tag_requires_auth(self):
        """Ensure endpoint requires login."""
        self.client.logout()
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "newtag"},
        )
        # Should return 403 Forbidden for AJAX requests (ajax_login_required decorator)
        self.assertEqual(response.status_code, 403)

    def test_rename_tag_empty_name_fails(self):
        """Validation: can't rename to empty string."""
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": ""},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], -1)

    def test_rename_tag_whitespace_only_fails(self):
        """Validation: can't rename to whitespace-only string."""
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": "   "},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], -1)

    def test_rename_tag_too_long_fails(self):
        """Validation: tag name must be 128 characters or less."""
        long_name = "a" * 129
        response = self.client.post(
            reverse("rename-starred-tag"),
            {"old_tag_name": "oldtag", "new_tag_name": long_name},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], -1)


class Test_DeleteStarredTag(TestCase):
    """Tests for deleting starred story tags."""

    def setUp(self):
        self.client = Client()
        # Create test user
        self.user = User.objects.create_user(
            username="testuser2", password="testpass", email="test2@test.com"
        )
        self.client.login(username="testuser2", password="testpass")

        # Clear any existing starred stories for this user
        MStarredStory.objects(user_id=self.user.pk).delete()
        MStarredStoryCounts.objects(user_id=self.user.pk).delete()

        # Create some starred stories with tags
        self.story1 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 1",
            story_guid="guid1",
            user_tags=["tagtoremove", "othertag"],
        )
        self.story1.save()

        self.story2 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 2",
            story_guid="guid2",
            user_tags=["tagtoremove"],
        )
        self.story2.save()

        self.story3 = MStarredStory(
            user_id=self.user.pk,
            starred_date=datetime.datetime.now(),
            story_feed_id=1,
            story_title="Test Story 3",
            story_guid="guid3",
            user_tags=["anothertag"],
        )
        self.story3.save()

        # Count tags to create the counts entries
        MStarredStoryCounts.count_for_user(self.user.pk)

    def tearDown(self):
        MStarredStory.objects(user_id=self.user.pk).delete()
        MStarredStoryCounts.objects(user_id=self.user.pk).delete()

    def test_delete_tag_removes_from_all_stories(self):
        """Tag removed from user_tags list."""
        response = self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": "tagtoremove"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # Check stories were updated
        story1 = MStarredStory.objects.get(user_id=self.user.pk, story_guid="guid1")
        story2 = MStarredStory.objects.get(user_id=self.user.pk, story_guid="guid2")

        self.assertNotIn("tagtoremove", story1.user_tags)
        self.assertIn("othertag", story1.user_tags)  # Other tags preserved

        self.assertNotIn("tagtoremove", story2.user_tags)

    def test_delete_tag_stories_remain_saved(self):
        """Stories still exist as starred, just without the tag."""
        response = self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": "tagtoremove"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # All stories should still exist
        self.assertEqual(MStarredStory.objects(user_id=self.user.pk).count(), 3)

    def test_delete_tag_removes_count(self):
        """MStarredStoryCounts entry deleted."""
        response = self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": "tagtoremove"},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)

        # Tag count should not exist
        tag_count = MStarredStoryCounts.objects(user_id=self.user.pk, tag="tagtoremove").first()
        self.assertIsNone(tag_count)

    def test_delete_tag_requires_auth(self):
        """Ensure endpoint requires login."""
        self.client.logout()
        response = self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": "tagtoremove"},
        )
        # Should return 403 Forbidden for AJAX requests (ajax_login_required decorator)
        self.assertEqual(response.status_code, 403)

    def test_delete_tag_empty_name_fails(self):
        """Validation: can't delete empty tag name."""
        response = self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": ""},
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], -1)

    def test_delete_last_tag_on_story(self):
        """Story remains saved with empty user_tags list."""
        # Delete 'tagtoremove' first
        self.client.post(
            reverse("delete-starred-tag"),
            {"tag_name": "tagtoremove"},
        )

        # Story2 now has no tags - verify it still exists
        story2 = MStarredStory.objects.get(user_id=self.user.pk, story_guid="guid2")
        self.assertIsNotNone(story2)
        self.assertEqual(len(story2.user_tags), 0)


class Test_ArchiveBackfillDispatch(TestCase):
    """An archive backfill starts one feed's walk every 10 seconds, which takes hours for a
    big subscription list. Queuing every walk up front left countdown tasks waiting in a
    worker for hours, past the broker's visibility timeout, so the broker handed them out
    again every hour (on 2026-10-10 each feed of a 3,910 feed backfill was walked up to 44
    times). A dispatcher now queues one batch at a time, so no task waits long
    (apps/reader/models.py dispatch_archive_backfill)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="dispatchtest", password="password", email="dispatch@test.com"
        )
        self.feeds = []
        for i in range(5):
            feed = Feed.objects.create(
                feed_address=f"http://example.com/dispatch{i}.xml",
                feed_link=f"http://example.com/dispatch{i}",
                feed_title=f"Dispatch Feed {i}",
            )
            self.feeds.append(feed)
            UserSubscription.objects.create(user=self.user, feed=feed, active=True)
        self.r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.feeds_key = UserSubscription.archive_backfill_feeds_key(self.user.pk)
        self.state_key = UserSubscription.archive_backfill_state_key(self.user.pk)
        self.claim_key = UserSubscription.archive_backfill_claim_key(self.user.pk)
        for key in (
            self.feeds_key,
            self.state_key,
            self.claim_key,
            UserSubscription.archive_backfill_pending_key(self.user.pk, 1.0),
        ):
            self.r.delete(key)
            self.addCleanup(self.r.delete, key)

    def tearDown(self):
        for feed in self.feeds:
            MStory.objects(story_feed_id=feed.pk).delete()

    def _store_feeds(self):
        UserSubscription.store_archive_backfill(self.user.pk, [feed.pk for feed in self.feeds])

    def _dispatch(self):
        UserSubscription.dispatch_archive_backfill(self.user.pk, start_time=1.0, starting_story_count=0)

    def _remaining(self):
        return [int(feed_id) for feed_id in self.r.lrange(self.feeds_key, 0, -1)]

    @patch("apps.profile.tasks.DispatchArchiveBackfill.apply_async")
    def test_a_backfill_stores_the_users_feeds_and_queues_the_dispatcher(self, mock_dispatch):
        UserSubscription.fetch_archive_feeds_for_user(self.user.pk)

        self.assertEqual(self._remaining(), [feed.pk for feed in self.feeds])
        self.assertTrue(self.r.exists(self.state_key))
        mock_dispatch.assert_called_once()
        self.assertEqual(mock_dispatch.call_args[1]["queue"], "search_indexer")

    @patch("apps.reader.models.ARCHIVE_BACKFILL_BATCH_SIZE", 2)
    @patch("apps.profile.tasks.FinishFetchArchiveFeeds.apply_async")
    @patch("apps.profile.tasks.DispatchArchiveBackfill.apply_async")
    @patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async")
    def test_each_dispatch_queues_one_batch_ten_seconds_apart(self, mock_chunk, mock_dispatch, mock_finish):
        self._store_feeds()

        self._dispatch()

        self.assertEqual([c[1]["countdown"] for c in mock_chunk.call_args_list], [0, 10])
        self.assertEqual(
            [c[1]["kwargs"]["feed_ids"] for c in mock_chunk.call_args_list],
            [[self.feeds[0].pk], [self.feeds[1].pk]],
        )
        # The next dispatch starts where this batch's spacing ends.
        self.assertEqual(mock_dispatch.call_args[1]["countdown"], 20)
        self.assertEqual(self._remaining(), [feed.pk for feed in self.feeds[2:]])
        mock_finish.assert_not_called()

        self._dispatch()
        self._dispatch()

        self.assertEqual(mock_chunk.call_count, len(self.feeds))
        self.assertEqual(mock_dispatch.call_count, 2)
        self.assertEqual(UserSubscription.archive_backfill_walks_pending(self.user.pk, 1.0), len(self.feeds))
        # After the last batch, the finish is queued for when the last walk has had its time limit.
        mock_finish.assert_called_once()
        finish_kwargs = mock_finish.call_args[1]
        self.assertEqual(finish_kwargs["countdown"], settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED)
        self.assertEqual(finish_kwargs["time_limit"], settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH)
        self.assertEqual(finish_kwargs["kwargs"]["user_id"], self.user.pk)

    @patch("apps.profile.tasks.DispatchArchiveBackfill.apply_async")
    @patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async")
    def test_a_dispatch_that_fails_partway_keeps_the_unqueued_feeds(self, mock_chunk, mock_dispatch):
        """Publishing gives up after about a second of broker errors. Feeds whose walks were
        not queued stay in the list for the dispatcher's retry, and only queued walks count
        as pending."""
        from kombu.exceptions import OperationalError

        self._store_feeds()
        mock_chunk.side_effect = [None, OperationalError("broker dropped")]

        with self.assertRaises(OperationalError):
            self._dispatch()

        self.assertEqual(self._remaining(), [feed.pk for feed in self.feeds[1:]])
        self.assertEqual(UserSubscription.archive_backfill_walks_pending(self.user.pk, 1.0), 1)

    @patch("apps.reader.models.ARCHIVE_BACKFILL_BATCH_SIZE", 2)
    @patch("apps.profile.tasks.FinishFetchArchiveFeeds.apply_async")
    @patch("apps.profile.tasks.DispatchArchiveBackfill.apply_async")
    @patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async")
    def test_a_second_dispatch_running_at_the_same_time_skips_no_feeds(
        self, mock_chunk, mock_dispatch, mock_finish
    ):
        """Celery can deliver a task twice. A second copy of a dispatch that reads the same
        batch before the first takes it off the list must not take off the next batch,
        whose walks nobody queued."""
        self._store_feeds()
        nested = []

        def duplicate_delivery(*args, **kwargs):
            if not nested:
                nested.append(True)
                self._dispatch()

        mock_chunk.side_effect = duplicate_delivery

        self._dispatch()

        self.assertEqual(
            [c[1]["kwargs"]["feed_ids"] for c in mock_chunk.call_args_list],
            [[self.feeds[0].pk], [self.feeds[1].pk]],
        )
        self.assertEqual(self._remaining(), [feed.pk for feed in self.feeds[2:]])

    @patch("apps.profile.tasks.FinishFetchArchiveFeeds.apply_async")
    @patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async")
    def test_a_dispatch_without_backfill_state_queues_nothing(self, mock_chunk, mock_finish):
        """A dispatch that finds no state for the backfill must not report it finished: the
        state is gone because the backfill was abandoned, not because its feeds ran out."""
        self.r.rpush(self.feeds_key, *[feed.pk for feed in self.feeds])

        self._dispatch()

        mock_chunk.assert_not_called()
        mock_finish.assert_not_called()

    def test_no_backfill_task_waits_past_the_broker_visibility_timeout(self):
        """Countdown tasks wait unacknowledged in a worker until they run, and a worker that
        is killed rather than stopped hands nothing back: the broker gives its tasks out
        again only once the visibility timeout passes. Every backfill task has to start and
        finish inside that timeout, and the timeout must stay at an hour so a killed worker's
        tasks are never stuck for longer."""
        from apps.profile.tasks import FinishFetchArchiveFeeds
        from apps.reader.models import (
            ARCHIVE_BACKFILL_BATCH_SIZE,
            ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS,
            ARCHIVE_BACKFILL_STAGGER_SECONDS,
        )
        from newsblur_web.celeryapp import app

        visibility_timeout = app.conf.broker_transport_options.get("visibility_timeout", 60 * 60)
        self.assertLessEqual(visibility_timeout, 60 * 60)

        last_walk_countdown = (ARCHIVE_BACKFILL_BATCH_SIZE - 1) * ARCHIVE_BACKFILL_STAGGER_SECONDS
        next_dispatch_countdown = ARCHIVE_BACKFILL_BATCH_SIZE * ARCHIVE_BACKFILL_STAGGER_SECONDS
        finish_countdown = last_walk_countdown + settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED
        # A walk waits for its countdown and then runs up to its time limit before it is acknowledged.
        self.assertLess(
            last_walk_countdown + settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED, visibility_timeout
        )
        self.assertLess(next_dispatch_countdown, visibility_timeout)
        self.assertLess(finish_countdown, visibility_timeout)
        self.assertLess(ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS, visibility_timeout)
        # The finish's Redis sync can run for most of an hour on a big subscription list, so it
        # is acknowledged when it starts rather than when it ends.
        self.assertFalse(FinishFetchArchiveFeeds.acks_late)


class Test_ArchiveBackfillFinish(TestCase):
    """The finish sends the archive email and syncs the user's feeds to Redis, so it waits
    until every walk the dispatcher queued has ended, however late the walks started
    (apps/reader/models.py archive_backfill_ready_to_finish)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="finishtest", password="password", email="finish@test.com"
        )
        self.feed = Feed.objects.create(
            feed_address="http://example.com/finish.xml",
            feed_link="http://example.com/finish",
            feed_title="Finish Feed",
        )
        self.r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.start_time = 1234.5
        self.earlier_start_time = 1000.25
        # Another of the backfill's walks, still going.
        self.other_feed_id = 990000301
        for key in (
            UserSubscription.archive_backfill_feeds_key(self.user.pk),
            UserSubscription.archive_backfill_state_key(self.user.pk),
            UserSubscription.archive_backfill_finished_key(self.user.pk, self.start_time),
            UserSubscription.archive_backfill_pending_key(self.user.pk, self.start_time),
            UserSubscription.archive_backfill_pending_key(self.user.pk, self.earlier_start_time),
            UserSubscription.archive_backfill_claim_key(self.user.pk),
        ):
            self.r.delete(key)
            self.addCleanup(self.r.delete, key)
        UserSubscription.store_archive_backfill(self.user.pk, [])
        self.finish_work = patch.object(
            UserSubscription, "finish_fetch_archive_feeds", return_value=(10, 5)
        ).start()
        self.email = patch("apps.profile.models.Profile.send_new_premium_archive_email").start()
        self.requeue = patch("apps.profile.tasks.FinishFetchArchiveFeeds.apply_async").start()
        self.addCleanup(patch.stopall)

    def _finish(self, rechecks=0):
        from apps.profile.tasks import FinishFetchArchiveFeeds

        FinishFetchArchiveFeeds(
            None, user_id=self.user.pk, start_time=self.start_time, starting_story_count=0, rechecks=rechecks
        )

    def test_the_finish_waits_while_walks_are_pending(self):
        from apps.reader.models import ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS

        UserSubscription.track_archive_backfill_walks(
            self.user.pk, self.start_time, [self.feed.pk, self.other_feed_id]
        )

        self._finish()

        self.finish_work.assert_not_called()
        self.email.assert_not_called()
        self.requeue.assert_called_once()
        self.assertEqual(self.requeue.call_args[1]["countdown"], ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS)
        self.assertEqual(self.requeue.call_args[1]["kwargs"]["rechecks"], 1)

    def test_the_finish_runs_once_when_the_walks_have_ended(self):
        self._finish()
        self._finish()

        self.finish_work.assert_called_once()
        self.email.assert_called_once_with(10, 5)
        self.requeue.assert_not_called()

    def test_the_finish_stops_waiting_after_its_last_recheck(self):
        """A walk killed at its hard time limit never lowers the count, so the finish runs
        anyway once it has waited its full allowance."""
        from apps.reader.models import ARCHIVE_BACKFILL_FINISH_MAX_RECHECKS

        UserSubscription.track_archive_backfill_walks(self.user.pk, self.start_time, [self.feed.pk])

        self._finish(rechecks=ARCHIVE_BACKFILL_FINISH_MAX_RECHECKS)

        self.finish_work.assert_called_once()
        self.requeue.assert_not_called()

    def test_a_walk_lowers_the_pending_count_even_when_it_fails(self):
        UserSubscription.track_archive_backfill_walks(self.user.pk, self.start_time, [self.feed.pk])

        with patch.object(Feed, "fill_out_archive_stories", side_effect=RuntimeError("fetch blew up")):
            with self.assertRaises(RuntimeError):
                UserSubscription.fetch_archive_feeds_chunk(
                    [self.feed.pk], user_id=self.user.pk, backfill_id=self.start_time
                )

        self.assertEqual(UserSubscription.archive_backfill_walks_pending(self.user.pk, self.start_time), 0)

    def test_a_walk_delivered_twice_ends_only_itself(self):
        """Celery can deliver a finished walk again when its acknowledgement is lost. The
        second delivery must not count as another walk ending, or the finish would run while
        a different walk is still going."""
        UserSubscription.track_archive_backfill_walks(
            self.user.pk, self.start_time, [self.feed.pk, self.other_feed_id]
        )

        with patch.object(Feed, "fill_out_archive_stories"):
            UserSubscription.fetch_archive_feeds_chunk(
                [self.feed.pk], user_id=self.user.pk, backfill_id=self.start_time
            )
            UserSubscription.fetch_archive_feeds_chunk(
                [self.feed.pk], user_id=self.user.pk, backfill_id=self.start_time
            )

        self.assertEqual(UserSubscription.archive_backfill_walks_pending(self.user.pk, self.start_time), 1)

    def test_a_late_walk_from_an_earlier_backfill_leaves_the_current_one_waiting(self):
        """A walk from an earlier backfill of the same feed can end after a new backfill has
        queued its own walk of that feed. It must not count as the new walk ending."""
        UserSubscription.track_archive_backfill_walks(self.user.pk, self.earlier_start_time, [self.feed.pk])
        UserSubscription.track_archive_backfill_walks(self.user.pk, self.start_time, [self.feed.pk])

        with patch.object(Feed, "fill_out_archive_stories"):
            UserSubscription.fetch_archive_feeds_chunk(
                [self.feed.pk], user_id=self.user.pk, backfill_id=self.earlier_start_time
            )

        self.assertEqual(UserSubscription.archive_backfill_walks_pending(self.user.pk, self.start_time), 1)

    def test_a_finish_that_cannot_queue_its_recheck_runs_now(self):
        """The finish is acknowledged when it starts, so if it can't queue its next check
        nothing else would ever sync the user's feeds or send the email."""
        from kombu.exceptions import OperationalError

        UserSubscription.track_archive_backfill_walks(self.user.pk, self.start_time, [self.feed.pk])
        self.requeue.side_effect = OperationalError("broker unreachable")

        self._finish()

        self.finish_work.assert_called_once()
        self.email.assert_called_once_with(10, 5)

    def test_the_finish_frees_the_users_claim(self):
        """A user who downgrades and upgrades again after the backfill finished gets a new one."""
        self.r.set(UserSubscription.archive_backfill_claim_key(self.user.pk), 1)

        self._finish()

        self.assertFalse(self.r.exists(UserSubscription.archive_backfill_claim_key(self.user.pk)))

    def test_a_dispatcher_out_of_retries_frees_the_users_claim(self):
        """A backfill whose dispatcher gives up is abandoned, so a later upgrade event can start
        a new one instead of being skipped for the life of the claim."""
        from apps.profile.tasks import DispatchArchiveBackfill

        self.r.set(UserSubscription.archive_backfill_claim_key(self.user.pk), 1)
        kwargs = dict(user_id=self.user.pk, start_time=self.start_time, starting_story_count=0)

        DispatchArchiveBackfill.on_failure(RuntimeError("broker down"), "task-id", (), kwargs, None)

        self.assertFalse(self.r.exists(UserSubscription.archive_backfill_claim_key(self.user.pk)))
        self.assertFalse(self.r.exists(UserSubscription.archive_backfill_state_key(self.user.pk)))


class Test_ArchiveBackfillScheduling(TestCase):
    """Concurrent payment webhooks for one archive upgrade must start one backfill of the
    user's feeds, not one per webhook (apps/reader/models.py schedule_fetch_archive_feeds_for_user)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="backfillonce", password="password", email="backfillonce@test.com"
        )
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        for key in (
            UserSubscription.archive_backfill_claim_key(self.user.pk),
            UserSubscription.archive_backfill_feeds_key(self.user.pk),
            UserSubscription.archive_backfill_state_key(self.user.pk),
        ):
            r.delete(key)
            self.addCleanup(r.delete, key)

    @patch("apps.profile.tasks.FetchArchiveFeedsForUser.apply_async")
    def test_archive_backfill_is_scheduled_once_while_one_is_running(self, mock_apply):
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)

        self.assertEqual(mock_apply.call_count, 1)

    @patch("apps.profile.tasks.FetchArchiveFeedsForUser.apply_async")
    def test_a_backfill_that_could_not_be_queued_can_be_scheduled_again(self, mock_apply):
        """A user who paid for Archive must not wait out the claim because the broker was
        briefly unreachable when the first upgrade event tried to queue their backfill."""
        from kombu.exceptions import OperationalError

        mock_apply.side_effect = [OperationalError("broker unreachable"), None]

        with self.assertRaises(OperationalError):
            UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)

        self.assertEqual(mock_apply.call_count, 2)

    @patch("apps.profile.tasks.FetchArchiveFeedsForUser.apply_async")
    def test_a_backfill_that_fails_before_queuing_its_feeds_can_be_scheduled_again(self, mock_apply):
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)
        with patch.object(
            UserSubscription, "build_archive_backfill", side_effect=RuntimeError("mongo unreachable")
        ):
            with self.assertRaises(RuntimeError):
                UserSubscription.fetch_archive_feeds_for_user(self.user.pk)
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)

        self.assertEqual(mock_apply.call_count, 2)

    @patch("apps.profile.tasks.FetchArchiveFeedsForUser.apply_async")
    def test_a_backfill_whose_dispatcher_could_not_be_queued_can_be_scheduled_again(self, mock_apply):
        """No feed walk is queued until the dispatcher runs, so a failure queuing it frees
        the claim without risking walking any feed twice."""
        from kombu.exceptions import OperationalError

        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)
        with patch(
            "apps.profile.tasks.DispatchArchiveBackfill.apply_async",
            side_effect=OperationalError("broker unreachable"),
        ):
            with self.assertRaises(OperationalError):
                UserSubscription.fetch_archive_feeds_for_user(self.user.pk)
        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)

        self.assertEqual(mock_apply.call_count, 2)


class Test_FinishArchiveFeedsSyncRedis(TestCase):
    """Tests for sync_redis calls in finish_fetch_archive_feeds (apps/reader/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="finishtest", password="password", email="finish@test.com"
        )
        self.feeds = []
        for i in range(3):
            feed = Feed.objects.create(
                feed_address=f"http://example.com/finish{i}.xml",
                feed_link=f"http://example.com/finish{i}",
                feed_title=f"Finish Feed {i}",
            )
            self.feeds.append(feed)
            UserSubscription.objects.create(user=self.user, feed=feed, active=True)

    def tearDown(self):
        for feed in self.feeds:
            MStory.objects(story_feed_id=feed.pk).delete()

    @patch("apps.reader.models.MStory.objects")
    @patch("apps.reader.models.time.sleep")
    @patch("apps.rss_feeds.models.Feed.sync_redis")
    @patch("apps.reader.models.redis.Redis")
    def test_finish_fetch_calls_sync_redis_for_each_feed(
        self, mock_redis_cls, mock_sync_redis, mock_sleep, mock_mstory_objects
    ):
        """finish_fetch_archive_feeds should call sync_redis on each subscribed feed."""
        mock_redis_cls.return_value = MagicMock()
        mock_mstory_objects.return_value.count.return_value = 0

        start_time = time.time()
        UserSubscription.finish_fetch_archive_feeds(self.user.pk, start_time, 0)

        # sync_redis should be called once per feed
        self.assertEqual(
            mock_sync_redis.call_count,
            len(self.feeds),
            f"sync_redis should be called {len(self.feeds)} times, got {mock_sync_redis.call_count}",
        )

    @patch("apps.reader.models.MStory.objects")
    @patch("apps.reader.models.time.sleep")
    @patch("apps.rss_feeds.models.Feed.sync_redis")
    @patch("apps.reader.models.redis.Redis")
    def test_finish_fetch_staggers_sync_redis_with_sleep(
        self, mock_redis_cls, mock_sync_redis, mock_sleep, mock_mstory_objects
    ):
        """finish_fetch_archive_feeds should sleep between sync_redis calls to avoid Redis spike."""
        mock_redis_cls.return_value = MagicMock()
        mock_mstory_objects.return_value.count.return_value = 0

        # Patching apps.reader.models.time.sleep neutralizes sleep on the global time
        # module. Background daemon threads (e.g. pymongo's PeriodicExecutor, whose
        # busy-wait loop calls time.sleep(0.5)) would then spin at full speed, both
        # polluting the call list with tens of thousands of unrelated sleep(0.5) calls
        # and flooding the mock with enough recorded calls to hang the test (an 8-minute
        # CI timeout was observed). So: sleeps from this test's own thread (where the
        # synchronous finish_fetch_archive_feeds runs) are recorded and skipped; sleeps
        # from any other thread run the real sleep so those threads stay well-behaved.
        test_thread = threading.current_thread()
        sleep_calls = []

        def record_sleep(*args, **kwargs):
            if threading.current_thread() is test_thread:
                sleep_calls.append(call(*args, **kwargs))
            else:
                _REAL_SLEEP(*args, **kwargs)

        mock_sleep.side_effect = record_sleep

        start_time = time.time()
        UserSubscription.finish_fetch_archive_feeds(self.user.pk, start_time, 0)

        # sleep(0.5) should be called between feeds (n-1 times for n feeds).
        expected_sleeps = len(self.feeds) - 1
        sleep_half_calls = [c for c in sleep_calls if c == call(0.5)]
        self.assertEqual(
            len(sleep_half_calls),
            expected_sleeps,
            f"time.sleep(0.5) should be called {expected_sleeps} times (between feeds), "
            f"got {len(sleep_half_calls)}",
        )

    @patch("apps.reader.models.MStory.objects")
    @patch("apps.reader.models.time.sleep")
    @patch("apps.rss_feeds.models.Feed.sync_redis")
    @patch("apps.reader.models.redis.Redis")
    def test_finish_fetch_publishes_done_before_sync(
        self, mock_redis_cls, mock_sync_redis, mock_sleep, mock_mstory_objects
    ):
        """finish_fetch_archive_feeds should publish fetch_archive:done to Redis pubsub."""
        mock_r = MagicMock()
        mock_redis_cls.return_value = mock_r
        mock_mstory_objects.return_value.count.return_value = 0

        start_time = time.time()
        UserSubscription.finish_fetch_archive_feeds(self.user.pk, start_time, 0)

        # Verify fetch_archive:done was published
        mock_r.publish.assert_called_with(self.user.username, "fetch_archive:done")


class Test_VerifyFeedsScheduled(TestCase):
    """UserSubscription.verify_feeds_scheduled (apps/reader/models.py) must not
    repeatedly schedule inactive subscriptions, queued/tasked feeds, or backed-off
    feeds whose next_scheduled_update is still in the future (forum #13966)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="schedcheck", password="testpass", email="schedcheck@test.com"
        )
        self.user.profile.last_seen_on = datetime.datetime.utcnow()
        self.user.profile.save()

    def _make_feed(self, suffix, active_sub=True, next_update=None, active_subscribers=1):
        now = datetime.datetime.utcnow()
        feed = Feed.objects.create(
            feed_address=f"https://www.reddit.com/r/python/comments/{suffix}/t/.rss",
            feed_link=f"https://www.reddit.com/r/python/comments/{suffix}/t/",
            feed_title=f"Feed {suffix}",
            num_subscribers=1,
            active_subscribers=active_subscribers,
            next_scheduled_update=next_update or (now - datetime.timedelta(hours=2)),
        )
        UserSubscription.objects.create(user=self.user, feed=feed, active=active_sub)
        return feed

    def test_verify_feeds_scheduled_skips_inactive_queued_tasked_and_respects_future_backoff(self):
        from apps.rss_feeds.fake_redis import FakeRedis

        now = datetime.datetime.utcnow()
        muted_feed = self._make_feed("muted1", active_sub=False, active_subscribers=0)
        queued_feed = self._make_feed("queued1", active_sub=True)
        tasked_feed = self._make_feed("tasked1", active_sub=True)
        future_due = now + datetime.timedelta(days=5)
        future_feed = self._make_feed("future1", active_sub=True, next_update=future_due)
        overdue_feed = self._make_feed("overdue1", active_sub=True)

        fake_redis = FakeRedis()
        fake_redis.sadd("queued_feeds", queued_feed.pk)
        fake_redis.zadd("tasked_feeds", {tasked_feed.pk: time.time()})

        with (
            patch("apps.reader.models.redis.Redis", return_value=fake_redis),
            patch("apps.rss_feeds.models.redis.Redis", return_value=fake_redis),
        ):
            UserSubscription.verify_feeds_scheduled(self.user.pk)

        # Inactive subscription must never be scheduled.
        self.assertIsNone(fake_redis.zscore("scheduled_updates", muted_feed.pk))
        # Feeds already queued (Redis SET) or tasked (Redis ZSET) must not be re-scheduled.
        self.assertIsNone(fake_redis.zscore("scheduled_updates", queued_feed.pk))
        self.assertIsNone(fake_redis.zscore("scheduled_updates", tasked_feed.pk))
        # Active overdue feed is scheduled immediately.
        overdue_score = fake_redis.zscore("scheduled_updates", overdue_feed.pk)
        self.assertIsNotNone(overdue_score)
        self.assertLessEqual(overdue_score, time.time() + 10)
        # Active unscheduled feed with a future backoff keeps its future scheduled time.
        future_score = fake_redis.zscore("scheduled_updates", future_feed.pk)
        self.assertIsNotNone(future_score)
        self.assertGreater(future_score, time.time() + 4 * 86400)


class Test_StarredHighlights(TestCase):
    """Highlights counts, RSS feed, and starred_stories filtering across platforms
    (apps/reader/views.py, apps/rss_feeds/models.py, forum #14019)."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(
            username="highlightuser", password="password", email="highlight@test.com"
        )
        self.user.profile.is_premium = True
        self.user.profile.save()
        self.client.login(username="highlightuser", password="password")

        self.feed = Feed.objects.create(
            feed_address="http://example.com/highlights.xml",
            feed_link="http://example.com/highlights",
            feed_title="Highlights Feed",
        )
        now = datetime.datetime.utcnow()
        self.story_a = MStory(
            story_feed_id=self.feed.pk,
            story_date=now,
            story_title="First Highlighted Story",
            story_guid="hl-guid-1",
            story_permalink="http://example.com/1",
            story_content="First passage to highlight. Second passage to highlight.",
        )
        self.story_a.save()
        self.story_b = MStory(
            story_feed_id=self.feed.pk,
            story_date=now - datetime.timedelta(minutes=5),
            story_title="Plain Saved Story",
            story_guid="hl-guid-2",
            story_permalink="http://example.com/2",
            story_content="No highlights in this story.",
        )
        self.story_b.save()

    def tearDown(self):
        MStory.objects(story_feed_id=self.feed.pk).delete()
        MStarredStory.objects(story_feed_id=self.feed.pk).delete()
        MStarredStory.objects(user_id=self.user.pk).delete()
        MStarredStoryCounts.objects(user_id=self.user.pk).delete()
        MActivity.objects(user_id=self.user.pk).delete()

    @patch("apps.rss_feeds.models.MStarredStoryCounts.schedule_count_tags_for_user")
    def test_saving_multiple_highlights_at_once_updates_count_and_slug(self, _mock_schedule):
        response = self.client.post(
            "/reader/mark_story_hash_as_starred",
            {
                "story_hash": self.story_a.story_hash,
                "highlights[]": ["First passage", "Second passage"],
            },
        )
        data = json.decode(response.content)
        self.assertEqual(data["code"], 1)

        highlights_rows = [c for c in data["starred_counts"] if c.get("is_highlights")]
        self.assertEqual(len(highlights_rows), 1)
        self.assertEqual(highlights_rows[0]["count"], 1)
        self.assertTrue(highlights_rows[0]["feed_address"].endswith("/_highlights"))

        # Clearing all highlights removes the Highlights count row immediately.
        clear_resp = self.client.post(
            "/reader/mark_story_hash_as_starred",
            {"story_hash": self.story_a.story_hash},
        )
        clear_data = json.decode(clear_resp.content)
        self.assertEqual([c for c in clear_data["starred_counts"] if c.get("is_highlights")], [])

    @patch("apps.rss_feeds.models.MStarredStoryCounts.schedule_count_tags_for_user")
    def test_unstarring_highlighted_story_immediately_decrements_highlights_count(self, _mock_schedule):
        self.client.post(
            "/reader/mark_story_hash_as_starred",
            {
                "story_hash": self.story_a.story_hash,
                "highlights[]": ["First passage"],
            },
        )
        unstar_resp = self.client.post(
            "/reader/mark_story_hash_as_unstarred",
            {"story_hash": self.story_a.story_hash},
        )
        unstar_data = json.decode(unstar_resp.content)
        self.assertEqual(unstar_data["code"], 1)
        self.assertEqual([c for c in unstar_data["starred_counts"] if c.get("is_highlights")], [])

    @patch("apps.rss_feeds.models.MStarredStoryCounts.schedule_count_tags_for_user")
    def test_highlights_rss_feed_only_returns_highlighted_stories(self, _mock_schedule):
        self.client.post(
            "/reader/mark_story_hash_as_starred",
            {
                "story_hash": self.story_a.story_hash,
                "highlights[]": ["First passage"],
            },
        )
        # Also save a story with a tag literally named "Highlights" to ensure no slug collision.
        self.client.post(
            "/reader/mark_story_hash_as_starred",
            {"story_hash": self.story_b.story_hash, "user_tags[]": ["Highlights"]},
        )

        highlights_url = reverse(
            "starred-stories-rss-feed-tag",
            kwargs={
                "user_id": self.user.pk,
                "secret_token": self.user.profile.secret_token,
                "tag_slug": "_highlights",
            },
        )
        response = self.client.get(highlights_url)
        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn("Saved Stories - Highlights", body)
        self.assertIn("/saved/-highlights", body)
        self.assertNotIn("/saved/_highlights", body)
        self.assertIn("First Highlighted Story", body)
        self.assertNotIn("Plain Saved Story", body)

        tag_url = reverse(
            "starred-stories-rss-feed-tag",
            kwargs={
                "user_id": self.user.pk,
                "secret_token": self.user.profile.secret_token,
                "tag_slug": "highlights",
            },
        )
        tag_response = self.client.get(tag_url)
        self.assertEqual(tag_response.status_code, 200)
        tag_body = tag_response.content.decode("utf-8")
        self.assertIn("Plain Saved Story", tag_body)
        self.assertNotIn("First Highlighted Story", tag_body)

    @patch("apps.rss_feeds.models.MStarredStoryCounts.schedule_count_tags_for_user")
    def test_load_starred_stories_highlights_requires_premium_and_filters_stories(self, _mock_schedule):
        self.client.post(
            "/reader/mark_story_hash_as_starred",
            {
                "story_hash": self.story_a.story_hash,
                "highlights[]": ["First passage"],
            },
        )
        self.client.post(
            "/reader/mark_story_hash_as_starred",
            {"story_hash": self.story_b.story_hash},
        )

        premium_resp = self.client.get(reverse("load-starred-stories"), {"highlights": "true", "v": 2})
        premium_data = json.decode(premium_resp.content)
        self.assertEqual(
            [s["story_hash"] for s in premium_data["stories"]],
            [self.story_a.story_hash],
        )

        # Searching inside Highlights must keep the highlights filter rather than broadening to all saved stories.
        search_resp = self.client.get(
            reverse("load-starred-stories"),
            {"highlights": "true", "query": "Story", "v": 2},
        )
        search_data = json.decode(search_resp.content)
        self.assertEqual(
            [s["story_hash"] for s in search_data["stories"]],
            [self.story_a.story_hash],
        )

        self.user.profile.is_premium = False
        self.user.profile.save()
        free_resp = self.client.get(reverse("load-starred-stories"), {"highlights": "true", "v": 2})
        free_data = json.decode(free_resp.content)
        self.assertEqual(free_data["stories"], [])
        self.assertIn("premium", free_data["message"].lower())
