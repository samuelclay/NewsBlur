"""A change to training reaches what the reader sees (apps/relevance/rescoring.py): each kind of training change, saved or
deleted through the trainer's endpoints, forgets and then scores again in the background exactly the kept scores of
the sites it covers, in the profile that ranks them, and tells exactly the lists open in relevance order that hold one
of those sites to sort again, once each; a burst of changes is one rescoring; and nothing is computed in the request.
"""

import time

from django.test import TestCase

from apps.analyzer.models import MClassifierPrompt
from apps.relevance import rescoring
from apps.relevance.models import (
    RESCORE_REQUESTS_KEY,
    profile_member,
    rescore_sites_key,
)
from apps.relevance.scorer import EVERY_SITE
from apps.relevance.test_forgetting import ForgettingMixin
from apps.relevance.test_order import OrderMixin

# apps/relevance/test_rescoring.py: each class's own block of account, site and team ids.
SOLO_IDS = (("auth_user", 918000), ("feeds", 991008000), ("team_team", 918000))
TEAM_IDS = (("auth_user", 918100), ("feeds", 991008100), ("team_team", 918100))
BURST_IDS = (("auth_user", 918200), ("feeds", 991008200), ("team_team", 918200))
# apps/relevance/test_rescoring.py: the owner's flat path of the team folder only marta sees beside the owner.
COMPETITORS = "Harbor Dispatch - Competitors"


class RescoringMixin(OrderMixin, ForgettingMixin):
    """apps/relevance/test_rescoring.py: lists opened in relevance order through the river (apps/relevance/test_order.py)
    and training saved through the trainer's endpoints (apps/relevance/test_forgetting.py), with the minute's task and
    each rescoring it queues run in place."""

    def due(self):
        """The profiles of this class's accounts the minute's task queues once every waiting rescoring is due, in the
        order it queues them. Requests other runs left in this shared Redis are taken too, and left unrun."""
        first = dict(self.first_ids)["auth_user"]
        queued = []
        rescoring.queue_due_rescores(queued.append, now=time.time() + rescoring.RESCORE_DEBOUNCE_SECONDS + 1)
        return [key for key in queued if first <= key.account_id < first + 100]

    def rescored(self):
        """Every rescoring due, run in place: ({profile key: what it did}, {(username, message)} it told)."""
        with self.redis_commands() as commands:
            outcomes = {key: rescoring.rescore_profile(key) for key in self.due()}
        told = {(command[1], command[2]) for command in commands if command[0] == "PUBLISH"}
        return outcomes, told

    def opened(self, user, *feeds):
        """The snapshot of a list of these sites, or of every site with none, opened in relevance order."""
        answer = self.open_list(user, *feeds)
        self.assertEqual(answer["order"], "relevance", answer)
        return answer["relevance_snapshot"]

    def ranked(self, lists, *names):
        """{(username, message)} telling these lists, {name: (user, snapshot)}, to sort again."""
        return {(lists[name][0].username, "relevance:ranked:%s" % lists[name][1]) for name in names}

    def kept_reason(self, key, feed, story):
        """The deciding reason of the score the profile key keeps for a story, or None for none kept."""
        kept = self.kept(key, feed, story)
        return kept.split("|")[2].split(",")[0] if kept else None


