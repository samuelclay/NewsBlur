"""Bluesky feed enrichment via the AT Protocol public API.

Bluesky's built-in RSS feeds (bsky.app/profile/X/rss) are text-only with no
images, video thumbnails, or titles. This module enriches parsed RSS entries
with media and quoted posts from the unauthenticated AT Protocol API.
"""

import re
from html import escape, unescape

import requests

from utils import log as logging

BLUESKY_FEED_RE = re.compile(r"https?://bsky\.app/profile/([^/]+)/rss")
POST_URI_RE = re.compile(r"at://(did:[\w.:%-]+)/app\.bsky\.feed\.post/([\w:~-]+)")
EMBED_PLACEHOLDER = "[contains quote post or other embedded content]"
BSKY_API_BASE = "https://public.api.bsky.app/xrpc"
TITLE_MAX_LENGTH = 80


def is_bluesky_feed(feed_address):
    return bool(BLUESKY_FEED_RE.match(feed_address))


def extract_actor(feed_address):
    match = BLUESKY_FEED_RE.match(feed_address)
    if match:
        return match.group(1)
    return None


def fetch_bluesky_api_posts(actor, limit=30):
    url = f"{BSKY_API_BASE}/app.bsky.feed.getAuthorFeed"
    params = {"actor": actor, "limit": limit, "filter": "posts_no_replies"}
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        return resp.json().get("feed", [])
    except Exception as e:
        logging.debug(f"   ---> ~FRBluesky API fetch failed for {actor}: {e}")
        return []


def embed_url(url):
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        return escape(url)
    return ""


def build_media_html(embed, *, link_cards=False):
    """Render only the media, even if the quoted post itself quotes another post."""
    if embed.get("$type") == "app.bsky.embed.recordWithMedia#view":
        embed = embed.get("media") or {}
    embed_type = embed.get("$type", "")
    html_parts = []

    if embed_type == "app.bsky.embed.images#view":
        for image in embed.get("images") or []:
            fullsize = embed_url(image.get("fullsize"))
            alt = escape(image.get("alt") or "")
            if fullsize:
                html_parts.append(f'<img src="{fullsize}" alt="{alt}" />')

    elif embed_type == "app.bsky.embed.video#view":
        thumbnail = embed_url(embed.get("thumbnail"))
        if thumbnail:
            playlist = embed_url(embed.get("playlist"))
            html_parts.append(f'<img src="{thumbnail}" />')
            if playlist:
                html_parts.append(
                    f'<video controls preload="none" poster="{thumbnail}">'
                    f'<source src="{playlist}" type="application/x-mpegURL" />'
                    f"</video>"
                )

    elif embed_type == "app.bsky.embed.external#view":
        external = embed.get("external") or {}
        thumb = embed_url(external.get("thumb"))
        url = embed_url(external.get("uri")) if link_cards else ""
        title = escape(external.get("title") or "")
        if thumb:
            image = f'<img src="{thumb}" alt="{title}" />'
            html_parts.append(f'<a href="{url}">{image}</a>' if url else image)
        elif url:
            html_parts.append(f'<a href="{url}">{title or url}</a>')

    return "<br><br>".join(html_parts)


def build_quote_html(embed):
    """Render a public post from the author feed's inline record."""
    if embed.get("$type") == "app.bsky.embed.recordWithMedia#view":
        embed = embed.get("record") or {}
    elif embed.get("$type") != "app.bsky.embed.record#view":
        return ""

    record = embed.get("record") or {}
    if record.get("$type") != "app.bsky.embed.record#viewRecord":
        return ""
    value = record.get("value") or {}
    author = record.get("author") or {}
    handle = author.get("handle")
    match = POST_URI_RE.fullmatch(record.get("uri") or "")
    if not match or not handle or value.get("$type") != "app.bsky.feed.post":
        return ""
    self_labels = (value.get("labels") or {}).get("values") or []
    labels = (record.get("labels") or []) + (author.get("labels") or []) + self_labels
    active_labels = {label.get("val") for label in labels if not label.get("neg")}
    if active_labels & {"!hide", "!warn", "!no-unauthenticated"}:
        return ""

    parts = [escape((value.get("text") or "").strip()).replace("\n", "<br>")]
    if active_labels.isdisjoint({"porn", "sexual", "nudity", "graphic-media"}):
        parts.extend(build_media_html(media, link_cards=True) for media in record.get("embeds") or [])
    content = "<br><br>".join(filter(None, parts))
    if not content:
        return ""

    did, post_id = match.groups()
    url = f"https://bsky.app/profile/{did}/post/{post_id}"
    return f'<blockquote><a href="{url}">@{escape(handle)}</a><br>{content}</blockquote>'


def extract_title_from_text(text):
    """Extract a title from the first line of post text."""
    if not text:
        return ""
    first_line = text.split("\n")[0].strip()
    if len(first_line) > TITLE_MAX_LENGTH:
        truncated = first_line[:TITLE_MAX_LENGTH].rsplit(" ", 1)[0]
        return truncated + "\u2026"
    return first_line


def enrich_bluesky_entries(feed_address, entries):
    """Enrich feedparser entries with Bluesky API data (media, quotes, titles).

    Modifies entries in-place. Each entry's guid contains the AT URI
    which maps to the API response's post.uri field.
    """
    actor = extract_actor(feed_address)
    if not actor:
        return

    api_posts = fetch_bluesky_api_posts(actor)
    if not api_posts:
        return

    post_map = {}
    for item in api_posts:
        post = item.get("post", {})
        uri = post.get("uri", "")
        if uri:
            post_map[uri] = post

    enriched_count = 0
    for entry in entries:
        at_uri = entry.get("id", "") or entry.get("guid", "")
        post = post_map.get(at_uri)
        if not post:
            continue

        record = post.get("record") or {}
        text = record.get("text") or ""

        if not entry.get("title"):
            entry["title"] = extract_title_from_text(text)

        embed = post.get("embed") or {}
        try:
            quote = build_quote_html(embed)
            media = build_media_html(embed, link_cards=bool(quote))
        except (AttributeError, TypeError):
            logging.debug(f"   ---> ~FRBluesky: invalid embed for {at_uri}")
            continue
        if not media and not quote:
            continue

        existing = entry.get("summary") or ""
        if quote:
            commentary = text
            # In bluesky_fetcher.py, prefer RSS for shortened links. Bluesky expands
            # them there and feedparser already escaped the query separators.
            if "text" not in record or (record.get("facets") and existing):
                commentary = unescape(existing.rstrip().removesuffix(EMBED_PLACEHOLDER).rstrip())
            commentary = escape(commentary).replace("\n", "<br>")
            entry["summary"] = "<br><br>".join(filter(None, [commentary, media])) + quote
        else:
            entry["summary"] = "<br><br>".join(filter(None, [media, existing]))
        if "summary_detail" in entry:
            entry["summary_detail"]["value"] = entry["summary"]
            entry["summary_detail"]["type"] = "text/html"
        enriched_count += 1

    if enriched_count:
        logging.debug(
            f"   ---> ~FBBluesky: enriched ~SB{enriched_count}~SN/{len(entries)} entries for {actor}"
        )
