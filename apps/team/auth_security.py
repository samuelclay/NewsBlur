"""Premium Team Google Workspace & Microsoft Entra OIDC sign-in + Built-in TOTP 2FA (RFC 6238)
(Step 23: Admin and security, Section 17).

- Sign in with Google Workspace or Microsoft Entra ID for Premium Team (and Team Enterprise): stores the chosen
  preset (`google` / `microsoft`), optional work email domain restriction, and optional Microsoft tenant ID,
  exposing the canonical OIDC discovery endpoint.
- Built-in TOTP Authenticator App 2FA: pure-Python RFC 6238 HMAC-SHA1 (zero extra dependencies), Fernet-sealed
  Base32 secret via `channel_secrets.seal`, 8 SHA-256-hashed one-time recovery codes, replay-step guard, and
  team-level `require_two_factor` policy with per-teammate enrollment compliance status."""

import base64
import datetime
import hashlib
import hmac
import re
import secrets
import struct
import time
import urllib.parse

from django.db import transaction

from apps.team import channel_secrets
from apps.team.models import Team, TeamActivity, TeamMember, UserTwoFactor

SOCIAL_OIDC_PROVIDERS = {
    "google": {
        "display_name": "Google Workspace",
        "issuer": "https://accounts.google.com",
        "discovery_url": "https://accounts.google.com/.well-known/openid-configuration",
    },
    "microsoft": {
        "display_name": "Microsoft Entra ID",
        "issuer": "https://login.microsoftonline.com/{tenant}/v2.0",
        "discovery_url": "https://login.microsoftonline.com/{tenant}/v2.0/.well-known/openid-configuration",
    },
}

DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
TENANT_RE = re.compile(r"^[A-Za-z0-9._-]{2,120}$")
TOTP_STEP_SECONDS = 30
TOTP_DIGITS = 6
RECOVERY_CODE_COUNT = 8


# ---------------------------------------------------------------------------
# Pure-Python RFC 6238 TOTP + Recovery Codes
# ---------------------------------------------------------------------------


