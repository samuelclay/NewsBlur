"""Team sites on the owner's account (apps/team/sites.py add_team_site and remove_team_site): a site enters or leaves a
team folder in one way, the owner's subscription holds it while no folder of the owner's own places it, and the
paths that file, delete or mute the owner's subscriptions leave it alone."""

from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.feed_import.models import OPMLImporter
from apps.profile.models import Profile
from apps.profile.tasks import CleanupUser
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed, MFetchHistory, merge_feeds
from apps.social.models import MActivity
from apps.statistics.rtrending_subscriptions import RTrendingSubscription
from apps.team.lifecycle import settle_parking
from apps.team.models import TeamActivity, TeamFeed, TeamMember
from apps.team.sites import add_team_site, remove_team_site
from apps.team.tasks import SettleTeamParking
from apps.team.test_folder_callers import TeamFolderCallersMixin
from apps.team.tests import PLANS
from utils import json_functions as json


class TeamSitesMixin(TeamFolderCallersMixin):
    """apps/team/test_sites.py: Harbor Dispatch as TeamFolderCallersMixin makes it, with the after commit work of a
    site joining a team kept off the shared Redis, and every reload a change publishes recorded."""

    def setUp(self):
        super().setUp()
        for target, attribute in (
            (Feed, "setup_feed_for_premium_subscribers"),
            (Feed, "schedule_feed_fetch_immediately"),
            (RTrendingSubscription, "add_subscription"),
        ):
            self.patch(target, attribute)
        self.published = self.patch(redis.Redis, "publish")

    def own_folders_of(self, user):
        return json.decode(UserSubscriptionFolders.objects.get(user=user).folders)

    def own_folder_feed_ids(self, user):
        return set(UserSubscriptionFolders.objects.get(user=user).flat())

    def seat(self, user):
        return TeamMember.objects.get(team=self.team, user=user)

    def subscribed(self, user):
        """{feed_id: active} of the person's subscriptions."""
        return dict(UserSubscription.objects.filter(user=user).values_list("feed_id", "active"))

    def team_feed_ids(self, folder):
        return list(
            TeamFeed.objects.filter(team_folder=folder).order_by("pk").values_list("feed_id", flat=True)
        )

    def reloaded(self):
        """The accounts told to load their feed list again since the last call."""
        usernames = {call.args[0] for call in self.published.call_args_list if call.args[1] == "reload:feeds"}
        self.published.reset_mock()
        return usernames

    def choose(self, user, *feeds):
        data = {"approved_feeds": [feed.pk for feed in feeds]}
        if not feeds:
            data["mute_all"] = "true"
        return self.reader_post(user, "save_feed_chooser", **data)


