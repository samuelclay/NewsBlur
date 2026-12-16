"""A team's notification rules posting to its channels (apps/team/notify_send.py post_to_channels, the summaries of
apps/notifications/frequency.py, the post task of apps/team/channel_posts.py), from the rule endpoint, a fetch's
notification run, the summaries' task and the post task, with every address and Slack stood in for.

Ways this can fail, listed before the code (design 2's 12d "Fails if", the reconcile's C4 row and the brief):
- a channel gets a post for each teammate or each rule instead of one for a story, or a story two rules post to one
  channel is counted twice against its limits;
- a story the team's training hides is posted; the owner's own training, or a teammate's choice, or who the rule
  reaches, changes what a channel gets;
- a rule that is not Immediately posts each story;
- a summary is posted for an empty window, twice for one window, or lists a story from another window, rule or
  channel; a Slack summary lists more than 10, a webhook's more than 20;
- a held story is posted after its channel was removed or unlinked, or by a lapsed team;
- a story past a channel limit is lost, or posted at once;
- reading the limits adds a query, or a story costs more for a bigger team;
- a Focus post names a reason that is not why, or in the wrong language;
- a rule is saved with another team's channel, or a save that does not send channels clears them;
- the undo remakes a rule without its links, or with a link to a channel that is gone.
That a team with no channel on any rule runs exactly what it ran before is the recorded comparisons, which pass
unchanged: apps/team/test_team_notify_send_cost.py and apps/team/test_team_extras_cost.py."""

import datetime
import json as stdlib_json

import urllib3
from django.test import TestCase, override_settings
from django.utils import translation

from apps.analyzer.models import MClassifierFeed
from apps.notifications import budget
from apps.notifications.models import MUserFeedNotification
from apps.notifications.tasks import PostToTeamChannel
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.reorganize.test_apply import move, op
from apps.team import channel_posts, channel_secrets, notify_send, slack_api
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from apps.team.notify_rules import rules_changed
from apps.team.test_team_channel_posts import FakeAddress, standard_webhooks_verify
from apps.team.test_team_channels import ADDRESS, KEY_A, stand_in_resolve
from apps.team.test_team_notifications import WEEK_AGO
from apps.team.test_team_notify_places import NotifyPlacesMixin
from apps.team.test_team_notify_send import NotifySendMixin
from apps.team.test_team_notify_send_cost import JOINING, NotifySendCostMixin
from apps.team.test_team_slack import FakeSlack
from utils import url_safety

# apps/team/test_team_channel_rules.py: this file's block of account, site, team and channel ids, which no other test
# file uses, so the rule maps, markers, held pairs (c<channel id>:...) and claims under them are these tests' own. The
# undo tests start at 958500.
CHANNEL_RULE_IDS = (
    ("auth_user", 958000),
    ("feeds", 994018000),
    ("team_team", 958000),
    ("team_teamchannel", 958000),
)
UNDO_IDS = (
    ("auth_user", 958500),
    ("feeds", 994018500),
    ("team_team", 958500),
    ("team_teamchannel", 958500),
)
FIRST_TEAM_ID = 958000
LAST_TEAM_ID = 958999


