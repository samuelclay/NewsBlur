"""Why a story is in its tier (apps/relevance/why.py, GET /relevance/why): the reasons that decided or moved the tier,
as data, the press before the training it overruled, the rule each training reason names, the nearest examples behind
a similarity and what an expired one kept, the site's habits only when they moved the story, why there is nothing to
go on, the team's ranking with who pressed and nothing of a folder hidden from the person, a site the person doesn't
read refused before its story is looked at, nothing kept or changed, and the same cost whatever the profile's size."""

import contextlib
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierAuthor, MClassifierPrompt, MClassifierTag
from apps.profile.models import Profile
from apps.relevance import builder
from apps.relevance.models import SCOPE_PERSONAL, scored_sites_key, scores_key
from apps.relevance.test_scorer import ScorerMixin
from apps.rss_feeds.models import MStory

# apps/relevance/test_why.py: each class's own block of account, site and team ids.
WHY_IDS = (("auth_user", 916000), ("feeds", 991006000), ("team_team", 916000))
SIMILAR_IDS = (("auth_user", 916100), ("feeds", 991006100), ("team_team", 916100))
TEAM_IDS = (("auth_user", 916200), ("feeds", 991006200), ("team_team", 916200))
TEAM_SIMILAR_IDS = (("auth_user", 916300), ("feeds", 991006300), ("team_team", 916300))
COST_IDS = (("auth_user", 916400), ("feeds", 991006400), ("team_team", 916400))
GATE_IDS = (("auth_user", 916500), ("feeds", 991006500), ("team_team", 916500))


class WhyMixin(ScorerMixin):
    """apps/relevance/test_why.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py) in an id block
    of each class's own, with the embeddings given by the tests (apps/relevance/test_builder.py)."""

    first_ids = WHY_IDS
    maxDiff = None

    def setUp(self):
        super().setUp()
        from apps.relevance.tasks import RankRelevanceList, StartRelevance

        # apps/relevance/test_why.py: what an opening of a list queues is recorded here and never reaches a broker.
        self.patch(RankRelevanceList, "apply_async")
        self.patch(StartRelevance, "apply_async")

    @contextlib.contextmanager
    def round_trips(self):
        """[[[command, args...], ...]] of each round trip to Redis while the block runs, one command sent alone or a
        pipeline's commands, without the trips that write only what every request writes about itself
        (apps/team/test_reading.py ReadingMixin.record)."""
        trips = []
        execute, execute_command = redis.client.Pipeline.execute, redis.Redis.execute_command

        def kept(commands):
            if not all(len(command) > 1 and command[1].startswith(("DB:", "ipr:")) for command in commands):
                trips.append(commands)

        def pipeline_execute(pipeline, *args, **kwargs):
            kept([[str(part) for part in arguments] for arguments, _ in pipeline.command_stack])
            return execute(pipeline, *args, **kwargs)

        def command(connection_self, *args, **options):
            kept([[str(part) for part in args]])
            return execute_command(connection_self, *args, **options)

        with patch.object(redis.client.Pipeline, "execute", pipeline_execute), patch.object(
            redis.Redis, "execute_command", command
        ):
            yield trips

    def why(self, user, story, client=None):
        story_hash = story if isinstance(story, str) else story.story_hash
        return self.relevance(user, "why", method="get", client=client, story_hash=story_hash)

    def reasons(self, answer):
        """The answer's reasons without the dates a press carries, which every reason that has one must carry."""
        self.assertEqual(answer["code"], 1, answer)
        reasons = []
        for reason in answer["reasons"]:
            reason = dict(reason)
            if reason["kind"] == "press":
                self.assertTrue(reason.pop("date").endswith("Z"))
            reasons.append(reason)
        return reasons

    def example(self, story, kind, title=None, expired=False, **fields):
        """A similar reason's example as the answer names it, its date as Mongo keeps it."""
        if "story_date" not in fields:
            fields["story_date"] = (
                MStory.objects.get(story_hash=story.story_hash).story_date.isoformat() + "Z"
            )
        return dict(
            story_hash=story.story_hash,
            story_feed_id=story.story_feed_id,
            story_title=title or story.story_title,
            story_permalink=fields.pop("story_permalink", story.story_permalink),
            story_date=fields.pop("story_date"),
            example=kind,
            expired=expired,
            **fields,
        )

    def training(self, trained, value, sign, scope="feed", regex=False, decided=True):
        return {
            "kind": "training",
            "trained": trained,
            "regex": regex,
            "value": value,
            "sign": sign,
            "scope": scope,
            "decided": decided,
        }


