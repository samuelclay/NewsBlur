"""Reddit, YouTube, and podcast source normalization plus team-searchable podcast and video transcripts
(Step 21: Sources, Section 15).

- Normalizes Reddit (`r/<sub>`, `reddit.com/r/<sub>`), YouTube (`youtube.com/channel/UC...`, playlists, `@handle`),
  and Podcast URLs (RSS/Atom audio feeds, Apple Podcasts IDs) into subscribable feed URLs for team folders.
- Stores shared transcripts (`TeamStoryTranscript`) tied to team stories so any teammate who sees the story's
  folder can full-text search podcast and video transcripts with timestamped snippets."""

import datetime
import html as html_mod
import io
import re
import urllib.parse

import pytz
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction

from apps.profile.models import Profile
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import TeamFolderTree, visible_team_site_ids
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolder, TeamStoryTranscript
from apps.team.sites import add_team_site
from utils import log as logging
from utils.llm_costs import LLMCostTracker
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url

REDDIT_SHORT_RE = re.compile(r"^/?r/([A-Za-z0-9_]{2,40})/?$", re.IGNORECASE)
REDDIT_URL_RE = re.compile(
    r"^https?://(?:www\.|old\.|new\.|np\.)?reddit\.com/r/([A-Za-z0-9_]{2,40})(?:/(?:hot|new|top|rising))?/?(?:\.rss)?$",
    re.IGNORECASE,
)
YOUTUBE_CHANNEL_RE = re.compile(
    r"^https?://(?:www\.|m\.)?youtube\.com/channel/(UC[A-Za-z0-9_-]{10,40})",
    re.IGNORECASE,
)
YOUTUBE_PLAYLIST_RE = re.compile(
    r"^https?://(?:www\.|m\.)?youtube\.com/(?:playlist|watch)\?.*list=([A-Za-z0-9_-]{8,64})",
    re.IGNORECASE,
)
YOUTUBE_HANDLE_RE = re.compile(
    r"^https?://(?:www\.|m\.)?youtube\.com/@([A-Za-z0-9._-]{2,60})",
    re.IGNORECASE,
)
APPLE_PODCAST_RE = re.compile(
    r"^https?://podcasts\.apple\.com/.+/id(\d+)",
    re.IGNORECASE,
)

MAX_TRANSCRIPT_CHARS = 250_000
MAX_MEDIA_BYTES = 20 * 1024 * 1024
DAILY_TRANSCRIPTION_LIMIT = 20
_TRANSCRIPTION_COUNTER_TTL = 48 * 60 * 60

# media_sources.py: atomically check and consume one daily Whisper transcription slot for a team.
_CONSUME_TRANSCRIPTION_QUOTA = """
local limit = tonumber(ARGV[1])
local ttl = tonumber(ARGV[2])
local current = tonumber(redis.call('GET', KEYS[1]) or '0')
if current >= limit then
    return 0
end
local updated = redis.call('INCR', KEYS[1])
if updated == 1 then
    redis.call('EXPIRE', KEYS[1], ttl)
end
return updated
"""


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_POOL)


def _team_timezone(team):
    tz_name = "UTC"
    if team and team.owner_id:
        owner_profile = Profile.objects.filter(user_id=team.owner_id).only("timezone").first()
        if owner_profile and owner_profile.timezone:
            tz_name = str(owner_profile.timezone)
    try:
        return pytz.timezone(tz_name)
    except pytz.UnknownTimeZoneError:
        return pytz.UTC


def _daily_transcription_key(team, now=None):
    tz = _team_timezone(team)
    now_utc = now or datetime.datetime.now(pytz.UTC)
    if now_utc.tzinfo is None:
        now_utc = pytz.UTC.localize(now_utc)
    local_day = now_utc.astimezone(tz).date().isoformat()
    return "team:transcribe:daily:%s:%s" % (team.pk, local_day)


def daily_transcription_count(team, now=None):
    """Number of Whisper transcriptions this team has started in the current local day."""
    return int(_redis().get(_daily_transcription_key(team, now=now)) or 0)


