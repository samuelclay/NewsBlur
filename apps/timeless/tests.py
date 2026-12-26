"""apps/timeless/tests.py: Behavioral tests for Timeless Reads models, ranker, pipeline, and API."""

import datetime
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from apps.rss_feeds.models import Feed, MFeedIcon, MStory
from apps.timeless.enrich import poll_haiku_batches, submit_haiku_batch
from apps.timeless.ingest import (
    extract_readable_article,
    fetch_story_content,
    hydrate_feed_metadata,
    sync_flaneur_index,
    upsert_timeless_candidate,
)
from apps.timeless.models import MTimelessBatchJob, MTimelessStory, MTimelessUserProfile, MTimelessValueModel
from apps.timeless.ranker import (
    continuous_signals,
    encode_z,
    fit_ridge_value_model,
    length_pacing,
    rank_slates,
    read_outcome,
    score_candidates,
    score_value,
)


def _unit_z(seed_idx):
    """Deterministic orthogonal-ish 64-d taste_z vector for tests."""
    vec = np.zeros(64, dtype=np.float32)
    start = (seed_idx * 8) % 56
    vec[start : start + 8] = 1.0
    return encode_z(vec)


class TimelessTestBase(TestCase):
    def setUp(self):
        MTimelessStory.objects.delete()
        MTimelessUserProfile.objects.delete()
        MTimelessBatchJob.objects.delete()
        MTimelessValueModel.objects.delete()
        MTimelessStory.invalidate_theme_counts_cache()
        self._clear_timeless_redis_cache()
        self.user = User.objects.create_user(
            username="timeless_free", email="free@example.com", password="pw"
        )
        self.archive_user = User.objects.create_user(
            username="timeless_archive", email="archive@example.com", password="pw"
        )
        self.archive_user.profile.is_premium = True
        self.archive_user.profile.is_archive = True
        self.archive_user.profile.save()
        self.feed = Feed.objects.create(
            feed_address="https://exampleessay.org/feed.xml",
            feed_link="https://exampleessay.org",
            feed_title="Example Essayists",
            active_subscribers=42,
            num_subscribers=42,
        )

    def _clear_timeless_redis_cache(self):
        import redis
        from django.conf import settings

        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        for pattern in ("tl:domain_feed:v1:*", "tl:telem:*", "tl:theme_counts:*"):
            keys = r_stats.keys(pattern)
            if keys:
                r_stats.delete(*keys)

    def tearDown(self):
        MTimelessStory.objects.delete()
        MTimelessUserProfile.objects.delete()
        MTimelessBatchJob.objects.delete()
        MTimelessValueModel.objects.delete()
        MTimelessStory.invalidate_theme_counts_cache()
        self._clear_timeless_redis_cache()

    def make_story(
        self,
        slug,
        title="An Enduring Essay",
        theme="computing",
        subtopics=None,
        style_tags=None,
        minutes=8,
        saves=25,
        domain="exampleessay.org",
        taste_seed=0,
        evergreen=0.9,
        junk=0.05,
        dwell_n=0,
        dwell_sum=0.0,
    ):
        url = f"https://{domain}/essays/{slug}"
        doc, _ = upsert_timeless_candidate(
            url=url,
            title=title,
            source="flaneur",
            flaneur_saves=saves,
            words=minutes * 230,
        )
        doc.theme = theme
        doc.subtopics = subtopics if subtopics is not None else ["Systems", "Software"]
        doc.style_tags = style_tags if style_tags is not None else ["Deep Dive"]
        doc.hook = f"Explores {title.lower()} from first principles."
        doc.story_content = f"<p>{'Long thoughtful essay paragraph. ' * 90}</p>"
        doc.word_count = minutes * 230
        doc.reading_minutes = minutes
        doc.opening_chars = 650
        doc.evergreen_score = evergreen
        doc.junk_score = junk
        doc.taste_z = _unit_z(taste_seed)
        doc.dwell_n = dwell_n
        doc.dwell_sum = dwell_sum
        doc.fetch_status = "fetched"
        doc.tagged_at = datetime.datetime.utcnow()
        doc.sync_derived_fields()
        doc.save()
        return doc


class Test_TimelessIngestionAndStorage(TimelessTestBase):
    def test_canonical_url_deduplicates_and_matches_story_hash_format(self):
        doc1, created1 = upsert_timeless_candidate(
            url="https://exampleessay.org/great-essay/?utm_source=hn&ref=home#top",
            title="Great Essay",
            flaneur_saves=10,
            words=1800,
        )
        doc2, created2 = upsert_timeless_candidate(
            url="https://exampleessay.org/great-essay",
            title="Great Essay Duplicate",
            newsblur_saves=7,
            words=1800,
        )
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(doc1.story_hash, doc2.story_hash)
        self.assertRegex(doc1.story_hash, MStory.RE_STORY_HASH)
        # Merged saves from both sources
        reloaded = MTimelessStory.objects.get(story_hash=doc1.story_hash)
        self.assertEqual(reloaded.saves_count, 17)
        self.assertEqual(reloaded.story_feed_id, self.feed.pk)

    def test_mstory_find_story_resolves_timeless_story_for_saving_and_sharing(self):
        story = self.make_story("findable-essay", title="Findable Essay")
        found, original_found = MStory.find_story(story_hash=story.story_hash)
        self.assertIsNotNone(found)
        self.assertFalse(original_found)
        self.assertEqual(found.story_title, "Findable Essay")
        self.assertEqual(found.story_permalink, story.story_permalink)
        # Ensure timeless-only fields don't leak onto the MStory projection
        self.assertNotIn("taste_z", found._data)
        self.assertNotIn("content_vector", found._data)

    def test_sync_flaneur_skips_short_and_maps_subjects(self):
        page_payload = {
            "items": [
                {
                    "id": "link_a1",
                    "url": "https://indiewriter.blog/essays/craft-of-systems",
                    "title": "The Craft of Systems",
                    "category": "clean_article",
                    "words": 2400,
                    "saves": 42,
                    "subject": 19,  # Computer Systems -> computing
                },
                {
                    "id": "link_too_short",
                    "url": "https://indiewriter.blog/essays/tiny-note",
                    "title": "Tiny Note",
                    "category": "clean_article",
                    "words": 120,
                    "saves": 50,
                    "subject": 19,
                },
                {
                    "id": "link_social",
                    "url": "https://twitter.com/someone/status/12345",
                    "title": "Tweet",
                    "category": "clean_article",
                    "words": 900,
                    "saves": 20,
                    "subject": 0,
                },
            ],
            "nextCursor": None,
        }
        fake_session = MagicMock()
        fake_resp = MagicMock()
        fake_resp.json.return_value = page_payload
        fake_resp.raise_for_status.return_value = None
        fake_session.get.return_value = fake_resp

        res = sync_flaneur_index(limit=10, min_words=350, reset_cursor=True, session=fake_session)
        self.assertEqual(res["created"], 1)
        saved = MTimelessStory.objects.get(external_id="link_a1")
        self.assertEqual(saved.theme, "computing")
        self.assertIn("Computer Systems", saved.subtopics)
        self.assertEqual(saved.fetch_status, "pending")
        self.assertFalse(saved.is_active)

    def test_extract_readable_article_and_block_filtering(self):
        body_words = " ".join(["thoughtful", "essay", "writing", "about", "architecture"] * 70)
        html = f"""
        <html><head>
            <title>On Building Cities</title>
            <meta name="author" content="Jane Jacobs">
            <meta property="og:site_name" content="Urban Notebook">
            <link rel="alternate" type="application/rss+xml" href="/rss.xml">
        </head><body><article><h1>On Building Cities</h1><p>{body_words}</p></article></body></html>
        """.encode(
            "utf-8"
        )

        extracted = extract_readable_article("https://urbannotebook.org/cities", html)
        self.assertEqual(extracted["author"], "Jane Jacobs")
        self.assertEqual(extracted["site_name"], "Urban Notebook")
        self.assertEqual(extracted["discovered_feed_url"], "https://urbannotebook.org/rss.xml")
        self.assertGreaterEqual(extracted["word_count"], 300)

        doc, _ = upsert_timeless_candidate(
            url="https://urbannotebook.org/blocked-post", title="Blocked Post", words=1000
        )
        blocked_resp = SimpleNamespace(
            status_code=403, content=b"Forbidden", url=doc.story_permalink, headers={}
        )
        with patch("apps.timeless.ingest.safe_requests_get", return_value=blocked_resp):
            status = fetch_story_content(doc)
        self.assertEqual(status, "blocked")
        doc.reload()
        self.assertFalse(doc.is_active)


class Test_TimelessEnrichment(TimelessTestBase):
    def test_haiku_batch_submit_and_poll_filters_ephemeral_news(self):
        evergreen_story = self.make_story("timeless-craft", title="Timeless Craft")
        evergreen_story.tagged_at = None
        evergreen_story.save()

        ephemeral_story = self.make_story("breaking-release", title="v2.4.1 Patch Released Today")
        ephemeral_story.tagged_at = None
        ephemeral_story.save()

        fake_client = MagicMock()
        fake_client.messages.batches.create.return_value = SimpleNamespace(id="msgbatch_test_1")

        job = submit_haiku_batch(limit=10, client=fake_client)
        self.assertIsNotNone(job)
        self.assertEqual(job.batch_id, "msgbatch_test_1")
        self.assertEqual(len(job.story_hashes), 2)

        def _entry(story_hash, payload_dict):
            return SimpleNamespace(
                custom_id=story_hash.replace(":", "_"),
                result=SimpleNamespace(
                    type="succeeded",
                    message=SimpleNamespace(
                        usage=SimpleNamespace(input_tokens=400, output_tokens=90),
                        content=[SimpleNamespace(text=json.dumps(payload_dict))],
                    ),
                ),
            )

        fake_client.messages.batches.retrieve.return_value = SimpleNamespace(processing_status="ended")
        fake_client.messages.batches.results.return_value = [
            _entry(
                evergreen_story.story_hash,
                {
                    "theme": "design",
                    "subtopics": ["Typography", "Craft"],
                    "style_tags": ["Craft", "Deep Dive"],
                    "evergreen_score": 0.94,
                    "junk_score": 0.02,
                    "hook": "Why patient attention to detail makes interfaces outlast trends.",
                },
            ),
            _entry(
                ephemeral_story.story_hash,
                {
                    "theme": "computing",
                    "subtopics": ["Release Notes"],
                    "style_tags": ["Tutorial"],
                    "evergreen_score": 0.15,
                    "junk_score": 0.1,
                    "hook": "Minor bugfix release notes.",
                },
            ),
        ]

        with patch("apps.timeless.enrich.LLMCostTracker.record_usage") as mock_cost:
            res = poll_haiku_batches(client=fake_client)

        self.assertEqual(res["processed"], 2)
        self.assertEqual(mock_cost.call_count, 1)

        evergreen_story.reload()
        self.assertTrue(evergreen_story.is_active)
        self.assertEqual(evergreen_story.theme, "design")
        self.assertIn("Craft", evergreen_story.style_tags)
        self.assertIn("Typography", evergreen_story.story_tags)

        ephemeral_story.reload()
        self.assertFalse(ephemeral_story.is_active)


class Test_TimelessRanker(TimelessTestBase):
    def test_speed_scroll_counts_as_bounce_and_idle_folded_is_neutral(self):
        # 2000-word essay scrolled to 100% in 4 seconds = 30,000 WPM -> impossible reading speed -> bounce
        fast = read_outcome(read_ms=4000, depth=1.0, words=2000, vote=0)
        self.assertTrue(fast["bounced"])
        self.assertFalse(fast["engaged"])

        deep = read_outcome(read_ms=45000, depth=0.75, words=1200, vote=0)
        self.assertFalse(deep["bounced"])
        self.assertTrue(deep["engaged"])

        sig = continuous_signals(
            [
                {"dwell_ms": 240_000, "opened": False},  # idle background tab > 180s
                {"bounced": True, "opened": True},
                {"opened": True, "read_ms": 45_000, "depth": 0.8},
                {"vote": 1},
            ]
        )
        self.assertEqual(sig["y"][0], 0.0)
        self.assertEqual(sig["y"][1], -1.0)
        self.assertGreater(sig["y"][2], 1.2)
        self.assertEqual(sig["y"][3], 1.2)

    def test_multi_interest_pull_and_mute_push_steer_ranking(self):
        ai_vec = _unit_z(0)
        bio_vec = _unit_z(3)
        finance_vec = _unit_z(6)

        cands = [
            {
                "id": "1:aaaaaa",
                "title": "AI Interpretability",
                "site": "a.org",
                "theme": "ai",
                "subtopics": ["Interpretability"],
                "style_tags": ["Deep Dive"],
                "minutes": 10,
                "chars": 700,
                "saves": 20,
                "topic": 5,
                "region": 0,
                "z": ai_vec,
                "junk": 0.0,
                "evergreen": 0.9,
            },
            {
                "id": "2:bbbbbb",
                "title": "Cellular Biology",
                "site": "b.org",
                "theme": "science",
                "subtopics": ["Biology"],
                "style_tags": ["Research"],
                "minutes": 10,
                "chars": 700,
                "saves": 20,
                "topic": 118,
                "region": 2,
                "z": bio_vec,
                "junk": 0.0,
                "evergreen": 0.9,
            },
            {
                "id": "3:cccccc",
                "title": "Interest Rate Swaps",
                "site": "c.org",
                "theme": "business",
                "subtopics": ["Investing"],
                "style_tags": ["Deep Dive"],
                "minutes": 10,
                "chars": 700,
                "saves": 20,
                "topic": 46,
                "region": 7,
                "z": finance_vec,
                "junk": 0.0,
                "evergreen": 0.9,
            },
        ]

        scored = score_candidates(
            cands,
            interest_vecs=[bio_vec],
            mute_vecs=[finance_vec],
            noise_scale=0.0,
        )
        order = [item["page"]["id"] for item in scored]
        self.assertEqual(order[0], "2:bbbbbb")
        self.assertEqual(order[-1], "3:cccccc")

    def test_length_pacing_and_ridge_value_model(self):
        self.assertLess(length_pacing(18, 16, 0), 1.0)
        self.assertGreater(length_pacing(4, 16, 0), 1.0)

        training_stories = []
        for i in range(16):
            high = i < 8
            training_stories.append(
                {
                    "id": f"{i + 1}:abcde{i % 10}",
                    "saves": 60 if high else 2,
                    "minutes": 9,
                    "chars": 600,
                    "z": _unit_z(0 if high else 5),
                    "dwell_n": 10,
                    "dwell_sum": 8.8 if high else 1.5,
                }
            )
        model = fit_ridge_value_model(training_stories)
        self.assertIsNotNone(model)
        self.assertEqual(model["n"], 16)

        hi_pred = score_value(
            {"saves": 50, "minutes": 9, "chars": 600, "z": _unit_z(0), "dwell_n": 0, "dwell_sum": 0}, model
        )
        lo_pred = score_value(
            {"saves": 1, "minutes": 9, "chars": 600, "z": _unit_z(5), "dwell_n": 0, "dwell_sum": 0}, model
        )
        self.assertGreater(hi_pred["mean"], lo_pred["mean"])

    def test_rank_slates_enforces_site_diversity(self):
        cands = [
            {
                "id": f"1:00000{i}",
                "title": f"Same Site Essay {i}",
                "site": "sameblog.com",
                "theme": "computing",
                "subtopics": ["Systems"],
                "style_tags": ["Deep Dive"],
                "minutes": 7,
                "chars": 600,
                "saves": 500 - i,
                "topic": 19,
                "region": 1,
                "z": _unit_z(1),
                "junk": 0.0,
                "evergreen": 0.9,
            }
            for i in range(4)
        ] + [
            {
                "id": f"2:11111{i}",
                "title": f"Distinct Essay {i}",
                "site": f"blog{i}.com",
                "theme": "science",
                "subtopics": ["Biology"],
                "style_tags": ["Firsthand"],
                "minutes": 6,
                "chars": 600,
                "saves": 80,
                "topic": 118 + i,
                "region": 2,
                "z": _unit_z(2 + i),
                "junk": 0.0,
                "evergreen": 0.9,
            }
            for i in range(3)
        ]
        chosen = rank_slates(cands, count=4, noise_scale=0.0)
        self.assertEqual(len(chosen), 4)
        # First 4-card slate should not repeat sameblog.com when other sites are available
        self.assertEqual(len({c["site"] for c in chosen}), 4)


