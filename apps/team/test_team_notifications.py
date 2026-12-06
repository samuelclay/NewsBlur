"""A notification setting on a team site is its holder's own (apps/team/notifications.py): a teammate sets their own,
the feed list gives each person theirs, and each setting reaches its holder alone, on the team's subscription for a
team site they see, scored with the team's training, and on their own subscription for any other site.

Ways this can fail, listed before the code:
- a teammate's change to their setting on a team site, from any app, changes the owner's row, another teammate's, or
  anyone else's feed list, or tells anyone else to reload;
- the owner's setting on a team site reaches teammates, or a teammate's reaches anyone else;
- a teammate's setting on a team site is not sent, is scored with training of their own rather than the team's, or
  is mailed to another account or counted against another account's email limit;
- a teammate's setting on a team site they don't see is sent on the team's subscription;
- a teammate's setting rests while the site is a team site of theirs, or stops once it leaves their team folders while
  they follow it on their own;
- a teammate's frequency on a team site shares a window, a summary or a read state with anyone else's;
- what was held for a teammate is sent once nothing holds the site for them, or lost while their own subscription does.

The ways a team source of the team's budget (apps/notifications/budget.py), called as a team's sender calls it, can fail,
listed before the code:
- a team source sends more than twelve stories at once in an hour, a slot given back is lost, or a new clock hour does
  not start a new count;
- a destination past its day's pushes is still sent to, one under it is cut, or its cut stops anything else;
- a story a team source held for the hour's end is sent before the hour ends, twice, or never."""

import datetime
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase

from apps.notifications import budget, frequency
from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.notifications.tasks import FlushHeldNotifications
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed
from apps.social.models import MSocialServices
from apps.team.models import TeamFolder, TeamMember
from apps.team.notifications import holding_subscription, sending_subscription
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

    def push(self, feed, new_stories=1):
        """New stories on a site, as the fetcher reports them, with what each person was sent: {username: [what]},
        "browser" for each story sent to an open web page, "email" for each email, and each device's token."""
        self.messages.clear()
        self.pushed.clear()
        mail.outbox.clear()
        MUserFeedNotification.push_feed_notifications(feed.pk, new_stories=new_stories)
        sent = {}
        for channel, message in self.messages:
            if message.startswith("notification:"):
                sent.setdefault(channel, []).append("browser")
        for message in mail.outbox:
            sent.setdefault(message.to[0].split(" ")[0], []).append("email")
        for token in self.pushed:
            sent.setdefault(token.split("-", 1)[1], []).append(token.split("-", 1)[0])
        return {username: sorted(kinds) for username, kinds in sent.items()}