class Test_RelevanceWhy(WhyMixin, TestCase):
    def test_a_press_comes_before_the_training_it_overruled_and_training_names_the_rule_that_decided(self):
        user, site = self.solo["archive"]
        titles = (
            "Gala night",
            "Gossip rescue",
            "Gala dinner",
            "Gala gossip",
            "Ferry report",
            "Rainy day",
            "Pier",
        )
        stories = {title: self.story(site, title) for title in titles}
        self.written(stories["Ferry report"], set__story_author_name="Ann Lee")
        self.written(stories["Rainy day"], set__story_tags=["weather"])
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "gossip", -2)
        MClassifierAuthor.objects.create(
            user_id=user.pk, feed_id=site.pk, social_user_id=0, author="Ann Lee", score=1
        )
        MClassifierTag.objects.create(
            user_id=user.pk, feed_id=site.pk, social_user_id=0, tag="weather", score=-1
        )
        # apps/relevance/test_why.py: a hidden AI filter whose verdict the fetcher cached for one story.
        Profile.objects.filter(user=user).update(is_usage_billing=True)
        prompt = MClassifierPrompt.objects.create(
            user_id=user.pk, feed_id=site.pk, prompt="closures", classifier_type="hidden"
        )
        MClassifierPrompt.set_cached_scores(
            user.pk, str(prompt.pk), site.pk, {stories["Pier"].story_hash: -1}
        )
        self.pressed(user, stories["Gossip rescue"], 1)
        self.pressed(user, stories["Gala dinner"], -1)

        answers = {title: self.why(user, story) for title, story in stories.items()}

        press = {"kind": "press", "user_id": user.pk, "username": user.username, "decided": True}
        self.assertEqual(
            {title: (answer["tier"], self.reasons(answer)) for title, answer in answers.items()},
            {
                "Gala night": (2, [self.training("title", "gala", "like")]),
                # apps/relevance/test_why.py: the press decides, and the training it overruled follows it.
                "Gossip rescue": (
                    2,
                    [dict(press, value=1), self.training("title", "gossip", "hide", decided=False)],
                ),
                "Gala dinner": (
                    -2,
                    [dict(press, value=-1), self.training("title", "gala", "like", decided=False)],
                ),
                # apps/relevance/test_why.py: a Hide beats a like, and only the rule that hides it is named.
                "Gala gossip": (-2, [self.training("title", "gossip", "hide")]),
                "Ferry report": (2, [self.training("author", "Ann Lee", "like")]),
                "Rainy day": (-2, [self.training("tag", "weather", "dislike")]),
                "Pier": (-2, [self.training("ai_filter", "closures", "dislike", scope=None)]),
            },
        )
        self.assertEqual(answers["Gala night"]["ranked_by"], {"scope": SCOPE_PERSONAL, "team_name": None})
        self.assertEqual(set(answers["Gala night"]["feeds"]), {str(site.pk)})
        # apps/relevance/test_why.py: asking kept nothing.
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(user.pk, SCOPE_PERSONAL)))

    def test_a_malformed_hash_and_a_story_that_no_longer_exists_are_refused(self):
        user, site = self.solo["archive"]
        for story_hash, reason in (
            ("%s:abc123\n" % site.pk, "invalid"),
            ("not-a-hash", "invalid"),
            ("%s:abc123" % site.pk, "not_found"),
        ):
            with self.subTest(story_hash=story_hash):
                answer = self.why(user, story_hash)
                self.assertEqual((answer["code"], answer["reason"]), (-1, reason))
                self.assertTrue(answer["message"])