class Test_TeamSitesAdd(TeamSitesMixin, TestCase):
    def test_a_manager_adds_a_site_the_owner_follows_for_the_team_outside_their_own_folders(self):
        courts = self.site("courts")

        self.assertIsNone(self.committed(add_team_site, self.seat(self.marta), self.city_hall, courts))
        # apps/team/test_sites.py: the owner adding the same site again, from a list loaded before marta's add.
        self.assertIsNone(add_team_site(self.seat(self.owner), self.city_hall, courts))

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, courts.pk])
        self.assertTrue(self.subscribed(self.owner)[courts.pk])
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk]}])
        self.assertFalse(MActivity.objects(user_id=self.owner.pk, category="feedsub"))
        added = TeamActivity.objects.get(team=self.team, action="site_added", details__feed_id=courts.pk)
        self.assertEqual((added.actor, added.details["folder_path"]), (self.marta, ["City Hall"]))

        CleanupUser(self.owner.pk)

        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk]}])
        self.assertTrue(self.subscribed(self.owner)[courts.pk])
        self.assertEqual(
            self.feed_list(self.rosa, flat=True)["flat_folders"]["Harbor Dispatch - City Hall"],
            [self.city.pk, courts.pk],
        )

    def test_a_member_adds_and_removes_team_sites_while_a_former_teammate_or_other_team_cannot(self):
        # apps/team/test_sites.py: flat-team principle — every active teammate adds and removes team sites, even
        # when the legacy members_edit_folders column is False; former teammates and other teams are refused.
        self.stop_member_folder_edits()
        courts = self.site("courts")
        marta_seat = self.seat(self.marta)
        self.leave(self.marta)
        outsider = self.reader("outsider")
        other_team = self.create_team(outsider, "Elsewhere")
        outsider_seat = TeamMember.objects.get(team=other_team, user=outsider)

        for seat, reason in ((marta_seat, "not_allowed"), (outsider_seat, "not_found")):
            with self.subTest(user=seat.user.username):
                self.assertEqual(add_team_site(seat, self.city_hall, courts), reason)
                self.assertEqual(remove_team_site(seat, self.city_hall, self.city), reason)

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk])
        self.assertFalse(UserSubscription.objects.filter(feed=courts).exists())
        self.assertTrue(self.subscribed(self.owner)[self.city.pk])

        self.assertIsNone(add_team_site(self.seat(self.rosa), self.city_hall, courts))
        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, courts.pk])
        self.assertTrue(self.subscribed(self.owner)[courts.pk])
        self.assertIsNone(remove_team_site(self.seat(self.rosa), self.city_hall, courts))
        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk])
        self.assertNotIn(courts.pk, self.subscribed(self.owner))

    def test_newsletters_briefings_and_private_feeds_stay_personal(self):
        newsletter = Feed.objects.create(feed_address="newsletter:marta-letters", feed_title="Letters")
        briefing = Feed.objects.create(
            feed_address="daily-briefing:%s" % self.marta.pk, feed_title="Briefing"
        )
        private = Feed.objects.create(
            feed_address="https://city.example/feed.xml?token=marta", branch_from_feed=self.city
        )

        for feed, reason in (
            (newsletter, "newsletter"),
            (briefing, "daily_briefing"),
            (private, "private_branch"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(add_team_site(self.seat(self.marta), self.city_hall, feed), reason)
                self.assertFalse(TeamFeed.objects.filter(feed=feed).exists())
                self.assertNotIn(feed.pk, self.subscribed(self.owner))

    def test_the_team_site_limit_refuses_a_new_site_past_it_and_admits_one_a_teammate_follows(self):
        # apps/team/test_sites.py: the 10,000 sites a team shares, made 4 here: city, harbor and weather are the
        # owner's, and rosa follows tips.
        self.patch(Profile, "PRO_FEED_LIMIT", new=4)
        tips, courts = self.site("tips"), self.site("courts")
        self.follow(self.rosa, tips)

        self.assertEqual(add_team_site(self.seat(self.marta), self.city_hall, courts), "site_limit")
        self.assertIsNone(add_team_site(self.seat(self.marta), self.city_hall, tips))

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, tips.pk])
        self.assertNotIn(courts.pk, self.subscribed(self.owner))
        self.assertTrue(self.subscribed(self.owner)[tips.pk])

    def test_adding_a_site_the_owner_muted_unmutes_it_for_the_team(self):
        courts = self.site("courts")
        UserSubscription.objects.create(
            user=self.owner, feed=courts, active=False, mute_expires_at=self.now + self.days(3)
        )

        self.assertIsNone(add_team_site(self.seat(self.marta), self.city_hall, courts))

        subscription = self.sub(self.owner, courts)
        self.assertEqual((subscription.active, subscription.mute_expires_at), (True, None))

    def test_teammates_who_see_the_folder_are_told_to_reload_and_others_are_not(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        courts = self.site("courts")
        self.reloaded()

        self.committed(add_team_site, self.seat(self.marta), legal, courts)
        self.assertEqual(self.reloaded(), {"owner", "rosa"})

        self.committed(remove_team_site, self.seat(self.marta), legal, courts)
        self.assertEqual(self.reloaded(), {"owner", "rosa"})

        self.committed(add_team_site, self.seat(self.marta), self.city_hall, courts)
        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})


