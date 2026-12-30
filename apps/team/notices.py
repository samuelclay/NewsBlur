"""Team notices (mentions in comments, stories sent or assigned to a teammate, and must read flags): queued once the
act happens and delivered to one teammate by SendTeamNotice (apps/team/tasks.py).

Each notice reaches the person in four places:
- Live in NewsBlur: published on the person's username channel as team:notice:<json>, always (once seat and site
  visibility are verified at delivery time), so open tabs show a toast and refresh "For you".
- The "For you" list (GET /team/notices): read from MTeamComment (mentions) and MTeamStory (assignments and must
  reads), with unread count against TeamMember.notices_seen_date.
- Phone (APNs + FCM) and browser (Web Push): governed by the person's TeamNoticeChoice (all on by default), sharing
  their hourly team push budget (apps/notifications/budget.py team_source(team, "teammate", user_id) against the team's
  notify_hourly_limit) and each destination's daily cap (take_destination_push). An unused hourly slot is returned.
- Email: governed by the person's TeamNoticeChoice.email and bounded by their daily notification email limit
  (settings.MAX_EMAILS_SENT_PER_DAY_PER_USER via emails_sent_key).

Nothing here writes MUserFeedNotification, MInteraction, or MActivity. A teammate who has left, a lapsed team, a
teammate who no longer sees the site (unless it is a private story explicitly sent/assigned to them), or a comment
deleted before delivery sends nothing."""

import datetime
import html
import json as stdlib_json

import redis
from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.text import slugify
from django.utils.translation import gettext

from apps.notifications import budget, web_push
from apps.notifications.models import (
    APNS_DEAD_TOKEN_OUTCOMES,
    PUSH_ACCEPTED,
    IOSPayload,
    IOSPayloadAlert,
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
    emails_sent_key,
    record_device_sends,
)
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import active_seat, visible_team_site_ids
from apps.team.models import Team, TeamMember, TeamNoticeChoice
from apps.team.notify_rules import team_limits
from apps.team.story_comments import MTeamComment
from apps.team.story_state import MTeamStory, _day, _unix, name_former_teammates
from utils import log as logging
from utils.languages import account_translation

KIND_MENTION = "mention"
KIND_ASSIGNED = "assigned"
KIND_HANDED = "handed"
KIND_MUST_READ = "must_read"
NOTICE_KINDS = (KIND_MENTION, KIND_ASSIGNED, KIND_HANDED, KIND_MUST_READ)

KIND_COVER_STARTED = "cover_started"
KIND_COVER_ENDED = "cover_ended"
KIND_YOUR_TURN = "your_turn"
KIND_HANDOFF = "handoff"
KIND_ESCALATION = "escalation"
KIND_UNREAD_FOLDER = "unread_folder"
KIND_KEYWORD_ALERT = "keyword_alert"
KIND_SPIKE_ALERT = "spike_alert"
KIND_BROKEN_FEED = "broken_feed"
SCHEDULE_NOTICE_KINDS = (
    KIND_COVER_STARTED,
    KIND_COVER_ENDED,
    KIND_YOUR_TURN,
    KIND_HANDOFF,
    KIND_ESCALATION,
    KIND_UNREAD_FOLDER,
    KIND_KEYWORD_ALERT,
    KIND_SPIKE_ALERT,
    KIND_BROKEN_FEED,
)
ALL_NOTICE_KINDS = NOTICE_KINDS + SCHEDULE_NOTICE_KINDS

NOTICE_PAGE_SIZE = 25
TEXT_PREVIEW_LIMIT = 140
DEDUP_SECONDS = 24 * 60 * 60
SEEN_WITHIN = datetime.timedelta(days=90)


def choices_for(team_id, user_id):
    """The person's delivery choices for team notices: phone, browser and email are all on by default when no row
    exists."""
    row = TeamNoticeChoice.objects.filter(team_id=team_id, user_id=user_id).first()
    if row is None:
        return {"phone": True, "browser": True, "email": True}
    return {"phone": bool(row.phone), "browser": bool(row.browser), "email": bool(row.email)}


