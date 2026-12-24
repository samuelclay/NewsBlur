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
from apps.timeless.models import (
    MTimelessBatchJob,
    MTimelessStory,
    MTimelessUserProfile,
    MTimelessValueModel,
)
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

    def tearDown(self):
        MTimelessStory.objects.delete()
        MTimelessUserProfile.objects.delete()
        MTimelessBatchJob.objects.delete()
        MTimelessValueModel.objects.delete()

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
