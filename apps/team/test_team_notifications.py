"""A team site's notification setting is one for the team (apps/team/notifications.py): kept on the team owner's
account, changed by any teammate who sees the site, given to each of them in the feed list, and sent to everyone who
sees the site, each through their own devices, email and browser and each at most once a story. A teammate's own
setting for a team site rests, and a site in no team folder sends as it always has."""

import datetime
from types import SimpleNamespace
from unittest.mock import patch

from django.core import mail
from django.test import TestCase

from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.profile.models import Profile
from apps.team.models import TeamMember
from apps.team.sites import remove_team_site
from apps.team.test_team_saves import TeamSavesMixin

WEEK_AGO = datetime.timedelta(days=7)


class TeamNotificationsMixin(TeamSavesMixin):
    """apps/team/test_team_notifications.py: Harbor Dispatch as TeamSavesMixin has it, with everyone seen today and an
    iPhone and an Android phone of their own each, and every push to a phone kept, by the device it went to.
    """

    def setUp(self):
        super().setUp()
        self.people = [self.owner, self.marta, self.rosa, self.tomas, self.solo]
        Profile.objects.filter(user__in=self.people).update(last_seen_on=datetime.datetime.now())
        for person in self.people:
            MUserNotificationTokens.objects.create(
                user_id=person.pk, ios_tokens=["iphone-%s" % person.username]
            )
            MUserAndroidTokens.objects.create(
                user_id=person.pk, android_tokens=["android-%s" % person.username]
            )
        self.pushed = []
        pushed = self.pushed

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                pushed.append(device_token)

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            pushed.append(json["message"]["token"])
            return SimpleNamespace(status_code=200)

        self.patch(notification_models, "APNSClient", new=FakeAPNSClient)
        self.patch(notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post))
        settings_patch = patch.object(
            notification_models.settings, "FCM_SERVICE_ACCOUNT_INFO", {"project_id": "newsblur-test"}
        )
        settings_patch.start()
        self.addCleanup(settings_patch.stop)

    def set_notifications(self, user, feed, *types, notification_filter="unread"):
        response = self.client_for(user).post(
            "/notifications/feed/",
            {
                "feed_id": feed.pk,
                "notification_types": list(types),
                "notification_filter": notification_filter,
            },
        )
        self.assertEqual(response.status_code, 200)
        return response

    def own_setting(self, user, feed, *types):
        """A setting on the person's own account, as setting notifications has always made it."""
        return MUserFeedNotification.objects.create(
            user_id=user.pk,
            feed_id=feed.pk,
            is_web="web" in types,
            is_email="email" in types,
            is_ios="ios" in types,
            is_android="android" in types,
            last_notification_date=datetime.datetime.now() - WEEK_AGO,
        )

    def settings_held(self, feed):
        return sorted(
            (setting.user_id, setting.is_web, setting.is_email, setting.is_ios, setting.is_android)
            for setting in MUserFeedNotification.objects(feed_id=feed.pk)
        )

    def listed_types(self, user, feed):
        feeds = self.feed_list(user)["feeds"]
        return feeds[str(feed.pk)].get("notification_types") if str(feed.pk) in feeds else None

    def push(self, feed):
        """New stories on a site, as the fetcher reports them, with what each person was sent: {username: [what]},
        "browser" for each story sent to an open web page, "email" for each email, and each device's token."""
        self.messages.clear()
        self.pushed.clear()
        mail.outbox.clear()
        MUserFeedNotification.push_feed_notifications(feed.pk, new_stories=1)
        sent = {}
        for channel, message in self.messages:
            if message.startswith("notification:"):
                sent.setdefault(channel, []).append("browser")
        for message in mail.outbox:
            sent.setdefault(message.to[0].split(" ")[0], []).append("email")
        for token in self.pushed:
            sent.setdefault(token.split("-", 1)[1], []).append(token.split("-", 1)[0])
        return {username: sorted(kinds) for username, kinds in sent.items()}


