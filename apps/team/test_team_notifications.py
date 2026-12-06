"""A team site's notification setting is one for the team (apps/team/notifications.py): kept on the team owner's
account, changed by any teammate who sees the site, given to each of them in the feed list, and sent to everyone who
sees the site, each through their own devices, email and browser and each at most once a story. A teammate's own
setting for a team site rests, and a site in no team folder sends as it always has.

The ways a team site's notification frequency (apps/notifications/frequency.py) can fail, listed before the code:
- the team's frequency reaches the owner and not every teammate, or one window serves them all;
- a teammate the site has left since a story was held for them is still sent its summary.

The ways the team's notification budget (apps/notifications/budget.py) can fail, listed before the code:
- a busy team site sends more than its budget of stories in an hour, or the thirteenth is sent at once to anyone;
- the thirteenth is lost, or the hour's summary is sent before the hour ends, or twice;
- a new clock hour does not start a new count;
- a destination past its day's pushes is still sent to, one under it is cut, or its cut stops anything else;
- a team's emails pass the team's pool, or stop its pushes;
- a person at their own email limit uses up the team's pool, or a team email is not counted against its
  recipient's own limit;
- a large team's story is sent in one task, or a sub task or its parent run twice send a recipient a story twice;
- a sub task sends to someone the setting no longer reaches, or a batch the broker did not take is lost;
- a sub task loads the whole audience to send its own batch;
- a forced send, which skips the claims, is spread over sub tasks the broker could run twice;
- a refused team email uses up room the pool gains later, or a story that reached nobody uses a slot of the hour."""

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
from kombu.exceptions import OperationalError