def can_transcribe_for_team(team, now=None):
    """Whether `team` still has daily Whisper transcription quota remaining (mirrors apps/describe/usage.py)."""
    return daily_transcription_count(team, now=now) < DAILY_TRANSCRIPTION_LIMIT


def consume_transcription_quota(team, now=None):
    """Atomically claim one daily transcription slot for `team`. Returns True when within limit, else False."""
    key = _daily_transcription_key(team, now=now)
    return bool(
        _redis().eval(
            _CONSUME_TRANSCRIPTION_QUOTA,
            1,
            key,
            DAILY_TRANSCRIPTION_LIMIT,
            _TRANSCRIPTION_COUNTER_TTL,
        )
    )


def _read_bounded_bytes(resp, max_bytes):
    """Read at most `max_bytes` from a streamed `requests.Response` without buffering huge media files."""
    chunks = []
    total = 0
    for chunk in resp.iter_content(chunk_size=65536):
        if not chunk:
            continue
        remaining = max_bytes - total
        if len(chunk) >= remaining:
            chunks.append(chunk[:remaining])
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def detect_source_kind(feed_address, feed_title=""):
    """Classify a feed URL into rss, reddit, youtube, podcast, newsletter, webfeed, or page_watcher."""
    addr = (feed_address or "").strip().lower()
    if addr.startswith("newsletter:"):
        return "newsletter"
    if addr.startswith("webfeed:"):
        return "webfeed"
    if addr.startswith("pagewatch:"):
        return "page_watcher"
    if "reddit.com/r/" in addr or addr.startswith("r/"):
        return "reddit"
    if "youtube.com/" in addr or "youtu.be/" in addr:
        return "youtube"
    if any(
        tok in addr
        for tok in (
            "podcasts.apple.com",
            "feeds.transistor.fm",
            "feeds.simplecast.com",
            "feeds.megaphone.fm",
            "anchor.fm/s/",
            "feeds.buzzsprout.com",
            "feeds.captivate.fm",
            "feeds.libsyn.com",
            "feeds.fireside.fm",
            "feeds.acast.com",
            "feeds.podbean.com",
            "podcast",
        )
    ):
        return "podcast"
    if "podcast" in (feed_title or "").lower():
        return "podcast"
    return "rss"


def classify_and_normalize_source(raw_url):
    """Normalize a user-entered Reddit, YouTube, Podcast, or RSS URL into `(feed_url, source_kind, default_title, error)`.
    Validates public http/https safety via `validate_public_url`."""
    text = (raw_url or "").strip()
    if not text:
        return None, None, "", "invalid_source_url"

    # Reddit shorthand: `r/netsec` or `/r/netsec`
    m = REDDIT_SHORT_RE.match(text)
    if m:
        sub = m.group(1)
        return "https://www.reddit.com/r/%s/.rss" % sub, "reddit", "r/%s" % sub, None

    if not re.match(r"^https?://", text, re.IGNORECASE):
        text = "https://" + text

    m = REDDIT_URL_RE.match(text)
    if m:
        sub = m.group(1)
        return "https://www.reddit.com/r/%s/.rss" % sub, "reddit", "r/%s" % sub, None

    m = YOUTUBE_CHANNEL_RE.match(text)
    if m:
        cid = m.group(1)
        return (
            "https://www.youtube.com/feeds/videos.xml?channel_id=%s" % cid,
            "youtube",
            "YouTube (%s)" % cid,
            None,
        )

    m = YOUTUBE_PLAYLIST_RE.match(text)
    if m:
        pid = m.group(1)
        return (
            "https://www.youtube.com/feeds/videos.xml?playlist_id=%s" % pid,
            "youtube",
            "YouTube Playlist",
            None,
        )

    m = YOUTUBE_HANDLE_RE.match(text)
    if m:
        handle = m.group(1)
        # Keep the canonical handle URL so Feed / fetcher can resolve channel_id on fetch.
        return "https://www.youtube.com/@%s" % handle, "youtube", "@%s" % handle, None

    m = APPLE_PODCAST_RE.match(text)
    if m:
        pid = m.group(1)
        return text, "podcast", "Podcast #%s" % pid, None

    try:
        validate_public_url(text)
    except UnsafeUrlError:
        return None, None, "", "unsafe_source_url"

    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None, None, "", "invalid_source_url"
    kind = detect_source_kind(text)
    default_title = parts.hostname.replace("www.", "")
    return text, kind, default_title, None


