"""A team's channels as the team dialog lists and changes them, /team/channels (apps/team/channel_edits.py), with every
address's name resolved by a stand in for DNS, so no test reaches the network.

Ways this can fail, listed before the code (design 2's 12a and 12c "Fails if" without Teams, the first document's 12a,
the step 12 design's section 11 and the brief):
- someone with no seat on the team, or on another team, reads, connects, changes or removes a channel, or a channel id
  of another team is accepted;
- an address that is not https, holds a username or password, names another port, is too long, resolves to a private
  address, or is one of NewsBlur's own hosts is saved, when connecting or reconnecting;
- channels work with no key, or with a key that is not a Fernet key;
- an address or a signing secret is stored in the clear, or a secret is answered twice, or to anyone but whoever made
  or rolled it;
- a twenty first channel is saved;
- an Activity entry holds an address, a hint or a secret, or is listed to someone off the team;
- a lapsed team connects or changes a channel, or can't list or remove one;
- reconnecting leaves a channel paused, or "Try again" leaves it paused;
- removing a channel deletes a rule that still sends to people or posts to another channel, deletes an Off rule, leaves
  a rule that now sends nowhere, or leaves the rule map and the markers as they were, or its entry misses the places
  that stopped posting there and the rules that went;
- removing a rule or deleting a folder stops working with a channel linked to its rules."""

import ipaddress
import json as stdlib_json

from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings

from apps.team import channel_secrets, notify_rules
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamFolder,
    TeamMember,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
)
from apps.team.tests import TeamClientMixin
from utils import url_safety

# apps/team/test_team_channels.py: the block of ids these tests and apps/team/test_team_channel_posts.py give accounts,
# sites, teams and channels, which nobody else's tests use, so the Redis keys of a channel are these tests' own.
CHANNEL_TEST_IDS = (
    ("auth_user", 954000),
    ("feeds", 994014000),
    ("team_team", 954000),
    ("team_teamchannel", 954000),
)
KEY_A = Fernet.generate_key().decode("ascii")
KEY_B = Fernet.generate_key().decode("ascii")
ADDRESS = "https://hooks.example.com/services/T024/B0Q4/x7Fq9wPa"
# apps/team/test_team_channels.py: what the stand in for DNS answers. NewsBlur's own names answer a public address,
# so only the check of NewsBlur's own hosts can refuse them.
PUBLIC_HOSTS = {
    "hooks.example.com",
    "other.example.com",
    "www.newsblur.com",
    "hooks.newsblur.com",
    "newsblur.com",
}
PRIVATE_HOSTS = {"private.example.com"}


def stand_in_resolve(hostname, port):
    """utils/url_safety.py _resolve_hostname for these tests: an address literal as itself, the names above as public
    or private, and any other name as one that doesn't resolve."""
    try:
        return {ipaddress.ip_address(hostname)}
    except ValueError:
        pass
    if hostname in PUBLIC_HOSTS:
        return {ipaddress.ip_address("93.184.216.34")}
    if hostname in PRIVATE_HOSTS:
        return {ipaddress.ip_address("10.0.0.5")}
    raise url_safety.UnsafeUrlError("Could not resolve URL hostname.")


