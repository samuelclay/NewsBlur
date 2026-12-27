"""Posting to a team's channels (apps/team/models.py TeamChannel): a story a rule sends, or a test someone on the team
asks for, as one try of task PostToTeamChannel (apps/notifications/tasks.py), which queues its own next try.

The send path (apps/team/notify_send.py) calls queue_story_post(channel_id, rule_id, story_hash) once for each story and
channel, and the summaries' task (apps/notifications/frequency.py) queue_summary_post once for each window a rule held
stories of a site for a channel. When the task runs it reads the channel, its team and the rule's link to it again, so
a post queued for a channel since removed, paused or unlinked, or for a team whose plan has since ended, sends nothing.
A story takes the claim team_channel_post:<channel>:<story> first, and a summary team_channel_post:<channel>:summary:
<its window's digest>, so two rules naming the story, or a task run twice, post it once; a summary leaves out a story
whose own post holds its claim or mark, and lists only the stories its window held; an accepted
post turns the claim into a mark kept as long as step 10's (apps/notifications/frequency.py SENT_MARK_SECONDS), and a
post given up drops it.

A webhook gets JSON (story_payload, test_payload) of at most MAX_BODY_BYTES, signed as Standard Webhooks sign
(webhook-id, webhook-timestamp, webhook-signature), through utils/url_safety.py public_session, which follows no
redirect, ignores the environment's proxies and connects only to an address that is public when it connects. The
answer is the post's outcome:
- 2xx: accepted;
- 410: gone, and the channel is paused at once;
- 429, 5xx, a timeout, or an address unreachable or not public: unreachable, tried again after each of RETRY_MINUTES
  with the same webhook-id and a new timestamp and signature, then given up;
- 3xx: redirect, never followed; any other status: http_<status>; anything else that fails: error.
Every failed try of a story counts in failures and failing_since, and a channel whose every story post has failed for
PAUSE_AFTER is paused at its next failed try. A body that can't fit (too_large) or an address no key opens
(unreadable) is NewsBlur's own failure and counts for nothing. A test's outcome is kept as last_post alone: it is never
tried again, and neither counts as a failure nor pauses or resumes the channel.

The outcome is written to the row in one UPDATE; a pause is the UPDATE that also moves the row from active to paused,
and only that one logs channel_broken in Activity, with no actor, and queues one email to each of the team's owner and
managers, in its transaction. Nothing logged or reported names more of the address than its host, or the secret: the
address and the secret are opened in _post alone, which reports a failure by its class and host with capture_message,
never with a traceback whose frames would hold them."""

import base64
import contextlib
import datetime
import hashlib
import hmac
import html
import json
import time
import uuid
import zlib

import redis
import requests
from bs4 import BeautifulSoup
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.db import models, transaction
from django.db.models import F, Value
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.utils.text import slugify
from django.utils.translation import gettext
from sentry_sdk import capture_message

from apps.notifications.checkups import DATE_FORMAT
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_secrets, grants
from apps.team.channel_edits import locked_channel, slack_refusal
from apps.team.folders import TeamFolderTree
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamMember,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from utils import log as logging
from utils.languages import account_translation
from utils.url_safety import public_session

EVENT_STORY = "story"
EVENT_TEST = "test"
# channel_posts.py: the stories a rule's window held for the channel, posted as one (queue_summary_post). Like a story,
# it is claimed, counts a failure, may pause the channel and is tried again.
EVENT_SUMMARY = "summary"
EVENT_KEYWORD = "keyword"
EVENT_SPIKE = "spike"
EVENT_BROKEN_FEED = "broken_feed"
EVENT_ALERT_TYPES = (EVENT_KEYWORD, EVENT_SPIKE, EVENT_BROKEN_FEED)
POSTED_STORIES = (EVENT_STORY, EVENT_SUMMARY)
# channel_posts.py: the most stories a summary lists, newest first: a webhook's are its held ones
# (apps/notifications/frequency.py HELD_KEPT), a Slack channel's fewer (apps/team/slack_posts.py).
SUMMARY_STORIES = 20
# channel_posts.py: the line a Slack channel gets once it is picked (apps/team/slack_edits.py pick_channel), which,
# like a test, is never tried again and never counts as a failure.
EVENT_CONNECTED = "connected"

