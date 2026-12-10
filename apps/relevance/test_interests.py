"""Interests and AI matching for Sort by relevance (apps/relevance/interests.py, apps/relevance/matching.py): interests
learned from presses and edited by hand, a team's apart from a person's and carried at a hand over, stories asked
about only where the answer can change their group, what a match and a miss do and Why names, and the credits matching
spends: a flat price for each story asked, from the plan's included ones only, resting at the line, never past it, and
never a charge, shown on the credits screen apart from classifiers', while learning and rewriting interests spend none
and never rest. The decision model and the chat model are stood in for throughout (apps/analyzer/test_jev.py
FakeJev and NoWaitTime, and the chat model as describe_filter's tests stand it in); nothing here reaches the
network."""

import contextlib
import datetime
import json
import re
import secrets
import uuid
from unittest.mock import MagicMock, patch

import anthropic
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from pymongo.collection import Collection

from apps.analyzer import ai_credits, jev
from apps.analyzer.test_ai_credits import DEC_10, isolate_ai_credits, spend_credits
from apps.analyzer.test_jev import FakeJev, NoWaitTime
from apps.ask_ai.providers import AnthropicProvider
from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.relevance import interests, matching, models
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.fetched import score_fetched_stories
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    INTEREST_ADDED,
    INTEREST_LEARNED,
    RESCORE_REQUESTS_KEY,
    SCOPE_PERSONAL,
    MRelevanceFeedback,
    MRelevanceInterest,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    interest_keys,
    profile_member,
    scored_sites_key,
    stories_asked_key,
    verdicts_key,
)
from apps.relevance.scorer import kept_score
from apps.relevance.test_handover import HandOverMixin
from apps.relevance.test_order import OrderMixin
from apps.relevance.verdicts import hot_sites, read_verdicts
from apps.rss_feeds.models import Feed, MStory
from apps.statistics.rllm_costs import RLLMCosts
from apps.team.tests import PLANS

# apps/relevance/test_interests.py: each class's own block of account, site and team ids.
FIRST_INTERESTS_ID = 937000
LAST_INTERESTS_ID = 938000
LEARN_IDS = (("auth_user", 937000), ("feeds", 993007000), ("team_team", 937000))
EDIT_IDS = (("auth_user", 937100), ("feeds", 993007100), ("team_team", 937100))
TEAM_IDS = (("auth_user", 937200), ("feeds", 993007200), ("team_team", 937200))
BAND_IDS = (("auth_user", 937300), ("feeds", 993007300), ("team_team", 937300))
WEIGHT_IDS = (("auth_user", 937400), ("feeds", 993007400), ("team_team", 937400))
CREDIT_IDS = (("auth_user", 937500), ("feeds", 993007500), ("team_team", 937500))
FAILURE_IDS = (("auth_user", 937600), ("feeds", 993007600), ("team_team", 937600))
COST_IDS = (("auth_user", 937700), ("feeds", 993007700), ("team_team", 937700))
HANDOVER_IDS = (("auth_user", 937800), ("feeds", 993007800), ("team_team", 937800))
QUESTION = re.compile(r"^Is story (s\d+) about any of these: (.*)\?$")
# apps/relevance/test_interests.py: the neutral rewrite of typed text, which the tests stand in for but one.
REAL_DESCRIBE_FILTER = jev.describe_filter


class TitleJev(FakeJev):
    """apps/relevance/test_interests.py: the decision model's stand-in (apps/analyzer/test_jev.py FakeJev) answering
    each question from the title of the story it names: a match when the title holds one of the words matches gives
    the description asked about. A request with a story titled in failing fails, its one retry too. meanwhile, when
    given, is called with each request's number, counted from 1, before it is answered: what happens while it is out.
    """

    def __init__(self, matches=None, failing=(), meanwhile=None, **kwargs):
        super().__init__(**kwargs)
        self.matches = matches or {}
        self.failing = set(failing)
        self.meanwhile = meanwhile

    def post(self, url, headers=None, json=None, timeout=None):
        if self.meanwhile:
            self.meanwhile(len(self.requests) + 1)
        titles = {story["id"]: story["title"] for story in json["state"]["stories"]}

        def probability(instructions):
            story_id, description = QUESTION.match(instructions).groups()
            words = self.matches.get(description, ())
            return 0.9 if any(word in titles[story_id].lower() for word in words) else 0.1

        self.probability = probability
        self.status_code = 500 if self.failing & set(titles.values()) else 200
        return super().post(url, headers=headers, json=json, timeout=timeout)

    def asked(self):
        """[sorted story titles of each request], in the order the requests were made."""
        return [sorted(story["title"] for story in request["state"]["stories"]) for request in self.requests]


class InterestHelpers:
    """apps/relevance/test_interests.py: what every class here does: AI matching's and learning's tasks recorded and
    run in place, credits counted under keys of the test's own on a fixed day of a month (apps/analyzer/
    test_ai_credits.py), cost records kept off the shared analytics stores so spending is counted as it would be, the
    chat model unconfigured unless a test stands it in, and what matching keeps for these tests' profiles and the counts
    of their accounts' rewrites of typed interests removed.
    """

    def set_up_interests(self):
        from apps.relevance.tasks import LearnRelevanceInterests, MatchRelevanceList

        self.matchings = self.patch(MatchRelevanceList, "apply_async")
        self.matchings_run = 0
        self.learnings = self.patch(LearnRelevanceInterests, "apply_async")
        isolate_ai_credits(self)
        self.patch(ai_credits, "_now_local", return_value=DEC_10)
        self.patch(MLLMCost, "save")
        self.patch(RLLMCosts, "record")
        self.chat_configured = self.patch(AnthropicProvider, "is_configured", return_value=False)
        # apps/relevance/test_interests.py: interests typed by hand are kept as typed, as with no chat model, so a
        # rewrite cached in the shared Redis can't leak into a test; the test of the rewrite uses the real one.
        self.describe = self.patch(jev, "describe_filter", side_effect=lambda text, *args, **kwargs: text)
        self.learned_from = []
        self.addCleanup(self.delete_matching_keys)

    def delete_matching_keys(self):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        profile_ids = [
            str(profile_id)
            for profile_id in MRelevanceProfile.objects(
                account_id__gte=FIRST_INTERESTS_ID, account_id__lt=LAST_INTERESTS_ID
            ).scalar("id")
        ]
        keys = interest_keys(r, profile_ids)
        # apps/relevance/test_interests.py: and what these tests' accounts' rewrites of typed interests counted on the
        # days a count is kept (apps/relevance/models.py rewrite_count_keys).
        accounts = User.objects.filter(pk__gte=FIRST_INTERESTS_ID, pk__lt=LAST_INTERESTS_ID).values_list(
            "pk", flat=True
        )
        keys.extend(key for account_id in accounts for key in models.rewrite_count_keys(account_id))
        if keys:
            r.delete(*keys)

    def interests_of(self, user, scope=SCOPE_PERSONAL):
        return self.relevance(user, "interests", method="get", scope=scope)

    def edit(self, user, action, scope=SCOPE_PERSONAL, revision=None, **fields):
        if revision is None:
            revision = self.interests_of(user, scope)["revision"]
        return self.relevance(user, "interest", action=action, scope=scope, revision=revision, **fields)

    def added(self, user, text, direction="more", strength=3, scope=SCOPE_PERSONAL):
        answer = self.edit(user, "add", scope=scope, text=text, direction=direction, strength=strength)
        self.assertEqual(answer["code"], 1, answer)
        return next(interest for interest in answer["interests"] if interest["label"] == text[:60])

    def labels(self, user, scope=SCOPE_PERSONAL):
        """[(label, whether it counts)] of the interests the person sees, in order."""
        return [
            (interest["label"], interest["counts"])
            for interest in self.interests_of(user, scope)["interests"]
        ]

    def learned_interest(self, key, label, description, direction=1, strength=3, evidence=()):
        """An interest as learning leaves one, on the profile, with its revision raised as every write raises it."""
        now = datetime.datetime.utcnow()
        interest = MRelevanceInterest(
            interest_id=secrets.token_hex(4),
            token=secrets.token_hex(3),
            label=label,
            description=description,
            direction=direction,
            strength=strength,
            source=INTEREST_LEARNED,
            evidence=list(evidence),
            created_date=now,
            updated_date=now,
        )
        MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).update_one(
            upsert=True, push__interests=interest, inc__interests_revision=1
        )
        return interest

    def stored(self, key):
        """{label: the interest as stored} of the profile's interests."""
        profile = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).first()
        return {interest.label: interest for interest in (profile.interests if profile else [])}

    @contextlib.contextmanager
    def asking(self, matches=None, **kwargs):
        """The decision model stood in by a TitleJev, configured as a server with it is."""
        api = TitleJev(matches, **kwargs)
        with override_settings(OPENROUTER_API_KEY="test-openrouter-key"), patch(
            "apps.analyzer.jev.requests.post", side_effect=api.post
        ), patch("apps.analyzer.jev.time", NoWaitTime()):
            yield api

    @contextlib.contextmanager
    def chat_model(self, *proposed):
        """The chat model learning writes interests with, configured, answering every learning with proposed, dicts
        as the model writes them, each one's evidence named by its stories' titles, which this stand-in turns into the
        ids the request gave those presses: a title not among them stays as it is, an id the request never gave. What
        each request sent is kept in learned_from."""
        self.chat_configured.return_value = True

        def create(**request):
            content = json.loads(request["messages"][0]["content"])
            self.learned_from.append(content)
            ids = {press["title"]: press["id"] for press in content["presses"]}
            block = MagicMock()
            block.type, block.name = "tool_use", "learned_interests"
            block.input = {
                "interests": [
                    dict(item, evidence=[ids.get(title, title) for title in item["evidence"]])
                    for item in proposed
                ]
            }
            response = MagicMock()
            response.content = [block]
            response.usage.input_tokens = 1500
            response.usage.output_tokens = 200
            return response

        with patch("apps.relevance.interests.anthropic.Anthropic") as client:
            client.return_value.messages.create.side_effect = create
            yield client

    def rewritten(self, description):
        """What the chat model answers describe_filter (apps/analyzer/jev.py) with: description."""
        block = MagicMock()
        block.type, block.name = "tool_use", "describe_filter"
        block.input = {"description": description}
        response = MagicMock()
        response.content = [block]
        response.usage.input_tokens = 690
        response.usage.output_tokens = 35
        return response

    def learn(self):
        """The learning the last rebuild queued, run in place."""
        from apps.relevance.tasks import LearnRelevanceInterests

        return LearnRelevanceInterests(**self.learnings.call_args.kwargs["kwargs"])

    def queued(self):
        """{story title: profile key} of the stories the matchings queued since the last run asked about."""
        queued = {}
        for call in self.matchings.call_args_list[self.matchings_run :]:
            for account_id, scope, story_hashes in call.kwargs["kwargs"]["profiles"]:
                for story_hash in story_hashes:
                    queued[self.story_titles.get(story_hash, story_hash)] = RelevanceProfileKey(
                        account_id, scope
                    )
        return queued

    def run_matchings(self):
        """Each background matching an opening queued and not run yet, run in place. Returns how many stories were
        answered."""
        from apps.relevance.tasks import MatchRelevanceList

        answered = 0
        while self.matchings_run < len(self.matchings.call_args_list):
            kwargs = self.matchings.call_args_list[self.matchings_run].kwargs["kwargs"]
            self.matchings_run += 1
            answered += MatchRelevanceList(**kwargs)
        return answered

    def ledger(self, user):
        """(the month's count, the day's count, {field: count} of the month's hash by INCLUDED_ONLY feature) of the
        account's credits on the tests' fixed day, in millionths of a dollar, as apps/analyzer/ai_credits.py keeps
        them."""
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        month = DEC_10.strftime("%Y-%m")
        by_feature = r.hgetall(ai_credits._included_only_key(user.pk, month))
        return (
            int(r.get(ai_credits._month_key(user.pk, month)) or 0),
            int(r.get(ai_credits._day_key(user.pk, DEC_10.date())) or 0),
            {ai_credits._text(field): int(count) for field, count in by_feature.items()},
        )

    def spent_on(self, stories):
        """What AI matching asking about this many stories spends, in millionths of a dollar, at the rate every
        client's rate card shows (apps/analyzer/ai_credits.py prices)."""
        return (
            stories
            * ai_credits.MICRODOLLARS_PER_CREDIT
            // ai_credits.prices()["relevance_stories_per_credit"]
        )

    def in_credits(self, micro):
        """micro millionths of a dollar in credits, to two decimals, as the usage_credits payload sends amounts."""
        return round(micro / ai_credits.MICRODOLLARS_PER_CREDIT, 2)

    def credits_figures(self, user):
        """{figure: credits} of how the month's credits divide, as the usage_credits payload sends them to the account
        (apps/profile/models.py Profile.credits_payloads)."""
        credits = Profile.objects.get(user=user).credits_payloads()["usage_credits"]
        return {
            figure: credits[figure]
            for figure in ("used", "x_used", "ai_used", "classifier_used", "relevance_used")
        }

    def formatted(self, stories):
        """stories, MStory documents, as a matching run is given them (Feed.format_stories)."""
        return Feed.format_stories(MStory.objects(story_hash__in=[story.story_hash for story in stories]))

    def recorded_costs(self, feature):
        """The costs LLMCostTracker recorded for NewsBlur's own accounting as feature (apps/statistics/rllm_costs.py,
        stood in for by set_up_interests), in dollars."""
        return [
            call.kwargs["cost_usd"]
            for call in RLLMCosts.record.call_args_list
            if call.kwargs["feature"] == feature
        ]

    def spend_month(self, user, micro):
        """The account's month as having spent micro millionths of a dollar."""
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        r.set(ai_credits._month_key(user.pk, DEC_10.strftime("%Y-%m")), int(micro))


