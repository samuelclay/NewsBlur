"""Kept relevance scores never outlive the training they were computed from (apps/relevance/forgetting.py): saving,
changing or removing training through the trainer's endpoints, and an AI filter's verdict that lands after a story was
scored, forget the kept scores they can change and no others, a person's on their own sites and a team's on its
sites, and cost a free or Premium account nothing and an account that doesn't use relevance one lookup."""

import contextlib
import json as stdlib_json
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierPrompt
from apps.profile.models import Profile
from apps.relevance import forgetting
from apps.relevance.models import add_relevance_account, scored_sites_key, scores_key
from apps.relevance.scorer import HIGHLY_RELEVANT, NEUTRAL, NOT_RELEVANT
from apps.relevance.test_scorer import ScorerMixin
from apps.team.test_folder_callers import CITY_HALL
from utils import json_functions as json

# apps/relevance/test_forgetting.py: these tests' own blocks of account and site ids, one a class.
TRAINING_IDS = (("auth_user", 915100), ("feeds", 991005100))
TEAM_IDS = (("auth_user", 915200), ("feeds", 991005200))
VERDICT_IDS = (("auth_user", 915300), ("feeds", 991005300))
COST_IDS = (("auth_user", 915400), ("feeds", 991005400))


class ForgettingMixin(ScorerMixin):
    """apps/relevance/test_forgetting.py: the scorer tests' team and accounts (apps/relevance/test_scorer.py), trained
    through the trainer's own endpoints."""

    def setUp(self):
        super().setUp()
        self.relevance_accounts = set()

    def use_relevance(self, *accounts):
        """Count these accounts among those that use relevance, and again before each training request
        (classifier_post), since another run sharing this Redis may take test accounts out of RLVa meanwhile.
        """
        self.relevance_accounts.update(account.pk for account in accounts)
        for account_id in sorted(self.relevance_accounts):
            add_relevance_account(account_id)

    def classifier_post(self, user, path, **data):
        self.use_relevance()
        response = self.client_for(User.objects.get(pk=user.pk)).post("/classifier/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def train_on(self, user, feed, **data):
        trained = self.classifier_post(user, "save", feed_id=feed.pk, **data)
        self.assertEqual(trained["code"], 0, trained)
        return trained

    def kept_sites(self, key, *feeds):
        """{site title: whether the profile key keeps scores of it}."""
        return {
            feed.feed_title: bool(self.relevance_redis.exists(scores_key(key.account_id, key.scope, feed.pk)))
            for feed in feeds
        }


class Test_RelevanceTrainingForgets(ForgettingMixin, TestCase):
    first_ids = TRAINING_IDS

    def test_a_story_kept_by_an_author_the_person_likes_follows_the_author_being_hidden_and_liked_again(self):
        user, site = self.solo["archive"]
        other = self.site("other")
        self.follow(user, other)
        self.use_relevance(user)
        key = self.key(user)
        report = self.written(self.story(site, "Ferry report"), set__story_author_name="Ann Lee")
        elsewhere = self.story(other, "Elsewhere")

        self.train_on(user, site, like_author="Ann Lee")
        self.assertEqual(self.tiers(key, report, elsewhere)["Ferry report"], (HIGHLY_RELEVANT, ("T+author",)))
        self.assertIsNotNone(self.kept(key, site, report))

        # apps/relevance/test_scorer.py: hiding the author replaces the like, and the next ask scores it so.
        self.train_on(user, site, super_dislike_author="Ann Lee")
        self.assertEqual(self.kept_sites(key, site, other), {"own-archive": False, "other": True})
        self.assertEqual(self.tiers(key, report), {"Ferry report": (NOT_RELEVANT, ("H-author",))})

        self.train_on(user, site, like_author="Ann Lee")
        self.assertEqual(self.tiers(key, report), {"Ferry report": (HIGHLY_RELEVANT, ("T+author",))})

        # apps/relevance/test_forgetting.py: Manage Training's bulk save and removing a kind of training in bulk
        # forget the same way.
        self.use_relevance()
        response = self.client_for(User.objects.get(pk=user.pk)).post(
            "/classifier/save_all",
            stdlib_json.dumps({"classifiers": {str(site.pk): {"super_dislike_author": ["Ann Lee"]}}}),
            content_type="application/json",
        )
        self.assertEqual(json.decode(response.content)["code"], 0)
        self.assertEqual(self.tiers(key, report), {"Ferry report": (NOT_RELEVANT, ("H-author",))})
        self.use_relevance()
        deleted = self.client_for(User.objects.get(pk=user.pk)).post(
            "/profile/delete_classifiers", {"categories": ["author"]}
        )
        self.assertEqual(json.decode(deleted.content)["total_deleted"], 1)
        self.assertEqual(self.tiers(key, report), {"Ferry report": (NEUTRAL, ("N",))})

    def test_a_folder_rule_forgets_only_its_folders_sites_and_a_rule_for_all_sites_every_one(self):
        user = self.reader("forget-folders", "archive", premium_expire=self.now + self.days(30))
        near, far, farther = (self.site(name) for name in ("near", "far", "farther"))
        self.own_folders(user, [near.pk, {"Desk": [far.pk, farther.pk]}])
        self.use_relevance(user)
        key = self.key(user)
        stories = [self.story(feed, "Storm on %s" % feed.feed_title) for feed in (near, far, farther)]
        self.scores(key, *stories)
        self.assertEqual(
            self.kept_sites(key, near, far, farther), {"near": True, "far": True, "farther": True}
        )

        self.train_on(user, far, scope="folder", folder_name="Desk", dislike_title="Storm")
        self.assertEqual(
            self.kept_sites(key, near, far, farther), {"near": True, "far": False, "farther": False}
        )
        self.assertEqual(
            {title: tier for title, (tier, _) in self.tiers(key, *stories).items()},
            {"Storm on near": NEUTRAL, "Storm on far": NOT_RELEVANT, "Storm on farther": NOT_RELEVANT},
        )

        self.train_on(user, near, scope="global", like_title="Storm on")
        self.assertEqual(
            self.kept_sites(key, near, far, farther), {"near": False, "far": False, "farther": False}
        )
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(*key)))
        self.assertEqual(self.tiers(key, stories[0]), {"Storm on near": (HIGHLY_RELEVANT, ("T+title",))})