def set_choices(team, user, phone=None, browser=None, email=None):
    """Save the person's delivery choices for team notices, updating only provided channels."""
    defaults = choices_for(team.pk, user.pk)
    if phone is not None:
        defaults["phone"] = bool(phone)
    if browser is not None:
        defaults["browser"] = bool(browser)
    if email is not None:
        defaults["email"] = bool(email)
    row, _ = TeamNoticeChoice.objects.update_or_create(
        team=team,
        user=user,
        defaults=defaults,
    )
    return {"phone": bool(row.phone), "browser": bool(row.browser), "email": bool(row.email)}


def schedule_choices_for(team_id, user_id):
    """The person's delivery choices for schedule and alert notices (Q14): phone, browser, and email are all on by
    default when no row exists or when the columns are null."""
    row = TeamNoticeChoice.objects.filter(team_id=team_id, user_id=user_id).first()
    if row is None:
        return {"phone": True, "browser": True, "email": True}
    return {
        "phone": True if row.schedule_phone is None else bool(row.schedule_phone),
        "browser": True if row.schedule_browser is None else bool(row.schedule_browser),
        "email": True if row.schedule_email is None else bool(row.schedule_email),
    }


def set_schedule_choices(team, user, phone=None, browser=None, email=None):
    """Save the person's delivery choices for schedule and alert notices (Q14), updating only provided channels."""
    current = schedule_choices_for(team.pk, user.pk)
    if phone is not None:
        current["phone"] = bool(phone)
    if browser is not None:
        current["browser"] = bool(browser)
    if email is not None:
        current["email"] = bool(email)
    row, _ = TeamNoticeChoice.objects.update_or_create(
        team=team,
        user=user,
        defaults={
            "schedule_phone": current["phone"],
            "schedule_browser": current["browser"],
            "schedule_email": current["email"],
        },
    )
    return {
        "phone": True if row.schedule_phone is None else bool(row.schedule_phone),
        "browser": True if row.schedule_browser is None else bool(row.schedule_browser),
        "email": True if row.schedule_email is None else bool(row.schedule_email),
    }


def queue_schedule_notice(
    team_id,
    recipient_id,
    kind,
    actor_id=None,
    folder_id=None,
    story_hash=None,
    story_feed_id=None,
    text="",
    extra=None,
    dedup_key=None,
):
    """Queue one schedule/alert team notice (covering, rotation turn, handoff, escalation, unread folder)."""
    from apps.team.tasks import SendTeamNotice

    if kind not in SCHEDULE_NOTICE_KINDS:
        return
    if actor_id is not None and recipient_id == actor_id:
        return
    SendTeamNotice.delay(
        team_id=team_id,
        recipient_id=recipient_id,
        actor_id=actor_id,
        kind=kind,
        story_hash=story_hash,
        story_feed_id=story_feed_id,
        text=(text or "")[:500],
        folder_id=folder_id,
        extra=extra or {},
        dedup_key=dedup_key,
    )


def queue_mention_notices(accounts, story_hash, story_feed_id, comment_id, recipient_ids, text):
    """Queue a team notice for each newly mentioned teammate (deduplicated, never the author), and one Slack channel
    mention post if any active Slack channel covers the site."""
    from apps.team.tasks import PostTeamSlackMention, SendTeamNotice

    targets = [uid for uid in dict.fromkeys(recipient_ids) if uid != accounts.user_id]
    if not targets:
        return
    for recipient_id in targets:
        SendTeamNotice.delay(
            team_id=accounts.team_id,
            recipient_id=recipient_id,
            actor_id=accounts.user_id,
            kind=KIND_MENTION,
            story_hash=story_hash,
            story_feed_id=story_feed_id,
            text=(text or "")[:500],
            comment_id=str(comment_id),
            dedup_key="mention:%s:%s" % (comment_id, recipient_id),
        )
    PostTeamSlackMention.delay(
        team_id=accounts.team_id,
        actor_id=accounts.user_id,
        recipient_ids=targets,
        story_hash=story_hash,
        story_feed_id=story_feed_id,
        comment_id=str(comment_id),
        comment_text=(text or "")[:500],
    )