class FrequencyMixin(TeamNotificationsMixin):
    """apps/team/test_team_notifications.py: TeamNotificationsMixin with one clock for notification windows and the
    team's notification budget (apps/notifications/frequency.py, budget.py), a set of pending summaries of the test's
    own, since the dev server and other test runs share the real one, and what every notification said, by the
    username it went to."""

    def setUp(self):
        super().setUp()
        self.clock = self.started = time.time()
        self.patch(frequency, "now", side_effect=lambda: self.clock)
        self.patch(budget, "now", side_effect=lambda: self.clock)
        flush_key = "notify_flush:test:%s" % self.owner.pk
        self.patch(frequency, "FLUSH_KEY", new=flush_key)
        self.addCleanup(self.r.delete, flush_key)
        # test_team_notifications.py: the day's email counters are keyed by ids the dev server's accounts share, so
        # these tests count in a key of their own.
        emails_sent_key = "test:%s:emails_sent" % uuid.uuid4().hex
        self.patch(notification_models, "emails_sent_key", return_value=emails_sent_key)
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        self.addCleanup(statistics.delete, emails_sent_key)
        self.addCleanup(self.delete_budget_state)
        # test_team_notifications.py: a feed list makes each account's social services record, and the next class to
        # reuse these ids must find none.
        self.addCleanup(
            lambda: MSocialServices.objects(user_id__in=[person.pk for person in self.people]).delete()
        )
        self.stories = {}
        self.titles = {}
        self.arrived = 0
        self.said = []
        self.ios_payloads = []
        self.android_data = []
        # apps/team/test_team_notifications.py: run once at the next iPhone push, as something else would meanwhile.
        self.on_push = None
        test = self

        class SayingAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                if test.on_push:
                    meanwhile, test.on_push = test.on_push, None
                    meanwhile()
                payload = notification.payload.to_dict()
                test.ios_payloads.append(payload)
                test.said.append(
                    (device_token.split("-", 1)[1], "iphone: %s" % payload["aps"]["alert"]["body"])
                )

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            data = json["message"]["data"]
            test.android_data.append(data)
            if data.get("type") == "summary":
                said = "android: %s new, newest %s" % (data["count"], test.titles[data["story_hash"]])
            else:
                said = "android: %s" % test.titles[data["story_hash"]]
            test.said.append((json["message"]["token"].split("-", 1)[1], said))
            return SimpleNamespace(status_code=200)

        self.patch(notification_models, "APNSClient", new=SayingAPNSClient)
        self.patch(notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post))

    def delete_budget_state(self):
        """The budget's counts of these people's devices, which name no id of the tests (apps/notifications/budget.py)."""
        digests = [
            budget.destination_digest("iphone-%s" % person.username, apple=True) for person in self.people
        ]
        digests += [budget.destination_digest("android-%s" % person.username) for person in self.people]
        # test_team_notifications.py: every day the tests' clock can reach from where it started.
        days = {
            time.strftime("%Y%m%d", time.gmtime(self.started + days_later * budget.DAY_SECONDS))
            for days_later in range(3)
        }
        keys = []
        for day in days:
            for digest in digests:
                keys += [
                    budget.destination_pushes_key(digest, day),
                    "notify_destination_cut:%s:%s" % (digest, day),
                ]
        self.r.delete(*keys)

    def set_frequency(self, user, feed, notification_frequency, *types):
        """Notifications of a site set with a frequency, as a setting made a week ago, so today's stories are newer
        than its last notification."""
        response = self.client_for(user).post(
            "/notifications/feed/",
            {
                "feed_id": feed.pk,
                "notification_types": list(types),
                "notification_filter": "unread",
                "notification_frequency": notification_frequency,
            },
        )
        self.assertEqual(response.status_code, 200)
        MUserFeedNotification.objects(feed_id=feed.pk).update(
            last_notification_date=datetime.datetime.now() - WEEK_AGO
        )
        return response.json()

    def arrive(self, feed, *titles):
        """New stories on a site, each newer than the one before, as the fetcher reports them to both kinds of
        notification, with what each person was sent then."""
        for title in titles:
            self.arrived += 1
            story = self.story(feed, title, days_ago=(10000 - self.arrived) / (24 * 60.0))
            self.stories[title] = story
            self.titles[story.story_hash] = title

        def fetched():
            MUserFeedNotification.push_feed_notifications(feed.pk, new_stories=len(titles))
            MUserClassifierNotification.push_classifier_notifications(feed.pk, len(titles))

        return self.sending(fetched)

    def flush(self, minutes):
        """What each person was sent by the summaries' task, so many minutes later."""
        self.clock += minutes * 60
        return self.sending(FlushHeldNotifications)

    def sending(self, run):
        """{username: [what they were sent]} while run() ran: "browser: " and what an open page shows, "email: " and the
        subject, and "iphone: " or "android: " and what the phone shows."""
        self.messages.clear()
        self.said.clear()
        mail.outbox.clear()
        run()
        sent = {}
        for channel, message in self.messages:
            if message.startswith("notification:"):
                sent.setdefault(channel, []).append("browser: %s" % message.split(",", 1)[1])
        for message in mail.outbox:
            sent.setdefault(message.to[0].split(" ")[0], []).append("email: %s" % message.subject)
        for username, said in self.said:
            sent.setdefault(username, []).append(said)
        return {username: sorted(said) for username, said in sent.items()}

    def held_keys(self, user):
        """What is held for the person: held stories, their count, a run's finished channels and pending summaries."""
        held = self.r.keys("notify_held*:%s:*" % user.pk) + self.r.keys("notify_flush_done:%s:*" % user.pk)
        held += self.r.keys("notify_taking*:%s:*" % user.pk)
        return held + [
            pair for pair in self.r.zrange(frequency.FLUSH_KEY, 0, -1) if pair.startswith("%s:" % user.pk)
        ]

    def age_marks(self, user, seconds):
        """The person's claims and marks of the tests' stories, as they stand so many seconds later: each lives that
        much less, and one whose time has run out is gone, which the tests' clock cannot make Redis do."""
        for story_hash in self.titles:
            for channel in ("email", "web", "ios", "android"):
                key = MUserClassifierNotification.story_sent_key(user.pk, story_hash, channel)
                left = self.r.ttl(key)
                if left > seconds:
                    self.r.expire(key, left - seconds)
                elif left >= 0:
                    self.r.delete(key)

    def let_claims_run_out(self, user):
        """The claims of the tests' stories that a run which died left on the person's channels, run out as they do
        after models.py story_claim_ttl, which the tests' clock cannot make Redis do. A mark of a sent story stays.
        """
        for story_hash in self.titles:
            for channel in ("email", "web", "ios", "android"):
                key = MUserClassifierNotification.story_sent_key(user.pk, story_hash, channel)
                if self.r.get(key) == "sending":
                    self.r.delete(key)


