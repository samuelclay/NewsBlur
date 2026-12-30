import html as html_mod
import re
import time
import zlib

from django.conf import settings
from django.utils.encoding import smart_str

from apps.rss_feeds.models import Feed, MStory
from utils import log as logging
from utils.llm_costs import LLMCostTracker
from utils.story_functions import create_imageproxy_signed_url

# summary.py: A briefing is generated once a day per user, so a single dropped
# connection or 5xx from the LLM costs that user the whole day's briefing. Retry
# transient failures a couple of times before giving up. Backoff is linear, so the
# three attempts add at most 4 + 8 = 12 seconds inside the celery task.
BRIEFING_RETRY_ATTEMPTS = 3
BRIEFING_RETRY_BACKOFF_SECONDS = 4


def is_transient_llm_error(error):
    """
    Is this LLM error worth retrying?

    Connection drops and timeouts carry no status code and are always transient.
    Status errors are only retried for 5xx (including Anthropic's 529 overloaded),
    since a 4xx means a bad key, a bad request, or a rate limit that a retry seconds
    later won't fix. apps/briefing/summary.py
    """
    status_code = getattr(error, "status_code", None)
    if status_code is None:
        # summary.py: google-genai reports the HTTP status as `code` instead
        status_code = getattr(error, "code", None)
    if not isinstance(status_code, int):
        return True

    return status_code >= 500


def _generate_with_retries(provider, messages, model_id, max_tokens, thinking_config, user_id):
    """Generate the summary, retrying transient LLM failures so a momentary outage doesn't cost
    the user their briefing for the day. The final failure is raised. apps/briefing/summary.py"""
    from apps.ask_ai.providers import LLM_EXCEPTIONS

    for attempt in range(BRIEFING_RETRY_ATTEMPTS):
        try:
            return provider.generate(
                messages,
                model_id,
                max_tokens=max_tokens,
                thinking_config=thinking_config,
            )
        except LLM_EXCEPTIONS as e:
            last_attempt = attempt == BRIEFING_RETRY_ATTEMPTS - 1
            if last_attempt or not is_transient_llm_error(e):
                raise
            backoff = BRIEFING_RETRY_BACKOFF_SECONDS * (attempt + 1)
            logging.debug(
                " ---> Briefing summary retrying for user %s in %ss (attempt %s of %s): %s"
                % (user_id, backoff, attempt + 1, BRIEFING_RETRY_ATTEMPTS, str(e))
            )
            time.sleep(backoff)


def normalize_section_key(key):
    """
    Normalize a section key to match VALID_SECTION_KEYS.

    1. Lowercase and strip whitespace
    2. Replace hyphens with underscores
    3. Collapse multiple underscores to single
    4. Fuzzy match to closest valid key if no exact match

    Returns normalized key if valid, None if no match found.
    """
    from apps.briefing.models import VALID_SECTION_KEYS

    if not key:
        return None

    # Basic normalization
    normalized = key.lower().strip()
    normalized = normalized.replace("-", "_")
    normalized = re.sub(r"_+", "_", normalized)  # Collapse multiple underscores
    normalized = normalized.strip("_")  # Remove leading/trailing underscores

    # Exact match after normalization
    if normalized in VALID_SECTION_KEYS:
        return normalized

    # Fuzzy match: find closest valid key by removing all separators and comparing
    key_no_sep = normalized.replace("_", "")
    for valid_key in VALID_SECTION_KEYS:
        if valid_key.replace("_", "") == key_no_sep:
            return valid_key

    # No match found - reject this key
    return None


LENGTH_INSTRUCTIONS = {
    "short": (
        "Include ALL sections listed above that have relevant stories, but keep each story to a single "
        "sentence or headline. Under 300 words total."
    ),
    "medium": (
        "Include ALL sections listed above that have relevant stories. "
        "Keep each story to 1-2 sentences. Under 600 words total."
    ),
    "detailed": (
        "Include ALL sections listed above that have relevant stories. "
        "Write 2-3 sentences of analysis per story. Explain connections between stories where relevant. "
        "Up to 1000 words."
    ),
}

STYLE_INSTRUCTIONS = {
    "editorial": (
        "Within each section, briefly explain WHY these stories matter to the reader — not just what "
        "they are about. Focus on what makes each story worth reading. "
        "Write in a narrative editorial style with flowing prose that connects stories thematically. "
        "IMPORTANT: Weave each story link naturally into a sentence — never start a paragraph with the "
        "story link. Lead with your editorial commentary, then reference the story title mid-sentence or "
        "at the end. "
        "Wrap each story paragraph in a <p> tag. Do NOT use <ul> or <li> tags."
    ),
    "bullets": (
        "Within each section, briefly explain WHY these stories matter to the reader — not just what "
        "they are about. Focus on what makes each story worth reading. "
        "Write each story as a concise one-sentence summary. Group by the section headers below. "
        "Wrap each story in its own <p> tag. Do NOT use <ul> or <li> tags."
    ),
    "headlines": (
        "List each story as ONLY the headline — absolutely no commentary, no explanatory sentences, "
        "no dashes followed by descriptions, just the linked story title and nothing else. "
        "Group by the section headers below. "
        "Wrap each story in its own <p> tag. Do NOT use <ul> or <li> tags."
    ),
}