class Test_RelevanceWhySimilarity(WhyMixin, TestCase):
    first_ids = SIMILAR_IDS

    def test_similarity_names_the_nearest_examples_behind_it_and_one_whose_story_expired_still_draws(self):
        user, site = self.solo["archive"]
        unindexed = self.site("unindexed")
        self.own_folders(user, [site.pk, unindexed.pk])
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        # apps/relevance/test_why.py: four stories along direction 40, each a little further from it than the last,
        # two along 80 and two along 120, which the builder learns as three positive centroids, and a Less press
        # along 160, its one negative centroid.
        near = [
            self.embed(self.story(site, "Terminal %s" % number), 1.0, 0.1 * (number + 1), offset=40)
            for number in range(4)
        ]
        ferries = [
            self.embed(self.story(site, "Ferry %s" % number), 1.0, 0.1 * (number + 1), offset=80)
            for number in range(2)
        ]
        tides = [
            self.embed(self.story(site, "Tide %s" % number), 1.0, 0.1 * (number + 1), offset=120)
            for number in range(2)
        ]
        tabloid = self.embed(self.story(site, "Tabloid"), 1.0, offset=160)
        self.press_document(user, SCOPE_PERSONAL, user, near[0].story_hash, 1, story_title="Night shift")
        self.press_document(user, SCOPE_PERSONAL, user, tabloid.story_hash, -1, story_title="Tabloid")
        self.signal_document(user, SCOPE_PERSONAL, user, near[1].story_hash, kind="read")
        for story in near[2:] + ferries + tides:
            self.save(user, story)
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        probes = {
            "near": self.embed(self.story(site, "Probe near"), 1.0, offset=40),
            "ferry": self.embed(self.story(site, "Probe ferry"), 1.0, offset=80),
            "tabloid": self.embed(self.story(site, "Probe tabloid"), 1.0, offset=160),
            "waiting": self.story(site, "Probe waiting"),
            "pressed waiting": self.story(site, "Probe pressed waiting"),
            "unindexed": self.story(unindexed, "Probe unindexed"),
        }
        # apps/relevance/test_why.py: a press decides a story whose embedding isn't ready, which then says nothing
        # of the embedding.
        self.press_document(user, SCOPE_PERSONAL, user, probes["pressed waiting"].story_hash, -1)
        # apps/relevance/test_why.py: the pressed story has expired, its embedding still in the index, and one
        # saved story's embedding is no longer in the index, though its story is still there.
        MStory.objects(story_hash=near[0].story_hash).delete()
        del self.embeddings[ferries[1].story_hash]
        # apps/relevance/test_why.py: a score a list kept earlier, which asking must neither read nor change.
        kept = "-2|-0.9000|S-0|1"
        self.relevance_redis.hset(
            scores_key(user.pk, SCOPE_PERSONAL, site.pk), probes["near"].story_hash, kept
        )
        self.addCleanup(self.relevance_redis.delete, scores_key(user.pk, SCOPE_PERSONAL, site.pk))

        answers = {name: self.why(user, story) for name, story in probes.items()}

        self.assertEqual(
            {name: (answer["tier"], self.reasons(answer)) for name, answer in answers.items()},
            {
                # apps/relevance/test_why.py: the three nearest, the nearest first whatever each weighs, the pressed
                # story drawn from what its press kept, and the site's habits, which lift it too, not named, since
                # the story would be Highly relevant without them.
                "near": (
                    2,
                    [
                        {
                            "kind": "similar",
                            "sign": 1,
                            "decided": True,
                            "examples": [
                                self.example(
                                    near[0],
                                    "more",
                                    title="Night shift",
                                    expired=True,
                                    story_permalink=None,
                                    story_date=None,
                                ),
                                self.example(near[1], "read"),
                                self.example(near[2], "save"),
                            ],
                        }
                    ],
                ),
                # apps/relevance/test_why.py: an example the index lost comes after those it holds, of the same
                # centroid, rather than one of another centroid.
                "ferry": (
                    2,
                    [
                        {
                            "kind": "similar",
                            "sign": 1,
                            "decided": True,
                            "examples": [self.example(ferries[0], "save"), self.example(ferries[1], "save")],
                        }
                    ],
                ),
                "tabloid": (
                    -2,
                    [
                        {
                            "kind": "similar",
                            "sign": -1,
                            "decided": True,
                            "examples": [self.example(tabloid, "less")],
                        }
                    ],
                ),
                "waiting": (0, [{"kind": "waiting"}]),
                "pressed waiting": (
                    -2,
                    [
                        {
                            "kind": "press",
                            "value": -1,
                            "user_id": user.pk,
                            "username": user.username,
                            "decided": True,
                        }
                    ],
                ),
                "unindexed": (0, [{"kind": "nothing", "cause": "no_embedding"}]),
            },
        )
        self.assertEqual(
            self.relevance_redis.hget(
                scores_key(user.pk, SCOPE_PERSONAL, site.pk), probes["near"].story_hash
            ),
            kept,
        )
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(user.pk, SCOPE_PERSONAL)))

    def test_the_sites_habits_are_a_reason_only_when_they_move_the_story_and_nothing_to_go_on_says_why(self):
        user, site = self.solo["archive"]
        quiet = self.site("quiet")
        self.own_folders(user, [site.pk, quiet.pk])
        stories = [self.story(site, "Harbor %s" % number) for number in range(6)]
        plain = self.story(quiet, "Quiet one")

        # apps/relevance/test_why.py: a profile that has learned nothing yet.
        self.assertEqual(
            self.reasons(self.why(user, stories[0])), [{"kind": "nothing", "cause": "nothing_learned"}]
        )

        self.train_site(user, site, 1)
        self.mark_read(user, *stories[3:])
        self.signal_document(user, SCOPE_PERSONAL, user, stories[1].story_hash, kind="read")
        self.save(user, stories[2])
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)

        site_answer = self.why(user, stories[0])
        self.assertEqual(site_answer["tier"], 1)
        self.assertEqual(
            self.reasons(site_answer),
            [
                {
                    "kind": "site",
                    "decided": True,
                    "feed_id": site.pk,
                    "affinity": 0.397,
                    "direction": 1,
                    "stories": 6,
                    "read": 3,
                    "measured": True,
                    "long_reads": 1,
                    "saves": 1,
                    "shares": 0,
                    "trained": 1,
                }
            ],
        )
        # apps/relevance/test_why.py: a site with no habits, on a profile with nothing to compare stories with.
        self.assertEqual(self.reasons(self.why(user, plain)), [{"kind": "nothing", "cause": "no_habits"}])