# channel_posts.py: a channel post's outcomes, the vocabulary of a channel's last_post, which the channel list words.
# They are named apart from a person's delivery outcomes (apps/notifications/models.py PUSH_ACCEPTED and the
# skipped: and refused: ones), which a test notification's results word. Any other status is http_<status>.
ACCEPTED = "accepted"
GONE = "gone"
UNREACHABLE = "unreachable"
REDIRECT = "redirect"
FAILED = "error"
# channel_posts.py: outcomes of NewsBlur's own making, kept as last_post but never counted against the address.
TOO_LARGE = "too_large"
UNREADABLE = "unreadable"
# channel_posts.py: a Slack channel's outcomes besides accepted, unreachable and unreadable (apps/team/slack_posts.py),
# each read from Slack's answer to chat.postMessage. Each of the first five pauses the channel at once, with itself
# as the channel's paused_reason: NewsBlur was removed from the private channel (not_in_channel), Slack can't find it
# (missing), it was archived (archived), the workspace doesn't let apps post there (restricted), or the token lacks a
# scope, which Reconnect Slack mends (missing_scope). revoked: the workspace's token is gone, so the workspace is
# revoked and every channel of it paused, with revoked as their reason. rejected: Slack refused this post's own
# blocks, so the story is skipped and the channel stays as it was. rate_limited: Slack asked to wait (a 429), which
# the next try does without counting a failure. slack_error: an error string Slack documents for none of these,
# counted and tried again like unreachable.
NOT_IN_CHANNEL = "not_in_channel"
MISSING = "missing"
ARCHIVED = "archived"
RESTRICTED = "restricted"
MISSING_SCOPE = "missing_scope"
REVOKED = "revoked"
REJECTED = "rejected"
RATE_LIMITED = "rate_limited"
SLACK_ERROR = "slack_error"
# channel_posts.py: the outcomes that pause a channel at its first failed story post, each with the reason kept as
# TeamChannel.paused_reason; any other failure pauses it only after PAUSE_AFTER of them (failing).
PAUSE_AT_ONCE = {
    GONE: TeamChannel.PAUSED_GONE,
    NOT_IN_CHANNEL: NOT_IN_CHANNEL,
    MISSING: MISSING,
    ARCHIVED: ARCHIVED,
    RESTRICTED: RESTRICTED,
    MISSING_SCOPE: MISSING_SCOPE,
}
# channel_posts.py: outcomes kept as last_post that never count as a failure of the channel.
COUNTS_FOR_NOTHING = (TOO_LARGE, UNREADABLE, REJECTED, RATE_LIMITED, REVOKED)
# channel_posts.py: outcomes a story's post is tried again after, RETRY_MINUTES apart, or after a 429's Retry-After.
TRIED_AGAIN = (UNREACHABLE, SLACK_ERROR, RATE_LIMITED)
# channel_posts.py: how deliver answers a try that posted nothing, with why, kept in no row.
NOT_POSTED = "not_posted:%s"

# channel_posts.py: the minutes before each try again of a post that failed for a passing reason, then given up.
RETRY_MINUTES = (1, 5, 15, 30)
PAUSE_AFTER = datetime.timedelta(days=3)
CONNECT_SECONDS = 3
TOTAL_SECONDS = 10
MAX_BODY_BYTES = 64 * 1024
EXCERPT_CHARACTERS = 200
TEST_EVERY_SECONDS = 60
# channel_posts.py: how long a story's claim holds while its post is tried and tried again, longer than RETRY_MINUTES.
CLAIM_SECONDS = 2 * 60 * 60
USER_AGENT = "NewsBlur-Team-Channels/1.0"

CHANNEL_BROKEN = "channel_broken"
CHANNEL_TEST_SENT = "channel_test_sent"


def queue_story_post(channel_id, rule_id, story_hash, score=None, focus_reason=None):
    """Post a story a rule sends to one of the rule's channels, from a task of its own, so a slow address never holds
    the rule's people. score is the story's score for the rule, carried in the post, and focus_reason why the team's
    training put it in Focus for a Focus rule, worded in the team owner's language (apps/team/notify_send.py).
    """
    # channel_posts.py: apps/notifications/tasks.py loads this module when its task runs.
    from apps.notifications.tasks import PostToTeamChannel

    kwargs = dict(
        channel_id=channel_id, event=EVENT_STORY, rule_id=rule_id, story_hash=story_hash, score=score
    )
    if focus_reason:
        kwargs["focus_reason"] = focus_reason
    PostToTeamChannel.delay(**kwargs)


