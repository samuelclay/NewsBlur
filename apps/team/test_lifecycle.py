"""What a team's state does when a seat ends, when the team lapses or comes back, and when its owner deletes their
account (apps/team/lifecycle.py): a seat that ends leaves nothing of the team on the person's account, a lapse sets
the team's sites aside with their state kept, a revival brings back what it set aside, and an owner can't delete an
account others still read the team through."""

import datetime
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.test import TestCase

from apps.analyzer.models import MClassifierTitle
from apps.api import social_auth
from apps.profile import views as profile_views
from apps.profile.models import Profile, SocialIdentity
from apps.reader.models import RUserStory, UserSubscription
from apps.rss_feeds.models import MFetchHistory, merge_feeds
from apps.team import lifecycle
from apps.team.models import Team, TeamMember, TeamParkedSite, TeamParking, TeamProGrant
from apps.team.tasks import SettleTeamParking, TeamProGrants
from apps.team.test_marking import MarkingMixin
from utils import json_functions as json

# apps/team/test_lifecycle.py: the first ids these tests give accounts, sites and teams, a block no other test uses.
# Teams start there too, so the team's keys in the Redis the dev server shares (apps/team/reads.py) are these tests'
# own, which deleting a team clears.
OWN_FIRST_IDS = (("auth_user", 921000), ("feeds", 992001000), ("team_team", 921000))


class LifecycleMixin(MarkingMixin):
    """apps/team/test_lifecycle.py: Harbor Dispatch as MarkingMixin has it: City Hall (city) and harbor that everyone
    sees, rival in Competitors, which only marta, a manager, and the owner see, and the owner's own Desk (weather).
    rosa and tomas are members."""

    first_ids = OWN_FIRST_IDS

    def setUp(self):
        super().setUp()
        # apps/team/test_lifecycle.py: the task runs in place with what each of its steps queues for after its own
        # commit, as a worker's commits would run it.
        self.patch(
            SettleTeamParking,
            "delay",
            side_effect=lambda team_id: self.committed(lifecycle.settle_parking, team_id),
        )

    def pays_for_premium(self, user):
        """The person pays for Premium on their own, so their own sites stay active when team Pro ends."""
        Profile.objects.filter(user=user).update(premium_expire=self.now + self.days(30))
        TeamProGrant.objects.filter(user=user).update(own_tier=TeamProGrant.TIER_PREMIUM)

    def rows(self, user):
        """{feed_id: (active, mute_expires_at)} of the person's subscriptions."""
        return {
            feed_id: (active, mute_expires_at)
            for feed_id, active, mute_expires_at in UserSubscription.objects.filter(user=user).values_list(
                "feed_id", "active", "mute_expires_at"
            )
        }

    def top_level_titles(self, response):
        return {title for item in response["folders"] if isinstance(item, dict) for title in item}

    def parked(self):
        """{feed_id: (account, mute_expires_at)} of what the team's lapse set aside."""
        return {
            record.feed_id: (record.user_id, record.mute_expires_at)
            for record in TeamParkedSite.objects.filter(team=self.team)
        }


