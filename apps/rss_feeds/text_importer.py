import re
import zlib
from socket import error as SocketError
from urllib.parse import urljoin, urlparse

import requests
import urllib3
from bs4 import BeautifulSoup
from django.conf import settings
from django.contrib.sites.models import Site
from django.utils.encoding import smart_bytes, smart_str
from lxml.etree import ParserError
from mongoengine.queryset import NotUniqueError
from OpenSSL.SSL import Error as OpenSSLError
from pyasn1.error import PyAsn1Error
from requests.packages.urllib3.exceptions import LocationParseError
from simplejson.decoder import JSONDecodeError

from apps.statistics.rscrapingbee import RScrapingBee
from utils import log as logging
from utils.feed_functions import TimeoutError, timelimit
from utils.story_functions import _normalize_image_url_for_dedup
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url
from vendor import readability
from vendor.readability.readability import Unparseable

BROKEN_URLS = [
    "gamespot.com",
    "thedailyskip.com",
]

INVALID_XML_CONTROL_CHARACTERS = dict.fromkeys((*range(0x00, 0x09), 0x0B, 0x0C, *range(0x0E, 0x20)))

# Google answers requests from the EU (where NewsBlur's servers are) with a cookie consent
# interstitial on these hosts instead of the page asked for. Extracting it yields "We use
# cookies and data..." as the story text (forum #13827), so a fetch that ends up here is
# treated as a failure. apps/rss_feeds/text_importer.py
GOOGLE_CONSENT_HOSTS = ("consent.google.com", "consent.youtube.com")


# The opening line of that interstitial, as extracted by Mercury or readability, plus the
# controls that only the consent page itself carries. Stories fetched before the fix cached
# it as their original text; see MStory.fetch_original_text. An article that merely quotes
# the opening line does not match: it also needs the privacy-tools link or both buttons.
GOOGLE_CONSENT_PHRASE = "We use cookies and data, including IP addresses"
GOOGLE_CONSENT_MARKERS = ("g.co/privacytools", "Accept all", "Reject all")


def is_nature_article_url(url):
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    return parsed.hostname in ("www.nature.com", "nature.com") and parsed.path.startswith("/articles/")


def nature_article_content(document):
    # text_importer.py: Nature puts the abstract and article body before a long bibliography
    # that can outscore both. Use Readability's cleaned page so links are absolute.
    page = BeautifulSoup(document.content(), "lxml")
    article = page.select_one(".c-article-body")
    if not article:
        return
    abstract = article.select_one('section[data-title="Abstract"]')
    main = article.select_one(".main-content")
    if not abstract or not (main or article.select_one("#access-options")):
        return
    return str(abstract) + (str(main) if main else "")


def is_google_news_url(url):
    """True for a Google News story link (news.google.com/.../articles/<token>)."""
    try:
        parsed = urlparse(url or "")
    except ValueError:
        return False
    return parsed.hostname == "news.google.com" and "/articles/" in parsed.path


def is_google_consent_url(url):
    """True when a fetch was redirected to Google's cookie consent wall."""
    try:
        return urlparse(url or "").hostname in GOOGLE_CONSENT_HOSTS
    except ValueError:
        return False


def is_google_consent_text(text):
    """True when extracted or cached original text is Google's cookie consent wall: the
    opening line plus either the privacy-tools link or both the Accept and Reject buttons."""
    if not text:
        return False
    text = smart_str(text)
    if GOOGLE_CONSENT_PHRASE not in text:
        return False
    privacy_link, accept, reject = (marker in text for marker in GOOGLE_CONSENT_MARKERS)
    return privacy_link or (accept and reject)