def queue_summary_post(channel_id, rule_id, feed_id, story_hashes, count):
    """Post one summary of the stories of a site a rule's window held for one of its channels, newest first, count of
    them in all (apps/notifications/frequency.py _post_channel_summary). Its claim is named by the window's stories, so
    a run that sends the same window again posts nothing more."""
    from apps.notifications.tasks import PostToTeamChannel

    batch = "%s:%s:%s" % (rule_id, feed_id, ",".join(story_hashes))
    PostToTeamChannel.delay(
        channel_id=channel_id,
        event=EVENT_SUMMARY,
        rule_id=rule_id,
        feed_id=feed_id,
        story_hashes=list(story_hashes),
        count=count,
        summary_id=hashlib.sha1(batch.encode("utf-8")).hexdigest()[:20],
    )


def queue_alert_post(channel_id, event, title, body, url="", story_hash="", extra=None):
    """Queue a keyword alert, spike alert, or broken feed alert post to any TeamChannel (Step 19)."""
    from apps.notifications.tasks import PostToTeamChannel

    PostToTeamChannel.delay(
        channel_id=channel_id,
        event=event,
        story_hash=story_hash or None,
        alert_title=(title or "")[:500],
        alert_body=(body or "")[:2000],
        alert_url=(url or "")[:2000],
        alert_extra=extra or {},
    )


def send_channel_test(member, channel_id):
    """A test post to one of the team's channels, a paused one too, for anyone holding a seat on an active team: at
    most one a minute for each channel, taken last so a refused test uses up nothing. It is logged in Activity and
    queued once the request commits. Returns (None, None) or (reason, {field: value} the refusal carries)."""
    with transaction.atomic():
        team, seat, channel, reason = locked_channel(member, channel_id)
        reason = reason or slack_refusal(channel)
        if reason:
            return reason, {}
        r = _redis()
        key = "team_channel_test:%s" % channel.pk
        if not r.set(key, seat.user_id, nx=True, ex=TEST_EVERY_SECONDS):
            wait = max(r.ttl(key), 1)
            retry_date = datetime.datetime.utcnow() + datetime.timedelta(seconds=wait)
            return "channel_test_too_soon", {"retry_date": retry_date.strftime(DATE_FORMAT)}
        TeamActivity.log(
            team, seat.user, CHANNEL_TEST_SENT, channel_id=channel.pk, name=channel.name, kind=channel.kind
        )
        transaction.on_commit(lambda: _queue_test(channel.pk, seat.user_id))
    return None, None


