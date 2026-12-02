"""Tests for apps/reorganize/generate.py, which asks the model for a reorganization of a user's sites.

Every test drives generate_proposal() with a stand-in for the model and real database rows.
"""

import base64
import datetime
import itertools
import json
import os
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import elasticsearch
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import DatabaseError
from django.test import TestCase, override_settings

from apps.discover.models import PopularFeed
from apps.monitor.models import MLLMCost
from apps.reader.models import MFolderIcon, UserSubscription, UserSubscriptionFolders
from apps.reorganize import generate, icons, prompts, sites, suggest
from apps.reorganize.generate import generate_proposal
from apps.reorganize.models import DEFAULT_FOLDER_SIZE, NO_FOLDER_LIMIT
from apps.reorganize.plan import FolderTree, apply_plan
from apps.reorganize.test_derive import assign, moves_of, target
from apps.rss_feeds.models import Feed, MStory
from apps.search.models import SearchFeed
from utils.llm_costs import LLMCostTracker
from utils.llm_models import ANTHROPIC_MODEL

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
    for the ids of the sites in its batch, the icon call gets icons(folders) for the folders its
    message lists, and every call is recorded with the timeout and retries it was sent with.

    Assign calls come from several threads at once (generate.ASSIGN_WORKERS), so they are recorded
    in the order they arrive, and an assign handler that answers by batch should tell the batch by
    its feed ids rather than by how many calls came before it."""

    def __init__(self, design=None, assign=None, suggest=None, revise=None, icons=None):
        self.design = design or (lambda: answer({"targets": []}))
        # By default no folder gets an icon.
        self.icons = icons or (lambda folders: answer({"icons": []}))
        self.assign = assign or (lambda feed_ids: answer({"assignments": []}))
        self.suggest = suggest or pick_every_candidate
        # A revise call gets revise(content), and by default keeps the design it was shown and moves nothing.
        self.revise = revise or (lambda content: answer({"targets": design_in(content), "assignments": []}))
        self.calls = []

    def __call__(self, system, content, schema, effort, timeout=None, retries=None):
        revises = schema is prompts.REVISE_SCHEMA or schema is prompts.REVISE_TIDY_SCHEMA
        designs = not revises and "targets" in schema["properties"]
        suggests = "folders" in schema["properties"]
        chooses_icons = "icons" in schema["properties"]
        system_text = "\n".join(block["text"] for block in system)
        text = system_text + "\n" + content
        self.calls.append(
            {
                "designs": designs,
                "suggests": suggests,
                "revises": revises,
                "icons": chooses_icons,
                "system": system_text,
                "text": text,
                "content": content,
                "timeout": timeout,
                "retries": retries,
            }
        )
        if revises:
            return self.revise(content)
        if designs:
            return self.design()
        if suggests:
            return self.suggest(folders_in(content))
        if chooses_icons:
            return self.icons(digests_in(content))
        return self.assign([digest["id"] for digest in digests_in(content)])

    def assign_calls(self):
        return [
            call
            for call in self.calls
            if not call["designs"] and not call["suggests"] and not call["revises"] and not call["icons"]
        ]

    def icon_calls(self):
        return [call for call in self.calls if call["icons"]]

    def revise_calls(self):
        return [call for call in self.calls if call["revises"]]

    def suggest_calls(self):
        return [call for call in self.calls if call["suggests"]]

    def offered(self):
        """{folder key: [the ids of the candidates it was shown]} over every suggest call."""
        return {
            folder["header"]["id"]: [candidate["id"] for candidate in folder["candidates"]]
            for call in self.suggest_calls()
            for folder in folders_in(call["content"])
        }

    def digests(self):
        """{feed id: digest} for every site an assign call was sent."""
        return {
            digest["id"]: digest for call in self.assign_calls() for digest in digests_in(call["content"])
        }


def digests_in(content):
    return [json.loads(line) for line in content.splitlines() if line.startswith("{")]


def design_in(content):
    """The targets of the design a revise call's message shows, each as {"id", "name", "parent",
    "continues", "path"}, or [] for a tidy proposal's, which shows none."""
    if "<design>\n" not in content:
        return []
    return digests_in(content.split("<design>\n", 1)[1].split("</design>", 1)[0])


def sites_in(content):
    """{feed id: (paths now, paths the proposal puts it in)} for each site a revise call's message
    shows, read from the folder headings it is listed under and, for a site the proposal moves, the
    paths now its line adds."""
    block = content.split("<sites>\n", 1)[1].split("</sites>", 1)[0]
    placed, now, heading = {}, {}, None
    for line in block.splitlines():
        if line == prompts.NO_OPEN_FOLDER_HEADING:
            heading = None
            continue
        if line.startswith("# "):
            heading = line[2:]
            continue
        columns = line.split("\t")
        feed_id = int(columns[0])
        placed.setdefault(feed_id, [])
        if heading is not None:
            placed[feed_id].append(heading)
        if len(columns) > 3:
            now[feed_id] = json.loads(columns[3])
    return {feed_id: (now.get(feed_id, paths), paths) for feed_id, paths in placed.items()}


def folders_in(content):
    """The folders of a suggest call's message, each as {"header", "candidates"}."""
    folders = []
    for block in content.split("<folder>")[1:]:
        header, _, rest = block.strip().partition("\n")
        candidates = rest.split("<candidates>")[1].split("</candidates>")[0]
        folders.append({"header": json.loads(header), "candidates": digests_in(candidates)})
    return folders