class Test_TeamSiteNotificationSettings(TeamNotificationsMixin, TestCase):
    def test_a_teammates_setting_on_a_team_site_is_their_own_and_changes_nobody_elses(self):
        self.own_setting(self.owner, self.harbor, "email")
        self.messages.clear()

        # test_team_notifications.py: the request every released app sends, the channels and the filter only.
        answer = self.set_notifications(self.rosa, self.harbor, "web", "ios")

        self.assertEqual(
            self.settings_held(self.harbor),
            [(self.owner.pk, False, True, False, False), (self.rosa.pk, True, False, True, False)],
        )
        self.assertEqual(
            answer.json()["notifications_by_feed"][str(self.harbor.pk)]["notification_types"], ["web", "ios"]
        )
        self.assertEqual(self.told("reload:feeds"), set())
        for user, types in ((self.owner, ["email"]), (self.rosa, ["web", "ios"]), (self.marta, None)):
            with self.subTest(user=user.username):
                self.assertEqual(self.listed_types(user, self.harbor), types)
                listed = self.client_for(user).get("/notifications/").json().get(str(self.harbor.pk))
                self.assertEqual(listed and listed["notification_types"], types)

        self.set_notifications(self.rosa, self.harbor)

        self.assertEqual(self.settings_held(self.harbor), [(self.owner.pk, False, True, False, False)])
        self.assertIsNone(self.listed_types(self.rosa, self.harbor))


class Test_TeamSiteNotificationSending(TeamNotificationsMixin, TestCase):
    def test_each_setting_on_a_team_site_reaches_its_holder_alone_scored_with_the_teams_training(self):
        self.follow(self.solo, self.harbor)
        self.story(self.harbor, "Harbor fair", days_ago=1)
        self.story(self.harbor, "Harbor dredging", days_ago=2)
        trained = self.client_for(self.owner).post(
            "/classifier/save", {"feed_id": self.harbor.pk, "dislike_title": "dredging"}
        )
        self.assertEqual(trained.status_code, 200)
        self.own_setting(self.owner, self.harbor, "web", "email", "ios", "android")
        self.own_setting(self.rosa, self.harbor, "web", "email", "ios")
        self.own_setting(self.tomas, self.harbor, "web")
        self.own_setting(self.solo, self.harbor, "web")
        Profile.objects.filter(user=self.tomas).update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=100)
        )

        self.assertEqual(
            self.push(self.harbor, new_stories=2),
            {
                "owner": ["android", "browser", "email", "iphone"],
                "rosa": ["browser", "email", "iphone"],
                "solo": ["browser", "browser"],
            },
        )
        self.assertEqual(self.push(self.harbor, new_stories=2), {})

    def test_a_teammates_setting_on_a_team_site_they_dont_see_is_sent_only_on_a_subscription_of_their_own(
        self,
    ):
        self.story(self.rival, "Rival scoop")
        self.own_setting(self.owner, self.rival, "web", "ios")
        self.own_setting(self.rosa, self.rival, "web")
        self.follow(self.tomas, self.rival)
        self.own_setting(self.tomas, self.rival, "email")

        self.assertEqual(self.push(self.rival), {"owner": ["browser", "iphone"], "tomas": ["email"]})

    def test_a_teammates_setting_sends_on_a_team_site_and_on_their_own_subscription_once_it_leaves_the_team(
        self,
    ):
        self.story(self.harbor, "Harbor fair", days_ago=2)
        self.follow(self.rosa, self.harbor)
        self.own_setting(self.rosa, self.harbor, "web")

        self.assertEqual(self.push(self.harbor), {"rosa": ["browser"]})

        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))
        self.story(self.harbor, "Harbor ferry", days_ago=1)
        self.assertEqual(self.push(self.harbor), {"rosa": ["browser"]})

    def test_a_site_in_no_team_folder_sends_as_it_always_has(self):
        self.story(self.weather, "Storm watch")
        self.own_setting(self.owner, self.weather, "web", "android")

        self.assertEqual(self.push(self.weather), {"owner": ["android", "browser"]})


