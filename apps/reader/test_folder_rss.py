import datetime
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from xml.etree import ElementTree

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.test.client import Client

from apps.reader import views
from apps.reader.models import UserSubscriptionFolders


class Test_FolderRssFeed(SimpleTestCase):
    def test_link_free_story_uses_internal_story_permalink(self):
        request = RequestFactory().get("/reader/folder_rss/1/token/unread/folder/")
        profile = SimpleNamespace(
            has_scoped_classifiers=False,
            is_archive=True,
            is_premium=True,
            is_pro=False,
            premium_available_text_classifiers=False,
            secret_token="token",
            timezone="UTC",
        )
        user = SimpleNamespace(pk=1, username="reader", profile=profile)
        folders = MagicMock()
        folders.feed_ids_under_folder_slug.return_value = ([1], "Folder")
        story = {
            "guid_hash": "abc123",
            "story_authors": "",
            "story_content": "Release notes",
            "story_date": datetime.datetime(2026, 7, 9, tzinfo=datetime.timezone.utc),
            "story_feed_id": 1,
            "story_permalink": None,
            "story_tags": [],
            "story_title": "Version 1.2.3",
        }
        story_query = MagicMock()
        story_query.order_by.return_value = [MagicMock()]
        subscription = SimpleNamespace(user_title="")

        classifier_functions = [
            "apply_classifier_authors",
            "apply_classifier_feeds",
            "apply_classifier_tags",
            "apply_classifier_text_regex",
            "apply_classifier_texts",
            "apply_classifier_title_regex",
            "apply_classifier_titles",
            "apply_classifier_url_regex",
            "apply_classifier_urls",
        ]

        with ExitStack() as stack:
            stack.enter_context(patch.object(views.cache, "get", return_value=None))
            stack.enter_context(patch.object(views.cache, "set"))
            stack.enter_context(
                patch.object(
                    views.User.objects, "select_related", return_value=SimpleNamespace(get=lambda **_: user)
                )
            )
            stack.enter_context(patch.object(views, "resolve_folders", return_value=folders))
            stack.enter_context(patch.object(views.UserSubscription, "subs_for_feeds", return_value=[]))
            stack.enter_context(
                patch.object(
                    views.UserSubscription,
                    "feed_stories",
                    return_value=(["1:abc123"], set()),
                )
            )
            stack.enter_context(patch.object(views.UserSubscription, "score_story", return_value=0))
            stack.enter_context(
                patch.object(views.UserSubscription.objects, "get", return_value=subscription)
            )
            stack.enter_context(patch.object(views.MStory, "objects", return_value=story_query))
            stack.enter_context(patch.object(views.Feed, "format_stories", return_value=[story]))
            stack.enter_context(
                patch.object(
                    views.Feed,
                    "get_by_id",
                    return_value=SimpleNamespace(feed_title="Web Feed"),
                )
            )
            stack.enter_context(
                patch.object(
                    views.Site.objects,
                    "get_current",
                    return_value=SimpleNamespace(domain="www.newsblur.com"),
                )
            )
            stack.enter_context(patch.object(views, "sort_classifiers_by_feed"))
            stack.enter_context(patch.object(views.logging, "user"))
            for function_name in classifier_functions:
                stack.enter_context(patch.object(views, function_name, return_value=0))

            response = views.folder_rss_feed.__wrapped__(
                request,
                user_id="1",
                secret_token="token",
                unread_filter="unread",
                folder_slug="folder",
            )

        root = ElementTree.fromstring(response.content)
        entry = root.find("{http://www.w3.org/2005/Atom}entry")
        link = entry.find("{http://www.w3.org/2005/Atom}link")
        self.assertEqual(link.attrib["href"], "https://www.newsblur.com/site/1/abc123/")


class Test_PrivateRssFeedTokens(TestCase):
    """Saved story and folder feeds open only with the token of the account they belong to. That token
    also signs in to the account (autologin in apps/reader/views.py)."""

    def setUp(self):
        self.client = Client(HTTP_USER_AGENT="FeedFetcher/1.0")
        self.owner = User.objects.create_user(username="owner", password="password")
        self.token = self.owner.profile.secret_token
        UserSubscriptionFolders.objects.create(user=self.owner, folders='[{"News": []}]')
        self.addCleanup(cache.delete, "folder_rss:%s:news:unread" % self.owner.pk)

    def _feeds(self, token):
        return {
            "saved stories": "/reader/starred_rss/%s/%s/" % (self.owner.pk, token),
            "saved tag": "/reader/starred_rss/%s/%s/some-tag/" % (self.owner.pk, token),
            "folder": "/reader/folder_rss/%s/%s/unread/news" % (self.owner.pk, token),
        }

    def _assert_refused(self, token):
        for feed, url in self._feeds(token).items():
            with self.subTest(feed=feed, token=token):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)
                self.assertNotIn(self.token, response.content.decode())

    def test_the_owners_token_opens_the_feeds(self):
        feeds = self._feeds(self.token)

        self.assertEqual(self.client.get(feeds["saved stories"]).status_code, 200)
        self.assertEqual(self.client.get(feeds["folder"]).status_code, 200)

    def test_any_other_token_is_refused_even_right_after_the_owner_loads_the_feed(self):
        self.client.get(self._feeds(self.token)["folder"])
        stranger = User.objects.create_user(username="stranger", password="password")

        self._assert_refused("x")
        self._assert_refused(stranger.profile.secret_token)

    def test_an_account_without_a_token_has_no_feeds(self):
        type(self.owner.profile).objects.filter(user=self.owner).update(secret_token=None)

        self._assert_refused("None")
