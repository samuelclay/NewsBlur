"""Team branding and Premium Team Enterprise white-label controls (Step 20: Digests and reports).

Rules locked in for Step 20:
- Any active teammate can configure the team's logo, accent color (#RRGGBB), and custom sender display name
  (flat-team principle).
- White label branding (stripping all NewsBlur logos, links, and "Powered by NewsBlur" footers from digests,
  reports, public folder pages, and intranet widgets, plus applying the custom email From display name) is
  strictly gated to active Premium Team Enterprise teams (`team.plan == Team.PLAN_TEAM_ENTERPRISE`).
- Uploaded logos are decoded and re-encoded as sanitized PNGs (max 320x120) via Pillow so arbitrary scripts/SVGs
  are never stored or served."""

import base64
import io
import re
import urllib.parse

from django.conf import settings
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from apps.team.models import Team, TeamActivity

DEFAULT_ACCENT_COLOR = "#3B6B46"
MAX_LOGO_BYTES = 512 * 1024
MAX_LOGO_WIDTH = 320
MAX_LOGO_HEIGHT = 120
MAX_SENDER_NAME = 120
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def is_white_label_eligible(team):
    """White label branding is strictly on Premium Team Enterprise."""
    return bool(team and team.plan == Team.PLAN_TEAM_ENTERPRISE and team.status == Team.STATUS_ACTIVE)


def effective_branding(team):
    """Resolved branding dict used by digests, reports, public folder pages, and intranet widgets."""
    white_label = bool(team and team.white_label and is_white_label_eligible(team))
    accent = (team.brand_accent_color if team and team.brand_accent_color else "") or DEFAULT_ACCENT_COLOR
    if not HEX_COLOR_RE.match(accent):
        accent = DEFAULT_ACCENT_COLOR
    sender_name = ""
    if white_label and team and team.brand_sender_name:
        sender_name = " ".join(team.brand_sender_name.split())[:MAX_SENDER_NAME]
    return {
        "team_name": team.name if team else "",
        "logo_url": (team.brand_logo_url or "") if team else "",
        "accent_color": accent,
        "sender_name": sender_name,
        "white_label": white_label,
        "white_label_eligible": is_white_label_eligible(team),
        "show_newsblur_branding": not white_label,
        "from_email": _from_header(team, white_label, sender_name),
    }


def _from_header(team, white_label, sender_name):
    base_email = getattr(settings, "SERVER_EMAIL", "newsblur@newsblur.com")
    # Extract bare email address if SERVER_EMAIL already includes a display name.
    match = re.search(r"<([^>]+)>", base_email)
    addr = match.group(1) if match else base_email
    if white_label:
        display = sender_name or (team.name if team else "Team Digest")
        clean_display = display.replace('"', "").replace("\r", "").replace("\n", "").strip()
        return '"%s" <%s>' % (clean_display, addr)
    return '"NewsBlur" <%s>' % addr


def serialize_branding(member):
    team = member.team
    eff = effective_branding(team)
    return {
        "logo_url": team.brand_logo_url or "",
        "accent_color": eff["accent_color"],
        "sender_name": team.brand_sender_name or "",
        "white_label": bool(team.white_label),
        "white_label_active": eff["white_label"],
        "white_label_eligible": eff["white_label_eligible"],
        "can_edit": team.status == Team.STATUS_ACTIVE,
    }


def sanitize_logo_bytes(raw_bytes):
    """Validate and resize an uploaded PNG/JPEG/WebP image into a safe data:image/png;base64,... URL."""
    if not raw_bytes or len(raw_bytes) > MAX_LOGO_BYTES:
        return None, "invalid_logo"
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.verify()
        img = Image.open(io.BytesIO(raw_bytes))
    except (UnidentifiedImageError, OSError, ValueError):
        return None, "invalid_logo"
    if (img.format or "").upper() not in ("PNG", "JPEG", "JPG", "WEBP", "GIF"):
        return None, "invalid_logo"
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGBA")
    img.thumbnail((MAX_LOGO_WIDTH, MAX_LOGO_HEIGHT), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return "data:image/png;base64,%s" % encoded, None


def validate_logo_url(url_raw):
    """Validate a logo URL (empty clears, safe https URL, or already-sanitized PNG data URL)."""
    text = (url_raw or "").strip()
    if not text:
        return "", None
    if text.startswith("data:image/"):
        header, _, b64 = text.partition(",")
        if ";base64" not in header or not b64:
            return None, "invalid_logo"
        try:
            raw = base64.b64decode(b64, validate=True)
        except Exception:
            return None, "invalid_logo"
        return sanitize_logo_bytes(raw)
    if len(text) > 1024:
        return None, "invalid_logo"
    parts = urllib.parse.urlsplit(text)
    if parts.scheme != "https" or not parts.hostname:
        return None, "invalid_logo"
    return text, None


def save_branding(member, payload, logo_file=None):
    """Any active teammate updates team branding; white_label requires Premium Team Enterprise."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"

    new_logo = None
    clear_logo = bool(payload.get("clear_logo"))
    if clear_logo:
        new_logo = ""
    elif logo_file is not None:
        raw = logo_file.read(MAX_LOGO_BYTES + 1)
        new_logo, err = sanitize_logo_bytes(raw)
        if err:
            return None, err
    elif "logo_url" in payload:
        new_logo, err = validate_logo_url(payload.get("logo_url"))
        if err:
            return None, err

    new_accent = None
    if "accent_color" in payload:
        raw_color = (payload.get("accent_color") or "").strip()
        if not raw_color:
            new_accent = ""
        elif HEX_COLOR_RE.match(raw_color):
            new_accent = raw_color.upper()
        else:
            return None, "invalid_branding"

    new_sender = None
    if "sender_name" in payload:
        new_sender = " ".join((payload.get("sender_name") or "").split())[:MAX_SENDER_NAME]

    new_white_label = None
    if "white_label" in payload:
        requested = bool(payload.get("white_label"))
        if requested and not is_white_label_eligible(member.team):
            return None, "enterprise_only"
        new_white_label = requested

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if new_white_label and not is_white_label_eligible(team):
            return None, "enterprise_only"
        updated = []
        if new_logo is not None:
            team.brand_logo_url = new_logo or None
            updated.append("brand_logo_url")
        if new_accent is not None:
            team.brand_accent_color = new_accent or None
            updated.append("brand_accent_color")
        if new_sender is not None:
            team.brand_sender_name = new_sender or None
            updated.append("brand_sender_name")
        if new_white_label is not None:
            team.white_label = new_white_label
            updated.append("white_label")
        if updated:
            team.save(update_fields=updated)
            TeamActivity.log(
                team,
                member.user,
                "branding_changed",
                white_label=bool(team.white_label),
                has_logo=bool(team.brand_logo_url),
            )
    member.team = team
    return serialize_branding(member), None