from apps.notifications import budget, frequency
from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.notifications.tasks import FlushHeldNotifications, SendTeamNotifications
from apps.profile.models import Profile
from apps.social.models import MSocialServices
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember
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
        # test_team_notifications.py: the day's email counters and the team's email pool and its cut are keyed by ids
        # the dev server's accounts and teams share, so these tests count in keys of their own.
        prefix = "test:%s:" % uuid.uuid4().hex
        emails_sent_key = prefix + "emails_sent"
        self.patch(notification_models, "emails_sent_key", return_value=emails_sent_key)
        self.patch(
            budget,
            "team_emails_key",
            side_effect=lambda team_id, day: prefix + "notify_team_emails:%s:%s" % (team_id, day),
        )
        self.patch(
            budget,
            "team_emails_cut_key",
            side_effect=lambda team_id, day: prefix + "notify_team_emails_cut:%s:%s" % (team_id, day),
        )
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
        """The budget's counts of these people's devices and of this team's emails, which name no id of the tests
        (apps/notifications/budget.py)."""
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
            keys += [
                budget.team_emails_key(self.team.pk, day),
                budget.team_emails_cut_key(self.team.pk, day),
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


class Test_TeamNotificationFrequency(FrequencyMixin, TestCase):
    def test_the_teams_frequency_gives_every_teammate_their_own_window_summary_and_read_check(self):
        ferry = self.site("ferry")
        self.team_folder("Ferries", read_mode=TeamFolder.MODE_PERSONAL, feeds=[ferry])
        self.set_frequency(self.rosa, ferry, "hour_1", "web")
        everyone = ("owner", "marta", "rosa", "tomas")

        self.assertEqual(
            self.arrive(ferry, "Ferry schedule"),
            {username: ["browser: Ferry schedule"] for username in everyone},
        )
        self.assertEqual(self.arrive(ferry, "Ferry fares", "Ferry strike"), {})
        self.mark_read(self.rosa, self.stories["Ferry strike"])

        self.assertEqual(
            self.flush(minutes=61),
            {
                "owner": ["browser: 2 new stories"],
                "marta": ["browser: 2 new stories"],
                "rosa": ["browser: Ferry fares"],
                "tomas": ["browser: 2 new stories"],
            },
        )

    def test_a_teammate_whose_site_left_the_team_is_sent_nothing_that_was_held_for_them(self):
        # test_team_notifications.py: marta follows the site on her own too, so it stays hers once it leaves the team.
        self.follow(self.marta, self.harbor)
        self.set_frequency(self.rosa, self.harbor, "hour_1", "web")
        self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(self.arrive(self.harbor, "Harbor dredging", "Harbor ferry"), {})

        # test_team_notifications.py: the owner's own Desk places the site too, so it stays the owner's own site,
        # with the same setting, once it leaves the team.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))

        self.assertEqual(self.flush(minutes=61), {"owner": ["browser: 2 new stories"]})
        for teammate in (self.marta, self.rosa, self.tomas):
            self.assertEqual(self.held_keys(teammate), [])


class Test_TeamNotificationBudget(FrequencyMixin, TestCase):
    """The team's setting for harbor, a site everyone on the team sees, as a team source of
    apps/notifications/budget.py."""

    everyone = ("owner", "marta", "rosa", "tomas")

    def setUp(self):
        super().setUp()
        # test_team_notifications.py: a minute into a clock hour, so a test's stories share one hour's budget.
        self.clock = budget.hour_start(self.clock) + 60

    def a_full_hour(self):
        """Twelve stories on harbor, three a fetch as fetches send them, each sent at once to everyone."""
        for fetch in range(4):
            titles = ["Harbor %s" % (fetch * 3 + number) for number in (1, 2, 3)]
            self.assertEqual(
                self.arrive(self.harbor, *titles),
                {username: sorted("browser: %s" % title for title in titles) for username in self.everyone},
            )

    def emails_sent_today(self, user, count):
        """The person's own notification emails today, as models.py count_email counts them."""
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        statistics.hset(notification_models.emails_sent_key(), user.pk, count)

    def emailed(self, sent):
        return sorted(
            username for username, said in sent.items() if any(s.startswith("email: ") for s in said)
        )

    def team_pool_left(self, left):
        people = TeamMember.objects.filter(team=self.team, status=TeamMember.STATUS_ACTIVE).count()
        self.r.set(
            budget.team_emails_key(self.team.pk, budget.today()),
            budget.TEAM_EMAILS_PER_PERSON_PER_DAY * people - left,
        )

    def test_a_busy_team_site_sends_twelve_stories_an_hour_at_once_and_not_the_thirteenth(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")

        self.a_full_hour()

        self.assertEqual(self.arrive(self.harbor, "Harbor 13"), {})

    def test_the_hours_held_stories_come_as_one_summary_once_the_hour_ends_and_only_then(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")
        self.a_full_hour()
        self.assertEqual(self.arrive(self.harbor, "Harbor 13", "Harbor 14"), {})

        self.assertEqual(self.flush(minutes=30), {})
        self.assertEqual(
            self.flush(minutes=30), {username: ["browser: 2 new stories"] for username in self.everyone}
        )
        self.assertEqual(self.flush(minutes=5), {})

    def test_a_new_clock_hour_starts_a_new_count(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")
        self.a_full_hour()

        self.clock = budget.hour_start(self.clock) + budget.HOUR_SECONDS + 60

        self.assertEqual(
            self.arrive(self.harbor, "Harbor next"),
            {username: ["browser: Harbor next"] for username in self.everyone},
        )

    def test_a_destination_past_two_hundred_team_pushes_a_day_is_skipped_and_nothing_else_is(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "web", "ios")
        rosas_iphone = budget.destination_pushes_key(
            budget.destination_digest("iphone-rosa", apple=True), budget.today()
        )
        self.r.set(rosas_iphone, budget.PUSHES_PER_DESTINATION_PER_DAY - 1)

        self.assertEqual(
            self.arrive(self.harbor, "Harbor fair")["rosa"], ["browser: Harbor fair", "iphone: Harbor fair"]
        )
        sent = self.arrive(self.harbor, "Harbor ferry")

        self.assertEqual(sent["rosa"], ["browser: Harbor ferry"])
        self.assertEqual(sent["marta"], ["browser: Harbor ferry", "iphone: Harbor ferry"])

    def test_a_teams_emails_stop_at_its_pool_for_the_day_and_its_pushes_go_on(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email", "ios")
        self.team_pool_left(1)

        sent = self.arrive(self.harbor, "Harbor fair")

        self.assertEqual(self.emailed(sent), ["owner"])
        self.assertEqual(
            sorted(username for username, said in sent.items() if "iphone: Harbor fair" in said),
            sorted(self.everyone),
        )

    def test_a_person_at_their_own_email_limit_takes_nothing_from_the_teams_pool(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email")
        self.team_pool_left(1)
        for person in (self.owner, self.marta, self.rosa):
            self.emails_sent_today(person, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)

        self.assertEqual(self.emailed(self.arrive(self.harbor, "Harbor fair")), ["tomas"])

    def test_a_team_email_counts_against_its_recipients_own_limit(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email")
        self.emails_sent_today(self.rosa, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER - 1)

        self.assertIn("rosa", self.emailed(self.arrive(self.harbor, "Harbor fair")))
        self.assertEqual(self.emailed(self.arrive(self.harbor, "Harbor ferry")), ["marta", "owner", "tomas"])

    def queue_sub_tasks(self):
        """SendTeamNotifications as queued, with sub tasks of at most 3, so four recipients need two."""
        queued = []
        self.patch(budget, "TEAM_SEND_BATCH", new=3)
        self.patch(SendTeamNotifications, "delay", side_effect=lambda *args: queued.append(args))
        return queued

    def test_a_large_teams_story_is_sent_in_sub_tasks_of_at_most_the_batch(self):
        queued = self.queue_sub_tasks()
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")

        self.assertEqual(self.arrive(self.harbor, "Harbor fair"), {})
        self.assertEqual([len(args[4]) for args in queued], [3, 1])

        self.assertEqual(
            self.sending(lambda: [SendTeamNotifications(*args) for args in queued]),
            {username: ["browser: Harbor fair"] for username in self.everyone},
        )

    def test_a_sub_task_or_its_parent_run_twice_send_each_recipient_a_story_once(self):
        queued = self.queue_sub_tasks()
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")
        self.arrive(self.harbor, "Harbor fair")

        sent = self.sending(lambda: [SendTeamNotifications(*args) for args in queued + queued])
        queued.clear()
        again = self.sending(
            lambda: MUserFeedNotification.push_feed_notifications(self.harbor.pk, new_stories=1)
        )

        self.assertEqual(sent, {username: ["browser: Harbor fair"] for username in self.everyone})
        self.assertEqual((again, queued), ({}, []))

    def test_a_sub_task_sends_only_to_those_the_setting_still_reaches_when_it_runs(self):
        queued = self.queue_sub_tasks()
        ferry = self.site("ferry")
        ferries = self.team_folder("Ferries", audience=[self.marta, self.rosa, self.tomas], feeds=[ferry])
        self.set_frequency(self.rosa, ferry, "immediately", "web")
        self.arrive(ferry, "Ferry schedule")

        # test_team_notifications.py: while the sub tasks wait, tomas leaves the team and rosa the folder.
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        TeamFolderMember.objects.filter(team_folder=ferries, user=self.rosa).delete()
        Team.bump_folders_version(self.team.pk)

        self.assertEqual(
            self.sending(lambda: [SendTeamNotifications(*args) for args in queued]),
            {"owner": ["browser: Ferry schedule"], "marta": ["browser: Ferry schedule"]},
        )

    def test_a_batch_the_broker_did_not_take_is_sent_in_place_and_nobody_twice(self):
        self.patch(budget, "TEAM_SEND_BATCH", new=3)
        offered = []

        def publish(*args):
            offered.append(args)
            if len(offered) == 2:
                raise OperationalError("the broker went away")

        self.patch(SendTeamNotifications, "delay", side_effect=publish)
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")

        self.assertEqual(self.arrive(self.harbor, "Harbor fair"), {"tomas": ["browser: Harbor fair"]})

        # test_team_notifications.py: the first batch's sub task runs, and the second batch reached the broker after all.
        self.assertEqual(
            self.sending(lambda: [SendTeamNotifications(*args) for args in offered]),
            {username: ["browser: Harbor fair"] for username in ("owner", "marta", "rosa")},
        )

    def test_a_sub_task_loads_only_the_people_of_its_own_batch(self):
        queued = self.queue_sub_tasks()
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")
        self.arrive(self.harbor, "Harbor fair")
        from_db = User.from_db
        loaded = []

        def loading(model, db, field_names, values):
            user = from_db.__func__(model, db, field_names, values)
            loaded.append(user.pk)
            return user

        self.patch(User, "from_db", new=classmethod(loading))

        for args in queued:
            loaded.clear()
            SendTeamNotifications(*args)
            self.assertLessEqual(set(loaded), set(args[4]) | {self.owner.pk}, args[4])

    def test_a_forced_send_is_never_spread_over_sub_tasks_and_reaches_everyone_once(self):
        queued = self.queue_sub_tasks()
        self.set_frequency(self.rosa, self.harbor, "immediately", "web")
        self.story(self.harbor, "Harbor fair", days_ago=0)

        sent = self.sending(
            lambda: MUserFeedNotification.push_feed_notifications(self.harbor.pk, new_stories=1, force=True)
        )

        self.assertEqual(
            (sent, queued), ({username: ["browser: Harbor fair"] for username in self.everyone}, [])
        )

    def test_a_refused_team_email_takes_nothing_from_a_pool_that_grows_later_in_the_day(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email")
        self.team_pool_left(0)
        for title in ("Harbor fair", "Harbor ferry"):
            self.assertEqual(self.emailed(self.arrive(self.harbor, title)), [])

        newcomer = self.reader("newcomer", "pro", premium_expire=self.now + self.days(30))
        TeamMember.objects.create(team=self.team, user=newcomer)

        emailed = self.emailed(self.arrive(self.harbor, "Harbor dredging"))
        self.assertTrue(set(self.everyone) <= set(emailed), emailed)

    def test_a_story_that_reached_nobody_uses_no_slot_of_the_hour(self):
        self.set_frequency(self.rosa, self.harbor, "immediately", "email")
        self.team_pool_left(0)
        for fetch in range(4):
            titles = ["Harbor %s" % (fetch * 3 + number) for number in (1, 2, 3)]
            self.assertEqual(self.arrive(self.harbor, *titles), {})

        self.set_frequency(self.rosa, self.harbor, "immediately", "email", "web")

        self.assertEqual(
            self.arrive(self.harbor, "Harbor 13"),
            {username: ["browser: Harbor 13"] for username in self.everyone},
        )
