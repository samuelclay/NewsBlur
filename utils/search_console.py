#!/usr/bin/env python3
"""Read-only Google Search Console CLI for NewsBlur query and page analysis.

Run search_console.py inside the NewsBlur Docker container:
    docker exec -t newsblur_web python utils/search_console.py sites
    docker exec -t newsblur_web python utils/search_console.py questions

This CLI requests only the read-only webmasters.readonly scope and never mutates
Search Console properties, sitemaps, or settings.
"""

import argparse
import contextlib
import csv
import io
import json
import os
import re
import sys
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]

READONLY_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]

LEADING_QUESTION_REGEX = r"^(how|what|why|when|where|which|who|can|should|is|are|does|do)\b"
BROAD_QUESTION_REGEX = r"\b(how|what|why|when|where|which|who|can|should|is|are|does|do)\b"

LEADING_QUESTION_RE = re.compile(LEADING_QUESTION_REGEX, re.IGNORECASE)
NEWSBLUR_RE = re.compile(r"\bnews\s*blur\b", re.IGNORECASE)

# GSC search analytics typically lags 2-3 days before final numbers settle.
DEFAULT_LAG_DAYS = 3
DEFAULT_LOOKBACK_DAYS = 365
MAX_API_ROW_LIMIT = 25000


class SearchConsoleError(RuntimeError):
    """Actionable error raised by search_console.py for setup or API failures."""


def load_service_account_info(credentials_path: Optional[str] = None) -> Tuple[Dict[str, Any], str]:
    """Load service account JSON from explicit path, env var, or Django settings.

    search_console.py prefers a dedicated GOOGLE_SEARCH_CONSOLE_SERVICE_ACCOUNT_INFO
    setting when present and falls back to GOOGLE_PLAY_SERVICE_ACCOUNT_INFO.
    """
    path_candidate = credentials_path or os.environ.get("GOOGLE_SEARCH_CONSOLE_CREDENTIALS")
    if path_candidate:
        path = Path(path_candidate).expanduser()
        if not path.is_file():
            raise SearchConsoleError(f"Credentials file not found: {path}")
        with path.open(encoding="utf-8") as handle:
            info = json.load(handle)
        if not isinstance(info, dict) or not info.get("client_email"):
            raise SearchConsoleError(f"Invalid service account JSON at {path}")
        return info, str(path)

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "newsblur_web.settings")
    # settings.py prints a startup banner when loaded; silence it so JSON/CSV stdout stays clean.
    with contextlib.redirect_stdout(io.StringIO()):
        from django.conf import settings

        for setting_name in (
            "GOOGLE_SEARCH_CONSOLE_SERVICE_ACCOUNT_INFO",
            "GOOGLE_PLAY_SERVICE_ACCOUNT_INFO",
        ):
            info = getattr(settings, setting_name, None)
            if isinstance(info, dict) and info.get("client_email"):
                return info, f"settings.{setting_name}"

    raise SearchConsoleError(
        "No Google service account credentials found. Configure "
        "settings.GOOGLE_SEARCH_CONSOLE_SERVICE_ACCOUNT_INFO or "
        "settings.GOOGLE_PLAY_SERVICE_ACCOUNT_INFO, or pass --credentials <path>."
    )


def build_service(credentials_info: Dict[str, Any]):
    """Build a strictly read-only Google Search Console v1 API client."""
    from google.oauth2.service_account import Credentials
    from googleapiclient.discovery import build

    credentials = Credentials.from_service_account_info(credentials_info, scopes=READONLY_SCOPES)
    return build("searchconsole", "v1", credentials=credentials, cache_discovery=False)


