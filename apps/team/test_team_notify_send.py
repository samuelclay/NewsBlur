"""What a team's notification rules send when a fetch brings a team site new stories (apps/team/notify_send.py), each
test from the fetch's notification run (apps/notifications/models.py push_feed_notifications) or the summaries' task
(apps/notifications/tasks.py FlushHeldNotifications), with every sender stood in for.

Ways this can fail, listed before the code (design 2's 11d, the reconcile's S5 row and the brief):
- a teammate with their own setting and a rule on one site, or two rules on one site, gets a story twice on a channel;
- a classifier notification sends a story again on a channel a rule already sent it on;
- a dropped channel is sent on an optional rule, or a rule they turned off still sends, or a required rule's channel
  isn't sent; what is sent differs from the feed list's notification_types;
- a story goes to someone who can't see the site, or who no longer sees the folder by the time a summary is sent;
- a rule's browser push goes to another teammate's browsers, or what the push service did is not recorded on the
  browser it went to;
- the owner's global or own folder training, or a teammate's own training, changes who is notified;
- a story the team's training hides is sent;
- Focus differs from the story list's score for the same story;
- a liked site's stories don't count as Focus;
- "How often" sends more than the first story of a window at once, two rules share one window, or a held rule pair is
  dropped as an unknown source instead of summarized;
- one person's hour reaches another, or a person's hour holds their email;
- the per source hour counts the site instead of the rule;
- the per check limit is per rule instead of per person;
- a team with empty limit columns gets anything but the defaults, or one team's limits reach another team sending to
  the same site;
- a rule's emails go past the teammate's own notification emails a day;
- a later fetch resends;
- a lapsed team sends, at once or in a summary.
That an account on no team and a site no team holds run nothing new is the recorded comparison in
apps/team/test_team_extras_cost.py."""

import datetime

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.test import TestCase

