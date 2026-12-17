"""Step 25: Team API keys (independent of any individual teammate), Agent/CLI REST helpers, and
Zapier / IFTTT / n8n REST Hook & Polling Trigger endpoints (Section 19).

- Raw Team API keys (`nb_team_<hex>`) are shown once at creation; only their SHA-256 hex digest and prefix
  are stored on `TeamAPIKey`. Revoking or removing any teammate never breaks a team's API keys.
- Scopes: `read` (list folders/stories/search/coverage/triggers), `triage` (claim/unclaim/status/must_read/comment),
  and `write` (manage hooks & push to connectors). Higher scopes include lower ones.
- Optional `folder_ids` restricts a key to specific team folders (empty list = all folders on the team).
- Automation hooks (Zapier / IFTTT / n8n / custom) validate target URLs via `validate_public_url` and store
  them Fernet-sealed via `channel_secrets.seal`."""

import datetime
import hashlib
import json as stdlib_json
import re
import secrets
import urllib.parse

import requests
from django.contrib.sites.models import Site
from django.db import transaction
from django.db.models import F
from django.urls import reverse

from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_secrets, schedules
from apps.team.folders import TeamFolderTree
from apps.team.models import Team, TeamActivity, TeamAPIKey, TeamAutomationHook, TeamFeed, TeamStoryTranscript
from utils import log as logging
from utils.url_safety import UnsafeUrlError, validate_public_url

MAX_API_KEYS_PER_TEAM = 50
MAX_HOOKS_PER_TEAM = 50
KEY_PREFIX = "nb_team_"
TAG_STRIP_RE = re.compile(r"<[^>]+>")

SCOPE_RANK = {
    TeamAPIKey.SCOPE_READ: 1,
    TeamAPIKey.SCOPE_TRIAGE: 2,
    TeamAPIKey.SCOPE_WRITE: 3,
}


def _domain():
    try:
        return Site.objects.get_current().domain
    except Exception:
        return "newsblur.com"


def _hash_key(raw_key):
    return hashlib.sha256((raw_key or "").strip().encode("utf-8")).hexdigest()


def _strip_html(html_text, max_len=400):
    text = " ".join(TAG_STRIP_RE.sub(" ", html_text or "").split())
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def _normalize_scopes(raw_scopes):
    if isinstance(raw_scopes, str):
        raw_scopes = [s.strip() for s in raw_scopes.split(",") if s.strip()]
    clean = [s.strip().lower() for s in (raw_scopes or ()) if str(s).strip().lower() in SCOPE_RANK]
    if not clean:
        return [TeamAPIKey.SCOPE_READ]
    # Expand implied lower scopes cleanly in canonical order.
    top = max(SCOPE_RANK[s] for s in clean)
    return [s for s in TeamAPIKey.SCOPES if SCOPE_RANK[s] <= top]


def key_has_scope(api_key, required_scope):
    if not api_key or not api_key.enabled or api_key.revoked_date:
        return False
    req = SCOPE_RANK.get(required_scope, 1)
    best = max((SCOPE_RANK.get(s, 0) for s in (api_key.scopes or ())), default=0)
    return best >= req


def serialize_api_key(key, tree=None):
    folders = []
    for fid in key.folder_ids or ():
        title = None
        if tree and fid in tree.folders:
            path = tree.path(fid)
            title = path[-1] if path else key.team.name
        folders.append({"folder_id": fid, "title": title or ("Folder #%s" % fid)})
    return {
        "id": key.pk,
        "name": key.name,
        "key_prefix": key.key_prefix,
        "scopes": list(key.scopes or [TeamAPIKey.SCOPE_READ]),
        "folder_ids": [f["folder_id"] for f in folders],
        "folders": folders,
        "enabled": bool(key.enabled and not key.revoked_date),
        "request_count": int(key.request_count or 0),
        "last_used_at": int(key.last_used_date.timestamp()) if key.last_used_date else None,
        "created_by": key.created_by.username if key.created_by else None,
        "created_at": int(key.created_date.timestamp()) if key.created_date else None,
        "revoked_at": int(key.revoked_date.timestamp()) if key.revoked_date else None,
    }


def list_api_keys(member):
    tree = TeamFolderTree(member.team)
    qs = (
        TeamAPIKey.objects.filter(team_id=member.team_id, revoked_date__isnull=True)
        .select_related("team", "created_by")
        .order_by("-created_date", "-pk")
    )
    return [serialize_api_key(k, tree=tree) for k in qs]