class Test_RelevanceWhyTeam(WhyMixin, TestCase):
    first_ids = TEAM_IDS

    def test_why_on_a_team_site_is_the_teams_ranking_names_who_pressed_and_nothing_of_a_folder_hidden_from_them(
        self,
    ):
        # apps/relevance/test_why.py: tomas follows harbor himself too, and harbor is in Competitors as well, which
        # only marta sees beside the owner, whose training likes regatta stories.
        self.follow(self.tomas, self.harbor)
        self.add_sites(self.competitors, self.harbor)
        self.train_folder(self.owner, "Harbor Dispatch - Competitors", "regatta", 1)
        ferry = self.story(self.harbor, "Ferry news")
        regatta = self.story(self.harbor, "Regatta win")
        rival = self.story(self.rival, "Rival news")
        self.pressed(self.rosa, ferry, 1)

        pressed = {
            "kind": "press",
            "value": 1,
            "user_id": self.rosa.pk,
            "username": self.rosa.username,
            "decided": True,
        }
        team = {"scope": "team", "team_name": "Harbor Dispatch"}
        for person in (self.rosa, self.tomas, self.marta, self.owner):
            with self.subTest(person=person.username):
                answer = self.why(person, ferry)
                self.assertEqual((answer["tier"], self.reasons(answer)), (2, [pressed]))
                self.assertEqual(answer["ranked_by"], team)
        # apps/relevance/test_why.py: the rule on a folder rosa doesn't see is the team's, named for marta only.
        self.assertEqual(
            self.reasons(self.why(self.marta, regatta)), [self.training("title", "regatta", "like", "folder")]
        )
        self.assertEqual(
            self.reasons(self.why(self.rosa, regatta)), [self.training("title", None, "like", "folder")]
        )
        self.assertEqual(self.why(self.marta, rival)["ranked_by"], team)

        # apps/relevance/test_why.py: a story in a folder rosa doesn't see is refused as any story of a site she
        # doesn't read is, whether it exists or not, without its story being looked at.
        with self.mongo_calls() as calls:
            refused = [self.why(self.rosa, rival), self.why(self.rosa, "%s:000000" % self.rival.pk)]
        self.assertEqual(refused[0], refused[1])
        self.assertEqual((refused[0]["code"], refused[0]["reason"]), (-1, "not_readable"))
        self.assertNotIn(("stories", "find"), calls)
        hers = self.story(self.hers, "Her column")
        self.assertEqual(self.why(self.tomas, hers)["reason"], "not_readable")
        self.assertEqual(self.why(self.rosa, hers)["ranked_by"], {"scope": "personal", "team_name": None})