def deliver(
    channel_id,
    event,
    rule_id=None,
    story_hash=None,
    score=None,
    sender_id=None,
    delivery_id=None,
    sent_at=None,
    attempt=0,
    focus_reason=None,
    feed_id=None,
    story_hashes=None,
    count=None,
    summary_id=None,
    alert_title=None,
    alert_body=None,
    alert_url=None,
    alert_extra=None,
):
    """One try of one post to a channel, as the module says. Returns its outcome, or NOT_POSTED with why when nothing
    was posted: channels_unavailable, no_channel, team_inactive, paused, unlinked, claimed, no_story, or for a summary
    nothing_left, when every story it held is gone or was posted to the channel already."""
    if not channel_secrets.available():
        return NOT_POSTED % "channels_unavailable"
    channel = TeamChannel.objects.select_related("team", "workspace").filter(pk=channel_id).first()
    skipped = _skip_reason(channel, event, rule_id)
    story = None
    stories = None
    # channel_posts.py: what a story's or a summary's claim is named by.
    claim = story_hash if event == EVENT_STORY else "summary:%s" % summary_id
    # channel_posts.py: a try again holds the claim its first try took, and so does a try put off while another post
    # to its Slack channel went out, which carries its first try's delivery id.
    claim_held = event in POSTED_STORIES and (attempt > 0 or delivery_id is not None)
    if not skipped and event in POSTED_STORIES:
        if not claim_held:
            if not _claim(channel_id, claim):
                return NOT_POSTED % "claimed"
            claim_held = True
        if event == EVENT_STORY:
            story = MStory.objects(story_hash=story_hash).first()
            if story is None:
                skipped = NOT_POSTED % "no_story"
        else:
            stories = _summary_stories(channel_id, story_hashes or [])
            if not stories:
                skipped = NOT_POSTED % "nothing_left"
    if skipped:
        if claim_held:
            _redis().delete(_claim_key(channel_id, claim))
        logging.info(" ---> ~FBTeam channel ~SB%s~SN %s: %s" % (channel_id, event, skipped))
        return skipped

    delivery_id = delivery_id or "msg_%s" % uuid.uuid4().hex
    sent_at = sent_at or datetime.datetime.utcnow().strftime(DATE_FORMAT)
    retry = dict(
        channel_id=channel_id,
        event=event,
        rule_id=rule_id,
        story_hash=story_hash,
        score=score,
        delivery_id=delivery_id,
        sent_at=sent_at,
        attempt=attempt,
    )
    if sender_id is not None:
        retry["sender_id"] = sender_id
    if focus_reason:
        retry["focus_reason"] = focus_reason
    if event == EVENT_SUMMARY:
        retry.update(feed_id=feed_id, story_hashes=story_hashes, count=count, summary_id=summary_id)
        # channel_posts.py: the window's stories in all, those already posted to the channel left out.
        total = len(stories) + max(0, (count or 0) - len(story_hashes))
    elif event in EVENT_ALERT_TYPES:
        # channel_posts.py: preserve alert fields so Slack BUSY retries never post empty alerts.
        retry.update(
            alert_title=alert_title,
            alert_body=alert_body,
            alert_url=alert_url,
            alert_extra=alert_extra,
        )
    ts, wait = None, None
    started_ts = time.time()
    http_status = None
    log_summary = ""
    log_payload = None
    from apps.team import channel_providers

    if channel.kind == TeamChannel.KIND_SLACK:
        # channel_posts.py: slack_posts.py imports this module for its outcomes, so it loads when a post needs it.
        from apps.team import slack_posts

        if event in EVENT_ALERT_TYPES:
            text_line = "*%s*\n%s%s" % (
                slack_posts.mrkdwn(alert_title or ""),
                slack_posts.mrkdwn(alert_body or ""),
                ("\n<%s|Open>" % alert_url) if alert_url else "",
            )
            message = {"text": text_line}
            log_summary = (alert_title or event)[:240]
        elif event == EVENT_SUMMARY:
            message = slack_posts.summary_message(channel.team, rule_id, feed_id, stories, total)
            log_summary = "%s stories summary" % total
        else:
            message = slack_posts.message(
                channel, event, rule_id, story, sender_id, delivery_id, sent_at, focus_reason=focus_reason
            )
            log_summary = (getattr(story, "story_title", "") if story else event)[:240]
        log_payload = message
        outcome, ts, wait = slack_posts.post(channel, message)
        if outcome == slack_posts.BUSY:
            # channel_posts.py: another post to the channel is going out, or Slack asked it to wait: this try waits
            # its turn, counting nothing and keeping a story's claim.
            if event in POSTED_STORIES:
                _redis().expire(_claim_key(channel_id, claim), CLAIM_SECONDS)
            _queue_retry(retry, wait)
            return NOT_POSTED % "waiting"
        http_status = 200 if outcome == ACCEPTED else None
    elif channel.kind in channel_providers.PROVIDER_KINDS:
        if event in EVENT_ALERT_TYPES:
            p_title = alert_title or event
            p_body = alert_body or ""
            p_url = alert_url or ""
            p_extra = alert_extra or {}
        elif event == EVENT_STORY and story is not None:
            feed = Feed.objects.filter(pk=story.story_feed_id).first()
            sf = _story_fields(story, feed, score, focus_reason)
            p_title = sf["title"] or "Untitled story"
            p_body = ("%s — %s" % (sf["site"]["title"], sf["excerpt"])).strip(" —")
            p_url = sf["newsblur_url"]
            p_extra = {"site": sf["site"]["title"], "score": score}
        elif event == EVENT_SUMMARY:
            feed = Feed.objects.filter(pk=feed_id).first()
            p_title = "%s: %s new stories" % ((feed.feed_title if feed else "Team folder"), total)
            p_body = "\n".join(html.unescape(s.story_title or "").strip() for s in (stories or [])[:5])
            p_url = "https://%s/site/%s/%s" % (
                _domain(),
                feed_id,
                slugify(feed.feed_title if feed else "site") or "site",
            )
            p_extra = {"count": total}
        else:
            tp = test_payload(channel.team, sender_id, delivery_id, sent_at)
            p_title = "NewsBlur test (%s)" % channel.team.name
            p_body = tp["text"]
            p_url = tp["newsblur_url"]
            p_extra = {}
        outcome, http_status, _, log_payload = channel_providers.post_provider_message(
            channel=channel,
            event=event,
            delivery_id=delivery_id,
            title=p_title,
            body=p_body,
            url=p_url,
            story_hash=story_hash or "",
            extra=p_extra,
            adapter=_adapter(),
        )
        log_summary = p_title[:240]
    else:
        if event in EVENT_ALERT_TYPES:
            payload = {
                "type": event,
                "delivery_id": delivery_id,
                "sent_at": sent_at,
                "team": {"id": channel.team.pk, "name": channel.team.name},
                "title": alert_title or "",
                "body": alert_body or "",
                "url": alert_url or "",
                "story_hash": story_hash,
                "extra": alert_extra or {},
            }
            log_summary = (alert_title or event)[:240]
        elif event == EVENT_STORY:
            payload = story_payload(channel.team, rule_id, story, delivery_id, sent_at, score, focus_reason)
            log_summary = (payload.get("story", {}).get("title") or event)[:240]
        elif event == EVENT_SUMMARY:
            payload = summary_payload(channel.team, rule_id, feed_id, stories, total, delivery_id, sent_at)
            log_summary = "%s: %s stories" % (payload.get("site", {}).get("title") or "", total)
        else:
            payload = test_payload(channel.team, sender_id, delivery_id, sent_at)
            log_summary = (payload.get("text") or "Test")[:240]
        body = fit(payload)
        log_payload = body.decode("utf-8", errors="ignore") if body else None
        outcome = TOO_LARGE if body is None else _post(channel, event, delivery_id, body)
        http_status = (
            200
            if outcome == ACCEPTED
            else (
                410
                if outcome == GONE
                else (
                    int(outcome.split("_")[1])
                    if isinstance(outcome, str)
                    and outcome.startswith("http_")
                    and outcome.split("_")[1].isdigit()
                    else None
                )
            )
        )
    duration_ms = max(1, int((time.time() - started_ts) * 1000))
    channel_providers.record_delivery(
        channel=channel,
        delivery_id=delivery_id,
        event=event,
        outcome=outcome,
        http_status=http_status,
        attempt=attempt + 1,
        duration_ms=duration_ms,
        story_hash=story_hash or "",
        rule_id=rule_id,
        summary=log_summary,
        payload=log_payload,
    )
    logging.info(
        " ---> ~FBTeam channel ~SB%s~SN (%s, %s) %s, try %s: %s"
        % (channel.pk, channel.kind, _host(channel), event, attempt + 1, outcome)
    )
    paused = _record(channel, event, outcome)

    if event in POSTED_STORIES:
        r = _redis()
        if outcome == ACCEPTED:
            from apps.notifications.frequency import SENT_MARK_SECONDS

            # channel_posts.py: a Slack post's ts is kept as the mark, the seam for updating the post later.
            r.set(_claim_key(channel_id, claim), ts or "sent", ex=SENT_MARK_SECONDS)
        elif outcome in TRIED_AGAIN and not paused and attempt < len(RETRY_MINUTES):
            r.expire(_claim_key(channel_id, claim), CLAIM_SECONDS)
            countdown = wait if outcome == RATE_LIMITED else RETRY_MINUTES[attempt] * 60
            _queue_retry(dict(retry, attempt=attempt + 1), countdown)
        else:
            r.delete(_claim_key(channel_id, claim))
    return outcome


