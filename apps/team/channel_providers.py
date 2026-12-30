"""Additional TeamChannel providers (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list),
persisted channel delivery log (last 50 deliveries / 14-day retention), and manual Replay (Step 19).

All credentials/URLs/tokens/email addresses are sealed with TEAM_CHANNEL_KEYS via apps/team/channel_secrets.py
and never returned in API responses or written into Activity logs or TeamChannelDelivery rows."""

import datetime
import json
import re
import time
import urllib.parse
import uuid

import requests
from celery.exceptions import SoftTimeLimitExceeded
from django.contrib.sites.models import Site
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse

from apps.team import channel_secrets
from apps.team.channel_edits import (
    CHANNEL_ADDED,
    CHANNELS_PER_TEAM,
    check_webhook_address,
    clean_channel_name,
)
from apps.team.models import Team, TeamActivity, TeamChannel, TeamChannelDelivery
from utils import log as logging
from utils.url_safety import public_session

DELIVERY_LOG_LIMIT = 50
DELIVERY_RETENTION_DAYS = 14
MAX_REPLAY_PAYLOAD_CHARS = 16000
EMAIL_VERIFY_SALT = "team-email-list-verify"
EMAIL_UNSUB_SALT = "team-email-list-unsub"
EMAIL_VERIFY_MAX_AGE = 7 * 24 * 60 * 60

DISCORD_HOSTS = {"discord.com", "discordapp.com", "ptb.discord.com", "canary.discord.com"}
GOOGLE_CHAT_HOSTS = {"chat.googleapis.com"}
MS_TEAMS_HOST_SUFFIXES = (
    ".logic.azure.com",
    ".environment.api.powerplatform.com",
    ".webhook.office.com",
)
PAGERDUTY_URL = "https://events.pagerduty.com/v2/enqueue"
OPSGENIE_URLS = {
    "us": "https://api.opsgenie.com/v2/alerts",
    "eu": "https://api.eu.opsgenie.com/v2/alerts",
}
TELEGRAM_SEND_URL = "https://api.telegram.org/bot%s/sendMessage"
PAGERDUTY_SEVERITIES = ("critical", "error", "warning", "info")
OPSGENIE_PRIORITIES = ("P1", "P2", "P3", "P4", "P5")

PROVIDER_KINDS = (
    TeamChannel.KIND_DISCORD,
    TeamChannel.KIND_TELEGRAM,
    TeamChannel.KIND_GOOGLE_CHAT,
    TeamChannel.KIND_PAGERDUTY,
    TeamChannel.KIND_OPSGENIE,
    TeamChannel.KIND_EMAIL_LIST,
    TeamChannel.KIND_MS_TEAMS,
)


def _domain():
    try:
        return Site.objects.get_current().domain
    except Exception:
        return "newsblur.com"


def mask_email(address):
    local, _, domain = (address or "").partition("@")
    if not local or not domain:
        return "email"
    shown = local[:2] if len(local) > 2 else local[:1]
    return "%s…@%s" % (shown, domain)


