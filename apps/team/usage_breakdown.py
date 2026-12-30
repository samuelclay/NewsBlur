"""Pooled AI usage and Pooled Listen hours breakdown per teammate (Step 22: Search and AI, Section 16).

Aggregates team-pooled usage across all active (and recently active) team seats:
- Ask AI requests (`MAskAIUsage`, daily pooled cap + window counts per teammate)
- Transcriptions (`MAITranscriptionUsage`, counts + duration minutes per teammate)
- LLM feature spend (`MLLMCost`, tokens + USD cost per teammate & feature)
- AI credits pool summary (`apps/analyzer/ai_credits.py`) + BYOK status
- Pooled Listen hours (`MListenUsage` & `ListenUsageTracker`, weekly pooled 10h Pro allowance, fresh vs cached
  seconds and percentage share per teammate)."""

import datetime

from apps.analyzer import ai_credits
from apps.ask_ai.models import MAITranscriptionUsage, MAskAIUsage
from apps.ask_ai.usage import AskAIUsageTracker
from apps.listen.models import MListenUsage
from apps.listen.usage import PRO_WEEKLY_SECONDS, ListenUsageTracker
from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.team.models import TeamAIKey, TeamMember, team_scope, usage_query


def _format_hours_minutes(seconds):
    total_mins = int(round(max(0, float(seconds or 0)) / 60.0))
    hours, mins = divmod(total_mins, 60)
    if hours:
        return "%dh %dm" % (hours, mins)
    return "%dm" % mins