class Test_RelevanceWhyTeamSimilarity(WhyMixin, TestCase):
    first_ids = TEAM_SIMILAR_IDS

    def test_a_teams_nearest_examples_name_who_pressed_never_who_read_and_none_on_a_site_hidden_from_the_person(
        self,
    ):
        self.indexed(self.harbor, self.city, self.rival)
        self.recent_stories(self.harbor, 24, axis=0)
        # apps/relevance/test_why.py: three of the team's stories along direction 40, the nearest on Competitors,
        # which rosa doesn't see, and a story the owner read along 120: the team's two centroids.
        rival = self.embed(self.story(self.rival, "Rival pier"), 1.0, 0.05, offset=40)
        pier = self.embed(self.story(self.harbor, "Pier plans"), 1.0, 0.15, offset=40)
        council = self.embed(self.story(self.city, "Council pier"), 1.0, 0.25, offset=40)
        tide = self.embed(self.story(self.city, "Tide"), 1.0, 0.1, offset=120)
        team = self.key(self.owner, self.team_scope)
        self.press_document(self.owner, self.team_scope, self.marta, rival.story_hash, 1)
        self.press_document(self.owner, self.team_scope, self.marta, pier.story_hash, 1)
        self.signal_document(self.owner, self.team_scope, self.rosa, council.story_hash, kind="read")
        self.signal_document(self.owner, self.team_scope, self.owner, tide.story_hash, kind="read")
        self.start(self.owner, self.team_scope)
        self.assertEqual(builder.refresh_profile(team), builder.REBUILT)
        probe = self.embed(self.story(self.harbor, "Probe pier"), 1.0, offset=40)

        by_marta = dict(user_id=self.marta.pk, username=self.marta.username)
        named = {
            person.username: self.reasons(self.why(person, probe))[0]["examples"]
            for person in (self.rosa, self.marta)
        }

        self.assertEqual(
            named,
            {
                "rosa": [self.example(pier, "more", **by_marta), self.example(council, "read")],
                "marta": [
                    self.example(rival, "more", **by_marta),
                    self.example(pier, "more", **by_marta),
                    self.example(council, "read"),
                ],
            },
        )


