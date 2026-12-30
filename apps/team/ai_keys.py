"""Bring Your Own AI Key (BYOK) management and team LLM routing (Step 22: Search and AI, Section 16).

Decisions locked in with Sam:
- Supports Anthropic, OpenAI, Google Gemini, and xAI keys encrypted at rest via `channel_secrets.seal`
  (MultiFernet with `settings.TEAM_CHANNEL_KEYS`).
- Strictly write-only: plaintext keys are NEVER returned in any API payload or logged. Only a masked `key_hint`
  (e.g., `sk-ant-...9a4f`) is stored and returned.
- Available on all active team plans (Premium Team & Premium Team Enterprise) and editable by any active teammate
  under the flat-team principle."""

import datetime

import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction

from apps.analyzer import ai_credits
from apps.ask_ai.usage import AskAIUsageTracker
from apps.profile.models import Profile
from apps.team import channel_secrets
from apps.team.models import Team, TeamActivity, TeamAIKey
from utils.llm_costs import LLMCostTracker


class TeamAIQuotaExceeded(Exception):
    """Raised when a non-BYOK team LLM call exceeds the team's pooled Ask AI quota or AI credits."""

    def __init__(self, message="Team Ask AI quota exceeded.", reason="ai_quota_exceeded"):
        super().__init__(message)
        self.reason = reason


PROVIDER_META = {
    TeamAIKey.PROVIDER_ANTHROPIC: {
        "display_name": "Anthropic",
        "default_model": "claude-haiku-4-5",
        "prefixes": ("sk-ant-",),
        "test_url": "https://api.anthropic.com/v1/models",
    },
    TeamAIKey.PROVIDER_OPENAI: {
        "display_name": "OpenAI",
        "default_model": "gpt-4o-mini",
        "prefixes": ("sk-",),
        "test_url": "https://api.openai.com/v1/models",
    },
    TeamAIKey.PROVIDER_GOOGLE: {
        "display_name": "Google Gemini",
        "default_model": "gemini-2.0-flash",
        "prefixes": ("AIza",),
        "test_url": "https://generativelanguage.googleapis.com/v1beta/models",
    },
    TeamAIKey.PROVIDER_XAI: {
        "display_name": "xAI",
        "default_model": "grok-3-mini",
        "prefixes": ("xai-",),
        "test_url": "https://api.x.ai/v1/models",
    },
}


def mask_key_hint(raw_key):
    clean = (raw_key or "").strip()
    if len(clean) <= 10:
        return "••••"
    return "%s...%s" % (clean[:6], clean[-4:])


def serialize_ai_key(row):
    meta = PROVIDER_META.get(row.provider, {})
    return {
        "id": row.pk,
        "provider": row.provider,
        "provider_name": meta.get("display_name", row.provider),
        "key_hint": row.key_hint,
        "label": row.label,
        "enabled": bool(row.enabled),
        "is_default": bool(row.is_default),
        "last_tested_at": int(row.last_tested_date.timestamp()) if row.last_tested_date else None,
        "last_test_ok": row.last_test_ok,
        "last_test_error": row.last_test_error or "",
        "updated_by": row.updated_by.username if row.updated_by else None,
        "updated_at": int(row.updated_date.timestamp()) if row.updated_date else None,
    }


def list_ai_keys(member):
    rows = (
        TeamAIKey.objects.filter(team_id=member.team_id)
        .select_related("updated_by")
        .order_by("-is_default", "provider")
    )
    return {
        "available": channel_secrets.available(),
        "can_edit": member.team.status == Team.STATUS_ACTIVE,
        "providers": [
            {"provider": k, "display_name": v["display_name"], "default_model": v["default_model"]}
            for k, v in PROVIDER_META.items()
        ],
        "keys": [serialize_ai_key(r) for r in rows],
    }


