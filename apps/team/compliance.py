"""Usage Dashboard (all team plans) and Enterprise Security & Compliance Suite (Step 23: Admin and security,
Section 17).

- Usage Dashboard (all active team plans): active teammates, most-read sites, and sites nobody reads.
- Enterprise-Only Compliance (`team.plan == Team.PLAN_TEAM_ENTERPRISE`):
  - Audit log CSV export
  - SIEM audit log webhook streaming (JSON / CEF, SSRF-validated https URL, Fernet-sealed write-only token)
  - Sign-in history per teammate
  - IP allowlist (IPv4/IPv6 CIDR validation & client IP matching)
  - Data retention policy (30..3650 days or forever; automatic daily prune task)
  - Full Team Export (.zip containing team JSON, folders OPML, audit log CSV, digests, trackers, searches, Q&A,
    and sign-in history — strictly excluding secrets/tokens)."""

import csv
import datetime
import io
import ipaddress
import json as stdlib_json
import re
import zipfile

import requests
from django.core.cache import cache
from django.db import transaction

from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_secrets, digests, groups_workspaces, imports, search_trackers
from apps.team.folders import TeamFolderTree
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDigestSend,
    TeamFeed,
    TeamFolderAskHistory,
    TeamFolderDay,
    TeamMember,
    TeamSIEMStream,
    TeamSignInEvent,
    TeamStoryTranscript,
)
from utils.url_safety import UnsafeUrlError, safe_requests_request, validate_public_url

MAX_IP_ALLOWLIST_ENTRIES = 100
MIN_RETENTION_DAYS = 30
MAX_RETENTION_DAYS = 3650
USAGE_DASHBOARD_CACHE_SECONDS = 180


def usage_dashboard_cache_key(team_id, folders_version, days):
    return "team:usage_dashboard:%s:%s:%s" % (team_id, folders_version or 0, days)


def is_enterprise_active(team):
    return bool(team and team.plan == Team.PLAN_TEAM_ENTERPRISE and team.status == Team.STATUS_ACTIVE)


# ---------------------------------------------------------------------------
# Usage Dashboard (all team plans)
# ---------------------------------------------------------------------------