class ChannelRulesMixin(NotifySendMixin):
    """apps/team/test_team_channel_rules.py: NotifySendMixin's Harbor Dispatch, with every post the send path or the
    summaries queue kept (self.posts), and run through the task when run_posts is set."""

    first_ids = CHANNEL_RULE_IDS

    def setUp(self):
        super().setUp()
        self.posts = []
        self.run_posts = False
        self.patch(PostToTeamChannel, "delay", side_effect=self.queued)
        self.addCleanup(self.delete_channel_state)

    def queued(self, **kwargs):
        self.posts.append(kwargs)
        if self.run_posts:
            PostToTeamChannel.apply(kwargs=kwargs).get()

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).delete()
        for pattern in (
            "team:nmap:v*:958[0-9][0-9][0-9]:*",
            "team:nsync:958[0-9][0-9][0-9]",
            "notify_budget:team:958[0-9][0-9][0-9]:*",
            "team:alert_dedup:958[0-9][0-9][0-9]:*",
        ):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def delete_channel_state(self):
        """The held pairs of the tests' channels and teammates, and the channels' claims."""
        for pattern in (
            "notify_*:c958*",
            "notify_*:958*",
            "team_channel_post:958*",
            "team_channel_slack:958*",
        ):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def age_markers(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_TEAM_ID, user_id__gte=-LAST_TEAM_ID).update(
            set__last_notification_date=datetime.datetime.now() - WEEK_AGO
        )

    def channel(self, name, kind=TeamChannel.KIND_WEBHOOK, team=None, **fields):
        return TeamChannel.objects.create(team=team or self.team, kind=kind, name=name, **fields)

    def rule(self, place, trigger="every", audience="everyone", people=(), channels=(), **fields):
        rule = super().rule(place, trigger=trigger, audience=audience, people=people, **fields)
        if channels:
            self.link(rule, *channels)
        return rule

    def link(self, rule, *channels):
        """Channels linked to a rule as a rule save links them, then the markers dated a week ago, since a rule that
        reaches nobody gets its marker only once it posts somewhere."""

        def save():
            for channel in channels:
                TeamNotificationRuleChannel.objects.create(rule=rule, channel=channel)
            rules_changed(self.team.pk)

        self.locked_change(save)
        self.age_markers()

    def posted(self):
        """What was queued since the last call: "<channel>: <title>" for a story, "<channel>: <count> new, <titles>"
        for a summary."""
        names = dict(TeamChannel.objects.values_list("pk", "name"))
        said = []
        for post in self.posts:
            name = names.get(post["channel_id"], post["channel_id"])
            if post["event"] == "story":
                said.append("%s: %s" % (name, self.titles[post["story_hash"]]))
            else:
                titles = ", ".join(self.titles[story_hash] for story_hash in post["story_hashes"])
                said.append("%s: %s new, %s" % (name, post["count"], titles))
        self.posts.clear()
        return sorted(said)


class Test_RulesPostToChannels(ChannelRulesMixin, TestCase):
    def test_a_story_is_posted_once_to_each_channel_however_many_rules_folders_and_teammates_name_it(self):
        self.add_sites(self.competitors, self.city)
        wall, desk = self.channel("Newsroom wall"), self.channel("City desk")
        self.rule(self.root, phone=True, channels=[wall])
        self.rule(self.competitors, email=True, channels=[wall, desk])
        # test_team_channel_rules.py: two stories a fetch is the limit, so a story counted twice for wall would hold
        # the second.
        self.set_limits(channel_fetch_limit=2)

        self.arrive(self.city, "Council vote", "Budget vote")

        self.assertEqual(
            self.posted(),
            [
                "City desk: Budget vote",
                "City desk: Council vote",
                "Newsroom wall: Budget vote",
                "Newsroom wall: Council vote",
            ],
        )

    def test_a_rule_posts_what_the_teams_training_lets_through_even_when_it_reaches_nobody(self):
        wall = self.channel("Newsroom wall")
        self.like_title(self.owner, self.harbor, "closed", score=-1)
        # test_team_channel_rules.py: nobody is assigned to the top level folder, so the rule reaches no teammate.
        self.rule(self.root, audience="assigned", channels=[wall])

        self.assertEqual(self.arrive(self.harbor, "Pier open", "Pier closed"), {})
        self.assertEqual(self.posted(), ["Newsroom wall: Pier open"])

    def test_no_teammates_choice_changes_what_a_channel_gets(self):
        wall = self.channel("Newsroom wall")
        rule = self.rule(self.root, phone=True, channels=[wall])
        for person in (self.owner, self.marta, self.rosa, self.tomas):
            self.choose(person, rule, off=True)

        self.assertEqual(self.arrive(self.harbor, "Harbor fair"), {})
        self.assertEqual(self.posted(), ["Newsroom wall: Harbor fair"])


