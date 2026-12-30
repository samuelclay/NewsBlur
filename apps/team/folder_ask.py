"""Ask AI across a team folder & Team-shared Story Translation (Step 22: Search and AI, Section 16).

Decisions locked in with Sam:
- Ask AI across a team folder (or all visible team folders) over 7/14/30 days: returns grounded citations to
  specific team stories and saves a shared Q&A history (`TeamFolderAskHistory`) visible to teammates who can
  see that folder.
- Translate stories for the team (`TeamStoryTranslation`): translates story title & HTML body into any supported
  language and caches the result per `(team, story_hash, target_language)` so teammates never pay twice to
  translate the same story.
- Both automatically prefer the team's BYOK AI key (`apps/team/ai_keys.py`) when configured, falling back to
  NewsBlur's LLM or a clean deterministic fallback when no API key is configured."""

import datetime
import html as html_mod
import json as stdlib_json
import re
import urllib.parse

import bleach
from bs4 import BeautifulSoup

from apps.rss_feeds.models import Feed, MStory
from apps.team import ai_keys
from apps.team.folders import TeamFolderTree, sees, visible_team_site_ids
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderAskHistory,
    TeamStoryTranslation,
)

MAX_QUESTION_CHARS = 1000
MAX_CONTEXT_STORIES = 30
SUPPORTED_LANGUAGES = (
    ("en", "English"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("pt", "Portuguese"),
    ("it", "Italian"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("zh-Hans", "Chinese (Simplified)"),
    ("zh-Hant", "Chinese (Traditional)"),
    ("ar", "Arabic"),
    ("ru", "Russian"),
    ("hi", "Hindi"),
    ("nl", "Dutch"),
    ("sv", "Swedish"),
    ("pl", "Polish"),
    ("tr", "Turkish"),
    ("uk", "Ukrainian"),
    ("he", "Hebrew"),
    ("id", "Indonesian"),
)
SUPPORTED_LANGUAGE_MAP = dict(SUPPORTED_LANGUAGES)

ALLOWED_AI_HTML_TAGS = [
    "p",
    "br",
    "strong",
    "b",
    "em",
    "i",
    "ul",
    "ol",
    "li",
    "blockquote",
    "h2",
    "h3",
    "h4",
    "code",
    "pre",
    "a",
    "span",
]
ALLOWED_AI_HTML_ATTRS = {"a": ["href", "title"]}
ALLOWED_AI_HTML_PROTOCOLS = ["http", "https"]
_STRIP_ELEMENT_TAGS = ("script", "style", "iframe", "object", "embed", "noscript", "svg", "math")


def _safe_http_url(url):
    clean = (url or "").strip()
    if not clean:
        return ""
    try:
        parsed = urllib.parse.urlsplit(clean)
    except ValueError:
        return ""
    if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
        return clean
    return ""


def sanitize_ai_html(raw_html):
    """Allowlist-sanitize LLM-produced HTML before storing or serving (apps/team/folder_ask.py).
    Drops executable/embedded element subtrees completely and runs bleach.clean with safe tags,
    safe attributes, and http/https protocols only."""
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for bad in soup.find_all(_STRIP_ELEMENT_TAGS):
        bad.decompose()
    body = soup.body
    cleaned_input = "".join(str(c) for c in body.contents) if body else str(soup)
    cleaned = bleach.clean(
        cleaned_input,
        tags=ALLOWED_AI_HTML_TAGS,
        attributes=ALLOWED_AI_HTML_ATTRS,
        protocols=ALLOWED_AI_HTML_PROTOCOLS,
        strip=True,
    ).strip()
    if not cleaned or not BeautifulSoup(cleaned, "lxml").get_text(strip=True):
        return ""
    return cleaned


def _ask_row_required_feed_ids(row):
    """Return the set of feed IDs behind a whole-team Ask AI row (`source_feed_ids` plus cited feeds)."""
    required = set()
    if row.source_feed_ids is not None:
        for fid in row.source_feed_ids:
            try:
                required.add(int(fid))
            except (TypeError, ValueError):
                return None
    for c in row.citations or ():
        if not isinstance(c, dict):
            continue
        cid = c.get("feed_id")
        if cid is None:
            sh = str(c.get("story_hash") or "")
            if ":" in sh and sh.split(":", 1)[0].isdigit():
                cid = int(sh.split(":", 1)[0])
        if cid is not None:
            try:
                required.add(int(cid))
            except (TypeError, ValueError):
                return None
    return required


def _can_see_ask_row(row, visible_fids, visible_feed_ids):
    if row.team_folder_id is not None:
        return row.team_folder_id in visible_fids
    required_feeds = _ask_row_required_feed_ids(row)
    if required_feeds is None:
        return False
    return required_feeds.issubset(visible_feed_ids)


def _plain_text(raw_html, max_chars=400):
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "lxml").get_text(" ", strip=True) if "<" in raw_html else raw_html
    text = " ".join(text.split())
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def _collect_folder_stories(member, folder_id=None, days=7):
    visible_feeds = set(visible_team_site_ids(member.user))
    if not visible_feeds:
        return [], None, ""

    tree = TeamFolderTree(member.team)
    target_folder = None
    folder_title = member.team.name
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return None, None, "not_found"
        if fid not in tree.folders or not sees(tree.effective_audience(fid), member.user_id):
            return None, None, "not_found"
        subtree = set(tree.subtree(fid))
        folder_feed_ids = set(
            TeamFeed.objects.filter(team_id=member.team_id, team_folder_id__in=subtree).values_list(
                "feed_id", flat=True
            )
        )
        visible_feeds &= folder_feed_ids
        target_folder = TeamFolder.objects.filter(team_id=member.team_id, pk=fid).first()
        path = tree.path(fid)
        folder_title = path[-1] if path else member.team.name

    if not visible_feeds:
        return [], target_folder, folder_title

    since = datetime.datetime.utcnow() - datetime.timedelta(days=max(1, min(30, int(days or 7))))
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=list(visible_feeds))}
    rows = MStory.objects(story_feed_id__in=list(visible_feeds), story_date__gte=since).order_by(
        "-story_date"
    )[:MAX_CONTEXT_STORIES]

    stories = []
    for idx, st in enumerate(rows, start=1):
        feed = feeds.get(st.story_feed_id)
        raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
        stories.append(
            {
                "index": idx,
                "story_hash": st.story_hash,
                "feed_id": st.story_feed_id,
                "feed_title": (feed.feed_title if feed else "") or "Feed",
                "title": html_mod.unescape(st.story_title or "").strip() or "Untitled story",
                "permalink": st.story_permalink or "",
                "excerpt": _plain_text(raw, max_chars=360),
                "published_at": int(st.story_date.timestamp()) if st.story_date else None,
            }
        )
    return stories, target_folder, folder_title


