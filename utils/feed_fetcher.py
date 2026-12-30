"""Multi-process feed fetcher and story parser.

Dispatches feed update jobs across worker processes, fetches RSS/Atom feeds
via feedparser, parses and stores new stories, handles feed redirects and
errors, and computes intelligence scores after each fetch.
"""

import calendar
import copy
import datetime
import html
import multiprocessing
import time
import traceback

import django

django.setup()

import http
import http.client
import urllib.error
import urllib.parse
import urllib.request

http.client._MAXHEADERS = 10000

import random
import re
import ssl
import xml.sax
import zlib

import feedparser
import pymongo
import redis
import requests
from django.conf import settings
from django.core.cache import cache
from django.db import IntegrityError
from django.db.models import Exists, OuterRef
from redis.exceptions import LockError
from sentry_sdk import set_user

from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.notifications.tasks import QueueClassifierNotifications, QueueNotifications
from apps.push.models import PushSubscription
from apps.reader import feed_auth
from apps.reader.models import UserSubscription
from apps.rss_feeds.icon_importer import IconImporter
from apps.rss_feeds.models import (
    FETCH_LOCK_BLOCKING_SECONDS,
    FETCH_LOCK_DEFERRAL_SECONDS,
    FETCH_LOCK_TIMEOUT_SECONDS,
    Feed,
    MStory,
    feed_write_lock,
)
from apps.rss_feeds.page_importer import PageImporter
from apps.rss_feeds.text_importer import is_blocked_response
from apps.statistics.models import MAnalyticsFetcher, MStatistics
from apps.statistics.rscrapingbee import RScrapingBee
from apps.team.models import TeamReadRow

feedparser.sanitizer._HTMLSanitizer.acceptable_elements.update(["iframe"])
feedparser.sanitizer._HTMLSanitizer.acceptable_elements.update(["text"])
feedparser.sanitizer._BaseHTMLProcessor.elements_no_end_tag.update(
    ["line", "circle", "rect", "path", "polygon", "polyline", "ellipse", "use", "image"]
)

from bs4 import BeautifulSoup
from celery.exceptions import SoftTimeLimitExceeded
from django.utils import feedgenerator
from django.utils.encoding import DjangoUnicodeDecodeError, smart_str
from django.utils.html import linebreaks
from django.utils.http import http_date
from mongoengine import connect, connection
from qurl import qurl
from sentry_sdk import capture_exception, flush

from utils import json_functions as json
from utils import log as logging
from utils.bluesky_fetcher import enrich_bluesky_entries, is_bluesky_feed
from utils.facebook_fetcher import FacebookFetcher
from utils.feed_functions import (
    TimeoutError,
    is_youtube_feed_address,
    rewrite_openrss_to_feed_address,
    strip_underscore_from_feed_address,
    timelimit,
)
from utils.feedfinder_forman import FeedAuthenticationRequired
from utils.json_fetcher import JSONFetcher
from utils.kasaro import KASARO_SKIP_STATUSES, fetch_kasaro, scrapingbee_origin_status
from utils.reddit_fetcher import RedditFetcher, reddit_max_entries
from utils.story_functions import (
    extract_story_date,
    linkify,
    pre_process_story,
    strip_tags,
)
from utils.twitter_fetcher import (
    TwitterFetcher,
    charge_x_feed_commit,
    commit_x_feed_state,
    is_x_host,
    preload_x_fetch_options,
)
from utils.url_safety import (
    UnsafeUrlError,
    safe_http2_get,
    safe_requests_get,
    validate_public_url,
)
from utils.youtube_fetcher import YoutubeFetcher, YoutubeQuotaError


def preprocess_feed_encoding(raw_xml):
    """
    Fix for The Verge RSS feed encoding issues (and other feeds with similar problems).

    The Verge and other Vox Media sites often serve RSS feeds with special characters
    that were incorrectly encoded. This happens when UTF-8 bytes are misinterpreted
    as Latin-1/Windows-1252 characters and then HTML-encoded, resulting in garbled text
    like "Apple&acirc;&#128;&#153;s" instead of "Apple's" with a smart apostrophe.

    This function detects these patterns and reverses the process by:
    1. Unescaping the HTML entities (producing characters like â€™)
    2. Re-encoding as Latin-1 and decoding as UTF-8 to recover the original characters

    Args:
        raw_xml (str): The raw XML content fetched from the feed

    Returns:
        str: The corrected XML content with proper encoding
    """
    # Common indicators of misencoded UTF-8
    misencoding_indicators = [
        # Common UTF-8 double encoded patterns
        "&acirc;&#128;&#153;",  # Smart apostrophe (')
        "&acirc;&#128;&#147;",  # Em dash (—)
        "&acirc;&#128;&#148;",  # En dash (–)
        "&acirc;&#128;&#156;",  # Opening smart quote (")
        "&acirc;&#128;&#157;",  # Closing smart quote (")
        "&acirc;&#128;&#152;",  # Single opening quote (')
        "&acirc;&#128;&#153;",  # Single closing quote (')
        "&acirc;&#128;&#166;",  # Ellipsis (…)
        "&acirc;&#128;&#160;",  # Non-breaking space
        "&acirc;&#128;&#176;",  # Bullet point (•)
        "&acirc;&#128;&#174;",  # Registered trademark (®)
        "&acirc;&#128;&#169;",  # Copyright (©)
        # Additional patterns that indicate encoding issues
        "&Atilde;&copy;",  # é misencoded
        "&Atilde;&reg;",  # ® misencoded
        "&Atilde;&para;",  # ¶ misencoded
        "&Atilde;&sup2;",  # ² misencoded
        "&Atilde;&deg;",  # ° misencoded
        "&Aring;&frac12;",  # ½ misencoded
    ]

    # Check if any of the indicators are present
    needs_fixing = any(indicator in raw_xml for indicator in misencoding_indicators)

    if needs_fixing:
        try:
            # Step 1: HTML Unescaping - convert HTML entities to their literal characters
            # This will typically produce characters like â€™ in place of the intended smart apostrophe
            unescaped = html.unescape(raw_xml)

            # Step 2: Encoding Reinterpretation
            # Re-encode as Latin-1/Windows-1252 and decode as UTF-8
            # This "encoding shuffle" restores the original characters
            corrected = unescaped.encode("latin1").decode("utf-8", errors="replace")

            return corrected
        except (UnicodeError, AttributeError) as e:
            # If there's an error in the encoding correction, log it and return the original
            logging.debug("Error fixing feed encoding: %s" % str(e))
            return raw_xml

    # If no indicators are found, return the original XML
    return raw_xml


# from utils.feed_functions import mail_feed_error_to_admin


# Refresh feed code adapted from Feedjack.
# http://feedjack.googlecode.com

MAX_ENTRIES_TO_PROCESS = 100
MAX_ENTRIES_HIGH_VOLUME = 250
HIGH_VOLUME_FEED_URLS = ["arxiv.org"]  # Feeds that can handle more stories per fetch

FEED_OK, FEED_SAME, FEED_ERRPARSE, FEED_ERRHTTP, FEED_ERREXC = list(range(5))
# An archive page that finds the feed's merge lock held is tried again this many times, this
# far apart, before the archive walk stops at that page. utils/feed_fetcher.py
ARCHIVE_PAGE_LOCK_ATTEMPTS = 3
ARCHIVE_PAGE_LOCK_WAIT_SECONDS = 30
# A walk stopped at a locked page is queued again at most this many times within the window,
# so a feed whose lock stays taken can't keep queuing its own walk forever. utils/feed_fetcher.py
ARCHIVE_WALK_MAX_REQUEUES = 3
ARCHIVE_WALK_REQUEUE_WINDOW_SECONDS = 60 * 60 * 6
# The walk that queues the retry keeps going through the other page styles and holds the feed's
# walk lock until it finishes, at most the backfill task's time limit, which is also how long the
# lock lasts (apps/rss_feeds/models.py fill_out_archive_stories). A retry that arrived sooner
# would find the lock taken and exit without walking. utils/feed_fetcher.py
ARCHIVE_WALK_REQUEUE_DELAY_SECONDS = settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED + 60
# Counts a requeue and starts its window in one step, and gives a counter that somehow lost its
# expiry one again, so a feed's requeues can never be stopped for good. utils/feed_fetcher.py
ARCHIVE_WALK_REQUEUE_COUNT_SCRIPT = """
local requeues = redis.call('INCR', KEYS[1])
if redis.call('TTL', KEYS[1]) < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return requeues
"""

# Statuses a site uses to refuse a request because of its User-Agent rather than because the
# feed is gone: bugs.kde.org answers any UA carrying a desktop browser string with 403 (forum
# #13835). A fetch that ends in one of these after the fake-header retry is tried once more
# with the plain "NewsBlur Feed Fetcher" UA before the fetcher gives up or spends a proxy
# credit. 404 and 410 are not here: those are the feed being gone, and a third request for
# every dead feed would be waste. 429 is not here either: it asks us to back off.
# utils/feed_fetcher.py
BLOCKED_BY_USER_AGENT_STATUSES = (401, 403, 406, 451, 503)

# On these hosts the browser suffix in apps/rss_feeds/models.py consistently
# turns a working RSS request into a 403. Other hosts can earn a temporary preference.
PLAIN_USER_AGENT_HOSTS = {"mymodernmet.com", "dice.camp", "mastodon.macstories.net", "mastodon.gamedev.place"}

# Forbidden feeds are fetched through ScrapingBee, which bills a credit per successful
# request. Once a feed has failed this many fetches in a row (errors_since_good), the
# paid proxies are skipped, with a small chance to retry so a recovered feed is noticed.
# See FetchFeed.should_skip_paid_proxy.
SCRAPINGBEE_SKIP_AFTER_ERRORS = 3
SCRAPINGBEE_RETRY_CHANCE = 0.1

NO_UNDERSCORE_ADDRESSES = ["jwz"]

# Everything a broken or hostile server can make feedparser (and the urllib/http/ssl
# stack underneath it) raise while downloading and parsing a feed. These are feed
# problems, not NewsBlur bugs, so they're logged and recorded in fetch history rather
# than escalated to the generic handler in FetchFeed's caller, which reports to Sentry.
# http.client.HTTPException covers InvalidURL, BadStatusLine, IncompleteRead, and
# LineTooLong; ValueError covers the UnicodeEncodeError feedparser raises on lone
# surrogates in charrefs and the "Invalid IPv6 URL" from urlsplit. utils/feed_fetcher.py
FEEDPARSER_FETCH_ERRORS = (
    UnsafeUrlError,
    TypeError,
    ValueError,
    IndexError,
    KeyError,
    EOFError,
    MemoryError,
    urllib.error.URLError,
    http.client.HTTPException,
    ConnectionResetError,
    ssl.SSLError,
    zlib.error,
)


def feed_image_url(image):
    if isinstance(image, str):
        return image.strip()
    if isinstance(image, dict):
        for key in ("href", "url"):
            value = image.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def proxy_feed_body(url, response, feed=None):
    """Return XML for feedparser, including JSON feeds converted by utils/json_fetcher.py."""
    head = response.content[:4096].lstrip()
    if head.startswith((b"{", b"[")):
        try:
            return JSONFetcher(feed or Feed(feed_address=url)).fetch(url, response, require_feed=True)
        except (ValueError, TypeError, AttributeError, KeyError, OverflowError):
            return None
    if not re.search(rb"<(?:[\w.-]+:)?(?:rss|feed|rdf)\b", head, re.I):
        return None
    try:
        return smart_str(response.content)
    except UnicodeDecodeError:
        return response.text


def fetch_url_with_scrapingbee(url, direct_status=None):
    """Try ScrapingBee then Kasaro during discovery, before a Feed object exists."""
    api_key = getattr(settings, "SCRAPINGBEE_API_KEY", None)
    if not api_key:
        return None, None
    try:
        validate_public_url(url)
    except UnsafeUrlError as e:
        logging.debug("   ***> ScrapingBee standalone URL rejected: %s" % e)
        return None, None

    params = {
        "api_key": api_key,
        "url": url,
        "render_js": "false",
        "return_page_source": "true",
    }

    try:
        response = requests.get("https://app.scrapingbee.com/api/v1", params=params, timeout=15)
        RScrapingBee.record_response("discovery", response, url=url)
        if response.status_code == 200 and response.content and not is_blocked_response(response):
            body = proxy_feed_body(url, response)
            if body:
                return response.status_code, body
        if scrapingbee_origin_status(response) in KASARO_SKIP_STATUSES:
            return response.status_code, None
    except Exception as e:
        RScrapingBee.record("discovery", None, url=url)
        logging.debug("   ***> ScrapingBee standalone fetch error: %s" % type(e).__name__)

    if direct_status in KASARO_SKIP_STATUSES:
        return direct_status, None
    backup = fetch_kasaro(url, source="discovery")
    if backup is not None and backup.status_code == 200:
        return 200, proxy_feed_body(url, backup)
    return None, None