def validate_provider_input(kind, payload):
    """Validate credentials for one of PROVIDER_KINDS.
    Returns (sealed_address, sealed_secret, hint, extra_config, None) or (None, None, None, None, reason)."""
    if kind not in PROVIDER_KINDS:
        return None, None, None, None, "invalid_channel_kind"
    if not channel_secrets.available():
        return None, None, None, None, "channels_unavailable"

    if kind == TeamChannel.KIND_DISCORD:
        address, hint, err = check_webhook_address(payload.get("address"))
        if err:
            return None, None, None, None, err
        host = (urllib.parse.urlsplit(address).hostname or "").lower()
        path = urllib.parse.urlsplit(address).path or ""
        if host not in DISCORD_HOSTS or not path.startswith("/api/webhooks/"):
            return None, None, None, None, "invalid_address"
        return channel_secrets.seal(address), "", hint, {}, None

    if kind == TeamChannel.KIND_GOOGLE_CHAT:
        address, hint, err = check_webhook_address(payload.get("address"))
        if err:
            return None, None, None, None, err
        host = (urllib.parse.urlsplit(address).hostname or "").lower()
        path = urllib.parse.urlsplit(address).path or ""
        if host not in GOOGLE_CHAT_HOSTS or "/spaces/" not in path:
            return None, None, None, None, "invalid_address"
        return channel_secrets.seal(address), "", hint, {}, None

    if kind == TeamChannel.KIND_TELEGRAM:
        bot_token = (payload.get("bot_token") or payload.get("secret") or "").strip()
        chat_id = (payload.get("chat_id") or "").strip()
        if not bot_token or ":" not in bot_token or len(bot_token) > 200 or not chat_id or len(chat_id) > 64:
            return None, None, None, None, "invalid_credentials"
        if not re.match(r"^-?\d+$|^@[A-Za-z0-9_]{3,64}$", chat_id):
            return None, None, None, None, "invalid_credentials"
        hint = "chat %s" % chat_id
        return "", channel_secrets.seal(bot_token), hint, {"chat_id": chat_id}, None

    if kind == TeamChannel.KIND_PAGERDUTY:
        routing_key = (payload.get("routing_key") or payload.get("secret") or "").strip()
        severity = (payload.get("severity") or "error").strip().lower()
        if not routing_key or len(routing_key) < 16 or len(routing_key) > 128:
            return None, None, None, None, "invalid_credentials"
        if severity not in PAGERDUTY_SEVERITIES:
            severity = "error"
        hint = "PagerDuty …%s" % routing_key[-4:]
        return "", channel_secrets.seal(routing_key), hint, {"severity": severity}, None

    if kind == TeamChannel.KIND_OPSGENIE:
        api_key = (payload.get("api_key") or payload.get("secret") or "").strip()
        region = (payload.get("region") or "us").strip().lower()
        priority = (payload.get("priority") or "P2").strip().upper()
        if not api_key or len(api_key) < 16 or len(api_key) > 128:
            return None, None, None, None, "invalid_credentials"
        if region not in OPSGENIE_URLS:
            region = "us"
        if priority not in OPSGENIE_PRIORITIES:
            priority = "P2"
        hint = "Opsgenie (%s) …%s" % (region.upper(), api_key[-4:])
        return "", channel_secrets.seal(api_key), hint, {"region": region, "priority": priority}, None

    if kind == TeamChannel.KIND_EMAIL_LIST:
        email = (payload.get("email") or payload.get("address") or "").strip().lower()
        try:
            validate_email(email)
        except ValidationError:
            return None, None, None, None, "invalid_email"
        hint = mask_email(email)
        extra = {"verified": False, "unsubscribed": False}
        return channel_secrets.seal(email), "", hint, extra, None

    if kind == TeamChannel.KIND_MS_TEAMS:
        address, hint, err = check_webhook_address(payload.get("address"))
        if err:
            return None, None, None, None, err
        host = (urllib.parse.urlsplit(address).hostname or "").lower()
        if not any(host.endswith(suffix) for suffix in MS_TEAMS_HOST_SUFFIXES):
            return None, None, None, None, "invalid_address"
        team_channel_label = " ".join((payload.get("channel_label") or "").split())[:80]
        extra = {"workflow_mode": "adaptive_card_v1_4"}
        if team_channel_label:
            extra["channel_label"] = team_channel_label
        return channel_secrets.seal(address), "", hint, extra, None

    return None, None, None, None, "invalid_channel_kind"


