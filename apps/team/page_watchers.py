"""Page Change Tracking for non-feed pages & Shared Web Feeds for team folders (Step 21: Sources, Section 15).

- Page Change Watcher (`TeamPageWatcher`): fetches a public http/https web page on a chosen cadence (hourly, 6h,
  daily, weekly), optionally scopes to a CSS selector, extracts normalized visible text, diffs against the prior
  snapshot, and publishes an HTML diff story onto the watcher's team `Feed` whenever changes exceed
  `min_change_chars`.
- Shared Web Feeds: lists Web Feeds (`MWebFeedConfig`) inside the team's folders and lets any active teammate
  share an existing Web Feed directly into a team folder."""

import datetime
import difflib
import hashlib
import html as html_mod
import re

from bs4 import BeautifulSoup
from django.db import transaction
from django.db.models import Q

from apps.reader.models import UserSubscription
from apps.reader.subscription_batch import BANNED_URLS, team_site_refusals
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import TeamFolderTree, sees, visible_team_site_ids
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolder, TeamPageWatcher
from apps.team.sites import add_team_site, personal_site_reason
from apps.webfeed.models import MWebFeedConfig
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url

MAX_WATCHERS_PER_TEAM = 50
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_STORED_TEXT = 200_000
ALLOWED_INTERVALS = (
    TeamPageWatcher.INTERVAL_HOURLY,
    TeamPageWatcher.INTERVAL_SIX_HOURS,
    TeamPageWatcher.INTERVAL_DAILY,
    TeamPageWatcher.INTERVAL_WEEKLY,
)


def _read_bounded_bytes(resp, max_bytes):
    """Read at most `max_bytes` from a streamed `requests.Response` without buffering huge bodies."""
    chunks = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        if not chunk:
            continue
        remaining = max_bytes - total
        if len(chunk) >= remaining:
            chunks.append(chunk[:remaining])
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def extract_page_text(html_body, css_selector=""):
    """Extract normalized visible text lines from HTML, optionally targeting `css_selector`."""
    soup = BeautifulSoup(html_body or "", "lxml")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    selector = (css_selector or "").strip()
    if selector:
        try:
            nodes = soup.select(selector)
        except Exception:
            return None, "invalid_selector"
        if not nodes:
            return "", None
        chunks = [n.get_text("\n", strip=True) for n in nodes]
        raw_text = "\n".join(chunks)
    else:
        root = soup.body or soup
        raw_text = root.get_text("\n", strip=True)
    lines = [" ".join(line.split()) for line in raw_text.splitlines()]
    cleaned = "\n".join(line for line in lines if line)
    return cleaned[:MAX_STORED_TEXT], None


def build_diff_html(old_text, new_text, url, css_selector=""):
    """Render a clean HTML diff highlighting added and removed lines between `old_text` and `new_text`."""
    old_lines = (old_text or "").splitlines()
    new_lines = (new_text or "").splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=2))

    added_chars = 0
    removed_chars = 0
    rows = []
    for line in diff:
        if line.startswith("---") or line.startswith("+++"):
            continue
        if line.startswith("@@"):
            rows.append(
                "<div style='font-size:11px;color:#6c706b;margin:8px 0 4px;font-family:monospace;'>%s</div>"
                % html_mod.escape(line)
            )
        elif line.startswith("+"):
            body = line[1:]
            added_chars += len(body)
            rows.append(
                "<div style='background:#e6f6ea;color:#14532d;padding:3px 8px;border-left:3px solid #22c55e;"
                "margin:2px 0;font-size:13px;'>+ %s</div>" % html_mod.escape(body)
            )
        elif line.startswith("-"):
            body = line[1:]
            removed_chars += len(body)
            rows.append(
                "<div style='background:#fdecec;color:#7f1d1d;padding:3px 8px;border-left:3px solid #ef4444;"
                "margin:2px 0;font-size:13px;text-decoration:line-through;'>- %s</div>"
                % html_mod.escape(body)
            )
        else:
            body = line[1:] if line.startswith(" ") else line
            rows.append(
                "<div style='color:#555;padding:2px 8px;font-size:13px;'>%s</div>" % html_mod.escape(body)
            )

    scope_line = (
        "<p style='font-size:12px;color:#6c706b;margin:0 0 8px;'>Watched selector: <code>%s</code></p>"
        % html_mod.escape(css_selector)
        if css_selector
        else ""
    )
    header = (
        "<p style='margin:0 0 10px;font-size:13px;'>"
        "Page changed (+%d / -%d characters) on "
        '<a href="%s" target="_blank" rel="noopener">%s</a>.'
        "</p>%s" % (added_chars, removed_chars, html_mod.escape(url), html_mod.escape(url), scope_line)
    )
    return header + "".join(rows[:200]), added_chars + removed_chars