def get_or_create_feed_for_url(feed_url, title=""):
    """Find or create a Feed row for a normalized feed URL without blocking on external network calls."""
    existing = Feed.objects.filter(feed_address=feed_url).first()
    if existing:
        return existing
    parts = urllib.parse.urlsplit(feed_url)
    feed_link = "%s://%s/" % (parts.scheme, parts.hostname) if parts.scheme and parts.hostname else feed_url
    return Feed.objects.create(
        feed_address=feed_url,
        feed_link=feed_link,
        feed_title=(title or parts.hostname or feed_url)[:255],
        fetched_once=False,
        known_good=True,
    )


def add_media_source(member, folder_id, raw_url, title=""):
    """Normalize a Reddit, YouTube, Podcast, or RSS URL and subscribe it into `folder_id` (flat-team)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    feed_url, kind, default_title, err = classify_and_normalize_source(raw_url)
    if err:
        return None, err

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

    clean_title = " ".join((title or "").split())[:200] or default_title
    feed = get_or_create_feed_for_url(feed_url, title=clean_title)
    reason = add_team_site(member, team_folder, feed)
    if reason:
        return None, reason

    TeamActivity.log(
        member.team,
        member.user,
        "media_source_added",
        feed_id=feed.pk,
        feed_title=feed.feed_title or clean_title,
        source_kind=kind,
        folder_id=team_folder.pk if team_folder else None,
    )
    return {
        "feed_id": feed.pk,
        "feed_address": feed.feed_address,
        "title": feed.feed_title or clean_title,
        "source_kind": kind,
        "folder_id": team_folder.pk if team_folder else None,
    }, None


def format_timestamp(seconds):
    total = max(0, int(seconds or 0))
    hours, rem = divmod(total, 3600)
    mins, secs = divmod(rem, 60)
    if hours:
        return "%d:%02d:%02d" % (hours, mins, secs)
    return "%02d:%02d" % (mins, secs)


def _normalize_segments(raw_segments):
    out = []
    for seg in raw_segments or ():
        if not isinstance(seg, dict):
            continue
        text = " ".join(str(seg.get("text") or "").split())
        if not text:
            continue
        try:
            start = max(0.0, float(seg.get("start") or 0))
        except (TypeError, ValueError):
            start = 0.0
        out.append({"start": round(start, 2), "text": text[:1000]})
    return out[:2000]


def _transcribe_audio_with_provider(team, media_url, actor_id=None):
    """Download up to `MAX_MEDIA_BYTES` via `safe_requests_get` (redirect/IP SSRF-safe) and transcribe
    with OpenAI Whisper. Returns `(transcript_text, segments, duration_seconds, model_name)`."""
    if not media_url or not getattr(settings, "OPENAI_API_KEY", None):
        return "", [], 0, ""
    try:
        with safe_requests_get(media_url, timeout=25, stream=True) as resp:
            resp.raise_for_status()
            audio_bytes = _read_bounded_bytes(resp, MAX_MEDIA_BYTES)
        if not audio_bytes:
            return "", [], 0, ""

        from openai import OpenAI

        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        buf = io.BytesIO(audio_bytes)
        buf.name = "audio.mp3"
        result = client.audio.transcriptions.create(
            model="whisper-1",
            file=buf,
            response_format="verbose_json",
        )
        text = (getattr(result, "text", "") or "").strip()
        duration = int(getattr(result, "duration", 0) or 0)
        raw_segs = getattr(result, "segments", None) or []
        segs = [
            {
                "start": round(
                    float(s.get("start", 0) if isinstance(s, dict) else getattr(s, "start", 0)), 2
                ),
                "text": str(s.get("text", "") if isinstance(s, dict) else getattr(s, "text", "")).strip(),
            }
            for s in raw_segs
        ]
        LLMCostTracker.record_usage(
            provider="openai",
            model="whisper-1",
            feature="team_transcription",
            duration_minutes=max(1, round(duration / 60.0, 2)) if duration else 1,
            user_id=team.owner_id,
            metadata={"team_id": team.pk, "actor_id": actor_id},
        )
        return text, _normalize_segments(segs), duration, "whisper-1"
    except UnsafeUrlError as exc:
        logging.debug(" ---> Blocked unsafe media_url for team %s transcription: %s" % (team.pk, exc))
        return "", [], 0, ""
    except Exception as exc:
        logging.error(" ---> Team transcription failed for team %s: %s" % (team.pk, exc))
        return "", [], 0, ""


def serialize_transcript(tr, query=""):
    snippet = ""
    matched_start = None
    if query:
        q_low = query.lower()
        for seg in tr.segments or ():
            if q_low in (seg.get("text") or "").lower():
                snippet = seg.get("text") or ""
                matched_start = seg.get("start")
                break
        if not snippet and tr.transcript_text:
            idx = tr.transcript_text.lower().find(q_low)
            if idx >= 0:
                start_i = max(0, idx - 80)
                end_i = min(len(tr.transcript_text), idx + len(query) + 140)
                prefix = "…" if start_i > 0 else ""
                suffix = "…" if end_i < len(tr.transcript_text) else ""
                snippet = prefix + tr.transcript_text[start_i:end_i].strip() + suffix
    if not snippet:
        snippet = (tr.transcript_text or "")[:220]
    return {
        "id": tr.pk,
        "feed_id": tr.feed_id,
        "story_hash": tr.story_hash,
        "story_title": tr.story_title,
        "story_permalink": tr.story_permalink,
        "media_kind": tr.media_kind,
        "media_url": tr.media_url,
        "transcript_text": tr.transcript_text,
        "segments": tr.segments or [],
        "duration_seconds": int(tr.duration_seconds or 0),
        "duration_label": format_timestamp(tr.duration_seconds or 0),
        "model": tr.model,
        "snippet": snippet,
        "matched_start": matched_start,
        "matched_timestamp": format_timestamp(matched_start) if matched_start is not None else None,
        "created_at": int(tr.created_date.timestamp()) if tr.created_date else None,
    }


def _resolve_transcript_story(
    member, story_hash, feed_id=None, story_title="", story_permalink="", media_kind=""
):
    """Validate team status, story hash, and folder visibility for a transcript save or queue request."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    story_hash = (story_hash or "").strip()[:64]
    if not story_hash:
        return None, "invalid_transcript"

    story = MStory.objects(story_hash=story_hash).first()
    if feed_id in (None, ""):
        if story:
            feed_id = story.story_feed_id
        elif ":" in story_hash and story_hash.split(":", 1)[0].isdigit():
            feed_id = int(story_hash.split(":", 1)[0])
    try:
        feed_id = int(feed_id)
    except (TypeError, ValueError):
        return None, "not_found"

    visible_feeds = visible_team_site_ids(member.user)
    if feed_id not in visible_feeds:
        return None, "not_found"

    clean_title = " ".join((story_title or (story.story_title if story else "") or "").split())[:300]
    clean_link = (story_permalink or (story.story_permalink if story else "") or "").strip()[:764]
    feed = Feed.objects.filter(pk=feed_id).first()
    inferred_kind = detect_source_kind(feed.feed_address if feed else "", feed.feed_title if feed else "")
    kind = (media_kind or "").strip().lower()
    if kind not in dict(TeamStoryTranscript.KIND_CHOICES):
        kind = (
            TeamStoryTranscript.KIND_VIDEO if inferred_kind == "youtube" else TeamStoryTranscript.KIND_PODCAST
        )
    return {
        "story_hash": story_hash,
        "feed_id": feed_id,
        "story_title": html_mod.unescape(clean_title),
        "story_permalink": clean_link,
        "media_kind": kind,
    }, None