class Test_ChannelSummaries(ChannelRulesMixin, TestCase):
    def test_a_rule_not_sent_immediately_posts_its_windows_first_story_and_one_summary_of_the_rest(self):
        wall = self.channel("Newsroom wall")
        self.rule(self.root, channels=[wall], frequency="hour_6")

        self.arrive(self.harbor, "Harbor fair")
        self.assertEqual(self.posted(), ["Newsroom wall: Harbor fair"])
        self.arrive(self.harbor, "Harbor ferry", "Harbor dredging")
        self.assertEqual(self.posted(), [])

        self.flush(minutes=60)
        self.assertEqual(self.posted(), [])
        self.flush(minutes=5 * 60 + 1)
        self.assertEqual(self.posted(), ["Newsroom wall: 2 new, Harbor dredging, Harbor ferry"])
        # test_team_channel_rules.py: the next window held nothing, so nothing is posted, and the last one is not
        # posted again.
        self.flush(minutes=6 * 60 + 1)
        self.assertEqual(self.posted(), [])

    def test_each_summary_lists_only_the_stories_its_own_window_held_for_its_rule_and_channel(self):
        self.add_sites(self.competitors, self.city)
        wall, desk = self.channel("Newsroom wall"), self.channel("City desk")
        self.rule(self.city_hall, channels=[wall], frequency="hour_1")
        # test_team_channel_rules.py: wall is decided by City Hall's shorter window, desk by this rule alone.
        self.rule(self.competitors, channels=[wall, desk], frequency="hour_6")

        self.arrive(self.city, "Budget vote")
        self.assertEqual(self.posted(), ["City desk: Budget vote", "Newsroom wall: Budget vote"])
        self.arrive(self.city, "Budget hearing", "Budget passed")
        self.flush(minutes=61)
        self.assertEqual(self.posted(), ["Newsroom wall: 2 new, Budget passed, Budget hearing"])

        self.arrive(self.city, "Budget signed")
        self.flush(minutes=5 * 60)
        self.assertEqual(
            self.posted(),
            [
                "City desk: 3 new, Budget signed, Budget passed, Budget hearing",
                "Newsroom wall: 1 new, Budget signed",
            ],
        )

    def test_what_was_held_for_a_channel_since_removed_or_unlinked_is_dropped(self):
        wall, desk = self.channel("Newsroom wall"), self.channel("City desk")
        rule = self.rule(self.root, phone=True, channels=[wall, desk], frequency="hour_1")
        self.arrive(self.harbor, "Harbor fair")
        self.arrive(self.harbor, "Harbor ferry")
        self.assertEqual(self.posted(), ["City desk: Harbor fair", "Newsroom wall: Harbor fair"])

        def change():
            TeamChannel.objects.filter(pk=wall.pk).delete()
            TeamNotificationRuleChannel.objects.filter(rule=rule, channel=desk).delete()
            rules_changed(self.team.pk)

        self.locked_change(change)

        self.flush(minutes=61)
        self.assertEqual(self.posted(), [])
        self.assertEqual(list(self.r.scan_iter(match="notify_held*:c958*")), [])

    def test_a_lapsed_team_posts_nothing_at_once_or_in_a_summary(self):
        wall = self.channel("Newsroom wall")
        self.rule(self.root, channels=[wall], frequency="hour_1")
        self.arrive(self.harbor, "Harbor fair")
        self.arrive(self.harbor, "Harbor ferry")
        self.posted()

        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)

        self.flush(minutes=61)
        self.arrive(self.harbor, "Harbor dredging")
        self.assertEqual(self.posted(), [])