class Test_LeavingTheTeam(LifecycleMixin, TestCase):
    def test_a_teammate_who_leaves_keeps_nothing_of_the_team_and_has_their_own_copy_back_counted_afresh(self):
        # rosa follows harbor on her own, in a folder of hers, and read one of its stories there before it was a
        # team site. Her own City Hall shares a title with the team's.
        self.pays_for_premium(self.rosa)
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk]}, {"City Hall": []}])
        tides = self.story(self.harbor, "Harbor tides", days_ago=3)
        self.story(self.harbor, "Harbor ferry", days_ago=2)
        vote = self.story(self.city, "Council vote", days_ago=1)
        RUserStory.mark_read(self.rosa.pk, self.harbor.pk, tides.story_hash)
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(
            user_title="My Harbor", unread_count_neutral=7, needs_unread_recalc=False
        )
        self.mark_read(self.rosa, vote)
        Profile.objects.filter(user=self.rosa).update(
            collapsed_folders=json.encode(["Harbor Dispatch", "City Hall", "Mine"]),
            view_settings=json.encode(
                {
                    "river:Harbor Dispatch - City Hall": {"o": "oldest"},
                    "river:City Hall": {"l": "split"},
                    "river:Mine": {"o": "oldest"},
                    str(self.harbor.pk): {"r": "all"},
                }
            ),
        )

        self.leave(self.rosa)

        listed = self.feed_list(self.rosa)
        self.assertEqual(self.top_level_titles(listed), {"Mine", "City Hall"})
        feeds = {int(feed_id): feed for feed_id, feed in listed["feeds"].items()}
        self.assertEqual(set(feeds), {self.harbor.pk})
        # Her own copy holds harbor again, counted from her own reading: Harbor ferry is all she hasn't read.
        self.assertEqual((feeds[self.harbor.pk]["feed_title"], feeds[self.harbor.pk]["nt"]), ("My Harbor", 1))
        self.assertEqual(set(self.rows(self.rosa)), {self.harbor.pk})
        self.assertEqual(self.titles(self.reader_get(self.rosa, "read_stories")["stories"]), ["Harbor tides"])

        # The team keeps her read, and who made it.
        owners_view = self.reader_get(self.owner, "feed/%s" % self.city.pk, read_filter="all")
        self.assertEqual(self.read_states(owners_view["stories"]), {"Council vote": 1})
        self.assertEqual([reader for reader, _ in owners_view["stories"][0]["team_reads"]], [self.rosa.pk])

        profile = Profile.objects.get(user=self.rosa)
        self.assertEqual(json.decode(profile.collapsed_folders), ["City Hall", "Mine"])
        self.assertEqual(
            set(json.decode(profile.view_settings)), {"river:City Hall", "river:Mine", str(self.harbor.pk)}
        )

    def test_a_teammate_a_manager_removes_is_cleared_of_the_team_as_one_who_leaves(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.mark_read(self.tomas, fair)

        removed = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)

        self.assertEqual(removed["code"], 1)
        self.assertEqual(self.reader_get(self.tomas, "read_stories")["stories"], [])
        self.assertEqual(self.read_set(self.owner, self.harbor), {fair.story_hash})


class LapseMixin(LifecycleMixin):
    """apps/team/test_lifecycle.py: the team also holds pier, which the owner files in Desk too, muted, which rosa
    muted for the team, tides, which she muted for three days, and buoy, whose timed mute ran out an hour ago with
    nobody loading their feed list since. rosa pays for Premium on her own and follows harbor in her folder Mine.
    """

    def setUp(self):
        super().setUp()
        self.pier, self.muted, self.tides, self.buoy = (
            self.site(name) for name in ("pier", "muted", "tides", "buoy")
        )
        self.add_sites(self.city_hall, self.pier, self.muted, self.tides, self.buoy)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk]}])
        self.pays_for_premium(self.rosa)
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk]}])
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(user_title="My Harbor")
        self.assertEqual(self.reader_post(self.rosa, "set_feed_mute", feed_id=self.muted.pk)["code"], 1)
        self.assertEqual(
            self.reader_post(self.rosa, "set_feed_mute", feed_id=self.tides.pk, mute_duration_days=3)["code"],
            1,
        )
        self.tides_until = UserSubscription.objects.get(user=self.owner, feed=self.tides).mute_expires_at
        self.ran_out = datetime.datetime.now() - datetime.timedelta(hours=1)
        UserSubscription.objects.filter(user=self.owner, feed=self.buoy).update(
            active=False, mute_expires_at=self.ran_out
        )

    def team_only(self):
        return [self.city, self.harbor, self.rival, self.muted, self.tides, self.buoy]


