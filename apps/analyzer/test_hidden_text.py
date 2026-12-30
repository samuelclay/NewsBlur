"""Hide Text filters: remove trained boilerplate from story bodies.

test_hidden_text.py covers the removal rules in apps/analyzer/hidden_text.py and the
story endpoints that apply them for Premium Archive users.
"""

import itertools
import time
import zlib
from unittest.mock import patch

import regex
from bs4 import BeautifulSoup
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TransactionTestCase
from django.test.client import Client
from django.urls import reverse
from django.utils import timezone

from apps.analyzer.hidden_text import (
    STORY_TIME_BUDGET_SECONDS,
    HiddenTextFilters,
    HiddenTextPattern,
    compile_hidden_text_pattern,
    remove_hidden_text,
)
from apps.analyzer.models import MClassifierHiddenText, MClassifierText
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed, MStory
from apps.statistics.rtrending import RTrendingStory
from utils import json_functions as json

WORDPRESS_FOOTER = (
    '<p>The post <a href="https://example.com/a">A Very Long Title</a> appeared first on '
    '<a href="https://example.com">Example Site</a>.</p>'
)


def hide(html, *patterns, show_hidden_text=False):
    compiled = [compile_hidden_text_pattern(p, is_regex=False) for p in patterns]
    return remove_hidden_text(html, compiled, show_hidden_text=show_hidden_text)


