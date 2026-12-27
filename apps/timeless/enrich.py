"""apps/timeless/enrich.py: Claude Haiku tagging (Batch API + direct) and OpenAI embeddings.

Reads every fetched essay's title and opening/closing excerpts to assign:
  - One canonical top-level theme (from apps/timeless/taxonomy.py:THEMES)
  - 2–4 specific subtopics
  - 1–3 style/format tags (Deep Dive, Personal Essay, Firsthand, Contrarian, Craft, ...)
  - Evergreen / timelessness score (0.0–1.0) so ephemeral news is filtered out
  - Junk / boilerplate score (0.0–1.0)
  - 1-sentence hook (metadata teaser; article body text is never modified)

Generates OpenAI text-embedding-3-small vectors projected to both:
  - 256-d normalized vector for Elasticsearch dense_vector semantic search
  - 64-d int8 base64 taste vector `taste_z` for <1ms flow-v1 adaptive ranking
"""

import datetime
import json
import re
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed

import anthropic
import redis
from django.conf import settings
from mongoengine.queryset.visitor import Q
from openai import OpenAI

from apps.search.projection_matrix import project_vector
from apps.timeless.models import MTimelessBatchJob, MTimelessStory, strip_html_text
from apps.timeless.ranker import project_embedding_to_z
from apps.timeless.taxonomy import STYLE_TAGS, THEME_SLUGS, THEMES, normalize_style_tags, normalize_theme
from utils import log as logging
from utils.llm_costs import LLMCostTracker
from utils.llm_models import ANTHROPIC_MODEL

EMBEDDING_MODEL = "text-embedding-3-small"
FEATURE_TAG = "timeless_tagging"
FEATURE_EMBED = "timeless_embeddings"
LABEL_EMBED_CACHE_PREFIX = "timeless:label_z:"
LABEL_EMBED_CACHE_TTL = 60 * 60 * 24 * 30  # 30 days

_THEME_GUIDE = "\n".join(f"    - {t['slug']}: {t['name']} ({t['description']})" for t in THEMES)

TAGGING_SYSTEM_PROMPT = (
    "You classify essays and blog posts for NewsBlur's Timeless Reads archive.\n"
    "Return ONLY valid JSON with these exact keys:\n"
    "  theme: one slug from [" + ", ".join(THEME_SLUGS) + "] choosing the best fit:\n" + _THEME_GUIDE + "\n"
    "  subtopics: array of 2 to 4 concise Title Case topic labels (1-3 words each)\n"
    "  style_tags: array of 1 to 3 tags chosen ONLY from [" + ", ".join(STYLE_TAGS) + "]\n"
    "  evergreen_score: float 0.0-1.0 (1.0 = timeless essay still worth reading in 5+ years; "
    "0.1 = ephemeral breaking news, product changelog, link dump, or dated event notice)\n"
    "  junk_score: float 0.0-1.0 (1.0 = paywall stub, login wall, cookie notice, or broken scrape; "
    "0.0 = clean complete essay)\n"
    "  hook: one crisp sentence (max 150 chars) explaining what the essay explores, without hype.\n"
    "  published_date: original publication date as 'YYYY-MM-DD', 'YYYY-MM', or 'YYYY' if clear from the "
    "URL/excerpt or well-known essay history, otherwise null (never invent a fetch or copyright date).\n"
    "Never rewrite the article. Output raw JSON only, no markdown fences."
)


def build_tagging_user_prompt(story):
    """Build compact prompt with title, domain, reading time, opening (~2400 chars), and ending (~600 chars)."""
    plain = strip_html_text(story.story_content)
    if len(plain) > 3200:
        excerpt = plain[:2400].strip() + "\n[...]\n" + plain[-600:].strip()
    else:
        excerpt = plain
    hints = ", ".join(story.subtopics or [])
    lines = [
        f"URL: {story.story_permalink}",
        f"Title: {story.story_title}",
        f"Site: {story.site_name or story.site_domain} ({story.site_domain})",
        f"Author: {story.story_author_name or 'Unknown'}",
        f"Reading time: {story.reading_minutes} min ({story.word_count} words)",
    ]
    if hints:
        lines.append(f"Initial subject hint: {hints}")
    lines.append("")
    lines.append("Excerpt:")
    lines.append(excerpt)
    return "\n".join(lines)