class Test_RelevanceWhyCost(WhyMixin, TestCase):
    first_ids = COST_IDS

    def test_why_costs_the_same_whatever_the_profiles_size(self):
        small = self.solo["archive"]
        big_user = self.reader("big", "archive", premium_expire=self.now + self.days(30))
        big_site = self.site("big-own")
        self.own_folders(big_user, [big_site.pk])
        costs = {}
        # apps/relevance/test_why.py: the small profile learned from one more site, the big one from twenty more,
        # three long reads on each, every one an example with an embedding and every site a habit.
        for name, (user, site), more in (("small", small, 1), ("big", (big_user, big_site), 20)):
            others = [self.site("%s other %s" % (name, number)) for number in range(more)]
            self.own_folders(user, [site.pk] + [other.pk for other in others])
            self.indexed(site)
            self.recent_stories(site, 24, axis=0)
            for number, other in enumerate(others):
                for read in range(3):
                    story = self.embed(
                        self.story(other, "%s read %s %s" % (name, number, read)),
                        1.0,
                        0.1,
                        offset=60 + number,
                    )
                    self.signal_document(user, SCOPE_PERSONAL, user, story.story_hash, kind="read")
            saved = self.embed(self.story(site, "%s saved" % name), 1.0, 0.1, offset=40)
            self.save(user, saved)
            self.start(user)
            self.assertEqual(self.rebuild(user), builder.REBUILT)
            probe = self.embed(self.story(site, "%s probe" % name), 1.0, offset=40)
            client = self.client_for(User.objects.get(pk=user.pk))
            session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
            # apps/relevance/test_why.py: once, so this process holds the profile, as a server does after the first.
            self.assertEqual(self.why(user, probe, client=client)["code"], 1)
            self.asked = []
            with CaptureQueriesContext(
                connection
            ) as queries, self.mongo_calls() as calls, self.redis_commands() as commands:
                answer = self.why(user, probe, client=client)
            self.assertEqual(self.reasons(answer)[0]["examples"][0]["story_hash"], saved.story_hash)
            costs[name] = {
                "sql": [query["sql"].split(" FROM ")[1].split(" ")[0] for query in queries.captured_queries],
                "mongo": calls,
                # apps/relevance/test_why.py: by name, as the two profiles' keys differ.
                "redis": [command[0] for command in commands if session_key not in command],
                "embeddings": len(self.asked),
            }

        self.assertEqual(costs["small"], costs["big"])
        # apps/relevance/test_why.py: Premium Archive's monthly credits run natural language classifiers
        # (apps/analyzer/ai_credits.py), so the story's verdicts are read too: the account's prompts for its site and a
        # count of them (apps/reader/views.py get_prompt_scores_or_queue).
        self.assertEqual(
            costs["big"]["mongo"],
            [
                ("stories", "find"),
                ("prompt_classifier", "find"),
                ("prompt_classifier", "count_documents"),
                ("relevance_profile", "find"),
                ("relevance_feedback", "find"),
                ("relevance_profile", "find"),
                ("stories", "find"),
                ("relevance_feedback", "find"),
            ],
        )
        self.assertEqual(costs["big"]["embeddings"], 1)
        # apps/relevance/test_why.py: the account and its plan, the subscription holding the site, whether the site's
        # stories get embeddings, and the sites to draw; and besides the request's own Redis commands, one HGET of the
        # story's kept score, for the nudges presses made in lists (apps/relevance/why.py _pressed_similar).
        self.assertEqual(
            (costs["big"]["sql"], costs["big"]["redis"]),
            (
                ['"auth_user"', '"profile_profile"', '"reader_usersubscription"', '"feeds"', '"feeds"'],
                ["HGET"],
            ),
        )


class Test_RelevanceLearnedGate(WhyMixin, TestCase):
    first_ids = GATE_IDS

    def test_an_account_without_relevance_is_refused_before_anything_is_asked(self):
        for plan in ("free", "premium"):
            user, site = self.solo[plan]
            story = self.story(site, "Story %s" % plan)
            for path, method, data in (
                ("why", "get", {"story_hash": story.story_hash}),
                ("sites", "get", {"scope": "personal"}),
                ("profile", "get", {"scope": "personal"}),
                ("reset", "post", {"scope": "personal", "confirm": "reset"}),
            ):
                client = self.client_for(user)
                session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
                with self.subTest(
                    plan=plan, path=path
                ), self.mongo_calls() as calls, self.redis_commands() as commands, CaptureQueriesContext(
                    connection
                ) as queries:
                    response = self.relevance(user, path, method=method, client=client, **data)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_allowed"))
                self.assertEqual(calls, [])
                # apps/relevance/test_why.py: only the session, the account and its plan are read, as every request
                # reads them.
                self.assertEqual([command for command in commands if session_key not in command], [])
                self.assertEqual(
                    [
                        query["sql"]
                        for query in queries.captured_queries
                        if not any(
                            table in query["sql"]
                            for table in ('"auth_user"', '"django_session"', '"profile_profile"')
                        )
                    ],
                    [],
                )