def _persist_transcript(
    team,
    actor,
    story_hash,
    feed_id,
    story_title,
    story_permalink,
    media_kind,
    media_url,
    transcript_text,
    segments,
    duration_seconds,
    model_used,
):
    with transaction.atomic():
        tr, _ = TeamStoryTranscript.objects.update_or_create(
            team=team,
            story_hash=story_hash,
            defaults={
                "feed_id": feed_id,
                "story_title": story_title,
                "story_permalink": story_permalink,
                "media_kind": media_kind,
                "media_url": media_url,
                "transcript_text": transcript_text,
                "segments": segments,
                "duration_seconds": duration_seconds,
                "model": model_used,
                "created_by": actor,
                "created_date": datetime.datetime.now(),
            },
        )
        if actor is not None:
            TeamActivity.log(
                team,
                actor,
                "story_transcribed",
                story_hash=story_hash,
                story_title=tr.story_title,
                media_kind=media_kind,
            )
    return tr


def run_transcription(
    team_id,
    actor_id,
    story_hash,
    feed_id,
    story_title="",
    story_permalink="",
    media_kind="",
    media_url="",
    duration_seconds=0,
):
    """Synchronous worker helper called by the `TranscribeTeamMedia` Celery task: downloads media
    through `safe_requests_get` (capped at `MAX_MEDIA_BYTES`), runs Whisper, and stores the transcript."""
    team = Team.objects.filter(pk=team_id, status=Team.STATUS_ACTIVE).first()
    if not team:
        return None
    actor = User.objects.filter(pk=actor_id).first() if actor_id else None
    text, norm_segments, dur_out, model_used = _transcribe_audio_with_provider(
        team, media_url, actor_id=actor_id
    )
    if not text:
        return None
    dur = max(0, int(duration_seconds or 0))
    if dur_out and not dur:
        dur = dur_out
    kind = (
        media_kind
        if media_kind in dict(TeamStoryTranscript.KIND_CHOICES)
        else TeamStoryTranscript.KIND_PODCAST
    )
    tr = _persist_transcript(
        team=team,
        actor=actor,
        story_hash=(story_hash or "").strip()[:64],
        feed_id=int(feed_id),
        story_title=html_mod.unescape(" ".join((story_title or "").split())[:300]),
        story_permalink=(story_permalink or "").strip()[:764],
        media_kind=kind,
        media_url=(media_url or "").strip()[:764],
        transcript_text=text[:MAX_TRANSCRIPT_CHARS],
        segments=norm_segments,
        duration_seconds=dur,
        model_used=model_used,
    )
    return serialize_transcript(tr)