class Test_TeamNotificationSettings(TeamNotificationsMixin, TestCase):
    def test_a_member_sets_the_teams_notifications_for_a_team_site_and_everyone_who_sees_it_has_them(self):
        self.own_setting(self.rosa, self.harbor, "email")
        self.messages.clear()

        answer = self.set_notifications(self.rosa, self.harbor, "web", "ios")

        self.assertEqual(
            self.settings_held(self.harbor),
            [(self.owner.pk, True, False, True, False), (self.rosa.pk, False, True, False, False)],
        )
        self.assertEqual(
            answer.json()["notifications_by_feed"][str(self.harbor.pk)]["notification_types"], ["web", "ios"]
        )
        self.assertEqual(self.told("reload:feeds"), {"owner", "marta", "tomas"})
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.listed_types(user, self.harbor), ["web", "ios"])
                self.assertEqual(
                    self.client_for(user)
                    .get("/notifications/")
                    .json()[str(self.harbor.pk)]["notification_types"],
                    ["web", "ios"],
                )

        self.messages.clear()
        self.set_notifications(self.marta, self.rival, "email")
        self.assertEqual(self.told("reload:feeds"), {"owner"})
        self.assertEqual(self.listed_types(self.owner, self.rival), ["email"])
        self.assertNotIn(str(self.rival.pk), self.client_for(self.rosa).get("/notifications/").json())

        self.set_notifications(self.tomas, self.harbor)
        self.assertEqual(self.settings_held(self.harbor), [(self.rosa.pk, False, True, False, False)])
        self.assertIsNone(self.listed_types(self.rosa, self.harbor))

    def test_a_member_cannot_change_the_teams_setting_for_a_site_in_a_folder_they_cannot_see(self):
        self.set_notifications(self.marta, self.rival, "email")
        self.messages.clear()

        self.set_notifications(self.rosa, self.rival, "web")

        self.assertEqual(
            self.settings_held(self.rival),
            [(self.owner.pk, False, True, False, False), (self.rosa.pk, True, False, False, False)],
        )
        self.assertEqual(self.told("reload:feeds"), set())


class Test_TeamNotificationSending(TeamNotificationsMixin, TestCase):
    def test_the_teams_setting_reaches_everyone_who_sees_the_site_once_through_their_own_devices(self):
        self.follow(self.solo, self.harbor)
        self.story(self.harbor, "Harbor fair")
        self.own_setting(self.owner, self.harbor, "web", "email", "ios", "android")
        self.own_setting(self.rosa, self.harbor, "web", "ios")
        self.own_setting(self.solo, self.harbor, "web")
        Profile.objects.filter(user=self.tomas).update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=100)
        )

        every_way = ["android", "browser", "email", "iphone"]
        self.assertEqual(
            self.push(self.harbor),
            {"owner": every_way, "marta": every_way, "rosa": every_way, "solo": ["browser"]},
        )
        self.assertEqual(self.push(self.harbor), {})

    def test_a_teammate_who_cannot_see_the_site_is_sent_nothing_of_the_teams(self):
        self.story(self.rival, "Rival scoop")
        self.own_setting(self.owner, self.rival, "web", "ios")
        self.follow(self.tomas, self.rival)
        self.own_setting(self.tomas, self.rival, "email")

        self.assertEqual(
            self.push(self.rival),
            {"owner": ["browser", "iphone"], "marta": ["browser", "iphone"], "tomas": ["email"]},
        )

    def test_a_teammates_own_setting_rests_while_the_site_is_a_team_site_for_them(self):
        self.story(self.harbor, "Harbor fair")
        self.follow(self.rosa, self.harbor)
        self.own_setting(self.rosa, self.harbor, "web")

        self.assertEqual(self.push(self.harbor), {})

        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))
        self.assertEqual(self.push(self.harbor), {"rosa": ["browser"]})

    def test_a_site_in_no_team_folder_sends_as_it_always_has(self):
        self.story(self.weather, "Storm watch")
        self.own_setting(self.owner, self.weather, "web", "android")

        self.assertEqual(self.push(self.weather), {"owner": ["android", "browser"]})