class Test_TeamLapse(LapseMixin, TestCase):
    def test_a_lapse_sets_aside_the_sites_held_for_the_team_alone_and_keeps_their_state(self):
        vote = self.story(self.city, "Council vote")
        self.mark_read(self.rosa, vote)
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.city.pk, social_user_id=0, title="council", score=1
        )
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            user_title="Harbor Desk", unread_count_neutral=4
        )
        # rosa's own harbor rested with a count from before it was a team site.
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(
            unread_count_neutral=7, needs_unread_recalc=False
        )
        kept = ("user_title", "unread_count_neutral", "mark_read_date", "last_read_date", "is_trained")
        before = {
            row["feed_id"]: row
            for row in UserSubscription.objects.filter(user=self.owner).values("feed_id", *kept)
        }

        self.lapse(self.owner)

        self.assertEqual(
            {feed_id: active for feed_id, (active, _) in self.rows(self.owner).items()},
            {
                self.city.pk: False,
                self.harbor.pk: False,
                self.rival.pk: False,
                self.muted.pk: False,
                self.tides.pk: False,
                self.buoy.pk: False,
                self.pier.pk: True,
                self.weather.pk: True,
            },
        )
        owner = self.owner.pk
        self.assertEqual(
            self.parked(),
            {
                self.city.pk: (owner, None),
                self.harbor.pk: (owner, None),
                self.rival.pk: (owner, None),
                self.tides.pk: (owner, self.tides_until),
                self.buoy.pk: (owner, self.ran_out),
            },
        )
        self.assertFalse(TeamParking.objects.filter(team=self.team).exists())
        after = {
            row["feed_id"]: row
            for row in UserSubscription.objects.filter(user=self.owner).values("feed_id", *kept)
        }
        self.assertEqual(after, before)
        self.assertEqual(self.read_set(self.owner, self.city), {vote.story_hash})
        self.assertTrue(MClassifierTitle.objects(user_id=self.owner.pk, feed_id=self.city.pk).first())

        # The owner's own feed list no longer has the team's folders, and doesn't end a timed mute the lapse took.
        owners_list = self.feed_list(self.owner)
        self.assertEqual(self.top_level_titles(owners_list), {"Desk"})
        self.assertEqual(self.rows(self.owner)[self.buoy.pk], (False, None))

        # rosa loses the team's folders on her next request, and her own harbor holds the site again, counted afresh
        # from her own reading of a site with no stories.
        rosas_list = self.feed_list(self.rosa)
        self.assertEqual(self.top_level_titles(rosas_list), {"Mine"})
        self.assertEqual(
            {int(feed_id): (feed["feed_title"], feed["nt"]) for feed_id, feed in rosas_list["feeds"].items()},
            {self.harbor.pk: ("My Harbor", 0)},
        )

    def test_a_revival_brings_back_what_the_lapse_set_aside_and_leaves_muted_what_the_team_muted(self):
        self.lapse(self.owner)
        # The owner had no plan of their own, and their account ran out during the lapse (PremiumExpire).
        Profile.objects.get(user=self.owner).deactivate_premium()
        # Who is told to reload once nothing is left set aside, so their feed list shows every site back.
        told_when_back = set()

        def publish(channel, message):
            if message == "reload:feeds" and not TeamParkedSite.objects.filter(team=self.team).exists():
                told_when_back.add(channel)

        with patch.object(redis.Redis, "publish", side_effect=publish):
            self.pay(self.owner, self.now + self.days(30))

        rows = self.rows(self.owner)
        self.assertEqual(
            {feed_id: active for feed_id, (active, _) in rows.items()},
            {
                self.city.pk: True,
                self.harbor.pk: True,
                self.rival.pk: True,
                self.buoy.pk: True,
                self.pier.pk: True,
                self.weather.pk: True,
                self.muted.pk: False,
                self.tides.pk: False,
            },
        )
        self.assertEqual(rows[self.tides.pk][1], self.tides_until)
        self.assertEqual(self.parked(), {})
        self.assertFalse(TeamParking.objects.filter(team=self.team).exists())
        self.assertEqual(told_when_back, {"owner", "marta", "rosa", "tomas"})

        rosas_list = self.feed_list(self.rosa)
        self.assertEqual(self.top_level_titles(rosas_list), {"Mine", "Harbor Dispatch"})
        self.assertEqual(rosas_list["feeds"][str(self.harbor.pk)]["feed_title"], "harbor")

    def test_a_revival_brings_back_only_what_the_teams_shared_site_limit_admits(self):
        self.lapse(self.owner)

        # Active before the parked sites come back: the owner's pier and weather, and rosa's harbor.
        with patch.object(Profile, "PRO_FEED_LIMIT", 5):
            self.pay(self.owner, self.now + self.days(30))

        rows = self.rows(self.owner)
        self.assertEqual(
            {feed.pk: rows[feed.pk][0] for feed in (self.city, self.harbor, self.rival, self.buoy)},
            {self.city.pk: True, self.harbor.pk: True, self.rival.pk: True, self.buoy.pk: False},
        )
        self.assertEqual(self.parked(), {})

    def test_a_site_merged_into_another_during_a_lapse_comes_back_as_the_site_it_was_merged_into(self):
        # apps/team/test_lifecycle.py: the analytics database the merge clears fetch history from isn't a test one.
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        self.lapse(self.owner)
        original = self.site("original")

        merge_feeds(original.pk, self.harbor.pk, force=True)

        self.assertEqual(self.parked().get(original.pk), (self.owner.pk, None))
        self.pay(self.owner, self.now + self.days(30))
        self.assertEqual(self.rows(self.owner)[original.pk], (True, None))