def generate_totp_secret():
    """Return a 160-bit Base32 secret (no padding) compatible with all Authenticator apps."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret, for_time=None, step=TOTP_STEP_SECONDS, digits=TOTP_DIGITS):
    """Compute the 6-digit RFC 6238 HMAC-SHA1 TOTP code for `for_time` (Unix seconds)."""
    padded = secret.strip().upper()
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    counter = int((time.time() if for_time is None else for_time) // step)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(code_int).zfill(digits), counter


def verify_totp_code(secret, code, for_time=None, window=1, last_used_step=None):
    """Verify a 6-digit TOTP code within +/- `window` steps and reject replayed time steps.
    Returns `(ok, matched_step)`."""
    clean = re.sub(r"[\s-]+", "", str(code or ""))
    if not clean.isdigit() or len(clean) != TOTP_DIGITS:
        return False, None
    now_ts = time.time() if for_time is None else float(for_time)
    for delta in range(-window, window + 1):
        expected, step = totp_code(secret, for_time=now_ts + delta * TOTP_STEP_SECONDS)
        if hmac.compare_digest(clean, expected):
            if last_used_step is not None and step <= last_used_step:
                return False, None
            return True, step
    return False, None


def build_otpauth_uri(user, secret, issuer="NewsBlur"):
    label = urllib.parse.quote("%s:%s" % (issuer, user.email or user.username))
    params = urllib.parse.urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": TOTP_DIGITS,
            "period": TOTP_STEP_SECONDS,
        }
    )
    return "otpauth://totp/%s?%s" % (label, params)


def _hash_recovery_code(raw_code):
    norm = re.sub(r"[^A-Za-z0-9]", "", str(raw_code or "")).upper()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def _generate_recovery_codes():
    codes = []
    hashes = []
    for _ in range(RECOVERY_CODE_COUNT):
        raw = secrets.token_hex(4).upper()
        formatted = "%s-%s" % (raw[:4], raw[4:])
        codes.append(formatted)
        hashes.append(_hash_recovery_code(formatted))
    return codes, hashes


def start_two_factor_enrollment(user):
    """Begin TOTP 2FA setup for `user`, sealing the secret via Fernet and returning the one-time setup URI."""
    if not channel_secrets.available():
        return None, "two_factor_unavailable"
    secret = generate_totp_secret()
    sealed = channel_secrets.seal(secret)
    if not sealed:
        return None, "two_factor_unavailable"
    row, _ = UserTwoFactor.objects.update_or_create(
        user=user,
        defaults={
            "sealed_secret": sealed,
            "enabled": False,
            "verified_date": None,
            "last_used_step": None,
            "recovery_code_hashes": [],
        },
    )
    return {
        "enabled": False,
        "secret": secret,
        "otpauth_uri": build_otpauth_uri(user, secret),
    }, None


def confirm_two_factor_enrollment(user, code, for_time=None):
    """Confirm TOTP enrollment with a valid 6-digit code and return 8 one-time recovery codes."""
    row = UserTwoFactor.objects.filter(user=user).first()
    if not row:
        return None, "two_factor_not_started"
    secret = channel_secrets.open_sealed(row.sealed_secret)
    if not secret:
        return None, "two_factor_unavailable"
    ok, step = verify_totp_code(secret, code, for_time=for_time, last_used_step=row.last_used_step)
    if not ok:
        return None, "invalid_two_factor_code"
    codes, hashes = _generate_recovery_codes()
    row.enabled = True
    row.verified_date = datetime.datetime.now()
    row.last_used_step = step
    row.recovery_code_hashes = hashes
    row.save(
        update_fields=["enabled", "verified_date", "last_used_step", "recovery_code_hashes", "updated_date"]
    )
    return {"enabled": True, "recovery_codes": codes, "recovery_codes_remaining": len(hashes)}, None


def verify_two_factor_login(user, code, for_time=None):
    """Verify a TOTP code OR consume a one-time recovery code for `user`."""
    row = UserTwoFactor.objects.filter(user=user, enabled=True).first()
    if not row:
        return True, None
    secret = channel_secrets.open_sealed(row.sealed_secret)
    if secret:
        ok, step = verify_totp_code(secret, code, for_time=for_time, last_used_step=row.last_used_step)
        if ok:
            row.last_used_step = step
            row.save(update_fields=["last_used_step", "updated_date"])
            return True, "totp"
    candidate_hash = _hash_recovery_code(code)
    hashes = list(row.recovery_code_hashes or [])
    if candidate_hash in hashes:
        hashes.remove(candidate_hash)
        row.recovery_code_hashes = hashes
        row.save(update_fields=["recovery_code_hashes", "updated_date"])
        return True, "recovery_code"
    return False, "invalid_two_factor_code"


def disable_two_factor(user, code, for_time=None):
    """Disable 2FA for `user` after verifying their current TOTP or recovery code."""
    row = UserTwoFactor.objects.filter(user=user, enabled=True).first()
    if not row:
        return "not_found"
    ok, _ = verify_two_factor_login(user, code, for_time=for_time)
    if not ok:
        return "invalid_two_factor_code"
    row.delete()
    return None


# ---------------------------------------------------------------------------
# Team Auth Policy (Google / Microsoft OIDC + Require 2FA)
# ---------------------------------------------------------------------------


def get_team_auth_settings(member):
    team = member.team
    seats = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user")
        .order_by("user__username")
    )
    enrolled_uids = set(
        UserTwoFactor.objects.filter(user_id__in=[s.user_id for s in seats], enabled=True).values_list(
            "user_id", flat=True
        )
    )
    viewer_tf = UserTwoFactor.objects.filter(user_id=member.user_id).first()

    prov = team.social_oidc_provider or ""
    tenant = team.social_oidc_tenant_id or "common"
    discovery_url = ""
    if prov in SOCIAL_OIDC_PROVIDERS:
        discovery_url = SOCIAL_OIDC_PROVIDERS[prov]["discovery_url"].replace("{tenant}", tenant)

    compliance_rows = [
        {
            "user_id": s.user_id,
            "username": s.user.username,
            "two_factor_enabled": s.user_id in enrolled_uids,
        }
        for s in seats
    ]
    return {
        "can_edit": team.status == Team.STATUS_ACTIVE,
        "two_factor_available": channel_secrets.available(),
        "require_two_factor": bool(team.require_two_factor),
        "viewer_two_factor_enabled": bool(viewer_tf and viewer_tf.enabled),
        "viewer_recovery_codes_remaining": len(viewer_tf.recovery_code_hashes or [])
        if (viewer_tf and viewer_tf.enabled)
        else 0,
        "enrolled_count": len(enrolled_uids),
        "member_count": len(seats),
        "teammates": compliance_rows,
        "social_oidc": {
            "provider": prov,
            "provider_name": SOCIAL_OIDC_PROVIDERS.get(prov, {}).get("display_name", ""),
            "domain": team.social_oidc_domain or "",
            "tenant_id": team.social_oidc_tenant_id or "",
            "discovery_url": discovery_url,
            "providers": [
                {"provider": k, "display_name": v["display_name"]} for k, v in SOCIAL_OIDC_PROVIDERS.items()
            ],
        },
    }


def save_social_oidc(member, provider, domain="", tenant_id=""):
    """Configure Sign in with Google Workspace or Microsoft Entra ID for Premium Team & Team Enterprise."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    prov = (provider or "").strip().lower()
    if prov and prov not in SOCIAL_OIDC_PROVIDERS:
        return None, "invalid_social_oidc"
    clean_domain = (domain or "").strip().lower()
    if clean_domain and not DOMAIN_RE.match(clean_domain):
        return None, "invalid_social_oidc"
    clean_tenant = (tenant_id or "").strip()
    if clean_tenant and not TENANT_RE.match(clean_tenant):
        return None, "invalid_social_oidc"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        team.social_oidc_provider = prov or None
        team.social_oidc_domain = clean_domain or None if prov else None
        team.social_oidc_tenant_id = (clean_tenant or None) if prov == "microsoft" else None
        team.save(update_fields=["social_oidc_provider", "social_oidc_domain", "social_oidc_tenant_id"])
        TeamActivity.log(
            team,
            member.user,
            "social_signin_changed",
            provider=prov,
            provider_name=SOCIAL_OIDC_PROVIDERS.get(prov, {}).get("display_name", ""),
            domain=clean_domain,
        )
    member.team = team
    return get_team_auth_settings(member), None


def set_require_two_factor(member, required):
    """Toggle team-wide TOTP two-factor sign-in requirement for teams without SSO."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        team.require_two_factor = bool(required)
        team.save(update_fields=["require_two_factor"])
        TeamActivity.log(
            team,
            member.user,
            "two_factor_policy_changed",
            required=bool(team.require_two_factor),
        )
    member.team = team
    return get_team_auth_settings(member), None