class ChannelsMixin(TeamClientMixin):
    """apps/team/test_team_channels.py: Harbor Dispatch with its owner, a manager and a member, someone on no team, and
    another team, Bayport Courier, with channels sealed with KEY_A."""

    def setUp(self):
        # apps/team/test_team_channels.py: a sequence keeps its place through a test's rollback, so it goes back to
        # where it was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in CHANNEL_TEST_IDS:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        super().setUp()
        keys = override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
        keys.enable()
        self.addCleanup(keys.disable)
        self.patch(url_safety, "_resolve_hostname", side_effect=stand_in_resolve)
        self.addCleanup(self.delete_channel_keys)
        self.owner = self.person("chanowner")
        self.team = self.create_team(self.owner, "Harbor Dispatch")
        self.manager = self.person("chanmanager")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.member = self.person("chanmember")
        self.add_member(self.team, self.member)
        self.outsider = self.person("chanoutsider")
        self.other_owner = self.person("chanother")
        self.other_team = self.create_team(self.other_owner, "Bayport Courier")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_channel_keys(self):
        r = channel_redis()
        to_delete = []
        for pattern in ("team_channel_test:95[45]*", "team_channel_post:95[45]*"):
            to_delete.extend(r.scan_iter(pattern, count=5000))
        if to_delete:
            r.delete(*to_delete)

    def person(self, username):
        return User.objects.create_user(
            username=username, password="password", email="%s@example.com" % username
        )

    def connect(self, user, name="Newsroom wall", address=ADDRESS, team=None):
        return self.post(user, "channels/webhook", team_id=(team or self.team).pk, name=name, address=address)

    def change(self, user, path, channel_id, team=None, **data):
        return self.post(
            user, "channels/%s" % path, team_id=(team or self.team).pk, channel_id=channel_id, **data
        )

    def listing(self, user, team=None):
        return self.get(user, "channels", team_id=(team or self.team).pk)

    def activity(self, user):
        return self.get(user, "activity", team_id=self.team.pk)["activities"]


def channel_redis():
    # apps/team/test_team_channels.py: the pool apps/team/channel_posts.py keeps its claims and test limits in.
    from apps.team import channel_posts

    return channel_posts._redis()