from apps.analyzer.models import MClassifierAuthor, MClassifierFeed, MClassifierTitle
from apps.notifications import budget
from apps.notifications import models as notification_models
from apps.notifications import web_push
from apps.notifications.models import (
    PUSH_ACCEPTED,
    MNotificationDevice,
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember, TeamNotificationRule
from apps.team.notify_rules import rules_changed
from apps.team.sites import add_team_site
from apps.team.test_folder_callers import CITY_HALL
from apps.team.test_team_notifications import WEEK_AGO, FrequencyMixin
from apps.team.test_team_notify_rules import NotifyRulesMixin

# apps/team/test_team_notify_send.py: the team rules' tests' thousand of account, site and team ids, which no other
# test file uses: this file's from the start of it, a cost test's from 949500. Team ids are in it too, since the rule
# map, the markers and the rules' hourly counts are kept under the team's id in the Redis and Mongo the dev server
# shares, and the cleanup below removes them for the whole thousand.
NOTIFY_SEND_IDS = (("auth_user", 949000), ("feeds", 994009000), ("team_team", 949000))
FIRST_TEAM_ID = 949000
LAST_TEAM_ID = FIRST_TEAM_ID + 999
EVERYONE = ("marta", "owner", "rosa", "tomas")


def phone(title):
    return ["android: %s" % title, "iphone: %s" % title]


class NotifySendMixin(NotifyRulesMixin, FrequencyMixin):
    """apps/team/test_team_notify_send.py: Harbor Dispatch as NotifyRulesMixin has it, harbor in the team's top level
    folder, city in City Hall, which everyone sees, and rival in Competitors, which marta and the owner see, with one
    clock for windows and hours, a minute into a clock hour so a test's stories share every hour's count. A rule's
    markers are dated a week ago, as each person's own setting is, so the tests' stories are new to them."""

    first_ids = NOTIFY_SEND_IDS

    def setUp(self):
        super().setUp()
        self.clock = budget.hour_start(self.clock) + 60
        self.addCleanup(self.delete_training)

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).delete()
        for pattern in (
            "team:nmap:v*:949[0-9][0-9][0-9]:*",
            "team:nsync:949[0-9][0-9][0-9]",
            "notify_budget:team:949[0-9][0-9][0-9]:*",
            "team:alert_dedup:949[0-9][0-9][0-9]:*",
        ):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def delete_budget_state(self):
        """FrequencyMixin's, for the devices of everyone a test made: a second team's people and teammates who joined
        during the test too."""
        self.people = list(User.objects.filter(pk__gte=NOTIFY_SEND_IDS[0][1]))
        super().delete_budget_state()

    def delete_training(self):
        """The training a test gives that no mixin removes."""
        user_ids = list(User.objects.filter(pk__gte=NOTIFY_SEND_IDS[0][1]).values_list("pk", flat=True))
        for document in (MClassifierFeed, MClassifierAuthor):
            document.objects(user_id__in=user_ids).delete()

    def rule(self, place, trigger="every", audience="everyone", people=(), **fields):
        rule = super().rule(place, trigger=trigger, audience=audience, people=people, **fields)
        self.age_markers()
        return rule

    def age_markers(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).update(
            set__last_notification_date=datetime.datetime.now() - WEEK_AGO
        )

    def set_limits(self, team=None, **limits):
        """The owner's limits, written on the team's row as POST /team/notifications/limits writes them."""
        Team.objects.filter(pk=(team or self.team).pk).update(**limits)

    def like_title(self, user, feed, title, score=1):
        """Training on a site, with its subscription marked trained, as the trainer saves it."""
        MClassifierTitle.objects.create(
            user_id=user.pk, feed_id=feed.pk, social_user_id=0, title=title, score=score
        )
        UserSubscription.objects.filter(user=user, feed=feed).update(is_trained=True)

    def kinds(self, sent):
        """{username: the notification types they were sent}, named as the feed list names them."""
        names = {"iphone": "ios", "android": "android", "browser": "web", "email": "email"}
        return {
            username: sorted({names[said.split(":")[0]] for said in saids})
            for username, saids in sent.items()
        }

    def story_list_scores(self, user, feed):
        """{title: score} of a site's stories as the person's story list scores them."""
        stories = self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"]
        return {story["story_title"]: story["score"] for story in stories}

    def narrow(self, folder, *people):
        """The folder's audience made these people, as a manager's change makes it, in its own transaction."""

        def change():
            with transaction.atomic():
                TeamFolder.objects.filter(pk=folder.pk).update(audience=TeamFolder.AUDIENCE_CHOSEN)
                TeamFolderMember.objects.filter(
                    team_folder=folder, kind=TeamFolderMember.KIND_AUDIENCE
                ).delete()
                for person in people:
                    TeamFolderMember.objects.create(
                        team_folder=folder, user=person, kind=TeamFolderMember.KIND_AUDIENCE
                    )
                Team.bump_folders_version(self.team.pk)

        self.committed(change)

    def second_team(self, feed):
        """Bay Desk, a second team holding the site in its top level folder, owned by editor with copy as a member, both
        seen today with a phone each, and a rule sending every new story to their phones."""
        editor = User.objects.create_user(username="editor", email="editor@example.com")
        team = self.create_team(editor, name="Bay Desk")
        copy = self.reader("copy")
        self.join(copy, token=self.join_link_token(team, editor))
        for person in (editor, copy):
            Profile.objects.filter(user=person).update(last_seen_on=datetime.datetime.now())
            MUserNotificationTokens.objects.create(
                user_id=person.pk, ios_tokens=["iphone-%s" % person.username]
            )
            MUserAndroidTokens.objects.create(
                user_id=person.pk, android_tokens=["android-%s" % person.username]
            )
        root = TeamFolder.root_of(team)
        self.assertIsNone(add_team_site(TeamMember.objects.get(team=team, user=editor), root, feed))

        def save():
            with transaction.atomic():
                Team.objects.select_for_update().get(pk=team.pk)
                TeamNotificationRule.objects.create(team=team, team_folder=root, trigger="every", phone=True)
                rules_changed(team.pk)

        self.committed(save)
        self.age_markers()
        return Team.objects.get(pk=team.pk)