SECTION_PROMPTS = {
    "top_stories": '"Top stories" — CATEGORY: top_stories. The most important stories from the reader\'s feeds.',
    "infrequent": (
        '"From infrequent sites" — CATEGORY: infrequent. '
        "Stories from feeds that publish rarely. "
        "Do NOT mention how rarely the site posts or that it's infrequent — just describe the story normally."
    ),
    "long_read": '"Long reads for later" — CATEGORY: long_read. Longer articles worth setting time aside for. Use the WORD_COUNT field to judge which stories qualify as long reads relative to other stories.',
    "classifier_match": (
        '"Based on your interests" — CATEGORY: classifier_match. '
        "Stories matching topics, authors, or feeds the reader has trained as interesting. "
        "After each story link, include ALL matching classifiers from the MATCHES field as pills. "
        "For each match in MATCHES, output this exact HTML: "
        '<span class="NB-classifier NB-classifier-TYPE NB-classifier-like NB-briefing-classifier">'
        '<div class="NB-classifier-icon-like"></div>'
        "<label><b>TYPE_TITLE: </b><span>VALUE</span></label>"
        "</span> "
        "where TYPE is the prefix before the colon (feed, author, tag, or title), "
        "TYPE_TITLE is the ALL CAPS version (SITE for feed, AUTHOR, TAG, or TITLE), "
        "and VALUE is the text after the colon. Include all matches, not just the first one."
    ),
    "follow_up": '"Follow-ups" — CATEGORY: follow_up. New posts from feeds where the reader recently read other stories.',
    "widely_covered": (
        '"Widely covered" — CATEGORY: widely_covered. '
        "Stories covered by multiple feeds and sources. "
        "Check the CLUSTER annotation for pre-identified groupings. "
        "Write a brief editorial description of each story's significance. "
        "Do NOT list individual sources or feed names — source links will be added automatically."
    ),
    # summary.py: Global sections — stories from site-wide curated rivers, not the
    # reader's own subscriptions. Selected in scoring.py:select_global_section_stories.
    "widely_read": (
        '"Widely Read on NewsBlur" — CATEGORY: widely_read. '
        "Stories the wider NewsBlur community is spending real reading time with right now. "
        "These come from across all of NewsBlur, not the reader's subscriptions. "
        "Do not confuse with widely_covered — only include stories whose CATEGORY is widely_read."
    ),
    "long_reads": (
        '"Long Reads on NewsBlur" — CATEGORY: long_reads. '
        "In-depth articles that NewsBlur readers across the site gave sustained attention to. "
        "These come from across all of NewsBlur, not the reader's subscriptions. "
        "Do not confuse with long_read (the reader's own long articles) — only include stories "
        "whose CATEGORY is long_reads."
    ),
    "good_reads": (
        '"Good Reads on NewsBlur" — CATEGORY: good_reads. '
        "Stories NewsBlur readers finished and then saved, shared, or trained up, often from "
        "smaller sites. These come from across all of NewsBlur, not the reader's subscriptions."
    ),
    "timeless_reads": (
        '"Timeless Reads on NewsBlur" — CATEGORY: timeless_reads. '
        "Evergreen essays and enduring long-form writing from NewsBlur's curated archive. "
        "These are timeless pieces rather than breaking news, chosen for lasting craft and ideas."
    ),
    "global_shared": (
        '"Global Shared Stories" — CATEGORY: global_shared. '
        "Stories shared by NewsBlur users across the whole site, curated hourly. "
        "These come from across all of NewsBlur, not the reader's subscriptions."
    ),
}


def _build_system_prompt(
    summary_length="medium",
    summary_style="bullets",
    sections=None,
    custom_section_prompts=None,
    section_order=None,
):
    """Build the system prompt based on user preferences for length, style, and sections."""
    from apps.briefing.models import DEFAULT_SECTION_ORDER, DEFAULT_SECTIONS

    length_instruction = LENGTH_INSTRUCTIONS.get(summary_length, LENGTH_INSTRUCTIONS["medium"])
    style_instruction = STYLE_INSTRUCTIONS.get(summary_style, STYLE_INSTRUCTIONS["bullets"])

    active_sections = sections if sections else DEFAULT_SECTIONS
    ordered_keys = section_order if section_order else DEFAULT_SECTION_ORDER
    prompts = custom_section_prompts or []

    section_lines = []
    num = 1
    seen_keys = set()
    # summary.py: Iterate in user's preferred order so the LLM generates sections in that order
    for key in ordered_keys:
        seen_keys.add(key)
        if key in SECTION_PROMPTS:
            if active_sections.get(key, False):
                section_lines.append("%d. %s" % (num, SECTION_PROMPTS[key]))
                num += 1
        elif key.startswith("custom_"):
            idx = int(key.split("_")[1]) - 1
            if 0 <= idx < len(prompts) and prompts[idx] and active_sections.get(key, False):
                section_lines.append(
                    "%d. Keyword section (KEY: %s) — The reader has a keyword section that matches stories "
                    'with these keywords: "%s". Generate a section header based on the keywords. '
                    "ONLY include stories whose CATEGORY field is set to %s." % (num, key, prompts[idx], key)
                )
                num += 1

    # summary.py: Catch any sections not in section_order (e.g. newly added custom sections)
    for key, prompt_text in SECTION_PROMPTS.items():
        if key not in seen_keys and active_sections.get(key, False):
            section_lines.append("%d. %s" % (num, prompt_text))
            num += 1
    for i, prompt in enumerate(prompts):
        custom_key = "custom_%d" % (i + 1)
        if custom_key not in seen_keys and active_sections.get(custom_key, False) and prompt:
            section_lines.append(
                "%d. Keyword section (KEY: %s) — The reader has a keyword section that matches stories "
                'with these keywords: "%s". Generate a section header based on the keywords. '
                "ONLY include stories whose CATEGORY field is set to %s."
                % (num, custom_key, prompt, custom_key)
            )
            num += 1

    sections_text = "\n".join(section_lines) if section_lines else "Include all stories in a single section."

    return """You are a personal news editor writing a daily briefing for a NewsBlur reader.
You are given stories from their RSS feeds, each annotated with a CATEGORY indicating why
it was selected for them.

Organize the briefing into sections based on these categories. Use ONLY these section headers
(as <h3 data-section="CATEGORY_KEY"> tags, where CATEGORY_KEY is the category value like
"top_stories" or "classifier_match"). You MUST include every section listed below if there
are stories that match it. Do not omit sections to save space:

%s

%s

%s

Reference each story by wrapping its title in an anchor tag like:
<a class="NB-briefing-story-link" data-story-hash="HASH">Story Title</a>

CRITICAL: Each story must appear in exactly ONE section. Never reference the same story
with an anchor tag in multiple sections.

Output valid HTML. Use <h3 data-section="CATEGORY_KEY"> for section headers.
Do not use markdown. Do not wrap in code fences. Do not add any preamble.
Your very first character must be "<". Start directly with <div class="NB-briefing-summary">.
Wrap everything in a <div class="NB-briefing-summary"> tag.""" % (
        sections_text,
        length_instruction,
        style_instruction,
    )