def story_payload(team, rule_id, story, delivery_id, sent_at, score=None, focus_reason=None):
    """What a webhook is sent for one story a rule posts: the story's title, its site, the first EXCERPT_CHARACTERS of
    its text, its first image, and links to it and to it in NewsBlur, with the team and the rule's place, and for a
    Focus rule why the team's training put it in Focus (focus_reason)."""
    feed = Feed.objects.filter(pk=story.story_feed_id).first()
    return {
        "type": EVENT_STORY,
        "delivery_id": delivery_id,
        "sent_at": sent_at,
        "team": {"id": team.pk, "name": team.name},
        "rule": _rule_place(team, rule_id),
        "story": _story_fields(story, feed, score, focus_reason),
    }


def summary_payload(team, rule_id, feed_id, stories, count, delivery_id, sent_at):
    """What a webhook is sent for a summary of the stories a rule's window held: how many in all (count), the newest
    SUMMARY_STORIES of them in the story's shape, and a link to the site in NewsBlur."""
    feed = Feed.objects.filter(pk=feed_id).first()
    feed_title = feed.feed_title if feed else ""
    return {
        "type": EVENT_SUMMARY,
        "delivery_id": delivery_id,
        "sent_at": sent_at,
        "team": {"id": team.pk, "name": team.name},
        "rule": _rule_place(team, rule_id),
        "count": count,
        "site": {"id": feed_id, "title": feed_title, "url": feed.feed_link if feed else None},
        "newsblur_url": "https://%s/site/%s/%s" % (_domain(), feed_id, slugify(feed_title) or "site"),
        "stories": [_story_fields(story, feed) for story in stories[:SUMMARY_STORIES]],
    }