class Test_TeamSitesRemove(TeamSitesMixin, TestCase):
    def test_a_site_leaving_its_last_team_folder_ends_the_owners_subscription_unless_they_file_it(self):
        ports = self.team_folder("Ports", feeds=[self.city])
        self.assertEqual(remove_team_site(self.seat(self.marta), ports, self.weather), "not_found")
        self.feed_list(self.rosa)

        self.assertIsNone(self.committed(remove_team_site, self.seat(self.marta), self.root, self.harbor))
        self.assertNotIn(self.harbor.pk, self.subscribed(self.owner))
        self.assertEqual(self.feed_list(self.rosa, flat=True)["flat_folders"]["Harbor Dispatch"], [])

        self.assertIsNone(remove_team_site(self.seat(self.marta), self.city_hall, self.city))
        self.assertTrue(self.subscribed(self.owner)[self.city.pk])

        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.city.pk]}])
        self.assertIsNone(remove_team_site(self.seat(self.marta), ports, self.city))
        self.assertTrue(self.subscribed(self.owner)[self.city.pk])
        removed = TeamActivity.objects.filter(team=self.team, action="site_removed").order_by("pk")
        self.assertEqual(
            [(entry.actor, entry.details["feed_id"]) for entry in removed],
            [(self.marta, self.harbor.pk), (self.marta, self.city.pk), (self.marta, self.city.pk)],
        )