def parse_tagging_json(raw_text):
    """Extract JSON dict from a Claude Haiku tagging reply."""
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                obj = json.loads(cleaned[start : end + 1])
                return obj if isinstance(obj, dict) else None
            except ValueError:
                return None
    return None


def apply_tagging_result(story, parsed):
    """Apply validated Haiku classification JSON onto an MTimelessStory and save."""
    if not parsed or not isinstance(parsed, dict):
        return False

    theme = normalize_theme(parsed.get("theme"))
    if theme:
        story.theme = theme

    raw_subs = parsed.get("subtopics")
    if isinstance(raw_subs, list):
        clean_subs = []
        seen = set()
        for s in raw_subs:
            val = strip_html_text(str(s or "")).strip()[:60]
            if val and val.lower() not in seen:
                seen.add(val.lower())
                clean_subs.append(val)
        if clean_subs:
            story.subtopics = clean_subs[:4]

    raw_styles = parsed.get("style_tags")
    if isinstance(raw_styles, list):
        story.style_tags = normalize_style_tags(raw_styles)[:3]

    if parsed.get("evergreen_score") is not None:
        try:
            story.evergreen_score = max(0.0, min(1.0, float(parsed["evergreen_score"])))
        except (TypeError, ValueError):
            pass

    if parsed.get("junk_score") is not None:
        try:
            story.junk_score = max(0.0, min(1.0, float(parsed["junk_score"])))
        except (TypeError, ValueError):
            pass

    hook = strip_html_text(str(parsed.get("hook") or "")).strip()
    if hook:
        story.hook = hook[:200]

    # Only fill story_date from Haiku when current story_date looks like an ingestion/crawl fallback
    raw_pub_date = parsed.get("published_date")
    if raw_pub_date:
        from apps.timeless.dates import parse_date_string

        dt, _ = parse_date_string(str(raw_pub_date), allow_year_only=True)
        if dt:
            looks_like_crawl_date = story.story_date is None or (
                story.created_at is not None
                and abs((story.story_date - story.created_at).total_seconds()) < 86400 * 3
            )
            if looks_like_crawl_date and (
                story.created_at is None or dt < story.created_at - datetime.timedelta(days=2)
            ):
                story.story_date = dt

    story.tagged_at = datetime.datetime.utcnow()
    story.tagging_batch_id = None
    story.tagging_claimed_at = None
    story.sync_derived_fields()
    story.save()
    return True


def _anthropic_client():
    api_key = getattr(settings, "ANTHROPIC_API_KEY", None)
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not configured")
    return anthropic.Anthropic(api_key=api_key)


def _openai_client(timeout=None, max_retries=None):
    api_key = getattr(settings, "OPENAI_API_KEY", None)
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is not configured")
    kwargs = {"api_key": api_key}
    if timeout is not None:
        kwargs["timeout"] = timeout
    if max_retries is not None:
        kwargs["max_retries"] = max_retries
    return OpenAI(**kwargs)


BATCH_CLAIM_STALE_HOURS = 36


