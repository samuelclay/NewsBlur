"""The team's notification rules, a teammate's own choices and the owner's limits through their endpoints
(apps/team/views.py, apps/team/notify_edits.py), and what the feed list and /notifications/feed/ make of them
(apps/team/notify_feedlist.py).

Ways this can fail, listed before the code:
- someone makes a rule on a folder they don't get or a site they don't see, or on a site no folder they see holds;
- a member is refused a rule, or making a required rule optional, or removing one, by a role check nobody decided on;
- making a rule required doesn't record who and when, or making it optional or removing it loses who had made it
  required, from the rule or from its Activity entry;
- a choice is made for someone else, or on a required rule, or on a rule that doesn't reach the person;
- a required rule can be turned off through /notifications/feed/ or a choice;
- removing a rule changes anyone's own setting;
- a released app's toggle loses the person's own setting or turns a rule off;
- dropped channels, or a rule turned off, still show in the feed list's notification_types;
- the Notifications tab lists a rule of a folder the asker doesn't get;
- a non-member, a removed seat (including mid-change), or a lapsed team sets a limit;
- a limit below its floor or above twice its default is stored;
- an empty value doesn't go back to the default;
- setting the value a limit already has logs anything;
- a teammate's feed list on a team that never had a rule runs anything it didn't when it read only their own
  settings.
That every action logged has its sentence is node/tests/team_dialog.test.js's test of every TeamActivity.log action."""

from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase

from apps.notifications.models import MUserFeedNotification
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamMember,
    TeamNotificationChoice,
    TeamNotificationRule,
)
from apps.team.notify_edits import set_limits
from apps.team.test_team_extras_cost import in_any_order
from apps.team.test_team_notify_rules import NotifyRulesMixin
from utils import json_functions as json

# apps/team/test_team_notify_endpoints.py: this file's block of account, site and team ids, which no other test file
# uses. Team ids are in it too, since the rule map and the marker rows are kept under the team's id in the Redis and
# Mongo the dev server shares.
NOTIFY_ENDPOINTS_IDS = (("auth_user", 948000), ("feeds", 994008000), ("team_team", 948000))
FIRST_TEAM_ID = 948000
LAST_TEAM_ID = FIRST_TEAM_ID + 999


class NotifyEndpointsMixin(NotifyRulesMixin):
    """apps/team/test_team_notify_endpoints.py: Harbor Dispatch as NotifyRulesMixin has it: harbor in the team's top
    level folder and city in City Hall, which everyone sees, and rival in Competitors, which only marta, a manager,
    and the owner see. rosa and tomas are members. Rules, choices and limits are changed through their endpoints.
    """

    first_ids = NOTIFY_ENDPOINTS_IDS

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).delete()
        for pattern in ("team:nmap:v*:948[0-9][0-9][0-9]:*", "team:nsync:948[0-9][0-9][0-9]"):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def save(self, user, place, **fields):
        """A rule save on a team folder or a team site, as the rule editor sends one."""
        named = {"folder_id": place.pk} if isinstance(place, TeamFolder) else {"feed_id": place.pk}
        return self.team_post(user, "notifications/rule", **named, **fields)

    def remove(self, user, rule_id):
        return self.team_post(user, "notifications/rule/delete", rule_id=rule_id)

    def choose_own(self, user, rule_id, **offs):
        return self.team_post(user, "notifications/choice", rule_id=rule_id, **offs)

    def limits(self, user, **values):
        return self.team_post(user, "notifications/limits", **values)

    def listing(self, user):
        return self.get(user, "notifications", team_id=self.team.pk)

    def listed_rule(self, user, rule_id):
        return next(rule for rule in self.listing(user)["rules"] if rule["rule_id"] == rule_id)

    def logged(self):
        """(actor, action, details) of each notification entry in the team's Activity, oldest first."""
        return [
            (entry.actor.username if entry.actor else None, entry.action, entry.details)
            for entry in TeamActivity.objects.filter(team=self.team, action__startswith="notification_")
            .select_related("actor")
            .order_by("pk")
        ]

    def site_setting(self, user, feed):
        """What the feed list says of the person's notifications on a site."""
        return self.feed_list(user)["feeds"].get(str(feed.pk), {})

    def own_rows(self):
        """(username, channels, filter) of every account's own setting on the team's sites, the team's markers left
        out."""
        usernames = dict(User.objects.filter(pk__gte=FIRST_TEAM_ID).values_list("pk", "username"))
        return sorted(
            (
                usernames.get(row.user_id, row.user_id),
                row.feed_id,
                [name for name in ("email", "web", "ios", "android") if getattr(row, "is_%s" % name)],
                "focus" if row.is_focus else "unread",
            )
            for row in MUserFeedNotification.objects(
                user_id__gt=0, feed_id__in=[self.city.pk, self.harbor.pk]
            )
        )

    def person(self, user):
        return {"user_id": user.pk, "username": user.username}