class FetchFeed:
    def __init__(self, feed_id, options):
        self.feed = Feed.get_by_id(feed_id)
        self.options = options
        self.fpf = None
        self.raw_feed = None
        self.plain_ua_recovery = None
        # Validators from whichever proxy returned the feed, see utils/feed_fetcher.py.
        self.proxy_validators = {}
        # Set by should_skip_paid_proxy when the host is over its daily credit cap, so the
        # forbidden fetch doesn't record an error for a fetch that was never attempted
        self.skipped_for_credit_cap = False
        # Set by should_skip_paid_proxy when the feed's only subscriber hasn't been seen in
        # a year (Feed.has_dormant_sole_subscriber), likewise never attempted
        self.skipped_for_dormant_subscriber = False
        # Deferred X API v2 timeline cursor and caller-denial flags (utils/twitter_fetcher.py).
        # Preload Postgres eligibility on the caller thread before @timelimit(45) starts a
        # daemon thread inside fetch().
        self.x_pending_commit = None
        self.x_skip_feed_update = False
        self.x_fetch_options = (
            preload_x_fetch_options(self.feed, self.options)
            if self.feed and is_x_host(self.feed.feed_address)
            else None
        )
        # Set by should_skip_paid_proxy when every subscriber has spent their share of the
        # plan for this billing period (RScrapingBee.users_over_budget), also never attempted
        self.skipped_for_user_budget = False
        # The subscribers a billed proxy fetch is charged to, looked up by should_skip_paid_proxy
        self.proxy_user_ids = None

    def prefer_plain_user_agent(self, address):
        host = urllib.parse.urlsplit(address).hostname
        if host in PLAIN_USER_AGENT_HOSTS:
            return True
        if not host or host.endswith(".tumblr.com") or "openrss.org" in host:
            return False
        try:
            return cache.get(f"plain-feed-ua:{host}", False)
        except redis.RedisError:
            return False

    def remember_plain_user_agent(self):
        # A 200 may be an HTML challenge, and a redirect may be another
        # publisher's feed. Only learn from a verified, same-host recovery.
        response = self.plain_ua_recovery
        if (
            response.status_code != 200
            or not self.fpf
            or not self.fpf.get("version")
            or not self.fpf.get("entries")
            or self.options.get("archive_page")
            or "text/html" in response.headers.get("Content-Type", "").lower()
        ):
            return
        host = urllib.parse.urlsplit(self.feed.feed_address).hostname
        if not host or urllib.parse.urlsplit(response.url).hostname != host:
            return
        try:
            cache.set(f"plain-feed-ua:{host}", True, timeout=7 * 86400)
        except redis.RedisError:
            logging.debug("   ***> Could not cache plain feed user agent for %s" % host)

    def openrss_corrected_address(self, address):
        """Rewrite a legacy Open RSS preview address to its actual /feed/ form.

        Open RSS serves a human-readable preview at the bare path and the real
        feed under /feed/. This returns the /feed/ address to fetch so we download
        the actual feed, and updates self.feed.feed_address in memory so the rest
        of fetch() (retries, JSON/forbidden checks) operate on the same address.
        The corrected address is persisted later by ProcessFeed.migrate_openrss_feed_address,
        since this FetchFeed instance is discarded after the download. See
        utils/feed_functions.py.
        """
        corrected = rewrite_openrss_to_feed_address(address)
        if corrected != address:
            logging.debug(
                "   ---> [%-30s] ~FBOpen RSS preview, fetching feed instead: ~SB%s~SN -> ~SB%s"
                % (self.feed.log_title[:30], address, corrected)
            )
            self.feed.feed_address = corrected
        return corrected

    @timelimit(45)
    def fetch(self):
        """
        Uses requests to download the feed, parsing it in feedparser. Will be storified later.
        """
        start = time.time()
        identity = self.get_identity()
        if self.options.get("archive_page", None):
            log_msg = "%2s ---> [%-30s] ~FYFetching feed (~FB%d~FY) ~BG~FMarchive page~ST~FY: ~SB%s" % (
                identity,
                self.feed.log_title[:30],
                self.feed.id,
                self.options["archive_page"],
            )
        else:
            log_msg = "%2s ---> [%-30s] ~FYFetching feed (~FB%d~FY), last update: %s" % (
                identity,
                self.feed.log_title[:30],
                self.feed.id,
                datetime.datetime.now() - self.feed.last_update,
            )
        logging.debug(log_msg)

        etag = self.feed.etag
        modified = self.feed.last_modified.utctimetuple()[:7] if self.feed.last_modified else None
        address = self.feed.feed_address

        # Self-correct legacy Open RSS feeds cached at the human-readable preview
        # path by fetching the actual /feed/ address instead. Like the 301/308
        # redirect below, the corrected feed_address is persisted by the normal
        # save flow that follows.
        corrected_address = self.openrss_corrected_address(address)
        if corrected_address != address:
            address = corrected_address
            # The /feed/ URL is a different resource than the cached preview, so
            # drop the preview's validators to force a fresh fetch.
            etag = None
            modified = None

        if self.options.get("force") or self.options.get("archive_page", None) or random.random() <= 0.01:
            self.options["force"] = True
            modified = None
            etag = None
            if self.options.get("archive_page", None) == "rfc5005" and self.options.get(
                "archive_page_link", None
            ):
                address = self.options["archive_page_link"]
            elif self.options.get("archive_page", None):
                address = qurl(address, add={self.options["archive_page_key"]: self.options["archive_page"]})
            # Don't use the underscore cache buster: https://forum.newsblur.com/t/jwz-feed-broken-hes-mad-about-url-parameters/10742/15
            # elif address.startswith("http") and not any(item in address for item in NO_UNDERSCORE_ADDRESSES):
            #     address = qurl(address, add={"_": random.randint(0, 10000)})
            logging.debug("   ---> [%-30s] ~FBForcing fetch: %s" % (self.feed.log_title[:30], address))
        elif not self.feed.fetched_once or not self.feed.known_good:
            modified = None
            etag = None

        if self.options.get("feed_xml"):
            logging.debug(
                "   ---> [%-30s] ~FM~BKFeed has been fat pinged. Ignoring fat: %s"
                % (self.feed.log_title[:30], len(self.options.get("feed_xml")))
            )

        if self.options.get("fpf"):
            self.fpf = self.options.get("fpf")
            logging.debug(
                "   ---> [%-30s] ~FM~BKFeed fetched in real-time with fat ping." % (self.feed.log_title[:30])
            )
            return FEED_OK, self.fpf

        try:
            clean_address = qurl(address, remove=["_"])
        except ValueError:
            clean_address = address

        try:
            if address.startswith("http"):
                validate_public_url(address)
        except UnsafeUrlError as e:
            logging.debug("   ***> [%-30s] ~FRUnsafe feed URL rejected: %s" % (self.feed.log_title[:30], e))
            self.feed.save_feed_history(401, "Unsafe URL", e)
            return FEED_ERRHTTP, None

        if self.feed.feed_address.startswith(feed_auth.PREFIX):
            try:
                self.fpf = feed_auth.refresh(self.feed)
                if not self.fpf:
                    raise FeedAuthenticationRequired
            except feed_auth.FeedFetchError as error:
                message = "Rate Limited (429)" if error.status_code == 429 else "Private feed unavailable"
                self.feed.save_feed_history(error.status_code, message)
                return FEED_ERRHTTP, None
            except FeedAuthenticationRequired:
                self.feed.save_feed_history(401, "Private feed sign-in required")
                return FEED_ERRHTTP, None
            return FEED_OK, self.fpf

        if is_youtube_feed_address(address):
            try:
                youtube_feed = self.fetch_youtube()
            except YoutubeQuotaError as e:
                # Record the quota failure so the feed backs off and the stall is
                # visible in fetch history instead of silently showing no stories.
                # The shared quota resets at midnight Pacific. utils/feed_fetcher.py
                logging.debug(
                    "   ***> [%-30s] ~FRYouTube API quota exceeded: %s" % (self.feed.log_title[:30], e)
                )
                self.feed.save_feed_history(429, "YouTube API quota exceeded")
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            except requests.RequestException as e:
                logging.debug(
                    "   ***> [%-30s] ~FRYouTube API request failed: %s" % (self.feed.log_title[:30], e)
                )
                self.feed.save_feed_history(503, "YouTube API request failed", e)
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            if not youtube_feed:
                logging.debug(
                    "   ***> [%-30s] ~FRYouTube fetch failed: %s." % (self.feed.log_title[:30], address)
                )
                self.feed.save_feed_history(404, "YouTube fetch failed")
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            # Apply encoding preprocessing to special feed content
            processed_youtube_feed = preprocess_feed_encoding(youtube_feed)
            if processed_youtube_feed != youtube_feed:
                logging.debug(
                    "   ---> [%-30s] ~FGApplied encoding correction to YouTube feed"
                    % (self.feed.log_title[:30])
                )
            self.fpf = feedparser.parse(processed_youtube_feed, sanitize_html=False)
        elif is_x_host(clean_address):
            twitter_fetcher = self.fetch_twitter(address)
            twitter_feed = twitter_fetcher["xml"]
            if twitter_fetcher["caller_denied"] or twitter_fetcher["fetch_skipped"]:
                # Ineligible caller or concurrent in-flight poll: leave shared feed health
                # and schedule untouched (utils/twitter_fetcher.py).
                self.x_skip_feed_update = True
                return FEED_SAME, None
            if twitter_fetcher["not_modified"]:
                self.feed.save_feed_history(304, "No new X posts")
                self.feed = self.feed.save()
                return FEED_SAME, None
            if twitter_fetcher["rate_limited"]:
                message = twitter_fetcher["error"] or "X API rate limit reached"
                logging.debug("   ***> [%-30s] ~FR%s" % (self.feed.log_title[:30], message))
                self.feed.save_feed_history(twitter_fetcher["status"] or 429, message)
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            if not twitter_feed:
                logging.debug("   ***> [%-30s] ~FRX fetch failed: %s" % (self.feed.log_title[:30], address))
                self.feed.save_feed_history(
                    twitter_fetcher["status"] or 404, twitter_fetcher["error"] or "X fetch failed"
                )
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            self.x_pending_commit = twitter_fetcher["pending_commit"]
            # Apply encoding preprocessing to special feed content
            processed_twitter_feed = preprocess_feed_encoding(twitter_feed)
            if processed_twitter_feed != twitter_feed:
                logging.debug(
                    "   ---> [%-30s] ~FGApplied encoding correction to X feed" % (self.feed.log_title[:30])
                )
            self.fpf = feedparser.parse(processed_twitter_feed)
        elif re.match(r"(.*?)facebook.com/\w+/?$", clean_address):
            facebook_feed = self.fetch_facebook()
            if not facebook_feed:
                logging.debug(
                    "   ***> [%-30s] ~FRFacebook fetch failed: %s" % (self.feed.log_title[:30], address)
                )
                return FEED_ERRHTTP, None
            # Apply encoding preprocessing to special feed content
            processed_facebook_feed = preprocess_feed_encoding(facebook_feed)
            if processed_facebook_feed != facebook_feed:
                logging.debug(
                    "   ---> [%-30s] ~FGApplied encoding correction to Facebook feed"
                    % (self.feed.log_title[:30])
                )
            self.fpf = feedparser.parse(processed_facebook_feed)
        elif re.match(r"(https?://)?(\w+\.)?reddit\.com/", clean_address):
            reddit_feed, reddit_rate_limited, reddit_http_error_status, reddit_error = self.fetch_reddit()
            if reddit_rate_limited:
                # The RedListen budget or per-minute limit is spent. Record the throttle
                # so the feed backs off and the stall is visible in fetch history, instead
                # of silently showing no new stories. See utils/reddit_fetcher.py.
                message = reddit_error or "Reddit API rate limit reached"
                logging.debug("   ***> [%-30s] ~FR%s" % (self.feed.log_title[:30], message))
                self.feed.save_feed_history(429, message)
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            if not reddit_feed:
                logging.debug(
                    "   ***> [%-30s] ~FRReddit fetch failed: %s" % (self.feed.log_title[:30], address)
                )
                self.feed.save_feed_history(
                    reddit_http_error_status or 404, reddit_error or "Reddit fetch failed"
                )
                self.feed = self.feed.save()
                return FEED_ERRHTTP, None
            # Apply encoding preprocessing to special feed content
            processed_reddit_feed = preprocess_feed_encoding(reddit_feed)
            if processed_reddit_feed != reddit_feed:
                logging.debug(
                    "   ---> [%-30s] ~FGApplied encoding correction to Reddit feed"
                    % (self.feed.log_title[:30])
                )
            self.fpf = feedparser.parse(processed_reddit_feed)
        elif self.feed.is_forbidden:
            # 10% chance to turn off is_forbidden flag and fetch normally,
            # ensuring we constantly re-check whether is_forbidden is still necessary
            if random.random() <= 0.1:
                logging.debug(
                    "   ---> [%-30s] ~FG~SBTurning off forbidden flag (~FB10%%~FG chance) and fetching normally"
                    % (self.feed.log_title[:30])
                )
                self.feed.is_forbidden = False
                self.feed = self.feed.save()
                # Skip this branch and continue with normal fetch flow
            else:
                # Regular forbidden feed fetch
                forbidden_status, forbidden_feed = self.fetch_forbidden()
                if forbidden_status == 304:
                    logging.debug(
                        "   ---> [%-30s] ~FGForbidden feed not modified (304)" % (self.feed.log_title[:30])
                    )
                    self.feed = self.feed.save()
                    self.feed.save_feed_history(304, "Not modified")
                    return FEED_SAME, None
                if not forbidden_feed or not forbidden_status:
                    logging.debug(
                        "   ***> [%-30s] ~FRForbidden feed fetch failed: %s"
                        % (self.feed.log_title[:30], address)
                    )
                    # Record the failure so errors_since_good grows and the feed backs off
                    # instead of spending a proxy credit at its normal cadence forever.
                    # Enough of these in a row also stop the paid proxy, see fetch_forbidden.
                    # A host over its daily credit cap, or a feed nobody active reads, wasn't
                    # attempted at all, so it just waits for its next scheduled fetch.
                    if not (
                        self.skipped_for_credit_cap
                        or self.skipped_for_dormant_subscriber
                        or self.skipped_for_user_budget
                    ):
                        self.feed.save_feed_history(forbidden_status or 500, "Forbidden feed fetch failed")
                    return FEED_ERRHTTP, None
                # Apply encoding preprocessing to special feed content
                processed_forbidden_feed = preprocess_feed_encoding(forbidden_feed)
                if processed_forbidden_feed != forbidden_feed:
                    logging.debug(
                        "   ---> [%-30s] ~FGApplied encoding correction to forbidden feed"
                        % (self.feed.log_title[:30])
                    )
                try:
                    self.fpf = feedparser.parse(processed_forbidden_feed)
                except FEEDPARSER_FETCH_ERRORS as e:
                    logging.debug(
                        "   ***> [%-30s] ~FRForbidden feed parse error: %s" % (self.feed.log_title[:30], e)
                    )
                self.inject_proxy_validators(forbidden_status)

        direct_timeout = None
        blocked_retry_status = None
        raw_feed = None
        if not self.fpf:
            try:
                self.plain_ua_recovery = None
                plain_first = self.prefer_plain_user_agent(address)
                headers = self.feed.fetch_headers(plain=plain_first)
                if etag:
                    headers["If-None-Match"] = etag
                if modified:
                    # format into an RFC 1123-compliant timestamp. We can't use
                    # time.strftime() since the %a and %b directives can be affected
                    # by the current locale, but RFC 2616 states that dates must be
                    # in English.
                    short_weekdays = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                    months = [
                        "Jan",
                        "Feb",
                        "Mar",
                        "Apr",
                        "May",
                        "Jun",
                        "Jul",
                        "Aug",
                        "Sep",
                        "Oct",
                        "Nov",
                        "Dec",
                    ]
                    modified_header = "%s, %02d %s %04d %02d:%02d:%02d GMT" % (
                        short_weekdays[modified[6]],
                        modified[2],
                        months[modified[1] - 1],
                        modified[0],
                        modified[3],
                        modified[4],
                        modified[5],
                    )
                    headers["If-Modified-Since"] = modified_header
                if etag or modified:
                    headers["A-IM"] = "feed"
                upgraded_to_https = False
                # A plain http address can still recover through the HTTPS probe below.
                plain_http_address = address.startswith("http://") and not self.options.get("archive_page")
                try:
                    raw_feed = safe_requests_get(address, headers=headers, timeout=15)
                except (requests.Timeout, TimeoutError) as e:
                    # utils/feed_fetcher.py: allow one free retry after the 15s timeout.
                    # At 10s it leaves room for the 15s proxy within the 45s worker limit.
                    if self.options.get("archive_page") or "openrss.org" in address:
                        raise
                    direct_timeout = e
                    raw_feed = None
                except (UnsafeUrlError, requests.adapters.ConnectionError):
                    raw_feed = None
                refused_http1 = raw_feed is not None and raw_feed.status_code == 426
                # The direct retries further down switch to HTTP/2 once the site has answered
                # over it, or each of them would get the same 426 and hide the real status.
                direct_get = safe_requests_get
                retry_address = self.feed.feed_address
                if refused_http1 and not plain_http_address and raw_feed.url.startswith("https://"):
                    # Forum #13858: dumbingofage.com answers every HTTP/1.1 request with 426
                    # Upgrade Required and serves the feed only over HTTP/2, which requests
                    # can't speak. Retry the same request once over HTTP/2 with the same
                    # headers, so a 304 or a 200 there is handled like any other fetch. If the
                    # HTTP/2 retry fails too, the 426 stays and the usual retries run. httpx
                    # speaks HTTP/2 only over TLS, so this needs the 426 to have come over
                    # https; a plain http address goes to the https probe below instead,
                    # since a 426 on plain http is the server asking for TLS.
                    # utils/feed_fetcher.py
                    try:
                        raw_feed = safe_http2_get(address, headers=headers, timeout=15)
                        direct_get = safe_http2_get
                        logging.debug(
                            "   ---> [%-30s] ~FBHTTP/1.1 refused with 426, retry over %s answered %s"
                            % (
                                self.feed.log_title[:30],
                                getattr(raw_feed, "http_version", "HTTP/2"),
                                raw_feed.status_code,
                            )
                        )
                    except (UnsafeUrlError, requests.RequestException, TimeoutError) as e:
                        logging.debug(
                            "   ***> [%-30s] ~FRHTTP/1.1 refused with 426 and HTTP/2 failed: %s"
                            % (self.feed.log_title[:30], e)
                        )
                if (raw_feed is None or refused_http1) and plain_http_address:
                    # Forum #13830: rss.cbc.ca dropped port 80 with no redirect, so every
                    # http:// subscription went quiet. When the http address won't connect at
                    # all, try the same path over https before the fake-header retry. A live
                    # feed there is tagged on fpf (after parsing proves it is a feed) so
                    # ProcessFeed.migrate_https_feed_address persists the https address.
                    # Archive fetches are skipped: their address is a history page, not the
                    # feed. The probe is unconditional so a healthy https copy can't answer
                    # 304 and look dead. An http address refused with 426 (forum #13858) gets
                    # the same probe over HTTP/2, since the site already refused HTTP/1.1.
                    # utils/feed_fetcher.py
                    https_address = "https://" + address[len("http://") :]
                    probe_headers = {
                        name: value
                        for name, value in headers.items()
                        if name not in ("If-None-Match", "If-Modified-Since", "A-IM")
                    }
                    fetch_https = safe_http2_get if refused_http1 else safe_requests_get
                    try:
                        https_feed = fetch_https(
                            https_address, headers=probe_headers, timeout=10 if direct_timeout else 15
                        )
                    except (UnsafeUrlError, requests.RequestException, TimeoutError):
                        https_feed = None
                    if self.https_probe_is_a_feed(https_feed, https_address):
                        logging.debug(
                            "   ---> [%-30s] ~FBhttp address is dead, https answered: ~SB%s"
                            % (self.feed.log_title[:30], https_address)
                        )
                        raw_feed = https_feed
                        address = https_address
                        upgraded_to_https = True
                    elif direct_timeout:
                        # utils/feed_fetcher.py: a missing HTTPS copy says nothing about the HTTP
                        # feed. Only a rate limit or a block should affect how we retry the original.
                        status = https_feed.status_code if https_feed is not None else None
                        if status != 429 and status not in BLOCKED_BY_USER_AGENT_STATUSES:
                            raise direct_timeout
                        raw_feed = https_feed
                    elif https_feed is not None:
                        logging.debug(
                            "   ---> [%-30s] ~FYhttps answered without a feed, keeping the usual retries: %s"
                            % (self.feed.log_title[:30], https_address)
                        )
                        if refused_http1:
                            # The http address refused HTTP/1.1 and the https copy answered over
                            # HTTP/2, just not with a feed (a 403 for the browser UA, say). The
                            # http address can only ever answer 426, so the UA retries go to the
                            # https copy over HTTP/2. Its address is saved only when a retry
                            # there parses to a feed with stories, see the upgraded_to_https
                            # gate below.
                            direct_get = safe_http2_get
                            retry_address = https_address
                            address = https_address
                            upgraded_to_https = True
                elif direct_timeout:
                    raw_feed = direct_get(address, headers=self.feed.fetch_headers(fake=True), timeout=10)
                if direct_timeout and raw_feed.status_code >= 400:
                    status = raw_feed.status_code
                    if status not in BLOCKED_BY_USER_AGENT_STATUSES:
                        self.feed.save_feed_history(
                            status, "Rate Limited (429)" if status == 429 else "HTTP Error"
                        )
                        return FEED_ERRHTTP, None
                    blocked_retry_status = status
                if raw_feed and raw_feed.status_code == 304:
                    logging.debug("   ---> [%-30s] ~FGFeed not modified (304)" % (self.feed.log_title[:30]))
                    self.feed = self.feed.save()
                    self.feed.save_feed_history(304, "Not modified")
                    return FEED_SAME, None
                # A requests.Response is falsy for any 4xx or 5xx, so these branches test
                # for None: with plain truthiness a real 429 fell through to the timeout
                # branch below and got the fake-header retry it is meant to be spared.
                if not direct_timeout and (
                    raw_feed is None
                    or raw_feed.status_code >= 400
                    or (
                        raw_feed.status_code == 202
                        and not raw_feed.content
                        and not self.options.get("archive_page")
                    )
                ):
                    # Handle 429 rate limiting specially - don't retry immediately
                    if raw_feed is not None and raw_feed.status_code == 429:
                        logging.debug(
                            "   ***> [%-30s] ~FRFeed fetch was 429 rate limited, respecting backoff: %s"
                            % (self.feed.log_title[:30], raw_feed.headers)
                        )
                        # Don't retry with fake user agent for 429 - respect the rate limit
                        # The Retry-After header will be processed below if present
                    elif raw_feed is not None:
                        if "openrss.org" in self.feed.feed_address:
                            logging.debug(
                                "   ***> [%-30s] ~FRopenrss.org feed returned %s, skipping fake UA retry"
                                % (self.feed.log_title[:30], raw_feed.status_code)
                            )
                        else:
                            logging.debug(
                                "   ***> [%-30s] ~FRFeed fetch was %s status code, trying fake user agent: %s"
                                % (self.feed.log_title[:30], raw_feed.status_code, raw_feed.headers)
                            )
                            raw_feed = direct_get(
                                retry_address,
                                headers=self.feed.fetch_headers(fake=True),
                                timeout=15,
                            )
                    else:
                        if "openrss.org" in self.feed.feed_address:
                            logging.debug(
                                "   ***> [%-30s] ~FRopenrss.org feed timed out, skipping retries: %s"
                                % (self.feed.log_title[:30], address)
                            )
                        else:
                            logging.debug(
                                "   ***> [%-30s] ~FRJson feed fetch timed out, trying fake headers: %s"
                                % (self.feed.log_title[:30], address)
                            )
                            raw_feed = direct_get(
                                retry_address,
                                headers=self.feed.fetch_headers(fake=True),
                                timeout=15,
                            )

                    if (
                        raw_feed is not None
                        and raw_feed.status_code in BLOCKED_BY_USER_AGENT_STATUSES
                        and "openrss.org" not in self.feed.feed_address
                    ):
                        # Keep the same three attempts when a site's preference changes.
                        # Forum #13835 needs the plain UA, while another feed on the same
                        # host may still need the default one. utils/feed_fetcher.py
                        logging.debug(
                            "   ***> [%-30s] ~FRFeed fetch returned %s, trying the %s user agent"
                            % (
                                self.feed.log_title[:30],
                                raw_feed.status_code,
                                "default" if plain_first else "plain",
                            )
                        )
                        raw_feed = direct_get(
                            retry_address,
                            headers=self.feed.fetch_headers(plain=not plain_first),
                            timeout=15,
                        )
                        if not plain_first:
                            self.plain_ua_recovery = raw_feed

                # Detect bot challenge pages (e.g., Anubis) that return 200 + text/html
                # instead of RSS/XML. The fake browser UA in our default User-Agent
                # triggers these challenges, so retry with just the plain NewsBlur UA.
                if raw_feed and raw_feed.status_code == 200:
                    response_ct = raw_feed.headers.get("Content-Type", "").lower()
                    if "text/html" in response_ct:
                        body_preview = raw_feed.text[:2000].lower()
                        is_bot_challenge = (
                            "not a bot" in body_preview
                            or "anubis" in body_preview
                            or "checking your browser" in body_preview
                            or "cf-browser-verification" in body_preview
                        )
                        if is_bot_challenge and not plain_first and self.plain_ua_recovery is None:
                            if direct_timeout:
                                raise direct_timeout
                            logging.debug(
                                "   ***> [%-30s] ~FRBot challenge page detected, retrying without browser UA suffix"
                                % (self.feed.log_title[:30])
                            )
                            raw_feed = direct_get(
                                retry_address,
                                headers=self.feed.fetch_headers(plain=True),
                                timeout=15,
                            )
                            self.plain_ua_recovery = raw_feed

                json_feed_content_type = any(
                    json_feed in raw_feed.headers.get("Content-Type", "")
                    for json_feed in ["application/feed+json", "application/json"]
                )
                if raw_feed.content and json_feed_content_type and raw_feed.status_code < 400:
                    # JSON Feed
                    json_feed = self.fetch_json_feed(address, raw_feed)
                    if not json_feed:
                        logging.debug(
                            "   ***> [%-30s] ~FRJSON fetch failed: %s" % (self.feed.log_title[:30], address)
                        )
                        return FEED_ERRHTTP, None
                    # Apply encoding preprocessing to JSON feed content
                    processed_json_feed = preprocess_feed_encoding(json_feed)
                    if processed_json_feed != json_feed:
                        logging.debug(
                            "   ---> [%-30s] ~FGApplied encoding correction to JSON feed"
                            % (self.feed.log_title[:30])
                        )
                    self.fpf = feedparser.parse(processed_json_feed)
                    # Inject HTTP metadata for JSON feeds too
                    self.fpf["status"] = raw_feed.status_code
                    etag_header = raw_feed.headers.get("ETag")
                    if etag_header:
                        self.fpf["etag"] = etag_header
                    modified_header = raw_feed.headers.get("Last-Modified")
                    if modified_header:
                        self.fpf["modified"] = modified_header
                elif raw_feed.content and raw_feed.status_code < 400:
                    # Normalize header keys to lowercase for feedparser compatibility
                    # feedparser 6.0.12 has a bug where it does case-sensitive lookups for 'content-type'
                    response_headers = {k.lower(): v for k, v in raw_feed.headers.items()}
                    response_headers["content-location"] = raw_feed.url

                    # Fix encoding detection: if Content-Type doesn't specify charset, default to UTF-8
                    # This prevents feedparser from incorrectly guessing Windows-1252
                    content_type = response_headers.get("content-type", "")
                    if content_type and "charset" not in content_type.lower():
                        # Add UTF-8 charset to help feedparser detect encoding correctly
                        response_headers["content-type"] = f"{content_type}; charset=utf-8"

                    # Decode the raw bytes as UTF-8 (smart_str defaults to UTF-8 for bytes).
                    # A feed in another encoding (ISO-8859-1, Windows-1251) is not valid UTF-8:
                    # hand feedparser the raw bytes so it honors the XML declaration and the
                    # HTTP charset itself, instead of falling out to the feedparser URL
                    # fallback, which cannot reach a feed that only answers over https
                    # (forum #13830). utils/feed_fetcher.py
                    try:
                        self.raw_feed = smart_str(raw_feed.content)
                    except (UnicodeDecodeError, DjangoUnicodeDecodeError):
                        self.raw_feed = None

                    if self.raw_feed is not None:
                        # Preprocess feed to fix encoding issues before parsing with feedparser
                        processed_feed = preprocess_feed_encoding(self.raw_feed)
                        if processed_feed != self.raw_feed:
                            logging.debug(
                                "   ---> [%-30s] ~FGApplied encoding correction to feed with misencoded HTML entities"
                                % (self.feed.log_title[:30])
                            )
                        self.fpf = feedparser.parse(processed_feed, response_headers=response_headers)
                    else:
                        self.fpf = feedparser.parse(raw_feed.content, response_headers=response_headers)
                        detected = self.fpf.get("encoding") or "utf-8"
                        logging.debug(
                            "   ---> [%-30s] ~FBFeed is not UTF-8, parsed raw bytes as %s"
                            % (self.feed.log_title[:30], detected)
                        )
                        self.raw_feed = raw_feed.content.decode(detected, errors="replace")

                    # When feedparser parses content (not a URL), it doesn't set status/etag/modified.
                    # Inject these from the requests response so compare_feed_attribute_changes preserves them.
                    self.fpf["status"] = raw_feed.status_code
                    etag_header = raw_feed.headers.get("ETag")
                    if etag_header:
                        self.fpf["etag"] = etag_header
                    modified_header = raw_feed.headers.get("Last-Modified")
                    if modified_header:
                        self.fpf["modified"] = modified_header
                    if raw_feed.url != address:
                        self.fpf["href"] = raw_feed.url

                    if self.options["verbose"]:
                        logging.debug(
                            " ---> [%-30s] ~FBFeed fetch status %s: %s length / %s"
                            % (
                                self.feed.log_title[:30],
                                raw_feed.status_code,
                                len(raw_feed.content),
                                raw_feed.headers,
                            )
                        )
                # Only a parsed feed with stories earns the address migration, whether it came
                # through the JSON or the XML branch. A 200 that parses to no entries (an error
                # document, a landing page) is never saved as the feed's address.
                if upgraded_to_https and self.fpf and self.fpf.entries:
                    self.fpf["href"] = address
                    self.fpf["upgraded_to_https"] = True
            except (requests.Timeout, TimeoutError) as e:
                direct_timeout = e
            except Exception as e:
                logging.debug(
                    "   ***> [%-30s] ~FRFeed failed to fetch with request, trying feedparser: %s"
                    % (self.feed.log_title[:30], str(e))
                )
                # raise e

        if self.plain_ua_recovery is not None:
            self.remember_plain_user_agent()

        # utils/feed_fetcher.py: feedparser's URL retries have no request timeout. After a
        # direct timeout they can use up all 45 seconds before the budgeted proxy runs.
        force_fp = self.options.get("force_fp")
        allow_url_fetch = "openrss.org" not in address and (force_fp or not direct_timeout)
        if (not self.fpf or force_fp) and allow_url_fetch:
            try:
                # Only HTTP(S) addresses can be SSRF vectors. Non-HTTP addresses
                # (e.g. local file paths in test fixtures) are read directly by
                # feedparser and must skip validation, matching the guard above.
                if address.startswith("http"):
                    validate_public_url(address)
                # When feedparser fetches the URL itself, we cannot preprocess the content first
                # We'll have to rely on feedparser's built-in handling here
                self.fpf = feedparser.parse(address, agent=self.feed.user_agent, etag=etag, modified=modified)
            except FEEDPARSER_FETCH_ERRORS + (TimeoutError,) as e:
                logging.debug("   ***> [%-30s] ~FRFeed fetch error: %s" % (self.feed.log_title[:30], e))
                pass

        if not self.fpf and allow_url_fetch:
            try:
                logging.debug(
                    "   ***> [%-30s] ~FRTurning off headers: %s" % (self.feed.log_title[:30], address)
                )
                # Only HTTP(S) addresses can be SSRF vectors. Non-HTTP addresses
                # (e.g. local file paths in test fixtures) are read directly by
                # feedparser and must skip validation, matching the guard above.
                if address.startswith("http"):
                    validate_public_url(address)
                # Another direct URL fetch that bypasses our preprocessing
                self.fpf = feedparser.parse(address, agent=self.feed.user_agent)
            except FEEDPARSER_FETCH_ERRORS as e:
                logging.debug("   ***> [%-30s] ~FRFetch failed: %s." % (self.feed.log_title[:30], e))

        # The Seattle Times can return HTTP 202 with zero bytes. feedparser's URL fetch
        # still returns a truthy result with headers and status, but only sets version
        # once it has a body to parse. A real RSS feed with no stories is still valid.
        # Without this check ProcessFeed records 200 OK. See utils/feed_fetcher.py.
        empty_accepted = self.fpf and self.fpf.get("status") == 202 and "version" not in self.fpf
        if empty_accepted or (direct_timeout and not self.fpf):
            # The proxy would fetch the front page instead of the requested archive page.
            if self.options.get("archive_page"):
                return FEED_ERRHTTP, None
            self.fpf = None

        # feedparser also returns a truthy document for a 403. Give the first block
        # the same retries as a known forbidden feed. Keep the original for ProcessFeed
        # to record when neither provider recovers it. utils/feed_fetcher.py
        forbidden = self.fpf and self.fpf.get("status") == 403 and not self.options.get("archive_page")
        if (not self.fpf or forbidden) and not self.should_skip_paid_proxy():
            original = self.fpf
            logging.debug(
                "   ***> [%-30s] ~FYAll fetch methods failed, trying paid proxies" % self.feed.log_title[:30]
            )
            direct_status = raw_feed.status_code if raw_feed is not None else None
            proxy_status, proxy_body = self.fetch_with_proxies(direct_status=direct_status)
            if proxy_status == 304:
                # The proxy reached the site and the feed hasn't changed while every direct
                # fetch failed, so the site is blocking us: remember that and skip the parse.
                if not self.feed.is_forbidden:
                    self.feed = self.feed.set_is_forbidden()
                self.feed.save_feed_history(304, "Not modified")
                return FEED_SAME, None
            if proxy_status == 200 and proxy_body:
                processed_body = preprocess_feed_encoding(proxy_body)
                try:
                    self.fpf = feedparser.parse(processed_body)
                except FEEDPARSER_FETCH_ERRORS as e:
                    logging.debug("   ***> [%-30s] ~FRProxy parse error: %s" % (self.feed.log_title[:30], e))
                    self.fpf = None
                self.inject_proxy_validators(proxy_status)
                if self.fpf and (
                    self.fpf.entries or getattr(self.fpf.feed, "title", None) or self.fpf.version
                ):
                    if not self.feed.is_forbidden:
                        self.feed = self.feed.set_is_forbidden()
                    logging.debug("   ---> [%-30s] ~FGProxy fallback succeeded" % self.feed.log_title[:30])
                else:
                    self.fpf = original

        if not self.fpf:
            if empty_accepted:
                self.feed.save_feed_history(202, "Empty feed response")
            elif blocked_retry_status:
                self.feed.save_feed_history(blocked_retry_status, "HTTP Error")
            elif direct_timeout:
                self.feed.save_feed_history(505, "Timeout")
            return FEED_ERRHTTP, None

        logging.debug(
            "   ---> [%-30s] ~FYFeed fetch in ~FM%.4ss" % (self.feed.log_title[:30], time.time() - start)
        )

        return FEED_OK, self.fpf

    def get_identity(self):
        identity = "X"

        current_process = multiprocessing.current_process()
        if current_process._identity:
            identity = current_process._identity[0]

        return identity

    def fetch_twitter(self, address=None):
        # Preserve 304 not-modified, caller-denial, throttling, HTTP errors and pending cursor
        # commit so the caller commits since_id only after stories are stored.
        # See utils/twitter_fetcher.py.
        opts = self.x_fetch_options if self.x_fetch_options is not None else self.options
        twitter_fetcher = TwitterFetcher(self.feed, opts)
        twitter_feed = twitter_fetcher.fetch(address)
        return {
            "xml": twitter_feed,
            "not_modified": twitter_fetcher.not_modified,
            "caller_denied": twitter_fetcher.caller_denied,
            "fetch_skipped": twitter_fetcher.fetch_skipped,
            "rate_limited": twitter_fetcher.rate_limited,
            "status": twitter_fetcher.http_error_status,
            "error": twitter_fetcher.error_message,
            "pending_commit": twitter_fetcher.pending_state_commit,
        }

    def fetch_facebook(self):
        facebook_fetcher = FacebookFetcher(self.feed, self.options)
        return facebook_fetcher.fetch()

    def fetch_reddit(self):
        # Preserve HTTP errors, throttling and the reason for fetch history. See utils/reddit_fetcher.py.
        reddit_fetcher = RedditFetcher(self.feed, self.options)
        reddit_feed = reddit_fetcher.fetch()
        return (
            reddit_feed,
            reddit_fetcher.rate_limited,
            reddit_fetcher.http_error_status,
            reddit_fetcher.error_message,
        )

    def fetch_json_feed(self, address, headers):
        json_fetcher = JSONFetcher(self.feed, self.options)
        return json_fetcher.fetch(address, headers)

    def https_probe_is_a_feed(self, response, address):
        """The https probe in fetch() is adopted only when its body parses to a feed with
        at least one story. A 200 that merely looks like a feed (an XML or JSON error
        document) is left alone so the fake-header, feedparser, and proxy retries still run
        for the http address, and a JSON error object never reaches JSONFetcher's Atom
        conversion with a bare version and no items. utils/feed_fetcher.py
        """
        if not self.https_probe_looks_like_a_feed(response):
            return False
        content_type = (response.headers.get("Content-Type") or "").lower()
        try:
            if "json" in content_type:
                body = self.fetch_json_feed(address, response)
                if not body:
                    return False
                parsed = feedparser.parse(preprocess_feed_encoding(body))
            else:
                # Raw bytes, so feedparser honors the feed's own encoding declaration; a
                # UTF-8 decode here would reject every valid ISO-8859-1 feed.
                parsed = feedparser.parse(response.content)
        except Exception as e:
            logging.debug(
                "   ***> [%-30s] ~FRhttps probe did not parse as a feed: %s" % (self.feed.log_title[:30], e)
            )
            return False
        return bool(parsed and parsed.entries)

    @staticmethod
    def https_probe_looks_like_a_feed(response):
        """Cheap gate for the https probe in fetch(): a 200 with a feed-ish content type or
        body. Keeps an https landing page or error page from replacing the dead http fetch,
        so the usual fake-header and proxy retries still run for it. The parsed result is
        checked again before the address is tagged for migration. utils/feed_fetcher.py
        """
        if response is None or response.status_code != 200 or not response.content:
            return False
        content_type = (response.headers.get("Content-Type") or "").lower()
        if any(marker in content_type for marker in ("xml", "rss", "atom", "json")):
            return True
        head = response.content.lstrip()[:200].lower()
        return head.startswith(b"<?xml") or b"<rss" in head or b"<feed" in head or head.startswith(b"{")

    def fetch_youtube(self):
        youtube_fetcher = YoutubeFetcher(self.feed, self.options)
        return youtube_fetcher.fetch()

    def proxy_request_headers(self):
        """Ask for the full feed on a forced refresh, otherwise reuse the site's validators."""
        headers = {}
        if self.options.get("force"):
            return headers
        if self.feed.etag:
            headers["If-None-Match"] = self.feed.etag
        if self.feed.last_modified:
            headers["If-Modified-Since"] = http_date(calendar.timegm(self.feed.last_modified.utctimetuple()))
        return headers

    def fetch_scrapingbee(self, js_scrape=False):
        url = "https://app.scrapingbee.com/api/v1"
        try:
            validate_public_url(self.feed.feed_address)
        except UnsafeUrlError as e:
            logging.debug(
                "   ***> [%-30s] ~FRScrapingBee target URL rejected: %s" % (self.feed.log_title[:30], e)
            )
            return None, None
        params = {
            "api_key": settings.SCRAPINGBEE_API_KEY,
            "url": self.feed.feed_address,
            "render_js": "true" if js_scrape else "false",
            "return_page_source": "true",
        }

        # ScrapingBee strips the spb- prefix before forwarding headers. utils/feed_fetcher.py
        headers = {"spb-" + name.lower(): value for name, value in self.proxy_request_headers().items()}
        if headers:
            params["forward_headers"] = "true"

        logging.debug(
            "   ***> [%-30s] ~FRForbidden feed fetch with ScrapingBee%s: %s"
            % (self.feed.log_title[:30], " (JS enabled)" if js_scrape else "", self.feed.loggable_address)
        )

        try:
            response = requests.get(url, params=params, headers=headers, timeout=15)
            status_code = self.scrapingbee_status(response)
            RScrapingBee.record(
                "feed",
                status_code,
                url=self.feed.feed_address,
                credits=RScrapingBee.credits_for_response(response),
                user_ids=self.proxy_user_ids,
            )

            # The site's own ETag / Last-Modified come back prefixed with Spb-. Keep them so
            # inject_proxy_validators can put them on the parsed feed and the next fetch can
            # send them back as If-None-Match / If-Modified-Since.
            self.proxy_validators = {}
            if response.headers.get("Spb-etag"):
                self.proxy_validators["etag"] = response.headers.get("Spb-etag")
            if response.headers.get("Spb-last-modified"):
                self.proxy_validators["modified"] = response.headers.get("Spb-last-modified")

            if status_code == 304:
                logging.debug(
                    "   ***> [%-30s] ~FGScrapingBee returned 304 Not Modified" % (self.feed.log_title[:30],)
                )
                return status_code, None

            if status_code != 200:
                site_status = scrapingbee_origin_status(response)
                logging.debug(
                    "   ***> [%-30s] ~FRScrapingBee fetch failed with status %s%s"
                    % (
                        self.feed.log_title[:30],
                        status_code,
                        " (site returned %s)" % site_status if site_status else "",
                    )
                )
                return site_status, None

            if is_blocked_response(response):
                logging.debug("   ***> [%-30s] ~FRScrapingBee bot challenge" % self.feed.log_title[:30])
                return 403, None
            body = proxy_feed_body(self.feed.feed_address, response, self.feed)
            if not body:
                logging.debug(
                    "   ***> [%-30s] ~FRScrapingBee did not return a feed" % (self.feed.log_title[:30],)
                )
                return None, None

            logging.debug(
                "   ***> [%-30s] ~FGScrapingBee fetch succeeded: %s bytes"
                % (self.feed.log_title[:30], len(body))
            )
            return response.status_code, body
        except Exception as e:
            RScrapingBee.record("feed", None, url=self.feed.feed_address)
            logging.debug(
                "   ***> [%-30s] ~FRScrapingBee error: %s" % (self.feed.log_title[:30], type(e).__name__)
            )
            return None, None

    def fetch_kasaro(self):
        response = fetch_kasaro(
            self.feed.feed_address, source="feed", headers=self.proxy_request_headers(), feed=self.feed
        )
        if response is None:
            return None, None
        if response.status_code == 304:
            return 304, None

        # An error page from ScrapingBee can have its own ETag. Only save validators
        # from the response that supplied the feed. utils/feed_fetcher.py
        self.proxy_validators = {
            "etag": response.headers.get("ETag"),
            "modified": response.headers.get("Last-Modified"),
        }
        body = proxy_feed_body(self.feed.feed_address, response, self.feed)
        return (200, body) if body else (None, None)

    def fetch_with_proxies(self, direct_status=None, js_scrape=False):
        status, body = self.fetch_scrapingbee(js_scrape=js_scrape)
        if body or status == 304 or self.options.get("archive_page"):
            return status, body
        if status in KASARO_SKIP_STATUSES or direct_status in KASARO_SKIP_STATUSES:
            return status, body
        backup_status, backup_body = self.fetch_kasaro()
        return backup_status or status, backup_body

    @staticmethod
    def scrapingbee_status(response):
        """
        ScrapingBee answers 500 whenever the target site didn't return 2xx and reports the
        site's real status in Spb-initial-status-code. Preserve a 304 Not Modified or
        a status that rules out trying another proxy.
        """
        if response.status_code == 500:
            site_status = scrapingbee_origin_status(response)
            if site_status == 304 or site_status in KASARO_SKIP_STATUSES:
                return site_status
        return response.status_code

    def should_skip_paid_proxy(self):
        """
        Feeds that keep failing even through ScrapingBee (dead services, feeds that redirect
        to a homepage, 404s) aren't worth a credit on every fetch. After a few consecutive
        errors the paid proxies are skipped, with a small random chance to retry so a feed
        that comes back is picked up again. Mirrors the 10% is_forbidden re-check in fetch().
        A host that has already spent its daily credit cap (apps/statistics/rscrapingbee.py)
        is skipped outright, and so is a feed whose only subscriber hasn't been seen in a
        year (Feed.has_dormant_sole_subscriber): a credit for a reader who isn't reading.
        Finally each reader has a share of the plan for the billing period
        (RScrapingBee.users_over_budget); a feed read by a single active reader waits once
        that reader has spent theirs. A feed shared by two or more active readers
        (Feed.has_multiple_active_subscribers) is never rationed by its readers' budgets,
        since one credit serves all of them; the fetch is still charged to them for the stats.
        """
        if RScrapingBee.host_over_budget(self.feed.feed_address):
            RScrapingBee.record_capped("feed", url=self.feed.feed_address)
            self.skipped_for_credit_cap = True
            logging.debug(
                "   ***> [%-30s] ~FYSkipping paid proxy, host is over its daily credit cap: %s"
                % (self.feed.log_title[:30], self.feed.feed_address)
            )
            return True
        if self.feed.has_dormant_sole_subscriber():
            RScrapingBee.record_skip("feed", "dormant", url=self.feed.feed_address)
            self.skipped_for_dormant_subscriber = True
            logging.debug(
                "   ***> [%-30s] ~FYSkipping paid proxy, only subscriber hasn't been seen in a year: %s"
                % (self.feed.log_title[:30], self.feed.feed_address)
            )
            return True
        self.proxy_user_ids = self.feed.proxy_budget_subscriber_ids()
        if self.feed.has_multiple_active_subscribers():
            logging.debug(
                "   ---> [%-30s] ~FBShared by active readers, paid proxy not rationed: %s"
                % (self.feed.log_title[:30], self.feed.feed_address)
            )
        elif RScrapingBee.users_over_budget(self.proxy_user_ids):
            RScrapingBee.record_skip("feed", "user_budget", url=self.feed.feed_address)
            self.skipped_for_user_budget = True
            logging.debug(
                "   ***> [%-30s] ~FYSkipping paid proxy, every subscriber spent their credit share this period: %s"
                % (self.feed.log_title[:30], self.feed.feed_address)
            )
            return True
        if (self.feed.errors_since_good or 0) < SCRAPINGBEE_SKIP_AFTER_ERRORS:
            return False
        if random.random() <= SCRAPINGBEE_RETRY_CHANCE:
            return False
        logging.debug(
            "   ***> [%-30s] ~FYSkipping paid proxy after %s consecutive errors: %s"
            % (self.feed.log_title[:30], self.feed.errors_since_good, self.feed.feed_address)
        )
        return True

    def inject_proxy_validators(self, status_code):
        """
        feedparser.parse(string) never sets status/etag/modified, so after a proxy fetch they
        are injected here from the successful proxy's response headers. Without
        this, ProcessFeed.compare_feed_attribute_changes would wipe the stored validators and
        the next conditional request would have nothing to send.
        """
        if not self.fpf:
            return
        self.fpf["status"] = status_code
        if self.proxy_validators.get("etag"):
            self.fpf["etag"] = self.proxy_validators["etag"]
        if self.proxy_validators.get("modified"):
            self.fpf["modified"] = self.proxy_validators["modified"]

    def fetch_forbidden(self, js_scrape=False):
        # First, try plain UA without browser suffix. Feeds may have been
        # incorrectly marked forbidden because the browser UA triggered a
        # bot challenge (e.g., Anubis), while the plain feed fetcher UA works fine.
        plain_resp = None
        try:
            plain_resp = safe_requests_get(
                self.feed.feed_address,
                headers=self.feed.fetch_headers(plain=True),
                timeout=15,
            )
            if plain_resp and plain_resp.status_code == 200:
                content_type = plain_resp.headers.get("Content-Type", "").lower()
                if "xml" in content_type or "rss" in content_type or "atom" in content_type:
                    logging.debug(
                        "   ---> [%-30s] ~FGPlain UA fetch succeeded for forbidden feed, clearing forbidden flag"
                        % (self.feed.log_title[:30])
                    )
                    self.feed.is_forbidden = False
                    self.feed = self.feed.save()
                    body = smart_str(plain_resp.content)
                    self.plain_ua_recovery = plain_resp
                    return plain_resp.status_code, body
        except Exception:
            pass

        if self.should_skip_paid_proxy():
            return None, None

        direct_status = plain_resp.status_code if plain_resp is not None else None
        return self.fetch_with_proxies(direct_status=direct_status, js_scrape=js_scrape)


