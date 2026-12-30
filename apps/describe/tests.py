"""apps/describe/tests.py: Describe feed search with the LLM, embeddings, ES and web hunt mocked."""

import datetime
import ipaddress
import re
import socket
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import requests
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from mongoengine import NotUniqueError

from apps.describe.models import (
    HISTORY_LIMIT,
    MAX_RESULTS,
    SOURCE_INDEX,
    SOURCE_WEB,
    STALE_AFTER_SECONDS,
    STATUS_COMPLETE,
    STATUS_ERROR,
    MDescribeResult,
    MDescribeSearch,
    MDescribeUsage,
    hydrate_results,
    make_unsaved_row,
    sort_results,
)
from apps.describe.pipeline import DescribeFeedSearch, parse_json, site_host
from apps.describe.usage import (
    TIER_ARCHIVE,
    TIER_FREE,
    TIER_PREMIUM,
    TIER_PRO,
    DescribeUsageTracker,
)
from apps.rss_feeds.models import Feed
from utils import json_functions as json


def make_user(username, premium=False, archive=False, pro=False):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="pw")
    profile = user.profile
    profile.is_premium = premium or archive or pro
    profile.is_archive = archive or pro
    profile.is_pro = pro
    profile.save()
    return user


def make_feed(index, title=None, link=None):
    return Feed.objects.create(
        feed_address=f"https://site{index}.example.com/rss.xml",
        feed_link=link or f"https://site{index}.example.com/",
        feed_title=title or f"Site {index}",
        num_subscribers=5,
    )


def es_hit(feed, similarity):
    return {"_source": {"feed_id": feed.pk}, "_score": 1.0 + similarity}


class DescribeMongoTestCase(TestCase):
    def setUp(self):
        MDescribeResult.objects.delete()
        MDescribeSearch.objects.delete()
        MDescribeUsage.objects.delete()

    def tearDown(self):
        MDescribeResult.objects.delete()
        MDescribeSearch.objects.delete()
        MDescribeUsage.objects.delete()


class Test_DescribeUsageTracker(DescribeMongoTestCase):
    def test_free_and_premium_plans_do_not_include_describe(self):
        # Describe is part of Premium Archive and Premium Pro.
        for name, kwargs, tier in (
            ("free_user", {}, TIER_FREE),
            ("premium_user", {"premium": True}, TIER_PREMIUM),
        ):
            with self.subTest(tier=tier):
                tracker = DescribeUsageTracker(make_user(name, **kwargs))
                allowed, message = tracker.can_use()
                self.assertFalse(allowed)
                self.assertIn("Premium Archive", message)
                self.assertEqual(tracker.plan_tier, tier)
                self.assertEqual(tracker.snapshot()["limit"], 0)

    def test_archive_and_pro_plans_stop_at_ten_searches_a_day(self):
        for name, kwargs, tier in (
            ("archive_user", {"archive": True}, TIER_ARCHIVE),
            ("pro_user", {"pro": True}, TIER_PRO),
        ):
            with self.subTest(tier=tier):
                tracker = DescribeUsageTracker(make_user(name, **kwargs))
                self.assertEqual(tracker.plan_tier, tier)
                for _ in range(10):
                    self.assertTrue(tracker.can_use()[0])
                    tracker.record_usage(search_id="abc", request_id="req")
                allowed, message = tracker.can_use()
                self.assertFalse(allowed)
                self.assertIn("10", message)
                self.assertEqual(tracker.snapshot()["remaining"], 0)

    def test_denied_attempts_do_not_count_against_the_quota(self):
        tracker = DescribeUsageTracker(make_user("archive_denied", archive=True))
        tracker.record_denied(search_id="abc", request_id="req")
        self.assertEqual(tracker.daily_count(), 0)


class Test_DescribeSearchHistory(DescribeMongoTestCase):
    def test_history_is_capped_at_the_limit(self):
        user = make_user("history_user", archive=True)
        for index in range(HISTORY_LIMIT + 5):
            MDescribeSearch.start(user.pk, f"prompt {index}", f"request-{index:03d}")
        self.assertEqual(MDescribeSearch.objects(user_id=user.pk).count(), HISTORY_LIMIT)
        prompts = [search["prompt"] for search in MDescribeSearch.history_for_user(user.pk)]
        self.assertEqual(prompts[0], f"prompt {HISTORY_LIMIT + 4}")
        self.assertNotIn("prompt 0", prompts)

    def test_rerun_replaces_the_entry_in_place(self):
        user = make_user("rerun_user", archive=True)
        first = MDescribeSearch.start(user.pk, "ios app reviews", "request-0001")
        first.results = [{"feed_id": 1, "judged": True, "score": 9}]
        first.mark_complete()
        other = MDescribeSearch.start(user.pk, "other prompt", "request-0002")
        # Mongo stores datetimes at millisecond resolution; separate created_date so fast runs don't tie.
        other.update(set__created_date=other.created_date - datetime.timedelta(seconds=1))

        rerun = MDescribeSearch.start(user.pk, "ios app reviews", "request-0003", search_id=str(first.id))
        self.assertEqual(rerun.id, first.id)
        self.assertEqual(rerun.results, [])
        self.assertEqual(rerun.status, "queued")
        self.assertEqual(MDescribeSearch.objects(user_id=user.pk).count(), 2)
        self.assertEqual(MDescribeSearch.history_for_user(user.pk)[0]["id"], str(first.id))

    def test_for_user_rejects_other_users_and_bad_ids(self):
        owner = make_user("owner_user", archive=True)
        other = make_user("other_user", archive=True)
        search = MDescribeSearch.start(owner.pk, "prompt", "request-0001")
        self.assertIsNone(MDescribeSearch.for_user(other.pk, str(search.id)))
        self.assertIsNone(MDescribeSearch.for_user(owner.pk, "not-an-id"))
        self.assertIsNotNone(MDescribeSearch.for_user(owner.pk, str(search.id)))

    def test_sort_results_puts_judged_feeds_first_by_score(self):
        rows = [
            {"feed_id": 1, "judged": False, "score": None, "similarity": 0.9},
            {"feed_id": 2, "judged": True, "score": 6, "similarity": 0.2},
            {"feed_id": 3, "judged": True, "score": 9, "similarity": 0.1},
            {"feed_id": 4, "judged": False, "score": None, "similarity": 0.5},
        ]
        self.assertEqual([row["feed_id"] for row in sort_results(rows)], [3, 2, 1, 4])