def build_usage_dashboard(member, days=30):
    """Aggregate active teammates, most-read sites, and sites nobody reads over the past `days`."""
    team = member.team
    days_int = max(1, min(90, int(days or 30)))
    cache_key = usage_dashboard_cache_key(team.pk, team.folders_version, days_int)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    now = datetime.datetime.utcnow()
    since = now - datetime.timedelta(days=days_int)
    since_date = since.date()
    tree = TeamFolderTree(team)

    seats = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user", "user__profile")
        .order_by("user__username")
    )
    activity_counts = {}
    last_action_at = {}
    for act in TeamActivity.objects.filter(team_id=team.pk, created_date__gte=since).values(
        "actor_id", "created_date"
    ):
        uid = act["actor_id"]
        if not uid:
            continue
        activity_counts[uid] = activity_counts.get(uid, 0) + 1
        dt = act["created_date"]
        if dt and (uid not in last_action_at or dt > last_action_at[uid]):
            last_action_at[uid] = dt

    teammates = []
    active_count = 0
    for s in seats:
        profile = getattr(s.user, "profile", None)
        last_seen = getattr(profile, "last_seen_on", None) if profile else None
        last_act = last_action_at.get(s.user_id)
        latest = max([d for d in (last_seen, last_act) if d], default=None)
        is_active = bool((latest and latest >= since) or activity_counts.get(s.user_id, 0) > 0)
        if is_active:
            active_count += 1
        teammates.append(
            {
                "user_id": s.user_id,
                "username": s.user.username,
                "active": is_active,
                "actions": activity_counts.get(s.user_id, 0),
                "last_active_at": int(latest.timestamp()) if latest else None,
            }
        )
    teammates.sort(key=lambda r: (1 if r["active"] else 0, r["actions"], r["username"]), reverse=True)

    # Team feeds & story volume + folder-day read counts.
    tf_rows = list(TeamFeed.objects.filter(team_id=team.pk).values_list("feed_id", "team_folder_id"))
    feed_folder_map = {}
    for feed_id, fid in tf_rows:
        if feed_id not in feed_folder_map:
            path = tree.path(fid) if fid in tree.folders else []
            feed_folder_map[feed_id] = (fid, path[-1] if path else team.name)
    all_feed_ids = list(feed_folder_map.keys())
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=all_feed_ids)}

    story_counts = {}
    last_story_at = {}
    if all_feed_ids:
        pipeline = [
            {"$match": {"story_feed_id": {"$in": all_feed_ids}, "story_date": {"$gte": since}}},
            {
                "$group": {
                    "_id": "$story_feed_id",
                    "count": {"$sum": 1},
                    "last_story_date": {"$max": "$story_date"},
                }
            },
        ]
        for row in MStory._get_collection().aggregate(pipeline):
            fid_key = row.get("_id")
            if fid_key is None:
                continue
            story_counts[fid_key] = int(row.get("count") or 0)
            if row.get("last_story_date"):
                last_story_at[fid_key] = row["last_story_date"]

    # Folder read counts from TeamFolderDay (`own.read` and per-feed reads if recorded, else attributed proportionally).
    folder_reads = {}
    for row in TeamFolderDay.objects.filter(team_id=team.pk, day__gte=since_date).only(
        "team_folder_id", "own"
    ):
        own = row.own or {}
        folder_reads[row.team_folder_id] = folder_reads.get(row.team_folder_id, 0) + int(
            own.get("read", 0) or 0
        )

    # Activity-level per-feed reads / story engagement (ignore admin actions like site_added or site_muted).
    read_actions = (
        "stories_marked_read",
        "sites_marked_read",
        "story_claimed",
        "story_commented",
        "story_shared",
    )
    feed_engagement = {}
    for act in TeamActivity.objects.filter(
        team_id=team.pk, created_date__gte=since, action__in=read_actions
    ).values("details"):
        details = act.get("details") or {}
        fid_val = details.get("feed_id") or details.get("story_feed_id")
        if fid_val and str(fid_val).isdigit():
            fid_int = int(fid_val)
            feed_engagement[fid_int] = feed_engagement.get(fid_int, 0) + 1

    # Distribute folder_reads across feeds in that folder that received stories, combined with direct engagement.
    feeds_in_folder = {}
    for feed_id, (fid, _) in feed_folder_map.items():
        feeds_in_folder.setdefault(fid, []).append(feed_id)

    site_rows = []
    for feed_id in all_feed_ids:
        f = feeds.get(feed_id)
        if not f:
            continue
        fid, ftitle = feed_folder_map[feed_id]
        stories_n = story_counts.get(feed_id, 0)
        direct = feed_engagement.get(feed_id, 0)
        f_reads = folder_reads.get(fid, 0)
        folder_stories_sum = sum(story_counts.get(x, 0) for x in feeds_in_folder.get(fid, ()))
        inferred_reads = (
            int(round(f_reads * (stories_n / float(folder_stories_sum))))
            if (f_reads > 0 and stories_n > 0 and folder_stories_sum > 0)
            else 0
        )
        reads_n = max(direct, inferred_reads)
        last_dt = last_story_at.get(feed_id) or f.last_story_date
        site_rows.append(
            {
                "feed_id": feed_id,
                "title": f.feed_title or f.feed_address or ("Feed #%s" % feed_id),
                "feed_address": f.feed_address or "",
                "folder_id": fid,
                "folder_title": ftitle,
                "stories_received": stories_n,
                "reads": reads_n,
                "last_story_at": int(last_dt.timestamp()) if last_dt else None,
            }
        )

    most_read = sorted(
        [r for r in site_rows if r["reads"] > 0],
        key=lambda r: (r["reads"], r["stories_received"]),
        reverse=True,
    )[:15]
    nobody_reads = sorted(
        [r for r in site_rows if r["reads"] == 0],
        key=lambda r: (r["stories_received"], r["title"].lower()),
        reverse=True,
    )[:25]

    result = {
        "days": days_int,
        "summary": {
            "total_teammates": len(seats),
            "active_teammates": active_count,
            "active_pct": round(100.0 * active_count / max(1, len(seats)), 1),
            "total_sites": len(site_rows),
            "most_read_count": len(most_read),
            "unread_sites_count": len(nobody_reads),
        },
        "teammates": teammates,
        "most_read_sites": most_read,
        "unread_sites": nobody_reads,
    }
    cache.set(cache_key, result, USAGE_DASHBOARD_CACHE_SECONDS)
    return result