def generate_briefing_summary(
    user_id,
    scored_stories,
    briefing_date,
    summary_length="medium",
    summary_style="bullets",
    sections=None,
    custom_section_prompts=None,
    model=None,
    section_order=None,
):
    """
    Generate an editorial summary of the selected stories.

    Args:
        user_id: The user's ID
        scored_stories: List of dicts from scoring.py with keys:
            story_hash, score, is_read, category, content_word_count, classifier_matches
        briefing_date: The briefing date
        summary_length: "short", "medium", or "detailed"
        summary_style: "editorial", "bullets", or "headlines"

    Returns:
        HTML string of the briefing summary, or None on failure.
    """
    from apps.briefing.scoring import fetch_stories_by_hash

    story_hashes = [s["story_hash"] for s in scored_stories]
    stories_by_hash = fetch_stories_by_hash(story_hashes)

    feed_ids = set()
    for story in stories_by_hash.values():
        feed_ids.add(story.story_feed_id)
    feeds_by_id = {}
    for feed in Feed.objects.filter(pk__in=feed_ids).only("pk", "feed_title"):
        feeds_by_id[feed.pk] = feed.feed_title

    # summary.py: Remap story categories for disabled sections to "top_stories" so the
    # LLM doesn't see category annotations for sections it shouldn't create.
    from apps.briefing.models import DEFAULT_SECTIONS

    active_sections = sections if sections else DEFAULT_SECTIONS
    category_overrides = {}
    for scored in scored_stories:
        category = scored.get("category", "top_stories")
        if category.startswith("custom_") or category == "top_stories":
            continue
        if not active_sections.get(category, False):
            category_overrides[scored["story_hash"]] = "top_stories"

    story_lines = []
    for scored in scored_stories:
        story_hash = scored["story_hash"]
        story = stories_by_hash.get(story_hash)
        if not story:
            continue

        feed_title = feeds_by_id.get(story.story_feed_id, "Unknown Feed")
        content_excerpt = _get_content_excerpt(story, max_chars=300)

        line = (
            "- HASH: %s\n  TITLE: %s\n  FEED: %s\n  AUTHOR: %s\n  DATE: %s\n"
            "  CATEGORY: %s\n  READ_STATUS: %s\n  WORD_COUNT: %s\n  EXCERPT: %s"
            % (
                story_hash,
                story.story_title or "Untitled",
                feed_title,
                story.story_author_name or "Unknown",
                story.story_date.strftime("%Y-%m-%d %H:%M") if story.story_date else "Unknown",
                category_overrides.get(story_hash, scored["category"]),
                "read" if scored["is_read"] else "unread",
                scored.get("content_word_count", 0),
                content_excerpt,
            )
        )

        if scored.get("classifier_matches"):
            line += "\n  MATCHES: %s" % ", ".join(scored["classifier_matches"])

        # summary.py: Add cluster info if this story is part of a pre-computed cluster.
        # Look up cluster members from Redis and fetch feed titles from the DB,
        # not just from stories_by_hash (which only contains curated stories and
        # almost never includes cluster members from other feeds).
        from apps.clustering.models import get_cluster_for_story, get_cluster_members

        cluster_id = get_cluster_for_story(story_hash)
        if cluster_id:
            cluster_members = get_cluster_members(cluster_id)
            other_feed_ids = set()
            for member_hash in cluster_members:
                if member_hash != story_hash:
                    member_feed_id_str = member_hash.split(":")[0] if ":" in member_hash else None
                    if member_feed_id_str:
                        try:
                            other_feed_ids.add(int(member_feed_id_str))
                        except ValueError:
                            pass
            # Remove this story's own feed
            other_feed_ids.discard(story.story_feed_id)
            if other_feed_ids:
                # Fetch feed titles for cluster members not already in feeds_by_id
                missing_ids = other_feed_ids - set(feeds_by_id.keys())
                if missing_ids:
                    for f in Feed.objects.filter(pk__in=missing_ids).only("pk", "feed_title"):
                        feeds_by_id[f.pk] = f.feed_title
                other_feeds = [
                    feeds_by_id[fid] for fid in other_feed_ids if fid in feeds_by_id and feeds_by_id[fid]
                ]
                if other_feeds:
                    line += "\n  CLUSTER: Also covered by: %s" % ", ".join(other_feeds[:5])

        story_lines.append(line)

    if not story_lines:
        return None

    user_prompt = "Today's date: %s\n\nStories ranked by importance:\n\n%s" % (
        briefing_date.strftime("%A, %B %d, %Y"),
        "\n\n".join(story_lines),
    )

    try:
        from apps.ask_ai.credits import fallback_answer, report_out_of_credits
        from apps.ask_ai.providers import (
            DEFAULT_BRIEFING_MODEL,
            LLM_EXCEPTIONS,
            get_briefing_model_config,
            get_briefing_provider,
            is_refused_llm_error,
        )

        model_name, model_config = get_briefing_model_config(model)
        provider, model_id = get_briefing_provider(model_name)
        thinking_config = model_config.get("thinking_config")

        # summary.py: Fall back to default if the chosen provider's API key isn't configured
        if not provider.is_configured():
            if model_name != DEFAULT_BRIEFING_MODEL:
                model_name, model_config = get_briefing_model_config(DEFAULT_BRIEFING_MODEL)
                provider, model_id = get_briefing_provider(model_name)
                thinking_config = model_config.get("thinking_config")
            if not provider.is_configured():
                logging.error(" ---> Briefing summary failed for user %s: no API key configured" % user_id)
                return None

        system_prompt = _build_system_prompt(
            summary_length,
            summary_style,
            sections,
            custom_section_prompts,
            section_order,
        )
        # summary.py: Scale max_tokens based on story/section count to avoid truncation
        num_sections = sum(1 for v in (sections or {}).values() if v)
        max_tokens = min(1024 + (len(scored_stories) * 80) + (num_sections * 100), 4096)

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        # summary.py: The final failure falls through to the LLM_EXCEPTIONS handler below.
        try:
            summary_html = _generate_with_retries(
                provider, messages, model_id, max_tokens, thinking_config, user_id
            )
        except LLM_EXCEPTIONS as e:
            # summary.py: A vendor refuses outright once its account runs out of credits or hits
            # its spending limit: SpaceXSI (formerly xAI) answers 403, Google answers 402 when
            # Gemini's prepaid credits are depleted. Users who picked that vendor's model get
            # their briefing from the default model instead of none at all.
            if model_name == DEFAULT_BRIEFING_MODEL or not is_refused_llm_error(e):
                raise
            logging.info(
                " ---> Briefing summary for user %s refused by %s, using %s instead: %s"
                % (user_id, model_name, DEFAULT_BRIEFING_MODEL, str(e))
            )
            model_name, model_config = get_briefing_model_config(DEFAULT_BRIEFING_MODEL)
            provider, model_id = get_briefing_provider(model_name)
            thinking_config = model_config.get("thinking_config")
            if not provider.is_configured():
                raise
            with fallback_answer(e, "Daily briefing", DEFAULT_BRIEFING_MODEL):
                summary_html = _generate_with_retries(
                    provider, messages, model_id, max_tokens, thinking_config, user_id
                )

        summary_html = summary_html.strip()
        if summary_html.startswith("```"):
            summary_html = re.sub(r"^```\w*\n?", "", summary_html)
            summary_html = re.sub(r"\n?```\s*$", "", summary_html)
            summary_html = summary_html.strip()

        input_tokens, output_tokens = provider.get_last_usage()
        vendor = model_config.get("vendor", "unknown")
        LLMCostTracker.record_usage(
            provider=vendor,
            model=model_id,
            feature="daily_briefing",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            user_id=user_id,
        )

        logging.debug(
            " ---> Briefing summary generated for user %s: %s input, %s output tokens (model: %s)"
            % (user_id, input_tokens, output_tokens, model_name)
        )

        metadata = {
            "model_name": model_name,
            "display_name": model_config.get("display_name", model_name),
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        }

        return summary_html, metadata

    except LLM_EXCEPTIONS as e:
        # summary.py: Out of credits is reported once per vendor, so it isn't also logged as an
        # error, which Sentry would open again for every reader.
        log = logging.info if report_out_of_credits(e, "Daily briefing") else logging.error
        log(" ---> Briefing summary failed for user %s: %s" % (user_id, str(e)))
        return None, None