def _deterministic_folder_answer(question, folder_title, days, stories):
    if not stories:
        return (
            "<p>No stories arrived in <strong>%s</strong> over the past %d days.</p>"
            % (html_mod.escape(folder_title), days),
            "No stories arrived in %s over the past %d days." % (folder_title, days),
            [],
        )
    q_terms = {
        t
        for t in re.findall(r"[a-z0-9]{3,}", question.lower())
        if t
        not in {"what", "happened", "with", "about", "this", "week", "from", "have", "been", "were", "that"}
    }
    scored = []
    for st in stories:
        hay = (st["title"] + " " + st["excerpt"] + " " + st["feed_title"]).lower()
        hits = sum(1 for t in q_terms if t in hay)
        scored.append((hits, st))
    scored.sort(key=lambda item: (item[0], item[1]["published_at"] or 0), reverse=True)
    top = [s for _, s in scored[:5]]

    html_items = []
    text_lines = ["Summary for %s (past %d days):" % (folder_title, days)]
    citations = []
    for st in top:
        html_items.append(
            "<li><strong>%s</strong> (%s): %s</li>"
            % (
                html_mod.escape(st["title"]),
                html_mod.escape(st["feed_title"]),
                html_mod.escape(st["excerpt"][:180]),
            )
        )
        text_lines.append("- %s (%s): %s" % (st["title"], st["feed_title"], st["excerpt"][:180]))
        citations.append(
            {
                "story_hash": st["story_hash"],
                "feed_id": st["feed_id"],
                "title": st["title"],
                "feed_title": st["feed_title"],
                "permalink": _safe_http_url(st["permalink"]),
                "published_at": st["published_at"],
            }
        )
    answer_html = "<p>Based on %d recent stories in <strong>%s</strong>:</p><ul>%s</ul>" % (
        len(stories),
        html_mod.escape(folder_title),
        "".join(html_items),
    )
    return answer_html, "\n".join(text_lines), citations


