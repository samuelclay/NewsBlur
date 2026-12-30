"""SEO & 4-stage conversion funnel tracking: landing visits, signups, activation, paid tiers, and GSC snapshots.

All tracking state lives in MongoDB (`MUserAcquisition`, `MGscSnapshot`) and Redis
(`REDIS_ANALYTICS_POOL`) with strictly bounded canonical page and channel labels for
Prometheus scraping via `/monitor/seo-funnel` (apps/static/acquisition.py).
"""

import datetime
import json
import re
import time
from urllib.parse import urlparse

import mongoengine as mongo
import redis
from django.conf import settings
from django.core.signing import BadSignature, Signer
from django.utils.deprecation import MiddlewareMixin

from apps.static import manual
from utils import json_functions
from utils import log as logging

ACQ_COOKIE_NAME = "nb_acq"
ACQ_COOKIE_MAX_AGE = 30 * 24 * 60 * 60  # 30 days
ACQ_SIGNER_SALT = "newsblur.acquisition.v1"

REDIS_VISIT_PAGE_TOTAL = "seo:visits:page:total"
REDIS_VISIT_CHANNEL_TOTAL = "seo:visits:channel:total"
REDIS_VISIT_PAGE_DAY_PREFIX = "seo:visits:page:day:"
REDIS_VISIT_CHANNEL_DAY_PREFIX = "seo:visits:channel:day:"
REDIS_AI_CRAWL_BOT_TOTAL = "seo:ai_crawl:bot:total"
REDIS_AI_CRAWL_BOT_DAY_PREFIX = "seo:ai_crawl:bot:day:"
REDIS_AI_CRAWL_PAGE_TOTAL = "seo:ai_crawl:page:total"
REDIS_AI_CRAWL_PAGE_DAY_PREFIX = "seo:ai_crawl:page:day:"
REDIS_LLMS_TXT_TOTAL = "seo:llms_txt:total"
REDIS_LLMS_TXT_DAY_PREFIX = "seo:llms_txt:day:"
REDIS_DAILY_TTL_SECONDS = 90 * 24 * 60 * 60  # 90 days

# Only the main public site counts toward SEO landing visits; blurblog subdomains
# (`<username>.newsblur.com`) route through `index` too and must not inflate `home` visits.
PUBLIC_SITE_SUBDOMAINS = frozenset(("", "www"))
NON_INDEXABLE_SUBDOMAINS = frozenset(("staging", "hstaging", "dev", "beta"))
NOINDEX_URL_NAMES = frozenset(
    (
        "profile-delete-account",
        "profile-forgot-password",
        "profile-forgot-password-return",
        "opml-upload",
        "opml-export",
    )
)

# Strictly bounded channel enum for Prometheus labels (apps/static/acquisition.py).
CHANNELS = (
    "organic_search",
    "ai_search",
    "blog",
    "forum",
    "social",
    "referral",
    "direct",
    "app",
)

# Strictly bounded AI crawler labels for AEO Prometheus tracking (apps/static/acquisition.py).
AI_CRAWLERS = (
    "oai_searchbot",
    "chatgpt_user",
    "gptbot",
    "claude_searchbot",
    "claude_user",
    "claudebot",
    "perplexitybot",
    "perplexity_user",
    "google_extended",
    "applebot",
    "meta_external",
    "amazonbot",
    "ccbot",
)

LLMS_FILES = ("llms_txt", "llms_full_txt")
URL_NAME_TO_LLMS_FILE = {
    "llms-txt": "llms_txt",
    "llms-full-txt": "llms_full_txt",
}

# Strictly bounded canonical landing-page keys mapped from Django url_name and GSC paths.
URL_NAME_TO_PAGE = {
    "index": "home",
    "welcome": "home",
    "features": "features",
    "feature-intelligence-training": "feature_intelligence_training",
    "feature-ask-ai": "feature_ask_ai",
    "feature-listen": "feature_listen",
    "feature-web-feeds": "feature_web_feeds",
    "feature-newsletters": "feature_newsletters",
    "feature-search": "feature_search",
    "feature-archive": "feature_archive",
    "feature-saved-stories": "feature_saved_stories",
    "feature-native-apps": "feature_native_apps",
    "feature-mcp": "feature_mcp",
    "feature-cli": "feature_cli",
    "feature-story-clustering": "feature_story_clustering",
    "feature-daily-briefing": "feature_daily_briefing",
    "feature-discover": "feature_discover",
    "feature-reorganize": "feature_reorganize",
    "feature-reddit-and-x": "feature_reddit_and_x",
    "feature-youtube": "feature_youtube",
    "feature-import": "feature_import",
    "feature-team": "feature_team",
    "pricing": "pricing",
    "pricing-premium": "pricing_premium",
    "pricing-archive": "pricing_archive",
    "pricing-pro": "pricing_pro",
    "faq": "faq",
    "what-is-rss": "what_is_rss",
    "best-rss-reader": "best_rss_reader",
    "integrations": "integrations",
    # acquisition.py: /compare/feedly and /compare/inoreader now redirect to the alternative pages, so no new
    # visit lands on them. Their keys stay here and in PATH_TO_PAGE so accounts that signed up from them, and
    # Search Console rows for the old addresses, keep their own line in the funnel instead of joining "other".
    "compare-feedly": "compare_feedly",
    "compare-inoreader": "compare_inoreader",
    "compare-readwise": "compare_readwise",
    "compare-the-old-reader": "compare_the_old_reader",
    "compare-feedbin": "compare_feedbin",
    "compare-rss-readers": "compare_rss_readers",
    "alt-feedly": "alt_feedly",
    "alt-google-reader": "alt_google_reader",
    "alt-open-source": "alt_open_source",
    "alt-inoreader": "alt_inoreader",
    "alt-self-hosted": "alt_self_hosted",
    "alt-flipboard-google-news": "alt_flipboard_google_news",
    "ios-static": "ios",
    "mac-static": "mac",
    "android-static": "android",
    "web-windows-linux": "web_windows_linux",
    "about": "about",
    "press": "press",
    "api": "api",
    "contact": "contact",
}

