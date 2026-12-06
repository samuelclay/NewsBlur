"""A site's notification frequency as a summary per window (apps/notifications/frequency.py), through the request that
sets it, the fetcher's report of new stories and the summaries' task, for a person's own site. The team's part is in
apps/team/test_team_notifications.py.

Ways this can fail, listed before the code:
- an old client's request, which never sends a frequency, resets it, or an unknown one changes another field;
- `immediately`, or a setting with no frequency stored, changes in any way;
- a held story is lost, or sent twice;
- one held story is sent as a summary of one;
- the count stops at the twenty stories kept;
- a story read before the window ends is counted, or a summary goes out with nothing left to send;
- a classifier notification is delayed, dropped, or repeated in the summary;
- a channel turned off, or a setting removed, before the window ends is still sent;
- two runs of the task, or a run after one that died, send one summary twice, or one that died loses it;
- an email summary counts more than once against the day's email limit;
- a story that arrives after a run died is sent in the dead run's batch, or removed unsent;
- a story a classifier notification sent early in a daily window is in the window's late summary;
- a story claimed by another notification meanwhile is in a summary, or one a summary sent is sent again;
- a pair is leased from when its run started, or a run that lost a pair's lease finishes it;
- a run that lost a pair's lease records a channel finished, so a later batch skips that channel;
- a summary makes a round trip to Redis for each story's claim or mark;
- one pair's failure stops the run, or loses that pair, or writes its message, which may hold an address, to the log;
- a summary nothing was handed over for opens a window that holds the next story;
- a pair whose source is not the recipient's own user id is sent, stops the run, or is left held for good."""

import smtplib

import redis
from django.conf import settings
from django.core import mail
from django.test import TestCase

from apps.notifications import frequency
from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserClassifierNotification,
    MUserFeedNotification,
    NotificationFrequency,
)
from apps.notifications.tasks import FlushHeldNotifications
from apps.team.test_team_notifications import FrequencyMixin