def save_ai_key(member, provider, api_key="", label="", enabled=True, is_default=False):
    """Create or update an encrypted BYOK key for `provider`. Write-only: never returns plaintext."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    if not channel_secrets.available():
        return None, "ai_keys_unavailable"
    prov = (provider or "").strip().lower()
    if prov not in PROVIDER_META:
        return None, "invalid_ai_key"

    raw_key = (api_key or "").strip()
    if raw_key and (len(raw_key) < 12 or len(raw_key) > 512 or any(c.isspace() for c in raw_key)):
        return None, "invalid_ai_key"

    clean_label = " ".join((label or "").split())[:80]

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        existing = TeamAIKey.objects.filter(team_id=team.pk, provider=prov).first()
        if not existing and not raw_key:
            return None, "invalid_ai_key"

        if is_default:
            TeamAIKey.objects.filter(team_id=team.pk, is_default=True).exclude(provider=prov).update(
                is_default=False
            )

        if existing:
            row = existing
            if raw_key:
                sealed = channel_secrets.seal(raw_key)
                if not sealed:
                    return None, "ai_keys_unavailable"
                row.sealed_key = sealed
                row.key_hint = mask_key_hint(raw_key)
                row.last_test_ok = None
                row.last_test_error = ""
            if label is not None:
                row.label = clean_label
            row.enabled = bool(enabled)
            row.is_default = bool(is_default) if is_default else row.is_default
            row.updated_by = member.user
            row.save()
        else:
            sealed = channel_secrets.seal(raw_key)
            if not sealed:
                return None, "ai_keys_unavailable"
            make_default = bool(is_default) or not TeamAIKey.objects.filter(team_id=team.pk).exists()
            row = TeamAIKey.objects.create(
                team=team,
                provider=prov,
                sealed_key=sealed,
                key_hint=mask_key_hint(raw_key),
                label=clean_label or PROVIDER_META[prov]["display_name"],
                enabled=bool(enabled),
                is_default=make_default,
                updated_by=member.user,
            )

        TeamActivity.log(
            team,
            member.user,
            "ai_key_saved",
            provider=prov,
            provider_name=PROVIDER_META[prov]["display_name"],
            enabled=row.enabled,
        )
    return serialize_ai_key(row), None


def delete_ai_key(member, provider):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    prov = (provider or "").strip().lower()
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        row = TeamAIKey.objects.filter(team_id=team.pk, provider=prov).first()
        if not row:
            return "not_found"
        row.delete()
        TeamActivity.log(
            team,
            member.user,
            "ai_key_removed",
            provider=prov,
            provider_name=PROVIDER_META.get(prov, {}).get("display_name", prov),
        )
    return None


def _ping_provider_key(provider, raw_key):
    """Lightweight authenticated GET /models check against the provider API."""
    meta = PROVIDER_META[provider]
    try:
        if provider == TeamAIKey.PROVIDER_ANTHROPIC:
            resp = requests.get(
                meta["test_url"],
                headers={"x-api-key": raw_key, "anthropic-version": "2023-06-01"},
                timeout=10,
            )
        elif provider == TeamAIKey.PROVIDER_GOOGLE:
            resp = requests.get(
                meta["test_url"],
                headers={"x-goog-api-key": raw_key},
                timeout=10,
            )
        else:
            resp = requests.get(
                meta["test_url"],
                headers={"Authorization": "Bearer %s" % raw_key},
                timeout=10,
            )
        if resp.status_code == 200:
            return True, ""
        return False, "Provider returned HTTP %s" % resp.status_code
    except requests.Timeout:
        return False, "Connection timed out"
    except requests.RequestException as exc:
        return False, "Connection failed (%s)" % type(exc).__name__
    except Exception as exc:
        return False, "Provider check failed (%s)" % type(exc).__name__


def test_ai_key(member, provider):
    """Verify a stored BYOK key against its provider API without exposing the key."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    prov = (provider or "").strip().lower()
    row = TeamAIKey.objects.filter(team_id=member.team_id, provider=prov).first()
    if not row:
        return None, "not_found"
    raw_key = channel_secrets.open_sealed(row.sealed_key)
    if not raw_key:
        return None, "ai_keys_unavailable"
    ok, err = _ping_provider_key(prov, raw_key)
    row.last_tested_date = datetime.datetime.now()
    row.last_test_ok = ok
    row.last_test_error = err
    row.save(update_fields=["last_tested_date", "last_test_ok", "last_test_error"])
    return serialize_ai_key(row), None


def resolve_team_llm(team, preferred_provider=None):
    """Resolve the active LLM credentials for `team`: prefers an active BYOK TeamAIKey (default key first),
    falling back to NewsBlur's configured settings keys.
    Returns `(provider, model_id, api_key, used_byok)` or `(None, None, None, False)`."""
    if team and channel_secrets.available():
        qs = TeamAIKey.objects.filter(team_id=team.pk, enabled=True).order_by("-is_default", "pk")
        keys = list(qs)
        if preferred_provider:
            keys.sort(key=lambda r: (0 if r.provider == preferred_provider else 1, 0 if r.is_default else 1))
        for row in keys:
            raw = channel_secrets.open_sealed(row.sealed_key)
            if raw:
                return row.provider, PROVIDER_META[row.provider]["default_model"], raw, True

    if getattr(settings, "ANTHROPIC_API_KEY", None):
        return "anthropic", "claude-haiku-4-5", settings.ANTHROPIC_API_KEY, False
    if getattr(settings, "OPENAI_API_KEY", None):
        return "openai", "gpt-4o-mini", settings.OPENAI_API_KEY, False
    if getattr(settings, "GOOGLE_GEMINI_API_KEY", None):
        return "google", "gemini-2.0-flash", settings.GOOGLE_GEMINI_API_KEY, False
    if getattr(settings, "XAI_API_KEY", None):
        return "xai", "grok-3-mini", settings.XAI_API_KEY, False
    return None, None, None, False