PATH_TO_PAGE = {
    "/": "home",
    "/features": "features",
    "/features/intelligence-training": "feature_intelligence_training",
    "/features/ask-ai": "feature_ask_ai",
    "/features/listen": "feature_listen",
    "/features/web-feeds": "feature_web_feeds",
    "/features/newsletters": "feature_newsletters",
    "/features/search": "feature_search",
    "/features/archive": "feature_archive",
    "/features/saved-stories": "feature_saved_stories",
    "/features/native-apps": "feature_native_apps",
    "/features/mcp": "feature_mcp",
    "/features/cli": "feature_cli",
    "/features/story-clustering": "feature_story_clustering",
    "/features/daily-briefing": "feature_daily_briefing",
    "/features/discover": "feature_discover",
    "/features/reorganize": "feature_reorganize",
    "/features/reddit-and-x": "feature_reddit_and_x",
    "/features/youtube": "feature_youtube",
    "/features/import": "feature_import",
    "/features/team": "feature_team",
    "/pricing": "pricing",
    "/pricing/premium": "pricing_premium",
    "/pricing/archive": "pricing_archive",
    "/pricing/pro": "pricing_pro",
    "/faq": "faq",
    "/what-is-rss": "what_is_rss",
    "/best-rss-reader": "best_rss_reader",
    "/integrations": "integrations",
    "/compare/feedly": "compare_feedly",
    "/compare/inoreader": "compare_inoreader",
    "/compare/readwise-reader": "compare_readwise",
    "/compare/the-old-reader": "compare_the_old_reader",
    "/compare/feedbin": "compare_feedbin",
    "/compare/rss-readers": "compare_rss_readers",
    "/alternative/feedly": "alt_feedly",
    "/alternative/google-reader": "alt_google_reader",
    "/alternative/open-source-rss-reader": "alt_open_source",
    "/alternative/inoreader": "alt_inoreader",
    "/alternative/self-hosted-rss-reader": "alt_self_hosted",
    "/alternative/flipboard-and-google-news": "alt_flipboard_google_news",
    "/ios": "ios",
    "/iphone": "ios",
    "/ipad": "ios",
    "/mac": "mac",
    "/macos": "mac",
    "/android": "android",
    "/web-windows-linux": "web_windows_linux",
    "/about": "about",
    "/press": "press",
    "/api": "api",
    "/contact": "contact",
}

TRACKED_PAGES = tuple(dict.fromkeys(URL_NAME_TO_PAGE.values())) + ("app", "other")
AI_CRAWL_PAGES = tuple(dict.fromkeys(URL_NAME_TO_PAGE.values())) + LLMS_FILES

PAID_TIERS = ("premium", "archive", "archive_extra", "pro")

# acquisition.py: what a visitor came for, named by the manual page they used (apps/static/manual.py).
# A new account gets it as the `signup_intent` preference, which the reader opens on first load
# (media/js/newsblur/reader/reader_signup_intent.js).
SIGNUP_INTENT_PREFERENCE = "signup_intent"
SIGNUP_INTENTS = frozenset(page.intent for page in manual.ORDERED_PAGES if page.intent)
LANDING_PAGE_INTENTS = {
    URL_NAME_TO_PAGE[page.url_name]: page.intent
    for page in manual.ORDERED_PAGES
    if page.intent and page.url_name in URL_NAME_TO_PAGE
}

BOT_UA_RE = re.compile(
    r"(bot\b|crawler|spider|slurp|mediapartners|bingpreview|headless|phantomjs|puppeteer|"
    r"playwright|selenium|curl/|wget/|python-requests|python-urllib|httpx/|aiohttp|go-http-client|"
    r"java/|okhttp|libwww|lwp-trivial|scrapy|prometheus|nagios|pingdom|uptimerobot|statuscake|"
    r"uptime-kuma|datadog|newrelic|haproxy|kube-probe|lighthouse|pagespeed|gtmetrix|"
    r"facebookexternalhit|facebot|twitterbot|slackbot|discordbot|whatsapp|telegrambot|linkedinbot|"
    r"pinterest|applebot|gptbot|oai-searchbot|chatgpt-user|claude-searchbot|claude-user|claudebot|"
    r"anthropic-ai|perplexitybot|perplexity-user|google-extended|duckassistbot|mistralai-user|"
    r"cohere-ai|youbot|diffbot|omgili|timpibot|imagesiftbot|amazonbot|meta-external|meta-webindexer|"
    r"bytespider|ahrefsbot|semrushbot|mj12bot|dotbot|yandex|baiduspider|sogou|duckduckbot|"
    r"petalbot|ccbot|ia_archiver|archive\.org_bot|barkrowler|seranking|aiwebindex|usscan|"
    r"netsvc|5wh\.news|rust-rescue|axios/|undici|node-fetch|guzzle|feedfetcher|feedparser|"
    r"freshrss|miniflux|netnewswire|zgrab|censys|shodan|masscan|nuclei|nikto|sqlmap|wpscan|"
    r"newsblur feed fetcher|newsblur page fetcher|\b(?:scan|probe|monitor|checker|validator|"
    r"fetcher|indexer|scraper)\b)",
    re.IGNORECASE,
)

