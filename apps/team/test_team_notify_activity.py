"""Decision 39: a team member's Activity lists the changes to the notification rules of the folders they get and the
sites they see now (apps/team/views.py activity), with everything else of the team's notifications kept for the owner
and its managers, all through the endpoints the dialogs call.

Ways this can fail, listed before the code:
- a member misses a rule change on a folder they get or a site they see, their own changes included;
- a member is listed a rule change on a folder they don't get or a site in no folder they get, or the limits' changes;
- a member is listed the entries of a rule whose folder was deleted since, or whose site left the team's folders since;
- a member's page holds fewer entries than a page holds while more of theirs are left, as when the entries are picked
  after the page is read;
- a member's Activity costs more queries as the team gains folders, sites and teammates."""

from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.team.models import TeamActivity
from apps.team.test_team_notify_places import NotifyPlacesMixin
from utils import json_functions as json

# apps/team/test_team_notify_activity.py: this file's block of account, site and team ids, which no other test file
# uses.
NOTIFY_ACTIVITY_IDS = (("auth_user", 952600), ("feeds", 994012600), ("team_team", 952600))
NOTIFY_ACTIVITY_RANGE = (952600, 952899)
# apps/team/test_team_notify_activity.py: the queries of a member's first Activity page once their feed list has been
# served, as measured: the account, its profile and the member's seat; the four that build the team's site map
# (apps/team/folders.py team_site_map), once for each change to the team's folders; the team's bulk changes of the sites
# they see; and the page of entries with their actors. The folders and sites the member gets come from the feed list's
# cache (apps/team/folders.py places_seen_by), with no query.
MEMBER_ACTIVITY_QUERIES = 9


class Test_MemberActivityOfRules(NotifyPlacesMixin, TestCase):
    first_ids = NOTIFY_ACTIVITY_IDS
    id_range = NOTIFY_ACTIVITY_RANGE

    def site_rule(self, user, feed, **fields):
        saved = self.post(user, "notifications/rule", team_id=self.team.pk, feed_id=feed.pk, **fields)
        self.assertEqual(saved["code"], 1, saved)
        return saved["rule_id"]

    def listed(self, user, page=1):
        """(actor, action, the folder path or site title it names) of each entry of the person's Activity page, newest
        first, and whether more are left."""
        answer = self.get(user, "activity", team_id=self.team.pk, page=page)
        self.assertEqual(answer["code"], 1, answer)
        return [
            (
                entry["actor"],
                entry["action"],
                entry["details"].get("feed_title") or " / ".join(entry["details"].get("folder_path") or []),
            )
            for entry in answer["activities"]
        ], answer["has_more"]

    def test_a_member_lists_the_rule_changes_of_the_places_they_get_now_and_nothing_else_of_notifications(
        self,
    ):
        alpha, beta, secret = self.site("alpha"), self.site("beta"), self.site("secret")
        private = self.team_folder("Private", audience=[self.marta], feeds=[secret])
        metro = self.team_folder("Metro", feeds=[alpha])
        self.add_sites(self.city_hall, beta)
        city_rule = self.rule_on(self.marta, self.city_hall, trigger="every", phone="true")
        self.rule_on(self.marta, private, trigger="every", phone="true")
        self.site_rule(self.marta, secret, trigger="every", email="true")
        self.site_rule(self.rosa, self.harbor, trigger="focus", email="true")
        harbor_rule = self.site_rule(self.tomas, self.harbor, required="true")
        self.rule_on(self.marta, metro, trigger="every", browser="true")
        self.site_rule(self.marta, beta, trigger="every", browser="true")
        # apps/team/test_team_notify_activity.py: since, Metro is deleted and beta leaves City Hall, its only team
        # folder, and the owner changes the team's limits.
        self.assertEqual(self.edit(self.marta, "delete", folder_id=metro.pk)["code"], 1)
        self.assertEqual(
            self.edit(self.marta, "remove_site", folder_id=self.city_hall.pk, feed_id=beta.pk)["code"], 1
        )
        limits = self.post(self.owner, "notifications/limits", team_id=self.team.pk, notify_hourly_limit="10")
        self.assertEqual(limits["code"], 1, limits)
        self.assertEqual(self.rule_on(self.tomas, self.city_hall, trigger="focus"), city_rule)
        removed = self.post(self.rosa, "notifications/rule/delete", team_id=self.team.pk, rule_id=harbor_rule)
        self.assertEqual(removed["code"], 1, removed)

        for member in (self.rosa, self.tomas):
            with self.subTest(member=member.username):
                self.assertEqual(
                    self.listed(member),
                    (
                        [
                            ("rosa", "notification_rule_deleted", "harbor"),
                            ("tomas", "notification_rule_changed", "City Hall"),
                            ("tomas", "notification_rule_required", "harbor"),
                            ("rosa", "notification_rule_created", "harbor"),
                            ("marta", "notification_rule_created", "City Hall"),
                        ],
                        False,
                    ),
                )

    def test_a_members_page_is_full_while_more_of_their_entries_are_left(self):
        private = self.team_folder("Private", audience=[self.marta])
        self.site_rule(self.marta, self.city, trigger="every", phone="true")
        for trigger in ("focus", "every", "focus"):
            self.rule_on(self.marta, private, trigger=trigger, phone="true")
            self.site_rule(self.marta, self.city, trigger=trigger)

        with patch.object(TeamActivity, "PAGE_SIZE", 3):
            pages = [self.listed(self.rosa, page) for page in (1, 2)]

        self.assertEqual(
            [([action for _, action, _ in entries], has_more) for entries, has_more in pages],
            [
                (["notification_rule_changed"] * 3, True),
                (["notification_rule_created"], False),
            ],
        )

    def test_a_members_activity_costs_the_same_queries_whatever_the_size_of_the_team(self):
        self.rule_on(self.marta, self.city_hall, trigger="every", phone="true")
        client = self.client_for(self.rosa)

        def page_queries():
            """The queries of the member's Activity page once their feed list has been served."""
            self.feed_list(self.rosa)
            with CaptureQueriesContext(connection) as queries:
                response = client.get("/team/activity", {"team_id": self.team.pk})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(len(json.decode(response.content)["activities"]), 1)
            return len(queries.captured_queries)

        small = page_queries()
        for number in range(8):
            feeds = [self.site("grown-%s-%s" % (number, site)) for site in range(3)]
            self.team_folder("Desk %s" % number, feeds=feeds)
            self.team_folder(
                "Hidden %s" % number, audience=[self.marta], feeds=[self.site("hidden-%s" % number)]
            )
        for name in ("ana", "ben"):
            self.join(self.reader(name))

        self.assertEqual((small, page_queries()), (MEMBER_ACTIVITY_QUERIES, MEMBER_ACTIVITY_QUERIES))