def _resolve_quota_user(team, actor_id=None):
    if actor_id:
        user = User.objects.select_related("profile").filter(pk=actor_id).first()
        if user:
            return user
    if team and team.owner_id:
        return User.objects.select_related("profile").filter(pk=team.owner_id).first()
    return None


def check_non_byok_quota(team, feature="team_ask", actor_id=None, story_hash=""):
    """Check the team's pooled Ask AI quota and owner AI credits before spending NewsBlur's LLM key.
    Returns the AskAIUsageTracker to record usage against on success, or raises TeamAIQuotaExceeded."""
    actor_user = _resolve_quota_user(team, actor_id=actor_id)
    if not actor_user:
        return None

    tracker = AskAIUsageTracker(actor_user)
    can_use, limit_message = tracker.can_use()
    if not can_use:
        tracker.record_denied(question_id=feature, story_hash=story_hash or "")
        raise TeamAIQuotaExceeded(limit_message or "Team Ask AI quota exceeded.")

    owner_profile = (
        Profile.objects.filter(user_id=team.owner_id).first()
        if team and team.owner_id
        else getattr(actor_user, "profile", None)
    )
    credits_profile = owner_profile.credits_profile if owner_profile else None
    if credits_profile and not ai_credits.can_run(credits_profile):
        tracker.record_denied(question_id=feature, story_hash=story_hash or "")
        raise TeamAIQuotaExceeded("Team AI credits are paused for this month.")

    return tracker


def call_team_llm(
    team,
    messages,
    max_tokens=700,
    feature="team_ask",
    actor_id=None,
    preferred_provider=None,
    story_hash="",
):
    """Invoke the resolved LLM provider (BYOK if configured, else NewsBlur's key).
    When using NewsBlur's key (used_byok=False), checks and charges the team's pooled Ask AI quota
    and owner AI credits before calling the provider, raising TeamAIQuotaExceeded when over quota.
    Returns `(text, model_id, used_byok)` or `(None, '', False)` when no provider succeeds."""
    provider, model_id, api_key, used_byok = resolve_team_llm(team, preferred_provider=preferred_provider)
    if not provider or not api_key:
        return None, "", False

    quota_tracker = None
    if not used_byok:
        quota_tracker = check_non_byok_quota(team, feature=feature, actor_id=actor_id, story_hash=story_hash)

    system_parts = [m["content"] for m in messages if m.get("role") == "system"]
    user_messages = [m for m in messages if m.get("role") != "system"]
    text = ""
    in_tok = 0
    out_tok = 0

    try:
        if provider == "anthropic":
            resp = requests.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model_id,
                    "max_tokens": max_tokens,
                    "system": "\n\n".join(system_parts),
                    "messages": user_messages,
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            text = "".join(
                b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"
            ).strip()
            usage = data.get("usage") or {}
            in_tok = int(usage.get("input_tokens", 0))
            out_tok = int(usage.get("output_tokens", 0))
        elif provider in ("openai", "xai"):
            endpoint = (
                "https://api.x.ai/v1/chat/completions"
                if provider == "xai"
                else "https://api.openai.com/v1/chat/completions"
            )
            resp = requests.post(
                endpoint,
                headers={"Authorization": "Bearer %s" % api_key, "Content-Type": "application/json"},
                json={"model": model_id, "max_tokens": max_tokens, "messages": messages},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            text = (data.get("choices", [{}])[0].get("message", {}).get("content") or "").strip()
            usage = data.get("usage") or {}
            in_tok = int(usage.get("prompt_tokens", 0))
            out_tok = int(usage.get("completion_tokens", 0))
        elif provider == "google":
            endpoint = "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model_id
            combined = "\n\n".join(system_parts + [m["content"] for m in user_messages])
            resp = requests.post(
                endpoint,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": combined}]}],
                    "generationConfig": {"maxOutputTokens": max_tokens},
                },
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts).strip()
            usage = data.get("usageMetadata") or {}
            in_tok = int(usage.get("promptTokenCount", 0))
            out_tok = int(usage.get("candidatesTokenCount", 0))
    except Exception:
        return None, "", used_byok

    if text:
        if quota_tracker is not None:
            quota_tracker.record_usage(question_id=feature, story_hash=story_hash or "", cached=False)
        LLMCostTracker.record_usage(
            provider=provider,
            model=model_id,
            feature=feature,
            input_tokens=in_tok or 300,
            output_tokens=out_tok or 150,
            user_id=actor_id or (team.owner_id if team else None),
            metadata={"team_id": team.pk if team else None, "used_byok": used_byok},
        )
        return text, model_id, used_byok
    return None, "", used_byok
