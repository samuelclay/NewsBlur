"""Story content processing: HTML sanitization, text diffing, date formatting, and hashing.

Core utilities for preparing story content for display -- strips unsafe HTML,
generates content diffs between story versions, formats relative dates, and
produces story content hashes for deduplication.
"""

import base64
import datetime
import hashlib
import hmac
import html
import re
import struct
import sys
import urllib.parse
from binascii import hexlify
from collections import defaultdict
from hashlib import sha1
from itertools import chain
from random import randint

import dateutil
import feedparser
import lxml.etree
import lxml.html
from django.utils import formats, translation
from django.utils.dateformat import DateFormat
from django.utils.html import strip_tags as strip_tags_django
from django.utils.translation import gettext, ngettext
from lxml.etree import ParserError, SerialisationError, XMLSyntaxError
from lxml.html.clean import Cleaner
from lxml.html.diff import fixup_ins_del_tags, htmldiff_tokens, tokenize

from utils.tornado_escape import linkify as linkify_tornado
from utils.tornado_escape import xhtml_unescape as xhtml_unescape_tornado

# COMMENTS_RE = re.compile('\<![ \r\n\t]*(--([^\-]|[\r\n]|-[^\-])*--[ \r\n\t]*)\>')
COMMENTS_RE = re.compile("\<!--.*?--\>")

_IMG_SRC_RE = re.compile(r'<img[^>]+src=["\']([^"\']+)["\']', re.IGNORECASE)
_IMG_TAG_RE = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
_IMG_ALT_RE = re.compile(r"""\salt\s*=\s*(?:"[^"]|'[^']|[^\s"'>])""", re.IGNORECASE)
_IMG_EMPTY_ALT_RE = re.compile(r"""\salt\s*=\s*(?:""|'')""", re.IGNORECASE)
_CDN_PROXY_HOSTS = {"i0.wp.com", "i1.wp.com", "i2.wp.com", "i3.wp.com"}
_SIZE_PREFIX_RE = re.compile(r"^[lsm]-")
_IMAGE_MEDIA_EXTENSIONS = (".avif", ".gif", ".jpeg", ".jpg", ".png", ".webp")
_BLOCK_TAG_START_RE = re.compile(
    r"(?=</?(?:address|article|aside|blockquote|br|dd|div|dl|dt|figcaption|figure|footer|h[1-6]|header|hr|li"
    r"|main|nav|ol|p|pre|section|table|td|th|tr|ul)\b)",
    re.IGNORECASE,
)


class _MediaDescription(str):
    """utils/story_functions.py: marks entry text that came from a description inside media:content."""


def _patch_feedparser_media_descriptions():
    """utils/story_functions.py: note which media:content each media:description belongs to.

    feedparser files an image's description under the entry's own summary or content and drops
    the link to the image. This also stores it on the media_content item, and marks the filed
    text as a _MediaDescription so pre_process_story can tell alt text from the story. A
    description outside media:content is left alone, since YouTube describes the whole video
    that way.
    """
    namespace = feedparser.namespaces.mediarss.Namespace
    start_media_content = namespace._start_media_content

    def _start_media_content(self, attrs_d):
        start_media_content(self, attrs_d)
        self.current_media_content = attrs_d

    def _end_media_content(self):
        self.current_media_content = None

    def _end_media_description(self):
        # utils/story_functions.py: same as feedparser's _end_description, which doesn't return the parsed text.
        context = self._get_context()
        summary = context.get("summary")
        is_content = self._summaryKey == "content"
        description = self.pop_content("content" if is_content else "description")
        self._summaryKey = None
        if not description or self.current_media_content is None:
            return
        self.current_media_content["description"] = description
        if not self.inentry or self.insource:
            return
        if is_content:
            context["content"][-1]["value"] = _MediaDescription(description)
        else:
            context["summary_detail"]["value"] = _MediaDescription(description)
            # utils/story_functions.py: feedparser keeps a summary from higher up, such as the post itself.
            if context.get("summary") is not summary:
                context["summary"] = _MediaDescription(description)

    namespace.current_media_content = None
    namespace._start_media_content = _start_media_content
    namespace._end_media_content = _end_media_content
    namespace._end_media_description = _end_media_description


_patch_feedparser_media_descriptions()