class InterestsMixin(InterestHelpers, OrderMixin):
    """apps/relevance/test_interests.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py), opening
    lists in relevance order through the river (apps/relevance/test_order.py), in an id block of each class's own.
    """

    first_ids = LEARN_IDS
    maxDiff = None

    def setUp(self):
        super().setUp()
        self.set_up_interests()


class Test_RelevanceInterestLearning(InterestsMixin, TestCase):
    first_ids = LEARN_IDS

    def stories(self, site, *titles):
        return {title: self.story(site, title, days_ago=1 + place / 10) for place, title in enumerate(titles)}

    def test_interests_are_learned_after_three_presses_not_before_and_at_most_once_a_day(self):
        self.chat_configured.return_value = True
        user, site = self.solo["archive"]
        stories = self.stories(
            site,
            "Ferry safety drill",
            "Lifeboat checks",
            "Harbor gossip",
            "Pier lights",
            "Tide tables",
            "Fog horn test",
        )
        self.pressed(user, stories["Ferry safety drill"], 1)
        self.pressed(user, stories["Lifeboat checks"], 1)
        self.rebuild(user)
        self.assertEqual(self.learnings.call_count, 0)

        self.pressed(user, stories["Harbor gossip"], -1)
        self.rebuild(user)
        self.assertEqual(self.learnings.call_count, 1)
        proposed = (
            {
                "label": "Harbor safety",
                "description": "safety drills and checks at the harbor",
                "direction": "more",
                "strength": 2,
                "evidence": ["Ferry safety drill", "Lifeboat checks"],
            },
            # apps/relevance/test_interests.py: a direction none of its presses was made in, and evidence the request
            # never named, are not kept.
            {
                "label": "Safety news",
                "description": "safety news",
                "direction": "less",
                "strength": 1,
                "evidence": ["Ferry safety drill"],
            },
            {
                "label": "Fires",
                "description": "fires",
                "direction": "more",
                "strength": 3,
                "evidence": ["p99"],
            },
            {
                "label": "Gossip",
                "description": "rumours about people at the harbor",
                "direction": "less",
                "strength": 1,
                "evidence": ["Harbor gossip"],
            },
        )
        with self.chat_model(*proposed):
            self.assertEqual(self.learn(), interests.LEARNED)

        answer = self.interests_of(user)
        self.assertEqual(
            [
                (
                    interest["label"],
                    interest["direction"],
                    interest["strength"],
                    interest["source"],
                    interest["counts"],
                )
                for interest in answer["interests"]
            ],
            [("Harbor safety", 1, 2, "learned", True), ("Gossip", -1, 1, "learned", True)],
        )
        self.assertEqual(
            {(entry["story_title"], entry["supports"]) for entry in answer["interests"][0]["evidence"]},
            {("Ferry safety drill", True), ("Lifeboat checks", True)},
        )
        self.assertEqual(
            sorted((press["title"], press["choice"]) for press in self.learned_from[0]["presses"]),
            [("Ferry safety drill", "more"), ("Harbor gossip", "less"), ("Lifeboat checks", "more")],
        )
        self.assertEqual(answer["learning"]["presses_since"], 0)

        # apps/relevance/test_interests.py: three more presses the same day are counted, and learn nothing until a day
        # has passed.
        for title in ("Pier lights", "Tide tables", "Fog horn test"):
            self.pressed(user, stories[title], 1)
        self.rebuild(user)
        self.assertEqual(self.learnings.call_count, 1)
        self.assertEqual(interests.learn_interests(self.key(user)), interests.NOT_DUE)
        MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
            set__interests_learned_date=datetime.datetime.utcnow() - datetime.timedelta(days=2)
        )
        self.rebuild(user)
        self.assertEqual(self.learnings.call_count, 2)

    def test_learning_keeps_a_full_profile_within_its_cap(self):
        self.chat_configured.return_value = True
        user, site = self.solo["archive"]
        stories = self.stories(site, "Ferry drill", "Lifeboat checks", "Pier lights")
        for story in stories.values():
            self.pressed(user, story, 1)
        now = datetime.datetime.utcnow()
        # apps/relevance/test_interests.py: one short of the cap set by hand, and one removed, which doesn't count.
        held = [
            MRelevanceInterest(
                interest_id=secrets.token_hex(4),
                token=secrets.token_hex(3),
                label="Mine %02d" % number,
                description="topic %02d" % number,
                direction=1,
                strength=2,
                source=INTEREST_ADDED,
                set_by_hand=True,
                removed=number == 0,
                created_date=now,
                updated_date=now,
            )
            for number in range(interests.INTERESTS_CAP)
        ]
        MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
            set__interests=held, set__interests_revision=1
        )
        self.rebuild(user)
        with self.chat_model(
            *(
                {
                    "label": label,
                    "description": label.lower(),
                    "direction": "more",
                    "strength": 2,
                    "evidence": [title],
                }
                for label, title in (
                    ("Ferries", "Ferry drill"),
                    ("Lifeboats", "Lifeboat checks"),
                    ("Lights", "Pier lights"),
                )
            )
        ):
            self.assertEqual(self.learn(), interests.LEARNED)

        kept = self.stored(self.key(user))
        self.assertEqual(
            sum(1 for interest in kept.values() if not interest.removed), interests.INTERESTS_CAP
        )
        self.assertEqual([label for label in kept if not label.startswith("Mine")], ["Ferries"])

    def test_a_server_without_the_chat_model_learns_no_interests(self):
        user, site = self.solo["archive"]
        stories = self.stories(site, "One", "Two", "Three")
        for story in stories.values():
            self.pressed(user, story, 1)
        self.rebuild(user)

        self.assertEqual(self.learnings.call_count, 0)
        self.assertEqual(interests.learn_interests(self.key(user)), interests.NO_MODEL)
        self.assertEqual(self.labels(user), [])

    def test_an_account_without_sort_by_relevance_asks_the_chat_model_nothing_to_learn_or_rewrite(self):
        self.chat_configured.return_value = True
        self.describe.side_effect = REAL_DESCRIBE_FILTER
        user, site = self.solo["archive"]
        for story in self.stories(site, "Ferry drill", "Lifeboat checks", "Pier lights").values():
            self.pressed(user, story, 1)
        self.rebuild(user)
        self.assertEqual(self.learnings.call_count, 1)
        typed = "Harbor safety talk %s" % uuid.uuid4().hex[:6]
        self.addCleanup(
            redis.Redis(connection_pool=settings.REDIS_POOL).delete,
            jev._description_cache_key(typed, "focus", False),
        )
        # apps/relevance/test_interests.py: the plan drops to Premium after the presses asked for learning.
        Profile.objects.filter(user=user).update(**PLANS["premium"])

        # apps/relevance/test_interests.py: learning and the rewrite (apps/analyzer/jev.py describe_filter) both ask
        # the chat model through anthropic.Anthropic, which this one stand-in replaces for both.
        with self.chat_model() as chat:
            self.assertEqual(self.learn(), interests.NOT_SERVED)
            refused = self.edit(user, "add", revision=0, text=typed, direction="more", strength="2")
        self.assertEqual((refused["code"], refused["reason"]), (-1, "not_allowed"))
        self.assertEqual(chat.return_value.messages.create.call_count, 0)
        self.assertEqual(self.recorded_costs(interests.FEATURE), [])

    def test_a_learned_interest_stops_counting_once_its_presses_are_cleared_or_reversed(self):
        self.chat_configured.return_value = True
        user, site = self.solo["archive"]
        stories = self.stories(site, "Ferry safety drill", "Lifeboat checks", "Harbor gossip")
        self.pressed(user, stories["Ferry safety drill"], 1)
        self.pressed(user, stories["Lifeboat checks"], 1)
        self.pressed(user, stories["Harbor gossip"], -1)
        self.rebuild(user)
        with self.chat_model(
            {
                "label": "Harbor safety",
                "description": "safety at the harbor",
                "direction": "more",
                "strength": 2,
                "evidence": ["Ferry safety drill", "Lifeboat checks"],
            }
        ):
            self.learn()
        self.unread(user)
        self.open_list(user, site)
        key = self.key(user)
        self.relevance_redis.zrem(RESCORE_REQUESTS_KEY, profile_member(*key))

        self.pressed(user, stories["Ferry safety drill"], 0)
        self.rebuild(user)
        self.assertEqual(self.labels(user), [("Harbor safety", True)])

        self.assertTrue(self.relevance_redis.smembers(scored_sites_key(*key)))
        self.pressed(user, stories["Lifeboat checks"], -1)
        self.rebuild(user)
        self.assertEqual(self.labels(user), [])
        # apps/relevance/test_interests.py: the scores that counted it are forgotten and asked to be scored again.
        self.assertEqual(self.relevance_redis.smembers(scored_sites_key(*key)), set())
        self.assertIsNotNone(self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, profile_member(*key)))


