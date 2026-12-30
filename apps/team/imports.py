"""Google Alerts bulk import and Team Folder OPML 2.0 import/export (Step 21: Sources, Section 15).

- Google Alerts import: accepts pasted Google Alerts RSS URLs (`https://www.google.com/alerts/feeds/...`),
  newline/comma lists, OR Google Alerts OPML XML exports, and adds them into a chosen team folder.
- Team Folder OPML export: exports a single team folder subtree OR the entire visible team folder tree as
  OPML 2.0 XML — strictly team folders ONLY, NEVER any teammate's private subscriptions.
- Team Folder OPML import: parses uploaded/pasted OPML 2.0 XML, creates nested subfolders under the chosen
  team folder, and subscribes every valid http/https feed into the team."""

import datetime
import re
import urllib.parse
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape

from apps.rss_feeds.models import Feed
from apps.team.folder_edits import create_team_folder
from apps.team.folders import TeamFolderTree, sees
from apps.team.media_sources import get_or_create_feed_for_url
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolder
from apps.team.sites import add_team_site
from utils.url_safety import UnsafeUrlError, validate_public_url

GOOGLE_ALERTS_HOST_RE = re.compile(r"^(?:www\.)?google\.[a-z.]{2,12}$", re.IGNORECASE)
MAX_IMPORT_FEEDS = 250
MAX_OPML_BYTES = 2 * 1024 * 1024