class Test_RelevanceTeamTrainingForgets(ForgettingMixin, TestCase):
    first_ids = TEAM_IDS

    def setUp(self):
        super().setUp()
        self.use_relevance(self.owner, self.rosa)
        self.team_key = self.key(self.owner, self.team_scope)
        self.owners, self.rosas = self.key(self.owner), self.key(self.rosa)
        self.regatta = self.story(self.harbor, "Regatta results")
        self.budget = self.story(self.city, "Council budget")
        self.garden = self.story(self.weather, "Council garden")
        self.column = self.story(self.hers, "Her column")
        self.scores(self.team_key, self.regatta, self.budget)
        self.scores(self.owners, self.garden)
        self.scores(self.rosas, self.column)

    def everything_kept(self):
        return {
            "team": self.kept_sites(self.team_key, self.harbor, self.city),
            "owner": self.kept_sites(self.owners, self.weather),
            "rosa": self.kept_sites(self.rosas, self.hers),
        }

    def test_training_for_all_sites_forgets_the_persons_own_scores_and_never_the_teams(self):
        self.train_on(self.owner, self.harbor, scope="global", like_title="Council")
        self.train_on(self.rosa, self.harbor, scope="global", like_title="Council")

        self.assertEqual(
            self.everything_kept(),
            {
                "team": {"harbor": True, "city": True},
                "owner": {"weather": False},
                "rosa": {"hers": False},
            },
        )
        self.assertEqual(self.tiers(self.team_key, self.budget), {"Council budget": (NEUTRAL, ("N",))})
        self.assertEqual(
            self.tiers(self.owners, self.garden), {"Council garden": (HIGHLY_RELEVANT, ("T+title",))}
        )

    def test_a_teammates_training_on_a_team_site_or_folder_forgets_the_teams_scores_there_and_nobodys_own(
        self,
    ):
        self.train_on(self.rosa, self.harbor, like_title="Regatta")
        self.assertEqual(
            self.everything_kept(),
            {
                "team": {"harbor": False, "city": True},
                "owner": {"weather": True},
                "rosa": {"hers": True},
            },
        )
        self.assertEqual(
            self.tiers(self.team_key, self.regatta), {"Regatta results": (HIGHLY_RELEVANT, ("T+title",))}
        )

        self.train_on(self.rosa, self.city, scope="folder", folder_name=CITY_HALL, dislike_title="budget")
        self.assertEqual(
            self.everything_kept(),
            {
                "team": {"harbor": True, "city": False},
                "owner": {"weather": True},
                "rosa": {"hers": True},
            },
        )
        self.assertEqual(
            self.tiers(self.team_key, self.budget), {"Council budget": (NOT_RELEVANT, ("T-title",))}
        )

    def test_an_ai_filter_removed_from_a_team_site_forgets_the_teams_scores_there(self):
        Profile.objects.filter(user=self.owner).update(is_usage_billing=True)
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, prompt="regattas", classifier_type="hidden"
        )
        MClassifierPrompt.set_cached_scores(
            self.owner.pk, str(prompt.pk), self.harbor.pk, {self.regatta.story_hash: -1}
        )
        self.relevance_redis.delete(scores_key(self.team_key.account_id, self.team_key.scope, self.harbor.pk))
        self.assertEqual(
            self.tiers(self.team_key, self.regatta), {"Regatta results": (NOT_RELEVANT, ("A-",))}
        )

        removed = self.classifier_post(
            self.rosa, "save_prompt", feed_id=self.harbor.pk, action="delete", prompt_id=str(prompt.pk)
        )
        self.assertEqual(removed["code"], 0)
        self.assertEqual(self.everything_kept()["team"], {"harbor": False, "city": True})
        self.assertEqual(self.tiers(self.team_key, self.regatta), {"Regatta results": (NEUTRAL, ("N",))})