def _ensure_watcher_feed(watcher, member=None):
    """Ensure `watcher` has a dedicated synthetic Feed attached to its TeamFolder."""
    if watcher.feed_id and watcher.feed:
        return watcher.feed
    addr = "pagewatch://team/%s/%s" % (watcher.team_id, watcher.pk)
    feed = Feed.objects.filter(feed_address=addr).first()
    if not feed:
        feed = Feed.objects.create(
            feed_address=addr,
            feed_link=watcher.url,
            feed_title=watcher.name[:255],
            fetched_once=True,
            known_good=True,
        )
    if watcher.feed_id != feed.pk:
        watcher.feed = feed
        watcher.save(update_fields=["feed"])
    if member is not None:
        add_team_site(member, watcher.team_folder, feed)
    return feed


def serialize_watcher(w, tree=None):
    folder_title = None
    if w.team_folder_id and tree and w.team_folder_id in tree.folders:
        path = tree.path(w.team_folder_id)
        folder_title = path[-1] if path else None
    return {
        "id": w.pk,
        "name": w.name,
        "url": w.url,
        "css_selector": w.css_selector,
        "folder_id": w.team_folder_id,
        "folder_title": folder_title,
        "feed_id": w.feed_id,
        "check_interval_minutes": int(w.check_interval_minutes),
        "min_change_chars": int(w.min_change_chars),
        "enabled": bool(w.enabled),
        "has_baseline": bool(w.last_hash),
        "change_count": int(w.change_count or 0),
        "last_checked_at": int(w.last_checked_date.timestamp()) if w.last_checked_date else None,
        "last_changed_at": int(w.last_changed_date.timestamp()) if w.last_changed_date else None,
        "last_error": w.last_error or "",
    }


def list_page_watchers(member):
    tree = TeamFolderTree(member.team)
    qs = TeamPageWatcher.objects.filter(team_id=member.team_id).order_by("pk")
    return [serialize_watcher(w, tree=tree) for w in qs]