def _normalize_image_url_for_dedup(url):
    """Strip scheme, query params, fragments, www., and CDN proxy hosts to get a canonical host+path."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlparse(url)
    except Exception:
        return url.lower()

    # CDN services (Brightspot, etc.) embed source image URL in ?url= param
    if parsed.query:
        query_params = urllib.parse.parse_qs(parsed.query)
        source_url = query_params.get("url", [None])[0]
        if source_url:
            return _normalize_image_url_for_dedup(source_url)

    host = (parsed.netloc or "").lower()
    path = parsed.path or ""

    if host.startswith("www."):
        host = host[4:]

    # WordPress Photon CDN: i0.wp.com/example.com/path/image.jpg
    if host in _CDN_PROXY_HOSTS:
        inner = path.lstrip("/")
        if "/" in inner:
            host, path = inner.split("/", 1)[0].lower(), "/" + inner.split("/", 1)[1]
        else:
            host, path = inner.lower(), "/"
        if host.startswith("www."):
            host = host[4:]

    # Strip CMS image size prefixes from filename (e.g., l-intro-1234.jpg → intro-1234.jpg)
    if "/" in path:
        directory, filename = path.rsplit("/", 1)
        filename = _SIZE_PREFIX_RE.sub("", filename)
        path = directory + "/" + filename

    return host + path


def _image_url_matches_content(media_url, story_content):
    """Check if an image URL (or a variant with different scheme/params/CDN) already exists in content."""
    if not media_url or not story_content:
        return False
    if media_url in story_content:
        return True

    normalized_media = _normalize_image_url_for_dedup(media_url)
    if not normalized_media or len(normalized_media) < 8:
        return False

    for match in _IMG_SRC_RE.finditer(story_content):
        if _normalize_image_url_for_dedup(match.group(1)) == normalized_media:
            return True

    return False


def _alt_attribute(media_content):
    """utils/story_functions.py: an alt attribute holding a media:content item's description, if it has one."""
    alt_text = html.unescape(strip_tags_to_single_line(media_content.get("description")))
    return ' alt="%s"' % html.escape(alt_text) if alt_text else ""


def _describe_embedded_images(story_content, media_contents):
    """utils/story_functions.py: give images already in the story the alt text of their media:content item.

    The exact URL decides. A resized copy of an image often differs only in its query, but so do
    different images on some sites, so the normalized URL counts only when it fits a single image.
    """
    alts = {}
    normalized_alts = defaultdict(set)
    for media_content in media_contents:
        url = media_content.get("url")
        if url:
            alt = _alt_attribute(media_content)
            alts[url] = alts.get(url) or alt
            normalized_alts[_normalize_image_url_for_dedup(url)].add(alt)
    if not any(alts.values()):
        return story_content

    embedded_urls = defaultdict(set)
    for src in _IMG_SRC_RE.findall(story_content):
        src = html.unescape(src)
        embedded_urls[_normalize_image_url_for_dedup(src)].add(src)

    def add_alt(match):
        tag = match.group(0)
        src_match = _IMG_SRC_RE.match(tag)
        if not src_match or _IMG_ALT_RE.search(tag):
            return tag
        src = html.unescape(src_match.group(1))
        alt = alts.get(src)
        if alt is None:
            normalized = _normalize_image_url_for_dedup(src)
            candidates = normalized_alts.get(normalized, set())
            if len(candidates) == 1 and len(embedded_urls[normalized]) == 1:
                (alt,) = candidates
        if not alt:
            return tag
        return tag[:4] + alt + _IMG_EMPTY_ALT_RE.sub("", tag[4:])

    return _IMG_TAG_RE.sub(add_alt, story_content)


def _media_url_looks_like_image(media_url):
    if not media_url:
        return False

    try:
        path = urllib.parse.urlparse(media_url).path
    except Exception:
        path = media_url

    return urllib.parse.unquote(path).lower().endswith(_IMAGE_MEDIA_EXTENSIONS)


def _story_thumbnail(entry):
    """Use one Media RSS thumbnail for a story with no artwork or embedded player."""
    thumbnails = entry.get("media_thumbnail")
    if not thumbnails or re.search(
        r"<(?:img|picture|audio|video|iframe|embed|object)\b", entry["story_content"], re.I
    ):
        return None
    for thumbnail in thumbnails[:15]:
        url = (thumbnail.get("url") or "").strip()
        try:
            parsed = urllib.parse.urlsplit(url)
            if parsed.scheme in ("http", "https") and parsed.hostname:
                return url
        except ValueError:
            continue
    return None


def midnight_today(now=None):
    if not now:
        now = datetime.datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0, tzinfo=None)


def midnight_yesterday(midnight=None):
    if not midnight:
        midnight = midnight_today()
    return midnight - datetime.timedelta(days=1)


def beginning_of_this_month():
    return datetime.datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def uses_english_dates():
    """utils/story_functions.py keeps NewsBlur's English date style; other languages use Django's locale formats."""
    return (translation.get_language() or "en").startswith("en")


def localized_date(date, english_format):
    if uses_english_dates():
        return date.strftime(english_format)
    return formats.date_format(date, "DATE_FORMAT", use_l10n=True)