class ProcessFeed:
    def __init__(self, feed_id, fpf, options, raw_feed=None):
        self.feed_id = feed_id
        self.options = options
        self.fpf = fpf
        self.raw_feed = raw_feed
        self.feed_entries = []
        self.archive_seen_story_hashes = set()
        # The hashes of the stories in this response, which an unread feed's trim keeps (utils/feed_fetcher.py)
        self.fetched_story_hashes = []
        self.cache_control_max_age = None
        # Set when the lease on the feed's merge lock ran out partway through the batch.
        self.lease_lost = False

    def refresh_feed(self):
        self.feed = Feed.get_by_id(self.feed_id)
        if self.feed is None:
            return
        if self.feed_id != self.feed.pk:
            logging.debug(" ***> Feed has changed: from %s to %s" % (self.feed_id, self.feed.pk))
            self.feed_id = self.feed.pk

    def migrate_openrss_feed_address(self):
        """Persist the Open RSS /feed/ correction for a legacy feed cached at the
        preview path, so it migrates once instead of re-correcting on every fetch.

        FetchFeed downloads the /feed/ URL but is discarded, and the happy-path
        saves here are field-scoped (update_fields), so the address is only
        persisted by this full save. The full save recomputes the address hash and
        merges into an existing /feed/ feed on collision, mirroring the 301/308
        redirect handling. No-op once migrated. See utils/feed_functions.py.
        """
        corrected = rewrite_openrss_to_feed_address(self.feed.feed_address)
        if corrected == self.feed.feed_address:
            return
        logging.debug(
            "   ---> [%-30s] ~FBMigrating Open RSS feed address: ~SB%s~SN -> ~SB%s"
            % (self.feed.log_title[:30], self.feed.feed_address, corrected)
        )
        self.feed.feed_address = corrected
        saved_feed = self.feed.save()
        if saved_feed:
            self.feed = saved_feed
            self.feed_id = self.feed.pk

    def migrate_https_feed_address(self):
        """Persist the https:// address FetchFeed fell back to when the http:// one stopped
        connecting (fpf["upgraded_to_https"], see FetchFeed.fetch), so the feed migrates
        once instead of knocking on the dead port every fetch.

        Like migrate_openrss_feed_address, the full save recomputes the address hash and
        merges into an existing https feed on collision, which is how a stale http feed
        and its https twin become one. Locked addresses are left alone. Forum #13830.
        utils/feed_fetcher.py
        """
        if self.fpf.get("upgraded_to_https") is not True:
            return
        https_address = self.fpf.get("href")
        if not isinstance(https_address, str) or https_address == self.feed.feed_address:
            return
        if self.feed.feed_address_locked:
            return
        logging.debug(
            "   ---> [%-30s] ~FBMigrating dead http feed address to https: ~SB%s~SN -> ~SB%s"
            % (self.feed.log_title[:30], self.feed.feed_address, https_address)
        )
        self.feed.feed_address = https_address
        saved_feed = self.feed.save()
        if saved_feed:
            self.feed = saved_feed
            self.feed_id = self.feed.pk
        if self.feed.feed_address != https_address and not self.feed.feed_address_locked:
            # Feed.save merged into the https twin but kept this row because it had more
            # subscribers, so the row still carries the dead http address. The twin is gone
            # now, so a second save lands the https address without a collision.
            logging.debug(
                "   ---> [%-30s] ~FBSurvived the merge with the http address, saving https: ~SB%s"
                % (self.feed.log_title[:30], https_address)
            )
            self.feed.feed_address = https_address
            saved_feed = self.feed.save()
            if saved_feed:
                self.feed = saved_feed
                self.feed_id = self.feed.pk

    def load_existing_stories(self, story_hashes):
        stories = MStory.objects(story_hash__in=story_hashes).order_by()
        return {story.story_hash: story for story in stories}

    def entry_limit(self):
        """How many of this fetch's entries to process, newest first."""
        # A caller can ask for a specific limit (e.g. bootstrap_popular_feeds)
        if self.options.get("max_stories"):
            return self.options["max_stories"]
        # Subreddit and user feeds carry every post RedListen was paid for since the last
        # fetch, up to one poll's worth. See utils/reddit_fetcher.py.
        reddit_limit = reddit_max_entries(self.feed.feed_address)
        if reddit_limit:
            return reddit_limit
        # High-volume feeds can handle more stories
        feed_address_lower = self.feed.feed_address.lower()
        for high_volume_url in HIGH_VOLUME_FEED_URLS:
            if high_volume_url in feed_address_lower:
                logging.debug(
                    f"   ---> [{self.feed.log_title[:30]:<30}] High-volume feed detected ({high_volume_url}), allowing up to {MAX_ENTRIES_HIGH_VOLUME} stories"
                )
                return MAX_ENTRIES_HIGH_VOLUME
        return MAX_ENTRIES_TO_PROCESS

    def process(self):
        """Downloads and parses a feed."""
        start = time.time()
        self.lease_lost = False
        self.refresh_feed()
        self.migrate_openrss_feed_address()
        self.migrate_https_feed_address()

        if not self.options.get("archive_page", None):
            feed_status, ret_values = self.verify_feed_integrity()
            if feed_status and ret_values:
                return feed_status, ret_values

            # Check for Cache-Control max-age and Retry-After in response headers
            if hasattr(self.fpf, "headers") and self.fpf.headers:
                # Check Cache-Control header
                cache_control = self.fpf.headers.get("Cache-Control")
                if cache_control:
                    max_age_match = re.search(r"max-age=(\d+)", cache_control)
                    if max_age_match:
                        self.cache_control_max_age = (
                            int(max_age_match.group(1)) / 60
                        )  # Convert seconds to minutes

                # Check Retry-After header
                retry_after = self.fpf.headers.get("Retry-After")
                if retry_after:
                    try:
                        # Retry-After can be seconds (integer) or HTTP-date
                        retry_seconds = int(retry_after)
                        retry_minutes = retry_seconds / 60
                        # Use retry-after if it's longer than cache-control (or if cache-control is not set)
                        if self.cache_control_max_age is None or retry_minutes > self.cache_control_max_age:
                            self.cache_control_max_age = retry_minutes
                            logging.debug(
                                f"   ---> [{self.feed.log_title[:30]:<30}] ~FYUsing Retry-After header: ~SB{retry_seconds} seconds ({retry_minutes:.1f} minutes)"
                            )
                    except ValueError:
                        # If it's not an integer, it might be an HTTP-date - skip for now
                        logging.debug(
                            f"   ---> [{self.feed.log_title[:30]:<30}] ~FRCouldn't parse Retry-After header: {retry_after}"
                        )

        # A copy: pre_process_story rewrites each entry in place (the published string
        # becomes a datetime, the guid is filled in), and an archive page processed again
        # after a partial write must start from the response as parsed, not from entries
        # the first pass already changed.
        self.feed_entries = copy.deepcopy(self.fpf.entries)

        # Enrich Bluesky feeds with images from the AT Protocol API
        if is_bluesky_feed(self.feed.feed_address):
            enrich_bluesky_entries(self.feed.feed_address, self.feed_entries)

        max_entries = self.entry_limit()

        # If there are more than max_entries, we should sort the entries in date descending order and cut them off
        if len(self.feed_entries) > max_entries:
            self.feed_entries = sorted(self.feed_entries, key=lambda x: extract_story_date(x), reverse=True)[
                :max_entries
            ]

        try:
            ret_values, story_hashes = self.save_feed_and_stories()
        except LockError as e:
            if self.options.get("archive_page", None):
                # An archive walk must not step past this page; it retries the page itself
                # (FeedFetcherWorker.process_archive_page).
                raise
            # The feed is being merged or restored, or another fetch of it is still writing.
            # Nothing was written and the validators are untouched, so the same response is
            # fetched again in a few minutes. Internal contention, not a publisher failure:
            # it must not reach the fetch history or the feed's error backoff.
            logging.debug(
                "   ---> [%-30s] ~FYFeed is locked by a merge or another fetch, deferring: %s"
                % (self.feed.log_title[:30], e)
            )
            self.feed.defer_next_fetch(FETCH_LOCK_DEFERRAL_SECONDS)
            return FEED_SAME, dict(new=0, updated=0, same=0, error=0)
        if self.lease_lost:
            # Part of the batch was stored; the rest comes with the next fetch, brought
            # forward and kept there through Feed.update's own scheduling call.
            self.feed.defer_next_fetch(FETCH_LOCK_DEFERRAL_SECONDS)
        if ret_values is None:
            return FEED_ERRHTTP, dict(new=0, updated=0, same=0, error=1)

        # PubSubHubbub
        if not self.options.get("archive_page") and not self.feed.feed_address.startswith(feed_auth.PREFIX):
            self.check_feed_for_push()

        # Push notifications
        if ret_values["new"] > 0 and MUserFeedNotification.feed_has_users(self.feed.pk) > 0:
            QueueNotifications.delay(self.feed.pk, ret_values["new"])
        if ret_values["new"] > 0 and MUserClassifierNotification.feed_has_users(self.feed.pk):
            QueueClassifierNotifications.delay(self.feed.pk, ret_values["new"])

        # All Done
        logging.debug(
            "   ---> [%-30s] ~FYParsed Feed: %snew=%s~SN~FY %sup=%s~SN same=%s%s~SN %serr=%s~SN~FY total=~SB%s"
            % (
                self.feed.log_title[:30],
                "~FG~SB" if ret_values["new"] else "",
                ret_values["new"],
                "~FY~SB" if ret_values["updated"] else "",
                ret_values["updated"],
                "~SB" if ret_values["same"] else "",
                ret_values["same"],
                "~FR~SB" if ret_values["error"] else "",
                ret_values["error"],
                len(self.feed_entries),
            )
        )
        if self.cache_control_max_age:
            logging.debug(
                f"   ---> [{self.feed.log_title[:30]:<30}] ~FYScheduling next fetch with delay: ~SB{self.cache_control_max_age:.1f} minutes"
            )
        self.feed.update_all_statistics(
            has_new_stories=bool(ret_values["new"]),
            force=self.options["force"],
            delay_fetch_sec=self.next_fetch_delay_seconds(),
        )
        fetch_date = datetime.datetime.now()
        if ret_values["new"]:
            if not getattr(settings, "TEST_DEBUG", False):
                self.feed.trim_feed(fetched_story_hashes=self.fetched_story_hashes)
                self.feed.expire_redis()
            if MStatistics.get("raw_feed", None) == self.feed.pk:
                self.feed.save_raw_feed(self.raw_feed, fetch_date)
        self.feed.save_feed_history(200, "OK", date=fetch_date)

        if self.options["verbose"]:
            logging.debug(
                "   ---> [%-30s] ~FBTIME: feed parse in ~FM%.4ss"
                % (self.feed.log_title[:30], time.time() - start)
            )

        if self.options.get("archive_page", None) and not self.lease_lost:
            # A page only partly stored is not seen: the archive walk retries it.
            self.archive_seen_story_hashes.update(story_hashes)

        return FEED_OK, ret_values

    def next_fetch_delay_seconds(self):
        """How soon the next fetch is due: the deferral when the lease ran out partway
        through this batch (the rest of the response is still to be stored), else whatever
        Cache-Control or Retry-After asked for. utils/feed_fetcher.py"""
        if self.lease_lost:
            return FETCH_LOCK_DEFERRAL_SECONDS
        return self.cache_control_max_age * 60 if self.cache_control_max_age else None

    def save_feed_and_stories(self):
        """Writes the stories, then the response's validators and feed attributes, under the
        merge lock of the feed they belong to. Returns (ret_values, story_hashes), or
        (None, []) when the feed is gone and the batch is dropped.

        A merge of this feed running at the same time waits on the lock, and feed_write_lock
        looks the feed up again once the lock is ours: a feed merged away while this fetch
        was in flight resolves to its survivor, whose own lock is then taken instead. Only
        then are the story hashes built, from the locked feed's id, so the survivor's
        existing stories are found and updated rather than re-inserted as unchanged. The
        lease is short (a worker killed mid-write never releases the lock) and
        add_update_stories renews it before every story.

        The validators (ETag, Last-Modified) are saved last: saved first, a lock timeout or a
        failed write would leave them in place and the next poll could answer 304 for a batch
        that was never stored. utils/feed_fetcher.py
        """
        with feed_write_lock(
            self.feed.pk, timeout=FETCH_LOCK_TIMEOUT_SECONDS, blocking_timeout=FETCH_LOCK_BLOCKING_SECONDS
        ) as feed:
            if feed is None:
                logging.debug(" ***> Feed %s is gone, dropping its stories" % self.feed_id)
                return None, []
            if feed.pk != self.feed_id:
                logging.debug(" ***> Feed has changed: from %s to %s" % (self.feed_id, feed.pk))
            self.feed, self.feed_id = feed, feed.pk
            stories, story_hashes = self.build_stories()
            existing_stories = self.load_existing_stories(story_hashes)
            # if len(existing_stories) == 0:
            #     existing_stories = dict((s.story_hash, s) for s in MStory.objects(
            #         story_date__gte=start_date,
            #         story_feed_id=self.feed.pk
            #     ))

            ret_values = self.feed.add_update_stories(
                stories,
                existing_stories,
                verbose=self.options["verbose"],
                updates_off=self.options["updates_off"],
            )
            if ret_values.get("lease_lost"):
                # Part of the batch is stored and goes on to its unread counts and
                # notifications; the validators stay as they were so the next fetch, brought
                # forward below, brings the rest of this same response.
                self.lease_lost = True
                return ret_values, story_hashes
            if not self.options.get("archive_page", None):
                self.compare_feed_attribute_changes()
            return ret_values, story_hashes

    def build_stories(self):
        """The parsed entries as stories hashed under the feed's current id, with the hashes
        of the feed's recent stories added so unchanged and updated stories are matched
        against what is already stored. Runs under the merge lock, after the feed is
        resolved, since the hashes carry the feed id. utils/feed_fetcher.py"""
        # Determine if stories aren't valid and replace broken guids
        guids_seen = set()
        permalinks_seen = set()
        for entry in self.feed_entries:
            guids_seen.add(entry.get("guid"))
            permalinks_seen.add(Feed.get_permalink(entry))
        guid_difference = len(guids_seen) != len(self.feed_entries)
        single_guid = len(guids_seen) == 1
        replace_guids = single_guid and guid_difference
        permalink_difference = len(permalinks_seen) != len(self.feed_entries)
        single_permalink = len(permalinks_seen) == 1
        replace_permalinks = single_permalink and permalink_difference

        # Compare new stories to existing stories, adding and updating
        start_date = datetime.datetime.utcnow()
        day_ago = datetime.datetime.now() - datetime.timedelta(days=1)
        story_hashes = []
        stories = []
        for entry in self.feed_entries:
            story = pre_process_story(entry, self.fpf.encoding)
            if not story["title"] and not story["story_content"]:
                continue
            if self.options.get("archive_page", None) and story.get("published") > day_ago:
                # Archive only: Arbitrary but necessary to prevent feeds from creating an unlimited number of stories
                # because they don't have a guid so it gets auto-generated based on the date, and if the story
                # is missing a date, then the latest date gets used. So reject anything newer than 24 hours old
                # when filling out the archive.
                # logging.debug(f"   ---> [%-30s] ~FBTossing story because it's too new for the archive: ~SB{story}")
                continue
            if story.get("published") < start_date:
                start_date = story.get("published")
            if replace_guids:
                if replace_permalinks:
                    new_story_guid = str(story.get("published"))
                    if self.options["verbose"]:
                        logging.debug(
                            "   ---> [%-30s] ~FBReplacing guid (%s) with timestamp: %s"
                            % (self.feed.log_title[:30], story.get("guid"), new_story_guid)
                        )
                    story["guid"] = new_story_guid
                else:
                    new_story_guid = Feed.get_permalink(story)
                    if self.options["verbose"]:
                        logging.debug(
                            "   ---> [%-30s] ~FBReplacing guid (%s) with permalink: %s"
                            % (self.feed.log_title[:30], story.get("guid"), new_story_guid)
                        )
                    story["guid"] = new_story_guid
            story["story_hash"] = MStory.feed_guid_hash_unsaved(self.feed.pk, story.get("guid"))
            stories.append(story)
            story_hashes.append(story.get("story_hash"))

        original_story_hash_count = len(story_hashes)
        self.fetched_story_hashes = list(story_hashes)
        story_hashes_in_unread_cutoff = self.feed.story_hashes_in_unread_cutoff[:original_story_hash_count]
        story_hashes.extend(story_hashes_in_unread_cutoff)
        story_hashes = list(set(story_hashes))
        if self.options["verbose"] or settings.DEBUG:
            logging.debug(
                "   ---> [%-30s] ~FBFound ~SB%s~SN guids, adding ~SB%s~SN/%s guids from db"
                % (
                    self.feed.log_title[:30],
                    original_story_hash_count,
                    len(story_hashes) - original_story_hash_count,
                    len(story_hashes_in_unread_cutoff),
                )
            )
        return stories, story_hashes

    def verify_feed_integrity(self):
        """Ensures stories come through and any abberant status codes get saved

        Returns:
            FEED_STATUS: enum
            ret_values: dictionary of counts of new, updated, same, and error stories
        """
        ret_values = dict(new=0, updated=0, same=0, error=0)

        if not self.feed:
            return FEED_ERREXC, ret_values

        if hasattr(self.fpf, "status"):
            if self.options["verbose"]:
                if self.fpf.bozo and self.fpf.status != 304:
                    logging.debug(
                        "   ---> [%-30s] ~FRBOZO exception: %s ~SB(%s entries)"
                        % (self.feed.log_title[:30], self.fpf.bozo_exception, len(self.feed_entries))
                    )

            if self.fpf.status == 304:
                self.feed = self.feed.save()
                self.feed.save_feed_history(304, "Not modified")
                return FEED_SAME, ret_values

            # 302 and 307: Temporary redirect: ignore
            # 301 and 308: Permanent redirect: save it (after 10 tries)
            if self.fpf.status == 301 or self.fpf.status == 308:
                redirect_address = self.fpf.get("href")
                if not redirect_address:
                    return FEED_ERRHTTP, ret_values
                if redirect_address.endswith("feedburner.com/atom.xml"):
                    return FEED_ERRHTTP, ret_values
                redirects, non_redirects = self.feed.count_redirects_in_history("feed")
                self.feed.save_feed_history(
                    self.fpf.status, "HTTP Redirect (%d to go)" % (10 - len(redirects))
                )
                if len(redirects) >= 10 or len(non_redirects) == 0:
                    address = redirect_address
                    if self.options["force"] and address:
                        address = qurl(address, remove=["_"])
                    self.feed.feed_address = strip_underscore_from_feed_address(address)
                if not self.feed.known_good:
                    self.feed.fetched_once = True
                    logging.debug(
                        "   ---> [%-30s] ~SB~SK~FRFeed is %s'ing. Refetching..."
                        % (self.feed.log_title[:30], self.fpf.status)
                    )
                    self.feed = self.feed.schedule_feed_fetch_immediately()
                if not self.feed_entries:
                    self.feed = self.feed.save()
                    self.feed.save_feed_history(self.fpf.status, "HTTP Redirect")
                    return FEED_ERRHTTP, ret_values
            if self.fpf.status >= 400:
                logging.debug(
                    "   ---> [%-30s] ~SB~FRHTTP Status code: %s. Checking address..."
                    % (self.feed.log_title[:30], self.fpf.status)
                )
                # Handle 429 rate limiting specially - don't check address, just backoff
                if self.fpf.status == 429:
                    logging.debug(
                        "   ---> [%-30s] ~FY429 Rate Limited - applying exponential backoff"
                        % (self.feed.log_title[:30])
                    )
                    self.feed.save_feed_history(self.fpf.status, "Rate Limited (429)")
                    self.feed = self.feed.save()
                    return FEED_ERRHTTP, ret_values
                if self.fpf.status in [403] and not self.feed.is_forbidden:
                    self.feed = self.feed.set_is_forbidden()
                fixed_feed = None
                if not self.feed.known_good:
                    fixed_feed, feed = self.feed.check_feed_link_for_feed_address()
                if not fixed_feed:
                    self.feed.save_feed_history(self.fpf.status, "HTTP Error")
                else:
                    self.feed = feed
                self.feed = self.feed.save()
                return FEED_ERRHTTP, ret_values

        if not self.fpf:
            logging.debug(
                "   ---> [%-30s] ~SB~FRFeed is Non-XML. No feedparser feed either!"
                % (self.feed.log_title[:30])
            )
            self.feed.save_feed_history(551, "Broken feed")
            return FEED_ERRHTTP, ret_values

        if self.fpf and not self.fpf.entries:
            if self.fpf.bozo and isinstance(self.fpf.bozo_exception, feedparser.NonXMLContentType):
                logging.debug(
                    "   ---> [%-30s] ~SB~FRFeed is Non-XML. %s entries. Checking address..."
                    % (self.feed.log_title[:30], len(self.fpf.entries))
                )
                fixed_feed = None
                if not self.feed.known_good:
                    fixed_feed, feed = self.feed.check_feed_link_for_feed_address()
                if not fixed_feed:
                    self.feed.save_feed_history(552, "Non-xml feed", self.fpf.bozo_exception)
                else:
                    self.feed = feed
                self.feed = self.feed.save()
                return FEED_ERRPARSE, ret_values
            elif self.fpf.bozo and isinstance(self.fpf.bozo_exception, xml.sax._exceptions.SAXException):
                logging.debug(
                    "   ---> [%-30s] ~SB~FRFeed has SAX/XML parsing issues. %s entries. Checking address..."
                    % (self.feed.log_title[:30], len(self.fpf.entries))
                )
                fixed_feed = None
                if not self.feed.known_good:
                    fixed_feed, feed = self.feed.check_feed_link_for_feed_address()
                if not fixed_feed:
                    self.feed.save_feed_history(553, "Not an RSS feed", self.fpf.bozo_exception)
                    if not self.feed.is_forbidden:
                        self.feed = self.feed.set_is_forbidden()
                else:
                    self.feed = feed
                self.feed = self.feed.save()
                return FEED_ERRPARSE, ret_values
        return None, None

    def compare_feed_attribute_changes(self):
        """
        The feed has changed (or it is the first time we parse it)
        saving the etag and last_modified fields
        """
        if not self.feed:
            logging.debug(f"Missing feed: {self.feed}")
            return

        original_etag = self.feed.etag
        self.feed.etag = self.fpf.get("etag")
        if self.feed.etag:
            self.feed.etag = self.feed.etag[:255]
        # some times this is None (it never should) *sigh*
        if self.feed.etag is None:
            self.feed.etag = ""
        if self.feed.etag != original_etag:
            self.feed.save(update_fields=["etag"])

        original_last_modified = self.feed.last_modified
        if hasattr(self.fpf, "modified") and self.fpf.modified:
            try:
                self.feed.last_modified = datetime.datetime.strptime(
                    self.fpf.modified, "%a, %d %b %Y %H:%M:%S %Z"
                )
            except Exception as e:
                self.feed.last_modified = None
                logging.debug("Broken mtime %s: %s" % (self.feed.last_modified, e))
                pass
        if self.feed.last_modified != original_last_modified:
            self.feed.save(update_fields=["last_modified"])

        original_title = self.feed.feed_title
        if self.fpf.feed.get("title"):
            self.feed.feed_title = strip_tags(self.fpf.feed.get("title"))
        if self.feed.feed_title != original_title:
            self.feed.save(update_fields=["feed_title"])

        tagline = self.fpf.feed.get("tagline", self.feed.data.feed_tagline)
        if tagline:
            original_tagline = self.feed.data.feed_tagline
            self.feed.data.feed_tagline = smart_str(tagline)
            if self.feed.data.feed_tagline != original_tagline:
                self.feed.data.save(update_fields=["feed_tagline"])

        if not self.feed.feed_link_locked:
            new_feed_link = self.fpf.feed.get("link") or self.fpf.feed.get("id") or self.feed.feed_link
            if self.options["force"] and new_feed_link:
                try:
                    new_feed_link = qurl(new_feed_link, remove=["_"])
                except ValueError:
                    # Malformed bracketed hosts (an empty or non-IP [...] netloc) make
                    # urlparse raise, so keep the link exactly as the feed published it,
                    # matching the clean_address fallback in FetchFeed.fetch.
                    pass
            if new_feed_link != self.feed.feed_link:
                logging.debug(
                    "   ---> [%-30s] ~SB~FRFeed's page is different: %s to %s"
                    % (self.feed.log_title[:30], self.feed.feed_link, new_feed_link)
                )
                redirects, non_redirects = self.feed.count_redirects_in_history("page")
                self.feed.save_page_history(301, "HTTP Redirect (%s to go)" % (10 - len(redirects)))
                if len(redirects) >= 10 or len(non_redirects) == 0:
                    self.feed.feed_link = new_feed_link
                    self.feed.save(update_fields=["feed_link"])

    def check_feed_for_push(self):
        if not (hasattr(self.fpf, "feed") and hasattr(self.fpf.feed, "links") and self.fpf.feed.links):
            return

        hub_url = None
        self_url = self.feed.feed_address
        for link in self.fpf.feed.links:
            if not isinstance(link, dict):
                continue
            if link.get("rel") == "hub" and not hub_url:
                hub_url = link.get("href")
            elif link.get("rel") == "self":
                self_url = link.get("href")
        if not hub_url and is_youtube_feed_address(self_url):
            hub_url = "https://pubsubhubbub.appspot.com/subscribe"
            channel_id = self_url.split("channel_id=")
            if len(channel_id) > 1:
                self_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id[1]}"
        push_expired = False
        if self.feed.is_push:
            try:
                push_expired = self.feed.push.lease_expires < datetime.datetime.now()
            except PushSubscription.DoesNotExist:
                self.feed.is_push = False
        if (
            hub_url
            and self_url
            and not settings.DEBUG
            and self.feed.active_subscribers > 0
            and (push_expired or not self.feed.is_push or self.options.get("force"))
        ):
            logging.debug(
                "   ---> [%-30s] ~BB~FW%sSubscribing to PuSH hub: %s"
                % (self.feed.log_title[:30], "~SKRe-~SN" if push_expired else "", hub_url)
            )
            try:
                if settings.ENABLE_PUSH:
                    PushSubscription.objects.subscribe(self_url, feed=self.feed, hub=hub_url)
            except TimeoutError:
                logging.debug(
                    "   ---> [%-30s] ~BB~FW~FRTimed out~FW subscribing to PuSH hub: %s"
                    % (self.feed.log_title[:30], hub_url)
                )
        elif self.feed.is_push and (self.feed.active_subscribers <= 0 or not hub_url):
            logging.debug("   ---> [%-30s] ~BB~FWTurning off PuSH, no hub found" % (self.feed.log_title[:30]))
            self.feed.is_push = False
            self.feed = self.feed.save()


