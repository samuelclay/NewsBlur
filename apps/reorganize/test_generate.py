"""Tests for apps/reorganize/generate.py, which asks the model for a reorganization of a user's sites.

Every test drives generate_proposal() with a stand-in for the model and real database rows.
"""

import datetime
import itertools
import json
import threading
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from apps.monitor.models import MLLMCost
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.reorganize import generate, sites
from apps.reorganize.generate import generate_proposal
from apps.reorganize.plan import apply_plan
from apps.reorganize.test_derive import assign, moves_of, target
from apps.rss_feeds.models import Feed, MStory

NO_LOCKS = {"keep": [], "skip": []}

# The dev server shares this Redis and MongoDB, so test sites take ids far above any local feed and
# apart from the ids other test modules use.
FIRST_FEED_ID = 2_000_100_000


def answer(data, stop_reason="end_turn"):
    return {"data": data, "stop_reason": stop_reason, "input_tokens": 100, "output_tokens": 10}


def declined(stop_reason="refusal"):
    return answer(None, stop_reason)


def days_ago(days):
    return datetime.datetime.utcnow() - datetime.timedelta(days=days)


def month_of(date):
    return date.strftime("%Y-%m")


class FakeModel:
    """Stands in for the model. The design call gets design(), each assign call gets assign(feed_ids)
    for the ids of the sites in its batch, and every call is recorded with the timeout and retries
    it was sent with.

    Assign calls come from several threads at once (generate.ASSIGN_WORKERS), so they are recorded
    in the order they arrive, and an assign handler that answers by batch should tell the batch by
    its feed ids rather than by how many calls came before it."""

    def __init__(self, design=None, assign=None):
        self.design = design or (lambda: answer({"targets": []}))
        self.assign = assign or (lambda feed_ids: answer({"assignments": []}))
        self.calls = []

    def __call__(self, system, content, schema, effort, timeout=None, retries=None):
        designs = "targets" in schema["properties"]
        text = "\n".join(block["text"] for block in system) + "\n" + content
        self.calls.append(
            {"designs": designs, "text": text, "content": content, "timeout": timeout, "retries": retries}
        )
        if designs:
            return self.design()
        return self.assign([digest["id"] for digest in digests_in(content)])

    def assign_calls(self):
        return [call for call in self.calls if not call["designs"]]

    def digests(self):
        """{feed id: digest} for every site an assign call was sent."""
        return {
            digest["id"]: digest for call in self.assign_calls() for digest in digests_in(call["content"])
        }


def digests_in(content):
    return [json.loads(line) for line in content.splitlines() if line.startswith("{")]