# A site that blocks NewsBlur's servers answers an article-page request with one of these
# statuses, or with a 200 whose body is a bot challenge instead of the article. Shared by
# TextImporter (Text view) and PageImporter (Story view), which fall back to ScrapingBee.
# The markup markers are specific to Cloudflare's and Anubis's challenge pages. The titles
# are those pages' own <title> text, compared whole after trimming and lowercasing, so an
# article headlined "Attention Required at the Border" or "Checking Your Browser Privacy
# Settings" is still an article. apps/rss_feeds/text_importer.py
BLOCKED_STATUS_CODES = (403, 429, 503)
BOT_CHALLENGE_MARKUP = (
    b"cf-browser-verification",
    b"_cf_chl",
    b"cf-challenge",
    b"challenge-platform",
    b"anubis-challenge",
)
BOT_CHALLENGE_TITLES = (
    "just a moment...",
    "attention required! | cloudflare",
    "making sure you're not a bot!",
    "making sure you're not a bot",
)
PAGE_TITLE_RE = re.compile(rb"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def is_bot_challenge_title(title):
    """True when a page title is, whole, one of the challenge pages' own ("Just a moment...").
    Whitespace is collapsed and case ignored; a title that merely contains the words is not
    a match."""
    if not title:
        return False
    normalized = " ".join(smart_str(title, errors="replace").split()).lower()
    return normalized in BOT_CHALLENGE_TITLES


def is_blocked_response(response):
    """True when an article-page response is the site blocking us rather than the article:
    a 403, 429 or 503, or a 200 whose first bytes carry challenge-page markup or whose
    <title> is a challenge page's."""
    if response.status_code in BLOCKED_STATUS_CODES:
        return True
    if response.status_code != 200:
        return False
    content_start = (response.content or b"")[:4096].lower()
    if any(marker in content_start for marker in BOT_CHALLENGE_MARKUP):
        return True
    title = PAGE_TITLE_RE.search(content_start)
    return bool(title) and is_bot_challenge_title(title.group(1))


class ProxiedPage:
    """The article page as ScrapingBee (or the rendered fetch) returned it, shaped like the requests response
    TextImporter.fetch_manually reads (content, encoding, url). The url is the article's
    final address (the story link, or where the site redirected the proxy), never the
    proxy call itself, so readability resolves relative links and images against the
    article and the API key in the proxy URL never reaches a log or the saved text."""

    def __init__(self, content, encoding, url):
        self.content = content
        self.encoding = encoding
        self.url = url
        self.status_code = 200
        self.ok = True


def redact_proxy_error(error, api_key):
    """The exception type and message for a failed ScrapingBee call, with the API key
    blanked. requests folds the full request URL, api_key query parameter included, into
    connection and TLS errors, so the raw exception must never reach a log line."""
    message = str(error)
    if api_key:
        message = message.replace(api_key, "<api_key>")
    return "%s: %s" % (type(error).__name__, message)


class TextImporter:
    def __init__(self, story=None, feed=None, story_url=None, request=None, debug=False):
        self.story = story
        self.story_url = story_url
        if self.story and not self.story_url:
            self.story_url = self.story.story_permalink
        if self.story_url:
            from apps.rss_feeds.models import Feed

            self.story_url = Feed.resolve_google_redirect_url(self.story_url)
            self.story_url = Feed.resolve_google_news_article_url(self.story_url)
        self.feed = feed
        self.request = request
        self.debug = debug
        self.direct_page_loaded = False

    @property
    def headers(self):
        num_subscribers = getattr(self.feed, "num_subscribers", 0)
        return {
            "User-Agent": "NewsBlur Content Fetcher - %s subscriber%s - %s %s"
            % (
                num_subscribers,
                "s" if num_subscribers != 1 else "",
                getattr(self.feed, "permalink", ""),
                getattr(self.feed, "fake_user_agent", ""),
            ),
        }

    def fetch(self, skip_save=False, return_document=False, use_mercury=True):
        if self.story_url and any(broken_url in self.story_url for broken_url in BROKEN_URLS):
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: banned")
            return

        if use_mercury:
            results = self.fetch_mercury(skip_save=skip_save, return_document=return_document)

        if not use_mercury or not results:
            logging.user(
                self.request,
                "~SN~FRFailed~FY to fetch ~FGoriginal text~FY with Mercury, trying readability...",
                warn_color=False,
            )

            results = self.fetch_manually(skip_save=skip_save, return_document=return_document)

        if not results and getattr(settings, "ORIGINAL_TEXT_RENDERED_FETCH", False):
            results = self.fetch_rendered(skip_save=skip_save, return_document=return_document)

        return results

    def fetch_mercury(self, skip_save=False, return_document=False):
        try:
            resp = self.fetch_request(use_mercury=True)
        except TimeoutError:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: timed out")
            resp = None
        except requests.exceptions.TooManyRedirects:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: too many redirects")
            resp = None

        if not resp:
            return

        try:
            doc = resp.json()
        except JSONDecodeError:
            doc = None
        if not doc or doc.get("error", False):
            logging.user(
                self.request,
                "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: %s"
                % (doc and doc.get("messages", None) or "[unknown mercury error]"),
            )
            return

        text = doc["content"]
        title = doc["title"]
        url = doc["url"]
        image = doc["lead_image_url"]

        # text_importer.py: Mercury can keep the bibliography's heading and download link.
        # Even a short abstract alongside the citations is useful article text.
        if is_nature_article_url(url) and text:
            article = BeautifulSoup(text, "lxml")
            references = article.select_one("ol.c-article-references")
            if references:
                references.decompose()
                remaining = article.get_text(" ", strip=True)
                if re.fullmatch(r"(?:References\s*)?(?:Download references)?", remaining, re.I):
                    return

        # Mercury reports the requested URL, not always the final host after redirects, so
        # for a Google News link that could not be decoded the extracted text is checked too.
        if is_google_consent_url(url) or (
            is_google_news_url(self.story_url) and is_google_consent_text(text)
        ):
            logging.user(
                self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: Google consent wall at %s" % url
            )
            return

        if is_bot_challenge_title(title):
            # Mercury extracted a bot challenge page, not the article. Returning nothing
            # sends fetch() on to fetch_manually, whose block detection reaches the proxy;
            # saving it here would have cached "Checking your browser" as the story text.
            logging.user(
                self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: bot challenge page at %s" % url
            )
            return

        if image and ("http://" in image[1:] or "https://" in image[1:]):
            logging.user(self.request, "~SN~FRRemoving broken image from text: %s" % image)
            image = None

        return self.process_content(
            text, title, url, image, skip_save=skip_save, return_document=return_document
        )

    def fetch_manually(self, skip_save=False, return_document=False):
        try:
            resp = self.fetch_request(use_mercury=False)
        except TimeoutError:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: timed out")
            resp = None
        except requests.exceptions.TooManyRedirects:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: too many redirects")
            resp = None

        # A requests.Response is falsy for any 4xx or 5xx, so the check has to be against
        # None or a 403 would return here before the block detection below ever ran.
        if resp is None:
            return

        if is_blocked_response(resp):
            # Forum #13832: TMZ's CDN answers every article-page request from NewsBlur's
            # servers with a 403. The feed fetcher already rescues the feed through the paid
            # proxy, but Text view (and the thumbnails MStory.extract_image_urls saves from it)
            # came through here with no fallback, so readers got the summary and no images.
            # A 200 bot challenge page used to be extracted as the article text; now it is
            # recognized as a block too.
            resp = self.fetch_blocked_page_with_scrapingbee(resp)
            if resp is None:
                return
        elif resp.status_code >= 400:
            # Any other error page has nothing to extract, which is what the falsy response
            # used to mean here.
            return

        if is_google_consent_url(getattr(resp, "url", None)):
            logging.user(
                self.request,
                "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: Google consent wall at %s" % resp.url,
            )
            return

        # The page loaded directly, with no block and no consent wall. If readability finds no text
        # in it, the text may be built in JavaScript, which is the one case fetch_rendered handles.
        self.direct_page_loaded = not isinstance(resp, ProxiedPage)
        return self.extract_page(resp, skip_save=skip_save, return_document=return_document)

    def extract_page(self, resp, skip_save=False, return_document=False):
        """Run readability over a fetched article page (a requests response, or a ProxiedPage from
        ScrapingBee or the rendered fetch) and hand the result to process_content."""

        @timelimit(5)
        def extract_text(resp):
            try:
                # When servers don't specify charset in Content-Type header, requests
                # defaults to ISO-8859-1 per RFC 2616, but most modern sites use UTF-8.
                # Check if we should try UTF-8 first.
                encoding = resp.encoding
                content = resp.content

                # If requests detected ISO-8859-1 (the default when no charset is specified),
                # check if the HTML declares UTF-8 charset and use that instead
                if encoding and encoding.lower() in ("iso-8859-1", "latin-1", "latin1"):
                    # Check for UTF-8 BOM or HTML charset declaration
                    content_start = content[:1024].lower()
                    if (
                        content.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
                        or b'charset="utf-8"' in content_start
                        or b"charset='utf-8'" in content_start
                        or b"charset=utf-8" in content_start
                    ):
                        encoding = "utf-8"

                # Try decoding with the determined encoding
                try:
                    text = content.decode(encoding or "utf-8")
                except (UnicodeDecodeError, LookupError):
                    # Fall back to UTF-8 with error replacement
                    text = content.decode("utf-8", errors="replace")
            except (LookupError, TypeError):
                text = resp.content
            return text

        try:
            text = extract_text(resp)
        except TimeoutError:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: timed out on resp.text")
            return

        # if self.debug:
        #     logging.user(self.request, "~FBOriginal text's website: %s" % text)

        # if resp.encoding and resp.encoding != 'utf-8':
        #     try:
        #         text = text.encode(resp.encoding)
        #     except (LookupError, UnicodeEncodeError):
        #         pass

        if text:
            # text_importer.py: lxml rejects XML 1.0 control characters while rewriting links.
            text = text.translate(INVALID_XML_CONTROL_CHARACTERS)
            text = text.replace("\xc2\xa0", " ")  # Non-breaking space, is mangled when encoding is not utf-8
            text = text.replace("\\u00a0", " ")  # Non-breaking space, is mangled when encoding is not utf-8

        original_text_doc = readability.Document(
            text, url=resp.url, positive_keywords="post, entry, postProp, article, postContent, postField"
        )
        try:
            content = nature_article_content(original_text_doc) if is_nature_article_url(resp.url) else None
            if not content:
                content = original_text_doc.summary(html_partial=True)
        except (ParserError, Unparseable) as e:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: %s" % e)
            return

        try:
            title = original_text_doc.title()
        except TypeError:
            title = ""

        url = resp.url

        return self.process_content(
            content,
            title,
            url,
            image=None,
            skip_save=skip_save,
            return_document=return_document,
            original_text_doc=original_text_doc,
        )

    def fetch_rendered(self, skip_save=False, return_document=False):
        """Fetch the article as a browser renders it, for pages that load fine but build their text
        in JavaScript, so the plain fetch hands readability an empty shell (GitHub #2120). Opt-in
        with ORIGINAL_TEXT_RENDERED_FETCH and runs through WebRouter (pip install webrouter, Python
        3.11+). The default backend, obscura, is a headless browser on this server, so no story URL
        leaves it; ORIGINAL_TEXT_RENDERED_FETCH_PROVIDER names another. It runs only after the plain
        fetch loaded the page: a block is the ScrapingBee fallback's job, and an error page or a
        timeout has no article to render."""
        if not self.direct_page_loaded:
            return
        url = self.story_url
        try:
            validate_public_url(url)
        except UnsafeUrlError as e:
            logging.user(self.request, "~SN~FRRendered original text URL rejected: %s" % e)
            return
        try:
            from web_router import WebRouter
        except ImportError:
            logging.user(
                self.request, "~SN~FRRendered original text fetch is on but webrouter is not installed"
            )
            return

        provider = getattr(settings, "ORIGINAL_TEXT_RENDERED_FETCH_PROVIDER", "obscura")
        provider_config = getattr(settings, "ORIGINAL_TEXT_RENDERED_FETCH_PROVIDER_CONFIG", None)
        logging.user(
            self.request, "~SN~FYRetrying ~FGoriginal text~FY rendered with %s: %s" % (provider, url)
        )
        try:
            # use_environment=False: only the keys in provider_config are used, never ones that
            # happen to be in the process environment.
            with WebRouter(provider_config=provider_config, use_environment=False) as router:
                response = router.extract(url, provider=provider, format="html", timeout=20, data_apis=False)
        except Exception as e:
            logging.user(
                self.request, "~SN~FRRendered original text fetch failed: %s: %s" % (type(e).__name__, e)
            )
            return

        document = response.documents[0] if response.documents else None
        if not document or not document.content:
            logging.user(self.request, "~SN~FRRendered original text fetch returned no page")
            return
        page = ProxiedPage(content=smart_bytes(document.content), encoding="utf-8", url=url)
        if is_blocked_response(page):
            logging.user(self.request, "~SN~FRRendered original text fetch returned a bot challenge page")
            return
        return self.extract_page(page, skip_save=skip_save, return_document=return_document)

    def fetch_blocked_page_with_scrapingbee(self, blocked_response):
        """Fetch the article page through ScrapingBee after the site blocked a direct request.
        Mirrors PageImporter._fetch_story_with_scrapingbee (apps/rss_feeds/page_importer.py) and
        is charged to the "original_text" source on the ScrapingBee dashboard. Returns a
        ProxiedPage, or None when the proxy is unconfigured, the host is over its daily credit
        cap, or the proxy fetch fails."""
        url = self.story_url
        logging.user(
            self.request,
            "~SN~FYOriginal text ~FRblocked~FY (%s), retrying with ScrapingBee: %s"
            % (blocked_response.status_code, url),
        )
        api_key = getattr(settings, "SCRAPINGBEE_API_KEY", None)
        if not api_key:
            logging.user(self.request, "~SN~FRScrapingBee API key not configured")
            return None
        try:
            validate_public_url(url)
        except UnsafeUrlError as e:
            logging.user(self.request, "~SN~FRScrapingBee original text URL rejected: %s" % e)
            return None
        if RScrapingBee.host_over_budget(url):
            # The same daily cap the feed fetcher honors, so one blocked site's Text views
            # cannot drain the plan. apps/statistics/rscrapingbee.py
            RScrapingBee.record_capped("original_text", url=url)
            logging.user(self.request, "~SN~FRScrapingBee original text skipped, host over daily credit cap")
            return None

        params = {
            "api_key": api_key,
            "url": url,
            "render_js": "false",
            "return_page_source": "true",
        }
        try:
            response = requests.get("https://app.scrapingbee.com/api/v1", params=params, timeout=15)
            RScrapingBee.record_response("original_text", response, url=url)
            if response.status_code == 200 and response.content:
                if is_blocked_response(response):
                    # The proxy reached the site but got a challenge page itself, which
                    # nothing downstream checks again; without this it would be cached as
                    # the article text the moment it outgrew the story summary.
                    logging.user(
                        self.request, "~SN~FRScrapingBee original text fetch returned a bot challenge page"
                    )
                    return None
                logging.user(
                    self.request,
                    "~SN~FGScrapingBee original text fetch succeeded: ~SB%s bytes" % len(response.content),
                )
                return ProxiedPage(
                    content=response.content,
                    encoding=response.encoding,
                    url=self.proxied_page_url(response, url),
                )
            logging.user(
                self.request,
                "~SN~FRScrapingBee original text fetch failed: status %s" % response.status_code,
            )
        except Exception as e:
            RScrapingBee.record("original_text", None, url=url)
            logging.user(
                self.request,
                "~SN~FRScrapingBee original text fetch error: %s" % redact_proxy_error(e, api_key),
            )
        return None

    def proxied_page_url(self, response, url):
        """The address the article was finally served from. ScrapingBee reports where the
        site redirected it in the Spb-resolved-url header; that is used when it is a public
        http(s) URL, otherwise the story link stands. Never the proxy request URL."""
        resolved = (response.headers.get("Spb-resolved-url") or "").strip()
        if not resolved or resolved == url:
            return url
        try:
            host = urlparse(resolved).hostname or ""
            if host.endswith("scrapingbee.com"):
                return url
            validate_public_url(resolved)
        except (UnsafeUrlError, ValueError):
            return url
        logging.user(self.request, "~SN~FYProxy followed a redirect to %s" % resolved)
        return resolved

    def process_content(
        self, content, title, url, image, skip_save=False, return_document=False, original_text_doc=None
    ):
        original_story_content = (
            self.story and self.story.story_content_z and zlib.decompress(self.story.story_content_z)
        )
        if not original_story_content:
            original_story_content = ""
        story_image_urls = self.story and self.story.image_urls
        if not story_image_urls:
            story_image_urls = []

        content = self.add_hero_image(content, story_image_urls)
        if content:
            content = self.rewrite_content(content, base_url=url)

        full_content_is_longer = False
        if self.feed and self.feed.is_newsletter:
            full_content_is_longer = True
        elif len(content) > len(original_story_content):
            full_content_is_longer = True

        if content and full_content_is_longer:
            if self.story and not skip_save:
                self.story.original_text_z = zlib.compress(smart_bytes(content))
                try:
                    self.story.save()
                except NotUniqueError as e:
                    logging.user(
                        self.request, ("~SN~FYFetched ~FGoriginal text~FY: %s" % (e)), warn_color=False
                    )
                    pass
            logging.user(
                self.request,
                (
                    "~SN~FYFetched ~FGoriginal text~FY: now ~SB%s bytes~SN vs. was ~SB%s bytes"
                    % (len(content), len(original_story_content))
                ),
                warn_color=False,
            )
        else:
            logging.user(
                self.request,
                (
                    "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: was ~SB%s bytes"
                    % (len(original_story_content))
                ),
                warn_color=False,
            )
            return

        if return_document:
            return dict(content=content, title=title, url=url, doc=original_text_doc, image=image)

        return content

    def add_hero_image(self, content, image_urls):
        # Need to have images in the original story to add to the text that may not have any images
        if not len(image_urls):
            return content

        content_soup = BeautifulSoup(content, features="lxml")

        content_imgs = content_soup.findAll("img")
        for img in content_imgs:
            if not img.get("src"):
                continue
            img_normalized = _normalize_image_url_for_dedup(img.get("src"))
            if not img_normalized:
                continue
            image_urls = [u for u in image_urls if _normalize_image_url_for_dedup(u) != img_normalized]

        if len(image_urls):
            image_content = f'<img src="{image_urls[0]}">'
            content = f"{image_content}\n {content}"

        return content

    def rewrite_content(self, content, base_url=None):
        # base_url is the address the page was actually served from (after any redirect the
        # proxy followed); the story link is the fallback. apps/rss_feeds/text_importer.py
        soup = BeautifulSoup(content, features="lxml")

        for noscript in soup.findAll("noscript"):
            if len(noscript.contents) > 0:
                noscript.replaceWith(noscript.contents[0])

        # Make relative image URLs absolute by modifying soup elements directly
        # (string replacement would corrupt absolute URLs that contain relative paths as substrings)
        for img in soup.findAll("img"):
            if "src" in img.attrs:
                src = img["src"]
                if not src.startswith(("http://", "https://", "//")):
                    img["src"] = urljoin(base_url or self.story_url, src)

        return str(soup)

    @timelimit(10)
    def fetch_request(self, use_mercury=True):
        headers = self.headers
        url = self.story_url

        try:
            validate_public_url(url)
        except UnsafeUrlError as e:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: %s" % e)
            return

        if use_mercury:
            mercury_api_key = getattr(settings, "MERCURY_PARSER_API_KEY", "abc123")
            headers["content-type"] = "application/json"
            headers["x-api-key"] = mercury_api_key
            domain = Site.objects.get_current().domain
            if "staging" in settings.SERVER_NAME:
                domain = "staging.newsblur.com"
            protocol = "https"
            if settings.DOCKERBUILD:
                domain = "haproxy"
                protocol = "http"
            url = f"{protocol}://{domain}/rss_feeds/original_text_fetcher?url={url}"

        try:
            request_get = requests.get if use_mercury else safe_requests_get
            r = request_get(url, headers=headers, timeout=15)
            if getattr(r, "connection", None):
                r.connection.close()
        except (
            UnsafeUrlError,
            AttributeError,
            SocketError,
            requests.ConnectionError,
            requests.models.MissingSchema,
            requests.sessions.InvalidSchema,
            requests.sessions.TooManyRedirects,
            requests.models.InvalidURL,
            requests.models.ChunkedEncodingError,
            requests.models.ContentDecodingError,
            requests.adapters.ReadTimeout,
            urllib3.exceptions.LocationValueError,
            LocationParseError,
            OpenSSLError,
            PyAsn1Error,
        ) as e:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal text~FY: %s" % e)
            return
        return r