class Test_TeamRuleRecipients(NotifySendMixin, TestCase):
    def test_a_story_goes_once_on_each_channel_to_everyone_its_rules_reach_with_their_own_setting_beside(
        self,
    ):
        self.add_sites(self.competitors, self.city)
        self.own_setting(self.rosa, self.harbor, "ios", "email")
        self.rule(self.root, phone=True)
        self.rule(self.competitors, phone=True, email=True)

        everyone = phone("Harbor fair")
        self.assertEqual(
            self.arrive(self.harbor, "Harbor fair"),
            {
                "owner": everyone,
                "marta": everyone,
                "rosa": sorted(["email: harbor: Harbor fair"] + everyone),
                "tomas": everyone,
            },
        )
        # test_team_notify_send.py: city is in City Hall, under the top level folder's rule, and in Competitors, under
        # its own: marta and the owner see both.
        both = phone("Council vote") + ["email: city: Council vote"]
        self.assertEqual(
            self.arrive(self.city, "Council vote"),
            {
                "owner": sorted(both),
                "marta": sorted(both),
                "rosa": phone("Council vote"),
                "tomas": phone("Council vote"),
            },
        )

    def test_a_classifier_notification_never_sends_a_story_again_on_a_channel_a_rule_sent_it_on(self):
        self.rule(self.root, phone=True)
        # test_team_notify_send.py: the owner's, whose account holds the team's sites, as a classifier notification
        # of a team site is sent today (apps/notifications/models.py push_classifier_notifications).
        MUserClassifierNotification.objects.create(
            user_id=self.owner.pk,
            classifier_type="title",
            classifier_value="fair",
            feed_id=self.harbor.pk,
            is_ios=True,
            is_email=True,
        )
        fair = self.story(self.harbor, "Harbor fair", days_ago=0.01)
        self.titles[fair.story_hash] = "Harbor fair"

        self.assertEqual(
            self.sending(
                lambda: MUserFeedNotification.push_feed_notifications(self.harbor.pk, new_stories=1)
            )["owner"],
            phone("Harbor fair"),
        )
        # test_team_notify_send.py: the classifier notification comes after the rule's claims have run out, and
        # still finds the story sent on the phone.
        self.let_claims_run_out(self.owner)
        sent = self.sending(
            lambda: MUserClassifierNotification.push_classifier_notifications(self.harbor.pk, 1)
        )
        self.assertEqual(sent, {"owner": ["email: harbor: Harbor fair"]})

    def test_what_a_rule_sends_is_what_the_feed_list_says_after_choices_and_a_required_rule_ignores_them(
        self,
    ):
        rule = self.rule(self.root, phone=True, browser=True, email=True)
        self.choose(self.rosa, rule, phone_off=True)
        self.choose(self.tomas, rule, off=True)

        sent = self.kinds(self.arrive(self.harbor, "Harbor fair"))
        self.assertEqual(sent["rosa"], ["email", "web"])
        self.assertNotIn("tomas", sent)
        for person in (self.owner, self.marta, self.rosa):
            with self.subTest(person=person.username):
                self.assertEqual(sent[person.username], sorted(self.listed_types(person, self.harbor)))

        self.change_rule(rule, required=True)
        sent = self.kinds(self.arrive(self.harbor, "Harbor ferry"))
        self.assertEqual(sent, {username: ["android", "email", "ios", "web"] for username in EVERYONE})

    def test_a_rule_sends_only_to_those_it_reaches_on_the_site_by_the_folder_they_see(self):
        self.add_sites(self.competitors, self.city)
        self.rule(self.root, phone=True)
        self.rule(self.competitors, email=True)

        sent = self.arrive(self.city, "Council vote")
        self.assertEqual(sorted(sent), list(EVERYONE))
        self.assertEqual(
            sorted(username for username, said in sent.items() if "email: city: Council vote" in said),
            ["marta", "owner"],
        )
        self.assertEqual(sorted(self.arrive(self.rival, "Rival scoop")), ["marta", "owner"])

    def test_a_held_story_is_not_summarized_to_someone_who_no_longer_sees_the_rules_folder(self):
        ferry = self.site("ferry")
        ferries = self.team_folder("Ferries", audience=[self.marta, self.rosa], feeds=[ferry])
        # test_team_notify_send.py: ferry is in City Hall too, with no rule, so rosa still reads it after Ferries is
        # narrowed and its stories are still unread for her.
        self.add_sites(self.city_hall, ferry)
        self.rule(ferries, phone=True, frequency="hour_1")
        self.assertEqual(sorted(self.arrive(ferry, "Ferry schedule")), ["marta", "owner", "rosa"])
        self.assertEqual(self.arrive(ferry, "Ferry fares", "Ferry strike"), {})

        self.narrow(ferries, self.marta)

        flushed = self.flush(minutes=61)
        self.assertEqual(sorted(flushed), ["marta", "owner"])
        self.assertEqual(self.held_keys(self.rosa), [])


