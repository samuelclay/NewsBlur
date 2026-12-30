"""Scheduled email digests of team folders to external recipients (and teammates) with logo/layouts,
open/click tracking stats, and RFC 8058 one-click unsubscribe (Step 20: Digests and reports).

Decisions locked in with Sam:
- Direct add of external recipients with instant RFC 8058 one-click unsubscribe footer (no double opt-in friction).
- Open & click tracking ON by default with a per-digest toggle (`track_opens_clicks`).
- 3 layouts: `magazine` (cards with thumbnails), `compact` (headlines list), `executive` (AI summary intro + cards).
- Honors team branding (logo + accent color) and Enterprise-only White Label (strips NewsBlur branding & sets custom
  From display name)."""

import base64
import datetime
import hashlib
import html as html_mod
import re
import urllib.parse

import pytz
from bs4 import BeautifulSoup
from django.contrib.sites.models import Site
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse

from apps.rss_feeds.models import Feed, MStory
from apps.team import branding, quiet_hours
from apps.team.folders import TeamFolderTree
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDigest,
    TeamDigestEvent,
    TeamDigestRecipient,
    TeamDigestSend,
    TeamFeed,
    one_line,
)
from apps.team.team_briefing import run_team_summary_llm, safe_http_url
from utils import log as logging

MAX_DIGESTS_PER_TEAM = 25
MAX_RECIPIENTS_PER_DIGEST = 200
MAX_NAME_LENGTH = 120
MAX_STORIES_MIN = 1
MAX_STORIES_MAX = 50
UNSUB_SALT = "team-digest-unsub"
OPEN_SALT = "team-digest-open"
CLICK_SALT = "team-digest-click"
TRACK_MAX_AGE = 90 * 24 * 60 * 60
EXECUTIVE_SUMMARY_CACHE_TTL = 60 * 60

# 1x1 transparent GIF for email open tracking pixel.
TRANSPARENT_GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

# digests.py: alias kept for callers importing the shared http/https URL guard from this module.
_safe_http_url = safe_http_url


def _domain():
    try:
        return Site.objects.get_current().domain
    except Exception:
        return "newsblur.com"


def _base_url():
    return "https://%s" % _domain()


def unsub_token(recipient_id):
    return signing.dumps({"rid": int(recipient_id)}, salt=UNSUB_SALT)


def open_token(send_id, recipient_id):
    return signing.dumps({"sid": int(send_id), "rid": int(recipient_id)}, salt=OPEN_SALT)


def click_token(send_id, recipient_id, story_hash, url):
    return signing.dumps(
        {"sid": int(send_id), "rid": int(recipient_id), "sh": str(story_hash or "")[:64], "u": url},
        salt=CLICK_SALT,
    )


def _folder_feed_ids(team, folder_id=None):
    tree = TeamFolderTree(team)
    if folder_id:
        if folder_id not in tree.folders:
            return []
        subtree = {folder_id}
        stack = [folder_id]
        while stack:
            cur = stack.pop()
            for child in tree.children.get(cur, ()):
                if child not in subtree:
                    subtree.add(child)
                    stack.append(child)
        return list(
            TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=subtree)
            .values_list("feed_id", flat=True)
            .distinct()
        )
    return list(TeamFeed.objects.filter(team_id=team.pk).values_list("feed_id", flat=True).distinct())


