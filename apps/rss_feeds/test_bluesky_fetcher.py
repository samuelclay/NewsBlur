from unittest.mock import patch

import feedparser
from bs4 import BeautifulSoup
from django.test import SimpleTestCase

from utils.bluesky_fetcher import enrich_bluesky_entries
from utils.story_functions import pre_process_story


class Test_BlueskyQuotes(SimpleTestCase):
    def story(self, embed, *, rss_text="lost his what", record=None):
        uri = "at://did:plc:reader/app.bsky.feed.post/3n4t2bxtxa22b"
        feed = feedparser.parse(
            f"""<rss version="2.0"><channel><item>
                <guid isPermaLink="false">{uri}</guid>
                <description>{rss_text}&#xA;&#xA;[contains quote post or other embedded content]</description>
            </item></channel></rss>"""
        )
        post = {"uri": uri, "record": record or {"text": rss_text}, "embed": embed}
        with patch("utils.bluesky_fetcher.fetch_bluesky_api_posts", return_value=[{"post": post}]):
            enrich_bluesky_entries("https://bsky.app/profile/reader.example/rss", feed.entries)
        story = pre_process_story(feed.entries[0], feed.encoding)
        return BeautifulSoup(story["story_content"], "html.parser")

    def quote(self, text, embeds=()):
        return {
            "$type": "app.bsky.embed.record#viewRecord",
            "uri": "at://did:plc:writer/app.bsky.feed.post/3n4s4qvwsrp25",
            "author": {"handle": "writer.example"},
            "value": {"$type": "app.bsky.feed.post", "text": text},
            "embeds": list(embeds),
        }

    def test_quote_replaces_placeholder_with_attributed_plain_text(self):
        quote = self.quote("Has he lost his <em>chance</em> & why?")
        story = self.story({"$type": "app.bsky.embed.record#view", "record": quote})

        self.assertIn("lost his what", story.text)
        self.assertIn("Has he lost his <em>chance</em> & why?", story.text)
        self.assertNotIn("[contains quote post", story.text)
        author = story.find("a", href="https://bsky.app/profile/did:plc:writer/post/3n4s4qvwsrp25")
        self.assertIsNotNone(author)
        self.assertIn("@writer.example", author.text)

    def test_quote_keeps_expanded_link_in_commentary(self):
        url = "https://example.org/watch?v=abc&t=15"
        link = {"$type": "app.bsky.richtext.facet#link", "uri": url}
        story = self.story(
            {"$type": "app.bsky.embed.record#view", "record": self.quote("See this clip")},
            rss_text="https://example.org/watch?v=abc&amp;t=15",
            record={"text": "example.org/watch?...", "facets": [{"features": [link]}]},
        )

        self.assertIn(url, story.text)
        self.assertIn("See this clip", story.text)
        self.assertNotIn("[contains quote post", story.text)

    def test_quote_with_media_keeps_both_posts_attachments(self):
        photo = {"fullsize": "https://cdn.bsky.app/photo", "alt": 'A "close up" of the sign'}
        video = {"$type": "app.bsky.embed.video#view", "thumbnail": "https://video.bsky.app/still"}
        story = self.story(
            {
                "$type": "app.bsky.embed.recordWithMedia#view",
                "media": {"$type": "app.bsky.embed.images#view", "images": [photo]},
                "record": {"record": self.quote("", [video])},
            }
        )

        self.assertIn("@writer.example", story.text)
        self.assertNotIn("[contains quote post", story.text)
        self.assertEqual(story.find("img", src=photo["fullsize"])["alt"], photo["alt"])
        self.assertIsNotNone(story.find("img", src=video["thumbnail"]))

    def test_unavailable_quote_keeps_rss_context(self):
        story = self.story(
            {
                "$type": "app.bsky.embed.record#view",
                "record": {"$type": "app.bsky.embed.record#viewBlocked", "blocked": True},
            }
        )

        self.assertIn("lost his what", story.text)
        self.assertIn("[contains quote post or other embedded content]", story.text)

    def test_quote_respects_author_opt_out_even_when_api_returns_the_post(self):
        photo = {"$type": "app.bsky.embed.images#view", "images": [{"fullsize": "https://cdn.bsky.app/mine"}]}
        quote = self.quote("Members only", [photo])
        quote["author"]["labels"] = [{"val": "!no-unauthenticated"}]
        story = self.story({"$type": "app.bsky.embed.record#view", "record": quote})

        self.assertNotIn("Members only", story.text)
        self.assertNotIn("@writer.example", story.text)
        self.assertIsNone(story.find("img"))
        self.assertIn("[contains quote post", story.text)

    def test_sensitive_quoted_media_leaves_text_and_attribution(self):
        photo = {
            "$type": "app.bsky.embed.images#view",
            "images": [{"fullsize": "https://cdn.bsky.app/photo"}],
        }
        for target, label in (("post", "graphic-media"), ("author", "porn")):
            with self.subTest(target=target):
                quote = self.quote("Details in the photo", [photo])
                source = quote if target == "post" else quote["author"]
                source["labels"] = [{"val": label}]
                story = self.story({"$type": "app.bsky.embed.record#view", "record": quote})

                self.assertIn("lost his what", story.text)
                self.assertIn("Details in the photo", story.text)
                self.assertIn("@writer.example", story.text)
                self.assertIsNone(story.find("img"))

    def test_self_labeled_media_only_quote_keeps_the_placeholder(self):
        video = {"$type": "app.bsky.embed.video#view", "thumbnail": "https://video.bsky.app/still"}
        quote = self.quote("", [video])
        quote["value"]["labels"] = {
            "$type": "com.atproto.label.defs#selfLabels",
            "values": [{"val": "nudity"}],
        }
        story = self.story({"$type": "app.bsky.embed.record#view", "record": quote})

        self.assertNotIn(video["thumbnail"], str(story))
        self.assertIn("[contains quote post", story.text)
