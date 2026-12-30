"""A team's notification rules through a Reorganize with AI run on the team's folders and its undo, and through the
deletion of a folder (apps/team/reorganize.py _TeamApply._carry_rules and _TeamUndo._rules_back,
apps/team/folder_edits.py delete_team_folder, apps/team/notify_places.py), all through the endpoints the dialogs call.

Ways this can fail, listed before the code:
- a merge leaves its folder's rule to go with the folder, or moves it onto a folder that has a rule of its own, so a
  place holds two;
- a rule a run moves or removes loses its chosen teammates or a teammate's choice on it, in the record or once the
  undo makes it again;
- the undo leaves the rule a merge moved where it went, or doesn't make again a rule removed with its folder;
- the undo keeps a teammate's later change to a moved rule, or doesn't count its folder as replaced;
- the undo removes a rule a teammate made since on the folder a merge went into;
- the undo takes a rule out of a folder that is not covered now;
- the rule map and the marker rows stay as they were before the run, or before its undo;
- deleting a folder leaves the rules of the folders inside it, or its Activity entry doesn't count them;
- a team that has never had a rule reads rules in a run, its undo or a folder's deletion."""

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.monitor.models import MLLMCost
from apps.notifications.models import MUserFeedNotification
from apps.reorganize.models import (
    MReorganizeLocks,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.test_apply import move, op
from apps.reorganize.test_team_undo import TeamUndoMixin
from apps.rss_feeds.models import Feed
from apps.team import reorganize
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamMember,
    TeamNotificationChoice,
    TeamNotificationRule,
    TeamNotificationRulePerson,
)
from apps.team.notify_rules import team_rule_map

# apps/team/test_team_notify_places.py: this file's block of account, site and team ids, which no other test file uses.
# Team ids are in it too, since the rule map and the marker rows are kept under the team's id in the Redis and Mongo
# the dev server shares.
NOTIFY_PLACES_IDS = (("auth_user", 952000), ("feeds", 994012000), ("team_team", 952000))
NOTIFY_PLACES_RANGE = (952000, 952299)