def _plain_excerpt(raw_html, max_chars=240):
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "lxml").get_text(" ", strip=True) if "<" in raw_html else raw_html
    text = " ".join(text.split())
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _site_domain(url):
    safe = safe_http_url(url)
    if not safe:
        return ""
    host = (urllib.parse.urlsplit(safe).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _feed_favicon_fqdn(feed):
    if not feed:
        return ""
    try:
        return feed.favicon_url_fqdn or ""
    except Exception:
        return ""


def _story_thumbnail(story):
    """Return the first validated http(s) URL from `story.image_urls` (extracted by MStory.save with
    feedburner tracking pixels already filtered out)."""
    for u in getattr(story, "image_urls", None) or ():
        safe = safe_http_url(u)
        if safe:
            return safe
    return ""


def collect_digest_stories(digest, since=None, limit=None):
    """Collect recent stories from digest's folder (or all team folders) sorted newest first."""
    feed_ids = _folder_feed_ids(digest.team, digest.team_folder_id)
    if not feed_ids:
        return []
    max_n = max(MAX_STORIES_MIN, min(MAX_STORIES_MAX, int(limit or digest.max_stories or 20)))
    if since is None:
        days = 7 if digest.cadence == TeamDigest.CADENCE_WEEKLY else 1
        since = datetime.datetime.now() - datetime.timedelta(days=days)
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=feed_ids)}
    qs = MStory.objects(story_feed_id__in=feed_ids, story_date__gte=since).order_by("-story_date")[:max_n]
    stories = []
    for story in qs:
        feed = feeds.get(story.story_feed_id)
        title = html_mod.unescape(story.story_title or "").strip() or "Untitled story"
        raw_html = getattr(story, "story_content_str", "") or getattr(story, "story_content", "") or ""
        permalink = safe_http_url(story.story_permalink)
        feed_link = safe_http_url(getattr(feed, "feed_link", "") if feed else "")
        if not feed_link and permalink:
            parts = urllib.parse.urlsplit(permalink)
            feed_link = "%s://%s/" % (parts.scheme, parts.netloc)
        stories.append(
            {
                "story_hash": story.story_hash,
                "feed_id": story.story_feed_id,
                "feed_title": (feed.feed_title if feed else "") or "Feed",
                "feed_link": feed_link,
                "feed_domain": _site_domain(feed_link or permalink),
                "favicon_url": _feed_favicon_fqdn(feed),
                "title": title,
                "permalink": permalink,
                "authors": (getattr(story, "story_author_name", "") or "").strip(),
                "excerpt": _plain_excerpt(raw_html),
                "thumbnail": _story_thumbnail(story),
                "published_at": int(story.story_date.timestamp()) if story.story_date else None,
                "published_label": (
                    story.story_date.strftime("%b %d, %Y").replace(" 0", " ") if story.story_date else ""
                ),
            }
        )
    return stories


def _executive_summary_cache_key(digest, stories):
    if not digest.pk:
        return None
    story_sig = hashlib.sha256(
        ",".join(str(s.get("story_hash") or "") for s in stories[:15]).encode("utf-8")
    ).hexdigest()[:16]
    name_sig = hashlib.sha256((digest.name or "").encode("utf-8")).hexdigest()[:8]
    return "team:digest_exec:%s:%s:%s:%s" % (digest.team_id, digest.pk, name_sig, story_sig)


def _deterministic_executive_summary(stories):
    sources = list(dict.fromkeys(s["feed_title"] for s in stories if s["feed_title"]))[:4]
    source_str = ", ".join(sources) if sources else "your team's feeds"
    return "%d top stories curated from %s, leading with %s." % (
        len(stories),
        source_str,
        stories[0]["title"],
    )


def _generate_executive_summary(digest, stories, preview=True, actor_id=None):
    """Generate a concise executive overview for `executive` layout or `include_ai_summary=True` digests.
    Skips live LLM calls in preview mode (returning any cached summary or the deterministic fallback) so
    preview clicks never incur unmetered LLM spend. Delivery (`preview=False`) shares the AI credits gate,
    provider unpacking, and `LLMCostTracker` billing with `team_briefing.run_team_summary_llm` and caches
    the summary per digest + story set."""
    if not stories:
        return ""
    if digest.layout != TeamDigest.LAYOUT_EXECUTIVE and not digest.include_ai_summary:
        return ""

    cache_key = _executive_summary_cache_key(digest, stories)
    if cache_key:
        cached = cache.get(cache_key)
        if cached:
            return cached

    if preview:
        return _deterministic_executive_summary(stories)

    bullets = "\n".join(
        "- [%s] %s: %s" % (s["feed_title"], s["title"], s["excerpt"][:160]) for s in stories[:15]
    )
    messages = [
        {
            "role": "system",
            "content": (
                "You write crisp 2-3 sentence executive newsletter intros summarizing the key themes from a "
                "list of news stories. Plain text only, no markdown headings."
            ),
        },
        {"role": "user", "content": "Digest: %s\n\nStories:\n%s" % (digest.name, bullets)},
    ]
    text, _, status = run_team_summary_llm(
        digest.team,
        messages,
        feature="team_digest",
        max_tokens=220,
        actor_id=actor_id,
        metadata={"digest_id": digest.pk, "story_count": len(stories)},
    )
    if status == "ok" and text:
        if cache_key:
            cache.set(cache_key, text, EXECUTIVE_SUMMARY_CACHE_TTL)
        return text

    return _deterministic_executive_summary(stories)