def queue_must_read_notices(accounts, story, flagged_at=None):
    """Queue a team notice for every teammate who sees story's site (except the flagger)."""
    from apps.team.tasks import SendTeamNotice

    viewers = accounts.site_map()["viewers"].get(story.story_feed_id, ())
    stamp = int(flagged_at or _unix(datetime.datetime.now()))
    for recipient_id in dict.fromkeys(viewers):
        if recipient_id == accounts.user_id:
            continue
        SendTeamNotice.delay(
            team_id=accounts.team_id,
            recipient_id=recipient_id,
            actor_id=accounts.user_id,
            kind=KIND_MUST_READ,
            story_hash=story.story_hash,
            story_feed_id=story.story_feed_id,
            dedup_key="must_read:%s:%s:%s" % (story.story_hash, stamp, recipient_id),
        )


def queue_assignment_notice(
    accounts, story_hash, story_feed_id, assignee_id, kind, note="", due=None, private_story=False
):
    """Queue a team notice when a story is assigned or handed to assignee_id (skipped if self-assigned)."""
    from apps.team.tasks import SendTeamNotice

    if assignee_id == accounts.user_id:
        return
    stamp = _unix(datetime.datetime.now())
    SendTeamNotice.delay(
        team_id=accounts.team_id,
        recipient_id=assignee_id,
        actor_id=accounts.user_id,
        kind=kind,
        story_hash=story_hash,
        story_feed_id=story_feed_id,
        text=(note or "")[:500],
        due=due,
        private_story=bool(private_story),
        dedup_key="%s:%s:%s:%s" % (kind, story_hash, stamp, assignee_id),
    )