def submit_haiku_batch(limit=1000, model=None, client=None):
    """Submit untagged fetched stories to the Anthropic Message Batches API (50% cost discount)."""
    model = model or ANTHROPIC_MODEL
    now = datetime.datetime.utcnow()
    stale_before = now - datetime.timedelta(hours=BATCH_CLAIM_STALE_HOURS)
    claim_token = f"claim:{uuid.uuid4().hex}"

    # Exclude stories already tracked by submitted/in-progress batches and atomically claim
    # each story before issuing the paid Anthropic request so overlapping or repeated calls
    # never double-submit the same essays.
    in_flight_hashes = set()
    for active_job in MTimelessBatchJob.objects(status__in=["submitted", "in_progress"]).only("story_hashes"):
        in_flight_hashes.update(active_job.story_hashes or [])

    claim_filter = Q(tagging_batch_id=None) | Q(tagging_claimed_at__lt=stale_before)
    # Project only story_hash during candidate scanning so in-flight hashes or contention
    # never load full compressed article bodies for skipped stories.
    candidate_hashes = [
        cand.story_hash
        for cand in MTimelessStory.objects(fetch_status="fetched", tagged_at=None)
        .filter(claim_filter)
        .only("story_hash")
        .order_by("-saves_count")
        .limit(max(limit * 2, limit + len(in_flight_hashes)))
    ]
    claimed_hashes = []
    for candidate_hash in candidate_hashes:
        if len(claimed_hashes) >= limit:
            break
        if candidate_hash in in_flight_hashes:
            continue
        claimed = (
            MTimelessStory.objects(story_hash=candidate_hash, fetch_status="fetched", tagged_at=None)
            .filter(claim_filter)
            .update_one(set__tagging_batch_id=claim_token, set__tagging_claimed_at=now)
        )
        if claimed:
            claimed_hashes.append(candidate_hash)
    if not claimed_hashes:
        return None

    stories_by_hash = {s.story_hash: s for s in MTimelessStory.objects(story_hash__in=claimed_hashes)}
    stories = [stories_by_hash[h] for h in claimed_hashes if h in stories_by_hash]
    if not stories:
        return None

    requests_payload = []
    story_hashes = []
    for story in stories:
        # Anthropic Batch custom_id must match ^[a-zA-Z0-9_-]{1,64}$
        custom_id = story.story_hash.replace(":", "_")
        story_hashes.append(story.story_hash)
        requests_payload.append(
            {
                "custom_id": custom_id,
                "params": {
                    "model": model,
                    "max_tokens": 1024,
                    "system": TAGGING_SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": build_tagging_user_prompt(story)}],
                },
            }
        )

    try:
        client = client or _anthropic_client()
        batch = client.messages.batches.create(requests=requests_payload)
    except Exception:
        MTimelessStory.objects(story_hash__in=story_hashes, tagging_batch_id=claim_token).update(
            unset__tagging_batch_id=1, unset__tagging_claimed_at=1
        )
        raise

    job = MTimelessBatchJob(
        batch_id=batch.id,
        model=model,
        story_hashes=story_hashes,
        status="submitted",
    )
    job.save()
    MTimelessStory.objects(story_hash__in=story_hashes, tagging_batch_id=claim_token).update(
        set__tagging_batch_id=batch.id
    )
    logging.debug(f" ---> Timeless Haiku batch {batch.id} submitted with {len(stories)} stories ({model})")
    return job


def poll_haiku_batches(client=None):
    """Check in-flight Anthropic batch jobs and apply completed results into MongoDB."""
    jobs = list(MTimelessBatchJob.objects(status__in=["submitted", "in_progress"]))
    if not jobs:
        return {"checked": 0, "processed": 0, "failed": 0}

    client = client or _anthropic_client()
    total_processed = 0
    total_failed = 0

    for job in jobs:
        remote = client.messages.batches.retrieve(job.batch_id)
        status = getattr(remote, "processing_status", "in_progress")
        if status != "ended":
            job.status = "in_progress"
            job.save()
            continue

        hash_by_custom_id = {h.replace(":", "_"): h for h in (job.story_hashes or [])}
        stories_by_hash = {
            s.story_hash: s for s in MTimelessStory.objects(story_hash__in=list(job.story_hashes or []))
        }
        processed = 0
        failed = 0
        input_tokens = 0
        output_tokens = 0

        for entry in client.messages.batches.results(job.batch_id):
            story_hash = hash_by_custom_id.get(entry.custom_id)
            story = stories_by_hash.get(story_hash)
            result = getattr(entry, "result", None)
            if not story or not result or getattr(result, "type", None) != "succeeded":
                failed += 1
                continue
            message = result.message
            usage = getattr(message, "usage", None)
            if usage:
                input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
                output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
            text_parts = [
                block.text
                for block in (getattr(message, "content", None) or [])
                if getattr(block, "text", None)
            ]
            parsed = parse_tagging_json("\n".join(text_parts))
            if apply_tagging_result(story, parsed):
                _reconcile_story_search_index(story)
                processed += 1
            else:
                failed += 1

        job.status = "ended"
        job.processed_count = processed
        job.failed_count = failed
        job.input_tokens = input_tokens
        job.output_tokens = output_tokens
        job.completed_at = datetime.datetime.utcnow()
        job.save()

        # Release claims on any failed or omitted entries so a later batch can retry them.
        MTimelessStory.objects(
            story_hash__in=list(job.story_hashes or []), tagging_batch_id=job.batch_id
        ).update(unset__tagging_batch_id=1, unset__tagging_claimed_at=1)

        if input_tokens or output_tokens:
            LLMCostTracker.record_usage(
                provider="anthropic",
                model=job.model,
                feature=FEATURE_TAG,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                metadata={"batch_id": job.batch_id, "stories": processed},
            )

        total_processed += processed
        total_failed += failed

    logging.debug(
        f" ---> Timeless Haiku batch poll: checked={len(jobs)}, processed={total_processed}, failed={total_failed}"
    )
    return {"checked": len(jobs), "processed": total_processed, "failed": total_failed}