def _safe_parse_xml(raw_xml):
    """Parse XML rejecting DOCTYPE/ENTITY declarations to prevent XXE/billion-laughs attacks."""
    text = (raw_xml or "").strip()
    if not text or len(text.encode("utf-8")) > MAX_OPML_BYTES:
        return None
    if "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        return None
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def _is_google_alerts_url(url):
    parts = urllib.parse.urlsplit((url or "").strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    return bool(GOOGLE_ALERTS_HOST_RE.match(parts.hostname) and parts.path.startswith("/alerts/feeds/"))


def _extract_google_alert_entries(raw_input):
    """Extract `(url, title)` pairs from Google Alerts OPML XML or pasted URLs."""
    text = (raw_input or "").strip()
    if not text:
        return []
    entries = []
    if text.startswith("<") and "<opml" in text.lower():
        root = _safe_parse_xml(text)
        if root is not None:
            for outline in root.iter("outline"):
                xml_url = (outline.attrib.get("xmlUrl") or outline.attrib.get("xmlurl") or "").strip()
                title = (outline.attrib.get("title") or outline.attrib.get("text") or "").strip()
                if xml_url:
                    entries.append((xml_url, title))
            return entries

    # Plain newline/comma/whitespace-separated URLs or "Label: https://..." lines.
    for line in re.split(r"[\r\n,]+", text):
        part = line.strip()
        if not part:
            continue
        url_match = re.search(r"https?://[^\s<>\"']+", part)
        if url_match:
            url = url_match.group(0).rstrip(").;,")
            label = part[: url_match.start()].strip(" -:\t")
            entries.append((url, label))
        else:
            entries.append((part, ""))
    return entries


def import_google_alerts(member, folder_id, raw_input):
    """Bulk-import Google Alerts RSS feeds (pasted URLs or Google Alerts OPML) into a team folder."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"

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

    entries = _extract_google_alert_entries(raw_input)
    if not entries:
        return None, "invalid_google_alerts"

    existing_urls = set()
    target_fid = team_folder.pk if team_folder else None
    if target_fid:
        existing_feed_ids = TeamFeed.objects.filter(
            team_id=member.team_id, team_folder_id=target_fid
        ).values_list("feed_id", flat=True)
        existing_urls = set(
            Feed.objects.filter(pk__in=existing_feed_ids).values_list("feed_address", flat=True)
        )

    added = []
    existing = []
    invalid = []
    seen = set()

    for url, label in entries[:MAX_IMPORT_FEEDS]:
        if url in seen:
            continue
        seen.add(url)
        if not _is_google_alerts_url(url):
            invalid.append(url)
            continue
        try:
            validate_public_url(url)
        except UnsafeUrlError:
            invalid.append(url)
            continue
        if url in existing_urls:
            existing.append(url)
            continue
        title = label or "Google Alert"
        feed = get_or_create_feed_for_url(url, title=title)
        reason = add_team_site(member, team_folder, feed)
        if reason:
            invalid.append(url)
            continue
        added.append({"feed_id": feed.pk, "title": feed.feed_title or title, "url": url})

    if not added and not existing:
        return None, "invalid_google_alerts"

    TeamActivity.log(
        member.team,
        member.user,
        "google_alerts_imported",
        folder_id=target_fid,
        added_count=len(added),
        existing_count=len(existing),
    )
    return {
        "added": added,
        "added_count": len(added),
        "existing_count": len(existing),
        "invalid_count": len(invalid),
        "invalid": invalid[:20],
        "folder_id": target_fid,
    }, None


def export_team_opml(member, folder_id=None):
    """Export one team folder subtree (or the entire visible team folder tree) as valid OPML 2.0 XML.
    NEVER includes any personal/private UserSubscription feeds."""
    tree = TeamFolderTree(member.team)
    visible_folder_ids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}

    if folder_id not in (None, ""):
        try:
            root_fid = int(folder_id)
        except (TypeError, ValueError):
            return None, None, "not_found"
        if root_fid not in visible_folder_ids:
            return None, None, "not_found"
        root_ids = [root_fid]
        path = tree.path(root_fid)
        export_title = "%s — %s" % (member.team.name, path[-1] if path else member.team.name)
        filename_slug = (
            re.sub(r"[^a-zA-Z0-9_-]+", "-", (path[-1] if path else member.team.name)).strip("-").lower()
        )
    else:
        root_ids = [
            fid
            for fid, meta in tree.folders.items()
            if fid in visible_folder_ids and meta.get("parent_id") not in visible_folder_ids
        ]
        export_title = "%s Team Feeds" % member.team.name
        filename_slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", member.team.name).strip("-").lower()

    # Load feeds per visible folder.
    folder_feeds = {}
    feed_ids = set()
    for feed_id, fid in TeamFeed.objects.filter(
        team_id=member.team_id, team_folder_id__in=visible_folder_ids
    ).values_list("feed_id", "team_folder_id"):
        folder_feeds.setdefault(fid, []).append(feed_id)
        feed_ids.add(feed_id)
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=feed_ids)}

    def render_folder(fid, indent=4):
        pad = " " * indent
        title = tree.folders[fid].get("title") or member.team.name
        lines = [
            '%s<outline text="%s" title="%s">'
            % (pad, xml_escape(title, {'"': "&quot;"}), xml_escape(title, {'"': "&quot;"}))
        ]
        for feed_id in folder_feeds.get(fid, ()):
            f = feeds.get(feed_id)
            if not f or not f.feed_address:
                continue
            ftitle = xml_escape(f.feed_title or f.feed_address, {'"': "&quot;"})
            xml_url = xml_escape(f.feed_address, {'"': "&quot;"})
            html_url = xml_escape(f.feed_link or f.feed_address, {'"': "&quot;"})
            lines.append(
                '%s  <outline type="rss" text="%s" title="%s" xmlUrl="%s" htmlUrl="%s" />'
                % (pad, ftitle, ftitle, xml_url, html_url)
            )
        for child_id in tree.children.get(fid, ()):
            if child_id in visible_folder_ids:
                lines.extend(render_folder(child_id, indent=indent + 2))
        lines.append("%s</outline>" % pad)
        return lines

    body_lines = []
    for fid in root_ids:
        body_lines.extend(render_folder(fid, indent=4))

    now_rfc = datetime.datetime.utcnow().strftime("%a, %d %b %Y %H:%M:%S GMT")
    xml_doc = "\n".join(
        [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<opml version="2.0">',
            "  <head>",
            "    <title>%s</title>" % xml_escape(export_title),
            "    <dateCreated>%s</dateCreated>" % now_rfc,
            "  </head>",
            "  <body>",
            *body_lines,
            "  </body>",
            "</opml>",
        ]
    )
    filename = "%s-team-feeds.opml" % (filename_slug or "team")
    return xml_doc, filename, None


def import_team_opml(member, folder_id, opml_xml):
    """Import an OPML 2.0 file into a team folder, preserving nested subfolders and subscribing each feed."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    root = _safe_parse_xml(opml_xml)
    if root is None:
        return None, "invalid_opml"
    body = root.find("body")
    if body is None:
        return None, "invalid_opml"

    tree = TeamFolderTree(member.team)
    base_folder = None
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if fid not in tree.folders:
            return None, "not_found"
        base_folder = TeamFolder.objects.filter(team_id=member.team_id, pk=fid).first()
        if not base_folder:
            return None, "not_found"
    else:
        base_folder = TeamFolder.root_of(member.team)

    stats = {"folders_created": 0, "feeds_added": 0, "feeds_existing": 0, "errors": 0}
    processed = [0]

    def get_or_create_child_folder(parent, title):
        clean_title = " ".join((title or "").split())[:64]
        if not clean_title:
            return parent
        existing = TeamFolder.objects.filter(
            team_id=member.team_id, parent_id=parent.pk, title__iexact=clean_title
        ).first()
        if existing:
            return existing
        created, err = create_team_folder(member, parent.pk, clean_title)
        if created and not err:
            stats["folders_created"] += 1
            return created
        return parent

    def walk(node, current_folder, depth=0):
        if depth > 6 or processed[0] >= MAX_IMPORT_FEEDS:
            return
        for child in node:
            if child.tag.lower() != "outline":
                continue
            xml_url = (child.attrib.get("xmlUrl") or child.attrib.get("xmlurl") or "").strip()
            title = (child.attrib.get("title") or child.attrib.get("text") or "").strip()
            if xml_url:
                if processed[0] >= MAX_IMPORT_FEEDS:
                    return
                processed[0] += 1
                try:
                    validate_public_url(xml_url)
                except UnsafeUrlError:
                    stats["errors"] += 1
                    continue
                feed = get_or_create_feed_for_url(xml_url, title=title)
                already = TeamFeed.objects.filter(
                    team_id=member.team_id, team_folder_id=current_folder.pk, feed_id=feed.pk
                ).exists()
                if already:
                    stats["feeds_existing"] += 1
                    continue
                reason = add_team_site(member, current_folder, feed)
                if reason:
                    stats["errors"] += 1
                else:
                    stats["feeds_added"] += 1
            elif len(child) > 0:
                sub = get_or_create_child_folder(current_folder, title)
                walk(child, sub, depth=depth + 1)

    walk(body, base_folder, depth=0)
    TeamActivity.log(
        member.team,
        member.user,
        "team_opml_imported",
        folder_id=base_folder.pk,
        folders_created=stats["folders_created"],
        feeds_added=stats["feeds_added"],
    )
    stats["folder_id"] = base_folder.pk
    return stats, None