def extract_section_summaries(summary_html):
    """
    Parse the briefing summary HTML into per-section blocks.

    Splits on <h3 data-section="KEY"> tags and returns a dict mapping
    section_key to the HTML for that section (including its h3 header).
    Each section is wrapped in <div class="NB-briefing-summary">.
    """
    if not summary_html:
        return {}

    # summary.py: Split on h3 tags with data-section attributes.
    # Use [^>]*? before data-section so we match even if the LLM adds other
    # attributes (class, style) before data-section in the opening tag.
    pattern = r'(<h3\s[^>]*?data-section="([^"]+)"[^>]*>)'
    parts = re.split(pattern, summary_html)

    sections = {}
    # parts[0] is content before first h3 (the opening div wrapper, etc.)
    # Then groups of 3: (full h3 tag, section_key, content until next h3)
    i = 1
    while i < len(parts) - 2:
        h3_tag = parts[i]
        raw_section_key = parts[i + 1]

        # summary.py: Normalize and validate section key
        section_key = normalize_section_key(raw_section_key)
        if section_key is None:
            logging.warning(" ---> Briefing: rejecting invalid section key '%s'" % raw_section_key)
            i += 3
            continue

        # summary.py: Update h3 tag to use normalized key if it changed
        if section_key != raw_section_key:
            h3_tag = re.sub(r'data-section="[^"]+"', 'data-section="%s"' % section_key, h3_tag)

        # Content runs until the next h3 or end
        content = parts[i + 2] if i + 2 < len(parts) else ""

        # summary.py: Strip trailing </div> that closes the outer wrapper, but ONLY
        # from the last section. Non-last sections don't have the outer </div>, so
        # stripping would remove a story's closing </div> and break nesting.
        is_last_section = i + 3 >= len(parts)
        if is_last_section:
            content = re.sub(r"\s*</div>\s*$", "", content)

        section_html = '<div class="NB-briefing-summary">%s%s</div>' % (h3_tag, content)
        sections[section_key] = section_html
        i += 3

    return sections


def extract_section_story_hashes(section_summaries):
    """
    Extract story hashes referenced in each section's summary HTML.

    Parses <a data-story-hash="HASH"> links from the HTML and returns a dict
    mapping section_key to list of story hashes mentioned in that section.
    """
    result = {}
    for key, html in (section_summaries or {}).items():
        hashes = re.findall(r'data-story-hash="([^"]+)"', html)
        if hashes:
            result[key] = hashes
    return result


BRIEFING_SECTION_ICONS = {
    "top_stories": "indicator-unread-gray.svg",
    "long_read": "scroll.svg",
    "classifier_match": "train.svg",
    "follow_up": "boomerang.svg",
    "widely_covered": "growth-rocket-gray.svg",
    # summary.py: Global sections use the same icons as their sidebar rivers
    # (see $.favicon in media/js/vendor/jquery.newsblur.js)
    "widely_read": "blaze.svg",
    "long_reads": "moon.svg",
    "good_reads": "star.svg",
    "timeless_reads": "compass.svg",
    "global_shared": "global-shares.svg",
    "custom_1": "prompt.svg",
    "custom_2": "prompt.svg",
    "custom_3": "prompt.svg",
    "custom_4": "prompt.svg",
    "custom_5": "prompt.svg",
}

# summary.py: Story thumbnails float to the right of each story's summary text, about
# three lines of text tall. The imageproxy serves a 2x square crop so they stay sharp
# on retina screens without sending full-size images to every inbox.
BRIEFING_THUMBNAIL_SIZE = 80


def _briefing_thumbnail_url(image_url):
    """
    Sign a square imageproxy crop for a briefing story thumbnail.

    Returns None for images that can't be proxied (data: URIs, relative paths),
    since email clients won't load them. apps/briefing/summary.py
    """
    if not image_url or not image_url.startswith(("http://", "https://")):
        return None

    # summary.py: Local dev serves the imageproxy from a relative path, but email
    # clients need an absolute URL.
    images_url = settings.IMAGES_URL
    if images_url.startswith("/"):
        images_url = settings.NEWSBLUR_URL + images_url

    return create_imageproxy_signed_url(
        images_url,
        settings.IMAGES_SECRET_KEY,
        image_url,
        BRIEFING_THUMBNAIL_SIZE * 2,
    )