def resolve_date_range(
    days: int = DEFAULT_LOOKBACK_DAYS,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    today: Optional[date] = None,
) -> Tuple[str, str]:
    """Resolve an inclusive (start_date, end_date) pair in YYYY-MM-DD format."""
    if days <= 0:
        raise ValueError("--days must be a positive integer")
    anchor = today or date.today()
    resolved_end = date.fromisoformat(end_date) if end_date else anchor - timedelta(days=DEFAULT_LAG_DAYS)
    resolved_start = date.fromisoformat(start_date) if start_date else resolved_end - timedelta(days=days - 1)
    if resolved_start > resolved_end:
        raise ValueError(f"start_date ({resolved_start}) cannot be after end_date ({resolved_end})")
    return resolved_start.isoformat(), resolved_end.isoformat()


def format_setup_guidance(credentials_info: Dict[str, Any], detail: Optional[str] = None) -> str:
    """Format actionable setup instructions for enabling GSC access in search_console.py."""
    client_email = credentials_info.get("client_email", "<service-account-email>")
    project_id = credentials_info.get("project_id", "<gcp-project-id>")
    lines = []
    if detail:
        lines.append(detail)
        lines.append("")
    lines.extend(
        [
            "To grant read-only Google Search Console access:",
            f"1. Enable Google Search Console API in GCP project `{project_id}`:",
            (
                "   https://console.cloud.google.com/apis/library/"
                f"searchconsole.googleapis.com?project={project_id}"
            ),
            "2. In Google Search Console -> Settings -> Users and permissions -> Add user:",
            f"   - Email: {client_email}",
            "   - Permission: Restricted (read-only)",
            (
                "   Add it to `sc-domain:newsblur.com` (covers www, blog, and forum) "
                "or each URL-prefix property."
            ),
        ]
    )
    return "\n".join(lines)


def _extract_http_error_info(exc: Exception) -> Tuple[Optional[int], str, str]:
    status = getattr(getattr(exc, "resp", None), "status", None)
    reason = ""
    message = str(exc)
    content = getattr(exc, "content", None)
    if content:
        try:
            payload = json.loads(content.decode("utf-8") if isinstance(content, bytes) else content)
            error_obj = payload.get("error", {})
            message = error_obj.get("message", message)
            errors = error_obj.get("errors", [])
            if errors and isinstance(errors[0], dict):
                reason = errors[0].get("reason", "")
        except (ValueError, UnicodeDecodeError, AttributeError):
            pass
    return status, reason, message


def _wrap_http_error(
    exc: Exception, credentials_info: Dict[str, Any], site_url: Optional[str] = None
) -> SearchConsoleError:
    status, reason, message = _extract_http_error_info(exc)
    if status == 403:
        if (
            reason == "accessNotConfigured"
            or "has not been used in project" in message
            or "is disabled" in message
        ):
            detail = f"Google Search Console API is not enabled yet (HTTP 403): {message}"
        elif site_url:
            detail = f"Service account does not have permission for `{site_url}` (HTTP 403): {message}"
        else:
            detail = f"Google Search Console returned HTTP 403: {message}"
        return SearchConsoleError(format_setup_guidance(credentials_info, detail=detail))
    return SearchConsoleError(f"Google Search Console API error (HTTP {status}): {message}")


def list_sites(service, credentials_info: Dict[str, Any]) -> List[Dict[str, str]]:
    """Return all Search Console properties visible to the authenticated service account."""
    from googleapiclient.errors import HttpError

    try:
        response = service.sites().list().execute()
    except HttpError as exc:
        raise _wrap_http_error(exc, credentials_info) from exc

    entries = response.get("siteEntry", []) or []
    return sorted(
        [
            {
                "siteUrl": entry.get("siteUrl", ""),
                "permissionLevel": entry.get("permissionLevel", ""),
            }
            for entry in entries
            if entry.get("siteUrl")
        ],
        key=lambda item: item["siteUrl"],
    )


def choose_default_site(sites: Sequence[Dict[str, str]]) -> str:
    """Pick the best default NewsBlur property from list_sites()."""
    if not sites:
        raise SearchConsoleError("No Search Console properties are accessible to this service account.")
    urls = [site["siteUrl"] for site in sites]
    for preferred in (
        "sc-domain:newsblur.com",
        "https://www.newsblur.com/",
        "https://newsblur.com/",
    ):
        if preferred in urls:
            return preferred
    if len(urls) == 1:
        return urls[0]
    joined = ", ".join(urls)
    raise SearchConsoleError(f"Multiple Search Console properties found ({joined}); pass --site <url>.")