class Test_RelevanceVerdictsForget(ForgettingMixin, TestCase):
    first_ids = VERDICT_IDS

    def test_an_ai_filters_verdict_that_lands_after_its_story_was_scored_counts_on_the_next_ask(self):
        user, site = self.solo["archive"]
        self.use_relevance(user)
        Profile.objects.filter(user=user).update(is_usage_billing=True)
        MClassifierPrompt.objects.create(
            user_id=user.pk, feed_id=site.pk, prompt="closures", classifier_type="hidden"
        )
        closure, other = self.story(site, "Pier closure"), self.story(site, "Pier party")
        key = self.key(user)
        self.assertEqual(
            self.tiers(key, closure, other),
            {"Pier closure": (NEUTRAL, ("N",)), "Pier party": (NEUTRAL, ("N",))},
        )

        # apps/relevance/test_forgetting.py: the fetch's classifying, which ran past the scoring of its stories.
        self.use_relevance()
        with patch(
            "apps.analyzer.models.classify_stories_with_ai",
            return_value={closure.story_hash: -1, other.story_hash: 0},
        ):
            MClassifierPrompt.classify_stories(user.pk, self.formatted(closure, other), feed_ids=[site.pk])

        self.assertIsNone(self.kept(key, site, closure))
        self.assertIsNotNone(self.kept(key, site, other))
        self.assertEqual(
            self.tiers(key, closure, other),
            {"Pier closure": (NOT_RELEVANT, ("A-",)), "Pier party": (NEUTRAL, ("N",))},
        )