def send_team_notice(
    team_id,
    recipient_id,
    actor_id,
    kind,
    story_hash=None,
    story_feed_id=None,
    text="",
    due=None,
    comment_id=None,
    private_story=False,
    dedup_key=None,
    folder_id=None,
    extra=None,
):
    """Deliver one team notice to recipient_id across live pubsub, phone (APNs/FCM), browser (Web Push), and email.
    Supports both reading-together notices (NOTICE_KINDS) and schedule/alert notices (SCHEDULE_NOTICE_KINDS).
    Returns dict summarizing what went out: {"live": bool, "phone": bool, "browser": bool, "email": bool}."""
    result = {"live": False, "phone": False, "browser": False, "email": False}
    if kind not in ALL_NOTICE_KINDS:
        return result
    if actor_id is not None and recipient_id == actor_id:
        return result
    is_schedule = kind in SCHEDULE_NOTICE_KINDS
    extra = extra or {}

    seat = active_seat(recipient_id)
    if not seat or seat.team_id != team_id:
        return result
    team = seat.team
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return result

    # notices.py: Q8 - while a teammate is on Time off, all team notices pause.
    if team.schedules_since is not None:
        from apps.team.time_off import is_user_on_time_off

        if is_user_on_time_off(team.pk, recipient_id):
            return result

    recipient = User.objects.select_related("profile").filter(pk=recipient_id).first()
    actor = User.objects.filter(pk=actor_id).first() if actor_id is not None else None
    if not recipient or not recipient.profile.is_pro:
        return result
    if not is_schedule and not actor:
        return result

    if is_schedule:
        if folder_id is not None:
            from apps.team.folders import TeamFolderTree, sees

            tree = TeamFolderTree(team)
            if folder_id not in tree.folders or not sees(tree.effective_audience(folder_id), recipient_id):
                return result
    elif private_story:
        doc = MTeamStory._get_collection().find_one(
            {"team_id": team_id, "story_hash": story_hash, "assignee_id": recipient_id},
            {"story_title": 1},
        )
        if not doc:
            return result
    else:
        if story_feed_id not in visible_team_site_ids(recipient):
            return result

    if kind == KIND_MENTION and comment_id:
        try:
            oid = ObjectId(comment_id)
        except (InvalidId, TypeError):
            return result
        comment = MTeamComment._get_collection().find_one(
            {"_id": oid, "team_id": team_id, "removed": {"$ne": True}}, {"mentions": 1}
        )
        if not comment or recipient_id not in (comment.get("mentions") or []):
            return result

    if dedup_key:
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        if not rsh.set("team_notice_sent:%s" % dedup_key, 1, nx=True, ex=DEDUP_SECONDS):
            return result

    story_title = ""
    feed = None
    feed_title = ""
    if story_hash:
        story_doc = MStory.objects(story_hash=story_hash).only("story_title", "story_feed_id").first()
        team_doc = MTeamStory._get_collection().find_one(
            {"team_id": team_id, "story_hash": story_hash}, {"story_title": 1}
        )
        raw_title = (
            (story_doc.story_title if story_doc else None)
            or (team_doc.get("story_title") if team_doc else None)
            or extra.get("story_title")
            or ""
        )
        story_title = html.unescape(raw_title).strip()
    if story_feed_id:
        feed = Feed.objects.filter(pk=story_feed_id).only("pk", "feed_title", "favicon_color").first()
        feed_title = (feed.feed_title if feed else "") or ""

    now = datetime.datetime.now()
    preview = (text or "").strip()[:TEXT_PREVIEW_LIMIT]
    live_payload = {
        "kind": kind,
        "actor_id": actor.pk if actor else None,
        "actor": actor.username if actor else None,
        "at": _unix(now),
    }
    if story_hash:
        live_payload["story_hash"] = story_hash
    if story_feed_id:
        live_payload["story_feed_id"] = story_feed_id
    if story_title:
        live_payload["story_title"] = story_title[:200]
    if folder_id is not None:
        live_payload["folder_id"] = folder_id
    if preview:
        live_payload["text"] = preview
    if due:
        live_payload["due"] = due
    if comment_id:
        live_payload["comment_id"] = str(comment_id)
    if is_schedule and extra:
        live_payload["extra"] = extra

    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    ps.publish(recipient.username, "team:notice:%s" % stdlib_json.dumps(live_payload, separators=(",", ":")))
    result["live"] = True

    # notices.py: accounts not seen in 90 days get no push or email, matching notify_send.py.
    last_seen = getattr(recipient.profile, "last_seen_on", None)
    if last_seen and last_seen < datetime.datetime.utcnow() - SEEN_WITHIN:
        return result

    # notices.py: Step 19 quiet hours - only unread-story escalations bypass quiet hours for push/email;
    # open NewsBlur tabs still received the live toast/badge above.
    if kind != KIND_ESCALATION:
        from apps.team import quiet_hours

        if quiet_hours.effective_quiet_until(team, seat):
            return result

    choices = (
        schedule_choices_for(team_id, recipient_id) if is_schedule else choices_for(team_id, recipient_id)
    )
    with account_translation(recipient.profile):
        if is_schedule:
            headline, push_body = _schedule_notice_copy(
                kind, actor.username if actor else None, extra, story_title, preview
            )
        else:
            headline, push_body = _notice_copy(kind, actor.username, story_title, preview, due)

    if choices["phone"] or choices["browser"]:
        limits = team_limits(team)
        source = budget.team_source(team.pk, "teammate", recipient_id)
        hour = budget.take_story_slot(source, limit=limits["notify_hourly_limit"])
        if hour is not None:
            sent_push = False
            if choices["phone"]:
                if _send_phone(
                    recipient, source, headline, push_body, story_hash, story_feed_id, folder_id=folder_id
                ):
                    result["phone"] = True
                    sent_push = True
            if choices["browser"]:
                if _send_browser(
                    recipient,
                    source,
                    headline,
                    push_body,
                    story_hash,
                    story_feed_id,
                    feed,
                    folder_id=folder_id,
                ):
                    result["browser"] = True
                    sent_push = True
            if not sent_push:
                budget.give_back_story_slot(source, hour)

    if choices["email"]:
        result["email"] = _send_email(
            recipient,
            team,
            headline,
            story_title or extra.get("folder_title") or "",
            feed_title,
            preview or (push_body if is_schedule else ""),
            due,
            story_hash,
            story_feed_id,
            folder_id=folder_id,
        )

    return result