class Test_TeamChannels(ChannelsMixin, TestCase):
    def test_anyone_holding_a_seat_connects_a_webhook_and_its_secret_is_answered_only_then(self):
        connected = self.connect(self.member)
        self.assertEqual(connected["code"], 1, connected)
        secret = connected["secret"]
        self.assertTrue(secret.startswith("whsec_"))
        [channel] = connected["channels"]
        self.assertEqual(channel["channel_id"], connected["channel_id"])
        self.assertEqual(
            [channel["kind"], channel["name"], channel["address_hint"], channel["status"]],
            ["webhook", "Newsroom wall", "hooks.example.com …9wPa", "active"],
        )
        self.assertEqual(channel["connected_by"]["username"], "chanmember")

        row = TeamChannel.objects.get(pk=connected["channel_id"])
        self.assertNotIn(ADDRESS, row.address)
        self.assertNotIn(secret, row.secret)
        self.assertEqual(channel_secrets.open_sealed(row.address), ADDRESS)
        self.assertEqual(channel_secrets.open_sealed(row.secret), secret)

        for user in (self.member, self.manager, self.owner):
            text = stdlib_json.dumps(self.listing(user))
            self.assertNotIn(secret, text)
            self.assertNotIn("whsec_", text)
            self.assertNotIn(ADDRESS, text)

        rolled = self.change(self.manager, "roll_secret", connected["channel_id"])
        self.assertEqual(rolled["code"], 1, rolled)
        self.assertTrue(rolled["secret"].startswith("whsec_"))
        self.assertNotEqual(rolled["secret"], secret)
        self.assertEqual(
            channel_secrets.open_sealed(TeamChannel.objects.get(pk=row.pk).secret), rolled["secret"]
        )
        self.assertNotIn("whsec_", stdlib_json.dumps(self.listing(self.manager)))
        self.assertNotIn("whsec_", stdlib_json.dumps(self.change(self.member, "rename", row.pk, name="Wall")))

    def test_an_address_that_isnt_a_public_https_one_or_is_newsblurs_own_is_refused_with_nothing_saved(self):
        refused = {
            "http://hooks.example.com/hook": "invalid_address",
            "https://hooks.example.com:8443/hook": "invalid_address",
            "https://desk:hunter2@hooks.example.com/hook": "invalid_address",
            "https://hooks.example.com/%s" % ("a" * 2000): "invalid_address",
            "https://hooks.example.com/a hook": "invalid_address",
            "https://private.example.com/hook": "address_not_public",
            "https://10.0.0.5/hook": "address_not_public",
            "https://nowhere.example.com/hook": "address_not_public",
            "https://www.newsblur.com/reader/hook": "address_newsblur",
            "https://hooks.NewsBlur.com./hook": "address_newsblur",
            "https://newsblur.com/hook": "address_newsblur",
        }
        for address, reason in refused.items():
            self.assertEqual(self.connect(self.member, address=address).get("reason"), reason, address)
        self.assertFalse(TeamChannel.objects.filter(team=self.team).exists())

        connected = self.connect(self.member, address="https://hooks.example.com:443/hook")
        self.assertEqual(connected["code"], 1, connected)
        for address, reason in refused.items():
            answer = self.change(self.member, "reconnect", connected["channel_id"], address=address)
            self.assertEqual(answer.get("reason"), reason, address)
        stored = TeamChannel.objects.get(pk=connected["channel_id"])
        self.assertEqual(channel_secrets.open_sealed(stored.address), "https://hooks.example.com:443/hook")
        self.assertEqual(self.connect(self.member, name=" ").get("reason"), "invalid_channel_name")
        self.assertEqual(self.connect(self.member, name="x" * 81).get("reason"), "invalid_channel_name")

    def test_without_a_good_key_every_channel_endpoint_refuses_and_nothing_is_saved(self):
        connected = self.connect(self.owner)
        channel_id = connected["channel_id"]
        for keys in (None, [], ["not a fernet key"]):
            with override_settings(TEAM_CHANNEL_KEYS=keys):
                self.assertEqual(self.listing(self.member).get("reason"), "channels_unavailable", keys)
                self.assertEqual(self.connect(self.member).get("reason"), "channels_unavailable", keys)
                for path, data in (
                    ("rename", {"name": "Wall"}),
                    ("reconnect", {"address": ADDRESS}),
                    ("roll_secret", {}),
                    ("test", {}),
                    ("try_again", {}),
                    ("remove", {}),
                ):
                    answer = self.change(self.member, path, channel_id, **data)
                    self.assertEqual(answer.get("reason"), "channels_unavailable", (keys, path))
        self.assertEqual(
            list(TeamChannel.objects.filter(team=self.team).values_list("pk", "name")),
            [(channel_id, "Newsroom wall")],
        )

    def test_someone_off_the_team_or_on_another_team_reads_and_changes_none_of_its_channels(self):
        channel_id = self.connect(self.owner)["channel_id"]
        self.assertEqual(self.listing(self.outsider).get("reason"), "not_found")
        self.assertEqual(self.listing(self.other_owner, team=self.team).get("reason"), "not_found")
        self.assertEqual(self.connect(self.other_owner).get("reason"), "not_found")
        self.assertEqual(self.change(self.outsider, "remove", channel_id).get("reason"), "not_found")
        self.assertEqual(self.listing(self.other_owner, team=self.other_team)["channels"], [])
        for path, data in (
            ("rename", {"name": "Taken"}),
            ("reconnect", {"address": "https://other.example.com/hook"}),
            ("roll_secret", {}),
            ("test", {}),
            ("try_again", {}),
            ("remove", {}),
        ):
            answer = self.change(self.other_owner, path, channel_id, team=self.other_team, **data)
            self.assertEqual(answer.get("reason"), "channel_not_found", path)
        channel = TeamChannel.objects.get(pk=channel_id)
        self.assertEqual([channel.team_id, channel.name], [self.team.pk, "Newsroom wall"])
        self.assertEqual(channel_secrets.open_sealed(channel.address), ADDRESS)
        self.assertFalse(
            TeamActivity.objects.filter(team=self.other_team, action__startswith="channel_").exists()
        )

    def test_a_twenty_first_channel_is_refused(self):
        TeamChannel.objects.bulk_create(
            [
                TeamChannel(team=self.team, kind=TeamChannel.KIND_WEBHOOK, name="Wall %s" % number)
                for number in range(20)
            ]
        )
        self.assertEqual(self.connect(self.member).get("reason"), "too_many_channels")
        self.assertEqual(TeamChannel.objects.filter(team=self.team).count(), 20)
        self.assertEqual(self.connect(self.other_owner, team=self.other_team)["code"], 1)

    def test_changes_are_logged_for_every_active_teammate_without_an_address_and_refused_to_outsiders(
        self,
    ):
        connected = self.connect(self.member)
        channel_id = connected["channel_id"]
        self.assertEqual(self.change(self.member, "rename", channel_id, name="Wall")["code"], 1)
        # apps/team/test_team_channels.py: renaming to the name it has changes and logs nothing.
        self.assertEqual(self.change(self.member, "rename", channel_id, name=" Wall ")["code"], 1)
        TeamChannel.objects.filter(pk=channel_id).update(
            status=TeamChannel.STATUS_PAUSED, paused_reason="gone"
        )
        reconnected = self.change(
            self.member, "reconnect", channel_id, address="https://other.example.com/new"
        )
        self.assertEqual(
            [reconnected["channels"][0]["status"], reconnected["channels"][0]["failures"]], ["active", 0]
        )
        TeamChannel.objects.filter(pk=channel_id).update(
            status=TeamChannel.STATUS_PAUSED, paused_reason="failing", failures=7
        )
        tried = self.change(self.manager, "try_again", channel_id)
        self.assertEqual(
            [tried["channels"][0]["status"], tried["channels"][0]["paused_reason"]], ["active", None]
        )
        # apps/team/test_team_channels.py: "Try again" on an active channel changes and logs nothing.
        self.assertEqual(self.change(self.manager, "try_again", channel_id)["code"], 1)
        rolled = self.change(self.owner, "roll_secret", channel_id)

        entries = self.activity(self.manager)
        channel_entries = [entry for entry in entries if entry["action"].startswith("channel_")]
        self.assertEqual(
            [(entry["action"], entry["actor"]) for entry in reversed(channel_entries)],
            [
                ("channel_added", "chanmember"),
                ("channel_renamed", "chanmember"),
                ("channel_reconnected", "chanmember"),
                ("channel_resumed", "chanmanager"),
                ("channel_secret_rolled", "chanowner"),
            ],
        )
        self.assertEqual(
            channel_entries[3]["details"],
            {"channel_id": channel_id, "name": "Wall", "kind": "webhook", "old_name": "Newsroom wall"},
        )
        text = stdlib_json.dumps(channel_entries)
        for kept in (
            ADDRESS,
            "hooks.example.com",
            "other.example.com",
            connected["secret"],
            rolled["secret"],
        ):
            self.assertNotIn(kept, text)
        self.assertEqual(self.activity(self.owner), entries)
        self.assertEqual(self.activity(self.member), entries)
        self.assertEqual(self.get(self.outsider, "activity", team_id=self.team.pk).get("reason"), "not_found")

    def test_a_lapsed_team_lists_and_removes_its_channels_and_changes_nothing_else(self):
        channel_id = self.connect(self.member)["channel_id"]
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        listed = self.listing(self.member)
        self.assertEqual([listed["code"], len(listed["channels"]), listed["can_change"]], [1, 1, False])
        self.assertEqual(self.connect(self.member).get("reason"), "notifications_inactive")
        for path, data in (
            ("rename", {"name": "Wall"}),
            ("reconnect", {"address": ADDRESS}),
            ("roll_secret", {}),
            ("test", {}),
            ("try_again", {}),
        ):
            self.assertEqual(
                self.change(self.member, path, channel_id, **data).get("reason"),
                "notifications_inactive",
                path,
            )
        removed = self.change(self.member, "remove", channel_id)
        self.assertEqual([removed["code"], removed["channels"]], [1, []])
        self.assertFalse(TeamChannel.objects.filter(pk=channel_id).exists())