def create_api_key(member, name, scopes=None, folder_ids=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, None, "team_inactive"
    clean_name = " ".join((name or "").split())[:80]
    if not clean_name:
        return None, None, "invalid_api_key"
    norm_scopes = _normalize_scopes(scopes)

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, None, "team_inactive"
        active_count = TeamAPIKey.objects.filter(team_id=team.pk, revoked_date__isnull=True).count()
        if active_count >= MAX_API_KEYS_PER_TEAM:
            return None, None, "too_many_api_keys"
        tree = TeamFolderTree(team)
        valid_fids = sorted(
            {int(f) for f in (folder_ids or ()) if str(f).isdigit() and int(f) in tree.folders}
        )
        raw_key = KEY_PREFIX + secrets.token_hex(24)
        key_prefix = raw_key[:16]
        key = TeamAPIKey.objects.create(
            team=team,
            name=clean_name,
            key_prefix=key_prefix,
            key_hash=_hash_key(raw_key),
            scopes=norm_scopes,
            folder_ids=valid_fids,
            enabled=True,
            created_by=member.user,
        )
        TeamActivity.log(team, member.user, "api_key_created", key_id=key.pk, name=key.name)
    return serialize_api_key(key, tree=TeamFolderTree(member.team)), raw_key, None


def revoke_api_key(member, key_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        key = TeamAPIKey.objects.filter(team_id=team.pk, pk=key_id, revoked_date__isnull=True).first()
        if not key:
            return "not_found"
        key.enabled = False
        key.revoked_date = datetime.datetime.now()
        key.save(update_fields=["enabled", "revoked_date"])
        TeamActivity.log(team, member.user, "api_key_revoked", key_id=key.pk, name=key.name)
    return None


def extract_bearer_team_key(request):
    auth = (request.META.get("HTTP_AUTHORIZATION") or "").strip()
    if auth.lower().startswith("bearer "):
        candidate = auth[7:].strip()
        if candidate.startswith(KEY_PREFIX):
            return candidate
    header_key = (request.META.get("HTTP_X_NEWSBLUR_TEAM_KEY") or "").strip()
    if header_key.startswith(KEY_PREFIX):
        return header_key
    return None


def authenticate_team_api_key(request, required_scope=TeamAPIKey.SCOPE_READ):
    """Authenticate a Team API key (`Authorization: Bearer nb_team_...` or `X-NewsBlur-Team-Key`).
    Returns `(api_key, team, None)` or `(None, None, reason)`."""
    raw = extract_bearer_team_key(request)
    if not raw:
        return None, None, "missing_api_key"
    key = (
        TeamAPIKey.objects.select_related("team", "team__owner")
        .filter(key_hash=_hash_key(raw), enabled=True, revoked_date__isnull=True)
        .first()
    )
    if not key:
        return None, None, "invalid_api_key"
    if key.team.status != Team.STATUS_ACTIVE:
        return None, None, "team_inactive"
    if not key_has_scope(key, required_scope):
        return None, None, "insufficient_scope"
    TeamAPIKey.objects.filter(pk=key.pk).update(
        last_used_date=datetime.datetime.now(),
        request_count=F("request_count") + 1,
    )
    return key, key.team, None


def _allowed_folder_ids(team, tree, scoped_fids=None):
    all_fids = list(tree.folders.keys())
    if not scoped_fids:
        return set(all_fids)
    allowed = set()
    for fid in scoped_fids:
        if fid in tree.folders:
            allowed.add(fid)
            # Include descendants of scoped folder.
            for other_fid in all_fids:
                if fid in tree.chain(other_fid):
                    allowed.add(other_fid)
    return allowed


def _scoped_feed_folder_map(team, tree, allowed_fids, requested_folder_id=None):
    target_fids = set(allowed_fids)
    if requested_folder_id is not None:
        if requested_folder_id not in allowed_fids:
            return None, "folder_not_in_scope"
        target_fids = {fid for fid in allowed_fids if requested_folder_id in tree.chain(fid)}

    mapping = {}
    for feed_id, fid in TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=target_fids).values_list(
        "feed_id", "team_folder_id"
    ):
        if feed_id not in mapping:
            path = tree.path(fid) if fid in tree.folders else []
            mapping[feed_id] = (fid, path[-1] if path else team.name)
    return mapping, None


# ---------------------------------------------------------------------------
# Team Agent / CLI / MCP REST API Operations
# ---------------------------------------------------------------------------


def list_scoped_folders(team, scoped_fids=None):
    tree = TeamFolderTree(team)
    allowed = _allowed_folder_ids(team, tree, scoped_fids=scoped_fids)
    feed_counts = {}
    for fid in TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=allowed).values_list(
        "team_folder_id", flat=True
    ):
        feed_counts[fid] = feed_counts.get(fid, 0) + 1
    out = []
    for fid, info in tree.folders.items():
        if fid not in allowed:
            continue
        path = tree.path(fid)
        out.append(
            {
                "folder_id": fid,
                "title": path[-1] if path else team.name,
                "path": path,
                "read_mode": info.get("read_mode", "shared"),
                "audience": info.get("audience", "everyone"),
                "feed_count": feed_counts.get(fid, 0),
            }
        )
    out.sort(key=lambda r: (len(r["path"]), " / ".join(r["path"]).lower()))
    return out