def _schedule_notice_copy(kind, actor_name, extra, story_title, preview):
    """(headline, body) for schedule and alert notices in the active translation."""
    folder_title = extra.get("folder_title") or ""
    if kind == KIND_COVER_STARTED:
        off_name = extra.get("off_username") or actor_name or gettext("A teammate")
        folders = extra.get("folders") or []
        names = ", ".join(item.get("title") or "" for item in folders[:3] if item.get("title"))
        headline = gettext("You're covering for %(user)s") % {"user": off_name}
        body = names or folder_title or gettext("Team folders while they're on Time off")
    elif kind == KIND_COVER_ENDED:
        off_name = extra.get("off_username") or actor_name or gettext("A teammate")
        headline = gettext("%(user)s is back from Time off") % {"user": off_name}
        body = gettext("Your cover assignment has ended.")
    elif kind == KIND_YOUR_TURN:
        if extra.get("early") and actor_name:
            headline = gettext("%(actor)s handed %(folder)s to you") % {
                "actor": actor_name,
                "folder": folder_title or gettext("a team folder"),
            }
        else:
            headline = gettext("It's your turn on %(folder)s") % {
                "folder": folder_title or gettext("a team folder"),
            }
        body = gettext("You are now on duty for this folder.")
    elif kind == KIND_HANDOFF:
        headline = gettext("%(actor)s left a handoff note on %(folder)s") % {
            "actor": actor_name or gettext("A teammate"),
            "folder": folder_title or gettext("a team folder"),
        }
        body = preview or gettext("Open the folder to read the handoff note.")
    elif kind == KIND_ESCALATION:
        count = int(extra.get("count") or 1)
        minutes = int(extra.get("minutes") or 15)
        if count == 1:
            headline = gettext("Unread after %(m)s min in %(folder)s") % {
                "m": minutes,
                "folder": folder_title or gettext("team folder"),
            }
            body = story_title or gettext("A story is still unread.")
        else:
            headline = gettext("%(n)s stories unread after %(m)s min in %(folder)s") % {
                "n": count,
                "m": minutes,
                "folder": folder_title or gettext("team folder"),
            }
            body = story_title or gettext("Open the folder to review unread stories.")
    elif kind == KIND_KEYWORD_ALERT:
        alert_name = extra.get("alert_name") or extra.get("query") or gettext("Keyword alert")
        headline = gettext("Keyword alert: %(name)s") % {"name": alert_name}
        body = story_title or preview or gettext("A story matched your team keyword alert.")
    elif kind == KIND_SPIKE_ALERT:
        alert_name = extra.get("alert_name") or extra.get("query") or gettext("Keyword spike")
        count = int(extra.get("count") or 0)
        window_min = int(extra.get("window_minutes") or 60)
        headline = gettext("Spike on %(name)s (%(n)s stories in %(m)s min)") % {
            "name": alert_name,
            "n": count,
            "m": window_min,
        }
        body = story_title or preview or gettext("Unusual burst of matching stories.")
    elif kind == KIND_BROKEN_FEED:
        feed_title = extra.get("feed_title") or gettext("A team feed")
        if extra.get("reason") == "silent":
            headline = gettext("%(feed)s has gone quiet") % {"feed": feed_title}
        else:
            headline = gettext("%(feed)s is failing to fetch") % {"feed": feed_title}
        body = preview or gettext("Check this feed in your team folders.")
    else:
        days = int(extra.get("days") or 7)
        folders = extra.get("folders") or []
        if len(folders) <= 1:
            headline = gettext("%(folder)s hasn't been read in %(days)s days") % {
                "folder": folder_title or gettext("A team folder"),
                "days": days,
            }
            body = gettext("Open Coverage to see what's waiting.")
        else:
            names = ", ".join(item.get("title") or "" for item in folders[:3] if item.get("title"))
            headline = gettext("%(n)s team folders haven't been read in %(days)s days") % {
                "n": len(folders),
                "days": days,
            }
            body = names or gettext("Open Coverage to see what's waiting.")
    return headline, body


def _notice_copy(kind, actor_name, story_title, preview, due):
    """(headline, body) for push, Web Push and email, in the active translation."""
    title = story_title or gettext("Untitled story")
    if kind == KIND_MENTION:
        headline = gettext("%(actor)s mentioned you") % {"actor": actor_name}
        body = preview or title
    elif kind == KIND_HANDED:
        headline = gettext("%(actor)s sent you a story") % {"actor": actor_name}
        body = ("%s — %s" % (title, preview)) if preview else title
    elif kind == KIND_ASSIGNED:
        if due:
            headline = gettext("%(actor)s assigned you a story, due %(due)s") % {
                "actor": actor_name,
                "due": due,
            }
        else:
            headline = gettext("%(actor)s assigned you a story") % {"actor": actor_name}
        body = ("%s — %s" % (title, preview)) if preview else title
    else:
        headline = gettext("%(actor)s flagged a must read") % {"actor": actor_name}
        body = title
    return headline, body