class Test_RelevanceForgettingCost(ForgettingMixin, TestCase):
    first_ids = COST_IDS

    @contextlib.contextmanager
    def forgetting_asks(self):
        """[(SQL tables, Redis commands, Mongo calls)] of what each forgetting asked on its own while the block
        runs."""
        asks = []
        forget = forgetting.forget_trained_scores

        def recording(*args, **kwargs):
            with CaptureQueriesContext(
                connection
            ) as queries, self.redis_commands() as commands, self.mongo_calls() as calls:
                forgotten = forget(*args, **kwargs)
            asks.append(
                (
                    [query["sql"].split('FROM "')[1].split('"')[0] for query in queries.captured_queries],
                    commands,
                    calls,
                )
            )
            return forgotten

        with patch.object(forgetting, "forget_trained_scores", side_effect=recording):
            yield asks

    def trainings(self, user, site):
        """What each of the trainer's requests that save, change or remove training asked to forget."""
        client = self.client_for(User.objects.get(pk=user.pk))
        asked = {}
        requests = (
            ("site", "/classifier/save", dict(feed_id=site.pk, like_title="ferry")),
            (
                "prompt",
                "/classifier/save_prompt",
                dict(feed_id=site.pk, prompt="ferries", classifier_type="focus"),
            ),
            ("bulk", "/classifier/save_all", {"classifiers": {str(site.pk): {"like_author": ["Ann Lee"]}}}),
            ("remove", "/profile/delete_classifiers", {"categories": ["title"]}),
        )
        for name, path, data in requests:
            self.use_relevance()
            with self.forgetting_asks() as asks:
                if name == "bulk":
                    response = client.post(path, stdlib_json.dumps(data), content_type="application/json")
                else:
                    response = client.post(path, data)
            self.assertEqual(response.status_code, 200)
            asked[name] = asks
        prompt = MClassifierPrompt.objects.get(user_id=user.pk, prompt="ferries")
        self.use_relevance()
        with self.forgetting_asks() as asks:
            client.post(
                "/classifier/save_prompt", dict(feed_id=site.pk, action="delete", prompt_id=str(prompt.pk))
            )
        asked["prompt removed"] = asks
        return asked

    def test_training_costs_nothing_without_relevance_one_lookup_unused_and_a_fixed_few_commands_in_use(self):
        free, premium, archive, pro = (self.solo[plan] for plan in ("free", "premium", "archive", "pro"))
        nothing = ([], [], [])

        for plan, (user, site) in (("free", free), ("premium", premium)):
            with self.subTest(account=plan):
                asked = self.trainings(user, site)
                self.assertEqual(asked, {name: [nothing] for name in asked})

        user, site = archive
        lookup = ([], [["ZMSCORE", "RLVa", str(user.pk)]], [])
        asked = self.trainings(user, site)
        self.assertEqual(asked, {name: [lookup] for name in asked})

        # apps/relevance/test_forgetting.py: an account that uses relevance, with scores kept on three sites.
        user, site = pro
        others = [self.site("pro-%s" % number) for number in range(2)]
        for other in others:
            self.follow(user, other)
        self.use_relevance(user)
        key = self.key(user)
        self.scores(key, *[self.story(feed, "Kept") for feed in [site] + others])
        own_scores = scores_key(key.account_id, key.scope, site.pk)
        index = scored_sites_key(*key)
        using = ["ZMSCORE", "RLVa", str(user.pk)]
        site_forgotten = ([], [using, ["DEL", own_scores], ["SREM", index, str(site.pk)]], [])

        asked = self.trainings(user, site)
        self.assertEqual(asked["site"], [site_forgotten])
        self.assertEqual(asked["prompt"], [site_forgotten])
        self.assertEqual(asked["bulk"], [site_forgotten])
        # apps/relevance/test_forgetting.py: removing every rule of a kind forgets every site the profile keeps scores
        # of, two of them by now, with the same four commands however many there are. The request has no team
        # lookup at hand, so a Premium Pro account makes its seat lookup once it is known to use relevance.
        every = sorted(str(other.pk) for other in others)
        self.assertEqual(
            asked["remove"],
            [
                (
                    ["team_teammember"],
                    [
                        using,
                        ["SMEMBERS", index],
                        ["DEL"] + [scores_key(key.account_id, key.scope, feed_id) for feed_id in every],
                        ["SREM", index] + every,
                    ],
                    [],
                )
            ],
        )
        self.assertEqual(asked["prompt removed"], [site_forgotten])

    def test_an_ai_filters_verdicts_cost_an_account_without_relevance_nothing(self):
        user, site = self.solo["premium"]
        Profile.objects.filter(user=user).update(is_usage_billing=True)
        MClassifierPrompt.objects.create(
            user_id=user.pk, feed_id=site.pk, prompt="closures", classifier_type="hidden"
        )
        closure = self.story(site, "Pier closure")

        with patch("apps.analyzer.models.classify_stories_with_ai", return_value={closure.story_hash: -1}):
            with self.forgetting_asks() as asks:
                MClassifierPrompt.classify_stories(user.pk, self.formatted(closure), feed_ids=[site.pk])

        self.assertEqual(asks, [([], [], [])])