def queue_transcription(
    member,
    story_hash,
    feed_id=None,
    story_title="",
    story_permalink="",
    media_kind="",
    media_url="",
    duration_seconds=0,
):
    """Validate URL safety and daily per-team transcription quota, then enqueue `TranscribeTeamMedia`
    so audio download and Whisper transcription run in Celery instead of a web worker."""
    ctx, err = _resolve_transcript_story(
        member,
        story_hash,
        feed_id=feed_id,
        story_title=story_title,
        story_permalink=story_permalink,
        media_kind=media_kind,
    )
    if err:
        return None, err

    clean_media_url = (media_url or "").strip()[:764]
    if not clean_media_url:
        return None, "invalid_transcript"
    try:
        validate_public_url(clean_media_url)
    except UnsafeUrlError:
        return None, "unsafe_source_url"
    if not getattr(settings, "OPENAI_API_KEY", None):
        return None, "invalid_transcript"
    if not consume_transcription_quota(member.team):
        return None, "transcription_limit"

    from apps.team.tasks import TranscribeTeamMedia

    dur = max(0, int(duration_seconds or 0))
    TranscribeTeamMedia.delay(
        team_id=member.team_id,
        actor_id=member.user_id,
        story_hash=ctx["story_hash"],
        feed_id=ctx["feed_id"],
        story_title=ctx["story_title"],
        story_permalink=ctx["story_permalink"],
        media_kind=ctx["media_kind"],
        media_url=clean_media_url,
        duration_seconds=dur,
    )
    return {
        "status": "queued",
        "queued": True,
        "feed_id": ctx["feed_id"],
        "story_hash": ctx["story_hash"],
        "story_title": ctx["story_title"],
        "story_permalink": ctx["story_permalink"],
        "media_kind": ctx["media_kind"],
        "media_url": clean_media_url,
    }, None