BROWSER_UA_RE = re.compile(
    r"(AppleWebKit/|Gecko/|Chrome/|Firefox/|Safari/|Edg/|OPR/|CriOS/|FxiOS/|SamsungBrowser/|Trident/|MSIE )",
    re.IGNORECASE,
)

AI_CRAWLER_PATTERNS = (
    ("oai_searchbot", re.compile(r"OAI-SearchBot", re.IGNORECASE)),
    ("chatgpt_user", re.compile(r"ChatGPT-User", re.IGNORECASE)),
    ("gptbot", re.compile(r"GPTBot", re.IGNORECASE)),
    ("claude_searchbot", re.compile(r"Claude-SearchBot", re.IGNORECASE)),
    ("claude_user", re.compile(r"Claude-User", re.IGNORECASE)),
    ("claudebot", re.compile(r"ClaudeBot|anthropic-ai", re.IGNORECASE)),
    ("perplexity_user", re.compile(r"Perplexity-User", re.IGNORECASE)),
    ("perplexitybot", re.compile(r"PerplexityBot", re.IGNORECASE)),
    ("google_extended", re.compile(r"Google-Extended", re.IGNORECASE)),
    ("applebot", re.compile(r"Applebot", re.IGNORECASE)),
    ("meta_external", re.compile(r"meta-external(?:agent|fetcher)|meta-webindexer", re.IGNORECASE)),
    ("amazonbot", re.compile(r"Amazonbot", re.IGNORECASE)),
    ("ccbot", re.compile(r"CCBot", re.IGNORECASE)),
)

AI_SEARCH_HOSTS = (
    "chatgpt.com",
    "chat.openai.com",
    "perplexity.ai",
    "claude.ai",
    "claude.com",
    "gemini.google.com",
    "copilot.microsoft.com",
    "meta.ai",
    "grok.com",
    "chat.mistral.ai",
    "deepseek.com",
    "poe.com",
    "searchgpt.com",
    "phind.com",
    "you.com",
    "kagi.com",
    "andi.co",
    "felo.ai",
    "genspark.ai",
)

ORGANIC_SEARCH_HOSTS = (
    "bing.com",
    "duckduckgo.com",
    "search.yahoo.com",
    "ecosia.org",
    "search.brave.com",
    "startpage.com",
    "baidu.com",
    "qwant.com",
    "mojeek.com",
    "search.marginalia.nu",
)

# Only actual search hosts count as organic search — subdomains like mail.google.com,
# news.google.com, docs.google.com, and mail.yahoo.com classify as referral instead
# (apps/static/acquisition.py).
ORGANIC_SEARCH_HOST_RES = (
    re.compile(r"^(?:www\.)?google\.[a-z]{2,}(?:\.[a-z]{2})?$"),
    re.compile(r"^(?:[a-z]{2}\.)?search\.yahoo\.com$"),
    re.compile(r"^(?:www\.)?yandex\.[a-z]{2,}(?:\.[a-z]{2})?$"),
)

SOCIAL_HOSTS = (
    "reddit.com",
    "x.com",
    "twitter.com",
    "t.co",
    "news.ycombinator.com",
    "lobste.rs",
    "bsky.app",
    "threads.net",
    "linkedin.com",
    "lnkd.in",
    "facebook.com",
    "m.facebook.com",
    "l.facebook.com",
    "youtube.com",
    "youtu.be",
    "mastodon.social",
    "hachyderm.io",
    "infosec.exchange",
    "fosstodon.org",
    "lemmy.world",
)

# Filter out multi-paragraph cookie-consent banners and scraped prompts that appear in GSC queries.
MAX_VALID_GSC_QUERY_LEN = 160
NOISE_QUERY_RE = re.compile(
    r"(accept all|reject all|cookies and data|personalised content|privacy·terms|"
    r"do not call any more tools|symbols_analyzed)",
    re.IGNORECASE,
)
BRANDED_QUERY_RE = re.compile(r"\b(?:news\s*blur|newsbluer|newblur|newsblue)\b", re.IGNORECASE)


def classify_ai_crawler(user_agent: str) -> str:
    """Return a bounded AI crawler label if the User-Agent matches a known AI bot, else ''."""
    ua = (user_agent or "").strip()
    if not ua:
        return ""
    for label, pattern in AI_CRAWLER_PATTERNS:
        if pattern.search(ua):
            return label
    return ""


def is_bot_user_agent(user_agent: str) -> bool:
    ua = (user_agent or "").strip()
    if not ua:
        return True
    if BOT_UA_RE.search(ua):
        return True
    # Reject bare "Mozilla/5.0", "node", and non-browser probes that omit a real rendering engine token.
    if not BROWSER_UA_RE.search(ua):
        return True
    return False


