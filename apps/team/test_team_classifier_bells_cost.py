"""A fetch of a site no team holds sends a person's own classifier notifications, their bells, with the commands it ran
before bells rang on team sites (apps/notifications/models.py push_classifier_notifications, apps/team/bells.py): every
SQL query, Redis command and Mongo command of the fetch's two notification checks and of the classifier notification
task they queue, compared with a recording made on the commit before. It holds for a Premium Archive account on no
team, a Premium Pro account on no team and a teammate whose team holds other sites, each with a bell on a site, on a
folder, on all sites and on a natural language classifier, and for a site that nobody with a bell follows."""

import datetime
import json as stdlib_json
import os
import re
from types import SimpleNamespace

import redis
from django.core import mail
from django.test import TestCase

from apps.analyzer import jev
from apps.analyzer.models import MClassifierPrompt
from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.notifications.tasks import QueueClassifierNotifications, QueueNotifications
from apps.profile.models import Profile
from apps.team.notify_rules import sync_notification_markers
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_team_extras_cost import ExtrasRecordingMixin, in_any_order

# apps/team/test_team_classifier_bells_cost.py: what each fetch ran on the commit before bells rang on team sites.
# Written by running Test_ClassifierBellCostOnSitesNoTeamHolds with RECORD_TEAM_BELL_COMMANDS=1 on that commit. A
# column later work adds to the team's row is added by hand to the query that reads the whole row, such as
# Team.story_state_since (apps/team/story_state.py) and Team.folder_days_through (apps/team/folder_days.py).
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_classifier_bells_commands.json")
# apps/team/test_team_classifier_bells_cost.py: what each bell request ran on that commit. Written by running
# Test_ClassifierBellCostOnSitesNoTeamHolds with RECORD_TEAM_BELL_SAVE_COMMANDS=1 on it.
RECORDED_SAVE_COMMANDS = os.path.join(
    os.path.dirname(__file__), "test_team_classifier_bell_saves_commands.json"
)

# apps/team/test_team_classifier_bells_cost.py: the block of account, site and team ids of the bell tests
# (apps/team/test_team_classifier_bells.py), whose cleanup removes what is kept under them.
BELL_IDS = (("auth_user", 961000), ("feeds", 994021000), ("team_team", 961000))
FIRST_BELL_TEAM_ID = 961000
LAST_BELL_TEAM_ID = FIRST_BELL_TEAM_ID + 999
# apps/team/test_team_classifier_bells_cost.py: a natural language classifier's id in the key its verdicts are cached
# under (apps/analyzer/models.py MClassifierPrompt._cache_key), which is new on every run.
OBJECT_ID = re.compile(r"\b[0-9a-f]{24}\b")


def fetched(feed, new_stories):
    """The fetch's two notification checks for a site with new stories, as utils/feed_fetcher.py makes them, and the
    task each queues, run here in place of queueing it."""
    if MUserFeedNotification.feed_has_users(feed.pk) > 0:
        QueueNotifications(feed.pk, new_stories)
    if MUserClassifierNotification.feed_has_users(feed.pk):
        QueueClassifierNotifications(feed.pk, new_stories)


class ClassifierBellsMixin(ExtrasRecordingMixin):
    """apps/team/test_team_classifier_bells_cost.py: Harbor Dispatch as ReadingMixin has it, in this block of ids, with
    every sender stood in for: what each phone, browser and email was sent is kept, by username, and nothing leaves the
    test. Bells and their team's markers are removed after each test."""

    first_ids = BELL_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_bell_state)
        self.said = []
        test = self

        class SayingAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                body = notification.payload.to_dict()["aps"]["alert"]["body"]
                test.said.append((device_token.split("-", 1)[1], "iphone: %s" % body))

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            said = "android: %s" % json["message"]["data"].get("story_hash")
            test.said.append((json["message"]["token"].split("-", 1)[1], said))
            return SimpleNamespace(status_code=200)

        # test_team_classifier_bells_cost.py: a natural language classifier's verdicts are only ever read from the
        # cache here, and a test fails if anything asks the model for one (apps/analyzer/models.py _run_classifiers).
        self.model_asked = self.patch(jev, "classify_stories", return_value={})
        self.addCleanup(lambda: self.assertFalse(self.model_asked.called))
        self.patch(notification_models, "APNSClient", new=SayingAPNSClient)
        self.patch(notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post))
        self.patch(
            redis.Redis,
            "publish",
            side_effect=lambda channel, message: test.said.append((channel, "browser: %s" % message)),
        )

    def delete_bell_state(self):
        MUserClassifierNotification.objects(
            user_id__lte=-FIRST_BELL_TEAM_ID, user_id__gte=-LAST_BELL_TEAM_ID
        ).delete()
        MUserFeedNotification.objects(
            user_id__lte=-FIRST_BELL_TEAM_ID, user_id__gte=-LAST_BELL_TEAM_ID
        ).delete()
        for pattern in (
            "team:nmap:v*:961[0-9][0-9][0-9]:*",
            "team:nsync:961[0-9][0-9][0-9]",
            "notify_budget:team:961[0-9][0-9][0-9]:*",
        ):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def seen_today_with_phones(self, user):
        Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
        MUserNotificationTokens.objects.create(user_id=user.pk, ios_tokens=["iphone-%s" % user.username])
        MUserAndroidTokens.objects.create(user_id=user.pk, android_tokens=["android-%s" % user.username])

    def bell(self, user, classifier_type, value, scope="feed", feed=None, folder_name="", *channels):
        return MUserClassifierNotification.objects.create(
            user_id=user.pk,
            classifier_type=classifier_type,
            classifier_value=value,
            scope=scope,
            feed_id=feed.pk if feed else 0,
            folder_name=folder_name,
            is_email="email" in channels,
            is_web="web" in channels,
            is_ios="ios" in channels,
            is_android="android" in channels,
        )

    def focus_prompt(self, user, prompt, feed=None, folder_name=""):
        return MClassifierPrompt.objects.create(
            user_id=user.pk,
            feed_id=feed.pk if feed else 0,
            folder_id=folder_name,
            prompt=prompt,
            classifier_type="focus",
        )

    def cached_verdicts(self, user, prompt, feed, verdicts):
        """Verdicts of a natural language classifier on a site's stories, {story: score}, cached on the account as the
        fetch caches them before its notification checks."""
        MClassifierPrompt.set_cached_scores(
            user.pk, str(prompt.id), feed.pk, {story.story_hash: score for story, score in verdicts.items()}
        )

    def sending(self, run):
        """{username: [what they were sent]} while run() ran: "email: " and the subject, "iphone: " and what the phone
        shows, "android: " and what the app was handed, "browser: " and what an open page was told."""
        self.said.clear()
        mail.outbox.clear()
        run()
        sent = {}
        for message in mail.outbox:
            sent.setdefault(message.to[0].split(" ")[0], []).append("email: %s" % message.subject)
        for username, said in self.said:
            sent.setdefault(username, []).append(said)
        return {username: sorted(said) for username, said in sent.items()}

    def redis_arg(self, arg, names):
        written = super().redis_arg(arg, names)
        return OBJECT_ID.sub("<oid>", written) if isinstance(written, str) else written

    def mongo_value(self, value, names):
        written = super().mongo_value(value, names)
        return OBJECT_ID.sub("<oid>", written) if isinstance(written, str) else written