class FeedFetcherWorker:
    def __init__(self, options):
        self.options = options
        self.feed_stats = {
            FEED_OK: 0,
            FEED_SAME: 0,
            FEED_ERRPARSE: 0,
            FEED_ERRHTTP: 0,
            FEED_ERREXC: 0,
        }
        self.feed_trans = {
            FEED_OK: "ok",
            FEED_SAME: "unchanged",
            FEED_ERRPARSE: "cant_parse",
            FEED_ERRHTTP: "http_error",
            FEED_ERREXC: "exception",
        }
        self.feed_keys = sorted(self.feed_trans.keys())
        self.time_start = datetime.datetime.utcnow()

    def refresh_feed(self, feed_id):
        """Update feed, since it may have changed"""
        return Feed.get_by_id(feed_id)

    def reset_database_connections(self):
        connection._connections = {}
        connection._connection_settings = {}
        connection._dbs = {}
        settings.MONGODB = connect(settings.MONGO_DB_NAME, **settings.MONGO_DB)
        # Same fail-fast timeouts as newsblur_web/settings.py: analytics is
        # optional, so it must never hold up a feed fetch when it's unreachable.
        if "username" in settings.MONGO_ANALYTICS_DB:
            settings.MONGOANALYTICSDB = connect(
                db=settings.MONGO_ANALYTICS_DB["name"],
                host=f"mongodb://{settings.MONGO_ANALYTICS_DB['username']}:{settings.MONGO_ANALYTICS_DB['password']}@{settings.MONGO_ANALYTICS_DB['host']}/?authSource=admin",
                alias="nbanalytics",
                **settings.MONGO_ANALYTICS_TIMEOUTS,
            )
        else:
            settings.MONGOANALYTICSDB = connect(
                db=settings.MONGO_ANALYTICS_DB["name"],
                host=f"mongodb://{settings.MONGO_ANALYTICS_DB['host']}/",
                alias="nbanalytics",
                **settings.MONGO_ANALYTICS_TIMEOUTS,
            )

    def fetch_original_page(self, feed):
        """Fetch and store the feed's original page, but only while somebody is opening the
        Original view (Feed.page_last_read_date). A page nobody has opened in a month is
        deleted instead. Returns the page's html for the favicon importer, or None."""
        if not feed.is_original_page_in_use:
            feed.expire_original_page()
            logging.debug(
                "   ---> [%-30s] ~FBSkipping page fetch: nobody is reading the original page"
                % (feed.log_title[:30])
            )
            return None

        logging.debug("   ---> [%-30s] ~FYFetching page: %s" % (feed.log_title[:30], feed.feed_link))
        page_importer = PageImporter(feed)
        try:
            return page_importer.fetch_page()
        except SoftTimeLimitExceeded as e:
            logging.debug(" ---> [%-30s] ~BR~FWTime limit hit!~SB~FR Moving on to next feed..." % feed)
            feed.save_feed_history(557, "Timeout", e)
        except TimeoutError:
            logging.debug("   ---> [%-30s] ~FRPage fetch timed out..." % (feed.log_title[:30]))
            feed.save_page_history(555, "Timeout", "")
        except Exception as e:
            logging.debug("[%d] ! -------------------------" % (feed.pk,))
            tb = traceback.format_exc()
            logging.error(tb)
            logging.debug("[%d] ! -------------------------" % (feed.pk,))
            feed.save_page_history(550, "Page Error", tb)
            if not settings.DEBUG and hasattr(settings, "SENTRY_DSN") and settings.SENTRY_DSN:
                capture_exception(e)
                flush()
        return None

    def process_feed_wrapper(self, feed_queue):
        self.reset_database_connections()

        delta = None
        current_process = multiprocessing.current_process()
        identity = "X"
        feed = None

        if current_process._identity:
            identity = current_process._identity[0]

        # If fetching archive pages, come back once the archive scaffolding is built
        if self.options.get("archive_page", None):
            for feed_id in feed_queue:
                feed = self.refresh_feed(feed_id)
                try:
                    self.fetch_and_process_archive_pages(feed_id)
                except SoftTimeLimitExceeded:
                    logging.debug(
                        "   ---> [%-30s] ~FRTime limit reached while fetching ~FGarchive pages~FR. Made it to ~SB%s"
                        % (feed.log_title[:30], self.options["archive_page"])
                    )
                    pass
            if len(feed_queue) == 1:
                feed = self.refresh_feed(feed_queue[0])
                return feed
            return

        for feed_id in feed_queue:
            start_duration = time.time()
            feed_fetch_duration = None
            feed_process_duration = None
            page_duration = None
            icon_duration = None
            feed_code = None
            ret_entries = None
            start_time = time.time()
            ret_feed = FEED_ERREXC

            set_user({"id": feed_id})
            try:
                feed = self.refresh_feed(feed_id)
                set_user({"id": feed_id, "username": feed.feed_title})

                skip = False
                weight = "-"
                quick = "-"
                rand = "-"
                if self.options.get("fake"):
                    skip = True
                elif (
                    self.options.get("quick")
                    and not self.options["force"]
                    and feed.known_good
                    and feed.fetched_once
                    and not feed.is_push
                ):
                    weight = feed.stories_last_month * feed.num_subscribers
                    random_weight = random.randint(1, max(weight, 1))
                    quick = float(self.options.get("quick", 0))
                    rand = random.random()
                    if random_weight < 1000 and rand < quick:
                        skip = True
                elif False and feed.feed_address.startswith("http://news.google.com/news"):
                    skip = True

                # Check for openrss.org rate limiting - enforce minimum 3s gap between requests
                if not skip and "openrss.org" in feed.feed_address and not self.options.get("force"):
                    r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
                    current_time = time.time()
                    openrss_key = "openrss_last_fetch"

                    last_fetch = r.get(openrss_key)
                    if last_fetch and (current_time - float(last_fetch)) < 3:
                        skip = True
                        logging.debug(
                            f"   ---> [{feed.log_title[:30]:<30}] ~FYSkipping openrss.org fetch, "
                            f"last fetch was {current_time - float(last_fetch):.1f}s ago"
                        )
                    else:
                        r.set(openrss_key, current_time, ex=60)
                        logging.debug(
                            f"   ---> [{feed.log_title[:30]:<30}] ~FGProceeding with openrss.org fetch"
                        )

                if skip:
                    logging.debug(
                        "   ---> [%-30s] ~BGFaking fetch, skipping (%s/month, %s subs, %s < %s)..."
                        % (feed.log_title[:30], weight, feed.num_subscribers, rand, quick)
                    )
                    continue

                ffeed = FetchFeed(feed_id, self.options)
                ret_feed, fetched_feed = ffeed.fetch()
                if ffeed.x_skip_feed_update:
                    self.options["_x_skip_schedule"] = True
                    continue

                feed_fetch_duration = time.time() - start_duration
                raw_feed = ffeed.raw_feed

                if fetched_feed and (ret_feed == FEED_OK or self.options["force"]):
                    pfeed = ProcessFeed(feed_id, fetched_feed, self.options, raw_feed=raw_feed)
                    ret_feed, ret_entries = pfeed.process()
                    feed = pfeed.feed
                    if (
                        ffeed.x_pending_commit
                        and ret_feed == FEED_OK
                        and not pfeed.lease_lost
                        and not (ret_entries or {}).get("error")
                    ):
                        if commit_x_feed_state(feed.pk, ffeed.x_pending_commit):
                            charge_x_feed_commit(feed.pk, ffeed.x_pending_commit)
                    feed_process_duration = time.time() - start_duration

                    if (ret_entries and ret_entries["new"]) or self.options["force"]:
                        start = time.time()
                        if not feed.known_good or not feed.fetched_once:
                            feed.known_good = True
                            feed.fetched_once = True
                            feed = feed.save()
                        if self.options["force"] or random.random() <= 0.02:
                            logging.debug(
                                "   ---> [%-30s] ~FBPerforming feed cleanup..." % (feed.log_title[:30],)
                            )
                            start_cleanup = time.time()
                            feed.count_fs_size_bytes()
                            logging.debug(
                                "   ---> [%-30s] ~FBDone with feed cleanup. Took ~SB%.4s~SN sec."
                                % (feed.log_title[:30], time.time() - start_cleanup)
                            )
                        try:
                            self.count_unreads_for_subscribers(
                                feed,
                                new_story_count=ret_entries.get("new", 0),
                                new_story_hashes=ret_entries.get("new_story_hashes"),
                            )
                        except TimeoutError:
                            logging.debug(
                                "   ---> [%-30s] Unread count took too long..." % (feed.log_title[:30],)
                            )
                        if self.options["verbose"]:
                            logging.debug(
                                "   ---> [%-30s] ~FBTIME: unread count in ~FM%.4ss"
                                % (feed.log_title[:30], time.time() - start)
                            )
            except (urllib.error.HTTPError, urllib.error.URLError) as e:
                logging.debug(
                    "   ---> [%-30s] ~FRFeed throws HTTP error: ~SB%s" % (str(feed_id)[:30], e.reason)
                )
                feed_code = 404
                feed.save_feed_history(feed_code, str(e.reason), e)
                fetched_feed = None
            except Feed.DoesNotExist:
                logging.debug("   ---> [%-30s] ~FRFeed is now gone..." % (str(feed_id)[:30]))
                continue
            except SoftTimeLimitExceeded as e:
                logging.debug(" ---> [%-30s] ~BR~FWTime limit hit!~SB~FR Moving on to next feed..." % feed)
                ret_feed = FEED_ERREXC
                fetched_feed = None
                feed_code = 559
                feed.save_feed_history(feed_code, "Timeout", e)
            except TimeoutError as e:
                logging.debug("   ---> [%-30s] ~FRFeed fetch timed out..." % (feed.log_title[:30]))
                feed_code = 505
                feed.save_feed_history(feed_code, "Timeout", e)
                fetched_feed = None
            except Exception as e:
                logging.debug("[%d] ! -------------------------" % (feed_id,))
                tb = traceback.format_exc()
                logging.error(tb)
                logging.debug("[%d] ! -------------------------" % (feed_id,))
                ret_feed = FEED_ERREXC
                feed = Feed.get_by_id(getattr(feed, "pk", feed_id))
                if not feed:
                    continue
                feed.save_feed_history(500, "Error", tb)
                feed_code = 500
                fetched_feed = None
                # mail_feed_error_to_admin(feed, e, local_vars=locals())
                if not settings.DEBUG and hasattr(settings, "SENTRY_DSN") and settings.SENTRY_DSN:
                    capture_exception(e)
                    flush()

            if not feed_code:
                if ret_feed == FEED_OK:
                    feed_code = 200
                elif ret_feed == FEED_SAME:
                    feed_code = 304
                elif ret_feed == FEED_ERRHTTP:
                    feed_code = 400
                if ret_feed == FEED_ERREXC:
                    feed_code = 500
                elif ret_feed == FEED_ERRPARSE:
                    feed_code = 550

            if not feed:
                continue
            feed = self.refresh_feed(feed.pk)
            if not feed:
                continue

            # utils/feed_fetcher.py: pull the feed's self-declared images (Atom <icon>/<logo>)
            # from the parsed feed before the page fetch (which can reset fetched_feed) so
            # IconImporter can prefer them over a site-derived favicon. (forum #13719)
            declared_icon_url = ""
            declared_logo_url = ""
            if fetched_feed and hasattr(fetched_feed, "feed"):
                declared_icon_url = feed_image_url(fetched_feed.feed.get("icon"))
                declared_logo_url = feed_image_url(fetched_feed.feed.get("logo"))

            if (
                (self.options["force"])
                or (random.random() > 0.9)
                or (
                    fetched_feed
                    and feed.feed_link
                    and feed.has_page
                    and (ret_feed == FEED_OK or (ret_feed == FEED_SAME and feed.stories_last_month > 10))
                )
            ):
                page_data = self.fetch_original_page(feed)
                if page_data:
                    page_duration = time.time() - start_duration

                feed = self.refresh_feed(feed.pk)
                logging.debug("   ---> [%-30s] ~FYFetching icon: %s" % (feed.log_title[:30], feed.feed_link))
                force = self.options["force"]
                if random.random() > 0.99:
                    force = True
                icon_importer = IconImporter(
                    feed,
                    page_data=page_data,
                    force=force,
                    declared_icon_url=declared_icon_url,
                    declared_logo_url=declared_logo_url,
                )
                try:
                    icon_importer.save()
                    icon_duration = time.time() - start_duration
                except SoftTimeLimitExceeded as e:
                    logging.debug(
                        " ---> [%-30s] ~BR~FWTime limit hit!~SB~FR Moving on to next feed..." % feed
                    )
                    feed.save_feed_history(558, "Timeout", e)
                except TimeoutError:
                    logging.debug("   ---> [%-30s] ~FRIcon fetch timed out..." % (feed.log_title[:30]))
                    feed.save_page_history(556, "Timeout", "")
                except Exception as e:
                    logging.debug("[%d] ! -------------------------" % (feed_id,))
                    tb = traceback.format_exc()
                    logging.error(tb)
                    logging.debug("[%d] ! -------------------------" % (feed_id,))
                    # feed.save_feed_history(560, "Icon Error", tb)
                    # mail_feed_error_to_admin(feed, e, local_vars=locals())
                    if not settings.DEBUG and hasattr(settings, "SENTRY_DSN") and settings.SENTRY_DSN:
                        capture_exception(e)
                        flush()
            else:
                logging.debug(
                    "   ---> [%-30s] ~FBSkipping page fetch: (%s on %s stories) %s"
                    % (
                        feed.log_title[:30],
                        self.feed_trans[ret_feed],
                        feed.stories_last_month,
                        "" if feed.has_page else " [HAS NO PAGE]",
                    )
                )

            feed = self.refresh_feed(feed.pk)
            delta = time.time() - start_time

            feed.last_load_time = round(delta)
            feed.fetched_once = True
            try:
                feed = feed.save(update_fields=["last_load_time", "fetched_once"])
            except IntegrityError:
                logging.debug(
                    "   ***> [%-30s] ~FRIntegrityError on feed: %s"
                    % (
                        feed.log_title[:30],
                        feed.feed_address,
                    )
                )

            if ret_entries and ret_entries["new"]:
                self.publish_to_subscribers(feed, ret_entries["new"])

            done_msg = "%2s ---> [%-30s] ~FYProcessed in ~FM~SB%.4ss~FY~SN (~FB%s~FY) [%s]" % (
                identity,
                feed.log_title[:30],
                delta,
                feed.pk,
                self.feed_trans[ret_feed],
            )
            logging.debug(done_msg)
            total_duration = time.time() - start_duration
            MAnalyticsFetcher.add(
                feed_id=feed.pk,
                feed_fetch=feed_fetch_duration,
                feed_process=feed_process_duration,
                page=page_duration,
                icon=icon_duration,
                total=total_duration,
                feed_code=feed_code,
            )

            self.feed_stats[ret_feed] += 1

        if len(feed_queue) == 1:
            return feed

        # time_taken = datetime.datetime.utcnow() - self.time_start

    def process_archive_page(self, pfeed, feed):
        """Process one archive page, trying the same page again when the feed's merge lock
        is held (a merge or a live fetch of the feed). Deferring the page the way a normal
        fetch is deferred would let the walk step past it: a numbered walk stops once a page
        adds nothing and a linked walk moves on to the next link, and no later refresh ever
        comes back for a historical page. Returns whether the page was processed; the walk
        stops at this page otherwise, so nothing is skipped. utils/feed_fetcher.py"""
        for attempt in range(ARCHIVE_PAGE_LOCK_ATTEMPTS):
            try:
                ret_feed, ret_values = pfeed.process()
            except LockError as e:
                logging.debug(
                    "   ---> [%-30s] ~FYArchive page waiting for the feed's lock (try %s of %s): %s"
                    % (feed.log_title[:30], attempt + 1, ARCHIVE_PAGE_LOCK_ATTEMPTS, e)
                )
            else:
                if not (ret_values or {}).get("lease_lost"):
                    return True
                # The lease ran out partway through the page: what was stored stays, the
                # rest is stored when the same page is processed again.
                logging.debug(
                    "   ---> [%-30s] ~FYArchive page only partly stored before the lease ran out (try %s of %s)"
                    % (feed.log_title[:30], attempt + 1, ARCHIVE_PAGE_LOCK_ATTEMPTS)
                )
            if attempt + 1 < ARCHIVE_PAGE_LOCK_ATTEMPTS:
                time.sleep(ARCHIVE_PAGE_LOCK_WAIT_SECONDS)
        logging.info(
            "   ---> [%-30s] ~FRArchive page still locked after %s tries, stopping this archive walk here so "
            "no page is skipped" % (feed.log_title[:30], ARCHIVE_PAGE_LOCK_ATTEMPTS)
        )
        self.reschedule_archive_walk(feed)
        return False

    def reschedule_archive_walk(self, feed):
        """Queue the archive import for this feed again, once the walk that stopped has let go
        of the feed: the walk stopped at a page the feed's lock kept it from storing, and no
        ordinary refresh ever comes back for historical pages. The walk restarts from the
        first page; pages already stored are matched as unchanged. utils/feed_fetcher.py"""
        from apps.profile.tasks import FetchArchiveFeedsChunk

        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        requeue_key = "archive_walk_requeues:%s" % feed.pk
        requeues = r.eval(
            ARCHIVE_WALK_REQUEUE_COUNT_SCRIPT, 1, requeue_key, ARCHIVE_WALK_REQUEUE_WINDOW_SECONDS
        )
        if requeues > ARCHIVE_WALK_MAX_REQUEUES:
            logging.info(
                "   ---> [%-30s] ~FRArchive import already queued again %s times, not queuing it again"
                % (feed.log_title[:30], ARCHIVE_WALK_MAX_REQUEUES)
            )
            return

        # Back on the archive queue with the archive time limits, the same as the backfill
        # (apps/reader/models.py dispatch_archive_backfill). On the default queue it ran on
        # the work servers under the 360 second global limit, which a long walk never finishes in.
        FetchArchiveFeedsChunk.apply_async(
            args=[[feed.pk]],
            kwargs={"user_id": None},
            queue="search_indexer",
            countdown=ARCHIVE_WALK_REQUEUE_DELAY_SECONDS,
            time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
            soft_time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED - 30,
        )
        logging.info(
            "   ---> [%-30s] ~FYArchive import queued again in %s seconds"
            % (feed.log_title[:30], ARCHIVE_WALK_REQUEUE_DELAY_SECONDS)
        )

    def fetch_and_process_archive_pages(self, feed_id):
        feed = Feed.get_by_id(feed_id)
        # feed_auth.py only authenticates the exact URL, never guessed archive pages.
        if feed and feed.feed_address.startswith(feed_auth.PREFIX):
            return
        # X/Twitter feeds all route through TwitterFetcher (since_id pagination for users, 410
        # for non-profiles), never RSS RFC 5005 / ?page= / ?paged= archive walks; exit early so
        # user-wide archive backfills skip them too (utils/feed_fetcher.py, utils/twitter_fetcher.py).
        if feed and is_x_host(feed.feed_address):
            logging.debug("   ---> [%-30s] ~FBSkipping archive page walk for X feed" % (feed.log_title[:30]))
            return
        first_seen_feed = None
        original_starting_page = self.options["archive_page"]

        for archive_page_key in ["rfc5005", "page", "paged"]:
            seen_story_hashes = set()
            failed_pages = 0
            self.options["archive_page_key"] = archive_page_key

            if archive_page_key == "rfc5005":
                self.options["archive_page"] = "rfc5005"
                link_prev_archive = None

                # If first_seen_feed not set, fetch the initial feed to get RFC 5005 links
                if not first_seen_feed:
                    ffeed = FetchFeed(feed_id, self.options)
                    try:
                        ret_feed, fetched_feed = ffeed.fetch()
                        if fetched_feed and ret_feed == FEED_OK:
                            pfeed = ProcessFeed(feed_id, fetched_feed, self.options, raw_feed=ffeed.raw_feed)
                            if pfeed.fpf and pfeed.fpf.entries:
                                first_seen_feed = pfeed.fpf
                    except TimeoutError:
                        logging.debug(
                            "   ---> [%-30s] ~FRInitial feed fetch timed out..." % (feed.log_title[:30])
                        )
                        continue

                if first_seen_feed:
                    for link in getattr(first_seen_feed.feed, "links", []):
                        if link["rel"] == "prev-archive" or link["rel"] == "next":
                            link_prev_archive = link["href"]
                            logging.debug(
                                "   ---> [%-30s] ~FGFeed has ~SBRFC5005~SN links, filling out archive: %s"
                                % (feed.log_title[:30], link_prev_archive)
                            )
                            break
                    else:
                        logging.debug(
                            "   ---> [%-30s] ~FBFeed has no RFC5005 links..." % (feed.log_title[:30])
                        )
                else:
                    self.options["archive_page_link"] = link_prev_archive
                    ffeed = FetchFeed(feed_id, self.options)
                    try:
                        ret_feed, fetched_feed = ffeed.fetch()
                    except TimeoutError:
                        logging.debug(
                            "   ---> [%-30s] ~FRArchive feed fetch timed out..." % (feed.log_title[:30])
                        )
                        # Timeout means don't bother to keep checking...
                        continue

                    raw_feed = ffeed.raw_feed

                    if fetched_feed and ret_feed == FEED_OK:
                        pfeed = ProcessFeed(feed_id, fetched_feed, self.options, raw_feed=raw_feed)
                        if not pfeed.fpf or not pfeed.fpf.entries:
                            continue
                        # Look for RFC 5005 links - only follow "next" to go forward through archive
                        link_prev_archive = None
                        for link in getattr(pfeed.fpf.feed, "links", []):
                            if link["rel"] == "next":
                                link_prev_archive = link["href"]
                                break

                if not link_prev_archive:
                    continue

                while True:
                    if not link_prev_archive:
                        break
                    if link_prev_archive == self.options.get("archive_page_link", None):
                        logging.debug(
                            "   ---> [%-30s] ~FRNo change in archive page link: %s"
                            % (feed.log_title[:30], link_prev_archive)
                        )
                        break
                    self.options["archive_page_link"] = link_prev_archive
                    link_prev_archive = None
                    ffeed = FetchFeed(feed_id, self.options)
                    try:
                        ret_feed, fetched_feed = ffeed.fetch()
                    except TimeoutError as e:
                        logging.debug(
                            "   ---> [%-30s] ~FRArchive feed fetch timed out..." % (feed.log_title[:30])
                        )
                        # Timeout means don't bother to keep checking...
                        break

                    raw_feed = ffeed.raw_feed

                    if fetched_feed and ret_feed == FEED_OK:
                        pfeed = ProcessFeed(feed_id, fetched_feed, self.options, raw_feed=raw_feed)
                        if not pfeed.fpf or not pfeed.fpf.entries:
                            logging.debug(
                                "   ---> [%-30s] ~FRFeed parse failed, no entries" % (feed.log_title[:30])
                            )
                            continue

                        # Process the feed BEFORE checking for more links
                        before_story_hashes = len(seen_story_hashes)
                        if not self.process_archive_page(pfeed, feed):
                            break
                        seen_story_hashes.update(pfeed.archive_seen_story_hashes)
                        after_story_hashes = len(seen_story_hashes)

                        # Look for RFC 5005 links - only follow "next" to go forward through archive
                        link_prev_archive = None
                        for link in getattr(pfeed.fpf.feed, "links", []):
                            if link["rel"] == "next":
                                link_prev_archive = link["href"]
                                break

                        if before_story_hashes == after_story_hashes:
                            logging.debug(
                                "   ---> [%-30s] ~FRNo change in story hashes, but has archive link: %s"
                                % (feed.log_title[:30], link_prev_archive if link_prev_archive else "None")
                            )

                        if link_prev_archive:
                            logging.debug(
                                "   ---> [%-30s] ~FGFeed still has ~SBRFC5005~SN links, continuing filling out archive: %s"
                                % (feed.log_title[:30], link_prev_archive)
                            )
                        else:
                            logging.debug(
                                "   ---> [%-30s] ~FBFeed has no more RFC5005 links..." % (feed.log_title[:30])
                            )
                            break

                failed_color = "~FR" if not link_prev_archive else ""
                logging.debug(
                    f"   ---> [{feed.log_title[:30]:<30}] ~FGStory hashes found, archive RFC5005 ~SB{link_prev_archive}~SN: ~SB~FG{failed_color}{len(seen_story_hashes):,} stories~SN~FB"
                )
            else:
                for page in range(3 if settings.DEBUG and False else 150):
                    if page < original_starting_page:
                        continue
                    if failed_pages >= 1:
                        break
                    self.options["archive_page"] = page + 1

                    ffeed = FetchFeed(feed_id, self.options)
                    try:
                        ret_feed, fetched_feed = ffeed.fetch()
                    except TimeoutError as e:
                        logging.debug(
                            "   ---> [%-30s] ~FRArchive feed fetch timed out..." % (feed.log_title[:30])
                        )
                        # Timeout means don't bother to keep checking...
                        break

                    raw_feed = ffeed.raw_feed

                    if fetched_feed and ret_feed == FEED_OK:
                        pfeed = ProcessFeed(feed_id, fetched_feed, self.options, raw_feed=raw_feed)
                        if not pfeed.fpf or not pfeed.fpf.entries:
                            failed_pages += 1
                            continue

                        if not first_seen_feed:
                            first_seen_feed = pfeed.fpf
                        before_story_hashes = len(seen_story_hashes)
                        if not self.process_archive_page(pfeed, feed):
                            break
                        seen_story_hashes.update(pfeed.archive_seen_story_hashes)
                        after_story_hashes = len(seen_story_hashes)

                        if before_story_hashes == after_story_hashes:
                            failed_pages += 1
                    else:
                        failed_pages += 1
                    failed_color = "~FR" if failed_pages > 0 else ""
                    logging.debug(
                        f"   ---> [{feed.log_title[:30]:<30}] ~FGStory hashes found, archive page ~SB{page+1}~SN: ~SB~FG{len(seen_story_hashes):,} stories~SN~FB, {failed_color}{failed_pages} failures"
                    )

    def publish_to_subscribers(self, feed, new_count):
        try:
            r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            listeners_count = r.publish(str(feed.pk), "story:new_count:%s" % new_count)
            if listeners_count:
                logging.debug(
                    "   ---> [%-30s] ~FMPublished to %s subscribers" % (feed.log_title[:30], listeners_count)
                )
        except redis.ConnectionError:
            logging.debug("   ***> [%-30s] ~BMRedis is unavailable for real-time." % (feed.log_title[:30],))

    def count_unreads_for_subscribers(self, feed, new_story_count=0, new_story_hashes=None):
        subscriber_expire = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)

        user_subs = UserSubscription.objects.filter(
            feed=feed, active=True, user__profile__last_seen_on__gte=subscriber_expire
        ).order_by("-last_read_date")

        if not user_subs.count():
            return

        # Set the recalc flag with an atomic UPDATE instead of full-model saves: a
        # save() writes back every field from an instance read moments earlier, so
        # one landing just after a user's mark_feed_read (apps/reader/models.py)
        # reverts their mark_read_date wholesale and resurrects read stories as
        # unread. The queryset stays unevaluated here, so calculate_feed_scores
        # below also runs on instances fetched after the flag update, not before.
        user_subs.filter(needs_unread_recalc=False).update(needs_unread_recalc=True)

        if self.options["compute_scores"]:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            # Bound the prefetch window to DAYS_OF_UNREAD instead of the feed's own
            # unread_cutoff. A single archive subscriber drags feed.unread_cutoff back
            # to DAYS_OF_UNREAD_ARCHIVE (27 years), which made this format the feed's
            # entire archive on every fetch with new stories — ~18s for a 10k story
            # feed — when a subscriber's *effective* window (profile unread_cutoff
            # clamped by mark_read_date) almost never reaches past 30 days. The rare
            # subscriber whose window is older falls back to a targeted per-user
            # query inside calculate_feed_scores; see stories_cutoff there.
            stories_cutoff = max(
                feed.unread_cutoff,
                datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD),
            )
            stories = MStory.objects(story_feed_id=feed.pk, story_date__gte=stories_cutoff)
            stories = Feed.format_stories(stories, feed.pk)
            # The zF reconciliation must use the same bound: on archive feeds the zF
            # zset never expires, so an unbounded range would flag every archived
            # story as "missing" and re-fetch the whole archive from the primary.
            story_hashes = r.zrangebyscore(
                "zF:%s" % feed.pk,
                int(stories_cutoff.strftime("%s")),
                int(time.time() + 60 * 60 * 24),
            )
            missing_story_hashes = set(story_hashes) - set([s["story_hash"] for s in stories])
            if missing_story_hashes:
                missing_stories = MStory.objects(
                    story_feed_id=feed.pk, story_hash__in=missing_story_hashes
                ).read_preference(pymongo.ReadPreference.PRIMARY)
                missing_stories = Feed.format_stories(missing_stories, feed.pk)
                stories = missing_stories + stories
                logging.debug(
                    "   ---> [%-30s] ~FYFound ~SB~FC%s(of %s)/%s~FY~SN un-secondaried stories while computing scores"
                    % (
                        feed.log_title[:30],
                        len(missing_stories),
                        len(missing_story_hashes),
                        len(stories),
                    )
                )
            # S:v4 carries the coverage cutoff alongside the stories so readers can
            # tell whether the prefetch covers their window. The key is versioned
            # (v3 -> v4) because the payload changed shape from a bare list to a
            # dict: during a deploy, old readers keep reading S:v3 (which simply
            # goes cold and falls back to a targeted query) instead of crashing on
            # an unexpected dict.
            cache.set("S:v4:%s" % feed.pk, {"stories": stories, "cutoff": stories_cutoff}, 60)
            logging.debug(
                "   ---> [%-30s] ~FYComputing scores: ~SB%s stories~SN with ~SB%s subscribers ~SN(%s/%s/%s)"
                % (
                    feed.log_title[:30],
                    len(stories),
                    user_subs.count(),
                    feed.num_subscribers,
                    feed.active_subscribers,
                    feed.premium_subscribers,
                )
            )
            # Scoring and AI classification are independent of each other, so a slow
            # scoring pass must not cancel classification. calculate_feed_scores_with_stories
            # carries its own 10 second limit and blows it routinely on feeds with many
            # subscribers and many stories. That TimeoutError used to unwind this whole
            # method, so the classification below was skipped on exactly the busiest
            # feeds — the ones most likely to have new stories to classify.
            # feed_fetcher.py: a teammate's own read state of a team site in a read receipts or personal folder is
            # counted with the team's training, which only a request reading it through the team carries
            # (apps/team/read_rows.py), so it is left flagged above for their next feed list to count.
            scored_subs = user_subs.exclude(
                Exists(TeamReadRow.objects.filter(user_id=OuterRef("user_id"), feed_id=OuterRef("feed_id")))
            )
            try:
                self.calculate_feed_scores_with_stories(scored_subs, stories, stories_cutoff)
            except TimeoutError:
                logging.debug(
                    "   ---> [%-30s] ~BR~FRScoring took too long, still classifying" % (feed.log_title[:30],)
                )

            # AI prompt classifiers: classify only new stories for subscribers with prompts
            if new_story_count > 0:
                try:
                    self.classify_stories_for_subscribers(
                        feed, stories, new_story_count, new_story_hashes=new_story_hashes
                    )
                except TimeoutError:
                    logging.debug(
                        "   ---> [%-30s] ~BR~FRAI classification took too long, skipping"
                        % (feed.log_title[:30],)
                    )
        elif self.options.get("mongodb_replication_lag"):
            logging.debug(
                "   ---> [%-30s] ~BR~FYSkipping computing scores: ~SB%s seconds~SN of mongodb lag"
                % (feed.log_title[:30], self.options.get("mongodb_replication_lag"))
            )

    @timelimit(10)
    def calculate_feed_scores_with_stories(self, user_subs, stories, stories_cutoff=None):
        for sub in user_subs:
            silent = False if getattr(self.options, "verbose", 0) >= 2 else True
            sub.calculate_feed_scores(silent=silent, stories=stories, stories_cutoff=stories_cutoff)

    @timelimit(30)
    def classify_stories_for_subscribers(self, feed, stories, new_story_count, new_story_hashes=None):
        """Classify only new stories with AI prompt classifiers for applicable subscribers.

        Only classifies stories that arrived in this fetch (no backlog).
        Runs inline during feed processing so results are cached before users read.
        """
        from apps.analyzer.models import MClassifierPrompt

        user_ids = MClassifierPrompt.feed_has_prompt_subscribers(feed.pk)
        if not user_ids:
            return

        # Only classify stories that are new from this fetch, not the backlog.
        # add_update_stories reports exactly which hashes it created; prefer those.
        # Picking the newest N by date instead misses genuinely new stories whenever
        # a feed publishes out of order (a story dated behind ones already stored),
        # which left a large share of stories permanently unclassified.
        if new_story_hashes:
            wanted = set(new_story_hashes)
            new_stories = [story for story in stories if story.get("story_hash") in wanted]
        else:
            # Older callers don't report hashes, so fall back to the newest N.
            new_stories = sorted(stories, key=lambda s: s.get("story_date", ""), reverse=True)[
                :new_story_count
            ]

        if not new_stories:
            return

        logging.debug(
            "   ---> [%-30s] ~FC~SBClassifying ~SB%s~SN new stories for ~SB%s~SN prompt users"
            % (feed.log_title[:30], len(new_stories), len(user_ids))
        )

        for user_id in user_ids:
            MClassifierPrompt.classify_stories(user_id, new_stories, feed_ids=[feed.pk])


class Dispatcher:
    def __init__(self, options, num_threads):
        self.options = options
        self.num_threads = num_threads
        self.workers = []

    def add_jobs(self, feeds_queue, feeds_count=1):
        """adds a feed processing job to the pool"""
        self.feeds_queue = feeds_queue
        self.feeds_count = feeds_count

    def run_jobs(self):
        if self.options["single_threaded"] or self.num_threads == 1:
            return dispatch_workers(self.feeds_queue[0], self.options)
        else:
            for i in range(self.num_threads):
                feed_queue = self.feeds_queue[i]
                self.workers.append(
                    multiprocessing.Process(target=dispatch_workers, args=(feed_queue, self.options))
                )
            for i in range(self.num_threads):
                self.workers[i].start()


def dispatch_workers(feed_queue, options):
    worker = FeedFetcherWorker(options)
    return worker.process_feed_wrapper(feed_queue)