def fetch_scoped_stories(team, scoped_fids=None, folder_id=None, limit=25, since_unix=None):
    """Fetch recent stories from team folders within scope, formatted cleanly for AI agents, CLI,
    and Zapier / IFTTT / n8n polling triggers."""
    from apps.team.story_state import MTeamStory

    tree = TeamFolderTree(team)
    allowed = _allowed_folder_ids(team, tree, scoped_fids=scoped_fids)
    feed_map, err = _scoped_feed_folder_map(team, tree, allowed, requested_folder_id=folder_id)
    if err:
        return None, err
    if not feed_map:
        return [], None

    lim = max(1, min(100, int(limit or 25)))
    query = {"story_feed_id__in": list(feed_map.keys())}
    if since_unix:
        try:
            query["story_date__gte"] = datetime.datetime.utcfromtimestamp(int(since_unix))
        except (TypeError, ValueError, OSError):
            pass

    stories = list(MStory.objects(**query).order_by("-story_date")[:lim])
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=list(feed_map.keys()))}

    hashes = [s.story_hash for s in stories]
    state_by_hash = {}
    if hashes:
        for doc in MTeamStory.objects(team_id=team.pk, story_hash__in=hashes):
            state_by_hash[doc.story_hash] = doc

    rows = []
    for st in stories:
        fid, ftitle = feed_map.get(st.story_feed_id, (None, team.name))
        feed = feeds.get(st.story_feed_id)
        raw_html = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
        tdoc = state_by_hash.get(st.story_hash)
        rows.append(
            {
                "id": st.story_hash,
                "story_hash": st.story_hash,
                "feed_id": st.story_feed_id,
                "feed_title": (feed.feed_title if feed else "") or ("Feed #%s" % st.story_feed_id),
                "folder_id": fid,
                "folder_title": ftitle,
                "title": st.story_title or "",
                "url": st.story_permalink or "",
                "author": st.story_author_name or "",
                "published_at": st.story_date.strftime("%Y-%m-%dT%H:%M:%SZ") if st.story_date else None,
                "timestamp": int(st.story_date.timestamp()) if st.story_date else None,
                "summary": _strip_html(raw_html, 480),
                "tags": list(st.story_tags or ()),
                "triage": {
                    "status": getattr(tdoc, "status", None) or "new",
                    "claimed_by_user_id": getattr(tdoc, "claimed_by", None),
                    "must_read": bool(getattr(tdoc, "must_read_date", None)),
                    "comments_count": int(getattr(tdoc, "comment_count", 0) or 0),
                },
            }
        )
    return rows, None