class Test_TeamSiteNotificationFrequency(FrequencyMixin, TestCase):
    def test_each_teammates_frequency_on_a_team_site_keeps_their_own_window_summary_and_read_state(self):
        ferry = self.site("ferry")
        self.team_folder("Ferries", read_mode=TeamFolder.MODE_PERSONAL, feeds=[ferry])
        self.set_frequency(self.rosa, ferry, "hour_1", "web")
        self.set_frequency(self.marta, ferry, "hour_6", "web")

        self.assertEqual(
            self.arrive(ferry, "Ferry schedule"),
            {"rosa": ["browser: Ferry schedule"], "marta": ["browser: Ferry schedule"]},
        )
        self.assertEqual(self.arrive(ferry, "Ferry fares", "Ferry strike"), {})
        self.mark_read(self.rosa, self.stories["Ferry strike"])

        self.assertEqual(self.flush(minutes=61), {"rosa": ["browser: Ferry fares"]})
        self.assertEqual(self.flush(minutes=5 * 60), {"marta": ["browser: 2 new stories"]})

    def test_what_was_held_for_a_teammate_is_sent_on_their_own_subscription_once_the_site_leaves_the_team(
        self,
    ):
        # test_team_notifications.py: marta follows the site on her own too, so her own subscription holds it once it
        # leaves the team.
        self.follow(self.marta, self.harbor)
        self.set_frequency(self.rosa, self.harbor, "hour_1", "web")
        self.set_frequency(self.marta, self.harbor, "hour_1", "web")
        self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(self.arrive(self.harbor, "Harbor dredging", "Harbor ferry"), {})

        # test_team_notifications.py: the owner's own Desk places the site too, so it stays the owner's own site once
        # it leaves the team.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))

        self.assertEqual(self.flush(minutes=61), {"marta": ["browser: 2 new stories"]})
        self.assertEqual(self.held_keys(self.rosa), [])


class Test_TeamSiteNotificationEmail(FrequencyMixin, TestCase):
    def emails_sent_today(self, user, count):
        """The person's own notification emails today, as models.py count_email counts them."""
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        statistics.hset(notification_models.emails_sent_key(), user.pk, count)

    def emailed(self, sent):
        return sorted(
            username for username, said in sent.items() if any(s.startswith("email: ") for s in said)
        )

    def test_a_teammates_emails_from_a_team_site_go_to_them_until_their_own_limit_whatever_the_team_sent(
        self,
    ):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email")
        self.set_frequency(self.marta, self.harbor, "immediately", "email")
        # test_team_notifications.py: the rest of the team has had all of its notification emails today.
        for person in (self.owner, self.tomas):
            self.emails_sent_today(person, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)
        self.emails_sent_today(self.rosa, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER - 1)

        self.assertEqual(self.emailed(self.arrive(self.harbor, "Harbor fair")), ["marta", "rosa"])
        self.assertEqual(self.emailed(self.arrive(self.harbor, "Harbor ferry")), ["marta"])