def _send_phone(recipient, source, title, body, story_hash, story_feed_id, folder_id=None):
    """Send APNs and FCM pushes to recipient's devices, enforcing per-destination daily caps."""
    sent = False
    ios_custom = {}
    if story_hash:
        ios_custom["story_hash"] = story_hash
    if story_feed_id:
        ios_custom["story_feed_id"] = story_feed_id
    if folder_id is not None:
        ios_custom["team_folder_id"] = folder_id
    ios_tokens = MUserNotificationTokens.get_tokens_for_user(recipient.pk)
    if ios_tokens.ios_tokens:
        alert = IOSPayloadAlert(title=title, body=body)
        payload = IOSPayload(
            alert=alert,
            custom=ios_custom,
            category="STORY_CATEGORY" if story_hash else "TEAM_CATEGORY",
            mutable_content=True,
        )
        pushes = [
            (token, payload)
            for token in ios_tokens.ios_tokens
            if budget.take_destination_push(token, recipient, apple=True)
        ]
        if pushes:
            outcomes = MUserFeedNotification.push_apns(
                recipient,
                pushes,
                "~BMTeam notice by iOS: ~FY~SB%s" % title[:50],
                use_sandbox=ios_tokens.use_sandbox,
            )
            dead_tokens = sorted(
                token for token, outcome in outcomes.items() if outcome in APNS_DEAD_TOKEN_OUTCOMES
            )
            if dead_tokens:
                MUserNotificationTokens.objects(user_id=recipient.pk).update(pull_all__ios_tokens=dead_tokens)
            record_device_sends(recipient.pk, "apns", outcomes, dropped=dead_tokens)
            if PUSH_ACCEPTED in outcomes.values():
                sent = True

    android_tokens = MUserAndroidTokens.objects(user_id=recipient.pk).first()
    if android_tokens and android_tokens.android_tokens:
        data = {
            "story_hash": str(story_hash or ""),
            "story_feed_id": str(story_feed_id or ""),
            "team_folder_id": str(folder_id or ""),
            "title": title,
            "body": body,
            "type": "team_notice",
        }
        pushes = [
            (token, data)
            for token in android_tokens.android_tokens
            if budget.take_destination_push(token, recipient, apple=False)
        ]
        if pushes:
            pushed = MUserFeedNotification.push_fcm(
                recipient,
                pushes,
                "~BMTeam notice by Android: ~FY~SB%s" % title[:50],
            )
            if pushed is not None:
                outcomes, dead_tokens = pushed
                if dead_tokens:
                    MUserAndroidTokens.objects(user_id=recipient.pk).update(
                        pull_all__android_tokens=dead_tokens
                    )
                record_device_sends(recipient.pk, "fcm", outcomes, dropped=dead_tokens)
                if PUSH_ACCEPTED in outcomes.values():
                    sent = True
    return sent


def _send_browser(recipient, source, title, body, story_hash, story_feed_id, feed, folder_id=None):
    """Send Web Push to recipient's subscribed browsers, enforcing per-destination daily caps."""
    devices = web_push.subscribed_devices(recipient)
    if not devices:
        return False
    payload = {
        "type": "team_notice",
        "story_hash": story_hash or "",
        "story_feed_id": story_feed_id or 0,
        "team_folder_id": folder_id or 0,
        "user_id": recipient.pk,
        "title": title,
        "body": body,
        "icon": feed.favicon_url_fqdn if feed else "",
    }
    return bool(
        web_push.send_to_devices(
            recipient,
            devices,
            payload,
            "~BMTeam notice by Web Push: ~FY~SB%s" % title[:50],
            team_source=source,
        )
    )


def _count_notice_email(recipient):
    """Increment and check recipient's daily notification email count against MAX_EMAILS_SENT_PER_DAY_PER_USER."""
    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    key = emails_sent_key()
    count = int(r.hincrby(key, recipient.pk, 1))
    r.expire(key, 60 * 60 * 24)
    if count > settings.MAX_EMAILS_SENT_PER_DAY_PER_USER:
        logging.user(
            recipient,
            "~BMSkipping team notice email: ~FR~SB%s~SN~FR emails today" % count,
        )
        return False
    return True