class Test_TeamParkingBatches(LapseMixin, TestCase):
    def stop_after_first_batch(self):
        """A lapse whose task was lost, then a worker that sets aside one batch and stops."""
        self.patch(lifecycle, "PARKING_BATCH_SIZE", new=2)
        with patch.object(SettleTeamParking, "delay"):
            self.lapse(self.owner)
        self.assertEqual(self.parked(), {})

        batches = []
        set_aside = lifecycle._set_aside_batch

        def stopping(team):
            batches.append(team.pk)
            if len(batches) == 2:
                raise RuntimeError("the worker stopped")
            return set_aside(team)

        with patch.object(lifecycle, "_set_aside_batch", side_effect=stopping):
            with self.assertRaises(RuntimeError):
                lifecycle.settle_parking(self.team.pk)
        self.assertEqual(set(self.parked()), {self.city.pk, self.harbor.pk})
        self.assertTrue(TeamParking.objects.filter(team=self.team).exists())

    def test_setting_aside_carries_on_from_the_batch_a_worker_stopped_at(self):
        self.stop_after_first_batch()
        TeamParking.objects.filter(team=self.team).update(
            progress_date=datetime.datetime.now() - datetime.timedelta(minutes=11)
        )

        self.committed(TeamProGrants)

        self.assertEqual(
            set(self.parked()), {self.city.pk, self.harbor.pk, self.rival.pk, self.tides.pk, self.buoy.pk}
        )
        self.assertEqual(
            TeamParkedSite.objects.filter(team=self.team).count(), 5, "a site was set aside twice"
        )
        self.assertFalse(any(self.rows(self.owner)[feed.pk][0] for feed in self.team_only()))
        self.assertFalse(TeamParking.objects.filter(team=self.team).exists())

    def test_a_revival_while_sites_are_being_set_aside_brings_back_those_already_set_aside(self):
        self.stop_after_first_batch()

        self.pay(self.owner, self.now + self.days(30))

        rows = self.rows(self.owner)
        self.assertEqual(
            {feed.pk: rows[feed.pk][0] for feed in (self.city, self.harbor, self.rival)},
            {self.city.pk: True, self.harbor.pk: True, self.rival.pk: True},
        )
        self.assertEqual(rows[self.tides.pk], (False, self.tides_until))
        self.assertEqual(self.parked(), {})
        self.assertFalse(TeamParking.objects.filter(team=self.team).exists())