# ---------------------------------------------------------------------------
# Enterprise-Only: Audit Log CSV Export
# ---------------------------------------------------------------------------


def export_audit_log_csv(member, days=90):
    """Export the team's audit log as UTF-8 CSV (Premium Team Enterprise only)."""
    if not is_enterprise_active(member.team):
        return None, None, "enterprise_only"
    days_int = max(1, min(3650, int(days or 90)))
    since = datetime.datetime.utcnow() - datetime.timedelta(days=days_int)
    rows = (
        TeamActivity.objects.filter(team_id=member.team_id, created_date__gte=since)
        .select_related("actor")
        .order_by("-created_date")[:5000]
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Timestamp (UTC)", "Action", "Actor", "Details"])
    for act in rows:
        ts = act.created_date.strftime("%Y-%m-%dT%H:%M:%SZ") if act.created_date else ""
        actor = act.actor.username if act.actor else "system"
        writer.writerow([ts, act.action, actor, stdlib_json.dumps(act.details or {}, sort_keys=True)])
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", member.team.name).strip("-").lower() or "team"
    filename = "%s-audit-log-%s.csv" % (slug, datetime.date.today().isoformat())
    return buf.getvalue().encode("utf-8"), filename, None


# ---------------------------------------------------------------------------
# Enterprise-Only: SIEM Audit Log Streaming
# ---------------------------------------------------------------------------


def _mask_token(raw):
    clean = (raw or "").strip()
    if len(clean) <= 8:
        return "••••" if clean else ""
    return "%s...%s" % (clean[:4], clean[-4:])


def serialize_siem_stream(stream, team):
    eligible = is_enterprise_active(team)
    if not stream:
        return {
            "configured": False,
            "eligible": eligible,
            "endpoint_url": "",
            "token_hint": "",
            "format": TeamSIEMStream.FORMAT_JSON,
            "enabled": False,
            "events_sent": 0,
            "last_sent_at": None,
            "last_status_code": None,
            "last_error": "",
        }
    return {
        "configured": True,
        "eligible": eligible,
        "endpoint_url": stream.endpoint_url,
        "token_hint": stream.token_hint or "",
        "format": stream.format,
        "enabled": bool(stream.enabled),
        "events_sent": int(stream.events_sent or 0),
        "last_sent_at": int(stream.last_sent_date.timestamp()) if stream.last_sent_date else None,
        "last_status_code": stream.last_status_code,
        "last_error": stream.last_error or "",
    }


def get_siem_stream(member):
    stream = TeamSIEMStream.objects.filter(team_id=member.team_id).first()
    return serialize_siem_stream(stream, member.team)


def save_siem_stream(member, endpoint_url, auth_token=None, fmt="json", enabled=True):
    if not is_enterprise_active(member.team):
        return None, "enterprise_only"
    url = (endpoint_url or "").strip()
    if not url.startswith("https://") or len(url) > 764:
        return None, "invalid_siem_stream"
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return None, "unsafe_source_url"
    fmt_clean = (fmt or "json").strip().lower()
    if fmt_clean not in (TeamSIEMStream.FORMAT_JSON, TeamSIEMStream.FORMAT_CEF):
        return None, "invalid_siem_stream"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if not is_enterprise_active(team):
            return None, "enterprise_only"
        stream = TeamSIEMStream.objects.filter(team_id=team.pk).first()
        if not stream:
            stream = TeamSIEMStream(team=team)
        stream.endpoint_url = url
        stream.format = fmt_clean
        stream.enabled = bool(enabled)
        if auth_token is not None and str(auth_token).strip():
            if not channel_secrets.available():
                return None, "channels_unavailable"
            sealed = channel_secrets.seal(str(auth_token).strip())
            if not sealed:
                return None, "channels_unavailable"
            stream.sealed_token = sealed
            stream.token_hint = _mask_token(str(auth_token).strip())
        stream.updated_by = member.user
        stream.save()
        TeamActivity.log(team, member.user, "siem_stream_changed", format=fmt_clean, enabled=stream.enabled)
    return serialize_siem_stream(stream, member.team), None


def delete_siem_stream(member):
    if not is_enterprise_active(member.team):
        return "enterprise_only"
    TeamSIEMStream.objects.filter(team_id=member.team_id).delete()
    TeamActivity.log(member.team, member.user, "siem_stream_changed", enabled=False)
    return None


def format_siem_payload(stream, event_dict):
    """Format an audit event as JSON or CEF (Common Event Format)."""
    if stream.format == TeamSIEMStream.FORMAT_CEF:
        action = str(event_dict.get("action") or "event").replace("|", " ")
        actor = str(event_dict.get("actor") or "system").replace("=", " ")
        return "CEF:0|NewsBlur|TeamAudit|1.0|%s|%s|3|suser=%s cs1Label=team_id cs1=%s" % (
            action,
            action,
            actor,
            stream.team_id,
        )
    return stdlib_json.dumps(event_dict)


def _dispatch_siem(stream, event_dict):
    headers = {
        "Content-Type": "text/plain" if stream.format == TeamSIEMStream.FORMAT_CEF else "application/json"
    }
    if stream.sealed_token:
        raw_token = channel_secrets.open_sealed(stream.sealed_token)
        if raw_token:
            headers["Authorization"] = "Bearer %s" % raw_token
    body = format_siem_payload(stream, event_dict)
    try:
        resp = safe_requests_request(
            "POST",
            stream.endpoint_url,
            data=body.encode("utf-8"),
            headers=headers,
            timeout=10,
            allow_redirects=False,
        )
        ok = 200 <= resp.status_code < 300
        if ok:
            return True, resp.status_code, ""
        if resp.is_redirect or 300 <= resp.status_code < 400:
            return False, resp.status_code, "Redirect blocked (HTTP %s)" % resp.status_code
        return False, resp.status_code, "HTTP %s" % resp.status_code
    except UnsafeUrlError:
        return False, None, "Blocked unsafe endpoint URL"
    except requests.Timeout:
        return False, None, "Request timed out"
    except requests.RequestException as exc:
        return False, None, "Connection error (%s)" % type(exc).__name__
    except Exception as exc:
        return False, None, "Delivery error (%s)" % type(exc).__name__


def test_siem_stream(member):
    if not is_enterprise_active(member.team):
        return None, "enterprise_only"
    stream = TeamSIEMStream.objects.filter(team_id=member.team_id).first()
    if not stream:
        return None, "not_found"
    event = {
        "event": "siem_test",
        "action": "siem_test",
        "team_id": member.team_id,
        "team_name": member.team.name,
        "actor": member.user.username,
        "timestamp": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    ok, status_code, err = _dispatch_siem(stream, event)
    stream.last_sent_date = datetime.datetime.now()
    stream.last_status_code = status_code
    stream.last_error = err
    if ok:
        stream.events_sent = int(stream.events_sent or 0) + 1
    stream.save(update_fields=["last_sent_date", "last_status_code", "last_error", "events_sent"])
    return {
        "ok": ok,
        "status_code": status_code,
        "error": err,
        "stream": serialize_siem_stream(stream, member.team),
    }, None


# ---------------------------------------------------------------------------
# Enterprise-Only: Sign-in History per Teammate
# ---------------------------------------------------------------------------


def record_sign_in_event(
    team, user, method="password", ip_address="", user_agent="", success=True, blocked_reason=""
):
    if not team:
        return None
    return TeamSignInEvent.objects.create(
        team=team,
        user=user,
        username=user.username if user else "",
        method=(method or "password")[:32],
        ip_address=(ip_address or "")[:64],
        user_agent=(user_agent or "")[:300],
        success=bool(success),
        blocked_reason=(blocked_reason or "")[:64],
    )


def list_sign_in_history(member, user_id=None, limit=100):
    if not is_enterprise_active(member.team):
        return None, "enterprise_only"
    qs = TeamSignInEvent.objects.filter(team_id=member.team_id).order_by("-created_date")
    if user_id not in (None, ""):
        try:
            qs = qs.filter(user_id=int(user_id))
        except (TypeError, ValueError):
            return None, "not_found"
    rows = qs[: max(1, min(200, int(limit or 100)))]
    return [
        {
            "id": r.pk,
            "user_id": r.user_id,
            "username": r.username,
            "method": r.method,
            "ip_address": r.ip_address,
            "user_agent": r.user_agent,
            "success": bool(r.success),
            "blocked_reason": r.blocked_reason,
            "created_at": int(r.created_date.timestamp()) if r.created_date else None,
        }
        for r in rows
    ], None


# ---------------------------------------------------------------------------
# Enterprise-Only: IP Allowlist (CIDR)
# ---------------------------------------------------------------------------


def parse_ip_allowlist(raw_cidrs):
    if isinstance(raw_cidrs, str):
        items = [p.strip() for p in re.split(r"[,;\n]+", raw_cidrs) if p.strip()]
    else:
        items = [str(p).strip() for p in (raw_cidrs or ()) if str(p).strip()]
    normalized = []
    seen = set()
    for item in items:
        try:
            net = ipaddress.ip_network(item, strict=False)
        except ValueError:
            return None, "invalid_ip_allowlist"
        norm = str(net)
        if norm not in seen:
            seen.add(norm)
            normalized.append(norm)
    if len(normalized) > MAX_IP_ALLOWLIST_ENTRIES:
        return None, "invalid_ip_allowlist"
    return normalized, None


def is_ip_allowed(team, client_ip):
    """Check whether `client_ip` is permitted by an active Enterprise team's IP allowlist.
    Empty allowlist or non-Enterprise team permits all IPs."""
    if not team or not is_enterprise_active(team) or not team.ip_allowlist:
        return True
    if not client_ip:
        return False
    try:
        addr = ipaddress.ip_address(str(client_ip).strip())
    except ValueError:
        return False
    for cidr in team.ip_allowlist:
        try:
            if addr in ipaddress.ip_network(cidr, strict=False):
                return True
        except ValueError:
            continue
    return False


def get_ip_allowlist(member):
    return {
        "eligible": is_enterprise_active(member.team),
        "cidrs": list(member.team.ip_allowlist or []),
        "enforced": bool(is_enterprise_active(member.team) and member.team.ip_allowlist),
    }


def save_ip_allowlist(member, raw_cidrs):
    if not is_enterprise_active(member.team):
        return None, "enterprise_only"
    cidrs, err = parse_ip_allowlist(raw_cidrs)
    if err:
        return None, err
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if not is_enterprise_active(team):
            return None, "enterprise_only"
        team.ip_allowlist = cidrs or None
        team.save(update_fields=["ip_allowlist"])
        TeamActivity.log(team, member.user, "ip_allowlist_changed", count=len(cidrs))
    member.team = team
    return get_ip_allowlist(member), None


# ---------------------------------------------------------------------------
# Enterprise-Only: Data Retention Policy
# ---------------------------------------------------------------------------


def get_retention_policy(member):
    return {
        "eligible": is_enterprise_active(member.team),
        "retention_days": member.team.retention_days,
        "min_days": MIN_RETENTION_DAYS,
        "max_days": MAX_RETENTION_DAYS,
    }


def save_retention_policy(member, retention_days):
    if not is_enterprise_active(member.team):
        return None, "enterprise_only"
    if retention_days in (None, "", "0", 0, "forever"):
        days_val = None
    else:
        try:
            days_val = int(retention_days)
        except (TypeError, ValueError):
            return None, "invalid_retention_days"
        if not (MIN_RETENTION_DAYS <= days_val <= MAX_RETENTION_DAYS):
            return None, "invalid_retention_days"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if not is_enterprise_active(team):
            return None, "enterprise_only"
        team.retention_days = days_val
        team.save(update_fields=["retention_days"])
        TeamActivity.log(team, member.user, "retention_policy_changed", retention_days=days_val)
    member.team = team
    return get_retention_policy(member), None


def enforce_team_retention(team, now=None):
    """Prune expired records for one Enterprise team with `retention_days` configured."""
    if not is_enterprise_active(team) or not team.retention_days:
        return {"pruned": 0}
    now = now or datetime.datetime.utcnow()
    cutoff = now - datetime.timedelta(days=int(team.retention_days))
    pruned = 0
    pruned += TeamActivity.objects.filter(team_id=team.pk, created_date__lt=cutoff).delete()[0]
    pruned += TeamFolderAskHistory.objects.filter(team_id=team.pk, created_date__lt=cutoff).delete()[0]
    pruned += TeamDigestSend.objects.filter(team_id=team.pk, sent_date__lt=cutoff).delete()[0]
    pruned += TeamSignInEvent.objects.filter(team_id=team.pk, created_date__lt=cutoff).delete()[0]
    pruned += TeamStoryTranscript.objects.filter(team_id=team.pk, created_date__lt=cutoff).delete()[0]
    return {"pruned": pruned}


def enforce_all_teams_retention(now=None):
    total = 0
    for team in Team.objects.filter(
        status=Team.STATUS_ACTIVE,
        plan=Team.PLAN_TEAM_ENTERPRISE,
        retention_days__isnull=False,
    ).iterator():
        total += enforce_team_retention(team, now=now)["pruned"]
    return {"pruned": total}


# ---------------------------------------------------------------------------
# Enterprise-Only: Full Team Export (.zip)
# ---------------------------------------------------------------------------


def build_full_team_export_zip(member):
    """Create a complete Enterprise team export ZIP containing JSON data, OPML 2.0 feeds, and audit CSV.
    Strictly excludes all sealed secrets, API keys, webhook secrets, and private personal feeds."""
    if not is_enterprise_active(member.team):
        return None, None, "enterprise_only"

    team = member.team
    opml_xml, _, _ = imports.export_team_opml(member)
    audit_csv, _, _ = export_audit_log_csv(member, days=3650)
    sign_ins, _ = list_sign_in_history(member, limit=200)

    seats = [
        {
            "user_id": m.user_id,
            "username": m.user.username,
            "role": m.role,
            "joined_at": int(m.joined_date.timestamp()) if m.joined_date else None,
        }
        for m in TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user")
        .order_by("user__username")
    ]
    team_meta = {
        "team_id": team.pk,
        "name": team.name,
        "slug": team.slug,
        "plan": team.plan,
        "exported_at": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "retention_days": team.retention_days,
        "ip_allowlist": list(team.ip_allowlist or []),
        "members": seats,
        "groups": groups_workspaces.list_groups(member)["groups"],
        "workspaces": groups_workspaces.list_workspaces(member),
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("team.json", stdlib_json.dumps(team_meta, indent=2))
        zf.writestr("folders.opml", opml_xml or "")
        zf.writestr("audit_log.csv", audit_csv or b"")
        zf.writestr("digests.json", stdlib_json.dumps(digests.list_digests(member), indent=2))
        zf.writestr(
            "saved_searches.json",
            stdlib_json.dumps(search_trackers.list_saved_searches(member), indent=2),
        )
        zf.writestr(
            "entity_trackers.json",
            stdlib_json.dumps(search_trackers.list_entity_trackers(member, include_counts=False), indent=2),
        )
        zf.writestr("sign_in_history.json", stdlib_json.dumps(sign_ins or [], indent=2))

    TeamActivity.log(team, member.user, "full_team_exported")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", team.name).strip("-").lower() or "team"
    filename = "%s-full-export-%s.zip" % (slug, datetime.date.today().isoformat())
    return buf.getvalue(), filename, None