class Test_TeamRuleBrowsers(NotifySendMixin, TestCase):
    def test_a_rules_browser_push_goes_to_each_teammates_own_browsers_and_is_recorded_on_them(self):
        # test_team_notify_send.py: Web Push on, with the push service stood in for (apps/notifications/web_push.py).
        self.patch(web_push, "available", return_value=True)
        pushed = []

        def push(device, payload, session=None):
            pushed.append((device["push_token"], payload["user_id"], payload["story_hash"]))
            return PUSH_ACCEPTED

        self.patch(web_push, "send", side_effect=push)
        devices = MNotificationDevice._get_collection()
        browsers = {
            person.pk: "https://push.example.test/send/%s" % person.username
            for person in (self.marta, self.rosa)
        }
        for user_id, endpoint in browsers.items():
            devices.insert_one(
                {
                    "device_id": "team-rule-browser-%s" % user_id,
                    "user_id": user_id,
                    "platform": "web",
                    "push_kind": "web",
                    "push_token": endpoint,
                    "web_keys": {},
                }
            )
        self.addCleanup(devices.delete_many, {"device_id": {"$regex": "^team-rule-browser-"}})
        # test_team_notify_send.py: each browser's count of the day's pushes from team rules (apps/notifications/budget.py).
        self.addCleanup(
            self.r.delete,
            *[
                budget.destination_pushes_key(budget.destination_digest(endpoint), budget.today())
                for endpoint in browsers.values()
            ],
        )
        self.rule(self.root, browser=True)

        self.arrive(self.harbor, "Harbor fair")

        fair = self.stories["Harbor fair"].story_hash
        self.assertEqual(
            sorted(pushed), sorted((endpoint, user_id, fair) for user_id, endpoint in browsers.items())
        )
        for user_id in browsers:
            with self.subTest(user_id=user_id):
                self.assertIsNotNone(devices.find_one({"user_id": user_id}).get("last_sent_date"))