def _rule_place(team, rule_id):
    rule = TeamNotificationRule.objects.filter(pk=rule_id, team_id=team.pk).first()
    folder = None
    if rule and rule.team_folder_id:
        folder = {"id": rule.team_folder_id, "path": TeamFolderTree(team).path(rule.team_folder_id)}
    return {"id": rule_id, "folder": folder, "feed_id": rule.feed_id if rule else None}


def _story_fields(story, feed, score=None, focus_reason=None):
    """A story as a webhook's story and summary carry it."""
    feed_title = feed.feed_title if feed else ""
    return {
        "hash": story.story_hash,
        "title": html.unescape(story.story_title or "").strip(),
        "url": story.story_permalink,
        "newsblur_url": "https://%s/site/%s/%s?story=%s"
        % (_domain(), story.story_feed_id, slugify(feed_title), story.story_hash),
        "site": {
            "id": story.story_feed_id,
            "title": feed_title,
            "url": feed.feed_link if feed else None,
        },
        "authors": story.story_author_name,
        "date": story.story_date.strftime(DATE_FORMAT) if story.story_date else None,
        "excerpt": _excerpt(story),
        "image_url": (story.image_urls or [None])[0],
        "score": score,
        "focus_reason": focus_reason,
    }


def _summary_stories(channel_id, story_hashes):
    """The stories of a summary that still exist and were not posted to the channel already, as story_hashes orders
    them, newest first: the claims of their own posts are read in one round trip."""
    if not story_hashes:
        return []
    taken = _redis().mget([_claim_key(channel_id, story_hash) for story_hash in story_hashes])
    left = [story_hash for story_hash, held in zip(story_hashes, taken) if held is None]
    found = {story.story_hash: story for story in MStory.objects(story_hash__in=left)}
    return [found[story_hash] for story_hash in left if story_hash in found]


def test_payload(team, sender_id, delivery_id, sent_at):
    """What a webhook is sent for a test post: who sent it, and a sentence in the team owner's language."""
    sender = User.objects.filter(pk=sender_id).only("username").first() if sender_id else None
    owner_profile = Profile.objects.filter(user_id=team.owner_id).first()
    with account_translation(owner_profile) if owner_profile else contextlib.nullcontext():
        text = gettext("This is a test from NewsBlur, sent by %(name)s for %(team)s.") % {
            "name": sender.username if sender else gettext("a former teammate"),
            "team": team.name,
        }
    return {
        "type": EVENT_TEST,
        "delivery_id": delivery_id,
        "sent_at": sent_at,
        "team": {"id": team.pk, "name": team.name},
        "sent_by": {"user_id": sender.pk, "username": sender.username} if sender else None,
        "text": text,
        "newsblur_url": "https://%s/" % _domain(),
    }


def fit(payload):
    """payload as compact JSON in UTF-8 of at most MAX_BODY_BYTES: a longer story has its excerpt cut, then its title,
    then its authors, until it fits; a longer summary has its stories' excerpts emptied, oldest first, then its oldest
    stories left out, its count kept. None when it cannot fit."""
    payload = json.loads(json.dumps(payload))
    listed = payload.get("stories")
    for listed_story in reversed(listed or []):
        if len(_encoded(payload)) <= MAX_BODY_BYTES:
            break
        listed_story["excerpt"] = ""
    while listed and len(_encoded(payload)) > MAX_BODY_BYTES:
        listed.pop()
    story = payload.get("story")
    for field in ("excerpt", "title", "authors"):
        while story:
            data = _encoded(payload)
            over = len(data) - MAX_BODY_BYTES
            text = story.get(field)
            if over <= 0 or not isinstance(text, str) or not text:
                break
            story[field] = text[: max(0, len(text) - over)]
    data = _encoded(payload)
    return data if len(data) <= MAX_BODY_BYTES else None