def _extract_subdomain(request) -> str:
    """Return the lowercase subdomain for request, falling back to HTTP_HOST for *.newsblur.com."""
    sub = (getattr(request, "subdomain", None) or "").lower().strip(".")
    if sub:
        return sub
    host = (request.META.get("HTTP_HOST") or "").split(":", 1)[0].lower().strip(".")
    if host.endswith(".newsblur.com"):
        return host[: -len(".newsblur.com")]
    return ""


def canonical_page_for_url_name(url_name: str) -> str:
    return URL_NAME_TO_PAGE.get(url_name or "", "")


def canonical_page_for_path(path: str) -> str:
    cleaned = (path or "/").split("?", 1)[0].split("#", 1)[0]
    if cleaned != "/":
        cleaned = cleaned.rstrip("/")
    return PATH_TO_PAGE.get(cleaned, "other")


def extract_referrer_host(referer: str) -> str:
    if not referer:
        return ""
    try:
        host = (urlparse(referer).hostname or "").lower().strip(".")
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host[:64]


def _host_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def classify_referrer(referrer_host: str, utm_medium: str = "", utm_source: str = "") -> str:
    """Classify an external referrer host (and optional UTM hints) into a bounded channel."""
    host = (referrer_host or "").lower().strip(".")
    medium = (utm_medium or "").lower().strip()
    source = (utm_source or "").lower().strip()

    if host == "blog.newsblur.com":
        return "blog"
    if host == "forum.newsblur.com":
        return "forum"
    # Same-site navigation on newsblur.com / www.newsblur.com is treated as direct (not external referral).
    if host in ("", "newsblur.com", "localhost", "127.0.0.1", "testserver"):
        if source in ("blog", "newsblur_blog"):
            return "blog"
        if source in ("forum", "discourse"):
            return "forum"
        if medium in ("organic", "seo"):
            return "organic_search"
        if medium in ("social", "community"):
            return "social"
        if source:
            return "referral"
        return "direct"

    for ai_host in AI_SEARCH_HOSTS:
        if _host_matches(host, ai_host):
            return "ai_search"

    for host_re in ORGANIC_SEARCH_HOST_RES:
        if host_re.match(host):
            return "organic_search"

    for search_host in ORGANIC_SEARCH_HOSTS:
        if _host_matches(host, search_host):
            return "organic_search"

    for social_host in SOCIAL_HOSTS:
        if _host_matches(host, social_host):
            return "social"
    if "mastodon" in host or "lemmy" in host:
        return "social"

    return "referral"


def clean_intent(value):
    """The intent if it is one the manual defines, else None. Anything else never reaches a cookie or an account."""
    return value if value in SIGNUP_INTENTS else None


def intent_from_cookie(decoded):
    """What the visitor behind a decoded first-touch cookie came for. A sign-up button's intent wins;
    otherwise the page they first landed on says what they want."""
    if decoded is None:
        return None
    return decoded["intent"] or LANDING_PAGE_INTENTS.get(decoded["landing_page"])


def expected_signup_intent(request):
    """The intent a sign-up from this request would save, so the homepage form can name it
    (apps/reader/views.py welcome). A button's ?intent= only reaches the cookie with this response."""
    button_intent = clean_intent(request.GET.get("intent"))
    if button_intent:
        return button_intent
    return intent_from_cookie(decode_acquisition_cookie(request.COOKIES.get(ACQ_COOKIE_NAME)))


def _clean_utm(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._:/ -]+", "", (value or "").strip())
    return cleaned[:64]


def _signer() -> Signer:
    return Signer(salt=ACQ_SIGNER_SALT)


def encode_acquisition_cookie(payload: dict) -> str:
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return _signer().sign(raw)


def decode_acquisition_cookie(cookie_value: str):
    if not cookie_value or len(cookie_value) > 1024:
        return None
    try:
        raw = _signer().unsign(cookie_value)
        data = json.loads(raw)
    except (BadSignature, ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    landing_page = data.get("lp")
    channel = data.get("ch")
    if landing_page not in TRACKED_PAGES:
        landing_page = "other"
    if channel not in CHANNELS:
        channel = "direct"
    timestamp = data.get("ts")
    return {
        "landing_page": landing_page,
        "referrer_host": str(data.get("rh") or "")[:64],
        "channel": channel,
        "utm_source": _clean_utm(str(data.get("us") or "")),
        "utm_medium": _clean_utm(str(data.get("um") or "")),
        "utm_campaign": _clean_utm(str(data.get("uc") or "")),
        "intent": clean_intent(data.get("in")),
        "timestamp": timestamp if isinstance(timestamp, int) else int(time.time()),
    }


def set_acquisition_cookie(response, decoded: dict) -> None:
    """Write the first-touch cookie from decoded values, as decode_acquisition_cookie returns them."""
    payload = {
        "lp": decoded["landing_page"],
        "rh": decoded["referrer_host"],
        "ch": decoded["channel"],
        "us": decoded["utm_source"],
        "um": decoded["utm_medium"],
        "uc": decoded["utm_campaign"],
        "ts": decoded["timestamp"],
    }
    if decoded.get("intent"):
        payload["in"] = decoded["intent"]
    response.set_cookie(
        ACQ_COOKIE_NAME,
        encode_acquisition_cookie(payload),
        max_age=ACQ_COOKIE_MAX_AGE,
        domain=settings.SESSION_COOKIE_DOMAIN,
        secure=settings.SESSION_COOKIE_SECURE,
        httponly=True,
        samesite="Lax",
    )


def _analytics_redis():
    return redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)