def embed_briefing_icons(summary_html, scored_stories):
    """
    Post-process briefing summary HTML to embed feed favicons, section icons,
    and inline styles for email-compatible rendering. Uses inline data URIs
    (base64-encoded) so icons render without network requests, and inline CSS
    so classifier pills and layout look correct in email clients that strip
    class-based styles.
    """
    import base64
    import os

    from apps.rss_feeds.models import MFeedIcon

    if not summary_html:
        return summary_html

    icons_dir = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
        "media",
        "img",
        "icons",
        "nouns",
    )
    icon_data_cache = {}

    def _get_icon_data_uri(icon_file):
        if icon_file in icon_data_cache:
            return icon_data_cache[icon_file]
        icon_path = os.path.join(icons_dir, icon_file)
        try:
            with open(icon_path, "rb") as f:
                svg_data = base64.b64encode(f.read()).decode("ascii")
            data_uri = "data:image/svg+xml;base64,%s" % svg_data
        except FileNotFoundError:
            data_uri = None
        icon_data_cache[icon_file] = data_uri
        return data_uri

    # --- Phase 1: Build story_hash -> favicon data URI mapping ---

    from apps.briefing.scoring import fetch_stories_by_hash

    story_hashes = [s["story_hash"] for s in scored_stories]
    stories_by_hash = fetch_stories_by_hash(story_hashes)

    feed_ids = set(s.story_feed_id for s in stories_by_hash.values())

    favicon_data_map = {}
    for icon in MFeedIcon.objects.filter(feed_id__in=feed_ids):
        if icon.data:
            favicon_data_map[icon.feed_id] = "data:image/png;base64,%s" % icon.data

    default_favicon_url = "%s/media/img/icons/nouns/world.svg" % settings.NEWSBLUR_URL
    favicon_map = {}
    for story_hash, story in stories_by_hash.items():
        data_uri = favicon_data_map.get(story.story_feed_id)
        favicon_map[story_hash] = data_uri if data_uri else default_favicon_url

    # Build story_hash -> feed_title mapping for favicon title attributes
    feed_title_map = {}
    feeds_by_id = {}
    for feed_obj in Feed.objects.filter(pk__in=feed_ids):
        feeds_by_id[feed_obj.pk] = feed_obj.feed_title
    for story_hash, story in stories_by_hash.items():
        title = feeds_by_id.get(story.story_feed_id)
        if title:
            feed_title_map[story_hash] = title
    story_permalink_map = {
        story_hash: story.story_permalink
        for story_hash, story in stories_by_hash.items()
        if story.story_permalink
    }

    # Build story_hash -> thumbnail URL mapping from each story's lead image
    thumbnail_map = {}
    for story_hash, story in stories_by_hash.items():
        if not story.image_urls:
            continue
        thumbnail_url = _briefing_thumbnail_url(story.image_urls[0])
        if thumbnail_url:
            thumbnail_map[story_hash] = thumbnail_url

    # --- Phase 2: Style wrapper div ---

    wrapper_style = (
        "font-family:'Helvetica Neue',Arial,sans-serif;" "font-size:18px;line-height:1.5;color:#333;"
    )
    summary_html = re.sub(
        r'(<div\s+class="NB-briefing-summary")([^>]*>)',
        lambda m: '%s%s style="%s">' % (m.group(1), m.group(2).rstrip(">"), wrapper_style),
        summary_html,
    )

    # --- Phase 3: Style <ul> tags — remove disc bullets for favicon-based layout ---

    ul_style = "list-style:none;margin:0 0 16px 0;padding:0 0 0 22px;"
    summary_html = re.sub(
        r"<ul(?P<attrs>[^>]*)>",
        lambda m: '<ul%s style="%s">' % (m.group("attrs"), ul_style),
        summary_html,
    )

    # --- Phase 4: Style <li> tags — clean spacing, no bottom border ---

    li_style = "margin:0 0 12px 0;padding:0;line-height:1.5;font-size:18px;"
    summary_html = re.sub(
        r"<li(?P<attrs>[^>]*)>",
        lambda m: '<li%s style="%s">' % (m.group("attrs"), li_style),
        summary_html,
    )

    # --- Phase 4b: Style <p> tags — consistent spacing for editorial/headlines ---

    p_style = "margin:0 0 12px 0;padding:0 0 0 22px;line-height:1.5;font-size:18px;"
    summary_html = re.sub(
        r"<p(?P<attrs>[^>]*)>",
        lambda m: '<p%s style="%s">' % (m.group("attrs"), p_style),
        summary_html,
    )

    # --- Phase 5: Embed favicons BEFORE story links as visual bullets ---

    favicon_style = "width:16px;height:16px;border-radius:2px;margin:4px 4px 0 0;vertical-align:top;"

    def _replace_story_link(match):
        tag = match.group(0)
        story_hash = match.group(1)

        # summary.py: Add href to <a> tag so links work in email and look clickable on web
        href = "%s/briefing?story=%s" % (settings.NEWSBLUR_URL, story_hash)
        tag = tag.replace(
            'class="NB-briefing-story-link"',
            'href="%s" class="NB-briefing-story-link"' % href,
        )

        url = favicon_map.get(story_hash)
        if not url:
            return tag
        title_attr = ""
        feed_title = feed_title_map.get(story_hash)
        if feed_title:
            title_attr = ' title="%s"' % html_mod.escape(feed_title, quote=True)
        img = '<img src="%s" class="NB-briefing-inline-favicon" style="%s"%s>' % (
            url,
            favicon_style,
            title_attr,
        )
        return img + tag

    summary_html = re.sub(
        r'<a\s[^>]*data-story-hash="([^"]+)"[^>]*>',
        _replace_story_link,
        summary_html,
    )

    # --- Phase 5a: Add a compact direct link to the original publisher article ---

    direct_link_icon_url = _get_icon_data_uri("external-link.svg") or (
        "%s/media/img/icons/nouns/external-link.svg" % settings.NEWSBLUR_URL
    )
    direct_link_style = (
        "display:inline-block;width:18px;height:18px;margin:0 0 0 4px;"
        "vertical-align:-3px;text-decoration:none;border:0;"
    )
    direct_link_icon_style = (
        "display:block;width:14px;height:14px;margin:2px;border:0;vertical-align:top;"
        "max-width:14px;max-height:14px;"
    )

    def _append_direct_story_link(match):
        story_hash = match.group("hash")
        permalink = story_permalink_map.get(story_hash)
        if not permalink:
            return match.group("link")
        return (
            '%s<a href="%s" class="NB-briefing-direct-link" '
            'title="Open original article" aria-label="Open original article" '
            'target="_blank" rel="noopener noreferrer" style="%s">'
            '<img src="%s" class="NB-briefing-direct-link-icon" alt="" style="%s"></a>'
        ) % (
            match.group("link"),
            html_mod.escape(permalink, quote=True),
            direct_link_style,
            direct_link_icon_url,
            direct_link_icon_style,
        )

    summary_html = re.sub(
        (
            r'(?P<link><a\s(?=[^>]*\bdata-story-hash="(?P<hash>[^"]+)")'
            r'(?=[^>]*\bclass="[^"]*\bNB-briefing-story-link\b[^"]*")[^>]*>.*?</a>)'
        ),
        _append_direct_story_link,
        summary_html,
        flags=re.DOTALL,
    )

    # --- Phase 5b: Wrap favicon + text in table layout for email alignment ---

    # summary.py: The thumbnail floats right inside the text cell. A table cell contains
    # its floats, so a short one-line story still reserves the thumbnail's full height.
    # align="right" is the float that Outlook understands, float:right is for everyone else.
    thumbnail_img_style = (
        "float:right;display:block;width:%(size)spx;height:%(size)spx;"
        "max-width:%(size)spx;margin:4px 0 4px 14px;border:0;border-radius:8px;"
        "object-fit:cover;" % {"size": BRIEFING_THUMBNAIL_SIZE}
    )

    def _story_thumbnail_html(story_hash):
        thumbnail_url = thumbnail_map.get(story_hash)
        if not thumbnail_url:
            return ""
        href = "%s/briefing?story=%s" % (settings.NEWSBLUR_URL, story_hash)
        return (
            '<a href="%s" class="NB-briefing-story-thumbnail" data-thumbnail-story-hash="%s" '
            'style="text-decoration:none;border:0;">'
            '<img src="%s" class="NB-briefing-story-thumbnail-image" align="right" '
            'width="%s" height="%s" alt="" style="%s"></a>'
        ) % (
            href,
            story_hash,
            html_mod.escape(thumbnail_url, quote=True),
            BRIEFING_THUMBNAIL_SIZE,
            BRIEFING_THUMBNAIL_SIZE,
            thumbnail_img_style,
        )

    def _row_thumbnail_html(row_tag, row_content):
        # summary.py: Widely covered source lines stay compact, their topic paragraph
        # above already shows the lead story's thumbnail.
        if "NB-briefing-cluster-source" in row_tag:
            return ""
        story_hash_match = re.search(r'data-story-hash="([^"]+)"', row_content)
        if not story_hash_match:
            return ""
        return _story_thumbnail_html(story_hash_match.group(1))

    def _tablify_li(match):
        li_tag = match.group(1)
        content = match.group(2)
        favicon_match = re.match(
            r"(\s*<img[^>]*NB-briefing-inline-favicon[^>]*>)\s*(.*)",
            content,
            re.DOTALL,
        )
        if not favicon_match:
            return match.group(0)
        favicon_img = favicon_match.group(1)
        rest = favicon_match.group(2)
        thumbnail = _row_thumbnail_html(li_tag, rest)
        return (
            '%s<table cellpadding="0" cellspacing="0" border="0" style="width:100%%;">'
            "<tr>"
            '<td style="width:22px;vertical-align:top;padding-top:0;">%s</td>'
            '<td style="vertical-align:top;font-size:18px;line-height:1.5;">%s%s</td>'
            "</tr></table></li>" % (li_tag, favicon_img, thumbnail, rest)
        )

    summary_html = re.sub(
        r"(<li[^>]*>)(.*?)</li>",
        _tablify_li,
        summary_html,
        flags=re.DOTALL,
    )

    # --- Phase 5c: Wrap favicon + text in table layout for <p> tags (editorial/headlines) ---

    def _tablify_p(match):
        p_tag = match.group(1)
        content = match.group(2)
        # summary.py: Convert <p> to <div> because <table> cannot nest inside <p>.
        # Browsers auto-close <p> before block elements, causing a blank <p> that
        # offsets the favicon and breaks font inheritance.
        div_tag = re.sub(r"^<p\b", "<div", p_tag)
        favicon_match = re.match(
            r"(\s*<img[^>]*NB-briefing-inline-favicon[^>]*>)\s*(.*)",
            content,
            re.DOTALL,
        )
        if not favicon_match:
            # summary.py: Widely covered topic paragraphs have no favicon or story link
            # (see inject_widely_covered_clusters), but still get the lead story's
            # thumbnail. The single-cell table contains the float the same way.
            topic_match = re.search(r'data-topic-story-hash="([^"]+)"', content)
            thumbnail = _story_thumbnail_html(topic_match.group(1)) if topic_match else ""
            if not thumbnail:
                return match.group(0)
            return (
                '%s<table cellpadding="0" cellspacing="0" border="0" style="width:100%%;">'
                "<tr>"
                '<td style="vertical-align:top;font-size:18px;line-height:1.5;">%s%s</td>'
                "</tr></table></div>" % (div_tag, thumbnail, content)
            )
        favicon_img = favicon_match.group(1)
        rest = favicon_match.group(2)
        thumbnail = _row_thumbnail_html(p_tag, rest)
        return (
            '%s<table cellpadding="0" cellspacing="0" border="0" style="width:100%%;">'
            "<tr>"
            '<td style="width:22px;vertical-align:top;padding-top:0;">%s</td>'
            '<td style="vertical-align:top;font-size:18px;line-height:1.5;">%s%s</td>'
            "</tr></table></div>" % (div_tag, favicon_img, thumbnail, rest)
        )

    summary_html = re.sub(
        r"(<p[^>]*>)(.*?)</p>",
        _tablify_p,
        summary_html,
        flags=re.DOTALL,
    )

    # --- Phase 6: Style classifier pills with inline CSS ---

    classifier_pill_style = (
        "display:inline-block;background-color:#34912E;"
        "border:1px solid #202020;border-radius:14px;"
        "padding:1px 8px;font-size:11px;line-height:16px;"
        "margin:0 4px 0 0;white-space:nowrap;vertical-align:text-bottom;"
        "text-decoration:none;"
    )
    classifier_label_style = "color:white;text-decoration:none;"
    classifier_b_style = "color:rgba(255,255,255,0.7);font-weight:normal;text-decoration:none;"
    classifier_value_style = "color:white;text-shadow:1px 1px 0 rgba(0,0,0,0.5);text-decoration:none;"

    def _style_classifier_block(match):
        block = match.group(0)
        block = block.replace(
            'class="NB-classifier',
            'style="%s" class="NB-classifier' % classifier_pill_style,
            1,
        )
        block = block.replace("<label>", '<label style="%s">' % classifier_label_style)
        block = block.replace("<b>", '<b style="%s">' % classifier_b_style)
        block = re.sub(
            r"(<label[^>]*>.*?)<span>",
            lambda m: m.group(1) + '<span style="%s">' % classifier_value_style,
            block,
        )
        return block

    summary_html = re.sub(
        r'<span\s+class="[^"]*NB-briefing-classifier[^"]*">.*?</label>\s*</span>',
        _style_classifier_block,
        summary_html,
        flags=re.DOTALL,
    )

    # --- Phase 7: Replace classifier icon <div> with inline thumbs-up <img> ---

    thumbs_up_path = os.path.join(icons_dir, "thumbs-up.svg")
    try:
        with open(thumbs_up_path, "rb") as f:
            thumbs_up_svg = f.read()
        thumbs_up_svg = thumbs_up_svg.replace(b'fill="#FFC021"', b'fill="#FFFFFF"')
        thumbs_up_b64 = base64.b64encode(thumbs_up_svg).decode("ascii")
        thumbs_up_data_uri = "data:image/svg+xml;base64,%s" % thumbs_up_b64
    except FileNotFoundError:
        thumbs_up_data_uri = None

    if thumbs_up_data_uri:
        thumbs_up_style = (
            "display:inline-block;width:12px;height:12px;" "vertical-align:middle;margin:0 3px 0 0;"
        )
        thumbs_up_img = '<img src="%s" class="NB-classifier-icon-like" style="%s" alt="">' % (
            thumbs_up_data_uri,
            thumbs_up_style,
        )
        summary_html = re.sub(
            r'<div\s+class="NB-classifier-icon-like"[^>]*>\s*</div>',
            thumbs_up_img,
            summary_html,
        )

    # --- Phase 7b: Override auto-linked text inside classifier pills ---
    # Mail.app auto-links domain names (e.g. "kottke.org") inside classifier
    # pills, turning them blue/underlined. Style any <a> tags inside pills to
    # keep white text with no underline.
    auto_link_style = "color:white;text-decoration:none;"

    def _fix_autolinked_classifiers(match):
        block = match.group(0)
        block = re.sub(
            r"<a\b([^>]*)>",
            lambda m: '<a%s style="%s">' % (m.group(1), auto_link_style),
            block,
        )
        return block

    summary_html = re.sub(
        r"<span\s[^>]*NB-briefing-classifier[^>]*>.*?</span>",
        _fix_autolinked_classifiers,
        summary_html,
        flags=re.DOTALL,
    )

    # --- Phase 8: Style <h3> section headers and embed section icons ---

    h3_style = (
        "font-size:16px;font-weight:bold;color:#2d5273;"
        "margin:24px 0 10px 0;padding-bottom:6px;"
        "border-bottom:2px solid #e8e8e8;"
    )
    section_icon_style = (
        "display:inline-block;width:1em;height:1em;" "vertical-align:-0.1em;margin:0 0.3em 0 0;"
    )

    def _replace_section_header(match):
        tag = match.group(0)
        section_key = match.group(1)
        icon_file = BRIEFING_SECTION_ICONS.get(section_key, "briefing.svg")
        data_uri = _get_icon_data_uri(icon_file)
        styled_tag = tag.replace(">", ' style="%s">' % h3_style, 1)
        if not data_uri:
            return styled_tag
        img = '<img src="%s" class="NB-briefing-section-icon" style="%s">' % (
            data_uri,
            section_icon_style,
        )
        return styled_tag + img

    summary_html = re.sub(
        r'<h3\s[^>]*data-section="([^"]+)"[^>]*>',
        _replace_section_header,
        summary_html,
    )

    return summary_html