class Test_TeamSitesOnTheOwnersAccount(TeamSitesMixin, TestCase):
    def test_deleting_a_private_copy_or_the_folder_holding_it_keeps_the_teams_site(self):
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}, {"Mine": [self.city.pk]}])

        self.reader_post(self.owner, "delete_feed", feed_id=self.harbor.pk, in_folder="Desk")
        self.reader_post(self.owner, "delete_folder", folder_name="Mine", in_folder="", feed_id=self.city.pk)

        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk]}])
        self.assertEqual(
            self.subscribed(self.owner), {self.city.pk: True, self.harbor.pk: True, self.weather.pk: True}
        )

        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        self.reader_post(
            self.owner,
            "delete_feeds_by_folder",
            feeds_by_folder=json.encode([[self.harbor.pk, "Desk"], [self.weather.pk, "Desk"]]),
        )

        self.assertEqual(self.subscribed(self.owner), {self.city.pk: True, self.harbor.pk: True})
        # apps/team/test_sites.py: a teammate's own copy of a team site is theirs to delete.
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk]}])
        self.reader_post(self.rosa, "delete_feed", feed_id=self.harbor.pk, in_folder="Mine")
        self.assertEqual(self.subscribed(self.rosa), {})

    def test_deleting_every_site_or_replacing_them_keeps_the_teams_sites(self):
        self.assertEqual(self.client_for(self.owner).post("/profile/delete_all_sites").status_code, 200)

        self.assertEqual(self.subscribed(self.owner), {self.city.pk: True, self.harbor.pk: True})
        self.assertEqual(self.own_folders_of(self.owner), [])

        self.follow(self.owner, self.weather)
        OPMLImporter("", self.owner).clear_feeds()

        self.assertEqual(self.subscribed(self.owner), {self.city.pk: True, self.harbor.pk: True})

    def test_a_feed_order_that_leaves_out_the_team_sites_is_saved(self):
        # apps/team/test_sites.py: six team sites, more than the five a posted order may leave out.
        self.add_sites(self.city_hall, *(self.site("ward-%s" % number) for number in range(4)))
        order = [{"Desk": [self.weather.pk]}]

        response = self.reader_post(self.owner, "save_feed_order", folders=json.encode(order))

        self.assertNotEqual(response.get("code"), -1)
        self.assertEqual(self.own_folders_of(self.owner), order)

    def test_a_feed_order_missing_team_sites_the_owner_also_files_is_refused(self):
        # apps/team/test_sites.py: six team sites the owner files in Desk too, more than the five a posted order may
        # leave out.
        wards = [self.site("ward-%s" % number) for number in range(6)]
        self.add_sites(self.city_hall, *wards)
        filed = [{"Desk": [self.weather.pk] + [ward.pk for ward in wards]}]
        self.own_folders(self.owner, filed)

        response = self.reader_post(
            self.owner, "save_feed_order", folders=json.encode([{"Desk": [self.weather.pk]}])
        )

        self.assertEqual(response.get("code"), -1)
        self.assertEqual(self.own_folders_of(self.owner), filed)

    def test_the_feed_chooser_never_mutes_a_team_site(self):
        brief, tips, desk = self.site("brief"), self.site("tips"), self.site("desk")
        self.team_folder("Legal", audience=[self.rosa], feeds=[brief])
        self.follow(self.rosa, self.harbor, brief, tips)
        # apps/team/test_sites.py: brief is in a folder tomas doesn't see, so his copy is a site of his own.
        self.follow(self.tomas, brief, desk)

        self.choose(self.owner)
        self.choose(self.rosa, tips)
        self.choose(self.tomas, desk)

        self.assertEqual(
            self.subscribed(self.owner),
            {self.city.pk: True, self.harbor.pk: True, brief.pk: True, self.weather.pk: False},
        )
        self.assertEqual(self.subscribed(self.rosa), {self.harbor.pk: True, brief.pk: True, tips.pk: True})
        self.assertEqual(self.subscribed(self.tomas), {brief.pk: False, desk.pk: True})

    def test_team_sites_left_out_of_the_owners_choice_keep_their_room(self):
        # apps/team/test_sites.py: room for 3 sites, taken by the team's city and harbor and the owner's weather.
        self.patch(Profile, "PRO_FEED_LIMIT", new=3)
        tips = self.site("tips")
        UserSubscription.objects.create(user=self.owner, feed=tips, active=False)

        response = self.choose(self.owner, self.weather, tips)

        self.assertEqual(
            self.subscribed(self.owner),
            {self.city.pk: True, self.harbor.pk: True, self.weather.pk: True, tips.pk: False},
        )
        self.assertIn("Harbor Dispatch", response["message"])

    def test_the_sites_of_a_lapsed_team_stay_out_of_the_owners_folders_deletes_and_choices(self):
        # apps/team/test_sites.py: before the lapse's task sets the team's sites aside (apps/team/lifecycle.py), so
        # they are still active for the owner's own choice to leave out.
        with patch.object(SettleTeamParking, "delay"):
            self.lapse(self.owner)
        # apps/team/test_sites.py: a lapse returns an owner who pays for Archive on their own to it at once
        # (apps/team/grants.py release_team_pro).
        Profile.objects.filter(user=self.owner).update(**PLANS["archive"])
        owner = User.objects.get(pk=self.owner.pk)

        CleanupUser(owner.pk)
        self.choose(owner, self.weather)
        self.reader_post(owner, "delete_folder", folder_name="Desk", in_folder="", feed_id=self.weather.pk)

        self.assertEqual(self.own_folders_of(owner), [])
        self.assertEqual(self.subscribed(owner), {self.city.pk: True, self.harbor.pk: True})
        self.assertEqual(
            add_team_site(self.seat(self.owner), self.city_hall, self.site("courts")), "team_inactive"
        )

        # apps/team/test_sites.py: then set aside, muted and still in none of the owner's folders.
        settle_parking(self.team.pk)
        CleanupUser(owner.pk)
        self.assertEqual(self.own_folders_of(owner), [])
        self.assertEqual(self.subscribed(owner), {self.city.pk: False, self.harbor.pk: False})

    def test_collecting_orphans_files_none_of_the_teams_sites(self):
        loose = self.site("loose")
        self.follow(self.owner, loose)

        UserSubscription.collect_orphan_feeds(self.owner)

        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk]}, loose.pk])

    def test_a_save_that_cannot_settle_its_conflict_keeps_a_team_site(self):
        harbor = self.sub(self.owner, self.harbor)
        weather = self.sub(self.owner, self.weather)

        # apps/team/test_sites.py: the owner follows each feed these rows are moved to already.
        harbor.feed = self.weather
        harbor.save()
        weather.feed = self.city
        weather.save()

        self.assertEqual(self.subscribed(self.owner), {self.city.pk: True, self.harbor.pk: True})