@override_settings(ANTHROPIC_API_KEY="sk-ant-test-" + "k" * 24)
class GenerateTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="organizer", password="test")
        self.next_feed_id = FIRST_FEED_ID
        self.redis = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        # Cost records land in the shared analytics database, so each test removes the ones it made.
        # The per-day cost counters in Redis are shared with the dev server and are left alone.
        counters = patch("apps.statistics.rllm_costs.RLLMCosts.record")
        counters.start()
        self.addCleanup(counters.stop)
        self.costs_before = set(self.cost_records().scalar("id"))
        self.addCleanup(self.delete_new_cost_records)

    def cost_records(self):
        return MLLMCost.objects(user_id=self.user.pk, feature="reorganize")

    def new_cost_records(self):
        return [record for record in self.cost_records() if record.id not in self.costs_before]

    def delete_new_cost_records(self):
        for record in self.new_cost_records():
            record.delete()

    def add_site(
        self,
        title,
        user_title=None,
        domain=None,
        tagline=None,
        tags=(),
        failing=False,
        active=True,
        created=None,
        stories_last_month=0,
        last_story_date=None,
    ):
        feed_id = self.next_feed_id
        self.next_feed_id += 1
        domain = domain or "site-%s.example.com" % feed_id
        self.addCleanup(self.redis.delete, "F:%s" % feed_id, "zF:%s" % feed_id)
        self.addCleanup(MStory.objects(story_feed_id=feed_id).delete)
        feed = Feed.objects.create(
            pk=feed_id,
            feed_address="https://%s/rss" % domain,
            feed_link="https://%s/" % domain,
            feed_title=title,
            has_feed_exception=failing,
            stories_last_month=stories_last_month,
            last_story_date=last_story_date,
        )
        if created:
            Feed.objects.filter(pk=feed_id).update(creation=created)
        if tagline or tags:
            feed.data.feed_tagline = tagline
            feed.data.popular_tags = json.dumps([list(tag) for tag in tags])
            feed.data.save()
        UserSubscription.objects.create(user=self.user, feed=feed, active=active, user_title=user_title)
        return feed_id

    def add_sites(self, count):
        """`count` plain subscribed sites, made in bulk."""
        feed_ids = list(range(self.next_feed_id, self.next_feed_id + count))
        self.next_feed_id += count
        now = datetime.datetime.utcnow()
        feeds = []
        for feed_id in feed_ids:
            address = "https://bulk-%s.example.com/rss" % feed_id
            link = "https://bulk-%s.example.com/" % feed_id
            feeds.append(
                Feed(
                    pk=feed_id,
                    feed_address=address,
                    feed_link=link,
                    feed_title="Bulk Site %s" % feed_id,
                    hash_address_and_link=Feed.generate_hash_address_and_link(address, link),
                    last_update=now,
                    next_scheduled_update=now,
                )
            )
        Feed.objects.bulk_create(feeds)
        UserSubscription.objects.bulk_create(
            [UserSubscription(user=self.user, feed_id=feed_id, active=True) for feed_id in feed_ids]
        )
        return feed_ids

    def add_story(self, feed_id, title, days):
        MStory(
            story_feed_id=feed_id,
            story_date=days_ago(days),
            story_title=title,
            story_guid="%s-%s" % (feed_id, title),
            story_permalink="https://example.com/%s/%s" % (feed_id, days),
        ).save()

    def set_tree(self, folders):
        UserSubscriptionFolders.objects.update_or_create(
            user=self.user, defaults={"folders": json.dumps(folders)}
        )

    def tree(self):
        return json.loads(UserSubscriptionFolders.objects.get(user=self.user).folders)

    def generate(self, level, model, find_dead=False, instructions="", locks=NO_LOCKS, progress=None):
        return generate_proposal(
            self.user,
            level,
            find_dead,
            instructions,
            locks,
            language="en",
            progress=progress,
            model_call=model,
        )

    def apply_cleanly(self, proposal, locks=NO_LOCKS):
        result = apply_plan(self.tree(), proposal, {}, locks)
        self.assertEqual(result.skipped, [])
        return result