def save_page_watcher(member, payload, watcher_id=None):
    """Create or update a TeamPageWatcher, validating SSRF safety, CSS selector syntax, and interval."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"

    name = " ".join((payload.get("name") or "").split())[:160]
    url = (payload.get("url") or "").strip()
    if url and not re.match(r"^https?://", url, re.IGNORECASE):
        url = "https://" + url
    if not name or not url or len(url) > 764:
        return None, "invalid_watcher"
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return None, "unsafe_source_url"

    css_selector = (payload.get("css_selector") or "").strip()[:255]
    if css_selector:
        _, sel_err = extract_page_text("<html><body><div>test</div></body></html>", css_selector)
        if sel_err:
            return None, sel_err

    try:
        interval = int(payload.get("check_interval_minutes") or TeamPageWatcher.INTERVAL_SIX_HOURS)
        min_chars = int(payload.get("min_change_chars", 20))
    except (TypeError, ValueError):
        return None, "invalid_watcher"
    if interval not in ALLOWED_INTERVALS or not (0 <= min_chars <= 5000):
        return None, "invalid_watcher"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        raw_fid = payload.get("folder_id")
        if raw_fid in (None, ""):
            team_folder = TeamFolder.root_of(team)
        else:
            try:
                fid = int(raw_fid)
            except (TypeError, ValueError):
                return None, "not_found"
            if fid not in tree.folders:
                return None, "not_found"
            team_folder = TeamFolder.objects.filter(team_id=team.pk, pk=fid).first()
            if not team_folder:
                return None, "not_found"

        if watcher_id:
            watcher = TeamPageWatcher.objects.filter(team_id=team.pk, pk=watcher_id).first()
            if not watcher:
                return None, "not_found"
            action = "page_watcher_changed"
        else:
            if TeamPageWatcher.objects.filter(team_id=team.pk).count() >= MAX_WATCHERS_PER_TEAM:
                return None, "too_many_watchers"
            watcher = TeamPageWatcher(team=team, created_by=member.user)
            action = "page_watcher_created"

        url_or_sel_changed = (watcher.url != url) or (watcher.css_selector != css_selector)
        watcher.team_folder = team_folder
        watcher.name = name
        watcher.url = url
        watcher.css_selector = css_selector
        watcher.check_interval_minutes = interval
        watcher.min_change_chars = min_chars
        watcher.enabled = bool(payload.get("enabled", True))
        watcher.updated_by = member.user
        if url_or_sel_changed:
            watcher.last_hash = ""
            watcher.last_text = ""
            watcher.last_error = ""
        watcher.save()

        TeamActivity.log(team, member.user, action, watcher_id=watcher.pk, name=watcher.name)

    _ensure_watcher_feed(watcher, member=member)
    return serialize_watcher(watcher, tree=TeamFolderTree(member.team)), None


def delete_page_watcher(member, watcher_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        watcher = TeamPageWatcher.objects.filter(team_id=team.pk, pk=watcher_id).first()
        if not watcher:
            return "not_found"
        name = watcher.name
        watcher.delete()
        TeamActivity.log(team, member.user, "page_watcher_deleted", watcher_id=watcher_id, name=name)
    return None


def check_page_watcher(watcher, html_override=None, now=None, member=None):
    """Fetch `watcher.url` (or use `html_override` in tests), compare visible text against prior baseline,
    and publish a diff `MStory` on `watcher.feed` when changed beyond `min_change_chars`.
    Returns dict `{checked, changed, baseline_set, story_hash, error}`."""
    now = now or datetime.datetime.utcnow()
    if html_override is None:
        try:
            with safe_requests_get(
                watcher.url,
                timeout=15,
                stream=True,
                headers={"User-Agent": "NewsBlur Page Watcher/1.0 (+https://newsblur.com)"},
            ) as resp:
                resp.raise_for_status()
                raw_bytes = _read_bounded_bytes(resp, MAX_PAGE_BYTES)
                html_body = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
        except UnsafeUrlError:
            watcher.last_checked_date = now
            watcher.last_error = "Blocked unsafe URL"
            watcher.save(update_fields=["last_checked_date", "last_error"])
            return {
                "checked": False,
                "changed": False,
                "baseline_set": False,
                "story_hash": None,
                "error": watcher.last_error,
            }
        except Exception as exc:
            watcher.last_checked_date = now
            watcher.last_error = str(exc)[:300]
            watcher.save(update_fields=["last_checked_date", "last_error"])
            return {
                "checked": False,
                "changed": False,
                "baseline_set": False,
                "story_hash": None,
                "error": watcher.last_error,
            }
    else:
        html_body = html_override

    new_text, sel_err = extract_page_text(html_body, watcher.css_selector)
    if sel_err:
        watcher.last_checked_date = now
        watcher.last_error = "Invalid CSS selector"
        watcher.save(update_fields=["last_checked_date", "last_error"])
        return {
            "checked": False,
            "changed": False,
            "baseline_set": False,
            "story_hash": None,
            "error": watcher.last_error,
        }

    new_hash = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
    watcher.last_checked_date = now
    watcher.last_error = ""

    # First check establishes the baseline without firing a spurious change story.
    if not watcher.last_hash:
        watcher.last_hash = new_hash
        watcher.last_text = new_text
        watcher.save(update_fields=["last_hash", "last_text", "last_checked_date", "last_error"])
        return {"checked": True, "changed": False, "baseline_set": True, "story_hash": None, "error": ""}

    if new_hash == watcher.last_hash:
        watcher.save(update_fields=["last_checked_date", "last_error"])
        return {"checked": True, "changed": False, "baseline_set": False, "story_hash": None, "error": ""}

    diff_html, delta_chars = build_diff_html(watcher.last_text, new_text, watcher.url, watcher.css_selector)
    if delta_chars < int(watcher.min_change_chars or 0):
        watcher.last_hash = new_hash
        watcher.last_text = new_text
        watcher.save(update_fields=["last_hash", "last_text", "last_checked_date", "last_error"])
        return {"checked": True, "changed": False, "baseline_set": False, "story_hash": None, "error": ""}

    feed = _ensure_watcher_feed(watcher, member=member)
    guid = "pagewatch:%s:%s:%s" % (watcher.pk, new_hash[:12], int(now.timestamp()))
    story_hash = MStory.ensure_story_hash(guid, feed.pk)
    story = MStory(
        story_feed_id=feed.pk,
        story_guid=guid,
        story_hash=story_hash,
        story_title="%s — Page updated (%s)" % (watcher.name, now.strftime("%b %d, %H:%M UTC")),
        story_permalink=watcher.url,
        story_content=diff_html,
        story_author_name="Page Watcher",
        story_date=now,
    )
    story.save()

    Feed.objects.filter(pk=feed.pk).update(last_update=now, last_story_date=now)
    if watcher.team.state_holder_id:
        UserSubscription.objects.filter(user_id=watcher.team.state_holder_id, feed_id=feed.pk).update(
            needs_unread_recalc=True
        )

    watcher.last_hash = new_hash
    watcher.last_text = new_text
    watcher.last_changed_date = now
    watcher.change_count = int(watcher.change_count or 0) + 1
    watcher.save(
        update_fields=[
            "last_hash",
            "last_text",
            "last_checked_date",
            "last_changed_date",
            "last_error",
            "change_count",
        ]
    )
    return {"checked": True, "changed": True, "baseline_set": False, "story_hash": story_hash, "error": ""}


def check_due_page_watchers(now=None):
    """Celery beat sweep: filter due TeamPageWatchers in the DB and enqueue one CheckTeamPageWatcher
    task per due watcher so slow pages cannot starve other teams inside one cron task."""
    from apps.team.tasks import CheckTeamPageWatcher

    now = now or datetime.datetime.utcnow()
    due_q = Q(last_checked_date__isnull=True)
    for minutes in ALLOWED_INTERVALS:
        due_q |= Q(
            check_interval_minutes=minutes,
            last_checked_date__lte=now - datetime.timedelta(minutes=minutes),
        )
    due_q |= ~Q(check_interval_minutes__in=ALLOWED_INTERVALS) & Q(
        last_checked_date__lte=now - datetime.timedelta(minutes=TeamPageWatcher.INTERVAL_SIX_HOURS)
    )
    due_ids = list(
        TeamPageWatcher.objects.filter(
            due_q,
            enabled=True,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        ).values_list("pk", flat=True)
    )
    for watcher_id in due_ids:
        CheckTeamPageWatcher.delay(watcher_id)
    return {"queued": len(due_ids)}


def list_team_webfeeds(member):
    """List all Shared Web Feeds (`MWebFeedConfig`) currently placed in team folders visible to `member`."""
    tree = TeamFolderTree(member.team)
    visible_folder_ids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    if not visible_folder_ids:
        return []
    team_feeds = list(
        TeamFeed.objects.filter(team_id=member.team_id, team_folder_id__in=visible_folder_ids).values_list(
            "feed_id", "team_folder_id"
        )
    )
    by_feed = {}
    for feed_id, fid in team_feeds:
        path = tree.path(fid) if fid in tree.folders else []
        by_feed.setdefault(feed_id, []).append(
            {"folder_id": fid, "title": path[-1] if path else member.team.name}
        )
    if not by_feed:
        return []

    configs = {c.feed_id: c for c in MWebFeedConfig.objects(feed_id__in=list(by_feed.keys()))}
    if not configs:
        return []
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=list(configs.keys()))}
    out = []
    for fid, cfg in configs.items():
        feed = feeds.get(fid)
        out.append(
            {
                "feed_id": fid,
                "title": (feed.feed_title if feed else "") or cfg.url,
                "url": cfg.url,
                "feed_address": feed.feed_address if feed else ("webfeed:%s" % cfg.url),
                "mark_unread_on_change": bool(cfg.mark_unread_on_change),
                "staleness_days": int(cfg.staleness_days or 30),
                "folders": by_feed.get(fid, []),
            }
        )
    out.sort(key=lambda x: x["title"].lower())
    return out


def share_webfeed_to_team(member, feed_id, folder_id=None):
    """Share an existing Web Feed (`MWebFeedConfig` + `Feed`) into a team folder."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    cfg = MWebFeedConfig.objects(feed_id=feed_id).first()
    feed = Feed.objects.filter(pk=feed_id).first()
    if not cfg or not feed:
        return None, "not_found"

    # page_watchers.py: enforce the same by-id private-feed check as add_site in apps/team/views.py
    # so a teammate cannot share another user's private Web Feed by guessing its feed_id.
    if not personal_site_reason(feed):
        team_feed_ids = set(
            TeamFeed.objects.filter(team_id=member.team_id, feed=feed).values_list("feed_id", flat=True)
        )
        if not member.is_manager:
            team_feed_ids &= visible_team_site_ids(member.user)
        if team_site_refusals(member.user, team_feed_ids, {feed.pk: feed}, BANNED_URLS):
            return None, "not_by_id"

    tree = TeamFolderTree(member.team)
    team_folder = None
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if fid not in tree.folders:
            return None, "not_found"
        team_folder = TeamFolder.objects.filter(team_id=member.team_id, pk=fid).first()
        if not team_folder:
            return None, "not_found"

    reason = add_team_site(member, team_folder, feed)
    if reason:
        return None, reason
    return {
        "feed_id": feed.pk,
        "title": feed.feed_title or cfg.url,
        "url": cfg.url,
        "folder_id": team_folder.pk if team_folder else None,
    }, None