class Test_RelevanceTrainingRescores(RescoringMixin, TestCase):
    first_ids = SOLO_IDS

    def test_each_kind_of_training_rescores_exactly_its_sites_and_tells_the_lists_holding_them(self):
        user = self.reader("rescore-solo", "archive", premium_expire=self.now + self.days(30))
        near, far, farther, other = (self.site(name) for name in ("near", "far", "farther", "other"))
        self.own_folders(user, [near.pk, other.pk, {"Desk": [far.pk, farther.pk]}])
        self.use_relevance(user)
        key = self.key(user)
        stories = {
            feed: self.story(feed, "Storm on %s" % feed.feed_title) for feed in (near, far, farther, other)
        }
        self.unread(user)
        lists = {
            "near": (user, self.opened(user, near)),
            "desk": (user, self.opened(user, far, farther)),
            "everything": (user, self.opened(user)),
            "other": (user, self.opened(user, other)),
        }

        def reasons():
            return {feed.feed_title: self.kept_reason(key, feed, story) for feed, story in stories.items()}

        self.assertEqual(set(reasons().values()), {"N"})

        # apps/relevance/test_rescoring.py: a site's rule. The request forgets the site and computes nothing; the
        # rescoring computes it with the rule, leaves the other sites' kept scores, and tells the lists holding it.
        self.train_on(user, near, like_title="Storm")
        self.assertEqual(reasons(), {"near": None, "far": "N", "farther": "N", "other": "N"})
        self.assertEqual(self.relevance_redis.smembers(rescore_sites_key(*key)), {str(near.pk)})
        outcomes, told = self.rescored()
        self.assertEqual(outcomes[key]["sites"], 1)
        self.assertEqual(reasons(), {"near": "T+title", "far": "N", "farther": "N", "other": "N"})
        self.assertEqual(told, self.ranked(lists, "near", "everything"))
        self.assertFalse(self.relevance_redis.exists(rescore_sites_key(*key)))

        # apps/relevance/test_rescoring.py: a rule on a folder, its sites alone.
        self.train_on(user, far, scope="folder", folder_name="Desk", dislike_title="Storm")
        self.assertEqual(reasons(), {"near": "T+title", "far": None, "farther": None, "other": "N"})
        _, told = self.rescored()
        self.assertEqual(reasons(), {"near": "T+title", "far": "T-title", "farther": "T-title", "other": "N"})
        self.assertEqual(told, self.ranked(lists, "desk", "everything"))

        # apps/relevance/test_rescoring.py: an AI filter on the folder deleted, its sites alone.
        prompt = MClassifierPrompt.objects.create(
            user_id=user.pk, feed_id=0, folder_id="Desk", prompt="storms", classifier_type="hidden"
        )
        removed = self.classifier_post(user, "save_prompt", action="delete", prompt_id=str(prompt.pk))
        self.assertEqual(removed["code"], 0, removed)
        self.assertEqual(reasons(), {"near": "T+title", "far": None, "farther": None, "other": "N"})
        _, told = self.rescored()
        self.assertEqual(told, self.ranked(lists, "desk", "everything"))

        # apps/relevance/test_rescoring.py: a rule for all sites, every site, and every list.
        self.train_on(user, other, scope="global", like_title="Storm on other")
        self.assertEqual(set(reasons().values()), {None})
        self.assertEqual(self.relevance_redis.smembers(rescore_sites_key(*key)), {EVERY_SITE})
        _, told = self.rescored()
        self.assertEqual(
            reasons(), {"near": "T+title", "far": "T-title", "farther": "T-title", "other": "T+title"}
        )
        self.assertEqual(told, self.ranked(lists, "near", "desk", "everything", "other"))


class Test_RelevanceTeamTrainingRescores(RescoringMixin, TestCase):
    first_ids = TEAM_IDS

    def test_the_teams_training_rescores_the_teams_sites_and_tells_whoever_sees_them_and_nobodys_own(self):
        # apps/relevance/test_rescoring.py: tomas follows harbor as his own too, a team site for him all the same.
        self.follow(self.tomas, self.harbor)
        self.use_relevance(self.owner, self.marta, self.rosa, self.tomas)
        team_key, owners, rosas = (
            self.key(self.owner, self.team_scope),
            self.key(self.owner),
            self.key(self.rosa),
        )
        harbor = self.story(self.harbor, "Harbor regatta")
        city = self.story(self.city, "Council budget")
        rival = self.story(self.rival, "Rival launch")
        weather = self.story(self.weather, "Storm warning")
        column = self.story(self.hers, "Her column")
        self.unread(self.owner, self.marta, self.rosa, self.tomas)
        lists = {
            "owner harbor": (self.owner, self.opened(self.owner, self.harbor)),
            "owner weather": (self.owner, self.opened(self.owner, self.weather)),
            "marta rival": (self.marta, self.opened(self.marta, self.rival)),
            "marta everything": (self.marta, self.opened(self.marta)),
            "rosa harbor": (self.rosa, self.opened(self.rosa, self.harbor)),
            "rosa hers": (self.rosa, self.opened(self.rosa, self.hers)),
            "rosa everything": (self.rosa, self.opened(self.rosa)),
            "tomas harbor": (self.tomas, self.opened(self.tomas, self.harbor)),
        }

        def reasons():
            return {
                "harbor": self.kept_reason(team_key, self.harbor, harbor),
                "city": self.kept_reason(team_key, self.city, city),
                "rival": self.kept_reason(team_key, self.rival, rival),
                "weather": self.kept_reason(owners, self.weather, weather),
                "hers": self.kept_reason(rosas, self.hers, column),
            }

        self.assertEqual(set(reasons().values()), {"N"})

        # apps/relevance/test_rescoring.py: rosa's rule on a team site is the team's: the team's profile on the
        # owner's account rescores it, and everyone who sees it is told, tomas's list of his own follow of it too.
        self.train_on(self.rosa, self.harbor, like_title="Regatta")
        outcomes, told = self.rescored()
        self.assertEqual(list(outcomes), [team_key])
        self.assertEqual(
            reasons(), {"harbor": "T+title", "city": "N", "rival": "N", "weather": "N", "hers": "N"}
        )
        self.assertEqual(
            told,
            self.ranked(
                lists, "owner harbor", "marta everything", "rosa harbor", "rosa everything", "tomas harbor"
            ),
        )

        # apps/relevance/test_rescoring.py: marta's rule on Competitors, a folder rosa and tomas don't see: its site
        # alone, told only to who sees it.
        self.train_on(self.marta, self.rival, scope="folder", folder_name=COMPETITORS, dislike_title="Rival")
        _, told = self.rescored()
        self.assertEqual(reasons()["rival"], "T-title")
        self.assertEqual(told, self.ranked(lists, "marta rival", "marta everything"))

        # apps/relevance/test_rescoring.py: the team's AI filter on Competitors deleted by marta: that folder's site
        # alone, never every team site.
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk,
            feed_id=0,
            folder_id=COMPETITORS,
            prompt="launches",
            classifier_type="hidden",
        )
        removed = self.classifier_post(self.marta, "save_prompt", action="delete", prompt_id=str(prompt.pk))
        self.assertEqual(removed["code"], 0, removed)
        self.assertEqual(
            reasons(), {"harbor": "T+title", "city": "N", "rival": None, "weather": "N", "hers": "N"}
        )
        _, told = self.rescored()
        self.assertEqual(told, self.ranked(lists, "marta rival", "marta everything"))

        # apps/relevance/test_rescoring.py: rosa's training for all sites is her own: her own sites alone, her lists
        # holding them, and never the team's.
        self.train_on(self.rosa, self.harbor, scope="global", like_title="column")
        outcomes, told = self.rescored()
        self.assertEqual(list(outcomes), [rosas])
        self.assertEqual(
            reasons(),
            {"harbor": "T+title", "city": "N", "rival": "T-title", "weather": "N", "hers": "T+title"},
        )
        self.assertEqual(told, self.ranked(lists, "rosa hers", "rosa everything"))

        # apps/relevance/test_rescoring.py: the owner's own AI filter for all sites deleted: the owner's own sites,
        # and nothing of the team's.
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=0, folder_id="", prompt="storms", classifier_type="hidden"
        )
        removed = self.classifier_post(self.owner, "save_prompt", action="delete", prompt_id=str(prompt.pk))
        self.assertEqual(removed["code"], 0, removed)
        self.assertEqual(
            reasons(),
            {"harbor": "T+title", "city": "N", "rival": "T-title", "weather": None, "hers": "T+title"},
        )
        outcomes, told = self.rescored()
        self.assertEqual(list(outcomes), [owners])
        self.assertEqual(told, self.ranked(lists, "owner weather"))