class Test_TimelessAPIAndGating(TimelessTestBase):
    def setUp(self):
        super().setUp()
        self.s_ai = self.make_story(
            "ai-alignment",
            title="Scaling Interpretability",
            theme="ai",
            subtopics=["AI Safety", "Interpretability"],
            style_tags=["Deep Dive"],
            minutes=16,
            saves=95,
            domain="alignment.org",
            taste_seed=0,
        )
        self.s_life = self.make_story(
            "personal-letter",
            title="Notes on Learning Slowly",
            theme="life",
            subtopics=["Learning", "Personal Essays"],
            style_tags=["Personal Essay", "Firsthand"],
            minutes=4,
            saves=60,
            domain="slownotes.net",
            taste_seed=3,
        )
        self.s_design = self.make_story(
            "craft-interfaces",
            title="Why Good Interfaces Feel Quiet",
            theme="design",
            subtopics=["Interface Design", "Typography"],
            style_tags=["Craft"],
            minutes=7,
            saves=40,
            domain="quietui.org",
            taste_seed=5,
        )

    def test_free_user_browses_themes_and_formats_but_archive_gates_for_you_and_search(self):
        client = Client()
        client.login(username="timeless_free", password="pw")

        with patch("apps.timeless.search.SearchTimelessStory.query_hashes", return_value=None):
            # Browse a broad theme freely
            resp = client.get(reverse("timeless-stories"), {"theme": "ai", "sort": "top"})
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertFalse(data["archive_required"])
            self.assertEqual([s["story_hash"] for s in data["stories"]], [self.s_ai.story_hash])

            # Browse sidebar format shortcut "short-reads" freely
            resp_short = client.get(reverse("timeless-stories"), {"theme": "short-reads", "sort": "top"})
            short_hashes = [s["story_hash"] for s in resp_short.json()["stories"]]
            self.assertEqual(short_hashes, [self.s_life.story_hash])

            # Requesting personalized For You falls back to top with archive_required=True
            resp_fy = client.get(reverse("timeless-stories"), {"sort": "for_you"})
            fy_data = resp_fy.json()
            self.assertTrue(fy_data["archive_required"])
            self.assertEqual(fy_data["archive_feature"], "timeless_personalized")
            self.assertEqual(fy_data["mode"], "top")

            # Interests steering endpoint gates behind Premium Archive
            resp_int = client.post(reverse("timeless-interests"), {"label": "AI Safety", "mode": "boost"})
            int_data = resp_int.json()
            self.assertEqual(int_data["code"], -1)
            self.assertTrue(int_data["archive_required"])

    def test_archive_user_personalized_feedback_telemetry_and_interests(self):
        client = Client()
        client.login(username="timeless_archive", password="pw")

        # Explicit More like this vote updates story + profile
        resp_vote = client.post(
            reverse("timeless-feedback"), {"story_hash": self.s_ai.story_hash, "value": 1}
        )
        self.assertEqual(resp_vote.status_code, 200)
        vote_data = resp_vote.json()
        self.assertEqual(vote_data["code"], 1)
        self.assertEqual(vote_data["value"], 1)
        self.assertEqual(vote_data["profile"]["votes_summary"]["more"], 1)

        # Telemetry updates dwell stats & trace
        resp_tel = client.post(
            reverse("timeless-telemetry"),
            {
                "story_hash": self.s_design.story_hash,
                "opened": "true",
                "read_ms": 42000,
                "depth": 0.8,
            },
        )
        tel_data = resp_tel.json()
        self.assertEqual(tel_data["code"], 1)
        self.assertFalse(tel_data["bounced"])
        self.s_design.reload()
        self.assertEqual(self.s_design.dwell_n, 1)

        # Boost and mute pills are mutually exclusive
        with patch("apps.timeless.views.embed_label_to_z", return_value=_unit_z(0)):
            r1 = client.post(reverse("timeless-interests"), {"label": "AI Safety", "mode": "boost"}).json()
            self.assertIn("AI Safety", r1["profile"]["boosted_themes"])
            r2 = client.post(reverse("timeless-interests"), {"label": "AI Safety", "mode": "mute"}).json()
            self.assertNotIn("AI Safety", r2["profile"]["boosted_themes"])
            self.assertIn("AI Safety", r2["profile"]["muted_themes"])
            r3 = client.post(reverse("timeless-interests"), {"action": "clear"}).json()
            self.assertEqual(r3["profile"]["muted_themes"], [])

        # Archive user gets mode=for_you and pool shortlist
        with patch("apps.timeless.search.SearchTimelessStory.query_hashes", return_value=None):
            resp_fy = client.get(reverse("timeless-stories"), {"sort": "for_you"})
            fy = resp_fy.json()
            self.assertFalse(fy["archive_required"])
            self.assertEqual(fy["mode"], "for_you")
            self.assertGreaterEqual(len(fy["pool"]), 3)
            # Persisted More like this vote round-trips on the story
            ai_payload = next(s for s in fy["stories"] if s["story_hash"] == self.s_ai.story_hash)
            self.assertEqual(ai_payload["timeless"]["vote"], 1)

    def test_dashboard_widget_via_trending_stories_endpoint(self):
        client = Client()
        client.login(username="timeless_free", password="pw")
        with patch("apps.timeless.search.SearchTimelessStory.query_hashes", return_value=None):
            resp = client.get(
                reverse("load-trending-stories"),
                {"trending_type": "timeless_reads", "widget": "true"},
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(len(data["stories"]), 1)
        self.assertIn("feeds", data)

    def test_hydrate_feed_metadata_without_rss_sets_site_title_favicon_and_serves_single_feed(self):
        # Simulate a personal essay site with NO RSS feed and NO reachable favicon
        doc, _ = upsert_timeless_candidate(
            url="https://plainessay.example/thoughts",
            title="Notes on Clear Thinking",
            source="flaneur",
            flaneur_saves=40,
            words=1400,
        )
        doc.fetch_status = "fetched"
        doc.story_content = "<p>" + ("Clear thinking compounds over decades. " * 40) + "</p>"
        doc.sync_derived_fields()
        doc.save()

        feed = Feed.objects.get(pk=doc.story_feed_id)
        self.assertEqual(feed.feed_address, "timeless:plainessay.example")

        html = """
        <html>
          <head>
            <title>Notes on Clear Thinking | Plain Essay Notebook</title>
            <meta property="og:site_name" content="Plain Essay Notebook" />
          </head>
          <body><article><h1>Notes on Clear Thinking</h1><p>Body text.</p></article></body>
        </html>
        """
        with patch("apps.timeless.ingest._fetch_raster_image", return_value=None):
            res = hydrate_feed_metadata(
                feed,
                domain="plainessay.example",
                page_html=html,
                fetch_homepage=False,
            )

        feed.refresh_from_db()
        doc.reload()
        self.assertTrue(res["updated_title"])
        self.assertTrue(res["updated_icon"])
        self.assertEqual(feed.feed_title, "Plain Essay Notebook")
        self.assertEqual(doc.site_name, "Plain Essay Notebook")
        self.assertEqual(feed.feed_address, "timeless:plainessay.example")
        self.assertTrue(feed.fetched_once)
        self.assertIsNotNone(feed.favicon_color)
        icon = MFeedIcon.get_feed(feed_id=feed.pk)
        self.assertIsNotNone(icon)
        self.assertTrue(bool(icon.data))

        # Opening this non-RSS timeless feed directly via /reader/feed/<id> serves its essays
        client = Client()
        client.login(username="timeless_free", password="pw")
        resp = client.get(f"/reader/feed/{feed.pk}")
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertEqual(payload["feed_title"], "Plain Essay Notebook")
        self.assertEqual(len(payload["stories"]), 1)
        self.assertEqual(payload["stories"][0]["timeless"]["site_name"], "Plain Essay Notebook")

    def test_hydrate_feed_metadata_promotes_discovered_rss_feed(self):
        doc, _ = upsert_timeless_candidate(
            url="https://rssblog.example/post-1",
            title="Longform Systems Essay",
            source="flaneur",
            flaneur_saves=30,
            words=1200,
        )
        feed = Feed.objects.get(pk=doc.story_feed_id)
        html = """
        <html>
          <head>
            <title>Longform Systems Essay</title>
            <link rel="alternate" type="application/rss+xml" title="Systems Weekly RSS Feed" href="/feed.xml" />
          </head>
          <body><p>Body</p></body>
        </html>
        """
        with patch("apps.timeless.ingest._fetch_raster_image", return_value=None):
            res = hydrate_feed_metadata(
                feed,
                domain="rssblog.example",
                page_html=html,
                fetch_homepage=False,
            )
        feed.refresh_from_db()
        self.assertTrue(res["promoted_rss"])
        self.assertEqual(feed.feed_address, "https://rssblog.example/feed.xml")
        self.assertEqual(feed.feed_title, "Systems Weekly")
        self.assertFalse(feed.is_timeless)

    def test_extract_readable_article_decodes_utf8_when_requests_defaults_to_iso_8859_1(self):
        # Servers often send "Content-Type: text/html" without "; charset=utf-8", causing requests
        # to set resp.encoding="ISO-8859-1" and garble UTF-8 smart quotes/dashes ("youâ€™re").
        html_bytes = (
            "<html><head><title>Hands &amp; Keyboards</title></head><body><article>"
            "<h1>Show your hands honor</h1>"
            "<p>I know what you’re thinking — each finger lives in a slightly different time – "
            "and screen interfaces should honor that craft. " + ("Typing ergonomics matters. " * 25) + "</p>"
            "</article></body></html>"
        ).encode("utf-8")

        extracted = extract_readable_article(
            "https://aresluna.example/hands",
            html_bytes,
            encoding="ISO-8859-1",
            content_type="text/html",
        )
        self.assertIn("you’re", extracted["plain_text"])
        self.assertIn("—", extracted["plain_text"])
        self.assertNotIn("â€™", extracted["plain_text"])
        self.assertNotIn("â€“", extracted["plain_text"])

    def test_load_timeless_stories_reads_post_params_when_exclude_hashes_overflow_get(self):
        # assetmodel.js automatically switches GET -> POST when query params exceed 2000 bytes
        # (e.g. paginating past ~12 pages with exclude_hashes[]). load_timeless_stories_payload
        # must honor POST params (sort, page, theme, exclude_hashes[]) instead of falling back
        # to page=1, sort=top and causing an infinite pagination storm that breaks Shuffle.
        s1, _ = upsert_timeless_candidate(
            url="https://posttest.example/a",
            title="AI Essay Alpha",
            flaneur_saves=100,
        )
        s1.theme = "ai"
        s1.fetch_status = "fetched"
        s1.story_content = "<p>" + ("Alpha essay text. " * 40) + "</p>"
        s1.sync_derived_fields()
        s1.save()

        s2, _ = upsert_timeless_candidate(
            url="https://posttest.example/b",
            title="AI Essay Beta",
            flaneur_saves=50,
        )
        s2.theme = "ai"
        s2.fetch_status = "fetched"
        s2.story_content = "<p>" + ("Beta essay text. " * 40) + "</p>"
        s2.sync_derived_fields()
        s2.save()

        client = Client()
        with patch("apps.timeless.search.SearchTimelessStory.query_hashes", return_value=None):
            resp = client.post(
                reverse("timeless-stories"),
                {
                    "page": "2",
                    "theme": "ai",
                    "sort": "shuffle",
                    "reading_time": "all",
                    "read_filter": "all",
                    "exclude_hashes[]": [s1.story_hash],
                },
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["mode"], "shuffle")
        self.assertEqual(data["page"], 2)
        returned_hashes = [s["story_hash"] for s in data["stories"]]
        self.assertNotIn(s1.story_hash, returned_hashes)
        self.assertIn(s2.story_hash, returned_hashes)


class Test_TimelessDateExtraction(TestCase):
    def setUp(self):
        MTimelessStory.objects.delete()

    def tearDown(self):
        MTimelessStory.objects.delete()

    def test_paul_graham_month_year_and_revision_datelines(self):
        from apps.timeless.dates import extract_date_from_article_text

        html_cities = (
            '<div><tr valign="top"><td><img src="cities.gif" alt="Cities and Ambition">'
            '<br><br><font size="2" face="verdana">May 2008<br><br>\nGreat cities attract ambitious people.'
        )
        dt, prec, src = extract_date_from_article_text(html_cities, title="Cities and Ambition")
        self.assertEqual((dt.year, dt.month, dt.day, dt.hour), (2008, 5, 1, 12))
        self.assertEqual(prec, "month")
        self.assertEqual(src, "body_dateline")

        # Must extract original date, not the revision date
        html_rev = "<p>November 2009, rev. April 2010</p><p>Startups are hard.</p>"
        dt2, prec2, _ = extract_date_from_article_text(html_rev, title="Startups")
        self.assertEqual((dt2.year, dt2.month, dt2.day), (2009, 11, 1))
        self.assertEqual(prec2, "month")

    def test_json_ld_graph_prefers_date_published_over_modified(self):
        from bs4 import BeautifulSoup

        from apps.timeless.dates import extract_published_date

        html = """
        <html><head>
          <script type="application/ld+json">
            {"@context":"https://schema.org","@graph":[
              {"@type":"WebSite","name":"Example"},
              {"@type":"BlogPosting","datePublished":"2024-03-19T14:20:00Z","dateModified":"2026-12-23T09:00:00Z"}
            ]}
          </script>
        </head><body><article><p>Body</p></article></body></html>
        """
        dt, prec, src = extract_published_date(BeautifulSoup(html, "lxml"), url="https://example.com/post")
        self.assertEqual((dt.year, dt.month, dt.day), (2024, 3, 19))
        self.assertEqual(prec, "day")
        self.assertEqual(src, "json_ld")

    def test_script_state_and_gwern_range_and_footer_copyright_guard(self):
        from bs4 import BeautifulSoup

        from apps.timeless.dates import extract_published_date, parse_date_string

        # Substack inline script state
        sub_html = '<html><body><script>window._preloads = {"post":{"post_date":"2023-08-14T16:00:00.000Z"}};</script></body></html>'
        dt, _, src = extract_published_date(BeautifulSoup(sub_html, "lxml"), raw_html=sub_html)
        self.assertEqual((dt.year, dt.month, dt.day), (2023, 8, 14))
        self.assertEqual(src, "script_state")

        # Gwern creation-date range + footer copyright must be ignored
        gwern_html = (
            '<html><body><span class="page-creation-date">2018-04-12–2026-12-01</span>'
            '<footer><span class="date">Copyright 2026</span></footer></body></html>'
        )
        dt_g, _, src_g = extract_published_date(BeautifulSoup(gwern_html, "lxml"))
        self.assertEqual((dt_g.year, dt_g.month, dt_g.day), (2018, 4, 12))
        self.assertEqual(src_g, "css_date")

        # Bare footer copyright with no article date must return None
        footer_only = '<html><body><p>In May 1998 I visited Rome and liked it.</p><footer><span class="date">© 2026 Site</span></footer></body></html>'
        dt_none, _, _ = extract_published_date(BeautifulSoup(footer_only, "lxml"), article_html=footer_only)
        self.assertIsNone(dt_none)

        # Month+day without explicit year must never invent the current year
        self.assertEqual(parse_date_string("May 14"), (None, None))

    def test_url_and_body_dateline_combination_and_backfill_scope(self):
        from apps.timeless.dates import backfill_timeless_dates, extract_published_date

        # URL year + body month/day refines to exact day
        body = "<p>Published March 18, 2017</p><p>Details matter.</p>"
        dt, prec, src = extract_published_date(
            None, url="http://johnsalvatier.org/blog/2017/reality-has-detail", article_html=body
        )
        self.assertEqual((dt.year, dt.month, dt.day), (2017, 3, 18))
        self.assertEqual(prec, "day")
        self.assertEqual(src, "body_dateline")

        # Backfill only updates stories >= cutoff and preserves older MStory dates untouched
        old_doc, _ = upsert_timeless_candidate(
            url="https://older.example/essay",
            title="Already Dated Essay",
            story_date=datetime.datetime(2020, 4, 10, 12, 0),
        )
        old_doc.fetch_status = "fetched"
        old_doc.story_content = "<p>May 2008</p><p>" + ("word " * 80) + "</p>"
        old_doc.sync_derived_fields()
        old_doc.save()

        stuck_pg, _ = upsert_timeless_candidate(
            url="https://paulgraham.example/cities.html",
            title="Cities and Ambition",
            story_date=datetime.datetime(2026, 12, 23, 22, 54),
        )
        stuck_pg.fetch_status = "fetched"
        stuck_pg.story_content = '<div><font size="2">May 2008<br><br>' + ("word " * 80) + "</font></div>"
        stuck_pg.sync_derived_fields()
        stuck_pg.save()

        stuck_wb, _ = upsert_timeless_candidate(
            url="https://undated.example/classic",
            title="Undated Classic",
            story_date=datetime.datetime(2026, 12, 24, 3, 15),
        )
        stuck_wb.fetch_status = "fetched"
        stuck_wb.story_content = "<p>" + ("Timeless ideas without any date anywhere. " * 20) + "</p>"
        stuck_wb.sync_derived_fields()
        stuck_wb.save()

        empty_resp = SimpleNamespace(
            status_code=200,
            content=b"<html><body><p>No date</p></body></html>",
            encoding="utf-8",
            headers={"Content-Type": "text/html"},
            url="https://undated.example/classic",
        )
        with (
            patch("apps.timeless.dates.safe_requests_get", return_value=empty_resp),
            patch("apps.timeless.dates.extract_dates_with_haiku", return_value={}),
            patch(
                "apps.timeless.dates.extract_date_from_wayback",
                return_value=(datetime.datetime(2015, 7, 4, 12, 0), "day", "wayback"),
            ),
        ):
            res = backfill_timeless_dates(since=datetime.datetime(2026, 12, 20), workers=1)

        old_doc.reload()
        stuck_pg.reload()
        stuck_wb.reload()
        self.assertEqual(res["targeted"], 2)
        self.assertEqual(res["updated"], 2)
        self.assertEqual(old_doc.story_date, datetime.datetime(2020, 4, 10, 12, 0))
        self.assertEqual((stuck_pg.story_date.year, stuck_pg.story_date.month), (2008, 5))
        self.assertEqual(
            (stuck_wb.story_date.year, stuck_wb.story_date.month, stuck_wb.story_date.day), (2015, 7, 4)
        )


class Test_TimelessReviewGuards(TimelessTestBase):
    def test_original_text_view_does_not_persist_timeless_projection_into_mstory(self):
        story = self.make_story("text-view-essay", title="Text View Essay")
        self.assertEqual(MStory.objects(story_hash=story.story_hash).count(), 0)

        # Direct save on the find_story projection must be a no-op
        found, _ = MStory.find_story(story_hash=story.story_hash)
        self.assertTrue(getattr(found, "_timeless_projection", False))
        found.save()
        self.assertEqual(MStory.objects(story_hash=story.story_hash).count(), 0)

        # Opening Text view via /rss_feeds/original_text must return fetched HTML without inserting MStory
        client = Client()
        client.force_login(self.user)
        fetched_html = "<article><p>" + ("Full readable essay body text. " * 20) + "</p></article>"
        with patch(
            "apps.rss_feeds.text_importer.TextImporter.fetch",
            return_value={"content": fetched_html, "image": None},
        ):
            resp = client.get("/rss_feeds/original_text", {"story_hash": story.story_hash})
        self.assertEqual(resp.status_code, 200)
        payload = json.loads(resp.content)
        self.assertFalse(payload["failed"])
        self.assertIn("Full readable essay body text.", payload["original_text"])
        self.assertEqual(MStory.objects(story_hash=story.story_hash).count(), 0)

    def test_embed_query_text_uses_tight_openai_timeout_and_no_retries(self):
        import redis
        from django.conf import settings

        from apps.timeless.enrich import LABEL_EMBED_CACHE_PREFIX, embed_query_text

        query = "tight timeout query test"
        r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        r.delete(f"{LABEL_EMBED_CACHE_PREFIX}v1:{query}")

        mock_client = MagicMock()
        mock_client.embeddings.create.return_value = SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.1] * 1536)]
        )
        with (
            patch.object(settings, "OPENAI_API_KEY", "test-key"),
            patch("apps.timeless.enrich.OpenAI", return_value=mock_client) as mock_openai,
        ):
            vec, taste_z = embed_query_text(query)

        mock_openai.assert_called_once_with(api_key="test-key", timeout=5, max_retries=0)
        self.assertEqual(len(vec), 256)
        self.assertTrue(bool(taste_z))
        r.delete(f"{LABEL_EMBED_CACHE_PREFIX}v1:{query}")

    def test_feedback_toggle_and_repeated_telemetry_cannot_inflate_global_dwell(self):
        story = self.make_story("anti-skew-essay", title="Anti Skew Essay")
        client = Client()
        client.force_login(self.user)

        # Toggle +1 -> 0 -> +1 -> -1 -> 0 and confirm zero net dwell inflation
        for val in (1, 0, 1, -1, 0):
            resp = client.post(
                reverse("timeless-feedback"),
                {"story_hash": story.story_hash, "value": val},
            )
            self.assertEqual(resp.status_code, 200)

        story.reload()
        self.assertEqual(story.liked_count, 0)
        self.assertEqual(story.disliked_count, 0)
        self.assertEqual(story.dwell_n, 0)
        self.assertAlmostEqual(story.dwell_sum, 0.0, places=4)

        # Re-applying +1 counts once; sending +1 again is idempotent
        client.post(reverse("timeless-feedback"), {"story_hash": story.story_hash, "value": 1})
        client.post(reverse("timeless-feedback"), {"story_hash": story.story_hash, "value": 1})
        story.reload()
        self.assertEqual(story.liked_count, 1)
        self.assertEqual(story.dwell_n, 1)
        credit_after_vote = story.dwell_sum

        # Posting telemetry twice in the same day only increments global counters once
        telem_payload = {
            "story_hash": story.story_hash,
            "dwell_ms": 90000,
            "read_ms": 90000,
            "depth": 0.9,
            "opened": "true",
        }
        client.post(reverse("timeless-telemetry"), telem_payload)
        client.post(reverse("timeless-telemetry"), telem_payload)
        story.reload()
        self.assertEqual(story.shown_count, 1)
        self.assertEqual(story.dwell_n, 2)
        self.assertGreater(story.dwell_sum, credit_after_vote)

    def test_theme_counts_are_cached_in_redis_and_invalidated(self):
        self.make_story("cached-theme-1", theme="computing")
        first = MTimelessStory.get_theme_counts()
        self.assertEqual(first["total"], 1)

        # Second call must serve from Redis without hitting MongoDB aggregation
        with patch.object(MTimelessStory, "_get_collection", side_effect=AssertionError("cache miss")):
            second = MTimelessStory.get_theme_counts()
        self.assertEqual(second["total"], 1)

        # After invalidation, new stories appear
        self.make_story("cached-theme-2", theme="design")
        MTimelessStory.invalidate_theme_counts_cache()
        refreshed = MTimelessStory.get_theme_counts()
        self.assertEqual(refreshed["total"], 2)

    def test_unread_filter_uses_targeted_sismember_without_smembers(self):
        import redis
        from django.conf import settings

        s1 = self.make_story("unread-essay-1", title="Read Essay", saves=50)
        s2 = self.make_story("unread-essay-2", title="Unread Essay A", saves=40)
        s3 = self.make_story("unread-essay-3", title="Unread Essay B", saves=30)

        r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_key = f"RS:{self.user.pk}"
        r2.delete(read_key)
        r2.sadd(read_key, s1.story_hash)
        orig_smembers = redis.Redis.smembers

        def guarded_smembers(redis_self, name):
            if name == read_key:
                raise AssertionError(f"must not call SMEMBERS on {read_key}")
            return orig_smembers(redis_self, name)

        try:
            client = Client()
            client.force_login(self.user)
            with (
                patch("redis.Redis.smembers", new=guarded_smembers),
                patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            ):
                resp = client.get(
                    reverse("timeless-stories"),
                    {"sort": "top", "read_filter": "unread", "limit": 10},
                )
                briefing_hashes = MTimelessStory.get_briefing_story_hashes(
                    offset=0, limit=10, read_filter="unread", user_id=self.user.pk
                )
            self.assertEqual(resp.status_code, 200)
            returned_hashes = [s["story_hash"] for s in json.loads(resp.content)["stories"]]
            self.assertNotIn(s1.story_hash, returned_hashes)
            self.assertEqual(returned_hashes, [s2.story_hash, s3.story_hash])
            self.assertNotIn(s1.story_hash, briefing_hashes)
            self.assertEqual(briefing_hashes, [s2.story_hash, s3.story_hash])
        finally:
            r2.delete(read_key)

    def test_resolve_feed_for_domain_uses_indexed_lookup_and_caches(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from apps.timeless.models import resolve_feed_for_domain

        domain_cache = {}
        with CaptureQueriesContext(connection) as first_queries:
            resolved = resolve_feed_for_domain("exampleessay.org", domain_cache=domain_cache)
        self.assertEqual(resolved.pk, self.feed.pk)
        for q in first_queries:
            self.assertNotIn("ILIKE '%://", q["sql"].upper())
            self.assertNotIn("UPPER(", q["sql"].upper())

        # Second call with same domain_cache hits memory with zero SQL queries
        with CaptureQueriesContext(connection) as second_queries:
            resolved_again = resolve_feed_for_domain("exampleessay.org", domain_cache=domain_cache)
        self.assertEqual(resolved_again.pk, self.feed.pk)
        self.assertEqual(len(second_queries), 0)

    def test_resolve_feed_for_domain_matches_off_host_feeds_via_feed_address_and_feed_link(self):
        from apps.timeless.models import resolve_feed_for_domain

        # Subdomain feed host (feeds.<domain>/rss)
        sub_feed = Feed.objects.create(
            feed_address="https://feeds.subdomainblog.org/rss",
            feed_link="https://subdomainblog.org",
            feed_title="Subdomain Blog",
            active_subscribers=15,
            num_subscribers=15,
        )
        resolved_sub = resolve_feed_for_domain("subdomainblog.org", domain_cache={})
        self.assertEqual(resolved_sub.pk, sub_feed.pk)
        self.assertFalse(resolved_sub.is_timeless)

        # Completely off-host feed (e.g. FeedBurner / custom-domain Substack) matched via indexed feed_link
        offhost_feed = Feed.objects.create(
            feed_address="https://feeds.feedburner.com/OffHostEssays",
            feed_link="https://offhostessays.org/",
            feed_title="Off-Host Essays",
            active_subscribers=25,
            num_subscribers=25,
        )
        resolved_off = resolve_feed_for_domain("offhostessays.org", domain_cache={})
        self.assertEqual(resolved_off.pk, offhost_feed.pk)
        self.assertFalse(resolved_off.is_timeless)

    def test_upsert_rejects_private_branch_and_newsletter_mstories(self):
        private_branch = Feed.objects.create(
            feed_address="https://exampleessay.org/feed.xml?token=secret123",
            feed_link="https://exampleessay.org",
            feed_title="Private Token Feed",
            branch_from_feed=self.feed,
            active_subscribers=1,
            num_subscribers=1,
        )
        private_url = "https://exampleessay.org/essays/private-branch-test"
        private_mstory = MStory(
            story_feed_id=private_branch.pk,
            story_date=datetime.datetime.utcnow(),
            story_title="Secret Member Essay",
            story_content="<p>Subscriber-only copy</p>",
            story_permalink=private_url,
            story_guid="private-guid-1",
        )
        private_mstory.save()
        try:
            doc, created = upsert_timeless_candidate(
                url=private_url,
                title="Public Title",
                words=1200,
            )
            self.assertTrue(created)
            self.assertNotEqual(doc.story_feed_id, private_branch.pk)
            self.assertNotEqual(doc.story_hash, private_mstory.story_hash)
            self.assertEqual(doc.story_feed_id, self.feed.pk)
        finally:
            MStory.objects(story_hash=private_mstory.story_hash).delete()

    def test_pagination_avoids_double_skip_and_advances_stateless_ranked_and_shuffle_pages(self):
        for i in range(6):
            self.make_story(
                f"page-essay-{i}",
                title=f"Page Essay {i}",
                saves=100 - i * 10,
                taste_seed=i,
            )

        client = Client()
        client.force_login(self.archive_user)
        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None):
            # Top Saved with exclude_hashes[] on page 2 must NOT double-skip stories 3-4
            p1 = json.loads(
                client.get(reverse("timeless-stories"), {"sort": "top", "page": 1, "limit": 2}).content
            )
            p1_hashes = [s["story_hash"] for s in p1["stories"]]
            p2 = json.loads(
                client.get(
                    reverse("timeless-stories"),
                    {"sort": "top", "page": 2, "limit": 2, "exclude_hashes[]": p1_hashes},
                ).content
            )
            p2_hashes = [s["story_hash"] for s in p2["stories"]]
            p3 = json.loads(
                client.get(
                    reverse("timeless-stories"),
                    {"sort": "top", "page": 3, "limit": 2, "exclude_hashes[]": p1_hashes + p2_hashes},
                ).content
            )
            p3_hashes = [s["story_hash"] for s in p3["stories"]]
            self.assertEqual(len(set(p1_hashes + p2_hashes + p3_hashes)), 6)

            # Trailing-window exclude_hashes (e.g. native iOS/Android sending only last 2 pages)
            # on page 4 (offset=6) must subtract len(exclude) and return stories 7-8, not repeat page 1.
            for i in range(6, 10):
                self.make_story(
                    f"page-essay-{i}",
                    title=f"Page Essay {i}",
                    saves=100 - i * 10,
                    taste_seed=i % 6,
                )
            p4 = json.loads(
                client.get(
                    reverse("timeless-stories"),
                    {"sort": "top", "page": 4, "limit": 2, "exclude_hashes[]": p2_hashes + p3_hashes},
                ).content
            )
            p4_hashes = [s["story_hash"] for s in p4["stories"]]
            self.assertEqual(len(p4_hashes), 2)
            self.assertTrue(set(p4_hashes).isdisjoint(set(p1_hashes + p2_hashes + p3_hashes)))

            # Stateless native pagination (page=1 then page=2, no exclude_hashes) advances cleanly
            # even with limit=12 and page 1 recorded in profile.seen_hashes.
            for i in range(10, 26):
                self.make_story(
                    f"page-essay-{i}",
                    title=f"Page Essay {i}",
                    saves=100 - i,
                    taste_seed=i % 6,
                )
            for mode in ("for_you", "shuffle"):
                m1 = json.loads(
                    client.get(reverse("timeless-stories"), {"sort": mode, "page": 1, "limit": 12}).content
                )
                h1 = {s["story_hash"] for s in m1["stories"]}
                prof = MTimelessUserProfile.get_or_create(self.archive_user.pk)
                prof.mark_seen(list(h1))
                prof.save()
                m2 = json.loads(
                    client.get(reverse("timeless-stories"), {"sort": mode, "page": 2, "limit": 12}).content
                )
                h2 = {s["story_hash"] for s in m2["stories"]}
                self.assertEqual(len(h1), 12)
                self.assertEqual(len(h2), 12)
                self.assertTrue(h1.isdisjoint(h2), f"{mode} page 2 repeated page 1 hashes")

    def test_embed_stories_clears_indexed_at_and_apply_tagging_strips_html(self):
        from apps.timeless.enrich import apply_tagging_result, embed_stories

        story = self.make_story("delayed-embed-essay", title="Delayed Embed Essay")
        story.indexed_at = datetime.datetime.utcnow()
        story.embedded_at = None
        story.save()

        apply_tagging_result(
            story,
            {
                "theme": "computing",
                "subtopics": ["<b>Systems</b>", "<img src=x onerror=alert(1)>Compilers"],
                "style_tags": ["Deep Dive"],
                "evergreen_score": 0.9,
                "junk_score": 0.05,
                "hook": '<img src=x onerror="alert(1)">Explores why simple systems endure.',
            },
        )
        story.reload()
        self.assertNotIn("<img", story.hook)
        self.assertNotIn("onerror", story.hook)
        self.assertEqual(story.hook, "Explores why simple systems endure.")
        self.assertEqual(story.subtopics, ["Systems", "Compilers"])

        fake_client = MagicMock()
        fake_client.embeddings.create.return_value = SimpleNamespace(
            data=[SimpleNamespace(embedding=[0.05] * 1536)],
            usage=SimpleNamespace(total_tokens=42),
        )
        res = embed_stories(limit=5, client=fake_client)
        self.assertEqual(res["embedded"], 1)
        story.reload()
        self.assertIsNotNone(story.embedded_at)
        self.assertIsNone(story.indexed_at)

    def test_mongo_fallback_escapes_regex_metacharacters(self):
        self.make_story("cpp-essay", title="Modern C++ Design", subtopics=["C++", "Systems"])
        client = Client()
        client.force_login(self.user)
        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None):
            # Unclosed regex bracket/paren must return 200 (never MongoDB OperationFailure 500)
            bad_resp = client.get(
                reverse("timeless-stories"),
                {"sort": "top", "query": "[unclosed(", "tags[]": "c++("},
            )
            self.assertEqual(bad_resp.status_code, 200)
            self.assertEqual(json.loads(bad_resp.content)["stories"], [])

            # Literal regex metacharacters like C++ match literally
            cpp_resp = client.get(
                reverse("timeless-stories"),
                {"sort": "top", "query": "C++"},
            )
            self.assertEqual(cpp_resp.status_code, 200)
            titles = [s["story_title"] for s in json.loads(cpp_resp.content)["stories"]]
            self.assertEqual(titles, ["Modern C++ Design"])

    def test_sync_flaneur_finishes_page_before_advancing_cursor(self):
        page_payload = {
            "items": [
                {
                    "id": "link_p1",
                    "url": "https://indiewriter.blog/essays/first-on-page",
                    "title": "First On Page",
                    "category": "clean_article",
                    "words": 1500,
                    "saves": 30,
                    "subject": 19,
                },
                {
                    "id": "link_p2",
                    "url": "https://indiewriter.blog/essays/second-on-page",
                    "title": "Second On Page",
                    "category": "clean_article",
                    "words": 1600,
                    "saves": 25,
                    "subject": 19,
                },
            ],
            "nextCursor": "cursor_page_2",
        }
        fake_session = MagicMock()
        fake_resp = MagicMock()
        fake_resp.json.return_value = page_payload
        fake_resp.raise_for_status.return_value = None
        fake_session.get.return_value = fake_resp

        res = sync_flaneur_index(limit=1, min_words=350, reset_cursor=True, session=fake_session)
        self.assertEqual(res["created"], 2)
        self.assertEqual(res["cursor"], "cursor_page_2")
        self.assertEqual(MTimelessStory.objects(external_id__in=["link_p1", "link_p2"]).count(), 2)

    def test_canonicalize_url_percent_encodes_quotes_and_unsafe_href_characters(self):
        from apps.timeless.models import canonicalize_url

        evil = 'https://exampleessay.org/essays/foo" autofocus onfocus="alert(1)/<script>'
        canon = canonicalize_url(evil)
        self.assertNotIn('"', canon)
        self.assertNotIn("<", canon)
        self.assertNotIn(">", canon)
        self.assertNotIn(" ", canon)
        self.assertTrue(canon.startswith("https://exampleessay.org/essays/foo%22"))
        self.assertEqual(canonicalize_url("javascript:alert(1)"), "")
        # Encoded slashes (%2F) and %25 stay encoded, while UTF-8 and %xx forms canonicalize identically
        self.assertEqual(
            canonicalize_url("https://exampleessay.org/essays/a%2Fb/café"),
            "https://exampleessay.org/essays/a%2Fb/caf%C3%A9",
        )
        self.assertEqual(
            canonicalize_url("https://exampleessay.org/essays/a%2fb/caf%C3%A9"),
            canonicalize_url("https://exampleessay.org/essays/a%2Fb/café"),
        )
        self.assertEqual(
            canonicalize_url("https://exampleessay.org/essays/100%25-real"),
            "https://exampleessay.org/essays/100%25-real",
        )
        # Malformed or out-of-range ports return empty string instead of raising ValueError
        self.assertEqual(canonicalize_url("https://example.com:bad/essay"), "")
        self.assertEqual(canonicalize_url("https://example.com:99999/essay"), "")

    def test_upsert_constrains_mstory_lookup_by_indexed_feed_id(self):
        captured_kwargs = []
        orig_objects = MStory.objects

        def guarded_objects(*args, **kwargs):
            captured_kwargs.append(dict(kwargs))
            if any(k.startswith("story_permalink") for k in kwargs):
                raise AssertionError("Unindexed MStory lookup by story_permalink")
            return orig_objects(*args, **kwargs)

        with patch.object(MStory, "objects", side_effect=guarded_objects):
            doc, created = upsert_timeless_candidate(
                url="https://exampleessay.org/essays/indexed-lookup-check",
                title="Indexed Lookup Essay",
                words=1200,
            )
        self.assertTrue(created)
        self.assertEqual(doc.story_feed_id, self.feed.pk)
        self.assertGreaterEqual(len(captured_kwargs), 1)
        self.assertTrue(any("story_hash__in" in q for q in captured_kwargs))
        self.assertTrue(all(q.get("story_feed_id") == self.feed.pk for q in captured_kwargs))

    def test_poll_timeless_batches_deletes_deactivated_essays_from_elasticsearch(self):
        from apps.timeless.tasks import PollTimelessBatches

        story = self.make_story("ephemeral-after-tag", title="Breaking News")
        story.indexed_at = datetime.datetime.utcnow() - datetime.timedelta(minutes=5)
        story.tagged_at = datetime.datetime.utcnow()
        story.is_active = False
        story.save()

        with (
            patch("apps.timeless.enrich.poll_haiku_batches", return_value={"checked": 1, "processed": 1}),
            patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True) as mock_del,
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True) as mock_idx,
        ):
            res = PollTimelessBatches()

        mock_del.assert_called_once_with(story.story_hash)
        mock_idx.assert_not_called()
        self.assertEqual(res["removed"], 1)
        story.reload()
        self.assertIsNone(story.indexed_at)

    def test_upsert_clears_indexed_at_when_saves_count_increases(self):
        doc, created = upsert_timeless_candidate(
            url="https://exampleessay.org/essays/popularity-reindex",
            title="Popularity Reindex Essay",
            words=1400,
            flaneur_saves=10,
        )
        self.assertTrue(created)
        doc.indexed_at = datetime.datetime.utcnow()
        doc.save()

        updated, created_again = upsert_timeless_candidate(
            url="https://exampleessay.org/essays/popularity-reindex",
            title="Popularity Reindex Essay",
            words=1400,
            flaneur_saves=42,
        )
        self.assertFalse(created_again)
        self.assertEqual(updated.saves_count, 42)
        self.assertIsNone(updated.indexed_at)

    def test_interests_accepts_dollar_and_dot_custom_labels_in_mongo_dict_field(self):
        import zlib

        client = Client()
        client.force_login(self.archive_user)
        fake_vec = zlib.compress(json.dumps([0.25] * 16).encode("utf-8"))
        with patch("apps.timeless.views.embed_label_to_z", return_value=fake_vec):
            for label in ("$TSLA", "Node.js"):
                resp = client.post(
                    reverse("timeless-interests"),
                    {"action": "toggle", "mode": "custom", "label": label},
                )
                self.assertEqual(resp.status_code, 200, resp.content)
                body = json.loads(resp.content)
                self.assertIn(label, body["profile"]["custom_interests"])

            # Mutating to mute and removing both work cleanly against hashed dict keys
            mute_resp = client.post(
                reverse("timeless-interests"),
                {"action": "toggle", "mode": "mute", "label": "$TSLA"},
            )
            self.assertEqual(mute_resp.status_code, 200)
            prof = MTimelessUserProfile.get_or_create(self.archive_user.pk)
            self.assertIn("$TSLA", prof.muted_themes)
            self.assertTrue(all("$" not in k and "." not in k for k in prof.interest_vectors.keys()))
            self.assertTrue(all("$" not in k and "." not in k for k in prof.muted_vectors.keys()))

    def test_ingest_sanitizes_publisher_html_in_titles_and_unsafe_image_urls(self):
        from apps.timeless.ingest import extract_readable_article
        from apps.timeless.models import sanitize_image_url, sanitize_plain_text

        html = """
        <html>
          <head>
            <meta property="og:title" content="&lt;img src=x onerror=alert(1)&gt;Great Essay" />
          </head>
          <body>
            <article>
              <img src="https://exampleessay.org/img/a'b&quot;c(d).jpg" />
              <img src="javascript:alert(1)" />
              <p>A thoughtful long-form essay with plenty of words about enduring software design and clarity.</p>
            </article>
          </body>
        </html>
        """
        extracted = extract_readable_article(
            "https://exampleessay.org/essays/xss-title", html.encode("utf-8")
        )
        self.assertEqual(extracted["title"], "Great Essay")
        self.assertNotIn("<img", extracted["title"])
        self.assertEqual(len(extracted["image_urls"]), 1)
        self.assertNotIn("'", extracted["image_urls"][0])
        self.assertNotIn('"', extracted["image_urls"][0])
        self.assertNotIn("(", extracted["image_urls"][0])
        self.assertEqual(sanitize_image_url("javascript:alert(1)"), "")
        self.assertEqual(sanitize_image_url("https://example.com:bad/pic.png"), "")
        self.assertEqual(sanitize_plain_text("<b>Hello</b> <script>bad()</script>World"), "Hello World")
        # HTML entities from RSS/MStory titles decode once so client-side escaping renders them cleanly,
        # unclosed tag openings are stripped so WebViews never parse live markup, and plain math stays intact.
        self.assertEqual(sanitize_plain_text("AT&amp;T &amp; Bell Labs"), "AT&T & Bell Labs")
        self.assertEqual(sanitize_plain_text("Why 2 < 3 and 4 > 1"), "Why 2 < 3 and 4 > 1")
        partial_xss = sanitize_plain_text("&lt;img src=x onerror=alert(1) x=")
        self.assertNotIn("<img", partial_xss.lower())
        self.assertNotIn("<", partial_xss)

        story = self.make_story("raw-title-test", title='<img src=x onerror="alert(1)">Legacy Title')
        story.image_urls = ["https://exampleessay.org/x'\"().png", "javascript:alert(1)"]
        story.save()
        mstory = story.as_mstory()
        self.assertEqual(mstory.story_title, "Legacy Title")
        self.assertEqual(len(mstory.image_urls), 1)
        self.assertNotIn("'", mstory.image_urls[0])

    def test_sync_newsblur_evergreen_bounds_starred_story_aggregation_to_indexed_feeds(self):
        from apps.timeless.ingest import sync_newsblur_evergreen

        second_feed = Feed.objects.create(
            feed_address="https://secondessay.org/feed.xml",
            feed_link="https://secondessay.org/",
            feed_title="Second Essay Blog",
            active=True,
            active_subscribers=50,
            num_subscribers=50,
        )
        captured_pipelines = []
        captured_kwargs = []

        class _FakeCollection:
            def aggregate(self, pipeline, **kwargs):
                captured_pipelines.append(pipeline)
                captured_kwargs.append(kwargs)
                return []

        with patch("apps.rss_feeds.models.MStarredStory._get_collection", return_value=_FakeCollection()):
            sync_newsblur_evergreen(limit=5, min_saves=2, min_words=400)

        queried_feed_ids = set()
        for pipeline, kwargs in zip(captured_pipelines, captured_kwargs):
            self.assertIn("$match", pipeline[0])
            self.assertIn("story_feed_id", pipeline[0]["$match"])
            queried_feed_ids.add(pipeline[0]["$match"]["story_feed_id"])
            stage_names = [next(iter(stage.keys())) for stage in pipeline]
            self.assertIn("$limit", stage_names)
            self.assertLess(stage_names.index("$limit"), stage_names.index("$group"))
            self.assertNotIn("allowDiskUse", kwargs)
        self.assertIn(self.feed.pk, queried_feed_ids)
        self.assertIn(second_feed.pk, queried_feed_ids)

    def test_unread_pagination_resumes_past_scan_budget_exhaustion(self):
        import redis
        from django.conf import settings

        stories = [
            self.make_story(f"unread-scan-{i}", title=f"Unread Scan {i}", saves=500 - i) for i in range(15)
        ]
        # Mark the first 10 essays read in Redis; essays 10..14 remain unread past a 1-batch cap of 6.
        r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_key = f"RS:{self.user.pk}"
        r2.delete(read_key)
        r2.sadd(read_key, *[s.story_hash for s in stories[:10]])

        client = Client()
        client.force_login(self.user)
        with (
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            patch("apps.timeless.views.UNREAD_SCAN_MAX_BATCHES", 1),
            patch("apps.timeless.views.UNREAD_SCAN_MIN_BATCH_SIZE", 6),
        ):
            r1 = json.loads(
                client.get(
                    reverse("timeless-stories"),
                    {"sort": "top", "read_filter": "unread", "page": 1, "limit": 1},
                ).content
            )
            self.assertEqual(r1["stories"], [])
            self.assertTrue(r1["has_more"])
            self.assertEqual(r1["next_scan_offset"], 6)

            r2_resp = json.loads(
                client.get(
                    reverse("timeless-stories"),
                    {
                        "sort": "top",
                        "read_filter": "unread",
                        "page": 2,
                        "limit": 1,
                        "scan_offset": r1["next_scan_offset"],
                    },
                ).content
            )
            self.assertEqual(len(r2_resp["stories"]), 1)
            self.assertEqual(r2_resp["stories"][0]["story_hash"], stories[10].story_hash)
            self.assertTrue(r2_resp["has_more"])
            self.assertEqual(r2_resp["next_scan_offset"], 11)

            r3_resp = json.loads(
                client.post(
                    reverse("timeless-stories"),
                    {
                        "sort": "top",
                        "read_filter": "unread",
                        "page": 3,
                        "limit": 1,
                        "scan_offset": r2_resp["next_scan_offset"],
                        "exclude_hashes[]": [stories[10].story_hash],
                    },
                ).content
            )
            self.assertEqual(len(r3_resp["stories"]), 1)
            self.assertEqual(r3_resp["stories"][0]["story_hash"], stories[11].story_hash)
            self.assertEqual(r3_resp["next_scan_offset"], 12)

            # Unread for_you/shuffle keeps next_scan_offset pinned to the current window start (6)
            # while the partial pool still has remaining items beyond this page (2 unread found,
            # limit=1), and advances next_scan_offset to 12 once the final item is consumed.
            with patch("apps.timeless.views.STATELESS_RANK_POOL", 6):
                r_fy1 = json.loads(
                    client.get(
                        reverse("timeless-stories"),
                        {
                            "sort": "shuffle",
                            "read_filter": "unread",
                            "page": 1,
                            "limit": 1,
                            "scan_offset": 6,
                        },
                    ).content
                )
                r_fy2 = json.loads(
                    client.get(
                        reverse("timeless-stories"),
                        {
                            "sort": "shuffle",
                            "read_filter": "unread",
                            "page": 2,
                            "limit": 1,
                            "scan_offset": 6,
                        },
                    ).content
                )
            self.assertEqual(len(r_fy1["stories"]), 1)
            self.assertTrue(r_fy1["has_more"])
            self.assertEqual(r_fy1["next_scan_offset"], 6)
            self.assertEqual(len(r_fy2["stories"]), 1)
            self.assertNotEqual(r_fy1["stories"][0]["story_hash"], r_fy2["stories"][0]["story_hash"])
            self.assertTrue(r_fy2["has_more"])
            self.assertEqual(r_fy2["next_scan_offset"], 12)
        r2.delete(read_key)

    def test_stateless_for_you_and_shuffle_cap_at_fixed_pool_without_repeats(self):
        for i in range(30):
            self.make_story(f"pool-cap-{i}", title=f"Pool Cap {i}", saves=300 - i, taste_seed=i % 5)
        client = Client()
        client.force_login(self.archive_user)
        # Chunked For You advances across the full corpus without repeats for both stateless
        # page=N clients and native clients with bounded trailing exclude_hashes windows.
        with (
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            patch("apps.timeless.views.FOR_YOU_CHUNK_SIZE", 12),
        ):
            p1 = json.loads(
                client.get(reverse("timeless-stories"), {"sort": "for_you", "page": 1, "limit": 12}).content
            )
            p2 = json.loads(
                client.get(reverse("timeless-stories"), {"sort": "for_you", "page": 2, "limit": 12}).content
            )
            p3 = json.loads(
                client.get(reverse("timeless-stories"), {"sort": "for_you", "page": 3, "limit": 12}).content
            )
            h1 = {s["story_hash"] for s in p1["stories"]}
            h2 = {s["story_hash"] for s in p2["stories"]}
            h3 = {s["story_hash"] for s in p3["stories"]}
            self.assertEqual(len(h1), 12)
            self.assertEqual(len(h2), 12)
            self.assertEqual(len(h3), 6)
            self.assertEqual(len(h1 | h2 | h3), 30)
            self.assertFalse(p3["has_more"])

            # Simulate native client sending only trailing 6 exclude_hashes + scan_offset cursor.
            seen_fy = []
            trailing_fy = []
            cursor = None
            for page_num in (1, 2, 3):
                params = {"sort": "for_you", "page": page_num, "limit": 12}
                if trailing_fy:
                    params["exclude_hashes[]"] = trailing_fy[-6:]
                if cursor:
                    params["scan_offset"] = cursor
                res = json.loads(client.get(reverse("timeless-stories"), params).content)
                page_hashes = [s["story_hash"] for s in res["stories"]]
                seen_fy.extend(page_hashes)
                trailing_fy.extend(page_hashes)
                cursor = res.get("next_scan_offset")
                if page_num < 3:
                    self.assertTrue(res["has_more"])
                    self.assertIsNotNone(cursor)
                else:
                    self.assertFalse(res["has_more"])
            self.assertEqual(len(seen_fy), 30)
            self.assertEqual(len(set(seen_fy)), 30)

        # Chunked Shuffle advances across chunks past bounded native exclude_hashes windows
        # with zero repeats and zero skips across all 30 essays.
        with (
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 12),
        ):
            seen = []
            trailing_window = []
            for page_num in (1, 2, 3):
                params = {"sort": "shuffle", "page": page_num, "limit": 12}
                if trailing_window:
                    params["exclude_hashes[]"] = trailing_window[-6:]
                res = json.loads(client.get(reverse("timeless-stories"), params).content)
                page_hashes = [s["story_hash"] for s in res["stories"]]
                seen.extend(page_hashes)
                trailing_window.extend(page_hashes)
                if page_num < 3:
                    self.assertTrue(res["has_more"])
                else:
                    self.assertFalse(res["has_more"])
            self.assertEqual(len(seen), 30)
            self.assertEqual(len(set(seen)), 30)

    def test_feedback_atomic_vote_transition_preserves_distinct_story_votes_and_exact_counters(self):
        s1 = self.make_story("atomic-vote-1", title="Atomic Vote 1")
        s2 = self.make_story("atomic-vote-2", title="Atomic Vote 2")
        client = Client()
        client.force_login(self.archive_user)

        # Duplicate +1 POSTs on s1 count only once, and voting on s2 leaves s1's vote intact.
        for _ in range(3):
            resp = client.post(reverse("timeless-feedback"), {"story_hash": s1.story_hash, "value": 1})
            self.assertEqual(resp.status_code, 200)
        resp2 = client.post(reverse("timeless-feedback"), {"story_hash": s2.story_hash, "value": -1})
        self.assertEqual(resp2.status_code, 200)

        s1.reload()
        s2.reload()
        self.assertEqual(s1.liked_count, 1)
        self.assertEqual(s1.dwell_n, 1)
        self.assertEqual(s2.disliked_count, 1)

        prof = MTimelessUserProfile.objects(user_id=self.archive_user.pk).first()
        self.assertEqual(prof.votes.get(s1.story_hash), 1)
        self.assertEqual(prof.votes.get(s2.story_hash), -1)

        # Clearing s1 decrements counters back to 0 without affecting s2.
        clear_resp = client.post(reverse("timeless-feedback"), {"story_hash": s1.story_hash, "value": 0})
        self.assertEqual(clear_resp.status_code, 200)
        s1.reload()
        self.assertEqual(s1.liked_count, 0)
        self.assertEqual(s1.dwell_n, 0)
        prof = MTimelessUserProfile.objects(user_id=self.archive_user.pk).first()
        self.assertNotIn(s1.story_hash, prof.votes)
        self.assertEqual(prof.votes.get(s2.story_hash), -1)

    def test_upsert_deduplicates_legacy_utf8_stored_permalink(self):
        legacy_url = "https://exampleessay.org/essays/café"
        legacy_doc = MTimelessStory(
            story_hash=f"{self.feed.pk}:cafe01",
            story_feed_id=self.feed.pk,
            story_guid=legacy_url,
            story_permalink=legacy_url,
            story_title="Legacy Cafe Essay",
            site_domain="exampleessay.org",
            site_name="Example Essay",
            flaneur_saves=10,
            saves_count=10,
            is_active=True,
        )
        legacy_doc.save()

        doc1, created1 = upsert_timeless_candidate(
            url="https://exampleessay.org/essays/café",
            title="Legacy Cafe Essay",
            flaneur_saves=25,
        )
        doc2, created2 = upsert_timeless_candidate(
            url="https://exampleessay.org/essays/caf%C3%A9",
            title="Legacy Cafe Essay",
            flaneur_saves=30,
        )
        self.assertFalse(created1)
        self.assertFalse(created2)
        self.assertEqual(doc1.story_hash, legacy_doc.story_hash)
        self.assertEqual(doc2.story_hash, legacy_doc.story_hash)
        self.assertEqual(doc2.saves_count, 30)
        self.assertEqual(MTimelessStory.objects(story_title="Legacy Cafe Essay").count(), 1)

    def test_listen_readable_story_resolves_timeless_only_essay(self):
        from apps.listen.views import _readable_story

        story = self.make_story("listen-timeless-only", title="Audio Ready Essay")
        resolved = _readable_story(self.user, story.story_hash)
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.story_hash, story.story_hash)
        self.assertEqual(resolved.story_title, "Audio Ready Essay")

    def test_crawl_outbound_links_skips_existing_essays_before_applying_limit(self):
        from apps.timeless.ingest import crawl_outbound_links

        existing1 = self.make_story("existing-target-1", title="Existing Target 1")
        existing2 = self.make_story("existing-target-2", title="Existing Target 2")
        new_url = "https://otherblog.org/essays/brand-new-discovery"

        links_html = (
            f'<p><a href="{existing1.story_permalink}">Existing First Classic Essay</a> '
            f'<a href="{existing2.story_permalink}">Existing Second Classic Essay</a> '
            f'<a href="{new_url}">Brand New Classic Essay Discovery</a> '
            f'<a href="https://badport.org:notaport/essay">Malformed Port Link</a></p>'
        )
        for idx, dom in enumerate(("seedone.org", "seedtwo.org")):
            s = MTimelessStory(
                story_hash=f"{self.feed.pk}:seed{idx}",
                story_feed_id=self.feed.pk,
                story_guid=f"https://{dom}/essays/seed-{idx}",
                story_permalink=f"https://{dom}/essays/seed-{idx}",
                story_title=f"Seed Essay {idx}",
                site_domain=dom,
                site_name=dom,
                saves_count=500 - idx,
                fetch_status="fetched",
                is_active=True,
            )
            s.story_content = links_html
            s.save()

        res = crawl_outbound_links(limit=1, min_inbound=2, seed_limit=10)
        self.assertEqual(res["created"], 1)
        created_doc = MTimelessStory.objects(story_permalink=new_url).first()
        self.assertIsNotNone(created_doc)
        self.assertEqual(created_doc.inbound_links, 2)

    def test_hydrate_feed_metadata_sanitizes_homepage_feed_titles(self):
        from apps.timeless.ingest import hydrate_feed_metadata

        synth_feed = Feed.objects.create(
            feed_address="timeless:xsssite.example",
            feed_link="https://xsssite.example/",
            feed_title="xsssite.example",
            active=True,
        )
        story = MTimelessStory(
            story_hash=f"{synth_feed.pk}:xssfeed01",
            story_feed_id=synth_feed.pk,
            story_guid="https://xsssite.example/essays/hello",
            story_permalink="https://xsssite.example/essays/hello",
            story_title="Hello World",
            site_domain="xsssite.example",
            site_name="xsssite.example",
            is_active=True,
        )
        story.save()

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.url = "https://xsssite.example/"
        fake_resp.encoding = "utf-8"
        fake_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        fake_resp.content = (
            b'<html><head><meta property="og:site_name" '
            b'content="&lt;img src=x onerror=alert(1)&gt;Clean Blog" /></head>'
            b"<body>Hello</body></html>"
        )

        with patch("apps.timeless.ingest.safe_requests_get", return_value=fake_resp):
            hydrate_feed_metadata(synth_feed, domain="xsssite.example", fetch_homepage=True)

        synth_feed.refresh_from_db()
        story.reload()
        self.assertEqual(synth_feed.feed_title, "Clean Blog")
        self.assertNotIn("<", synth_feed.feed_title)
        self.assertEqual(story.site_name, "Clean Blog")

        # Even if a legacy Feed row already contains raw markup, /timeless/stories sanitizes it on output.
        Feed.objects.filter(pk=synth_feed.pk).update(feed_title='<img src=x onerror="alert(1)">Legacy Site')
        client = Client()
        client.force_login(self.user)
        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=[story.story_hash]):
            resp = json.loads(client.get(reverse("timeless-stories"), {"sort": "top"}).content)
        feed_titles = [f["feed_title"] for f in resp.get("feeds", []) if f["id"] == synth_feed.pk]
        self.assertEqual(feed_titles, ["Legacy Site"])
        self.assertEqual(resp["stories"][0]["timeless"]["site_name"], "Legacy Site")

    def test_resolve_feed_excludes_one_subscriber_private_feeds(self):
        from apps.timeless.models import resolve_feed_for_domain

        private_one_sub = Feed.objects.create(
            feed_address="https://privateonly.example/rss?token=secret999",
            feed_link="https://privateonly.example/",
            feed_title="Private Tokenized Feed",
            active=True,
            num_subscribers=1,
            active_subscribers=1,
        )
        resolved = resolve_feed_for_domain("privateonly.example", domain_cache={})
        self.assertIsNotNone(resolved)
        self.assertNotEqual(resolved.pk, private_one_sub.pk)
        self.assertTrue(resolved.is_timeless)

        doc, created = upsert_timeless_candidate(
            url="https://privateonly.example/essays/public-essay",
            title="Public Essay on Same Domain",
            words=1200,
        )
        self.assertTrue(created)
        self.assertNotEqual(doc.story_feed_id, private_one_sub.pk)
        self.assertEqual(doc.story_feed_id, resolved.pk)

    def test_synthetic_single_feed_loader_applies_search_query(self):
        synth_feed = Feed.objects.create(
            feed_address="timeless:synthsearch.example",
            feed_link="https://synthsearch.example/",
            feed_title="Synth Search Blog",
            active=False,
        )
        for slug, title, body in (
            ("compilers", "Writing a Fast Compiler", "<p>Register allocation and SSA passes.</p>"),
            ("gardening", "Autumn Soil Preparation", "<p>Compost and raised beds.</p>"),
        ):
            s = MTimelessStory(
                story_hash=f"{synth_feed.pk}:{slug[:6]}",
                story_feed_id=synth_feed.pk,
                story_guid=f"https://synthsearch.example/{slug}",
                story_permalink=f"https://synthsearch.example/{slug}",
                story_title=title,
                site_domain="synthsearch.example",
                site_name="Synth Search Blog",
                saves_count=50,
                is_active=True,
            )
            s.story_content = body
            s.save()

        client = Client()
        client.force_login(self.user)
        hit = json.loads(
            client.get(reverse("load-single-feed", args=[synth_feed.pk]), {"query": "compiler"}).content
        )
        self.assertEqual([s["story_title"] for s in hit["stories"]], ["Writing a Fast Compiler"])

        miss = json.loads(
            client.get(reverse("load-single-feed", args=[synth_feed.pk]), {"query": "nomatchxyz"}).content
        )
        self.assertEqual(miss["stories"], [])

    def test_hydrate_feed_metadata_does_not_duplicate_one_subscriber_rss_address(self):
        from apps.timeless.ingest import hydrate_feed_metadata

        existing_one_sub = Feed.objects.create(
            feed_address="https://lowsubowner.example/feed.xml",
            feed_link="https://lowsubowner.example/",
            feed_title="Private Owner Title",
            active=True,
            num_subscribers=1,
            active_subscribers=1,
        )
        synth_feed = Feed.objects.create(
            feed_address="timeless:lowsubowner.example",
            feed_link="https://lowsubowner.example/",
            feed_title="lowsubowner.example",
            active=False,
        )
        hydrate_feed_metadata(
            synth_feed,
            domain="lowsubowner.example",
            discovered_feed_url=existing_one_sub.feed_address,
            fetch_homepage=False,
        )
        synth_feed.refresh_from_db()
        self.assertEqual(synth_feed.feed_address, "timeless:lowsubowner.example")
        self.assertNotEqual(synth_feed.feed_title, "Private Owner Title")
        self.assertEqual(Feed.objects.filter(feed_address=existing_one_sub.feed_address).count(), 1)

    def test_user_profile_get_or_create_recovers_from_concurrent_duplicate_insert(self):
        MTimelessUserProfile.ensure_indexes()
        existing = MTimelessUserProfile(user_id=self.user.pk)
        existing.save()

        first_calls = {"n": 0}

        class _RaceQS:
            def first(self_qs):
                first_calls["n"] += 1
                if first_calls["n"] == 1:
                    return None
                return existing

        # Only patch objects() so the real MTimelessUserProfile.save() hits Mongo's unique
        # index on user_id and raises NotUniqueError before get_or_create recovers.
        with patch.object(MTimelessUserProfile, "objects", return_value=_RaceQS()):
            recovered = MTimelessUserProfile.get_or_create(self.user.pk)
        self.assertIsNotNone(recovered)
        self.assertEqual(recovered.user_id, self.user.pk)
        self.assertEqual(first_calls["n"], 2)

    def test_sanitize_article_html_strips_iframe_srcdoc_scripts_and_untrusted_embeds(self):
        from apps.timeless.ingest import extract_readable_article
        from apps.timeless.models import sanitize_article_html

        raw_html = """
        <html>
          <head><title>Safe Essay Title</title></head>
          <body>
            <article>
              <p>A real long-form essay paragraph with plenty of thoughtful prose about systems engineering.</p>
              <iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ" srcdoc="&lt;script&gt;alert(1)&lt;/script&gt;" onload="alert(2)"></iframe>
              <iframe src="https://evil.example/embed" srcdoc="&lt;script&gt;alert(9)&lt;/script&gt;"></iframe>
              <img src="https://exampleessay.org/pic.png" onerror="alert(3)" />
              <a href="javascript:alert(4)">Bad link</a>
              <script>window.pwned = true;</script>
            </article>
          </body>
        </html>
        """
        cleaned = sanitize_article_html(raw_html)
        self.assertIn("https://www.youtube.com/embed/dQw4w9WgXcQ", cleaned)
        self.assertNotIn("srcdoc", cleaned.lower())
        self.assertNotIn("onload", cleaned.lower())
        self.assertNotIn("onerror", cleaned.lower())
        self.assertNotIn("javascript:", cleaned.lower())
        self.assertNotIn("evil.example", cleaned.lower())
        self.assertNotIn("window.pwned", cleaned)
        self.assertIn("thoughtful prose", cleaned)

        extracted = extract_readable_article(
            "https://exampleessay.org/essays/iframe-xss", raw_html.encode("utf-8")
        )
        self.assertNotIn("srcdoc", extracted["content"].lower())
        self.assertNotIn("onload", extracted["content"].lower())
        self.assertNotIn("onerror", extracted["content"].lower())
        self.assertNotIn("evil.example", extracted["content"].lower())

        # Legacy stored MTimelessStory with unsafe HTML is also sanitized on as_mstory() projection.
        story = self.make_story("legacy-srcdoc-essay", title="Legacy Iframe Essay")
        story.story_content = '<p>Hello</p><iframe src="https://www.youtube.com/embed/abc" srcdoc="<script>alert(1)</script>"></iframe>'
        story.save()
        projected_html = story.as_mstory().story_content_z
        import zlib

        decoded_projected = zlib.decompress(projected_html).decode("utf-8")
        self.assertIn("https://www.youtube.com/embed/abc", decoded_projected)
        self.assertNotIn("srcdoc", decoded_projected.lower())
        self.assertNotIn("<script", decoded_projected.lower())

    def test_as_mstory_skips_resanitize_when_content_sanitized_and_backfill_marks_legacy_rows(self):
        import zlib

        from apps.timeless.ingest import resanitize_legacy_stories

        legacy = self.make_story("legacy-unsanitized-essay", title="Legacy Unsanitized")
        legacy.story_content = '<p>Safe prose</p><iframe src="https://evil.example/x" srcdoc="<script>alert(1)</script>"></iframe>'
        legacy.save()
        self.assertFalse(legacy.content_sanitized)

        res = resanitize_legacy_stories(limit=50)
        self.assertGreaterEqual(res["updated"], 1)
        legacy.reload()
        self.assertTrue(legacy.content_sanitized)
        self.assertNotIn("srcdoc", legacy.story_content.lower())
        self.assertNotIn("evil.example", legacy.story_content.lower())

        with patch("apps.timeless.models.sanitize_article_html") as mock_sanitize:
            projected = legacy.as_mstory()
            mock_sanitize.assert_not_called()
        self.assertIn("Safe prose", zlib.decompress(projected.story_content_z).decode("utf-8"))

    def test_chunked_shuffle_with_non_divisor_limit_and_short_chunk_never_skips_or_stalls(self):
        # Create 25 essays with limit=10 and patched SHUFFLE_CHUNK_SIZE=24 (10 does not divide 24;
        # effective_chunk_size rounds down to 20 so chunk 0 has 20 and chunk 1 has 5).
        created = []
        for idx in range(25):
            created.append(
                self.make_story(f"shuffle-nondiv-{idx:02d}", title=f"Shuffle Essay {idx}", saves=100 - idx)
            )

        with (
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 24),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
        ):
            seen_hashes = []
            for page in range(1, 5):
                resp = self.client.get(
                    "/timeless/stories",
                    {"sort": "shuffle", "limit": 10, "page": page, "shuffle_seed": "fixed-seed"},
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                seen_hashes.extend(s["story_hash"] for s in data["stories"])
                if page < 3:
                    self.assertTrue(data["has_more"])
                    self.assertIsNotNone(data["next_scan_offset"])
                if not data["has_more"]:
                    break

        expected = {s.story_hash for s in created}
        self.assertEqual(len(seen_hashes), len(expected))
        self.assertEqual(set(seen_hashes), expected)

        # Short/stale chunk: ES returns 20 stale hashes in chunk 0 followed by real hashes in chunk 1.
        real_hashes = [s.story_hash for s in created[:5]]
        stale_hashes = [f"999999:{i:06x}" for i in range(20)]

        def _fake_query_hashes(offset=0, limit=21, **kwargs):
            corpus = stale_hashes + real_hashes
            return corpus[offset : offset + limit]

        with (
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 24),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", side_effect=_fake_query_hashes),
        ):
            # On page == 1 (including widgets), a completely stale chunk 0 hops to chunk 1 so the
            # first screen never renders blank.
            resp = self.client.get(
                "/timeless/stories",
                {"sort": "shuffle", "limit": 10, "page": 1, "shuffle_seed": "fixed-seed"},
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual({s["story_hash"] for s in data["stories"]}, set(real_hashes))
            self.assertFalse(data["has_more"])

    def test_load_read_stories_resolves_timeless_only_story_hashes_in_history_order(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.client.force_login(self.user)
        older_timeless = self.make_story("read-history-timeless-1", title="First Timeless History Essay")
        newer_timeless = self.make_story("read-history-timeless-2", title="Second Timeless History Essay")
        self.addCleanup(
            r_story.delete,
            f"RS:{self.user.pk}",
            f"lRS:{self.user.pk}",
            f"RS:{self.user.pk}:{older_timeless.story_feed_id}",
            f"RS:{self.user.pk}:{newer_timeless.story_feed_id}",
        )
        # Mark read as the user (writes into lRS:{user_id} without any MStory document).
        RUserStory.mark_story_hashes_read(self.user.pk, [older_timeless.story_hash])
        RUserStory.mark_story_hashes_read(self.user.pk, [newer_timeless.story_hash])

        resp = self.client.get("/reader/read_stories", {"page": 1, "limit": 10})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        hashes = [s["story_hash"] for s in data["stories"]]
        self.assertIn(older_timeless.story_hash, hashes)
        self.assertIn(newer_timeless.story_hash, hashes)
        self.assertLess(hashes.index(newer_timeless.story_hash), hashes.index(older_timeless.story_hash))
        feed_ids = [f["id"] for f in data["feeds"]]
        self.assertIn(older_timeless.story_feed_id, feed_ids)

    def test_find_by_story_hashes_resolves_timeless_alongside_duplicate_shared_stories(self):
        from apps.rss_feeds.models import MStory
        from apps.social.models import MSharedStory

        other_user = User.objects.create_user(
            username="timeless_share_peer", email="share_peer@example.com", password="pw"
        )
        shared_one = MSharedStory(
            user_id=self.user.pk,
            story_feed_id=self.feed.pk,
            story_guid="https://example.com/shared-dup",
            story_title="Shared Twice Story",
            story_permalink="https://example.com/shared-dup",
            story_date=datetime.datetime.utcnow(),
        )
        shared_one.save()
        shared_two = MSharedStory(
            user_id=other_user.pk,
            story_feed_id=self.feed.pk,
            story_guid="https://example.com/shared-dup",
            story_title="Shared Twice Story",
            story_permalink="https://example.com/shared-dup",
            story_date=datetime.datetime.utcnow(),
        )
        shared_two.save()
        shared_hash = shared_one.story_hash
        self.assertEqual(shared_two.story_hash, shared_hash)
        timeless_only = self.make_story("timeless-with-dup-share", title="Timeless Alongside Duplicate Share")

        resolved = MStory.find_by_story_hashes([shared_hash, timeless_only.story_hash])
        resolved_hashes = [s.story_hash for s in resolved]
        self.assertEqual(resolved_hashes.count(shared_hash), 1)
        self.assertIn(timeless_only.story_hash, resolved_hashes)

    def test_stateless_chunked_shuffle_short_chunk_does_not_repeat_across_page_numbers(self):
        created = [
            self.make_story(f"short-chunk-{idx:02d}", title=f"Short Chunk Essay {idx}", saves=200 - idx)
            for idx in range(25)
        ]
        # Chunk 0 has 15 live docs + 5 stale ES hashes; chunk 1 has the remaining 10 live docs.
        chunk0_live = [s.story_hash for s in created[:15]]
        stale = [f"888888:{i:06x}" for i in range(5)]
        chunk1_live = [s.story_hash for s in created[15:25]]
        corpus = chunk0_live + stale + chunk1_live

        def _fake_query_hashes(offset=0, limit=21, **kwargs):
            return corpus[offset : offset + limit]

        with (
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 24),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", side_effect=_fake_query_hashes),
        ):
            p1 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 1, "shuffle_seed": "s1"}
            ).json()
            p2 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 2, "shuffle_seed": "s1"}
            ).json()
            p3 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 3, "shuffle_seed": "s1"}
            ).json()

        h1 = [s["story_hash"] for s in p1["stories"]]
        h2 = [s["story_hash"] for s in p2["stories"]]
        h3 = [s["story_hash"] for s in p3["stories"]]
        self.assertEqual(len(h1), 10)
        self.assertEqual(len(h2), 5)
        self.assertEqual(len(h3), 10)
        self.assertEqual(len(h1 + h2 + h3), len(set(h1 + h2 + h3)))
        self.assertEqual(set(h1 + h2 + h3), {s.story_hash for s in created})

    def test_stateless_chunked_shuffle_chunk_shorter_than_limit_does_not_repeat_next_chunk(self):
        # Chunk size 20, limit 10: chunk 0 has only 8 live essays + 12 stale hashes; chunk 1 has 10.
        created = [
            self.make_story(f"very-short-chunk-{idx:02d}", title=f"Very Short Essay {idx}", saves=200 - idx)
            for idx in range(18)
        ]
        corpus = (
            [s.story_hash for s in created[:8]]
            + [f"777777:{i:06x}" for i in range(12)]
            + [s.story_hash for s in created[8:]]
        )

        def _fake_query_hashes(offset=0, limit=21, **kwargs):
            return corpus[offset : offset + limit]

        with (
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 24),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", side_effect=_fake_query_hashes),
        ):
            p1 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 1, "shuffle_seed": "s2"}
            ).json()
            p2 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 2, "shuffle_seed": "s2"}
            ).json()
            p3 = self.client.get(
                "/timeless/stories", {"sort": "shuffle", "limit": 10, "page": 3, "shuffle_seed": "s2"}
            ).json()

        h1 = [s["story_hash"] for s in p1["stories"]]
        h2 = [s["story_hash"] for s in p2["stories"]]
        h3 = [s["story_hash"] for s in p3["stories"]]
        self.assertEqual(len(h1), 8)
        self.assertEqual(h2, [])
        self.assertTrue(p2["has_more"])
        self.assertEqual(p2["next_scan_offset"], 20)
        self.assertEqual(len(h3), 10)
        self.assertEqual(len(h1 + h3), len(set(h1 + h3)))
        self.assertEqual(set(h1 + h3), {s.story_hash for s in created})

    def test_for_you_pagination_continues_past_search_exclude_cap(self):
        self.user.profile.is_premium = True
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)

        created = [
            self.make_story(f"overflow-excl-{idx:02d}", title=f"Overflow Excl Essay {idx}", saves=300 - idx)
            for idx in range(25)
        ]
        # Exclude 15 hashes when SEARCH_EXCLUDE_CAP is patched to 10 (5 hashes overflow the cap).
        excluded = [s.story_hash for s in created[:15]]
        expected_remaining = {s.story_hash for s in created[15:]}

        with (
            patch("apps.timeless.search.SEARCH_EXCLUDE_CAP", 10),
            patch("apps.timeless.views.SEARCH_EXCLUDE_CAP", 10),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
        ):
            resp = self.client.get(
                "/timeless/stories",
                {"sort": "for_you", "page": 2, "limit": 10, "exclude_hashes[]": excluded},
            )
        self.assertEqual(resp.status_code, 200)
        returned = {s["story_hash"] for s in resp.json()["stories"]}
        self.assertEqual(returned, expected_remaining)

    def test_sync_newsblur_evergreen_merges_existing_trending_without_starving_saved_discovery(self):
        import zlib

        from apps.rss_feeds.models import MStarredStory, MStory
        from apps.timeless.ingest import sync_newsblur_evergreen

        pub_feed = Feed.objects.create(
            feed_address="https://evergreenpub.example/rss.xml",
            feed_link="https://evergreenpub.example/",
            feed_title="Evergreen Pub",
            active=True,
            num_subscribers=25,
            active_subscribers=25,
        )
        long_body = "<p>" + ("Thoughtful long-form evergreen prose. " * 140) + "</p>"
        long_body_z = zlib.compress(long_body.encode("utf-8"))
        existing_trending = []
        for idx in range(2):
            url = f"https://evergreenpub.example/trending-{idx}"
            ms = MStory(
                story_feed_id=pub_feed.pk,
                story_guid=url,
                story_title=f"Existing Trending {idx}",
                story_permalink=url,
                story_content_z=long_body_z,
                story_date=datetime.datetime.utcnow(),
            )
            ms.save()
            existing_trending.append(ms)
            # Pre-seed in MTimelessStory so stage 1 merges (updated_count=2, created_count=0).
            upsert_timeless_candidate(
                url=url,
                title=ms.story_title,
                source="newsblur",
                newsblur_saves=3,
                words=500,
                story_date=ms.story_date,
                existing_mstory=ms,
            )

        # Stage 2 saved-story discovery has 2 brand-new essays each starred twice.
        peer = User.objects.create_user(username="evergreen_peer", email="ep@example.com", password="pw")
        new_urls = []
        for idx in range(2):
            url = f"https://evergreenpub.example/starred-new-{idx}"
            new_urls.append(url)
            ms = MStory(
                story_feed_id=pub_feed.pk,
                story_guid=url,
                story_title=f"Starred Discovery {idx}",
                story_permalink=url,
                story_content_z=long_body_z,
                story_date=datetime.datetime.utcnow(),
            )
            ms.save()
            for u in (self.user, peer):
                MStarredStory(
                    user_id=u.pk,
                    story_feed_id=pub_feed.pk,
                    story_guid=url,
                    story_hash=ms.story_hash,
                    story_title=ms.story_title,
                    story_permalink=url,
                    story_date=datetime.datetime.utcnow(),
                    starred_date=datetime.datetime.utcnow(),
                ).save()

        fake_redis = MagicMock()
        fake_redis.zrevrange.side_effect = [
            [ms.story_hash.encode("utf-8") for ms in existing_trending],
            [],
        ]
        with patch("apps.timeless.ingest.redis.Redis", return_value=fake_redis):
            res = sync_newsblur_evergreen(limit=2, min_saves=2, min_words=200)

        self.assertEqual(res["updated"], 2)
        self.assertEqual(res["created"], 2)
        for url in new_urls:
            self.assertIsNotNone(MTimelessStory.objects(story_permalink=url).first())

    def test_load_timeless_single_feed_honors_unread_read_filter_before_pagination(self):
        import redis
        from django.conf import settings

        synth_feed = Feed.objects.create(
            feed_address="timeless:unreadfilter.example",
            feed_link="https://unreadfilter.example/",
            feed_title="Unread Filter Essays",
            fetched_once=True,
        )
        essays = []
        for idx in range(4):
            doc = self.make_story(
                f"unread-single-{idx}",
                title=f"Single Feed Essay {idx}",
                domain="unreadfilter.example",
                saves=100 - idx,
            )
            doc.story_feed_id = synth_feed.pk
            doc.save()
            essays.append(doc)
        self.client.force_login(self.user)
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_key = f"RS:{self.user.pk}"
        self.addCleanup(r_story.delete, read_key)
        # Mark the top 2 highest-save essays read.
        r_story.sadd(read_key, essays[0].story_hash, essays[1].story_hash)

        resp = self.client.get(
            f"/reader/feed/{synth_feed.pk}",
            {"read_filter": "unread", "limit": 2, "page": 1},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        returned_hashes = [s["story_hash"] for s in data["stories"]]
        self.assertEqual(returned_hashes, [essays[2].story_hash, essays[3].story_hash])
        self.assertFalse(data["has_more"])

    def test_timeless_stories_preserves_starred_highlights_tags_and_notes(self):
        from apps.rss_feeds.models import MStarredStory

        story = self.make_story("starred-annotations-essay", title="Annotated Timeless Essay")
        MStarredStory(
            user_id=self.user.pk,
            story_feed_id=story.story_feed_id,
            story_guid=story.story_guid or story.story_permalink,
            story_hash=story.story_hash,
            story_title=story.story_title,
            story_permalink=story.story_permalink,
            story_date=story.story_date,
            starred_date=datetime.datetime.utcnow(),
            user_tags=["deep-work", "favorites"],
            user_notes="Re-read this every year.",
            highlights=["A remarkable sentence worth highlighting."],
        ).save()

        self.client.force_login(self.user)
        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None):
            resp = self.client.get("/timeless/stories", {"sort": "top", "limit": 10})
        self.assertEqual(resp.status_code, 200)
        matched = [s for s in resp.json()["stories"] if s["story_hash"] == story.story_hash]
        self.assertEqual(len(matched), 1)
        enriched = matched[0]
        self.assertTrue(enriched["starred"])
        self.assertEqual(enriched["user_tags"], ["deep-work", "favorites"])
        self.assertEqual(enriched["user_notes"], "Re-read this every year.")
        self.assertEqual(enriched["highlights"], ["A remarkable sentence worth highlighting."])

    def test_tag_stories_direct_reconciles_elasticsearch_for_indexed_and_deactivated_stories(self):
        from apps.timeless.enrich import tag_stories_direct

        now = datetime.datetime.utcnow()
        active_story = self.make_story("direct-tag-active", title="Direct Tag Active")
        active_story.tagged_at = None
        active_story.indexed_at = now
        active_story.save()

        rejected_story = self.make_story("direct-tag-reject", title="Direct Tag Reject")
        rejected_story.tagged_at = None
        rejected_story.indexed_at = now
        rejected_story.save()

        fake_client = MagicMock()
        good_payload = json.dumps(
            {
                "theme": "science",
                "subtopics": ["Physics"],
                "style_tags": ["Deep Dive"],
                "evergreen_score": 0.92,
                "junk_score": 0.05,
                "hook": "A clear explanation of entropy.",
            }
        )
        junk_payload = json.dumps(
            {
                "theme": "society",
                "subtopics": ["Spam"],
                "style_tags": [],
                "evergreen_score": 0.1,
                "junk_score": 0.95,
                "hook": "Promo.",
            }
        )

        def _fake_create(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            text = good_payload if "Direct Tag Active" in prompt else junk_payload
            msg = MagicMock()
            block = MagicMock()
            block.text = text
            msg.content = [block]
            msg.usage = None
            return msg

        fake_client.messages.create.side_effect = _fake_create

        with (
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True) as mock_idx,
            patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True) as mock_del,
        ):
            res = tag_stories_direct(limit=10, client=fake_client, workers=1)

        self.assertEqual(res["processed"], 2)
        active_story.reload()
        rejected_story.reload()
        self.assertTrue(active_story.is_active)
        self.assertEqual(active_story.theme, "science")
        self.assertFalse(rejected_story.is_active)
        self.assertIsNone(rejected_story.indexed_at)
        mock_idx.assert_called_once()
        self.assertEqual(mock_idx.call_args[0][0].story_hash, active_story.story_hash)
        mock_del.assert_called_once_with(rejected_story.story_hash)

    def test_hydrate_feed_metadata_leaves_promoted_rss_feed_unfetched(self):
        from apps.timeless.ingest import hydrate_feed_metadata

        synth_feed = Feed.objects.create(
            feed_address="timeless:promotefetch.example",
            feed_link="https://promotefetch.example/",
            feed_title="promotefetch.example",
            fetched_once=True,
        )
        article_html = (
            "<html><head><title>Essay — Promote Pub</title>"
            '<link rel="alternate" type="application/rss+xml" title="Promote Pub" '
            'href="https://promotefetch.example/feed.xml" />'
            "</head><body><p>Hello</p></body></html>"
        )
        res = hydrate_feed_metadata(
            synth_feed,
            domain="promotefetch.example",
            page_html=article_html,
            fetch_homepage=False,
        )
        synth_feed.refresh_from_db()
        self.assertTrue(res["promoted_rss"])
        self.assertEqual(synth_feed.feed_address, "https://promotefetch.example/feed.xml")
        self.assertFalse(synth_feed.fetched_once)

        # Opening the promoted RSS feed via load_single_feed reports not_yet_fetched=True
        # so the client triggers an automatic RSS fetch instead of showing an empty feed.
        self.client.force_login(self.user)
        resp = self.client.get(f"/reader/feed/{synth_feed.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get("not_yet_fetched"))

    def test_for_you_page_two_excludes_profile_seen_hashes_at_retrieval_time(self):
        self.user.profile.is_premium = True
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)

        created = [
            self.make_story(f"seen-refill-{idx:03d}", title=f"Seen Refill Essay {idx}", saves=500 - idx)
            for idx in range(110)
        ]
        seen_top = [s.story_hash for s in created[:100]]
        unseen_tail = {s.story_hash for s in created[100:]}
        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.seen_hashes = seen_top
        profile.save()

        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None):
            resp = self.client.get(
                "/timeless/stories",
                {
                    "sort": "for_you",
                    "page": 2,
                    "limit": 10,
                    "exclude_hashes[]": [created[0].story_hash],
                },
            )
        self.assertEqual(resp.status_code, 200)
        returned = {s["story_hash"] for s in resp.json()["stories"]}
        self.assertTrue(returned)
        self.assertTrue(returned.issubset(unseen_tail))

    def test_timeless_pipeline_reindex_clears_indexed_at_for_resumable_indexing(self):
        from django.core.management import call_command

        now = datetime.datetime.utcnow()
        stories = [self.make_story(f"reindex-resume-{i}", title=f"Reindex Essay {i}") for i in range(4)]
        for s in stories:
            s.indexed_at = now
            s.save()

        with (
            patch("apps.timeless.search.SearchTimelessStory.create_elasticsearch_mapping") as mock_map,
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True) as mock_idx,
        ):
            call_command("timeless_pipeline", "index", "--reindex", "--limit", "2")
            mock_map.assert_called_once_with(delete=True)
            self.assertEqual(mock_idx.call_count, 2)
            # Remaining 2 stories must have indexed_at cleared so the next non-reindex run finishes them.
            remaining_unindexed = MTimelessStory.objects(is_active=True, indexed_at=None).count()
            self.assertEqual(remaining_unindexed, 2)

            call_command("timeless_pipeline", "index", "--limit", "10")
            self.assertEqual(mock_idx.call_count, 4)
            self.assertEqual(MTimelessStory.objects(is_active=True, indexed_at=None).count(), 0)

    def test_unread_for_you_stateless_and_stateful_page_past_window_without_skip_or_repeat(self):
        import redis
        from django.conf import settings

        self.user.profile.is_premium = True
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_key = f"RS:{self.user.pk}"
        self.addCleanup(r_story.delete, read_key)

        stories = [
            self.make_story(f"unread-fy-{idx:03d}", title=f"Unread FY {idx}", saves=500 - idx)
            for idx in range(25)
        ]
        all_hashes = {s.story_hash for s in stories}

        with (
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            patch("apps.timeless.views.FOR_YOU_CHUNK_SIZE", 12),
        ):
            # 1) Pure stateless page=1..5 without exclude_hashes or scan_offset traverses all 25
            # unread stories across 3 windows (12 + 12 + 1) and emits next_scan_offset at boundaries.
            stateless_seen = []
            cursors = []
            for page in range(1, 6):
                resp = self.client.get(
                    "/timeless/stories",
                    {"sort": "for_you", "read_filter": "unread", "page": page, "limit": 6},
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                stateless_seen.extend(s["story_hash"] for s in data["stories"])
                cursors.append((data["has_more"], data.get("next_scan_offset")))
            self.assertEqual(len(stateless_seen), 25)
            self.assertEqual(set(stateless_seen), all_hashes)
            self.assertEqual(cursors[0], (True, 0))
            self.assertEqual(cursors[1], (True, 12))
            self.assertEqual(cursors[2], (True, 12))
            self.assertEqual(cursors[3], (True, 24))
            self.assertEqual(cursors[4], (False, None))

            # 2) Stateful client passing trailing exclude_hashes (bounded to 12) + scan_offset
            # also sees all 25 unread stories without skipping between target_count and batch_size.
            stateful_seen = []
            scan_offset = None
            for page in range(1, 7):
                params = {"sort": "for_you", "read_filter": "unread", "page": page, "limit": 6}
                if stateful_seen:
                    params["exclude_hashes[]"] = stateful_seen[-12:]
                if scan_offset is not None:
                    params["scan_offset"] = scan_offset
                resp = self.client.get("/timeless/stories", params)
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                stateful_seen.extend(s["story_hash"] for s in data["stories"])
                scan_offset = data.get("next_scan_offset")
                if not data["has_more"]:
                    break
            self.assertEqual(len(stateful_seen), 25)
            self.assertEqual(set(stateful_seen), all_hashes)

            # 3) Deep un-cursored stateless Unread + For You past STATELESS_RANK_POOL short-circuits
            # immediately without issuing search or fallback batches.
            with (
                patch("apps.timeless.views.SearchTimelessStory.query_hashes") as mock_q,
                patch("apps.timeless.views.SearchTimelessStory.mongo_fallback_query") as mock_fb,
            ):
                deep_resp = self.client.get(
                    "/timeless/stories",
                    {"sort": "for_you", "read_filter": "unread", "page": 1000, "limit": 6},
                )
            self.assertEqual(deep_resp.status_code, 200)
            self.assertEqual(deep_resp.json()["stories"], [])
            self.assertFalse(deep_resp.json()["has_more"])
            mock_q.assert_not_called()
            mock_fb.assert_not_called()

            # 4) The last un-cursored page right before max_stateless_unread_offset reports
            # has_more=False so stateless infinite scroll stops cleanly without an empty fetch,
            # while a cursor caller passing scan_offset continues past the cap.
            with patch("apps.timeless.views.STATELESS_RANK_POOL", 24):
                boundary_resp = self.client.get(
                    "/timeless/stories",
                    {"sort": "for_you", "read_filter": "unread", "page": 4, "limit": 6},
                )
                self.assertEqual(boundary_resp.status_code, 200)
                self.assertEqual(len(boundary_resp.json()["stories"]), 6)
                self.assertFalse(boundary_resp.json()["has_more"])
                self.assertIsNone(boundary_resp.json().get("next_scan_offset"))

                cursor_resp = self.client.get(
                    "/timeless/stories",
                    {
                        "sort": "for_you",
                        "read_filter": "unread",
                        "page": 5,
                        "limit": 6,
                        "scan_offset": 24,
                    },
                )
                self.assertEqual(cursor_resp.status_code, 200)
                self.assertEqual(len(cursor_resp.json()["stories"]), 1)
                self.assertFalse(cursor_resp.json()["has_more"])

    def test_poll_haiku_batches_reconciles_elasticsearch_for_already_indexed_stories(self):
        from apps.timeless.enrich import poll_haiku_batches
        from apps.timeless.models import MTimelessBatchJob

        now = datetime.datetime.utcnow()
        retagged = self.make_story("batch-retag-indexed", title="Batch Retag Indexed")
        retagged.theme = "computing"
        retagged.indexed_at = now
        retagged.save()

        deactivated = self.make_story("batch-reject-indexed", title="Batch Reject Indexed")
        deactivated.indexed_at = now
        deactivated.save()

        MTimelessBatchJob(
            batch_id="batch_reconcile_1",
            status="in_progress",
            story_hashes=[retagged.story_hash, deactivated.story_hash],
            model="claude-haiku-4-5-20251001",
        ).save()

        def _entry(story_hash, payload):
            entry = MagicMock()
            entry.custom_id = story_hash.replace(":", "_")
            entry.result = MagicMock()
            entry.result.type = "succeeded"
            block = MagicMock()
            block.text = json.dumps(payload)
            entry.result.message = MagicMock(content=[block], usage=None)
            return entry

        fake_client = MagicMock()
        fake_client.messages.batches.retrieve.return_value = MagicMock(processing_status="ended")
        fake_client.messages.batches.results.return_value = [
            _entry(
                retagged.story_hash,
                {
                    "theme": "design",
                    "subtopics": ["Typography"],
                    "style_tags": ["Craft"],
                    "evergreen_score": 0.9,
                    "junk_score": 0.05,
                    "hook": "Clear craft notes.",
                },
            ),
            _entry(
                deactivated.story_hash,
                {
                    "theme": "society",
                    "subtopics": ["Spam"],
                    "style_tags": [],
                    "evergreen_score": 0.1,
                    "junk_score": 0.95,
                    "hook": "Promo.",
                },
            ),
        ]

        with (
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True) as mock_idx,
            patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True) as mock_del,
        ):
            res = poll_haiku_batches(client=fake_client)

        self.assertEqual(res["processed"], 2)
        retagged.reload()
        deactivated.reload()
        self.assertEqual(retagged.theme, "design")
        self.assertTrue(retagged.is_active)
        self.assertFalse(deactivated.is_active)
        self.assertIsNone(deactivated.indexed_at)
        mock_idx.assert_called_once()
        self.assertEqual(mock_idx.call_args[0][0].story_hash, retagged.story_hash)
        mock_del.assert_called_once_with(deactivated.story_hash)

    def test_load_timeless_single_feed_honors_starred_read_filter(self):
        from apps.rss_feeds.models import MStarredStory

        synth_feed = Feed.objects.create(
            feed_address="timeless:starredfilter.example",
            feed_link="https://starredfilter.example/",
            feed_title="Starred Filter Essays",
            fetched_once=True,
        )
        essays = []
        for idx in range(3):
            doc = self.make_story(
                f"starred-single-{idx}",
                title=f"Starred Single Essay {idx}",
                domain="starredfilter.example",
                saves=50 - idx,
            )
            doc.story_feed_id = synth_feed.pk
            doc.save()
            essays.append(doc)

        MStarredStory(
            user_id=self.user.pk,
            story_feed_id=synth_feed.pk,
            story_guid=essays[1].story_guid or essays[1].story_permalink,
            story_hash=essays[1].story_hash,
            story_title=essays[1].story_title,
            story_permalink=essays[1].story_permalink,
            story_date=essays[1].story_date,
            starred_date=datetime.datetime.utcnow(),
        ).save()

        # Unauthenticated requests with read_filter=starred must not return unsaved essays.
        anon_resp = self.client.get(f"/reader/feed/{synth_feed.pk}", {"read_filter": "starred"})
        self.assertEqual(anon_resp.status_code, 200)
        self.assertEqual(anon_resp.json()["stories"], [])

        # Authenticated requests return only that user's saved stories in the synthetic feed.
        self.client.force_login(self.user)
        resp = self.client.get(f"/reader/feed/{synth_feed.pk}", {"read_filter": "starred"})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual([s["story_hash"] for s in data["stories"]], [essays[1].story_hash])
        self.assertTrue(data["stories"][0]["starred"])
        self.assertFalse(data["has_more"])

    def test_search_with_for_you_sort_advances_pages_instead_of_repeating_page_one(self):
        self.user.profile.is_premium = True
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)

        created = [
            self.make_story(
                f"search-fy-{idx:02d}",
                title=f"Architecture Essay {idx}",
                saves=200 - idx,
            )
            for idx in range(10)
        ]
        all_hashes = {s.story_hash for s in created}

        with (
            patch("apps.timeless.views.embed_query_text", return_value=(None, 0)),
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
        ):
            r1 = self.client.get(
                "/timeless/stories", {"sort": "for_you", "q": "Architecture", "limit": 5, "page": 1}
            )
            r2 = self.client.get(
                "/timeless/stories", {"sort": "for_you", "q": "Architecture", "limit": 5, "page": 2}
            )

        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        h1 = [s["story_hash"] for s in r1.json()["stories"]]
        h2 = [s["story_hash"] for s in r2.json()["stories"]]
        self.assertEqual(len(h1), 5)
        self.assertEqual(len(h2), 5)
        self.assertTrue(set(h1).isdisjoint(set(h2)))
        self.assertEqual(set(h1) | set(h2), all_hashes)
        self.assertTrue(r1.json()["has_more"])
        self.assertFalse(r2.json()["has_more"])

    def test_print_story_renders_timeless_only_essay_and_404s_unknown_hash(self):
        from apps.rss_feeds.models import MStarredStory

        story = self.make_story("printable-timeless", title="Printable Timeless Essay")
        story.set_sanitized_content("<p>Longform craft worth printing.</p>")
        story.save()

        resp = self.client.get("/reader/print", {"story_hash": story.story_hash})
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode("utf-8")
        self.assertIn("Printable Timeless Essay", html)
        self.assertIn("Longform craft worth printing.", html)

        # Inactive Timeless essays must not be publicly printable.
        inactive = self.make_story("inactive-printable", title="Hidden Draft")
        inactive.is_active = False
        inactive.save()
        self.assertEqual(
            self.client.get("/reader/print", {"story_hash": inactive.story_hash}).status_code, 404
        )

        # Private/starred-only stories absent from MStory must not leak via /reader/print.
        private_hash = f"{self.feed.pk}:dead01"
        MStarredStory(
            user_id=self.user.pk,
            story_feed_id=self.feed.pk,
            story_guid="private-newsletter-1",
            story_hash=private_hash,
            story_title="Private Saved Newsletter",
            story_permalink="https://private.example/newsletter-1",
            story_content="<p>Top secret private newsletter body</p>",
            story_date=datetime.datetime.utcnow(),
            starred_date=datetime.datetime.utcnow(),
        ).save()
        self.assertEqual(self.client.get("/reader/print", {"story_hash": private_hash}).status_code, 404)

        missing = self.client.get("/reader/print", {"story_hash": "invalid-hash"})
        self.assertEqual(missing.status_code, 404)

    def test_unread_shuffle_advances_past_window_with_bounded_exclusions_and_stateless_pages(self):
        import redis
        from django.conf import settings

        self.client.force_login(self.user)
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_key = f"RS:{self.user.pk}"
        self.addCleanup(r_story.delete, read_key)

        stories = [
            self.make_story(f"unread-shuf-{idx:03d}", title=f"Unread Shuffle {idx}", saves=400 - idx)
            for idx in range(25)
        ]
        all_hashes = {s.story_hash for s in stories}

        with (
            patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None),
            patch("apps.timeless.views.SHUFFLE_CHUNK_SIZE", 12),
        ):
            # Stateful client with bounded 12-hash trailing exclusions + scan_offset sees all 25
            # unread stories across 3 windows without repeating or stalling.
            seen = []
            scan_offset = None
            for page in range(1, 7):
                params = {
                    "sort": "shuffle",
                    "read_filter": "unread",
                    "page": page,
                    "limit": 6,
                    "shuffle_seed": "seed42",
                }
                if seen:
                    params["exclude_hashes[]"] = seen[-12:]
                if scan_offset is not None:
                    params["scan_offset"] = scan_offset
                resp = self.client.get("/timeless/stories", params)
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                seen.extend(s["story_hash"] for s in data["stories"])
                scan_offset = data.get("next_scan_offset")
                if not data["has_more"]:
                    break
            self.assertEqual(len(seen), 25)
            self.assertEqual(set(seen), all_hashes)

    def test_submit_haiku_batch_atomically_reserves_stories_and_releases_on_failure_or_completion(self):
        from apps.timeless.enrich import poll_haiku_batches, submit_haiku_batch

        stories = []
        for idx in range(4):
            doc = self.make_story(f"claim-batch-{idx}", title=f"Claim Essay {idx}", saves=100 - idx)
            doc.tagged_at = None
            doc.save()
            stories.append(doc)

        fake_client = MagicMock()
        fake_client.messages.batches.create.side_effect = [
            MagicMock(id="batch_claim_1"),
            RuntimeError("Anthropic 503"),
            MagicMock(id="batch_claim_2"),
        ]

        # 1) First bounded submission claims top 2 stories.
        job1 = submit_haiku_batch(limit=2, client=fake_client)
        self.assertEqual(job1.batch_id, "batch_claim_1")
        self.assertEqual(job1.story_hashes, [stories[0].story_hash, stories[1].story_hash])

        # 2) Failing second submission attempts stories[2..3] and releases their claims on error.
        with self.assertRaises(RuntimeError):
            submit_haiku_batch(limit=2, client=fake_client)
        stories[2].reload()
        stories[3].reload()
        self.assertIsNone(stories[2].tagging_batch_id)
        self.assertIsNone(stories[3].tagging_batch_id)

        # 3) Retry claims stories[2..3] — still never re-submitting stories[0..1] in job1.
        job2 = submit_haiku_batch(limit=2, client=fake_client)
        self.assertEqual(job2.batch_id, "batch_claim_2")
        self.assertEqual(job2.story_hashes, [stories[2].story_hash, stories[3].story_hash])

        # 4) Completing job1 with a failed entry releases that story's claim for future retries.
        fake_poll_client = MagicMock()
        fake_poll_client.messages.batches.retrieve.side_effect = [
            MagicMock(processing_status="ended"),
            MagicMock(processing_status="in_progress"),
        ]
        failed_entry = MagicMock()
        failed_entry.custom_id = stories[0].story_hash.replace(":", "_")
        failed_entry.result = MagicMock(type="errored")
        fake_poll_client.messages.batches.results.return_value = [failed_entry]
        poll_haiku_batches(client=fake_poll_client)
        stories[0].reload()
        stories[1].reload()
        self.assertIsNone(stories[0].tagging_batch_id)
        self.assertIsNone(stories[1].tagging_batch_id)

    def test_merge_feeds_migrates_timeless_stories_profiles_and_search_index(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory
        from apps.rss_feeds.models import MStarredStory, merge_feeds

        orig_feed = Feed.objects.create(
            feed_address="https://mergepub.example/rss.xml",
            feed_link="https://mergepub.example/",
            feed_title="Merge Pub Canonical",
            fetched_once=True,
        )
        dupe_feed = Feed.objects.create(
            feed_address="https://mergepub.example/feed.xml",
            feed_link="https://mergepub.example/",
            feed_title="Merge Pub Duplicate",
            fetched_once=True,
        )
        essay = self.make_story("merge-essay-1", title="Merged Feed Essay", domain="mergepub.example")
        essay.story_feed_id = dupe_feed.pk
        essay.story_guid = "https://mergepub.example/merge-essay-1"
        essay.story_hash = f"{dupe_feed.pk}:11aa22"
        essay.indexed_at = datetime.datetime.utcnow()
        essay.save()
        old_hash = essay.story_hash

        MStarredStory(
            user_id=self.user.pk,
            story_feed_id=dupe_feed.pk,
            story_guid=essay.story_guid,
            story_hash=old_hash,
            story_title=essay.story_title,
            story_permalink=essay.story_permalink,
            story_date=essay.story_date,
            starred_date=datetime.datetime.utcnow(),
            user_notes="Keep after feed merge",
        ).save()

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(old_hash, 1)
        profile.seen_hashes = [old_hash]
        profile.recent_trace = [{"story_hash": old_hash, "r": 0.8}]
        profile.save()

        # Unsubscribed reader marks the Timeless essay read in Redis (RS + lRS) before merge.
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}")
        self.addCleanup(r_story.delete, f"lRS:{self.user.pk}")
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}:{dupe_feed.pk}")
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}:{orig_feed.pk}")
        RUserStory.mark_story_hashes_read(self.user.pk, [old_hash])

        # Second unsubscribed Timeless reader votes via the real /timeless/feedback HTTP endpoint
        # without opening the essay (so seen_hashes stays empty and voted_hashes/recent_trace must
        # be populated by the view itself).
        self.client.force_login(self.archive_user)
        vote_resp = self.client.post("/timeless/feedback", {"story_hash": old_hash, "value": -1})
        self.assertEqual(vote_resp.status_code, 200)
        vote_reader_profile = MTimelessUserProfile.objects(user_id=self.archive_user.pk).first()
        self.assertIn(old_hash, vote_reader_profile.voted_hashes)
        self.assertEqual(vote_reader_profile.seen_hashes, [])
        self.assertEqual(vote_reader_profile.recent_trace[-1]["story_hash"], old_hash)
        self.addCleanup(r_story.delete, f"RS:{self.archive_user.pk}")
        self.addCleanup(r_story.delete, f"lRS:{self.archive_user.pk}")
        self.addCleanup(r_story.delete, f"RS:{self.archive_user.pk}:{dupe_feed.pk}")
        self.addCleanup(r_story.delete, f"RS:{self.archive_user.pk}:{orig_feed.pk}")
        RUserStory.mark_story_hashes_read(self.archive_user.pk, [old_hash])

        # Also verify clearing a vote via /timeless/feedback removes it from voted_hashes.
        other_essay = self.make_story("other-essay", title="Other Essay", domain="mergepub.example")
        other_essay.story_feed_id = orig_feed.pk
        other_essay.story_hash = f"{orig_feed.pk}:cc1122"
        other_essay.save()
        self.assertEqual(
            self.client.post(
                "/timeless/feedback", {"story_hash": other_essay.story_hash, "value": 1}
            ).status_code,
            200,
        )
        vote_reader_profile.reload()
        self.assertIn(other_essay.story_hash, vote_reader_profile.voted_hashes)
        self.assertEqual(
            self.client.post(
                "/timeless/feedback", {"story_hash": other_essay.story_hash, "value": 0}
            ).status_code,
            200,
        )
        vote_reader_profile.reload()
        self.assertNotIn(other_essay.story_hash, vote_reader_profile.voted_hashes)

        # Third unsubscribed Timeless reader marked the essay read from the list view without
        # telemetry or votes (old_hash exists ONLY in RS:<uid>/lRS:<uid>).
        list_only_user = User.objects.create_user(
            username="timeless_list_reader", email="tl_list@example.com", password="pw"
        )
        self.addCleanup(list_only_user.delete)
        list_only_profile = MTimelessUserProfile.get_or_create(list_only_user.pk)
        list_only_profile.seen_hashes = []
        list_only_profile.votes = {}
        list_only_profile.voted_hashes = []
        list_only_profile.recent_trace = []
        list_only_profile.save()
        self.addCleanup(list_only_profile.delete)
        self.addCleanup(r_story.delete, f"RS:{list_only_user.pk}")
        self.addCleanup(r_story.delete, f"lRS:{list_only_user.pk}")
        self.addCleanup(r_story.delete, f"RS:{list_only_user.pk}:{dupe_feed.pk}")
        self.addCleanup(r_story.delete, f"RS:{list_only_user.pk}:{orig_feed.pk}")
        RUserStory.mark_story_hashes_read(list_only_user.pk, [old_hash])

        from apps.timeless.tasks import MigrateTimelessMergeReadState

        with (
            patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True) as mock_del,
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True) as mock_idx,
            patch("apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async") as mock_sweep_async,
        ):
            merge_feeds(orig_feed.pk, dupe_feed.pk, force=True)

        essay.reload()
        self.assertEqual(essay.story_feed_id, orig_feed.pk)
        self.assertTrue(essay.story_hash.startswith(f"{orig_feed.pk}:"))
        self.assertNotEqual(essay.story_hash, old_hash)
        mock_del.assert_called_once_with(old_hash)
        mock_idx.assert_called_once()
        self.assertEqual(mock_idx.call_args[0][0].story_hash, essay.story_hash)

        # Saved story and Timeless profile hash references both match the migrated story_hash.
        starred = MStarredStory.objects(user_id=self.user.pk, story_hash=essay.story_hash).first()
        self.assertIsNotNone(starred)
        self.assertEqual(starred.user_notes, "Keep after feed merge")

        profile.reload()
        self.assertEqual(profile.votes.get(essay.story_hash), 1)
        self.assertNotIn(old_hash, profile.votes)
        self.assertEqual(profile.voted_hashes, [essay.story_hash])
        self.assertEqual(profile.seen_hashes, [essay.story_hash])
        self.assertEqual(profile.recent_trace[0]["story_hash"], essay.story_hash)

        vote_reader_profile.reload()
        self.assertEqual(vote_reader_profile.votes.get(essay.story_hash), -1)
        self.assertEqual(vote_reader_profile.voted_hashes, [essay.story_hash])
        self.assertEqual(vote_reader_profile.recent_trace[0]["story_hash"], essay.story_hash)
        self.assertNotIn(old_hash, [ev.get("story_hash") for ev in vote_reader_profile.recent_trace])

        # Merge-scoped readers (telemetry + feedback vote) migrated synchronously under lock,
        # while the unrelated list-view-only reader was NOT swept synchronously under lock.
        for uid in (self.user.pk, self.archive_user.pk):
            self.assertTrue(r_story.sismember(f"RS:{uid}", essay.story_hash))
            self.assertTrue(r_story.sismember(f"RS:{uid}:{orig_feed.pk}", essay.story_hash))
            lrs_entries = r_story.lrange(f"lRS:{uid}", 0, -1)
            self.assertIn(essay.story_hash, lrs_entries)
            self.assertNotIn(old_hash, lrs_entries)
        self.assertFalse(r_story.sismember(f"RS:{list_only_user.pk}", essay.story_hash))

        # The post-merge Celery task was queued with already-migrated users excluded; running it
        # outside the merge lock migrates the list-view-only reader via covered-index scan.
        mock_sweep_async.assert_called_once()
        sweep_kwargs = mock_sweep_async.call_args.kwargs["kwargs"]
        self.assertIn(self.user.pk, sweep_kwargs["exclude_user_ids"])
        self.assertIn(self.archive_user.pk, sweep_kwargs["exclude_user_ids"])
        MigrateTimelessMergeReadState(**sweep_kwargs)
        self.assertTrue(r_story.sismember(f"RS:{list_only_user.pk}", essay.story_hash))
        self.assertTrue(r_story.sismember(f"RS:{list_only_user.pk}:{orig_feed.pk}", essay.story_hash))
        list_lrs = r_story.lrange(f"lRS:{list_only_user.pk}", 0, -1)
        self.assertIn(essay.story_hash, list_lrs)
        self.assertNotIn(old_hash, list_lrs)

        self.client.force_login(self.user)
        read_resp = self.client.get("/reader/read_stories")
        self.assertEqual(read_resp.status_code, 200)
        self.assertIn(essay.story_hash, [s["story_hash"] for s in read_resp.json()["stories"]])

    def test_fetch_story_content_replaces_provisional_backlink_title(self):
        from apps.timeless.ingest import fetch_story_content

        body_words = " ".join(["craft"] * 240)
        html = (
            "<html><head><meta property='og:title' content='The Craft of Writing'>"
            "<title>The Craft of Writing</title></head>"
            f"<body><article><h1>The Craft of Writing</h1><p>{body_words}</p></article></body></html>"
        ).encode("utf-8")

        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.content = html
        fake_resp.encoding = "utf-8"
        fake_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        fake_resp.url = "https://craft.example/essay"

        backlink_story = self.make_story(
            "craft-backlink",
            title="as I wrote here",
            domain="craft.example",
        )
        backlink_story.source = "backlink"
        backlink_story.fetch_status = "pending"
        backlink_story.save()
        flaneur_story = self.make_story(
            "craft-curated",
            title="Curated Flaneur Title",
            domain="craft.example",
        )
        flaneur_story.source = "flaneur"
        flaneur_story.fetch_status = "pending"
        flaneur_story.save()

        with patch("apps.timeless.ingest.safe_requests_get", return_value=fake_resp):
            self.assertEqual(fetch_story_content(backlink_story), "fetched")
            self.assertEqual(fetch_story_content(flaneur_story), "fetched")

        backlink_story.reload()
        flaneur_story.reload()
        self.assertEqual(backlink_story.story_title, "The Craft of Writing")
        self.assertEqual(flaneur_story.story_title, "Curated Flaneur Title")

    def test_backfill_rss_title_fallback_does_not_leak_across_publishers(self):
        from apps.timeless.dates import backfill_timeless_dates

        feed_a = Feed.objects.create(
            feed_address="https://puba.example/feed.xml",
            feed_link="https://puba.example/",
            feed_title="Publisher A",
            fetched_once=True,
        )
        feed_b = Feed.objects.create(
            feed_address="https://pubb.example/feed.xml",
            feed_link="https://pubb.example/",
            feed_title="Publisher B",
            fetched_once=True,
        )
        now = datetime.datetime.utcnow()
        essay_a = self.make_story(
            "meaning-of-life-a", title="The Meaning of Life", domain="puba.example", saves=100
        )
        essay_a.story_feed_id = feed_a.pk
        essay_a.story_date = now
        essay_a.save()

        essay_b = self.make_story(
            "meaning-of-life-b", title="The Meaning of Life", domain="pubb.example", saves=90
        )
        essay_b.story_feed_id = feed_b.pk
        essay_b.story_date = now
        essay_b.save()

        rss_a = b'<?xml version="1.0"?><rss><channel><title>A</title></channel></rss>'
        rss_b = (
            b'<?xml version="1.0"?><rss><channel><title>B</title>'
            b"<item><title>The Meaning of Life</title>"
            b"<link>https://pubb.example/renamed-slug</link>"
            b"<pubDate>Mon, 15 May 2017 12:00:00 GMT</pubDate></item>"
            b"</channel></rss>"
        )

        def _fake_get(url, **kwargs):
            resp = MagicMock()
            if url == "https://puba.example/feed.xml":
                resp.status_code = 200
                resp.content = rss_a
                resp.headers = {"Content-Type": "application/rss+xml"}
                resp.url = url
                return resp
            if url == "https://pubb.example/feed.xml":
                resp.status_code = 200
                resp.content = rss_b
                resp.headers = {"Content-Type": "application/rss+xml"}
                resp.url = url
                return resp
            resp.status_code = 404
            resp.content = b""
            resp.headers = {}
            resp.url = url
            return resp

        with (
            patch("apps.timeless.dates.safe_requests_get", side_effect=_fake_get),
            patch("apps.timeless.dates.fetch_sitemap_dates", return_value={}),
        ):
            res = backfill_timeless_dates(
                since=now - datetime.timedelta(days=1),
                limit=10,
                workers=2,
                use_haiku=False,
                use_wayback=False,
                dry_run=False,
            )

        essay_a.reload()
        essay_b.reload()
        # Publisher B matched its own feed by normalized title; Publisher A must NOT inherit B's date.
        self.assertEqual(res["updated"], 1)
        self.assertEqual(essay_b.story_date.year, 2017)
        self.assertEqual(essay_b.story_date.month, 5)
        self.assertEqual(essay_a.story_date.year, now.year)

    def test_read_stories_with_date_filter_includes_timeless_only_stories(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory

        self.user.profile.is_premium = True
        self.user.profile.is_archive = True
        self.user.profile.save()
        self.client.force_login(self.user)

        in_range = self.make_story("read-date-in", title="In Range Timeless Essay")
        in_range.story_date = datetime.datetime(2025, 6, 15, 12, 0, 0)
        in_range.save()

        out_of_range = self.make_story("read-date-out", title="Old Timeless Essay")
        out_of_range.story_date = datetime.datetime(2020, 1, 10, 12, 0, 0)
        out_of_range.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}")
        self.addCleanup(r_story.delete, f"lRS:{self.user.pk}")
        self.addCleanup(r_story.delete, f"zT:RS:{self.user.pk}")
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}:{in_range.story_feed_id}")
        self.addCleanup(r_story.delete, f"RS:{self.user.pk}:{out_of_range.story_feed_id}")

        RUserStory.mark_story_hashes_read(self.user.pk, [out_of_range.story_hash, in_range.story_hash])

        resp = self.client.get(
            "/reader/read_stories",
            {"date_filter_start": "2025-06-01", "date_filter_end": "2025-06-30"},
        )
        self.assertEqual(resp.status_code, 200)
        returned_hashes = [s["story_hash"] for s in resp.json()["stories"]]
        self.assertEqual(returned_hashes, [in_range.story_hash])

    def test_hydrate_feed_promotion_persists_identity_hash_and_allows_domain_re_resolve(self):
        from apps.timeless.ingest import hydrate_feed_metadata
        from apps.timeless.models import resolve_feed_for_domain

        domain = "solopub-promo.example"
        synth = resolve_feed_for_domain(domain, site_name="Solo Pub")
        self.assertIsNotNone(synth)
        self.assertEqual(synth.feed_address, f"timeless:{domain}")
        self.assertEqual(synth.num_subscribers, 0)

        rss_url = f"https://{domain}/rss.xml"
        res = hydrate_feed_metadata(
            synth,
            domain=domain,
            site_name="Solo Pub",
            discovered_feed_url=rss_url,
            fetch_homepage=False,
        )
        self.assertTrue(res["promoted_rss"])

        synth.refresh_from_db()
        expected_hash = Feed.generate_hash_address_and_link(rss_url, synth.feed_link or "")
        self.assertEqual(synth.feed_address, rss_url)
        self.assertEqual(synth.hash_address_and_link, expected_hash)

        # Re-resolving the same domain when the promoted feed still has <=1 subscriber must NOT
        # collide with a stale timeless:<domain> identity hash.
        next_feed = resolve_feed_for_domain(domain, site_name="Solo Pub")
        self.assertIsNotNone(next_feed)
        self.assertNotEqual(next_feed.pk, synth.pk)
        self.assertEqual(next_feed.feed_address, f"timeless:{domain}")

    def test_fetch_story_content_retries_transient_failures_with_backoff(self):
        import requests

        from apps.timeless.ingest import (
            MAX_TRANSIENT_FETCH_ATTEMPTS,
            fetch_pending_stories,
            fetch_story_content,
        )

        body_words = " ".join(["enduring"] * 240)
        ok_resp = MagicMock()
        ok_resp.status_code = 200
        ok_resp.content = (
            f"<html><head><title>Recovered Essay</title></head>"
            f"<body><article><h1>Recovered Essay</h1><p>{body_words}</p></article></body></html>"
        ).encode("utf-8")
        ok_resp.encoding = "utf-8"
        ok_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        ok_resp.url = "https://transient.example/essays/flaky"

        flaky = self.make_story("flaky", title="Flaky", domain="transient.example")
        flaky.fetch_status = "pending"
        flaky.save()

        # 1. Transient timeout keeps story pending with a future retry_after backoff.
        with patch("apps.timeless.ingest.safe_requests_get", side_effect=requests.Timeout("timed out")):
            self.assertEqual(fetch_story_content(flaky), "retry")
        flaky.reload()
        self.assertEqual(flaky.fetch_status, "pending")
        self.assertEqual(flaky.fetch_attempts, 1)
        self.assertIsNotNone(flaky.fetch_retry_after)
        self.assertGreater(flaky.fetch_retry_after, datetime.datetime.utcnow())

        # 2. While backed off, fetch_pending_stories() skips it.
        with patch("apps.timeless.ingest.safe_requests_get") as mock_get:
            self.assertEqual(fetch_pending_stories(limit=10, workers=1), {})
            mock_get.assert_not_called()

        # 3. Once retry_after passes, fetch_pending_stories() retries and succeeds on recovery.
        flaky.fetch_retry_after = datetime.datetime.utcnow() - datetime.timedelta(seconds=5)
        flaky.save()
        with patch("apps.timeless.ingest.safe_requests_get", return_value=ok_resp):
            counts = fetch_pending_stories(limit=10, workers=1)
        self.assertEqual(counts.get("fetched"), 1)
        flaky.reload()
        self.assertEqual(flaky.fetch_status, "fetched")
        self.assertIsNone(flaky.fetch_retry_after)

        # 4. Repeated transient 503s exhaust retries at MAX_TRANSIENT_FETCH_ATTEMPTS -> failed.
        always_503 = self.make_story("always-503", title="Down", domain="transient.example")
        always_503.fetch_status = "pending"
        always_503.save()
        resp_503 = MagicMock()
        resp_503.status_code = 503
        resp_503.content = b"Service Unavailable"
        resp_503.headers = {}
        resp_503.url = always_503.story_permalink
        with patch("apps.timeless.ingest.safe_requests_get", return_value=resp_503):
            for _ in range(MAX_TRANSIENT_FETCH_ATTEMPTS - 1):
                self.assertEqual(fetch_story_content(always_503), "retry")
            self.assertEqual(fetch_story_content(always_503), "failed")
        always_503.reload()
        self.assertEqual(always_503.fetch_status, "failed")
        self.assertFalse(always_503.is_active)

        # 5. Permanent 404 still marks failed on attempt 1 without backoff retries.
        gone = self.make_story("gone-404", title="Gone", domain="transient.example")
        gone.fetch_status = "pending"
        gone.save()
        resp_404 = MagicMock()
        resp_404.status_code = 404
        resp_404.content = b"Not Found"
        resp_404.headers = {}
        resp_404.url = gone.story_permalink
        with patch("apps.timeless.ingest.safe_requests_get", return_value=resp_404):
            self.assertEqual(fetch_story_content(gone), "failed")
        gone.reload()
        self.assertEqual(gone.fetch_status, "failed")
        self.assertIsNone(gone.fetch_retry_after)

    def test_post_merge_user_id_sweep_query_is_covered_index_scan(self):
        MTimelessUserProfile.get_or_create(self.user.pk)
        MTimelessUserProfile.ensure_indexes()
        coll = MTimelessUserProfile._get_collection()
        plan = coll.find({"user_id": {"$gt": 0}}, {"user_id": 1, "_id": 0}).hint([("user_id", 1)]).explain()
        stats = plan.get("executionStats") or {}
        self.assertEqual(stats.get("totalDocsExamined"), 0)
        winning = (plan.get("queryPlanner") or {}).get("winningPlan") or {}
        self.assertIn("IXSCAN", str(winning))

    def test_overlapping_telemetry_and_feedback_preserve_both_updates_atomically(self):
        from apps.timeless.ranker import update_taste_z

        s1 = self.make_story("overlap-1", title="Overlap Essay 1", taste_seed=1)
        s2 = self.make_story("overlap-2", title="Overlap Essay 2", taste_seed=2)
        self.client.force_login(self.user)

        # Simulate save_timeless_feedback() completing on s2 right after record_timeless_telemetry()
        # reads its initial snapshot for s1 and right before its CAS taste_z update commits.
        coll = MTimelessUserProfile._get_collection()
        real_find_one = coll.find_one
        interleaved = {"done": False}

        def _interleaving_find_one(filt, proj=None, *args, **kwargs):
            res = real_find_one(filt, proj, *args, **kwargs)
            if not interleaved["done"] and proj == {"taste_z": 1}:
                interleaved["done"] = True
                # Concurrent feedback vote arrives mid-telemetry and modifies votes, voted_hashes,
                # recent_trace, AND taste_z before telemetry's CAS update_one executes.
                fb_resp = self.client.post("/timeless/feedback", {"story_hash": s2.story_hash, "value": 1})
                self.assertEqual(fb_resp.status_code, 200)
            return res

        with patch.object(coll, "find_one", side_effect=_interleaving_find_one):
            telem_resp = self.client.post(
                "/timeless/telemetry",
                {
                    "story_hash": s1.story_hash,
                    "dwell_ms": 95000,
                    "read_ms": 95000,
                    "depth": 0.9,
                    "opened": "true",
                },
            )
        self.assertEqual(telem_resp.status_code, 200)
        self.assertTrue(interleaved["done"])

        profile = MTimelessUserProfile.objects(user_id=self.user.pk).first()
        # Feedback vote and voted_hashes were NOT clobbered by telemetry.
        self.assertEqual(profile.votes.get(s2.story_hash), 1)
        self.assertIn(s2.story_hash, profile.voted_hashes)
        # Both telemetry and feedback events exist in recent_trace, and s1 is in seen_hashes.
        trace_hashes = [ev.get("story_hash") for ev in profile.recent_trace]
        self.assertIn(s1.story_hash, trace_hashes)
        self.assertIn(s2.story_hash, trace_hashes)
        self.assertIn(s1.story_hash, profile.seen_hashes)
        # taste_z CAS retried on the conflict and composed BOTH s2's vote and s1's telemetry!
        from apps.timeless.ranker import decode_z
        from apps.timeless.views import _telemetry_taste_weight

        y_last = telem_resp.json()["signal"]
        telem_weight = _telemetry_taste_weight(y_last)
        vote_only_z = update_taste_z("", s2.taste_z, 0.8)
        telemetry_only_z = update_taste_z("", s1.taste_z, telem_weight)
        expected_composed_z = update_taste_z(vote_only_z, s1.taste_z, telem_weight)
        self.assertTrue(profile.taste_z)
        self.assertNotEqual(profile.taste_z, vote_only_z)
        self.assertNotEqual(profile.taste_z, telemetry_only_z)
        actual_vec = decode_z(profile.taste_z)
        expected_vec = decode_z(expected_composed_z)
        self.assertIsNotNone(actual_vec)
        self.assertIsNotNone(expected_vec)
        self.assertGreater(float(actual_vec.dot(expected_vec)), 0.999)

    def test_overlapping_interest_toggles_preserve_both_pills(self):
        self.client.force_login(self.archive_user)
        coll = MTimelessUserProfile._get_collection()
        real_find_one = coll.find_one
        interleaved = {"done": False}

        def _interleaving_find_one(filt, proj=None, *args, **kwargs):
            res = real_find_one(filt, proj, *args, **kwargs)
            if not interleaved["done"] and proj and "boosted_themes" in proj:
                interleaved["done"] = True
                # Second rapid pill tap completes while the first tap holds the earlier snapshot.
                resp2 = self.client.post(
                    "/timeless/interests",
                    {"label": "Typography", "mode": "boost", "action": "toggle"},
                )
                self.assertEqual(resp2.status_code, 200)
            return res

        with (
            patch("apps.timeless.views.embed_label_to_z", return_value=""),
            patch.object(coll, "find_one", side_effect=_interleaving_find_one),
        ):
            resp1 = self.client.post(
                "/timeless/interests",
                {"label": "Architecture", "mode": "boost", "action": "toggle"},
            )
        self.assertEqual(resp1.status_code, 200)
        self.assertTrue(interleaved["done"])

        profile = MTimelessUserProfile.objects(user_id=self.archive_user.pk).first()
        self.assertIn("Typography", profile.boosted_themes)
        self.assertIn("Architecture", profile.boosted_themes)

    def test_update_timeless_interests_reports_error_when_cas_retries_exhausted(self):
        self.client.force_login(self.archive_user)
        coll = MTimelessUserProfile._get_collection()
        miss = MagicMock(matched_count=0)
        with (
            patch("apps.timeless.views.embed_label_to_z", return_value=""),
            patch.object(coll, "update_one", return_value=miss) as mock_update,
        ):
            resp = self.client.post(
                "/timeless/interests",
                {"label": "Contended", "mode": "boost", "action": "toggle"},
            )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["code"], -1)
        self.assertEqual(mock_update.call_count, 5)

    def test_resolve_feed_for_domain_isolates_path_hosted_publishers(self):
        from apps.timeless.models import resolve_feed_for_domain

        alice_feed = Feed.objects.create(
            feed_address="https://medium.com/feed/@alice_pub",
            feed_link="https://medium.com/@alice_pub",
            feed_title="Alice on Medium",
            num_subscribers=250,
            active_subscribers=200,
            fetched_once=True,
        )
        bob_feed = Feed.objects.create(
            feed_address="https://medium.com/feed/@bob_pub",
            feed_link="https://medium.com/@bob_pub",
            feed_title="Bob on Medium",
            num_subscribers=15,
            active_subscribers=12,
            fetched_once=True,
        )

        domain_cache = {}
        # Alice matches Alice's feed; Bob matches Bob's feed (NOT higher-subscriber Alice);
        # Carol (no existing Medium feed) gets a Carol-scoped synthetic feed, NOT Alice's feed.
        resolved_alice = resolve_feed_for_domain(
            "medium.com",
            story_url="https://medium.com/@alice_pub/some-essay-1",
            domain_cache=domain_cache,
        )
        resolved_bob = resolve_feed_for_domain(
            "medium.com",
            story_url="https://medium.com/@bob_pub/bobs-essay-2",
            domain_cache=domain_cache,
        )
        resolved_carol = resolve_feed_for_domain(
            "medium.com",
            story_url="https://medium.com/@carol_pub/carols-essay-3",
            domain_cache=domain_cache,
        )
        self.assertEqual(resolved_alice.pk, alice_feed.pk)
        self.assertEqual(resolved_bob.pk, bob_feed.pk)
        self.assertNotIn(resolved_carol.pk, (alice_feed.pk, bob_feed.pk))
        self.assertEqual(resolved_carol.feed_address, "timeless:medium.com/@carol_pub")
        self.assertEqual(resolved_carol.feed_link, "https://medium.com/@carol_pub")

    def test_hydrate_does_not_promote_shared_synthetic_feed_for_path_hosted_shortlink(self):
        from apps.timeless.ingest import hydrate_feed_metadata
        from apps.timeless.models import resolve_feed_for_domain

        # Medium /p/<id> shortlink has no author path segment and falls back to timeless:medium.com.
        shared_feed = resolve_feed_for_domain(
            "medium.com",
            story_url="https://medium.com/p/abc123def456",
            domain_cache={},
        )
        self.assertEqual(shared_feed.feed_address, "timeless:medium.com")

        res = hydrate_feed_metadata(
            shared_feed,
            domain="medium.com",
            site_name="Author One",
            discovered_feed_url="https://medium.com/feed/@author_one",
            fetch_homepage=False,
        )
        self.assertFalse(res["promoted_rss"])
        shared_feed.refresh_from_db()
        self.assertEqual(shared_feed.feed_address, "timeless:medium.com")

    def test_upsert_timeless_candidate_preserves_encoded_slash_distinction(self):
        from apps.timeless.ingest import upsert_timeless_candidate

        doc_slash, created1 = upsert_timeless_candidate(
            url="https://slashes.example/essays/a/b",
            title="Nested Path Essay",
            flaneur_saves=10,
        )
        doc_encoded, created2 = upsert_timeless_candidate(
            url="https://slashes.example/essays/a%2Fb",
            title="Encoded Slash Essay",
            flaneur_saves=25,
        )
        self.assertTrue(created1)
        self.assertTrue(created2)
        self.assertNotEqual(doc_slash.story_hash, doc_encoded.story_hash)
        self.assertEqual(doc_slash.story_title, "Nested Path Essay")
        self.assertEqual(doc_encoded.story_title, "Encoded Slash Essay")
        self.assertEqual(doc_slash.flaneur_saves, 10)
        self.assertEqual(doc_encoded.flaneur_saves, 25)

    def test_timeless_read_state_survives_subscription_trim_and_clears_on_unread(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory, UserSubscription
        from apps.timeless.models import TIMELESS_READ_KEY_PREFIX, filter_unread_story_hashes

        pub_feed = Feed.objects.create(
            feed_address="https://subtrim.example/rss.xml",
            feed_link="https://subtrim.example/",
            feed_title="Sub Trim Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        sub = UserSubscription.objects.create(user=self.user, feed=pub_feed)
        essay = self.make_story("timeless-only-sub", title="Timeless Only Essay", domain="subtrim.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_hash = f"{pub_feed.pk}:dd3344"
        essay.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"lRS:{self.user.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}",
            f"F:{pub_feed.pk}",
        ):
            self.addCleanup(r_story.delete, key)

        # Reader marks the Timeless essay read; essay is absent from F:<pub_feed.pk>.
        RUserStory.mark_story_hashes_read(self.user.pk, [essay.story_hash])
        self.assertEqual(filter_unread_story_hashes(self.user.pk, [essay.story_hash]), [])

        # Subscription recount trims RS:<uid>:<feed> and RS:<uid> against F:<pub_feed.pk>.
        sub.trim_read_stories(r=r_story)
        self.assertFalse(r_story.sismember(f"RS:{self.user.pk}", essay.story_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", essay.story_hash))

        # Timeless unread filter and /timeless/stories read_status still treat it as read!
        self.assertEqual(filter_unread_story_hashes(self.user.pk, [essay.story_hash]), [])
        self.client.force_login(self.user)
        with patch("apps.timeless.views.SearchTimelessStory.query_hashes", return_value=None):
            resp = self.client.get("/timeless/stories", {"read_filter": "all", "sort": "top"})
        self.assertEqual(resp.status_code, 200)
        by_hash = {s["story_hash"]: s for s in resp.json()["stories"]}
        self.assertEqual(by_hash[essay.story_hash]["read_status"], 1)

        # Explicitly marking unread clears durable TLRS:<uid> too.
        RUserStory.mark_story_hash_unread(self.user, essay.story_hash, r=r_story)
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", essay.story_hash))
        self.assertEqual(filter_unread_story_hashes(self.user.pk, [essay.story_hash]), [essay.story_hash])

        # Re-read + trim into TLRS only (absent from RS:<uid>), then merge pub_feed into a canonical
        # feed: BOTH TLRS:<uid> AND lRS:<uid> must remap so /reader/read_stories still resolves it!
        from apps.rss_feeds.models import merge_feeds

        canonical_feed = Feed.objects.create(
            feed_address="https://subtrim.example/canonical.xml",
            feed_link="https://subtrim.example/",
            feed_title="Sub Trim Canonical",
            num_subscribers=100,
            active_subscribers=90,
            fetched_once=True,
        )
        old_hash = essay.story_hash
        RUserStory.mark_story_hashes_read(self.user.pk, [old_hash])
        sub.trim_read_stories(r=r_story)
        self.assertFalse(r_story.sismember(f"RS:{self.user.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", old_hash))

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.seen_hashes = [old_hash]
        profile.save()

        with (
            patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True),
            patch("apps.timeless.search.SearchTimelessStory.index_story", return_value=True),
            patch("apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async"),
        ):
            merge_feeds(canonical_feed.pk, pub_feed.pk, force=True)

        essay.reload()
        self.assertNotEqual(essay.story_hash, old_hash)
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", essay.story_hash))
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", old_hash))
        lrs_after_merge = r_story.lrange(f"lRS:{self.user.pk}", 0, -1)
        self.assertIn(essay.story_hash, lrs_after_merge)
        self.assertNotIn(old_hash, lrs_after_merge)
        read_after_merge = self.client.get("/reader/read_stories")
        self.assertEqual(read_after_merge.status_code, 200)
        self.assertIn(essay.story_hash, [s["story_hash"] for s in read_after_merge.json()["stories"]])

    def test_read_stories_does_not_leak_private_shared_story_fallback(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory
        from apps.social.models import MSharedStory

        private_owner = User.objects.create_user(
            username="private_sharer", email="priv_sharer@example.com", password="pw"
        )
        self.addCleanup(private_owner.delete)
        private_owner.profile.private = True
        private_owner.profile.save()

        pub_feed = Feed.objects.create(
            feed_address="https://privshare.example/rss.xml",
            feed_link="https://privshare.example/",
            feed_title="Priv Share Feed",
            fetched_once=True,
        )
        private_hash = f"{pub_feed.pk}:99ee11"
        shared = MSharedStory(
            user_id=private_owner.pk,
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime.utcnow(),
            story_title="Private Follower-Only Shared Copy",
            story_content="Secret private notes and content",
            story_permalink="https://privshare.example/secret",
            story_guid="https://privshare.example/secret",
            story_hash=private_hash,
            shared_date=datetime.datetime.utcnow(),
        )
        shared.save()
        self.addCleanup(shared.delete)

        public_essay = self.make_story("public-read-essay", title="Public Timeless Essay")

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{self.user.pk}",
            f"lRS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"RS:{self.user.pk}:{public_essay.story_feed_id}",
        ):
            self.addCleanup(r_story.delete, key)

        # Attacker marks private_hash + public_essay read and queries /reader/read_stories.
        RUserStory.mark_story_hashes_read(self.user.pk, [private_hash, public_essay.story_hash])
        self.client.force_login(self.user)
        resp = self.client.get("/reader/read_stories")
        self.assertEqual(resp.status_code, 200)
        returned_hashes = [s["story_hash"] for s in resp.json()["stories"]]
        self.assertIn(public_essay.story_hash, returned_hashes)
        self.assertNotIn(private_hash, returned_hashes)

    def test_timeless_projection_caches_original_text_on_timeless_story(self):
        import zlib

        from apps.rss_feeds.models import MStory

        essay = self.make_story("cached-text-essay", title="Cached Text Essay")
        essay.original_text_z = None
        essay.save()

        long_html = "<article><p>" + ("Full extracted essay prose. " * 120) + "</p></article>"
        fetch_calls = {"count": 0}

        def _fake_fetch(self_importer, return_document=False):
            fetch_calls["count"] += 1
            return self_importer.process_content(
                long_html,
                "Cached Text Essay",
                essay.story_permalink,
                image=None,
                return_document=return_document,
            )

        with patch("apps.rss_feeds.text_importer.TextImporter.fetch", new=_fake_fetch):
            proj1, _ = MStory.find_story(essay.story_feed_id, essay.story_hash)
            text1 = proj1.fetch_original_text()
            self.assertEqual(fetch_calls["count"], 1)
            self.assertIn("Full extracted essay prose", str(text1))

            # Second open reloads from MTimelessStory.original_text_z without re-fetching publisher.
            proj2, _ = MStory.find_story(essay.story_feed_id, essay.story_hash)
            text2 = proj2.fetch_original_text()
            self.assertEqual(fetch_calls["count"], 1)
            self.assertIn("Full extracted essay prose", text2.decode("utf-8"))

        # Polled MStory collection remained clean (no inserted Timeless projection).
        self.assertIsNone(MStory.objects(story_hash=essay.story_hash).first())

        # A failed fetch (returning None without fetched_not_longer) must NOT cache so next open retries.
        flaky_essay = self.make_story("failed-text-essay", title="Failed Text Essay")
        flaky_essay.original_text_z = None
        flaky_essay.save()
        flaky_calls = {"count": 0}

        def _fail_then_succeed(self_importer, return_document=False):
            flaky_calls["count"] += 1
            if flaky_calls["count"] == 1:
                return None
            return self_importer.process_content(
                long_html,
                "Failed Text Essay",
                flaky_essay.story_permalink,
                image=None,
                return_document=return_document,
            )

        with patch("apps.rss_feeds.text_importer.TextImporter.fetch", new=_fail_then_succeed):
            fproj1, _ = MStory.find_story(flaky_essay.story_feed_id, flaky_essay.story_hash)
            self.assertIsNone(fproj1.fetch_original_text())
            self.assertEqual(flaky_calls["count"], 1)
            flaky_essay.reload()
            self.assertIsNone(flaky_essay.original_text_z)

            fproj2, _ = MStory.find_story(flaky_essay.story_feed_id, flaky_essay.story_hash)
            recovered = fproj2.fetch_original_text()
            self.assertEqual(flaky_calls["count"], 2)
            self.assertIn("Full extracted essay prose", str(recovered))

        # A full-content essay where TextImporter extracts a substantial body no longer than
        # story_content_z caches story_content_z so repeated Text opens don't re-fetch.
        full_html = "<article><p>" + ("Already complete essay text. " * 80) + "</p></article>"
        full_essay = self.make_story(
            "full-content-essay",
            title="Full Content Essay",
        )
        full_essay.story_content_z = zlib.compress(full_html.encode("utf-8"))
        full_essay.original_text_z = None
        full_essay.save()
        not_longer_calls = {"count": 0}

        def _not_longer_fetch(self_importer, return_document=False):
            not_longer_calls["count"] += 1
            return self_importer.process_content(
                "<article><p>" + ("Already complete essay text. " * 60) + "</p></article>",
                "Full Content Essay",
                full_essay.story_permalink,
                image=None,
                return_document=return_document,
            )

        with patch("apps.rss_feeds.text_importer.TextImporter.fetch", new=_not_longer_fetch):
            nproj1, _ = MStory.find_story(full_essay.story_feed_id, full_essay.story_hash)
            ntext1 = nproj1.fetch_original_text()
            self.assertEqual(not_longer_calls["count"], 1)
            self.assertIn("Already complete essay text.", ntext1.decode("utf-8"))
            full_essay.reload()
            self.assertEqual(full_essay.original_text_z, full_essay.story_content_z)

            nproj2, _ = MStory.find_story(full_essay.story_feed_id, full_essay.story_hash)
            ntext2 = nproj2.fetch_original_text()
            self.assertEqual(not_longer_calls["count"], 1)
            self.assertIn("Already complete essay text.", ntext2.decode("utf-8"))
        self.assertIsNone(MStory.objects(story_hash=full_essay.story_hash).first())

        # A short teaser or truncated partial extraction must NOT permanently cache story_content_z
        # so the next Text view open retries extraction.
        teaser_essay = self.make_story("teaser-essay", title="Teaser Essay")
        teaser_essay.story_content_z = zlib.compress(
            ("<p>" + ("Short RSS teaser blurb. " * 6) + "</p>").encode("utf-8")
        )
        teaser_essay.original_text_z = None
        teaser_essay.save()
        teaser_calls = {"count": 0}

        def _short_partial_then_full(self_importer, return_document=False):
            teaser_calls["count"] += 1
            if teaser_calls["count"] == 1:
                return self_importer.process_content(
                    "<p>Short</p>",
                    "Teaser Essay",
                    teaser_essay.story_permalink,
                    image=None,
                    return_document=return_document,
                )
            return self_importer.process_content(
                long_html,
                "Teaser Essay",
                teaser_essay.story_permalink,
                image=None,
                return_document=return_document,
            )

        with patch("apps.rss_feeds.text_importer.TextImporter.fetch", new=_short_partial_then_full):
            tproj1, _ = MStory.find_story(teaser_essay.story_feed_id, teaser_essay.story_hash)
            self.assertIsNone(tproj1.fetch_original_text())
            self.assertEqual(teaser_calls["count"], 1)
            teaser_essay.reload()
            self.assertIsNone(teaser_essay.original_text_z)

            tproj2, _ = MStory.find_story(teaser_essay.story_feed_id, teaser_essay.story_hash)
            ttext2 = tproj2.fetch_original_text()
            self.assertEqual(teaser_calls["count"], 2)
            self.assertIn("Full extracted essay prose", str(ttext2))

    def test_sync_newsblur_evergreen_preserves_expired_starred_story_identity(self):
        from apps.rss_feeds.models import MStarredStory
        from apps.timeless.ingest import sync_newsblur_evergreen
        from apps.timeless.models import compute_timeless_story_hash

        pub_feed = Feed.objects.create(
            feed_address="https://evergreen-guid.example/rss.xml",
            feed_link="https://evergreen-guid.example/",
            feed_title="Evergreen GUID Pub",
            active=True,
            num_subscribers=250,
            active_subscribers=250,
            fetched_once=True,
        )
        orig_guid = "tag:evergreen-guid.example,2021:essay-42"
        permalink = "https://evergreen-guid.example/essays/durable-identity"

        # Two users saved this essay, and its MStory has since aged out (deleted from MStory).
        saved_hash = None
        for uid in (self.user.pk, self.archive_user.pk):
            st = MStarredStory(
                user_id=uid,
                story_feed_id=pub_feed.pk,
                story_date=datetime.datetime(2021, 5, 1, 12, 0, 0),
                story_title="Durable Identity Essay",
                story_author_name="Jane Author",
                story_permalink=permalink,
                story_guid=orig_guid,
                starred_date=datetime.datetime.utcnow(),
            )
            st.save()
            saved_hash = st.story_hash
            self.addCleanup(st.delete)

        url_derived_hash = compute_timeless_story_hash(pub_feed.pk, permalink)
        self.assertNotEqual(saved_hash, url_derived_hash)

        res = sync_newsblur_evergreen(limit=10, min_saves=2, min_words=200)
        self.assertGreaterEqual(res["created"], 1)

        doc = MTimelessStory.objects(story_permalink=permalink).first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.story_feed_id, pub_feed.pk)
        self.assertEqual(doc.story_hash, saved_hash)
        self.assertEqual(doc.story_guid, orig_guid)
        self.assertEqual(doc.story_author_name, "Jane Author")

    def test_telemetry_handles_inf_and_nan_inputs_without_500(self):
        essay = self.make_story("inf-telemetry", title="Inf Telemetry Essay")
        self.client.force_login(self.user)
        resp = self.client.post(
            "/timeless/telemetry",
            {
                "story_hash": essay.story_hash,
                "dwell_ms": "inf",
                "read_ms": "nan",
                "depth": "inf",
                "rereads": "-inf",
                "opened": "true",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["code"], 1)

    def test_remap_story_hashes_preserves_concurrent_vote_and_telemetry_writes(self):
        old_essay = self.make_story("merge-race-old", title="Merge Race Old")
        unrelated = self.make_story("merge-race-other", title="Merge Race Unrelated")
        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(old_essay.story_hash, 1)
        profile.seen_hashes = [old_essay.story_hash]
        profile.recent_trace = [{"story_hash": old_essay.story_hash, "id": old_essay.story_hash, "ts": 1}]
        profile.save()

        new_hash = f"99999:{old_essay.story_hash.split(':', 1)[1]}"
        real_coll = MTimelessUserProfile._get_collection()
        interleaved = {"done": False, "attempts": 0}

        class _RacingCollection:
            def __getattr__(self, name):
                return getattr(real_coll, name)

            def update_one(self, filt, update, *args, **kwargs):
                interleaved["attempts"] += 1
                if not interleaved["done"]:
                    # Simulate a concurrent /timeless/feedback + /timeless/telemetry write
                    # on an unrelated essay landing right between find_one and update_one.
                    interleaved["done"] = True
                    real_coll.update_one(
                        {"_id": profile.pk},
                        {
                            "$set": {f"votes.{unrelated.story_hash}": 1},
                            "$addToSet": {"voted_hashes": unrelated.story_hash},
                            "$push": {
                                "seen_hashes": unrelated.story_hash,
                                "recent_trace": {
                                    "story_hash": unrelated.story_hash,
                                    "id": unrelated.story_hash,
                                    "ts": 2,
                                },
                            },
                        },
                    )
                return real_coll.update_one(filt, update, *args, **kwargs)

        with patch.object(MTimelessUserProfile, "_get_collection", return_value=_RacingCollection()):
            updated = MTimelessUserProfile.remap_story_hashes({old_essay.story_hash: new_hash})

        self.assertEqual(updated, 1)
        self.assertEqual(interleaved["attempts"], 2)
        profile.reload()
        self.assertEqual(profile.votes.get(new_hash), 1)
        self.assertNotIn(old_essay.story_hash, profile.votes)
        self.assertEqual(profile.votes.get(unrelated.story_hash), 1)
        self.assertIn(new_hash, profile.voted_hashes)
        self.assertIn(unrelated.story_hash, profile.voted_hashes)
        self.assertIn(new_hash, profile.seen_hashes)
        self.assertIn(unrelated.story_hash, profile.seen_hashes)
        trace_hashes = [ev.get("story_hash") for ev in profile.recent_trace]
        self.assertIn(new_hash, trace_hashes)
        self.assertIn(unrelated.story_hash, trace_hashes)

    def test_unsubscribed_timeless_mark_read_persists_in_tlrs_after_rs_expires(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory
        from apps.timeless.models import (
            TIMELESS_READ_KEY_PREFIX,
            filter_unread_story_hashes,
            get_read_timeless_story_hashes,
        )

        essay1 = self.make_story("unsub-read-batch", title="Unsub Read Batch")
        essay2 = self.make_story("unsub-read-single", title="Unsub Read Single")
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}"
        r_story.delete(
            tlrs_key,
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{essay1.story_feed_id}",
            f"RS:{self.user.pk}:{essay2.story_feed_id}",
        )

        RUserStory.mark_story_hashes_read(self.user.pk, [essay1.story_hash], username=self.user.username)
        RUserStory.mark_read(self.user.pk, essay2.story_feed_id, essay2.story_hash, check_timeless=True)

        self.assertEqual(r_story.ttl(tlrs_key), -1)
        self.assertTrue(r_story.sismember(tlrs_key, essay1.story_hash))
        self.assertTrue(r_story.sismember(tlrs_key, essay2.story_hash))

        # Simulate expiring RS:<uid> keys lapsing for an unsubscribed reader.
        r_story.delete(
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{essay1.story_feed_id}",
            f"RS:{self.user.pk}:{essay2.story_feed_id}",
        )
        self.assertEqual(
            get_read_timeless_story_hashes(self.user.pk, [essay1.story_hash, essay2.story_hash]),
            {essay1.story_hash, essay2.story_hash},
        )
        self.assertEqual(
            filter_unread_story_hashes(self.user.pk, [essay1.story_hash, essay2.story_hash]),
            [],
        )

        RUserStory.mark_unread(self.user.pk, essay1.story_feed_id, essay1.story_hash)
        self.assertEqual(
            filter_unread_story_hashes(self.user.pk, [essay1.story_hash, essay2.story_hash]),
            [essay1.story_hash],
        )

    def test_subtopic_tag_filter_stays_narrower_than_parent_theme(self):
        from apps.timeless.search import SearchTimelessStory

        bio_essay = self.make_story(
            "bio-narrow-essay",
            title="Cellular Origami",
            theme="science",
            subtopics=["Biology"],
        )
        phys_essay = self.make_story(
            "phys-narrow-essay",
            title="Quantum Lattices",
            theme="science",
            subtopics=["Physics"],
        )

        es_bio_filters, _ = SearchTimelessStory._build_filters(tags=["Biology"])
        self.assertNotIn("'theme': 'science'", str(es_bio_filters))
        es_theme_filters, _ = SearchTimelessStory._build_filters(tags=["Science & Nature"])
        self.assertIn("'theme': 'science'", str(es_theme_filters))

        bio_hits = SearchTimelessStory.mongo_fallback_query(tags=["Biology"])
        self.assertIn(bio_essay.story_hash, bio_hits)
        self.assertNotIn(phys_essay.story_hash, bio_hits)

        science_hits = SearchTimelessStory.mongo_fallback_query(tags=["Science & Nature"])
        self.assertIn(bio_essay.story_hash, science_hits)
        self.assertIn(phys_essay.story_hash, science_hits)

        muted_bio_hits = SearchTimelessStory.mongo_fallback_query(theme="science", muted_themes=["Biology"])
        self.assertNotIn(bio_essay.story_hash, muted_bio_hits)
        self.assertIn(phys_essay.story_hash, muted_bio_hits)

    def test_bulk_mark_stories_as_unread_clears_durable_tlrs_flag(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory, UserSubscription
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import TIMELESS_READ_KEY_PREFIX, filter_unread_story_hashes

        pub_feed = Feed.objects.create(
            feed_address="https://bulk-unread.example/rss.xml",
            feed_link="https://bulk-unread.example/",
            feed_title="Bulk Unread Pub",
            num_subscribers=25,
            active_subscribers=20,
            fetched_once=True,
        )
        UserSubscription.objects.create(user=self.user, feed=pub_feed)
        now = datetime.datetime.utcnow() - datetime.timedelta(hours=2)
        mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=now,
            story_title="Bulk Unread Timeless Essay",
            story_permalink="https://bulk-unread.example/essays/one",
            story_guid="bulk-unread-1",
            story_content="<p>Long essay content.</p>",
        )
        mstory.save()
        self.addCleanup(mstory.delete)

        essay = self.make_story(
            "bulk-unread-tl",
            title="Bulk Unread Timeless Essay",
        )
        essay.story_feed_id = pub_feed.pk
        essay.story_permalink = "https://bulk-unread.example/essays/one"
        essay.story_hash = mstory.story_hash
        essay.story_guid = mstory.story_guid
        essay.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}"
        self.addCleanup(r_story.delete, tlrs_key, f"RS:{self.user.pk}", f"RS:{self.user.pk}:{pub_feed.pk}")

        RUserStory.mark_story_hashes_read(self.user.pk, [mstory.story_hash], username=self.user.username)
        self.assertTrue(r_story.sismember(tlrs_key, mstory.story_hash))
        self.assertEqual(filter_unread_story_hashes(self.user.pk, [mstory.story_hash]), [])

        UserSubscription.mark_stories_as_unread(self.user.pk, [pub_feed.pk], days=7)
        self.assertFalse(r_story.sismember(tlrs_key, mstory.story_hash))
        self.assertEqual(filter_unread_story_hashes(self.user.pk, [mstory.story_hash]), [mstory.story_hash])

    def test_sync_newsblur_evergreen_advances_past_first_five_saved_essays(self):
        from apps.rss_feeds.models import MStarredStory
        from apps.timeless.ingest import sync_newsblur_evergreen

        pub_feed = Feed.objects.create(
            feed_address="https://six-essays.example/rss.xml",
            feed_link="https://six-essays.example/",
            feed_title="Six Essays Pub",
            num_subscribers=200,
            active_subscribers=150,
            fetched_once=True,
        )
        # Create 6 qualifying saved essays with distinct save counts (8, 7, 6, 5, 4, 3 saves = 33 docs < 200).
        permalinks = []
        for idx in range(6):
            permalink = f"https://six-essays.example/essays/essay-{idx}"
            permalinks.append(permalink)
            saves = 8 - idx
            for uid in range(1, saves + 1):
                st = MStarredStory(
                    user_id=10000 + uid,
                    story_feed_id=pub_feed.pk,
                    story_date=datetime.datetime(2023, 1, idx + 1, 12, 0, 0),
                    story_title=f"Saved Essay {idx}",
                    story_permalink=permalink,
                    story_guid=f"six-essays-guid-{idx}",
                    starred_date=datetime.datetime.utcnow(),
                )
                st.save()
                self.addCleanup(st.delete)

        # First sync ingests the top 5 (essays 0..4) per feed cap.
        res1 = sync_newsblur_evergreen(limit=50, min_saves=2, min_words=200)
        self.assertEqual(res1["created"], 5)
        self.assertIsNone(MTimelessStory.objects(story_permalink=permalinks[5]).first())

        # Mark essay 0 as already indexed with a different hash (simulating Flaneur ingestion
        # matched only via indexed story_permalink) and add another save to it: the second sync
        # must (a) recognize it via story_permalink so it does not consume a discovery slot,
        # (b) discover the 6th essay, and (c) bump newsblur_saves + clear indexed_at for ES reindex.
        first_doc = MTimelessStory.objects(story_permalink=permalinks[0]).first()
        first_doc.story_hash = "999999:flaneurhash"
        first_doc.indexed_at = datetime.datetime.utcnow()
        first_doc.save()
        extra_save = MStarredStory(
            user_id=20001,
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2023, 1, 1, 12, 0, 0),
            story_title="Saved Essay 0",
            story_permalink=permalinks[0],
            story_guid="six-essays-guid-0",
            starred_date=datetime.datetime.utcnow(),
        )
        extra_save.save()
        self.addCleanup(extra_save.delete)

        res2 = sync_newsblur_evergreen(limit=50, min_saves=2, min_words=200)
        self.assertEqual(res2["created"], 1)
        self.assertGreaterEqual(res2["updated"], 1)
        sixth = MTimelessStory.objects(story_permalink=permalinks[5]).first()
        self.assertIsNotNone(sixth)
        self.assertEqual(sixth.newsblur_saves, 3)

        first_doc.reload()
        self.assertEqual(first_doc.newsblur_saves, 9)
        self.assertIsNone(first_doc.indexed_at)

    def test_river_stories_explicit_hashes_refresh_hidden_text_for_timeless_only_essay(self):
        from apps.analyzer.models import MClassifierHiddenText
        from apps.rss_feeds.models import MStory

        essay = self.make_story("hide-text-timeless-only", title="Hide Text Timeless Essay")
        essay.story_content = (
            "<p>Keep this opening paragraph.</p><p>SPONSORED_BOILERPLATE_TOKEN remove me.</p>"
        )
        essay.save()
        inactive = self.make_story("hide-text-inactive", title="Inactive Timeless Essay")
        inactive.is_active = False
        inactive.save()
        self.assertIsNone(MStory.objects(story_hash=essay.story_hash).first())

        self.client.force_login(self.archive_user)

        # Adding a Hide Text pattern and hitting /reader/river_stories?h=... (refresh_hidden_text)
        # returns the Timeless-only essay with the matching boilerplate removed.
        clf = MClassifierHiddenText(
            user_id=self.archive_user.pk,
            feed_id=essay.story_feed_id,
            text="SPONSORED_BOILERPLATE_TOKEN",
            score=1,
            scope="feed",
        )
        clf.save()
        self.addCleanup(clf.delete)

        resp_hidden = self.client.get(
            "/reader/river_stories",
            {"h[]": [essay.story_hash, inactive.story_hash], "include_hidden": "true"},
        )
        self.assertEqual(resp_hidden.status_code, 200)
        stories_by_hash = {s["story_hash"]: s for s in resp_hidden.json()["stories"]}
        self.assertIn(essay.story_hash, stories_by_hash)
        self.assertNotIn(inactive.story_hash, stories_by_hash)
        self.assertTrue(stories_by_hash[essay.story_hash].get("has_hidden_text"))
        self.assertNotIn("SPONSORED_BOILERPLATE_TOKEN", stories_by_hash[essay.story_hash]["story_content"])
        self.assertIn("Keep this opening paragraph.", stories_by_hash[essay.story_hash]["story_content"])

        # Removing the Hide Text pattern and refreshing again restores the hidden paragraph.
        clf.delete()
        resp_restored = self.client.get(
            "/reader/river_stories",
            {"h[]": [essay.story_hash], "include_hidden": "true"},
        )
        self.assertEqual(resp_restored.status_code, 200)
        restored = {s["story_hash"]: s for s in resp_restored.json()["stories"]}[essay.story_hash]
        self.assertFalse(restored.get("has_hidden_text", False))
        self.assertIn("SPONSORED_BOILERPLATE_TOKEN", restored["story_content"])

    def test_mark_read_skips_mongo_for_non_timeless_feeds_and_find_story_ignores_inactive(self):
        import redis
        from django.conf import settings

        from apps.briefing.scoring import fetch_stories_by_hash
        from apps.reader.models import RUserStory
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_LOCK_KEY

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        r_story.delete(TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_LOCK_KEY)
        self.addCleanup(r_story.delete, TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_LOCK_KEY)

        # Warm the Timeless feed-ID Redis cache via a Timeless mark-read first.
        tl_essay = self.make_story("redis-prefilter-tl", title="Redis Prefilter Timeless")
        # Before the warm sentinel exists, unconditional register_timeless_feed_id() adds the
        # feed ID without marking the set warm, so the first read still rebuilds in full.
        self.assertTrue(r_story.sismember(TIMELESS_FEED_IDS_CACHE_KEY, str(tl_essay.story_feed_id)))
        RUserStory.mark_story_hashes_read(self.user.pk, [tl_essay.story_hash], username=self.user.username)
        self.assertTrue(r_story.sismember(TIMELESS_FEED_IDS_CACHE_KEY, str(tl_essay.story_feed_id)))

        # A normal RSS feed not in the Timeless feed-ID set must pay ZERO MongoDB queries.
        normal_feed = Feed.objects.create(
            feed_address="https://normal-rss.example/feed.xml",
            feed_link="https://normal-rss.example/",
            feed_title="Normal RSS",
            num_subscribers=10,
            fetched_once=True,
        )
        normal_hash = f"{normal_feed.pk}:abcdef"
        with patch.object(MTimelessStory, "_get_collection", side_effect=AssertionError("Mongo called!")):
            RUserStory.mark_story_hashes_read(self.user.pk, [normal_hash], username=self.user.username)

        # When the cache is cold and another worker holds the rebuild lock, non-winners skip
        # distinct() and fail open to the caller's story_hashes without stampeding Mongo.
        r_story.delete(TIMELESS_FEED_IDS_CACHE_KEY)
        r_story.set(TIMELESS_FEED_IDS_LOCK_KEY, "1", ex=30)
        with patch.object(MTimelessStory, "_get_collection", side_effect=AssertionError("distinct called!")):
            self.assertEqual(MTimelessStory.filter_hashes_in_timeless_feeds([normal_hash]), [normal_hash])
        r_story.delete(TIMELESS_FEED_IDS_LOCK_KEY)

        # Inactive Timeless essays must not be returned by MStory.find_story or briefing scoring.
        inactive = self.make_story("inactive-fallback-guard", title="Inactive Essay")
        inactive.is_active = False
        inactive.save()
        found, _ = MStory.find_story(inactive.story_feed_id, inactive.story_hash)
        self.assertIsNone(found)
        self.assertNotIn(inactive.story_hash, fetch_stories_by_hash([inactive.story_hash]))

    def test_upsert_adopts_live_mstory_with_trailing_slash_and_tracking_params(self):
        from apps.rss_feeds.models import MStory
        from apps.timeless.ingest import upsert_timeless_candidate

        pub_feed = Feed.objects.create(
            feed_address="https://slashpub.example/feed.xml",
            feed_link="https://slashpub.example/",
            feed_title="Slash Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        long_rss_body = "<p>" + " ".join(["substantial essay prose reused from rss"] * 60) + "</p>"
        slash_mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2024, 3, 10, 12, 0, 0),
            story_title="Trailing Slash Essay",
            story_author_name="Ada Author",
            story_permalink="https://slashpub.example/essays/trailing-slash/",
            story_guid="tag:slashpub.example,2024:slash-1",
            story_content=long_rss_body,
            image_urls=["https://slashpub.example/img/cover.jpg"],
        )
        slash_mstory.save()
        self.addCleanup(slash_mstory.delete)

        utm_mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2024, 3, 11, 12, 0, 0),
            story_title="Tracking Params Essay",
            story_author_name="Grace Author",
            story_permalink="https://slashpub.example/essays/with-utm/?utm_source=rss&utm_medium=feed",
            story_guid="tag:slashpub.example,2024:utm-2",
            story_content="<p>Another essay body.</p>",
        )
        utm_mstory.save()
        self.addCleanup(utm_mstory.delete)

        old_url_guid_mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2020, 1, 5, 12, 0, 0),
            story_title="Old URL GUID Essay",
            story_author_name="Alan Author",
            story_permalink="https://slashpub.example/essays/old-evergreen/",
            story_guid="https://slashpub.example/essays/old-evergreen/",
            story_content="<p>Classic body outside recent window with URL GUID.</p>",
        )
        old_url_guid_mstory.save()
        self.addCleanup(old_url_guid_mstory.delete)

        old_tag_guid_mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2019, 6, 15, 12, 0, 0),
            story_title="Old Tag GUID Essay",
            story_author_name="Edsger Author",
            story_permalink="https://slashpub.example/essays/old-tag-guid/",
            story_guid="tag:slashpub.example,2019:old-tag",
            story_content="<p>Classic body outside recent window with non-URL GUID.</p>",
        )
        old_tag_guid_mstory.save()
        self.addCleanup(old_tag_guid_mstory.delete)

        # Insert 55 newer stories inside the +14d window after old_tag_guid_mstory so an
        # uncentered -story_date[:50] query would push the target essay past the cap.
        busy_fillers = []
        for idx in range(55):
            filler = MStory(
                story_feed_id=pub_feed.pk,
                story_date=datetime.datetime(2019, 6, 16, 0, 0, 0) + datetime.timedelta(hours=idx * 4),
                story_title=f"Busy Post {idx}",
                story_permalink=f"https://slashpub.example/news/busy-{idx}",
                story_guid=f"tag:slashpub.example,2019:busy-{idx}",
                story_content="<p>Filler</p>",
            )
            filler.save()
            busy_fillers.append(filler)
        self.addCleanup(lambda: [f.delete() for f in busy_fillers])

        domain_cache = {}
        orig_mstory_objects = MStory.objects
        window_scans = {"count": 0}

        def _counting_mstory_objects(*args, **kwargs):
            if any(k.startswith("story_permalink") for k in kwargs):
                raise AssertionError("Unindexed story_permalink scan on MStory")
            if (
                "story_hash__in" not in kwargs
                and "story_hash" not in kwargs
                and "story_date__gte" not in kwargs
            ):
                window_scans["count"] += 1
            return orig_mstory_objects(*args, **kwargs)

        # Restrict window scan to 2 newest stories so both 2019/2020 stories sit outside the
        # window and must still match via unique story_hash__in (Tier 1) or bounded date window (Tier 2).
        with patch("apps.timeless.ingest.MSTORY_CANON_SCAN_WINDOW", 2), patch.object(
            MStory, "objects", side_effect=_counting_mstory_objects
        ):
            doc1, created1 = upsert_timeless_candidate(
                url="https://slashpub.example/essays/trailing-slash",
                title="Trailing Slash Essay",
                source="flaneur",
                domain_cache=domain_cache,
            )
            doc2, created2 = upsert_timeless_candidate(
                url="https://slashpub.example/essays/with-utm",
                title="Tracking Params Essay",
                source="backlink",
                domain_cache=domain_cache,
            )
            doc3, created3 = upsert_timeless_candidate(
                url="https://slashpub.example/essays/not-in-mstory",
                title="Archive Only Essay",
                source="flaneur",
                domain_cache=domain_cache,
            )
            doc4, created4 = upsert_timeless_candidate(
                url="https://slashpub.example/essays/old-evergreen",
                title="Old URL GUID Essay",
                source="flaneur",
                domain_cache=domain_cache,
            )
            doc5, created5 = upsert_timeless_candidate(
                url="https://slashpub.example/essays/old-tag-guid",
                title="Old Tag GUID Essay",
                source="flaneur",
                story_date=datetime.datetime(2019, 6, 15, 0, 0, 0),
                domain_cache=domain_cache,
            )
        self.assertTrue(created1)
        self.assertEqual(doc1.story_hash, slash_mstory.story_hash)
        self.assertEqual(doc1.story_guid, slash_mstory.story_guid)
        self.assertEqual(doc1.story_author_name, "Ada Author")
        self.assertEqual(doc1.fetch_status, "fetched")
        self.assertGreaterEqual(doc1.word_count, 250)
        self.assertIn("substantial essay prose reused from rss", doc1.story_content)
        self.assertEqual(doc1.image_urls, ["https://slashpub.example/img/cover.jpg"])

        self.assertTrue(created2)
        self.assertEqual(doc2.story_hash, utm_mstory.story_hash)
        self.assertEqual(doc2.story_guid, utm_mstory.story_guid)
        self.assertEqual(doc2.story_author_name, "Grace Author")

        self.assertTrue(created3)
        self.assertTrue(created4)
        self.assertEqual(doc4.story_hash, old_url_guid_mstory.story_hash)
        self.assertEqual(doc4.story_guid, old_url_guid_mstory.story_guid)
        self.assertEqual(doc4.story_author_name, "Alan Author")

        self.assertTrue(created5)
        self.assertEqual(doc5.story_hash, old_tag_guid_mstory.story_hash)
        self.assertEqual(doc5.story_guid, old_tag_guid_mstory.story_guid)
        self.assertEqual(doc5.story_author_name, "Edsger Author")
        self.assertEqual(window_scans["count"], 1)

    def test_telemetry_followup_updates_existing_trace_in_place(self):
        import json

        import redis
        from django.conf import settings

        from apps.timeless.models import MTimelessUserProfile
        from apps.timeless.ranker import dwell_credit

        story = self.make_story("followup-share", title="Followup Essay", theme="ai", minutes=6)
        story.taste_z = "1.0,0.0,0.0,0.0"
        story.save()
        self.client.force_login(self.user)

        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        dedupe_key = f"tl:telem:{self.user.pk}:{story.story_hash}"
        r_stats.delete(dedupe_key)
        self.addCleanup(lambda: r_stats.delete(dedupe_key))

        # Initial exit POST before share request returned -> recorded as a bounce.
        resp1 = self.client.post(
            "/timeless/telemetry",
            {
                "story_hash": story.story_hash,
                "dwell_ms": "2000",
                "read_ms": "2000",
                "depth": "0.05",
                "opened": "true",
                "saved": "false",
                "shared": "false",
            },
        )
        self.assertEqual(resp1.status_code, 200)
        data1 = json.loads(resp1.content)
        self.assertTrue(data1["bounced"])
        self.assertEqual(data1["signal"], -1.0)

        # Follow-up share confirmation updates that trace entry in place without appending
        # a second read or incrementing global shown_count/dwell_n again.
        resp2 = self.client.post(
            "/timeless/telemetry",
            {
                "story_hash": story.story_hash,
                "dwell_ms": "2000",
                "read_ms": "2000",
                "depth": "0.05",
                "opened": "true",
                "saved": "false",
                "shared": "true",
                "followup": "true",
            },
        )
        self.assertEqual(resp2.status_code, 200)
        data2 = json.loads(resp2.content)
        self.assertEqual(data2["signal"], 1.1)

        profile = MTimelessUserProfile.objects(user_id=self.user.pk).first()
        self.assertEqual(len(profile.recent_trace), 1)
        self.assertTrue(profile.recent_trace[0]["shared"])

        # A second follow-up (e.g. save after share) patches the same entry in place without duplicating.
        resp3 = self.client.post(
            "/timeless/telemetry",
            {
                "story_hash": story.story_hash,
                "dwell_ms": "2000",
                "read_ms": "2000",
                "depth": "0.05",
                "opened": "true",
                "saved": "true",
                "shared": "true",
                "followup": "true",
            },
        )
        self.assertEqual(resp3.status_code, 200)
        profile.reload()
        self.assertEqual(len(profile.recent_trace), 1)
        self.assertTrue(profile.recent_trace[0]["saved"])
        self.assertTrue(profile.recent_trace[0]["shared"])

        story.reload()
        self.assertEqual(story.shown_count, 1)
        self.assertEqual(story.dwell_n, 1)
        self.assertAlmostEqual(story.dwell_sum, dwell_credit(1.1), places=3)

    def test_profileless_reader_durable_tlrs_migrates_on_feed_merge(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User

        from apps.reader.models import RUserStory, UserSubscription
        from apps.rss_feeds.models import merge_feeds
        from apps.timeless.models import (
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            MTimelessUserProfile,
            filter_unread_story_hashes,
        )

        # Native-only reader who has NEVER opened Timeless (no MTimelessUserProfile).
        reader = User.objects.create_user(username="tl_profileless_reader", password="pw")
        self.addCleanup(reader.delete)

        # Unrelated profile-less reader on a different feed must NOT be swept during this merge.
        other_reader = User.objects.create_user(username="tl_other_feed_reader", password="pw")
        self.addCleanup(other_reader.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://profileless.example/dup.xml",
            feed_link="https://profileless.example/",
            feed_title="Profileless Dup",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        canonical_feed = Feed.objects.create(
            feed_address="https://profileless.example/canonical.xml",
            feed_link="https://profileless.example/",
            feed_title="Profileless Canonical",
            num_subscribers=100,
            active_subscribers=90,
            fetched_once=True,
        )
        other_feed = Feed.objects.create(
            feed_address="https://unrelated.example/feed.xml",
            feed_link="https://unrelated.example/",
            feed_title="Unrelated Feed",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        sub = UserSubscription.objects.create(user=reader, feed=pub_feed)
        essay = self.make_story("profileless-essay", title="Profileless Essay", domain="profileless.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_hash = f"{pub_feed.pk}:ab12cd"
        essay.save()
        MTimelessStory.register_timeless_feed_id(pub_feed.pk)

        other_essay = self.make_story("unrelated-essay", title="Unrelated Essay", domain="unrelated.example")
        other_essay.story_feed_id = other_feed.pk
        other_essay.story_hash = f"{other_feed.pk}:ef3456"
        other_essay.save()
        MTimelessStory.register_timeless_feed_id(other_feed.pk)

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{reader.pk}",
            f"RS:{reader.pk}:{pub_feed.pk}",
            f"RS:{reader.pk}:{canonical_feed.pk}",
            f"lRS:{reader.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}",
            f"RS:{other_reader.pk}",
            f"RS:{other_reader.pk}:{other_feed.pk}",
            f"lRS:{other_reader.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{other_reader.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{canonical_feed.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{other_feed.pk}",
            f"F:{pub_feed.pk}",
        ):
            self.addCleanup(r_story.delete, key)

        old_hash = essay.story_hash
        # Reader reads the essay through the ordinary publisher feed, then trim drops it from RS:<uid>.
        RUserStory.mark_story_hashes_read(reader.pk, [old_hash])
        RUserStory.mark_story_hashes_read(other_reader.pk, [other_essay.story_hash])
        sub.trim_read_stories(r=r_story)
        self.assertFalse(r_story.sismember(f"RS:{reader.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}", str(reader.pk)))
        self.assertEqual(MTimelessUserProfile.objects(user_id=reader.pk).count(), 0)

        # Merge pub_feed -> canonical_feed; capture and execute the post-merge sweep task.
        queued_kwargs = []
        with patch("apps.timeless.search.SearchTimelessStory.delete_story", return_value=True), patch(
            "apps.timeless.search.SearchTimelessStory.index_story", return_value=True
        ), patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued_kwargs.append(kwargs or {}),
        ):
            merge_feeds(canonical_feed.pk, pub_feed.pk)

        self.assertEqual(len(queued_kwargs), 1)
        migrated_user_ids = []
        orig_migrate = MTimelessUserProfile._migrate_redis_read_hashes

        def _spy_migrate(user_ids, *args, **kwargs):
            migrated_user_ids.extend(user_ids)
            return orig_migrate(user_ids, *args, **kwargs)

        with patch.object(MTimelessUserProfile, "_migrate_redis_read_hashes", side_effect=_spy_migrate):
            swept = MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**queued_kwargs[0])
        self.assertGreaterEqual(swept, 1)
        self.assertIn(reader.pk, migrated_user_ids)
        self.assertNotIn(other_reader.pk, migrated_user_ids)

        essay.reload()
        new_hash = essay.story_hash
        self.assertNotEqual(new_hash, old_hash)
        self.assertEqual(MTimelessUserProfile.objects(user_id=reader.pk).count(), 0)
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", new_hash))
        self.assertTrue(
            r_story.sismember(f"{TIMELESS_READ_FEED_USERS_PREFIX}{canonical_feed.pk}", str(reader.pk))
        )
        self.assertFalse(r_story.exists(f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}"))
        lrs_entries = [
            h.decode("utf-8") if isinstance(h, bytes) else h
            for h in r_story.lrange(f"lRS:{reader.pk}", 0, -1)
        ]
        self.assertIn(new_hash, lrs_entries)
        self.assertNotIn(old_hash, lrs_entries)
        self.assertEqual(filter_unread_story_hashes(reader.pk, [new_hash]), [])

    def test_update_story_with_new_guid_remaps_adopted_timeless_story_and_user_state(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User

        from apps.reader.models import RUserStory, UserSubscription
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import (
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            MTimelessUserProfile,
            filter_unread_story_hashes,
        )

        reader = User.objects.create_user(username="tl_guid_change_reader", password="pw")
        self.addCleanup(reader.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://guidchange.example/feed.xml",
            feed_link="https://guidchange.example/",
            feed_title="GUID Change Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        sub = UserSubscription.objects.create(user=reader, feed=pub_feed)

        old_guid = "tag:guidchange.example,2024:v1"
        new_guid = "tag:guidchange.example,2024:v2-canonical"
        mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2024, 5, 1, 12, 0, 0),
            story_title="GUID Change Essay",
            story_author_name="Author",
            story_permalink="https://guidchange.example/essays/guid-change",
            story_guid=old_guid,
            story_content="<p>Body</p>",
        )
        mstory.save()
        self.addCleanup(mstory.delete)

        old_hash = mstory.story_hash
        new_hash = MStory.ensure_story_hash(new_guid, pub_feed.pk)
        self.assertNotEqual(old_hash, new_hash)

        essay = self.make_story("guid-change", title="GUID Change Essay", domain="guidchange.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_guid = old_guid
        essay.story_hash = old_hash
        essay.indexed_at = datetime.datetime.utcnow()
        essay.save()
        MTimelessStory.register_timeless_feed_id(pub_feed.pk)

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(old_hash, 1)
        profile.mark_seen([old_hash])
        profile.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{reader.pk}",
            f"RS:{reader.pk}:{pub_feed.pk}",
            f"lRS:{reader.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}",
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"lRS:{self.user.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}",
            f"TLsweep:guid:{old_hash}:{new_hash}",
            f"F:{pub_feed.pk}",
        ):
            r_story.delete(key)
            self.addCleanup(r_story.delete, key)

        # Profile-less reader reads via publisher feed, then trims into TLRS-only.
        RUserStory.mark_story_hashes_read(reader.pk, [old_hash])
        sub.trim_read_stories(r=r_story)
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", old_hash))

        queued_kwargs = []
        with patch(
            "apps.timeless.search.SearchTimelessStory.delete_story", return_value=True
        ) as mock_del, patch(
            "apps.timeless.search.SearchTimelessStory.index_story", return_value=True
        ) as mock_idx, patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued_kwargs.append(kwargs or {}),
        ):
            pub_feed.update_story_with_new_guid(mstory, new_guid)

        mock_del.assert_called_once_with(old_hash)
        mock_idx.assert_called_once()
        self.assertEqual(len(queued_kwargs), 1)
        self.assertIs(queued_kwargs[0].get("include_all_profiles"), False)
        MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**queued_kwargs[0])

        self.assertIsNone(MTimelessStory.objects(story_hash=old_hash).first())
        remapped = MTimelessStory.objects(story_hash=new_hash).first()
        self.assertIsNotNone(remapped)
        self.assertEqual(remapped.story_guid, new_guid)

        profile.reload()
        self.assertEqual(profile.votes.get(new_hash), 1)
        self.assertNotIn(old_hash, profile.votes)
        self.assertIn(new_hash, profile.seen_hashes)

        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", new_hash))
        self.assertEqual(filter_unread_story_hashes(reader.pk, [new_hash]), [])
        # Same-feed GUID migration must NOT delete TLRS:feed_users:<pub_feed.pk>.
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}", str(reader.pk)))

    def test_update_story_with_new_guid_survives_timeless_error_and_saves_story(self):
        import feedparser
        from mongoengine import OperationError
        from redis.exceptions import LockError

        from apps.rss_feeds.models import MStory
        from apps.timeless.models import MTimelessStory

        pub_feed = Feed.objects.create(
            feed_address="https://guiderr.example/feed.xml",
            feed_link="https://guiderr.example/",
            feed_title="GUID Error Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )

        old_guid = "tag:guiderr.example,2024:v1"
        new_guid = "tag:guiderr.example,2024:v2"
        base_body = (
            "<p>" + ("A long-lived essay paragraph about software craft and clear writing. " * 4) + "</p>"
        )
        mstory = MStory(
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2024, 5, 2, 12, 0, 0),
            story_title="GUID Error Essay",
            story_author_name="Author",
            story_permalink="https://guiderr.example/essays/guid-error",
            story_guid=old_guid,
            story_content=base_body,
        )
        mstory.save()
        self.addCleanup(mstory.delete)

        old_hash = mstory.story_hash
        new_hash = MStory.ensure_story_hash(new_guid, pub_feed.pk)

        essay = self.make_story("guid-err", title="GUID Error Essay", domain="guiderr.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_guid = old_guid
        essay.story_hash = old_hash
        essay.save()
        MTimelessStory.register_timeless_feed_id(pub_feed.pk)

        updated_entry = feedparser.FeedParserDict(
            story_hash=new_hash,
            guid=new_guid,
            id=new_guid,
            title="GUID Error Essay",
            link=mstory.story_permalink,
            author="Author",
            story_content=base_body,
            tags=[],
            published=mstory.story_date,
        )

        with patch(
            "apps.timeless.models.MTimelessStory.switch_story_guid",
            side_effect=OperationError("simulated timeless mongo failure"),
        ) as mock_switch:
            ret = pub_feed.add_update_stories([updated_entry], existing_stories={mstory.story_hash: mstory})

        mock_switch.assert_called_once()
        self.assertEqual(ret["updated"], 1)
        mstory.reload()
        self.assertEqual(mstory.story_guid, new_guid)
        self.assertEqual(mstory.story_hash, new_hash)

        # Lease loss inside Timeless remapping must still propagate as LockError.
        third_guid = "tag:guiderr.example,2024:v3"
        essay.story_guid = new_guid
        essay.story_hash = new_hash
        essay.save()
        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=LockError("lease lost"),
        ):
            with self.assertRaises(LockError):
                pub_feed.update_story_with_new_guid(mstory, third_guid)

        # A non-lock failure during remap_story_hashes must still move MTimelessStory to the new hash
        # and queue an async Celery retry that repairs profile docs outside the fetch lease.
        import redis
        from django.conf import settings

        from apps.timeless.models import MTimelessUserProfile

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(new_hash, 1)
        profile.mark_seen([new_hash])
        profile.save()

        fourth_guid = "tag:guiderr.example,2024:v4"
        fourth_hash = MStory.ensure_story_hash(fourth_guid, pub_feed.pk)
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"TLsweep:guid:{new_hash}:{fourth_hash}",
            f"TLsweep:guid:retry:{new_hash}:{fourth_hash}",
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"lRS:{self.user.pk}",
        ):
            r_story.delete(key)
            self.addCleanup(r_story.delete, key)

        queued_retry = []
        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=OperationError("profile store unavailable"),
        ) as mock_remap, patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued_retry.append(kwargs or {}),
        ):
            pub_feed.update_story_with_new_guid(mstory, fourth_guid)
        # Called pre-destructively and retried inside switch_story_guid (remap_profiles=True).
        self.assertEqual(mock_remap.call_count, 2)
        self.assertIsNotNone(MTimelessStory.objects(story_hash=fourth_hash).first())
        self.assertIsNone(MTimelessStory.objects(story_hash=new_hash).first())
        self.assertEqual(len(queued_retry), 1)
        self.assertIs(queued_retry[0].get("remap_profiles"), True)
        self.assertIs(queued_retry[0].get("include_all_profiles"), True)

        # Running the queued Celery retry repairs the profile document outside the fetch lease.
        MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**queued_retry[0])
        profile.reload()
        self.assertEqual(profile.votes.get(fourth_hash), 1)
        self.assertNotIn(new_hash, profile.votes)
        self.assertIn(fourth_hash, profile.seen_hashes)

    def test_switch_story_guid_dedupes_dispatch_and_skips_global_profile_walk(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User

        from apps.rss_feeds.models import MStory
        from apps.timeless.models import MTimelessStory, MTimelessUserProfile

        unrelated_user = User.objects.create_user(username="tl_unrelated_guid_profile", password="pw")
        self.addCleanup(unrelated_user.delete)
        unrelated_profile = MTimelessUserProfile.get_or_create(unrelated_user.pk)
        unrelated_profile.save()

        pub_feed = Feed.objects.create(
            feed_address="https://guiddedupe.example/feed.xml",
            feed_link="https://guiddedupe.example/",
            feed_title="GUID Dedupe Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        old_guid = "tag:guiddedupe.example,2024:v1"
        new_guid = "tag:guiddedupe.example,2024:v2"
        third_guid = "tag:guiddedupe.example,2024:v3"
        old_hash = MStory.ensure_story_hash(old_guid, pub_feed.pk)
        new_hash = MStory.ensure_story_hash(new_guid, pub_feed.pk)
        third_hash = MStory.ensure_story_hash(third_guid, pub_feed.pk)

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for dedupe_key in (
            f"TLsweep:guid:{old_hash}:{new_hash}",
            f"TLsweep:guid:{old_hash}:{third_hash}",
        ):
            r_story.delete(dedupe_key)
            self.addCleanup(r_story.delete, dedupe_key)

        essay = self.make_story("guid-dedupe", title="GUID Dedupe Essay", domain="guiddedupe.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_guid = old_guid
        essay.story_hash = old_hash
        essay.save()

        queued_kwargs = []
        with patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued_kwargs.append(kwargs or {}),
        ):
            self.assertTrue(MTimelessStory.switch_story_guid(pub_feed.pk, old_hash, new_hash, new_guid))
            # Simulate a duplicate retry for the same old_hash->new_hash pair within the dedupe TTL window.
            essay.reload()
            essay.story_hash = old_hash
            essay.story_guid = old_guid
            essay.save()
            self.assertTrue(MTimelessStory.switch_story_guid(pub_feed.pk, old_hash, new_hash, new_guid))
            # A remap from the same old_hash to a different new_hash must still dispatch.
            essay.reload()
            essay.story_hash = old_hash
            essay.story_guid = old_guid
            essay.save()
            self.assertTrue(MTimelessStory.switch_story_guid(pub_feed.pk, old_hash, third_hash, third_guid))

        self.assertEqual(len(queued_kwargs), 2)
        self.assertEqual(queued_kwargs[0]["hash_map"], {old_hash: new_hash})
        self.assertEqual(queued_kwargs[1]["hash_map"], {old_hash: third_hash})
        self.assertIs(queued_kwargs[0].get("include_all_profiles"), False)

        # Executing the GUID-scoped sweep must not walk unrelated MTimelessUserProfile records.
        with patch.object(
            MTimelessUserProfile,
            "_migrate_redis_read_hashes",
            wraps=MTimelessUserProfile._migrate_redis_read_hashes,
        ) as mock_migrate:
            swept = MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**queued_kwargs[0])
        self.assertEqual(swept, 0)
        mock_migrate.assert_not_called()

    def test_async_retry_sweep_still_migrates_redis_read_state_when_profile_remap_raises(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User
        from mongoengine import OperationError

        from apps.reader.models import RUserStory
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import (
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            MTimelessUserProfile,
            filter_unread_story_hashes,
        )

        reader = User.objects.create_user(username="tl_retry_sweep_reader", password="pw")
        self.addCleanup(reader.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://retrysweep.example/feed.xml",
            feed_link="https://retrysweep.example/",
            feed_title="Retry Sweep Pub",
            num_subscribers=20,
            active_subscribers=15,
            fetched_once=True,
        )
        old_hash = MStory.ensure_story_hash("tag:retrysweep.example,2024:v1", pub_feed.pk)
        new_hash = MStory.ensure_story_hash("tag:retrysweep.example,2024:v2", pub_feed.pk)

        essay = self.make_story("retry-sweep", title="Retry Sweep Essay", domain="retrysweep.example")
        essay.story_feed_id = pub_feed.pk
        essay.story_hash = old_hash
        essay.save()
        MTimelessStory.register_timeless_feed_id(pub_feed.pk)

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{reader.pk}",
            f"RS:{reader.pk}:{pub_feed.pk}",
            f"lRS:{reader.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}",
        ):
            r_story.delete(key)
            self.addCleanup(r_story.delete, key)

        RUserStory.mark_story_hashes_read(reader.pk, [old_hash])
        self.assertTrue(r_story.sismember(f"RS:{reader.pk}", old_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", old_hash))

        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=OperationError("mongo still unavailable"),
        ):
            MTimelessUserProfile.sweep_redis_read_hashes_after_merge(
                hash_map={old_hash: new_hash},
                original_feed_id=pub_feed.pk,
                include_all_profiles=False,
                remap_profiles=True,
            )

        self.assertTrue(r_story.sismember(f"RS:{reader.pk}", new_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", new_hash))
        self.assertEqual(filter_unread_story_hashes(reader.pk, [new_hash]), [])

        # Calling the Celery task with include_all_profiles=True retries with include_all_profiles=False
        # so the global Redis sweep is not repeated on retries.
        from apps.timeless.tasks import MigrateTimelessMergeReadState

        class _RetrySentinel(Exception):
            pass

        captured_retry = {}

        def _fake_retry(exc=None, kwargs=None, countdown=None):
            captured_retry["exc"] = exc
            captured_retry["kwargs"] = kwargs
            captured_retry["countdown"] = countdown
            raise _RetrySentinel()

        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=OperationError("mongo still unavailable"),
        ), patch.object(MigrateTimelessMergeReadState, "retry", side_effect=_fake_retry):
            with self.assertRaises(_RetrySentinel):
                MigrateTimelessMergeReadState.run(
                    hash_map={old_hash: new_hash},
                    original_feed_id=pub_feed.pk,
                    include_all_profiles=True,
                    remap_profiles=True,
                )

        self.assertIs(captured_retry["kwargs"]["include_all_profiles"], False)
        self.assertIs(captured_retry["kwargs"]["remap_profiles"], True)
        self.assertGreaterEqual(captured_retry["countdown"], 10)

        # Transient RedisError during the TLRS:feed_users scan must also propagate so Celery retries
        # without repeating an already-completed global profile sweep.
        from redis.exceptions import RedisError

        captured_retry.clear()
        with patch("redis.Redis.sscan_iter", side_effect=RedisError("redis blip")), patch.object(
            MigrateTimelessMergeReadState, "retry", side_effect=_fake_retry
        ):
            with self.assertRaises(_RetrySentinel):
                MigrateTimelessMergeReadState.run(
                    hash_map={old_hash: new_hash},
                    original_feed_id=pub_feed.pk,
                    include_all_profiles=True,
                    remap_profiles=False,
                )
        self.assertIsInstance(captured_retry["exc"], RedisError)
        self.assertIs(captured_retry["kwargs"]["include_all_profiles"], False)
        self.assertIs(captured_retry["kwargs"]["remap_profiles"], False)

        # Transient PyMongoError during the global profile sweep must retry with include_all_profiles=True.
        from pymongo.errors import PyMongoError

        captured_retry.clear()
        with patch.object(
            MTimelessUserProfile, "ensure_indexes", side_effect=PyMongoError("mongo cursor failed")
        ), patch.object(MigrateTimelessMergeReadState, "retry", side_effect=_fake_retry):
            with self.assertRaises(_RetrySentinel):
                MigrateTimelessMergeReadState.run(
                    hash_map={old_hash: new_hash},
                    original_feed_id=pub_feed.pk,
                    include_all_profiles=True,
                    remap_profiles=False,
                )
        self.assertIsInstance(captured_retry["exc"], PyMongoError)
        self.assertIs(captured_retry["kwargs"]["include_all_profiles"], True)
        self.assertIs(captured_retry["kwargs"]["remap_profiles"], False)

        # A non-transient remap failure (e.g. ValueError) must not mask a transient profile-sweep
        # failure; the task must retry the transient sweep with retry_remap=False.
        captured_retry.clear()
        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=ValueError("bad hash payload"),
        ), patch.object(
            MTimelessUserProfile, "ensure_indexes", side_effect=PyMongoError("mongo cursor failed")
        ), patch.object(
            MigrateTimelessMergeReadState, "retry", side_effect=_fake_retry
        ):
            with self.assertRaises(_RetrySentinel):
                MigrateTimelessMergeReadState.run(
                    hash_map={old_hash: new_hash},
                    original_feed_id=pub_feed.pk,
                    include_all_profiles=True,
                    remap_profiles=True,
                )
        self.assertIsInstance(captured_retry["exc"], PyMongoError)
        self.assertIs(captured_retry["kwargs"]["include_all_profiles"], True)
        self.assertIs(captured_retry["kwargs"]["remap_profiles"], False)

    def test_upsert_reconciles_flaneur_url_hash_to_supplied_rss_identity_and_migrates_state(self):
        import redis
        from django.conf import settings

        from apps.reader.models import RUserStory
        from apps.rss_feeds.models import MStarredStory, MStory
        from apps.timeless.ingest import upsert_timeless_candidate
        from apps.timeless.models import (
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            MTimelessUserProfile,
        )
        from apps.timeless.views import _enrich_stories_for_user

        pub_feed = Feed.objects.create(
            feed_address="https://reconcile.example/feed.xml",
            feed_link="https://reconcile.example/",
            feed_title="Reconcile Journal",
            num_subscribers=80,
            active_subscribers=60,
            fetched_once=True,
        )
        agg_feed = Feed.objects.create(
            feed_address="https://otheragg.example/feed.xml",
            feed_link="https://otheragg.example/",
            feed_title="Other Aggregator",
            num_subscribers=20,
            active_subscribers=10,
            fetched_once=True,
        )

        permalink = "https://reconcile.example/essays/durable-craft"
        rss_guid = "tag:reconcile.example,2019:post-42"
        rss_hash = MStory.ensure_story_hash(rss_guid, pub_feed.pk)

        # Step 1: Flaneur ingests the essay first after its original MStory aged out,
        # so it initially gets a URL-derived hash/GUID.
        doc, created = upsert_timeless_candidate(
            url=permalink,
            title="Durable Craft",
            source="flaneur",
            flaneur_saves=10,
            words=1200,
        )
        self.assertTrue(created)
        url_hash = doc.story_hash
        self.assertNotEqual(url_hash, rss_hash)
        self.assertEqual(doc.story_guid, permalink)
        doc.fetch_status = "fetched"
        doc.set_sanitized_content("<p>Durable craft essay body for reconciliation test.</p>")
        doc.sync_derived_fields()
        doc.indexed_at = datetime.datetime.utcnow()
        doc.save()
        self.assertTrue(doc.is_active)

        # User had previously starred the RSS essay AND later voted/read the URL-hash Timeless copy.
        starred = MStarredStory(
            user_id=self.user.pk,
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2019, 6, 1, 12, 0, 0),
            story_title="Durable Craft",
            story_permalink=permalink,
            story_guid=rss_guid,
            story_hash=rss_hash,
            story_content="<p>Saved body</p>",
        )
        starred.save()
        self.addCleanup(starred.delete)

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(url_hash, 1)
        profile.mark_seen([url_hash])
        profile.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"lRS:{self.user.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{doc.story_feed_id}",
            f"TLsweep:guid:{url_hash}:{rss_hash}",
        ):
            r_story.delete(key)
            self.addCleanup(r_story.delete, key)

        RUserStory.mark_story_hashes_read(self.user.pk, [url_hash])

        # Step 2: sync_newsblur_evergreen discovers the saved RSS copy and supplies existing_identity.
        queued = []
        with patch(
            "apps.timeless.search.SearchTimelessStory.delete_story", return_value=True
        ) as mock_del, patch(
            "apps.timeless.search.SearchTimelessStory.index_story", return_value=True
        ) as mock_idx, patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued.append(kwargs or {}),
        ):
            reconciled, created2 = upsert_timeless_candidate(
                url=permalink,
                title="Durable Craft",
                source="newsblur",
                newsblur_saves=4,
                existing_identity={
                    "story_feed_id": pub_feed.pk,
                    "story_hash": rss_hash,
                    "story_guid": rss_guid,
                    "story_author_name": "Jane Author",
                },
            )

        self.assertFalse(created2)
        self.assertEqual(reconciled.story_hash, rss_hash)
        self.assertEqual(reconciled.story_feed_id, pub_feed.pk)
        self.assertEqual(reconciled.story_guid, rss_guid)
        self.assertEqual(reconciled.newsblur_saves, 4)
        self.assertEqual(reconciled.flaneur_saves, 10)
        self.assertIsNone(MTimelessStory.objects(story_hash=url_hash).first())
        mock_del.assert_called_once_with(url_hash)
        mock_idx.assert_called_once()
        self.assertEqual(len(queued), 1)
        self.assertIs(queued[0].get("include_all_profiles"), False)

        profile.reload()
        self.assertEqual(profile.votes.get(rss_hash), 1)
        self.assertNotIn(url_hash, profile.votes)
        self.assertIn(rss_hash, profile.seen_hashes)

        # _enrich_stories_for_user now matches the pre-existing MStarredStory and read state.
        from django.test import RequestFactory

        req = RequestFactory().get("/timeless/stories")
        req.user = self.user
        enriched, _feeds, _classifiers, _profiles = _enrich_stories_for_user(
            [reconciled], req, self.user, user_votes=profile.votes
        )
        self.assertEqual(len(enriched), 1)
        self.assertTrue(enriched[0]["starred"])
        self.assertEqual(enriched[0]["read_status"], 1)

        # A subsequent unrelated aggregator link must NOT hijack the reconciled RSS identity.
        agg_hash = MStory.ensure_story_hash("agg:item-99", agg_feed.pk)
        unchanged, created3 = upsert_timeless_candidate(
            url=permalink,
            title="Durable Craft",
            source="newsblur",
            newsblur_saves=2,
            existing_identity={
                "story_feed_id": agg_feed.pk,
                "story_hash": agg_hash,
                "story_guid": "agg:item-99",
            },
        )
        self.assertFalse(created3)
        self.assertEqual(unchanged.story_hash, rss_hash)
        self.assertEqual(unchanged.story_feed_id, pub_feed.pk)

    def test_empty_es_index_preserves_mongo_fallback_across_pages_and_chunks(self):
        from apps.timeless.search import SearchTimelessStory

        created = [
            self.make_story(
                f"unindexed-{i:02d}",
                title=f"Unindexed Essay {i:02d}",
                saves=200 - i,
            )
            for i in range(15)
        ]
        all_hashes = {s.story_hash for s in created}

        class _FakeIndices:
            def exists(self, _name):
                return True

        class _FakeES:
            def __init__(self, doc_count):
                self.doc_count = doc_count
                self.indices = _FakeIndices()

            def search(self, **_kwargs):
                return {"hits": {"total": {"value": 0}, "hits": []}}

            def count(self, **_kwargs):
                return {"count": self.doc_count}

        self.client.force_login(self.user)
        empty_es = _FakeES(doc_count=0)
        with patch.object(SearchTimelessStory, "ES", return_value=empty_es), patch(
            "apps.timeless.views.SHUFFLE_CHUNK_SIZE", 6
        ):
            # Stateless Top Saved paginates past page 1 via Mongo fallback while ES index is empty.
            top_seen = []
            for page in (1, 2, 3):
                resp = self.client.get("/timeless/stories", {"sort": "top", "page": page, "limit": 5})
                self.assertEqual(resp.status_code, 200)
                top_seen.extend(s["story_hash"] for s in resp.json()["stories"])
            self.assertEqual(len(top_seen), 15)
            self.assertEqual(set(top_seen), all_hashes)

            # Chunked Shuffle advances across multiple chunks (nonzero scan_offset) via Mongo fallback.
            shuffle_seen = []
            scan_offset = 0
            for page in range(1, 6):
                params = {"sort": "shuffle", "page": page, "limit": 5, "shuffle_seed": "empty-es"}
                if scan_offset:
                    params["scan_offset"] = scan_offset
                if shuffle_seen:
                    params["exclude_hashes[]"] = shuffle_seen[-6:]
                resp = self.client.get("/timeless/stories", params)
                self.assertEqual(resp.status_code, 200)
                payload = resp.json()
                batch = [s["story_hash"] for s in payload["stories"]]
                shuffle_seen.extend(batch)
                scan_offset = payload.get("next_scan_offset") or 0
                if not payload.get("has_more"):
                    break
            self.assertEqual(set(shuffle_seen), all_hashes)

        # Once ES is populated, an empty search response must return [] (not None) so pagination stops.
        populated_es = _FakeES(doc_count=50)
        with patch.object(SearchTimelessStory, "ES", return_value=populated_es):
            self.assertEqual(SearchTimelessStory.query_hashes(offset=20, limit=10), [])

    def test_sync_newsblur_evergreen_skips_unrelated_aggregator_reconcile_loops(self):
        from django.contrib.auth.models import User

        from apps.rss_feeds.models import MStarredStory, MStory
        from apps.timeless.ingest import sync_newsblur_evergreen, upsert_timeless_candidate

        u2 = User.objects.create_user(username="tl_aggloop_u2", password="pw")
        self.addCleanup(u2.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://reconcileloop.example/feed.xml",
            feed_link="https://reconcileloop.example/",
            feed_title="Reconcile Loop Pub",
            num_subscribers=40,
            active_subscribers=30,
            active=True,
            fetched_once=True,
        )
        agg_feed = Feed.objects.create(
            feed_address="https://aggloop.example/feed.xml",
            feed_link="https://aggloop.example/",
            feed_title="Agg Loop",
            num_subscribers=200,
            active_subscribers=150,
            active=True,
            fetched_once=True,
        )
        permalink = "https://reconcileloop.example/essays/steady"
        doc, created = upsert_timeless_candidate(
            url=permalink,
            title="Steady Essay",
            source="flaneur",
            flaneur_saves=5,
            newsblur_saves=5,
            words=900,
        )
        self.assertTrue(created)
        self.assertEqual(doc.story_feed_id, pub_feed.pk)

        agg_hash = MStory.ensure_story_hash("aggloop:item-1", agg_feed.pk)
        for uid in (self.user.pk, u2.pk):
            st = MStarredStory(
                user_id=uid,
                story_feed_id=agg_feed.pk,
                story_date=datetime.datetime(2024, 2, 1, 12, 0, 0),
                story_title="Steady Essay",
                story_permalink=permalink,
                story_guid="aggloop:item-1",
                story_hash=agg_hash,
                story_content="<p>Body</p>",
            )
            st.save()
            self.addCleanup(st.delete)

        with patch(
            "apps.timeless.ingest.upsert_timeless_candidate", wraps=upsert_timeless_candidate
        ) as mock_upsert:
            res = sync_newsblur_evergreen(limit=5, min_saves=2)

        self.assertEqual(res["updated"], 0)
        mock_upsert.assert_not_called()

    def test_publisher_mark_feed_read_and_mark_all_read_sync_timeless_read_state(self):
        import redis
        from django.conf import settings
        from django.test import RequestFactory

        from apps.reader.models import RUserStory, UserSubscription
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import (
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            filter_unread_story_hashes,
        )
        from apps.timeless.views import _enrich_stories_for_user

        pub_feed = Feed.objects.create(
            feed_address="https://bulkread.example/feed.xml",
            feed_link="https://bulkread.example/",
            feed_title="Bulk Read Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )
        sub = UserSubscription.objects.create(
            user=self.user,
            feed=pub_feed,
            mark_read_date=datetime.datetime(2020, 1, 1, 0, 0, 0),
            oldest_unread_story_date=datetime.datetime(2020, 1, 1, 0, 0, 0),
        )

        old_date = datetime.datetime(2024, 1, 10, 12, 0, 0)
        mid_date = datetime.datetime(2024, 6, 10, 12, 0, 0)
        new_date = datetime.datetime.utcnow() - datetime.timedelta(hours=2)

        old_essay = self.make_story("bulk-old", title="Old Essay", domain="bulkread.example")
        old_essay.story_feed_id = pub_feed.pk
        old_essay.story_hash = MStory.ensure_story_hash("bulk:old", pub_feed.pk)
        old_essay.story_date = old_date
        old_essay.save()

        mid_essay = self.make_story("bulk-mid", title="Mid Essay", domain="bulkread.example")
        mid_essay.story_feed_id = pub_feed.pk
        mid_essay.story_hash = MStory.ensure_story_hash("bulk:mid", pub_feed.pk)
        mid_essay.story_date = mid_date
        mid_essay.save()

        new_essay = self.make_story("bulk-new", title="New Essay", domain="bulkread.example")
        new_essay.story_feed_id = pub_feed.pk
        new_essay.story_hash = MStory.ensure_story_hash("bulk:new", pub_feed.pk)
        new_essay.story_date = new_date
        new_essay.save()
        MTimelessStory.register_timeless_feed_id(pub_feed.pk)

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for key in (
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{pub_feed.pk}",
            f"lRS:{self.user.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{pub_feed.pk}",
        ):
            r_story.delete(key)
            self.addCleanup(r_story.delete, key)

        # 0) Recount-driven mark_feed_read via calculate_feed_scores() reaching zero unread
        # (which calls mark_feed_read() with force=False) must NOT mark older Timeless essays read.
        sub.needs_unread_recalc = True
        sub.save()
        sub.calculate_feed_scores(silent=True, force=True)
        sub.needs_unread_recalc = True
        sub.save()
        sub.mark_feed_read(cutoff_date=old_date, force=False)
        self.assertEqual(
            filter_unread_story_hashes(
                self.user.pk, [old_essay.story_hash, mid_essay.story_hash, new_essay.story_hash]
            ),
            [old_essay.story_hash, mid_essay.story_hash, new_essay.story_hash],
        )
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", old_essay.story_hash))
        # Reset mark_read_date back before old_date so subsequent explicit bulk-read steps advance it.
        sub.mark_read_date = datetime.datetime(2020, 1, 1, 0, 0, 0)
        sub.oldest_unread_story_date = datetime.datetime(2020, 1, 1, 0, 0, 0)
        sub.save()

        # 1) Explicit mark_feed_read(force=True) through old_date -> old_essay becomes read in Timeless; mid/new stay unread.
        sub.mark_feed_read(cutoff_date=old_date, force=True)
        self.assertEqual(
            filter_unread_story_hashes(
                self.user.pk, [old_essay.story_hash, mid_essay.story_hash, new_essay.story_hash]
            ),
            [mid_essay.story_hash, new_essay.story_hash],
        )
        req = RequestFactory().get("/timeless/stories")
        req.user = self.user
        enriched, _, _, _ = _enrich_stories_for_user([old_essay, mid_essay], req, self.user)
        by_hash = {s["story_hash"]: s["read_status"] for s in enriched}
        self.assertEqual(by_hash[old_essay.story_hash], 1)
        self.assertEqual(by_hash[mid_essay.story_hash], 0)

        # 2) mark_all_as_read(days=1) marks mid_essay (older than 1 day) read while keeping 2h-old new_essay unread.
        self.client.force_login(self.user)
        resp = self.client.post("/reader/mark_all_as_read", {"days": 1})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            filter_unread_story_hashes(
                self.user.pk, [old_essay.story_hash, mid_essay.story_hash, new_essay.story_hash]
            ),
            [new_essay.story_hash],
        )

        # 3) Explicitly marking old_essay unread afterward removes it from TLRS so it returns to Unread.
        RUserStory.mark_story_hash_unread(self.user, old_essay.story_hash)
        self.assertEqual(
            filter_unread_story_hashes(self.user.pk, [old_essay.story_hash, mid_essay.story_hash]),
            [old_essay.story_hash],
        )

    def test_switch_feed_preserves_dup_stories_on_remap_error_and_recovers_on_retry(self):
        from redis.exceptions import LockError

        from apps.rss_feeds.models import MStory
        from apps.timeless.models import MTimelessStory, MTimelessUserProfile

        orig_feed = Feed.objects.create(
            feed_address="https://mergekeep.example/feed.xml",
            feed_link="https://mergekeep.example/",
            feed_title="Merge Keep",
            num_subscribers=100,
            active_subscribers=80,
            fetched_once=True,
        )
        dup_feed = Feed.objects.create(
            feed_address="https://mergedup.example/feed.xml",
            feed_link="https://mergedup.example/",
            feed_title="Merge Dup",
            num_subscribers=20,
            active_subscribers=10,
            fetched_once=True,
        )

        guid = "tag:mergedup.example,2024:essay-1"
        old_hash = MStory.feed_guid_hash_unsaved(dup_feed.pk, guid)
        new_hash = MStory.feed_guid_hash_unsaved(orig_feed.pk, guid)

        essay = self.make_story("merge-retry", title="Merge Retry Essay", domain="mergekeep.example")
        essay.story_feed_id = dup_feed.pk
        essay.story_guid = guid
        essay.story_hash = old_hash
        essay.save()

        profile = MTimelessUserProfile.get_or_create(self.user.pk)
        profile.set_vote(old_hash, 1)
        profile.mark_seen([old_hash])
        profile.save()

        # First attempt loses the merge lock during remap_story_hashes: dup story must NOT have moved yet.
        with patch(
            "apps.timeless.models.MTimelessUserProfile.remap_story_hashes",
            side_effect=LockError("lease lost during profile remap"),
        ):
            with self.assertRaises(LockError):
                MTimelessStory.switch_feed(orig_feed.pk, dup_feed.pk)

        still_dup = MTimelessStory.objects(story_feed_id=dup_feed.pk, story_hash=old_hash).first()
        self.assertIsNotNone(still_dup)
        self.assertIsNone(MTimelessStory.objects(story_hash=new_hash).first())

        # Second attempt succeeds cleanly: remaps profiles, moves the story, and queues the Redis sweep.
        queued = []
        with patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued.append(kwargs or {}),
        ):
            switched = MTimelessStory.switch_feed(orig_feed.pk, dup_feed.pk)

        self.assertEqual(switched, 1)
        self.assertIsNone(MTimelessStory.objects(story_feed_id=dup_feed.pk).first())
        self.assertIsNotNone(MTimelessStory.objects(story_feed_id=orig_feed.pk, story_hash=new_hash).first())
        self.assertEqual(len(queued), 1)
        self.assertEqual(queued[0]["hash_map"], {old_hash: new_hash})
        profile.reload()
        self.assertEqual(profile.votes.get(new_hash), 1)
        self.assertNotIn(old_hash, profile.votes)
        self.assertIn(new_hash, profile.seen_hashes)

    def test_identity_reconcile_migrates_and_merges_saved_and_shared_copies(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User
        from django.test import RequestFactory

        from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts, MStory
        from apps.social.models import MActivity, MSharedStory
        from apps.timeless.ingest import upsert_timeless_candidate
        from apps.timeless.views import _enrich_stories_for_user

        reader_only_url = User.objects.create_user(username="tl_reconcile_url_only", password="pw")
        reader_both = User.objects.create_user(username="tl_reconcile_collision", password="pw")
        reader_unrelated_guid = User.objects.create_user(
            username="tl_reconcile_unrelated_guid", password="pw"
        )
        self.addCleanup(reader_only_url.delete)
        self.addCleanup(reader_both.delete)
        self.addCleanup(reader_unrelated_guid.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://savemigrate.example/feed.xml",
            feed_link="https://savemigrate.example/",
            feed_title="Save Migrate Pub",
            num_subscribers=90,
            active_subscribers=70,
            fetched_once=True,
        )
        other_feed = Feed.objects.create(
            feed_address="https://otherpub.example/feed.xml",
            feed_link="https://otherpub.example/",
            feed_title="Other Pub",
            num_subscribers=50,
            active_subscribers=40,
            fetched_once=True,
        )

        permalink = "https://savemigrate.example/essays/preserved-notes"
        rss_guid = "post-7"
        rss_hash = MStory.ensure_story_hash(rss_guid, pub_feed.pk)

        doc, created = upsert_timeless_candidate(
            url=permalink,
            title="Preserved Notes",
            source="flaneur",
            flaneur_saves=8,
            words=1100,
        )
        self.assertTrue(created)
        url_feed_id = doc.story_feed_id
        url_hash = doc.story_hash
        self.assertNotEqual(url_hash, rss_hash)
        doc.fetch_status = "fetched"
        doc.set_sanitized_content("<p>Body for save and share migration test.</p>")
        doc.sync_derived_fields()
        doc.save()

        # Reader 1 saved (with tags, highlights, notes) and shared the URL-derived Timeless copy.
        s1_star = MStarredStory(
            user_id=reader_only_url.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            user_tags=["craft"],
            highlights=["A great line"],
            user_notes="Re-read this every year",
        )
        s1_star.save()
        s1_share = MSharedStory(
            user_id=reader_only_url.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            comments="Worth sharing",
            has_comments=True,
            liking_users=[self.user.pk],
        )
        s1_share.save()
        old_s1_guid_hash = s1_share.guid_hash

        # Unsaved copy (user_id=0) must be ignored safely.
        unsaved_copy = MStarredStory(
            user_id=0,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
        )
        unsaved_copy.save()

        # Reader 2 had BOTH an older RSS save/share AND a newer URL-derived Timeless save/share.
        s2_rss_star = MStarredStory(
            user_id=reader_both.pk,
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=rss_guid,
            story_hash=rss_hash,
            story_content="<p>Body</p>",
            user_tags=["essays"],
            highlights=["Original highlight"],
            user_notes="Original RSS note",
        )
        s2_rss_star.save()
        s2_url_star = MStarredStory(
            user_id=reader_both.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            user_tags=["timeless", "essays"],
            highlights=["Timeless highlight"],
            user_notes="Added while reading in Timeless",
        )
        s2_url_star.save()
        s2_rss_share = MSharedStory(
            user_id=reader_both.pk,
            story_feed_id=pub_feed.pk,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=rss_guid,
            story_hash=rss_hash,
            story_content="<p>Body</p>",
            comments="First share",
            has_comments=True,
            liking_users=[self.user.pk],
        )
        s2_rss_share.save()
        s2_url_share = MSharedStory(
            user_id=reader_both.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            comments="Second share note",
            has_comments=True,
            liking_users=[reader_only_url.pk],
        )
        s2_url_share.save()

        # Reader 3 saved an UNRELATED story from other_feed with the same short GUID ("post-7")
        # AND also saved our URL-derived Timeless essay. Reconciliation must preserve both without
        # merging the essay into the unrelated save.
        s3_unrelated = MStarredStory(
            user_id=reader_unrelated_guid.pk,
            story_feed_id=other_feed.pk,
            story_date=datetime.datetime(2019, 1, 1, 12, 0, 0),
            story_title="Unrelated Story",
            story_permalink="https://otherpub.example/unrelated",
            story_guid=rss_guid,
            story_hash=MStory.ensure_story_hash(rss_guid, other_feed.pk),
            story_content="<p>Other body</p>",
            user_tags=["other"],
        )
        s3_unrelated.save()
        s3_timeless = MStarredStory(
            user_id=reader_unrelated_guid.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2020, 4, 1, 12, 0, 0),
            story_title="Preserved Notes",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            user_tags=["preserved"],
        )
        s3_timeless.save()

        all_uids = [reader_only_url.pk, reader_both.pk, reader_unrelated_guid.pk]
        r_main = redis.Redis(connection_pool=settings.REDIS_POOL)
        r_hash = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        new_guid_hash = rss_hash.split(":", 1)[1]

        def _cleanup_all():
            MStarredStory.objects(user_id__in=all_uids).delete()
            MStarredStory.objects(pk=unsaved_copy.pk).delete()
            MStarredStoryCounts.objects(user_id__in=all_uids).delete()
            for sh in MSharedStory.objects(user_id__in=all_uids):
                sh.delete()
            MActivity.objects(user_id__in=all_uids).delete()
            r_main.delete(
                f"S:{url_feed_id}:{old_s1_guid_hash}",
                f"C:{url_feed_id}:{old_s1_guid_hash}",
                f"S:{pub_feed.pk}:{new_guid_hash}",
                f"C:{pub_feed.pk}:{new_guid_hash}",
            )
            for uid in all_uids:
                r_hash.delete(f"B:{uid}", f"zB:{uid}")

        self.addCleanup(_cleanup_all)

        with patch("apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async"):
            reconciled, created2 = upsert_timeless_candidate(
                url=permalink,
                title="Preserved Notes",
                source="newsblur",
                newsblur_saves=3,
                existing_identity={
                    "story_feed_id": pub_feed.pk,
                    "story_hash": rss_hash,
                    "story_guid": rss_guid,
                },
            )

        self.assertFalse(created2)
        self.assertEqual(reconciled.story_hash, rss_hash)

        # Unsaved user_id=0 copy was left untouched and did not generate counts.
        unsaved_copy.reload()
        self.assertEqual(unsaved_copy.story_hash, url_hash)
        self.assertEqual(MStarredStoryCounts.objects(user_id=0).count(), 0)

        # Reader 1's save and share moved cleanly to the RSS identity, stale Redis/activity
        # entries were removed, and enrichment surfaces the save + share.
        r1_stars = list(MStarredStory.objects(user_id=reader_only_url.pk))
        self.assertEqual(len(r1_stars), 1)
        self.assertEqual(r1_stars[0].story_hash, rss_hash)
        self.assertEqual(r1_stars[0].story_guid, rss_guid)
        self.assertEqual(r1_stars[0].story_feed_id, pub_feed.pk)
        self.assertEqual(r1_stars[0].user_tags, ["craft"])
        self.assertEqual(r1_stars[0].highlights, ["A great line"])
        self.assertEqual(r1_stars[0].user_notes, "Re-read this every year")

        r1_shares = list(MSharedStory.objects(user_id=reader_only_url.pk))
        self.assertEqual(len(r1_shares), 1)
        self.assertEqual(r1_shares[0].story_hash, rss_hash)
        self.assertEqual(r1_shares[0].story_guid, rss_guid)
        self.assertEqual(r1_shares[0].comments, "Worth sharing")
        self.assertFalse(r_main.sismember(f"S:{url_feed_id}:{old_s1_guid_hash}", reader_only_url.pk))
        self.assertFalse(r_main.sismember(f"C:{url_feed_id}:{old_s1_guid_hash}", reader_only_url.pk))
        self.assertTrue(r_main.sismember(f"S:{pub_feed.pk}:{new_guid_hash}", reader_only_url.pk))
        self.assertTrue(r_main.sismember(f"C:{pub_feed.pk}:{new_guid_hash}", reader_only_url.pk))
        self.assertFalse(r_hash.sismember(f"B:{reader_only_url.pk}", url_hash))
        self.assertTrue(r_hash.sismember(f"B:{reader_only_url.pk}", rss_hash))
        self.assertEqual(
            MActivity.objects(
                user_id=reader_only_url.pk,
                category="sharedstory",
                story_feed_id=url_feed_id,
                content_id=permalink,
            ).count(),
            0,
        )

        req = RequestFactory().get("/timeless/stories")
        req.user = reader_only_url
        enriched, _, _, _ = _enrich_stories_for_user([reconciled], req, reader_only_url)
        self.assertTrue(enriched[0]["starred"])
        self.assertEqual(enriched[0]["user_tags"], ["craft"])
        self.assertEqual(enriched[0]["highlights"], ["A great line"])
        self.assertEqual(enriched[0]["user_notes"], "Re-read this every year")
        self.assertIn(reader_only_url.pk, enriched[0].get("share_user_ids", []))

        # Reader 2's colliding save and share merged cleanly into a single RSS copy each.
        r2_stars = list(MStarredStory.objects(user_id=reader_both.pk))
        self.assertEqual(len(r2_stars), 1)
        self.assertEqual(r2_stars[0].story_hash, rss_hash)
        self.assertEqual(r2_stars[0].user_tags, ["essays", "timeless"])
        self.assertEqual(r2_stars[0].highlights, ["Original highlight", "Timeless highlight"])
        self.assertIn("Original RSS note", r2_stars[0].user_notes)
        self.assertIn("Added while reading in Timeless", r2_stars[0].user_notes)

        r2_shares = list(MSharedStory.objects(user_id=reader_both.pk))
        self.assertEqual(len(r2_shares), 1)
        self.assertEqual(r2_shares[0].story_hash, rss_hash)
        self.assertIn("First share", r2_shares[0].comments)
        self.assertIn("Second share note", r2_shares[0].comments)
        self.assertEqual(set(r2_shares[0].liking_users), {self.user.pk, reader_only_url.pk})

        # Reader 3's unrelated save on other_feed is untouched, and their conflicting Timeless
        # save is left on its valid URL-derived identity (never written with a mismatched hash
        # that MStarredStory.save() would silently overwrite).
        r3_stars = list(MStarredStory.objects(user_id=reader_unrelated_guid.pk))
        self.assertEqual(len(r3_stars), 2)
        by_feed = {st.story_feed_id: st for st in r3_stars}
        self.assertEqual(by_feed[other_feed.pk].user_tags, ["other"])
        self.assertEqual(by_feed[other_feed.pk].story_guid, rss_guid)
        untouched = by_feed[url_feed_id]
        self.assertEqual(untouched.story_hash, url_hash)
        self.assertEqual(untouched.story_guid, permalink)
        self.assertEqual(untouched.user_tags, ["preserved"])
        # Editing and saving the untouched copy must keep its hash valid and never raise NotUniqueError.
        untouched.user_tags = ["preserved", "edited"]
        untouched.save()
        untouched.reload()
        self.assertEqual(untouched.story_hash, url_hash)

        # MStarredStory lookup by story_hash must use the dedicated story_hash_1 index (no feed scan).
        MStarredStory.ensure_indexes()
        explain = MStarredStory.objects(story_hash=rss_hash, user_id__gt=0).explain()
        winning = explain.get("queryPlanner", {}).get("winningPlan", {})
        self.assertIn("story_hash_1", str(winning))

    def test_chained_hash_migrations_out_of_order_sweep_resolves_to_terminal_hash(self):
        import redis
        from django.conf import settings
        from django.contrib.auth.models import User

        from apps.rss_feeds.models import MStory
        from apps.timeless.models import (
            TIMELESS_HASH_REDIRECT_PREFIX,
            TIMELESS_READ_FEED_USERS_PREFIX,
            TIMELESS_READ_KEY_PREFIX,
            MTimelessStory,
            MTimelessUserProfile,
            filter_unread_story_hashes,
            persist_timeless_read_hashes,
        )

        reader = User.objects.create_user(username="tl_chained_sweep_reader", password="pw")
        self.addCleanup(reader.delete)

        feed_a = Feed.objects.create(
            feed_address="https://chain-a.example/rss",
            feed_link="https://chain-a.example/",
            feed_title="Chain A",
            num_subscribers=25,
            active_subscribers=20,
            fetched_once=True,
        )
        feed_b = Feed.objects.create(
            feed_address="https://chain-b.example/rss",
            feed_link="https://chain-b.example/",
            feed_title="Chain B",
            num_subscribers=35,
            active_subscribers=30,
            fetched_once=True,
        )
        feed_c = Feed.objects.create(
            feed_address="https://chain-c.example/rss",
            feed_link="https://chain-c.example/",
            feed_title="Chain C",
            num_subscribers=55,
            active_subscribers=45,
            fetched_once=True,
        )

        guid = "https://chain-a.example/essays/chained"
        hash_a = MStory.ensure_story_hash(guid, feed_a.pk)
        hash_b = MStory.ensure_story_hash(guid, feed_b.pk)
        hash_c = MStory.ensure_story_hash(guid, feed_c.pk)

        doc = MTimelessStory(
            story_hash=hash_a,
            story_feed_id=feed_a.pk,
            story_guid=guid,
            story_permalink=guid,
            site_domain="chain-a.example",
            site_name="Chain A",
            story_title="Chained Essay",
            story_date=datetime.datetime(2021, 5, 1, 12, 0, 0),
            fetch_status="fetched",
            is_active=True,
        )
        doc.set_sanitized_content("<p>Chained essay body.</p>")
        doc.sync_derived_fields()
        doc.save()
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        r_story.delete(
            f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}",
            f"RS:{reader.pk}",
            f"RS:{reader.pk}:{feed_a.pk}",
            f"RS:{reader.pk}:{feed_b.pk}",
            f"RS:{reader.pk}:{feed_c.pk}",
            f"lRS:{reader.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_a.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_b.pk}",
            f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_c.pk}",
            f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_a}",
            f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_b}",
            f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_c}",
        )
        self.addCleanup(
            lambda: r_story.delete(
                f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}",
                f"RS:{reader.pk}",
                f"RS:{reader.pk}:{feed_a.pk}",
                f"RS:{reader.pk}:{feed_b.pk}",
                f"RS:{reader.pk}:{feed_c.pk}",
                f"lRS:{reader.pk}",
                f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_a.pk}",
                f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_b.pk}",
                f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_c.pk}",
                f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_a}",
                f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_b}",
                f"{TIMELESS_HASH_REDIRECT_PREFIX}{hash_c}",
            )
        )

        # Profile-less reader marks A read (durable TLRS + RS + lRS, no MTimelessUserProfile).
        persist_timeless_read_hashes(reader.pk, [hash_a], r=r_story)
        r_story.sadd(f"RS:{reader.pk}", hash_a)
        r_story.sadd(f"RS:{reader.pk}:{feed_a.pk}", hash_a)
        r_story.rpush(f"lRS:{reader.pk}", hash_a)
        self.assertIsNone(MTimelessUserProfile.objects(user_id=reader.pk).first())

        queued = []
        with patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued.append(dict(kwargs or {})),
        ):
            # Merge 1: feed_a -> feed_b (A -> B), sweep stays queued/delayed.
            MTimelessStory.switch_feed(feed_b.pk, feed_a.pk)
            # Merge 2: feed_b -> feed_c (B -> C), sweep runs FIRST before Merge 1's sweep!
            MTimelessStory.switch_feed(feed_c.pk, feed_b.pk)

        self.assertEqual(len(queued), 2)
        sweep_ab, sweep_bc = queued[0], queued[1]

        # Run B -> C sweep FIRST, then delayed A -> B sweep SECOND.
        MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**sweep_bc)
        MTimelessUserProfile.sweep_redis_read_hashes_after_merge(**sweep_ab)

        # Durable TLRS, RS, feed-scoped RS, lRS, and TLRS:feed_users must all land on terminal C!
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_a))
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_b))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_c))
        self.assertTrue(r_story.sismember(f"RS:{reader.pk}", hash_c))
        self.assertTrue(r_story.sismember(f"RS:{reader.pk}:{feed_c.pk}", hash_c))
        self.assertFalse(r_story.sismember(f"RS:{reader.pk}:{feed_b.pk}", hash_b))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_FEED_USERS_PREFIX}{feed_c.pk}", str(reader.pk)))
        self.assertEqual(filter_unread_story_hashes(reader.pk, [hash_c]), [])
        lrs_vals = [
            v.decode("utf-8") if isinstance(v, bytes) else str(v)
            for v in r_story.lrange(f"lRS:{reader.pk}", 0, -1)
        ]
        self.assertEqual(lrs_vals, [hash_c])

        # Delayed recording of A->B must NOT wipe an already-recorded forward B->C redirect.
        MTimelessUserProfile.record_hash_redirects({hash_a: hash_b}, r=r_story)
        self.assertEqual(
            MTimelessUserProfile.resolve_terminal_hash_map({hash_a: hash_b}, r=r_story),
            {hash_a: hash_c},
        )

        # Flip-back cycle safety: if C flips back to B, a delayed B->C sweep must resolve B->B
        # (no-op) and must not move B back to stale C.
        MTimelessUserProfile.record_hash_redirects({hash_c: hash_b}, r=r_story)
        self.assertEqual(
            MTimelessUserProfile.resolve_terminal_hash_map({hash_b: hash_c}, r=r_story),
            {hash_b: hash_b},
        )
        r_story.srem(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_c)
        r_story.sadd(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_b)
        MTimelessUserProfile._migrate_redis_read_hashes([reader.pk], {hash_b: hash_c}, feed_c.pk)
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_b))
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{reader.pk}", hash_c))

    def test_trim_read_stories_skips_timeless_mongo_lookup_for_ordinary_feeds(self):
        import redis
        from django.conf import settings

        from apps.reader.models import UserSubscription
        from apps.rss_feeds.models import MStory
        from apps.timeless.models import TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_READ_KEY_PREFIX, MTimelessStory

        ordinary_feed = Feed.objects.create(
            feed_address="https://ordinary-trim.example/rss",
            feed_link="https://ordinary-trim.example/",
            feed_title="Ordinary Trim Feed",
            num_subscribers=20,
            active_subscribers=15,
            fetched_once=True,
        )
        timeless_feed = Feed.objects.create(
            feed_address="https://timeless-trim.example/rss",
            feed_link="https://timeless-trim.example/",
            feed_title="Timeless Trim Feed",
            num_subscribers=40,
            active_subscribers=30,
            fetched_once=True,
        )
        sub_ordinary = UserSubscription.objects.create(user=self.user, feed=ordinary_feed)
        sub_timeless = UserSubscription.objects.create(user=self.user, feed=timeless_feed)

        ordinary_hash = MStory.ensure_story_hash("https://ordinary-trim.example/1", ordinary_feed.pk)
        timeless_guid = "https://timeless-trim.example/essays/durable"
        timeless_hash = MStory.ensure_story_hash(timeless_guid, timeless_feed.pk)

        doc = MTimelessStory(
            story_hash=timeless_hash,
            story_feed_id=timeless_feed.pk,
            story_guid=timeless_guid,
            story_permalink=timeless_guid,
            site_domain="timeless-trim.example",
            site_name="Timeless Trim Feed",
            story_title="Durable Essay",
            story_date=datetime.datetime(2020, 6, 1, 12, 0, 0),
            fetch_status="fetched",
            is_active=True,
        )
        doc.set_sanitized_content("<p>Durable essay body.</p>")
        doc.sync_derived_fields()
        doc.save()

        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        keys_to_clean = [
            f"RS:{self.user.pk}",
            f"RS:{self.user.pk}:{ordinary_feed.pk}",
            f"RS:{self.user.pk}:{timeless_feed.pk}",
            f"F:{ordinary_feed.pk}",
            f"F:{timeless_feed.pk}",
            f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}",
            TIMELESS_FEED_IDS_CACHE_KEY,
        ]
        r_story.delete(*keys_to_clean)
        self.addCleanup(lambda: r_story.delete(*keys_to_clean))

        r_story.sadd(f"RS:{self.user.pk}", ordinary_hash, timeless_hash)
        r_story.sadd(f"RS:{self.user.pk}:{ordinary_feed.pk}", ordinary_hash)
        r_story.sadd(f"RS:{self.user.pk}:{timeless_feed.pk}", timeless_hash)

        # Warm the Timeless feed-id set from real MongoDB before verifying ordinary feeds skip Mongo.
        self.assertEqual(MTimelessStory.filter_hashes_in_timeless_feeds([timeless_hash]), [timeless_hash])
        mongo_calls = []
        with patch.object(
            MTimelessStory,
            "objects",
            side_effect=lambda *args, **kwargs: mongo_calls.append((args, kwargs)) or [],
        ):
            sub_ordinary.trim_read_stories(r=r_story)
        self.assertEqual(mongo_calls, [])
        self.assertFalse(r_story.sismember(f"RS:{self.user.pk}:{ordinary_feed.pk}", ordinary_hash))
        self.assertFalse(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", ordinary_hash))

        # Timeless feed still preserves its stale read hash into durable TLRS before trimming RS.
        sub_timeless.trim_read_stories(r=r_story)
        self.assertFalse(r_story.sismember(f"RS:{self.user.pk}:{timeless_feed.pk}", timeless_hash))
        self.assertTrue(r_story.sismember(f"{TIMELESS_READ_KEY_PREFIX}{self.user.pk}", timeless_hash))

    def test_poll_timeless_batches_retries_inactive_es_cleanup_when_processed_is_zero(self):
        from apps.timeless.models import MTimelessStory
        from apps.timeless.tasks import PollTimelessBatches

        story1 = self.make_story("pending-es-delete-1", title="Deactivated Essay 1")
        story1.is_active = False
        story1.indexed_at = datetime.datetime(2025, 1, 1, 12, 0, 0)
        story1.save()
        story2 = self.make_story("pending-es-delete-2", title="Deactivated Essay 2")
        story2.is_active = False
        story2.indexed_at = datetime.datetime(2025, 1, 2, 12, 0, 0)
        story2.save()

        # During an ES outage, PollTimelessBatches must break on the first failed delete
        # instead of retrying all pending docs and stalling cron_queue.
        failed_calls = []
        with patch(
            "apps.timeless.enrich.poll_haiku_batches", return_value={"processed": 0, "batches": 0}
        ), patch(
            "apps.timeless.search.SearchTimelessStory.delete_story",
            side_effect=lambda h: failed_calls.append(h) or False,
        ), patch.object(
            MTimelessStory, "invalidate_theme_counts_cache"
        ) as mock_invalidate_fail:
            res_fail = PollTimelessBatches()

        self.assertEqual(len(failed_calls), 1)
        self.assertEqual(res_fail["removed"], 0)
        mock_invalidate_fail.assert_not_called()
        story1.reload()
        story2.reload()
        self.assertIsNotNone(story1.indexed_at)
        self.assertIsNotNone(story2.indexed_at)

        # Once ES recovers, the next poll removes both pending inactive docs even when processed=0.
        deleted_hashes = []
        with patch(
            "apps.timeless.enrich.poll_haiku_batches", return_value={"processed": 0, "batches": 0}
        ), patch(
            "apps.timeless.search.SearchTimelessStory.delete_story",
            side_effect=lambda h: deleted_hashes.append(h) or True,
        ), patch.object(
            MTimelessStory, "invalidate_theme_counts_cache"
        ) as mock_invalidate:
            res = PollTimelessBatches()

        self.assertEqual(set(deleted_hashes), {story1.story_hash, story2.story_hash})
        self.assertEqual(res["removed"], 2)
        self.assertEqual(res["indexed"], 0)
        story1.reload()
        story2.reload()
        self.assertIsNone(story1.indexed_at)
        self.assertIsNone(story2.indexed_at)
        mock_invalidate.assert_called_once()

    def test_identity_reconcile_retains_and_retries_failed_saved_shared_migration(self):
        from django.contrib.auth.models import User
        from django.test import RequestFactory
        from mongoengine import OperationError

        from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts, MStory
        from apps.timeless.ingest import (
            _record_pending_identity_migration,
            retry_pending_identity_migrations,
            upsert_timeless_candidate,
        )
        from apps.timeless.models import MAX_IDENTITY_MIGRATION_ATTEMPTS, MTimelessIdentityMigration
        from apps.timeless.views import _enrich_stories_for_user

        reader = User.objects.create_user(username="tl_retry_save_reader", password="pw")
        self.addCleanup(reader.delete)

        pub_feed = Feed.objects.create(
            feed_address="https://retry-mig.example/feed.xml",
            feed_link="https://retry-mig.example/",
            feed_title="Retry Mig Pub",
            num_subscribers=80,
            active_subscribers=60,
            fetched_once=True,
        )

        permalink = "https://retry-mig.example/essays/durable-save"
        rss_guid = "tag:retry-mig.example,2021:essay-42"
        rss_hash = MStory.ensure_story_hash(rss_guid, pub_feed.pk)

        doc, created = upsert_timeless_candidate(
            url=permalink,
            title="Durable Save",
            source="flaneur",
            flaneur_saves=10,
            words=1200,
        )
        self.assertTrue(created)
        url_feed_id = doc.story_feed_id
        url_hash = doc.story_hash
        doc.fetch_status = "fetched"
        doc.set_sanitized_content("<p>Essay body for retryable migration test.</p>")
        doc.sync_derived_fields()
        doc.save()

        star = MStarredStory(
            user_id=reader.pk,
            story_feed_id=url_feed_id,
            story_date=datetime.datetime(2021, 3, 1, 12, 0, 0),
            story_title="Durable Save",
            story_permalink=permalink,
            story_guid=permalink,
            story_hash=url_hash,
            story_content="<p>Body</p>",
            user_tags=["durable"],
            highlights=["Key quote"],
        )
        star.save()
        self.addCleanup(lambda: MStarredStory.objects(user_id=reader.pk).delete())
        self.addCleanup(lambda: MStarredStoryCounts.objects(user_id=reader.pk).delete())
        self.addCleanup(lambda: MTimelessIdentityMigration.objects().delete())

        # An in-progress "preparing" record whose old_hash is still live must be deferred (NOT
        # deleted) when a concurrent sweep runs during reconciliation.
        prep_rec = _record_pending_identity_migration(
            url_feed_id, url_hash, pub_feed.pk, rss_hash, rss_guid, status="preparing"
        )
        self.assertIsNotNone(prep_rec)
        concurrent_sweep = retry_pending_identity_migrations(limit=50)
        self.assertEqual(concurrent_sweep["completed"], 0)
        self.assertEqual(concurrent_sweep["remaining"], 1)
        self.assertIsNotNone(
            MTimelessIdentityMigration.objects(old_hash=url_hash, target_hash=rss_hash).first()
        )
        star.reload()
        self.assertEqual(star.story_hash, url_hash)

        queued_kwargs = []
        # Simulate a transient MongoDB error inside MStarredStory.save() during initial migration.
        with patch.object(
            MStarredStory, "save", side_effect=OperationError("transient mongo write error")
        ), patch(
            "apps.timeless.tasks.MigrateTimelessMergeReadState.apply_async",
            side_effect=lambda kwargs=None, **_: queued_kwargs.append(dict(kwargs or {})),
        ):
            reconciled, _ = upsert_timeless_candidate(
                url=permalink,
                title="Durable Save",
                source="newsblur",
                newsblur_saves=4,
                existing_identity={
                    "story_feed_id": pub_feed.pk,
                    "story_hash": rss_hash,
                    "story_guid": rss_guid,
                },
            )

        self.assertEqual(reconciled.story_hash, rss_hash)
        self.assertTrue(queued_kwargs[0].get("retry_saved_shared"))

        # Durable migration record was promoted to pending and retained on transient failure.
        pending = MTimelessIdentityMigration.objects(old_hash=url_hash, target_hash=rss_hash).first()
        self.assertIsNotNone(pending)
        self.assertEqual(pending.status, "pending")
        self.assertEqual(pending.attempts, 1)
        star.reload()
        self.assertEqual(star.story_hash, url_hash)

        # Failing older record rotates behind newer ones by updated_at (limit=1 does not starve)
        # even while still pending, and marks itself exhausted once MAX_IDENTITY_MIGRATION_ATTEMPTS hits.
        bad_old_hash = f"{url_feed_id}:bad001"
        bad_target_hash = f"{pub_feed.pk}:bad002"
        older_ts = datetime.datetime.utcnow() - datetime.timedelta(minutes=30)
        bad_rec = MTimelessIdentityMigration(
            old_feed_id=url_feed_id,
            old_hash=bad_old_hash,
            target_feed_id=pub_feed.pk,
            target_hash=bad_target_hash,
            target_guid="tag:retry-mig.example,2021:bad",
            status="pending",
            attempts=1,
            created_at=older_ts,
            updated_at=older_ts,
        )
        bad_rec.save()

        # Pass 1 (limit=1): bad_rec has older updated_at, fails, stays pending, and rotates to back.
        with patch("apps.timeless.ingest._migrate_saved_and_shared_stories", return_value=False):
            pass1 = retry_pending_identity_migrations(limit=1)
        self.assertEqual(pass1["remaining"], 1)
        bad_rec.reload()
        self.assertEqual(bad_rec.status, "pending")
        self.assertEqual(bad_rec.attempts, 2)
        self.assertGreater(bad_rec.updated_at, pending.updated_at)

        # Pass 2 (limit=1): pending record is now first in updated_at order and migrates the star!
        retry_res = retry_pending_identity_migrations(limit=1)
        self.assertEqual(retry_res["completed"], 1)
        self.assertEqual(retry_res["remaining"], 0)
        self.assertIsNone(MTimelessIdentityMigration.objects(old_hash=url_hash, target_hash=rss_hash).first())

        # Exhaustion cap stops permanently failing records after MAX_IDENTITY_MIGRATION_ATTEMPTS.
        MTimelessIdentityMigration.objects(pk=bad_rec.pk).update_one(
            set__attempts=MAX_IDENTITY_MIGRATION_ATTEMPTS - 1
        )
        with patch("apps.timeless.ingest._migrate_saved_and_shared_stories", return_value=False):
            retry_pending_identity_migrations(limit=1)
        bad_rec.reload()
        self.assertEqual(bad_rec.status, "exhausted")
        self.assertEqual(bad_rec.attempts, MAX_IDENTITY_MIGRATION_ATTEMPTS)
        self.assertEqual(retry_pending_identity_migrations(limit=10), {"completed": 0, "remaining": 0})

        star.reload()
        self.assertEqual(star.story_hash, rss_hash)
        self.assertEqual(star.story_guid, rss_guid)
        self.assertEqual(star.story_feed_id, pub_feed.pk)
        self.assertEqual(star.user_tags, ["durable"])
        self.assertEqual(star.highlights, ["Key quote"])

        req = RequestFactory().get("/timeless/stories")
        req.user = reader
        enriched, _, _, _ = _enrich_stories_for_user([reconciled], req, reader)
        self.assertTrue(enriched[0]["starred"])
        self.assertEqual(enriched[0]["user_tags"], ["durable"])