def triage_story_via_key(
    team, scoped_fids, story_hash, action, status_value=None, comment_body=None, actor=None
):
    """Let an AI agent or CLI script triage a scoped team story (`status`, `must_read`, `clear_must_read`,
    `claim`, `release`, `comment`)."""
    from apps.team.story_comments import add_comment
    from apps.team.story_state import ALLOWED_STATUSES, MTeamStory, _upsert_story, start_story_state

    sh = (story_hash or "").strip()
    if ":" not in sh:
        return None, "story_not_found"
    story = MStory.objects(story_hash=sh).first()
    if not story:
        return None, "story_not_found"

    tree = TeamFolderTree(team)
    allowed = _allowed_folder_ids(team, tree, scoped_fids=scoped_fids)
    feed_map, _ = _scoped_feed_folder_map(team, tree, allowed)
    if story.story_feed_id not in (feed_map or {}):
        return None, "folder_not_in_scope"

    act = (action or "").strip().lower()
    actor_user = actor or team.owner
    now = datetime.datetime.utcnow()

    if act == "status":
        st_val = (status_value or "").strip().lower()
        if st_val not in ALLOWED_STATUSES:
            return None, "invalid_triage_action"
        start_story_state(team)
        if st_val == "new":
            _upsert_story(
                team.pk,
                story,
                {"$unset": {"status": True, "status_by": True, "status_date": True}},
            )
        else:
            _upsert_story(
                team.pk,
                story,
                {
                    "$set": {
                        "status": st_val,
                        "status_by": actor_user.pk if actor_user else 0,
                        "status_date": now,
                    }
                },
            )
    elif act in ("must_read", "clear_must_read"):
        start_story_state(team)
        on = act == "must_read"
        if on:
            _upsert_story(
                team.pk,
                story,
                {
                    "$set": {
                        "must_read_by": actor_user.pk if actor_user else 0,
                        "must_read_date": now,
                    }
                },
            )
        else:
            _upsert_story(
                team.pk,
                story,
                {"$unset": {"must_read_by": True, "must_read_date": True}},
            )
    elif act == "claim":
        start_story_state(team)
        _upsert_story(
            team.pk,
            story,
            {
                "$set": {
                    "claimed_by": actor_user.pk if actor_user else 0,
                    "claimed_date": now,
                }
            },
        )
    elif act == "release":
        MTeamStory._get_collection().update_one(
            {"team_id": team.pk, "story_hash": sh},
            {"$unset": {"claimed_by": True, "claimed_date": True}},
        )
    elif act == "comment":
        body = (comment_body or "").strip()
        if not body:
            return None, "invalid_triage_action"
        from apps.team.accounts import site_accounts

        if not actor_user:
            return None, "invalid_triage_action"
        accounts = site_accounts(actor_user)
        _, err = add_comment(accounts, story, body)
        if err:
            return None, err
    else:
        return None, "invalid_triage_action"

    doc = MTeamStory.objects(team_id=team.pk, story_hash=sh).first()
    return {
        "story_hash": sh,
        "action": act,
        "triage": {
            "status": getattr(doc, "status", None) or "new",
            "claimed_by_user_id": getattr(doc, "claimed_by", None),
            "must_read": bool(getattr(doc, "must_read_date", None)),
            "comments_count": int(getattr(doc, "comment_count", 0) or 0),
        },
    }, None


def search_scoped_archive(team, scoped_fids, query, folder_id=None, limit=25):
    q = (query or "").strip()
    if not q:
        return [], None
    q_lower = q.lower()
    tree = TeamFolderTree(team)
    allowed = _allowed_folder_ids(team, tree, scoped_fids=scoped_fids)
    feed_map, err = _scoped_feed_folder_map(team, tree, allowed, requested_folder_id=folder_id)
    if err:
        return None, err
    if not feed_map:
        return [], None

    lim = max(1, min(100, int(limit or 25)))
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=list(feed_map.keys()))}
    results = []
    seen = set()

    for st in MStory.objects(story_feed_id__in=list(feed_map.keys())).order_by("-story_date")[:400]:
        raw_html = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
        haystack = "%s %s" % (st.story_title or "", _strip_html(raw_html, 2000))
        if q_lower in haystack.lower():
            fid, ftitle = feed_map.get(st.story_feed_id, (None, team.name))
            feed = feeds.get(st.story_feed_id)
            results.append(
                {
                    "kind": "story",
                    "story_hash": st.story_hash,
                    "feed_id": st.story_feed_id,
                    "feed_title": (feed.feed_title if feed else "") or "",
                    "folder_id": fid,
                    "folder_title": ftitle,
                    "title": st.story_title or "",
                    "url": st.story_permalink or "",
                    "snippet": _strip_html(raw_html, 260),
                    "published_at": st.story_date.strftime("%Y-%m-%dT%H:%M:%SZ") if st.story_date else None,
                }
            )
            seen.add(st.story_hash)
            if len(results) >= lim:
                return results, None

    for tr in TeamStoryTranscript.objects.filter(
        team_id=team.pk, feed_id__in=list(feed_map.keys()), transcript_text__icontains=q
    ).order_by("-created_date")[:lim]:
        if tr.story_hash in seen:
            continue
        fid, ftitle = feed_map.get(tr.feed_id, (None, team.name))
        results.append(
            {
                "kind": "transcript",
                "story_hash": tr.story_hash,
                "feed_id": tr.feed_id,
                "folder_id": fid,
                "folder_title": ftitle,
                "title": tr.story_title or "",
                "url": tr.story_permalink or "",
                "snippet": (tr.transcript_text or "")[:260],
                "published_at": tr.created_date.strftime("%Y-%m-%dT%H:%M:%SZ") if tr.created_date else None,
            }
        )
        if len(results) >= lim:
            break
    return results, None


