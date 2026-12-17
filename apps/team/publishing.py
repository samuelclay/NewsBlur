"""Per-folder external publishing: Public read-only page, RSS 2.0 & JSON Feed 1.1 output feeds, and
embeddable intranet widget (Step 20: Digests and reports).

Decisions locked in with Sam:
- All three surfaces are OFF by default per folder; any active teammate can toggle Public page, RSS/JSON feed,
  and Embeddable widget independently with rotatable unguessable token URLs.
- Strict privacy boundary: public surfaces expose ONLY public story metadata (title, permalink, summary,
  published date, feed title, authors, thumbnail). NEVER team comments, saved notes, read status, claims, or
  teammate names!
- Honors team branding (team name, logo, accent color) and Enterprise-only White Label (removes NewsBlur links
  and "Powered by NewsBlur" footer)."""

import datetime
import email.utils
import html as html_mod
import json
import re
import secrets
import urllib.parse
from xml.sax.saxutils import escape as xml_escape

from bs4 import BeautifulSoup
from django.contrib.sites.models import Site
from django.db import transaction
from django.urls import reverse

from apps.rss_feeds.models import Feed, MStory
from apps.team import branding
from apps.team.folders import TeamFolderTree
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolderPublish

MAX_PUBLIC_STORIES = 50
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]?$")


def _domain():
    try:
        return Site.objects.get_current().domain
    except Exception:
        return "newsblur.com"


def _base_url():
    return "https://%s" % _domain()


def _new_token():
    return secrets.token_urlsafe(24)


def _safe_http_url(url):
    text = (url or "").strip()
    if not text:
        return ""
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    return text


def _folder_stories(pub, limit=30):
    """Fetch public-only story metadata for a published team folder. Never touches team comments, notes, read state,
    claims, or member names."""
    tree = TeamFolderTree(pub.team)
    fid = pub.team_folder_id
    if fid not in tree.folders:
        return []
    subtree = {fid}
    stack = [fid]
    while stack:
        cur = stack.pop()
        for child in tree.children.get(cur, ()):
            if child not in subtree:
                subtree.add(child)
                stack.append(child)
    feed_ids = list(
        TeamFeed.objects.filter(team_id=pub.team_id, team_folder_id__in=subtree)
        .values_list("feed_id", flat=True)
        .distinct()
    )
    if not feed_ids:
        return []
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=feed_ids)}
    max_n = max(1, min(MAX_PUBLIC_STORIES, int(limit or 30)))
    rows = MStory.objects(story_feed_id__in=feed_ids).order_by("-story_date")[:max_n]
    stories = []
    for st in rows:
        feed = feeds.get(st.story_feed_id)
        raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
        summary = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
        summary = " ".join(summary.split())
        if len(summary) > 280:
            summary = summary[:279].rstrip() + "…"
        thumb = ""
        for u in getattr(st, "image_urls", None) or ():
            safe = _safe_http_url(u)
            if safe:
                thumb = safe
                break
        stories.append(
            {
                "id": st.story_hash,
                "title": html_mod.unescape(st.story_title or "").strip() or "Untitled story",
                "url": _safe_http_url(st.story_permalink),
                "summary": summary,
                "feed_title": (feed.feed_title if feed else "") or "Feed",
                "author": (getattr(st, "story_author_name", "") or "").strip(),
                "thumbnail": thumb,
                "date": st.story_date,
                "date_iso": st.story_date.strftime("%Y-%m-%dT%H:%M:%SZ") if st.story_date else "",
                "date_label": st.story_date.strftime("%b %d, %Y") if st.story_date else "",
            }
        )
    return stories


