import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.test.client import Client
from django.urls import reverse

from apps.rss_feeds.models import Feed, MStory
from apps.social.models import (
    MInteraction,
    MSharedStory,
    MSocialProfile,
    MSocialSubscription,
)
from utils import json_functions as json


class Test_SocialSubscriptionFeeds(TestCase):
    """Tests for MSocialSubscription.feeds (apps/social/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(username="socialsub-owner", password="password")
        self.ghost_user = User.objects.create_user(username="socialsub-ghost", password="password")

    def tearDown(self):
        user_ids = [self.user.pk, self.ghost_user.pk]
        MSocialSubscription.objects.filter(user_id__in=user_ids).delete()
        MSocialSubscription.objects.filter(subscription_user_id__in=user_ids).delete()
        MSocialProfile.objects.filter(user_id__in=user_ids).delete()

    def test_feeds_skips_subscription_with_missing_profile(self):
        """A social subscription pointing to a user with no MSocialProfile should be
        skipped rather than raising KeyError. (Guards apps/reader load_feeds against a
        500 when a subscribed blurblog's profile no longer exists.)"""
        MSocialSubscription.objects.create(user_id=self.user.pk, subscription_user_id=self.ghost_user.pk)
        # No MSocialProfile exists for ghost_user, so profile_feeds returns nothing for it.
        self.assertEqual(MSocialProfile.objects.filter(user_id=self.ghost_user.pk).count(), 0)

        feeds = MSocialSubscription.feeds(user_id=self.user.pk)

        self.assertEqual(feeds, [])


class Test_Interactions(TestCase):
    def setUp(self):
        self.email_patcher = patch("apps.profile.tasks.EmailNewPremiumTrial.delay")
        self.email_patcher.start()
        self.client = Client(HTTP_USER_AGENT="Mozilla/5.0")
        self.owner = User.objects.create_user(username="interaction-owner", password="password")
        self.attacker = User.objects.create_user(username="interaction-attacker", password="password")
        self.other_user = User.objects.create_user(username="interaction-other", password="password")
        self.interaction = MInteraction.objects.create(
            user_id=self.owner.pk,
            with_user_id=self.attacker.pk,
            category="follow",
            title="Interaction test",
            content="attacker followed owner",
        )

    def tearDown(self):
        user_ids = [self.owner.pk, self.attacker.pk, self.other_user.pk]
        MInteraction.objects.filter(user_id__in=user_ids).delete()
        MInteraction.objects.filter(with_user_id__in=user_ids).delete()
        MSocialProfile.objects.filter(user_id__in=user_ids).delete()
        self.email_patcher.stop()

    def test_load_interactions_denies_other_user(self):
        self.client.force_login(self.attacker)

        response = self.client.get(reverse("social-interactions"), {"user_id": self.owner.pk})
        data = json.decode(response.content)

        self.assertEqual(data["code"], -1)
        self.assertEqual(data["message"], "Access denied.")

    def test_load_interactions_allows_current_user(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("social-interactions"), {"user_id": self.owner.pk})
        data = json.decode(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(data["interactions"]), 1)
        self.assertEqual(data["interactions"][0]["content"], "attacker followed owner")

    def test_load_interactions_defaults_to_current_user(self):
        self.client.force_login(self.owner)

        response = self.client.get(reverse("social-interactions"))
        data = json.decode(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(data["interactions"]), 1)
        self.assertEqual(data["interactions"][0]["content"], "attacker followed owner")

    def test_load_river_blurblog_denies_other_relative_user(self):
        self.client.force_login(self.attacker)

        response = self.client.get(reverse("social-river-blurblog"), {"relative_user_id": self.owner.pk})
        data = json.decode(response.content)

        self.assertEqual(data["code"], -1)
        self.assertEqual(data["message"], "Access denied.")

    def test_story_public_comments_denies_other_relative_user(self):
        self.client.force_login(self.attacker)

        response = self.client.get(
            reverse("story-public-comments"),
            {"feed_id": 1, "story_id": "test-story", "user_id": self.owner.pk},
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], -1)
        self.assertEqual(data["message"], "Access denied.")

    def test_profile_hides_private_follow_lists_from_non_follower(self):
        owner_profile = MSocialProfile.get_user(self.owner.pk)
        owner_profile.private = True
        owner_profile.following_user_ids = [self.owner.pk, self.other_user.pk]
        owner_profile.follower_user_ids = [self.owner.pk, self.other_user.pk]
        owner_profile.save()
        self.client.force_login(self.attacker)

        response = self.client.get(reverse("profile"), {"user_id": self.owner.pk})
        data = json.decode(response.content)

        self.assertNotIn("following_user_ids", data["user_profile"])
        self.assertNotIn("follower_user_ids", data["user_profile"])
        self.assertEqual(data["following_youknow"], [])
        self.assertEqual(data["following_everybody"], [])
        self.assertEqual(data["followers_youknow"], [])
        self.assertEqual(data["followers_everybody"], [])
        self.assertEqual(data["activities"], [])

    def test_profile_allows_private_follow_lists_to_owner(self):
        owner_profile = MSocialProfile.get_user(self.owner.pk)
        owner_profile.private = True
        owner_profile.following_user_ids = [self.owner.pk, self.other_user.pk]
        owner_profile.follower_user_ids = [self.owner.pk, self.other_user.pk]
        owner_profile.save()
        self.client.force_login(self.owner)

        response = self.client.get(reverse("profile"), {"user_id": self.owner.pk})
        data = json.decode(response.content)

        self.assertIn(self.other_user.pk, data["user_profile"]["following_user_ids"])
        self.assertIn(self.other_user.pk, data["user_profile"]["follower_user_ids"])