class Test_TeamNotificationRuleEndpoints(NotifyEndpointsMixin, TestCase):
    def test_a_rule_is_refused_on_a_folder_the_person_doesnt_get_or_a_site_in_no_folder_they_see(self):
        refused = [
            self.save(self.rosa, self.competitors, trigger="every", phone=True),
            self.save(self.rosa, self.rival, trigger="off"),
            # apps/team/test_team_notify_endpoints.py: a site in no team folder at all is seen by nobody, the owner
            # too.
            self.save(self.owner, self.site("outside"), trigger="every", email=True),
        ]
        self.assertEqual([answer["reason"] for answer in refused], ["not_found"] * 3)
        self.assertFalse(TeamNotificationRule.objects.filter(team=self.team).exists())

        for place in (self.competitors, self.rival):
            with self.subTest(place=str(place)):
                self.assertEqual(self.save(self.marta, place, trigger="every", phone=True)["code"], 1)

    def test_any_teammate_makes_a_required_rule_and_any_makes_it_optional_or_removes_it_without_editing_folders(
        self,
    ):
        self.stop_member_folder_edits()
        made = self.save(self.rosa, self.city_hall, trigger="every", phone=True, required=True)
        self.assertEqual(made["code"], 1, made)
        rule_id = made["rule_id"]

        self.assertEqual(self.save(self.tomas, self.city_hall, required=False)["code"], 1)
        self.assertFalse(TeamNotificationRule.objects.get(pk=rule_id).required)
        self.assertEqual(self.save(self.tomas, self.city_hall, required=True)["code"], 1)
        self.assertEqual(self.remove(self.rosa, rule_id)["code"], 1)

        self.assertFalse(TeamNotificationRule.objects.filter(pk=rule_id).exists())
        self.assertEqual(
            [(actor, action) for actor, action, _ in self.logged()],
            [
                ("rosa", "notification_rule_created"),
                ("tomas", "notification_rule_optional"),
                ("tomas", "notification_rule_required"),
                ("rosa", "notification_rule_deleted"),
            ],
        )

    def test_a_required_rule_keeps_who_made_it_required_and_activity_keeps_them_once_optional_or_removed(
        self,
    ):
        rule_id = self.save(self.marta, self.city_hall, trigger="focus", email=True)["rule_id"]
        self.save(self.owner, self.city_hall, required=True)

        listed = self.listed_rule(self.rosa, rule_id)
        required_date = listed["required_date"]
        self.assertEqual(
            (listed["required_by"], listed["set_by"], listed["changed_by"]),
            (self.person(self.owner), self.person(self.marta), self.person(self.owner)),
        )
        self.assertRegex(required_date, r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

        self.save(self.rosa, self.city_hall, required=False)
        listed = self.listed_rule(self.tomas, rule_id)
        self.assertEqual(
            (listed["required"], listed["required_by"], listed["required_date"], listed["changed_by"]),
            (False, None, None, self.person(self.rosa)),
        )

        self.save(self.owner, self.city_hall, required=True)
        self.remove(self.tomas, rule_id)
        kept = {
            action: (details.get("required_by"), details.get("required_date"))
            for _, action, details in self.logged()
            if action in ("notification_rule_optional", "notification_rule_deleted")
        }
        self.assertEqual(kept["notification_rule_optional"], (self.person(self.owner), required_date))
        self.assertEqual(kept["notification_rule_deleted"][0], self.person(self.owner))

    def test_removing_a_rule_changes_nobodys_own_setting(self):
        self.own_setting(self.rosa, self.city, "email")
        self.own_setting(self.tomas, self.city, "web", "ios")
        rule_id = self.save(self.owner, self.city_hall, trigger="every", phone=True)["rule_id"]
        self.choose_own(self.rosa, rule_id, phone_off=True)
        own_before = self.own_rows()

        self.assertEqual(self.remove(self.marta, rule_id)["code"], 1)

        self.assertEqual(self.own_rows(), own_before)
        self.assertFalse(TeamNotificationChoice.objects.exists())
        self.assertEqual(self.listed_types(self.tomas, self.city), ["web", "ios"])

    def test_the_tab_lists_only_the_rules_of_folders_the_asker_gets_and_of_sites_in_them(self):
        self.save(self.owner, self.city_hall, trigger="every", email=True)
        self.save(self.marta, self.competitors, trigger="every", phone=True)
        self.save(self.marta, self.rival, trigger="off")
        self.save(self.owner, self.harbor, trigger="focus", browser=True)

        def places(user):
            return sorted(
                rule["place"]["folder_path"][-1]
                if rule["place"]["kind"] == "folder"
                else rule["place"]["feed_title"]
                for rule in self.listing(user)["rules"]
            )

        self.assertEqual(places(self.rosa), ["City Hall", "harbor"])
        self.assertEqual(places(self.marta), ["City Hall", "Competitors", "harbor", "rival"])
        self.assertEqual(places(self.owner), ["City Hall", "Competitors", "harbor", "rival"])
        self.assertEqual(self.listing(self.solo)["reason"], "not_found")


class Test_TeamNotificationChoices(NotifyEndpointsMixin, TestCase):
    def test_a_choice_is_the_askers_own_only_on_an_optional_rule_that_reaches_them(self):
        port = self.site("port")
        port_folder = self.team_folder("Port", feeds=[port])
        optional = self.save(self.owner, self.city_hall, trigger="every", phone=True, email=True)["rule_id"]
        required = self.save(self.owner, self.harbor, trigger="every", phone=True, required=True)["rule_id"]
        hidden = self.save(self.marta, self.competitors, trigger="every", email=True)["rule_id"]
        chosen = self.save(
            self.owner, port_folder, trigger="focus", email=True, audience="chosen", user_ids=[self.tomas.pk]
        )["rule_id"]

        # apps/team/test_team_notify_endpoints.py: a choice names no one, so naming tomas changes only rosa's.
        answer = self.choose_own(self.rosa, optional, email_off=True, user_id=self.tomas.pk)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(
            answer["choice"], {"off": False, "phone_off": False, "browser_off": False, "email_off": True}
        )
        self.assertEqual(
            answer["notifications_by_feed"][str(self.city.pk)]["notification_types"], ["ios", "android"]
        )
        self.assertEqual(self.listed_types(self.tomas, self.city), ["email", "ios", "android"])

        refusals = {
            name: self.choose_own(self.rosa, rule_id, off=True)["reason"]
            for name, rule_id in (("required", required), ("hidden", hidden), ("chosen", chosen))
        }
        self.assertEqual(
            refusals, {"required": "rule_required", "hidden": "rule_not_found", "chosen": "rule_not_reaching"}
        )
        self.assertEqual(
            list(TeamNotificationChoice.objects.values_list("user__username", "rule_id", "email_off")),
            [("rosa", optional, True)],
        )

    def test_a_required_rule_cant_be_turned_off_through_a_notification_setting(self):
        rule_id = self.save(self.owner, self.city_hall, trigger="every", phone=True, required=True)["rule_id"]
        self.assertEqual(self.listed_types(self.rosa, self.city), ["ios", "android"])

        # apps/team/test_team_notify_endpoints.py: an app released before rules turns off every channel it shows,
        # and then this release's client turns off her own setting.
        self.set_notifications(self.rosa, self.city)
        self.assertEqual(self.listed_types(self.rosa, self.city), ["ios", "android"])
        response = self.client_for(self.rosa).post(
            "/notifications/feed/", {"feed_id": self.city.pk, "notification_types": [], "own": "1"}
        )
        self.assertEqual(
            json.decode(response.content)["notifications_by_feed"][str(self.city.pk)]["notification_types"],
            ["ios", "android"],
        )

        self.assertEqual(self.listed_types(self.rosa, self.city), ["ios", "android"])
        self.assertEqual(self.own_rows(), [])
        self.assertTrue(
            TeamNotificationRule.objects.filter(
                pk=rule_id, required=True, trigger="every", phone=True
            ).exists()
        )

    def test_a_released_apps_toggle_changes_only_the_persons_own_setting(self):
        rule_id = self.save(self.owner, self.city_hall, trigger="every", phone=True)["rule_id"]
        MUserFeedNotification.objects.create(
            user_id=self.rosa.pk, feed_id=self.city.pk, is_email=True, is_focus=True
        )
        shown = self.site_setting(self.rosa, self.city)
        self.assertEqual(
            (shown["notification_types"], shown["notification_filter"], shown["notification_own"]),
            (
                ["email", "ios", "android"],
                "unread",
                {
                    "notification_types": ["email"],
                    "notification_filter": "focus",
                    "notification_frequency": "immediately",
                },
            ),
        )

        # apps/team/test_team_notify_endpoints.py: Web turned on, sent with everything else the app showed.
        self.set_notifications(self.rosa, self.city, "email", "web", "ios", "android")
        self.assertEqual(self.own_rows(), [("rosa", self.city.pk, ["email", "web"], "focus")])
        # apps/team/test_team_notify_endpoints.py: the rule's phone turned off, which keeps coming from the rule.
        self.set_notifications(self.rosa, self.city, "email", "web", "android")
        self.assertEqual(self.own_rows(), [("rosa", self.city.pk, ["email", "web"], "focus")])
        self.assertEqual(self.listed_types(self.rosa, self.city), ["email", "web", "ios", "android"])
        # apps/team/test_team_notify_endpoints.py: email turned off.
        self.set_notifications(self.rosa, self.city, "web", "ios", "android")
        self.assertEqual(self.own_rows(), [("rosa", self.city.pk, ["web"], "focus")])

        self.assertEqual(self.listed_types(self.tomas, self.city), ["ios", "android"])
        self.assertTrue(TeamNotificationRule.objects.filter(pk=rule_id, trigger="every", phone=True).exists())

    def test_dropped_channels_and_a_rule_turned_off_leave_the_feed_lists_notification_types(self):
        rule_id = self.save(self.marta, self.city_hall, trigger="focus", phone=True, email=True)["rule_id"]
        self.choose_own(self.rosa, rule_id, phone_off=True)

        for flat in (False, True):
            with self.subTest(flat=flat):
                setting = self.feed_list(self.rosa, flat=flat)["feeds"][str(self.city.pk)]
                self.assertEqual(
                    (setting["notification_types"], setting["notification_filter"]), (["email"], "focus")
                )
                self.assertEqual(
                    setting["team_notifications"],
                    [
                        {
                            "rule_id": rule_id,
                            "place": {
                                "kind": "folder",
                                "folder_id": self.city_hall.pk,
                                "folder_path": ["City Hall"],
                            },
                            "trigger": "focus",
                            "frequency": "immediately",
                            "channels": ["phone", "email"],
                            "dropped": ["phone"],
                            "off": False,
                            "required": False,
                            "set_by": self.person(self.marta),
                            "changed_by": None,
                            "required_by": None,
                        }
                    ],
                )
                self.assertIsNone(setting["notification_own"])

        self.choose_own(self.rosa, rule_id, off=True)
        setting = self.site_setting(self.rosa, self.city)
        self.assertNotIn("notification_types", setting)
        self.assertTrue(setting["team_notifications"][0]["off"])
        self.assertEqual(self.listed_types(self.tomas, self.city), ["email", "ios", "android"])


class Test_TeamNotificationLimits(NotifyEndpointsMixin, TestCase):
    def test_every_active_teammate_sets_the_limits_and_outsiders_removed_seats_or_lapsed_teams_are_refused(
        self,
    ):
        for user, value in ((self.marta, "30"), (self.rosa, "25")):
            with self.subTest(user=user.username):
                answer = self.limits(user, notify_hourly_limit=value)
                self.assertEqual(answer["code"], 1, answer)
                self.assertEqual(answer["limits"]["notify_hourly_limit"]["value"], int(value))
                self.assertTrue(answer["can_set_limits"])

        # apps/team/test_team_notify_endpoints.py: a non-member is refused.
        self.assertEqual(self.limits(self.solo, notify_hourly_limit="35")["reason"], "not_found")

        # apps/team/test_team_notify_endpoints.py: a seat read before removal is refused once it takes the team
        # row lock, and the endpoint refuses the removed seat too.
        rosa_seat = TeamMember.objects.get(team=self.team, user=self.rosa)
        TeamMember.objects.filter(pk=rosa_seat.pk).update(status=TeamMember.STATUS_REMOVED)
        self.assertEqual(set_limits(rosa_seat, {"notify_hourly_limit": 35}), "not_found")
        self.assertEqual(self.limits(self.rosa, notify_hourly_limit="35")["reason"], "not_found")

        # apps/team/test_team_notify_endpoints.py: a lapsed team cannot change limits.
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertFalse(self.listing(self.owner)["can_set_limits"])
        self.assertEqual(
            self.limits(self.owner, notify_hourly_limit="35")["reason"], "notifications_inactive"
        )

        self.assertEqual(Team.objects.get(pk=self.team.pk).notify_hourly_limit, 25)
        self.assertEqual(
            [(actor, action) for actor, action, _ in self.logged()],
            [("marta", "notification_limits_changed"), ("rosa", "notification_limits_changed")],
        )

    def test_a_limit_outside_its_range_is_refused_with_the_range_and_nothing_is_stored(self):
        for value in ("4", "41", "ten"):
            with self.subTest(value=value):
                refused = self.limits(self.owner, channel_hourly_limit="90", notify_hourly_limit=value)
                self.assertEqual(
                    (refused["reason"], refused["limit"], refused["message"]),
                    ("invalid_limit", "notify_hourly_limit", "Choose a number from 5 to 40."),
                )
        team = Team.objects.get(pk=self.team.pk)
        self.assertEqual((team.notify_hourly_limit, team.channel_hourly_limit), (None, None))

        answer = self.limits(self.owner, channel_hourly_limit="120", notify_hourly_limit="5")
        self.assertEqual(
            (
                answer["limits"]["notify_hourly_limit"]["value"],
                answer["limits"]["channel_hourly_limit"]["value"],
            ),
            (5, 120),
        )

    def test_an_empty_limit_goes_back_to_the_default(self):
        self.limits(self.owner, notify_fetch_limit="6")
        self.assertEqual(Team.objects.get(pk=self.team.pk).notify_fetch_limit, 6)

        answer = self.limits(self.owner, notify_fetch_limit="")

        self.assertIsNone(Team.objects.get(pk=self.team.pk).notify_fetch_limit)
        self.assertEqual(
            answer["limits"]["notify_fetch_limit"], {"value": 3, "default": 3, "least": 1, "most": 6}
        )

    def test_setting_a_limit_to_the_number_it_has_logs_nothing(self):
        self.limits(self.owner, channel_hourly_limit="90")
        self.limits(self.owner, channel_hourly_limit="90")
        # apps/team/test_team_notify_endpoints.py: the number the team already has by default.
        self.limits(self.owner, source_hourly_limit="12")

        self.assertEqual(
            self.logged(),
            [
                (
                    "owner",
                    "notification_limits_changed",
                    {"limits": {"channel_hourly_limit": {"old": 60, "new": 90, "default": False}}},
                )
            ],
        )
        listing = self.listing(self.rosa)
        self.assertEqual(
            (listing["limits_changed_by"], listing["can_set_limits"]), (self.person(self.owner), True)
        )


class Test_TeamNotificationsFeedListCost(NotifyEndpointsMixin, TestCase):
    def test_a_teammates_feed_list_on_a_team_that_never_had_a_rule_runs_what_reading_their_own_settings_ran(
        self,
    ):
        self.own_setting(self.rosa, self.city, "email")
        # apps/team/test_team_notify_endpoints.py: the first feed list fills what every later one reads.
        self.feed_list(self.rosa)
        sql, commands = self.record(self.rosa, "/reader/feeds", {})
        with patch(
            "apps.reader.views.feed_notifications",
            side_effect=lambda user: MUserFeedNotification.feeds_for_user(user.pk),
        ):
            own_sql, own_commands = self.record(self.rosa, "/reader/feeds", {})

        self.assertEqual(in_any_order(sql), in_any_order(own_sql))
        self.assertEqual(sorted(commands), sorted(own_commands))

        # apps/team/test_team_notify_endpoints.py: once the team has a rule, one Redis call reads the entries of the
        # team sites she sees, and one query who made the rules that reach her.
        self.save(self.owner, self.city_hall, trigger="every", phone=True)
        self.feed_list(self.rosa)
        sql, commands = self.record(self.rosa, "/reader/feeds", {})
        self.assertEqual(len(sql), len(own_sql) + 1)
        added = [command for command in commands if command not in own_commands]
        self.assertEqual([command[1] for command in added], ["HMGET"])