class Test_TeamSitesMerge(TeamSitesMixin, TestCase):
    def test_a_merge_moves_the_teams_site_to_the_surviving_feed_once_per_folder(self):
        # apps/team/test_sites.py: the analytics database the merge clears fetch history from isn't a test one.
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        original, duplicate = self.site("original"), self.site("duplicate")
        self.add_sites(self.city_hall, duplicate)
        ports = self.team_folder("Ports", feeds=[original, duplicate])
        self.feed_list(self.rosa)

        merge_feeds(original.pk, duplicate.pk, force=True)

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, original.pk])
        self.assertEqual(self.team_feed_ids(ports), [original.pk])
        self.assertTrue(self.subscribed(self.owner)[original.pk])
        self.assertNotIn(duplicate.pk, self.subscribed(self.owner))
        flat_folders = self.feed_list(self.rosa, flat=True)["flat_folders"]
        self.assertEqual(flat_folders["Harbor Dispatch - City Hall"], [self.city.pk, original.pk])
        self.assertEqual(flat_folders["Harbor Dispatch - Ports"], [original.pk])


class Test_TeamSitesCost(TeamSitesMixin, TestCase):
    """The paths these guards sit on, measured for accounts on no team with the same setup on the commit before team
    sites were guarded."""

    def account(self, username, plan):
        user = self.reader(username, plan, premium_expire=self.now + self.days(30))
        sites = [self.site("%s-%s" % (username, number)) for number in range(3)]
        self.own_folders(user, [{"Desk": [site.pk for site in sites[:2]]}])
        self.follow(user, sites[2])
        return User.objects.get(pk=user.pk), sites

    def sql_count(self, change):
        with CaptureQueriesContext(connection) as queries:
            change()
        return len(queries.captured_queries)

    def posted(self, user, path, data):
        client = self.client_for(user)
        return self.sql_count(lambda: self.assertEqual(client.post(path, data).status_code, 200))

    def test_an_account_without_pro_and_a_pro_account_on_no_team_run_the_same_queries_as_before(self):
        # apps/team/test_sites.py: save_feed_chooser dropped from 14 to 12 when main removed the two pre-lock count
        # queries (forum #14021), and cleanup rose from 33 to 57 when main's verify_feeds_scheduled began calling
        # feed.count_subscribers() on unscheduled feeds with active_subscribers <= 0 (forum #13966, 3 feeds * 8 SQL).
        before = {"delete_feed": 17, "save_feed_order": 5, "save_feed_chooser": 12, "cleanup": 57}
        # apps/team/test_sites.py: Pro already looks up its team once to fit the choice into a team's room.
        for plan, expected in (("archive", before), ("pro", dict(before, save_feed_chooser=13))):
            counts = {}
            user, sites = self.account("%s-delete" % plan, plan)
            counts["delete_feed"] = self.posted(
                user, "/reader/delete_feed", {"feed_id": sites[0].pk, "in_folder": "Desk"}
            )
            self.assertFalse(UserSubscription.objects.filter(user=user, feed=sites[0]).exists())
            user, sites = self.account("%s-order" % plan, plan)
            counts["save_feed_order"] = self.posted(
                user,
                "/reader/save_feed_order",
                {"folders": json.encode([{"Desk": [sites[1].pk, sites[0].pk]}, sites[2].pk])},
            )
            user, sites = self.account("%s-chooser" % plan, plan)
            counts["save_feed_chooser"] = self.posted(
                user, "/reader/save_feed_chooser", {"approved_feeds": [sites[0].pk, sites[2].pk]}
            )
            self.assertFalse(UserSubscription.objects.get(user=user, feed=sites[1]).active)
            user, sites = self.account("%s-cleanup" % plan, plan)
            counts["cleanup"] = self.sql_count(lambda: CleanupUser(user.pk))
            self.assertIn(sites[2].pk, self.own_folder_feed_ids(user))
            with self.subTest(plan=plan):
                self.assertEqual(counts, expected)