def build_usage_breakdown(member, days=30):
    """Build pooled AI usage and pooled Listen hours with per-teammate breakdowns for `member.team`."""
    team = member.team
    days_int = max(1, min(90, int(days or 30)))
    now = datetime.datetime.utcnow()
    since = now - datetime.timedelta(days=days_int)
    today_since = now - datetime.timedelta(hours=24)
    week_since = now - datetime.timedelta(days=7)

    seats = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user")
        .order_by("user__username")
    )
    user_map = {s.user_id: s.user.username for s in seats}
    owner_user = team.owner or member.user
    scope = team_scope(owner_user)
    member_ids = list(user_map.keys())

    # 1. Pooled Ask AI requests & Transcriptions over `days_int` window + last 24h.
    ask_q = (
        usage_query(scope, owner_user.pk, since, "created_at")
        if scope
        else {"user_id": {"$in": member_ids}, "created_at": {"$gte": since}}
    )
    ask_rows = list(MAskAIUsage.objects(__raw__=ask_q))
    ask_today = 0
    ask_by_user = {}
    for row in ask_rows:
        if getattr(row, "over_quota", False):
            continue
        uid = row.user_id
        b = ask_by_user.setdefault(uid, {"total": 0, "live": 0, "cached": 0, "today": 0})
        b["total"] += 1
        if getattr(row, "source", "live") == "cache":
            b["cached"] += 1
        else:
            b["live"] += 1
        if row.created_at and row.created_at >= today_since:
            b["today"] += 1
            ask_today += 1

    tr_q = (
        usage_query(scope, owner_user.pk, since, "created_at")
        if scope
        else {"user_id": {"$in": member_ids}, "created_at": {"$gte": since}}
    )
    tr_rows = list(MAITranscriptionUsage.objects(__raw__=tr_q))
    tr_by_user = {}
    for row in tr_rows:
        uid = row.user_id
        b = tr_by_user.setdefault(uid, {"count": 0, "minutes": 0.0})
        b["count"] += 1
        b["minutes"] += float(getattr(row, "duration_seconds", 0) or 0) / 60.0

    # 2. Pooled LLM feature spend (tokens & cost USD) from MLLMCost.
    cost_q = (
        usage_query(scope, owner_user.pk, since, "timestamp")
        if scope
        else {"user_id": {"$in": member_ids}, "timestamp": {"$gte": since}}
    )
    cost_rows = list(MLLMCost.objects(__raw__=cost_q))
    llm_by_user = {}
    llm_by_feature = {}
    total_cost_usd = 0.0
    total_tokens = 0
    for row in cost_rows:
        uid = row.user_id
        cost = float(getattr(row, "cost_usd", 0.0) or 0.0)
        toks = int(getattr(row, "input_tokens", 0) or 0) + int(getattr(row, "output_tokens", 0) or 0)
        feat = getattr(row, "feature", "other") or "other"
        total_cost_usd += cost
        total_tokens += toks
        if uid:
            ub = llm_by_user.setdefault(uid, {"calls": 0, "tokens": 0, "cost_usd": 0.0})
            ub["calls"] += 1
            ub["tokens"] += toks
            ub["cost_usd"] += cost
        fb = llm_by_feature.setdefault(feat, {"feature": feat, "calls": 0, "tokens": 0, "cost_usd": 0.0})
        fb["calls"] += 1
        fb["tokens"] += toks
        fb["cost_usd"] += cost

    # 3. Pooled Listen hours (weekly Pro pool = 10h + window breakdown per teammate).
    listen_q = (
        usage_query(scope, owner_user.pk, since, "created_at")
        if scope
        else {"user_id": {"$in": member_ids}, "created_at": {"$gte": since}}
    )
    listen_rows = list(MListenUsage.objects(__raw__=listen_q))
    listen_by_user = {}
    total_fresh_window = 0.0
    total_cached_window = 0.0
    week_fresh = 0.0
    for row in listen_rows:
        if getattr(row, "kind", "segment") in ("reset", "denied"):
            continue
        uid = row.user_id
        dur = float(getattr(row, "seconds", 0) or 0)
        is_cached = bool(getattr(row, "cached", False))
        lb = listen_by_user.setdefault(
            uid, {"fresh_seconds": 0.0, "cached_seconds": 0.0, "stories": 0, "week_fresh_seconds": 0.0}
        )
        lb["stories"] += 1
        if is_cached:
            lb["cached_seconds"] += dur
            total_cached_window += dur
        else:
            lb["fresh_seconds"] += dur
            total_fresh_window += dur
            if row.created_at and row.created_at >= week_since:
                lb["week_fresh_seconds"] += dur
                week_fresh += dur

    # Team AI credits snapshot & BYOK info.
    owner_profile = Profile.objects.filter(user_id=owner_user.pk).first()
    credits_snap = None
    if owner_profile:
        try:
            credits_snap = ai_credits.state(owner_profile.credits_profile)
        except Exception:
            credits_snap = None
    credits_data = credits_snap.get("usage_credits", credits_snap) if isinstance(credits_snap, dict) else {}

    active_byok = list(
        TeamAIKey.objects.filter(team_id=team.pk, enabled=True).values_list("provider", flat=True)
    )

    # Assemble unified per-teammate rows covering all active members (plus any former seat with usage).
    all_uids = list(
        dict.fromkeys(
            member_ids + list(ask_by_user.keys()) + list(llm_by_user.keys()) + list(listen_by_user.keys())
        )
    )
    ai_members = []
    listen_members = []
    total_ask_window = sum(v["total"] for v in ask_by_user.values())
    listen_denom = max(1.0, total_fresh_window + total_cached_window)

    for uid in all_uids:
        username = user_map.get(uid) or ("user-%s" % uid)
        ab = ask_by_user.get(uid, {})
        tb = tr_by_user.get(uid, {})
        cb = llm_by_user.get(uid, {})
        ask_cnt = ab.get("total", 0)
        ai_members.append(
            {
                "user_id": uid,
                "username": username,
                "ask_ai_requests": ask_cnt,
                "ask_ai_today": ab.get("today", 0),
                "transcriptions": tb.get("count", 0),
                "transcription_minutes": round(tb.get("minutes", 0.0), 1),
                "llm_calls": cb.get("calls", 0),
                "tokens": cb.get("tokens", 0),
                "cost_usd": round(cb.get("cost_usd", 0.0), 4),
                "share_pct": round(100.0 * ask_cnt / total_ask_window, 1) if total_ask_window else 0.0,
            }
        )

        lb = listen_by_user.get(uid, {})
        fresh_s = lb.get("fresh_seconds", 0.0)
        cached_s = lb.get("cached_seconds", 0.0)
        tot_s = fresh_s + cached_s
        listen_members.append(
            {
                "user_id": uid,
                "username": username,
                "stories": lb.get("stories", 0),
                "fresh_seconds": int(round(fresh_s)),
                "cached_seconds": int(round(cached_s)),
                "total_seconds": int(round(tot_s)),
                "total_label": _format_hours_minutes(tot_s),
                "fresh_label": _format_hours_minutes(fresh_s),
                "week_fresh_seconds": int(round(lb.get("week_fresh_seconds", 0.0))),
                "share_pct": round(100.0 * tot_s / listen_denom, 1)
                if (total_fresh_window + total_cached_window) > 0
                else 0.0,
            }
        )

    ai_members.sort(key=lambda r: (r["ask_ai_requests"], r["llm_calls"], r["username"]), reverse=True)
    listen_members.sort(key=lambda r: (r["total_seconds"], r["stories"], r["username"]), reverse=True)

    # Weekly Listen allowance status.
    allowance_seconds = PRO_WEEKLY_SECONDS
    used_week_seconds = int(round(week_fresh))
    if owner_profile:
        try:
            tracker = ListenUsageTracker(owner_user)
            allowance_seconds = tracker.allowance_limit or PRO_WEEKLY_SECONDS
        except Exception:
            pass
    remaining_week_seconds = max(0, allowance_seconds - used_week_seconds)

    return {
        "days": days_int,
        "byok_active": bool(active_byok),
        "byok_providers": active_byok,
        "ai": {
            "daily_limit": AskAIUsageTracker.DAILY_LIMIT_ARCHIVE,
            "today_used": ask_today,
            "window_requests": total_ask_window,
            "window_transcriptions": len(tr_rows),
            "window_tokens": total_tokens,
            "window_cost_usd": round(total_cost_usd, 4),
            "credits": {
                "included": credits_data.get("included", 0),
                "used": credits_data.get("used", 0),
                "remaining": credits_data.get("remaining", 0),
                "is_paused": bool(credits_data.get("is_paused", False)),
                "pause_reason": credits_data.get("pause_reason"),
            },
            "by_feature": sorted(
                [
                    {
                        "feature": f["feature"],
                        "calls": f["calls"],
                        "tokens": f["tokens"],
                        "cost_usd": round(f["cost_usd"], 4),
                    }
                    for f in llm_by_feature.values()
                ],
                key=lambda x: x["calls"],
                reverse=True,
            ),
            "teammates": ai_members,
        },
        "listen": {
            "weekly_allowance_seconds": int(allowance_seconds),
            "weekly_allowance_label": _format_hours_minutes(allowance_seconds),
            "weekly_used_seconds": used_week_seconds,
            "weekly_used_label": _format_hours_minutes(used_week_seconds),
            "weekly_remaining_seconds": int(remaining_week_seconds),
            "weekly_remaining_label": _format_hours_minutes(remaining_week_seconds),
            "weekly_pct": round(
                100.0 * min(used_week_seconds, allowance_seconds) / max(1, allowance_seconds), 1
            ),
            "window_fresh_seconds": int(round(total_fresh_window)),
            "window_cached_seconds": int(round(total_cached_window)),
            "window_total_label": _format_hours_minutes(total_fresh_window + total_cached_window),
            "teammates": listen_members,
        },
    }