def get_team_coverage_snapshot(team, scoped_fids=None):
    """Return on-duty teammates per scoped folder right now for AI agents & CLI."""
    tree = TeamFolderTree(team)
    allowed = _allowed_folder_ids(team, tree, scoped_fids=scoped_fids)
    plans = schedules.load_team_schedules(team)
    time_off = schedules.active_time_off_map(schedules.load_active_time_off(team))
    now_ts = schedules.now_unix()
    from apps.team.models import TeamMember

    users_map = dict(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", "user__username"
        )
    )
    rows = []
    for fid in sorted(allowed):
        path = tree.path(fid)
        sched_fid, plan = schedules.nearest_schedule(tree, plans, fid)
        assignees = list(tree.effective_assignees(fid)) if hasattr(tree, "effective_assignees") else []
        on_duty_ids = []
        if plan and hasattr(schedules, "on_duty_now"):
            try:
                info = schedules.on_duty_now(plan, assignees, time_off, at=now_ts, folder_id=fid)
                on_duty_ids = list(info.get("on_duty") or info.get("scheduled") or [])
            except Exception:
                on_duty_ids = []
        rows.append(
            {
                "folder_id": fid,
                "title": path[-1] if path else team.name,
                "has_schedule": bool(plan),
                "schedule_folder_id": sched_fid,
                "on_duty": [
                    {"user_id": uid, "username": users_map.get(uid, str(uid))} for uid in on_duty_ids
                ],
            }
        )
    return {"team_id": team.pk, "team_name": team.name, "folders": rows}


# ---------------------------------------------------------------------------
# Automation REST Hooks (Zapier / IFTTT / n8n)
# ---------------------------------------------------------------------------


def _mask_url(url):
    parts = urllib.parse.urlsplit(url or "")
    host = parts.netloc or ""
    path = parts.path or ""
    if len(path) > 24:
        path = path[:16] + "…" + path[-6:]
    return "%s://%s%s" % (parts.scheme or "https", host, path)


def serialize_hook(hook, tree=None):
    ftitle = None
    if hook.team_folder_id and tree and hook.team_folder_id in tree.folders:
        path = tree.path(hook.team_folder_id)
        ftitle = path[-1] if path else hook.team.name
    return {
        "id": hook.pk,
        "platform": hook.platform,
        "event": hook.event,
        "name": hook.name or ("%s (%s)" % (hook.get_platform_display(), hook.get_event_display())),
        "folder_id": hook.team_folder_id,
        "folder_title": ftitle or "All team folders",
        "target_hint": hook.target_hint,
        "enabled": bool(hook.enabled),
        "trigger_count": int(hook.trigger_count or 0),
        "last_triggered_at": int(hook.last_triggered_date.timestamp()) if hook.last_triggered_date else None,
        "last_error": hook.last_error or "",
        "created_at": int(hook.created_date.timestamp()) if hook.created_date else None,
    }


def list_hooks(team):
    tree = TeamFolderTree(team)
    qs = TeamAutomationHook.objects.filter(team_id=team.pk).select_related("team").order_by("-created_date")
    return [serialize_hook(h, tree=tree) for h in qs]