def serialize_ask_history(row, tree=None):
    folder_title = None
    if row.team_folder_id and tree and row.team_folder_id in tree.folders:
        path = tree.path(row.team_folder_id)
        folder_title = path[-1] if path else None
    return {
        "id": row.pk,
        "folder_id": row.team_folder_id,
        "folder_title": folder_title or row.team.name,
        "question": row.question,
        "days": int(row.days or 7),
        "answer_html": row.answer_html,
        "answer_text": row.answer_text,
        "citations": row.citations or [],
        "story_count": int(row.story_count or 0),
        "model": row.model or "",
        "used_byok": bool(row.used_byok),
        "asked_by": row.asked_by.username if row.asked_by else None,
        "created_at": int(row.created_date.timestamp()) if row.created_date else None,
    }


def ask_team_folder(member, question, folder_id=None, days=7):
    """Answer a natural-language question grounded in recent stories from a team folder (or all visible folders)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    q_clean = " ".join((question or "").split())
    if not q_clean or len(q_clean) > MAX_QUESTION_CHARS:
        return None, "invalid_question"
    try:
        days_int = max(1, min(30, int(days or 7)))
    except (TypeError, ValueError):
        days_int = 7

    stories, target_folder, folder_title_or_err = _collect_folder_stories(
        member, folder_id=folder_id, days=days_int
    )
    if stories is None:
        return None, folder_title_or_err
    folder_title = folder_title_or_err

    used_byok = False
    model_used = "fallback"
    citations = []
    answer_html = ""
    answer_text = ""

    if stories:
        context_lines = "\n".join(
            "[%d] (%s) %s — %s" % (s["index"], s["feed_title"], s["title"], s["excerpt"][:240])
            for s in stories
        )
        messages = [
            {
                "role": "system",
                "content": (
                    "You answer questions for a team using ONLY the numbered team stories provided. "
                    "Cite supporting stories inline as [1], [2], etc. Keep the answer crisp and factual."
                ),
            },
            {
                "role": "user",
                "content": "Folder: %s (last %d days)\nQuestion: %s\n\nStories:\n%s"
                % (folder_title, days_int, q_clean, context_lines),
            },
        ]
        try:
            llm_text, llm_model, used_byok = ai_keys.call_team_llm(
                member.team, messages, max_tokens=700, feature="team_ask", actor_id=member.user_id
            )
        except ai_keys.TeamAIQuotaExceeded:
            return None, "ai_quota_exceeded"
        if llm_text:
            answer_text = llm_text
            model_used = llm_model
            cited_indices = {int(m) for m in re.findall(r"\[(\d+)\]", llm_text)}
            by_idx = {s["index"]: s for s in stories}
            chosen = [by_idx[i] for i in sorted(cited_indices) if i in by_idx] or stories[:5]
            citations = [
                {
                    "story_hash": s["story_hash"],
                    "feed_id": s["feed_id"],
                    "title": s["title"],
                    "feed_title": s["feed_title"],
                    "permalink": _safe_http_url(s["permalink"]),
                    "published_at": s["published_at"],
                }
                for s in chosen[:8]
            ]
            paras = [p.strip() for p in llm_text.split("\n\n") if p.strip()]
            raw_html_paras = []
            for p in paras:
                if re.match(r"^\s*<(?:p|ul|ol|h[2-4]|blockquote|pre)\b", p, re.IGNORECASE):
                    raw_html_paras.append(p)
                else:
                    raw_html_paras.append("<p>%s</p>" % p.replace("\n", "<br/>"))
            answer_html = sanitize_ai_html("".join(raw_html_paras))

    if not answer_html:
        answer_html, answer_text, citations = _deterministic_folder_answer(
            q_clean, folder_title, days_int, stories
        )
        answer_html = sanitize_ai_html(answer_html)

    source_feed_ids = sorted(
        {int(s["feed_id"]) for s in stories if s.get("feed_id") is not None}
        | {int(c["feed_id"]) for c in citations if c.get("feed_id") is not None}
    )

    row = TeamFolderAskHistory.objects.create(
        team=member.team,
        team_folder=target_folder,
        question=q_clean,
        days=days_int,
        answer_html=answer_html,
        answer_text=answer_text,
        citations=citations,
        source_feed_ids=source_feed_ids,
        story_count=len(stories),
        model=model_used,
        used_byok=used_byok,
        asked_by=member.user,
    )
    TeamActivity.log(
        member.team,
        member.user,
        "team_folder_asked",
        ask_id=row.pk,
        folder_id=target_folder.pk if target_folder else None,
        folder_title=folder_title,
        question=q_clean[:120],
    )
    return serialize_ask_history(row, tree=TeamFolderTree(member.team)), None


def list_folder_ask_history(member, folder_id=None, limit=25):
    """List recent shared Q&A entries strictly filtered to team folders and feeds visible to `member`."""
    tree = TeamFolderTree(member.team)
    visible_fids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    visible_feed_ids = set(visible_team_site_ids(member.user))
    qs = (
        TeamFolderAskHistory.objects.filter(team_id=member.team_id)
        .select_related("asked_by", "team")
        .order_by("-created_date")
    )
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return []
        if fid not in visible_fids:
            return []
        qs = qs.filter(team_folder_id=fid)
    max_rows = max(1, min(100, int(limit or 25)))
    rows = []
    for r in qs[: max_rows * 4]:
        if not _can_see_ask_row(r, visible_fids, visible_feed_ids):
            continue
        rows.append(serialize_ask_history(r, tree=tree))
        if len(rows) >= max_rows:
            break
    return rows


def delete_folder_ask_history(member, ask_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    row = TeamFolderAskHistory.objects.filter(team_id=member.team_id, pk=ask_id).first()
    if not row:
        return "not_found"
    tree = TeamFolderTree(member.team)
    visible_fids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    visible_feed_ids = set(visible_team_site_ids(member.user))
    if not _can_see_ask_row(row, visible_fids, visible_feed_ids):
        return "not_found"
    row.delete()
    return None


def serialize_translation(tr):
    return {
        "id": tr.pk,
        "story_hash": tr.story_hash,
        "feed_id": tr.feed_id,
        "target_language": tr.target_language,
        "target_language_name": SUPPORTED_LANGUAGE_MAP.get(tr.target_language, tr.target_language),
        "source_language": tr.source_language,
        "translated_title": tr.translated_title,
        "translated_html": tr.translated_html,
        "model": tr.model,
        "used_byok": bool(tr.used_byok),
        "translated_by": tr.translated_by.username if tr.translated_by else None,
        "created_at": int(tr.created_date.timestamp()) if tr.created_date else None,
    }


def translate_team_story(member, story_hash, target_language, feed_id=None, force=False):
    """Translate a team story into `target_language` and cache per `(team, story_hash, target_language)`
    so teammates reuse cached translations without re-invoking the LLM."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, False, "team_inactive"
    lang = (target_language or "").strip()
    if lang not in SUPPORTED_LANGUAGE_MAP:
        return None, False, "invalid_language"
    sh = (story_hash or "").strip()[:64]
    if not sh:
        return None, False, "not_found"

    story = MStory.objects(story_hash=sh).first()
    authoritative_feed_id = None
    if story and story.story_feed_id is not None:
        try:
            authoritative_feed_id = int(story.story_feed_id)
        except (TypeError, ValueError):
            authoritative_feed_id = None
    elif ":" in sh and sh.split(":", 1)[0].isdigit():
        authoritative_feed_id = int(sh.split(":", 1)[0])

    if authoritative_feed_id is None:
        return None, False, "not_found"

    if feed_id not in (None, ""):
        try:
            supplied_feed_id = int(feed_id)
        except (TypeError, ValueError):
            return None, False, "not_found"
        if supplied_feed_id != authoritative_feed_id:
            return None, False, "not_found"

    feed_id = authoritative_feed_id

    visible_feeds = set(visible_team_site_ids(member.user))
    if feed_id not in visible_feeds:
        return None, False, "not_found"

    if not force:
        cached = (
            TeamStoryTranslation.objects.select_related("translated_by")
            .filter(team_id=member.team_id, story_hash=sh, feed_id=feed_id, target_language=lang)
            .first()
        )
        if cached:
            return serialize_translation(cached), True, None

    if not story:
        return None, False, "not_found"

    orig_title = html_mod.unescape(story.story_title or "").strip()
    raw_html = getattr(story, "story_content_str", "") or getattr(story, "story_content", "") or ""
    plain_body = _plain_text(raw_html, max_chars=8000)
    lang_name = SUPPORTED_LANGUAGE_MAP[lang]

    messages = [
        {
            "role": "system",
            "content": (
                "Translate the story title and body into %s. Return ONLY valid JSON with keys "
                '"title" (string), "body_html" (clean HTML paragraphs <p>...</p>), and "source_language" (2-letter code).'
                % lang_name
            ),
        },
        {"role": "user", "content": "Title: %s\n\nBody:\n%s" % (orig_title, plain_body)},
    ]
    try:
        llm_text, llm_model, used_byok = ai_keys.call_team_llm(
            member.team,
            messages,
            max_tokens=1600,
            feature="team_translate",
            actor_id=member.user_id,
            story_hash=sh,
        )
    except ai_keys.TeamAIQuotaExceeded:
        return None, False, "ai_quota_exceeded"

    translated_title = ""
    translated_html = ""
    source_lang = ""
    model_used = llm_model or "fallback"

    if llm_text:
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", llm_text.strip())
        try:
            parsed = stdlib_json.loads(cleaned)
            if isinstance(parsed, dict):
                translated_title = str(parsed.get("title") or "").strip()[:500] or orig_title
                translated_html = sanitize_ai_html(str(parsed.get("body_html") or "").strip())
                source_lang = str(parsed.get("source_language") or "").strip()[:32]
        except Exception:
            translated_title = orig_title
            translated_html = sanitize_ai_html("<p>%s</p>" % llm_text)

    if not llm_text or not translated_html:
        fallback_title = "[%s] %s" % (lang_name, orig_title)
        fallback_html = "<p>[%s translation unavailable without configured AI key] %s</p>" % (
            html_mod.escape(lang_name),
            html_mod.escape(plain_body[:1200]),
        )
        return (
            {
                "id": None,
                "story_hash": sh,
                "feed_id": feed_id,
                "target_language": lang,
                "target_language_name": lang_name,
                "source_language": source_lang,
                "translated_title": fallback_title[:500],
                "translated_html": fallback_html,
                "model": "fallback",
                "used_byok": bool(used_byok),
                "translated_by": member.user.username if member.user else None,
                "created_at": int(datetime.datetime.now().timestamp()),
                "fallback": True,
            },
            False,
            None,
        )

    tr, _ = TeamStoryTranslation.objects.update_or_create(
        team=member.team,
        story_hash=sh,
        target_language=lang,
        defaults={
            "feed_id": feed_id,
            "source_language": source_lang,
            "translated_title": translated_title[:500],
            "translated_html": translated_html,
            "model": model_used,
            "used_byok": used_byok,
            "translated_by": member.user,
            "created_date": datetime.datetime.now(),
        },
    )
    TeamActivity.log(
        member.team,
        member.user,
        "story_translated",
        story_hash=sh,
        story_title=orig_title[:120],
        target_language=lang,
        target_language_name=lang_name,
    )
    return serialize_translation(tr), False, None


def list_story_translations(member, story_hash):
    sh = (story_hash or "").strip()[:64]
    if not sh:
        return []
    visible_feeds = set(visible_team_site_ids(member.user))
    rows = (
        TeamStoryTranslation.objects.filter(team_id=member.team_id, story_hash=sh, feed_id__in=visible_feeds)
        .select_related("translated_by")
        .order_by("target_language")
    )
    return [serialize_translation(r) for r in rows]