def _reconcile_story_search_index(story):
    """Keep Elasticsearch aligned after direct tagging changes theme/tags or deactivates an indexed story."""
    from apps.timeless.search import SearchTimelessStory

    if not story.is_active:
        if story.indexed_at:
            try:
                if SearchTimelessStory.delete_story(story.story_hash):
                    story.indexed_at = None
                    story.save()
            except Exception as exc:
                logging.debug(f" ***> ~FRTimeless direct tag ES delete failed for {story.story_hash}: {exc}")
        return

    if story.indexed_at:
        try:
            if SearchTimelessStory.index_story(story):
                story.indexed_at = datetime.datetime.utcnow()
                story.save()
            else:
                story.indexed_at = None
                story.save()
        except Exception as exc:
            logging.debug(f" ***> ~FRTimeless direct tag ES reindex failed for {story.story_hash}: {exc}")
            story.indexed_at = None
            story.save()


def tag_stories_direct(limit=50, model=None, client=None, workers=10):
    """Tag fetched stories with Claude Haiku (concurrently when workers > 1 and no mock client)."""
    model = model or ANTHROPIC_MODEL
    stories = list(
        MTimelessStory.objects(fetch_status="fetched", tagged_at=None).order_by("-saves_count").limit(limit)
    )
    if not stories:
        return {"processed": 0, "failed": 0}

    shared_client = client
    processed = 0
    failed = 0
    total_in = 0
    total_out = 0

    def _tag_one(story):
        c = shared_client or _anthropic_client()
        message = c.messages.create(
            model=model,
            max_tokens=1024,
            system=TAGGING_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_tagging_user_prompt(story)}],
        )
        usage = getattr(message, "usage", None)
        in_tok = int(getattr(usage, "input_tokens", 0) or 0) if usage else 0
        out_tok = int(getattr(usage, "output_tokens", 0) or 0) if usage else 0
        text_parts = [
            block.text for block in (getattr(message, "content", None) or []) if getattr(block, "text", None)
        ]
        parsed = parse_tagging_json("\n".join(text_parts))
        ok = apply_tagging_result(story, parsed)
        if ok:
            _reconcile_story_search_index(story)
        return ok, in_tok, out_tok

    max_workers = 1 if shared_client is not None else max(1, min(int(workers or 1), len(stories), 16))
    if max_workers == 1:
        for story in stories:
            try:
                ok, in_tok, out_tok = _tag_one(story)
                total_in += in_tok
                total_out += out_tok
                if ok:
                    processed += 1
                else:
                    failed += 1
            except Exception as e:
                logging.debug(f" ***> ~FRTimeless direct Haiku tagging failed for {story.story_hash}: {e}")
                failed += 1
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(_tag_one, story): story for story in stories}
            for fut in as_completed(futures):
                story = futures[fut]
                try:
                    ok, in_tok, out_tok = fut.result()
                    total_in += in_tok
                    total_out += out_tok
                    if ok:
                        processed += 1
                    else:
                        failed += 1
                except Exception as e:
                    logging.debug(
                        f" ***> ~FRTimeless direct Haiku tagging failed for {story.story_hash}: {e}"
                    )
                    failed += 1

    if processed:
        MTimelessStory.invalidate_theme_counts_cache()

    if total_in or total_out:
        LLMCostTracker.record_usage(
            provider="anthropic",
            model=model,
            feature=FEATURE_TAG,
            input_tokens=total_in,
            output_tokens=total_out,
            metadata={"mode": "direct", "stories": processed},
        )

    return {"processed": processed, "failed": failed}