class Test_RelevanceInterestEdits(InterestsMixin, TestCase):
    first_ids = EDIT_IDS

    def rewrites_on(self, day, *users):
        """Rewrites of typed interests counted on the UTC day ("YYYYMMDD") from here on (apps/relevance/interests.py
        _utc_day), and these accounts' counts of that day removed after the test."""
        self.patch(interests, "_utc_day", return_value=day)
        for user in users:
            self.addCleanup(self.relevance_redis.delete, models.rewrites_key(user.pk, day))

    @contextlib.contextmanager
    def rewriting(self):
        """The chat model configured and rewriting each typed text it is asked about as "neutral <text>", through the
        rewrite a typed classifier gets (apps/analyzer/jev.py describe_filter). Yields the stand-in's create, whose
        calls are the rewrites asked for."""
        self.chat_configured.return_value = True
        self.describe.side_effect = REAL_DESCRIBE_FILTER
        with patch("apps.analyzer.jev.anthropic.Anthropic") as client:
            create = client.return_value.messages.create
            create.side_effect = lambda **request: self.rewritten(
                "neutral %s" % request["messages"][0]["content"]
            )
            yield create

    def typed(self, words, kind="focus"):
        """words made this test's own, so no rewrite another run cached answers for them, and the rewrite cached for
        them removed after the test."""
        text = "%s %s" % (words, uuid.uuid4().hex[:6])
        described = redis.Redis(connection_pool=settings.REDIS_POOL)
        self.addCleanup(described.delete, jev._description_cache_key(text, kind, False))
        return text

    def test_each_edit_changes_what_it_names_and_who_made_it_and_a_stale_one_is_refused(self):
        user, site = self.solo["archive"]
        self.story(site, "Ferry news")
        self.unread(user)
        self.open_list(user, site)
        key = self.key(user)
        self.assertTrue(self.relevance_redis.smembers(scored_sites_key(*key)))

        added = self.added(user, "harbor ferries", direction="more", strength=2)
        self.assertEqual(
            (added["description"], added["source"], added["set_by_hand"], added["added_by"], added["counts"]),
            ("harbor ferries", "added", True, user.pk, True),
        )
        # apps/relevance/test_interests.py: an interest that changes scoring forgets the kept scores and asks for them
        # to be scored again.
        self.assertEqual(self.relevance_redis.smembers(scored_sites_key(*key)), set())
        self.assertIsNotNone(self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, profile_member(*key)))
        interest_id = added["id"]
        revision = self.interests_of(user)["revision"]
        token = self.stored(key)["harbor ferries"].token

        stale = self.edit(user, "edit", revision=revision - 1, interest_id=interest_id, label="Old draft")
        self.assertEqual((stale["code"], stale["reason"]), (-1, "interests_changed"))
        self.assertEqual([interest["label"] for interest in stale["interests"]], ["harbor ferries"])

        def edited(action, **fields):
            answer = self.edit(user, action, interest_id=interest_id, **fields)
            self.assertEqual(answer["code"], 1, answer)
            return next(interest for interest in answer["interests"] if interest["id"] == interest_id)

        self.assertEqual(edited("edit", label="Ferries")["label"], "Ferries")
        self.assertEqual(self.stored(key)["Ferries"].token, token)
        moved = edited("edit", description="ferry timetables")
        self.assertEqual(moved["description"], "ferry timetables")
        self.assertNotEqual(self.stored(key)["Ferries"].token, token)
        self.assertEqual(edited("edit", direction="less")["direction"], -1)
        self.assertEqual(edited("edit", strength="1")["strength"], 1)
        self.assertEqual((edited("pause")["paused"], edited("pause")["counts"]), (True, False))
        self.assertEqual(edited("resume")["counts"], True)
        removed = edited("remove")
        self.assertEqual((removed["removed"], removed["counts"]), (True, False))
        self.assertEqual(edited("restore")["counts"], True)

        for fields, reason in (
            ({"interest_id": interest_id, "strength": "5"}, "invalid"),
            ({"interest_id": "missing", "label": "Gone"}, "not_found"),
        ):
            refused = self.edit(user, "edit", **fields)
            self.assertEqual(refused["reason"], reason)

    def test_what_a_person_set_survives_learning_again_and_what_comes_back_keeps_its_answers(self):
        self.chat_configured.return_value = True
        user, site = self.solo["archive"]
        stories = {
            title: self.story(site, title, days_ago=1 + place / 10)
            for place, title in enumerate(
                ("Ferry drill", "Tide chart", "Harbor gossip", "Pier lights", "Fish market", "Net mending")
            )
        }
        for title, value in (("Ferry drill", 1), ("Tide chart", 1), ("Harbor gossip", -1)):
            self.pressed(user, stories[title], value)
        self.rebuild(user)
        with self.chat_model(
            {
                "label": "Harbor safety",
                "description": "safety at the harbor",
                "direction": "more",
                "strength": 2,
                "evidence": ["Ferry drill"],
            },
            {
                "label": "Tides",
                "description": "tide times",
                "direction": "more",
                "strength": 2,
                "evidence": ["Tide chart"],
            },
            {
                "label": "Gossip",
                "description": "rumours",
                "direction": "less",
                "strength": 1,
                "evidence": ["Harbor gossip"],
            },
        ):
            self.learn()
        key = self.key(user)
        first = self.stored(key)
        self.assertEqual(
            self.edit(user, "edit", interest_id=first["Tides"].interest_id, label="My tides")["code"], 1
        )
        self.assertEqual(self.edit(user, "remove", interest_id=first["Gossip"].interest_id)["code"], 1)
        self.added(user, "lighthouses")

        for title in ("Pier lights", "Fish market", "Net mending"):
            self.pressed(user, stories[title], 1)
        MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
            set__interests_learned_date=datetime.datetime.utcnow() - datetime.timedelta(days=2)
        )
        self.rebuild(user)
        with self.chat_model(
            {
                "label": "Harbor safety",
                "description": "safety at the harbor",
                "direction": "more",
                "strength": 3,
                "evidence": ["Ferry drill", "Pier lights"],
            },
            # apps/relevance/test_interests.py: the edited one's description, the removed one, and the added one's
            # label, each offered again.
            {
                "label": "Tide schedules",
                "description": "tide times",
                "direction": "more",
                "strength": 3,
                "evidence": ["Tide chart"],
            },
            {
                "label": "Gossip",
                "description": "rumours",
                "direction": "less",
                "strength": 2,
                "evidence": ["Harbor gossip"],
            },
            {
                "label": "Lighthouses",
                "description": "lighthouse keepers",
                "direction": "more",
                "strength": 1,
                "evidence": ["Pier lights"],
            },
            {
                "label": "Fishing",
                "description": "fishing at the harbor",
                "direction": "more",
                "strength": 2,
                "evidence": ["Fish market", "Net mending"],
            },
        ):
            self.learn()

        after = self.stored(key)
        self.assertEqual(sorted(after), ["Fishing", "Gossip", "Harbor safety", "My tides", "lighthouses"])
        self.assertTrue(after["Gossip"].removed)
        self.assertEqual(after["My tides"].description, "tide times")
        self.assertEqual(
            (
                after["Harbor safety"].interest_id,
                after["Harbor safety"].token,
                after["Harbor safety"].strength,
            ),
            (first["Harbor safety"].interest_id, first["Harbor safety"].token, 3),
        )
        # apps/relevance/test_interests.py: what the person set was shown to the model as theirs.
        self.assertEqual(
            sorted(interest["label"] for interest in self.learned_from[-1]["set_by_reader"]),
            ["Gossip", "My tides", "lighthouses"],
        )

    def test_an_interest_typed_in_ones_own_words_is_rewritten_neutrally_and_spends_no_credits(self):
        user, _ = self.solo["archive"]
        text = "Show me more about how safe the harbor is %s" % uuid.uuid4().hex[:6]
        later = "Less about storms %s" % uuid.uuid4().hex[:6]
        described = redis.Redis(connection_pool=settings.REDIS_POOL)
        for typed, kind in ((text, "focus"), (later, "hidden")):
            self.addCleanup(described.delete, jev._description_cache_key(typed, kind, False))
        self.chat_configured.return_value = True
        self.describe.side_effect = REAL_DESCRIBE_FILTER

        with patch("apps.analyzer.jev.anthropic.Anthropic") as client:
            create = client.return_value.messages.create
            create.return_value = self.rewritten("harbor safety")
            added = self.added(user, text)
            self.assertEqual((added["label"], added["description"]), (text, "harbor safety"))
            self.assertEqual(self.ledger(user), (0, 0, {}))

            # apps/relevance/test_interests.py: with every credit of the month used, so AI matching rests, a rewrite
            # is still asked for, and spends nothing.
            included = (
                ai_credits.monthly_credits(Profile.objects.get(user=user))
                * ai_credits.MICRODOLLARS_PER_CREDIT
            )
            self.spend_month(user, included)
            self.assertTrue(self.interests_of(user)["matching"]["resting"])
            create.return_value = self.rewritten("storms")
            self.assertEqual(self.added(user, later, direction="less")["description"], "storms")
            self.assertEqual(create.call_count, 2)
        self.assertEqual(self.ledger(user), (included, 0, {}))
        # apps/relevance/test_interests.py: what each rewrite cost NewsBlur is still recorded.
        recorded = self.recorded_costs(interests.FEATURE)
        self.assertEqual(len(recorded), 2)
        self.assertTrue(all(cost > 0 for cost in recorded), recorded)

    def test_a_typed_interest_is_saved_before_its_rewrite_so_a_refused_edit_costs_nothing(self):
        user, _ = self.solo["archive"]
        first, text = (
            "%s %s" % (words, uuid.uuid4().hex[:6]) for words in ("Lighthouses", "Harbor safety talk")
        )
        described = redis.Redis(connection_pool=settings.REDIS_POOL)
        for typed in (first, text):
            self.addCleanup(described.delete, jev._description_cache_key(typed, "focus", False))
        mine = self.added(user, first)
        self.chat_configured.return_value = True
        self.describe.side_effect = REAL_DESCRIBE_FILTER

        def rewrite_while_another_edit_lands(**request):
            # apps/relevance/test_interests.py: while the rewrite is asked for, the person pauses another interest in
            # another window.
            paused = self.edit(user, "pause", interest_id=mine["id"])
            self.assertEqual(paused["code"], 1, paused)
            return self.rewritten("harbor safety")

        with patch("apps.analyzer.jev.anthropic.Anthropic") as client:
            create = client.return_value.messages.create
            create.side_effect = rewrite_while_another_edit_lands
            stale = self.edit(user, "add", revision=0, text=text, direction="more", strength="2")
            self.assertEqual((stale["reason"], create.call_count), ("interests_changed", 0))

            added = self.edit(user, "add", text=text, direction="more", strength="2")
        self.assertEqual(added["code"], 1, added)
        self.assertEqual(create.call_count, 1)
        shown = {interest["label"]: interest for interest in self.interests_of(user)["interests"]}
        self.assertEqual(shown[text]["description"], "harbor safety")
        self.assertTrue(shown[first]["paused"])

    def test_a_rewrite_that_fails_once_the_edit_is_saved_leaves_it_as_typed_and_lets_its_scores_go(self):
        user, site = self.solo["archive"]
        self.story(site, "Ferry news")
        added = self.added(user, "harbor ferries")
        self.unread(user)
        self.open_list(user, site)
        key = self.key(user)
        token = self.stored(key)["harbor ferries"].token
        self.assertTrue(self.relevance_redis.smembers(scored_sites_key(*key)))
        self.relevance_redis.zrem(RESCORE_REQUESTS_KEY, profile_member(*key))
        self.chat_configured.return_value = True
        self.describe.side_effect = redis.ConnectionError("store away")

        answer = self.edit(user, "edit", interest_id=added["id"], description="ferry timetables")
        self.assertEqual(answer["code"], 1, answer)
        edited = next(interest for interest in answer["interests"] if interest["id"] == added["id"])
        self.assertEqual((edited["description"], edited["counts"]), ("ferry timetables", True))
        self.assertNotEqual(self.stored(key)["harbor ferries"].token, token)
        self.assertEqual(self.relevance_redis.smembers(scored_sites_key(*key)), set())
        self.assertIsNotNone(self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, profile_member(*key)))

    def test_typed_interests_are_rewritten_at_most_the_days_ceiling_and_past_it_kept_as_typed(self):
        user, _ = self.solo["archive"]
        self.patch(interests, "REWRITES_PER_DAY", new=2)
        sentry = self.patch(interests, "capture_exception")
        self.rewrites_on("20261210", user)
        first, second, third, edited, next_day = (
            self.typed(words) for words in ("Ferries", "Tides", "Lighthouses", "Pier lights", "Harbor seals")
        )
        with self.rewriting() as create:
            for text in (first, second):
                self.assertEqual(self.added(user, text)["description"], "neutral %s" % text)
            kept_for = self.relevance_redis.ttl(models.rewrites_key(user.pk, "20261210"))
            self.assertTrue(0 < kept_for <= models.REWRITES_KEPT_DAYS * 24 * 60 * 60, kept_for)

            # apps/relevance/test_interests.py: past the day's ceiling an add and an edit of its description are made
            # as asked, the description as typed, as on a server without a chat model, and nothing is asked.
            past = self.edit(user, "add", text=third, direction="more", strength="2")
            self.assertEqual(past["code"], 1, past)
            added = next(interest for interest in past["interests"] if interest["label"] == third)
            self.assertEqual(added["description"], third)
            changed = self.edit(user, "edit", interest_id=added["id"], description=edited)
            self.assertEqual(changed["code"], 1, changed)
            self.assertEqual(self.stored(self.key(user))[third].description, edited)
            self.assertEqual(create.call_count, 2)

            # apps/relevance/test_interests.py: the next UTC day has a count of its own.
            self.rewrites_on("20261211", user)
            self.assertEqual(self.added(user, next_day)["description"], "neutral %s" % next_day)
            self.assertEqual(create.call_count, 3)
        self.assertEqual(sentry.call_count, 0)

    def test_the_days_rewrites_are_counted_for_the_person_editing_on_their_own_profile_and_the_teams(self):
        self.patch(interests, "REWRITES_PER_DAY", new=2)
        self.rewrites_on("20261210", self.owner, self.rosa, self.tomas)
        rosas = [self.typed(words) for words in ("Ferries", "Tides", "Lighthouses", "Gardens")]
        tomas = self.typed("Harbor seals")
        with self.rewriting() as create:
            for text in rosas[:2]:
                self.assertEqual(
                    self.added(self.rosa, text, scope="team")["description"], "neutral %s" % text
                )
            # apps/relevance/test_interests.py: rosa's edits used her day's rewrites, on the team's profile and on her
            # own alike, while tomas, changing the same team profile, has his own.
            self.assertEqual(self.added(self.rosa, rosas[2], scope="team")["description"], rosas[2])
            self.assertEqual(self.added(self.rosa, rosas[3])["description"], rosas[3])
            self.assertEqual(self.added(self.tomas, tomas, scope="team")["description"], "neutral %s" % tomas)
        self.assertEqual(create.call_count, 3)

    def test_only_a_rewrite_that_asks_the_chat_model_counts_toward_the_days_ceiling(self):
        user, _ = self.solo["archive"]
        self.patch(interests, "REWRITES_PER_DAY", new=2)
        self.rewrites_on("20261210", user)
        unconfigured, cached, failing, asked, past = (
            self.typed(words) for words in ("Harbor seals", "Ferries", "Tides", "Lighthouses", "Gardens")
        )
        # apps/relevance/test_interests.py: typed while no chat model is configured, its rewrite asks nothing.
        self.describe.side_effect = REAL_DESCRIBE_FILTER
        existing = self.added(user, unconfigured)
        self.assertEqual(existing["description"], unconfigured)
        redis.Redis(connection_pool=settings.REDIS_POOL).setex(
            jev._description_cache_key(cached, "focus", False), 60, "harbor ferries"
        )

        with self.rewriting() as create:
            # apps/relevance/test_interests.py: edits refused, edits that change no description, and a typed text
            # whose rewrite is cached ask nothing either.
            revision = self.interests_of(user)["revision"]
            for answer, reason in (
                (
                    self.edit(user, "add", text="x" * (interests.DESCRIPTION_CHARS + 1), direction="more"),
                    "invalid",
                ),
                (
                    self.edit(user, "add", revision=revision - 1, text=asked, direction="more"),
                    "interests_changed",
                ),
                (self.edit(user, "edit", interest_id=existing["id"], label="Seals"), None),
                (self.edit(user, "pause", interest_id=existing["id"]), None),
            ):
                self.assertEqual(answer.get("reason"), reason, answer)
            self.assertEqual(self.added(user, cached)["description"], "harbor ferries")
            self.assertEqual(create.call_count, 0)

            # apps/relevance/test_interests.py: a rewrite that fails once asked counts, as one that is answered does.
            rewrite = create.side_effect
            create.side_effect = anthropic.AnthropicError("unavailable")
            self.assertEqual(self.added(user, failing)["description"], failing)
            create.side_effect = rewrite
            self.assertEqual(self.added(user, asked)["description"], "neutral %s" % asked)
            self.assertEqual(self.added(user, past)["description"], past)
        self.assertEqual(create.call_count, 2)

    def test_deleting_an_accounts_relevance_removes_its_counts_of_rewrites(self):
        user, _ = self.solo["archive"]
        text = self.typed("Ferries")
        with self.rewriting():
            self.assertEqual(self.added(user, text)["description"], "neutral %s" % text)
        # apps/relevance/test_interests.py: today's count, and one from each earlier day a count can still be kept.
        today = datetime.datetime.utcnow().date()
        counts = [
            models.rewrites_key(user.pk, (today - datetime.timedelta(days=days)).strftime("%Y%m%d"))
            for days in range(models.REWRITES_KEPT_DAYS + 1)
        ]
        self.addCleanup(self.relevance_redis.delete, *counts)
        for key in counts[1:]:
            self.relevance_redis.set(key, 1)
        self.assertEqual(self.relevance_redis.exists(*counts), len(counts))

        models.delete_account_relevance(user.pk)
        self.assertEqual(self.relevance_redis.exists(*counts), 0)


