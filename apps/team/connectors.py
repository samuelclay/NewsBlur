"""Step 25: Unified Story Push Connectors for Jira, Linear, Asana, Trello, Notion, Google Sheets,
Salesforce, and HubSpot (Section 19).

- All API keys, OAuth tokens, and private webhook URLs are Fernet-sealed via `channel_secrets.seal` and
  NEVER returned in API responses or logs.
- User-supplied base URLs (Jira `site_url`, Salesforce `instance_url`, Google Sheets webhook URL) are
  SSRF-validated via `validate_public_url`.
- Pushing a story checks team folder visibility so private feeds or restricted team folders can never be
  pushed by teammates who cannot see them."""

import base64
import datetime
import json as stdlib_json
import re

import requests
from django.db import transaction
from django.db.models import F

from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_secrets
from apps.team.folders import visible_team_site_ids
from apps.team.models import Team, TeamActivity, TeamConnector, TeamConnectorPush
from utils.url_safety import UnsafeUrlError, safe_requests_request, validate_public_url

MAX_CONNECTORS_PER_TEAM = 40
TAG_STRIP_RE = re.compile(r"<[^>]+>")

CONNECTOR_PROVIDERS = (
    {
        "provider": TeamConnector.PROVIDER_JIRA,
        "label": "Jira",
        "category": "ticketing",
        "config_fields": [
            {
                "key": "site_url",
                "label": "Jira Site URL",
                "placeholder": "https://your-org.atlassian.net",
                "required": True,
            },
            {"key": "email", "label": "Atlassian Email", "placeholder": "bot@company.com", "required": True},
            {"key": "project_key", "label": "Project Key", "placeholder": "INTEL", "required": True},
            {"key": "issue_type", "label": "Issue Type", "placeholder": "Task", "required": False},
        ],
        "secret_fields": [
            {
                "key": "api_token",
                "label": "API Token",
                "placeholder": "Atlassian API token",
                "required": True,
            },
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_LINEAR,
        "label": "Linear",
        "category": "ticketing",
        "config_fields": [
            {
                "key": "team_id",
                "label": "Linear Team ID",
                "placeholder": "UUID of Linear team",
                "required": True,
            },
        ],
        "secret_fields": [
            {"key": "api_key", "label": "API Key", "placeholder": "lin_api_...", "required": True},
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_ASANA,
        "label": "Asana",
        "category": "ticketing",
        "config_fields": [
            {"key": "project_gid", "label": "Project GID", "placeholder": "1200000000000", "required": True},
        ],
        "secret_fields": [
            {
                "key": "access_token",
                "label": "Personal Access Token",
                "placeholder": "Asana PAT",
                "required": True,
            },
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_TRELLO,
        "label": "Trello",
        "category": "ticketing",
        "config_fields": [
            {"key": "list_id", "label": "List ID", "placeholder": "Trello list ID", "required": True},
        ],
        "secret_fields": [
            {"key": "api_key", "label": "API Key", "placeholder": "Trello API key", "required": True},
            {"key": "token", "label": "API Token", "placeholder": "Trello token", "required": True},
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_NOTION,
        "label": "Notion",
        "category": "knowledge",
        "config_fields": [
            {
                "key": "database_id",
                "label": "Database ID",
                "placeholder": "Notion database UUID",
                "required": True,
            },
            {"key": "title_property", "label": "Title Property", "placeholder": "Name", "required": False},
        ],
        "secret_fields": [
            {
                "key": "api_token",
                "label": "Internal Integration Token",
                "placeholder": "secret_...",
                "required": True,
            },
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_GOOGLE_SHEETS,
        "label": "Google Sheets",
        "category": "knowledge",
        "config_fields": [
            {
                "key": "spreadsheet_id",
                "label": "Spreadsheet ID (optional if using webhook)",
                "placeholder": "1BxiMVs0XRA...",
                "required": False,
            },
            {"key": "sheet_name", "label": "Sheet Name", "placeholder": "Sheet1", "required": False},
        ],
        "secret_fields": [
            {
                "key": "webhook_url",
                "label": "Apps Script / Webhook URL (or leave blank to use Access Token)",
                "placeholder": "https://script.google.com/macros/s/.../exec",
                "required": False,
            },
            {
                "key": "access_token",
                "label": "Google OAuth Access Token (optional)",
                "placeholder": "ya29...",
                "required": False,
            },
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_SALESFORCE,
        "label": "Salesforce",
        "category": "crm",
        "config_fields": [
            {
                "key": "instance_url",
                "label": "Instance URL",
                "placeholder": "https://your-org.my.salesforce.com",
                "required": True,
            },
            {
                "key": "object_type",
                "label": "Object Type (Task, Case, or Note)",
                "placeholder": "Task",
                "required": False,
            },
        ],
        "secret_fields": [
            {
                "key": "access_token",
                "label": "Access Token",
                "placeholder": "Salesforce Bearer token",
                "required": True,
            },
        ],
    },
    {
        "provider": TeamConnector.PROVIDER_HUBSPOT,
        "label": "HubSpot",
        "category": "crm",
        "config_fields": [
            {
                "key": "association_note",
                "label": "Default Tag / Prefix",
                "placeholder": "Competitive Intel",
                "required": False,
            },
        ],
        "secret_fields": [
            {
                "key": "access_token",
                "label": "Private App Token",
                "placeholder": "pat-na1-...",
                "required": True,
            },
        ],
    },
)
PROVIDER_MAP = {p["provider"]: p for p in CONNECTOR_PROVIDERS}


def _strip_html(html_text, max_len=600):
    text = " ".join(TAG_STRIP_RE.sub(" ", html_text or "").split())
    if len(text) > max_len:
        return text[: max_len - 1].rstrip() + "…"
    return text


def _mask_secret(raw):
    clean = (raw or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return "••••"
    return "%s…%s" % (clean[:4], clean[-4:])


def _validate_https_public(url):
    clean = (url or "").strip().rstrip("/")
    if not clean.startswith("https://") or len(clean) > 512:
        return None, "invalid_connector"
    try:
        validate_public_url(clean)
    except UnsafeUrlError:
        return None, "unsafe_source_url"
    return clean, None


def serialize_connector(conn):
    meta = PROVIDER_MAP.get(conn.provider, {})
    return {
        "id": conn.pk,
        "provider": conn.provider,
        "provider_label": meta.get("label", conn.provider),
        "category": meta.get("category", "other"),
        "name": conn.name,
        "config": dict(conn.config or {}),
        "credential_hint": conn.credential_hint or "",
        "has_credentials": bool(conn.sealed_credentials),
        "enabled": bool(conn.enabled),
        "push_count": int(conn.push_count or 0),
        "last_pushed_at": int(conn.last_pushed_date.timestamp()) if conn.last_pushed_date else None,
        "last_status": conn.last_status or "",
        "last_error": conn.last_error or "",
        "created_at": int(conn.created_date.timestamp()) if conn.created_date else None,
    }


def serialize_push(push):
    return {
        "id": push.pk,
        "connector_id": push.connector_id,
        "connector_name": push.connector.name if push.connector else "",
        "provider": push.connector.provider if push.connector else "",
        "story_hash": push.story_hash,
        "story_title": push.story_title or "",
        "story_url": push.story_url or "",
        "external_id": push.external_id or "",
        "external_url": push.external_url or "",
        "status": push.status,
        "error": push.error or "",
        "pushed_by": push.pushed_by.username if push.pushed_by else None,
        "created_at": int(push.created_date.timestamp()) if push.created_date else None,
    }


def list_connectors(member):
    qs = TeamConnector.objects.filter(team_id=member.team_id).order_by("provider", "name", "pk")
    return [serialize_connector(c) for c in qs]


def list_connector_pushes(member, story_hash=None, connector_id=None, limit=50):
    qs = (
        TeamConnectorPush.objects.filter(team_id=member.team_id)
        .select_related("connector", "pushed_by")
        .order_by("-created_date", "-pk")
    )
    if story_hash:
        qs = qs.filter(story_hash=story_hash.strip())
    if connector_id:
        qs = qs.filter(connector_id=int(connector_id))
    return [serialize_push(p) for p in qs[: max(1, min(100, int(limit or 50)))]]


def save_connector(member, payload, connector_id=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    provider = (payload.get("provider") or "").strip().lower()
    if provider not in PROVIDER_MAP:
        return None, "invalid_connector"
    name = " ".join((payload.get("name") or "").split())[:80]
    if not name:
        return None, "invalid_connector"

    raw_config = payload.get("config") or {}
    if not isinstance(raw_config, dict):
        return None, "invalid_connector"
    raw_creds = payload.get("credentials") or {}
    if not isinstance(raw_creds, dict):
        return None, "invalid_connector"

    spec = PROVIDER_MAP[provider]
    clean_config = {}
    for field in spec["config_fields"]:
        key = field["key"]
        val = str(raw_config.get(key) or "").strip()[:400]
        if field.get("required") and not val:
            return None, "invalid_connector"
        if key in ("site_url", "instance_url") and val:
            val, err = _validate_https_public(val)
            if err:
                return None, err
        if key == "object_type" and provider == TeamConnector.PROVIDER_SALESFORCE:
            val = val if val in ("Task", "Case", "Note") else "Task"
        if val:
            clean_config[key] = val

    # Validate Google Sheets webhook URL if provided in secrets.
    if provider == TeamConnector.PROVIDER_GOOGLE_SHEETS and raw_creds.get("webhook_url"):
        wh_url, err = _validate_https_public(raw_creds["webhook_url"])
        if err:
            return None, err
        raw_creds = dict(raw_creds, webhook_url=wh_url)

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if connector_id:
            conn = TeamConnector.objects.filter(team_id=team.pk, pk=connector_id).first()
            if not conn:
                return None, "not_found"
        else:
            if TeamConnector.objects.filter(team_id=team.pk).count() >= MAX_CONNECTORS_PER_TEAM:
                return None, "too_many_connectors"
            conn = TeamConnector(team=team, created_by=member.user)

        provided_creds = {
            f["key"]: str(raw_creds.get(f["key"]) or "").strip()
            for f in spec["secret_fields"]
            if str(raw_creds.get(f["key"]) or "").strip()
        }
        if not connector_id:
            # New connector must provide required secrets (or either webhook_url/access_token for Sheets).
            if provider == TeamConnector.PROVIDER_GOOGLE_SHEETS:
                if not provided_creds.get("webhook_url") and not provided_creds.get("access_token"):
                    return None, "invalid_connector"
                if provided_creds.get("access_token") and not clean_config.get("spreadsheet_id"):
                    return None, "invalid_connector"
            else:
                for f in spec["secret_fields"]:
                    if f.get("required") and not provided_creds.get(f["key"]):
                        return None, "invalid_connector"

        if provided_creds:
            if not channel_secrets.available():
                return None, "channels_unavailable"
            existing_creds = {}
            if conn.sealed_credentials:
                opened = channel_secrets.open_sealed(conn.sealed_credentials)
                if opened:
                    try:
                        existing_creds = stdlib_json.loads(opened)
                    except ValueError:
                        existing_creds = {}
            merged = dict(existing_creds, **provided_creds)
            sealed = channel_secrets.seal(stdlib_json.dumps(merged))
            if not sealed:
                return None, "channels_unavailable"
            conn.sealed_credentials = sealed
            first_secret = next(iter(provided_creds.values()), "")
            conn.credential_hint = _mask_secret(first_secret)

        conn.provider = provider
        conn.name = name
        conn.config = clean_config
        conn.enabled = bool(payload.get("enabled", True))
        conn.updated_by = member.user
        conn.save()

        TeamActivity.log(
            team,
            member.user,
            "connector_saved",
            connector_id=conn.pk,
            provider=conn.provider,
            provider_label=spec["label"],
            name=conn.name,
        )
    return serialize_connector(conn), None


def delete_connector(member, connector_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        conn = TeamConnector.objects.filter(team_id=team.pk, pk=connector_id).first()
        if not conn:
            return "not_found"
        name, provider = conn.name, conn.provider
        conn.delete()
        TeamActivity.log(
            team,
            member.user,
            "connector_deleted",
            connector_id=connector_id,
            provider=provider,
            provider_label=PROVIDER_MAP.get(provider, {}).get("label", provider),
            name=name,
        )
    return None


def build_connector_request(conn, creds, story_data, note="", team_name=""):
    """Build `(url, headers, json_body_or_params, method)` for any of the 8 supported providers."""
    title = (story_data.get("title") or "NewsBlur Story")[:240]
    story_url = story_data.get("url") or ""
    feed_title = story_data.get("feed_title") or ""
    author = story_data.get("author") or ""
    summary = story_data.get("summary") or ""
    desc_lines = [
        line
        for line in [note.strip(), summary, "Source: %s" % feed_title if feed_title else "", story_url]
        if line
    ]
    description = "\n\n".join(desc_lines)
    cfg = conn.config or {}

    if conn.provider == TeamConnector.PROVIDER_JIRA:
        auth_raw = "%s:%s" % (cfg.get("email", ""), creds.get("api_token", ""))
        auth_b64 = base64.b64encode(auth_raw.encode("utf-8")).decode("ascii")
        url = "%s/rest/api/3/issue" % cfg["site_url"].rstrip("/")
        headers = {
            "Authorization": "Basic %s" % auth_b64,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = {
            "fields": {
                "project": {"key": cfg["project_key"]},
                "summary": title,
                "issuetype": {"name": cfg.get("issue_type") or "Task"},
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": description or title}],
                        }
                    ],
                },
            }
        }
        return url, headers, body, None

    if conn.provider == TeamConnector.PROVIDER_LINEAR:
        headers = {"Authorization": creds.get("api_key", ""), "Content-Type": "application/json"}
        body = {
            "query": (
                "mutation IssueCreate($input: IssueCreateInput!) { "
                "issueCreate(input: $input) { success issue { id identifier url } } }"
            ),
            "variables": {
                "input": {
                    "teamId": cfg["team_id"],
                    "title": title,
                    "description": description,
                }
            },
        }
        return "https://api.linear.app/graphql", headers, body, None

    if conn.provider == TeamConnector.PROVIDER_ASANA:
        headers = {
            "Authorization": "Bearer %s" % creds.get("access_token", ""),
            "Content-Type": "application/json",
        }
        body = {
            "data": {
                "name": title,
                "notes": description,
                "projects": [cfg["project_gid"]],
            }
        }
        return "https://app.asana.com/api/1.0/tasks", headers, body, None

    if conn.provider == TeamConnector.PROVIDER_TRELLO:
        params = {
            "key": creds.get("api_key", ""),
            "token": creds.get("token", ""),
            "idList": cfg["list_id"],
            "name": title,
            "desc": description,
        }
        if story_url:
            params["urlSource"] = story_url
        return "https://api.trello.com/1/cards", {"Accept": "application/json"}, None, params

    if conn.provider == TeamConnector.PROVIDER_NOTION:
        title_prop = cfg.get("title_property") or "Name"
        headers = {
            "Authorization": "Bearer %s" % creds.get("api_token", ""),
            "Content-Type": "application/json",
            "Notion-Version": "2022-06-28",
        }
        body = {
            "parent": {"database_id": cfg["database_id"]},
            "properties": {title_prop: {"title": [{"text": {"content": title}}]}},
            "children": [
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"type": "text", "text": {"content": description[:1900]}}]},
                }
            ],
        }
        return "https://api.notion.com/v1/pages", headers, body, None

    if conn.provider == TeamConnector.PROVIDER_GOOGLE_SHEETS:
        row_values = [
            datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
            title,
            story_url,
            feed_title,
            author,
            note.strip(),
        ]
        if creds.get("webhook_url"):
            return (
                creds["webhook_url"],
                {"Content-Type": "application/json"},
                {"values": row_values, "team": team_name, "story": story_data, "note": note.strip()},
                None,
            )
        sheet = cfg.get("sheet_name") or "Sheet1"
        url = (
            "https://sheets.googleapis.com/v4/spreadsheets/%s/values/%s!A:F:append?valueInputOption=USER_ENTERED"
            % (cfg["spreadsheet_id"], sheet)
        )
        headers = {
            "Authorization": "Bearer %s" % creds.get("access_token", ""),
            "Content-Type": "application/json",
        }
        return url, headers, {"values": [row_values]}, None

    if conn.provider == TeamConnector.PROVIDER_SALESFORCE:
        obj_type = cfg.get("object_type") or "Task"
        url = "%s/services/data/v59.0/sobjects/%s" % (cfg["instance_url"].rstrip("/"), obj_type)
        headers = {
            "Authorization": "Bearer %s" % creds.get("access_token", ""),
            "Content-Type": "application/json",
        }
        if obj_type == "Case":
            body = {"Subject": title, "Description": description, "Origin": "NewsBlur"}
        elif obj_type == "Note":
            body = {"Title": title[:80], "Body": description}
        else:
            body = {"Subject": title, "Description": description, "Status": "Not Started"}
        return url, headers, body, None

    if conn.provider == TeamConnector.PROVIDER_HUBSPOT:
        prefix = (cfg.get("association_note") or "").strip()
        note_body = ("%s — " % prefix if prefix else "") + ("%s\n%s" % (title, description))
        headers = {
            "Authorization": "Bearer %s" % creds.get("access_token", ""),
            "Content-Type": "application/json",
        }
        body = {
            "properties": {
                "hs_timestamp": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
                "hs_note_body": note_body[:60000],
            }
        }
        return "https://api.hubapi.com/crm/v3/objects/notes", headers, body, None

    raise ValueError("Unsupported provider: %s" % conn.provider)


def _extract_external_ref(conn, resp_json):
    if not isinstance(resp_json, dict):
        return "", ""
    if conn.provider == TeamConnector.PROVIDER_JIRA:
        key = str(resp_json.get("key") or resp_json.get("id") or "")
        site = (conn.config or {}).get("site_url", "").rstrip("/")
        return key, ("%s/browse/%s" % (site, key)) if (site and key) else ""
    if conn.provider == TeamConnector.PROVIDER_LINEAR:
        issue = ((resp_json.get("data") or {}).get("issueCreate") or {}).get("issue") or {}
        return str(issue.get("identifier") or issue.get("id") or ""), str(issue.get("url") or "")
    if conn.provider == TeamConnector.PROVIDER_ASANA:
        data = resp_json.get("data") or {}
        return str(data.get("gid") or ""), str(data.get("permalink_url") or "")
    if conn.provider == TeamConnector.PROVIDER_TRELLO:
        return str(resp_json.get("id") or ""), str(resp_json.get("shortUrl") or resp_json.get("url") or "")
    if conn.provider == TeamConnector.PROVIDER_NOTION:
        return str(resp_json.get("id") or ""), str(resp_json.get("url") or "")
    if conn.provider == TeamConnector.PROVIDER_SALESFORCE:
        ext_id = str(resp_json.get("id") or "")
        inst = (conn.config or {}).get("instance_url", "").rstrip("/")
        return ext_id, ("%s/%s" % (inst, ext_id)) if (inst and ext_id) else ""
    if conn.provider == TeamConnector.PROVIDER_HUBSPOT:
        return str(resp_json.get("id") or ""), ""
    if conn.provider == TeamConnector.PROVIDER_GOOGLE_SHEETS:
        upd = resp_json.get("updates") or {}
        return str(upd.get("updatedRange") or resp_json.get("spreadsheetId") or ""), ""
    return "", ""


def _open_credentials(conn):
    if not conn.sealed_credentials or not channel_secrets.available():
        return None
    opened = channel_secrets.open_sealed(conn.sealed_credentials)
    if not opened:
        return None
    try:
        return stdlib_json.loads(opened)
    except ValueError:
        return None


def _execute_connector_push(conn, story_data, note="", team_name=""):
    creds = _open_credentials(conn)
    if not creds:
        return False, None, "", "", "Credentials could not be decrypted on this server."
    url, headers, body, params = build_connector_request(
        conn, creds, story_data, note=note, team_name=team_name
    )
    try:
        resp = safe_requests_request(
            "POST",
            url,
            json=body,
            params=params,
            headers=headers,
            timeout=12,
            allow_redirects=False,
        )
        ok = 200 <= resp.status_code < 300
        ext_id, ext_url = "", ""
        err_msg = ""
        if ok:
            try:
                rj = resp.json()
            except ValueError:
                rj = {}
            if conn.provider == TeamConnector.PROVIDER_LINEAR and isinstance(rj, dict) and rj.get("errors"):
                ok = False
                err_msg = "Linear GraphQL error"
            else:
                ext_id, ext_url = _extract_external_ref(conn, rj)
        elif resp.is_redirect or 300 <= resp.status_code < 400:
            err_msg = "Redirect blocked (HTTP %s)" % resp.status_code
        else:
            err_msg = "HTTP %s" % resp.status_code
        return ok, resp.status_code, ext_id, ext_url, err_msg
    except UnsafeUrlError:
        return False, None, "", "", "Blocked unsafe destination URL"
    except requests.Timeout:
        return False, None, "", "", "Request timed out"
    except requests.RequestException as exc:
        return False, None, "", "", "Connection error (%s)" % type(exc).__name__
    except Exception as exc:
        return False, None, "", "", "Delivery error (%s)" % type(exc).__name__


def test_connector(member, connector_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    conn = TeamConnector.objects.filter(team_id=member.team_id, pk=connector_id).first()
    if not conn:
        return None, "not_found"
    sample = {
        "title": "NewsBlur test story from %s" % member.team.name,
        "url": "https://newsblur.com",
        "feed_title": member.team.name,
        "author": member.user.username,
        "summary": "Connection test triggered from NewsBlur Team Integrations.",
    }
    ok, status_code, ext_id, ext_url, err = _execute_connector_push(
        conn, sample, note="Test from NewsBlur", team_name=member.team.name
    )
    conn.last_pushed_date = datetime.datetime.now()
    conn.last_status = "ok" if ok else "error"
    conn.last_error = err[:240]
    conn.save(update_fields=["last_pushed_date", "last_status", "last_error"])
    return {
        "ok": ok,
        "status_code": status_code,
        "external_id": ext_id,
        "external_url": ext_url,
        "error": err,
        "connector": serialize_connector(conn),
    }, None


def push_story_to_connector(member, connector_id, story_hash, note=""):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    conn = TeamConnector.objects.filter(team_id=member.team_id, pk=connector_id, enabled=True).first()
    if not conn:
        return None, "not_found"
    sh = (story_hash or "").strip()
    story = MStory.objects(story_hash=sh).first()
    if not story:
        return None, "story_not_found"
    visible_feeds = visible_team_site_ids(member.user)
    if story.story_feed_id not in visible_feeds:
        return None, "story_not_found"

    feed = Feed.objects.filter(pk=story.story_feed_id).first()
    raw_html = getattr(story, "story_content_str", "") or getattr(story, "story_content", "") or ""
    story_data = {
        "story_hash": sh,
        "title": story.story_title or "NewsBlur Story",
        "url": story.story_permalink or "",
        "feed_title": (feed.feed_title if feed else "") or "",
        "author": story.story_author_name or "",
        "summary": _strip_html(raw_html, 600),
    }

    ok, status_code, ext_id, ext_url, err = _execute_connector_push(
        conn, story_data, note=note, team_name=member.team.name
    )
    now = datetime.datetime.now()
    push = TeamConnectorPush.objects.create(
        connector=conn,
        team=member.team,
        story_hash=sh,
        story_title=story_data["title"][:300],
        story_url=story_data["url"][:764],
        external_id=ext_id[:128],
        external_url=ext_url[:764],
        status="ok" if ok else "error",
        error=err[:240],
        pushed_by=member.user,
    )
    TeamConnector.objects.filter(pk=conn.pk).update(
        last_pushed_date=now,
        last_status="ok" if ok else "error",
        last_error=err[:240],
        push_count=F("push_count") + (1 if ok else 0),
    )
    if ok:
        TeamActivity.log(
            member.team,
            member.user,
            "story_pushed",
            connector_id=conn.pk,
            connector_name=conn.name,
            provider=conn.provider,
            provider_label=PROVIDER_MAP.get(conn.provider, {}).get("label", conn.provider),
            story_title=story_data["title"][:120],
        )
    return serialize_push(push), None if ok else "connector_push_failed"