class Test_ChannelLimits(ChannelRulesMixin, TestCase):
    def test_stories_past_a_channels_limit_a_fetch_are_held_until_the_hour_ends_and_come_in_its_summary(self):
        wall = self.channel("Newsroom wall")
        self.rule(self.root, channels=[wall])
        self.set_limits(channel_fetch_limit=2)

        self.arrive(self.harbor, "One", "Two", "Three", "Four")
        self.assertEqual(self.posted(), ["Newsroom wall: Four", "Newsroom wall: Three"])

        self.flush(minutes=30)
        self.assertEqual(self.posted(), [])
        self.flush(minutes=30)
        self.assertEqual(self.posted(), ["Newsroom wall: 2 new, Two, One"])

    def test_a_story_past_a_channels_hour_is_held_until_the_hour_ends_and_comes_in_its_summary(self):
        wall = self.channel("Newsroom wall")
        self.rule(self.root, channels=[wall])
        self.set_limits(channel_hourly_limit=10)
        # test_team_channel_rules.py: wall has had nine of its ten this hour.
        self.r.set("notify_budget:team:%s:channel:%s:%s" % (self.team.pk, wall.pk, budget.hour_start()), 9)

        self.arrive(self.harbor, "One", "Two")
        self.assertEqual(self.posted(), ["Newsroom wall: Two"])

        self.flush(minutes=60)
        self.assertEqual(self.posted(), ["Newsroom wall: 1 new, One"])


class Test_FocusReason(ChannelRulesMixin, TestCase):
    def test_a_focus_post_says_why_the_team_put_the_story_in_focus_in_the_owners_language(self):
        wall = self.channel("Newsroom wall")
        # test_team_channel_rules.py: the owner's own Desk holds harbor too, and its training is the owner's alone.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        self.train_folder(self.owner, "Desk", "tide")
        self.like_title(self.owner, self.harbor, "ferry")
        MClassifierFeed.objects.create(user_id=self.owner.pk, feed_id=self.city.pk, social_user_id=0, score=1)
        UserSubscription.objects.filter(user=self.owner, feed=self.city).update(is_trained=True)
        Profile.objects.filter(user=self.owner).update(preferences=stdlib_json.dumps({"language": "de"}))
        Profile.objects.filter(user=self.rosa).update(preferences=stdlib_json.dumps({"language": "fr"}))
        self.patch(
            notify_send, "gettext", side_effect=lambda text: "[%s] %s" % (translation.get_language(), text)
        )
        self.rule(self.root, trigger="focus", channels=[wall])

        self.arrive(self.harbor, "Ferry schedule", "Tide tables")
        self.arrive(self.city, "Council vote")

        reasons = {self.titles[post["story_hash"]]: post.get("focus_reason") for post in self.posts}
        self.assertEqual(
            reasons,
            {
                "Ferry schedule": "[de] “ferry” in the title",
                "Council vote": "[de] the site %s" % self.city.feed_title,
            },
        )


