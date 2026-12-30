"""A team's channels as the team dialog reads and changes them (apps/team/views.py, /team/channels): the places outside
NewsBlur its rules post stories to (apps/team/models.py TeamChannel). Posting itself is apps/team/channel_posts.py.

Who may do what: anyone holding a seat on the team lists, connects, renames, reconnects, rolls the secret of, tries
again and removes a channel; no role is read, and who did it is kept on the row and in the team's Activity. A team whose
plan has ended lists its channels and removes them, and changes nothing else (notifications_inactive). An account off
the team is refused before anything is read; a channel of another team is one that isn't there (channel_not_found).
Every change is made under the team row lock, the first lock every team change takes, with the acting seat read again
under it, and returns a failure reason (apps/team/views.py FAILURE_MESSAGES) or None. Without TEAM_CHANNEL_KEYS
(apps/team/channel_secrets.py) every endpoint refuses with channels_unavailable.

A webhook's address is checked when it is saved (check_webhook_address) and again by the session every post goes
through (utils/url_safety.py public_session). It is sealed before the row is written. Its signing secret is made when
the webhook is connected or its secret rolled, sealed on the row, and answered once, to whoever did that.

No address, hint or secret is ever put in an Activity entry or a log line: an entry names the channel by its id, name
and kind."""

import collections
import ipaddress
import urllib.parse

from django.conf import settings
from django.db import transaction

from apps.notifications.checkups import DATE_FORMAT
from apps.team import channel_secrets, slack_api
from apps.team.folders import TeamFolderTree, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamMember,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from apps.team.notify_edits import rules_seen_by, team_rules
from apps.team.notify_feedlist import person
from apps.team.notify_rules import rules_changed
from utils.url_safety import UnsafeUrlError, validate_public_url

# channel_edits.py: an engineering bound that keeps the dialog's list and a story's posts small.
CHANNELS_PER_TEAM = 20
MAX_NAME_LENGTH = 80
MAX_ADDRESS_LENGTH = 2000
# channel_edits.py: the hosts a webhook may never post to besides these settings' hosts (own_domains), each with every
# name below it.
NEWSBLUR_DOMAIN = "newsblur.com"
OWN_HOST_SETTINGS = ("NEWSBLUR_URL", "IMAGES_URL", "PUSH_DOMAIN", "SESSION_COOKIE_DOMAIN")

CHANNEL_ADDED = "channel_added"
CHANNEL_RENAMED = "channel_renamed"
CHANNEL_RECONNECTED = "channel_reconnected"
CHANNEL_SECRET_ROLLED = "channel_secret_rolled"
CHANNEL_RESUMED = "channel_resumed"
CHANNEL_REMOVED = "channel_removed"


def clean_channel_name(value):
    """A channel's name as kept: one line, its runs of spaces made one, 1 to MAX_NAME_LENGTH characters, or None."""
    name = " ".join((value or "").split())
    if not name or len(name) > MAX_NAME_LENGTH:
        return None
    return name


def check_webhook_address(value):
    """(address, hint, None) for an address a webhook may post to, or (None, None, reason):
    - invalid_address: not https, a username or password, a port other than 443, a space or control character, no
      host, or more than MAX_ADDRESS_LENGTH characters;
    - address_newsblur: a host named as one of NewsBlur's own (is_own_host);
    - address_not_public: a host that resolves to no public address now (utils/url_safety.py validate_public_url).
    The hint is the host and the last four characters, all of an address anyone is shown again."""
    address = (value or "").strip()
    if (
        not address
        or len(address) > MAX_ADDRESS_LENGTH
        or any(ch.isspace() or ord(ch) < 32 for ch in address)
    ):
        return None, None, "invalid_address"
    try:
        parts = urllib.parse.urlsplit(address)
        port = parts.port
    except ValueError:
        return None, None, "invalid_address"
    host = (parts.hostname or "").rstrip(".")
    if (
        parts.scheme.lower() != "https"
        or not host
        or parts.username is not None
        or parts.password is not None
    ):
        return None, None, "invalid_address"
    if port not in (None, 443):
        return None, None, "invalid_address"
    if is_own_host(host):
        return None, None, "address_newsblur"
    try:
        validate_public_url(address)
    except UnsafeUrlError:
        return None, None, "address_not_public"
    return address, "%s …%s" % (host, address[-4:]), None


def is_own_host(host):
    """Whether host is one of NewsBlur's own: newsblur.com, the hosts of NEWSBLUR_URL, IMAGES_URL, PUSH_DOMAIN and
    SESSION_COOKIE_DOMAIN, or any name below one of them."""
    host = host.lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in own_domains())


