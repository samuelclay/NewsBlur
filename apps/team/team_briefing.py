"""AI-written daily team briefing across team folders (Step 20: Digests and reports).

Decisions locked in with Sam:
- One shared daily AI team briefing across chosen (or all) team folders, leveraging NewsBlur's briefing / LLM
  infrastructure and billed to the team's shared AI credit pool (owner's `Profile.credits_profile`).
- Readable in-app (list + detail endpoints) and optionally emailed to active teammates.
- Flat-team principle: any active teammate can configure settings and generate/read the team briefing."""

import datetime
import html as html_mod
import urllib.parse

import bleach
import pytz
from bs4 import BeautifulSoup
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.mail import EmailMultiAlternatives
from django.db import transaction

from apps.analyzer import ai_credits
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed, MStory
from apps.team import branding, quiet_hours
from apps.team.folders import TeamFolderTree
from apps.team.models import Team, TeamActivity, TeamBriefing, TeamFeed, TeamMember, one_line
from utils import log as logging
from utils.llm_costs import LLMCostTracker

DEFAULT_BRIEFING_HOUR = 7
MAX_STORIES_PER_FOLDER = 8
MAX_TOTAL_STORIES = 30
DEFAULT_BRIEFING_MODEL = "claude-haiku-4-5"
BRIEFING_ALLOWED_TAGS = ["p", "h3", "ul", "li", "strong", "a"]