def signature(secret, delivery_id, timestamp, body):
    """The webhook-signature header of a post as the Standard Webhooks scheme makes it: v1, and the base64 of the
    HMAC SHA256 of "<webhook-id>.<webhook-timestamp>.<raw body>", keyed with the secret's decoded bytes."""
    signed = ("%s.%s." % (delivery_id, timestamp)).encode("utf-8") + body
    digest = hmac.new(channel_secrets.webhook_secret_key(secret), signed, hashlib.sha256).digest()
    return "v1,%s" % base64.b64encode(digest).decode("ascii")


def send_channel_paused_email(channel_id, user_id):
    """The email to one of the team's owner and managers that NewsBlur stopped posting to a channel, in their language,
    naming the channel and the team and linking to the team dialog, never the address. Nothing is sent once the
    channel is active again or gone, or to someone who no longer manages the team."""
    channel = TeamChannel.objects.select_related("team").filter(pk=channel_id).first()
    if channel is None or channel.status != TeamChannel.STATUS_PAUSED:
        return
    seat = (
        TeamMember.objects.select_related("user")
        .filter(team_id=channel.team_id, user_id=user_id, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if seat is None or not seat.is_manager:
        return
    user = seat.user
    if not user.email:
        logging.user(user, "~FMNot sending team channel paused email, no email address")
        return
    profile = Profile.objects.get(user=user)
    data = {
        "user": user,
        "team_name": channel.team.name,
        "channel_name": channel.name,
        "gone": channel.paused_reason == TeamChannel.PAUSED_GONE,
        "days": PAUSE_AFTER.days,
    }
    with account_translation(profile):
        if channel.kind == TeamChannel.KIND_SLACK:
            from apps.team import slack_posts

            # channel_posts.py: why Slack refused the channel's posts, and what mends it, in the reader's language.
            data["slack_reason"] = slack_posts.paused_sentence(channel)
        text = render_to_string("mail/email_team_channel_paused.txt", data)
        html_body = render_to_string("mail/email_team_channel_paused.xhtml", data)
        subject = gettext("NewsBlur stopped posting to %(channel)s") % {"channel": channel.name}
    grants._send(profile, subject, text, html_body, "team_channel_paused")


def _skip_reason(channel, event, rule_id):
    if channel is None:
        return NOT_POSTED % "no_channel"
    team = channel.team
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return NOT_POSTED % "team_inactive"
    if channel.kind == TeamChannel.KIND_SLACK and (
        channel.workspace is None or channel.workspace.status != TeamSlackWorkspace.STATUS_WORKING
    ):
        return NOT_POSTED % "slack_revoked"
    if event in POSTED_STORIES:
        if channel.status != TeamChannel.STATUS_ACTIVE:
            return NOT_POSTED % "paused"
        if not TeamNotificationRuleChannel.objects.filter(rule_id=rule_id, channel_id=channel.pk).exists():
            return NOT_POSTED % "unlinked"
    elif event in EVENT_ALERT_TYPES:
        if channel.status != TeamChannel.STATUS_ACTIVE:
            return NOT_POSTED % "paused"
    return None


def _post(channel, event, delivery_id, body):
    """Post body to the channel's address, signed with its secret, and answer the outcome. It never raises, and the
    opened address and secret live in this frame alone."""
    host = _host(channel)
    session = public_session(_adapter())
    try:
        address = channel_secrets.open_sealed(channel.address)
        secret = channel_secrets.open_sealed(channel.secret)
        if not address or not secret:
            logging.error(
                " ***> ~FRTeam channel ~SB%s~SN could not be opened with TEAM_CHANNEL_KEYS" % channel.pk
            )
            capture_message("Team channel %s could not be opened with TEAM_CHANNEL_KEYS" % channel.pk)
            return UNREADABLE
        timestamp = str(int(time.time()))
        headers = {
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "X-NewsBlur-Event": event,
            "webhook-id": delivery_id,
            "webhook-timestamp": timestamp,
            "webhook-signature": signature(secret, delivery_id, timestamp, body),
        }
        response = session.post(
            address,
            data=body,
            headers=headers,
            timeout=(CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS),
            stream=True,
        )
        status = response.status_code
        response.close()
    except (requests.RequestException, SoftTimeLimitExceeded) as e:
        logging.info(
            " ---> ~FRTeam channel ~SB%s~SN at %s unreachable: %s" % (channel.pk, host, type(e).__name__)
        )
        return UNREACHABLE
    except Exception as e:
        logging.error(
            " ***> ~FRTeam channel ~SB%s~SN at %s failed: %s" % (channel.pk, host, type(e).__name__)
        )
        capture_message("Team channel post to %s failed: %s" % (host, type(e).__name__))
        return FAILED
    finally:
        session.close()
    return _outcome(status)


def _outcome(status):
    if 200 <= status < 300:
        return ACCEPTED
    if status == 410:
        return GONE
    if 300 <= status < 400:
        return REDIRECT
    if status == 429 or status >= 500:
        return UNREACHABLE
    return "http_%s" % status


def _record(channel, event, outcome):
    """Write the outcome to the channel's row in one UPDATE, as the module says. Returns whether this UPDATE paused
    the channel."""
    now = datetime.datetime.now()
    post = {"event": event, "outcome": outcome, "date": datetime.datetime.utcnow().strftime(DATE_FORMAT)}
    rows = TeamChannel.objects.filter(pk=channel.pk)
    if event not in POSTED_STORIES or outcome in COUNTS_FOR_NOTHING:
        fields = {"last_post": post}
        if outcome == ACCEPTED:
            fields["last_accepted_date"] = now
        rows.update(**fields)
        return False
    if outcome == ACCEPTED:
        rows.update(last_post=post, last_accepted_date=now, failures=0, failing_since=None)
        return False
    failed = {
        "last_post": post,
        "failures": F("failures") + 1,
        "failing_since": Coalesce(F("failing_since"), Value(now, output_field=models.DateTimeField())),
    }
    with transaction.atomic():
        pausing = rows.filter(status=TeamChannel.STATUS_ACTIVE)
        if outcome not in PAUSE_AT_ONCE:
            pausing = pausing.filter(failing_since__lte=now - PAUSE_AFTER)
        reason = PAUSE_AT_ONCE.get(outcome, TeamChannel.PAUSED_FAILING)
        if pausing.update(status=TeamChannel.STATUS_PAUSED, paused_reason=reason, paused_date=now, **failed):
            _paused(channel, reason)
            return True
        rows.update(**failed)
    return False


def _paused(channel, reason):
    """In the transaction of the UPDATE that paused the channel: its Activity entry, with no actor, and once that
    commits one email to each of the team's owner and managers."""
    team = channel.team
    TeamActivity.log(
        team,
        None,
        CHANNEL_BROKEN,
        channel_id=channel.pk,
        name=channel.name,
        kind=channel.kind,
        reason=reason,
        days=PAUSE_AFTER.days,
    )
    user_ids = list(
        TeamMember.objects.filter(
            team_id=team.pk,
            status=TeamMember.STATUS_ACTIVE,
        )
        .order_by("joined_date")
        .values_list("user_id", flat=True)
    )
    transaction.on_commit(lambda: _queue_paused_emails(channel.pk, user_ids))


def _queue_paused_emails(channel_id, user_ids):
    # channel_posts.py: apps/team/tasks.py imports most of the team's modules, so it is loaded only when needed.
    from apps.team.tasks import EmailTeamChannelPaused

    for user_id in user_ids:
        EmailTeamChannelPaused.delay(channel_id=channel_id, user_id=user_id)


def _queue_test(channel_id, sender_id):
    from apps.notifications.tasks import PostToTeamChannel

    PostToTeamChannel.delay(channel_id=channel_id, event=EVENT_TEST, sender_id=sender_id)


def _queue_retry(kwargs, countdown):
    from apps.notifications.tasks import PostToTeamChannel

    PostToTeamChannel.apply_async(kwargs=kwargs, countdown=countdown)


def _claim(channel_id, story_hash):
    return bool(_redis().set(_claim_key(channel_id, story_hash), "posting", nx=True, ex=CLAIM_SECONDS))


def _claim_key(channel_id, story_hash):
    return "team_channel_post:%s:%s" % (channel_id, story_hash)


def _excerpt(story):
    if story.story_content_z:
        content = zlib.decompress(story.story_content_z).decode("utf-8", "replace")
    else:
        content = story.story_content or ""
    text = " ".join(BeautifulSoup(content, features="lxml").get_text(" ").split()) if content.strip() else ""
    return html.unescape(text)[:EXCERPT_CHARACTERS]


def _host(channel):
    """All that a log line names of a channel's address: the host of its hint."""
    return (channel.address_hint or "?").split(" ")[0]


def _domain():
    return Site.objects.get_current().domain


def _adapter():
    """The transport public_session mounts: None for its own PublicAddressAdapter. A test stands in for the address
    here."""
    return None


def _encoded(payload):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
