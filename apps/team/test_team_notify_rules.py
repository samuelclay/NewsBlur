"""A team's notification rules as the send path will read them (apps/team/notify_rules.py): the rule map, its cache,
the marker rows that tell the feed fetcher which team sites have rules, a feed merge, and the owner's limits.

Ways this can fail, listed before the code:
- a narrowed folder's rule reaches someone outside it, or a chosen person who no longer gets the folder;
- someone who left is a recipient;
- an inner rule doesn't replace the outer, or Off doesn't stop it;
- a site in two folders loses a chain;
- a site's own rule doesn't replace both chains, or its Off doesn't quiet them;
- a change is served from an older map;
- choices count on a required rule, or don't come back once it is optional again;
- a marker is missing after a site joins a covered folder, or left after the site, folder or rule goes;
- a team that never had a rule does more on a folder change than it did;
- a lapsed team keeps markers, or a revived one doesn't get them back, or a team deleted with its owner's account
  leaves its markers;
- a marker a lost sync left out, or a deleted team's left behind, stays that way past the hourly resync;
- a feed merge loses a site rule or marker;
- the previous release crashes on a marker, or the staff monitor counts one as a setting and its team as a user;
- building the map costs more than its fixed queries;
- a team made before the limit columns reads anything but the defaults;
- a rule's frequency is outside step 10's five."""

import datetime

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.notifications.models import MUserFeedNotification, NotificationFrequency
from apps.rss_feeds.models import Feed, MFetchHistory, merge_feeds
from apps.team.grants import activate_team, deactivate_team
from apps.team.lifecycle import end_team_with_owner
from apps.team.models import (
    Team,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamNotificationChoice,
    TeamNotificationRule,
    TeamNotificationRulePerson,
)
from apps.team.notify_rules import (
    rule_entries,
    rule_map_key,
    rules_changed,
    team_limits,
    team_rule_map,
)
from apps.team.sites import add_team_site, remove_team_site
from apps.team.test_team_notifications import TeamNotificationsMixin

# apps/team/test_team_notify_rules.py: this file's block of account, site and team ids. Team ids are in it too, since
# the rule map and the marker rows are kept under the team's id in the Redis and Mongo the dev server shares.
NOTIFY_RULES_IDS = (("auth_user", 947000), ("feeds", 994007000), ("team_team", 947000))
FIRST_TEAM_ID = 947000
# apps/team/test_team_notify_rules.py: a team id in the block that no test team gets, for markers of a deleted team.
GONE_TEAM_ID = FIRST_TEAM_ID + 999
EVERYONE = ["marta", "owner", "rosa", "tomas"]


