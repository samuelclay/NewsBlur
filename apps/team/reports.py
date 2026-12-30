"""Weekly team reports as JSON, native PDF, Excel (.xlsx), or CSV (Step 20: Digests and reports).

Honors team branding (team name, accent color) and Premium Team Enterprise White Label (strips all NewsBlur
branding from PDF and Excel exports; Team tier includes a quiet NewsBlur attribution line)."""

import csv
import datetime
import io

import xlsxwriter
from django.core.cache import cache

from apps.rss_feeds.models import Feed, MStory
from apps.team import branding
from apps.team.folders import TeamFolderTree
from apps.team.models import (
    TeamActivity,
    TeamBrokenFeedAlert,
    TeamDigestEvent,
    TeamDigestSend,
    TeamFeed,
    TeamFolderDay,
    TeamMember,
)

REPORT_CACHE_TTL_SECONDS = 180


def _report_cache_key(team, days):
    return "team:weekly_report:%s:%s:%s" % (team.pk, int(days), int(team.folders_version or 0))


def _branding_payload(brand):
    return {
        "white_label": brand["white_label"],
        "show_newsblur_branding": brand["show_newsblur_branding"],
        "accent_color": brand["accent_color"],
        "logo_url": brand["logo_url"],
    }


def build_weekly_report(team, days=7, now=None):
    """Aggregate the past `days` (default 7) of team activity, folder volume, reading coverage, broken feeds, and
    digest engagement into a structured report dict. Counts stories in MongoDB and caches the built report
    briefly (keyed by team, days, and folders_version) so JSON + exports don't recompute twice."""
    brand = branding.effective_branding(team)
    cache_key = _report_cache_key(team, days) if now is None else None
    if cache_key:
        cached = cache.get(cache_key)
        if cached is not None:
            out = dict(cached)
            out["team_name"] = team.name
            out["branding"] = _branding_payload(brand)
            return out

    now = now or datetime.datetime.now()
    since = now - datetime.timedelta(days=days)
    since_date = since.date()
    tree = TeamFolderTree(team)

    # Stories received per folder over the past `days`, counted via MongoDB aggregation.
    team_feeds = list(TeamFeed.objects.filter(team_id=team.pk).values_list("feed_id", "team_folder_id"))
    folder_feed_map = {}
    all_feed_ids = set()
    for feed_id, fid in team_feeds:
        folder_feed_map.setdefault(fid, set()).add(feed_id)
        all_feed_ids.add(feed_id)

    feed_story_counts = {}
    if all_feed_ids:
        pipeline = [
            {
                "$match": {
                    "story_feed_id": {"$in": list(all_feed_ids)},
                    "story_date": {"$gte": since},
                }
            },
            {
                "$group": {
                    "_id": "$story_feed_id",
                    "count": {"$sum": 1},
                }
            },
        ]
        for row in MStory._get_collection().aggregate(pipeline):
            feed_story_counts[row["_id"]] = int(row["count"])

    # Folder read/arrived counts from TeamFolderDay where recorded (`own` holds {"in", "read", ...}).
    day_totals = {}
    for row in TeamFolderDay.objects.filter(team_id=team.pk, day__gte=since_date).only(
        "team_folder_id", "own"
    ):
        own = row.own or {}
        prev_read, prev_arrived = day_totals.get(row.team_folder_id, (0, 0))
        day_totals[row.team_folder_id] = (
            prev_read + int(own.get("read", 0) or 0),
            prev_arrived + int(own.get("in", 0) or 0),
        )

    folder_rows = []
    total_stories = 0
    total_read = 0
    for fid in sorted(tree.folders.keys()):
        fids = folder_feed_map.get(fid, set())
        mongo_count = sum(feed_story_counts.get(feed_id, 0) for feed_id in fids)
        day_read, day_arrived = day_totals.get(fid, (0, 0))
        received = max(mongo_count, day_arrived)
        read_pct = round(100.0 * min(day_read, received) / received, 1) if received > 0 else 0.0
        total_stories += received
        total_read += day_read
        path = tree.path(fid)
        folder_rows.append(
            {
                "folder_id": fid,
                "title": " / ".join(path) if path else team.name,
                "feed_count": len(fids),
                "stories_received": received,
                "stories_read": day_read,
                "read_pct": read_pct,
                "read_mode": tree.folders[fid].get("read_mode", "shared"),
            }
        )

    # Top feeds by story volume.
    top_feed_ids = [
        fid for fid, _ in sorted(feed_story_counts.items(), key=lambda kv: kv[1], reverse=True)[:10]
    ]
    feed_titles = {
        f.pk: (f.feed_title or f.feed_address or "Feed #%s" % f.pk)
        for f in Feed.objects.filter(pk__in=top_feed_ids)
    }
    top_feeds = [
        {"feed_id": fid, "title": feed_titles.get(fid, "Feed #%s" % fid), "stories": feed_story_counts[fid]}
        for fid in top_feed_ids
    ]

    # Teammate activity counts from TeamActivity over the window.
    members = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .select_related("user")
        .order_by("user__username")
    )
    activity_counts = {}
    for act in TeamActivity.objects.filter(team_id=team.pk, created_date__gte=since).values(
        "actor_id", "action"
    ):
        uid = act["actor_id"]
        if not uid:
            continue
        bucket = activity_counts.setdefault(uid, {"actions": 0, "claims": 0, "comments": 0, "saves": 0})
        bucket["actions"] += 1
        a = act["action"] or ""
        if "claim" in a:
            bucket["claims"] += 1
        elif "comment" in a:
            bucket["comments"] += 1
        elif "save" in a or "board" in a:
            bucket["saves"] += 1

    teammate_rows = []
    for m in members:
        b = activity_counts.get(m.user_id, {})
        teammate_rows.append(
            {
                "user_id": m.user_id,
                "username": m.user.username,
                "actions": b.get("actions", 0),
                "claims": b.get("claims", 0),
                "comments": b.get("comments", 0),
                "saves": b.get("saves", 0),
            }
        )

    # Broken feeds & digest engagement over the window.
    broken_count = TeamBrokenFeedAlert.objects.filter(team_id=team.pk, alerted_date__gte=since).count()
    sends = list(TeamDigestSend.objects.filter(team_id=team.pk, sent_date__gte=since))
    send_ids = [s.pk for s in sends]
    digest_opens = (
        TeamDigestEvent.objects.filter(send_id__in=send_ids, kind=TeamDigestEvent.KIND_OPEN).count()
        if send_ids
        else 0
    )
    digest_clicks = (
        TeamDigestEvent.objects.filter(send_id__in=send_ids, kind=TeamDigestEvent.KIND_CLICK).count()
        if send_ids
        else 0
    )

    report = {
        "team_name": team.name,
        "period_start": since.strftime("%Y-%m-%d"),
        "period_end": now.strftime("%Y-%m-%d"),
        "days": days,
        "branding": _branding_payload(brand),
        "summary": {
            "folders": len(folder_rows),
            "feeds": len(all_feed_ids),
            "teammates": len(teammate_rows),
            "stories_received": total_stories,
            "stories_read": total_read,
            "read_pct": round(100.0 * min(total_read, total_stories) / total_stories, 1)
            if total_stories > 0
            else 0.0,
            "broken_feed_alerts": broken_count,
            "digests_sent": len(sends),
            "digest_opens": digest_opens,
            "digest_clicks": digest_clicks,
        },
        "folders": folder_rows,
        "top_feeds": top_feeds,
        "teammates": teammate_rows,
    }
    if cache_key:
        cache.set(cache_key, report, REPORT_CACHE_TTL_SECONDS)
    return report