def filter_disabled_sections(summary_html, active_sections, section_order=None):
    """
    Remove sections from briefing HTML that correspond to disabled sections.
    Parses via extract_section_summaries and rebuilds with only allowed sections,
    respecting section_order for output ordering.
    """
    if not summary_html or not active_sections:
        return summary_html

    sections = extract_section_summaries(summary_html)
    if not sections:
        return summary_html

    allowed = {k for k, v in active_sections.items() if v}
    # Always keep top_stories as the fallback section
    allowed.add("top_stories")

    filtered = {k: v for k, v in sections.items() if k in allowed}
    if not filtered:
        return summary_html

    return _rebuild_ordered(filtered, section_order)


def enforce_exclusive_sections(section_summaries, section_order=None):
    """Ensure no story hash appears in multiple sections.

    Iterates in section_order so higher-priority sections win duplicate ownership.
    """
    from apps.briefing.models import DEFAULT_SECTION_ORDER

    order = section_order if section_order else DEFAULT_SECTION_ORDER
    seen_hashes = set()
    result = {}

    # summary.py: Process in user's preferred order so earlier sections win
    for key in order:
        if key not in section_summaries:
            continue
        html = section_summaries[key]
        section_hashes = set(re.findall(r'data-story-hash="([^"]+)"', html))
        dupes = section_hashes & seen_hashes
        if dupes:
            html = _strip_duplicate_story_links(html, dupes)
        seen_hashes.update(section_hashes - dupes)
        result[key] = html

    # Catch any sections not in the order list
    for key, html in section_summaries.items():
        if key not in result:
            section_hashes = set(re.findall(r'data-story-hash="([^"]+)"', html))
            dupes = section_hashes & seen_hashes
            if dupes:
                html = _strip_duplicate_story_links(html, dupes)
            seen_hashes.update(section_hashes - dupes)
            result[key] = html

    return result