def serialize_publish(pub, folder_title):
    base = _base_url()
    page_url = (
        "%s%s" % (base, reverse("team-public-page", kwargs={"token": pub.public_page_token}))
        if pub and pub.public_page_enabled and pub.public_page_token
        else None
    )
    rss_url = (
        "%s%s" % (base, reverse("team-folder-rss", kwargs={"token": pub.feed_token}))
        if pub and pub.feed_enabled and pub.feed_token
        else None
    )
    json_url = (
        "%s%s" % (base, reverse("team-folder-json", kwargs={"token": pub.feed_token}))
        if pub and pub.feed_enabled and pub.feed_token
        else None
    )
    widget_url = (
        "%s%s" % (base, reverse("team-folder-widget", kwargs={"token": pub.widget_token}))
        if pub and pub.widget_enabled and pub.widget_token
        else None
    )
    widget_js_url = (
        "%s%s" % (base, reverse("team-folder-widget-js", kwargs={"token": pub.widget_token}))
        if pub and pub.widget_enabled and pub.widget_token
        else None
    )
    iframe_snippet = (
        '<iframe src="%s" style="width:100%%;min-height:480px;border:0;" loading="lazy"></iframe>'
        % widget_url
        if widget_url
        else None
    )
    script_snippet = '<script async src="%s"></script>' % widget_js_url if widget_js_url else None
    return {
        "folder_id": pub.team_folder_id if pub else None,
        "folder_title": folder_title,
        "public_page_enabled": bool(pub and pub.public_page_enabled),
        "public_page_url": page_url,
        "public_page_slug": (pub.public_page_slug or "") if pub else "",
        "public_page_title": (pub.public_page_title or "") if pub else "",
        "public_page_description": (pub.public_page_description or "") if pub else "",
        "feed_enabled": bool(pub and pub.feed_enabled),
        "rss_url": rss_url,
        "json_url": json_url,
        "widget_enabled": bool(pub and pub.widget_enabled),
        "widget_url": widget_url,
        "widget_theme": (pub.widget_theme or TeamFolderPublish.THEME_AUTO)
        if pub
        else TeamFolderPublish.THEME_AUTO,
        "widget_max_stories": int(pub.widget_max_stories) if pub else 10,
        "widget_show_summaries": bool(pub.widget_show_summaries) if pub else True,
        "iframe_snippet": iframe_snippet,
        "script_snippet": script_snippet,
    }


def get_folder_publish(member, folder_id):
    tree = TeamFolderTree(member.team)
    if folder_id not in tree.folders:
        return None, "not_found"
    path = tree.path(folder_id)
    folder_title = path[-1] if path else member.team.name
    pub = TeamFolderPublish.objects.filter(team_id=member.team_id, team_folder_id=folder_id).first()
    data = serialize_publish(pub, folder_title)
    data["folder_id"] = folder_id
    data["can_edit"] = member.team.status == Team.STATUS_ACTIVE
    return data, None


def list_folder_publishes(member):
    tree = TeamFolderTree(member.team)
    pubs = {p.team_folder_id: p for p in TeamFolderPublish.objects.filter(team_id=member.team_id)}
    out = []
    for fid in sorted(tree.folders.keys()):
        path = tree.path(fid)
        title = path[-1] if path else member.team.name
        data = serialize_publish(pubs.get(fid), title)
        data["folder_id"] = fid
        out.append(data)
    return out


def save_folder_publish(member, folder_id, payload):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    theme = (payload.get("widget_theme") or TeamFolderPublish.THEME_AUTO).strip().lower()
    if theme not in dict(TeamFolderPublish.THEME_CHOICES):
        return None, "invalid_publish"
    try:
        max_stories = int(payload.get("widget_max_stories", 10) or 10)
    except (TypeError, ValueError):
        return None, "invalid_publish"
    if not (1 <= max_stories <= MAX_PUBLIC_STORIES):
        return None, "invalid_publish"
    slug = (payload.get("public_page_slug") or "").strip().lower()
    if slug and not SLUG_RE.match(slug):
        return None, "invalid_publish"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        if folder_id not in tree.folders:
            return None, "not_found"
        path = tree.path(folder_id)
        folder_title = path[-1] if path else team.name

        pub, _ = TeamFolderPublish.objects.get_or_create(team=team, team_folder_id=folder_id)
        if "public_page_enabled" in payload:
            pub.public_page_enabled = bool(payload["public_page_enabled"])
            if pub.public_page_enabled and not pub.public_page_token:
                pub.public_page_token = _new_token()
        if "public_page_slug" in payload:
            pub.public_page_slug = slug
        if "public_page_title" in payload:
            pub.public_page_title = " ".join((payload.get("public_page_title") or "").split())[:120]
        if "public_page_description" in payload:
            pub.public_page_description = (payload.get("public_page_description") or "").strip()[:500]
        if "feed_enabled" in payload:
            pub.feed_enabled = bool(payload["feed_enabled"])
            if pub.feed_enabled and not pub.feed_token:
                pub.feed_token = _new_token()
        if "widget_enabled" in payload:
            pub.widget_enabled = bool(payload["widget_enabled"])
            if pub.widget_enabled and not pub.widget_token:
                pub.widget_token = _new_token()
        if "widget_theme" in payload:
            pub.widget_theme = theme
        if "widget_max_stories" in payload:
            pub.widget_max_stories = max_stories
        if "widget_show_summaries" in payload:
            pub.widget_show_summaries = bool(payload["widget_show_summaries"])
        pub.updated_by = member.user
        pub.save()

        TeamActivity.log(
            team,
            member.user,
            "folder_publish_changed",
            folder_id=folder_id,
            folder_title=folder_title,
            public_page=pub.public_page_enabled,
            feed=pub.feed_enabled,
            widget=pub.widget_enabled,
        )

    data = serialize_publish(pub, folder_title)
    data["can_edit"] = True
    return data, None