def record_public_visit(page: str, channel: str, now=None) -> None:
    """Increment bounded Redis visit counters for a human anonymous public-page view."""
    if page not in TRACKED_PAGES:
        page = "other"
    if channel not in CHANNELS:
        channel = "direct"
    now = now or datetime.datetime.utcnow()
    day_key = now.strftime("%Y-%m-%d")
    page_day_key = f"{REDIS_VISIT_PAGE_DAY_PREFIX}{day_key}"
    channel_day_key = f"{REDIS_VISIT_CHANNEL_DAY_PREFIX}{day_key}"
    try:
        r = _analytics_redis()
        pipe = r.pipeline(transaction=False)
        pipe.hincrby(REDIS_VISIT_PAGE_TOTAL, page, 1)
        pipe.hincrby(REDIS_VISIT_CHANNEL_TOTAL, channel, 1)
        pipe.hincrby(page_day_key, page, 1)
        pipe.expire(page_day_key, REDIS_DAILY_TTL_SECONDS)
        pipe.hincrby(channel_day_key, channel, 1)
        pipe.expire(channel_day_key, REDIS_DAILY_TTL_SECONDS)
        pipe.execute()
    except redis.RedisError:
        # Never block or fail a public page if analytics Redis is unavailable.
        pass


def record_ai_crawler_hit(bot: str, page: str, now=None) -> None:
    """Increment bounded Redis counters for an AI crawler fetch of a public page or llms.txt file."""
    if bot not in AI_CRAWLERS:
        return
    if page not in AI_CRAWL_PAGES:
        page = "other"
    now = now or datetime.datetime.utcnow()
    day_key = now.strftime("%Y-%m-%d")
    bot_day_key = f"{REDIS_AI_CRAWL_BOT_DAY_PREFIX}{day_key}"
    page_day_key = f"{REDIS_AI_CRAWL_PAGE_DAY_PREFIX}{day_key}"
    try:
        r = _analytics_redis()
        pipe = r.pipeline(transaction=False)
        pipe.hincrby(REDIS_AI_CRAWL_BOT_TOTAL, bot, 1)
        pipe.hincrby(REDIS_AI_CRAWL_PAGE_TOTAL, page, 1)
        pipe.hincrby(bot_day_key, bot, 1)
        pipe.expire(bot_day_key, REDIS_DAILY_TTL_SECONDS)
        pipe.hincrby(page_day_key, page, 1)
        pipe.expire(page_day_key, REDIS_DAILY_TTL_SECONDS)
        pipe.execute()
    except redis.RedisError:
        pass


def record_llms_txt_fetch(file_key: str, now=None) -> None:
    """Increment bounded Redis counters when /llms.txt or /llms-full.txt is requested."""
    if file_key not in LLMS_FILES:
        return
    now = now or datetime.datetime.utcnow()
    day_key = now.strftime("%Y-%m-%d")
    file_day_key = f"{REDIS_LLMS_TXT_DAY_PREFIX}{day_key}"
    try:
        r = _analytics_redis()
        pipe = r.pipeline(transaction=False)
        pipe.hincrby(REDIS_LLMS_TXT_TOTAL, file_key, 1)
        pipe.hincrby(file_day_key, file_key, 1)
        pipe.expire(file_day_key, REDIS_DAILY_TTL_SECONDS)
        pipe.execute()
    except redis.RedisError:
        pass


def clear_acquisition_cookie(response) -> None:
    response.delete_cookie(
        ACQ_COOKIE_NAME,
        domain=settings.SESSION_COOKIE_DOMAIN,
    )


class AcquisitionMiddleware(MiddlewareMixin):
    """Capture first-touch landing attribution (`nb_acq`), enforce noindex on staging/utility routes,
    track AI crawler and /llms.txt fetches, and count anonymous human visits on public pages."""

    def process_response(self, request, response):
        subdomain = _extract_subdomain(request)
        match = getattr(request, "resolver_match", None)
        url_name = getattr(match, "url_name", None) if match else None

        # Never let staging/dev hosts or account utility routes enter search indexes.
        if subdomain in NON_INDEXABLE_SUBDOMAINS or url_name in NOINDEX_URL_NAMES:
            response["X-Robots-Tag"] = "noindex, nofollow"

        if request.method != "GET" or response.status_code != 200:
            return response
        if subdomain not in PUBLIC_SITE_SUBDOMAINS:
            return response

        ua = request.META.get("HTTP_USER_AGENT", "")
        llms_file = URL_NAME_TO_LLMS_FILE.get(url_name or "")
        if llms_file:
            record_llms_txt_fetch(llms_file)
            ai_bot = classify_ai_crawler(ua)
            if ai_bot:
                record_ai_crawler_hit(bot=ai_bot, page=llms_file)
            return response

        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return response

        page = canonical_page_for_url_name(url_name)
        if not page:
            return response

        ai_bot = classify_ai_crawler(ua)
        if ai_bot:
            record_ai_crawler_hit(bot=ai_bot, page=page)
            return response

        if is_bot_user_agent(ua):
            return response

        existing = decode_acquisition_cookie(request.COOKIES.get(ACQ_COOKIE_NAME))
        utm_source = _clean_utm(request.GET.get("utm_source", ""))
        utm_medium = _clean_utm(request.GET.get("utm_medium", ""))
        utm_campaign = _clean_utm(request.GET.get("utm_campaign", ""))
        ref_host = extract_referrer_host(request.META.get("HTTP_REFERER", ""))

        # acquisition.py: a manual page's sign-up button sends ?intent=<what the page is about>.
        intent = clean_intent(request.GET.get("intent"))

        if existing is not None:
            # First-touch attribution stays intact while still counting the page visit under the visitor's channel.
            record_public_visit(page=page, channel=existing["channel"])
            if intent and intent != existing["intent"]:
                # The latest button pressed says what they want now. Where they first came from is unchanged.
                set_acquisition_cookie(response, {**existing, "intent": intent})
            return response

        channel = classify_referrer(ref_host, utm_medium=utm_medium, utm_source=utm_source)
        record_public_visit(page=page, channel=channel)

        set_acquisition_cookie(
            response,
            {
                "landing_page": page,
                "referrer_host": ref_host,
                "channel": channel,
                "utm_source": utm_source,
                "utm_medium": utm_medium,
                "utm_campaign": utm_campaign,
                "intent": intent,
                "timestamp": int(time.time()),
            },
        )
        return response