class Test_DescribeViews(DescribeMongoTestCase):
    def setUp(self):
        super().setUp()
        self.user = make_user("views_user", archive=True)
        self.client.login(username="views_user", password="pw")

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_shared_link_outlives_history_and_only_exposes_finished_results(self, enqueue):
        prompt = "trail journals from long distance hikers"
        feed = make_feed(1)
        search = MDescribeSearch.start(self.user.pk, prompt, "owner-request")
        search.results = [{"feed_id": feed.pk}]
        search.mark_running()
        url = "/discover/describe/lookup"
        resumed = json.decode(self.client.get(url, {"prompt": prompt}).content)["search"]
        self.assertEqual(resumed["id"], str(search.pk))
        self.assertEqual(resumed["status"], "running")
        shared = {"prompt": "  " + prompt + "  "}
        self.client.logout()
        self.assertIsNone(json.decode(self.client.get(url, shared).content)["search"])
        search.mark_complete()
        search.delete()

        result = json.decode(self.client.get(url, shared).content)["search"]
        self.assertEqual(result["results"][0]["feed"]["id"], feed.pk)
        for private_field in ("id", "request_id", "user_id", "usage_id", "created_date", "completed_date"):
            self.assertNotIn(private_field, result)
        self.assertEqual(self.client.post("/discover/describe/start", {"prompt": prompt}).status_code, 403)
        self.assertEqual(self.client.post("/reader/add_url", {"url": feed.feed_address}).status_code, 403)
        enqueue.assert_not_called()

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_existing_result_is_reused_across_accounts_and_can_be_refreshed(self, enqueue):
        other = make_user("earlier_search", archive=True)
        feed = make_feed(2)
        prompt = "旅" * 500
        # apps/describe/tests.py: a completed row written before the shared cache existed.
        original = MDescribeSearch(
            user_id=other.pk,
            prompt=prompt,
            status=STATUS_COMPLETE,
            results=[{"feed_id": feed.pk}],
            completed_date=datetime.datetime.now(),
        ).save()
        start = "/discover/describe/start"
        guest = Client()
        public = json.decode(guest.get("/discover/describe/lookup", {"prompt": prompt}).content)["search"]
        self.assertEqual(public["results"][0]["feed_id"], feed.pk)
        result = json.decode(self.client.post(start, {"prompt": prompt}).content)["search"]
        self.assertEqual(result["status"], STATUS_COMPLETE)
        self.assertEqual(result["results"][0]["feed_id"], feed.pk)
        self.assertNotEqual(result["id"], str(original.pk))
        replay = json.decode(
            self.client.get("/discover/describe/status", {"search_id": result["id"]}).content
        )
        self.assertEqual(replay["search"]["results"], result["results"])
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 0)
        enqueue.assert_not_called()

        refreshed = json.decode(
            self.client.post(start, {"prompt": prompt, "search_id": result["id"]}).content
        )
        self.assertEqual(refreshed["search"]["status"], "queued")
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 1)
        enqueue.assert_called_once()

    def test_replay_history_matches_cards_after_refresh_and_cache_loss(self):
        prompt = "hiking journals"
        original = MDescribeSearch.start(self.user.pk + 1, prompt, "original")
        original.results = [{"feed_id": make_feed(50).pk}]
        original.mark_complete()
        replay = json.decode(self.client.post("/discover/describe/start", {"prompt": prompt}).content)[
            "search"
        ]
        second = make_feed(51)
        original.results.extend([{"feed_id": second.pk}, {"feed_id": second.pk + 100000}])
        original.mark_complete()
        for remove_cache in (False, True):
            if remove_cache:
                MDescribeResult.objects.delete()
            history = json.decode(self.client.get("/discover/describe/history").content)["searches"][0]
            detail = json.decode(
                self.client.get("/discover/describe/status", {"search_id": replay["id"]}).content
            )["search"]
            if remove_cache:
                self.assertEqual(detail["status"], STATUS_ERROR)
                self.assertTrue(detail["error"])
            else:
                self.assertEqual(detail["status"], STATUS_COMPLETE)
                self.assertIn(second.pk, [row["feed_id"] for row in detail["results"]])
                self.assertEqual(detail["result_count"], 2)
            self.assertEqual(history["result_count"], len(detail["results"]))
            self.assertEqual(detail["result_count"], len(detail["results"]))
            self.assertEqual(history["completed_date"], detail["completed_date"])
            self.assertEqual(history["status"], detail["status"])

    def test_partial_results_never_become_the_cached_answer(self):
        prompt = "watercolor workshops"
        search = MDescribeSearch.start(self.user.pk, prompt, "timed-out")
        search.mark_complete(stats={"note": "ran out of time"})
        self.assertIsNone(MDescribeResult.for_prompt(prompt))
        self.assertTrue(search.reload().stats["note"])
        full = MDescribeSearch.start(self.user.pk, prompt, "full")
        full.results = [{"feed_id": make_feed(52).pk}]
        full.mark_complete()
        search.mark_complete(stats={"note": "ran out of time"})
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, full.results)
        weak = MDescribeSearch.start(self.user.pk, prompt, "empty")
        weak.mark_complete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, full.results)
        weak.results = [{"feed_id": make_feed(53).pk}]
        weak.mark_complete(stats={"hunt_failed": True})
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, full.results)
        MDescribeResult.objects.delete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, full.results)

    def test_older_overlapping_run_cannot_replace_newer_results(self):
        prompt = "long distance hiking journals"
        older = MDescribeSearch.start(self.user.pk, prompt, "older")
        older.created_date -= datetime.timedelta(minutes=1)
        older.results = [{"feed_id": 51}]
        older.save()
        newer = MDescribeSearch.start(self.user.pk + 1, prompt, "newer")
        # apps/describe/models.py: MongoDB truncates timestamps to milliseconds.
        newer.created_date = older.created_date
        newer.results = [{"feed_id": 52}]
        newer.save()
        newer.mark_complete()
        older.mark_complete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, newer.results)
        MDescribeResult.objects.delete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, newer.results)

    def test_rerun_of_an_old_history_id_wins_against_an_earlier_start(self):
        prompt = "local trail reports"
        history = MDescribeSearch.start(self.user.pk, prompt, "first")
        history.created_date -= datetime.timedelta(minutes=2)
        history.save()
        history.mark_complete()
        slow = MDescribeSearch.start(self.user.pk + 1, prompt, "slow")
        slow.created_date -= datetime.timedelta(minutes=1)
        slow.results = [{"feed_id": 61}]
        slow.save()
        rerun = MDescribeSearch.start(self.user.pk, prompt, "rerun", search_id=history.pk)
        rerun.results = [{"feed_id": 62}]
        rerun.mark_complete()
        slow.mark_complete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, rerun.results)
        MDescribeResult.objects.delete()
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, rerun.results)

    def test_concurrent_first_insert_keeps_both_runs_complete(self):
        prompt = "travel sketches"
        first = MDescribeSearch.start(self.user.pk, prompt, "first")
        first.results = [{"feed_id": 71}]
        second = MDescribeSearch.start(self.user.pk + 1, prompt, "second")
        second.results = [{"feed_id": 72}]
        first.mark_complete()
        # apps/describe/models.py: Mongo 4.0 can reject the losing insert even though the winning
        # insert, represented by first, already supplies the shared row for the conditional update.
        with patch.object(type(MDescribeResult.objects), "modify", side_effect=NotUniqueError):
            second.mark_complete()
        self.assertEqual(second.reload().status, STATUS_COMPLETE)
        self.assertEqual(MDescribeResult.for_prompt(prompt).results, second.results)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    @override_settings(DESCRIBE_SEARCH_QUEUE="describe_test_queue")
    def test_start_creates_a_search_and_queues_the_task(self, apply_async):
        response = self.client.post("/discover/describe/start", {"prompt": "  reviews of   iOS apps "})
        payload = json.decode(response.content)
        self.assertEqual(payload["code"], 1)
        self.assertEqual(payload["search"]["prompt"], "reviews of iOS apps")
        self.assertEqual(payload["search"]["status"], "queued")
        self.assertEqual(payload["usage"]["remaining"], 9)
        apply_async.assert_called_once()
        self.assertEqual(apply_async.call_args.kwargs["queue"], "describe_test_queue")
        self.assertEqual(apply_async.call_args.kwargs["kwargs"]["search_id"], payload["search"]["id"])

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_start_rejects_short_and_long_prompts(self, apply_async):
        short = json.decode(self.client.post("/discover/describe/start", {"prompt": "io"}).content)
        self.assertEqual(short["code"], -1)
        long = json.decode(self.client.post("/discover/describe/start", {"prompt": "x" * 501}).content)
        self.assertEqual(long["code"], -1)
        apply_async.assert_not_called()

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_free_users_are_told_to_upgrade(self, apply_async):
        cached = MDescribeSearch.start(self.user.pk, "ios app reviews", "previous-run")
        cached.results = [{"feed_id": make_feed(54).pk}]
        cached.mark_complete()
        self.client.logout()
        make_user("free_views_user")
        self.client.login(username="free_views_user", password="pw")
        payload = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        self.assertEqual(payload["code"], -1)
        self.assertTrue(payload["upgrade"])
        apply_async.assert_not_called()

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_premium_users_are_told_to_upgrade_to_premium_archive(self, apply_async):
        self.client.logout()
        make_user("premium_views_user", premium=True)
        self.client.login(username="premium_views_user", password="pw")
        payload = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        self.assertEqual(payload["code"], -1)
        self.assertTrue(payload["upgrade"])
        self.assertIn("Premium Archive", payload["message"])
        self.assertEqual(payload["usage"]["limit"], 0)
        apply_async.assert_not_called()

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_status_history_and_delete(self, apply_async):
        started = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        search_id = started["search"]["id"]

        status = json.decode(self.client.get("/discover/describe/status", {"search_id": search_id}).content)
        self.assertEqual(status["code"], 1)
        self.assertEqual(status["search"]["id"], search_id)
        self.assertEqual(status["search"]["results"], [])

        history = json.decode(self.client.get("/discover/describe/history").content)
        self.assertEqual([search["id"] for search in history["searches"]], [search_id])
        self.assertEqual(history["usage"]["tier"], TIER_ARCHIVE)

        deleted = json.decode(self.client.post("/discover/describe/delete", {"search_id": search_id}).content)
        self.assertEqual(deleted["code"], 1)
        self.assertEqual(deleted["searches"], [])
        missing = json.decode(self.client.get("/discover/describe/status", {"search_id": search_id}).content)
        self.assertEqual(missing["code"], -1)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_rerun_keeps_one_history_entry(self, apply_async):
        started = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        search_id = started["search"]["id"]
        MDescribeSearch.for_user(self.user.pk, search_id).mark_complete()
        rerun = json.decode(
            self.client.post(
                "/discover/describe/start", {"prompt": "ios app reviews", "search_id": search_id}
            ).content
        )
        self.assertEqual(rerun["search"]["id"], search_id)
        history = json.decode(self.client.get("/discover/describe/history").content)
        self.assertEqual(len(history["searches"]), 1)
        self.assertEqual(apply_async.call_count, 2)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_rerun_is_refused_while_the_search_is_running(self, apply_async):
        started = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        search_id = started["search"]["id"]
        rerun = json.decode(
            self.client.post(
                "/discover/describe/start", {"prompt": "ios app reviews", "search_id": search_id}
            ).content
        )
        self.assertEqual(rerun["code"], -1)
        self.assertIn("still running", rerun["message"])
        self.assertEqual(apply_async.call_count, 1)

        MDescribeSearch.for_user(self.user.pk, search_id).mark_complete()
        rerun = json.decode(
            self.client.post(
                "/discover/describe/start", {"prompt": "ios app reviews", "search_id": search_id}
            ).content
        )
        self.assertEqual(rerun["code"], 1)
        self.assertEqual(apply_async.call_count, 2)

    def test_deleted_search_is_not_resurrected_by_a_running_pipeline(self):
        search = MDescribeSearch.start(self.user.pk, "ios app reviews", "request-0001")
        search.delete()
        search.mark_phase("judging", "Judging 3 feeds")
        self.assertIsNone(MDescribeSearch.for_user(self.user.pk, str(search.id)))

    def test_other_users_searches_are_invisible(self):
        other = make_user("other_views_user", archive=True)
        search = MDescribeSearch.start(other.pk, "their prompt", "request-0001")
        status = json.decode(
            self.client.get("/discover/describe/status", {"search_id": str(search.id)}).content
        )
        self.assertEqual(status["code"], -1)
        deleted = json.decode(
            self.client.post("/discover/describe/delete", {"search_id": str(search.id)}).content
        )
        self.assertEqual(deleted["code"], -1)
        self.assertEqual(MDescribeSearch.objects(user_id=other.pk).count(), 1)