class Test_RemovingAChannel(ChannelsMixin, TestCase):
    """apps/team/test_team_channels.py: Harbor Dispatch's folders Courts, Transit, Weather and Quiet each with a rule
    posting to the webhook Newsroom wall: Courts also sends phones, Weather also posts to a second webhook, Quiet is
    Off, and Transit does nothing else."""

    def setUp(self):
        super().setUp()
        self.wall = self.connect(self.owner)["channel_id"]
        self.desk = self.connect(self.owner, name="Desk", address="https://other.example.com/desk")[
            "channel_id"
        ]
        root = TeamFolder.root_of(self.team)
        self.rules = {}
        for title, settings in (
            ("Courts", {"trigger": "every", "phone": True}),
            ("Transit", {"trigger": "every"}),
            ("Weather", {"trigger": "focus"}),
            ("Quiet", {"trigger": "off"}),
        ):
            folder = TeamFolder.objects.create(
                team=self.team, parent=root, title=title, audience=TeamFolder.AUDIENCE_EVERYONE
            )
            rule = TeamNotificationRule.objects.create(team=self.team, team_folder=folder, **settings)
            TeamNotificationRuleChannel.objects.create(rule=rule, channel_id=self.wall)
            self.rules[title] = rule
        TeamNotificationRuleChannel.objects.create(rule=self.rules["Weather"], channel_id=self.desk)
        Team.bump_folders_version(self.team.pk)
        self.marker_syncs = self.patch(notify_rules, "queue_marker_sync")

    def test_removing_a_channel_keeps_every_rule_that_still_sends_and_deletes_one_that_only_posted_there(
        self,
    ):
        listed = {channel["name"]: channel for channel in self.listing(self.member)["channels"]}
        self.assertEqual(
            [
                (rule["place"]["folder_path"], rule["goes_with_channel"])
                for rule in listed["Newsroom wall"]["rules"]
            ],
            [(["Courts"], False), (["Transit"], True), (["Weather"], False), (["Quiet"], False)],
        )
        self.assertEqual([rule["rule_id"] for rule in listed["Desk"]["rules"]], [self.rules["Weather"].pk])
        version = Team.objects.get(pk=self.team.pk).notifications_version or 0

        removed = self.change(self.member, "remove", self.wall)

        self.assertEqual([channel["name"] for channel in removed["channels"]], ["Desk"])
        self.assertEqual(
            set(
                TeamNotificationRule.objects.filter(team=self.team).values_list(
                    "team_folder__title", flat=True
                )
            ),
            {"Courts", "Weather", "Quiet"},
        )
        self.assertEqual(
            list(
                TeamNotificationRuleChannel.objects.filter(rule__team=self.team).values_list(
                    "rule_id", "channel_id"
                )
            ),
            [(self.rules["Weather"].pk, self.desk)],
        )
        self.assertEqual(Team.objects.get(pk=self.team.pk).notifications_version, version + 1)
        self.assertEqual([call.args for call in self.marker_syncs.call_args_list], [(self.team.pk,)])
        [entry] = [entry for entry in self.activity(self.owner) if entry["action"] == "channel_removed"]
        self.assertEqual(entry["actor"], "chanmember")
        self.assertEqual(
            [
                (place["folder_path"], place["rule_id"], place["rule_deleted"])
                for place in entry["details"]["places"]
            ],
            [
                (["Courts"], self.rules["Courts"].pk, False),
                (["Transit"], self.rules["Transit"].pk, True),
                (["Weather"], self.rules["Weather"].pk, False),
                (["Quiet"], self.rules["Quiet"].pk, False),
            ],
        )

    def test_removing_a_rule_or_deleting_its_folder_takes_its_channel_links_and_leaves_the_channel(self):
        deleted = self.post(
            self.member, "notifications/rule/delete", team_id=self.team.pk, rule_id=self.rules["Courts"].pk
        )
        self.assertEqual(deleted["code"], 1, deleted)
        self.rules["Weather"].team_folder.delete()
        self.assertEqual(
            sorted(
                TeamNotificationRuleChannel.objects.filter(rule__team=self.team).values_list(
                    "rule_id", flat=True
                )
            ),
            sorted([self.rules["Transit"].pk, self.rules["Quiet"].pk]),
        )
        self.assertEqual(TeamChannel.objects.filter(team=self.team).count(), 2)