def _strip_duplicate_story_links(html, hashes_to_strip):
    """Convert anchor tags for specified hashes to plain text, preserving title."""

    def _replace(match):
        if match.group("hash") in hashes_to_strip:
            return match.group("title")
        return match.group(0)

    # summary.py: Drop the duplicate story's thumbnail too, so the stripped row doesn't
    # keep a clickable image for a story that now lives in another section.
    def _remove_thumbnail(match):
        if match.group("hash") in hashes_to_strip:
            return ""
        return match.group(0)

    thumbnail_pattern = r'<a\s[^>]*data-thumbnail-story-hash="(?P<hash>[^"]+)"[^>]*>.*?</a>'
    html = re.sub(thumbnail_pattern, _remove_thumbnail, html, flags=re.DOTALL)

    pattern = (
        r"(?:<img\s[^>]*NB-briefing-inline-favicon[^>]*>\s*)?"
        r'<a\s[^>]*data-story-hash="(?P<hash>[^"]+)"[^>]*>(?P<title>.*?)</a>'
        r'(?:\s*<a\s(?=[^>]*\bclass="[^"]*\bNB-briefing-direct-link\b[^"]*")[^>]*>.*?</a>)?'
    )
    return re.sub(pattern, _replace, html, flags=re.DOTALL)


def rebuild_summary_from_sections(section_summaries, section_order=None):
    """Reconstruct full briefing HTML from per-section blocks, respecting section_order."""
    return _rebuild_ordered(section_summaries, section_order)


def _rebuild_ordered(section_summaries, section_order=None):
    """Concatenate section HTML blocks in section_order, with fallback for unordered keys."""
    from apps.briefing.models import DEFAULT_SECTION_ORDER

    order = section_order if section_order else DEFAULT_SECTION_ORDER
    parts = []
    seen = set()
    for key in order:
        if key in section_summaries:
            inner = re.sub(r'^<div class="NB-briefing-summary">', "", section_summaries[key])
            inner = re.sub(r"</div>$", "", inner)
            parts.append(inner)
            seen.add(key)
    # Catch any sections not in the order list
    for key, section_html in section_summaries.items():
        if key not in seen:
            inner = re.sub(r'^<div class="NB-briefing-summary">', "", section_html)
            inner = re.sub(r"</div>$", "", inner)
            parts.append(inner)
    return '<div class="NB-briefing-summary">%s</div>' % "".join(parts)


