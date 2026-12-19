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


def _site_domain(url):
    safe = _safe_http_url(url)
    if not safe:
        return ""
    host = (urllib.parse.urlsplit(safe).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _safe_hex_color(raw):
    val = (raw or "").strip().lstrip("#")
    if len(val) == 6 and all(c in "0123456789abcdefABCDEF" for c in val):
        return "#" + val.lower()
    return ""


def _feed_favicon_url(feed):
    if not feed:
        return ""
    try:
        return feed.favicon_url or ""
    except Exception:
        return ""


def _story_thumbnail(st, raw_html=""):
    for u in getattr(st, "image_urls", None) or ():
        safe = _safe_http_url(u)
        if safe:
            return safe
    if raw_html and "<img" in raw_html.lower():
        soup = BeautifulSoup(raw_html, "lxml")
        for img in soup.find_all("img"):
            safe = _safe_http_url(img.get("src"))
            if safe:
                return safe
    return ""


def _format_date(dt):
    if not dt:
        return ""
    return dt.strftime("%b %d, %Y").replace(" 0", " ")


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
        story_url = _safe_http_url(st.story_permalink)
        feed_link = _safe_http_url(getattr(feed, "feed_link", "") if feed else "")
        if not feed_link and story_url:
            parts = urllib.parse.urlsplit(story_url)
            feed_link = "%s://%s/" % (parts.scheme, parts.netloc)
        stories.append(
            {
                "id": st.story_hash,
                "feed_id": st.story_feed_id,
                "title": html_mod.unescape(st.story_title or "").strip() or "Untitled story",
                "url": story_url,
                "summary": summary,
                "feed_title": (feed.feed_title if feed else "") or "Feed",
                "feed_link": feed_link,
                "feed_domain": _site_domain(feed_link or story_url),
                "favicon_url": _feed_favicon_url(feed),
                "favicon_color": _safe_hex_color(getattr(feed, "favicon_color", "") if feed else ""),
                "author": (getattr(st, "story_author_name", "") or "").strip(),
                "thumbnail": _story_thumbnail(st, raw),
                "date": st.story_date,
                "date_iso": st.story_date.strftime("%Y-%m-%dT%H:%M:%SZ") if st.story_date else "",
                "date_label": _format_date(st.story_date),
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


def _favicon_html(favicon_url, feed_title, favicon_color="", size=16):
    initial = html_mod.escape((feed_title or "F").strip()[:1].upper() or "F")
    bg = favicon_color or "#6f6e68"
    fallback = (
        f'<span class="fav-fallback" style="width:{size}px;height:{size}px;background:{bg};'
        f'line-height:{size}px;">{initial}</span>'
    )
    if not favicon_url:
        return fallback
    return (
        f'<span class="fav-wrap" style="width:{size}px;height:{size}px;">'
        f'<img src="{html_mod.escape(favicon_url)}" alt="" width="{size}" height="{size}" class="fav" '
        f'loading="lazy" onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'inline-block\';" />'
        f'<span class="fav-fallback" style="display:none;width:{size}px;height:{size}px;background:{bg};'
        f'line-height:{size}px;">{initial}</span>'
        f"</span>"
    )


def render_public_page_html(pub):
    """Render a clean, editorial standalone HTML public read-only page for one published team folder.
    Zero uppercase eyebrows or floating boxed cards—clean paper rules, favicons, site metadata, original links,
    and story photos."""
    brand = branding.effective_branding(pub.team)
    accent = brand["accent_color"]
    title = pub.public_page_title or pub.team_folder.title or pub.team.name
    desc = pub.public_page_description or ""
    stories = _folder_stories(pub, limit=30)

    logo_html = ""
    if brand["logo_url"]:
        logo_html = (
            f'<img src="{html_mod.escape(brand["logo_url"])}" alt="{html_mod.escape(pub.team.name)}" '
            f'class="logo" />'
        )

    # Distinct source favicons + titles for the quiet header source line
    seen_sources = {}
    for st in stories:
        fid = st.get("feed_id") or st["feed_title"]
        if fid not in seen_sources:
            seen_sources[fid] = st
    source_chips = []
    for st in list(seen_sources.values())[:6]:
        fav = _favicon_html(st.get("favicon_url"), st["feed_title"], st.get("favicon_color"), size=14)
        name = html_mod.escape(st["feed_title"])
        if st.get("feed_link"):
            source_chips.append(
                f'<a class="src-item" href="{html_mod.escape(st["feed_link"])}" target="_blank" '
                f'rel="noopener noreferrer">{fav}<span>{name}</span></a>'
            )
        else:
            source_chips.append(f'<span class="src-item">{fav}<span>{name}</span></span>')
    if len(seen_sources) > 6:
        source_chips.append(f'<span class="src-more">+{len(seen_sources) - 6} more</span>')

    updated_label = stories[0]["date_label"] if stories and stories[0].get("date_label") else ""
    count_label = "%d %s" % (len(stories), "story" if len(stories) == 1 else "stories")
    header_meta_parts = [f'<span class="tnum">{html_mod.escape(count_label)}</span>']
    if updated_label:
        header_meta_parts.append(f"<span>Updated {html_mod.escape(updated_label)}</span>")
    header_subbar = ""
    if source_chips or stories:
        sources_html = (
            f'<div class="src-list">{"".join(source_chips)}</div>' if source_chips else ""
        )
        header_subbar = (
            f'<div class="masthead-bar">{sources_html}'
            f'<div class="masthead-stats">{" · ".join(header_meta_parts)}</div></div>'
        )

    entries = []
    for st in stories:
        href = html_mod.escape(st["url"]) if st["url"] else "#"
        has_thumb = bool(st["thumbnail"])
        thumb_html = ""
        if has_thumb:
            thumb_html = (
                f'<a class="thumb-link" href="{href}" target="_blank" rel="noopener noreferrer">'
                f'<img src="{html_mod.escape(st["thumbnail"])}" alt="" class="thumb" loading="lazy" />'
                f"</a>"
            )
        fav_html = _favicon_html(st.get("favicon_url"), st["feed_title"], st.get("favicon_color"), size=16)
        feed_title_esc = html_mod.escape(st["feed_title"])
        if st.get("feed_link"):
            site_html = (
                f'<a class="site-link" href="{html_mod.escape(st["feed_link"])}" target="_blank" '
                f'rel="noopener noreferrer">{fav_html}<span class="site-name">{feed_title_esc}</span></a>'
            )
        else:
            site_html = f'<span class="site-link">{fav_html}<span class="site-name">{feed_title_esc}</span></span>'

        meta_extras = []
        if st["author"] and st["author"].lower() != st["feed_title"].lower():
            meta_extras.append(f'<span>{html_mod.escape(st["author"])}</span>')
        if st["date_label"]:
            meta_extras.append(f'<span class="tnum">{html_mod.escape(st["date_label"])}</span>')
        if st.get("feed_domain"):
            meta_extras.append(f'<span class="domain">{html_mod.escape(st["feed_domain"])}</span>')
        extras_html = (
            '<span class="sep">·</span>' + '<span class="sep">·</span>'.join(meta_extras)
            if meta_extras
            else ""
        )
        orig_html = (
            f'<a class="orig-link" href="{href}" target="_blank" rel="noopener noreferrer">'
            f'Original <span aria-hidden="true">↗</span></a>'
            if st["url"]
            else ""
        )
        summary_html = f'<p class="excerpt">{html_mod.escape(st["summary"])}</p>' if st["summary"] else ""
        cls = "story has-thumb" if has_thumb else "story"
        entries.append(
            f'<article class="{cls}">'
            f'<div class="story-main">'
            f'<h2><a href="{href}" target="_blank" rel="noopener noreferrer">{html_mod.escape(st["title"])}</a></h2>'
            f"{summary_html}"
            f"</div>"
            f"{thumb_html}"
            f'<div class="story-foot">'
            f'<div class="byline">{site_html}{extras_html}</div>'
            f"{orig_html}"
            f"</div>"
            f"</article>"
        )
    if not entries:
        entries.append('<p class="empty">No stories published yet.</p>')

    footer = html_mod.escape(pub.team.name)
    if brand["show_newsblur_branding"]:
        footer += f' · Powered by <a href="{html_mod.escape(_base_url())}">NewsBlur</a>'

    css = f"""
:root {{
  --accent: {accent};
  --bg: #ffffff;
  --ink: #1c1c1a;
  --ink-soft: #4e4d48;
  --muted: #76746c;
  --rule: rgba(28, 28, 26, 0.1);
  --rule-strong: rgba(28, 28, 26, 0.22);
  --thumb-bg: #f3f2ed;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --bg: #18191b;
    --ink: #eceee9;
    --ink-soft: #b7bab5;
    --muted: #8b8f8a;
    --rule: rgba(255, 255, 255, 0.1);
    --rule-strong: rgba(255, 255, 255, 0.22);
    --thumb-bg: #232528;
  }}
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", "Segoe UI", sans-serif;
  -webkit-font-smoothing: antialiased;
}}
.wrap {{
  max-width: 740px;
  margin: 0 auto;
  padding: 40px 24px 64px;
}}
.masthead {{
  padding-bottom: 18px;
  border-bottom: 1px solid var(--rule-strong);
}}
.masthead-title-row {{
  display: flex;
  align-items: center;
  gap: 12px;
}}
.logo {{
  max-height: 32px;
  max-width: 160px;
  object-fit: contain;
  display: block;
}}
h1 {{
  margin: 0;
  font-size: 27px;
  line-height: 1.2;
  font-weight: 700;
  letter-spacing: -0.02em;
  text-wrap: balance;
}}
.desc {{
  margin: 8px 0 0;
  color: var(--ink-soft);
  font-size: 15px;
  line-height: 1.52;
  max-width: 62ch;
  text-wrap: pretty;
}}
.masthead-bar {{
  margin-top: 14px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 16px;
  font-size: 12.5px;
  color: var(--muted);
}}
.src-list {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 14px;
}}
.src-item {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ink-soft);
  text-decoration: none;
  font-weight: 500;
}}
a.src-item:hover {{ color: var(--ink); text-decoration: underline; }}
.src-more {{ color: var(--muted); }}
.masthead-stats {{ color: var(--muted); white-space: nowrap; }}
.story {{
  padding: 22px 0;
  border-bottom: 1px solid var(--rule);
}}
.story.has-thumb {{
  display: grid;
  grid-template-columns: minmax(0, 1fr) 172px;
  gap: 10px 24px;
  align-items: start;
}}
.story.has-thumb .story-foot {{
  grid-column: 1 / -1;
}}
.story-main {{ min-width: 0; }}
.story h2 {{
  margin: 0;
  font-size: 18.5px;
  line-height: 1.32;
  font-weight: 700;
  letter-spacing: -0.012em;
  text-wrap: balance;
}}
.story h2 a {{
  color: var(--ink);
  text-decoration: none;
}}
.story h2 a:hover {{
  color: var(--accent);
}}
.excerpt {{
  margin: 7px 0 0;
  color: var(--ink-soft);
  font-size: 14.5px;
  line-height: 1.56;
  text-wrap: pretty;
}}
.story-foot {{
  margin-top: 12px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 14px;
  font-size: 12.5px;
  color: var(--muted);
}}
.story.has-thumb .story-foot {{
  margin-top: 2px;
}}
.byline {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 7px;
  min-width: 0;
}}
.site-link {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--ink);
  font-weight: 600;
  text-decoration: none;
}}
a.site-link:hover {{ text-decoration: underline; }}
.fav-wrap {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}}
.fav {{
  display: block;
  border-radius: 3px;
  object-fit: cover;
}}
.fav-fallback {{
  display: inline-block;
  border-radius: 3px;
  color: #ffffff;
  font-size: 9.5px;
  font-weight: 700;
  text-align: center;
  flex-shrink: 0;
}}
.sep {{ opacity: 0.45; }}
.domain {{ color: var(--muted); }}
.orig-link {{
  color: var(--ink-soft);
  font-weight: 600;
  text-decoration: none;
  white-space: nowrap;
  flex-shrink: 0;
}}
.orig-link:hover {{
  color: var(--accent);
  text-decoration: underline;
}}
.thumb-link {{
  display: block;
  border-radius: 6px;
  overflow: hidden;
  background: var(--thumb-bg);
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.08);
}}
.thumb {{
  width: 172px;
  height: 114px;
  object-fit: cover;
  display: block;
}}
.tnum {{ font-variant-numeric: tabular-nums; }}
.empty {{
  padding: 28px 0;
  color: var(--muted);
  font-size: 14.5px;
}}
footer {{
  margin-top: 28px;
  font-size: 12.5px;
  color: var(--muted);
}}
footer a {{ color: var(--ink-soft); }}
@media (max-width: 580px) {{
  .wrap {{ padding: 24px 16px 48px; }}
  .story.has-thumb {{ grid-template-columns: 1fr; }}
  .thumb-link {{ order: -1; }}
  .thumb {{ width: 100%; height: 185px; }}
}}
"""
    desc_html = f'<p class="desc">{html_mod.escape(desc)}</p>' if desc else ""
    return (
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html_mod.escape(title)}</title>"
        f"<style>{css}</style></head><body>"
        f"<main class='wrap'>"
        f"<header class='masthead'>"
        f"<div class='masthead-title-row'>{logo_html}<h1>{html_mod.escape(title)}</h1></div>"
        f"{desc_html}{header_subbar}"
        f"</header>"
        f"<section class='stories'>{''.join(entries)}</section>"
        f"<footer>{footer}</footer>"
        f"</main></body></html>"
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
        href = html_mod.escape(st["url"] or "#")
        fav_html = _favicon_html(st.get("favicon_url"), st["feed_title"], st.get("favicon_color"), size=14)
        meta_parts = [f"<b>{html_mod.escape(st['feed_title'])}</b>"]
        if st["date_label"]:
            meta_parts.append(html_mod.escape(st["date_label"]))
        if st.get("feed_domain"):
            meta_parts.append(html_mod.escape(st["feed_domain"]))
        summary_html = (
            f"<div class='sum'>{html_mod.escape(st['summary'][:160])}</div>"
            if pub.widget_show_summaries and st["summary"]
            else ""
        )
        thumb_html = (
            f"<img src='{html_mod.escape(st['thumbnail'])}' alt='' class='wthumb' loading='lazy' />"
            if st["thumbnail"]
            else ""
        )
        orig_html = (
            f"<a class='worig' href='{href}' target='_blank' rel='noopener noreferrer'>Original ↗</a>"
            if st["url"]
            else ""
        )
        rows.append(
            f"<li class='row{' has-thumb' if thumb_html else ''}'>"
            f"<div class='row-main'>"
            f"<a class='row-title' href='{href}' target='_blank' rel='noopener noreferrer'>{html_mod.escape(st['title'])}</a>"
            f"{summary_html}"
            f"<div class='meta'><span class='meta-left'>{fav_html}{' · '.join(meta_parts)}</span>{orig_html}</div>"
            f"</div>{thumb_html}</li>"
        )
    if not rows:
        rows.append("<li class='row meta'>No stories yet.</li>")

    logo_html = (
        f'<img src="{html_mod.escape(brand["logo_url"])}" alt="" class="logo" />'
        if brand["logo_url"]
        else ""
    )
    footer_html = ""
    if brand["show_newsblur_branding"]:
        footer_html = (
            f'<div class="foot">Powered by <a href="{html_mod.escape(_base_url())}" target="_blank" '
            f'rel="noopener">NewsBlur</a></div>'
        )

    widget_css = f"""
{theme_css}
*{{box-sizing:border-box;}}
body{{margin:0;background:var(--bg);color:var(--text);font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;-webkit-font-smoothing:antialiased;}}
.head{{display:flex;align-items:center;gap:8px;padding:12px 14px;border-bottom:1px solid var(--border);}}
.logo{{max-height:20px;max-width:100px;}}
.title{{font-size:14px;font-weight:700;letter-spacing:-0.01em;}}
ul{{list-style:none;margin:0;padding:0;}}
.row{{padding:12px 14px;border-bottom:1px solid var(--border);}}
.row.has-thumb{{display:grid;grid-template-columns:minmax(0,1fr) 68px;gap:12px;align-items:start;}}
.row-main{{min-width:0;}}
.row-title{{color:var(--text);text-decoration:none;font-weight:600;font-size:13.5px;line-height:1.35;display:block;}}
.row-title:hover{{color:{accent};}}
.sum{{font-size:12px;color:var(--muted);margin-top:4px;line-height:1.45;}}
.meta{{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:11px;color:var(--muted);margin-top:6px;}}
.meta-left{{display:inline-flex;align-items:center;gap:5px;min-width:0;}}
.meta b{{color:var(--text);font-weight:600;}}
.fav-wrap{{display:inline-flex;align-items:center;flex-shrink:0;}}
.fav{{display:block;border-radius:2px;object-fit:cover;}}
.fav-fallback{{display:inline-block;border-radius:2px;color:#fff;font-size:8.5px;font-weight:700;text-align:center;flex-shrink:0;}}
.worig{{color:var(--muted);text-decoration:none;font-weight:600;white-space:nowrap;}}
.worig:hover{{color:{accent};text-decoration:underline;}}
.wthumb{{width:68px;height:50px;object-fit:cover;border-radius:4px;display:block;}}
.foot{{padding:9px 14px;font-size:11px;color:var(--muted);text-align:right;}}
.foot a{{color:{accent};text-decoration:none;}}
"""
    return (
        f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<style>{widget_css}</style></head><body>"
        f"<div class='head'>{logo_html}<span class='title'>{html_mod.escape(title)}</span></div>"
        f"<ul>{''.join(rows)}</ul>{footer_html}</body></html>"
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