class Test_RelevanceTeamInterests(InterestsMixin, TestCase):
    first_ids = TEAM_IDS

    def test_a_teams_interests_are_its_own_any_teammate_changes_them_and_who_set_each_is_kept(self):
        self.chat_configured.return_value = True
        team = self.key(self.owner, self.team_scope)
        added = self.added(self.rosa, "harbor ferries", scope="team")
        self.assertEqual(sorted(self.stored(team)), ["harbor ferries"])
        self.assertEqual(self.stored(self.key(self.rosa)), {})
        self.assertEqual(self.stored(self.key(self.owner)), {})
        renamed = self.edit(self.tomas, "edit", scope="team", interest_id=added["id"], label="Ferries")
        self.assertEqual(renamed["code"], 1, renamed)
        self.added(self.rosa, "gardening")

        shown = self.interests_of(self.marta, scope="team")
        self.assertEqual(shown["team_name"], "Harbor Dispatch")
        self.assertEqual(
            [(i["label"], i["added_by_username"], i["edited_by_username"]) for i in shown["interests"]],
            [("Ferries", "rosa", "tomas")],
        )
        self.assertEqual(self.labels(self.rosa), [("gardening", True)])

        # apps/relevance/test_interests.py: one learned from presses on Competitors, which rosa and tomas don't see, is
        # shown to those who see it and to nobody else, and only they can change it.
        rival = [
            self.story(self.rival, title) for title in ("Rival pricing", "Rival discounts", "Rival sale")
        ]
        for story in rival:
            self.pressed(self.owner, story, 1)
        self.rebuild(self.owner, self.team_scope)
        with self.chat_model(
            {
                "label": "Competitor pricing",
                "description": "competitors' prices",
                "direction": "more",
                "strength": 2,
                "evidence": [story.story_title for story in rival],
            }
        ):
            self.assertEqual(self.learn(), interests.LEARNED)
        for person, sees in ((self.marta, True), (self.owner, True), (self.rosa, False), (self.tomas, False)):
            with self.subTest(person=person.username):
                labels = [label for label, _ in self.labels(person, scope="team")]
                self.assertEqual("Competitor pricing" in labels, sees)
        pricing = self.stored(team)["Competitor pricing"].interest_id
        refused = self.edit(self.rosa, "pause", scope="team", interest_id=pricing)
        self.assertEqual(refused["reason"], "not_found")
        paused = self.edit(self.marta, "pause", scope="team", interest_id=pricing)
        self.assertEqual(paused["code"], 1, paused)
        self.assertEqual(self.stored(team)["Competitor pricing"].edited_by, self.marta.pk)