def rotate_publish_token(member, folder_id, surface):
    """Rotate one surface's unguessable token (`public_page`, `feed`, or `widget`) so old URLs stop immediately."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    if surface not in ("public_page", "feed", "widget"):
        return None, "invalid_publish"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        if folder_id not in tree.folders:
            return None, "not_found"
        path = tree.path(folder_id)
        folder_title = path[-1] if path else team.name
        pub, _ = TeamFolderPublish.objects.get_or_create(team=team, team_folder_id=folder_id)
        field = {
            "public_page": "public_page_token",
            "feed": "feed_token",
            "widget": "widget_token",
        }[surface]
        setattr(pub, field, _new_token())
        pub.updated_by = member.user
        pub.save(update_fields=[field, "updated_by", "updated_date"])
    data = serialize_publish(pub, folder_title)
    data["can_edit"] = True
    return data, None


def lookup_public_page(token):
    if not token:
        return None
    return (
        TeamFolderPublish.objects.select_related("team", "team_folder")
        .filter(public_page_token=token, public_page_enabled=True, team__status=Team.STATUS_ACTIVE)
        .first()
    )


def lookup_feed(token):
    if not token:
        return None
    return (
        TeamFolderPublish.objects.select_related("team", "team_folder")
        .filter(feed_token=token, feed_enabled=True, team__status=Team.STATUS_ACTIVE)
        .first()
    )


def lookup_widget(token):
    if not token:
        return None
    return (
        TeamFolderPublish.objects.select_related("team", "team_folder")
        .filter(widget_token=token, widget_enabled=True, team__status=Team.STATUS_ACTIVE)
        .first()
    )


def render_public_page_html(pub):
    """Render a clean, standalone responsive HTML public read-only page for one published team folder."""
    brand = branding.effective_branding(pub.team)
    accent = brand["accent_color"]
    title = pub.public_page_title or pub.team_folder.title or pub.team.name
    desc = pub.public_page_description or ""
    stories = _folder_stories(pub, limit=30)

    logo_html = ""
    if brand["logo_url"]:
        logo_html = '<img src="%s" alt="%s" class="logo" />' % (
            html_mod.escape(brand["logo_url"]),
            html_mod.escape(pub.team.name),
        )

    cards = []
    for st in stories:
        meta = " · ".join(p for p in (st["feed_title"], st["author"], st["date_label"]) if p)
        thumb = (
            '<img src="%s" alt="" class="thumb" loading="lazy" />' % html_mod.escape(st["thumbnail"])
            if st["thumbnail"]
            else ""
        )
        href = html_mod.escape(st["url"]) if st["url"] else "#"
        cards.append(
            "<article class='card'>"
            "%s"
            "<div class='meta'>%s</div>"
            "<h2><a href='%s' target='_blank' rel='noopener noreferrer'>%s</a></h2>"
            "<p>%s</p>"
            "</article>"
            % (
                thumb,
                html_mod.escape(meta),
                href,
                html_mod.escape(st["title"]),
                html_mod.escape(st["summary"]),
            )
        )
    if not cards:
        cards.append("<p class='empty'>No stories published yet.</p>")

    footer = html_mod.escape(pub.team.name)
    if brand["show_newsblur_branding"]:
        footer += ' · Powered by <a href="%s">NewsBlur</a>' % html_mod.escape(_base_url())

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>%s — %s</title>"
        "<style>"
        ":root{--accent:%s;--bg:#f6f7f5;--card:#fff;--text:#1b1d1c;--muted:#686c67;--border:#e2e4e0;}"
        "@media(prefers-color-scheme:dark){:root{--bg:#161817;--card:#212422;--text:#eaedea;--muted:#9ea49d;--border:#323734;}}"
        "body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;}"
        ".bar{height:5px;background:var(--accent);}"
        ".wrap{max-width:760px;margin:0 auto;padding:28px 18px 48px;}"
        ".logo{max-height:40px;max-width:200px;margin-bottom:10px;display:block;}"
        ".kicker{font-size:12px;font-weight:700;text-transform:uppercase;letter-spacing:.05em;color:var(--accent);}"
        "h1{margin:4px 0 8px;font-size:28px;line-height:1.2;}"
        ".desc{margin:0 0 24px;color:var(--muted);font-size:15px;line-height:1.5;}"
        ".card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px;margin-bottom:14px;}"
        ".thumb{width:100%%;max-height:240px;object-fit:cover;border-radius:6px;margin-bottom:12px;display:block;}"
        ".meta{font-size:12px;color:var(--accent);font-weight:600;margin-bottom:4px;}"
        ".card h2{margin:0 0 8px;font-size:18px;line-height:1.35;}"
        ".card h2 a{color:var(--text);text-decoration:none;}"
        ".card h2 a:hover{text-decoration:underline;}"
        ".card p{margin:0;color:var(--muted);font-size:14px;line-height:1.5;}"
        "footer{margin-top:28px;padding-top:16px;border-top:1px solid var(--border);font-size:12px;color:var(--muted);}"
        "footer a{color:var(--accent);}"
        "</style></head><body><div class='bar'></div><main class='wrap'>"
        "%s<div class='kicker'>%s</div><h1>%s</h1>%s%s<footer>%s</footer></main></body></html>"
        % (
            html_mod.escape(title),
            html_mod.escape(pub.team.name),
            accent,
            logo_html,
            html_mod.escape(pub.team.name),
            html_mod.escape(title),
            "<p class='desc'>%s</p>" % html_mod.escape(desc) if desc else "",
            "".join(cards),
            footer,
        )
    )


def render_rss_xml(pub):
    """Render a valid RSS 2.0 XML feed for one published team folder (public story metadata only)."""
    brand = branding.effective_branding(pub.team)
    title = pub.public_page_title or pub.team_folder.title or pub.team.name
    desc = pub.public_page_description or ("%s — %s" % (pub.team.name, title))
    feed_self = "%s%s" % (_base_url(), reverse("team-folder-rss", kwargs={"token": pub.feed_token}))
    link = (
        "%s%s" % (_base_url(), reverse("team-public-page", kwargs={"token": pub.public_page_token}))
        if pub.public_page_enabled and pub.public_page_token
        else feed_self
    )
    stories = _folder_stories(pub, limit=30)
    items = []
    for st in stories:
        pub_date = ""
        if st["date"]:
            pub_date = "<pubDate>%s</pubDate>" % email.utils.format_datetime(
                st["date"].replace(tzinfo=datetime.timezone.utc)
            )
        items.append(
            "<item>"
            "<title>%s</title>"
            "<link>%s</link>"
            '<guid isPermaLink="false">%s</guid>'
            "<description>%s</description>"
            '<source url="%s">%s</source>'
            "%s"
            "</item>"
            % (
                xml_escape(st["title"]),
                xml_escape(st["url"]),
                xml_escape(st["id"]),
                xml_escape(st["summary"]),
                xml_escape(st["url"]),
                xml_escape(st["feed_title"]),
                pub_date,
            )
        )
    generator = "<generator>NewsBlur</generator>" if brand["show_newsblur_branding"] else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<rss version="2.0"><channel>'
        "<title>%s</title>"
        "<link>%s</link>"
        "<description>%s</description>"
        "%s%s"
        "</channel></rss>"
        % (xml_escape(title), xml_escape(link), xml_escape(desc), generator, "".join(items))
    )


def render_json_feed(pub):
    """Render a valid JSON Feed 1.1 document for one published team folder (public story metadata only)."""
    title = pub.public_page_title or pub.team_folder.title or pub.team.name
    feed_url = "%s%s" % (_base_url(), reverse("team-folder-json", kwargs={"token": pub.feed_token}))
    home_url = (
        "%s%s" % (_base_url(), reverse("team-public-page", kwargs={"token": pub.public_page_token}))
        if pub.public_page_enabled and pub.public_page_token
        else feed_url
    )
    stories = _folder_stories(pub, limit=30)
    items = []
    for st in stories:
        item = {
            "id": st["id"],
            "title": st["title"],
            "url": st["url"],
            "summary": st["summary"],
            "date_published": st["date_iso"],
            "tags": [st["feed_title"]] if st["feed_title"] else [],
        }
        if st["author"]:
            item["authors"] = [{"name": st["author"]}]
        if st["thumbnail"]:
            item["image"] = st["thumbnail"]
        items.append(item)
    return {
        "version": "https://jsonfeed.org/version/1.1",
        "title": title,
        "home_page_url": home_url,
        "feed_url": feed_url,
        "description": pub.public_page_description or "",
        "items": items,
    }


def render_widget_html(pub, theme_override=None, limit_override=None):
    """Render a compact iframe-embeddable HTML widget for an intranet, honoring light/dark/auto theme and
    Enterprise White Label."""
    brand = branding.effective_branding(pub.team)
    accent = brand["accent_color"]
    theme = (theme_override or pub.widget_theme or TeamFolderPublish.THEME_AUTO).strip().lower()
    if theme not in dict(TeamFolderPublish.THEME_CHOICES):
        theme = TeamFolderPublish.THEME_AUTO
    try:
        limit = int(limit_override) if limit_override not in (None, "") else int(pub.widget_max_stories or 10)
    except (TypeError, ValueError):
        limit = int(pub.widget_max_stories or 10)
    stories = _folder_stories(pub, limit=limit)
    title = pub.public_page_title or pub.team_folder.title or pub.team.name

    if theme == TeamFolderPublish.THEME_DARK:
        theme_css = ":root{--bg:#181a19;--text:#eaedea;--muted:#9ea49d;--border:#323734;}"
    elif theme == TeamFolderPublish.THEME_LIGHT:
        theme_css = ":root{--bg:#ffffff;--text:#1b1d1c;--muted:#686c67;--border:#e5e7e3;}"
    else:
        theme_css = (
            ":root{--bg:#ffffff;--text:#1b1d1c;--muted:#686c67;--border:#e5e7e3;}"
            "@media(prefers-color-scheme:dark){:root{--bg:#181a19;--text:#eaedea;--muted:#9ea49d;--border:#323734;}}"
        )

    rows = []
    for st in stories:
        meta = " · ".join(p for p in (st["feed_title"], st["date_label"]) if p)
        summary_html = (
            "<div class='sum'>%s</div>" % html_mod.escape(st["summary"][:160])
            if pub.widget_show_summaries and st["summary"]
            else ""
        )
        rows.append(
            "<li class='row'>"
            "<a href='%s' target='_blank' rel='noopener noreferrer'>%s</a>"
            "<div class='meta'>%s</div>%s"
            "</li>"
            % (
                html_mod.escape(st["url"] or "#"),
                html_mod.escape(st["title"]),
                html_mod.escape(meta),
                summary_html,
            )
        )
    if not rows:
        rows.append("<li class='row meta'>No stories yet.</li>")

    logo_html = (
        '<img src="%s" alt="" class="logo" />' % html_mod.escape(brand["logo_url"])
        if brand["logo_url"]
        else ""
    )
    footer_html = ""
    if brand["show_newsblur_branding"]:
        footer_html = (
            '<div class="foot">Powered by <a href="%s" target="_blank" rel="noopener">NewsBlur</a></div>'
            % html_mod.escape(_base_url())
        )

    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>"
        "%s"
        "body{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;}"
        ".head{display:flex;align-items:center;gap:8px;padding:10px 14px;border-bottom:2px solid %s;}"
        ".logo{max-height:22px;max-width:100px;}"
        ".title{font-size:14px;font-weight:700;}"
        "ul{list-style:none;margin:0;padding:0;}"
        ".row{padding:10px 14px;border-bottom:1px solid var(--border);}"
        ".row a{color:var(--text);text-decoration:none;font-weight:600;font-size:13px;line-height:1.35;display:block;}"
        ".row a:hover{text-decoration:underline;}"
        ".meta{font-size:11px;color:var(--muted);margin-top:2px;}"
        ".sum{font-size:12px;color:var(--muted);margin-top:4px;line-height:1.4;}"
        ".foot{padding:8px 14px;font-size:11px;color:var(--muted);text-align:right;}"
        ".foot a{color:%s;text-decoration:none;}"
        "</style></head><body>"
        "<div class='head'>%s<span class='title'>%s</span></div>"
        "<ul>%s</ul>%s</body></html>"
        % (theme_css, accent, accent, logo_html, html_mod.escape(title), "".join(rows), footer_html)
    )


def render_widget_js(pub):
    """Lightweight JS snippet that mounts the widget iframe beside its own `<script>` tag."""
    widget_url = "%s%s" % (_base_url(), reverse("team-folder-widget", kwargs={"token": pub.widget_token}))
    return (
        "(function(){"
        "var s=document.currentScript;if(!s)return;"
        "var f=document.createElement('iframe');"
        "f.src=%s;"
        "f.style.width='100%%';f.style.minHeight='480px';f.style.border='0';f.loading='lazy';"
        "s.parentNode.insertBefore(f,s);"
        "})();" % json.dumps(widget_url)
    )