class Test_WhatTheModelSees(GenerateTestCase):
    def test_digest_carries_the_users_title_address_tagline_tags_and_latest_headlines(self):
        site = self.add_site(
            "The Feed's Own Title",
            user_title="My Name For It",
            domain="digest-site.example.com",
            tagline="A tagline that goes on " * 40,
            tags=[("python", 30), ("django", 20), ("web", 9), ("css", 8), ("js", 7), ("rss", 6), ("go", 5)],
        )
        older = ("Second newest", "Third newest", "Fourth newest", "Fifth newest", "Sixth newest", "Oldest")
        for position, title in enumerate(older):
            self.add_story(site, title, 20 + 10 * position)
        self.add_story(site, "Newest " + "word " * 80, 10)
        untitled = self.add_site("A feed title that runs on " * 20)
        self.set_tree([{"Tech": [site, untitled]}])

        model = FakeModel()
        self.generate("tidy", model)

        digests = model.digests()
        digest = digests[site]
        self.assertEqual(digest["title"], "My Name For It")
        self.assertIn("digest-site.example.com", digest["address"])
        self.assertTrue(digest["tagline"].startswith("A tagline that goes on"))
        self.assertLessEqual(len(digest["tagline"]), sites.TAGLINE_LIMIT)
        self.assertEqual(digest["tags"][:2], ["python", "django"])
        self.assertLessEqual(len(digest["tags"]), sites.TAGS_PER_SITE)
        # Only the newest five, newest first.
        self.assertEqual(
            digest["headlines"][1:], ["Second newest", "Third newest", "Fourth newest", "Fifth newest"]
        )
        self.assertTrue(digest["headlines"][0].startswith("Newest word"))
        self.assertLessEqual(len(digest["headlines"][0]), sites.HEADLINE_LIMIT)
        self.assertEqual(digest["folders"], ["Tech"])

        self.assertTrue(digests[untitled]["title"].startswith("A feed title that runs on"))
        self.assertLessEqual(len(digests[untitled]["title"]), sites.TITLE_LIMIT)
        self.assertFalse(digests[untitled].get("headlines"))

    def test_only_the_hostname_of_a_sites_address_reaches_the_model(self):
        # A private feed with no site link, whose address holds credentials and a token.
        private = self.add_site("Private Feed")
        Feed.objects.filter(pk=private).update(
            feed_link="",
            feed_address=(
                "https://alice42:s3cr3tpw@feeds.example.com:8443/private/TOKEN123.xml?key=QUERY9#FRAG7"
            ),
        )
        linked = self.add_site("Linked Blog")
        Feed.objects.filter(pk=linked).update(
            feed_link="https://linked-blog.example.org/archive/ISSUE77?ref=REFCODE5",
            feed_address="https://linked-blog.example.org/rss?token=FEEDTOKEN3",
        )
        # A site link saved relative to its feed, whose first segment is a token.
        relative = self.add_site("Relative Link")
        Feed.objects.filter(pk=relative).update(
            feed_link="RELTOKEN4/archive",
            feed_address="https://relative-link.example.net/feed.xml",
        )
        self.set_tree([{"Tech": [private, linked, relative]}])
        model = FakeModel(design=lambda: answer({"targets": [target("t1", "Tech", continues=["e0"])]}))

        self.generate("reorganize", model)

        digests = model.digests()
        self.assertEqual(digests[private]["address"], "feeds.example.com")
        self.assertEqual(digests[linked]["address"], "linked-blog.example.org")
        self.assertEqual(digests[relative]["address"], "relative-link.example.net")
        everything = "\n".join(call["text"] for call in model.calls)
        self.assertTrue(any(call["designs"] for call in model.calls))
        for secret in ("alice42", "s3cr3tpw", "8443", "private/", "TOKEN123", "QUERY9", "FRAG7"):
            self.assertNotIn(secret, everything)
        for secret in ("archive/", "ISSUE77", "REFCODE5", "FEEDTOKEN3"):
            self.assertNotIn(secret, everything)
        self.assertNotIn("reltoken4", everything.lower())

    def test_site_only_in_a_skip_folder_never_reaches_the_model(self):
        hidden = self.add_site("Hidden Diary", domain="hidden-diary.example.com", failing=True)
        self.add_story(hidden, "Hidden headline", 900)
        kept = self.add_site("Kept Journal")
        shown = self.add_site("Shown Blog")
        self.set_tree([{"Secret Stash": [hidden]}, {"Locked Shelf": [kept]}, {"Blogs": [shown]}])
        guarded = {"keep": [["Locked Shelf"]], "skip": [["Secret Stash"]]}
        model = FakeModel(design=lambda: answer({"targets": [target("t1", "Blogs", continues=["e2"])]}))

        result = self.generate("reorganize", model, find_dead=True, locks=guarded)

        self.assertEqual(result["code"], generate.READY)
        everything = "\n".join(call["text"] for call in model.calls)
        for trace in (str(hidden), "Hidden Diary", "hidden-diary", "Hidden headline", "Secret Stash"):
            self.assertNotIn(trace, everything)
        self.assertNotIn("Locked Shelf", everything)
        digests = model.digests()
        self.assertEqual(digests[kept]["folders"], [])
        self.assertEqual(digests[shown]["folders"], ["Blogs"])