class Test_RelevanceTrainingBurst(RescoringMixin, TestCase):
    first_ids = BURST_IDS

    def test_a_burst_of_changes_is_one_rescoring_due_after_the_first_that_tells_each_list_once(self):
        user = self.reader("rescore-burst", "archive", premium_expire=self.now + self.days(30))
        near, far, farther, other = (self.site(name) for name in ("near", "far", "farther", "other"))
        self.own_folders(user, [near.pk, other.pk, {"Desk": [far.pk, farther.pk]}])
        self.use_relevance(user)
        key = self.key(user)
        stories = {
            feed: self.story(feed, "Storm on %s" % feed.feed_title) for feed in (near, far, farther, other)
        }
        self.unread(user)
        lists = {"everything": (user, self.opened(user)), "near": (user, self.opened(user, near))}

        before = time.time()
        self.train_on(user, near, like_title="Storm")
        first = time.time()
        self.train_on(user, other, like_title="Storm")
        self.train_on(user, far, scope="folder", folder_name="Desk", like_title="Storm")

        member = profile_member(*key)
        due = self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, member)
        # apps/relevance/test_rescoring.py: due a few seconds after the first change, whatever came after it.
        self.assertGreaterEqual(due, before + rescoring.RESCORE_DEBOUNCE_SECONDS)
        self.assertLessEqual(due, first + rescoring.RESCORE_DEBOUNCE_SECONDS)
        self.assertEqual(
            self.relevance_redis.smembers(rescore_sites_key(*key)),
            {str(feed.pk) for feed in (near, other, far, farther)},
        )
        # apps/relevance/test_rescoring.py: not yet due, nothing is queued.
        early = []
        rescoring.queue_due_rescores(early.append)
        self.assertNotIn(key, early)

        outcomes, told = self.rescored()
        self.assertEqual(list(outcomes), [key])
        self.assertEqual(outcomes[key]["sites"], 4)
        self.assertEqual(
            {feed.feed_title: self.kept_reason(key, feed, story) for feed, story in stories.items()},
            {"near": "T+title", "far": "T+title", "farther": "T+title", "other": "T+title"},
        )
        self.assertEqual(told, self.ranked(lists, "everything", "near"))
        self.assertIsNone(self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, member))
        self.assertEqual(self.due(), [])