class Test_RelevanceMatchingBand(InterestsMixin, TestCase):
    first_ids = BAND_IDS

    def setUp(self):
        super().setUp()
        # apps/relevance/test_interests.py: the accounts that use relevance, as a fetch finds them, in a sorted set of
        # these tests' own, whatever other runs sharing this Redis do to the real one.
        accounts = "%s:%s" % (models.RELEVANCE_ACCOUNTS_KEY, BAND_IDS[0][1])
        self.patch(models, "RELEVANCE_ACCOUNTS_KEY", new=accounts)
        self.addCleanup(self.relevance_redis.delete, accounts)

    def test_only_stories_an_answer_can_move_on_hot_sites_with_an_interest_that_counts_are_asked_a_batch_at_once(
        self,
    ):
        user, site = self.solo["archive"]
        self.similar_profile(user, site)
        other, cold = self.site("other"), self.site("cold")
        self.own_folders(user, [site.pk, other.pk, cold.pk])
        self.indexed(other, cold)
        # apps/relevance/test_interests.py: other lifts its stories, so one as near what was saved as can be is
        # Highly relevant whatever an answer says.
        MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
            set__affinity={str(other.pk): 0.5}, inc__revision=1
        )
        self.embed(self.story(other, "Lighthouse twin", days_ago=1), 1.0, offset=40)
        for place, title in enumerate(("Plain ferry", "Plain tides", "Gala night")):
            self.embed(self.story(other, title, days_ago=1.1 + place / 10), 1.0)
        pressed = self.embed(self.story(other, "Pressed ferry", days_ago=1.4), 1.0)
        self.train_title(user, other, "gala", 1)
        self.pressed(user, pressed, 1)
        interest = self.added(user, "harbor news", strength=3)
        self.unread(user)

        self.open_list(user, other)
        self.assertEqual(self.queued(), {"Plain ferry": self.key(user), "Plain tides": self.key(user)})
        with self.asking({"harbor news": ("ferry",)}) as api:
            self.assertEqual(self.run_matchings(), 2)
        self.assertEqual(api.asked(), [["Plain ferry", "Plain tides"]])
        self.assertEqual(len(api.requests[0]["questions"]), 2)
        tiers = self.tiers_of(self.pages(user, other))
        self.assertEqual(
            tiers,
            {"Lighthouse twin": 2, "Plain ferry": 1, "Plain tides": 0, "Gala night": 2, "Pressed ferry": 2},
        )
        self.assertEqual(self.queued(), {})

        # apps/relevance/test_interests.py: a story arriving on a site opened in relevance order is asked about as it
        # is fetched, and one on a site never opened so is not.
        add_relevance_account(user.pk)
        Feed.objects.filter(pk__in=[other.pk, cold.pk]).update(archive_subscribers=10**6)
        tonight = self.embed(self.story(other, "Ferry tonight", days_ago=0.5), 1.0)
        far = self.embed(self.story(cold, "Ferry far away", days_ago=0.5), 1.0)
        with self.asking({"harbor news": ("ferry",)}) as api:
            score_fetched_stories(other.pk, [tonight.story_hash])
            score_fetched_stories(cold.pk, [far.story_hash])
        self.assertEqual(api.asked(), [["Ferry tonight"]])
        self.assertEqual(kept_score(self.key(user), other.pk, tonight.story_hash).tier, 1)
        self.assertEqual(
            hot_sites(learned_profile(self.key(user)).profile_id, [other.pk, cold.pk]), {other.pk}
        )

        # apps/relevance/test_interests.py: with its only interest paused, nothing is asked about.
        self.assertEqual(self.edit(user, "pause", interest_id=interest["id"])["code"], 1)
        self.open_list(user, other, cold)
        self.assertEqual(self.queued(), {})


class Test_RelevanceMatchWeights(InterestsMixin, TestCase):
    first_ids = WEIGHT_IDS

    def matched_site(self):
        """The solo Premium Archive account's site, its stories lifted by the site's habits to a score of 0.2, with a
        learned More interest of strength 3 in harbors and a Less interest of strength 1 in crime set by hand, and
        its stories asked about once."""
        user, site = self.solo["archive"]
        self.learned_affinity(user, site, 1, 0.2)
        self.harbor = self.learned_interest(self.key(user), "Harbors", "harbor", direction=1, strength=3)
        self.crime = self.added(user, "crime", direction="less", strength=1)
        self.titled = {
            title: self.story(site, title, days_ago=1 + place / 10)
            for place, title in enumerate(("Harbor news", "Crime report", "Quiet day", "Harbor crime"))
        }
        self.unread(user)
        self.assertEqual(
            set(self.tiers_of(self.pages(user, site)).values()),
            {1},
            "every story sits where its site puts it",
        )
        self.assertEqual(set(self.queued()), set(self.titled))
        with self.asking({"harbor": ("harbor",), "crime": ("crime",)}):
            self.assertEqual(self.run_matchings(), 4)
        return user, site

    def test_a_match_and_a_miss_move_a_story_as_the_weights_say_and_why_names_the_interest(self):
        user, site = self.matched_site()

        self.assertEqual(
            self.tiers_of(self.pages(user, site)),
            {"Harbor news": 2, "Crime report": -1, "Quiet day": 0, "Harbor crime": 1},
        )
        harbor = self.relevance(user, "why", method="get", story_hash=self.titled["Harbor news"].story_hash)
        self.assertEqual(
            [
                (reason["kind"], reason.get("label"), reason.get("direction"), reason.get("decided"))
                for reason in harbor["reasons"]
            ],
            [("interest", "Harbors", 1, True)],
        )
        crime = self.relevance(user, "why", method="get", story_hash=self.titled["Crime report"].story_hash)
        self.assertEqual(
            [(reason["kind"], reason.get("label"), reason.get("direction")) for reason in crime["reasons"]],
            [("interest", "crime", -1)],
        )
        quiet = self.relevance(user, "why", method="get", story_hash=self.titled["Quiet day"].story_hash)
        self.assertEqual(quiet["reasons"], [{"kind": "nothing", "cause": "no_interest_match"}])

    def test_an_edited_description_lets_its_answers_go_and_a_direction_or_strength_reuses_them(self):
        user, site = self.matched_site()

        edited = self.edit(user, "edit", interest_id=self.harbor.interest_id, description="ports")
        self.assertEqual(edited["code"], 1, edited)
        self.assertEqual(self.tiers_of(self.pages(user, site))["Harbor news"], 0)
        self.assertEqual(set(self.queued()), set(self.titled))
        with self.asking({"ports": ("harbor",), "crime": ("crime",)}) as api:
            self.run_matchings()
        self.assertEqual(len(api.requests), 1)

        flipped = self.edit(user, "edit", interest_id=self.crime["id"], direction="more")
        self.assertEqual(flipped["code"], 1, flipped)
        with self.asking({"ports": ("harbor",), "crime": ("crime",)}) as api:
            tiers = self.tiers_of(self.pages(user, site))
            self.run_matchings()
        self.assertEqual(api.requests, [])
        self.assertEqual(self.queued(), {})
        self.assertEqual(tiers["Crime report"], 1)
        self.assertEqual(tiers["Harbor crime"], 2)

    def test_an_interest_added_later_is_asked_about_alone_and_the_answers_kept_before_stay(self):
        user, site = self.matched_site()
        before = learned_profile(self.key(user))

        self.added(user, "storms", direction="more", strength=1)
        self.tiers_of(self.pages(user, site))
        # apps/relevance/test_interests.py: asked again about harbors, the stand-in would answer no for every story.
        with self.asking({"harbor": (), "crime": ("crime",), "storms": ("quiet",)}) as api:
            self.assertEqual(self.run_matchings(), 3)
        self.assertEqual(api.asked(), [["Crime report", "Harbor crime", "Quiet day"]])
        self.assertEqual(
            {
                question["instructions"].rsplit(": ", 1)[1]
                for question in api.requests[0]["questions"].values()
            },
            {"storms?"},
        )
        harbor_crime = self.titled["Harbor crime"].story_hash
        kept = read_verdicts(learned_profile(self.key(user)), [harbor_crime])[harbor_crime]
        self.assertEqual(kept[before.interests[0].token], 1)
        self.assertEqual(
            {title: tier for title, tier in self.tiers_of(self.pages(user, site)).items()},
            {"Harbor news": 2, "Crime report": -1, "Quiet day": 1, "Harbor crime": 1},
        )

    def test_a_reset_forgets_the_interests_and_what_matching_kept_for_them(self):
        user, site = self.matched_site()
        profile_id = learned_profile(self.key(user)).profile_id
        self.assertTrue(self.relevance_redis.exists(verdicts_key(profile_id, site.pk)))

        reset = self.relevance(user, "reset", scope=SCOPE_PERSONAL, confirm="reset")
        self.assertEqual(reset["code"], 1, reset)

        self.assertEqual(self.interests_of(user)["interests"], [])
        self.assertEqual(learned_profile(self.key(user)).profile_id, None)
        self.assertEqual(
            self.relevance_redis.exists(verdicts_key(profile_id, site.pk), "RLVh:%s" % profile_id), 0
        )