class Test_ShareStoryQuotes(TestCase):
    """Tests for quoted story sharing across MSharedStory and /social/share_story (apps/social/views.py)."""

    def setUp(self):
        self.email_patcher = patch("apps.profile.tasks.EmailNewPremiumTrial.delay")
        self.email_patcher.start()
        self.first_share_patcher = patch("apps.social.views.EmailFirstShare.apply_async")
        self.first_share_patcher.start()
        self.recalc_patcher = patch("apps.social.views.UpdateRecalcForSubscription.delay")
        self.recalc_patcher.start()
        self.client = Client(HTTP_USER_AGENT="Mozilla/5.0")
        self.user = User.objects.create_user(username="quote-sharer", password="password")
        self.client.force_login(self.user)
        self.feed = Feed.objects.create(
            feed_address="https://example.com/quote-feed.xml",
            feed_link="https://example.com/",
            feed_title="Quote Test Feed",
        )
        self.story = MStory.objects.create(
            story_feed_id=self.feed.pk,
            story_guid="https://example.com/post-1",
            story_permalink="https://example.com/post-1",
            story_title="Resting Pork Chops on a Wire Rack",
            story_content="<p>Tenting a crisp crust traps steam & turns it soft.</p>",
            story_date=datetime.datetime.utcnow(),
        )

    def tearDown(self):
        MSharedStory.objects.filter(user_id=self.user.pk).delete()
        MStory.objects.filter(story_feed_id=self.feed.pk).delete()
        MSocialProfile.objects.filter(user_id=self.user.pk).delete()
        MSocialSubscription.objects.filter(user_id=self.user.pk).delete()
        self.recalc_patcher.stop()
        self.first_share_patcher.stop()
        self.email_patcher.stop()

    def test_share_story_with_quote_param_stores_structured_and_inline_blockquote(self):
        raw_quote = "Use Vec<String>, wrap in <div> & check <script>alert(1)</script>."
        response = self.client.post(
            reverse("mark-story-as-shared"),
            {
                "feed_id": self.feed.pk,
                "story_id": self.story.story_guid,
                "quote": raw_quote,
                "comments": "Best <b>coding</b> tip.",
            },
        )
        data = json.decode(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(data["code"], 1)
        self.assertEqual(data["story"]["shared_quote"], raw_quote)
        self.assertEqual(
            data["story"]["shared_comments"],
            "<blockquote>Use Vec&lt;String&gt;, wrap in &lt;div&gt; &amp; check &lt;script&gt;alert(1)&lt;/script&gt;.</blockquote>\nBest coding tip.",
        )

        shared = MSharedStory.objects.get(user_id=self.user.pk, story_hash=self.story.story_hash)
        self.assertEqual(shared.quote, raw_quote)
        self.assertTrue(shared.has_comments)
        self.assertEqual(shared.comments_with_author()["quote"], raw_quote)

    def test_share_story_preserves_literal_entity_text_in_quote_without_double_decoding(self):
        response = self.client.post(
            reverse("mark-story-as-shared"),
            {
                "feed_id": self.feed.pk,
                "story_id": self.story.story_guid,
                "quote": "Escape &lt;div&gt; before inserting.",
                "comments": "",
            },
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)
        self.assertEqual(data["story"]["shared_quote"], "Escape &lt;div&gt; before inserting.")
        self.assertEqual(
            data["story"]["shared_comments"],
            "<blockquote>Escape &amp;lt;div&amp;gt; before inserting.</blockquote>",
        )
        shared = MSharedStory.objects.get(user_id=self.user.pk, story_hash=self.story.story_hash)
        self.assertEqual(shared.quote, "Escape &lt;div&gt; before inserting.")

    def test_share_story_with_quote_only_marks_has_comments_and_deduplicates_inline_blockquote(self):
        response = self.client.post(
            reverse("mark-story-as-shared"),
            {
                "feed_id": self.feed.pk,
                "story_id": self.story.story_guid,
                "quote": "Wire rack keeps the crust crisp",
                "comments": "<blockquote>Wire rack keeps the crust crisp</blockquote>",
            },
        )
        data = json.decode(response.content)

        self.assertEqual(data["code"], 1)
        self.assertEqual(data["story"]["shared_quote"], "Wire rack keeps the crust crisp")
        self.assertEqual(
            data["story"]["shared_comments"],
            "<blockquote>Wire rack keeps the crust crisp</blockquote>",
        )
        shared = MSharedStory.objects.get(user_id=self.user.pk, story_hash=self.story.story_hash)
        self.assertTrue(shared.has_comments)

    def test_legacy_inline_blockquote_populates_quote_and_explicit_empty_quote_clears_it(self):
        # Legacy client sends only comments with inline <blockquote> and omits quote param.
        res1 = self.client.post(
            reverse("mark-story-as-shared"),
            {
                "feed_id": self.feed.pk,
                "story_id": self.story.story_guid,
                "comments": "<blockquote>Legacy &amp; quoted</blockquote>\nStill works",
            },
        )
        data1 = json.decode(res1.content)
        self.assertEqual(data1["story"]["shared_quote"], "Legacy & quoted")

        # Updating with explicit empty quote removes the blockquote while keeping the comment.
        res2 = self.client.post(
            reverse("mark-story-as-shared"),
            {
                "feed_id": self.feed.pk,
                "story_id": self.story.story_guid,
                "quote": "",
                "comments": "Just my comment now",
            },
        )
        data2 = json.decode(res2.content)
        self.assertEqual(data2["story"]["shared_quote"], "")
        self.assertEqual(data2["story"]["shared_comments"], "Just my comment now")
        shared = MSharedStory.objects.get(user_id=self.user.pk, story_hash=self.story.story_hash)
        self.assertEqual(shared.quote, "")
        self.assertEqual(shared.comments, "Just my comment now")

    def test_preexisting_shared_story_without_quote_field_falls_back_to_blockquote(self):
        shared = MSharedStory.objects.create(
            user_id=self.user.pk,
            story_guid=self.story.story_guid,
            story_hash=self.story.story_hash,
            story_feed_id=self.feed.pk,
            story_title=self.story.story_title,
            story_permalink=self.story.story_permalink,
            comments="<blockquote>Pre-existing quote</blockquote>\nOld note",
            has_comments=True,
        )
        # Simulate a legacy Mongo document saved before MSharedStory.quote existed.
        MSharedStory.objects(id=shared.id).update(unset__quote=1)
        reloaded = MSharedStory.objects.get(id=shared.id)
        self.assertIsNone(reloaded.quote)
        self.assertEqual(reloaded.extracted_quote, "Pre-existing quote")
        self.assertEqual(reloaded.comments_with_author()["quote"], "Pre-existing quote")