class Test_HiddenTextRemoval(SimpleTestCase):
    def test_prefix_is_removed_and_the_rest_of_the_paragraph_stays(self):
        html, removed = hide("<p>A lil somethin somethin: The real excerpt.</p>", "A lil somethin somethin:")

        self.assertTrue(removed)
        self.assertNotIn("somethin", html)
        self.assertIn("The real excerpt.", html)

    def test_trailing_wildcard_stops_at_the_end_of_its_paragraph(self):
        html, _ = hide("<p>Sponsored by Acme.</p><p>Keep this paragraph.</p>", "Sponsored by *")

        self.assertEqual(html, "<p>Keep this paragraph.</p>")

    def test_wildcard_does_not_join_text_across_a_line_break(self):
        html, removed = hide(
            "<p>The post<br>Keep this line appeared first on here</p>", "The post * appeared"
        )

        self.assertFalse(removed)
        self.assertIn("Keep this line", html)

    def test_matching_ignores_case_spacing_and_entities(self):
        html, removed = hide(
            "<p>THE  post\n<b>Tom &amp; Jerry</b> appeared first on Site</p><p>Body</p>",
            "the post * appeared first on site",
        )

        self.assertTrue(removed)
        self.assertEqual(html, "<p>Body</p>")

    def test_reveal_marks_removed_text_instead_of_removing_it(self):
        html, removed = hide(
            "<p>Story body.</p>" + WORDPRESS_FOOTER, "The post * appeared first on *", show_hidden_text=True
        )

        self.assertTrue(removed)
        self.assertIn('<del class="NB-hidden-text">The post </del>', html)
        self.assertIn('<del class="NB-hidden-text">A Very Long Title</del>', html)
        self.assertIn('href="https://example.com/a"', html)

    def test_story_without_a_match_is_returned_untouched(self):
        original = "<p>Line one<br>Line two</p><img src='a.png'>"

        html, removed = hide(original, "appeared first on")

        self.assertFalse(removed)
        self.assertEqual(html, original)

    def test_paragraph_keeps_its_image_when_all_its_text_is_removed(self):
        html, _ = hide('<p><img src="a.png">Sponsored by Acme.</p>', "Sponsored by *")

        self.assertIn('<img src="a.png"/>', html)
        self.assertIn("<p>", html)

    def test_pattern_with_nothing_but_wildcards_is_refused(self):
        self.assertIsNone(compile_hidden_text_pattern(" * ", is_regex=False))
        self.assertIsNone(compile_hidden_text_pattern("**", is_regex=False))

    def test_runaway_regex_gives_up_and_leaves_the_story_alone(self):
        original = "<p>" + "x" * 5000 + "</p>"
        pattern = compile_hidden_text_pattern("(x+x+)+y", is_regex=True)

        started = time.time()
        html, removed = remove_hidden_text(original, [pattern])

        self.assertLess(time.time() - started, 2)
        self.assertFalse(removed)
        self.assertEqual(html, original)

    def test_regex_with_a_word_boundary_matches_a_later_paragraph(self):
        pattern = compile_hidden_text_pattern(r"\bFooter.*", is_regex=True)

        html, removed = remove_hidden_text("<p>Body</p><p>Footer text</p>", [pattern])

        self.assertTrue(removed)
        self.assertEqual(html, "<p>Body</p>")

    def test_a_runaway_regex_leaves_a_later_footer_pattern_its_time(self):
        patterns = [
            compile_hidden_text_pattern("(x+x+)+y", is_regex=True),
            compile_hidden_text_pattern("Sponsored by *", is_regex=False),
        ]

        html, removed = remove_hidden_text("<p>" + "x" * 5000 + "</p><p>Sponsored by Acme.</p>", patterns)

        self.assertTrue(removed)
        self.assertNotIn("Sponsored", html)
        self.assertIn("x" * 5000, html)

    def test_a_timeout_keeps_the_matches_already_found_on_its_line(self):
        sponsored = regex.compile(r"Sponsored by Acme\.")

        class TimesOutAfterOneMatch:
            def finditer(self, text, timeout):
                yield sponsored.search(text)
                raise TimeoutError

        html, removed = remove_hidden_text(
            "<p>Sponsored by Acme. The rest of a long paragraph.</p>",
            [HiddenTextPattern(TimesOutAfterOneMatch(), True, None)],
        )

        self.assertTrue(removed)
        self.assertNotIn("Sponsored", html)
        self.assertIn("The rest of a long paragraph.", html)

    def test_a_regex_that_runs_out_of_time_sits_out_the_rest_of_the_request(self):
        class RunsAway:
            calls = 0

            def finditer(self, text, timeout):
                RunsAway.calls += 1
                time.sleep(timeout)
                raise TimeoutError

        sponsored = compile_hidden_text_pattern(r"Sponsored by \w+\.", is_regex=True)
        compiled = {"runaway": HiddenTextPattern(RunsAway(), True, None), "sponsored": sponsored}
        filters = HiddenTextFilters(
            [
                MClassifierHiddenText(text="runaway", is_regex=True, scope="global"),
                MClassifierHiddenText(text="sponsored", is_regex=True, scope="global"),
            ],
            allow_regex=True,
        )
        stories = [
            {"story_feed_id": 1, "story_content": "<p>Body %s.</p><p>Sponsored by Acme.</p>" % n}
            for n in range(3)
        ]

        with patch(
            "apps.analyzer.hidden_text.compile_hidden_text_pattern",
            side_effect=lambda text, is_regex: compiled[text],
        ):
            filters.apply_to_stories(stories)

        self.assertEqual(RunsAway.calls, 1)
        # The first story's regex time went to the runaway, so its other regex waits a story.
        self.assertIn("Sponsored", stories[0]["story_content"])
        self.assertNotIn("Sponsored", stories[1]["story_content"])
        self.assertNotIn("Sponsored", stories[2]["story_content"])

    def test_a_regex_that_runs_out_on_another_regexs_leftovers_still_runs_on_later_stories(self):
        # A clock only SlowOnce moves, so the next regex always gets exactly 40% of the limit.
        now = [0.0]

        class SlowOnce:
            calls = 0

            def finditer(self, text, timeout):
                SlowOnce.calls += 1
                if SlowOnce.calls == 1:
                    now[0] += STORY_TIME_BUDGET_SECONDS * 0.6
                return iter(())

        class NeedsHalfTheLimit:
            def finditer(self, text, timeout):
                if timeout < STORY_TIME_BUDGET_SECONDS / 2:
                    raise TimeoutError
                return sponsored.regex.finditer(text, timeout=timeout)

        sponsored = compile_hidden_text_pattern(r"Sponsored by \w+\.", is_regex=True)
        compiled = {
            "slow": HiddenTextPattern(SlowOnce(), True, None),
            "sponsored": HiddenTextPattern(NeedsHalfTheLimit(), True, None),
        }
        filters = HiddenTextFilters(
            [
                MClassifierHiddenText(text="slow", is_regex=True, scope="global"),
                MClassifierHiddenText(text="sponsored", is_regex=True, scope="global"),
            ],
            allow_regex=True,
        )
        stories = [
            {"story_feed_id": 1, "story_content": "<p>Body %s.</p><p>Sponsored by Acme.</p>" % n}
            for n in range(3)
        ]

        with (
            patch(
                "apps.analyzer.hidden_text.compile_hidden_text_pattern",
                side_effect=lambda text, is_regex: compiled[text],
            ),
            patch("apps.analyzer.hidden_text.time.monotonic", side_effect=lambda: now[0]),
        ):
            filters.apply_to_stories(stories)

        self.assertIn("Sponsored", stories[0]["story_content"])
        self.assertNotIn("Sponsored", stories[1]["story_content"])
        self.assertNotIn("Sponsored", stories[2]["story_content"])

    def test_a_story_no_regex_can_match_is_never_parsed(self):
        pattern = compile_hidden_text_pattern(r"Sponsored by \w+", is_regex=True)

        with patch("apps.analyzer.hidden_text.BeautifulSoup") as soup:
            html, removed = remove_hidden_text("<p>Body</p><p>Nothing to hide here.</p>", [pattern])

        soup.assert_not_called()
        self.assertFalse(removed)

    def test_a_regex_with_a_lookahead_still_matches_the_end_of_its_paragraph(self):
        pattern = compile_hidden_text_pattern(r"Footer(?!.)", is_regex=True)

        html, removed = remove_hidden_text("<p>Body</p><p>Footer</p><p>After</p>", [pattern])

        self.assertTrue(removed)
        self.assertEqual(html, "<p>Body</p><p>After</p>")

    def test_an_empty_block_inside_a_line_does_not_split_it(self):
        html, removed = hide("<div>Spon<p></p>sored by Acme.</div><p>Body</p>", "Sponsored by *")

        self.assertTrue(removed)
        self.assertNotIn("Spon", html)

    def test_style_text_inside_a_line_is_not_part_of_it(self):
        html, removed = hide("<p>Sponsored<style>.x{}</style> by Acme</p><p>Body</p>", "Sponsored by Acme")

        self.assertTrue(removed)
        self.assertNotIn("Sponsored", html)

    def test_a_story_too_slow_to_precheck_is_still_matched(self):
        # Each "<!--" in the attribute makes the comment stripping rescan the rest of the story
        # for a "-->": about ten seconds here without a time limit. The parser reads it in one pass.
        story = '<p title="' + "<!--" * 100000 + '">Body</p><p>Sponsored by Acme.</p>'

        started = time.monotonic()
        html, removed = hide(story, "Sponsored by *")

        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(removed)
        self.assertNotIn("Sponsored", html)

    def test_the_precheck_strips_share_one_time_limit(self):
        # On this clock every strip takes 60% of the limit: under it alone, over it together. A
        # precheck that gives up sends the story to parsing even though no pattern can match.
        pattern = compile_hidden_text_pattern("Sponsored by *", is_regex=False)
        clock = itertools.count(0, STORY_TIME_BUDGET_SECONDS * 0.6)

        with (
            patch("apps.analyzer.hidden_text.time.monotonic", side_effect=clock),
            patch("apps.analyzer.hidden_text.BeautifulSoup", wraps=BeautifulSoup) as soup,
        ):
            remove_hidden_text("<p>Body</p>", [pattern])

        soup.assert_called_once()

    def test_a_story_too_deeply_nested_to_write_back_loads_unchanged(self):
        # BeautifulSoup 4.14 serializes iteratively so 1,200 nested tags no longer overflow the
        # stack, but if serialization raises RecursionError the story must still load unchanged.
        original = "<div>" * 1200 + "<p>Body</p><p>Sponsored by Acme.</p>"

        with patch.object(BeautifulSoup, "__str__", side_effect=RecursionError("maximum recursion depth")):
            html, removed = hide(original, "Sponsored by *")

        self.assertFalse(removed)
        self.assertEqual(html, original)

    def test_a_story_the_parser_chokes_on_loads_unchanged(self):
        original = "<p>Body</p><p>Sponsored by Acme.</p>"

        with patch(
            "apps.analyzer.hidden_text.BeautifulSoup", side_effect=AssertionError("unknown declaration")
        ):
            html, removed = hide(original, "Sponsored by *")

        self.assertFalse(removed)
        self.assertEqual(html, original)

    def test_a_slow_parse_leaves_patterns_their_matching_time(self):
        def slow_soup(*args, **kwargs):
            time.sleep(STORY_TIME_BUDGET_SECONDS * 1.5)
            return BeautifulSoup(*args, **kwargs)

        with patch("apps.analyzer.hidden_text.BeautifulSoup", side_effect=slow_soup):
            html, removed = hide("<p>Body</p><p>Sponsored by Acme.</p>", "Sponsored by *")

        self.assertTrue(removed)
        self.assertEqual(html, "<p>Body</p>")