class MUserAcquisition(mongo.Document):
    """Per-user first-touch acquisition and 4-stage funnel record (apps/static/acquisition.py)."""

    user_id = mongo.IntField(unique=True, required=True)
    created_date = mongo.DateTimeField(default=datetime.datetime.utcnow)
    landing_page = mongo.StringField(default="other")
    referrer_host = mongo.StringField(default="")
    channel = mongo.StringField(default="direct")
    utm_source = mongo.StringField(default="")
    utm_medium = mongo.StringField(default="")
    utm_campaign = mongo.StringField(default="")
    signup_method = mongo.StringField(default="web_form")
    signup_path = mongo.StringField(default="")
    intent = mongo.StringField(default="")
    activated_date = mongo.DateTimeField()
    activation_method = mongo.StringField(default="")
    paid_date = mongo.DateTimeField()
    paid_tier = mongo.StringField(default="")

    meta = {
        "collection": "user_acquisitions",
        "allow_inheritance": False,
        "strict": False,
        "indexes": [
            {"fields": ["user_id"], "unique": True},
            "created_date",
            ("channel", "created_date"),
            ("landing_page", "created_date"),
            "activated_date",
            "paid_date",
        ],
    }

    @classmethod
    def record_signup(
        cls,
        user_id: int,
        request=None,
        cookie_value: str = None,
        signup_method: str = None,
    ):
        """Record stage 2 (signup) attribution idempotently from the `nb_acq` cookie or request context."""
        try:
            raw_cookie = cookie_value
            if raw_cookie is None and request is not None:
                raw_cookie = request.COOKIES.get(ACQ_COOKIE_NAME)
            decoded = decode_acquisition_cookie(raw_cookie) if raw_cookie else None

            path = getattr(request, "path", "") if request is not None else ""
            match = getattr(request, "resolver_match", None) if request is not None else None
            signup_path = (getattr(match, "url_name", None) or path or "")[:64]

            is_api = path.startswith("/api/")
            if not signup_method:
                signup_method = "api_form" if is_api else "web_form"

            intent = None
            if decoded is not None:
                landing_page = decoded["landing_page"]
                referrer_host = decoded["referrer_host"]
                channel = decoded["channel"]
                utm_source = decoded["utm_source"]
                utm_medium = decoded["utm_medium"]
                utm_campaign = decoded["utm_campaign"]
                intent = intent_from_cookie(decoded)
            else:
                utm_source = _clean_utm(request.GET.get("utm_source", "")) if request is not None else ""
                utm_medium = _clean_utm(request.GET.get("utm_medium", "")) if request is not None else ""
                utm_campaign = _clean_utm(request.GET.get("utm_campaign", "")) if request is not None else ""
                ref_host = (
                    extract_referrer_host(request.META.get("HTTP_REFERER", "")) if request is not None else ""
                )
                if is_api:
                    landing_page = "app"
                    channel = "app"
                else:
                    landing_page = canonical_page_for_path(path) if path else "home"
                    channel = classify_referrer(ref_host, utm_medium=utm_medium, utm_source=utm_source)
                referrer_host = ref_host

            now = datetime.datetime.utcnow()
            # Upsert atomically so concurrent or double calls (e.g. SignupForm + web_social_auth) stay clean.
            # web_social_auth carries the pre-OAuth nb_acq cookie in server state; prefer it via $set
            # without duplicating keys in $setOnInsert (MongoDB rejects overlapping $set/$setOnInsert paths).
            attr_prefix = "set" if (decoded is not None and cookie_value is not None) else "set_on_insert"
            update_fields = {
                "set_on_insert__user_id": user_id,
                "set_on_insert__created_date": now,
                "set_on_insert__signup_path": signup_path,
                "set__signup_method": signup_method,
                f"{attr_prefix}__landing_page": landing_page,
                f"{attr_prefix}__referrer_host": referrer_host,
                f"{attr_prefix}__channel": channel,
                f"{attr_prefix}__utm_source": utm_source,
                f"{attr_prefix}__utm_medium": utm_medium,
                f"{attr_prefix}__utm_campaign": utm_campaign,
            }

            if intent:
                update_fields[f"{attr_prefix}__intent"] = intent

            cls.objects(user_id=user_id).update_one(upsert=True, **update_fields)
            if intent:
                cls.remember_signup_intent(user_id, intent)
        except Exception as exc:
            logging.debug(f" ***> [acquisition] Failed to record signup for user {user_id}: {exc}")

    @staticmethod
    def remember_signup_intent(user_id: int, intent: str):
        """Hand the intent to the reader as an account preference, which it clears once it has acted on it."""
        from apps.profile.models import Profile

        profile = Profile.objects.get(user_id=user_id)
        preferences = json_functions.decode(profile.preferences) or {}
        preferences[SIGNUP_INTENT_PREFERENCE] = intent
        profile.preferences = json_functions.encode(preferences)
        profile.save(update_fields=["preferences"])

    @classmethod
    def record_activation(cls, user_id: int, method: str = "add_feed"):
        """Record stage 3 (first feed added or OPML uploaded) once per attributed user."""
        try:
            cls.objects(user_id=user_id, activated_date=None).update_one(
                set__activated_date=datetime.datetime.utcnow(),
                set__activation_method=method[:32],
            )
        except Exception as exc:
            logging.debug(f" ***> [acquisition] Failed to record activation for user {user_id}: {exc}")

    @classmethod
    def record_conversion(cls, user_id: int, tier: str):
        """Record stage 4 (first paid tier conversion) once per attributed user."""
        if tier not in PAID_TIERS:
            return
        try:
            cls.objects(user_id=user_id, paid_date=None).update_one(
                set__paid_date=datetime.datetime.utcnow(),
                set__paid_tier=tier,
            )
        except Exception as exc:
            logging.debug(f" ***> [acquisition] Failed to record conversion for user {user_id}: {exc}")