class Test_DeadSites(GenerateTestCase):
    def setUp(self):
        super().setUp()
        self.failing_old = self.add_site("Failing Old", failing=True)
        self.add_story(self.failing_old, "Last words", 400)
        self.failing_lately = self.add_site("Failing Lately", failing=True)
        self.add_story(self.failing_lately, "Went quiet", 210)
        # Failing sites that never had a story, one added long ago and one added too lately to flag.
        self.failing_never = self.add_site(
            "Failing Never", failing=True, created=days_ago(1000).date(), last_story_date=days_ago(0)
        )
        self.failing_new = self.add_site(
            "Failing New", failing=True, created=days_ago(100).date(), last_story_date=days_ago(0)
        )
        # The stored last story date can be stale; the story itself is recent.
        self.failing_recent = self.add_site("Failing Recent", failing=True, last_story_date=days_ago(800))
        self.add_story(self.failing_recent, "Still posting", 30)
        self.failing_ancient = self.add_site("Failing Ancient", failing=True)
        self.add_story(self.failing_ancient, "Long gone", 1000)
        # stories_last_month is only recounted when new stories arrive, so it can be stale too.
        self.quiet = self.add_site("Quiet", stories_last_month=4, last_story_date=days_ago(900))
        self.add_story(self.quiet, "Long ago", 900)
        self.muted = self.add_site("Muted", active=False)
        self.add_story(self.muted, "Muted and old", 900)
        # A feed with no stories gets the current time as its last story date.
        self.never = self.add_site("Never Posted", created=days_ago(1000).date(), last_story_date=days_ago(0))
        self.young = self.add_site("Brand New", created=days_ago(100).date(), last_story_date=days_ago(0))
        self.lively = self.add_site("Lively")
        self.add_story(self.lively, "Fresh enough", 100)
        # Only recent stories stay in Redis, so this site's only evidence is its stored story.
        self.redis.delete("F:%s" % self.lively, "zF:%s" % self.lively)
        self.set_tree(
            [
                {
                    "Everything": [
                        self.failing_old,
                        self.failing_lately,
                        self.failing_never,
                        self.failing_new,
                        self.failing_recent,
                        self.failing_ancient,
                        self.quiet,
                        self.muted,
                        self.never,
                        self.young,
                        self.lively,
                    ]
                }
            ]
        )

    def test_dead_sites_are_flagged_by_rule(self):
        result = self.generate("tidy", FakeModel(), find_dead=True)

        flagged = {
            entry["feed_id"]: (entry["cause"], entry["since"], entry["suggest"])
            for entry in result["proposal"]["dead"]
        }
        self.assertEqual(
            flagged,
            {
                self.failing_old: ("failing", month_of(days_ago(400)), "unsubscribe"),
                self.failing_lately: ("failing", month_of(days_ago(210)), "unsubscribe"),
                self.failing_never: ("failing", None, "unsubscribe"),
                self.failing_ancient: ("failing", month_of(days_ago(1000)), "unsubscribe"),
                self.quiet: ("quiet", month_of(days_ago(900)), "mute"),
                self.never: ("quiet", None, "mute"),
            },
        )
        self.apply_cleanly(result["proposal"])

    def test_nothing_is_flagged_unless_asked(self):
        result = self.generate("tidy", FakeModel(), find_dead=False)

        self.assertEqual(result["proposal"]["dead"], [])