def render_digest_email(
    digest,
    stories,
    ai_summary="",
    recipient=None,
    send=None,
):
    """Render responsive light/dark HTML + plain text for a TeamDigest in `magazine`, `compact`, or `executive`
    layout, honoring team branding and Enterprise White Label."""
    brand = branding.effective_branding(digest.team)
    accent = brand["accent_color"]
    team_name = html_mod.escape(brand["team_name"])
    digest_name = html_mod.escape(digest.name)
    logo_html = ""
    if brand["logo_url"]:
        logo_html = (
            '<div style="margin-bottom:12px;">'
            '<img src="%s" alt="%s" style="max-height:44px;max-width:220px;display:block;" />'
            "</div>" % (html_mod.escape(brand["logo_url"]), team_name)
        )

    def link_for(story):
        raw = story["permalink"] or "#"
        if digest.track_opens_clicks and send is not None and recipient is not None and story["permalink"]:
            tok = click_token(send.pk, recipient.pk, story["story_hash"], story["permalink"])
            return "%s%s" % (_base_url(), reverse("team-digests-click", kwargs={"token": tok}))
        return raw

    intro_blocks = []
    if digest.intro_note:
        intro_blocks.append(
            f'<p style="margin:0 0 18px;font-size:15px;line-height:1.58;color:#3d3d3a;">'
            f"{html_mod.escape(digest.intro_note)}</p>"
        )
    if ai_summary:
        intro_blocks.append(
            f'<div class="nb-summary" style="margin:0 0 22px;padding:15px 18px;background:#f6f5f0;'
            f'border-radius:6px;font-size:14.5px;line-height:1.58;color:#282826;">'
            f'<div style="font-size:13px;font-weight:700;color:#1c1c1a;margin-bottom:5px;">'
            f"Executive Summary</div>{html_mod.escape(ai_summary)}</div>"
        )

    story_blocks = []
    plain_lines = [digest.name, "=" * len(digest.name), ""]
    if digest.intro_note:
        plain_lines.extend([digest.intro_note, ""])
    if ai_summary:
        plain_lines.extend(["Executive Summary:", ai_summary, ""])

    for story in stories:
        href = html_mod.escape(link_for(story))
        orig_href = html_mod.escape(story["permalink"]) if story["permalink"] else href
        title_esc = html_mod.escape(story["title"])
        feed_title_esc = html_mod.escape(story["feed_title"])
        fav_img = (
            f'<img src="{html_mod.escape(story["favicon_url"])}" width="15" height="15" alt="" '
            f'style="width:15px;height:15px;border-radius:2px;vertical-align:-2px;margin-right:6px;" />'
            if story.get("favicon_url")
            else ""
        )
        site_span = (
            f'<a href="{html_mod.escape(story["feed_link"])}" style="color:#1c1c1a;font-weight:600;text-decoration:none;">'
            f"{fav_img}{feed_title_esc}</a>"
            if story.get("feed_link")
            else f'<span style="color:#1c1c1a;font-weight:600;">{fav_img}{feed_title_esc}</span>'
        )
        tail_parts = []
        if story["authors"] and story["authors"].lower() != story["feed_title"].lower():
            tail_parts.append(html_mod.escape(story["authors"]))
        if story["published_label"]:
            tail_parts.append(html_mod.escape(story["published_label"]))
        if story.get("feed_domain"):
            tail_parts.append(html_mod.escape(story["feed_domain"]))
        tail_html = (" · " + " · ".join(tail_parts)) if tail_parts else ""
        orig_link = (
            f' · <a href="{orig_href}" style="color:{accent};font-weight:600;text-decoration:none;">Original ↗</a>'
            if story["permalink"]
            else ""
        )
        byline_html = (
            f'<div style="font-size:12.5px;line-height:1.45;color:#76746c;margin-top:8px;">'
            f"{site_span}{tail_html}{orig_link}</div>"
        )

        plain_lines.append("- %s (%s)" % (story["title"], story["feed_title"]))
        if story["permalink"]:
            plain_lines.append("  %s" % story["permalink"])

        if digest.layout == TeamDigest.LAYOUT_COMPACT:
            story_blocks.append(
                f'<div class="nb-row" style="padding:13px 0;border-bottom:1px solid #ecebe6;">'
                f'<a href="{href}" style="font-size:15.5px;font-weight:600;color:#1c1c1a;'
                f'text-decoration:none;line-height:1.35;">{title_esc}</a>'
                f"{byline_html}</div>"
            )
        else:
            excerpt_html = (
                f'<p style="margin:6px 0 0;font-size:14px;line-height:1.55;color:#4e4d48;">'
                f'{html_mod.escape(story["excerpt"])}</p>'
                if story["excerpt"]
                else ""
            )
            content_col = (
                f'<a href="{href}" style="font-size:17px;font-weight:700;color:#1c1c1a;'
                f'text-decoration:none;line-height:1.32;display:block;">{title_esc}</a>'
                f"{excerpt_html}{byline_html}"
            )
            if story["thumbnail"]:
                thumb_cell = (
                    f'<td width="148" valign="top" style="padding-left:18px;">'
                    f'<a href="{href}" style="display:block;">'
                    f'<img src="{html_mod.escape(story["thumbnail"])}" width="148" alt="" '
                    f'style="width:148px;height:102px;object-fit:cover;border-radius:6px;display:block;" />'
                    f"</a></td>"
                )
                story_blocks.append(
                    f'<div class="nb-row" style="padding:18px 0;border-bottom:1px solid #ecebe6;">'
                    f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">'
                    f'<tr><td valign="top">{content_col}</td>{thumb_cell}</tr>'
                    f"</table></div>"
                )
            else:
                story_blocks.append(
                    f'<div class="nb-row" style="padding:18px 0;border-bottom:1px solid #ecebe6;">'
                    f"{content_col}</div>"
                )

    if not stories:
        story_blocks.append(
            '<p style="color:#76746c;font-size:14px;padding:16px 0;">No new stories matched this digest window.</p>'
        )

    unsub_url = ""
    if recipient is not None:
        unsub_url = "%s%s" % (
            _base_url(),
            reverse("team-digests-unsubscribe", kwargs={"token": unsub_token(recipient.pk)}),
        )
    pixel_html = ""
    if digest.track_opens_clicks and send is not None and recipient is not None:
        pixel_url = "%s%s" % (
            _base_url(),
            reverse("team-digests-open", kwargs={"token": open_token(send.pk, recipient.pk)}),
        )
        pixel_html = (
            '<img src="%s" width="1" height="1" alt="" style="display:none;border:0;" />'
            % html_mod.escape(pixel_url)
        )

    footer_parts = ["Sent for %s" % team_name]
    if brand["show_newsblur_branding"]:
        footer_parts.append(
            'Powered by <a href="%s" style="color:%s;">NewsBlur</a>' % (html_mod.escape(_base_url()), accent)
        )
    if unsub_url:
        footer_parts.append(
            '<a href="%s" style="color:#76746c;">Unsubscribe</a>' % html_mod.escape(unsub_url)
        )
        plain_lines.extend(["", "Unsubscribe: %s" % unsub_url])
    if brand["show_newsblur_branding"]:
        plain_lines.append("Powered by NewsBlur (%s)" % _base_url())

    count_text = "%d %s" % (len(stories), "story" if len(stories) == 1 else "stories")
    header_sub = "%s · %s" % (team_name, count_text)

    html_body = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<meta name='color-scheme' content='light dark'>"
        "<style>"
        "@media (prefers-color-scheme: dark) {"
        "  body { background:#151618 !important; color:#eceee9 !important; }"
        "  .nb-sheet { background:#1c1d20 !important; }"
        "  .nb-summary { background:#25272b !important; color:#d8dad6 !important; }"
        "  .nb-row { border-color:#2e3136 !important; }"
        "  .nb-sheet h1, .nb-sheet a { color:#eceee9 !important; }"
        "}"
        "</style></head>"
        "<body style='margin:0;padding:28px 14px;background:#f7f6f2;font-family:-apple-system,BlinkMacSystemFont,"
        "Helvetica Neue,Segoe UI,Roboto,Arial,sans-serif;color:#1c1c1a;'>"
        "<div class='nb-sheet' style='max-width:640px;margin:0 auto;background:#ffffff;border-radius:8px;"
        "padding:30px 32px 24px;'>"
        f"{logo_html}"
        f"<h1 style='margin:0;font-size:24px;line-height:1.22;letter-spacing:-0.02em;color:#1c1c1a;'>{digest_name}</h1>"
        f"<div style='margin:6px 0 20px;padding-bottom:14px;border-bottom:1px solid #deddd7;"
        f"font-size:13px;color:#76746c;'>{header_sub}</div>"
        f"{''.join(intro_blocks)}"
        f"{''.join(story_blocks)}"
        f"<div style='margin-top:22px;font-size:12px;color:#76746c;'>"
        f"{' · '.join(footer_parts)}"
        f"</div></div>{pixel_html}</body></html>"
    )
    return html_body, "\n".join(plain_lines), unsub_url