def save_or_transcribe_story(
    member,
    story_hash,
    feed_id=None,
    story_title="",
    story_permalink="",
    media_kind="",
    media_url="",
    transcript_text="",
    segments=None,
    duration_seconds=0,
    async_transcribe=True,
):
    """Save a manual team-searchable transcript immediately, or queue async Whisper transcription
    (in Celery via `TranscribeTeamMedia`) when only `media_url` is supplied."""
    ctx, err = _resolve_transcript_story(
        member,
        story_hash,
        feed_id=feed_id,
        story_title=story_title,
        story_permalink=story_permalink,
        media_kind=media_kind,
    )
    if err:
        return None, err

    clean_media_url = (media_url or "").strip()[:764]
    norm_segments = _normalize_segments(segments)
    text = (transcript_text or "").strip()[:MAX_TRANSCRIPT_CHARS]
    if not text and norm_segments:
        text = " ".join(s["text"] for s in norm_segments)[:MAX_TRANSCRIPT_CHARS]
    dur = max(0, int(duration_seconds or 0))

    if text:
        tr = _persist_transcript(
            team=member.team,
            actor=member.user,
            story_hash=ctx["story_hash"],
            feed_id=ctx["feed_id"],
            story_title=ctx["story_title"],
            story_permalink=ctx["story_permalink"],
            media_kind=ctx["media_kind"],
            media_url=clean_media_url,
            transcript_text=text,
            segments=norm_segments,
            duration_seconds=dur,
            model_used="manual",
        )
        return serialize_transcript(tr), None

    if not clean_media_url:
        return None, "invalid_transcript"

    if async_transcribe:
        return queue_transcription(
            member,
            ctx["story_hash"],
            feed_id=ctx["feed_id"],
            story_title=ctx["story_title"],
            story_permalink=ctx["story_permalink"],
            media_kind=ctx["media_kind"],
            media_url=clean_media_url,
            duration_seconds=dur,
        )

    try:
        validate_public_url(clean_media_url)
    except UnsafeUrlError:
        return None, "unsafe_source_url"
    if not getattr(settings, "OPENAI_API_KEY", None):
        return None, "invalid_transcript"
    if not consume_transcription_quota(member.team):
        return None, "transcription_limit"

    tr_data = run_transcription(
        team_id=member.team_id,
        actor_id=member.user_id,
        story_hash=ctx["story_hash"],
        feed_id=ctx["feed_id"],
        story_title=ctx["story_title"],
        story_permalink=ctx["story_permalink"],
        media_kind=ctx["media_kind"],
        media_url=clean_media_url,
        duration_seconds=dur,
    )
    if not tr_data:
        return None, "invalid_transcript"
    return tr_data, None


def search_team_transcripts(member, query="", folder_id=None, media_kind="", limit=30):
    """Search podcast & video transcripts strictly within team folders visible to `member`."""
    visible_feeds = set(visible_team_site_ids(member.user))
    if not visible_feeds:
        return []

    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return []
        tree = TeamFolderTree(member.team)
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
        folder_feeds = set(
            TeamFeed.objects.filter(team_id=member.team_id, team_folder_id__in=subtree).values_list(
                "feed_id", flat=True
            )
        )
        visible_feeds &= folder_feeds
        if not visible_feeds:
            return []

    qs = TeamStoryTranscript.objects.filter(team_id=member.team_id, feed_id__in=visible_feeds)
    if media_kind in dict(TeamStoryTranscript.KIND_CHOICES):
        qs = qs.filter(media_kind=media_kind)

    q_clean = " ".join((query or "").split())
    if q_clean:
        from django.db.models import Q

        terms = [t for t in q_clean.split(" ") if t][:8]
        for term in terms:
            qs = qs.filter(Q(transcript_text__icontains=term) | Q(story_title__icontains=term))

    rows = list(qs.order_by("-created_date")[: max(1, min(100, int(limit or 30)))])
    feed_titles = {
        f.pk: f.feed_title or f.feed_address for f in Feed.objects.filter(pk__in={r.feed_id for r in rows})
    }
    results = []
    for tr in rows:
        item = serialize_transcript(tr, query=q_clean)
        item["feed_title"] = feed_titles.get(tr.feed_id, "")
        results.append(item)
    return results