class Test_OwnerDeletingTheirAccount(LifecycleMixin, TestCase):
    def test_the_owner_of_a_team_others_are_on_cannot_delete_their_account_any_way(self):
        self.owner.set_password("harbor-pass")
        self.owner.save()
        client = self.client_for(self.owner)

        web = client.post("/profile/delete_account", {"password": "harbor-pass", "confirm": "Delete"})
        self.assertEqual(web.status_code, 200)
        self.assertIn("You own a team that other people are on", web.content.decode())

        with_password = client.post(
            "/api/social/delete_password_account", {"password": "harbor-pass", "confirm": "Delete"}
        )
        self.assertEqual(json.decode(with_password.content).get("reason"), "owns_team_with_teammates")
        verified = client.post("/api/social/delete_account", {"confirm": "Delete", "delete_token": "token"})
        self.assertEqual(json.decode(verified.content).get("reason"), "owns_team_with_teammates")
        self.assertIs(Profile.objects.get(user=self.owner).delete_user(confirm=True, fast=True), False)

        # A lapsed team's teammates still hold their seats, and the team its state.
        self.lapse(self.owner)
        self.assertIs(Profile.objects.get(user=self.owner).delete_user(confirm=True, fast=True), False)

        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertTrue(Team.objects.filter(pk=self.team.pk, owner=self.owner).exists())
        self.assertEqual(
            set(UserSubscription.objects.filter(user=self.owner).values_list("feed_id", flat=True)),
            {self.city.pk, self.harbor.pk, self.rival.pk, self.weather.pk},
        )

    def test_an_account_kept_by_a_teammate_joining_after_its_deletion_was_asked_for_is_reported_kept_every_way(
        self,
    ):
        for user in (self.marta, self.rosa, self.tomas):
            self.leave(user)
        self.owner.set_password("harbor-pass")
        self.owner.save()
        client = self.client_for(self.owner)
        rosas_seat = TeamMember.objects.filter(team=self.team, user=self.rosa)
        asked = []

        def rosa_joins_once_it_is_asked(user):
            """The endpoint's own check finds nobody else on the team, and rosa joins just after it."""
            refusal = lifecycle.account_deletion_refusal(user)
            asked.append(refusal)
            if len(asked) == 1:
                rosas_seat.update(status=TeamMember.STATUS_ACTIVE)
            return refusal

        def deleting(path, endpoint_module, **data):
            asked.clear()
            rosas_seat.update(status=TeamMember.STATUS_REMOVED)
            with patch.object(
                endpoint_module, "account_deletion_refusal", side_effect=rosa_joins_once_it_is_asked
            ):
                response = client.post(path, data)
            self.assertEqual(asked[0], None)
            return response

        web = deleting("/profile/delete_account", profile_views, password="harbor-pass", confirm="Delete")
        self.assertEqual(web.status_code, 200)
        self.assertIn("You own a team that other people are on", web.content.decode())

        with_password = deleting(
            "/api/social/delete_password_account", social_auth, password="harbor-pass", confirm="Delete"
        )
        self.assertEqual(json.decode(with_password.content).get("reason"), "owns_team_with_teammates")

        identity = SocialIdentity.objects.create(
            user=self.owner, provider="apple", subject="harbor-owner", email=self.owner.email
        )
        revocation = {
            "client_id": "com.newsblur.NewsBlur",
            "token": "refresh",
            "token_type_hint": "refresh_token",
        }
        token = social_auth.remember(
            "delete-account",
            dict(
                user_id=self.owner.pk,
                session_key=client.session.session_key,
                identity_id=identity.pk,
                purpose="delete_account",
                apple_revocation=revocation,
            ),
        )
        with patch.object(social_auth, "revoke_apple_token", return_value=True) as revoke:
            verified = deleting(
                "/api/social/delete_account", social_auth, confirm="Delete", delete_token=token
            )
            self.assertEqual(json.decode(verified.content).get("reason"), "owns_team_with_teammates")
            revoke.assert_not_called()
            self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
            self.assertEqual(int(client.session["_auth_user_id"]), self.owner.pk)

            # The verification was not used up: once rosa has gone again, the same one deletes the account.
            rosas_seat.update(status=TeamMember.STATUS_REMOVED)
            with patch.object(Profile, "delete_user", return_value=None) as delete_user:
                again = client.post(
                    "/api/social/delete_account", {"confirm": "Delete", "delete_token": token}
                )
            self.assertEqual(json.decode(again.content), {"code": 1})
            delete_user.assert_called_once_with(confirm=True)
            revoke.assert_called_once_with(revocation)

    def test_an_account_kept_with_nothing_in_the_way_any_more_is_reported_kept(self):
        for user in (self.marta, self.rosa, self.tomas):
            self.leave(user)
        self.owner.set_password("harbor-pass")
        self.owner.save()
        client = self.client_for(self.owner)

        with patch.object(Profile, "delete_user", return_value=False):
            with_password = client.post(
                "/api/social/delete_password_account", {"password": "harbor-pass", "confirm": "Delete"}
            )
            web = client.post("/profile/delete_account", {"password": "harbor-pass", "confirm": "Delete"})

        answer = json.decode(with_password.content)
        self.assertEqual((with_password.status_code, answer.get("reason")), (400, "account_kept"))
        self.assertIn(answer["message"], web.content.decode())
        self.assertEqual(int(client.session["_auth_user_id"]), self.owner.pk)

    def test_an_owner_alone_on_the_team_deletes_their_account_and_the_team_with_it(self):
        for user in (self.marta, self.rosa, self.tomas):
            self.leave(user)
        self.r.hset("TL:%s" % self.team.pk, self.city.pk, "%s:1000" % self.owner.pk)
        link = self.token

        self.assertIsNone(
            self.committed(Profile.objects.get(user=self.owner).delete_user, confirm=True, fast=True)
        )

        self.assertFalse(User.objects.filter(pk=self.owner.pk).exists())
        self.assertFalse(Team.objects.filter(pk=self.team.pk).exists())
        self.assertFalse(TeamMember.objects.filter(team_id=self.team.pk).exists())
        self.assertEqual(self.r.exists("TL:%s" % self.team.pk), 0)
        self.assertEqual(self.get(self.rosa, "invite_preview", token=link)["reason"], "invite_not_found")

    def test_a_teammate_deletes_their_own_account(self):
        self.assertIsNone(Profile.objects.get(user=self.tomas).delete_user(confirm=True, fast=True))

        self.assertFalse(User.objects.filter(pk=self.tomas.pk).exists())
        self.assertTrue(Team.objects.filter(pk=self.team.pk).exists())