class Test_DescribePipeline(DescribeMongoTestCase):
    """The pipeline with every external call replaced: Claude, embeddings, ES and the web hunt."""

    def setUp(self):
        super().setUp()
        self.user = make_user("pipeline_user", archive=True)
        self.feeds = [make_feed(index) for index in range(1, 5)]
        self.web_feed = make_feed(9, title="Web Found Weekly", link="https://webfound.example.com/")
        self.search = MDescribeSearch.start(
            self.user.pk, "reviews of iOS apps with screenshots", "request-0001"
        )
        self.events = []
        self.judge_scores = {1: 9, 2: 7, 3: 1, 4: 5}
        self.pipeline = DescribeFeedSearch(self.search, self.user, publish=self.capture)
        # The stories below are dated November 2026; the pipeline's clock stays there with them.
        self.pipeline.now = datetime.datetime(2026, 11, 30, 12, 0)
        self.stories_patch = patch.object(
            Feed,
            "get_stories",
            lambda feed, limit=25, **kwargs: [
                {
                    "story_title": f"{feed.feed_title} headline",
                    "story_permalink": feed.feed_link,
                    "story_date": datetime.datetime(2026, 11, 1, 9, 0),
                    "story_content": f'<p><img src="{feed.feed_link}shot.png"> {feed.feed_title} <b>body</b> &amp; more</p>',
                    "image_urls": [],
                    "story_hash": f"{feed.pk}:abc123",
                    "story_feed_id": feed.pk,
                }
            ],
        )
        self.stories_patch.start()

    def tearDown(self):
        self.stories_patch.stop()
        super().tearDown()

    def capture(self, event_type, extra=None):
        self.events.append((event_type, extra or {}))

    def events_of(self, event_type):
        return [extra for name, extra in self.events if name == event_type]

    def fake_call_model(self, system, user_text, max_tokens, step, tools=None):
        if step == "expand":
            return '{"sub_queries": ["iOS app reviews", "iPhone app roundups", "iOS app reviews"]}'
        if step == "judge":
            verdicts = []
            for feed in self.feeds + [self.web_feed]:
                if f"feed_id={feed.pk}" not in user_text:
                    continue
                score = self.judge_scores.get(self.feeds.index(feed) + 1 if feed in self.feeds else 0, 8)
                if score is None:
                    # A score of None stands for a feed the judge left out of its reply.
                    continue
                verdicts.append({"feed_id": feed.pk, "score": score, "reason": f"{feed.feed_title} matches"})
            return json.encode(verdicts)
        if step == "hunt":
            self.assertIsNotNone(tools)
            return json.encode(
                [{"url": "https://webfound.example.com/", "title": "Web Found Weekly", "why": "found"}]
            )
        self.fail(f"unexpected step {step}")

    def fake_preview_site(self, url):
        return {"feed": self.web_feed}

    def run_pipeline(self):
        hits_by_query = {
            "reviews of ios apps with screenshots": [es_hit(self.feeds[0], 0.8), es_hit(self.feeds[1], 0.7)],
            "ios app reviews": [es_hit(self.feeds[2], 0.6), es_hit(self.feeds[0], 0.9)],
            "iphone app roundups": [es_hit(self.feeds[3], 0.5)],
        }
        embedded = []

        def fake_embed(text):
            embedded.append(text.lower())
            return [0.1] * 4

        def fake_vector_query(vector, max_results=10, feed_ids_to_exclude=None, offset=0):
            return hits_by_query.get(embedded[-1], [])

        with (
            patch.object(self.pipeline, "call_model", side_effect=self.fake_call_model),
            patch.object(self.pipeline, "embed", side_effect=fake_embed),
            patch("apps.describe.pipeline.SearchFeed.vector_query", side_effect=fake_vector_query),
            patch("apps.describe.pipeline.preview_site", side_effect=self.fake_preview_site) as resolve,
        ):
            self.pipeline.run()
        return embedded, resolve

    def test_a_feed_that_stopped_posting_loses_points_and_its_place(self):
        # The judge reads headlines without their dates, so it scores Site 1 a 9 without knowing it stopped in 2017.
        Feed.objects.filter(pk=self.feeds[0].pk).update(last_story_date=datetime.datetime(2017, 11, 13))
        self.run_pipeline()

        self.search.reload()
        ordered = [(row["feed_id"], row["score"]) for row in self.search.results]
        self.assertEqual(
            ordered,
            [
                (self.web_feed.pk, 8),
                (self.feeds[0].pk, 7),
                (self.feeds[1].pk, 7),
                (self.feeds[3].pk, 5),
            ],
        )
        # What readers were sent while the search ran carries the same score as what was stored.
        sent = {
            verdict["feed_id"]: verdict["score"]
            for extra in self.events_of("verdicts")
            for verdict in extra["verdicts"]
        }
        self.assertEqual(sent[self.feeds[0].pk], 7)

    def test_a_weak_match_that_stopped_posting_is_kept_at_the_bottom(self):
        # Site 4 is a weak match the judge kept. Having stopped posting moves it down, never out of the results.
        self.judge_scores[4] = 4
        Feed.objects.filter(pk=self.feeds[3].pk).update(last_story_date=datetime.datetime(2019, 3, 8))
        self.run_pipeline()

        self.search.reload()
        self.assertEqual(
            [(row["feed_id"], row["score"]) for row in self.search.results][-1],
            (self.feeds[3].pk, DescribeFeedSearch.MIN_SCORE),
        )

    def test_one_site_is_listed_once_by_its_best_judged_feed(self):
        # Sites 1 and 2 are two feed records for one site, its link written two ways. The judge likes
        # Site 1 better, so Site 1 stays even though Site 2 has far more subscribers.
        Feed.objects.filter(pk=self.feeds[0].pk).update(
            feed_link="https://www.Site1.example.com/", num_subscribers=59
        )
        Feed.objects.filter(pk=self.feeds[1].pk).update(
            feed_link="http://site1.example.com", num_subscribers=2283
        )
        self.run_pipeline()

        self.search.reload()
        self.assertEqual(
            [row["feed_id"] for row in self.search.results],
            [self.feeds[0].pk, self.web_feed.pk, self.feeds[3].pk],
        )
        # Clients already showing Site 2 take it away on the remove event, the same as a weak match.
        removed = [feed_id for extra in self.events_of("remove") for feed_id in extra["feed_ids"]]
        self.assertIn(self.feeds[1].pk, removed)

    def test_feeds_for_one_site_that_tie_keep_the_one_still_posting_then_the_most_subscribed(self):
        # Sites 1 and 2 share a site and both end up at 7, Site 1 because it is judged a 9 but stopped
        # posting in 2017. Site 2 stays, though Site 1 sorts first and has more subscribers.
        Feed.objects.filter(pk=self.feeds[0].pk).update(
            last_story_date=datetime.datetime(2017, 11, 13), num_subscribers=500
        )
        Feed.objects.filter(pk=self.feeds[1].pk).update(feed_link=self.feeds[0].feed_link)
        # Sites 3 and 4 share another site, are both judged 5 and both still post. Site 3 sorts first,
        # but Site 4 has more subscribers, so Site 4 stays.
        self.judge_scores[3] = 5
        Feed.objects.filter(pk=self.feeds[2].pk).update(num_subscribers=62)
        Feed.objects.filter(pk=self.feeds[3].pk).update(
            feed_link=self.feeds[2].feed_link, num_subscribers=191
        )
        self.run_pipeline()

        self.search.reload()
        self.assertEqual(
            [(row["feed_id"], row["score"]) for row in self.search.results],
            [(self.web_feed.pk, 8), (self.feeds[1].pk, 7), (self.feeds[3].pk, 5)],
        )

    def test_sections_of_one_host_and_feeds_without_a_site_link_are_all_listed(self):
        # apps/describe/pipeline.py prune compares whole site links, not hosts: a publication's Toronto
        # and Montreal sections are two sites. A feed with no site link matches nothing, not every
        # other feed without one.
        self.judge_scores[3] = 5
        Feed.objects.filter(pk=self.feeds[0].pk).update(feed_link="https://spacing.example.com/toronto/")
        Feed.objects.filter(pk=self.feeds[1].pk).update(feed_link="https://spacing.example.com/montreal/")
        Feed.objects.filter(pk__in=[self.feeds[2].pk, self.feeds[3].pk]).update(feed_link="")
        self.run_pipeline()

        self.search.reload()
        self.assertEqual(
            sorted(row["feed_id"] for row in self.search.results),
            sorted([feed.pk for feed in self.feeds] + [self.web_feed.pk]),
        )

    def test_feeds_whose_site_links_differ_only_by_port_are_both_listed(self):
        Feed.objects.filter(pk=self.feeds[0].pk).update(feed_link="https://site1.example.com:8443/news")
        Feed.objects.filter(pk=self.feeds[1].pk).update(feed_link="https://site1.example.com/news")
        self.run_pipeline()

        self.search.reload()
        listed = [row["feed_id"] for row in self.search.results]
        self.assertIn(self.feeds[0].pk, listed)
        self.assertIn(self.feeds[1].pk, listed)

    def test_a_weak_match_does_not_take_an_unjudged_feed_for_its_site_with_it(self):
        # Sites 1 and 2 share a site. The judge scores Site 1 too low to list and leaves Site 2 out of its
        # reply, so Site 2 stays unjudged. Site 1 being dropped is no reason to drop Site 2.
        self.judge_scores[1] = 1
        self.judge_scores[2] = None
        Feed.objects.filter(pk=self.feeds[1].pk).update(feed_link=self.feeds[0].feed_link)
        self.run_pipeline()

        self.search.reload()
        listed = [row["feed_id"] for row in self.search.results]
        self.assertNotIn(self.feeds[0].pk, listed)
        self.assertIn(self.feeds[1].pk, listed)

    def test_full_run_streams_candidates_verdicts_and_web_finds(self):
        embedded, resolve = self.run_pipeline()

        self.search.reload()
        self.assertEqual(self.search.status, STATUS_COMPLETE)
        self.assertEqual(self.search.sub_queries, ["iOS app reviews", "iPhone app roundups"])
        self.assertEqual(
            embedded, ["reviews of ios apps with screenshots", "ios app reviews", "iphone app roundups"]
        )

        # Feed 3 scored 1 and was pruned; the rest are ordered by judge score, web find included.
        ordered = [(row["feed_id"], row["source"], row["score"]) for row in self.search.results]
        self.assertEqual(
            ordered,
            [
                (self.feeds[0].pk, SOURCE_INDEX, 9),
                (self.web_feed.pk, SOURCE_WEB, 8),
                (self.feeds[1].pk, SOURCE_INDEX, 7),
                (self.feeds[3].pk, SOURCE_INDEX, 5),
            ],
        )
        self.assertTrue(all(row["judged"] for row in self.search.results))
        self.assertEqual(self.search.results[0]["reason"], "Site 1 matches")
        self.assertEqual(self.search.results[0]["stories"][0]["story_title"], "Site 1 headline")
        self.assertEqual(self.search.results[0]["stories"][0]["story_date"], "2026-11-01T09:00:00")
        # The shared Add Site card draws an image, the title and a text preview from these keys.
        story = self.search.results[0]["stories"][0]
        self.assertEqual(story["image_urls"], ["https://site1.example.com/shot.png"])
        self.assertEqual(story["story_content"], "Site 1 body &amp; more")
        # A click on the row opens this story in the feed (add_site_view.js open_card_story).
        self.assertEqual(story["story_hash"], f"{self.feeds[0].pk}:abc123")
        self.assertEqual(story["story_feed_id"], self.feeds[0].pk)

        resolve.assert_called_once()
        self.assertEqual(resolve.call_args.args[0], "https://webfound.example.com/")
        self.assertEqual(self.search.stats["web_feeds_added"], 1)
        self.assertEqual(self.search.stats["candidates_considered"], 4)

        phases = [extra["phase"] for extra in self.events_of("phase")]
        self.assertEqual(phases[:4], ["expanding", "searching", "judging", "hunting"])
        self.assertEqual(
            self.events_of("queries")[0]["sub_queries"], ["iOS app reviews", "iPhone app roundups"]
        )

        # Candidates stream per query, deduped: 2 from the prompt, 1 new from each sub-query, 1 from the web.
        candidate_batches = [
            [row["feed_id"] for row in extra["results"]] for extra in self.events_of("candidates")
        ]
        self.assertEqual(
            candidate_batches,
            [
                [self.feeds[0].pk, self.feeds[1].pk],
                [self.feeds[2].pk],
                [self.feeds[3].pk],
                [self.web_feed.pk],
            ],
        )
        self.assertEqual(self.events_of("candidates")[0]["results"][0]["feed"]["feed_title"], "Site 1")
        self.assertIn(self.feeds[2].pk, self.events_of("remove")[0]["feed_ids"])
        complete = self.events_of("complete")[0]
        self.assertEqual(complete["result_count"], 4)
        self.assertEqual(complete["order"][0], self.feeds[0].pk)

    def test_story_links_and_images_that_could_break_out_of_the_card_are_dropped(self):
        # story_title_view.js puts a story's first image inside style="...url('...')" and its permalink
        # in an href, both unescaped, so a quote, a paren or a javascript: link would inject markup.
        def hostile_stories(feed, limit=25, **kwargs):
            return [
                {
                    "story_title": "Unsafe image first",
                    "story_permalink": "javascript:alert(document.cookie)",
                    "story_content": "",
                    # Only character references, which the style attribute decodes into "'), url('".
                    "image_urls": [
                        f"{feed.feed_link}a.png&#39;&#41;,url&#40;&#39;https://evil.example.com/",
                        f"{feed.feed_link}b.png",
                    ],
                    "story_hash": f"{feed.pk}:one",
                    "story_feed_id": feed.pk,
                },
                {
                    "story_title": "Unsafe image in the content",
                    "story_permalink": f"{feed.feed_link}two",
                    # Character references a browser decodes inside the style attribute before CSS reads it.
                    "story_content": f'<img src="{feed.feed_link}c.png&#39;&#41;;background:url&#40;&#39;'
                    '//evil.example.com/x"> text',
                    "image_urls": [],
                    "story_hash": f"{feed.pk}:two",
                    "story_feed_id": feed.pk,
                },
            ]

        with patch.object(Feed, "get_stories", hostile_stories):
            self.run_pipeline()

        self.search.reload()
        first, second = self.search.results[0]["stories"][:2]
        self.assertEqual(first["story_permalink"], "")
        self.assertEqual(first["image_urls"], ["https://site1.example.com/b.png"])
        self.assertEqual(second["story_permalink"], "https://site1.example.com/two")
        self.assertEqual(second["image_urls"], [])

    def test_model_failures_fall_back_without_ending_the_search(self):
        with (
            patch.object(self.pipeline, "call_model", return_value=None),
            patch.object(self.pipeline, "embed", return_value=[0.1] * 4),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
            patch("apps.describe.pipeline.preview_site") as resolve,
        ):
            self.pipeline.run()

        self.search.reload()
        self.assertEqual(self.search.status, STATUS_COMPLETE)
        self.assertEqual(self.search.sub_queries, ["reviews of iOS apps with screenshots"])
        self.assertEqual([row["feed_id"] for row in self.search.results], [self.feeds[0].pk])
        self.assertFalse(self.search.results[0]["judged"])
        resolve.assert_not_called()

    def test_results_are_capped_at_max_results(self):
        many_feeds = [make_feed(100 + index) for index in range(MAX_RESULTS + 6)]
        hits = [es_hit(feed, 0.9 - index * 0.01) for index, feed in enumerate(many_feeds)]
        self.pipeline.CANDIDATES_PER_QUERY = len(hits)

        def judge_everything(system, user_text, max_tokens, step, tools=None):
            if step == "expand":
                return '{"sub_queries": []}'
            if step == "judge":
                return json.encode(
                    [
                        {"feed_id": feed.pk, "score": 8, "reason": "fine"}
                        for feed in many_feeds
                        if f"feed_id={feed.pk}" in user_text
                    ]
                )
            return "[]"

        with (
            patch.object(self.pipeline, "call_model", side_effect=judge_everything),
            patch.object(self.pipeline, "embed", return_value=[0.1] * 4),
            patch("apps.describe.pipeline.SearchFeed.vector_query", return_value=hits),
        ):
            self.pipeline.run()

        self.search.reload()
        self.assertEqual(len(self.search.results), MAX_RESULTS)
        removed = [feed_id for extra in self.events_of("remove") for feed_id in extra["feed_ids"]]
        self.assertEqual(len(removed), 6)