class Test_ChannelPostsReachTheAddress(ChannelRulesMixin, TestCase):
    """The task run for what the send path and the summaries queue, the webhook's address and Slack stood in for."""

    def setUp(self):
        super().setUp()
        keys = override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
        keys.enable()
        self.addCleanup(keys.disable)
        self.patch(url_safety, "_resolve_hostname", side_effect=stand_in_resolve)
        self.address = FakeAddress()
        self.patch(channel_posts, "_adapter", side_effect=lambda: self.address)
        self.slack = FakeSlack()
        self.patch(slack_api, "_adapter", side_effect=lambda: self.slack)
        self.patch(urllib3.util.connection, "create_connection", side_effect=OSError("no network in tests"))
        self.patch(PostToTeamChannel, "apply_async")
        self.run_posts = True
        self.like_title(self.owner, self.harbor, "harbor")

    def test_a_webhook_gets_the_focus_story_then_one_signed_summary_of_its_window(self):
        secret = channel_secrets.new_webhook_secret()
        wall = self.channel(
            "Newsroom wall",
            address=channel_secrets.seal(ADDRESS),
            address_hint="hooks.example.com",
            secret=channel_secrets.seal(secret),
        )
        self.rule(self.root, trigger="focus", channels=[wall], frequency="hour_1")

        self.arrive(self.harbor, "Harbor fair")
        self.arrive(self.harbor, "Harbor ferry", "Harbor dredging")
        self.flush(minutes=61)

        bodies = [stdlib_json.loads(request.body) for request in self.address.sent]
        self.assertEqual([body["type"] for body in bodies], ["story", "summary"])
        self.assertEqual(bodies[0]["story"]["focus_reason"], "“harbor” in the title")
        summary = bodies[1]
        self.assertEqual(summary["count"], 2)
        self.assertEqual(
            [story["title"] for story in summary["stories"]], ["Harbor dredging", "Harbor ferry"]
        )
        self.assertEqual(summary["site"]["id"], self.harbor.pk)
        request = self.address.sent[1]
        self.assertEqual(request.headers["X-NewsBlur-Event"], "summary")
        self.assertTrue(standard_webhooks_verify(secret, request.headers, request.body))

    def test_a_slack_channel_gets_the_focus_line_and_a_summary_of_at_most_ten_stories(self):
        workspace = TeamSlackWorkspace.objects.create(
            team=self.team,
            slack_team_id="T0HARBOR",
            slack_team_name="Harbor Dispatch",
            bot_user_id="U0BOT",
            app_id="A0APP",
            scopes="chat:write,chat:write.public,channels:read,groups:read",
            token=channel_secrets.seal("made up bot words"),
        )
        courts = self.channel(
            "#courts-alerts",
            kind=TeamChannel.KIND_SLACK,
            workspace=workspace,
            slack_channel_id="C0COURTS",
            is_private=False,
        )
        self.rule(self.root, trigger="focus", channels=[courts], frequency="hour_1")

        self.arrive(self.harbor, "Harbor fair")
        self.arrive(self.harbor, *["Harbor notice %s" % number for number in range(1, 13)])
        self.flush(minutes=61)

        bodies = [stdlib_json.loads(request.body) for method, request in self.slack.sent]
        self.assertEqual(len(bodies), 2)
        story_line = bodies[0]["blocks"][1]["elements"][-1]["text"]
        self.assertTrue(story_line.endswith("In Focus for the team: “harbor” in the title"), story_line)
        summary = bodies[1]
        self.assertEqual(summary["text"], "12 new stories from %s" % self.harbor.feed_title)
        listed = summary["blocks"][0]["text"]["text"].split("\n")[1:]
        self.assertEqual(len(listed), 10)
        self.assertIn("Harbor notice 12", listed[0])


class Test_RuleChannelsEndpoint(ChannelRulesMixin, TestCase):
    def save(self, user, folder, **fields):
        return self.post(user, "notifications/rule", team_id=self.team.pk, folder_id=folder.pk, **fields)

    def listed(self, answer, rule_id):
        return next(rule for rule in answer["rules"] if rule["rule_id"] == rule_id)

    def entry(self, action):
        return TeamActivity.objects.filter(team=self.team, action=action).latest("pk").details

    def test_a_rules_channels_are_saved_as_a_whole_list_and_a_save_without_them_keeps_them(self):
        wall, desk = self.channel("Newsroom wall"), self.channel("City desk", kind=TeamChannel.KIND_SLACK)

        made = self.save(self.rosa, self.city_hall, trigger="every", channel_ids=[desk.pk, wall.pk])
        self.assertEqual(
            self.listed(made, made["rule_id"])["channels"],
            [
                {"channel_id": wall.pk, "name": "Newsroom wall", "kind": "webhook", "status": "active"},
                {"channel_id": desk.pk, "name": "City desk", "kind": "slack", "status": "active"},
            ],
        )
        self.assertEqual(
            self.entry("notification_rule_created")["channels_added"], ["Newsroom wall", "City desk"]
        )

        kept = self.save(self.tomas, self.city_hall, frequency="hour_1")
        self.assertEqual(self.listed(kept, made["rule_id"])["channel_ids"], [wall.pk, desk.pk])

        changed = self.save(self.tomas, self.city_hall, channel_ids=[desk.pk])
        self.assertEqual(self.listed(changed, made["rule_id"])["channel_ids"], [desk.pk])
        details = self.entry("notification_rule_changed")
        self.assertEqual(details["changes"]["channel_ids"], [[wall.pk, desk.pk], [desk.pk]])
        self.assertEqual(details["channels_removed"], ["Newsroom wall"])
        self.assertNotIn("hooks.example.com", stdlib_json.dumps(details))

    def test_a_rule_is_never_saved_with_another_teams_channel(self):
        other_team = self.create_team(self.solo, "Bayport Courier")
        elsewhere = self.channel("Elsewhere", team=other_team)
        wall = self.channel("Newsroom wall")
        made = self.save(self.rosa, self.city_hall, trigger="every", channel_ids=[wall.pk])

        refused = self.save(self.rosa, self.city_hall, channel_ids=[wall.pk, elsewhere.pk])

        self.assertEqual(refused["reason"], "channel_not_found")
        self.assertEqual(
            list(
                TeamNotificationRuleChannel.objects.filter(rule_id=made["rule_id"]).values_list(
                    "channel_id", flat=True
                )
            ),
            [wall.pk],
        )