def subscribe_hook(team, actor_user, platform, event, target_url, folder_id=None, name=""):
    if team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    plat = (platform or TeamAutomationHook.PLATFORM_ZAPIER).strip().lower()
    if plat not in dict(TeamAutomationHook.PLATFORM_CHOICES):
        return None, "invalid_automation_hook"
    evt = (event or TeamAutomationHook.EVENT_NEW_STORY).strip().lower()
    if evt not in dict(TeamAutomationHook.EVENT_CHOICES):
        return None, "invalid_automation_hook"
    url = (target_url or "").strip()
    if not url.startswith("https://") or len(url) > 764:
        return None, "invalid_automation_hook"
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return None, "unsafe_source_url"
    if not channel_secrets.available():
        return None, "channels_unavailable"
    sealed = channel_secrets.seal(url)
    if not sealed:
        return None, "channels_unavailable"

    tree = TeamFolderTree(team)
    clean_fid = None
    if folder_id not in (None, ""):
        try:
            fid_int = int(folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if fid_int not in tree.folders:
            return None, "not_found"
        clean_fid = fid_int

    with transaction.atomic():
        locked = Team.objects.select_for_update().get(pk=team.pk)
        if locked.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if TeamAutomationHook.objects.filter(team_id=locked.pk).count() >= MAX_HOOKS_PER_TEAM:
            return None, "too_many_hooks"
        hook = TeamAutomationHook.objects.create(
            team=locked,
            team_folder_id=clean_fid,
            platform=plat,
            event=evt,
            name=" ".join((name or "").split())[:80],
            sealed_target_url=sealed,
            target_hint=_mask_url(url),
            enabled=True,
            created_by=actor_user,
        )
        TeamActivity.log(
            locked,
            actor_user,
            "automation_hook_created",
            hook_id=hook.pk,
            platform=plat,
            event=evt,
        )
    return serialize_hook(hook, tree=tree), None


def unsubscribe_hook(team, actor_user, hook_id):
    if team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        locked = Team.objects.select_for_update().get(pk=team.pk)
        hook = TeamAutomationHook.objects.filter(team_id=locked.pk, pk=hook_id).first()
        if not hook:
            return "not_found"
        plat, evt = hook.platform, hook.event
        hook.delete()
        TeamActivity.log(
            locked,
            actor_user,
            "automation_hook_deleted",
            hook_id=hook_id,
            platform=plat,
            event=evt,
        )
    return None


def dispatch_automation_hooks(team, event, payload, folder_id=None):
    """Deliver an event payload to all matching enabled Zapier/IFTTT/n8n REST hooks for `team`."""
    if not team or team.status != Team.STATUS_ACTIVE or not channel_secrets.available():
        return 0
    qs = TeamAutomationHook.objects.filter(team_id=team.pk, event=event, enabled=True)
    sent = 0
    body = stdlib_json.dumps({"event": event, "team_id": team.pk, "team_name": team.name, **payload})
    for hook in qs:
        if hook.team_folder_id and folder_id and hook.team_folder_id != folder_id:
            continue
        url = channel_secrets.open_sealed(hook.sealed_target_url)
        if not url:
            continue
        try:
            resp = requests.post(
                url,
                data=body.encode("utf-8"),
                headers={"Content-Type": "application/json", "User-Agent": "NewsBlur-Team-Hooks/1.0"},
                timeout=8,
            )
            ok = 200 <= resp.status_code < 300
            TeamAutomationHook.objects.filter(pk=hook.pk).update(
                trigger_count=F("trigger_count") + (1 if ok else 0),
                last_triggered_date=datetime.datetime.now(),
                last_error="" if ok else ("HTTP %s" % resp.status_code),
            )
            if ok:
                sent += 1
        except Exception as exc:
            logging.debug(" ---> Automation hook %s failed: %s" % (hook.pk, exc))
            TeamAutomationHook.objects.filter(pk=hook.pk).update(
                last_triggered_date=datetime.datetime.now(),
                last_error=str(exc)[:220],
            )
    return sent


def build_mcp_and_cli_config(team):
    """Return copy-ready MCP server URL, JSON client config, CLI example, and trigger polling URL."""
    base = "https://%s" % _domain()
    mcp_url = "%s/mcp" % base
    api_base = "%s/team/api/v1" % base
    trigger_url = "%s%s" % (base, reverse("team-integrations-triggers-stories"))
    return {
        "mcp_url": mcp_url,
        "api_base_url": api_base,
        "trigger_stories_url": trigger_url,
        "mcp_json": stdlib_json.dumps(
            {
                "mcpServers": {
                    "newsblur-team": {
                        "url": mcp_url,
                        "headers": {"Authorization": "Bearer YOUR_TEAM_API_KEY"},
                    }
                }
            },
            indent=2,
        ),
        "cli_example": 'curl -H "Authorization: Bearer YOUR_TEAM_API_KEY" "%s/stories?limit=20"' % api_base,
    }