class Test_TeamSourceBudget(FrequencyMixin, TestCase):
    """A team source of apps/notifications/budget.py, a name of its own for each test, its pieces called as a team's
    sender calls them, with rosa's own setting on harbor to send through."""

    def setUp(self):
        super().setUp()
        # test_team_notifications.py: a minute into a clock hour, so a test's stories share one hour's budget.
        self.clock = budget.hour_start(self.clock) + 60
        self.source = budget.team_source(self.team.pk, "rule", "test-%s" % uuid.uuid4().hex)
        self.addCleanup(self.delete_source_counts)

    def delete_source_counts(self):
        counts = self.r.keys("notify_budget:%s:*" % self.source.name)
        if counts:
            self.r.delete(*counts)

    def formatted(self, story):
        """A story as the senders take it (models.py push_feed_notifications)."""
        return Feed.format_stories([story])[0]

    def rosas_setting(self, *types):
        """rosa's own setting on harbor, and the subscription it is sent on, read as the senders read them."""
        self.set_frequency(self.rosa, self.harbor, "immediately", *types)
        setting = MUserFeedNotification.objects.get(user_id=self.rosa.pk, feed_id=self.harbor.pk)
        rosa = User.objects.select_related("profile").get(pk=self.rosa.pk)
        return setting, sending_subscription(holding_subscription(rosa, self.harbor.pk), rosa)

    def test_a_team_source_sends_twelve_stories_at_once_in_a_clock_hour_and_a_new_hour_starts_a_new_count(
        self,
    ):
        hour = budget.hour_start()

        self.assertEqual([budget.take_story_slot(self.source) for _ in range(13)], [hour] * 12 + [None])
        budget.give_back_story_slot(self.source, hour)
        self.assertEqual([budget.take_story_slot(self.source) for _ in range(2)], [hour, None])

        self.clock = hour + budget.HOUR_SECONDS + 60
        self.assertEqual(budget.take_story_slot(self.source), hour + budget.HOUR_SECONDS)

    def test_a_destination_past_two_hundred_team_pushes_a_day_is_skipped_and_nothing_else_is(self):
        setting, usersub = self.rosas_setting("web", "ios")
        rosas_iphone = budget.destination_pushes_key(
            budget.destination_digest("iphone-rosa", apple=True), budget.today()
        )
        self.r.set(rosas_iphone, budget.PUSHES_PER_DESTINATION_PER_DAY - 1)
        fair, ferry, fares = (
            self.story(self.harbor, title) for title in ("Harbor fair", "Harbor ferry", "Fares")
        )
        for story in (fair, ferry, fares):
            self.titles[story.story_hash] = story.story_title

        def send(story, **source):
            return self.sending(lambda: setting.send_story_now(self.formatted(story), usersub, **source))

        self.assertEqual(
            send(fair, team_source=self.source), {"rosa": ["browser: Harbor fair", "iphone: Harbor fair"]}
        )
        self.assertEqual(send(ferry, team_source=self.source), {"rosa": ["browser: Harbor ferry"]})
        # test_team_notifications.py: what is no team source's still goes to the device past the cut.
        self.assertEqual(send(fares), {"rosa": ["browser: Fares", "iphone: Fares"]})

    def test_a_story_held_for_the_hours_end_comes_in_one_summary_once_the_hour_ends_and_only_then(self):
        setting, _ = self.rosas_setting("web")
        hour_end = budget.hour_start() + budget.HOUR_SECONDS
        for title in ("Harbor 13", "Harbor 14"):
            story = self.story(self.harbor, title, days_ago=0.01)
            self.titles[story.story_hash] = title
            frequency.hold_until(setting, self.formatted(story), self.rosa.pk, hour_end)

        self.assertEqual(self.flush(minutes=30), {})
        self.assertEqual(self.flush(minutes=30), {"rosa": ["browser: 2 new stories"]})
        self.assertEqual(self.flush(minutes=5), {})