class Test_DescribeWebHunt(Test_DescribePipeline):
    """The web hunt must never create feeds, and one bad site must never end a search."""

    UNSAVED = {
        "feed": None,
        "feed_address": "https://brandnew.example.com/feed.xml",
        "feed_title": "Brand New Blog",
        "feed_link": "https://brandnew.example.com/",
        "tagline": "Fresh writing",
        "stories": [
            {
                "story_title": "Hello world",
                "story_permalink": "https://brandnew.example.com/hello",
                "story_date": datetime.datetime(2026, 11, 2, 8, 0),
            }
        ],
    }

    def hunt_call_model(self, sites):
        def call_model(system, user_text, max_tokens, step, tools=None):
            if step == "expand":
                return '{"sub_queries": []}'
            if step == "judge":
                ids = [int(found) for found in re.findall(r"feed_id=(-?\d+)", user_text)]
                return json.encode([{"feed_id": feed_id, "score": 8, "reason": "fits"} for feed_id in ids])
            return json.encode([{"url": url, "title": url, "why": "found"} for url in sites])

        return call_model

    def run_hunt(self, sites, preview):
        with (
            patch.object(self.pipeline, "call_model", side_effect=self.hunt_call_model(sites)),
            patch.object(self.pipeline, "embed", return_value=[0.1] * 4),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
            patch("apps.describe.pipeline.preview_site", side_effect=preview),
        ):
            self.pipeline.run()
        self.search.reload()

    def test_a_site_found_on_the_web_that_stopped_posting_loses_points_too(self):
        # A site the search read off the web has no feed record; its newest story says when it last posted.
        quiet = dict(self.UNSAVED)
        quiet["stories"] = [dict(self.UNSAVED["stories"][0], story_date=datetime.datetime(2021, 4, 2, 8, 0))]
        self.run_hunt(["https://brandnew.example.com/"], lambda url: quiet)

        self.search.reload()
        scores = {bool(row.get("unsaved")): row["score"] for row in self.search.results}
        self.assertEqual(scores, {True: 6, False: 8})

    def test_a_site_newsblur_has_never_seen_is_shown_without_creating_a_feed(self):
        feeds_before = Feed.objects.count()
        self.run_hunt(["https://brandnew.example.com/"], lambda url: dict(self.UNSAVED))

        self.assertEqual(Feed.objects.count(), feeds_before)
        self.assertEqual(self.search.status, STATUS_COMPLETE)
        web_rows = [row for row in self.search.results if row["source"] == SOURCE_WEB]
        self.assertEqual(len(web_rows), 1)
        row = web_rows[0]
        self.assertLess(row["feed_id"], 0)
        self.assertTrue(row["judged"])
        self.assertEqual(row["score"], 8)
        self.assertEqual(row["feed_address"], "https://brandnew.example.com/feed.xml")
        self.assertEqual(row["stories"][0]["story_title"], "Hello world")

        hydrated = [
            item for item in hydrate_results(self.search.results) if item["feed_id"] == row["feed_id"]
        ][0]
        self.assertEqual(hydrated["feed"]["feed_title"], "Brand New Blog")
        self.assertEqual(hydrated["feed"]["feed_address"], "https://brandnew.example.com/feed.xml")
        self.assertNotIn("id", hydrated["feed"])

    def test_an_unsaved_find_picks_up_the_real_feed_once_someone_subscribes(self):
        self.run_hunt(["https://brandnew.example.com/"], lambda url: dict(self.UNSAVED))
        created = Feed.objects.create(
            feed_address="https://brandnew.example.com/feed.xml",
            feed_link="https://brandnew.example.com/",
            feed_title="Brand New Blog",
        )
        row = [item for item in hydrate_results(self.search.results) if item["source"] == SOURCE_WEB][0]
        self.assertLess(row["feed_id"], 0)
        self.assertEqual(row["feed"]["id"], created.pk)

    def test_a_site_that_blows_up_is_skipped_and_the_search_finishes(self):
        def preview(url):
            if "broken" in url:
                raise RuntimeError("feedparser choked on this one")
            return dict(self.UNSAVED)

        self.run_hunt(["https://broken.example.com/", "https://brandnew.example.com/"], preview)

        self.assertEqual(self.search.status, STATUS_COMPLETE)
        self.assertEqual(self.search.stats["web_errors"], 1)
        self.assertEqual(self.search.stats["web_feeds_added"], 1)
        self.assertEqual(len(self.search.results), 2)

    def test_a_failed_hunt_keeps_the_feeds_already_found(self):
        with (
            patch.object(self.pipeline, "call_model", side_effect=self.hunt_call_model([])),
            patch.object(self.pipeline, "embed", return_value=[0.1] * 4),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
            patch.object(self.pipeline, "hunt_web", side_effect=RuntimeError("hunt fell over")),
        ):
            self.pipeline.run()
        self.search.reload()
        self.assertEqual(self.search.status, STATUS_COMPLETE)
        self.assertEqual([row["feed_id"] for row in self.search.results], [self.feeds[0].pk])