class Test_Levels(GenerateTestCase):
    def test_tidy_files_sites_into_existing_folders_without_a_design_call(self):
        phones = self.add_site("Phones Weekly")
        pasta = self.add_site("Pasta Daily")
        laptops = self.add_site("Laptop News")
        self.set_tree([{"Tech": [phones, pasta]}, {"Cooking": [laptops]}])
        model = FakeModel(
            design=lambda: self.fail("tidy asks for no folder design"),
            assign=lambda feed_ids: answer(
                {"assignments": [assign(pasta, "e1"), assign(laptops, "e0"), assign(phones, "t1")]}
            ),
        )

        result = self.generate("tidy", model)

        self.assertEqual(result["code"], generate.READY)
        proposal = result["proposal"]
        self.assertEqual(proposal["ops"], [])
        self.assertEqual(sorted(moves_of(proposal)), sorted([(pasta, "e0", "e1"), (laptops, "e1", "e0")]))
        self.assertEqual(
            self.apply_cleanly(proposal).folders, [{"Tech": [phones, laptops]}, {"Cooking": [pasta]}]
        )

    def test_no_site_is_moved_to_the_top_level_but_top_level_sites_are_filed(self):
        loose = self.add_site("Loose Site")
        gadgets = self.add_site("Gadget Blog")
        self.set_tree([loose, {"Tech": [gadgets]}])
        for level, folder in (("tidy", "e0"), ("reorganize", "t1"), ("fresh", "t1")):
            model = FakeModel(
                design=lambda: answer({"targets": [target("t1", "Tech", continues=["e0"])]}),
                assign=lambda feed_ids: answer(
                    {"assignments": [assign(gadgets, "root"), assign(loose, folder)]}
                ),
            )

            result = self.generate(level, model)

            self.assertEqual(moves_of(result["proposal"]), [(loose, "root", "e0")])
            self.assertEqual(self.apply_cleanly(result["proposal"]).folders, [{"Tech": [gadgets, loose]}])

    def test_newsletters_folder_is_never_renamed_nested_or_merged_away(self):
        letter = self.add_site("A Newsletter")
        other_letter = self.add_site("Another Newsletter")
        gadgets = self.add_site("Gadget Blog")
        self.set_tree([{"Newsletters": [letter, other_letter]}, {"Tech": [gadgets]}])
        model = FakeModel(
            design=lambda: answer(
                {
                    "targets": [
                        target("t1", "Reading"),
                        target("t2", "Inbox", parent="t1", continues=["e0"]),
                        target("t3", "Tech", continues=["e1", "e0"]),
                    ]
                }
            ),
            assign=lambda feed_ids: answer({"assignments": [assign(letter, "t3")]}),
        )

        result = self.generate("reorganize", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertIn((letter, "e0", "e1"), moves_of(result["proposal"]))
        self.assertEqual(
            self.apply_cleanly(result["proposal"]).folders,
            [{"Newsletters": [other_letter]}, {"Tech": [gadgets, letter]}],
        )


class Test_Batches(GenerateTestCase):
    def setUp(self):
        super().setUp()
        # Five batches: four full ones and one of ten.
        self.site_ids = self.add_sites(4 * generate.ASSIGN_BATCH_SIZE + 10)
        self.set_tree([{"Inbox": self.site_ids}, {"Sorted": []}])

    def batch_of(self, feed_ids):
        """The index of the batch holding `feed_ids`, counting batches in the order of the sites."""
        return self.site_ids.index(feed_ids[0]) // generate.ASSIGN_BATCH_SIZE

    def answer_batches(self, declines):
        """An assign handler that gives the stop reasons in `declines` to the first batches, and
        files every site of every other batch into Sorted."""

        def handler(feed_ids):
            batch = self.batch_of(feed_ids)
            if batch < len(declines):
                return declined(declines[batch])
            return answer({"assignments": [assign(feed_id, "e1") for feed_id in feed_ids]})

        return handler

    def test_declined_or_cut_off_batches_are_skipped_and_counted(self):
        model = FakeModel(assign=self.answer_batches(["refusal", "max_tokens"]))

        result = self.generate("tidy", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(result["stats"]["skipped_batches"], 2)
        skipped = set(self.site_ids[: 2 * generate.ASSIGN_BATCH_SIZE])
        moved = {feed_id for feed_id, _, _ in moves_of(result["proposal"])}
        self.assertEqual(moved, set(self.site_ids) - skipped)

    def test_batches_are_asked_at_once_and_their_answers_taken_in_batch_order(self):
        others_answered = threading.Event()
        answered = []
        lock = threading.Lock()

        def handler(feed_ids):
            batch = self.batch_of(feed_ids)
            if batch == 0:
                # The first batch answers once the four after it have, which only calls made at
                # the same time allow before the wait runs out.
                others_answered.wait(timeout=10)
            with lock:
                answered.append(batch)
                if len(answered) == 4:
                    others_answered.set()
            return answer({"assignments": [assign(feed_id, "e1") for feed_id in feed_ids]})

        result = self.generate("tidy", FakeModel(assign=handler))

        self.assertEqual(answered[-1], 0)
        self.assertEqual([entry["feed_id"] for entry in result["answer"]["assignments"]], self.site_ids)
        self.assertEqual([feed_id for feed_id, _, _ in moves_of(result["proposal"])], self.site_ids)

    def test_a_run_that_raises_still_records_what_its_calls_cost(self):
        def broken(feed_ids):
            raise ValueError("unexpected answer object")

        with self.assertRaises(ValueError):
            self.generate("reorganize", FakeModel(assign=broken))

        # Only the design call answered before the assign calls raised.
        records = self.new_cost_records()
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0].input_tokens, records[0].output_tokens), (100, 10))

    def test_calls_still_out_when_a_run_fails_record_their_cost_once_they_answer(self):
        answered = []
        lock = threading.Lock()
        all_out = threading.Barrier(4)
        run_failed, workers = self.held_call()

        def handler(feed_ids):
            with lock:
                workers.append(threading.current_thread())
            # The first four batches go out together. The second raises, and the others answer only
            # once the run has failed because of it.
            all_out.wait(timeout=10)
            batch = self.batch_of(feed_ids)
            if batch == 1:
                raise ValueError("unexpected answer object")
            run_failed.wait(timeout=10)
            reply = answer({"assignments": []})
            if batch == 0:
                reply.update(input_tokens=7000, output_tokens=700)
            with lock:
                answered.append((reply["input_tokens"], reply["output_tokens"]))
            return reply

        with self.assertRaises(ValueError):
            self.generate("tidy", FakeModel(assign=handler))
        run_failed.set()
        for worker in workers:
            worker.join(timeout=10)

        recorded = [(record.input_tokens, record.output_tokens) for record in self.new_cost_records()]
        self.assertIn((7000, 700), answered)
        self.assertEqual(sorted(recorded), sorted(answered))

    # The clock reading by which the runs below must have every call back.
    DEADLINE = 1000

    def run_on_clock(self, level, times):
        """A run whose calls must be back by DEADLINE, on a clock that reads `times` in turn and then
        stays at the last. The run reads it once before sending each call. Returns the result, the
        model, and the progress reports as (step, done, total)."""
        readings = itertools.count()
        model = FakeModel(assign=self.answer_batches([]))
        reports = []
        result = generate_proposal(
            self.user,
            level,
            False,
            "",
            NO_LOCKS,
            progress=lambda step, done, total: reports.append((step, done, total)),
            model_call=model,
            deadline=self.DEADLINE,
            clock=lambda: times[min(next(readings), len(times) - 1)],
        )
        return result, model, reports

    def fits(self, call, time_left):
        """Whether every attempt of `call`, with its connections and the waits before its retries,
        ends within `time_left` seconds."""
        attempts = call["retries"] + 1
        spent = (
            attempts * (call["timeout"] + generate.CONNECT_TIMEOUT) + call["retries"] * generate.RETRY_WAIT
        )
        return spent <= time_left

    def test_each_call_is_sent_with_a_timeout_and_retries_that_fit_the_time_left(self):
        plenty = 0
        # Room for one full attempt but not for a retry as well.
        near_end = self.DEADLINE - generate.REQUEST_TIMEOUT
        # Too little for even the shortest attempt worth sending.
        too_late = self.DEADLINE - generate.MIN_ANSWER_TIMEOUT

        # Two batches go out with plenty of time, the third near the end, and the last two never.
        result, model, reports = self.run_on_clock("tidy", [plenty, plenty, near_end, too_late])

        sent = {
            self.batch_of([digest["id"] for digest in digests_in(call["content"])]): call
            for call in model.assign_calls()
        }
        self.assertEqual(sorted(sent), [0, 1, 2])
        for batch in (0, 1):
            self.assertEqual(
                (sent[batch]["timeout"], sent[batch]["retries"]),
                (generate.REQUEST_TIMEOUT, generate.REQUEST_RETRIES),
            )
        self.assertTrue(self.fits(sent[2], self.DEADLINE - near_end))
        self.assertGreaterEqual(sent[2]["timeout"], generate.MIN_ANSWER_TIMEOUT)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(result["stats"]["skipped_batches"], 2)
        moved = [feed_id for feed_id, _, _ in moves_of(result["proposal"])]
        self.assertEqual(moved, self.site_ids[: 3 * generate.ASSIGN_BATCH_SIZE])

        # One report covers both batches never sent, and progress still ends at its total.
        self.assertEqual(len([step for step, _, _ in reports if step == "assign"]), 4)
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual(dones[-1], reports[-1][2])

    def test_the_design_call_is_bounded_by_the_time_left_too(self):
        near_end = self.DEADLINE - generate.REQUEST_TIMEOUT

        result, model, _ = self.run_on_clock("reorganize", [near_end])

        designs = [call for call in model.calls if call["designs"]]
        self.assertEqual(len(designs), 1)
        self.assertTrue(self.fits(designs[0], self.DEADLINE - near_end))

        # With too little left for the design call, the run fails as a failed design call does.
        result, model, _ = self.run_on_clock("reorganize", [self.DEADLINE - generate.MIN_ANSWER_TIMEOUT])

        self.assertEqual(result, {"code": generate.MODEL_FAILED})
        self.assertEqual(model.calls, [])

    def recorded_costs(self):
        return sorted((record.input_tokens, record.output_tokens) for record in self.new_cost_records())

    def held_call(self):
        """(the event that lets a blocked call answer, the list its thread is added to). However the
        test ends, the call is released and its thread joined before the next test starts, so a
        failed assertion cannot leave it to record its cost in the middle of another test."""
        release, late_worker = threading.Event(), []
        # Cleanups run last in, first out: the release, then the join.
        self.addCleanup(lambda: [worker.join(timeout=10) for worker in late_worker])
        self.addCleanup(release.set)
        return release, late_worker

    def test_a_call_still_out_at_the_deadline_is_not_waited_for_and_its_batch_is_skipped(self):
        late_out = threading.Event()
        release, late_worker = self.held_call()
        reports = []

        def handler(feed_ids):
            if self.batch_of(feed_ids) == 3:
                # The fourth batch is still out when the run's time is up, and answers afterwards.
                late_worker.append(threading.current_thread())
                late_out.set()
                release.wait(timeout=10)
                return dict(answer({"assignments": []}), input_tokens=7000, output_tokens=700)
            late_out.wait(timeout=10)
            return answer({"assignments": [assign(feed_id, "e1") for feed_id in feed_ids]})

        def clock():
            # The deadline passes once the run has taken the other four batches' answers.
            taken = len([step for step, _, _ in reports if step == "assign"])
            return self.DEADLINE + 1 if taken >= 4 else 0

        result = generate_proposal(
            self.user,
            "tidy",
            False,
            "",
            NO_LOCKS,
            progress=lambda step, done, total: reports.append((step, done, total)),
            model_call=FakeModel(assign=handler),
            deadline=self.DEADLINE,
            clock=clock,
        )

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(result["stats"]["skipped_batches"], 1)
        late_batch = set(self.site_ids[3 * generate.ASSIGN_BATCH_SIZE : 4 * generate.ASSIGN_BATCH_SIZE])
        moved = [feed_id for feed_id, _, _ in moves_of(result["proposal"])]
        self.assertEqual(moved, [feed_id for feed_id in self.site_ids if feed_id not in late_batch])
        # One report covers the batch left out, and progress still ends at its total.
        self.assertEqual(len([step for step, _, _ in reports if step == "assign"]), 5)
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual(dones[-1], reports[-1][2])
        self.assertEqual(self.recorded_costs(), [(400, 40)])

        release.set()
        late_worker[0].join(timeout=10)

        self.assertEqual(self.recorded_costs(), [(400, 40), (7000, 700)])

    def test_a_design_call_still_out_at_the_deadline_fails_the_run(self):
        design_out = threading.Event()
        release, late_worker = self.held_call()
        readings = itertools.count()

        def design():
            late_worker.append(threading.current_thread())
            design_out.set()
            release.wait(timeout=10)
            return dict(answer({"targets": []}), input_tokens=7000, output_tokens=700)

        def clock():
            # The design call is sent with plenty of time, and by the time the run looks again, with
            # the call out, the deadline has passed.
            if next(readings) == 0:
                return 0
            self.assertTrue(design_out.wait(timeout=10), "the design call never started")
            return self.DEADLINE + 1

        model = FakeModel(design=design)

        result = generate_proposal(
            self.user,
            "reorganize",
            False,
            "",
            NO_LOCKS,
            model_call=model,
            deadline=self.DEADLINE,
            clock=clock,
        )

        self.assertEqual(result, {"code": generate.MODEL_FAILED})
        self.assertEqual(model.assign_calls(), [])
        self.assertEqual(self.recorded_costs(), [])

        release.set()
        late_worker[0].join(timeout=10)

        self.assertEqual(self.recorded_costs(), [(7000, 700)])

    def test_the_wait_for_a_call_that_never_answers_ends_at_the_deadline(self):
        # The one test here that waits in real time, for the quarter second the run has left.
        time_left = 0.25
        design_out, answered = threading.Event(), threading.Event()
        release, late_worker = self.held_call()
        readings = itertools.count()
        sent_at = []

        def design():
            late_worker.append(threading.current_thread())
            design_out.set()
            release.wait(timeout=10)
            answered.set()
            return answer({"targets": []})

        def clock():
            # The design call is sent with plenty of time. Once it is out, the clock runs in real
            # time with `time_left` to go, so the run starts waiting with time left and no call
            # ever wakes it.
            if next(readings) == 0:
                return 0
            self.assertTrue(design_out.wait(timeout=10), "the design call never started")
            if not sent_at:
                sent_at.append(time.monotonic())
            return self.DEADLINE - time_left + (time.monotonic() - sent_at[0])

        result = generate_proposal(
            self.user,
            "reorganize",
            False,
            "",
            NO_LOCKS,
            model_call=FakeModel(design=design),
            deadline=self.DEADLINE,
            clock=clock,
        )
        # Timed from when the call was out, which is when the clock started running.
        waited = time.monotonic() - sent_at[0]

        self.assertEqual(result, {"code": generate.MODEL_FAILED})
        self.assertFalse(answered.is_set())
        self.assertGreaterEqual(waited, time_left)
        self.assertLess(waited, 5)

    def test_run_fails_when_more_than_half_the_batches_are_declined(self):
        model = FakeModel(assign=self.answer_batches(["refusal", "refusal", "max_tokens"]))

        result = self.generate("tidy", model)

        self.assertEqual(result, {"code": generate.MODEL_DECLINED})

    def test_one_cost_record_holds_the_tokens_of_every_call(self):
        model = FakeModel(assign=self.answer_batches(["refusal"]))

        self.generate("reorganize", model)

        records = self.new_cost_records()
        self.assertEqual(len(records), 1)
        self.assertEqual((records[0].input_tokens, records[0].output_tokens), (600, 60))
        self.assertEqual(records[0].provider, "anthropic")

    def test_progress_never_goes_backwards_and_ends_at_its_total(self):
        reports = []

        self.generate(
            "reorganize",
            FakeModel(assign=self.answer_batches([])),
            progress=lambda step, done, total: reports.append((done, total)),
        )

        dones = [done for done, _ in reports]
        totals = {total for _, total in reports}
        self.assertEqual(len(totals), 1)
        self.assertEqual(dones, sorted(dones))
        self.assertEqual(dones[-1], totals.pop())
        self.assertGreater(len(reports), 2)