def pick_every_candidate(folders):
    """A suggest answer that picks every candidate of every folder, in the order shown."""
    return answer(
        {
            "folders": [
                {
                    "folder": folder["header"]["id"],
                    "picks": [
                        {"feed_id": candidate["id"], "reason": "Fits"} for candidate in folder["candidates"]
                    ],
                }
                for folder in folders
            ]
        }
    )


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
        # Cleanups run last in, first out, so a usage write still in flight lands before the
        # records are deleted.
        self.threads_before = set(threading.enumerate())
        self.addCleanup(self.wait_for_workers)

    def wait_for_workers(self, holding=()):
        """Wait for the worker threads this test's runs started, all but those in `holding`. Each
        writes its call's usage after handing the answer over, so that record can land a moment after
        the run returns."""
        for thread in threading.enumerate():
            started_here = thread not in self.threads_before and thread is not threading.current_thread()
            if started_here and not thread.daemon and thread not in holding:
                thread.join(timeout=10)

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

    def add_story(self, feed_id, title, days, content=None):
        MStory(
            story_feed_id=feed_id,
            story_date=days_ago(days),
            story_title=title,
            story_guid="%s-%s" % (feed_id, title),
            story_permalink="https://example.com/%s/%s" % (feed_id, days),
            story_content=content,
        ).save()

    def set_tree(self, folders):
        UserSubscriptionFolders.objects.update_or_create(
            user=self.user, defaults={"folders": json.dumps(folders)}
        )

    def tree(self):
        return json.loads(UserSubscriptionFolders.objects.get(user=self.user).folders)

    def generate(
        self, level, model, find_dead=False, instructions="", locks=NO_LOCKS, progress=None, **options
    ):
        return generate_proposal(
            self.user,
            level,
            find_dead,
            instructions,
            locks,
            language="en",
            progress=progress,
            model_call=model,
            **options,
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

    def test_headlines_are_read_when_the_newest_stories_together_are_too_large_for_mongodb_to_sort(self):
        """MongoDB 4.0 refuses to sort more than 32 MB of whole stories in memory, and an account
        with hundreds of sites reaches that with their newest stories alone."""
        site_ids = [self.add_site("Long Read %s" % number) for number in range(8)]
        for site in site_ids:
            for position in range(sites.HEADLINES_PER_SITE):
                # Text that zlib can hardly shrink, so each story keeps about a megabyte.
                content = base64.b64encode(os.urandom(1024 * 1024)).decode()
                self.add_story(site, "Story %s" % position, 10 + position, content=content)
        self.set_tree([{"Reading": site_ids}])

        model = FakeModel()
        self.generate("tidy", model)

        self.assertEqual(
            model.digests()[site_ids[0]]["headlines"],
            ["Story %s" % position for position in range(sites.HEADLINES_PER_SITE)],
        )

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

    def test_an_answer_naming_a_folder_by_its_exact_path_files_the_site_there(self):
        by_path = self.add_site("Coding Horror")
        by_id = self.add_site("Joel on Software")
        by_nested_path = self.add_site("Rands in Repose")
        by_bare_name = self.add_site("Daring Fireball")
        by_unknown = self.add_site("Ars Technica")
        to_top_level = self.add_site("Kottke")
        into_root_folder = self.add_site("Waxy")
        self.set_tree(
            [
                {
                    "Inbox": [
                        by_path,
                        by_id,
                        by_nested_path,
                        by_bare_name,
                        by_unknown,
                        to_top_level,
                        into_root_folder,
                    ]
                },
                {"root": []},
            ]
        )
        model = FakeModel(
            design=lambda: answer(
                {
                    "targets": [
                        target("t1", "Inbox", continues=["e0"]),
                        target("t2", "Code"),
                        target("t3", "Blogs"),
                        target("t4", "People", parent="t3"),
                        # Named like another target's id, which the id wins.
                        target("t5", "t2"),
                        # Named like the top level's id, which always means the top level.
                        target("t6", "root", continues=["e1"]),
                    ]
                }
            ),
            assign=lambda feed_ids: answer(
                {
                    "assignments": [
                        assign(by_path, "Code"),
                        assign(by_id, "t2"),
                        assign(by_nested_path, "Blogs / People"),
                        assign(by_bare_name, "People"),
                        assign(by_unknown, "Technology"),
                        assign(to_top_level, "root"),
                        assign(into_root_folder, "t6"),
                    ]
                }
            ),
        )

        result = self.generate("reorganize", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(
            self.apply_cleanly(result["proposal"]).folders,
            [
                {"Inbox": [by_bare_name, by_unknown, to_top_level]},
                {"root": [into_root_folder]},
                {"Code": [by_path, by_id]},
                {"Blogs": [{"People": [by_nested_path]}]},
            ],
        )

    def test_newsletters_folder_can_be_split_into_subfolders(self):
        tech_letter = self.add_site("A Tech Newsletter")
        food_letter = self.add_site("A Food Newsletter")
        other_letter = self.add_site("Another Newsletter")
        self.set_tree([{"Newsletters": [tech_letter, food_letter, other_letter]}])
        # The answer also renames Newsletters and nests it, which the folder never allows, so its
        # subfolders have to follow it back to where it is.
        model = FakeModel(
            design=lambda: answer(
                {
                    "targets": [
                        target("t1", "Reading"),
                        target("t2", "Email", parent="t1", continues=["e0"]),
                        target("t3", "Tech", parent="t2"),
                        target("t4", "Food", parent="t2"),
                    ]
                }
            ),
            assign=lambda feed_ids: answer(
                {"assignments": [assign(tech_letter, "t3"), assign(food_letter, "t4")]}
            ),
        )

        result = self.generate("reorganize", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(
            self.apply_cleanly(result["proposal"]).folders,
            [{"Newsletters": [other_letter, {"Tech": [tech_letter]}, {"Food": [food_letter]}]}],
        )


class Test_FolderSize(GenerateTestCase):
    def setUp(self):
        super().setUp()
        self.set_tree([{"Tech": [self.add_site("Gadget Blog"), self.add_site("Phones Weekly")]}])

    def design_system(self, model):
        [design] = [call for call in model.calls if call["designs"]]
        return design["system"]

    def test_the_design_call_splits_folders_at_the_size_the_reader_chose(self):
        for level in ("reorganize", "fresh"):
            model = FakeModel()

            self.generate(level, model, max_folder_sites=120)

            system = self.design_system(model)
            self.assertIn("120", system, level)
            self.assertNotIn(str(DEFAULT_FOLDER_SIZE), system, level)

    def test_with_no_limit_the_design_call_is_given_no_size(self):
        model = FakeModel()

        self.generate("reorganize", model, max_folder_sites=NO_FOLDER_LIMIT)

        self.assertNotIn(str(DEFAULT_FOLDER_SIZE), self.design_system(model))

    def test_tidy_has_no_use_for_the_folder_size(self):
        model = FakeModel()

        self.generate("tidy", model, max_folder_sites=120)

        self.assertTrue(model.calls)
        for call in model.calls:
            self.assertFalse(call["designs"])
            self.assertNotIn("120", call["system"])


class Test_Requests(GenerateTestCase):
    def test_an_sdk_answer_files_its_sites_and_each_calls_usage_becomes_one_cost_record(self):
        gadgets = self.add_site("Gadget Blog")
        self.set_tree([{"Inbox": [gadgets]}, {"Tech": []}])

        class Client:
            """Stands in for anthropic.Anthropic, so the run goes through call_model() and reads the
            response the way it reads the SDK's."""

            def __init__(self, **options):
                self.messages = self

            def create(self, **request):
                schema = request["extra_body"]["output_config"]["format"]["schema"]
                if "icons" in schema["properties"]:
                    reply = json.dumps(
                        {"icons": [{"folder": "e1", "set": "lucide", "icon": "cpu", "color": "#1e88e5"}]}
                    )
                else:
                    reply = json.dumps({"assignments": [assign(gadgets, "e1")]})
                return SimpleNamespace(
                    stop_reason="end_turn",
                    content=[
                        SimpleNamespace(type="thinking", thinking=""),
                        SimpleNamespace(type="text", text=reply),
                    ],
                    usage=SimpleNamespace(
                        input_tokens=1_200,
                        output_tokens=300,
                        cache_creation_input_tokens=0,
                        cache_read_input_tokens=0,
                    ),
                )

        with patch("anthropic.Anthropic", Client):
            result = generate_proposal(self.user, "tidy", False, "", NO_LOCKS)

        self.assertEqual(moves_of(result["proposal"]), [(gadgets, "e0", "e1")])
        self.assertEqual(
            [(entry["folder"], entry["icon"]) for entry in result["proposal"]["icons"]], [("e1", "cpu")]
        )
        self.wait_for_workers()
        # The assign call's and the icon call's.
        self.assertEqual(
            [(record.input_tokens, record.output_tokens) for record in self.new_cost_records()],
            [(1_200, 300)] * 2,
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
        self.wait_for_workers()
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
        self.wait_for_workers(holding=late_worker)
        self.assertEqual(self.recorded_costs(), [(100, 10)] * 4)
        self.assertEqual(result["stats"]["input_tokens"], 400)

        release.set()
        late_worker[0].join(timeout=10)

        self.assertEqual(self.recorded_costs(), [(100, 10)] * 4 + [(7000, 700)])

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

    def test_an_answer_back_in_time_is_used_while_its_usage_is_still_being_recorded(self):
        # One batch, whose usage write holds until the run's time is up. Waits in real time, for
        # the quarter second the run has left.
        self.set_tree([{"Inbox": self.site_ids[:10]}, {"Sorted": []}])
        time_left = 0.25
        release, writers = self.held_call()
        writing = threading.Event()
        record_usage = LLMCostTracker.record_usage
        readings = itertools.count()
        sent_at = []

        def held_record_usage(**usage):
            writers.append(threading.current_thread())
            writing.set()
            release.wait(timeout=10)
            return record_usage(**usage)

        def clock():
            # The call is sent with plenty of time. After that the clock runs in real time with
            # `time_left` to go, so a run still waiting on the write stops waiting.
            if next(readings) == 0:
                return 0
            if not sent_at:
                sent_at.append(time.monotonic())
            return self.DEADLINE - time_left + (time.monotonic() - sent_at[0])

        held = patch.object(LLMCostTracker, "record_usage", held_record_usage)
        held.start()
        self.addCleanup(held.stop)

        result = generate_proposal(
            self.user,
            "tidy",
            False,
            "",
            NO_LOCKS,
            model_call=FakeModel(assign=self.answer_batches([])),
            deadline=self.DEADLINE,
            clock=clock,
        )

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual([feed_id for feed_id, _, _ in moves_of(result["proposal"])], self.site_ids[:10])
        self.assertEqual(result["stats"]["input_tokens"], 100)
        self.assertTrue(writing.wait(timeout=10), "the usage was never written")
        self.assertEqual(self.recorded_costs(), [])

        release.set()
        writers[0].join(timeout=10)

        self.assertEqual(self.recorded_costs(), [(100, 10)])

    # The seconds of real time the runs below have once their one call is out. A run left waiting on
    # an answer that never comes waits that long and then returns without raising, so a lost error
    # fails its test's assertRaises instead of holding the suite.
    GUARD = 3

    def run_with_guard(self):
        """Run "tidy" over one batch of ten sites with GUARD seconds of real time left once its call
        is out. The call is sent with plenty of time."""
        self.set_tree([{"Inbox": self.site_ids[:10]}, {"Sorted": []}])
        readings = itertools.count()
        sent_at = []

        def clock():
            if next(readings) == 0:
                return 0
            if not sent_at:
                sent_at.append(time.monotonic())
            return self.DEADLINE - self.GUARD + (time.monotonic() - sent_at[0])

        generate_proposal(
            self.user,
            "tidy",
            False,
            "",
            NO_LOCKS,
            model_call=FakeModel(assign=self.answer_batches([])),
            deadline=self.DEADLINE,
            clock=clock,
        )

    def test_a_call_that_fails_before_its_answer_is_handed_over_fails_the_run(self):
        with patch.object(LLMCostTracker, "calculate_cost", side_effect=ArithmeticError("no price")):
            with self.assertRaises(ArithmeticError):
                self.run_with_guard()

    def test_a_worker_that_ends_without_handing_anything_over_fails_the_run(self):
        # However a worker's call ends, the run hears of it, so one that dies before it can hand an
        # answer or an error over fails the run instead of leaving it waiting.
        with patch.object(generate._Run, "ask", side_effect=MemoryError("the worker died")):
            with self.assertRaises(MemoryError):
                self.run_with_guard()

    def test_a_usage_write_that_fails_after_the_answer_is_in_is_logged_and_the_run_goes_on(self):
        self.set_tree([{"Inbox": self.site_ids[:10]}, {"Sorted": []}])

        model = FakeModel(assign=self.answer_batches([]))
        with patch.object(LLMCostTracker, "record_usage", side_effect=ConnectionError("analytics down")):
            with self.assertLogs("newsblur", level="ERROR") as logged:
                result = self.generate("tidy", model)
                # The write fails in the call's worker thread, after the run has its answer.
                self.wait_for_workers()

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual([feed_id for feed_id, _, _ in moves_of(result["proposal"])], self.site_ids[:10])
        self.assertEqual(len([line for line in logged.output if "usage" in line]), len(model.calls))

    def test_a_batch_whose_turn_comes_after_the_deadline_is_never_sent(self):
        # The first four batches go out together and answer at once, and each worker then holds on
        # its call's usage write. The deadline passes while they hold, so by the time a worker is
        # free for the fifth batch its time is gone.
        release, writers = self.held_call()
        writing = threading.Semaphore(0)
        four_taken = threading.Event()
        past_deadline = threading.Event()
        record_usage = LLMCostTracker.record_usage
        reports = []

        def held_record_usage(**usage):
            writers.append(threading.current_thread())
            writing.release()
            release.wait(timeout=10)
            return record_usage(**usage)

        def progress(step, done, total):
            reports.append((step, done, total))
            if len([step for step, _, _ in reports if step == "assign"]) == 4:
                four_taken.set()

        def pass_the_deadline_then_free_the_workers():
            for _ in range(4):
                writing.acquire(timeout=10)
            four_taken.wait(timeout=10)
            past_deadline.set()
            release.set()

        held = patch.object(LLMCostTracker, "record_usage", held_record_usage)
        held.start()
        self.addCleanup(held.stop)
        mover = threading.Thread(target=pass_the_deadline_then_free_the_workers, daemon=True)
        mover.start()
        self.addCleanup(mover.join, 10)
        model = FakeModel(assign=self.answer_batches([]))

        result = generate_proposal(
            self.user,
            "tidy",
            False,
            "",
            NO_LOCKS,
            progress=progress,
            model_call=model,
            deadline=self.DEADLINE,
            clock=lambda: self.DEADLINE + 1 if past_deadline.is_set() else 0,
        )
        self.wait_for_workers()

        sent = {
            self.batch_of([digest["id"] for digest in digests_in(call["content"])])
            for call in model.assign_calls()
        }
        self.assertEqual(sent, {0, 1, 2, 3})
        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(result["stats"]["skipped_batches"], 1)
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual(dones[-1], reports[-1][2])

    def test_run_fails_when_more_than_half_the_batches_are_declined(self):
        model = FakeModel(assign=self.answer_batches(["refusal", "refusal", "max_tokens"]))

        result = self.generate("tidy", model)

        self.assertEqual(result, {"code": generate.MODEL_DECLINED})

    def test_each_call_is_recorded_and_priced_on_its_own_prompt(self):
        def handler(feed_ids):
            return dict(answer({"assignments": []}), input_tokens=60_000, output_tokens=1_000)

        # The five assign calls and the icon call.
        result = self.generate("tidy", FakeModel(assign=handler, icons=handler))

        # Each call's prompt is short of the model's long-prompt price, while the six together are
        # well past it.
        per_call = LLMCostTracker.calculate_cost(ANTHROPIC_MODEL, 60_000, 1_000)
        priced_together = LLMCostTracker.calculate_cost(ANTHROPIC_MODEL, 360_000, 6_000)
        self.assertLess(6 * per_call, priced_together, "the model no longer charges more for a long prompt")
        self.wait_for_workers()
        records = self.new_cost_records()
        self.assertEqual(
            [(record.input_tokens, record.output_tokens) for record in records], [(60_000, 1_000)] * 6
        )
        self.assertAlmostEqual(sum(record.cost_usd for record in records), 6 * per_call)
        self.assertEqual(len({record.request_id for record in records} - {None}), 1)
        self.assertAlmostEqual(result["stats"]["cost"], 6 * per_call)
        self.assertEqual(
            (result["stats"]["input_tokens"], result["stats"]["output_tokens"]), (360_000, 6_000)
        )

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


def icon_answer(*entries):
    """An icon call's answer, each entry (folder key, set, name, color)."""
    return answer(
        {
            "icons": [
                {"folder": key, "set": icon_set, "icon": name, "color": color}
                for key, icon_set, name, color in entries
            ]
        }
    )


def icons_of(proposal):
    """{folder key: (set, name, color)} for the proposal's icons."""
    return {entry["folder"]: (entry["set"], entry["icon"], entry["color"]) for entry in proposal["icons"]}


class Test_Icons(GenerateTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(MFolderIcon.objects(user_id=self.user.pk).delete)
        # The folder keys of each icon call, and its folders' names.
        self.asked = []

    def give_icon(self, title, icon_type="emoji"):
        MFolderIcon.objects.create(
            user_id=self.user.pk, folder_title=title, icon_type=icon_type, icon_data="x"
        )

    def newspaper_for_each(self, folders):
        """An icon answer that gives every folder it is asked about the same icon."""
        self.asked.append({folder["id"]: folder["name"] for folder in folders})
        return icon_answer(*[(folder["id"], "lucide", "newspaper", "#1e88e5") for folder in folders])

    def keys(self):
        return {tuple(path): key for key, path in FolderTree.from_list(self.tree()).folder_keys().items()}

    def test_only_folders_that_would_show_no_icon_are_asked_about_and_given_one(self):
        site_ids = self.add_sites(6)
        self.set_tree(
            [
                {"Tech": [site_ids[0]]},
                {"Cooking": [site_ids[1]]},
                {"Blogs": [site_ids[2], {"People": [site_ids[3]]}]},
                {"Misc": [site_ids[4]]},
                {"Archive": [{"Misc": [site_ids[5]]}]},
            ]
        )
        # The web finds a folder's icon by its own name, and a mobile app may save one by its full
        # path. An icon set to show none is no icon. Both folders named Misc would show an icon saved
        # under that name, so neither gets one.
        self.give_icon("Tech")
        self.give_icon("Cooking", icon_type="none")
        self.give_icon("Blogs - People", icon_type="preset")
        keys = self.keys()
        model = FakeModel(icons=self.newspaper_for_each)

        result = self.generate("tidy", model)

        bare = [keys[("Cooking",)], keys[("Blogs",)], keys[("Archive",)]]
        self.assertEqual([list(asked) for asked in self.asked], [bare])
        self.assertEqual(
            icons_of(result["proposal"]), {key: ("lucide", "newspaper", "#1e88e5") for key in bare}
        )
        # Applied as proposed, every icon names a folder the new tree has.
        applied = self.apply_cleanly(result["proposal"])
        self.assertEqual(
            [entry_id for entry_id, _ in applied.icons],
            [entry["id"] for entry in result["proposal"]["icons"]],
        )

    def test_an_icon_follows_its_folder_through_a_rename_and_a_new_folder_named_like_one_shows_it(self):
        gadgets, trips, notes, phones, pasta = (
            self.add_site(title) for title in ("Gadget Blog", "Trips", "Field Notes", "Phones", "Pasta")
        )
        self.set_tree([{"Tech": [gadgets, phones]}, {"Travel": [trips, pasta]}, {"Sorted": [notes]}])
        self.give_icon("Tech")
        self.give_icon("Handsets")
        model = FakeModel(
            design=lambda: answer(
                {
                    "targets": [
                        target("t1", "Gadgets", continues=["e0"]),
                        target("t2", "Travel", continues=["e1"]),
                        target("t3", "Sorted", continues=["e2"]),
                        target("t4", "Handsets"),
                        target("t5", "Recipes"),
                    ]
                }
            ),
            assign=lambda feed_ids: answer({"assignments": [assign(phones, "t4"), assign(pasta, "t5")]}),
            icons=self.newspaper_for_each,
        )

        result = self.generate("reorganize", model)

        self.assertEqual([sorted(asked.values()) for asked in self.asked], [["Recipes", "Sorted", "Travel"]])
        self.assertEqual(len(result["proposal"]["icons"]), 3)

    def test_an_icon_the_picker_does_not_offer_or_for_a_folder_not_asked_about_is_dropped(self):
        site_ids = self.add_sites(4)
        self.set_tree(
            [{name: [feed_id]} for name, feed_id in zip(("Tech", "Cooking", "Travel", "Sorted"), site_ids)]
        )
        self.give_icon("Sorted")
        model = FakeModel(
            icons=lambda folders: icon_answer(
                ("e0", "lucide", "\U0001f4bb", "#1e88e5"),
                # Taken in lower case, as the picker writes names and colors.
                ("e0", "lucide", "Cpu", "#1E88E5"),
                ("e0", "lucide", "newspaper", "#1e88e5"),
                ("e1", "heroicons-solid", "book-open", "#123456"),
                ("e1", "emoji", "book-open", "#1e88e5"),
                ("e2", "lucide", "not-an-icon", "#43a047"),
                ("e2", "heroicons-solid", "camera", "#43a047"),
                ("e3", "lucide", "cpu", "#1e88e5"),
                ("e9", "lucide", "cpu", "#1e88e5"),
            )
        )

        result = self.generate("tidy", model)

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(
            icons_of(result["proposal"]),
            {"e0": ("lucide", "cpu", "#1e88e5"), "e2": ("heroicons-solid", "camera", "#43a047")},
        )

    def test_an_icon_call_that_fails_or_is_declined_leaves_the_proposal_ready_without_icons(self):
        gadgets = self.add_site("Gadget Blog")
        self.set_tree([{"Inbox": [gadgets]}, {"Tech": []}])
        for outcome in (declined(), answer(None, generate.ERROR_STOP_REASON), answer({"other": []})):
            model = FakeModel(
                assign=lambda feed_ids: answer({"assignments": [assign(gadgets, "e1")]}),
                icons=lambda folders: outcome,
            )

            result = self.generate("tidy", model)

            self.assertEqual(result["code"], generate.READY)
            self.assertEqual(moves_of(result["proposal"]), [(gadgets, "e0", "e1")])
            self.assertEqual(len(model.icon_calls()), 1)
            self.assertEqual(result["proposal"]["icons"], [])
            self.assertTrue(result["stats"]["icons_failed"])

    def test_with_every_folder_showing_an_icon_no_icon_call_is_made_and_progress_ends_at_its_total(self):
        self.set_tree([{"Tech": [self.add_site("Gadget Blog")]}, {"Sorted": [self.add_site("Notes")]}])
        self.give_icon("Tech")
        self.give_icon("Sorted")
        model = FakeModel()
        reports = []

        result = self.generate(
            "tidy", model, progress=lambda step, done, total: reports.append((done, total))
        )

        self.assertEqual(model.icon_calls(), [])
        self.assertEqual(result["proposal"]["icons"], [])
        self.assertEqual(reports[-1][0], reports[-1][1])

    def test_every_icon_offered_is_one_the_picker_draws(self):
        # The names and colors are read from the picker's source, so a change to how it lists them
        # must not leave the model offered names with nothing to draw, or nothing at all.
        offered = icons.choices()

        self.assertEqual(set(offered["icons"]), {"lucide", "heroicons-solid"})
        for icon_set, names in offered["icons"].items():
            self.assertTrue(names, icon_set)
            for name in names:
                self.assertTrue(
                    os.path.exists(
                        os.path.join(settings.MEDIA_ROOT, "img", "icons", icon_set, name + ".svg")
                    ),
                    (icon_set, name),
                )
        self.assertTrue(offered["colors"])


# Discover's feed index, swapped for one these tests own on the Elasticsearch they share with the dev
# server, as apps/search/tests.py swaps the story index.
TEST_DISCOVER_INDEX = "test-reorganize-discover-feeds-index"
VECTOR_DIMENSIONS = 1536
COOKING, BAKING, TECH, GARDEN, NEWS, LETTERS = 0, 1, 2, 3, 4, 5


def vector(weights):
    """A unit content vector from {dimension: weight}."""
    values = [0.0] * VECTOR_DIMENSIONS
    for dimension, weight in weights.items():
        values[dimension] = weight
    norm = sum(value * value for value in values) ** 0.5
    return [value / norm for value in values]


class DiscoverIndexMixin:
    """Swaps Discover's feed index for TEST_DISCOVER_INDEX, empty at the start of every test."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.real_index_name = SearchFeed.__dict__["index_name"]
        SearchFeed.index_name = classmethod(lambda cls: TEST_DISCOVER_INDEX)
        SearchFeed.create_elasticsearch_mapping(delete=True)

    @classmethod
    def tearDownClass(cls):
        SearchFeed.drop()
        SearchFeed.index_name = cls.real_index_name
        super().tearDownClass()

    def setUp(self):
        super().setUp()
        # Feed ids start over in every test, so the documents of the one before must go.
        SearchFeed.ES().delete_by_query(
            index=TEST_DISCOVER_INDEX, body={"query": {"match_all": {}}}, refresh=True, conflicts="proceed"
        )
        self.noise = itertools.count(100)

    def topic(self, dimension, spread=0.3):
        """A vector close to `dimension`, a little apart from every other made here."""
        return vector({dimension: 1.0, next(self.noise): spread})

    def index_feed(self, feed_id, title, content_vector, link="https://example.com/", subscribers=5):
        SearchFeed.index(feed_id, title, link + "rss", link, subscribers, content_vector)

    def refresh(self):
        SearchFeed.ES().indices.refresh(index=TEST_DISCOVER_INDEX)


class SuggestTestCase(DiscoverIndexMixin, GenerateTestCase):
    """Runs that suggest new sites, against a Discover index of their own."""

    def add_indexed_site(self, title, dimension):
        """A site the user follows, with a vector near `dimension`."""
        feed_id = self.add_site(title)
        self.index_feed(feed_id, title, self.topic(dimension))
        return feed_id

    def add_candidate(self, title, content_vector, link=None, subscribers=5, story_days=3, **fields):
        """A healthy, publishing site the user does not follow, in the index."""
        feed_id = self.next_feed_id
        self.next_feed_id += 1
        link = link or "https://candidate-%s.example.com/" % feed_id
        Feed.objects.create(
            pk=feed_id,
            feed_address=fields.pop("feed_address", link + "rss"),
            feed_link=link,
            feed_title=title,
            num_subscribers=subscribers,
            fetched_once=True,
            last_story_date=days_ago(story_days),
            stories_last_month=3 if story_days < 30 else 0,
            average_stories_per_month=12,
            **fields,
        )
        self.index_feed(feed_id, title, content_vector, link, subscribers)
        return feed_id

    def adds_of(self, proposal):
        return [(entry["feed_id"], entry["to"]) for entry in proposal["adds"]]


class Test_SuggestedSites(SuggestTestCase):
    def setUp(self):
        super().setUp()
        self.pasta = self.add_indexed_site("Pasta Daily", COOKING)
        self.soups = self.add_indexed_site("Soup Notes", COOKING)
        self.stews = self.add_indexed_site("Stew Weekly", COOKING)
        self.phones = self.add_indexed_site("Phones Weekly", TECH)
        self.laptops = self.add_indexed_site("Laptop News", TECH)
        self.chips = self.add_indexed_site("Chip Talk", TECH)

    def test_a_suggestion_is_an_ordinary_live_site_the_reader_follows_nothing_like(self):
        followed_elsewhere = self.add_indexed_site("Braise Club", COOKING)
        self.set_tree(
            [followed_elsewhere, {"Cooking": [self.pasta, self.soups, self.stews]}, {"Tech": [self.phones]}]
        )
        good = self.add_candidate("Serious Eats", self.topic(COOKING))
        catalogued = self.add_candidate("Curated Kitchen", self.topic(COOKING), subscribers=1)
        PopularFeed.objects.create(
            feed_id=catalogued,
            feed_url="https://catalogued.example.com/rss",
            feed_type="rss",
            category="food",
            title="Curated Kitchen",
        )
        food_section = self.add_candidate(
            "NYT Food", self.topic(COOKING, spread=0.2), link="https://www.nytimes.com/section/food"
        )
        self.add_candidate(
            "NYT Dining", self.topic(COOKING, spread=0.6), link="https://www.nytimes.com/section/dining"
        )
        first_channel = self.add_candidate(
            "Chef John", self.topic(COOKING), link="https://www.youtube.com/@foodwishes"
        )
        second_channel = self.add_candidate(
            "Kenji", self.topic(COOKING), link="https://www.youtube.com/@jkenjilopezalt"
        )
        self.add_candidate("Old Recipes", self.topic(COOKING), story_days=200)
        self.add_candidate("Broken Recipes", self.topic(COOKING), has_feed_exception=True)
        self.add_candidate("Someone's Kitchen", self.topic(COOKING), subscribers=1)
        self.add_candidate(
            "Recipe Letter", self.topic(COOKING), feed_address="newsletter:recipes@example.com"
        )
        self.add_candidate("Cooking Copy", self.topic(COOKING), branch_from_feed_id=good)
        self.add_candidate("Refused Recipes", self.topic(COOKING), link="https://www.brentozar.com/cooking/")
        self.add_candidate("Pasta Daily", self.topic(COOKING))
        self.index_feed(self.next_feed_id + 50, "Merged Away", self.topic(COOKING))
        self.refresh()
        model = FakeModel()

        result = self.generate("tidy", model, find_sites=True)

        self.assertEqual(result["code"], generate.READY)
        # The model is shown only these, and the sites it picks from them are the suggestions. A site
        # the reader follows, one that has stopped publishing or is failing, one with a single
        # reader outside the catalogue, a newsletter, a reader's own copy, a banned site, one named
        # like a followed site and a feed gone from the database never reach it. Two sections of one
        # newspaper are one site, and two channels on one video host are two.
        offered = model.offered()
        self.assertEqual(
            sorted(offered["e0"]), sorted([good, catalogued, food_section, first_channel, second_channel])
        )
        self.assertNotIn("e1", offered)
        self.assertEqual(
            sorted(feed_id for feed_id, _ in self.adds_of(result["proposal"])), sorted(offered["e0"])
        )
        self.assertEqual(
            {key for _, key in self.adds_of(result["proposal"])}, {"e0"}, "every suggestion is for Cooking"
        )
        self.assertEqual(result["stats"]["suggestions"], 5)

    def test_suggestions_are_for_the_folders_the_proposal_leaves(self):
        bread = self.add_indexed_site("Bread Lab", BAKING)
        cake = self.add_indexed_site("Cake Corner", BAKING)
        pie = self.add_indexed_site("Pie Society", BAKING)
        roses = self.add_indexed_site("Rose Garden", GARDEN)
        herbs = self.add_indexed_site("Herb Patch", GARDEN)
        beans = self.add_indexed_site("Bean Rows", GARDEN)
        wires = [self.add_indexed_site("Wire %s" % index, NEWS) for index in range(3)]
        letters = [self.add_indexed_site("Letter %s" % index, LETTERS) for index in range(4)]
        self.set_tree(
            [
                {"Cooking": [self.pasta, self.soups, self.stews, bread, cake, pie]},
                {"Tech": [self.phones, self.laptops, self.chips]},
                {"Old": [roses, herbs, beans]},
                {"News": wires},
                {"Newsletters": [letters[0], {"Weekly": letters[1:]}]},
            ]
        )
        locks = {"keep": [["News"]], "skip": []}
        baking = self.add_candidate("King Arthur", self.topic(BAKING))
        cooking = self.add_candidate("Serious Eats", self.topic(COOKING))
        garden = self.add_candidate("Garden Rant", self.topic(GARDEN))
        self.add_candidate("Wire Service", self.topic(NEWS))
        self.add_candidate("Morning Digest", self.topic(LETTERS))
        self.refresh()
        # Baking sites leave Cooking for a new Baking folder, and Old merges into Tech.
        model = FakeModel(
            design=lambda: answer(
                {
                    "targets": [
                        target("t1", "Cooking", continues=["e0"]),
                        target("t2", "Baking"),
                        target("t3", "Tech", continues=["e1", "e2"]),
                    ]
                }
            ),
            assign=lambda feed_ids: answer(
                {"assignments": [assign(bread, "t2"), assign(cake, "t2"), assign(pie, "t2")]}
            ),
        )

        result = self.generate("reorganize", model, locks=locks, find_sites=True)

        proposal = result["proposal"]
        adds = dict(self.adds_of(proposal))
        new_folder = next(entry["folder"] for entry in proposal["ops"] if entry["type"] == "create")
        # The new folder gets the baking site. The gardening site is for Tech, where the merge puts
        # the gardening sites, and neither the merged folder nor the locked one gets any. Nothing
        # under Newsletters gets any either, its subfolder included, since email fills them.
        self.assertEqual((adds[baking], adds[cooking], adds[garden]), (new_folder, "e0", "e1"))
        self.assertTrue(set(adds.values()).isdisjoint({"e2", "e3", "e4", "e5"}))
        applied = apply_plan(self.tree(), proposal, {}, locks)
        self.assertEqual(applied.skipped, [])
        self.assertIn(baking, FolderTree.from_list(applied.folders).feeds_in(["Baking"]))

    def test_the_model_picks_only_from_what_each_folder_was_shown_and_no_more_than_asked(self):
        self.set_tree(
            [
                {"Cooking": [self.pasta, self.soups, self.stews]},
                {"Tech": [self.phones, self.laptops, self.chips]},
            ]
        )
        first_cook = self.add_candidate("Serious Eats", self.topic(COOKING, spread=0.1))
        second_cook = self.add_candidate("Food52", self.topic(COOKING, spread=0.5))
        first_tech = self.add_candidate("Ars Technica", self.topic(TECH, spread=0.1))
        second_tech = self.add_candidate("The Verge", self.topic(TECH, spread=0.5))
        self.refresh()

        def overeager(folders):
            return answer(
                {
                    "folders": [
                        {
                            "folder": "e0",
                            "picks": [
                                {"feed_id": 999_999_999, "reason": "Unknown"},
                                {"feed_id": first_tech, "reason": "Shown to Tech"},
                                {"feed_id": second_cook, "reason": "Fits"},
                                {"feed_id": first_cook, "reason": "Fits"},
                            ],
                        },
                        {"folder": "e0", "picks": [{"feed_id": first_cook, "reason": "Again"}]},
                        {
                            "folder": "e1",
                            "picks": [
                                {"feed_id": first_tech, "reason": "Fits"},
                                {"feed_id": second_tech, "reason": "Fits"},
                            ],
                        },
                    ]
                }
            )

        # One a folder, so the second pick each folder makes is more than asked.
        with patch.object(generate, "SITES_FETCHED_PER_FOLDER", 1):
            result = self.generate("tidy", FakeModel(suggest=overeager), find_sites=True)

        self.assertEqual(self.adds_of(result["proposal"]), [(second_cook, "e0"), (first_tech, "e1")])

    def test_a_folder_named_by_its_exact_path_keeps_its_picks(self):
        self.set_tree(
            [
                {"Cooking": [self.pasta, self.soups, self.stews]},
                {"Tech": [self.phones, self.laptops, self.chips]},
            ]
        )
        cook = self.add_candidate("Serious Eats", self.topic(COOKING))
        tech = self.add_candidate("Ars Technica", self.topic(TECH))
        self.refresh()

        def cooking_by_path(folders):
            return answer(
                {
                    "folders": [
                        {
                            "folder": "Cooking"
                            if folder["header"]["name"] == "Cooking"
                            else folder["header"]["id"],
                            "picks": [
                                {"feed_id": candidate["id"], "reason": "Fits"}
                                for candidate in folder["candidates"]
                            ],
                        }
                        for folder in folders
                    ]
                }
            )

        result = self.generate("tidy", FakeModel(suggest=cooking_by_path), find_sites=True)

        self.assertEqual(sorted(self.adds_of(result["proposal"])), sorted([(cook, "e0"), (tech, "e1")]))

    def test_a_suggest_call_that_fails_costs_only_its_folders_suggestions(self):
        self.set_tree(
            [
                {"Cooking": [self.pasta, self.soups, self.stews]},
                {"Tech": [self.phones, self.laptops, self.chips]},
            ]
        )
        cook = self.add_candidate("Serious Eats", self.topic(COOKING))
        self.add_candidate("Ars Technica", self.topic(TECH))
        self.refresh()

        def declines_tech(folders):
            if any(folder["header"]["id"] == "e1" for folder in folders):
                return declined()
            return pick_every_candidate(folders)

        model = FakeModel(suggest=declines_tech)
        reports = []
        result = self.generate(
            "tidy", model, find_sites=True, progress=lambda *report: reports.append(report)
        )

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual(self.adds_of(result["proposal"]), [(cook, "e0")])
        stats = result["stats"]
        self.assertEqual((stats["suggest_batches"], stats["suggest_skipped_batches"]), (2, 1))
        self.assertEqual(stats["input_tokens"], 100 * len(model.calls))
        # The bar still fills: the calls no folder needed count as done, and done ends at the total
        # the first report gave.
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual({total for _, _, total in reports}, {dones[-1]})
        self.assertEqual(reports[-1][0], generate.PROPOSAL_STEP)

    def test_without_stored_vectors_or_a_working_search_nothing_is_suggested_and_none_is_made(self):
        unindexed = [self.add_site("Unindexed %s" % index) for index in range(3)]
        self.set_tree([{"Cooking": [self.pasta, self.soups, self.stews]}, {"Other": unindexed}])
        self.add_candidate("Serious Eats", self.topic(COOKING))
        self.refresh()
        no_new_vectors = patch.object(
            SearchFeed, "generate_feed_content_vector", side_effect=AssertionError("asked OpenAI")
        )
        broken_search = patch.object(
            SearchFeed.ES(),
            "msearch",
            side_effect=elasticsearch.exceptions.ConnectionError("N/A", "down", OSError("down")),
        )
        broken_database = patch.object(
            suggest, "find_candidates", side_effect=DatabaseError("connection lost")
        )

        with no_new_vectors:
            model = FakeModel()
            self.generate("tidy", model, find_sites=True)
            with broken_search:
                broken = self.generate("tidy", FakeModel(), find_sites=True)
            with broken_database:
                no_database = self.generate("tidy", FakeModel(), find_sites=True)

        # Only Cooking's sites have vectors, so Other is never asked about.
        self.assertEqual(list(model.offered()), ["e0"])
        self.assertEqual((broken["code"], broken["proposal"]["adds"]), (generate.READY, []))
        self.assertEqual((no_database["code"], no_database["proposal"]["adds"]), (generate.READY, []))

    def test_with_more_folders_than_the_limit_only_the_largest_are_asked_about(self):
        """The folders asked about are the ones with the most active sites, chosen before any vector
        is read, so only their sites' vectors are. A chosen folder whose sites have none is not asked
        about, and no other folder takes its place."""
        braise = self.add_indexed_site("Braise Club", COOKING)
        cooking = {"key": "e0", "path": ["Cooking"], "feed_ids": [self.pasta, self.soups, self.stews, braise]}
        tech = {"key": "e1", "path": ["Tech"], "feed_ids": [self.phones, self.laptops, self.chips]}
        unindexed = {
            "key": "e2",
            "path": ["Other"],
            "feed_ids": [self.add_site("Plain %s" % n) for n in range(4)],
        }
        self.add_candidate("Serious Eats", self.topic(COOKING))
        self.add_candidate("Ars Technica", self.topic(TECH))
        self.refresh()

        largest = suggest.find_candidates(self.user, [tech, cooking], folder_limit=1)
        without_vectors = suggest.find_candidates(self.user, [tech, unindexed], folder_limit=1)

        self.assertEqual((largest["queried"], [folder.key for folder in largest["folders"]]), (1, ["e0"]))
        self.assertEqual((without_vectors["queried"], without_vectors["folders"]), (0, []))

    def test_a_run_too_short_of_time_for_a_suggest_call_does_not_look_for_sites(self):
        """A run with too little time left to send a suggest call does not look for candidates,
        since those reads are not bound by its deadline. Its proposal is ready without suggestions,
        and progress still ends at its total."""
        self.set_tree([{"Cooking": [self.pasta, self.soups, self.stews]}])
        self.add_candidate("Serious Eats", self.topic(COOKING))
        self.refresh()
        deadline = 1000
        # The assign call goes out with plenty of time, and then too little is left for the
        # shortest attempt worth sending.
        model = FakeModel()
        too_late = deadline - generate.MIN_ANSWER_TIMEOUT
        reports = []
        never_looks = patch.object(suggest, "find_candidates", side_effect=AssertionError("looked for sites"))

        with never_looks:
            result = self.generate(
                "tidy",
                model,
                find_sites=True,
                progress=lambda *report: reports.append(report),
                deadline=deadline,
                clock=lambda: too_late if model.calls else 0,
            )

        self.assertEqual(result["code"], generate.READY)
        self.assertEqual((result["proposal"]["adds"], model.suggest_calls()), ([], []))
        stats = result["stats"]
        self.assertEqual((stats["suggest_folders"], stats["suggest_out_of_time"]), (0, True))
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual({total for _, _, total in reports}, {dones[-1]})
        self.assertEqual(reports[-1][0], generate.PROPOSAL_STEP)

    def test_the_readers_instructions_reach_the_suggest_call(self):
        self.set_tree([{"Cooking": [self.pasta, self.soups, self.stews]}])
        self.add_candidate("Serious Eats", self.topic(COOKING))
        self.refresh()
        model = FakeModel()

        self.generate("tidy", model, instructions="Only vegetarian sites", find_sites=True)

        [call] = model.suggest_calls()
        self.assertIn("Only vegetarian sites", call["text"])