class NotifyPlacesMixin(TeamUndoMixin):
    """apps/team/test_team_notify_places.py: Harbor Dispatch as apps/reorganize/test_team_undo.py has it: owner and
    marta its managers, rosa and tomas its members, City Hall (city) and harbor in its top level folder. Rules and
    choices are made through their endpoints, and runs are applied and undone through theirs."""

    first_ids = NOTIFY_PLACES_IDS
    # apps/team/test_team_notify_places.py: the first and last account and team id of the class's block, whose
    # documents, marker rows and Redis keys it deletes.
    id_range = NOTIFY_PLACES_RANGE

    def setUp(self):
        super().setUp()
        self.delete_rule_state()
        self.addCleanup(self.delete_rule_state)

    def delete_reorganize_documents(self):
        """The proposals, locks and cost records of the block's accounts and teams."""
        first, last = self.id_range
        in_block = dict(user_id__gte=first, user_id__lte=last)
        for document in (MReorganizeProposal, MReorganizeLocks):
            document.objects(**in_block).delete()
        MReorganizeTeamLocks.objects(team_id__gte=first, team_id__lte=last).delete()
        MLLMCost.objects(feature="reorganize", **in_block).delete()

    def delete_rule_state(self):
        """The marker rows, rule maps and pending syncs of the block's teams: team:nmap:v1:<team id>:... and
        team:nsync:<team id> (apps/team/notify_rules.py)."""
        first, last = self.id_range
        MUserFeedNotification.objects(user_id__lte=-first, user_id__gte=-last).delete()
        for key in self.r.scan_iter(match="team:n*:952[0-9][0-9][0-9]*", count=1000):
            team_id = key.split(":")[3 if key.startswith("team:nmap:") else 2]
            if team_id.isdigit() and first <= int(team_id) <= last:
                self.r.delete(key)

    def rule_on(self, user, place, **fields):
        """A rule saved on a team folder through the rule editor's endpoint, and its id."""
        saved = self.post(user, "notifications/rule", team_id=self.team.pk, folder_id=place.pk, **fields)
        self.assertEqual(saved["code"], 1, saved)
        return saved["rule_id"]

    def choose_on_rule(self, user, rule_id, **offs):
        chosen = self.post(user, "notifications/choice", team_id=self.team.pk, rule_id=rule_id, **offs)
        self.assertEqual(chosen["code"], 1, chosen)

    def rule_state(self, rule_id):
        """(the rule's row, its chosen teammates, every teammate's choice on it) as the database has them, None once
        the rule is gone."""
        row = TeamNotificationRule.objects.filter(pk=rule_id).values().first()
        if row is None:
            return None
        people = list(
            TeamNotificationRulePerson.objects.filter(rule_id=rule_id)
            .order_by("user_id")
            .values_list("user_id", "created_date")
        )
        choices = list(
            TeamNotificationChoice.objects.filter(rule_id=rule_id)
            .order_by("user_id")
            .values("user_id", "off", "phone_off", "browser_off", "email_off", "created_date", "updated_date")
        )
        return row, people, choices

    def moved_to(self, state, folder):
        """`state` as it is once its rule sits on `folder`."""
        row, people, choices = state
        return dict(row, team_folder_id=folder.pk), people, choices

    def reach(self):
        """{site title: [(where a rule on it sits, the usernames it reaches)]} of the team's rule map, a rule's place
        named by its folder's title, or "site" for the site's own rule."""
        rule_map = team_rule_map(Team.objects.get(pk=self.team.pk))
        usernames = dict(TeamMember.objects.filter(team=self.team).values_list("user_id", "user__username"))
        titles = dict(Feed.objects.filter(pk__in=rule_map).values_list("pk", "feed_title"))
        folders = dict(TeamFolder.objects.filter(team=self.team).values_list("pk", "title"))

        def place(entry):
            kind, place_id = entry.place
            return "site" if kind == "site" else folders[place_id]

        return {
            titles[feed_id]: [
                (place(entry), sorted(usernames[user_id] for user_id in entry.recipient_ids))
                for entry in entries
            ]
            for feed_id, entries in rule_map.items()
        }

    def markers(self):
        """The titles of the sites the team's marker rows are on."""
        feed_ids = list(MUserFeedNotification.objects(user_id=-self.team.pk).distinct("feed_id"))
        return sorted(Feed.objects.filter(pk__in=feed_ids).values_list("feed_title", flat=True))

    def entry_details(self, action):
        return TeamActivity.objects.filter(team=self.team, action=action).latest("pk").details