def connect_provider_channel(member, kind, name_raw, payload):
    """Create a new Discord, Telegram, Google Chat, PagerDuty, Opsgenie, or Email list TeamChannel.
    Email lists send a verification link before any alerts can be delivered.
    Returns (channel, None) or (None, reason)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = clean_channel_name(name_raw)
    if not name:
        return None, "invalid_channel_name"
    sealed_addr, sealed_secret, hint, extra, err = validate_provider_input(kind, payload)
    if err:
        return None, err

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if TeamChannel.objects.filter(team_id=team.pk).count() >= CHANNELS_PER_TEAM:
            return None, "too_many_channels"
        channel = TeamChannel.objects.create(
            team=team,
            kind=kind,
            name=name,
            address=sealed_addr,
            address_hint=hint,
            secret=sealed_secret,
            extra_config=extra,
            created_by=member.user,
            updated_by=member.user,
        )
        TeamActivity.log(
            team,
            member.user,
            CHANNEL_ADDED,
            channel_id=channel.pk,
            name=channel.name,
            kind=channel.kind,
        )
        if kind in TeamChannel.CRITICAL_KINDS:
            Team.start_alerts(team.pk)
        if kind == TeamChannel.KIND_EMAIL_LIST:
            transaction.on_commit(
                lambda cid=channel.pk, uid=member.user_id: send_email_list_verification(cid, uid)
            )

    return channel, None


def email_verify_token(channel_id):
    return signing.dumps({"cid": int(channel_id)}, salt=EMAIL_VERIFY_SALT)


def email_unsub_token(channel_id):
    return signing.dumps({"cid": int(channel_id)}, salt=EMAIL_UNSUB_SALT)


def send_email_list_verification(channel_id, sender_id=None):
    """Send verification link to an email_list channel address before it can receive team alerts."""
    channel = (
        TeamChannel.objects.select_related("team")
        .filter(pk=channel_id, kind=TeamChannel.KIND_EMAIL_LIST)
        .first()
    )
    if not channel or not channel_secrets.available():
        return False
    dest = channel_secrets.open_sealed(channel.address)
    if not dest:
        return False
    token = email_verify_token(channel.pk)
    verify_url = "https://%s%s" % (_domain(), reverse("team-channels-email-verify", kwargs={"token": token}))
    subject = "Confirm NewsBlur team alerts for %s" % channel.team.name
    body = (
        "Someone on %s added this email address (%s) to receive NewsBlur team alerts (%s).\n\n"
        "Click to confirm and start receiving alerts:\n%s\n\n"
        "If you did not expect this, ignore this email and no alerts will be sent."
        % (channel.team.name, channel.address_hint, channel.name, verify_url)
    )
    msg = EmailMultiAlternatives(subject, body, from_email="NewsBlur <notifications@newsblur.com>", to=[dest])
    msg.send()
    extra = dict(channel.extra_config or {})
    extra["verify_sent_at"] = int(time.time())
    TeamChannel.objects.filter(pk=channel.pk).update(extra_config=extra)
    return True


def verify_email_list_token(token):
    """Verify an email_list channel by signed token. Returns (channel, True) or (None, False)."""
    try:
        data = signing.loads(token, salt=EMAIL_VERIFY_SALT, max_age=EMAIL_VERIFY_MAX_AGE)
        cid = int(data["cid"])
    except Exception:
        return None, False
    channel = (
        TeamChannel.objects.select_related("team").filter(pk=cid, kind=TeamChannel.KIND_EMAIL_LIST).first()
    )
    if not channel:
        return None, False
    now = datetime.datetime.now()
    extra = dict(channel.extra_config or {})
    extra["verified"] = True
    extra["unsubscribed"] = False
    TeamChannel.objects.filter(pk=channel.pk).update(
        verified_date=now,
        status=TeamChannel.STATUS_ACTIVE,
        paused_reason="",
        paused_date=None,
        extra_config=extra,
    )
    channel.verified_date = now
    channel.extra_config = extra
    return channel, True


def unsubscribe_email_list_token(token):
    """One-click RFC 8058 unsubscribe for an email_list channel. Pauses channel cleanly."""
    try:
        data = signing.loads(token, salt=EMAIL_UNSUB_SALT)
        cid = int(data["cid"])
    except Exception:
        return None, False
    channel = (
        TeamChannel.objects.select_related("team").filter(pk=cid, kind=TeamChannel.KIND_EMAIL_LIST).first()
    )
    if not channel:
        return None, False
    now = datetime.datetime.now()
    extra = dict(channel.extra_config or {})
    extra["unsubscribed"] = True
    TeamChannel.objects.filter(pk=channel.pk).update(
        status=TeamChannel.STATUS_PAUSED,
        paused_reason="unsubscribed",
        paused_date=now,
        extra_config=extra,
    )
    channel.status = TeamChannel.STATUS_PAUSED
    channel.extra_config = extra
    return channel, True


# ===== Delivery formatting & posting =====


def post_provider_message(
    channel, event, delivery_id, title, body, url="", story_hash="", extra=None, adapter=None
):
    """Post an alert/story/test message to one of PROVIDER_KINDS.
    Returns (outcome, http_status, duration_ms, replay_payload_dict)."""
    from apps.team.channel_posts import (
        ACCEPTED,
        CONNECT_SECONDS,
        FAILED,
        TOTAL_SECONDS,
        UNREACHABLE,
        UNREADABLE,
        USER_AGENT,
    )

    started = time.monotonic()
    extra = extra or {}
    session = None
    replay_data = {
        "event": event,
        "title": title,
        "body": body,
        "url": url,
        "story_hash": story_hash,
        "extra": extra,
    }

    try:
        if channel.kind == TeamChannel.KIND_EMAIL_LIST:
            if not channel.verified_date or (channel.extra_config or {}).get("unsubscribed"):
                return "unverified", None, _ms(started), replay_data
            dest = channel_secrets.open_sealed(channel.address)
            if not dest:
                return UNREADABLE, None, _ms(started), replay_data
            unsub_url = "https://%s%s" % (
                _domain(),
                reverse("team-channels-email-unsubscribe", kwargs={"token": email_unsub_token(channel.pk)}),
            )
            text_body = "%s\n\n%s\n\n%s\n\nUnsubscribe: %s" % (
                title,
                body,
                url or ("https://%s/" % _domain()),
                unsub_url,
            )
            msg = EmailMultiAlternatives(
                subject=title[:200],
                body=text_body,
                from_email="NewsBlur <notifications@newsblur.com>",
                to=[dest],
                headers={
                    "List-Unsubscribe": "<%s>" % unsub_url,
                    "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
                },
            )
            msg.send()
            return ACCEPTED, 200, _ms(started), replay_data

        session = public_session(adapter)

        if channel.kind == TeamChannel.KIND_DISCORD:
            webhook_url = channel_secrets.open_sealed(channel.address)
            if not webhook_url:
                return UNREADABLE, None, _ms(started), replay_data
            payload = {
                "username": "NewsBlur",
                "embeds": [
                    {
                        "title": (title or "NewsBlur")[:256],
                        "description": (body or "")[:2000],
                        "url": url or None,
                        "color": 0x709E5D,
                    }
                ],
            }
            resp = session.post(
                webhook_url,
                json=payload,
                headers={"User-Agent": USER_AGENT},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        if channel.kind == TeamChannel.KIND_GOOGLE_CHAT:
            webhook_url = channel_secrets.open_sealed(channel.address)
            if not webhook_url:
                return UNREADABLE, None, _ms(started), replay_data
            text = "*%s*\n%s%s" % (title, body, ("\n" + url) if url else "")
            resp = session.post(
                webhook_url,
                json={"text": text[:4000]},
                headers={"User-Agent": USER_AGENT},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        if channel.kind == TeamChannel.KIND_TELEGRAM:
            bot_token = channel_secrets.open_sealed(channel.secret)
            chat_id = (channel.extra_config or {}).get("chat_id")
            if not bot_token or not chat_id:
                return UNREADABLE, None, _ms(started), replay_data
            import html as html_lib

            text = "<b>%s</b>\n%s" % (html_lib.escape(title or ""), html_lib.escape(body or ""))
            if url:
                text += '\n<a href="%s">Open in NewsBlur</a>' % html_lib.escape(url, quote=True)
            resp = session.post(
                TELEGRAM_SEND_URL % bot_token,
                json={"chat_id": chat_id, "text": text[:4000], "parse_mode": "HTML"},
                headers={"User-Agent": USER_AGENT},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        if channel.kind == TeamChannel.KIND_PAGERDUTY:
            routing_key = channel_secrets.open_sealed(channel.secret)
            if not routing_key:
                return UNREADABLE, None, _ms(started), replay_data
            severity = (channel.extra_config or {}).get("severity") or "error"
            dedup_key = story_hash or delivery_id
            payload = {
                "routing_key": routing_key,
                "event_action": "trigger",
                "dedup_key": str(dedup_key)[:255],
                "payload": {
                    "summary": (title or "NewsBlur Alert")[:1024],
                    "source": channel.team.name[:200],
                    "severity": severity,
                    "custom_details": {"body": body[:1000], "url": url, "event": event},
                },
            }
            if url:
                payload["links"] = [{"href": url, "text": "Open in NewsBlur"}]
            resp = session.post(
                PAGERDUTY_URL,
                json=payload,
                headers={"User-Agent": USER_AGENT},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        if channel.kind == TeamChannel.KIND_OPSGENIE:
            api_key = channel_secrets.open_sealed(channel.secret)
            if not api_key:
                return UNREADABLE, None, _ms(started), replay_data
            region = (channel.extra_config or {}).get("region") or "us"
            priority = (channel.extra_config or {}).get("priority") or "P2"
            endpoint = OPSGENIE_URLS.get(region, OPSGENIE_URLS["us"])
            payload = {
                "message": (title or "NewsBlur Alert")[:130],
                "alias": str(story_hash or delivery_id)[:512],
                "description": ("%s\n%s" % (body, url)).strip()[:15000],
                "priority": priority,
                "source": "NewsBlur (%s)" % channel.team.name,
            }
            resp = session.post(
                endpoint,
                json=payload,
                headers={"User-Agent": USER_AGENT, "Authorization": "GenieKey %s" % api_key},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        if channel.kind == TeamChannel.KIND_MS_TEAMS:
            webhook_url = channel_secrets.open_sealed(channel.address)
            if not webhook_url:
                return UNREADABLE, None, _ms(started), replay_data
            payload = build_ms_teams_adaptive_card(
                title=title or "NewsBlur Team Alert",
                body=body or "",
                url=url or "",
                team_name=channel.team.name,
                subtitle=(extra or {}).get("feed_title") or (extra or {}).get("folder_title") or "",
            )
            resp = session.post(
                webhook_url,
                json=payload,
                headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
                timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            )
            return _http_outcome(resp.status_code), resp.status_code, _ms(started), replay_data

        return FAILED, None, _ms(started), replay_data
    except (requests.RequestException, SoftTimeLimitExceeded):
        return UNREACHABLE, None, _ms(started), replay_data
    except Exception as e:
        logging.error(
            " ***> ~FRProvider channel ~SB%s~SN (%s) failed: %s"
            % (channel.pk, channel.kind, type(e).__name__)
        )
        return FAILED, None, _ms(started), replay_data
    finally:
        if session is not None:
            session.close()


def _ms(started):
    return max(1, int((time.monotonic() - started) * 1000))


def _http_outcome(status):
    from apps.team.channel_posts import ACCEPTED, GONE, REDIRECT, UNREACHABLE

    if 200 <= status < 300:
        return ACCEPTED
    if status == 410:
        return GONE
    if status == 429 or status >= 500:
        return UNREACHABLE
    if 300 <= status < 400:
        return REDIRECT
    return "http_%s" % status


# ===== Persisted Delivery Log + Manual Replay =====


def record_delivery(
    channel,
    delivery_id,
    event,
    outcome,
    http_status=None,
    attempt=1,
    duration_ms=None,
    story_hash="",
    rule_id=None,
    summary="",
    payload=None,
):
    """Record a delivery attempt in TeamChannelDelivery and cap stored rows to DELIVERY_LOG_LIMIT (50) per channel."""
    payload_str = ""
    if payload is not None:
        try:
            raw = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"))
            payload_str = raw[:MAX_REPLAY_PAYLOAD_CHARS]
        except Exception:
            payload_str = ""
    row = TeamChannelDelivery.objects.create(
        channel=channel,
        team_id=channel.team_id,
        delivery_id=str(delivery_id)[:64],
        event=str(event)[:24],
        outcome=str(outcome)[:32],
        http_status=http_status,
        attempt=max(1, int(attempt or 1)),
        duration_ms=duration_ms,
        story_hash=(story_hash or "")[:64],
        rule_id=rule_id,
        summary=(summary or "")[:240],
        payload_json=payload_str,
    )
    # Trim past DELIVERY_LOG_LIMIT (50) newest rows for this channel.
    stale_pks = list(
        TeamChannelDelivery.objects.filter(channel_id=channel.pk)
        .order_by("-created_date", "-pk")
        .values_list("pk", flat=True)[DELIVERY_LOG_LIMIT:]
    )
    if stale_pks:
        TeamChannelDelivery.objects.filter(pk__in=stale_pks).delete()
    return row


def prune_old_deliveries(now=None):
    """Delete delivery log rows older than DELIVERY_RETENTION_DAYS (14 days)."""
    cutoff = (now or datetime.datetime.now()) - datetime.timedelta(days=DELIVERY_RETENTION_DAYS)
    deleted, _ = TeamChannelDelivery.objects.filter(created_date__lt=cutoff).delete()
    return deleted


def list_deliveries(member, channel_id):
    """Return the last 50 delivery rows for channel_id on member's team."""
    channel = TeamChannel.objects.filter(team_id=member.team_id, pk=channel_id).first()
    if not channel:
        return None, "channel_not_found"
    rows = TeamChannelDelivery.objects.filter(channel_id=channel.pk).order_by("-created_date", "-pk")[
        :DELIVERY_LOG_LIMIT
    ]
    return [
        {
            "id": r.pk,
            "delivery_id": r.delivery_id,
            "event": r.event,
            "outcome": r.outcome,
            "http_status": r.http_status,
            "attempt": r.attempt,
            "duration_ms": r.duration_ms,
            "story_hash": r.story_hash,
            "rule_id": r.rule_id,
            "summary": r.summary,
            "can_replay": bool(r.payload_json),
            "at": int(r.created_date.timestamp()) if r.created_date else None,
        }
        for r in rows
    ], None