def own_domains():
    domains = {NEWSBLUR_DOMAIN}
    for name in OWN_HOST_SETTINGS:
        value = getattr(settings, name, None) or ""
        host = urllib.parse.urlsplit(value).hostname if "://" in value else value
        host = (host or "").lower().strip(".")
        if host.startswith("www."):
            host = host[len("www.") :]
        # channel_edits.py: a server named by an address alone (a self-hosted install) is refused by that address,
        # which validate_public_url already refuses when it is private.
        if host and not _is_ip_address(host):
            domains.add(host)
    return domains


def channels_listing(team, seat):
    """Every channel of the team, oldest first, as anyone holding a seat reads it, with the rules posting to each:
    each rule's place, null for a place the asker doesn't get, and whether removing the channel would delete it
    (goes_with_channel), so the confirm can say so before anything changes. Never an address or a secret. Two queries
    for a team with no channels or none linked to a rule, and a fixed number more for one with links."""
    channels = list(
        TeamChannel.objects.filter(team_id=team.pk).select_related("created_by", "updated_by").order_by("pk")
    )
    links = collections.defaultdict(list)
    if channels:
        for channel_id, rule_id in TeamNotificationRuleChannel.objects.filter(
            channel__team_id=team.pk
        ).values_list("channel_id", "rule_id"):
            links[channel_id].append(rule_id)
    linked_rules = {}
    if links:
        posts_to = collections.Counter(rule_id for rule_ids in links.values() for rule_id in rule_ids)
        rules = [rule for rule in team_rules(team) if rule["id"] in posts_to]
        tree = TeamFolderTree(team)
        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        seen = {rule["id"]: place for rule, place, _ in rules_seen_by(tree, seat_ids, seat.user_id, rules)}
        for rule in rules:
            linked_rules[rule["id"]] = {
                "rule_id": rule["id"],
                "place": seen.get(rule["id"]),
                "goes_with_channel": posts_to[rule["id"]] == 1 and _sends_to_nobody(rule),
            }
    # channel_edits.py: a team that never connected Slack reads no workspace (has_slack, apps/team/views.py
    # _channels_response), so its list costs what it did before Slack.
    workspaces = _workspaces(team) if getattr(team, "has_slack", True) else []
    for workspace in workspaces:
        workspace["channel_ids"] = [
            channel.pk for channel in channels if channel.workspace_id == workspace["workspace_id"]
        ]
    return {
        "channels": [
            _channel_answer(
                channel,
                [linked_rules[rule_id] for rule_id in sorted(links[channel.pk]) if rule_id in linked_rules],
            )
            for channel in channels
        ],
        "channels_limit": CHANNELS_PER_TEAM,
        "can_change": _team_active(team),
        "slack_available": slack_api.configured(),
        "workspaces": workspaces,
    }


def connect_webhook(member, name, address, hint):
    """Connect a webhook named name posting to address (check_webhook_address) for the seat member's team. Returns
    (channel id, its new signing secret, None), the secret to be answered to member alone and never again, or (None,
    None, reason)."""
    secret = channel_secrets.new_webhook_secret()
    sealed_address, sealed_secret = channel_secrets.seal(address), channel_secrets.seal(secret)
    if sealed_address is None or sealed_secret is None:
        return None, None, "channels_unavailable"
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return None, None, reason
        if TeamChannel.objects.filter(team_id=team.pk).count() >= CHANNELS_PER_TEAM:
            return None, None, "too_many_channels"
        channel = TeamChannel.objects.create(
            team=team,
            kind=TeamChannel.KIND_WEBHOOK,
            name=name,
            address=sealed_address,
            address_hint=hint,
            secret=sealed_secret,
            created_by=seat.user,
            updated_by=seat.user,
        )
        TeamActivity.log(team, seat.user, CHANNEL_ADDED, **_details(channel))
    return channel.pk, secret, None


def rename_channel(member, channel_id, name):
    """Rename one of the team's channels. The same name changes and logs nothing."""
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id)
        if reason:
            return reason
        if channel.name == name:
            return None
        old_name = channel.name
        channel.name = name
        channel.updated_by = seat.user
        channel.save(update_fields=["name", "updated_by", "updated_date"])
        TeamActivity.log(team, seat.user, CHANNEL_RENAMED, old_name=old_name, **_details(channel))
    return None