class MGscSnapshot(mongo.Document):
    """Daily rolling Google Search Console snapshot stored for Grafana/Prometheus (apps/static/acquisition.py)."""

    snapshot_date = mongo.StringField(unique=True, required=True)  # YYYY-MM-DD (end_date of GSC window)
    collected_at = mongo.DateTimeField(default=datetime.datetime.utcnow)
    site_url = mongo.StringField(default="sc-domain:newsblur.com")
    window_days = mongo.IntField(default=28)
    start_date = mongo.StringField(default="")
    end_date = mongo.StringField(default="")
    totals = mongo.DictField(default=dict)
    by_host = mongo.DictField(default=dict)
    by_page = mongo.DictField(default=dict)
    by_brand = mongo.DictField(default=dict)
    questions = mongo.DictField(default=dict)
    newsletters_indexed = mongo.DictField(default=dict)
    daily_rows = mongo.ListField(default=list)

    meta = {
        "collection": "gsc_snapshots",
        "allow_inheritance": False,
        "strict": False,
        "indexes": [
            {"fields": ["snapshot_date"], "unique": True},
            "-collected_at",
        ],
    }


def _classify_gsc_host(page_url: str) -> str:
    host = (urlparse(page_url).hostname or "").lower()
    if host in ("newsblur.com", "www.newsblur.com"):
        return "www"
    if host == "blog.newsblur.com":
        return "blog"
    if host == "forum.newsblur.com":
        return "forum"
    return "other"


def _rollup_metrics(rows):
    impressions = sum(float(r.get("impressions", 0)) for r in rows)
    clicks = sum(float(r.get("clicks", 0)) for r in rows)
    weighted_pos = sum(float(r.get("position", 0)) * float(r.get("impressions", 0)) for r in rows)
    ctr = (clicks / impressions) if impressions > 0 else 0.0
    position = (weighted_pos / impressions) if impressions > 0 else 0.0
    return {
        "impressions": int(round(impressions)),
        "clicks": int(round(clicks)),
        "ctr": round(ctr, 5),
        "position": round(position, 2),
    }


def _is_valid_question_query(query_text: str) -> bool:
    if not query_text or len(query_text) > MAX_VALID_GSC_QUERY_LEN:
        return False
    return not bool(NOISE_QUERY_RE.search(query_text))