def _hex_to_rgb_floats(hex_color):
    clean = (hex_color or "#3B6B46").lstrip("#")
    if len(clean) != 6:
        return (0.23, 0.42, 0.27)
    try:
        return (
            int(clean[0:2], 16) / 255.0,
            int(clean[2:4], 16) / 255.0,
            int(clean[4:6], 16) / 255.0,
        )
    except ValueError:
        return (0.23, 0.42, 0.27)


def _pdf_escape(text):
    # Encode as Latin-1 safe ASCII with standard PDF string escapes.
    safe = (text or "").encode("ascii", "replace").decode("ascii")
    return safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def render_weekly_report_pdf(report):
    """Render a clean, valid multi-page PDF 1.4 document with zero native C dependencies, honoring team accent
    color and Enterprise White Label."""
    accent_r, accent_g, accent_b = _hex_to_rgb_floats(report["branding"]["accent_color"])
    show_nb = report["branding"]["show_newsblur_branding"]

    # Build lines as (style, text) tuples, paginating cleanly at ~44 lines per page.
    lines = []
    s = report["summary"]
    lines.append(("h2", "Overview (%s to %s)" % (report["period_start"], report["period_end"])))
    lines.append(
        (
            "body",
            "Folders: %d   |   Feeds: %d   |   Teammates: %d   |   Broken feed alerts: %d"
            % (s["folders"], s["feeds"], s["teammates"], s["broken_feed_alerts"]),
        )
    )
    lines.append(
        (
            "body",
            "Stories received: %d   |   Stories read: %d (%.1f%%)"
            % (s["stories_received"], s["stories_read"], s["read_pct"]),
        )
    )
    lines.append(
        (
            "body",
            "Digests sent: %d   |   Opens: %d   |   Clicks: %d"
            % (s["digests_sent"], s["digest_opens"], s["digest_clicks"]),
        )
    )
    lines.append(("spacer", ""))

    lines.append(("h2", "Team Folders"))
    lines.append(("header", "%-32s %6s %9s %8s %7s" % ("Folder", "Feeds", "Received", "Read", "Read %")))
    for f in report["folders"]:
        lines.append(
            (
                "mono",
                "%-32s %6d %9d %8d %6.1f%%"
                % (f["title"][:32], f["feed_count"], f["stories_received"], f["stories_read"], f["read_pct"]),
            )
        )
    lines.append(("spacer", ""))

    if report["top_feeds"]:
        lines.append(("h2", "Top Feeds"))
        lines.append(("header", "%-48s %10s" % ("Feed", "Stories")))
        for f in report["top_feeds"]:
            lines.append(("mono", "%-48s %10d" % (f["title"][:48], f["stories"])))
        lines.append(("spacer", ""))

    lines.append(("h2", "Teammates"))
    lines.append(("header", "%-28s %8s %8s %9s %7s" % ("Teammate", "Actions", "Claims", "Comments", "Saves")))
    for m in report["teammates"]:
        lines.append(
            (
                "mono",
                "%-28s %8d %8d %9d %7d"
                % (m["username"][:28], m["actions"], m["claims"], m["comments"], m["saves"]),
            )
        )

    # Paginate into Letter pages (612 x 792 pt).
    pages = []
    cur = []
    y = 700
    for style, text in lines:
        step = 20 if style == "h2" else (10 if style == "spacer" else 15)
        if y - step < 65:
            pages.append(cur)
            cur = []
            y = 720
        cur.append((y, style, text))
        y -= step
    if cur or not pages:
        pages.append(cur)

    objects = []

    def add_obj(body_bytes):
        objects.append(body_bytes)
        return len(objects)

    font_regular = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    font_mono = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")

    page_obj_ids = []
    pages_root_id = len(objects) + 1 + len(pages) * 2

    for idx, page_lines in enumerate(pages):
        cmds = []
        # Top accent banner bar.
        cmds.append("%.3f %.3f %.3f rg 0 778 612 14 re f" % (accent_r, accent_g, accent_b))
        if idx == 0:
            title_line = "%s - Weekly Report" % report["team_name"]
            cmds.append("0.11 0.12 0.11 rg BT /F2 18 Tf 48 742 Td (%s) Tj ET" % _pdf_escape(title_line))
            sub_line = "%s to %s" % (report["period_start"], report["period_end"])
            cmds.append("0.42 0.44 0.42 rg BT /F1 10 Tf 48 725 Td (%s) Tj ET" % _pdf_escape(sub_line))
        for y_pos, style, text in page_lines:
            if style == "spacer":
                continue
            if style == "h2":
                cmds.append(
                    "%.3f %.3f %.3f rg BT /F2 12 Tf 48 %d Td (%s) Tj ET"
                    % (accent_r, accent_g, accent_b, y_pos, _pdf_escape(text))
                )
            elif style == "header":
                cmds.append("0.30 0.32 0.30 rg BT /F3 9 Tf 48 %d Td (%s) Tj ET" % (y_pos, _pdf_escape(text)))
            elif style == "mono":
                cmds.append("0.15 0.16 0.15 rg BT /F3 9 Tf 48 %d Td (%s) Tj ET" % (y_pos, _pdf_escape(text)))
            else:
                cmds.append("0.15 0.16 0.15 rg BT /F1 10 Tf 48 %d Td (%s) Tj ET" % (y_pos, _pdf_escape(text)))

        footer_text = "%s - Page %d of %d" % (report["team_name"], idx + 1, len(pages))
        if show_nb:
            footer_text += " - Generated by NewsBlur"
        cmds.append("0.45 0.47 0.45 rg BT /F1 8 Tf 48 36 Td (%s) Tj ET" % _pdf_escape(footer_text))

        stream = "\n".join(cmds).encode("ascii")
        content_id = add_obj(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
        page_id = add_obj(
            (
                "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                "/Resources << /Font << /F1 %d 0 R /F2 %d 0 R /F3 %d 0 R >> >> "
                "/Contents %d 0 R >>"
            ).encode("ascii")
            % (pages_root_id, font_regular, font_bold, font_mono, content_id)
        )
        page_obj_ids.append(page_id)

    kids = " ".join("%d 0 R" % pid for pid in page_obj_ids).encode("ascii")
    pages_id = add_obj(b"<< /Type /Pages /Kids [%s] /Count %d >>" % (kids, len(page_obj_ids)))
    catalog_id = add_obj(b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id)

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(buf.tell())
        buf.write(("%d 0 obj\n" % i).encode("ascii"))
        buf.write(obj)
        buf.write(b"\nendobj\n")
    xref_pos = buf.tell()
    buf.write(("xref\n0 %d\n" % (len(objects) + 1)).encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.write(("%010d 00000 n \n" % off).encode("ascii"))
    buf.write(
        (
            "trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objects) + 1, catalog_id, xref_pos)
        ).encode("ascii")
    )
    return buf.getvalue()


def render_weekly_report_xlsx(report):
    """Render the weekly team report as an Excel (.xlsx) workbook with Summary, Folders, Top Feeds, and Teammates."""
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    accent = report["branding"]["accent_color"]
    title_fmt = wb.add_format({"bold": True, "font_size": 14, "font_color": accent})
    head_fmt = wb.add_format({"bold": True, "bg_color": accent, "font_color": "#FFFFFF"})
    bold_fmt = wb.add_format({"bold": True})

    ws = wb.add_worksheet("Summary")
    ws.write(0, 0, "%s — Weekly Report" % report["team_name"], title_fmt)
    ws.write(1, 0, "Period")
    ws.write(1, 1, "%s to %s" % (report["period_start"], report["period_end"]))
    s = report["summary"]
    metrics = [
        ("Folders", s["folders"]),
        ("Feeds", s["feeds"]),
        ("Teammates", s["teammates"]),
        ("Stories received", s["stories_received"]),
        ("Stories read", s["stories_read"]),
        ("Read %", s["read_pct"]),
        ("Broken feed alerts", s["broken_feed_alerts"]),
        ("Digests sent", s["digests_sent"]),
        ("Digest opens", s["digest_opens"]),
        ("Digest clicks", s["digest_clicks"]),
    ]
    for idx, (label, val) in enumerate(metrics, start=3):
        ws.write(idx, 0, label, bold_fmt)
        ws.write(idx, 1, val)
    if report["branding"]["show_newsblur_branding"]:
        ws.write(len(metrics) + 5, 0, "Generated by NewsBlur")
    ws.set_column(0, 0, 24)
    ws.set_column(1, 1, 24)

    wf = wb.add_worksheet("Folders")
    for c, h in enumerate(["Folder", "Feeds", "Stories Received", "Stories Read", "Read %", "Read Mode"]):
        wf.write(0, c, h, head_fmt)
    for r, row in enumerate(report["folders"], start=1):
        wf.write(r, 0, row["title"])
        wf.write(r, 1, row["feed_count"])
        wf.write(r, 2, row["stories_received"])
        wf.write(r, 3, row["stories_read"])
        wf.write(r, 4, row["read_pct"])
        wf.write(r, 5, row["read_mode"])
    wf.set_column(0, 0, 32)

    wt = wb.add_worksheet("Top Feeds")
    for c, h in enumerate(["Feed", "Stories"]):
        wt.write(0, c, h, head_fmt)
    for r, row in enumerate(report["top_feeds"], start=1):
        wt.write(r, 0, row["title"])
        wt.write(r, 1, row["stories"])
    wt.set_column(0, 0, 44)

    wm = wb.add_worksheet("Teammates")
    for c, h in enumerate(["Teammate", "Actions", "Claims", "Comments", "Saves"]):
        wm.write(0, c, h, head_fmt)
    for r, row in enumerate(report["teammates"], start=1):
        wm.write(r, 0, row["username"])
        wm.write(r, 1, row["actions"])
        wm.write(r, 2, row["claims"])
        wm.write(r, 3, row["comments"])
        wm.write(r, 4, row["saves"])
    wm.set_column(0, 0, 24)

    wb.close()
    return buf.getvalue()


def render_weekly_report_csv(report):
    """Render the folder breakdown as a UTF-8 CSV spreadsheet."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Folder", "Feeds", "Stories Received", "Stories Read", "Read %", "Read Mode"])
    for row in report["folders"]:
        writer.writerow(
            [
                row["title"],
                row["feed_count"],
                row["stories_received"],
                row["stories_read"],
                row["read_pct"],
                row["read_mode"],
            ]
        )
    return buf.getvalue().encode("utf-8")