def reconnect_webhook(member, channel_id, address, hint):
    """Give one of the team's webhooks a new address (check_webhook_address). It is active again from its next post,
    with its failures cleared; its signing secret stays."""
    sealed_address = channel_secrets.seal(address)
    if sealed_address is None:
        return "channels_unavailable"
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id, kind=TeamChannel.KIND_WEBHOOK)
        if reason:
            return reason
        TeamChannel.objects.filter(pk=channel.pk).update(
            address=sealed_address, address_hint=hint, updated_by=seat.user, **_active_again()
        )
        TeamActivity.log(team, seat.user, CHANNEL_RECONNECTED, **_details(channel))
    return None


def roll_webhook_secret(member, channel_id):
    """A new signing secret for one of the team's webhooks, in place of its old one from its next post. Returns (the
    secret, to be answered to member alone and never again, None) or (None, reason)."""
    secret = channel_secrets.new_webhook_secret()
    sealed_secret = channel_secrets.seal(secret)
    if sealed_secret is None:
        return None, "channels_unavailable"
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id, kind=TeamChannel.KIND_WEBHOOK)
        if reason:
            return None, reason
        TeamChannel.objects.filter(pk=channel.pk).update(secret=sealed_secret, updated_by=seat.user)
        TeamActivity.log(team, seat.user, CHANNEL_SECRET_ROLLED, **_details(channel))
    return secret, None


def try_channel_again(member, channel_id):
    """Make a paused channel of the team active again, its failures cleared, so the next story is posted to it. An
    active channel changes and logs nothing."""
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id)
        if reason:
            return reason
        if channel.status != TeamChannel.STATUS_PAUSED:
            return None
        reason = slack_refusal(channel)
        if reason:
            return reason
        TeamChannel.objects.filter(pk=channel.pk).update(updated_by=seat.user, **_active_again())
        TeamActivity.log(team, seat.user, CHANNEL_RESUMED, **_details(channel))
    return None


def remove_channel(member, channel_id):
    """Remove one of the team's channels, also while its plan has ended, in one transaction under the team row lock:
    its links to rules go with it; a rule left sending to nobody (phone, browser and email all off) and posting to no
    other channel is deleted, an Off rule apart, since it quiets the folders above it; the rule map and the markers
    follow (rules_changed); and one Activity entry names each place that stopped posting there and whether its rule
    went. A post already queued for it finds no channel and sends nothing (apps/team/channel_posts.py)."""
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id, lapsed=True)
        if reason:
            return reason
        details = _details(channel)
        places = take_away_channels(team, [channel.pk])
        TeamActivity.log(team, seat.user, CHANNEL_REMOVED, places=places, **details)
    return None


def take_away_channels(team, channel_ids):
    """Delete the team's channels channel_ids, in the caller's transaction under the team row lock, with what that
    does to the rules posting there (remove_channel; apps/team/slack_edits.py disconnect_workspace), and answer the
    places that stopped posting there, each with its rule_id and whether its rule went (rule_deleted)."""
    rule_ids = list(
        TeamNotificationRuleChannel.objects.filter(channel_id__in=channel_ids)
        .values_list("rule_id", flat=True)
        .distinct()
    )
    places = []
    if rule_ids:
        posting_elsewhere = set(
            TeamNotificationRuleChannel.objects.filter(rule_id__in=rule_ids)
            .exclude(channel_id__in=channel_ids)
            .values_list("rule_id", flat=True)
        )
        tree = TeamFolderTree(team)
        for rule in team_rules(team):
            if rule["id"] not in rule_ids:
                continue
            if rule["team_folder_id"]:
                place = {
                    "folder_id": rule["team_folder_id"],
                    "folder_path": tree.path(rule["team_folder_id"]),
                }
            else:
                place = {"feed_id": rule["feed_id"], "feed_title": rule["feed__feed_title"]}
            goes = rule["id"] not in posting_elsewhere and _sends_to_nobody(rule)
            places.append(dict(place, rule_id=rule["id"], rule_deleted=goes))
    TeamChannel.objects.filter(team_id=team.pk, pk__in=channel_ids).delete()
    gone = [place["rule_id"] for place in places if place["rule_deleted"]]
    if gone:
        TeamNotificationRule.objects.filter(team_id=team.pk, pk__in=gone).delete()
    if rule_ids:
        rules_changed(team.pk)
    return places


def slack_refusal(channel):
    """slack_revoked for a Slack channel whose workspace was revoked, which only reconnecting Slack mends; else None.
    "Try again" and the test post (apps/team/channel_posts.py send_channel_test) ask this."""
    if channel.kind != TeamChannel.KIND_SLACK:
        return None
    workspace = TeamSlackWorkspace.objects.filter(pk=channel.workspace_id).first()
    if workspace is None or workspace.status != TeamSlackWorkspace.STATUS_WORKING:
        return "slack_revoked"
    return None