class Test_TeamRulesThroughAReorganization(NotifyPlacesMixin, TestCase):
    def test_a_merge_moves_its_folders_rule_whole_to_the_folder_it_goes_into_and_the_undo_takes_it_back(self):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        rule_id = self.rule_on(
            self.marta,
            metro,
            trigger="every",
            phone="true",
            browser="true",
            audience="chosen",
            user_ids=[self.rosa.pk, self.tomas.pk],
        )
        self.choose_on_rule(self.rosa, rule_id, browser_off="true")
        before = self.rule_state(rule_id)
        self.assertEqual(self.reach(), {"alpha": [("Metro", ["rosa", "tomas"])]})

        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )

        self.assertEqual(self.rule_state(rule_id), self.moved_to(before, self.city_hall))
        self.assertEqual(
            self.reach(),
            {"alpha": [("City Hall", ["rosa", "tomas"])], "city": [("City Hall", ["rosa", "tomas"])]},
        )
        self.assertEqual(self.markers(), ["alpha", "city"])
        applied = self.entry_details(reorganize.ACTION)
        self.assertEqual((applied.get("rules_moved"), applied.get("rules_removed")), (1, None))

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 0, 0))
        self.assertEqual(self.rule_state(rule_id), before)
        self.assertEqual(self.reach(), {"alpha": [("Metro", ["rosa", "tomas"])]})
        self.assertEqual(self.markers(), ["alpha"])

    def test_the_rules_of_a_folder_merged_into_one_with_a_rule_and_of_a_removed_folder_come_back_whole(self):
        alpha, gamma = self.site("alpha"), self.site("gamma")
        metro = self.team_folder("Metro", feeds=[alpha])
        old = self.team_folder("Old", feeds=[gamma])
        metro_rule = self.rule_on(
            self.marta, metro, trigger="focus", email="true", audience="chosen", user_ids=[self.rosa.pk]
        )
        self.choose_on_rule(self.rosa, metro_rule, email_off="true")
        city_rule = self.rule_on(self.owner, self.city_hall, trigger="every", phone="true")
        old_rule = self.rule_on(
            self.tomas, old, trigger="every", browser="true", audience="chosen", user_ids=[self.rosa.pk]
        )
        self.choose_on_rule(self.rosa, old_rule, browser_off="true")
        before = {rule_id: self.rule_state(rule_id) for rule_id in (metro_rule, city_rule, old_rule)}

        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"]), op("o2", "remove", ["Old"])],
            moves=[
                move("m1", alpha.pk, ["Metro"], ["City Hall"]),
                move("m2", gamma.pk, ["Old"], []),
            ],
        )

        self.assertEqual(
            {rule_id: self.rule_state(rule_id) for rule_id in before},
            {metro_rule: None, city_rule: before[city_rule], old_rule: None},
        )
        everyone = ["marta", "owner", "rosa", "tomas"]
        self.assertEqual(
            self.reach(), {"alpha": [("City Hall", everyone)], "city": [("City Hall", everyone)]}
        )
        applied = self.entry_details(reorganize.ACTION)
        self.assertEqual((applied.get("rules_moved"), applied.get("rules_removed")), (None, 2))

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (4, 0, 0))
        self.assertEqual({rule_id: self.rule_state(rule_id) for rule_id in before}, before)
        self.assertEqual(
            self.reach(),
            {
                "alpha": [("Metro", ["rosa"])],
                "city": [("City Hall", everyone)],
                "gamma": [("Old", ["rosa"])],
            },
        )
        self.assertEqual(self.markers(), ["alpha", "city", "gamma"])

    def test_the_undo_puts_a_moved_rule_back_over_a_teammates_later_change_and_counts_its_folder_replaced(
        self,
    ):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        rule_id = self.rule_on(
            self.marta, metro, trigger="every", phone="true", audience="chosen", user_ids=[self.rosa.pk]
        )
        self.choose_on_rule(self.rosa, rule_id, phone_off="true")
        before = self.rule_state(rule_id)
        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )
        # apps/team/test_team_notify_places.py: since, tomas changes the rule now on City Hall, chooses himself for it
        # as well, and turns its email off for himself.
        self.assertEqual(
            self.rule_on(
                self.tomas,
                self.city_hall,
                trigger="focus",
                email="true",
                user_ids=[self.rosa.pk, self.tomas.pk],
            ),
            rule_id,
        )
        self.choose_on_rule(self.tomas, rule_id, email_off="true")

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 1, 0))
        self.assertEqual(self.rule_state(rule_id), before)
        self.assertEqual(self.reach(), {"alpha": [("Metro", ["rosa"])]})

    def test_the_undo_leaves_a_rule_a_teammate_made_since_on_the_folder_the_merge_went_into(self):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        rule_id = self.rule_on(self.marta, metro, trigger="every", phone="true")
        before = self.rule_state(rule_id)
        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )
        # apps/team/test_team_notify_places.py: since, rosa removes the rule the merge moved and tomas makes his own
        # on City Hall.
        removed = self.post(self.rosa, "notifications/rule/delete", team_id=self.team.pk, rule_id=rule_id)
        self.assertEqual(removed["code"], 1, removed)
        tomas_rule = self.rule_on(self.tomas, self.city_hall, trigger="focus", email="true")
        tomas_before = self.rule_state(tomas_rule)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 1, 0))
        self.assertEqual((self.rule_state(rule_id), self.rule_state(tomas_rule)), (before, tomas_before))
        everyone = ["marta", "owner", "rosa", "tomas"]
        self.assertEqual(self.reach(), {"alpha": [("Metro", everyone)], "city": [("City Hall", everyone)]})

    def test_a_moved_rule_stays_on_the_folder_it_went_to_while_that_folder_is_not_covered(self):
        metro = self.team_folder("Metro")
        rule_id = self.rule_on(self.marta, metro, trigger="every", phone="true")
        _, record = self.applied(ops=[op("o1", "merge", ["Metro"], into=["City Hall"])])
        # apps/team/test_team_notify_places.py: since, City Hall is shared with marta alone.
        shared = self.edit(
            self.owner, "audience", folder_id=self.city_hall.pk, audience="chosen", user_ids=[self.marta.pk]
        )
        self.assertEqual(shared["code"], 1, shared)
        kept = self.rule_state(rule_id)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 1))
        self.assertEqual(self.left_items(undone), {("folder", self.city_hall.pk): reorganize.NOT_COVERED})
        self.assertEqual(self.rule_state(rule_id), kept)
        self.assertEqual(kept[0]["team_folder_id"], self.city_hall.pk)