def _send_email(
    recipient, team, headline, story_title, feed_title, body, due, story_hash, story_feed_id, folder_id=None
):
    """Email one team notice to recipient, bounded by their daily notification email limit."""
    if not recipient.email:
        return False
    if not _count_notice_email(recipient):
        return False
    domain = Site.objects.get_current().domain
    if story_hash and story_feed_id:
        story_url = "https://%s/site/%s/%s?story=%s" % (
            domain,
            story_feed_id,
            slugify(feed_title) or "site",
            story_hash,
        )
    else:
        story_url = "https://%s/?team_tab=coverage" % domain
    params = {
        "team_name": team.name,
        "headline": headline,
        "story_title": story_title or gettext("Team update"),
        "feed_title": feed_title,
        "body": body,
        "due": due,
        "story_url": story_url,
    }
    with account_translation(recipient.profile):
        text_body = render_to_string("mail/email_team_notice.txt", params)
        html_body = render_to_string("mail/email_team_notice.xhtml", params)
    subject = (("%s: %s" % (headline, params["story_title"])) if story_title else headline).replace(
        "\n", " "
    )[:200]
    to_address = "%s <%s>" % (recipient.username, recipient.email)
    msg = EmailMultiAlternatives(
        subject, text_body, from_email="NewsBlur <notifications@newsblur.com>", to=[to_address]
    )
    msg.attach_alternative(html_body, "text/html")
    msg.send()
    logging.user(recipient, "~BMTeam notice by email: ~FY~SB%s" % headline[:50])
    return True


def mark_notices_seen(accounts):
    """Record now as TeamMember.notices_seen_date and tell the person's open clients to clear the badge."""
    now = datetime.datetime.now()
    TeamMember.objects.filter(pk=accounts.seat.pk).update(notices_seen_date=now)
    accounts.seat.notices_seen_date = now
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    ps.publish(accounts.user.username, "team:notices_seen:%s" % _unix(now))
    return _unix(now)