class Test_DesignFailures(GenerateTestCase):
    def setUp(self):
        super().setUp()
        self.gadgets = self.add_site("Gadget Blog")
        self.set_tree([{"Tech": [self.gadgets]}])

    def test_declined_design_fails_the_run(self):
        for stop_reason in ("refusal", "max_tokens"):
            model = FakeModel(design=lambda: declined(stop_reason))

            result = self.generate("reorganize", model)

            self.assertEqual(result, {"code": generate.MODEL_DECLINED})
            self.assertEqual(model.assign_calls(), [])

    def test_failed_design_call_fails_the_run(self):
        model = FakeModel(design=lambda: answer(None, "error"))

        self.assertEqual(self.generate("fresh", model), {"code": generate.MODEL_FAILED})


class Test_MalformedAnswers(GenerateTestCase):
    def setUp(self):
        super().setUp()
        self.gadgets = self.add_site("Gadget Blog")
        self.phones = self.add_site("Phones Weekly")
        self.set_tree([{"Tech": [self.gadgets]}, {"Sorted": [self.phones]}])

    def test_unusable_entries_are_dropped_and_the_rest_applies(self):
        targets = [
            None,
            "t1",
            {"id": 5, "name": "Numbered"},
            {
                "id": "t1",
                "name": "Sorted Stuff",
                "parent": "nowhere",
                "continues": ["e9", None, "e1"],
                "reason": 7,
            },
            {"id": "t1", "name": "Second t1"},
            {"name": "No id"},
        ]
        assignments = [
            None,
            "assign everything",
            {"feed_id": str(self.gadgets), "folder": "t1"},
            {"feed_id": 999_999_999, "folder": "t1"},
            {"feed_id": self.gadgets, "folder": "nowhere"},
            {"feed_id": self.gadgets, "folder": "t1", "reason": ["not", "text"]},
        ]
        model = FakeModel(
            design=lambda: answer({"targets": targets}),
            assign=lambda feed_ids: answer({"assignments": assignments}),
        )

        result = self.generate("reorganize", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(
            self.apply_cleanly(result["proposal"]).folders, [{"Sorted Stuff": [self.phones, self.gadgets]}]
        )

    def test_answers_of_the_wrong_shape_fail_without_raising(self):
        for data in ({"targets": "everything"}, ["t1"], None, {"folders": []}):
            model = FakeModel(design=lambda: answer(data))
            self.assertEqual(self.generate("reorganize", model), {"code": generate.MODEL_FAILED})

        for data in ({"assignments": {"feed_id": self.gadgets}}, [], None):
            model = FakeModel(assign=lambda feed_ids: answer(data))
            self.assertEqual(self.generate("tidy", model), {"code": generate.MODEL_FAILED})


class Test_NothingToAsk(GenerateTestCase):
    @override_settings(ANTHROPIC_API_KEY="")
    def test_without_an_api_key_the_model_is_never_called(self):
        self.set_tree([{"Tech": [self.add_site("Gadget Blog")]}])
        model = FakeModel()

        self.assertEqual(self.generate("reorganize", model), {"code": generate.NO_API_KEY})
        self.assertEqual(model.calls, [])
        self.assertEqual(self.new_cost_records(), [])

    def test_an_account_with_no_sites_is_not_sent_to_the_model(self):
        self.set_tree([{"Empty": []}])
        model = FakeModel()

        self.assertEqual(self.generate("reorganize", model), {"code": generate.NOTHING_TO_ORGANIZE})
        self.assertEqual(model.calls, [])