class Test_TeamRulesOfADeletedFolder(NotifyPlacesMixin, TestCase):
    def test_deleting_a_folder_takes_its_rule_and_those_of_the_folders_in_it_and_its_entry_counts_them(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        metro = self.team_folder("Metro", feeds=[alpha])
        notes = self.team_folder("Notes", parent=metro, feeds=[beta])
        metro_rule = self.rule_on(self.marta, metro, trigger="every", phone="true")
        notes_rule = self.rule_on(
            self.rosa, notes, trigger="focus", email="true", audience="chosen", user_ids=[self.tomas.pk]
        )
        self.choose_on_rule(self.tomas, notes_rule, email_off="true")
        city_rule = self.rule_on(self.owner, self.city_hall, trigger="every", browser="true")
        self.assertEqual(self.markers(), ["alpha", "beta", "city"])

        deleted = self.edit(self.marta, "delete", folder_id=metro.pk)

        self.assertEqual(deleted["code"], 1, deleted)
        self.assertEqual(
            list(TeamNotificationRule.objects.filter(team=self.team).values_list("pk", flat=True)),
            [city_rule],
        )
        self.assertFalse(
            TeamNotificationRulePerson.objects.filter(rule_id__in=[metro_rule, notes_rule]).exists()
            or TeamNotificationChoice.objects.filter(rule_id__in=[metro_rule, notes_rule]).exists()
        )
        self.assertEqual(self.entry_details("folder_deleted")["rules"], 2)
        self.assertEqual(self.reach(), {"city": [("City Hall", ["marta", "owner", "rosa", "tomas"])]})
        self.assertEqual(self.markers(), ["city"])


class Test_TeamWithoutRulesReadsNoRule(NotifyPlacesMixin, TestCase):
    def test_a_run_its_undo_and_a_folders_deletion_read_no_rule_of_a_team_that_never_had_one(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        self.team_folder("Metro", feeds=[alpha])
        self.team_folder("Old")
        ledger = self.team_folder("Ledger", feeds=[beta])
        proposal = self.proposal_ready(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"]), op("o2", "remove", ["Old"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )
        self.assertIsNone(Team.objects.get(pk=self.team.pk).notifications_version)

        def rule_reads(change):
            """The queries a change makes that read the team's rules or anything of a rule's: a folder's deletion
            reading the rules of the folders it deletes, as it always has, is not one."""
            with CaptureQueriesContext(connection) as queries:
                change()
            return [
                query["sql"]
                for query in queries.captured_queries
                if '"team_teamnotificationrule"."team_id" =' in query["sql"]
                or '"team_teamnotificationruleperson"' in query["sql"]
                or '"team_teamnotificationchoice"' in query["sql"]
            ]

        applied = {}
        self.assertEqual(rule_reads(lambda: applied.update(self.apply(self.owner, proposal))), [])
        self.assertEqual(applied["code"], 1, applied)
        record_id = applied["proposal"]["reorganization_id"]
        undone = {}
        self.assertEqual(
            rule_reads(
                lambda: undone.update(
                    self.post(
                        self.owner, "undo_reorganize", team_id=self.team.pk, reorganization_id=record_id
                    )
                )
            ),
            [],
        )
        self.assertEqual(undone["code"], 1, undone)
        deleted = {}
        self.assertEqual(
            rule_reads(lambda: deleted.update(self.edit(self.marta, "delete", folder_id=ledger.pk))), []
        )
        self.assertEqual(deleted["code"], 1, deleted)
        self.assertNotIn("rules", self.entry_details("folder_deleted"))