def build_embedding_text(story):
    """Compose rich text representation for text-embedding-3-small (~400 tokens)."""
    plain = strip_html_text(story.story_content)[:1800]
    parts = [story.story_title or ""]
    if story.hook:
        parts.append(story.hook)
    if story.subtopics:
        parts.append("Topics: " + ", ".join(story.subtopics))
    if story.style_tags:
        parts.append("Style: " + ", ".join(story.style_tags))
    if plain:
        parts.append(plain)
    return "\n".join(p for p in parts if p)[:2800]


def embed_stories(limit=500, batch_size=100, client=None):
    """Generate 256-d ES vectors and 64-d int8 taste_z vectors via OpenAI text-embedding-3-small."""
    stories = list(
        MTimelessStory.objects(fetch_status="fetched", embedded_at=None).order_by("-saves_count").limit(limit)
    )
    if not stories:
        return {"embedded": 0}

    client = client or _openai_client()
    embedded = 0
    total_tokens = 0

    for idx in range(0, len(stories), batch_size):
        chunk = stories[idx : idx + batch_size]
        texts = [build_embedding_text(s) for s in chunk]
        resp = client.embeddings.create(model=EMBEDDING_MODEL, input=texts)
        usage = getattr(resp, "usage", None)
        if usage:
            total_tokens += int(getattr(usage, "total_tokens", 0) or 0)

        now = datetime.datetime.utcnow()
        for story, item in zip(chunk, resp.data):
            vec_1536 = item.embedding
            vec_256 = project_vector(vec_1536).tolist()
            story.content_vector = [round(float(v), 6) for v in vec_256]
            story.taste_z = project_embedding_to_z(vec_1536)
            story.embedded_at = now
            # apps/timeless/enrich.py: Clear indexed_at only on active stories so delayed
            # embeddings trigger ES re-indexing without erasing pending deletions on inactive docs.
            if story.is_active:
                story.indexed_at = None
            story.save()
            embedded += 1

    if total_tokens:
        LLMCostTracker.record_usage(
            provider="openai",
            model=EMBEDDING_MODEL,
            feature=FEATURE_EMBED,
            input_tokens=total_tokens,
            output_tokens=0,
            metadata={"stories": embedded},
        )

    logging.debug(f" ---> Timeless embeddings generated for {embedded} stories ({total_tokens} tokens)")
    return {"embedded": embedded, "tokens": total_tokens}


def embed_query_text(text, client=None):
    """Embed a user search query or custom interest string into (vec_256, taste_z_64)."""
    cleaned = str(text or "").strip()
    if not cleaned:
        return None, ""

    cache_key = f"{LABEL_EMBED_CACHE_PREFIX}v1:{cleaned.lower()}"
    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    cached = r.get(cache_key)
    if cached:
        try:
            payload = json.loads(cached.decode("utf-8") if isinstance(cached, bytes) else cached)
            return payload.get("v256"), payload.get("z", "")
        except ValueError:
            pass

    try:
        # apps/timeless/enrich.py: Tight timeout and zero retries on the synchronous web request path
        # so an OpenAI stall cannot tie up gunicorn workers.
        client = client or _openai_client(timeout=5, max_retries=0)
        resp = client.embeddings.create(model=EMBEDDING_MODEL, input=[cleaned[:500]])
        vec_1536 = resp.data[0].embedding
        vec_256 = [round(float(v), 6) for v in project_vector(vec_1536).tolist()]
        taste_z = project_embedding_to_z(vec_1536)
        r.setex(cache_key, LABEL_EMBED_CACHE_TTL, json.dumps({"v256": vec_256, "z": taste_z}))
        return vec_256, taste_z
    except Exception as e:
        logging.debug(f" ***> ~FRTimeless query embedding failed for '{cleaned}': {e}")
        return None, ""


def embed_label_to_z(label, client=None):
    """Return cached 64-d base64 taste_z for a theme, subtopic, or custom interest label."""
    _, taste_z = embed_query_text(label, client=client)
    return taste_z