class Test_RuleChannelsThroughAReorganization(NotifyPlacesMixin, TestCase):
    first_ids = UNDO_IDS
    id_range = (958500, 958799)

    def delete_rule_state(self):
        first, last = self.id_range
        MUserFeedNotification.objects(user_id__lte=-first, user_id__gte=-last).delete()
        for key in self.r.scan_iter(match="team:n*:958[5-7][0-9][0-9]*", count=1000):
            self.r.delete(key)

    def test_the_undo_remakes_each_rule_with_its_links_to_the_channels_that_still_exist(self):
        alpha, gamma = self.site("alpha"), self.site("gamma")
        metro = self.team_folder("Metro", feeds=[alpha])
        old = self.team_folder("Old", feeds=[gamma])
        wall = TeamChannel.objects.create(team=self.team, kind=TeamChannel.KIND_WEBHOOK, name="Newsroom wall")
        gone = TeamChannel.objects.create(team=self.team, kind=TeamChannel.KIND_WEBHOOK, name="Old wall")
        metro_rule = self.rule_on(self.marta, metro, trigger="every", channel_ids=[wall.pk, gone.pk])
        old_rule = self.rule_on(self.tomas, old, trigger="every", channel_ids=[gone.pk])

        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"]), op("o2", "remove", ["Old"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"]), move("m2", gamma.pk, ["Old"], [])],
        )
        TeamChannel.objects.filter(pk=gone.pk).delete()
        self.undo(self.owner, record)

        links = {
            rule_id: list(
                TeamNotificationRuleChannel.objects.filter(rule_id=rule_id).values_list(
                    "channel_id", flat=True
                )
            )
            for rule_id in (metro_rule, old_rule)
        }
        self.assertEqual(links, {metro_rule: [wall.pk], old_rule: []})
        self.assertTrue(TeamNotificationRule.objects.filter(pk=old_rule).exists())


class Test_ChannelRuleCost(ChannelRulesMixin, NotifySendCostMixin, TestCase):
    def setUp(self):
        super().setUp()
        rule = TeamNotificationRule.objects.get(team=self.team, team_folder=self.root)
        self.link(rule, self.channel("Newsroom wall"))

    def test_a_story_posted_to_a_channel_costs_the_same_for_a_bigger_team_with_its_limits_read_with_the_team(
        self,
    ):
        self.warm_up("Harbor tides")
        four, _ = self.fetch_cost("Harbor fair")
        self.set_limits(channel_hourly_limit=100, channel_fetch_limit=15)
        self.join_more(*JOINING)
        self.warm_up("Harbor dredging")
        self.posted()
        seven, _ = self.fetch_cost("Harbor fair again")

        self.assertEqual(self.posted(), ["Newsroom wall: Harbor fair again"])
        self.assertEqual(four.shape(), seven.shape())
        self.assertEqual(four.round_trips(), seven.round_trips())
        for cost in (four, seven):
            self.assertEqual(len([query for query in cost.sql if 'FROM "team_team"' in query]), 1)