def format_story_link_date__short(date, now=None):
    if not now:
        now = datetime.datetime.now()
    date = date.replace(tzinfo=None)
    midnight = midnight_today(now)
    english = uses_english_dates()
    time = (
        date.strftime("%I:%M%p").lstrip("0").lower() if english else formats.time_format(date, use_l10n=True)
    )
    if date >= midnight:
        return time
    elif date >= midnight_yesterday(midnight):
        return gettext("Yesterday, %(time)s") % {"time": time}
    if english:
        return "%s, %s" % (date.strftime("%d %b %Y"), time)
    day = formats.date_format(date, "SHORT_DATE_FORMAT", use_l10n=True)
    return gettext("%(date)s, %(time)s") % {"date": day, "time": time}


def format_story_link_date__long(date, now=None):
    if not now:
        now = datetime.datetime.now()
    date = date.replace(tzinfo=None)
    midnight = midnight_today(now)

    if uses_english_dates():
        parsed_date = DateFormat(date)
        if date >= midnight:
            return "Today, " + parsed_date.format("F jS ") + date.strftime("%I:%M%p").lstrip("0").lower()
        elif date >= midnight_yesterday(midnight):
            return "Yesterday, " + parsed_date.format("F jS g:ia").replace(".", "")
        elif date >= beginning_of_this_month():
            return parsed_date.format("l, F jS g:ia").replace(".", "")
        else:
            return parsed_date.format("l, F jS, Y g:ia").replace(".", "")

    # utils/story_functions.py uses the full DATE_FORMAT because some locales' month-day format
    # has the wrong grammatical case (Russian "2 Октябрь" instead of "2 октября").
    values = {
        "date": formats.date_format(date, "DATE_FORMAT", use_l10n=True),
        "time": formats.time_format(date, use_l10n=True),
        "weekday": formats.date_format(date, "l", use_l10n=True),
    }
    if date >= midnight:
        return gettext("Today, %(date)s %(time)s") % values
    elif date >= midnight_yesterday(midnight):
        return gettext("Yesterday, %(date)s %(time)s") % values
    return gettext("%(weekday)s, %(date)s %(time)s") % values