class Test_TeamRuleTriggers(NotifySendMixin, TestCase):
    def setUp(self):
        super().setUp()
        # test_team_notify_send.py: the owner's own Desk holds harbor too, so their own folder's training could reach
        # it, as could their global training and rosa's.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        self.like_title(self.owner, self.harbor, "ferry")
        self.train_folder(self.owner, CITY_HALL, "budget")
        self.train_folder(self.owner, "Desk", "tide")
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=0, social_user_id=0, title="surge", score=1, scope="global"
        )
        MClassifierTitle.objects.create(
            user_id=self.rosa.pk, feed_id=0, social_user_id=0, title="schedule", score=-2, scope="global"
        )
        Profile.objects.filter(user=self.rosa).update(has_scoped_classifiers=True)

    def test_a_focus_rule_sends_what_the_teams_story_list_puts_in_focus_and_no_ones_own_training_counts(self):
        self.rule(self.root, trigger="focus", phone=True)

        sent = self.arrive(self.harbor, "Ferry schedule", "Storm surge", "Tide tables")
        sent_titles = {said.split(": ", 1)[1] for said in sent["rosa"]}
        scores = self.story_list_scores(self.rosa, self.harbor)
        self.assertEqual(sent_titles, {title for title, score in scores.items() if score > 0})
        self.assertEqual(sent_titles, {"Ferry schedule"})
        self.assertEqual(self.arrive(self.city, "Budget vote")["rosa"], phone("Budget vote"))

    def test_a_liked_site_puts_its_stories_in_focus_unless_the_teams_training_dislikes_one(self):
        MClassifierFeed.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, score=1
        )
        self.like_title(self.owner, self.harbor, "closed", score=-1)
        self.rule(self.root, trigger="focus", phone=True)

        sent = self.arrive(self.harbor, "Pier open", "Pier closed")
        self.assertEqual(sent, {username: phone("Pier open") for username in EVERYONE})
        self.assertEqual(self.story_list_scores(self.rosa, self.harbor)["Pier open"], 1)

    def test_an_every_story_rule_sends_no_story_the_teams_training_hides(self):
        self.like_title(self.owner, self.harbor, "closed", score=-1)
        self.rule(self.root, phone=True)

        self.assertEqual(
            self.arrive(self.harbor, "Pier open", "Pier closed"),
            {username: phone("Pier open") for username in EVERYONE},
        )


class Test_TeamRuleFrequency(NotifySendMixin, TestCase):
    def test_each_rule_sends_the_first_story_of_its_window_and_summarizes_the_rest_in_its_own_window(self):
        self.add_sites(self.competitors, self.city)
        self.rule(self.city_hall, phone=True, frequency="hour_1")
        self.rule(self.competitors, email=True, frequency="hour_6")

        first = self.arrive(self.city, "Budget vote")
        self.assertEqual(first["marta"], sorted(phone("Budget vote") + ["email: city: Budget vote"]))
        self.assertEqual(first["rosa"], phone("Budget vote"))
        self.assertEqual(self.arrive(self.city, "Budget hearing", "Budget passed"), {})

        hour = self.flush(minutes=61)
        self.assertEqual(sorted(hour), list(EVERYONE))
        self.assertEqual(hour["marta"], ["android: 2 new, newest Budget passed", "iphone: 2 new stories"])
        six_hours = self.flush(minutes=5 * 60)
        self.assertEqual(sorted(six_hours), ["marta", "owner"])
        self.assertEqual([said.split(" (")[0] for said in six_hours["marta"]], ["email: city: 2 new stories"])

    def test_a_rules_held_stories_come_in_its_summary_when_the_window_ends(self):
        self.rule(self.root, phone=True, frequency="hour_1")
        self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(self.arrive(self.harbor, "Harbor ferry"), {})

        self.assertEqual(self.flush(minutes=61), {username: phone("Harbor ferry") for username in EVERYONE})