class NotifyRulesMixin(TeamNotificationsMixin):
    """apps/team/test_team_notify_rules.py: Harbor Dispatch as TeamNotificationsMixin has it: harbor in the team's top
    level folder, city in City Hall, which everyone sees, and rival in Competitors, which only marta and the owner see.
    Rules are written as a rule save writes them, under the team row lock with rules_changed in the transaction, and
    what that queues runs once it commits, marker syncs in place."""

    first_ids = NOTIFY_RULES_IDS

    def setUp(self):
        super().setUp()
        self.delete_rule_state()
        self.addCleanup(self.delete_rule_state)
        self.competitors = TeamFolder.objects.get(team=self.team, title="Competitors")

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-GONE_TEAM_ID).delete()
        for pattern in ("team:nmap:v1:947[0-9][0-9][0-9]:*", "team:nsync:947[0-9][0-9][0-9]"):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def fresh_team(self):
        return Team.objects.get(pk=self.team.pk)

    def locked_change(self, change):
        """A change to the team's rules in its own transaction under the team row lock, with what it queued for after
        its commit run in place."""

        def run():
            with transaction.atomic():
                Team.objects.select_for_update().get(pk=self.team.pk)
                return change()

        return self.committed(run)

    def rule(self, place, trigger="every", audience="everyone", people=(), **fields):
        """A rule on a team folder, or on a site."""
        on = {"team_folder": place} if isinstance(place, TeamFolder) else {"feed": place}

        def save():
            rule = TeamNotificationRule.objects.create(
                team_id=self.team.pk, trigger=trigger, audience=audience, **on, **fields
            )
            for person in people:
                TeamNotificationRulePerson.objects.create(rule=rule, user=person)
            rules_changed(self.team.pk)
            return rule

        return self.locked_change(save)

    def change_rule(self, rule, people=None, **fields):
        def save():
            TeamNotificationRule.objects.filter(pk=rule.pk).update(**fields)
            if people is not None:
                TeamNotificationRulePerson.objects.filter(rule=rule).delete()
                for person in people:
                    TeamNotificationRulePerson.objects.create(rule=rule, user=person)
            rules_changed(self.team.pk)

        self.locked_change(save)

    def delete_rule(self, rule):
        def delete():
            TeamNotificationRule.objects.filter(pk=rule.pk).delete()
            rules_changed(self.team.pk)

        self.locked_change(delete)

    def choose(self, user, rule, **offs):
        """A teammate's choice on a rule, written as a choice save writes one, raising the team's
        notifications_version in its transaction."""

        def save():
            TeamNotificationChoice.objects.update_or_create(rule=rule, user=user, defaults=offs)
            Team.bump_notifications_version(self.team.pk)

        self.locked_change(save)

    def reach(self):
        """{site title: [(where the rule sits, the usernames it reaches)]} of the team's rule map, a rule's place named
        by its folder's title, "top level" for the team's top level folder, or "site"."""
        rule_map = team_rule_map(self.fresh_team())
        usernames = dict(TeamMember.objects.filter(team=self.team).values_list("user_id", "user__username"))
        folders = dict(TeamFolder.objects.filter(team=self.team).values_list("pk", "title"))
        sites = dict(Feed.objects.filter(pk__in=rule_map).values_list("pk", "feed_title"))

        def place(entry):
            kind, place_id = entry.place
            return "site" if kind == "site" else folders[place_id] or "top level"

        return {
            sites[feed_id]: [
                (place(entry), sorted(usernames[user_id] for user_id in entry.recipient_ids))
                for entry in site_entries
            ]
            for feed_id, site_entries in rule_map.items()
        }

    def entries(self, feed):
        """The site's entries as the send path reads them (rule_entries)."""
        return rule_entries(self.fresh_team(), [feed.pk]).get(feed.pk, [])

    def markers(self, team_id=None):
        """The titles of the sites the team's markers are on, or the id of a site that is gone."""
        feed_ids = list(MUserFeedNotification.objects(user_id=-(team_id or self.team.pk)).distinct("feed_id"))
        titles = dict(Feed.objects.filter(pk__in=feed_ids).values_list("pk", "feed_title"))
        return sorted(titles.get(feed_id, str(feed_id)) for feed_id in feed_ids)

    def owner_seat(self):
        return TeamMember.objects.get(team=self.team, user=self.owner)