class Test_RelevanceMatchingCredits(InterestsMixin, TestCase):
    first_ids = CREDIT_IDS

    def test_a_teammates_matching_spends_the_owners_credits_at_the_flat_price_and_learning_spends_none(self):
        self.chat_configured.return_value = True
        garden = [self.story(self.hers, title) for title in ("Garden show", "Garden tour", "Weeds")]
        self.added(self.rosa, "gardens")
        self.unread(self.owner, self.rosa, self.tomas)
        self.open_list(self.rosa, self.hers)
        with self.asking({"gardens": ("garden",)}):
            self.assertEqual(self.run_matchings(), 3)
        three = self.spent_on(3)
        self.assertEqual(self.ledger(self.owner), (three, three, {"relevance_matching": three}))
        self.assertEqual(self.ledger(self.rosa), (0, 0, {}))

        self.story(self.harbor, "Ferry delays")
        self.added(self.tomas, "ferries", scope="team")
        self.open_list(self.tomas, self.harbor)
        with self.asking({"ferries": ("ferry",)}):
            self.assertEqual(self.run_matchings(), 1)
        four = self.spent_on(4)
        self.assertEqual(self.ledger(self.owner), (four, four, {"relevance_matching": four}))
        # apps/relevance/test_interests.py: the credits screen shows what matching took apart from classifiers', the
        # team's on the owner's credits, as the owner and every teammate see them.
        for user in (self.owner, self.rosa):
            self.assertEqual(
                self.credits_figures(user),
                {
                    "used": self.in_credits(four),
                    "x_used": 0.0,
                    "ai_used": self.in_credits(four),
                    "classifier_used": 0.0,
                    "relevance_used": self.in_credits(four),
                },
                user.username,
            )

        for story in garden:
            self.pressed(self.rosa, story, 1)
        self.rebuild(self.rosa)
        with self.chat_model(
            {
                "label": "Gardens",
                "description": "gardens and gardening",
                "direction": "more",
                "strength": 2,
                "evidence": ["Garden show"],
            }
        ):
            self.assertEqual(self.learn(), interests.LEARNED)
        self.assertEqual(self.ledger(self.owner), (four, four, {"relevance_matching": four}))
        self.assertEqual(self.ledger(self.rosa), (0, 0, {}))
        self.assertEqual(len(self.recorded_costs(interests.FEATURE)), 1)

    def test_the_credits_screen_tells_matching_apart_and_leaves_it_out_only_when_it_took_nothing(self):
        user, site = self.solo["archive"]
        premium, _ = self.solo["premium"]
        Profile.objects.filter(user=user).update(is_usage_billing=True, stripe_id="cus_relevance")
        stories = [self.story(site, "Harbor %d" % place, days_ago=1 + place / 10) for place in range(3)]
        self.added(user, "harbor")
        key = self.key(user)
        with self.asking({"harbor": ("harbor",)}):
            outcome = matching.match_stories(key, learned_profile(key), self.formatted(stories))
        self.assertEqual(outcome["asked"], 3)
        for account in (user, premium):
            spend_credits(account.pk, 2)
        self.assertEqual(
            ai_credits.spend_x(user.pk, site.pk, posts=1), ai_credits.x_charge_microdollars(posts=1)
        )

        classified, matched = 2 * ai_credits.MICRODOLLARS_PER_CREDIT, self.spent_on(3)
        x = ai_credits.x_charge_microdollars(posts=1)
        figures = self.credits_figures(user)
        self.assertEqual(
            figures,
            {
                "used": self.in_credits(classified + x + matched),
                "x_used": self.in_credits(x),
                "ai_used": self.in_credits(classified + matched),
                "classifier_used": self.in_credits(classified),
                "relevance_used": self.in_credits(matched),
            },
        )
        self.assertEqual(
            round(figures["classifier_used"] + figures["relevance_used"] + figures["x_used"], 2),
            figures["used"],
        )
        # apps/relevance/test_interests.py: an account without Sort by relevance whose matching took nothing this
        # month gets no figure for it, so no client shows it a row, and its classifiers' credits are the month's.
        self.assertEqual(
            self.credits_figures(premium),
            {
                "used": self.in_credits(classified),
                "x_used": 0.0,
                "ai_used": self.in_credits(classified),
                "classifier_used": self.in_credits(classified),
                "relevance_used": None,
            },
        )
        # apps/relevance/test_interests.py: one that leaves Premium Archive after its matching spent keeps what
        # matching took this month in a figure of its own, so the month's three parts still add up to it.
        Profile.objects.filter(user=user).update(**PLANS["premium"])
        moved = self.credits_figures(user)
        self.assertEqual(moved, figures)
        self.assertEqual(
            round(moved["classifier_used"] + moved["relevance_used"] + moved["x_used"], 2), moved["used"]
        )

    def test_the_credits_screen_shows_the_month_before_or_after_requests_settling_meanwhile_never_a_mix(self):
        user, site = self.solo["archive"]
        Profile.objects.filter(user=user).update(is_usage_billing=True, stripe_id="cus_relevance")
        spend_credits(user.pk, 2)
        month = DEC_10.strftime("%Y-%m")
        figures_kept_in = {
            ai_credits._month_key(user.pk, month),
            ai_credits._x_month_key(user.pk, month),
            ai_credits._included_only_key(user.pk, month),
        }
        connect = ai_credits._redis
        settled = []

        def settle():
            # apps/relevance/test_interests.py: a matching request and an X feed's posts settle what they spent.
            if not settled:
                settled.append(True)
                ai_credits.spend(user.pk, matching.FEATURE, story_count=2)
                ai_credits.spend_x(user.pk, site.pk, posts=1)

        class SettlingMeanwhile:
            """Redis as it is, except that requests settle the moment the month's figures start to be read: as a
            pipeline is opened, or just after the first of them is read on its own."""

            def __init__(self, r):
                self.r = r

            def __getattr__(self, name):
                return getattr(self.r, name)

            def pipeline(self, *args, **kwargs):
                settle()
                return self.r.pipeline(*args, **kwargs)

            def get(self, name):
                return self.read(name, self.r.get(name))

            def hgetall(self, name):
                return self.read(name, self.r.hgetall(name))

            def read(self, name, value):
                if name in figures_kept_in:
                    settle()
                return value

        self.patch(ai_credits, "_redis", side_effect=lambda: SettlingMeanwhile(connect()))
        figures = self.credits_figures(user)
        self.assertEqual(settled, [True])
        classified, matched = 2 * ai_credits.MICRODOLLARS_PER_CREDIT, self.spent_on(2)
        before = {
            "used": self.in_credits(classified),
            "x_used": 0.0,
            "ai_used": self.in_credits(classified),
            "classifier_used": self.in_credits(classified),
            "relevance_used": 0.0,
        }
        x = ai_credits.x_charge_microdollars(posts=1)
        after = {
            "used": self.in_credits(classified + x + matched),
            "x_used": self.in_credits(x),
            "ai_used": self.in_credits(classified + matched),
            "classifier_used": self.in_credits(classified),
            "relevance_used": self.in_credits(matched),
        }
        self.assertIn(figures, [before, after])

    def test_matching_spends_a_flat_price_for_each_story_asked_however_its_requests_divide_them(self):
        user, site = self.solo["archive"]
        self.added(user, "harbor")
        key = self.key(user)
        runs = (("one", 1, [1]), ("a full batch", 20, [20]), ("a batch and a part", 23, [20, 3]))
        asked = 0
        for name, count, requests in runs:
            stories = [
                self.story(site, "%s %02d" % (name, number), days_ago=1 + number / 100)
                for number in range(count)
            ]
            with self.subTest(run=name), self.asking({"harbor": ("harbor",)}) as api:
                outcome = matching.match_stories(key, learned_profile(key), self.formatted(stories))
                asked += count
                self.assertEqual(
                    (outcome["asked"], [len(titles) for titles in api.asked()]), (count, requests)
                )
                spent = self.spent_on(asked)
                self.assertEqual(self.ledger(user), (spent, spent, {"relevance_matching": spent}))

        # apps/relevance/test_interests.py: the learned screen says it in credits, and the rate every client's rate
        # card shows turns them back into the stories asked.
        with self.asking():
            answer = self.interests_of(user)["matching"]
        stories_per_credit = Profile.objects.get(user=user).credits_payloads()["usage_credits"]["prices"][
            "relevance_stories_per_credit"
        ]
        self.assertEqual(
            answer,
            {
                "resting": False,
                "reason": None,
                "until": None,
                "used": {"relevance_matching": round(asked / stories_per_credit, 2)},
                "available": True,
            },
        )
        self.spend_month(user, ai_credits.included_only_line(Profile.objects.get(user=user)))
        with self.asking():
            resting = self.interests_of(user)["matching"]
        self.assertEqual(
            (resting["resting"], resting["reason"], resting["until"], resting["used"]),
            (True, "credits", "2027-01-01", answer["used"]),
        )

    def test_a_request_is_made_only_when_its_stories_fit_below_the_line_and_one_that_fits_exactly_is(self):
        user, site = self.solo["archive"]
        stories = [self.story(site, "Harbor %d" % place, days_ago=1 + place / 10) for place in range(3)]
        self.added(user, "harbor")
        key = self.key(user)
        # apps/relevance/test_interests.py: the line is where every client's rate card says matching pauses, its
        # percent of the credits the plan includes.
        credits = Profile.objects.get(user=user).credits_payloads()["usage_credits"]
        line = int(
            credits["included"]
            * ai_credits.MICRODOLLARS_PER_CREDIT
            * credits["prices"]["relevance_included_percent"]
            // 100
        )
        for room, asked in ((self.spent_on(3) - 1, 0), (self.spent_on(3), 3)):
            with self.subTest(room=room):
                self.spend_month(user, line - room)
                with self.asking({"harbor": ("harbor",)}) as api:
                    outcome = matching.match_stories(key, learned_profile(key), self.formatted(stories))
                self.assertEqual(
                    (outcome["asked"], outcome["resting"], len(api.requests)),
                    (asked, None, 1) if asked else (0, matching.RESTING_CREDITS, 0),
                )
        self.assertEqual(self.ledger(user)[0], line)

    def test_two_requests_reserved_at_the_same_moment_count_each_other(self):
        user, site = self.solo["archive"]
        first = [self.story(site, "Harbor %d" % place, days_ago=1 + place / 10) for place in range(2)]
        second = self.story(site, "Harbor later", days_ago=2)
        self.added(user, "harbor")
        key = self.key(user)
        line = ai_credits.included_only_line(Profile.objects.get(user=user))
        self.spend_month(user, line - self.spent_on(2))
        meanwhile = []

        def another_run(number):
            # apps/relevance/test_interests.py: while the first request is out, its stories reserved and not spent yet,
            # another run asks about another story on the same credits.
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = matching.match_stories(key, learned_profile(key), self.formatted([second]))

        with self.asking({"harbor": ("harbor",)}, meanwhile=another_run) as api:
            outcome = matching.match_stories(key, learned_profile(key), self.formatted(first))
        self.assertEqual(outcome["asked"], 2)
        self.assertEqual(
            (meanwhile[0]["asked"], meanwhile[0]["resting"], len(api.requests)),
            (0, matching.RESTING_CREDITS, 1),
        )
        self.assertEqual(self.ledger(user)[0], line)

    def test_matching_rests_at_the_line_and_on_a_plan_without_credits_while_learning_carries_on(self):
        self.chat_configured.return_value = True
        user, site = self.solo["archive"]
        stories = [
            self.story(site, title, days_ago=1 + place / 10) for place, title in enumerate(("A", "B", "C"))
        ]
        self.added(user, "harbor")
        line = ai_credits.included_only_line(Profile.objects.get(user=user))
        self.spend_month(user, line)
        self.unread(user)
        before = self.tiers_of(self.pages(user, site))
        with self.asking({"harbor": ("a",)}) as api:
            self.assertEqual(self.run_matchings(), 0)
        self.assertEqual(api.requests, [])
        self.assertEqual(self.tiers_of(self.pages(user, site)), before)
        self.assertEqual(
            self.interests_of(user)["matching"],
            {
                "resting": True,
                "reason": "credits",
                "until": "2027-01-01",
                "used": {"relevance_matching": 0},
                "available": False,
            },
        )
        # apps/relevance/test_interests.py: with every credit of the month used, learning asks all the same, and
        # spends nothing.
        included = (
            ai_credits.monthly_credits(Profile.objects.get(user=user)) * ai_credits.MICRODOLLARS_PER_CREDIT
        )
        self.spend_month(user, included)
        for story in stories:
            self.pressed(user, story, 1)
        self.rebuild(user)
        with self.chat_model() as client:
            self.assertEqual(self.learn(), interests.LEARNED)
        self.assertEqual(client.return_value.messages.create.call_count, 1)
        self.assertEqual(self.ledger(user), (included, 0, {}))
        self.assertEqual(len(self.recorded_costs(interests.FEATURE)), 1)

        self.spend_month(user, line - 10_000)
        with patch.object(ai_credits, "MONTHLY_CREDITS_ARCHIVE", 0):
            self.assertEqual(self.interests_of(user)["matching"]["reason"], "plan")
            self.open_list(user, site)
            with self.asking({"harbor": ("a",)}) as api:
                self.assertEqual(self.run_matchings(), 0)
        self.assertEqual(api.requests, [])

    def test_no_request_reaches_credits_past_the_plan_and_none_is_charged_with_usage_billing_on(self):
        from apps.profile.tasks import ChargeAICreditOverage

        charges = self.patch(ChargeAICreditOverage, "delay")
        user, site = self.solo["archive"]
        Profile.objects.filter(user=user).update(is_usage_billing=True, stripe_id="cus_relevance")
        self.story(site, "Harbor news")
        self.added(user, "harbor")
        line = ai_credits.included_only_line(Profile.objects.get(user=user))
        included = (
            ai_credits.monthly_credits(Profile.objects.get(user=user)) * ai_credits.MICRODOLLARS_PER_CREDIT
        )
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        month = ai_credits._month_key(user.pk, DEC_10.strftime("%Y-%m"))
        overage = ai_credits._overage_key(user.pk, DEC_10.strftime("%Y-%m"))
        self.unread(user)

        for used in (line - 5, included + 1000):
            with self.subTest(used=used):
                self.spend_month(user, used)
                self.open_list(user, site)
                with self.asking({"harbor": ("harbor",)}) as api:
                    self.run_matchings()
                self.assertEqual(api.requests, [])
                self.assertEqual(int(r.get(month)), used)

        self.spend_month(user, 0)
        self.open_list(user, site)
        with self.asking({"harbor": ("harbor",)}) as api:
            self.assertEqual(self.run_matchings(), 1)
        self.assertEqual(len(api.requests), 1)
        self.assertEqual(int(r.get(month)), self.spent_on(1))
        self.assertIsNone(r.get(overage))
        self.assertEqual(charges.call_count, 0)

    def test_classifiers_spending_past_the_plan_while_matching_asks_are_charged_and_matching_never_is(self):
        from apps.analyzer.test_ai_credits import FakeStripeInvoices
        from apps.profile.tasks import ChargeAICreditOverage, EmailAICreditsPaused

        queued = [self.patch(task, "delay") for task in (ChargeAICreditOverage, EmailAICreditsPaused)]
        user, site = self.solo["archive"]
        Profile.objects.filter(user=user).update(is_usage_billing=True, stripe_id="cus_relevance")
        self.story(site, "Harbor news")
        self.added(user, "harbor")
        profile = Profile.objects.get(user=user)
        included = ai_credits.monthly_credits(profile) * ai_credits.MICRODOLLARS_PER_CREDIT
        self.spend_month(user, included // 2)
        self.unread(user)
        self.open_list(user, site)

        def classifiers_spend(number):
            # apps/relevance/test_interests.py: with the request out, its credits reserved, classifiers spend 2
            # credits past the plan, reading stories at their flat price.
            story_micro = ai_credits.STORY_MICRODOLLARS["story_classification"]
            ai_credits.spend(
                user.pk, "story_classification", story_count=(included // 2 + 20_000) // story_micro
            )

        with self.asking({"harbor": ("harbor",)}, meanwhile=classifiers_spend):
            self.assertEqual(self.run_matchings(), 1)

        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        month = DEC_10.strftime("%Y-%m")
        self.assertEqual(int(r.get(ai_credits._month_key(user.pk, month))), included + 20_000)
        spent = r.hgetall(ai_credits._included_only_key(user.pk, month))
        self.assertEqual(
            (int(spent["relevance_matching"]), int(spent["past_included"])),
            (self.spent_on(1), self.spent_on(1)),
        )
        # apps/relevance/test_interests.py: matching's spending the month didn't take is none of the month's credits
        # on the credits screen, every one of which classifiers took.
        self.assertEqual(
            self.credits_figures(user),
            {
                "used": self.in_credits(included + 20_000),
                "x_used": 0.0,
                "ai_used": self.in_credits(included + 20_000),
                "classifier_used": self.in_credits(included + 20_000),
                "relevance_used": 0.0,
            },
        )
        self.assertEqual(ai_credits.unbilled_millicents(profile), 2000)
        with FakeStripeInvoices().installed():
            self.assertEqual(ai_credits.charge_unbilled(profile, minimum_millicents=1), 2000)
        self.assertEqual([task.call_count for task in queued], [0, 0])

    def test_matching_holds_its_reservation_until_its_spending_is_counted(self):
        user, site = self.solo["archive"]
        self.story(site, "Harbor news")
        self.added(user, "harbor")
        line = ai_credits.included_only_line(Profile.objects.get(user=user))
        counted = ai_credits.spend
        meanwhile = []

        def spending(user_id, feature, **kwargs):
            # apps/relevance/test_interests.py: another request asking for what is left below the line, at the moment
            # matching's spending is about to be counted.
            if feature == matching.FEATURE:
                hold = ai_credits.reserve_included_only(
                    Profile.objects.get(user_id=user_id).credits_profile, line
                )
                meanwhile.append(hold)
                ai_credits.release_included_only(hold)
            return counted(user_id, feature, **kwargs)

        self.patch(ai_credits, "spend", side_effect=spending)
        self.unread(user)
        self.open_list(user, site)
        with self.asking({"harbor": ("harbor",)}):
            self.assertEqual(self.run_matchings(), 1)
        self.assertEqual(meanwhile, [None])
        self.assertEqual(self.ledger(user)[0], self.spent_on(1))

    def test_a_batch_the_credits_refuse_takes_none_of_the_days_stories(self):
        user, site = self.solo["archive"]
        self.story(site, "Harbor news")
        self.added(user, "harbor")
        self.spend_month(user, ai_credits.included_only_line(Profile.objects.get(user=user)))
        self.unread(user)
        self.open_list(user, site)
        with self.asking({"harbor": ("harbor",)}) as api:
            self.assertEqual(self.run_matchings(), 0)
        self.assertEqual(api.requests, [])
        profile_id = learned_profile(self.key(user)).profile_id
        today = datetime.datetime.utcnow().date()
        days = [(today - datetime.timedelta(days=days)).strftime("%Y%m%d") for days in (-1, 0, 1)]
        self.assertEqual(
            [self.relevance_redis.get(stories_asked_key(profile_id, day)) for day in days], [None] * 3
        )

    def test_the_days_last_story_is_asked_about_when_the_credits_cover_it_though_not_a_whole_batch(self):
        user, site = self.solo["archive"]
        for place in range(3):
            self.story(site, "Harbor %d" % place, days_ago=1 + place / 10)
        self.added(user, "harbor")
        self.unread(user)
        learned = learned_profile(self.key(user))
        # apps/relevance/test_interests.py: what is left below the line covers one story, not all three, and one
        # story is left of the day, whichever UTC day the run falls on.
        self.spend_month(
            user, ai_credits.included_only_line(Profile.objects.get(user=user)) - self.spent_on(1)
        )
        today = datetime.datetime.utcnow().date()
        days = [
            stories_asked_key(learned.profile_id, (today + datetime.timedelta(days=days)).strftime("%Y%m%d"))
            for days in (-1, 0, 1)
        ]
        for day in days:
            self.relevance_redis.set(day, matching.STORIES_ASKED_PER_DAY - 1)
            self.addCleanup(self.relevance_redis.delete, day)
        self.open_list(user, site)

        with self.asking({"harbor": ("harbor",)}) as api:
            self.assertEqual(self.run_matchings(), 1)
        self.assertEqual([len(titles) for titles in api.asked()], [1])
        self.assertEqual(
            sorted(int(self.relevance_redis.get(day)) for day in days),
            [matching.STORIES_ASKED_PER_DAY - 1] * 2 + [matching.STORIES_ASKED_PER_DAY],
        )


class Test_RelevanceMatchingFailures(InterestsMixin, TestCase):
    first_ids = FAILURE_IDS

    def answered(self, user, stories):
        """{story title: what was kept for it}: "1" or "0" once answered, "?" for a claim still held, None for none."""
        learned = learned_profile(self.key(user))
        token = learned.interests[0].token
        values = {}
        for story in stories:
            value = self.relevance_redis.hget(
                verdicts_key(learned.profile_id, story.story_feed_id), "%s:%s" % (token, story.story_hash)
            )
            values[story.story_title] = value[0] if value else None
        return values

    def test_a_failed_or_partial_answer_leaves_its_stories_unasked_and_asks_them_again(self):
        user, site = self.solo["archive"]
        stories = [self.story(site, "Story %02d" % number, days_ago=1 + number / 100) for number in range(25)]
        self.added(user, "harbor")
        self.unread(user)
        self.open_list(user, site)
        self.assertEqual(len(self.queued()), 25)

        with self.asking({"harbor": ("1",)}, drop_answers=True):
            self.assertEqual(self.run_matchings(), 0)
        self.assertEqual(set(self.answered(user, stories).values()), {None})

        self.open_list(user, site)
        with self.asking({"harbor": ("1",)}, failing={"Story 07"}) as api:
            answered = self.run_matchings()
        failed = next(titles for titles in api.asked() if "Story 07" in titles)
        kept = self.answered(user, stories)
        self.assertEqual(answered, 25 - len(failed))
        self.assertEqual({title for title, value in kept.items() if value is None}, set(failed))
        self.assertEqual(set(kept[title] for title in kept if title not in failed), {"1", "0"})

        self.open_list(user, site)
        self.assertEqual(set(self.queued()), set(failed))
        with self.asking({"harbor": ("1",)}) as api:
            self.assertEqual(self.run_matchings(), len(failed))
        self.assertEqual(sorted(title for titles in api.asked() for title in titles), sorted(failed))

    def test_an_answer_arriving_after_its_claim_is_gone_or_taken_over_is_dropped(self):
        user, site = self.solo["archive"]
        stories = [
            self.story(site, title, days_ago=1 + place / 10) for place, title in enumerate(("Harbor a", "B"))
        ]
        self.added(user, "harbor")
        self.unread(user)
        learned = learned_profile(self.key(user))
        answers = verdicts_key(learned.profile_id, site.pk)
        token = learned.interests[0].token

        self.open_list(user, site)
        # apps/relevance/test_interests.py: the site's answers end while the request is out, as a reset or the end of
        # their lifetime does.
        with self.asking(
            {"harbor": ("harbor",)}, meanwhile=lambda number: self.relevance_redis.delete(answers)
        ):
            self.assertEqual(self.run_matchings(), 0)
        self.assertEqual(self.relevance_redis.exists(answers), 0)

        self.open_list(user, site)
        other = "?%d|another" % int(datetime.datetime.utcnow().timestamp())
        taken = "%s:%s" % (token, stories[1].story_hash)

        def taken_over(number):
            self.relevance_redis.hset(answers, taken, other)

        with self.asking({"harbor": ("harbor",)}, meanwhile=taken_over):
            self.assertEqual(self.run_matchings(), 1)
        self.assertEqual(self.answered(user, stories), {"Harbor a": "1", "B": "?"})
        self.assertEqual(self.relevance_redis.hget(answers, taken), other)
        self.assertGreater(self.relevance_redis.ttl(answers), 0)

    def test_a_batch_that_runs_out_of_time_leaves_the_batches_before_it_scored_and_their_list_told(self):
        from celery.exceptions import SoftTimeLimitExceeded

        user, site = self.solo["archive"]
        stories = [self.story(site, "Story %02d" % number, days_ago=1 + number / 100) for number in range(25)]
        self.added(user, "harbor")
        self.unread(user)
        snapshot = self.open_list(user, site)["relevance_snapshot"]

        def second_runs_out(number):
            if number == 2:
                raise SoftTimeLimitExceeded()

        with self.asking({"harbor": ("1",)}, meanwhile=second_runs_out) as api, patch.object(
            redis.Redis, "publish"
        ) as published:
            answered = self.run_matchings()
        self.assertEqual(
            [call.args for call in published.call_args_list if call.args[1].startswith("relevance:ranked:")],
            [(user.username, "relevance:ranked:%s" % snapshot)],
        )
        self.assertEqual(answered, 20)
        first = set(api.asked()[0])
        self.assertEqual(len(first), 20)
        key = self.key(user)
        for story in stories:
            with self.subTest(story=story.story_title):
                reasons = kept_score(key, site.pk, story.story_hash).reasons
                if story.story_title in first:
                    self.assertTrue(any(reason.startswith(("I:", "I0")) for reason in reasons), reasons)
                else:
                    self.assertIn("I?", reasons)
        self.assertEqual(
            {value for title, value in self.answered(user, stories).items() if title not in first}, {None}
        )


class Test_RelevanceInterestsCost(InterestsMixin, TestCase):
    first_ids = COST_IDS

    def test_a_profile_without_interests_asks_nothing_new_when_its_lists_open_or_it_is_rebuilt(self):
        user, site = self.solo["archive"]
        self.story(site, "Harbor news")
        self.unread(user)
        written = []
        execute_command = redis.Redis.execute_command
        pipeline_execute = redis.client.Pipeline.execute

        def command(connection_self, *args, **options):
            written.append([str(arg) for arg in args])
            return execute_command(connection_self, *args, **options)

        def pipeline(pipeline_self, *args, **kwargs):
            written.extend([[str(arg) for arg in arguments] for arguments, _ in pipeline_self.command_stack])
            return pipeline_execute(pipeline_self, *args, **kwargs)

        with patch.object(redis.Redis, "execute_command", command), patch.object(
            redis.client.Pipeline, "execute", pipeline
        ):
            self.open_list(user, site)
        self.assertEqual(
            [args for args in written if any(arg.startswith(("RLVh", "RLVt", "RLVz")) for arg in args)], []
        )
        self.assertEqual(self.matchings.call_count, 0)

        finds = []
        find = Collection.find

        def recording_find(collection, *args, **kwargs):
            if collection.name == "relevance_feedback":
                finds.append(sorted((args[0] if args else kwargs.get("filter")) or {}))
            return find(collection, *args, **kwargs)

        with patch.object(Collection, "find", recording_find):
            self.rebuild(user)
        # apps/relevance/test_interests.py: the builder reads the profile's presses by when they were made, and
        # nothing reads them by story for interests the profile doesn't have.
        self.assertTrue(finds)
        self.assertEqual([fields for fields in finds if "story_hash" in fields], [])
        self.assertEqual(self.learnings.call_count, 0)


class Test_RelevanceInterestsHandOver(InterestHelpers, HandOverMixin, OrderMixin, TestCase):
    """The hand over of apps/relevance/test_handover.py, its accounts in this file's own block and among the accounts
    using relevance under a key of their own."""

    first_ids = HANDOVER_IDS

    def setUp(self):
        super().setUp()
        self.set_up_interests()
        self.accounts_key = "%s:%s" % (models.RELEVANCE_ACCOUNTS_KEY, HANDOVER_IDS[0][1])
        self.patch(models, "RELEVANCE_ACCOUNTS_KEY", new=self.accounts_key)
        self.addCleanup(self.relevance_redis.delete, self.accounts_key)

    def delete_relevance(self):
        """What relevance keeps for these tests' accounts, then for apps/relevance/test_handover.py's block."""
        first = HANDOVER_IDS[0][1]
        MRelevanceProfile.objects(account_id__gte=first, account_id__lt=first + 100).delete()
        for document in (MRelevanceFeedback, MRelevanceSignal):
            document.objects(account_id__gte=first, account_id__lt=first + 100).delete()
            document.objects(user_id__gte=first, user_id__lt=first + 100).delete()
        super().delete_relevance()

    def test_a_hand_over_moves_the_teams_interests_who_set_them_and_what_matching_kept_for_them(self):
        added = self.added(self.rosa, "harbor fairs", scope="team")
        self.added(self.owner, "storms")
        self.unread(self.owner, self.marta, self.rosa, self.tomas)
        self.open_list(self.tomas, self.harbor)
        with self.asking({"harbor fairs": ("fair",)}):
            self.assertGreater(self.run_matchings(), 0)
        old = learned_profile(self.old)
        self.assertEqual(
            read_verdicts(old, [self.fair.story_hash])[self.fair.story_hash], {old.interests[0].token: 1}
        )

        self.hand_over_to_the_finish()
        self.finish()
        self.run_carries()

        self.assertEqual(self.stored(self.old), {})
        moved = learned_profile(self.new)
        self.assertEqual(moved.profile_id, old.profile_id)
        self.assertEqual([interest.interest_id for interest in moved.interests], [added["id"]])
        self.assertEqual(sorted(self.stored(self.key(self.owner))), ["storms"])
        self.assertEqual(
            read_verdicts(moved, [self.fair.story_hash]), {self.fair.story_hash: {old.interests[0].token: 1}}
        )
        self.assertEqual(hot_sites(moved.profile_id, [self.harbor.pk]), {self.harbor.pk})
        shown = self.interests_of(self.rosa, scope="team")["interests"]
        self.assertEqual([(i["label"], i["added_by_username"]) for i in shown], [("harbor fairs", "rosa")])
