import ipaddress
import json
import zlib
from datetime import timedelta
from unittest.mock import patch

import redis
import requests
import sentry_sdk
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from mongoengine.context_managers import switch_db
from sentry_sdk.integrations.django import DjangoIntegration

from apps.archive_assistant.tools import execute_tool
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.reader.models import (
    FeedCredential,
    MCustomFeedIcon,
    RUserUnreadStory,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.rss_feeds.fake_redis import FakeRedis
from apps.rss_feeds.models import Feed, MFetchHistory, MStarredStory, MStory, merge_feeds
from apps.rss_feeds.page_importer import PageImporter
from apps.rss_feeds.text_importer import TextImporter
from apps.search.models import MUserSearch
from utils import domain_fetch_limiter
from utils.feed_fetcher import FEED_ERRHTTP, FEED_OK, FetchFeed, ProcessFeed
from utils.sentry_filters import scrub_feed_credentials


class Test_FeedAuth(TransactionTestCase):
    collection = "https://standardebooks.org/feeds/atom/collections/martian"
    email = "patron+books@example.org"

    def setUp(self):
        self.user = User.objects.create_user("martian")
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)
        for target in (
            "apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers",
            "apps.social.models.MActivity.new_feed_subscription",
            "apps.statistics.rtrending_subscriptions.RTrendingSubscription.add_subscription",
        ):
            mock = patch(target)
            mock.start()
            self.addCleanup(mock.stop)
        index_task = patch("apps.search.models.IndexFeedsForSearch.apply_async")
        self.index_task = index_task.start()
        self.addCleanup(index_task.stop)
        dns = patch(
            "utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")}
        )
        dns.start()
        self.addCleanup(dns.stop)
        outbound = patch("requests.adapters.HTTPAdapter.send", side_effect=self.publisher)
        self.send = outbound.start()
        self.addCleanup(outbound.stop)
        self.publisher_status = 200
        self.feed_body = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Martian</title></feed>'

    def publisher(self, request, **kwargs):
        self.assertEqual(request.url, self.collection)
        response = requests.Response()
        response.url = request.url
        response.request = request
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Basic realm="Patrons"'
        response._content = b"<html>Sign in</html>"
        auth = requests.auth.HTTPBasicAuth(self.email, "")
        expected = requests.Request("GET", self.collection, auth=auth).prepare().headers["Authorization"]
        name, value = getattr(self, "required_header", ("Authorization", expected))
        if request.headers.get(name) == value:
            response.status_code = self.publisher_status
            if self.publisher_status == 302:
                response.headers["Location"] = "https://other.example/collect"
            elif self.publisher_status == 200:
                response._content = self.feed_body
                response.headers["Content-Type"] = getattr(self, "content_type", "application/atom+xml")
        return response

    def add(self, **params):
        with patch.object(Feed, "update", autospec=True, side_effect=lambda feed, **kw: feed):
            response = self.client.post("/reader/add_url", {"url": self.collection, **params})
        self.assertNotIn(self.email, response.content.decode())
        return json.loads(response.content)

    def test_add_and_refresh_private_collection(self):
        denied = self.add()
        self.assertTrue(denied["feed_auth_allowed"])
        self.assertFalse(self.user.subscriptions.exists())
        added = self.add(feed_auth_type="basic", feed_auth_username=self.email)
        self.assertEqual(added["code"], 1)
        self.assertTrue(added["feed"]["is_authenticated_feed"])
        feed = self.user.subscriptions.get().feed
        self.assertNotIn("patron", feed.feed_address)
        self.assertTrue(feed.is_private_branch)
        self.assertNotIn(self.email.encode(), bytes(FeedCredential.objects.get().encrypted_credentials))
        self.assertEqual(
            self.add(url=self.collection.replace("://", "://patron+books%40example.org@"))["feed"]["id"],
            feed.pk,
        )
        status, parsed = FetchFeed(feed.pk, {"force": True}).fetch()
        self.assertEqual(status, FEED_OK)
        self.assertEqual(parsed.feed.title, "Martian")
        self.send.reset_mock()
        self.publisher_status = 302
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        self.assertEqual(self.send.call_count, 1)
        self.user.subscriptions.all().delete()
        self.assertFalse(FeedCredential.objects.exists())
        self.send.reset_mock()
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        self.send.assert_not_called()

    def save_login(self, feed, secret, address=""):
        return self.add(
            url=address, feed_auth_feed_id=feed.pk, feed_auth_type="bearer", feed_auth_secret=secret
        )

    def test_remove_login_pauses_refresh_and_keeps_folder_and_saved_copy(self):
        feed, story = self.private_story()
        subscription = self.user.subscriptions.get()
        folders = UserSubscriptionFolders.objects.get(user=self.user)
        folders.folders = json.dumps([{"Books": [feed.pk]}])
        folders.save()
        self.client.post("/reader/mark_story_hash_as_starred", {"story_hash": story.story_hash})
        self.send.reset_mock()
        response = self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["code"], 1)
        self.assertFalse(FeedCredential.objects.filter(subscription=subscription).exists())
        self.assertFalse(MStory.objects(story_feed_id=feed.pk))
        saved = json.loads(self.client.get("/reader/starred_stories", {"h": story.story_hash}).content)
        self.assertEqual([s["story_hash"] for s in saved["stories"]], [story.story_hash])
        folders.refresh_from_db()
        self.assertEqual(json.loads(folders.folders), [{"Books": [feed.pk]}])
        self.assertTrue(self.user.subscriptions.get().canonical()["feed_login_paused"])
        paused = json.loads(self.client.get(f"/reader/feed/{feed.pk}").content)
        self.assertEqual(paused["stories"], [])
        self.assertTrue(paused["feed_login_paused"])
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        self.assertEqual(self.save_login(feed, "secret", "https://other.example.org")["code"], -1)
        self.send.assert_not_called()

        self.required_header = ("Authorization", "Bearer new-login")
        self.assertEqual(self.save_login(feed, "new-login", self.collection)["new_feed_id"], feed.pk)
        self.assertEqual(self.user.subscriptions.get().pk, subscription.pk)
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_OK)

    def test_only_the_reader_who_saved_a_story_can_open_its_text_after_login_removal(self):
        feed, story = self.private_story()
        self.client.post("/reader/mark_story_hash_as_starred", {"story_hash": story.story_hash})
        text = "The full chapter from the saved edition. " * 5
        MStarredStory.objects(user_id=self.user.pk, story_hash=story.story_hash).update_one(
            set__original_text_z=zlib.compress(text.encode())
        )
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        path = "/rss_feeds/original_text"
        params = {"story_hash": story.story_hash}
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["original_text"], text)
        # apps/reader/test_feed_auth.py: a more recent saved edition sorts before the reader's.
        other = User.objects.create_user("jupiter")
        other_text = "Another reader's saved edition. " * 5
        MStarredStory(
            user_id=other.pk,
            story_feed_id=feed.pk,
            story_guid=story.story_guid,
            starred_date=timezone.now() + timedelta(days=1),
            original_text_z=zlib.compress(other_text.encode()),
        ).save()
        response = self.client.get(path, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content)["original_text"], text)
        self.client.force_login(other)
        self.assertEqual(json.loads(self.client.get(path, params).content)["original_text"], other_text)
        self.client.force_login(User.objects.create_user("saturn"))
        self.assertEqual(self.client.get(path, params).status_code, 404)

    def test_annotations_still_save_on_an_existing_copy_after_login_removal(self):
        feed, story = self.private_story()
        path = "/reader/mark_story_hash_as_starred"
        self.client.post(path, {"story_hash": story.story_hash})
        saved = MStarredStory.objects.get(user_id=self.user.pk, story_hash=story.story_hash)
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        edits = {
            "story_hash": story.story_hash,
            "user_notes": "Read again",
            "user_tags": ["books"],
            "highlights": ["Private contents"],
        }
        self.client.post(path, edits)
        saved.reload()
        self.assertEqual(zlib.decompress(saved.story_content_z), b"Private contents")
        self.assertEqual(saved.user_notes, edits["user_notes"])
        self.assertEqual(saved.user_tags, edits["user_tags"])
        self.assertEqual(saved.highlights, edits["highlights"])
        other = User.objects.create_user("venus")
        self.client.force_login(other)
        self.assertEqual(json.loads(self.client.post(path, edits).content)["code"], -1)
        self.assertFalse(MStarredStory.objects(user_id=other.pk))

    def test_saving_a_matching_guid_from_another_feed_preserves_the_saved_edition(self):
        feed, story = self.private_story()
        path = "/reader/mark_story_hash_as_starred"
        self.client.post(path, {"story_hash": story.story_hash, "user_notes": "Private notes"})
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        other = Feed.objects.create(feed_address="https://example.org/other.xml")
        newer = MStory(
            story_feed_id=other.pk,
            story_date=timezone.now(),
            story_title="Another edition",
            story_guid=story.story_guid,
        ).save()
        response = self.client.post(path, {"story_hash": newer.story_hash, "user_notes": "Public edition"})
        data = json.loads(response.content)
        self.assertEqual(data["code"], -1)
        self.assertNotRegex(data["message"], r"(?i)(E11000|duplicate key|starred_stories|story_guid)")
        saved = MStarredStory.objects.get(user_id=self.user.pk)
        self.assertEqual(saved.story_hash, story.story_hash)
        self.assertEqual(saved.user_notes, "Private notes")

    def test_late_article_downloads_cannot_restore_stories_after_login_removal(self):
        feed, story = self.private_story()
        page = PageImporter(feed, story=MStory.objects.get(id=story.id))
        text = TextImporter(MStory.objects.get(id=story.id), feed=feed)
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        cache = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        html = "<p>Private article content from an earlier request.</p>"
        for view in ("Text", "Original"):
            with self.subTest(view=view):
                if view == "Text":
                    text.process_content(html, story.story_title, story.story_permalink, None)
                else:
                    page.save_story(html)
                self.assertFalse(MStory.objects(story_feed_id=feed.pk))
                self.assertIsNone(cache.zscore(f"zF:{feed.pk}", story.story_hash))

    def test_an_in_flight_response_cannot_repopulate_a_removed_login(self):
        feed, _ = self.private_story()
        self.feed_body = (
            b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Martian</title>'
            b'<entry><id>book</id><title>Book</title><link href="https://example.org/book"/></entry></feed>'
        )
        status, parsed = FetchFeed(feed.pk, {"force": True}).fetch()
        self.assertEqual(status, FEED_OK)
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        self.required_header = ("Authorization", "Bearer updated")
        self.assertEqual(self.save_login(feed, "updated", self.collection)["code"], 1)
        options = {"verbose": False, "updates_off": False, "force": True}
        ProcessFeed(feed.pk, parsed, options).process()
        self.assertFalse(MStory.objects(story_feed_id=feed.pk))
        status, current = FetchFeed(feed.pk, {"force": True}).fetch()
        self.assertEqual(status, FEED_OK)
        ProcessFeed(feed.pk, current, options).process()
        self.assertTrue(MStory.objects(story_feed_id=feed.pk, story_title="Book"))

    def test_removing_login_forgets_only_this_feeds_manual_unreads(self):
        feed, story = self.private_story()
        other = Feed.objects.create(feed_address="https://example.org/other.xml")
        other_hash = MStory.feed_guid_hash_unsaved(other.pk, "other")
        cache = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        ranked = f"zU:{self.user.pk}:{feed.pk}"
        paged = f"zUP:{self.user.pk}:{feed.pk}"
        self.addCleanup(cache.delete, ranked, paged)
        for key in (story.story_hash, other_hash):
            RUserUnreadStory.mark_unread(self.user.pk, key, story.story_date, r=cache)
            self.addCleanup(RUserUnreadStory.mark_read, self.user.pk, key, r=cache)
        cache.zadd(ranked, {story.story_hash: 1})
        cache.zadd(paged, {story.story_hash: 1})
        self.client.post("/reader/remove_feed_login", {"feed_id": feed.pk})
        self.assertFalse(RUserUnreadStory.get_stories_and_dates(self.user.pk, feed.pk, r=cache))
        self.assertFalse(cache.exists(ranked))
        self.assertFalse(cache.exists(paged))
        self.assertIsNone(cache.zscore(f"uU:{self.user.pk}", story.story_hash))
        self.assertIsNotNone(cache.zscore(f"uU:{self.user.pk}", other_hash))

    def test_only_owner_can_remove_login_even_after_downgrade(self):
        feed, story = self.private_story()
        path = "/reader/remove_feed_login"
        self.assertEqual(self.client.get(path, {"feed_id": feed.pk}).status_code, 405)
        self.client.force_login(User.objects.create_user("saturn"))
        self.assertEqual(json.loads(self.client.post(path, {"feed_id": feed.pk}).content)["code"], -1)
        self.assertTrue(MStory.objects(id=story.id))
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_OK)
        self.user.profile.is_archive = False
        self.user.profile.save()
        self.client.force_login(self.user)
        self.assertEqual(json.loads(self.client.post(path, {"feed_id": feed.pk}).content)["code"], 1)
        self.assertFalse(FeedCredential.objects.filter(subscription__feed=feed).exists())

    def test_site_settings_validates_new_login_before_replacing_the_old_login(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        self.assertEqual(self.save_login(feed, "wrong")["code"], -1)
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_OK)
        self.required_header = ("Authorization", "Bearer refreshed")
        result = self.save_login(feed, "refreshed")
        self.assertEqual(result["new_feed_id"], feed.pk)
        self.assertNotIn("refreshed", str(result))
        settings = self.client.get(f"/rss_feeds/feed_settings/{feed.pk}")
        self.assertEqual(json.loads(settings.content)["feed_auth_type"], "bearer")
        self.assertNotIn(b"refreshed", settings.content)
        self.assertNotIn(self.collection.encode(), settings.content)
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_OK)
        self.assertEqual(self.user.subscriptions.count(), 1)
        self.send.reset_mock()
        self.assertEqual(self.save_login(feed, "refreshed", "https://other.example.org")["code"], -1)
        other = User.objects.create_user("pluto")
        other.profile.is_archive = True
        other.profile.save()
        self.client.force_login(other)
        self.assertEqual(self.save_login(feed, "refreshed")["code"], -1)
        self.send.assert_not_called()

    def test_site_settings_only_switches_the_reader_who_signs_in(self):
        search = MUserSearch.get_user(self.user.pk)
        search.subscriptions_indexed = True
        search.save()
        public = Feed.objects.create(feed_address=self.collection)
        other = User.objects.create_user("neptune")
        UserSubscription.objects.create(user=other, feed=public)
        UserSubscription.objects.create(user=self.user, feed=public, user_title="My shelf")
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=self.user)
        folders.folders = json.dumps([{"Books": [public.pk]}])
        folders.save()
        self.required_header = ("Authorization", "Bearer valid")
        self.assertEqual(self.save_login(public, "valid", "https://other.example.org")["code"], -1)
        self.send.assert_not_called()
        result = self.save_login(public, "valid", self.collection)
        private = self.user.subscriptions.get()
        self.assertTrue(private.feed.is_authenticated_feed)
        self.assertEqual(private.user_title, "My shelf")
        self.assertEqual(private.feed_id, result["new_feed_id"])
        self.index_task.assert_called_once()
        self.assertEqual(self.index_task.call_args.kwargs["kwargs"]["feed_ids"], [private.feed_id])
        folders.refresh_from_db()
        self.assertEqual(json.loads(folders.folders), [{"Books": [private.feed_id]}])
        self.assertEqual(other.subscriptions.get().feed_id, public.pk)
        self.assertEqual(FetchFeed(private.feed_id, {}).fetch()[0], FEED_OK)

    def test_signing_in_moves_only_the_readers_notifications_and_icon(self):
        public = Feed.objects.create(feed_address=self.collection)
        other = User.objects.create_user("io")
        for reader in (self.user, other):
            UserSubscription.objects.create(user=reader, feed=public)
            MUserFeedNotification.objects.create(user_id=reader.pk, feed_id=public.pk, is_web=True)
            MUserClassifierNotification.objects.create(
                user_id=reader.pk,
                feed_id=public.pk,
                classifier_type="title",
                classifier_value="Mars",
                is_web=True,
            )
            MCustomFeedIcon.save_feed_icon(reader.pk, public.pk, "emoji", "🚀")

        self.required_header = ("Authorization", "Bearer valid")
        private_id = self.save_login(public, "valid", self.collection)["new_feed_id"]
        for reader, expected in ((self.user, private_id), (other, public.pk)):
            for model in (MUserFeedNotification, MUserClassifierNotification, MCustomFeedIcon):
                with self.subTest(reader=reader.username, model=model.__name__):
                    self.assertEqual(model.objects.get(user_id=reader.pk).feed_id, expected)

    def test_rolled_back_login_keeps_alerts_and_icon_on_the_public_feed(self):
        public = Feed.objects.create(feed_address=self.collection)
        UserSubscription.objects.create(user=self.user, feed=public)
        MUserFeedNotification.objects.create(user_id=self.user.pk, feed_id=public.pk, is_web=True)
        MCustomFeedIcon.save_feed_icon(self.user.pk, public.pk, "emoji", "🚀")
        self.required_header = ("Authorization", "Bearer valid")

        with transaction.atomic():
            self.assertNotEqual(self.save_login(public, "valid", self.collection)["new_feed_id"], public.pk)
            transaction.set_rollback(True)

        self.assertEqual(self.user.subscriptions.get().feed_id, public.pk)
        self.assertEqual(MUserFeedNotification.objects.get(user_id=self.user.pk).feed_id, public.pk)
        self.assertEqual(MCustomFeedIcon.objects.get(user_id=self.user.pk).feed_id, public.pk)

    def test_signing_in_merges_alert_channels_when_already_subscribed_privately(self):
        self.required_header = ("Authorization", "Bearer valid")
        private_id = self.add(feed_auth_type="bearer", feed_auth_secret="valid")["feed"]["id"]
        public = Feed.objects.create(feed_address=self.collection)
        UserSubscription.objects.create(user=self.user, feed=public)
        for feed_id, channel in ((private_id, "is_web"), (public.pk, "is_email")):
            MUserClassifierNotification.objects.create(
                user_id=self.user.pk,
                feed_id=feed_id,
                classifier_type="title",
                classifier_value="Mars",
                **{channel: True},
            )
        MCustomFeedIcon.save_feed_icon(self.user.pk, private_id, "emoji", "🌙")
        MCustomFeedIcon.save_feed_icon(self.user.pk, public.pk, "emoji", "🚀")

        self.assertEqual(self.save_login(public, "valid", self.collection)["new_feed_id"], private_id)
        alert = MUserClassifierNotification.objects.get(user_id=self.user.pk)
        self.assertEqual(alert.feed_id, private_id)
        self.assertCountEqual(alert.notification_types, ["web", "email"])
        self.assertEqual(MCustomFeedIcon.objects.get(user_id=self.user.pk).icon_data, "🌙")

    def test_refresh_uses_the_publishers_xml_charset_but_converts_json_feed_as_utf8(self):
        title = "Łódź"
        self.content_type = "application/atom+xml; charset=iso-8859-2"
        self.feed_body = f'<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title></feed>'.encode(
            "iso-8859-2"
        )
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[1].feed.title, title)
        self.content_type = "application/feed+json; charset=iso-8859-2"
        self.feed_body = json.dumps({"title": title, "items": []}).encode()
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[1].feed.title, title)

    def test_relative_links_resolve_against_the_publisher_without_private_query_parameters(self):
        self.collection = "https://example.org/members/feed.xml?key=private"
        self.feed_body = b"""<feed xmlns="http://www.w3.org/2005/Atom">
            <title>Member news</title>
            <entry><title>News</title><link href="news/1"/>
            <content type="html">&lt;img src="photos/1.jpg"/&gt;</content></entry></feed>"""
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        _, parsed = FetchFeed(feed.pk, {}).fetch()
        entry = parsed.entries[0]
        self.assertEqual(entry.link, "https://example.org/members/news/1")
        self.assertIn("https://example.org/members/photos/1.jpg", entry.content[0].value)
        self.assertNotIn("key=private", str(parsed))

    @override_settings(DOMAIN_FETCHES_PER_MINUTE=1, DOMAIN_FETCHES_PER_MINUTE_OVERRIDES={})
    def test_private_refresh_shares_the_publishers_public_fetch_budget(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        with patch.object(domain_fetch_limiter, "redis") as budget, patch(
            "utils.feed_fetcher.Dispatcher.run_jobs", return_value=None
        ) as dispatch, patch.object(feed, "set_next_scheduled_update") as schedule:
            budget.Redis.return_value = FakeRedis()
            domain_fetch_limiter.reserve_fetch_slot("https://standardebooks.org/feeds/atom/new-releases")
            feed.update()
            dispatch.assert_not_called()
            self.assertGreater(schedule.call_args.kwargs["delay_fetch_sec"], 0)

            feed.update(force=True)
            dispatch.assert_called_once()

            # feed_auth.py already fetched the feed to check this login. Import it even at the limit.
            dispatch.reset_mock()
            self.client.post(
                "/reader/add_url",
                {"feed_auth_feed_id": feed.pk, "feed_auth_type": "basic", "feed_auth_username": self.email},
            )
            dispatch.assert_called_once()

    def test_repeated_rate_limits_reach_the_refresh_scheduler(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        self.publisher_status = 429
        # test_feed_auth.py: keep the two failures in the worktree's isolated test database.
        with switch_db(MFetchHistory, "default"), patch(
            "utils.analytics_degradation.analytics_available", return_value=True
        ):
            for _ in range(2):
                self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        feed.refresh_from_db()
        self.assertEqual(feed.exception_code, 429)

    def test_add_and_refresh_different_publishers_and_logins(self):
        for method, header, value, fields in (
            ("basic", "Authorization", "Basic dXNlcjpwYXNz", {"username": "user", "secret": "pass"}),
            ("bearer", "Authorization", "Bearer opaque", {"secret": "opaque"}),
            ("cookie", "Cookie", "session=private", {"secret": "session=private"}),
            ("header", "X-Api-Key", "api-key", {"header": "X-Api-Key", "secret": "api-key"}),
        ):
            with self.subTest(method=method):
                self.collection = f"https://{method}.example.org/subscriber.xml?section=books"
                self.required_header = (header, value)
                result = self.add(feed_auth_type=method, **{"feed_auth_" + k: v for k, v in fields.items()})
                self.assertEqual(result["code"], 1)
                feed = self.user.subscriptions.get(feed_id=result["feed"]["id"]).feed
                self.assertTrue(feed.is_private_branch)
                self.assertNotIn(value, feed.feed_address)
                self.assertEqual(FetchFeed(feed.pk, {"force": True}).fetch()[0], FEED_OK)

    def test_rejected_credentials_never_subscribe_or_reach_a_proxy(self):
        with patch("utils.feed_fetcher.fetch_url_with_scrapingbee") as proxy:
            result = self.add(feed_auth_type="basic", feed_auth_username="wrong@example.org")
            self.assertEqual(result["code"], -1)
            self.assertTrue(result["requires_feed_auth"])
            self.assertFalse(self.user.subscriptions.exists())
            proxy.assert_not_called()

    def test_accounts_cannot_reuse_another_readers_credential(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        other = User.objects.create_user("venus", is_staff=True)
        other.profile.is_pro = True
        other.profile.save()
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/reader/feed/{feed.pk}").status_code, 404)
        self.assertEqual(self.add()["code"], -1)
        self.assertEqual(self.add(url=feed.feed_address)["code"], -1)
        self.assertFalse(other.subscriptions.exists())
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        self.assertNotEqual(other.subscriptions.get().feed_id, feed.pk)

    def test_sign_in_fields_do_not_reach_request_logs(self):
        with self.settings(DEBUG=True), patch("utils.log.debug") as debug, patch("utils.log.user") as user:
            self.add(feed_auth_type="basic", feed_auth_username=self.email)
            self.add(url=self.collection.replace("://", "://patron+books%40example.org@"))
        self.assertNotIn("patron+books", str(debug.call_args_list) + str(user.call_args_list))

    def test_exception_reports_exclude_sign_in_fields(self):
        events = []
        client = sentry_sdk.Client(
            dsn="https://key@sentry.example.com/1",
            transport=events.append,
            integrations=[DjangoIntegration()],
            auto_enabling_integrations=False,
            send_default_pii=True,
            before_send=scrub_feed_credentials,
        )
        with sentry_sdk.Hub(client), patch(
            "apps.reader.feed_auth.safe_requests_get", side_effect=RuntimeError("publisher offline")
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    "/reader/add_url/",
                    {"url": self.collection, "feed_auth_type": "basic", "feed_auth_username": self.email},
                )
        self.assertIn("publisher offline", str(events))
        self.assertNotIn(self.email, str(events))

    def test_login_rejects_insecure_or_ambiguous_destinations(self):
        insecure = self.collection.replace("https://", "http://user:pass@")
        self.assertEqual(self.add(url=insecure)["code"], -1)
        for url in (
            self.collection.replace("https:", "http:"),
            self.collection.replace(".org/", ".org:65536/"),
            self.collection.replace("://", "://other:password@"),
            self.collection.replace(".org/", ".org\\@example.net/"),
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    self.add(url=url, feed_auth_type="basic", feed_auth_username=self.email)["code"], -1
                )
        self.send.assert_not_called()

    def test_private_feeds_require_archive_or_pro_even_on_refresh(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        self.user.profile.is_archive = False
        self.user.profile.is_premium = True
        self.user.profile.save()
        self.send.reset_mock()
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        for result in (
            self.add(feed_auth_type="basic", feed_auth_username=self.email),
            self.add(url=self.collection.replace("://", "://user:pass@")),
            self.add(url=self.collection.replace("://", "://patron+books%40example.org@")),
        ):
            self.assertEqual(result["code"], -1)
            self.assertTrue(result["feed_auth_upgrade"])
        self.send.assert_not_called()

    def test_invalid_headers_are_rejected_before_connecting(self):
        for name, value in (
            ("Host", "example.org"),
            ("Content-Length", "42"),
            ("X-Forwarded-Host", "example.org"),
            ("X-Token", "password\r\nInjected: yes"),
            ("Invalid Header", "password"),
        ):
            with self.subTest(name=name):
                result = self.add(feed_auth_type="header", feed_auth_header=name, feed_auth_secret=value)
                self.assertEqual(result["code"], -1)
        self.send.assert_not_called()

    def test_add_site_can_use_the_address_of_a_published_recommendation(self):
        feed = Feed.objects.create(feed_address=self.collection, feed_title="Weekly")
        recommendation = feed.recommendations.create(user=User.objects.create_user("editor"))
        details = f"/rss_feeds/feed/{feed.pk}"
        self.assertNotContains(self.client.get(details), self.collection)
        recommendation.is_public = True
        recommendation.approved_date = timezone.now().date() + timedelta(days=1)
        recommendation.save()
        self.assertNotContains(self.client.get(details), self.collection)
        recommendation.approved_date = timezone.now().date()
        recommendation.save()
        self.assertEqual(json.loads(self.client.get(details).content)["feed_address"], self.collection)
        feed.branch_from_feed = Feed.objects.create(feed_address="https://example.org/feed")
        feed.save()
        self.assertNotContains(self.client.get(details), self.collection)

    @override_settings(HOMEPAGE_USERNAME="martian")
    def test_only_subscribers_see_the_feed_address(self):
        address = "https://example.org/rss?token=personal-key"
        feed = Feed.objects.create(feed_address=address, feed_link=address, feed_title="Weekly")
        UserSubscription.objects.create(user=self.user, feed=feed)
        details = f"/rss_feeds/feed/{feed.pk}"
        self.assertEqual(json.loads(self.client.get(details).content)["feed_address"], address)

        self.client.logout()
        for reader in (None, User.objects.create_user("neptune")):
            if reader:
                self.client.force_login(reader)
            with patch("apps.rss_feeds.views.assemble_statistics", return_value={}):
                for url in (details, f"/rss_feeds/statistics_embedded/{feed.pk}"):
                    with self.subTest(reader=reader, url=url):
                        response = self.client.get(url)
                        self.assertContains(response, "Weekly")
                        self.assertNotContains(response, "personal-key")

    def test_feed_settings_keep_old_feed_addresses_private(self):
        feed = Feed.objects.create(feed_address=self.collection)
        UserSubscription.objects.create(user=self.user, feed=feed)
        previous = "https://example.org/subscriber/old-key/weekly.xml"
        feed.duplicate_addresses.create(duplicate_address=previous)
        settings = f"/rss_feeds/feed_settings/{feed.pk}"
        history = {
            "feed_fetch_history": [{"message": "Timeout fetching https://example.org/rss/fetch-key"}],
            "page_fetch_history": [],
            "push_history": [],
        }
        with patch.object(MFetchHistory, "feed", return_value=history):
            self.assertContains(self.client.get(settings), previous)
            self.client.force_login(User.objects.create_user("neptune"))
            response = self.client.get(settings)
            self.assertNotContains(response, "old-key")
            self.assertNotContains(response, "fetch-key")

    def test_other_accounts_cannot_read_private_feed_details_or_trigger_a_refresh(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        self.client.force_login(User.objects.create_user("earth"))
        with patch.object(Feed, "update", return_value=feed) as update:
            for endpoint in (
                "rss_feeds/feed",
                "rss_feeds/feed_settings",
                "rss_feeds/statistics",
                "reader/refresh_feed",
            ):
                with self.subTest(endpoint=endpoint):
                    self.assertEqual(self.client.get(f"/{endpoint}/{feed.pk}").status_code, 404)
            update.assert_not_called()

    def private_story(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        feed = self.user.subscriptions.get().feed
        story = MStory(
            story_feed_id=feed.pk,
            story_date=timezone.now(),
            story_title="Members only",
            story_content="Private contents",
            story_guid="members-only",
            story_permalink="https://example.org/members-only",
        )
        story.save()
        return feed, story

    def test_private_story_hash_does_not_authorize_print_or_newsletter_links(self):
        _, story = self.private_story()
        print_url = "/reader/print?story_hash=" + story.story_hash
        self.assertContains(self.client.get(print_url), "Private contents")
        self.client.logout()
        for url in (print_url, "/newsletters/story/" + story.story_hash):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_a_private_story_cannot_be_copied_into_another_accounts_saved_or_read_stories(self):
        _, story = self.private_story()
        other = User.objects.create_user("saturn")
        self.client.force_login(other)
        with patch("apps.reader.views.RUserStory.get_read_stories", return_value=[story.story_hash]):
            response = self.client.get("/reader/read_stories")
        with self.subTest(action="read"):
            self.assertEqual(json.loads(response.content)["stories"], [])
        with self.subTest(action="save"):
            response = self.client.post(
                "/reader/mark_story_hash_as_starred", {"story_hash": story.story_hash}
            )
            self.assertEqual(json.loads(response.content)["code"], -1)
            self.assertFalse(MStarredStory.objects(user_id=other.pk, story_hash=story.story_hash))

    def test_saved_copy_stays_in_its_owners_library_after_unsubscribing(self):
        _, story = self.private_story()
        response = self.client.post("/reader/mark_story_hash_as_starred", {"story_hash": story.story_hash})
        self.assertEqual(json.loads(response.content)["code"], 1)
        self.user.subscriptions.all().delete()
        self.assertEqual(self.client.get("/reader/print", {"story_hash": story.story_hash}).status_code, 404)
        response = self.client.get("/reader/starred_stories", {"limit": 1})
        self.assertEqual(
            [s["story_hash"] for s in json.loads(response.content)["stories"]], [story.story_hash]
        )
        self.client.force_login(User.objects.create_user("saturn"))
        response = self.client.get("/reader/starred_stories", {"h": story.story_hash})
        self.assertEqual(json.loads(response.content)["stories"], [])

    def test_direct_story_tools_check_the_resolved_feed_even_with_another_feed_id(self):
        _, story = self.private_story()
        self.client.force_login(User.objects.create_user("jupiter"))
        public = Feed.objects.create(feed_address="https://public.example.org/feed")
        with self.subTest(tool="comments"):
            response = self.client.get(
                "/social/public_comments", {"story_id": story.story_hash, "feed_id": public.pk}
            )
            self.assertEqual(json.loads(response.content).get("code"), -1)
        with self.subTest(tool="search"), patch(
            "apps.search.views.SearchStory.more_like_this", return_value=[story.story_hash]
        ):
            response = self.client.get("/search/more_like_this", {"story_hash": story.story_hash})
            self.assertEqual(json.loads(response.content)["stories"], [])
        with self.subTest(tool="classifier"), patch(
            "apps.analyzer.jev.is_configured", return_value=True
        ), patch("apps.analyzer.views._run_prompt_test", return_value={"code": 0}) as classify:
            response = self.client.post(
                "/classifier/test_prompt", {"story_hash": story.story_hash, "prompt": "Books"}
            )
            self.assertEqual(json.loads(response.content)["code"], -1)
            classify.assert_not_called()

    @patch("apps.ask_ai.views.AskAIQuestion.apply_async")
    @patch("apps.ask_ai.views.AskAIUsageTracker")
    def test_only_the_owner_can_ask_ai_about_an_authenticated_story(self, tracker, enqueue):
        tracker.return_value.can_use.return_value = (True, None)
        _, story = self.private_story()
        data = {"story_hash": story.story_hash, "question_id": "sentence"}
        self.assertEqual(json.loads(self.client.post("/ask-ai/question", data).content)["code"], 1)
        enqueue.assert_called_once()
        enqueue.reset_mock()
        self.client.force_login(User.objects.create_user("venus", is_staff=True))
        self.assertEqual(json.loads(self.client.post("/ask-ai/question", data).content)["code"], -1)
        enqueue.assert_not_called()

    def test_archive_assistant_can_open_a_shared_public_story_without_subscribing(self):
        feed = Feed.objects.create(feed_address="https://books.example.org/feed", num_subscribers=2)
        story = MStory(
            story_feed_id=feed.pk,
            story_title="Book club",
            story_guid="book-club",
            story_content="What we are reading",
            story_date=timezone.now(),
            story_permalink="https://books.example.org/book-club",
        ).save()
        lookup = {"story_hash": story.story_hash}
        content = execute_tool("get_feed_story_content", lookup, self.user.pk)
        self.assertEqual(content.get("content"), "What we are reading")

        feed.num_subscribers = 1
        feed.save(update_fields=["num_subscribers"])
        self.assertIn("error", execute_tool("get_feed_story_content", lookup, self.user.pk))

    @patch("apps.archive_assistant.tools.SearchStory.query")
    def test_archive_assistant_checks_the_subscription_and_the_resolved_story(self, search):
        feed, story = self.private_story()
        other = User.objects.create_user("europa")
        public = Feed.objects.create(feed_address="https://public.example.org/feed")
        UserSubscription.objects.create(user=other, feed=public)
        search.return_value = [story.story_hash]
        lookup = {"story_hash": story.story_hash}
        query = {"query": "Members", "feed_ids": [feed.pk]}

        results = execute_tool("search_feed_stories", query, self.user.pk)
        self.assertIn("Private contents", results["stories"][0]["excerpt"])
        self.assertIn(
            "Private contents", execute_tool("get_feed_story_content", lookup, self.user.pk)["content"]
        )

        with self.subTest(access="explicit feed"):
            search.reset_mock()
            results = execute_tool("search_feed_stories", query, other.pk)
            self.assertEqual(results["stories"], [])
            search.assert_not_called()
        with self.subTest(access="stale search result"):
            article = MStory(
                story_feed_id=public.pk,
                story_date=timezone.now(),
                story_title="New members",
                story_guid="welcome",
                story_content="Public welcome",
                story_permalink="https://public.example.org/welcome",
            ).save()
            search.return_value = [story.story_hash, article.story_hash]
            results = execute_tool(
                "search_feed_stories", {**query, "feed_ids": [public.pk, feed.pk]}, other.pk
            )
            self.assertEqual([hit["story_hash"] for hit in results["stories"]], [article.story_hash])
            self.assertEqual(search.call_args.kwargs["feed_ids"], [public.pk])
            self.assertNotIn("Private contents", str(results))
        with self.subTest(access="full story"):
            self.assertIn("error", execute_tool("get_feed_story_content", lookup, other.pk))
        with self.subTest(access="subscription with missing login"):
            FeedCredential.objects.filter(subscription__user=self.user).delete()
            search.reset_mock()
            self.assertEqual(
                execute_tool("search_feed_stories", {"query": "Members"}, self.user.pk)["stories"], []
            )
            search.assert_not_called()
            self.assertIn("error", execute_tool("get_feed_story_content", lookup, self.user.pk))

    def test_private_story_stays_out_of_discovery_and_other_readers_rivers(self):
        feed, story = self.private_story()
        with patch("apps.rss_feeds.models.DiscoverStory.index") as index:
            feed.index_stories_for_discover(force=True)
            index.assert_not_called()

        def river():
            response = self.client.get("/reader/river_stories", {"h": story.story_hash})
            return [item["story_hash"] for item in json.loads(response.content)["stories"]]

        self.assertEqual(river(), [story.story_hash])
        self.client.force_login(User.objects.create_user("mercury"))
        self.assertEqual(river(), [])
        self.assertEqual(
            self.client.get("/rss_feeds/story_changes", {"story_hash": story.story_hash}).status_code, 404
        )

    def test_authenticated_feed_cannot_merge_into_a_public_feed(self):
        self.add(feed_auth_type="basic", feed_auth_username=self.email)
        private = self.user.subscriptions.get().feed
        public = Feed.objects.create(feed_address=self.collection)
        merge_feeds(public.pk, private.pk, force=True)
        self.assertEqual(self.user.subscriptions.get().feed_id, private.pk)
        self.assertTrue(FeedCredential.objects.filter(subscription__feed=private).exists())