def build_filter_groups(
    query_regex: Optional[str] = None,
    query_contains: Optional[str] = None,
    page_contains: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Build Search Console API dimensionFilterGroups."""
    filters: List[Dict[str, str]] = []
    if query_regex:
        filters.append({"dimension": "query", "operator": "includingRegex", "expression": query_regex})
    if query_contains:
        filters.append({"dimension": "query", "operator": "contains", "expression": query_contains})
    if page_contains:
        filters.append({"dimension": "page", "operator": "contains", "expression": page_contains})
    if not filters:
        return []
    return [{"groupType": "and", "filters": filters}]


def fetch_analytics_rows(
    service,
    credentials_info: Dict[str, Any],
    site_url: str,
    start_date: str,
    end_date: str,
    dimensions: Sequence[str],
    filter_groups: Optional[List[Dict[str, Any]]] = None,
    search_type: str = "web",
    data_state: str = "final",
    max_rows: Optional[int] = None,
    page_size: int = MAX_API_ROW_LIMIT,
) -> List[Dict[str, Any]]:
    """Paginate searchanalytics.query() until exhausted or max_rows is reached."""
    from googleapiclient.errors import HttpError

    if page_size <= 0 or page_size > MAX_API_ROW_LIMIT:
        raise ValueError(f"page_size must be between 1 and {MAX_API_ROW_LIMIT}")

    collected: List[Dict[str, Any]] = []
    start_row = 0

    while True:
        remaining = None if max_rows is None else max_rows - len(collected)
        if remaining is not None and remaining <= 0:
            break
        batch_limit = page_size if remaining is None else min(page_size, remaining)

        body: Dict[str, Any] = {
            "startDate": start_date,
            "endDate": end_date,
            "dimensions": list(dimensions),
            "type": search_type,
            "rowLimit": batch_limit,
            "startRow": start_row,
            "dataState": data_state,
        }
        if filter_groups:
            body["dimensionFilterGroups"] = filter_groups

        try:
            response = service.searchanalytics().query(siteUrl=site_url, body=body).execute()
        except HttpError as exc:
            raise _wrap_http_error(exc, credentials_info, site_url=site_url) from exc

        rows = response.get("rows", []) or []
        if not rows:
            break
        collected.extend(rows)
        if len(rows) < batch_limit:
            break
        start_row += len(rows)

    return collected


def regexes_for_mode(mode: str, custom_regex: Optional[str] = None) -> List[Optional[str]]:
    """Return the list of query regexes to fetch for the requested mode."""
    if custom_regex is not None:
        return [custom_regex]
    if mode == "leading":
        return [LEADING_QUESTION_REGEX]
    if mode == "broad":
        return [BROAD_QUESTION_REGEX]
    if mode == "both":
        return [LEADING_QUESTION_REGEX, BROAD_QUESTION_REGEX]
    if mode == "all":
        return [None]
    raise ValueError(f"Unsupported mode: {mode}")


def merge_raw_rows(row_batches: Sequence[Sequence[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Deduplicate raw GSC rows across multiple filtered queries by dimension keys."""
    seen: Dict[Tuple[str, ...], Dict[str, Any]] = {}
    for batch in row_batches:
        for row in batch:
            key = tuple(row.get("keys", []))
            if key not in seen:
                seen[key] = row
    return list(seen.values())


def aggregate_query_pages(
    rows: Sequence[Dict[str, Any]],
    min_impressions: int = 1,
    high_impressions: int = 100,
    low_ctr: float = 0.02,
    cannibalization_share: float = 0.20,
    cannibalization_min_secondary: int = 10,
) -> List[Dict[str, Any]]:
    """Roll up (query, page) rows per query with impression-weighted CTR and position."""
    grouped: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        keys = row.get("keys", [])
        if not keys:
            continue
        query = keys[0]
        page = keys[1] if len(keys) > 1 else ""
        clicks = float(row.get("clicks", 0))
        impressions = float(row.get("impressions", 0))
        ctr = float(row.get("ctr", 0.0))
        position = float(row.get("position", 0.0))

        entry = grouped.setdefault(
            query,
            {
                "query": query,
                "clicks": 0.0,
                "impressions": 0.0,
                "weighted_position_sum": 0.0,
                "pages": [],
            },
        )
        entry["clicks"] += clicks
        entry["impressions"] += impressions
        entry["weighted_position_sum"] += position * impressions
        if page:
            entry["pages"].append(
                {
                    "page": page,
                    "clicks": int(round(clicks)),
                    "impressions": int(round(impressions)),
                    "ctr": round(ctr, 4),
                    "position": round(position, 2),
                }
            )

    results: List[Dict[str, Any]] = []
    for entry in grouped.values():
        total_impressions = entry["impressions"]
        if total_impressions < min_impressions:
            continue
        total_clicks = entry["clicks"]
        weighted_ctr = (total_clicks / total_impressions) if total_impressions > 0 else 0.0
        weighted_pos = entry["weighted_position_sum"] / total_impressions if total_impressions > 0 else 0.0

        pages = sorted(entry["pages"], key=lambda p: (-p["impressions"], -p["clicks"], p["page"]))
        top_page = pages[0]["page"] if pages else ""
        top_page_share = (
            (pages[0]["impressions"] / total_impressions) if pages and total_impressions > 0 else 0.0
        )

        flags: List[str] = []
        if total_impressions >= high_impressions and weighted_ctr < low_ctr:
            flags.append("low_ctr")
        if (
            len(pages) >= 2
            and pages[1]["impressions"] >= cannibalization_min_secondary
            and (pages[1]["impressions"] / total_impressions) >= cannibalization_share
        ):
            flags.append("split_pages")

        query_text = entry["query"]
        results.append(
            {
                "query": query_text,
                "impressions": int(round(total_impressions)),
                "clicks": int(round(total_clicks)),
                "ctr": round(weighted_ctr, 4),
                "position": round(weighted_pos, 2),
                "matches_leading": bool(LEADING_QUESTION_RE.search(query_text)),
                "mentions_newsblur": bool(NEWSBLUR_RE.search(query_text)),
                "top_page": top_page,
                "top_page_share": round(top_page_share, 3),
                "page_count": len(pages),
                "flags": flags,
                "pages": pages,
            }
        )

    results.sort(key=lambda item: (-item["impressions"], -item["clicks"], item["query"]))
    return results


def render_questions_table(
    rows: Sequence[Dict[str, Any]],
    site_url: str,
    start_date: str,
    end_date: str,
    top: int,
) -> str:
    """Render a compact Markdown summary table of aggregated question queries."""
    total_queries = len(rows)
    leading_count = sum(1 for row in rows if row["matches_leading"])
    branded_count = sum(1 for row in rows if row["mentions_newsblur"])
    low_ctr_count = sum(1 for row in rows if "low_ctr" in row["flags"])
    split_count = sum(1 for row in rows if "split_pages" in row["flags"])

    shown = rows[:top] if top > 0 else rows
    lines = [
        f"Site: {site_url} | Range: {start_date} to {end_date}",
        (
            f"Matched queries: {total_queries} "
            f"(leading-question: {leading_count}, mentions-newsblur: {branded_count}, "
            f"low-CTR: {low_ctr_count}, split-pages: {split_count})"
        ),
        "",
        "| Query | Impr | Clicks | CTR | Pos | Flags | Top Page |",
        "| --- | ---: | ---: | ---: | ---: | --- | --- |",
    ]
    for row in shown:
        flags = ",".join(row["flags"])
        page_label = row["top_page"]
        if row["page_count"] > 1:
            page_label = f"{page_label} (+{row['page_count'] - 1})"
        lines.append(
            f"| {row['query']} | {row['impressions']} | {row['clicks']} | "
            f"{row['ctr'] * 100:.1f}% | {row['position']:.1f} | {flags} | {page_label} |"
        )
    if top > 0 and total_queries > top:
        lines.append("")
        lines.append(
            f"Showing top {top} of {total_queries} queries (use --top 0 or --format json/csv for all)."
        )
    return "\n".join(lines)


def render_questions_csv(rows: Sequence[Dict[str, Any]]) -> str:
    """Render aggregated question rows as CSV."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "query",
            "impressions",
            "clicks",
            "ctr",
            "position",
            "matches_leading",
            "mentions_newsblur",
            "flags",
            "page_count",
            "top_page",
            "top_page_share",
        ]
    )
    for row in rows:
        writer.writerow(
            [
                row["query"],
                row["impressions"],
                row["clicks"],
                f"{row['ctr']:.4f}",
                f"{row['position']:.2f}",
                row["matches_leading"],
                row["mentions_newsblur"],
                ",".join(row["flags"]),
                row["page_count"],
                row["top_page"],
                f"{row['top_page_share']:.3f}",
            ]
        )
    return buffer.getvalue()


def render_pages_table(
    rows: Sequence[Dict[str, Any]],
    site_url: str,
    start_date: str,
    end_date: str,
    top: int,
) -> str:
    """Render a compact Markdown summary table of landing page metrics."""
    shown = rows[:top] if top > 0 else rows
    lines = [
        f"Site: {site_url} | Range: {start_date} to {end_date} | Pages: {len(rows)}",
        "",
        "| Page | Impr | Clicks | CTR | Pos |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in shown:
        page = row.get("keys", [""])[0]
        impressions = int(round(float(row.get("impressions", 0))))
        clicks = int(round(float(row.get("clicks", 0))))
        ctr = float(row.get("ctr", 0.0))
        position = float(row.get("position", 0.0))
        lines.append(f"| {page} | {impressions} | {clicks} | {ctr * 100:.1f}% | {position:.1f} |")
    return "\n".join(lines)


def emit_output(text: str, output_path: Optional[str]) -> None:
    if output_path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + ("" if text.endswith("\n") else "\n"), encoding="utf-8")
    else:
        print(text)


def cmd_sites(args: argparse.Namespace) -> int:
    credentials_info, source = load_service_account_info(args.credentials)
    service = build_service(credentials_info)
    sites = list_sites(service, credentials_info)
    if args.format == "json":
        payload = {
            "credentials_source": source,
            "service_account": credentials_info.get("client_email"),
            "project_id": credentials_info.get("project_id"),
            "sites": sites,
        }
        emit_output(json.dumps(payload, indent=2), args.output)
        return 0

    if not sites:
        print(
            format_setup_guidance(
                credentials_info,
                detail=(
                    f"Connected using {source} ({credentials_info.get('client_email')}), "
                    "but no Search Console properties are shared with this service account yet."
                ),
            )
        )
        return 1

    lines = [
        f"Credentials: {source} ({credentials_info.get('client_email')})",
        "",
        "| Site URL | Permission |",
        "| --- | --- |",
    ]
    for site in sites:
        lines.append(f"| {site['siteUrl']} | {site['permissionLevel']} |")
    emit_output("\n".join(lines), args.output)
    return 0


def cmd_questions(args: argparse.Namespace) -> int:
    credentials_info, _ = load_service_account_info(args.credentials)
    service = build_service(credentials_info)
    site_url = args.site or choose_default_site(list_sites(service, credentials_info))
    start_date, end_date = resolve_date_range(
        days=args.days,
        start_date=args.start_date,
        end_date=args.end_date,
    )

    regexes = regexes_for_mode(args.mode, custom_regex=args.regex)
    raw_batches = []
    for regex in regexes:
        filter_groups = build_filter_groups(
            query_regex=regex,
            query_contains=args.contains,
            page_contains=args.page_contains,
        )
        batch = fetch_analytics_rows(
            service=service,
            credentials_info=credentials_info,
            site_url=site_url,
            start_date=start_date,
            end_date=end_date,
            dimensions=["query", "page"],
            filter_groups=filter_groups,
            search_type=args.search_type,
            data_state=args.data_state,
            max_rows=args.max_rows,
        )
        raw_batches.append(batch)

    merged_rows = merge_raw_rows(raw_batches)
    aggregated = aggregate_query_pages(
        merged_rows,
        min_impressions=args.min_impressions,
        high_impressions=args.high_impressions,
        low_ctr=args.low_ctr,
    )

    if args.format == "json":
        payload = {
            "site": site_url,
            "start_date": start_date,
            "end_date": end_date,
            "mode": args.mode,
            "regexes": regexes,
            "contains": args.contains,
            "page_contains": args.page_contains,
            "total_queries": len(aggregated),
            "queries": aggregated,
        }
        emit_output(json.dumps(payload, indent=2), args.output)
    elif args.format == "csv":
        emit_output(render_questions_csv(aggregated), args.output)
    else:
        emit_output(
            render_questions_table(aggregated, site_url, start_date, end_date, top=args.top),
            args.output,
        )
    return 0


def cmd_pages(args: argparse.Namespace) -> int:
    credentials_info, _ = load_service_account_info(args.credentials)
    service = build_service(credentials_info)
    site_url = args.site or choose_default_site(list_sites(service, credentials_info))
    start_date, end_date = resolve_date_range(
        days=args.days,
        start_date=args.start_date,
        end_date=args.end_date,
    )
    filter_groups = build_filter_groups(page_contains=args.page_contains)
    rows = fetch_analytics_rows(
        service=service,
        credentials_info=credentials_info,
        site_url=site_url,
        start_date=start_date,
        end_date=end_date,
        dimensions=["page"],
        filter_groups=filter_groups,
        search_type=args.search_type,
        data_state=args.data_state,
        max_rows=args.max_rows,
    )
    rows.sort(key=lambda r: (-float(r.get("impressions", 0)), -float(r.get("clicks", 0))))
    if args.format == "json":
        payload = {
            "site": site_url,
            "start_date": start_date,
            "end_date": end_date,
            "total_pages": len(rows),
            "pages": [
                {
                    "page": row.get("keys", [""])[0],
                    "impressions": int(round(float(row.get("impressions", 0)))),
                    "clicks": int(round(float(row.get("clicks", 0)))),
                    "ctr": round(float(row.get("ctr", 0.0)), 4),
                    "position": round(float(row.get("position", 0.0)), 2),
                }
                for row in rows
            ],
        }
        emit_output(json.dumps(payload, indent=2), args.output)
    else:
        emit_output(
            render_pages_table(rows, site_url, start_date, end_date, top=args.top),
            args.output,
        )
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    """Pull a rolling GSC snapshot and store it in MongoDB (MGscSnapshot) for /monitor/seo-funnel."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "newsblur_web.settings")
    with contextlib.redirect_stdout(io.StringIO()):
        import django

        django.setup()
    from apps.static.acquisition import collect_gsc_snapshot

    snapshot = collect_gsc_snapshot(window_days=args.days, site_url=args.site)
    if not snapshot:
        raise SearchConsoleError("Could not collect GSC snapshot; check credentials configuration.")
    payload = {
        "snapshot_date": snapshot.snapshot_date,
        "site_url": snapshot.site_url,
        "start_date": snapshot.start_date,
        "end_date": snapshot.end_date,
        "totals": snapshot.totals,
        "by_host": snapshot.by_host,
        "questions": snapshot.questions,
        "newsletters_indexed": snapshot.newsletters_indexed,
    }
    emit_output(json.dumps(payload, indent=2), args.output)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Read-only Google Search Console CLI for NewsBlur SEO and question discovery."
    )
    parser.add_argument(
        "--credentials",
        help="Optional path to a service account JSON file (defaults to Django settings).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    sites_parser = subparsers.add_parser(
        "sites", help="List Search Console properties accessible to this key."
    )
    sites_parser.add_argument("--format", choices=("table", "json"), default="table")
    sites_parser.add_argument("--output", help="Write output to a file path instead of stdout.")
    sites_parser.set_defaults(func=cmd_sites)

    questions_parser = subparsers.add_parser(
        "questions",
        help="Pull question queries and their ranking pages sorted by impressions.",
    )
    questions_parser.add_argument("--site", help="Search Console property URL (e.g. sc-domain:newsblur.com).")
    questions_parser.add_argument(
        "--mode",
        choices=("both", "leading", "broad", "all"),
        default="both",
        help=(
            "leading = tweet regex ^(how|what|...)\\b; broad = question word anywhere; "
            "both = union (default)."
        ),
    )
    questions_parser.add_argument("--regex", help="Custom RE2 query regex (overrides --mode).")
    questions_parser.add_argument("--contains", help="Optional query substring filter (e.g. newsblur).")
    questions_parser.add_argument("--page-contains", help="Optional ranking page URL substring filter.")
    questions_parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_LOOKBACK_DAYS,
        help=(
            f"Lookback window in days ending {DEFAULT_LAG_DAYS} days ago "
            f"(default: {DEFAULT_LOOKBACK_DAYS})."
        ),
    )
    questions_parser.add_argument("--start-date", help="Explicit start date (YYYY-MM-DD).")
    questions_parser.add_argument("--end-date", help="Explicit end date (YYYY-MM-DD).")
    questions_parser.add_argument(
        "--search-type",
        choices=("web", "image", "video", "news", "discover"),
        default="web",
    )
    questions_parser.add_argument("--data-state", choices=("final", "all"), default="final")
    questions_parser.add_argument("--min-impressions", type=int, default=1)
    questions_parser.add_argument("--high-impressions", type=int, default=100)
    questions_parser.add_argument("--low-ctr", type=float, default=0.02)
    questions_parser.add_argument("--max-rows", type=int, help="Cap raw API rows fetched per query batch.")
    questions_parser.add_argument("--top", type=int, default=50, help="Rows to show in table mode (0 = all).")
    questions_parser.add_argument("--format", choices=("table", "json", "csv"), default="table")
    questions_parser.add_argument("--output", help="Write output to a file path instead of stdout.")
    questions_parser.set_defaults(func=cmd_questions)

    pages_parser = subparsers.add_parser("pages", help="Pull top landing pages sorted by impressions.")
    pages_parser.add_argument("--site", help="Search Console property URL.")
    pages_parser.add_argument("--page-contains", help="Optional page URL substring filter.")
    pages_parser.add_argument("--days", type=int, default=DEFAULT_LOOKBACK_DAYS)
    pages_parser.add_argument("--start-date", help="Explicit start date (YYYY-MM-DD).")
    pages_parser.add_argument("--end-date", help="Explicit end date (YYYY-MM-DD).")
    pages_parser.add_argument(
        "--search-type",
        choices=("web", "image", "video", "news", "discover"),
        default="web",
    )
    pages_parser.add_argument("--data-state", choices=("final", "all"), default="final")
    pages_parser.add_argument("--max-rows", type=int)
    pages_parser.add_argument("--top", type=int, default=50)
    pages_parser.add_argument("--format", choices=("table", "json"), default="table")
    pages_parser.add_argument("--output", help="Write output to a file path instead of stdout.")
    pages_parser.set_defaults(func=cmd_pages)

    collect_parser = subparsers.add_parser(
        "collect",
        help="Pull a rolling GSC snapshot into MongoDB (MGscSnapshot) for Grafana/Prometheus.",
    )
    collect_parser.add_argument("--site", help="Search Console property URL.")
    collect_parser.add_argument("--days", type=int, default=28, help="Rolling window in days (default: 28).")
    collect_parser.add_argument("--output", help="Write saved snapshot summary JSON to a file path.")
    collect_parser.set_defaults(func=cmd_collect)

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    warnings.filterwarnings("ignore", category=FutureWarning, module=r"^google\.")
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (SearchConsoleError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