def inject_widely_covered_clusters(summary_html, scored_stories, user_id, user=None):
    """Post-process widely_covered section to inject cluster member story lists.

    For each story link in the widely_covered section:
    1. Converts the <a> tag to <strong> (headline becomes bold topic name, not a link)
    2. Looks up the story's cluster in Redis
    3. Fetches all cluster member stories from the user's subscribed feeds
    4. Injects <p> tags with story links for each member after the editorial paragraph

    Must be called BEFORE embed_briefing_icons() so favicons get embedded for
    cluster member stories.

    summary.py: with user, the User of user_id as the briefing task has it, the user's sites include the team sites
    they see, held on the team owner's account (apps/team/accounts.py site_accounts).

    Returns:
        (modified_html, extra_story_dicts) where extra_story_dicts contains
        dicts with 'story_hash' key for embed_briefing_icons() favicon lookup.
    """
    from apps.clustering.models import get_cluster_for_story, get_cluster_members
    from apps.reader.models import UserSubscription

    if not summary_html:
        return summary_html, []

    # summary.py: Find the widely_covered section boundaries
    section_start_match = re.search(r'<h3[^>]*data-section="widely_covered"', summary_html)
    if not section_start_match:
        return summary_html, []

    section_content_start = section_start_match.start()
    # Section ends at the next <h3 data-section= or end of content
    next_section = re.search(r"<h3[^>]*data-section=", summary_html[section_start_match.end() :])
    if next_section:
        section_end = section_start_match.end() + next_section.start()
    else:
        # Last section — find the closing </div> of the outer wrapper
        section_end = len(summary_html)

    section_html = summary_html[section_content_start:section_end]

    # Find all story links in the section
    story_link_pattern = r'<a\s[^>]*data-story-hash="([^"]+)"[^>]*>(.*?)</a>'
    story_links = list(re.finditer(story_link_pattern, section_html, re.DOTALL))
    if not story_links:
        return summary_html, []

    # Get user's subscribed feeds
    if user is not None:
        from apps.team.accounts import site_accounts

        user_feed_ids = set(site_accounts(user).subscribed_feed_ids(active=True))
    else:
        user_feed_ids = set(
            UserSubscription.objects.filter(user_id=user_id, active=True).values_list("feed_id", flat=True)
        )

    # summary.py: Collect all cluster members across all widely_covered stories
    processed_clusters = set()
    story_cluster_map = {}  # story_hash -> list of member hashes
    all_member_hashes = set()

    for match in story_links:
        story_hash = match.group(1)
        cluster_id = get_cluster_for_story(story_hash)
        if not cluster_id or cluster_id in processed_clusters:
            continue
        processed_clusters.add(cluster_id)

        members = get_cluster_members(cluster_id)
        # Filter to user's subscribed feeds
        user_members = []
        for m in members:
            member_feed_id = int(m.split(":", 1)[0]) if ":" in m else None
            if member_feed_id and member_feed_id in user_feed_ids:
                user_members.append(m)

        if len(user_members) >= 2:
            story_cluster_map[story_hash] = user_members
            all_member_hashes.update(user_members)

    if not story_cluster_map:
        return summary_html, []

    # Batch-fetch story metadata for all cluster members
    member_metadata = {}
    member_hash_list = list(all_member_hashes)
    for batch_start in range(0, len(member_hash_list), 100):
        batch = member_hash_list[batch_start : batch_start + 100]
        for story in (
            MStory.objects(story_hash__in=batch).only("story_hash", "story_feed_id", "story_title").order_by()
        ):
            member_metadata[story.story_hash] = story

    # summary.py: Process each story link in reverse order so insertions don't shift offsets
    extra_story_dicts = []
    scored_hashes = {s["story_hash"] for s in scored_stories}

    for match in reversed(story_links):
        story_hash = match.group(1)
        link_title = match.group(2)
        full_link = match.group(0)
        # summary.py: Keep the lead story's hash on the topic headline so
        # embed_briefing_icons() can show its thumbnail beside the topic paragraph.
        bold_title = '<strong data-topic-story-hash="%s">%s</strong>' % (story_hash, link_title)
        members = story_cluster_map.get(story_hash)

        if not members:
            # summary.py: Orphan widely_covered story — no cluster members found.
            # Still convert to bold so it looks like a separate topic headline,
            # not a cluster member link of the previous story.
            p_close = section_html.find("</p>", match.end())
            if p_close == -1:
                continue
            p_close += len("</p>")
            modified_paragraph = section_html[: match.start()] + section_html[
                match.start() : p_close
            ].replace(full_link, bold_title, 1)
            section_html = modified_paragraph + section_html[p_close:]
            continue

        # Build cluster member list HTML
        member_lines = []
        for m_hash in members:
            m_story = member_metadata.get(m_hash)
            if not m_story:
                continue
            m_title = m_story.story_title or "Untitled"
            # summary.py: NB-briefing-cluster-source keeps source lines compact by
            # skipping their thumbnails in embed_briefing_icons().
            member_lines.append(
                '<p class="NB-briefing-cluster-source">'
                '<a class="NB-briefing-story-link" data-story-hash="%s">%s</a></p>'
                % (m_hash, html_mod.escape(m_title))
            )
            if m_hash not in scored_hashes:
                extra_story_dicts.append({"story_hash": m_hash})

        if not member_lines:
            # No member metadata found — still convert to bold for visual separation
            p_close = section_html.find("</p>", match.end())
            if p_close == -1:
                continue
            p_close += len("</p>")
            modified_paragraph = section_html[: match.start()] + section_html[
                match.start() : p_close
            ].replace(full_link, bold_title, 1)
            section_html = modified_paragraph + section_html[p_close:]
            continue

        cluster_list_html = "\n".join(member_lines)

        # Find the enclosing </p> after this story link and insert cluster list after it
        # Match offsets are relative to section_html
        p_close = section_html.find("</p>", match.end())
        if p_close == -1:
            continue
        p_close += len("</p>")

        # Replace the <a> with <strong> inside the paragraph, then insert cluster list
        modified_paragraph = section_html[: match.start()] + section_html[match.start() : p_close].replace(
            full_link, bold_title, 1
        )
        section_html = modified_paragraph + "\n" + cluster_list_html + section_html[p_close:]

    # Reconstruct the full HTML
    modified_html = summary_html[:section_content_start] + section_html + summary_html[section_end:]

    return modified_html, extra_story_dicts


def _get_content_excerpt(story, max_chars=300):
    """Extract a plain text excerpt from a story's content."""
    content = story.story_content
    if not content and story.story_content_z:
        try:
            content = smart_str(zlib.decompress(story.story_content_z))
        except Exception:
            content = ""

    if not content:
        return ""

    text = re.sub(r"<[^>]+>", " ", content)
    text = re.sub(r"\s+", " ", text).strip()

    if len(text) > max_chars:
        text = text[:max_chars] + "..."

    return text