def list_notices(accounts, page=1, limit=NOTICE_PAGE_SIZE, mark_seen=False):
    """The person's "For you" notices: mentions in comments, stories assigned/handed to them (including private
    stories sent to them), and must reads flagged by others on sites they see. Sorted newest first with unread count
    against TeamMember.notices_seen_date."""
    seen_before = accounts.seat.notices_seen_date
    seen_at = _unix(seen_before)
    if accounts.team.story_state_since is None:
        if mark_seen:
            seen_at = mark_notices_seen(accounts)
        return {
            "notices": [],
            "unread_count": 0,
            "has_more": False,
            "notices_seen_at": seen_at,
        }

    visible = sorted(accounts.team_feed_ids)
    items = []
    people = set()

    if visible:
        mention_docs = list(
            MTeamComment._get_collection()
            .find(
                {
                    "team_id": accounts.team_id,
                    "mentions": accounts.user_id,
                    "removed": {"$ne": True},
                    "story_feed_id": {"$in": visible},
                },
                {
                    "story_hash": 1,
                    "story_feed_id": 1,
                    "user_id": 1,
                    "text": 1,
                    "created_date": 1,
                },
            )
            .sort([("created_date", -1)])
            .limit(200)
        )
        for doc in mention_docs:
            people.add(doc["user_id"])
            items.append(
                {
                    "id": "mention:%s" % doc["_id"],
                    "kind": KIND_MENTION,
                    "comment_id": str(doc["_id"]),
                    "story_hash": doc["story_hash"],
                    "story_feed_id": doc["story_feed_id"],
                    "actor_id": doc["user_id"],
                    "text": (doc.get("text") or "")[:TEXT_PREVIEW_LIMIT],
                    "at": _unix(doc.get("created_date")),
                    "_dt": doc.get("created_date"),
                }
            )

    # notices.py: stories assigned or handed to the person, including private stories explicitly sent to them (Q10).
    assigned_docs = list(
        MTeamStory._get_collection()
        .find(
            {
                "team_id": accounts.team_id,
                "assignee_id": accounts.user_id,
            },
            {
                "story_hash": 1,
                "story_feed_id": 1,
                "story_title": 1,
                "assigned_by": 1,
                "assigned_date": 1,
                "due_date": 1,
                "assign_note": 1,
                "assign_kind": 1,
                "assign_done_date": 1,
                "private_story": 1,
            },
        )
        .sort([("assigned_date", -1)])
        .limit(200)
    )
    for doc in assigned_docs:
        if not doc.get("private_story") and doc["story_feed_id"] not in accounts.team_feed_ids:
            continue
        actor_id = doc.get("assigned_by")
        if actor_id:
            people.add(actor_id)
        entry = {
            "id": "assign:%s" % doc["story_hash"],
            "kind": KIND_HANDED if doc.get("assign_kind") == "handed" else KIND_ASSIGNED,
            "story_hash": doc["story_hash"],
            "story_feed_id": doc["story_feed_id"],
            "story_title": doc.get("story_title") or "",
            "actor_id": actor_id,
            "text": (doc.get("assign_note") or "")[:TEXT_PREVIEW_LIMIT],
            "at": _unix(doc.get("assigned_date")),
            "_dt": doc.get("assigned_date"),
        }
        if doc.get("due_date"):
            entry["due"] = _day(doc["due_date"])
        if doc.get("assign_done_date"):
            entry["done_at"] = _unix(doc["assign_done_date"])
        if doc.get("private_story"):
            entry["private_story"] = True
        items.append(entry)

    if visible:
        must_read_docs = list(
            MTeamStory._get_collection()
            .find(
                {
                    "team_id": accounts.team_id,
                    "must_read_date": {"$exists": True},
                    "story_feed_id": {"$in": visible},
                },
                {
                    "story_hash": 1,
                    "story_feed_id": 1,
                    "story_title": 1,
                    "must_read_by": 1,
                    "must_read_date": 1,
                    "acks": 1,
                },
            )
            .sort([("must_read_date", -1)])
            .limit(200)
        )
        user_key = str(accounts.user_id)
        for doc in must_read_docs:
            if doc.get("must_read_by") == accounts.user_id:
                continue
            people.add(doc["must_read_by"])
            items.append(
                {
                    "id": "must_read:%s" % doc["story_hash"],
                    "kind": KIND_MUST_READ,
                    "story_hash": doc["story_hash"],
                    "story_feed_id": doc["story_feed_id"],
                    "story_title": doc.get("story_title") or "",
                    "actor_id": doc["must_read_by"],
                    "acknowledged": user_key in (doc.get("acks") or {}),
                    "at": _unix(doc.get("must_read_date")),
                    "_dt": doc.get("must_read_date"),
                }
            )

    items.sort(key=lambda item: item["at"] or 0, reverse=True)
    unread_count = sum(
        1 for item in items if seen_before is None or (item["_dt"] and item["_dt"] > seen_before)
    )

    # notices.py: fill missing story titles on mentions in one Mongo query for the page.
    page = max(int(page or 1), 1)
    offset = (page - 1) * limit
    page_items = items[offset : offset + limit]
    has_more = len(items) > offset + limit

    missing_title_hashes = [item["story_hash"] for item in page_items if not item.get("story_title")]
    if missing_title_hashes:
        titles = {
            doc["story_hash"]: doc.get("story_title") or ""
            for doc in MTeamStory._get_collection().find(
                {
                    "team_id": accounts.team_id,
                    "story_hash": {"$in": list(dict.fromkeys(missing_title_hashes))},
                },
                {"story_hash": 1, "story_title": 1},
            )
        }
        for item in page_items:
            if not item.get("story_title"):
                item["story_title"] = titles.get(item["story_hash"], "")

    for item in page_items:
        item["unread"] = seen_before is None or bool(item["_dt"] and item["_dt"] > seen_before)
        item.pop("_dt", None)

    if mark_seen:
        seen_at = mark_notices_seen(accounts)
        unread_count = 0

    response = {
        "notices": page_items,
        "unread_count": unread_count,
        "has_more": has_more,
        "notices_seen_at": seen_at,
    }
    former_names = name_former_teammates(accounts, people, {})
    if former_names:
        response["team_former_readers"] = former_names
    return response