def send_digest_now(digest, now=None, stories=None):
    """Render and deliver one issue of `digest` to all subscribed recipients. Atomically claims
    `last_sent_date` before the loop so overlapping sweeps or per-recipient SMTP errors never resend
    to earlier recipients. Returns `TeamDigestSend`, or `None` if another worker claimed this send."""
    now = now or datetime.datetime.utcnow()
    old_last_sent = digest.last_sent_date
    claimed = TeamDigest.objects.filter(pk=digest.pk, last_sent_date=old_last_sent).update(last_sent_date=now)
    if not claimed:
        return None
    digest.last_sent_date = now

    if stories is None:
        stories = collect_digest_stories(digest)
    recipients = list(digest.recipients.filter(unsubscribed=False).order_by("pk"))
    ai_summary = _generate_executive_summary(digest, stories, preview=False)
    brand = branding.effective_branding(digest.team)
    subject = one_line("%s — %s" % (digest.name, now.strftime("%b %d, %Y")))

    send = TeamDigestSend.objects.create(
        digest=digest,
        team=digest.team,
        subject=subject,
        story_count=len(stories),
        recipient_count=len(recipients),
        sent_date=now,
        ai_summary=ai_summary,
        story_hashes=[s["story_hash"] for s in stories],
    )
    delivered = 0
    for recipient in recipients:
        try:
            html_body, plain_body, unsub_url = render_digest_email(
                digest, stories, ai_summary=ai_summary, recipient=recipient, send=send
            )
            headers = {}
            if unsub_url:
                headers["List-Unsubscribe"] = "<%s>" % unsub_url
                headers["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
            msg = EmailMultiAlternatives(
                subject=subject,
                body=plain_body,
                from_email=brand["from_email"],
                to=[recipient.email],
                headers=headers,
            )
            msg.attach_alternative(html_body, "text/html")
            msg.send(fail_silently=False)
            delivered += 1
        except Exception as exc:
            logging.error(
                " ---> Failed sending team digest %s (team %s) to recipient %s: %s"
                % (digest.pk, digest.team_id, recipient.pk, exc)
            )

    if delivered != send.recipient_count:
        TeamDigestSend.objects.filter(pk=send.pk).update(recipient_count=delivered)
        send.recipient_count = delivered
    return send


def is_digest_due(digest, now_utc=None):
    """Whether `digest` is due to send in its configured timezone/cadence/hour and hasn't sent today."""
    if not digest.enabled:
        return False
    tz = quiet_hours.parse_timezone(digest.timezone) or pytz.UTC
    now_utc = now_utc or datetime.datetime.utcnow().replace(tzinfo=pytz.UTC)
    if now_utc.tzinfo is None:
        now_utc = pytz.UTC.localize(now_utc)
    local_now = now_utc.astimezone(tz)
    if local_now.hour != int(digest.send_hour):
        return False
    weekday = local_now.weekday()
    if digest.cadence == TeamDigest.CADENCE_WEEKDAYS and weekday >= 5:
        return False
    if digest.cadence == TeamDigest.CADENCE_WEEKLY and weekday != int(digest.send_day):
        return False
    if digest.last_sent_date:
        last_utc = digest.last_sent_date
        if last_utc.tzinfo is None:
            last_utc = pytz.UTC.localize(last_utc)
        if last_utc.astimezone(tz).date() == local_now.date():
            return False
    return True


def due_digests_sweep(now_utc=None):
    """Celery beat sweep: deliver all due TeamDigests on active teams."""
    if now_utc is None:
        send_now = datetime.datetime.utcnow()
    elif now_utc.tzinfo is not None:
        send_now = now_utc.astimezone(pytz.UTC).replace(tzinfo=None)
    else:
        send_now = now_utc
    sent = 0
    qs = TeamDigest.objects.select_related("team", "team_folder").filter(
        enabled=True, team__status=Team.STATUS_ACTIVE, team__owner__isnull=False
    )
    for digest in qs.iterator():
        try:
            if not is_digest_due(digest, now_utc=now_utc):
                continue
            if not digest.recipients.filter(unsubscribed=False).exists():
                continue
            send = send_digest_now(digest, now=send_now)
            if send is not None:
                sent += 1
        except Exception as exc:
            logging.error(
                " ---> Failed processing due team digest %s (team %s): %s" % (digest.pk, digest.team_id, exc)
            )
    return sent


def record_open_by_token(token):
    """Record a digest open event from a signed pixel token. Always silent on invalid tokens."""
    try:
        data = signing.loads(token, salt=OPEN_SALT, max_age=TRACK_MAX_AGE)
    except signing.BadSignature:
        return False
    sid = data.get("sid")
    rid = data.get("rid")
    if not sid or not rid:
        return False
    send = TeamDigestSend.objects.filter(pk=sid).first()
    recipient = TeamDigestRecipient.objects.filter(pk=rid, digest_id=send.digest_id).first() if send else None
    if not send or not recipient:
        return False
    TeamDigestEvent.objects.create(send=send, recipient=recipient, kind=TeamDigestEvent.KIND_OPEN)
    return True


def record_click_by_token(token):
    """Record a digest click event from a signed token and return the validated redirect URL or None."""
    try:
        data = signing.loads(token, salt=CLICK_SALT, max_age=TRACK_MAX_AGE)
    except signing.BadSignature:
        return None
    target = safe_http_url(data.get("u"))
    if not target:
        return None
    sid = data.get("sid")
    rid = data.get("rid")
    send = TeamDigestSend.objects.filter(pk=sid).first()
    recipient = TeamDigestRecipient.objects.filter(pk=rid, digest_id=send.digest_id).first() if send else None
    if send and recipient:
        TeamDigestEvent.objects.create(
            send=send,
            recipient=recipient,
            kind=TeamDigestEvent.KIND_CLICK,
            story_hash=str(data.get("sh") or "")[:64],
            target_url=target,
        )
    return target


def lookup_unsubscribe_token(token):
    """Validate a digest unsubscribe token without modifying the recipient row. Returns (digest_name, ok).
    Unsubscribe tokens do not expire so links in older digests continue working."""
    try:
        data = signing.loads(token, salt=UNSUB_SALT)
    except signing.BadSignature:
        return "", False
    rid = data.get("rid")
    recipient = TeamDigestRecipient.objects.select_related("digest").filter(pk=rid).first()
    if not recipient:
        return "", False
    return recipient.digest.name, True


def unsubscribe_by_token(token):
    """RFC 8058 one-click unsubscribe for one digest recipient. Returns (digest_name, ok).
    Tokens never expire so recipients can always unsubscribe from older digest emails."""
    try:
        data = signing.loads(token, salt=UNSUB_SALT)
    except signing.BadSignature:
        return "", False
    rid = data.get("rid")
    recipient = TeamDigestRecipient.objects.select_related("digest").filter(pk=rid).first()
    if not recipient:
        return "", False
    if not recipient.unsubscribed:
        recipient.unsubscribed = True
        recipient.unsubscribed_date = datetime.datetime.now()
        recipient.save(update_fields=["unsubscribed", "unsubscribed_date"])
    return recipient.digest.name, True


def serialize_digest(digest, tree=None):
    folder_title = None
    if digest.team_folder_id and tree and digest.team_folder_id in tree.folders:
        path = tree.path(digest.team_folder_id)
        folder_title = path[-1] if path else None
    recipients = [
        {
            "id": r.pk,
            "email": r.email,
            "name": r.name,
            "unsubscribed": bool(r.unsubscribed),
        }
        for r in digest.recipients.all().order_by("pk")
    ]
    active_count = sum(1 for r in recipients if not r["unsubscribed"])
    last_send = digest.sends.order_by("-sent_date").first()
    return {
        "id": digest.pk,
        "name": digest.name,
        "folder_id": digest.team_folder_id,
        "folder_title": folder_title,
        "layout": digest.layout,
        "cadence": digest.cadence,
        "send_day": int(digest.send_day),
        "send_hour": int(digest.send_hour),
        "timezone": digest.timezone,
        "max_stories": int(digest.max_stories),
        "intro_note": digest.intro_note,
        "include_ai_summary": bool(digest.include_ai_summary),
        "track_opens_clicks": bool(digest.track_opens_clicks),
        "enabled": bool(digest.enabled),
        "recipients": recipients,
        "active_recipient_count": active_count,
        "last_sent_at": int(digest.last_sent_date.timestamp()) if digest.last_sent_date else None,
        "last_send_id": last_send.pk if last_send else None,
        "send_count": digest.sends.count(),
    }


def list_digests(member):
    tree = TeamFolderTree(member.team)
    qs = TeamDigest.objects.filter(team_id=member.team_id).prefetch_related("recipients").order_by("pk")
    return [serialize_digest(d, tree=tree) for d in qs]


def _parse_recipients(raw_recipients):
    """Parse recipients from a list of dicts/emails or comma/newline-separated string."""
    parsed = []
    seen = set()
    items = raw_recipients
    if isinstance(raw_recipients, str):
        items = [part.strip() for part in re.split(r"[,;\n]+", raw_recipients) if part.strip()]
    for item in items or ():
        if isinstance(item, dict):
            email = (item.get("email") or "").strip().lower()
            name = " ".join((item.get("name") or "").split())[:MAX_NAME_LENGTH]
        else:
            raw = str(item or "").strip()
            # Support "Name <email@example.com>" or plain email
            match = re.match(r"^(.*)<([^>]+)>$", raw)
            if match:
                name = " ".join(match.group(1).split()).strip('"')[:MAX_NAME_LENGTH]
                email = match.group(2).strip().lower()
            else:
                name = ""
                email = raw.lower()
        if not email:
            continue
        try:
            validate_email(email)
        except ValidationError:
            return None, "invalid_email"
        if email not in seen:
            seen.add(email)
            parsed.append((email, name))
    if len(parsed) > MAX_RECIPIENTS_PER_DIGEST:
        return None, "too_many_recipients"
    return parsed, None


def save_digest(member, payload, digest_id=None):
    """Create or update a TeamDigest and its recipients (flat-team: any active teammate)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())
    if not name or len(name) > MAX_NAME_LENGTH:
        return None, "invalid_digest"
    layout = (payload.get("layout") or TeamDigest.LAYOUT_MAGAZINE).strip().lower()
    if layout not in dict(TeamDigest.LAYOUT_CHOICES):
        return None, "invalid_digest"
    cadence = (payload.get("cadence") or TeamDigest.CADENCE_WEEKLY).strip().lower()
    if cadence not in dict(TeamDigest.CADENCE_CHOICES):
        return None, "invalid_digest"
    try:
        send_day = int(payload.get("send_day", 0) or 0)
        send_hour = int(payload.get("send_hour", 8) or 0)
        max_stories = int(payload.get("max_stories", 20) or 20)
    except (TypeError, ValueError):
        return None, "invalid_digest"
    if not (
        0 <= send_day <= 6 and 0 <= send_hour <= 23 and MAX_STORIES_MIN <= max_stories <= MAX_STORIES_MAX
    ):
        return None, "invalid_digest"
    tz_name = (payload.get("timezone") or "UTC").strip()
    if quiet_hours.parse_timezone(tz_name) is None:
        return None, "invalid_timezone"

    recipients_list = None
    if "recipients" in payload and payload["recipients"] is not None:
        recipients_list, err = _parse_recipients(payload["recipients"])
        if err:
            return None, err

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        folder_id = payload.get("folder_id")
        if folder_id in ("", None):
            folder_id = None
        else:
            try:
                folder_id = int(folder_id)
            except (TypeError, ValueError):
                return None, "not_found"
            if folder_id not in tree.folders:
                return None, "not_found"

        if digest_id:
            digest = TeamDigest.objects.filter(team_id=team.pk, pk=digest_id).first()
            if not digest:
                return None, "not_found"
            action = "digest_changed"
        else:
            if TeamDigest.objects.filter(team_id=team.pk).count() >= MAX_DIGESTS_PER_TEAM:
                return None, "too_many_digests"
            digest = TeamDigest(team=team, created_by=member.user)
            action = "digest_created"

        digest.name = name
        digest.team_folder_id = folder_id
        digest.layout = layout
        digest.cadence = cadence
        digest.send_day = send_day
        digest.send_hour = send_hour
        digest.timezone = tz_name
        digest.max_stories = max_stories
        digest.intro_note = (payload.get("intro_note") or "").strip()[:2000]
        digest.include_ai_summary = bool(payload.get("include_ai_summary")) or (
            layout == TeamDigest.LAYOUT_EXECUTIVE
        )
        digest.track_opens_clicks = bool(payload.get("track_opens_clicks", True))
        digest.enabled = bool(payload.get("enabled", True))
        digest.updated_by = member.user
        digest.save()

        if recipients_list is not None:
            existing = {r.email: r for r in digest.recipients.all()}
            keep_emails = set()
            for email, r_name in recipients_list:
                keep_emails.add(email)
                if email in existing:
                    if existing[email].name != r_name:
                        existing[email].name = r_name
                        existing[email].save(update_fields=["name"])
                else:
                    TeamDigestRecipient.objects.create(digest=digest, email=email, name=r_name)
            removed = [r.pk for em, r in existing.items() if em not in keep_emails]
            if removed:
                TeamDigestRecipient.objects.filter(pk__in=removed).delete()

        TeamActivity.log(team, member.user, action, digest_id=digest.pk, name=digest.name)

    return serialize_digest(digest, tree=tree), None


def delete_digest(member, digest_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        digest = TeamDigest.objects.filter(team_id=team.pk, pk=digest_id).first()
        if not digest:
            return "not_found"
        name = digest.name
        digest.delete()
        TeamActivity.log(team, member.user, "digest_deleted", digest_id=digest_id, name=name)
    return None


def digest_stats(member, digest_id):
    """Return send history and per-recipient open/click stats for one TeamDigest."""
    digest = TeamDigest.objects.filter(team_id=member.team_id, pk=digest_id).first()
    if not digest:
        return None, "not_found"
    sends = list(digest.sends.order_by("-sent_date")[:20])
    send_ids = [s.pk for s in sends]
    recipients = list(digest.recipients.order_by("pk"))

    events = list(
        TeamDigestEvent.objects.filter(send_id__in=send_ids).values("send_id", "recipient_id", "kind")
    )
    by_send = {}
    by_recipient = {}
    for ev in events:
        sid = ev["send_id"]
        rid = ev["recipient_id"]
        kind = ev["kind"]
        s_bucket = by_send.setdefault(sid, {"opens": 0, "clicks": 0, "open_rids": set(), "click_rids": set()})
        r_bucket = by_recipient.setdefault(rid, {"opens": 0, "clicks": 0})
        if kind == TeamDigestEvent.KIND_OPEN:
            s_bucket["opens"] += 1
            s_bucket["open_rids"].add(rid)
            r_bucket["opens"] += 1
        elif kind == TeamDigestEvent.KIND_CLICK:
            s_bucket["clicks"] += 1
            s_bucket["click_rids"].add(rid)
            r_bucket["clicks"] += 1

    send_rows = []
    for s in sends:
        b = by_send.get(s.pk, {})
        unique_opens = len(b.get("open_rids", ()))
        unique_clicks = len(b.get("click_rids", ()))
        denom = max(1, s.recipient_count)
        send_rows.append(
            {
                "id": s.pk,
                "subject": s.subject,
                "sent_at": int(s.sent_date.timestamp()) if s.sent_date else None,
                "story_count": s.story_count,
                "recipient_count": s.recipient_count,
                "opens": b.get("opens", 0),
                "unique_opens": unique_opens,
                "open_rate": round(100.0 * unique_opens / denom, 1) if s.recipient_count else 0.0,
                "clicks": b.get("clicks", 0),
                "unique_clicks": unique_clicks,
                "click_rate": round(100.0 * unique_clicks / denom, 1) if s.recipient_count else 0.0,
            }
        )

    recipient_rows = []
    for r in recipients:
        b = by_recipient.get(r.pk, {})
        recipient_rows.append(
            {
                "id": r.pk,
                "email": r.email,
                "name": r.name,
                "unsubscribed": bool(r.unsubscribed),
                "opens": b.get("opens", 0),
                "clicks": b.get("clicks", 0),
            }
        )

    return {
        "digest_id": digest.pk,
        "name": digest.name,
        "track_opens_clicks": bool(digest.track_opens_clicks),
        "sends": send_rows,
        "recipients": recipient_rows,
    }, None