class Test_HiddenTextStories(TransactionTestCase):
    fixtures = [
        "apps/rss_feeds/fixtures/initial_data.json",
        "apps/rss_feeds/fixtures/rss_feeds.json",
        "subscriptions.json",
        "apps/rss_feeds/fixtures/gawker1.json",
    ]

    def setUp(self):
        self.client = Client()
        self.user = User.objects.get(username="conesus")
        self.set_plan(archive=True, pro=False)
        self.client.login(username="conesus", password="test")
        self.feed_ids = [1, 2]
        self.story_hashes = {}
        for feed_id in self.feed_ids:
            UserSubscription.objects.update_or_create(
                user=self.user, feed=Feed.objects.get(pk=feed_id), defaults={"active": True}
            )
            MStory.objects(story_feed_id=feed_id, story_guid="hidden-text-%s" % feed_id).delete()
            story = MStory(
                story_feed_id=feed_id,
                story_date=timezone.now(),
                story_title="Hidden text story %s" % feed_id,
                story_content="<p>Story body %s.</p>%s" % (feed_id, WORDPRESS_FOOTER),
                story_guid="hidden-text-%s" % feed_id,
                story_permalink="http://example.com/hidden-text-%s" % feed_id,
            )
            story.save()
            self.story_hashes[feed_id] = story.story_hash
        self.addCleanup(lambda: MClassifierHiddenText.objects(user_id=self.user.pk).delete())
        self.addCleanup(lambda: MClassifierText.objects(user_id=self.user.pk).delete())

    def set_plan(self, archive, pro):
        profile = self.user.profile
        profile.is_premium = True
        profile.is_archive = archive
        profile.is_pro = pro
        profile.save()

    def train(self, pattern, scope="feed", folder_name="", regex=False):
        key = "like_hidden_text_regex" if regex else "like_hidden_text"
        return json.decode(
            self.client.post(
                "/classifier/save",
                {"feed_id": self.feed_ids[0], key: pattern, "scope": scope, "folder_name": folder_name},
            ).content
        )

    def river_contents(self):
        response = self.client.post(
            reverse("load-river-stories"),
            {"h": list(self.story_hashes.values()), "include_hidden": "true"},
        )
        stories = {s["story_feed_id"]: s for s in json.decode(response.content)["stories"]}
        return {feed_id: stories[feed_id] for feed_id in self.feed_ids}

    def river_classifiers(self):
        response = self.client.post(
            reverse("load-river-stories"),
            {"h": list(self.story_hashes.values()), "include_hidden": "true"},
        )
        return json.decode(response.content)["classifiers"]

    def single_feed_story(self, feed_id):
        response = self.client.get(
            reverse("load-single-feed", kwargs={"feed_id": feed_id}),
            {"read_filter": "all", "include_hidden": "true"},
        )
        stories = json.decode(response.content)["stories"]
        return next(s for s in stories if s["story_hash"] == self.story_hashes[feed_id])

    def test_site_pattern_hides_text_only_on_that_site(self):
        self.train("The post * appeared first on *")

        stories = self.river_contents()

        self.assertEqual(stories[1]["story_content"], "<p>Story body 1.</p>")
        self.assertTrue(stories[1]["has_hidden_text"])
        self.assertIn("appeared first on", stories[2]["story_content"])
        self.assertNotIn("has_hidden_text", stories[2])
        self.assertEqual(self.single_feed_story(1)["story_content"], "<p>Story body 1.</p>")

    def test_global_pattern_hides_text_on_every_site(self):
        self.train("The post * appeared first on *", scope="global")

        stories = self.river_contents()

        self.assertNotIn("appeared first on", stories[1]["story_content"])
        self.assertNotIn("appeared first on", stories[2]["story_content"])

    def test_blurblog_trainer_excludes_site_patterns(self):
        self.train("The post * appeared first on *")
        response = self.client.get(reverse("social-feed-trainer"), {"user_id": self.user.pk})
        self.assertEqual(json.decode(response.content)[0]["classifiers"]["hidden_texts"], {})

    def test_score_refresh_does_not_filter_or_report_hidden_passages(self):
        self.train("The post * appeared first on *")
        params = {"include_story_content": "false", "include_hidden": "true", "read_filter": "all"}
        single = self.client.get(reverse("load-single-feed", kwargs={"feed_id": 1}), params)
        river = self.client.post(reverse("load-river-stories"), dict(params, h=[self.story_hashes[1]]))
        for response in (single, river):
            with self.subTest(path=response.request["PATH_INFO"]):
                stories = json.decode(response.content)["stories"]
                story = next(s for s in stories if s["story_hash"] == self.story_hashes[1])
                self.assertIn("intelligence", story)
                self.assertNotIn("story_content", story)
                self.assertNotIn("has_hidden_text", story)

    def test_folder_pattern_hides_text_only_in_that_folder(self):
        UserSubscriptionFolders.objects.update_or_create(
            user=self.user, defaults={"folders": json.encode([{"WordPress": [2]}, 1])}
        )
        self.train("The post * appeared first on *", scope="folder", folder_name="WordPress")

        stories = self.river_contents()

        self.assertIn("appeared first on", stories[1]["story_content"])
        self.assertNotIn("appeared first on", stories[2]["story_content"])

    def test_text_classifiers_still_score_the_hidden_text(self):
        MClassifierText.objects.create(
            user_id=self.user.pk, feed_id=1, social_user_id=0, text="appeared first on", score=1
        )
        UserSubscription.objects.filter(user=self.user, feed_id=1).update(is_trained=True)
        self.train("The post * appeared first on *")

        story = self.single_feed_story(1)

        self.assertEqual(story["intelligence"]["text"], 1)
        self.assertEqual(story["story_content"], "<p>Story body 1.</p>")

    def test_premium_without_archive_cannot_train_or_hide_text(self):
        self.train("The post * appeared first on *")
        self.set_plan(archive=False, pro=False)

        result = self.train("Story body")

        self.assertEqual(result["code"], -1)
        self.assertEqual(MClassifierHiddenText.objects(user_id=self.user.pk).count(), 1)
        self.assertIn("appeared first on", self.river_contents()[1]["story_content"])

    def test_regex_patterns_only_apply_for_pro(self):
        pattern = r"The post .* appeared first on .*"
        self.train(pattern, regex=True)
        self.assertIn("appeared first on", self.river_contents()[1]["story_content"])
        # Still listed for the trainer, so an account that lost Pro can turn it off.
        self.assertEqual(self.river_classifiers()["1"]["hidden_text_regex"], {pattern: 1})

        self.set_plan(archive=True, pro=True)

        self.assertNotIn("appeared first on", self.river_contents()[1]["story_content"])

    def test_hiding_a_storys_boilerplate_is_not_a_trending_vote(self):
        story = MStory.objects.get(story_hash=self.story_hashes[1])
        save = {"feed_id": 1, "story_id": story.story_guid}

        with patch.object(RTrendingStory, "record_quality_action") as record:
            self.client.post(
                "/classifier/save", dict(save, like_hidden_text="The post * appeared first on *")
            )
            hidden_text_votes = record.call_count
            self.client.post("/classifier/save", dict(save, like_title="Hidden text story"))

        self.assertEqual(hidden_text_votes, 0)
        self.assertEqual(record.call_count, 1)

    def test_wildcard_only_pattern_is_refused(self):
        result = self.train("*")

        self.assertEqual(result["code"], -1)
        self.assertEqual(MClassifierHiddenText.objects(user_id=self.user.pk).count(), 0)

    def test_trained_patterns_come_back_with_the_feed_classifiers_and_can_be_removed(self):
        self.train("The post * appeared first on *")
        self.train("Sponsored by *", scope="global")

        classifiers = self.single_feed_classifiers()
        self.assertEqual(
            classifiers["hidden_texts"], {"The post * appeared first on *": 1, "Sponsored by *": 1}
        )
        self.assertEqual(
            classifiers["hidden_texts_scope"], {"Sponsored by *": {"scope": "global", "folder_name": ""}}
        )

        self.client.post(
            "/classifier/save",
            {"feed_id": self.feed_ids[0], "remove_like_hidden_text": "The post * appeared first on *"},
        )

        self.assertEqual(self.single_feed_classifiers()["hidden_texts"], {"Sponsored by *": 1})
        self.assertIn("appeared first on", self.river_contents()[1]["story_content"])

    def single_feed_classifiers(self):
        response = self.client.get(
            reverse("load-single-feed", kwargs={"feed_id": self.feed_ids[0]}), {"read_filter": "all"}
        )
        return json.decode(response.content)["classifiers"]

    def test_story_changes_hides_text_unless_asked_to_show_it(self):
        self.train("The post * appeared first on *")
        params = {"story_hash": self.story_hashes[1], "show_changes": "false"}

        hidden = json.decode(self.client.get(reverse("story-changes"), params).content)["story"]
        shown = json.decode(
            self.client.get(reverse("story-changes"), dict(params, show_hidden_text="true")).content
        )["story"]

        self.assertEqual(hidden["story_content"], "<p>Story body 1.</p>")
        self.assertTrue(hidden["has_hidden_text"])
        self.assertIn('<del class="NB-hidden-text">', shown["story_content"])
        self.assertTrue(shown["has_hidden_text"])

    def test_a_save_with_no_changes_still_marks_the_site_trained(self):
        UserSubscription.objects.filter(user=self.user, feed_id=1).update(
            is_trained=False, needs_unread_recalc=False
        )

        self.client.post("/classifier/save", {"feed_id": 1})

        usersub = UserSubscription.objects.get(user=self.user, feed_id=1)
        self.assertTrue(usersub.is_trained)
        self.assertTrue(usersub.needs_unread_recalc)

    def test_text_view_hides_text_unless_asked_to_show_it(self):
        self.train("Sponsored by *")
        # The article text as MStory caches it: zlib bytes, read back as bytes.
        story = MStory.objects.get(story_hash=self.story_hashes[1])
        story.original_text_z = zlib.compress(
            ("<div><p>%s</p><p>Sponsored by Acme.</p></div>" % ("Full article text. " * 10)).encode("utf-8")
        )
        story.save()

        hidden = json.decode(
            self.client.get(reverse("original-text"), {"story_hash": self.story_hashes[1]}).content
        )
        shown = json.decode(
            self.client.get(
                reverse("original-text"), {"story_hash": self.story_hashes[1], "show_hidden_text": "true"}
            ).content
        )

        self.assertNotIn("Sponsored", hidden["original_text"])
        self.assertTrue(hidden["has_hidden_text"])
        self.assertIn('<del class="NB-hidden-text">Sponsored by Acme.</del>', shown["original_text"])