def replay_delivery(member, channel_id, delivery_row_id, adapter=None):
    """Re-send a previously logged delivery to channel_id with a fresh delivery_id and timestamp/signature.
    Refuses paused/inactive channels and applies the same 1-minute per-channel rate limit as send_channel_test.
    Returns (delivery_dict, None) or (None, reason)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    channel = (
        TeamChannel.objects.select_related("team", "workspace")
        .filter(team_id=member.team_id, pk=channel_id)
        .first()
    )
    if not channel:
        return None, "channel_not_found"
    if channel.status != TeamChannel.STATUS_ACTIVE:
        return None, "replay_unsupported"
    if channel.kind == TeamChannel.KIND_SLACK:
        from apps.team.channel_edits import slack_refusal

        slack_err = slack_refusal(channel)
        if slack_err:
            return None, slack_err
    original = TeamChannelDelivery.objects.filter(channel_id=channel.pk, pk=delivery_row_id).first()
    if not original or not original.payload_json:
        return None, "not_found"

    if channel.kind not in (TeamChannel.KIND_WEBHOOK, TeamChannel.KIND_SLACK) and (
        channel.kind not in PROVIDER_KINDS
    ):
        return None, "replay_unsupported"

    parsed_payload = None
    if channel.kind in PROVIDER_KINDS or channel.kind == TeamChannel.KIND_SLACK:
        try:
            parsed_payload = json.loads(original.payload_json)
        except Exception:
            return None, "not_found"

    from apps.team.channel_posts import TEST_EVERY_SECONDS, _redis

    # channel_providers.py: apply the same per-channel 1-minute rate limit as send_channel_test, taken last so
    # refused replay attempts do not consume the channel's cooldown.
    replay_limit_key = "team_channel_replay:%s" % channel.pk
    if not _redis().set(replay_limit_key, member.user_id, nx=True, ex=TEST_EVERY_SECONDS):
        return None, "channel_test_too_soon"

    new_delivery_id = "msg_" + uuid.uuid4().hex
    started = time.monotonic()

    if channel.kind == TeamChannel.KIND_WEBHOOK:
        from apps.team.channel_posts import _post

        body_bytes = original.payload_json.encode("utf-8")
        outcome = _post(channel, "replay", new_delivery_id, body_bytes)
        http_status = (
            200
            if outcome == "accepted"
            else (
                int(outcome.split("_")[1])
                if outcome.startswith("http_") and outcome.split("_")[1].isdigit()
                else None
            )
        )
        duration_ms = _ms(started)
        row = record_delivery(
            channel=channel,
            delivery_id=new_delivery_id,
            event="replay",
            outcome=outcome,
            http_status=http_status,
            attempt=1,
            duration_ms=duration_ms,
            story_hash=original.story_hash,
            rule_id=original.rule_id,
            summary="Replay: %s" % original.summary,
            payload=original.payload_json,
        )
    elif channel.kind in PROVIDER_KINDS:
        data = parsed_payload
        outcome, http_status, duration_ms, replay_data = post_provider_message(
            channel=channel,
            event="replay",
            delivery_id=new_delivery_id,
            title=data.get("title", ""),
            body=data.get("body", ""),
            url=data.get("url", ""),
            story_hash=data.get("story_hash", original.story_hash),
            extra=data.get("extra"),
            adapter=adapter,
        )
        row = record_delivery(
            channel=channel,
            delivery_id=new_delivery_id,
            event="replay",
            outcome=outcome,
            http_status=http_status,
            attempt=1,
            duration_ms=duration_ms,
            story_hash=original.story_hash,
            rule_id=original.rule_id,
            summary="Replay: %s" % original.summary,
            payload=replay_data,
        )
    elif channel.kind == TeamChannel.KIND_SLACK:
        from apps.team import slack_posts

        message = parsed_payload
        outcome, _, _ = slack_posts.post(channel, message)
        http_status = 200 if outcome == "accepted" else None
        duration_ms = _ms(started)
        row = record_delivery(
            channel=channel,
            delivery_id=new_delivery_id,
            event="replay",
            outcome=outcome,
            http_status=http_status,
            attempt=1,
            duration_ms=duration_ms,
            story_hash=original.story_hash,
            rule_id=original.rule_id,
            summary="Replay: %s" % original.summary,
            payload=message,
        )
    else:
        return None, "replay_unsupported"

    return {
        "id": row.pk,
        "delivery_id": row.delivery_id,
        "event": row.event,
        "outcome": row.outcome,
        "http_status": row.http_status,
        "attempt": row.attempt,
        "duration_ms": row.duration_ms,
        "summary": row.summary,
        "can_replay": bool(row.payload_json),
        "at": int(row.created_date.timestamp()) if row.created_date else None,
    }, None


def build_ms_teams_adaptive_card(title, body="", url="", team_name="", subtitle=""):
    """Format a Microsoft Teams Workflows / Power Automate Adaptive Card v1.4 message payload
    (replaces the Office 365 RSS connector retired in May 2026)."""
    card_body = [
        {
            "type": "TextBlock",
            "text": (team_name or "NewsBlur Team") + (" · " + subtitle if subtitle else ""),
            "isSubtle": True,
            "size": "Small",
            "weight": "Bolder",
            "wrap": True,
        },
        {
            "type": "TextBlock",
            "text": (title or "NewsBlur Story")[:240],
            "size": "Medium",
            "weight": "Bolder",
            "wrap": True,
        },
    ]
    if body:
        card_body.append({"type": "TextBlock", "text": body[:2000], "wrap": True, "spacing": "Small"})
    actions = []
    if url:
        actions.append({"type": "Action.OpenUrl", "title": "Read Story", "url": url})
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "body": card_body,
                    "actions": actions,
                },
            }
        ],
    }


def build_ms_teams_app_manifest(team):
    """Return a valid Microsoft Teams App Manifest v1.17 JSON ready for sideloading or Teams Admin Center
    upload, giving teams a first-class NewsBlur tab and Power Automate Workflows Adaptive Card delivery."""
    dom = _domain()
    app_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, "teams-app.newsblur.com/team/%s" % team.pk))
    return {
        "$schema": "https://developer.microsoft.com/en-us/json-schemas/teams/v1.17/MicrosoftTeams.schema.json",
        "manifestVersion": "1.17",
        "version": "1.0.0",
        "id": app_id,
        "developer": {
            "name": "NewsBlur Inc.",
            "websiteUrl": "https://%s" % dom,
            "privacyUrl": "https://%s/privacy" % dom,
            "termsOfUseUrl": "https://%s/tos" % dom,
        },
        "name": {
            "short": ("NewsBlur — %s" % team.name)[:30],
            "full": ("NewsBlur Team Reader for %s" % team.name)[:100],
        },
        "description": {
            "short": "Shared RSS folders, Adaptive Card alerts, and team triage in Microsoft Teams.",
            "full": (
                "Connect NewsBlur Premium Team folders to Microsoft Teams channels via Power Automate "
                "Workflows Adaptive Cards (replacing the retired Office 365 RSS connector) and pin shared "
                "team folders as a Microsoft Teams tab."
            ),
        },
        "accentColor": (team.brand_accent_color or "#3B6B46"),
        "icons": {
            "outline": "https://%s/media/img/logo_newsblur.svg" % dom,
            "color": "https://%s/media/img/logo_newsblur.svg" % dom,
        },
        "configurableTabs": [
            {
                "configurationUrl": "https://%s/?next=team&team_tab=folders" % dom,
                "canUpdateConfiguration": True,
                "scopes": ["team", "groupchat"],
            }
        ],
        "permissions": ["identity", "messageTeamMembers"],
        "validDomains": [dom, "newsblur.com"],
    }