class Test_TeamNotificationRuleMap(NotifyRulesMixin, TestCase):
    def test_an_inner_folders_rule_replaces_the_outer_one_and_off_quiets_every_rule_above_it(self):
        council = self.site("council")
        council_folder = self.team_folder("Council", parent=self.city_hall, feeds=[council])
        self.rule(self.root, phone=True)
        self.rule(self.city_hall, trigger="focus", email=True)

        self.assertEqual(
            self.reach(),
            {
                "harbor": [("top level", EVERYONE)],
                "city": [("City Hall", EVERYONE)],
                "council": [("City Hall", EVERYONE)],
                "rival": [("top level", ["marta", "owner"])],
            },
        )

        self.rule(council_folder, trigger="off")
        self.assertNotIn("council", self.reach())
        self.assertEqual(self.reach()["city"], [("City Hall", EVERYONE)])

    def test_a_site_in_two_folders_gets_the_nearest_rule_of_each_chain_and_one_rule_once(self):
        self.add_sites(self.competitors, self.city)
        self.team_folder("Wire", feeds=[self.harbor])
        self.rule(self.root, email=True)
        self.rule(self.city_hall, browser=True)
        self.rule(self.competitors, phone=True)

        reach = self.reach()

        self.assertEqual(reach["city"], [("City Hall", EVERYONE), ("Competitors", ["marta", "owner"])])
        # apps/team/test_team_notify_rules.py: harbor sits in the top level folder and in Wire, whose nearest rule is
        # the top level folder's too, which reaches it once.
        self.assertEqual(reach["harbor"], [("top level", EVERYONE)])

    def test_a_sites_own_rule_replaces_the_rules_of_every_folder_holding_it_and_its_off_quiets_them(self):
        self.add_sites(self.competitors, self.city)
        self.rule(self.city_hall, browser=True)
        self.rule(self.competitors, phone=True)
        site_rule = self.rule(self.city, email=True)

        self.assertEqual(self.reach()["city"], [("site", EVERYONE)])

        self.change_rule(site_rule, trigger="off")
        self.assertEqual(self.reach(), {"rival": [("Competitors", ["marta", "owner"])]})

    def test_a_rule_reaches_only_seat_holders_who_see_the_folder_whatever_its_audience(self):
        self.rule(self.root, phone=True)
        self.rule(self.city_hall, audience="chosen", people=[self.rosa, self.marta], browser=True)
        # apps/team/test_team_notify_rules.py: rosa was assigned to Competitors, which she doesn't see.
        for person in (self.rosa, self.marta):
            TeamFolderMember.objects.create(
                team_folder=self.competitors, user=person, kind=TeamFolderMember.KIND_ASSIGNED
            )
        Team.bump_folders_version(self.team.pk)
        self.rule(self.competitors, audience="assigned", email=True)

        self.assertEqual(
            self.reach(),
            {
                "harbor": [("top level", EVERYONE)],
                "city": [("City Hall", ["marta", "rosa"])],
                "rival": [("Competitors", ["marta"])],
            },
        )

        narrowed = self.team_post(
            self.owner,
            "folders/audience",
            folder_id=self.city_hall.pk,
            audience="chosen",
            user_ids=[self.rosa.pk],
        )
        self.assertEqual(narrowed["code"], 1)
        self.assertEqual(self.reach()["city"], [("City Hall", ["rosa"])])

    def test_someone_who_left_is_reached_by_no_rule_even_one_that_chose_them(self):
        self.rule(self.root, phone=True)
        self.rule(self.city_hall, audience="chosen", people=[self.rosa, self.tomas], browser=True)

        self.assertEqual(self.post(self.tomas, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual(
            self.reach(),
            {
                "harbor": [("top level", ["marta", "owner", "rosa"])],
                "city": [("City Hall", ["rosa"])],
                "rival": [("top level", ["marta", "owner"])],
            },
        )

        removed = self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.rosa.pk)
        self.assertEqual(removed["code"], 1)
        self.assertNotIn("city", self.reach())
        self.assertEqual(self.markers(), ["harbor", "rival"])

    def test_a_change_to_a_rule_or_a_choice_is_never_read_from_the_map_cached_before_it(self):
        rule = self.rule(self.city_hall, browser=True)
        self.assertEqual(self.reach()["city"], [("City Hall", EVERYONE)])

        self.change_rule(rule, audience="chosen", people=[self.rosa])
        self.assertEqual(self.reach()["city"], [("City Hall", ["rosa"])])

        self.choose(self.rosa, rule, browser_off=True)
        self.assertEqual(
            [entry.choices for entry in self.entries(self.city)],
            [{self.rosa.pk: [False, False, True, False]}],
        )

    def test_choices_count_on_an_optional_rule_alone_and_come_back_when_it_is_optional_again(self):
        rule = self.rule(self.city_hall, phone=True, browser=True)
        self.choose(self.rosa, rule, phone_off=True)
        self.choose(self.marta, rule, off=True)
        optional_choices = {
            self.rosa.pk: [False, True, False, False],
            self.marta.pk: [True, False, False, False],
        }
        self.assertEqual([entry.choices for entry in self.entries(self.city)], [optional_choices])

        self.change_rule(rule, required=True, required_by=self.marta, required_date=datetime.datetime.now())
        self.assertEqual([(entry.required, entry.choices) for entry in self.entries(self.city)], [(True, {})])

        self.change_rule(rule, required=False, required_by=None, required_date=None)
        self.assertEqual([entry.choices for entry in self.entries(self.city)], [optional_choices])

        # apps/team/test_team_notify_rules.py: a choice is given only for the people the rule reaches.
        self.change_rule(rule, audience="chosen", people=[self.rosa])
        self.assertEqual(
            [entry.choices for entry in self.entries(self.city)],
            [{self.rosa.pk: [False, True, False, False]}],
        )

    def test_building_the_map_costs_the_same_queries_for_a_bigger_team_and_none_once_cached(self):
        def cold_build_queries():
            team = self.fresh_team()
            self.r.delete(rule_map_key(team))
            with CaptureQueriesContext(connection) as queries:
                team_rule_map(team)
            return len(queries)

        rule = self.rule(self.city_hall, audience="chosen", people=[self.rosa], phone=True)
        self.choose(self.rosa, rule, phone_off=True)
        small = cold_build_queries()

        for name in ("Ports", "Courts", "Schools"):
            folder = self.team_folder(name, assigned=[self.tomas], feeds=[self.site(name.lower())])
            rule = self.rule(folder, audience="chosen", people=[self.rosa, self.tomas], email=True)
            self.choose(self.tomas, rule, email_off=True)
        self.rule(self.harbor, audience="assigned", browser=True)
        self.rule(self.competitors, audience="chosen", people=[self.marta], phone=True)

        self.assertEqual(cold_build_queries(), small)
        team = self.fresh_team()
        team_rule_map(team)
        with self.assertNumQueries(0):
            team_rule_map(team)
            rule_entries(team, [self.city.pk, self.rival.pk])


class Test_TeamNotificationMarkers(NotifyRulesMixin, TestCase):
    def test_markers_follow_the_sites_rules_cover_as_sites_folders_and_rules_change(self):
        city_rule = self.rule(self.city_hall, phone=True)
        self.assertEqual(self.markers(), ["city"])

        council = self.site("council")
        self.assertIsNone(self.committed(add_team_site, self.owner_seat(), self.city_hall, council))
        self.assertEqual(self.markers(), ["city", "council"])

        self.assertIsNone(self.committed(remove_team_site, self.owner_seat(), self.city_hall, self.city))
        self.assertEqual(self.markers(), ["council"])

        self.rule(self.competitors, browser=True)
        self.assertEqual(self.markers(), ["council", "rival"])

        deleted = self.team_post(self.owner, "folders/delete", folder_id=self.competitors.pk)
        self.assertEqual(deleted["code"], 1)
        self.assertEqual(self.markers(), ["council"])

        self.delete_rule(city_rule)
        self.assertEqual(self.markers(), [])

    def test_a_folder_change_on_a_team_that_never_had_a_rule_queues_no_marker_sync(self):
        from apps.team.tasks import SyncTeamNotificationMarkers

        self.assertIsNone(
            self.committed(add_team_site, self.owner_seat(), self.city_hall, self.site("council"))
        )

        self.assertFalse(SyncTeamNotificationMarkers.delay.called)
        self.assertIsNone(self.fresh_team().notifications_version)

    def test_a_lapsed_team_has_no_markers_and_a_revived_one_gets_them_back(self):
        self.rule(self.city_hall, phone=True)
        self.assertEqual(self.markers(), ["city"])

        self.committed(lambda: deactivate_team(self.fresh_team()))
        self.assertEqual(self.markers(), [])

        self.committed(lambda: activate_team(self.fresh_team()))
        self.assertEqual(self.markers(), ["city"])

    def test_a_team_deleted_with_its_owners_account_leaves_no_markers(self):
        self.rule(self.city_hall, phone=True)
        for user in (self.marta, self.rosa, self.tomas):
            self.assertEqual(self.post(user, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual(self.markers(), ["city"])

        # apps/team/test_team_notify_rules.py: what deleting the owner's account does to the team
        # (apps/profile/models.py Profile.delete_user), with the account kept, so the cleanup after the test still
        # finds what was written under its id.
        self.assertIsNone(self.committed(end_team_with_owner, self.owner))

        self.assertFalse(Team.objects.filter(pk=self.team.pk).exists())
        self.assertEqual(self.markers(), [])

    def test_the_hourly_resync_puts_back_a_marker_a_lost_sync_left_out(self):
        from apps.team.tasks import ResyncTeamNotificationMarkers

        self.rule(self.city_hall, phone=True)
        MUserFeedNotification.objects(user_id=-self.team.pk).delete()

        ResyncTeamNotificationMarkers.apply().get()

        self.assertEqual(self.markers(), ["city"])

    def test_the_hourly_resync_removes_the_markers_of_a_team_that_is_gone(self):
        from apps.team.tasks import ResyncTeamNotificationMarkers

        MUserFeedNotification.objects.create(user_id=-GONE_TEAM_ID, feed_id=self.city.pk)

        ResyncTeamNotificationMarkers.apply().get()

        self.assertEqual(self.markers(GONE_TEAM_ID), [])

    def test_a_feed_merge_moves_the_sites_rule_and_its_marker_to_the_surviving_feed(self):
        # apps/team/test_team_notify_rules.py: the analytics database the merge clears fetch history from isn't a test
        # one.
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        original, duplicate = self.site("original"), self.site("duplicate")
        self.add_sites(self.city_hall, duplicate)
        rule = self.rule(duplicate, email=True)
        self.assertEqual(self.markers(), ["duplicate"])

        self.committed(merge_feeds, original.pk, duplicate.pk, force=True)

        self.assertEqual(TeamNotificationRule.objects.get(pk=rule.pk).feed_id, original.pk)
        self.assertEqual(self.reach(), {"original": [("site", EVERYONE)]})
        self.assertEqual(self.markers(), ["original"])

    def test_the_send_loop_passes_over_a_marker_and_sends_each_persons_own_setting(self):
        self.rule(self.root, phone=True)
        self.assertEqual(self.markers(), ["city", "harbor", "rival"])
        self.story(self.harbor, "Harbor fair")
        self.own_setting(self.rosa, self.harbor, "ios")

        self.assertEqual(self.push(self.harbor), {"rosa": ["iphone"]})

    def test_the_staff_monitor_counts_no_marker_as_a_setting_nor_its_team_as_a_user(self):
        self.own_setting(self.rosa, self.harbor, "ios")
        before = self.client_for(None).get("/monitor/notifications").content

        self.rule(self.root, phone=True)
        self.assertEqual(self.markers(), ["city", "harbor", "rival"])

        self.assertEqual(self.client_for(None).get("/monitor/notifications").content, before)
        marker = MUserFeedNotification.objects.get(user_id=-self.team.pk, feed_id=self.harbor.pk)
        self.assertIn("team %s" % self.team.pk, str(marker))


class Test_TeamNotificationRuleColumns(NotifyRulesMixin, TestCase):
    def test_a_team_with_no_limits_set_reads_newsblurs_defaults_with_no_query(self):
        team = self.fresh_team()

        with self.assertNumQueries(0):
            limits = team_limits(team)

        # apps/team/test_team_notify_rules.py: the owner's decided defaults (call 8 and the per rule hour of step 10).
        self.assertEqual(
            limits,
            {
                "notify_hourly_limit": 20,
                "notify_fetch_limit": 3,
                "channel_hourly_limit": 60,
                "channel_fetch_limit": 10,
                "source_hourly_limit": 12,
            },
        )
        Team.objects.filter(pk=self.team.pk).update(notify_hourly_limit=30)
        self.assertEqual(team_limits(self.fresh_team())["notify_hourly_limit"], 30)

    def test_a_rule_takes_each_of_step_10s_frequencies_and_no_other(self):
        rule = self.rule(self.city_hall, phone=True)

        for frequency in NotificationFrequency:
            TeamNotificationRule.objects.filter(pk=rule.pk).update(frequency=frequency.name)
            self.assertEqual(TeamNotificationRule.objects.get(pk=rule.pk).frequency, frequency.name)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TeamNotificationRule.objects.filter(pk=rule.pk).update(frequency="hourly")