class Test_NotificationFrequency(FrequencyMixin, TestCase):
    """solo, on no team, with a site of their own, weather."""

    def setUp(self):
        super().setUp()
        self.own_folders(self.solo, [{"Desk": [self.weather.pk]}])

    def listed(self, user, feed):
        return self.feed_list(user)["feeds"][str(feed.pk)]

    def test_a_request_without_a_frequency_keeps_the_one_stored_and_the_feed_list_carries_it(self):
        self.set_notifications(self.solo, self.weather, "web")
        self.assertEqual(self.listed(self.solo, self.weather)["notification_frequency"], "immediately")
        self.set_frequency(self.solo, self.weather, "hour_6", "web")

        answer = self.set_notifications(self.solo, self.weather, "web", "email").json()

        self.assertEqual(
            answer["notifications_by_feed"][str(self.weather.pk)],
            {
                "notification_types": ["email", "web"],
                "notification_filter": "unread",
                "notification_frequency": "hour_6",
            },
        )
        self.assertEqual(self.listed(self.solo, self.weather)["notification_frequency"], "hour_6")

    def test_an_unknown_frequency_is_refused_and_changes_nothing_else(self):
        self.set_frequency(self.solo, self.weather, "hour_6", "web")

        response = self.client_for(self.solo).post(
            "/notifications/feed/",
            {
                "feed_id": self.weather.pk,
                "notification_types": ["ios"],
                "notification_filter": "focus",
                "notification_frequency": "hour_2",
            },
        )

        self.assertEqual((response.json()["code"], response.json()["reason"]), (-1, "invalid_frequency"))
        setting = MUserFeedNotification.objects.get(user_id=self.solo.pk, feed_id=self.weather.pk)
        self.assertEqual(
            (setting.is_web, setting.is_ios, setting.is_focus, setting.frequency),
            (True, False, False, NotificationFrequency.hour_6),
        )

    def test_immediately_and_no_frequency_send_every_story_at_once_as_before(self):
        self.set_frequency(self.solo, self.weather, "immediately", "web", "android")
        desk = self.site("solo-desk")
        self.follow(self.solo, desk)
        self.own_setting(self.solo, desk, "web")

        self.assertEqual(
            self.arrive(self.weather, "Rain", "Wind"),
            {"solo": ["android: Rain", "android: Wind", "browser: Rain", "browser: Wind"]},
        )
        self.assertEqual(self.arrive(self.weather, "Hail"), {"solo": ["android: Hail", "browser: Hail"]})
        self.assertEqual(self.arrive(desk, "Desk memo"), {"solo": ["browser: Desk memo"]})
        self.assertEqual(self.arrive(desk, "Desk lunch"), {"solo": ["browser: Desk lunch"]})
        self.assertEqual(self.held_keys(self.solo), [])
        self.assertEqual(self.flush(minutes=25 * 60), {})

    def test_the_first_story_of_a_quiet_window_comes_at_once_and_the_rest_as_one_summary_when_it_ends(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email", "ios", "android")

        self.assertEqual(
            self.arrive(self.weather, "Rain"),
            {"solo": ["android: Rain", "browser: Rain", "email: weather: Rain", "iphone: Rain"]},
        )
        self.assertEqual(self.arrive(self.weather, "Wind", "Hail"), {})
        self.assertEqual(self.flush(minutes=30), {})
        self.clock += 31 * 60
        # test_frequency.py: a story between the window's end and the run that sends its summary joins it.
        self.assertEqual(self.arrive(self.weather, "Sleet"), {})

        summary = self.flush(minutes=1)

        self.assertEqual(
            summary,
            {
                "solo": [
                    "android: 3 new, newest Sleet",
                    "browser: 3 new stories",
                    "email: weather: 3 new stories",
                    "iphone: 3 new stories",
                ]
            },
        )
        sleet = self.stories["Sleet"].story_hash
        self.assertEqual(
            self.ios_payloads[-1],
            {
                "aps": {"alert": {"title": "weather", "body": "3 new stories"}, "mutable-content": 1},
                "type": "summary",
                "story_feed_id": self.weather.pk,
                "story_hash": sleet,
                "count": 3,
            },
        )
        self.assertEqual(
            self.android_data[-1],
            {
                "type": "summary",
                "story_feed_id": str(self.weather.pk),
                "count": "3",
                "story_hash": sleet,
                "user_id": str(self.solo.pk),
            },
        )
        self.assertIn(("solo", "notification:%s,3 new stories" % sleet), self.messages)
        self.assertEqual(self.flush(minutes=61), {})

    def test_one_held_story_is_sent_as_the_story_itself(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email", "android")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind")

        self.assertEqual(
            self.flush(minutes=61),
            {"solo": ["android: Wind", "browser: Wind", "email: weather: Wind"]},
        )

    def test_a_summary_counts_every_held_story_and_lists_the_newest_twenty(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email")
        self.arrive(self.weather, "Rain")
        updates = ["Update %s" % number for number in range(1, 27)]
        self.assertEqual(self.arrive(self.weather, *updates), {})

        self.assertEqual(
            self.flush(minutes=61),
            {"solo": ["browser: 26 new stories", "email: weather: 26 new stories"]},
        )
        listed = [line for line in mail.outbox[0].body.splitlines() if line.startswith("Update ")]
        self.assertEqual(listed, list(reversed(updates))[:20])
        self.assertIn("And 6 more stories.", mail.outbox[0].body)

    def test_a_story_read_before_the_window_ends_is_left_out_of_its_summary(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail", "Fog")
        self.mark_read(self.solo, self.stories["Wind"])

        self.assertEqual(
            self.flush(minutes=61),
            {"solo": ["browser: 2 new stories", "email: weather: 2 new stories"]},
        )
        listed = [line for line in mail.outbox[0].body.splitlines() if line in ("Wind", "Hail", "Fog")]
        self.assertEqual(listed, ["Fog", "Hail"])

    def test_nothing_is_sent_with_nothing_left_and_the_next_story_comes_at_once(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web")
        self.arrive(self.weather, "Rain")
        self.assertEqual(self.flush(minutes=61), {})
        self.assertEqual(self.arrive(self.weather, "Wind"), {"solo": ["browser: Wind"]})
        self.assertEqual(self.arrive(self.weather, "Hail"), {})
        self.mark_read(self.solo, self.stories["Hail"])

        self.assertEqual(self.flush(minutes=61), {})

        self.assertEqual(self.arrive(self.weather, "Sleet"), {"solo": ["browser: Sleet"]})

    def test_a_classifier_notification_goes_out_at_once_and_is_left_out_of_the_summary(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email")
        MUserClassifierNotification.objects.create(
            user_id=self.solo.pk,
            classifier_type="title",
            classifier_value="Storm",
            scope="feed",
            feed_id=self.weather.pk,
            is_web=True,
            is_email=True,
        )
        self.arrive(self.weather, "Rain")

        self.assertEqual(
            self.arrive(self.weather, "Storm warning", "Calm"),
            {"solo": ["browser: Storm warning", "email: weather: Storm warning"]},
        )
        self.assertEqual(self.flush(minutes=61), {"solo": ["browser: Calm", "email: weather: Calm"]})

    def test_a_channel_turned_off_or_a_setting_removed_before_the_window_ends_is_not_sent(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        self.set_frequency(self.solo, self.weather, "hour_1", "web")

        self.assertEqual(self.flush(minutes=61), {"solo": ["browser: 2 new stories"]})

        self.assertEqual(self.arrive(self.weather, "Fog", "Sleet"), {})
        self.set_notifications(self.solo, self.weather)
        self.assertEqual(self.flush(minutes=61), {})
        self.assertEqual(self.held_keys(self.solo), [])

    def test_overlapping_runs_of_the_task_send_one_summary(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "ios")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        self.on_push = FlushHeldNotifications

        self.assertEqual(
            self.flush(minutes=61), {"solo": ["browser: 2 new stories", "iphone: 2 new stories"]}
        )

    def test_a_run_that_dies_after_taking_a_summary_leaves_what_it_had_not_sent_to_a_later_run(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "ios", "android")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        send_summary_ios = MUserFeedNotification.send_summary_ios

        def dying(sender, *args, **kwargs):
            # test_frequency.py: the worker stops partway, here as it starts the iPhone summary, and only once.
            if not sender.is_ios:
                return send_summary_ios(sender, *args, **kwargs)
            MUserFeedNotification.send_summary_ios = send_summary_ios
            raise SystemExit("worker stopped")

        self.patch(MUserFeedNotification, "send_summary_ios", new=dying)
        with self.assertRaises(SystemExit):
            self.flush(minutes=61)
        self.assertEqual(self.sent_before_dying(), ["browser: 2 new stories"])

        self.assertEqual(self.flush(minutes=10), {})
        self.let_claims_run_out(self.solo)
        self.assertEqual(
            self.flush(minutes=25), {"solo": ["android: 2 new, newest Hail", "iphone: 2 new stories"]}
        )

    def sent_before_dying(self):
        return sorted(
            "browser: %s" % message.split(",", 1)[1]
            for channel, message in self.messages
            if message.startswith("notification:")
        )

    def test_an_email_summary_counts_once_against_the_days_email_limit(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "email")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail", "Fog")
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        emails_sent_key = notification_models.emails_sent_key()
        before = int(statistics.hget(emails_sent_key, self.solo.pk) or 0)

        self.assertEqual(self.flush(minutes=61), {"solo": ["email: weather: 3 new stories"]})

        self.assertEqual(int(statistics.hget(emails_sent_key, self.solo.pk) or 0) - before, 1)

    def test_a_story_that_arrives_after_a_run_died_waits_for_the_next_summary(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "ios")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        send_summary_ios = MUserFeedNotification.send_summary_ios

        def dying(sender, *args, **kwargs):
            # test_frequency.py: the worker stops as it starts the iPhone summary, after the browser's, and only once.
            if not sender.is_ios:
                return send_summary_ios(sender, *args, **kwargs)
            MUserFeedNotification.send_summary_ios = send_summary_ios
            raise SystemExit("worker stopped")

        self.patch(MUserFeedNotification, "send_summary_ios", new=dying)
        with self.assertRaises(SystemExit):
            self.flush(minutes=61)
        self.assertEqual(self.arrive(self.weather, "Fog"), {})
        self.let_claims_run_out(self.solo)

        self.assertEqual(self.flush(minutes=31), {"solo": ["iphone: 2 new stories"]})
        self.assertEqual(self.flush(minutes=61), {"solo": ["browser: Fog", "iphone: Fog"]})

    def test_a_story_a_classifier_sent_early_in_a_daily_window_stays_out_of_its_late_summary(self):
        self.set_frequency(self.solo, self.weather, "hour_24", "web")
        MUserClassifierNotification.objects.create(
            user_id=self.solo.pk,
            classifier_type="title",
            classifier_value="Storm",
            scope="feed",
            feed_id=self.weather.pk,
            is_web=True,
        )
        self.arrive(self.weather, "Rain")
        self.assertEqual(
            self.arrive(self.weather, "Storm warning", "Calm"), {"solo": ["browser: Storm warning"]}
        )

        # test_frequency.py: the run comes 30 minutes after the daily window ends.
        self.age_marks(self.solo, (24 * 60 + 30) * 60)

        self.assertEqual(self.flush(minutes=24 * 60 + 30), {"solo": ["browser: Calm"]})

    def test_a_summary_leaves_out_a_story_claimed_meanwhile_and_marks_the_stories_it_sent(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail", "Fog")
        unread_stories = frequency._unread_stories

        def read_then_claimed_elsewhere(recipient, hashes):
            # test_frequency.py: a classifier notification claims Fog on the browser after the summary read it.
            stories = unread_stories(recipient, hashes)
            MUserClassifierNotification.claim_story_channels(
                self.solo.pk, self.stories["Fog"].story_hash, is_web=True
            )
            return stories

        self.patch(frequency, "_unread_stories", new=read_then_claimed_elsewhere)

        self.assertEqual(self.flush(minutes=61), {"solo": ["browser: 2 new stories"]})

        MUserClassifierNotification.objects.create(
            user_id=self.solo.pk,
            classifier_type="title",
            classifier_value="Wind",
            scope="feed",
            feed_id=self.weather.pk,
            is_web=True,
        )
        self.assertEqual(
            self.sending(
                lambda: MUserClassifierNotification.push_classifier_notifications(self.weather.pk, 3)
            ),
            {},
        )

    def test_each_pair_is_leased_from_when_it_is_taken(self):
        desk = self.site("solo-desk")
        self.follow(self.solo, desk)
        self.set_frequency(self.solo, self.weather, "hour_1", "ios")
        self.set_frequency(self.solo, desk, "hour_1", "ios")
        self.arrive(self.weather, "Rain")
        self.clock += 60
        self.arrive(desk, "Desk memo")
        self.arrive(self.weather, "Wind", "Hail")
        self.arrive(desk, "Desk lunch", "Desk meeting")

        def slow_first_pair():
            # test_frequency.py: the first pair's push takes past the lease, and a second run starts during the
            # next pair's push.
            self.clock += (frequency.LEASE_SECONDS // 60 + 1) * 60
            self.on_push = FlushHeldNotifications

        self.on_push = slow_first_pair

        self.assertEqual(self.flush(minutes=61), {"solo": ["iphone: 2 new stories", "iphone: 2 new stories"]})
        # test_frequency.py: the run that sent the desk's summary also finished it, so its next window holds this.
        self.assertEqual(self.arrive(desk, "Desk party"), {})

    def test_only_the_run_that_holds_a_pairs_lease_finishes_it(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        self.clock += 61 * 60
        pair = frequency.pair_name(self.solo.pk, self.weather.pk, self.solo.pk)
        first_token = frequency.take_pair(self.r, pair)[0]
        self.clock += (frequency.LEASE_SECONDS // 60 + 1) * 60
        second_token = frequency.take_pair(self.r, pair)[0]

        self.assertFalse(frequency.finish_pair(self.r, pair, first_token, True, 60 * 60))

        self.assertEqual(self.r.get(frequency.lease_key(pair)), second_token)
        self.assertEqual(self.r.zcard(frequency.taking_key(pair)), 2)
        self.assertTrue(frequency.finish_pair(self.r, pair, second_token, True, 60 * 60))

    def test_a_run_that_lost_its_lease_records_no_channel_as_finished(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "ios", "android")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")

        def another_run_takes_over():
            # test_frequency.py: this run's iPhone push takes past its lease, and another run sends the pair meanwhile.
            self.clock += (frequency.LEASE_SECONDS // 60 + 1) * 60
            FlushHeldNotifications()

        self.on_push = another_run_takes_over
        self.flush(minutes=61)
        self.assertEqual(self.arrive(self.weather, "Fog", "Sleet"), {})

        self.assertEqual(
            self.flush(minutes=61),
            {"solo": ["android: 2 new, newest Sleet", "browser: 2 new stories", "iphone: 2 new stories"]},
        )

    def test_a_summary_claims_and_marks_its_stories_in_one_round_trip_a_channel(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email", "ios", "android")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, *["Update %s" % number for number in range(1, 21)])
        send_packed_command = redis.connection.Connection.send_packed_command
        round_trips = []

        def counting(connection, command, *args, **kwargs):
            packet = command.encode() if isinstance(command, str) else command
            packet = b"".join(packet) if isinstance(packet, (list, tuple)) else packet
            if b"story_notified:" in packet:
                round_trips.append(packet)
            return send_packed_command(connection, command, *args, **kwargs)

        self.patch(redis.connection.Connection, "send_packed_command", new=counting)

        sent = self.flush(minutes=61)

        self.assertEqual(
            sent,
            {
                "solo": [
                    "android: 20 new, newest Update 20",
                    "browser: 20 new stories",
                    "email: weather: 20 new stories",
                    "iphone: 20 new stories",
                ]
            },
        )
        self.assertEqual(len(round_trips), 2 * 4)

    def test_a_pair_whose_source_is_not_the_recipients_own_setting_is_dropped_and_the_run_goes_on(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        setting = MUserFeedNotification.objects.get(user_id=self.solo.pk, feed_id=self.weather.pk)
        # test_frequency.py: a story only these pairs hold, after one that opens their windows, for a source this
        # release does not send for and for another account's id.
        fog = self.story(self.weather, "Fog", days_ago=0.01)
        sources = ["r7", self.owner.pk]
        for source in sources:
            for story in (self.stories["Rain"], fog):
                frequency.holds_story(
                    setting, {"story_hash": story.story_hash, "story_date": story.story_date}, source
                )

        self.assertEqual(self.flush(minutes=61), {"solo": ["browser: 2 new stories"]})

        for source in sources:
            unknown = frequency.pair_name(self.solo.pk, self.weather.pk, source)
            with self.subTest(source=source):
                self.assertIsNone(self.r.zscore(frequency.FLUSH_KEY, unknown))
                self.assertEqual(
                    self.r.keys("notify_held*:%s" % unknown)
                    + self.r.keys("notify_taking*:%s" % unknown)
                    + self.r.keys("notify_lease:%s" % unknown),
                    [],
                )

    def test_a_summary_that_fails_is_logged_by_its_pair_channel_and_class_never_its_message(self):
        self.set_frequency(self.solo, self.weather, "hour_1", "web", "email")
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")
        send_summary_email = MUserFeedNotification.send_summary_email

        def refused_once(sender, *args, **kwargs):
            MUserFeedNotification.send_summary_email = send_summary_email
            raise smtplib.SMTPRecipientsRefused({"solo@example.com": (550, b"5.1.1 mailbox unavailable")})

        self.patch(MUserFeedNotification, "send_summary_email", new=refused_once)

        with self.assertLogs("newsblur", level="ERROR") as logs:
            self.flush(minutes=61)

        logged = "\n".join(logs.output)
        pair = frequency.pair_name(self.solo.pk, self.weather.pk, self.solo.pk)
        self.assertIn("%s~SN failed on email" % pair, logged)
        self.assertIn("SMTPRecipientsRefused", logged)
        self.assertNotIn("solo@example.com", logged)

    def test_a_pair_whose_sending_fails_is_tried_again_later_and_the_run_goes_on(self):
        desk = self.site("solo-desk")
        self.follow(self.solo, desk)
        self.set_frequency(self.solo, self.weather, "hour_1", "email", "web")
        self.set_frequency(self.solo, desk, "hour_1", "email", "web")
        self.arrive(self.weather, "Rain")
        self.clock += 60
        self.arrive(desk, "Desk memo")
        self.arrive(self.weather, "Wind", "Hail")
        self.arrive(desk, "Desk lunch", "Desk meeting")
        send_summary_email = MUserFeedNotification.send_summary_email

        def failing_once(sender, *args, **kwargs):
            MUserFeedNotification.send_summary_email = send_summary_email
            raise RuntimeError("the mail server went away")

        self.patch(MUserFeedNotification, "send_summary_email", new=failing_once)

        self.assertEqual(
            self.flush(minutes=61), {"solo": ["browser: 2 new stories", "email: solo-desk: 2 new stories"]}
        )
        self.let_claims_run_out(self.solo)
        self.assertEqual(
            self.flush(minutes=frequency.LEASE_SECONDS // 60 + 1),
            {"solo": ["browser: 2 new stories", "email: weather: 2 new stories"]},
        )

    def test_a_summary_no_channel_handed_over_opens_no_window(self):
        self.set_frequency(self.solo, self.weather, "hour_24", "email")
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        emails_sent_key = notification_models.emails_sent_key()
        statistics.hset(emails_sent_key, self.solo.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)
        self.arrive(self.weather, "Rain")
        self.arrive(self.weather, "Wind", "Hail")

        self.assertEqual(self.flush(minutes=24 * 60 + 1), {})

        # test_frequency.py: an hour later, a new day, with the day's emails counted afresh.
        statistics.hdel(emails_sent_key, self.solo.pk)
        self.clock += 60 * 60
        self.assertEqual(self.arrive(self.weather, "Fog"), {"solo": ["email: weather: Fog"]})