class Test_DescribeOutagesAndDeletion(Test_DescribePipeline):
    def test_an_outage_fails_the_search_and_refunds_it(self):
        tracker = DescribeUsageTracker(self.user)
        self.search.charge(tracker.record_usage(search_id=self.search.id, request_id="request-0001"))

        def failing_embed(text):
            self.pipeline.stats["model_errors"] += 1
            return None

        with (
            patch.object(self.pipeline, "call_model", return_value=None),
            patch.object(self.pipeline, "embed", side_effect=failing_embed),
            patch("apps.describe.pipeline.preview_site"),
        ):
            self.pipeline.run()

        self.search.reload()
        self.assertEqual(self.search.status, STATUS_ERROR)
        self.assertTrue(self.search.error)
        self.assertEqual(self.events_of("complete"), [])
        self.assertEqual(len(self.events_of("error")), 1)
        self.assertEqual(tracker.daily_count(), 0)

    def test_one_failed_call_among_working_ones_is_still_a_real_no_matches(self):
        tracker = DescribeUsageTracker(self.user)
        self.search.charge(tracker.record_usage(search_id=self.search.id, request_id="request-0001"))
        calls = {"embed": 0}

        def flaky_embed(text):
            calls["embed"] += 1
            if calls["embed"] == 2:
                self.pipeline.stats["model_errors"] += 1
                return None
            self.pipeline.stats["embeddings"] += 1
            return [0.1] * 4

        def reject_everything(system, user_text, max_tokens, step, tools=None):
            self.pipeline.stats["llm_calls"] += 1
            if step == "expand":
                return '{"sub_queries": ["iOS app reviews"]}'
            if step == "judge":
                ids = [int(found) for found in re.findall(r"feed_id=(-?\d+)", user_text)]
                return json.encode([{"feed_id": feed_id, "score": 0, "reason": "no"} for feed_id in ids])
            return "[]"

        with (
            patch.object(self.pipeline, "call_model", side_effect=reject_everything),
            patch.object(self.pipeline, "embed", side_effect=flaky_embed),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
        ):
            self.pipeline.run()

        self.search.reload()
        self.assertEqual(self.search.status, STATUS_COMPLETE)
        self.assertEqual(self.search.results, [])
        self.assertEqual(self.search.stats["model_errors"], 1)
        self.assertEqual(tracker.daily_count(), 1)

    def test_nothing_in_the_index_and_a_failed_web_hunt_is_refunded(self):
        tracker = DescribeUsageTracker(self.user)
        self.search.charge(tracker.record_usage(search_id=self.search.id, request_id="request-0001"))

        def embed(text):
            self.pipeline.stats["embeddings"] += 1
            return [0.1] * 4

        def hunt_is_down(system, user_text, max_tokens, step, tools=None):
            if step == "hunt":
                self.pipeline.stats["model_errors"] += 1
                return None
            self.pipeline.stats["llm_calls"] += 1
            if step == "expand":
                return '{"sub_queries": []}'
            ids = [int(found) for found in re.findall(r"feed_id=(-?\d+)", user_text)]
            return json.encode([{"feed_id": feed_id, "score": 0, "reason": "no"} for feed_id in ids])

        with (
            patch.object(self.pipeline, "call_model", side_effect=hunt_is_down),
            patch.object(self.pipeline, "embed", side_effect=embed),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
        ):
            self.pipeline.run()

        self.search.reload()
        self.assertEqual(self.search.status, STATUS_ERROR)
        self.assertEqual(tracker.daily_count(), 0)

    def test_an_old_refund_does_not_forget_the_rerun_that_replaced_it(self):
        tracker = DescribeUsageTracker(self.user)
        self.search.charge(tracker.record_usage(search_id=self.search.id, request_id="request-0001"))
        stale_copy = MDescribeSearch.objects.get(id=self.search.id)

        # "Search again" resets the same document and charges a new run before the old refund lands.
        rerun = MDescribeSearch.start(
            self.user.pk, self.search.prompt, "request-0002", search_id=self.search.id
        )
        rerun.charge(tracker.record_usage(search_id=rerun.id, request_id="request-0002"))
        stale_copy.refund_usage()

        rerun.reload()
        self.assertTrue(rerun.usage_id)
        self.assertEqual(tracker.daily_count(), 1)
        rerun.mark_error("boom")
        self.assertEqual(tracker.daily_count(), 0)

    def test_a_search_deleted_mid_run_stops_before_the_web_hunt(self):
        def delete_then_judge(system, user_text, max_tokens, step, tools=None):
            if step == "judge":
                MDescribeSearch.objects(id=self.search.id).delete()
                return "[]"
            return '{"sub_queries": []}'

        with (
            patch.object(self.pipeline, "call_model", side_effect=delete_then_judge),
            patch.object(self.pipeline, "embed", return_value=[0.1] * 4),
            patch(
                "apps.describe.pipeline.SearchFeed.vector_query", return_value=[es_hit(self.feeds[0], 0.8)]
            ),
            patch.object(self.pipeline, "hunt_web") as hunt,
        ):
            self.pipeline.run()

        hunt.assert_not_called()
        self.assertEqual(self.events_of("complete"), [])
        self.assertEqual(MDescribeSearch.objects(id=self.search.id).count(), 0)

    def test_hydrating_results_costs_the_same_queries_however_many_feeds(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from apps.describe.models import make_result_row

        def queries_for(feeds):
            rows = [make_result_row(feed, SOURCE_INDEX) for feed in feeds]
            with CaptureQueriesContext(connection) as captured:
                hydrated = hydrate_results(rows)
            self.assertEqual(len(hydrated), len(feeds))
            # FeedData's AutoOneToOneField opens an empty savepoint on each access inside a test's
            # transaction; those are not queries against the tables.
            return len([query for query in captured.captured_queries if "SAVEPOINT" not in query["sql"]])

        many = self.feeds + [make_feed(200 + index) for index in range(8)]
        for feed in many:
            # FeedData is created on first access; real feeds have it from their first fetch.
            feed.data
        self.assertEqual(queries_for(self.feeds[:2]), queries_for(many))

    def test_the_task_speaks_the_accounts_language(self):
        from apps.describe.tasks import DescribeFeedsSearch

        profile = self.user.profile
        profile.preferences = json.encode({"language": "es"})
        profile.save()
        seen = {}

        class FakePipeline:
            results = []
            stats = {}

            def __init__(self, search, user, publish):
                pass

            def run(self):
                from django.utils.translation import get_language

                seen["language"] = get_language()

        with (
            patch("apps.describe.tasks.DescribeFeedSearch", FakePipeline),
            patch("apps.describe.tasks.redis.Redis"),
        ):
            DescribeFeedsSearch(self.user.pk, str(self.search.id), request_id="request-0001")
        self.assertEqual(seen["language"], "es")


class Test_DescribeWebPreview(TestCase):
    """apps/describe/web_preview.py reads a site once and writes nothing."""

    FEED_XML = b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <title>Brand New Blog</title><link>https://brandnew.example.com/</link>
        <description>Fresh writing</description>
        <item><title>Hello world</title><link>https://brandnew.example.com/hello</link>
        <pubDate>Mon, 02 Nov 2026 08:00:00 GMT</pubDate><description>Hello body</description>
        <enclosure url="https://brandnew.example.com/hello.jpg" type="image/jpeg" length="1"/></item>
        <item><title>Second post</title><link>https://brandnew.example.com/second</link></item>
        </channel></rss>"""

    def preview(self, url, addresses, content=None, status_code=200):
        from apps.describe import web_preview

        body = content or self.FEED_XML

        class Response:
            closed = False
            is_redirect = False

            def iter_content(self, chunk_size):
                for start in range(0, len(body), chunk_size):
                    yield body[start : start + chunk_size]

            def close(self):
                self.closed = True

        response = Response()
        response.status_code = status_code
        self.response = response
        with (
            patch.object(web_preview, "validate_public_url"),
            patch.object(web_preview, "find_feed_addresses", return_value=addresses),
            patch.object(web_preview, "safe_requests_get", return_value=response) as fetch,
        ):
            return web_preview.preview_site(url), fetch

    def test_an_unknown_site_is_read_without_creating_a_feed(self):
        feeds_before = Feed.objects.count()
        preview, fetch = self.preview(
            "https://brandnew.example.com/", ["https://brandnew.example.com/feed.xml"]
        )

        self.assertEqual(Feed.objects.count(), feeds_before)
        self.assertIsNone(preview["feed"])
        self.assertEqual(preview["feed_address"], "https://brandnew.example.com/feed.xml")
        self.assertEqual(preview["feed_title"], "Brand New Blog")
        self.assertEqual(preview["tagline"], "Fresh writing")
        self.assertEqual(
            [story["story_title"] for story in preview["stories"]], ["Hello world", "Second post"]
        )
        self.assertEqual(preview["stories"][0]["story_date"], datetime.datetime(2026, 11, 2, 8, 0))
        self.assertIsNone(preview["stories"][1]["story_date"])
        self.assertIn("Hello body", preview["stories"][0]["story_content"])
        self.assertEqual(preview["stories"][0]["image_urls"], ["https://brandnew.example.com/hello.jpg"])

    def test_a_feed_newsblur_already_has_is_returned_without_fetching(self):
        feed = make_feed(50)
        preview, fetch = self.preview("https://site50.example.com/", [feed.feed_address])
        self.assertEqual(preview, {"feed": feed})
        fetch.assert_not_called()

    def test_a_huge_feed_is_cut_off_at_the_byte_limit(self):
        from apps.describe import web_preview

        chunks_read = []

        class Endless:
            status_code = 200
            closed = False
            is_redirect = False

            def iter_content(self, chunk_size):
                while True:
                    chunks_read.append(chunk_size)
                    yield b"x" * chunk_size

            def close(self):
                self.closed = True

        response = Endless()
        with patch.object(web_preview, "safe_requests_get", return_value=response) as fetch:
            body = web_preview.fetch_feed_body(
                "https://endless.example.com/feed.xml", web_preview.DISCOVERY_HEADERS
            )
        self.assertTrue(fetch.call_args.kwargs["stream"])
        self.assertEqual(len(body), web_preview.MAX_FEED_BYTES)
        self.assertLessEqual(sum(chunks_read), web_preview.MAX_FEED_BYTES + 64 * 1024)
        self.assertTrue(response.closed)

    def test_markup_in_a_feeds_own_titles_is_dropped(self):
        hostile = self.FEED_XML.replace(
            b"<title>Brand New Blog</title>", b"<title>Blog &lt;img src=x onerror=alert(1)&gt;</title>"
        ).replace(
            b"<title>Hello world</title>", b"<title>Hello &lt;script&gt;alert(1)&lt;/script&gt;</title>"
        )
        preview, fetch = self.preview(
            "https://brandnew.example.com/", ["https://brandnew.example.com/feed.xml"], content=hostile
        )
        self.assertEqual(preview["feed_title"], "Blog")
        self.assertNotIn("<", preview["stories"][0]["story_title"])
        self.assertTrue(self.response.closed)

    def card_row(self, content):
        """The stored and hydrated row the pipeline would show for a site serving `content`."""
        preview, fetch = self.preview(
            "https://brandnew.example.com/", ["https://brandnew.example.com/feed.xml"], content=content
        )
        return hydrate_results([make_unsaved_row(-1, preview)])[0]

    def test_text_from_a_found_site_is_stored_as_the_reader_should_see_it(self):
        # Titles are stored as plain text, the way NewsBlur keeps its own feed titles: the iOS and Android
        # Describe tabs show them as text, and the web card escapes them (describe_feeds_view.js make_card).
        # Tags are dropped, entities decoded, and a tag with no closing ">" stays as visible text.
        hostile = (
            self.FEED_XML.replace(
                b"<title>Brand New Blog</title>",
                b"<title>Ben &amp; Jerry&#x27;s &lt;img src=x onerror=alert(document.cookie)//</title>",
            )
            .replace(
                b"<description>Fresh writing</description>",
                b"<description>Scoops &lt;b&gt;daily&lt;/b&gt;</description>",
            )
            .replace(b"<title>Hello world</title>", b"<title>Scoop &lt;img src=x onerror=alert(2)//</title>")
        )
        row = self.card_row(hostile)
        self.assertEqual(
            row["feed"]["feed_title"], "Ben & Jerry's <img src=x onerror=alert(document.cookie)//"
        )
        self.assertEqual(row["feed"]["tagline"], "Scoops daily")
        self.assertEqual(row["stories"][0]["story_title"], "Scoop <img src=x onerror=alert(2)//")

    def test_links_and_images_from_a_found_site_must_be_plain_http(self):
        hostile = (
            self.FEED_XML.replace(
                b"<link>https://brandnew.example.com/</link>", b"<link>javascript:alert(1)</link>"
            )
            .replace(
                b"<link>https://brandnew.example.com/hello</link>",
                b"<link>javascript:alert(document.cookie)</link>",
            )
            .replace(
                b'url="https://brandnew.example.com/hello.jpg"',
                b'url="https://brandnew.example.com/hello.jpg&apos;);background:url(&apos;https://evil.example.com/"',
            )
            .replace(
                b"<description>Hello body</description>",
                b'<description>&lt;img src="https://brandnew.example.com/b.jpg) url(//evil.example.com/x"&gt;'
                b"</description>",
            )
        )
        row = self.card_row(hostile)
        self.assertEqual(row["feed"]["feed_link"], "https://brandnew.example.com/")
        self.assertEqual(row["stories"][0]["story_permalink"], "")
        self.assertEqual(row["stories"][0]["image_urls"], [])
        self.assertEqual(row["stories"][1]["story_permalink"], "https://brandnew.example.com/second")

    def test_sites_without_a_readable_feed_are_skipped(self):
        self.assertIsNone(self.preview("https://nofeed.example.com/", [])[0])
        address = ["https://gone.example.com/feed.xml"]
        self.assertIsNone(self.preview("https://gone.example.com/", address, status_code=404)[0])
        self.assertIsNone(
            self.preview("https://gone.example.com/", address, content=b"<html>not a feed</html>")[0]
        )


class FakeBody:
    """A response body requests streams in chunks. `filler` spaces follow `head` without being held in memory."""

    def __init__(self, head, filler, web, url):
        self.head = head
        self.size = len(head) + filler
        self.offset = 0
        self.web = web
        self.url = url

    def read(self, amount):
        amount = min(amount, self.size - self.offset)
        chunk = self.head[self.offset : self.offset + amount].ljust(amount, b" ")
        self.offset += amount
        self.web.bytes_served += amount
        self.web.bytes_by_url[self.url] = self.web.bytes_by_url.get(self.url, 0) + amount
        self.web.clock += self.web.seconds_per_chunk
        return chunk

    def close(self):
        pass


class Test_DescribeFeedDiscovery(TestCase):
    """apps/describe/web_preview.py finds a site's feed with every response capped and one deadline.

    Only DNS and requests.request are faked, so utils/url_safety.py and discovery itself run for real.
    Each request moves a fake clock forward by `seconds_per_request`, each chunk read by `seconds_per_chunk`.
    A page is served 200 unless `statuses` says otherwise, and with `refuse_user_agent` every request that
    sends a User-Agent gets the short 403 nu.nl gives "NewsBlur Feed Finder". With `empty_for_user_agent`
    those requests get a 200 with an empty body instead. An address with no page is an empty 404. As with
    real requests, a request sends requests' own User-Agent unless its headers set one or set it to None.
    A None goes out as urllib3's own User-Agent, which the sites these flags stand for answer, so the fake
    counts it as sending none.
    """

    LINKED_PAGE = (
        b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head>'
        b"<body>Hello</body></html>"
    )

    def setUp(self):
        self.pages = {}
        self.statuses = {}
        self.content_types = {}
        self.redirects = {}
        self.refuse_user_agent = False
        self.empty_for_user_agent = False
        self.started = []
        self.requested = []
        self.user_agents = []
        self.bytes_served = 0
        self.bytes_by_url = {}
        self.clock = 0.0
        self.seconds_per_request = 0
        self.seconds_per_chunk = 0

    def serve(self, method, url, **kwargs):
        user_agent = (kwargs.get("headers") or {}).get("User-Agent", requests.utils.default_user_agent())
        self.started.append(self.clock)
        self.requested.append(url)
        self.user_agents.append(user_agent)
        self.clock += self.seconds_per_request
        response = requests.Response()
        response.url = url
        response.encoding = "utf-8"
        head, filler = self.pages.get(url, (None, 0))
        if url in self.redirects:
            response.status_code = 302
            response.headers["Location"] = self.redirects[url]
            head, filler = b"", 0
        elif self.refuse_user_agent and user_agent:
            response.status_code = 403
            head, filler = b"<html><body>Forbidden</body></html>", 0
        elif self.empty_for_user_agent and user_agent:
            response.status_code = 200
            head, filler = b"", 0
        else:
            response.status_code = self.statuses.get(url, 404 if head is None else 200)
        if url in self.content_types:
            response.headers["Content-Type"] = self.content_types[url]
        response.raw = FakeBody(head or b"", filler, self, url)
        return response

    def preview(self, url):
        from apps.describe import web_preview

        public_ip = {ipaddress.ip_address("93.184.216.34")}
        with (
            patch("utils.url_safety._resolve_hostname", return_value=public_ip),
            patch("requests.request", side_effect=self.serve),
            patch.object(web_preview, "time", SimpleNamespace(monotonic=lambda: self.clock)),
        ):
            return web_preview.preview_site(url)

    def test_a_page_that_links_its_feed_is_previewed_through_that_feed(self):
        from apps.describe import web_preview

        self.pages["https://brandnew.example.com/"] = (self.LINKED_PAGE, 0)
        self.pages["https://brandnew.example.com/feed.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://brandnew.example.com/")
        self.assertEqual(preview["feed_address"], "https://brandnew.example.com/feed.xml")
        self.assertEqual(preview["feed_title"], "Brand New Blog")
        # The feed is fetched as the finder that found it, not with requests' own User-Agent.
        self.assertEqual(set(self.user_agents), {web_preview.DISCOVERY_HEADERS["User-Agent"]})

    def test_a_huge_page_is_read_no_further_than_the_byte_limit(self):
        from apps.describe import web_preview

        self.pages["https://huge.example.com/"] = (b"<html><body>", 8 * 1024 * 1024)
        self.assertIsNone(self.preview("https://huge.example.com/"))
        self.assertLessEqual(self.bytes_served, web_preview.MAX_FEED_BYTES + 64 * 1024)

    def test_discovery_starts_no_request_after_its_deadline(self):
        from apps.describe import web_preview

        links = "".join(f'<link type="application/rss+xml" href="/feed{index}.xml">' for index in range(12))
        self.pages["https://slow.example.com/"] = (f"<html><head>{links}</head></html>".encode(), 0)
        self.seconds_per_request = 4
        self.assertIsNone(self.preview("https://slow.example.com/"))
        self.assertLess(max(self.started), web_preview.DISCOVERY_SECONDS)
        # The page and the candidates it had time for, not all twelve links and the guessed paths.
        self.assertLess(len(self.started), 12)

    def test_a_page_still_arriving_at_the_deadline_is_cut_off(self):
        from apps.describe import web_preview

        self.pages["https://trickle.example.com/"] = (b"<html><body>", 8 * 1024 * 1024)
        self.seconds_per_chunk = 1
        self.assertIsNone(self.preview("https://trickle.example.com/"))
        self.assertLessEqual(self.clock, web_preview.DISCOVERY_SECONDS + self.seconds_per_chunk)
        self.assertEqual(len(self.started), 1)

    def test_a_page_or_feed_answered_with_an_unusual_status_is_still_read(self):
        # smbc-comics.com answers its homepage with a 500 and kalzumeus.com with a 206, each with the whole page.
        # A feed can come with a 206 and the whole feed the same way.
        self.pages["https://comic.example.com/"] = (self.LINKED_PAGE, 0)
        self.pages["https://comic.example.com/feed.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        for page_status, feed_status in ((500, 200), (206, 200), (200, 206)):
            with self.subTest(page_status=page_status, feed_status=feed_status):
                self.statuses["https://comic.example.com/"] = page_status
                self.statuses["https://comic.example.com/feed.xml"] = feed_status
                preview = self.preview("https://comic.example.com/") or {}
                self.assertEqual(preview.get("feed_address"), "https://comic.example.com/feed.xml")

    def test_a_site_that_refuses_the_finders_user_agent_is_asked_again_without_one(self):
        from apps.describe import web_preview

        self.refuse_user_agent = True
        self.pages["https://news.example.com/"] = (self.LINKED_PAGE, 0)
        self.pages["https://news.example.com/feed.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://news.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://news.example.com/feed.xml")

        # A retry is a request: a site that refuses every one costs no more than DISCOVERY_REQUESTS.
        self.started = []
        links = "".join(f'<link type="application/rss+xml" href="/feed{index}.xml">' for index in range(12))
        self.pages["https://blocked.example.com/"] = (f"<html><head>{links}</head></html>".encode(), 0)
        self.assertIsNone(self.preview("https://blocked.example.com/"))
        self.assertLessEqual(len(self.started), web_preview.DISCOVERY_REQUESTS)

    def test_no_redirect_or_retry_starts_after_the_deadline(self):
        # Every request takes longer than discovery's whole budget.
        self.seconds_per_request = 11
        self.redirects["https://moved.example.com/"] = "https://moved.example.com/home"
        self.pages["https://moved.example.com/home"] = (self.LINKED_PAGE, 0)
        self.assertIsNone(self.preview("https://moved.example.com/"))
        self.assertEqual(self.started, [0])

        self.started, self.clock = [], 0.0
        self.refuse_user_agent = True
        self.pages["https://refusing.example.com/"] = (self.LINKED_PAGE, 0)
        self.assertIsNone(self.preview("https://refusing.example.com/"))
        self.assertEqual(self.started, [0])

    def test_candidates_that_cannot_be_feeds_are_not_read_in_full(self):
        from apps.describe import web_preview

        # Blogger image URLs hold random base64 that is_feedlike_url can mistake for "rss". The links sit a
        # megabyte into the page, which discovery must still read far enough to see.
        image = "https://images.example.com/img/b/R29vZ2xlrssXyz/s1600/photo.jpg"
        archive = "https://blog.example.com/feeds/archive.html"
        export = "https://blog.example.com/export.json"
        page = b"<html><body>" + b" " * (1024 * 1024)
        page += f'<a href="{image}">photo</a><a href="{archive}">archive</a><a href="{export}">all posts</a>'.encode()
        self.pages["https://blog.example.com/"] = (page, 0)
        self.pages[image] = (b"\xff\xd8\xff\xe0", 1024 * 1024)
        self.content_types[image] = "image/jpeg"
        self.pages[archive] = (b"<html><body>", 2 * 1024 * 1024)
        self.pages[export] = (Test_DescribeWebPreview.FEED_XML, 0)

        preview = self.preview("https://blog.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), export)
        self.assertEqual(self.bytes_by_url.get(image, 0), 0)
        self.assertLessEqual(self.bytes_by_url[archive], web_preview.DISCOVERY_CANDIDATE_BYTES + 64 * 1024)

    def test_a_candidate_is_read_in_the_charset_it_declares(self):
        # Read as UTF-8, a UTF-16 feed shows none of the markers is_feed_data looks for.
        feed = Test_DescribeWebPreview.FEED_XML.decode().replace(
            '<?xml version="1.0"?>', '<?xml version="1.0" encoding="utf-16"?>'
        )
        self.pages["https://intl.example.com/"] = (self.LINKED_PAGE, 0)
        self.pages["https://intl.example.com/feed.xml"] = (feed.encode("utf-16"), 0)
        self.content_types["https://intl.example.com/feed.xml"] = "application/rss+xml; charset=UTF-16"
        preview = self.preview("https://intl.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://intl.example.com/feed.xml")
        self.assertEqual(preview.get("feed_title"), "Brand New Blog")

    def test_a_wordpress_feed_the_page_never_mentions_is_found_at_feed(self):
        # 99percentinvisible.org, stratechery.com and arstechnica.com serve /feed/ without linking it.
        self.pages["https://wp.example.com/"] = (b"<html><head></head><body>Hello</body></html>", 0)
        self.pages["https://wp.example.com/feed/"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://wp.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://wp.example.com/feed/")

    def test_a_common_path_that_is_not_a_feed_falls_through_to_the_next_guess(self):
        self.pages["https://guess.example.com/"] = (b"<html><head></head><body>Hello</body></html>", 0)
        self.pages["https://guess.example.com/feed/"] = (b"<html><body>Our feeds page</body></html>", 0)
        self.pages["https://guess.example.com/feed"] = (b"<html><body>Not found</body></html>", 0)
        self.statuses["https://guess.example.com/feed"] = 404
        self.pages["https://guess.example.com/rss"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://guess.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://guess.example.com/rss")
        # feed/, feed and rss come before the older guesses such as atom.xml.
        self.assertEqual(
            self.requested[:4],
            [
                "https://guess.example.com/",
                "https://guess.example.com/feed/",
                "https://guess.example.com/feed",
                "https://guess.example.com/rss",
            ],
        )

    def test_a_site_that_refuses_the_finder_is_read_without_one_from_then_on(self):
        from apps.describe import web_preview

        # Once the page only answered without a User-Agent, every later address is asked that way at once,
        # one request each, so a refusing site with no feed links still gets most of the guesses.
        self.refuse_user_agent = True
        self.pages["https://refusing.example.com/"] = (b"<html><head></head><body>Hello</body></html>", 0)
        self.assertIsNone(self.preview("https://refusing.example.com/"))
        guesses = {url for url in self.requested if url != "https://refusing.example.com/"}
        self.assertGreaterEqual(len(guesses), 8)
        self.assertLessEqual(len(self.requested), web_preview.DISCOVERY_REQUESTS)

    def test_a_site_that_refuses_the_finder_still_finds_a_feed_at_its_sixth_guess(self):
        # index.xml is the sixth guess. Paying two requests per address, discovery would stop after the fourth.
        self.refuse_user_agent = True
        self.pages["https://hugo.example.com/"] = (b"<html><head></head><body>Hello</body></html>", 0)
        self.pages["https://hugo.example.com/index.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://hugo.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://hugo.example.com/index.xml")

    def test_an_empty_404_is_asked_once_before_the_next_guess(self):
        # Asking a missing address again without a User-Agent never turns up a feed, and paying two requests
        # per miss let the budget run out before the later guesses.
        self.pages["https://wp.example.com/"] = (b"<html><head></head><body>Hello</body></html>", 0)
        self.pages["https://wp.example.com/feed"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://wp.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://wp.example.com/feed")
        self.assertEqual(self.requested.count("https://wp.example.com/feed/"), 1)

    def test_an_empty_200_is_still_asked_again_without_a_user_agent(self):
        # A server that answers the finder's User-Agent with an empty page is what the old retry was for.
        self.empty_for_user_agent = True
        self.pages["https://quiet.example.com/"] = (self.LINKED_PAGE, 0)
        self.pages["https://quiet.example.com/feed.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://quiet.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://quiet.example.com/feed.xml")
        self.assertEqual(self.requested.count("https://quiet.example.com/"), 2)

    def test_guesses_resolve_against_where_a_redirected_page_landed(self):
        # blog.unity.com redirects to unity.com/blog, whose feed is unity.com/blog/rss.
        self.redirects["https://blog.example.com/"] = "https://example.com/blog"
        self.pages["https://example.com/blog"] = (b"<html><head></head><body>Blog</body></html>", 0)
        self.pages["https://example.com/blog/rss"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://blog.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://example.com/blog/rss")

    def test_links_on_a_redirected_page_resolve_against_where_it_landed(self):
        # A browser resolves a relative <link href> against the page it ended up on, not the address typed.
        self.redirects["https://blog.example.com/"] = "https://example.com/blog"
        self.pages["https://example.com/blog"] = (
            b'<html><head><link rel="alternate" type="application/rss+xml" href="/blog/posts.xml"></head></html>',
            0,
        )
        self.pages["https://example.com/blog/posts.xml"] = (Test_DescribeWebPreview.FEED_XML, 0)
        preview = self.preview("https://blog.example.com/") or {}
        self.assertEqual(preview.get("feed_address"), "https://example.com/blog/posts.xml")


class Test_DescribeTricklingSite(TestCase):
    """A real server on 127.0.0.1 that sends the start of a response, then one byte every 0.2 seconds.

    Each byte arrives well inside the socket timeout and none of them completes a read, so only a
    wall-clock deadline ends it. The server gives up after five seconds so a test never hangs.
    """

    TRICKLE_BYTES = 25
    TRICKLE_SECONDS = 0.2

    def setUp(self):
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.listener.settimeout(10)
        self.stop = threading.Event()
        self.server = None

    def tearDown(self):
        self.stop.set()
        if self.server:
            self.server.join(10)
        self.listener.close()

    def serve(self, head):
        try:
            connection, address = self.listener.accept()
        except OSError:
            return
        with connection:
            request = b""
            while b"\r\n\r\n" not in request:
                received = connection.recv(4096)
                if not received:
                    return
                request += received
            connection.sendall(head)
            for _ in range(self.TRICKLE_BYTES):
                if self.stop.wait(self.TRICKLE_SECONDS):
                    return
                try:
                    connection.sendall(b"<")
                except OSError:
                    return

    def fetch_trickling_feed(self, head):
        """fetch_feed_body with one second to read, from a server that sends `head` and then trickles."""
        from apps.describe import web_preview

        self.server = threading.Thread(target=self.serve, args=(head,), daemon=True)
        self.server.start()
        url = f"http://127.0.0.1:{self.listener.getsockname()[1]}/feed.xml"
        started = time.monotonic()
        with (
            patch("utils.url_safety.validate_public_url", side_effect=lambda url: url),
            patch.object(web_preview, "FEED_READ_SECONDS", 1),
        ):
            body = web_preview.fetch_feed_body(url, web_preview.DISCOVERY_HEADERS)
        return body, time.monotonic() - started

    def test_a_feed_that_trickles_bytes_is_cut_off_at_the_deadline(self):
        body, elapsed = self.fetch_trickling_feed(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/rss+xml\r\nContent-Length: 100000\r\n\r\n"
        )
        # One second to read, not the five the whole trickle takes.
        self.assertLess(elapsed, 2)
        # What arrived before the deadline is kept.
        self.assertTrue(body.startswith(b"<"))

    def test_a_chunked_feed_that_stalls_inside_a_chunk_keeps_the_chunks_that_arrived(self):
        # One whole chunk, then a 16 KB chunk that trickles. Cutting that chunk off makes requests raise,
        # and the whole chunk before it is still returned.
        body, elapsed = self.fetch_trickling_feed(
            b"HTTP/1.1 200 OK\r\nContent-Type: application/rss+xml\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"6\r\n<rss>\n\r\n4000\r\n"
        )
        self.assertLess(elapsed, 2)
        self.assertEqual(body, b"<rss>\n")


class Test_DescribeStuckSearches(DescribeMongoTestCase):
    """A search whose task died must not stay running forever."""

    def setUp(self):
        super().setUp()
        self.user = make_user("stuck_user", archive=True)
        self.client.login(username="stuck_user", password="pw")

    def start(self, prompt="ios app reviews", **extra):
        return json.decode(self.client.post("/discover/describe/start", dict(prompt=prompt, **extra)).content)

    def age(self, search_id, seconds):
        MDescribeSearch.objects(id=search_id).update_one(
            set__updated_date=datetime.datetime.now() - datetime.timedelta(seconds=seconds)
        )

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_only_one_search_runs_at_a_time(self, apply_async):
        first = self.start()
        second = self.start(prompt="long essays about cities")
        self.assertEqual(second["code"], -1)
        self.assertIn("already", second["message"])
        self.assertEqual(apply_async.call_count, 1)
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 1)

        MDescribeSearch.for_user(self.user.pk, first["search"]["id"]).mark_complete()
        self.assertEqual(self.start(prompt="long essays about cities")["code"], 1)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_a_search_that_went_quiet_is_marked_failed_and_refunded(self, apply_async):
        search_id = self.start()["search"]["id"]
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 1)

        self.age(search_id, STALE_AFTER_SECONDS - 30)
        status = json.decode(self.client.get("/discover/describe/status", {"search_id": search_id}).content)
        self.assertEqual(status["search"]["status"], "queued")

        self.age(search_id, STALE_AFTER_SECONDS + 30)
        status = json.decode(self.client.get("/discover/describe/status", {"search_id": search_id}).content)
        self.assertEqual(status["search"]["status"], STATUS_ERROR)
        self.assertTrue(status["search"]["error"])
        history = json.decode(self.client.get("/discover/describe/history").content)
        self.assertEqual(history["searches"][0]["status"], STATUS_ERROR)
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 0)

        rerun = self.start(search_id=search_id)
        self.assertEqual(rerun["code"], 1)
        self.assertEqual(apply_async.call_count, 2)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_a_stuck_search_does_not_block_a_new_one(self, apply_async):
        search_id = self.start()["search"]["id"]
        self.age(search_id, STALE_AFTER_SECONDS + 30)
        self.assertEqual(self.start(prompt="long essays about cities")["code"], 1)

    @patch("apps.describe.tasks.DescribeFeedSearch")
    def test_a_task_arriving_after_its_search_expired_does_not_run(self, pipeline_class):
        from apps.describe.tasks import DescribeFeedsSearch

        search = MDescribeSearch.start(self.user.pk, "ios app reviews", "request-0001")
        self.age(search.id, STALE_AFTER_SECONDS + 30)
        result = DescribeFeedsSearch(self.user.pk, str(search.id), request_id="request-0001")
        self.assertEqual(result["code"], -1)
        pipeline_class.assert_not_called()

    def test_a_search_that_errors_is_refunded(self):
        tracker = DescribeUsageTracker(self.user)
        search = MDescribeSearch.start(self.user.pk, "ios app reviews", "request-0001")
        search.charge(tracker.record_usage(search_id=search.id, request_id="request-0001"))
        search.mark_error("boom")
        self.assertEqual(tracker.daily_count(), 0)

    def test_a_refund_never_touches_another_search_with_the_same_request_id(self):
        tracker = DescribeUsageTracker(self.user)
        finished = MDescribeSearch.start(self.user.pk, "ios app reviews", "request-0001")
        finished.charge(tracker.record_usage(search_id=finished.id, request_id="request-0001"))
        finished.mark_complete()
        failed = MDescribeSearch.start(self.user.pk, "long essays about cities", "request-0001")
        failed.charge(tracker.record_usage(search_id=failed.id, request_id="request-0001"))
        failed.mark_error("boom")
        self.assertEqual(tracker.daily_count(), 1)

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    def test_a_start_that_arrives_while_another_is_being_created_is_refused(self, apply_async):
        from django.core.cache import cache

        lock = f"describe:start:{self.user.pk}"
        cache.add(lock, "other-request", 15)
        try:
            refused = self.start()
        finally:
            cache.delete(lock)
        self.assertEqual(refused["code"], -1)
        self.assertIn("already", refused["message"])
        self.assertEqual(apply_async.call_count, 0)
        self.assertEqual(MDescribeSearch.objects(user_id=self.user.pk).count(), 0)
        self.assertEqual(DescribeUsageTracker(self.user).daily_count(), 0)

        self.assertEqual(self.start()["code"], 1)
        self.assertIsNone(cache.get(lock))


class Test_DescribeTask(DescribeMongoTestCase):
    @patch("apps.describe.tasks.DescribeFeedSearch")
    def test_stale_task_does_not_run_a_replaced_search(self, pipeline_class):
        from apps.describe.tasks import DescribeFeedsSearch

        user = make_user("task_user", archive=True)
        search = MDescribeSearch.start(user.pk, "ios app reviews", "request-0001")
        MDescribeSearch.start(user.pk, "ios app reviews", "request-0002", search_id=str(search.id))
        result = DescribeFeedsSearch(user.pk, str(search.id), request_id="request-0001")
        self.assertEqual(result["code"], -1)
        pipeline_class.assert_not_called()

    @patch("apps.describe.views.DescribeFeedsSearch.apply_async")
    @patch("apps.describe.tasks.DescribeFeedSearch")
    def test_a_crash_tells_the_reader_something_went_wrong_without_the_exception(
        self, pipeline_class, apply_async
    ):
        from apps.describe.tasks import DescribeFeedsSearch

        user = make_user("crash_user", archive=True)
        self.client.login(username="crash_user", password="pw")
        started = json.decode(
            self.client.post("/discover/describe/start", {"prompt": "ios app reviews"}).content
        )
        search_id = started["search"]["id"]
        pipeline_class.return_value.run.side_effect = RuntimeError(
            "ServerSelectionTimeoutError: hdb-mongo-1:27017: timed out"
        )
        with patch("apps.describe.tasks.redis.Redis"), self.assertRaises(RuntimeError):
            DescribeFeedsSearch(user.pk, search_id)

        # The web tab, iOS and Android all show search.error from the status view as the status line.
        status = json.decode(self.client.get("/discover/describe/status", {"search_id": search_id}).content)
        self.assertEqual(status["search"]["status"], STATUS_ERROR)
        self.assertTrue(status["search"]["error"])
        self.assertNotIn("hdb-mongo-1", status["search"]["error"])


class Test_DescribeHelpers(TestCase):
    def test_parse_json_tolerates_fences_and_prose(self):
        self.assertEqual(parse_json('```json\n{"a": 1}\n```'), {"a": 1})
        self.assertEqual(parse_json('Here you go: [{"feed_id": 1}] hope it helps'), [{"feed_id": 1}])
        self.assertIsNone(parse_json("no json here"))
        self.assertIsNone(parse_json(None))

    def test_site_host_strips_www(self):
        self.assertEqual(site_host("https://www.example.com/path"), "example.com")
        self.assertEqual(site_host("https://blog.example.com/"), "blog.example.com")
        self.assertEqual(site_host("not a url"), "")