def safe_http_url(url):
    """Return `url` only when it is a well-formed http/https URL with a hostname, else empty string.
    Shared across team_briefing.py, digests.py, and publishing.py so javascript: and other non-http
    schemes can never reach rendered HTML."""
    text = (url or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    return text


def _allowed_briefing_link_attr(tag, name, value):
    return name == "href" and bool(safe_http_url(value))


def sanitize_briefing_html(raw_html):
    """Allowlist-sanitize LLM-produced briefing HTML to p, h3, ul, li, strong, and http(s) a[href]."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for tag in soup(["script", "style"]):
        tag.decompose()
    return bleach.clean(
        str(soup),
        tags=BRIEFING_ALLOWED_TAGS,
        attributes={"a": _allowed_briefing_link_attr},
        protocols=["http", "https"],
        strip=True,
    ).strip()


def run_team_summary_llm(team, messages, feature, max_tokens=700, actor_id=None, metadata=None):
    """Call NewsBlur's configured LLM provider for a team summary, gated on the owner's shared AI
    credits (`credits_profile`) and recorded via `LLMCostTracker` with real provider token counts.
    Shared by team_briefing.py and digests.py. Returns `(text, model_id, status)` where `status` is
    one of `ok`, `paused`, `unconfigured`, `error`, or `empty`."""
    owner_profile = Profile.objects.filter(user_id=team.owner_id).first() if team.owner_id else None
    credits_profile = owner_profile.credits_profile if owner_profile else None
    if credits_profile and not ai_credits.can_run(credits_profile):
        return "", "fallback-paused", "paused"

    from apps.ask_ai.providers import LLM_EXCEPTIONS, get_provider
    from apps.briefing.summary import _generate_with_retries

    if getattr(settings, "ANTHROPIC_API_KEY", None):
        provider, model_id, _ = get_provider("anthropic")
        provider_name = "anthropic"
    elif getattr(settings, "OPENAI_API_KEY", None):
        provider, model_id, _ = get_provider("openai")
        provider_name = "openai"
    else:
        return "", "fallback", "unconfigured"

    billing_user_id = credits_profile.user_id if credits_profile else team.owner_id
    try:
        result = _generate_with_retries(
            provider,
            messages,
            model_id,
            max_tokens=max_tokens,
            thinking_config=None,
            user_id=billing_user_id,
        )
    except LLM_EXCEPTIONS as exc:
        logging.error(
            " ---> Team LLM summary (%s) failed for team %s (%s): %s" % (feature, team.pk, provider_name, exc)
        )
        return "", "fallback", "error"

    if isinstance(result, dict):
        text = (result.get("text") or "").strip()
        in_tok = int(result.get("input_tokens") or getattr(provider, "_last_input_tokens", 0) or 0)
        out_tok = int(result.get("output_tokens") or getattr(provider, "_last_output_tokens", 0) or 0)
    else:
        text = str(result or "").strip()
        in_tok = int(getattr(provider, "_last_input_tokens", 0) or 0)
        out_tok = int(getattr(provider, "_last_output_tokens", 0) or 0)

    usage_meta = {"team_id": team.pk, "actor_id": actor_id}
    if metadata:
        usage_meta.update(metadata)
    LLMCostTracker.record_usage(
        provider=provider_name,
        model=model_id,
        feature=feature,
        input_tokens=in_tok,
        output_tokens=out_tok,
        user_id=billing_user_id,
        metadata=usage_meta,
    )
    if text:
        return text, model_id, "ok"
    return "", "fallback", "empty"


def get_briefing_settings(member):
    team = member.team
    return {
        "enabled": bool(team.briefing_enabled),
        "folder_ids": [int(f) for f in (team.briefing_folder_ids or []) if str(f).isdigit()],
        "hour": int(team.briefing_hour) if team.briefing_hour is not None else DEFAULT_BRIEFING_HOUR,
        "timezone": team.briefing_timezone or "UTC",
        "email_teammates": bool(team.briefing_email_teammates),
        "can_edit": team.status == Team.STATUS_ACTIVE,
    }


def save_briefing_settings(member, payload):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    try:
        hour = int(payload.get("hour", DEFAULT_BRIEFING_HOUR))
    except (TypeError, ValueError):
        return None, "invalid_briefing_settings"
    if not (0 <= hour <= 23):
        return None, "invalid_briefing_settings"
    tz_name = (payload.get("timezone") or "UTC").strip()
    if quiet_hours.parse_timezone(tz_name) is None:
        return None, "invalid_timezone"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        raw_folders = payload.get("folder_ids")
        folder_ids = []
        if raw_folders is not None:
            for fid in raw_folders:
                if str(fid).isdigit() and int(fid) in tree.folders:
                    folder_ids.append(int(fid))
            folder_ids = sorted(set(folder_ids))

        team.briefing_enabled = bool(payload.get("enabled", True))
        team.briefing_folder_ids = folder_ids
        team.briefing_hour = hour
        team.briefing_timezone = tz_name
        team.briefing_email_teammates = bool(payload.get("email_teammates", False))
        team.save(
            update_fields=[
                "briefing_enabled",
                "briefing_folder_ids",
                "briefing_hour",
                "briefing_timezone",
                "briefing_email_teammates",
            ]
        )
        TeamActivity.log(
            team,
            member.user,
            "briefing_settings_changed",
            enabled=team.briefing_enabled,
            folder_count=len(folder_ids),
        )
    member.team = team
    return get_briefing_settings(member), None


def _collect_folder_stories(team, folder_ids=None, since=None):
    tree = TeamFolderTree(team)
    if since is None:
        since = datetime.datetime.now() - datetime.timedelta(hours=24)

    target_fids = [int(f) for f in (folder_ids or []) if int(f) in tree.folders]
    if not target_fids:
        target_fids = sorted(tree.folders.keys())

    folder_feeds = {}
    for feed_id, fid in TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=target_fids).values_list(
        "feed_id", "team_folder_id"
    ):
        folder_feeds.setdefault(fid, set()).add(feed_id)

    all_feed_ids = sorted({fid for fset in folder_feeds.values() for fid in fset})
    if not all_feed_ids:
        return [], target_fids

    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=all_feed_ids)}
    recent = list(
        MStory.objects(story_feed_id__in=all_feed_ids, story_date__gte=since).order_by("-story_date")[
            : MAX_TOTAL_STORIES * 2
        ]
    )
    by_feed = {}
    for story in recent:
        by_feed.setdefault(story.story_feed_id, []).append(story)

    sections = []
    seen_hashes = set()
    for fid in target_fids:
        f_feed_ids = folder_feeds.get(fid)
        if not f_feed_ids:
            continue
        items = []
        for feed_id in f_feed_ids:
            for st in by_feed.get(feed_id, ()):
                if st.story_hash in seen_hashes:
                    continue
                seen_hashes.add(st.story_hash)
                feed = feeds.get(st.story_feed_id)
                raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
                excerpt = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
                items.append(
                    {
                        "story_hash": st.story_hash,
                        "feed_id": st.story_feed_id,
                        "feed_title": (feed.feed_title if feed else "") or "Feed",
                        "title": html_mod.unescape(st.story_title or "").strip() or "Untitled story",
                        "permalink": safe_http_url(st.story_permalink),
                        "excerpt": " ".join(excerpt.split())[:220],
                        "published_at": int(st.story_date.timestamp()) if st.story_date else None,
                    }
                )
        items.sort(key=lambda s: s["published_at"] or 0, reverse=True)
        if items:
            path = tree.path(fid)
            sections.append(
                {
                    "folder_id": fid,
                    "folder_title": path[-1] if path else team.name,
                    "stories": items[:MAX_STORIES_PER_FOLDER],
                }
            )
    return sections, target_fids


def _summarize_with_llm(team, sections, actor_id=None):
    """Call NewsBlur's LLM provider to write the team briefing summary and charge the team's shared AI credits."""
    total_stories = sum(len(sec["stories"]) for sec in sections)
    if total_stories == 0:
        return "<p>No new team stories arrived in the past 24 hours.</p>", ""

    prompt_parts = []
    for sec in sections:
        lines = "\n".join(
            "- [%s] %s: %s" % (s["feed_title"], s["title"], s["excerpt"][:150]) for s in sec["stories"]
        )
        prompt_parts.append("Folder: %s\n%s" % (sec["folder_title"], lines))
    messages = [
        {
            "role": "system",
            "content": (
                "You write a concise daily team news briefing in clean HTML (<p>, <h3>, <ul>, <li>, <strong>). "
                "Lead with a 2-sentence overview, then highlight key developments per folder. Keep it crisp."
            ),
        },
        {"role": "user", "content": "Team: %s\n\n%s" % (team.name, "\n\n".join(prompt_parts))},
    ]
    text, model_id, status = run_team_summary_llm(
        team,
        messages,
        feature="team_briefing",
        max_tokens=700,
        actor_id=actor_id,
        metadata={"story_count": total_stories},
    )
    if status == "paused":
        return _deterministic_briefing_html(team, sections), "fallback-paused"
    if status == "ok" and text:
        cleaned = sanitize_briefing_html(text)
        if cleaned:
            return cleaned, model_id

    return _deterministic_briefing_html(team, sections), "fallback"


def _deterministic_briefing_html(team, sections):
    total = sum(len(sec["stories"]) for sec in sections)
    parts = [
        "<p><strong>%s Daily Briefing:</strong> %d new stories across %d team folder%s.</p>"
        % (html_mod.escape(team.name), total, len(sections), "" if len(sections) == 1 else "s")
    ]
    for sec in sections:
        parts.append("<h3>%s</h3><ul>" % html_mod.escape(sec["folder_title"]))
        for s in sec["stories"][:5]:
            title_esc = html_mod.escape(s["title"])
            feed_esc = html_mod.escape(s["feed_title"])
            permalink = safe_http_url(s.get("permalink"))
            if permalink:
                parts.append(
                    '<li><a href="%s" target="_blank" rel="noopener">%s</a> <span>(%s)</span></li>'
                    % (html_mod.escape(permalink), title_esc, feed_esc)
                )
            else:
                parts.append("<li>%s <span>(%s)</span></li>" % (title_esc, feed_esc))
        parts.append("</ul>")
    return "".join(parts)


def _email_briefing_to_teammates(team, briefing):
    brand = branding.effective_branding(team)
    accent = brand["accent_color"]
    recipients = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user")
        .values_list("user__email", flat=True)
    )
    emails = [e for e in recipients if e]
    if not emails:
        return 0
    try:
        domain = Site.objects.get_current().domain
    except Exception:
        domain = "newsblur.com"
    footer = "Sent for %s" % html_mod.escape(team.name)
    if brand["show_newsblur_branding"]:
        footer += ' · Powered by <a href="https://%s" style="color:%s;">NewsBlur</a>' % (domain, accent)
    html_body = (
        "<!DOCTYPE html><html><body style='font-family:-apple-system,Helvetica,Arial,sans-serif;"
        "padding:24px;background:#f4f5f3;color:#1b1d1c;'>"
        "<div style='max-width:620px;margin:0 auto;background:#fff;border-radius:10px;padding:24px;"
        "border-top:5px solid %s;'>"
        "<h1 style='margin:0 0 12px;font-size:20px;'>%s</h1>"
        "%s"
        "<div style='margin-top:20px;padding-top:12px;border-top:1px solid #e6e7e4;font-size:12px;color:#6c706b;'>%s</div>"
        "</div></body></html>" % (accent, html_mod.escape(briefing.title), briefing.summary_html, footer)
    )
    plain = BeautifulSoup(briefing.summary_html, "lxml").get_text("\n", strip=True)
    subject = one_line(briefing.title)
    for addr in emails:
        msg = EmailMultiAlternatives(
            subject=subject,
            body=plain,
            from_email=brand["from_email"],
            to=[addr],
        )
        msg.attach_alternative(html_body, "text/html")
        msg.send(fail_silently=True)
    return len(emails)


def generate_team_briefing(team, actor_id=None, briefing_date=None, send_email=None):
    """Generate (or regenerate) today's shared TeamBriefing for `team`."""
    if not team or team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    tz = quiet_hours.parse_timezone(team.briefing_timezone or "UTC") or pytz.UTC
    now_local = datetime.datetime.utcnow().replace(tzinfo=pytz.UTC).astimezone(tz)
    target_date = briefing_date or now_local.date()

    sections, folder_ids = _collect_folder_stories(team, folder_ids=team.briefing_folder_ids)
    total_stories = sum(len(sec["stories"]) for sec in sections)
    summary_html, model_used = _summarize_with_llm(team, sections, actor_id=actor_id)
    title = "%s Daily Briefing — %s" % (team.name, target_date.strftime("%b %d, %Y"))

    briefing, _ = TeamBriefing.objects.update_or_create(
        team=team,
        briefing_date=target_date,
        defaults={
            "title": title,
            "summary_html": summary_html,
            "sections": sections,
            "story_count": total_stories,
            "folder_ids": folder_ids,
            "model": model_used,
            "created_date": datetime.datetime.now(),
        },
    )
    should_email = team.briefing_email_teammates if send_email is None else bool(send_email)
    if should_email and total_stories > 0:
        _email_briefing_to_teammates(team, briefing)
    return briefing, None


def serialize_briefing(briefing):
    return {
        "id": briefing.pk,
        "date": briefing.briefing_date.isoformat(),
        "title": briefing.title,
        "summary_html": briefing.summary_html,
        "sections": briefing.sections or [],
        "story_count": briefing.story_count,
        "folder_ids": briefing.folder_ids or [],
        "model": briefing.model,
        "created_at": int(briefing.created_date.timestamp()) if briefing.created_date else None,
    }


def list_team_briefings(member, limit=14):
    rows = TeamBriefing.objects.filter(team_id=member.team_id).order_by("-briefing_date")[:limit]
    return [serialize_briefing(b) for b in rows]


def generate_due_team_briefings(now_utc=None):
    """Celery beat sweep: generate daily AI briefings for active teams whose configured hour matches now."""
    now_utc = now_utc or datetime.datetime.utcnow().replace(tzinfo=pytz.UTC)
    if now_utc.tzinfo is None:
        now_utc = pytz.UTC.localize(now_utc)
    generated = 0
    qs = Team.objects.filter(status=Team.STATUS_ACTIVE, owner__isnull=False, briefing_enabled=True)
    for team in qs.iterator():
        tz = quiet_hours.parse_timezone(team.briefing_timezone or "UTC") or pytz.UTC
        local_now = now_utc.astimezone(tz)
        target_hour = int(team.briefing_hour) if team.briefing_hour is not None else DEFAULT_BRIEFING_HOUR
        if local_now.hour != target_hour:
            continue
        if TeamBriefing.objects.filter(team_id=team.pk, briefing_date=local_now.date()).exists():
            continue
        generate_team_briefing(team, briefing_date=local_now.date())
        generated += 1
    return generated