def collect_gsc_snapshot(window_days: int = 28, site_url: str = None, today=None):
    """Pull a read-only 28-day GSC snapshot via utils/search_console.py and upsert MGscSnapshot."""
    from utils import search_console

    try:
        credentials_info, _ = search_console.load_service_account_info()
    except search_console.SearchConsoleError as exc:
        logging.debug(f" ***> [gsc] Skipping GSC collection (credentials unavailable): {exc}")
        return None

    service = search_console.build_service(credentials_info)
    resolved_site = site_url or search_console.choose_default_site(
        search_console.list_sites(service, credentials_info)
    )
    start_date, end_date = search_console.resolve_date_range(days=window_days, today=today)

    # 1. All landing pages in the rolling window (feeds totals, host breakdown, page breakdown, newsletters check).
    page_rows = search_console.fetch_analytics_rows(
        service=service,
        credentials_info=credentials_info,
        site_url=resolved_site,
        start_date=start_date,
        end_date=end_date,
        dimensions=["page"],
    )

    totals = _rollup_metrics(page_rows)

    host_buckets = {host: [] for host in ("www", "blog", "forum", "other")}
    page_buckets = {page: [] for page in TRACKED_PAGES}
    newsletter_rows = []
    for row in page_rows:
        url = (row.get("keys") or [""])[0]
        host_key = _classify_gsc_host(url)
        host_buckets[host_key].append(row)
        parsed = urlparse(url)
        if host_key == "www":
            if parsed.path.startswith("/newsletters/story/"):
                newsletter_rows.append(row)
            page_key = canonical_page_for_path(parsed.path)
            page_buckets[page_key].append(row)

    by_host = {host: _rollup_metrics(rows) for host, rows in host_buckets.items()}
    by_page = {page: _rollup_metrics(rows) for page, rows in page_buckets.items() if page != "other"}

    newsletter_totals = _rollup_metrics(newsletter_rows)
    newsletters_indexed = {
        "pages": len(newsletter_rows),
        "impressions": newsletter_totals["impressions"],
        "clicks": newsletter_totals["clicks"],
    }

    # 2. Question queries (leading + broad regex union), filtering consent-banner noise.
    raw_question_batches = []
    for regex in search_console.regexes_for_mode("both"):
        batch = search_console.fetch_analytics_rows(
            service=service,
            credentials_info=credentials_info,
            site_url=resolved_site,
            start_date=start_date,
            end_date=end_date,
            dimensions=["query", "page"],
            filter_groups=search_console.build_filter_groups(query_regex=regex),
        )
        raw_question_batches.append(batch)
    merged_questions = search_console.merge_raw_rows(raw_question_batches)
    aggregated_questions = [
        item
        for item in search_console.aggregate_query_pages(merged_questions)
        if _is_valid_question_query(item["query"])
    ]
    q_impr = sum(item["impressions"] for item in aggregated_questions)
    q_clicks = sum(item["clicks"] for item in aggregated_questions)
    q_pos_sum = sum(item["position"] * item["impressions"] for item in aggregated_questions)
    questions = {
        "queries": len(aggregated_questions),
        "impressions": q_impr,
        "clicks": q_clicks,
        "ctr": round((q_clicks / q_impr) if q_impr > 0 else 0.0, 5),
        "position": round((q_pos_sum / q_impr) if q_impr > 0 else 0.0, 2),
        "low_ctr": sum(1 for item in aggregated_questions if "low_ctr" in item["flags"]),
        "split_pages": sum(1 for item in aggregated_questions if "split_pages" in item["flags"]),
    }

    # 3. Branded vs. non-branded search performance (excluding consent-banner noise).
    query_page_rows = search_console.fetch_analytics_rows(
        service=service,
        credentials_info=credentials_info,
        site_url=resolved_site,
        start_date=start_date,
        end_date=end_date,
        dimensions=["query", "page"],
    )
    brand_buckets = {"branded": [], "non_branded": [], "www_non_branded": []}
    for row in query_page_rows:
        keys = row.get("keys") or []
        if not keys:
            continue
        query_text = keys[0]
        page_url = keys[1] if len(keys) > 1 else ""
        if not _is_valid_question_query(query_text):
            continue
        if BRANDED_QUERY_RE.search(query_text):
            brand_buckets["branded"].append(row)
        else:
            brand_buckets["non_branded"].append(row)
            if _classify_gsc_host(page_url) == "www":
                brand_buckets["www_non_branded"].append(row)
    by_brand = {segment: _rollup_metrics(rows) for segment, rows in brand_buckets.items()}

    # 4. Daily totals for the last 7 settled days in GSC.
    week_start, week_end = search_console.resolve_date_range(days=7, today=today)
    date_rows = search_console.fetch_analytics_rows(
        service=service,
        credentials_info=credentials_info,
        site_url=resolved_site,
        start_date=week_start,
        end_date=week_end,
        dimensions=["date"],
    )
    daily_rows = sorted(
        [
            {
                "date": (r.get("keys") or [""])[0],
                "impressions": int(round(float(r.get("impressions", 0)))),
                "clicks": int(round(float(r.get("clicks", 0)))),
                "ctr": round(float(r.get("ctr", 0.0)), 5),
                "position": round(float(r.get("position", 0.0)), 2),
            }
            for r in date_rows
            if r.get("keys")
        ],
        key=lambda item: item["date"],
    )

    now = datetime.datetime.utcnow()
    MGscSnapshot.objects(snapshot_date=end_date).update_one(
        upsert=True,
        set__snapshot_date=end_date,
        set__collected_at=now,
        set__site_url=resolved_site,
        set__window_days=window_days,
        set__start_date=start_date,
        set__end_date=end_date,
        set__totals=totals,
        set__by_host=by_host,
        set__by_page=by_page,
        set__by_brand=by_brand,
        set__questions=questions,
        set__newsletters_indexed=newsletters_indexed,
        set__daily_rows=daily_rows,
    )
    logging.debug(
        " ---> ~FG[gsc] Saved snapshot %s (%s..%s): %s clicks, %s impr, %s indexed newsletter pages"
        % (
            end_date,
            start_date,
            end_date,
            totals["clicks"],
            totals["impressions"],
            newsletters_indexed["pages"],
        )
    )
    return MGscSnapshot.objects(snapshot_date=end_date).first()