class Test_TeamRuleLimits(NotifySendMixin, TestCase):
    def test_a_teammates_hour_holds_their_phone_and_browser_until_it_ends_and_reaches_nobody_else(self):
        self.rule(self.root, phone=True, email=True)
        self.set_limits(notify_hourly_limit=5)
        # test_team_notify_send.py: marta has had four of her five this hour.
        hour = budget.hour_start()
        self.r.set("notify_budget:team:%s:teammate:%s:%s" % (self.team.pk, self.marta.pk, hour), 4)

        self.assertEqual(
            self.arrive(self.harbor, "Harbor fair")["marta"],
            sorted(["email: harbor: Harbor fair"] + phone("Harbor fair")),
        )
        ferry = self.arrive(self.harbor, "Harbor ferry")
        self.assertEqual(ferry["marta"], ["email: harbor: Harbor ferry"])
        self.assertEqual(ferry["rosa"], sorted(["email: harbor: Harbor ferry"] + phone("Harbor ferry")))

        self.assertEqual(self.flush(minutes=30), {})
        self.assertEqual(self.flush(minutes=30), {"marta": phone("Harbor ferry")})

    def test_a_rules_hour_counts_its_stories_from_every_site_it_covers(self):
        council = self.site("council")
        self.team_folder("Council", parent=self.city_hall, feeds=[council])
        self.rule(self.city_hall, phone=True)
        self.set_limits(source_hourly_limit=3)

        for feed, title in (
            (self.city, "Budget vote"),
            (self.city, "Budget hearing"),
            (council, "Council vote"),
        ):
            self.assertEqual(self.arrive(feed, title)["rosa"], phone(title))
        self.assertEqual(self.arrive(council, "Council recess"), {})

        self.assertEqual(self.flush(minutes=60), {username: phone("Council recess") for username in EVERYONE})

    def test_each_fetch_sends_each_person_the_teams_stories_of_a_site_up_to_its_limit_from_all_rules_together(
        self,
    ):
        self.add_sites(self.competitors, self.city)
        self.like_title(self.owner, self.city, "liked")
        self.rule(self.city_hall, trigger="focus", phone=True)
        self.rule(self.competitors, email=True)
        self.set_limits(notify_fetch_limit=2)

        sent = self.arrive(self.city, "Liked one", "Liked two", "Plain three", "Plain four")
        self.assertEqual(sent["marta"], ["email: city: Plain four", "email: city: Plain three"])
        self.assertEqual(sent["rosa"], sorted(phone("Liked two") + phone("Liked one")))

    def test_a_team_that_set_no_limits_sends_three_stories_of_a_site_a_fetch(self):
        self.rule(self.root, phone=True)

        sent = self.arrive(self.harbor, "One", "Two", "Three", "Four")
        self.assertEqual(sent["rosa"], sorted(phone("Two") + phone("Three") + phone("Four")))

    def test_each_team_on_a_site_sends_by_its_own_limits(self):
        self.rule(self.root, phone=True)
        self.set_limits(notify_fetch_limit=1)
        self.second_team(self.harbor)

        sent = self.arrive(self.harbor, "One", "Two", "Three")
        self.assertEqual(sent["rosa"], phone("Three"))
        self.assertEqual(sent["copy"], sorted(phone("One") + phone("Two") + phone("Three")))

    def test_a_rules_emails_stop_at_each_teammates_own_daily_limit(self):
        self.rule(self.root, email=True)
        # test_team_notify_send.py: rosa has had her day's notification emails, from her own settings.
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        statistics.hset(
            notification_models.emails_sent_key(), self.rosa.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER
        )

        sent = self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(sorted(sent), ["marta", "owner", "tomas"])


class Test_TeamRuleFetches(NotifySendMixin, TestCase):
    def test_a_later_fetch_of_the_same_stories_sends_nothing_again(self):
        self.rule(self.root, phone=True)
        self.assertEqual(sorted(self.arrive(self.harbor, "Harbor fair")), list(EVERYONE))
        for person in (self.owner, self.marta, self.rosa, self.tomas):
            self.age_marks(person, 10 * 24 * 60 * 60)

        self.assertEqual(
            self.sending(
                lambda: MUserFeedNotification.push_feed_notifications(self.harbor.pk, new_stories=1)
            ),
            {},
        )

    def test_a_lapsed_team_sends_nothing_at_once_or_in_a_summary(self):
        self.rule(self.root, phone=True, frequency="hour_1")
        self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(self.arrive(self.harbor, "Harbor ferry"), {})

        # test_team_notify_send.py: the team's row lapses before its markers are taken away and before its teammates'
        # plans end, as between a lapse's commit and the tasks it queues.
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)

        self.assertEqual(self.flush(minutes=61), {})
        self.assertEqual(self.arrive(self.harbor, "Harbor dredging"), {})