def relative_date(d):
    diff = datetime.datetime.utcnow() - d
    s = diff.seconds
    if diff.days >= 1:
        return ngettext("%(count)d day ago", "%(count)d days ago", diff.days) % {"count": diff.days}
    elif s < 60:
        return gettext("just now")
    elif s < 3600:
        return ngettext("%(count)d minute ago", "%(count)d minutes ago", s // 60) % {"count": s // 60}
    else:
        return ngettext("%(count)d hour ago", "%(count)d hours ago", s // 3600) % {"count": s // 3600}


def _extract_date_tuples(date):
    parsed_date = DateFormat(date)
    date_tuple = datetime.datetime.timetuple(date)[:3]
    today_tuple = datetime.datetime.timetuple(datetime.datetime.utcnow())[:3]
    today = datetime.datetime.today()
    yesterday_tuple = datetime.datetime.timetuple(today - datetime.timedelta(1))[:3]

    return parsed_date, date_tuple, today_tuple, yesterday_tuple


def extract_story_date(entry):
    published = entry.get("published")
    if isinstance(published, datetime.datetime):
        # Already extracted by an earlier pass over this entry (a retried archive page);
        # parsing it as a string would fail over to now and lose the real date.
        return published
    # Do not switch to published_parsed or every story will be dated the fetch time
    publish_date = entry.get("g_parsed") or entry.get("updated_parsed")
    if publish_date:
        try:
            publish_date = datetime.datetime(*publish_date[:6])
        except (ValueError, TypeError, OverflowError):
            # Garbage feed dates (year 0, month 13) can't build a datetime, so fall
            # through to the published string below and then to now().
            publish_date = None

    if not publish_date and entry.get("published"):
        try:
            publish_date = dateutil.parser.parse(entry.get("published")).replace(tzinfo=None)
        except (ValueError, TypeError, OverflowError):
            pass

    if not publish_date:
        publish_date = datetime.datetime.now() + datetime.timedelta(seconds=randint(0, 59))

    if publish_date < datetime.datetime(2000, 1, 1):
        publish_date = datetime.datetime.now()

    # Future dated stories get forced to current date
    if publish_date > datetime.datetime.now():
        publish_date = datetime.datetime.now() + datetime.timedelta(seconds=randint(0, 59))

    return publish_date


EMBEDDABLE_IFRAME_DOMAINS = [
    "youtube.com",
    "youtube-nocookie.com",
    "youtu.be",
    "player.vimeo.com",
    "www.google.com",
    "w.soundcloud.com",
    "open.spotify.com",
    "bandcamp.com",
]
FACEBOOK_EMBED_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com"}
FACEBOOK_EMBED_PATHS = {"/plugins/post.php", "/plugins/video.php"}


def strip_non_embeddable_iframes(content):
    """Strip iframes from story content whose domains block cross-origin embedding.

    Many sites (e.g. Slashdot) include iframes in their RSS feeds that set
    X-Frame-Options: SAMEORIGIN, causing them to render as empty boxes.
    Only keep iframes from domains known to allow cross-origin embedding.
    """
    if not content or "<iframe" not in content.lower():
        return content

    def replace_iframe(match):
        iframe_html = match.group(0)
        src_match = re.search(r'src=["\']([^"\']+)["\']', iframe_html)
        if not src_match:
            return ""
        src = src_match.group(1)
        try:
            parsed = urllib.parse.urlparse(src)
        except Exception:
            return ""
        domain = parsed.hostname or ""
        if any(domain == d or domain.endswith("." + d) for d in EMBEDDABLE_IFRAME_DOMAINS):
            return iframe_html
        if domain in FACEBOOK_EMBED_HOSTS and parsed.path in FACEBOOK_EMBED_PATHS:
            return iframe_html
        return ""

    return re.sub(r"<iframe\b[^>]*>.*?</iframe>", replace_iframe, content, flags=re.IGNORECASE | re.DOTALL)


def _has_visible_content(content):
    """utils/story_functions.py: whether story HTML has text or media, and not just empty tags."""
    if re.search(r"<(?:img|picture|audio|video|iframe|embed|object)\b", content or "", re.I):
        return True
    return bool(html.unescape(strip_tags(content)).strip())


def pre_process_story(entry, encoding):
    entry["published"] = extract_story_date(entry)

    # entry_link = entry.get('link') or ''
    # protocol_index = entry_link.find("://")
    # if protocol_index != -1:
    #     entry['link'] = (entry_link[:protocol_index+3]
    #                     + urlquote(entry_link[protocol_index+3:]))
    # else:
    #     entry['link'] = urlquote(entry_link)
    if isinstance(entry.get("guid"), dict):
        entry["guid"] = str(entry["guid"])

    # Normalize story content/summary
    summary = entry.get("summary") or ""
    content = ""
    if not summary and "summary_detail" in entry:
        summary = entry["summary_detail"].get("value", "")
    content_items = entry.get("content") or []
    # utils/story_functions.py: Mastodon has no content:encoded, so its alt text would replace a shorter post.
    # Alt text is only the story when there is nothing else.
    media_descriptions = [m["description"] for m in entry.get("media_content", []) if m.get("description")]
    if media_descriptions:
        story_items = [c for c in content_items if not isinstance(c.get("value"), _MediaDescription)]
        story_summary = "" if isinstance(summary, _MediaDescription) else summary
        if any(
            _has_visible_content(value) for value in [story_summary, *(c.get("value") for c in story_items)]
        ):
            content_items, summary = story_items, story_summary
        else:
            content_items, summary = [], max(media_descriptions, key=len)
    if content_items:
        # Some feeds (e.g. Ghost-published 404media) emit a media:description
        # alongside content:encoded, which feedparser merges into entry.content.
        # Prefer text/html so we don't drop the real article body for a short
        # plain-text caption; fall back to the longest value if no html exists.
        html_items = [c for c in content_items if c.get("type") == "text/html"]
        chosen = (
            max(html_items, key=lambda c: len(c.get("value", "") or ""))
            if html_items
            else max(content_items, key=lambda c: len(c.get("value", "") or ""))
        )
        content = chosen.get("value", "") or ""
    if len(content) > len(summary):
        entry["story_content"] = content.strip()
    else:
        entry["story_content"] = summary.strip()
    if not entry["story_content"] and entry.get("subtitle"):
        entry["story_content"] = entry.get("subtitle")

    if "summary_detail" in entry and entry["summary_detail"].get("type", None) == "text/plain":
        try:
            entry["story_content"] = feedparser.sanitizer._sanitize_html(
                entry["story_content"], encoding, "text/plain"
            )
            if encoding and not isinstance(entry["story_content"], str):
                entry["story_content"] = entry["story_content"].decode(encoding, "ignore")
        except UnicodeEncodeError:
            pass

    entry["story_content"] = _describe_embedded_images(
        entry["story_content"], entry.get("media_content", [])[:15]
    )

    # Add each media enclosure as a Download link
    for media_content, is_media_content in chain(
        ((media, True) for media in entry.get("media_content", [])[:15]),
        ((link, False) for link in entry.get("links", [])[:15]),
    ):
        media_url = media_content.get("url", media_content.get("href", ""))
        media_type = media_content.get("type", media_content.get("medium", ""))
        if not media_type and is_media_content and _media_url_looks_like_image(media_url):
            media_type = "image"
        if media_url and media_type and media_url not in entry["story_content"]:
            media_type_name = media_type.split("/")[0]
            if "audio" in media_type and media_url:
                entry[
                    "story_content"
                ] += """<br><br>
                    <audio controls="controls" preload="none">
                        <source src="%(media_url)s" type="%(media_type)s" />
                    </audio>""" % {
                    "media_url": media_url,
                    "media_type": media_type,
                }
            elif "video" in media_type and media_url:
                entry[
                    "story_content"
                ] += """<br><br>
                    <video controls="controls" preload="none">
                        <source src="%(media_url)s" type="%(media_type)s" />
                    </video>""" % {
                    "media_url": media_url,
                    "media_type": media_type,
                }
            elif "image" in media_type and media_url:
                if not _image_url_matches_content(media_url, entry["story_content"]):
                    entry["story_content"] += """<br><br><img src="%s"%s />""" % (
                        media_url,
                        _alt_attribute(media_content),
                    )
                continue
            elif media_content.get("rel", "") == "alternative" or "text" in media_content.get("type", ""):
                continue
            elif media_type_name in ["application"]:
                continue
            entry[
                "story_content"
            ] += """<br><br>
                Download %(media_type)s: <a href="%(media_url)s">%(media_url)s</a>""" % {
                "media_type": media_type_name,
                "media_url": media_url,
            }

    # Run after enclosures so full-size media takes precedence over its thumbnail.
    thumbnail = _story_thumbnail(entry)
    if thumbnail:
        entry["story_content"] += f'<br><br><img src="{html.escape(thumbnail)}" />'

    entry["guid"] = entry.get("guid") or entry.get("id") or entry.get("link") or str(entry.get("published"))

    if not entry.get("title"):
        entry["title"] = ""

    entry["title"] = strip_tags(entry.get("title"))
    entry["author"] = strip_tags(entry.get("author"))
    if not entry["author"]:
        entry["author"] = strip_tags(entry.get("credit"))

    entry["story_content"] = attach_media_scripts(entry["story_content"])
    entry["story_content"] = fix_responsive_embeds(entry["story_content"])
    entry["story_content"] = strip_non_embeddable_iframes(entry["story_content"])

    return entry


def fix_responsive_embeds(content):
    """Fix responsive video embed pattern missing position styles.

    Many sites use a div with height:0 + padding-bottom to create a 16:9 aspect
    ratio container, with an iframe inside at width/height 100%. This requires
    position:relative on the wrapper and position:absolute on the iframe, but
    those styles often come from the site's CSS rather than inline styles. When
    rendered in the reader without the site's CSS, the iframe collapses to 0 height.
    """
    if not content or "<iframe" not in content.lower():
        return content

    def fix_wrapper(match):
        div_tag = match.group(1)
        inner = match.group(2)
        # Check if wrapper has height:0 and padding-bottom (responsive embed pattern)
        style_match = re.search(r'style=["\']([^"\']*)["\']', div_tag, re.IGNORECASE)
        if not style_match:
            return match.group(0)
        style = style_match.group(1)
        has_zero_height = re.search(r"height\s*:\s*0", style)
        has_padding_bottom = re.search(r"padding-bottom\s*:", style)
        if not has_zero_height or not has_padding_bottom:
            return match.group(0)
        # Add position:relative to wrapper if missing
        if "position" not in style.lower():
            new_style = style.rstrip("; ") + "; position: relative;"
            div_tag = div_tag.replace(style_match.group(1), new_style)

        # Add position:absolute to child iframes if missing
        def fix_iframe_position(iframe_match):
            iframe_html = iframe_match.group(0)
            iframe_style = re.search(r'style=["\']([^"\']*)["\']', iframe_html, re.IGNORECASE)
            if iframe_style and "position" not in iframe_style.group(1).lower():
                new_iframe_style = (
                    iframe_style.group(1).rstrip("; ") + "; position: absolute; top: 0; left: 0;"
                )
                iframe_html = iframe_html.replace(iframe_style.group(1), new_iframe_style)
            elif not iframe_style:
                iframe_html = iframe_html.replace(
                    "<iframe", '<iframe style="position: absolute; top: 0; left: 0;"', 1
                )
            return iframe_html

        inner = re.sub(
            r"<iframe\b[^>]*>.*?</iframe>", fix_iframe_position, inner, flags=re.IGNORECASE | re.DOTALL
        )
        return div_tag + inner + "</div>"

    return re.sub(r"(<div\b[^>]*>)(.*?)</div>", fix_wrapper, content, flags=re.IGNORECASE | re.DOTALL)


def restore_instagram_data_attributes(content):
    """Restore data-instgrm-permalink on Instagram embed blockquotes.

    feedparser's sanitizer strips data-* attributes, which removes the
    data-instgrm-permalink that Instagram's embeds.js needs to render the embed.
    This reconstructs it from the <a href> inside each blockquote.
    """
    if "instagram-media" not in content:
        return content

    def add_permalink(match):
        tag = match.group(0)
        if "data-instgrm-permalink" in tag:
            return tag
        inner_end = match.end()
        blockquote_end = content.find("</blockquote>", match.start())
        if blockquote_end == -1:
            return tag
        block_content = content[match.start() : blockquote_end]
        href_match = re.search(r'href="(https://www\.instagram\.com/(?:reel|p)/[^"]+)"', block_content)
        if href_match:
            url = href_match.group(1)
            return tag.replace(
                'class="instagram-media"',
                f'class="instagram-media" data-instgrm-permalink="{url}" data-instgrm-version="14"',
            )
        return tag

    return re.sub(r'<blockquote[^>]*class="instagram-media"[^>]*>', add_permalink, content)


def attach_media_scripts(content):
    if "instagram-media" in content and "<script" not in content:
        content = restore_instagram_data_attributes(content)
        content += '<script async defer src="https://platform.instagram.com/en_US/embeds.js"></script><script>(function(){if(window.instgrm)window.instgrm.Embeds.process()})()</script>'
    if "twitter-tweet" in content and "<script" not in content:
        content += '<script id="twitter-wjs" type="text/javascript" async defer src="https://platform.twitter.com/widgets.js"></script>'
    if "imgur-embed-pub" in content and "<script" not in content:
        content += '<script async src="https://s.imgur.com/min/embed.js" charset="utf-8"></script>'
    return content


_LEADING_BLOCKQUOTE_RE = re.compile(r"^<blockquote>(.*?)</blockquote>\s*(.*)", re.DOTALL)


def strip_tags(text):
    if not text:
        return ""
    return strip_tags_django(text)


def strip_tags_to_single_line(text):
    """utils/story_functions.py: strip tags, keeping a space where a block or line break was."""
    return " ".join(strip_tags(_BLOCK_TAG_START_RE.sub(" ", text or "")).split())


def strip_tags_preserve_blockquote(text):
    if not text:
        return ""
    # Extract blockquote, strip tags from the rest, then reassemble
    match = _LEADING_BLOCKQUOTE_RE.match(text)
    if match:
        quote_text = strip_tags_django(match.group(1))
        rest = strip_tags_django(match.group(2))
        result = "<blockquote>" + quote_text + "</blockquote>"
        if rest:
            result += "\n" + rest
        return result
    return strip_tags_django(text)


def extract_quote_from_comments(comments):
    """utils/story_functions.py: split a leading <blockquote> from shared-story comments into
    (plain_quote, remaining_comments)."""
    if not comments:
        return "", ""
    match = _LEADING_BLOCKQUOTE_RE.match(comments)
    if not match:
        return "", comments
    quote_text = html.unescape(strip_tags_django(match.group(1))).strip()
    return quote_text, match.group(2)


def extract_shared_quote(quote=None, comments=None):
    """utils/story_functions.py: prefer plain-text MSharedStory.quote and fall back to any
    leading <blockquote> stored in comments for pre-existing shares."""
    if quote is not None:
        return quote.strip()
    extracted, _ = extract_quote_from_comments(comments or "")
    return extracted


def combine_quote_and_comments(comments="", quote=None):
    """utils/story_functions.py: normalize (quote, comments) for MSharedStory storage, keeping
    both a clean plain-text quote and an HTML-escaped leading <blockquote> inside comments so
    existing clients, Blurblogs, and RSS feeds render the quote safely without stripping
    plain-text angle brackets such as Vec<String> or <div>."""
    extracted_quote, body = extract_quote_from_comments(comments or "")
    if quote is None:
        clean_quote = extracted_quote
    else:
        clean_quote = quote.strip()

    clean_body = strip_tags_django(body).strip() if body else ""
    if clean_quote:
        escaped_quote = html.escape(clean_quote, quote=False)
        combined = "<blockquote>%s</blockquote>" % escaped_quote
        if clean_body:
            combined += "\n" + clean_body
        return clean_quote, combined
    return "", clean_body


# utils/story_functions.py: Tumblr's RSS wraps every reblog in another blockquote, each one
# introduced by <p><a class="tumblr_blog">name</a>:</p>. The helpers below unwrap that nest.
_TUMBLR_PERMALINK_RES = (
    re.compile(r"^https?://(?:www\.)?tumblr\.com/(?:blog/(?:view/)?)?([A-Za-z0-9_-]+)/\d+", re.IGNORECASE),
    re.compile(r"^https?://([A-Za-z0-9_-]+)\.tumblr\.com(?:/|$)", re.IGNORECASE),
)
_TUMBLR_MEDIA_XPATH = "descendant-or-self::*[self::img or self::video or self::audio or self::iframe]"


def _tumblr_reblog_author(element):
    """utils/story_functions.py: the name link of a Tumblr reblog header, which is a <p>
    holding only <a class="tumblr_blog">name</a> and a colon, directly followed by the
    <blockquote> it introduces. Returns None for anything else."""
    if element is None or element.tag != "p" or len(element) != 1:
        return None
    link = element[0]
    if link.tag != "a" or "tumblr_blog" not in (link.get("class") or "").split():
        return None
    if (element.text or "").strip() or (link.tail or "").strip() not in ("", ":"):
        return None
    blockquote = element.getnext()
    if blockquote is None or blockquote.tag != "blockquote" or (element.tail or "").strip():
        return None
    return link


def _tumblr_reblog_posts(header, author):
    """utils/story_functions.py: walk one reblog header and its blockquote into a list of
    (author link, leading text, elements), oldest post first. A nested header that opens
    the blockquote is the earlier part of the chain. Whatever follows it is this author's
    own post, including any blockquote the author wrote."""
    blockquote = header.getnext()
    children = list(blockquote)
    earlier_posts = []
    leading_text = blockquote.text or ""
    if children and not leading_text.strip():
        nested_author = _tumblr_reblog_author(children[0])
        if nested_author is not None:
            earlier_posts = _tumblr_reblog_posts(children[0], nested_author)
            leading_text = children[1].tail or ""
            children = children[2:]
    return earlier_posts + [(author, leading_text, children)]


def _tumblr_post_html(author_html, leading_text, elements):
    """utils/story_functions.py: one post of the flat thread, under its author's name."""
    parts = ['<div class="NB-tumblr-reblog">']
    if author_html:
        parts.append('<p class="NB-tumblr-reblog-author">%s</p>' % author_html)
    parts.append(html.escape(leading_text, quote=False))
    parts.extend(lxml.html.tostring(element, encoding="unicode") for element in elements)
    parts.append("</div>")
    return "".join(parts)


def flatten_tumblr_reblogs(story_content, story_permalink=None):
    """utils/story_functions.py: turn a Tumblr reblog chain from nested blockquotes into a
    flat thread, oldest post first, each post under its author's name with a rule between
    posts. A long chain is otherwise indented until it is one character wide
    on a phone. Content with no reblog chain comes back exactly as it went in.
    """
    if not story_content or "tumblr_blog" not in story_content:
        return story_content

    try:
        root = lxml.html.fragment_fromstring(story_content, create_parent="div")
    except (ParserError, XMLSyntaxError, ValueError):
        return story_content

    header = None
    author = None
    for child in root:
        author = _tumblr_reblog_author(child)
        if author is not None:
            header = child
            break
    if header is None:
        return story_content

    blockquote = header.getnext()
    posts = [
        (lxml.html.tostring(link, encoding="unicode", with_tail=False), leading_text, elements)
        for link, leading_text, elements in _tumblr_reblog_posts(header, author)
    ]

    # Whatever follows the outermost blockquote was added by the blog whose feed this is.
    # Tumblr leaves that blog's name out of the content, so it comes from the permalink.
    own_text = blockquote.tail or ""
    own_elements = list(blockquote.itersiblings())
    has_own_post = bool(own_text.strip()) or any(
        element.text_content().strip() or element.xpath(_TUMBLR_MEDIA_XPATH) for element in own_elements
    )
    if has_own_post:
        own_author_html = ""
        for permalink_re in _TUMBLR_PERMALINK_RES:
            match = permalink_re.match(story_permalink or "")
            if match and match.group(1).lower() != "www":
                blog_name = html.escape(match.group(1))
                own_author_html = '<a class="tumblr_blog" href="https://%s.tumblr.com/">%s</a>' % (
                    blog_name,
                    blog_name,
                )
                break
        posts.append((own_author_html, own_text, own_elements))

    # Tumblr hoists a video or audio player above the chain. It stays there.
    before = [html.escape(root.text or "", quote=False)]
    before.extend(
        lxml.html.tostring(element, encoding="unicode") for element in header.itersiblings(preceding=True)
    )
    before[1:] = reversed(before[1:])

    thread = '<hr class="NB-tumblr-reblog-divider">'.join(_tumblr_post_html(*post) for post in posts)
    trailing = (
        ""
        if has_own_post
        else own_text + "".join(lxml.html.tostring(element, encoding="unicode") for element in own_elements)
    )
    return "".join(before) + thread + trailing


def html_to_text(html_content):
    """
    Convert HTML content to plain text for AI processing.

    Uses lxml's text_content() to extract text while preserving whitespace
    between elements. Removes script, style, and other non-content elements.

    Args:
        html_content: HTML string to convert

    Returns:
        Cleaned plain text string
    """
    if not html_content:
        return ""

    try:
        doc = lxml.html.fromstring(html_content)
        # Remove elements that shouldn't be included in text
        for element in doc.xpath("//script | //style | //noscript | //svg | //canvas | //iframe"):
            element.getparent().remove(element)
        # Extract text content - this preserves whitespace between elements
        text = doc.text_content()
    except (ParserError, XMLSyntaxError):
        # If parsing fails, fall back to Django's strip_tags
        text = strip_tags_django(html_content)

    # Clean up excessive whitespace
    # Replace multiple newlines with max 2
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Replace multiple spaces/tabs with single space
    text = re.sub(r"[ \t]+", " ", text)
    # Remove leading/trailing whitespace from lines
    text = "\n".join(line.strip() for line in text.split("\n"))
    # Remove leading/trailing whitespace from entire content
    text = text.strip()

    return text


def strip_comments(html_string):
    return COMMENTS_RE.sub("", html_string)


def strip_comments__lxml2(html_string=""):
    if not html_string:
        return html_string
    tree = lxml.html.fromstring(html_string)
    comments = tree.xpath("//comment()")

    for c in comments:
        p = c.getparent()
        p.remove(c)

    return lxml.etree.tostring(tree)


def strip_comments__lxml(html_string=""):
    if not html_string:
        return html_string

    params = {
        "comments": True,
        "scripts": False,
        "javascript": False,
        "style": False,
        "links": False,
        "meta": False,
        "page_structure": False,
        "processing_instructions": False,
        "embedded": False,
        "frames": False,
        "forms": False,
        "annoying_tags": False,
        "remove_tags": None,
        "allow_tags": None,
        "remove_unknown_tags": True,
        "safe_attrs_only": False,
    }
    try:
        cleaner = Cleaner(**params)
        html = lxml.html.fromstring(html_string)
        clean_html = cleaner.clean_html(html)

        return lxml.etree.tostring(clean_html).decode()
    except (XMLSyntaxError, ParserError, SerialisationError):
        return html_string


def prep_for_search(html):
    html = strip_tags_django(html)
    html = html.lower()
    html = xhtml_unescape_tornado(html)

    return html[:100000]


def linkify(*args, **kwargs):
    return xhtml_unescape_tornado(linkify_tornado(*args, **kwargs))


def truncate_chars(value, max_length):
    try:
        value = value.encode("utf-8")
    except UnicodeDecodeError:
        pass
    if len(value) <= max_length:
        return value.decode("utf-8", "ignore")

    truncd_val = value[:max_length]
    if value[max_length] != b" ":
        rightmost_space = truncd_val.rfind(b" ")
        if rightmost_space != -1:
            truncd_val = truncd_val[:rightmost_space]

    return truncd_val.decode("utf-8", "ignore") + "..."


def htmldiff(old_html, new_html):
    try:
        old_html_tokens = tokenize(old_html, include_hrefs=False)
        new_html_tokens = tokenize(new_html, include_hrefs=False)
    except (KeyError, ParserError):
        return new_html

    result = htmldiff_tokens(old_html_tokens, new_html_tokens)
    result = "".join(result).strip()

    return fixup_ins_del_tags(result)


def create_camo_signed_url(base_url, hmac_key, url):
    """Create a camo signed URL for the specified image URL
    Args:
        base_url: Base URL of the camo installation
        hmac_key: HMAC shared key to be used for signing
        url: URL of the destination image
    Returns:
        str: A full url that can be used to serve the proxied image
    """

    base_url = base_url.rstrip("/")
    signature = hmac.HMAC(hmac_key, url.encode(), digestmod=sha1).hexdigest()
    hex_url = hexlify(url.encode()).decode()

    return "{base}/{signature}/{hex_url}".format(base=base_url, signature=signature, hex_url=hex_url)


def create_imageproxy_signed_url(base_url, hmac_key, url, options=None):
    """Create a imageproxy signed URL for the specified image URL
    Args:
        base_url: Base URL of the imageproxy installation
        hmac_key: HMAC shared key to be used for signing
        url: URL of the destination image
    Returns:
        str: A full url that can be used to serve the proxied image
    """
    if not options:
        options = []
    if isinstance(options, int):
        options = [str(options)]
    if not isinstance(options, list):
        options = [options]
    if sys.getdefaultencoding() == "ascii":
        url = url.encode("utf-8")

    if url.startswith("data:"):
        return url

    base_url = base_url.rstrip("/")
    signature = base64.urlsafe_b64encode(
        hmac.new(hmac_key.encode(), msg=url.encode(), digestmod=hashlib.sha256).digest()
    )
    options.append("sc")
    options.append("s" + signature.decode())

    return "{base}/{options}/{url}".format(base=base_url, options=",".join(options), url=url)