def _workspaces(team):
    """The team's Slack workspaces as the list gives them, oldest first, each with its channels' ids; never a token.
    One query, made only for a team that has one (channels_listing)."""
    workspaces = (
        TeamSlackWorkspace.objects.filter(team_id=team.pk).select_related("installed_by").order_by("pk")
    )
    return [
        {
            "workspace_id": workspace.pk,
            "name": workspace.slack_team_name,
            "status": workspace.status,
            "connected_by": person(
                workspace.installed_by_id, workspace.installed_by and workspace.installed_by.username
            ),
            "connected_date": _date(workspace.installed_date),
            "revoked_date": _date(workspace.revoked_date),
        }
        for workspace in workspaces
    ]


def _channel_answer(channel, rules):
    last_post = channel.last_post or None
    return {
        "channel_id": channel.pk,
        "kind": channel.kind,
        "name": channel.name,
        "address_hint": channel.address_hint,
        "status": channel.status,
        "paused_reason": channel.paused_reason or None,
        "paused_date": _date(channel.paused_date),
        "failures": channel.failures,
        "failing_since": _date(channel.failing_since),
        "last_post": (
            {
                "event": last_post.get("event"),
                "outcome": last_post.get("outcome"),
                "date": last_post.get("date"),
            }
            if last_post
            else None
        ),
        "last_accepted_date": _date(channel.last_accepted_date),
        "workspace_id": channel.workspace_id,
        "is_private": channel.is_private,
        "is_critical": channel.is_critical,
        "verified": bool(channel.verified_date) if channel.kind == TeamChannel.KIND_EMAIL_LIST else True,
        "extra_config": _safe_extra(channel),
        "connected_by": person(channel.created_by_id, channel.created_by and channel.created_by.username),
        "connected_date": _date(channel.created_date),
        "changed_by": person(channel.updated_by_id, channel.updated_by and channel.updated_by.username),
        "changed_date": _date(channel.updated_date),
        "rules": rules,
    }


def _safe_extra(channel):
    cfg = channel.extra_config or {}
    if not isinstance(cfg, dict):
        return {}
    return {
        k: cfg[k]
        for k in ("chat_id", "severity", "region", "priority", "verified", "unsubscribed")
        if k in cfg
    }


def _details(channel):
    """How an Activity entry names a channel: never its address, hint or secret."""
    return {"channel_id": channel.pk, "name": channel.name, "kind": channel.kind}


def _active_again():
    return {
        "status": TeamChannel.STATUS_ACTIVE,
        "paused_reason": "",
        "paused_date": None,
        "failures": 0,
        "failing_since": None,
    }


def _sends_to_nobody(rule):
    """Whether a rule (team_rules) sends to no teammate, so posting to channels is all it does. An Off rule is
    never counted, since it quiets the rules of the folders above it."""
    return rule["trigger"] != TeamNotificationRule.TRIGGER_OFF and not (
        rule["phone"] or rule["browser"] or rule["email"]
    )


def _locked_seat(member, lapsed=False):
    """(team, seat, None) with the team row locked and the seat read again under the lock, or (None, None, reason):
    not_found once the seat ended, notifications_inactive while the team is not active or has no owner, unless
    lapsed."""
    team = Team.objects.select_for_update().filter(pk=member.team_id).first()
    seat = (
        TeamMember.objects.select_related("user")
        .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not team or not seat:
        return None, None, "not_found"
    if not lapsed and not _team_active(team):
        return None, None, "notifications_inactive"
    return team, seat, None


def locked_channel(member, channel_id, kind=None, lapsed=False):
    """(team, seat, channel, None) as _locked_seat reads them, with the team's channel channel_id, or a reason for all
    four: channel_not_found for a channel of another team or none, invalid_kind for one that isn't of kind. The test
    post (apps/team/channel_posts.py send_channel_test) reads its channel this way too."""
    team, seat, reason = _locked_seat(member, lapsed=lapsed)
    if reason:
        return None, None, None, reason
    channel = TeamChannel.objects.filter(team_id=team.pk, pk=channel_id).first()
    if channel is None:
        return None, None, None, "channel_not_found"
    if kind and channel.kind != kind:
        return None, None, None, "invalid_kind"
    return team, seat, channel, None


def _team_active(team):
    return team.status == Team.STATUS_ACTIVE and bool(team.owner_id)


def _is_ip_address(host):
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None
