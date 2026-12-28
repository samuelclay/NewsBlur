import datetime
import http.client
import re
import time
import traceback
import urllib.error
import urllib.parse
import zlib
from socket import error as SocketError

import feedparser
import requests
from django.conf import settings
from django.contrib.sites.models import Site
from django.utils.encoding import smart_bytes, smart_str
from django.utils.text import compress_string as compress_string_with_gzip
from mongoengine.queryset import NotUniqueError
from OpenSSL.SSL import Error as OpenSSLError
from pyasn1.error import PyAsn1Error
from sentry_sdk import capture_exception, flush

from apps.rss_feeds.models import MFeedPage
from apps.rss_feeds.text_importer import is_blocked_response, redact_proxy_error
from apps.statistics.rscrapingbee import RScrapingBee
from utils import log as logging
from utils.feed_functions import TimeoutError, timelimit
from utils.kasaro import KASARO_SKIP_STATUSES, fetch_kasaro, scrapingbee_origin_status
from utils.twitter_fetcher import is_x_host
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url

# from utils.feed_functions import mail_feed_error_to_admin

BROKEN_PAGES = [
    "tag:",
    "info:",
    "uuid:",
    "urn:",
    "[]",
]

# Also change in reader_utils.js.
BROKEN_PAGE_URLS = [
    "nytimes.com",
    "github.com",
    "washingtonpost.com",
    "stackoverflow.com",
    "stackexchange.com",
    "twitter.com",
    "rankexploits",
    "gamespot.com",
    "espn.com",
    "royalroad.com",
]


def is_page_disabled(url):
    lower_url = url.lower()
    if any(s in lower_url for s in BROKEN_PAGE_URLS) or is_x_host(url):
        return True

    # Match publisher opt-outs by hostname, as in reader_utils.js. Other sites may link to them.
    if "://" not in url and not url.startswith("//"):
        url = "//" + url
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").rstrip(".")
    except ValueError:
        return False
    return host == "teltarif.de" or host.endswith(".teltarif.de")


class PageImporter(object):
    def __init__(self, feed, story=None, request=None):
        self.feed = feed
        self.story = story
        self.request = request

    @property
    def headers(self):
        return {
            "User-Agent": "NewsBlur Page Fetcher - %s subscriber%s - %s %s"
            % (
                self.feed.num_subscribers,
                "s" if self.feed.num_subscribers != 1 else "",
                self.feed.permalink,
                self.feed.fake_user_agent,
            ),
        }

    def fetch_page(self, urllib_fallback=False, requests_exception=None):
        try:
            return self.fetch_page_timeout(
                urllib_fallback=urllib_fallback, requests_exception=requests_exception
            )
        except TimeoutError:
            logging.user(
                self.request,
                "   ***> [%-30s] ~FBPage fetch ~SN~FRfailed~FB due to timeout" % (self.feed.log_title[:30]),
            )

    @timelimit(10)
    def fetch_page_timeout(self, urllib_fallback=False, requests_exception=None):
        html = None
        feed_link = self.feed.feed_link
        if not feed_link:
            self.save_no_page(reason="No feed link")
            return

        if feed_link.startswith("www"):
            self.feed.feed_link = "http://" + feed_link
        try:
            if any(feed_link.startswith(s) for s in BROKEN_PAGES):
                self.save_no_page(reason="Broken page")
                return
            elif is_page_disabled(feed_link):
                self.save_no_page(reason="Banned")
                return
            elif feed_link.startswith("http"):
                if urllib_fallback:
                    response = safe_requests_get(feed_link, headers=self.headers, timeout=10)
                    time.sleep(0.01)  # Grrr, GIL.
                    data = self._decode_response(response)
                else:
                    try:
                        response = safe_requests_get(feed_link, headers=self.headers, timeout=10)
                        if getattr(response, "connection", None):
                            response.connection.close()
                    except requests.exceptions.TooManyRedirects:
                        response = safe_requests_get(feed_link, timeout=10)
                    except (
                        UnsafeUrlError,
                        AttributeError,
                        SocketError,
                        OpenSSLError,
                        PyAsn1Error,
                        TypeError,
                        requests.adapters.ReadTimeout,
                    ) as e:
                        logging.debug(
                            "   ***> [%-30s] Page fetch failed using requests: %s"
                            % (self.feed.log_title[:30], e)
                        )
                        self.save_no_page(reason="Page fetch failed")
                        return
                    encoding = response.encoding
                    content = response.content

                    # When servers don't specify charset in Content-Type header, requests
                    # defaults to ISO-8859-1 per RFC 2616, but most modern sites use UTF-8.
                    # Check if the HTML declares UTF-8 charset and use that instead.
                    if encoding and encoding.lower() in ("iso-8859-1", "latin-1", "latin1"):
                        content_start = content[:1024].lower()
                        if (
                            content.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
                            or b'charset="utf-8"' in content_start
                            or b"charset='utf-8'" in content_start
                            or b"charset=utf-8" in content_start
                        ):
                            encoding = "utf-8"

                    try:
                        data = content.decode(encoding or "utf-8")
                    except (UnicodeDecodeError, LookupError):
                        data = content.decode("utf-8", errors="replace")
            else:
                try:
                    data = open(feed_link, "r").read()
                except IOError:
                    self.feed.feed_link = "http://" + feed_link
                    return self.fetch_page(urllib_fallback=True)
            if data:
                html = self.rewrite_page(data)
                if html:
                    self.save_page(html)
                else:
                    self.save_no_page(reason="No HTML found")
                    return
            else:
                self.save_no_page(reason="No data found")
                return
        except (
            ValueError,
            urllib.error.URLError,
            http.client.BadStatusLine,
            http.client.InvalidURL,
            requests.exceptions.ConnectionError,
            UnsafeUrlError,
        ) as e:
            logging.debug("   ***> [%-30s] Page fetch failed: %s" % (self.feed.log_title[:30], e))
            self.feed.save_page_history(401, "Bad URL", e)
            try:
                validate_public_url(self.feed.feed_address)
                fp = feedparser.parse(self.feed.feed_address)
            except (UnsafeUrlError, urllib.error.HTTPError, urllib.error.URLError) as e:
                return html
            feed_link = fp.feed.get("link", "")
            self.feed.save()
        except http.client.IncompleteRead as e:
            logging.debug("   ***> [%-30s] Page fetch failed: %s" % (self.feed.log_title[:30], e))
            self.feed.save_page_history(500, "IncompleteRead", e)
        except (requests.exceptions.RequestException, requests.packages.urllib3.exceptions.HTTPError) as e:
            logging.debug(
                "   ***> [%-30s] Page fetch failed using requests: %s" % (self.feed.log_title[:30], e)
            )
            # mail_feed_error_to_admin(self.feed, e, local_vars=locals())
            return self.fetch_page(urllib_fallback=True, requests_exception=e)
        except Exception as e:
            logging.debug("[%d] ! -------------------------" % (self.feed.id,))
            tb = traceback.format_exc()
            logging.debug(tb)
            logging.debug("[%d] ! -------------------------" % (self.feed.id,))
            self.feed.save_page_history(500, "Error", tb)
            # mail_feed_error_to_admin(self.feed, e, local_vars=locals())
            if not settings.DEBUG and hasattr(settings, "SENTRY_DSN") and settings.SENTRY_DSN:
                capture_exception(e)
                flush()
            if not urllib_fallback:
                return self.fetch_page(urllib_fallback=True)
        else:
            self.feed.save_page_history(200, "OK")

        return html

    def fetch_story(self):
        html = None
        try:
            html = self._fetch_story()
        except TimeoutError:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal story~FY: timed out")
        except requests.exceptions.TooManyRedirects:
            logging.user(self.request, "~SN~FRFailed~FY to fetch ~FGoriginal story~FY: too many redirects")

        return html

    @timelimit(30)
    def _fetch_story(self):
        html = None
        story_permalink = self.story.story_permalink

        if not self.feed:
            return
        if any(story_permalink.startswith(s) for s in BROKEN_PAGES):
            return
        if is_page_disabled(story_permalink):
            return
        if not story_permalink.startswith("http"):
            return

        try:
            response = safe_requests_get(story_permalink, headers=self.headers, timeout=10)
            if getattr(response, "connection", None):
                response.connection.close()
        except (
            UnsafeUrlError,
            AttributeError,
            SocketError,
            OpenSSLError,
            PyAsn1Error,
            requests.exceptions.ConnectionError,
            requests.exceptions.TooManyRedirects,
            requests.adapters.ReadTimeout,
        ) as e:
            try:
                response = safe_requests_get(story_permalink, timeout=10)
            except (
                UnsafeUrlError,
                AttributeError,
                SocketError,
                OpenSSLError,
                PyAsn1Error,
                requests.exceptions.ConnectionError,
                requests.exceptions.TooManyRedirects,
                requests.adapters.ReadTimeout,
            ) as e:
                logging.debug(
                    "   ***> [%-30s] Original story fetch failed using requests: %s"
                    % (self.feed.log_title[:30], e)
                )
                return

        if self._is_blocked_response(response):
            logging.user(
                self.request,
                "~SN~FYOriginal story ~FRblocked~FY (%s), retrying with ScrapingBee: %s"
                % (response.status_code, story_permalink),
            )
            data = self._fetch_blocked_story(story_permalink, response.status_code)
        else:
            data = self._decode_response(response)

        if data:
            data = data.replace("\xc2\xa0", " ")  # Non-breaking space, is mangled when encoding is not utf-8
            data = data.replace("\\u00a0", " ")  # Non-breaking space, is mangled when encoding is not utf-8
            html = self.rewrite_page(data)
            if not html:
                return
            self.save_story(html)

        return html

    def _decode_response(self, response):
        encoding = response.encoding
        content = response.content

        # When servers don't specify charset in Content-Type header, requests
        # defaults to ISO-8859-1 per RFC 2616, but most modern sites use UTF-8.
        # Check if the HTML declares UTF-8 charset and use that instead.
        if encoding and encoding.lower() in ("iso-8859-1", "latin-1", "latin1"):
            content_start = content[:1024].lower()
            if (
                content.startswith(b"\xef\xbb\xbf")  # UTF-8 BOM
                or b'charset="utf-8"' in content_start
                or b"charset='utf-8'" in content_start
                or b"charset=utf-8" in content_start
            ):
                encoding = "utf-8"

        try:
            return content.decode(encoding or "utf-8")
        except (UnicodeDecodeError, LookupError):
            return content.decode("utf-8", errors="replace")

    def _is_blocked_response(self, response):
        """Check if a response indicates the request was blocked by anti-bot protection.
        The statuses and challenge markers live in apps/rss_feeds/text_importer.py so
        Story view and Text view agree on what a block looks like."""
        return is_blocked_response(response)

    def _fetch_blocked_story(self, url, direct_status):
        """Use the same backup as the feed when the primary proxy is also blocked."""
        api_key = getattr(settings, "SCRAPINGBEE_API_KEY", None)
        if not api_key:
            logging.user(self.request, "~SN~FRScrapingBee API key not configured")
            return None
        try:
            validate_public_url(url)
        except UnsafeUrlError as e:
            logging.user(self.request, "~SN~FRScrapingBee original story URL rejected: %s" % e)
            return None

        params = {
            "api_key": api_key,
            "url": url,
            "render_js": "false",
            "return_page_source": "true",
        }

        try:
            response = requests.get("https://app.scrapingbee.com/api/v1", params=params, timeout=15)
            RScrapingBee.record_response("original_story", response, url=url)
            if response.status_code == 200 and response.content and not is_blocked_response(response):
                logging.user(
                    self.request,
                    "~SN~FGScrapingBee original story fetch succeeded: ~SB%s bytes" % len(response.content),
                )
                return smart_str(response.content)
            if scrapingbee_origin_status(response) in KASARO_SKIP_STATUSES:
                return None
            logging.user(
                self.request,
                "~SN~FRScrapingBee original story fetch failed: status %s" % response.status_code,
            )
        except Exception as e:
            RScrapingBee.record("original_story", None, url=url)
            # The raw exception can carry the request URL with the API key in it, see
            # redact_proxy_error in apps/rss_feeds/text_importer.py.
            logging.user(
                self.request,
                "~SN~FRScrapingBee original story fetch error: %s" % redact_proxy_error(e, api_key),
            )
        if direct_status in KASARO_SKIP_STATUSES:
            return None
        backup = fetch_kasaro(url, source="original_story", feed=self.feed)
        return self._decode_response(backup) if backup is not None else None

    def save_story(self, html):
        self.story.original_page_z = zlib.compress(smart_bytes(html))
        try:
            self.story.save()
        except NotUniqueError:
            pass

    def save_no_page(self, reason=None):
        logging.debug(
            "   ---> [%-30s] ~FYNo original page: %s / %s"
            % (self.feed.log_title[:30], reason, self.feed.feed_link)
        )
        self.feed.has_page = False
        self.feed.save()
        self.feed.save_page_history(404, f"Feed has no original page: {reason}")

    def rewrite_page(self, response):
        BASE_RE = re.compile(r"<head(.*?)>", re.I)
        base_code = '<base href="%s" />' % (self.feed.feed_link,)

        html = BASE_RE.sub("<head\1> " + base_code, response)

        if "<base href" not in html:
            html = "%s %s" % (base_code, html)

        # html = self.fix_urls(html)

        return html.strip()

    def fix_urls(self, document):
        # BEWARE: This will rewrite URLs inside of <script> tags. You know, like
        # Google Analytics. Ugh.

        FIND_RE = re.compile(r'\b(href|src)\s*=\s*("[^"]*"|\'[^\']*\'|[^"\'<>=\s]+)')
        ret = []
        last_end = 0

        for match in FIND_RE.finditer(document):
            url = match.group(2)
            if url[0] in "\"'":
                url = url.strip(url[0])
            parsed = urllib.parse.urlparse(url)
            if parsed.scheme == parsed.netloc == "":  # relative to domain
                url = urllib.parse.urljoin(self.feed.feed_link, url)
                ret.append(document[last_end : match.start(2)])
                ret.append('"%s"' % (url,))
                last_end = match.end(2)
        ret.append(document[last_end:])

        return "".join(ret)

    def save_page(self, html):
        saved = False

        if not html or len(html) < 100:
            return

        if settings.BACKED_BY_AWS.get("pages_on_node"):
            saved = self.save_page_node(html)
            if saved and self.feed.s3_page and settings.BACKED_BY_AWS.get("pages_on_s3"):
                self.delete_page_s3()

        if settings.BACKED_BY_AWS.get("pages_on_s3") and not saved:
            saved = self.save_page_s3(html)

        if not saved:
            try:
                feed_page = MFeedPage.objects.get(feed_id=self.feed.pk)
                # feed_page.page_data = html.encode('utf-8')
                if feed_page.page() == html:
                    logging.debug(
                        "   ---> [%-30s] ~FYNo change in page data: %s"
                        % (self.feed.log_title[:30], self.feed.feed_link)
                    )
                else:
                    # logging.debug('   ---> [%-30s] ~FYChange in page data: %s (%s/%s %s/%s)' % (self.feed.log_title[:30], self.feed.feed_link, type(html), type(feed_page.page()), len(html), len(feed_page.page())))
                    feed_page.page_data = zlib.compress(smart_bytes(html))
                    feed_page.save()
            except MFeedPage.DoesNotExist:
                feed_page = MFeedPage.objects.create(
                    feed_id=self.feed.pk, page_data=zlib.compress(smart_bytes(html))
                )
            return feed_page

    @property
    def node_page_url(self):
        domain = "node-page.service.consul:8008"
        if settings.DOCKERBUILD:
            domain = "node:8008"
        return "http://%s/original_page/%s" % (domain, self.feed.pk)

    def delete_page(self):
        """Delete the stored page from wherever save_page put it. Returns whether the page
        is gone, so Feed.expire_original_page can try again after a failure."""
        if settings.BACKED_BY_AWS.get("pages_on_node"):
            # node/original_page.coffee answers 200 whether or not there was a file.
            try:
                response = requests.delete(self.node_page_url, timeout=10)
            except requests.exceptions.RequestException as e:
                logging.debug(
                    "   ---> [%-30s] ~FRFailed to delete page on node: %s" % (self.feed.log_title[:30], e)
                )
                return False
            if response.status_code != 200:
                logging.debug(
                    "   ---> [%-30s] ~FRFailed to delete page on node: %s"
                    % (self.feed.log_title[:30], response.status_code)
                )
                return False
        if settings.BACKED_BY_AWS.get("pages_on_s3") and self.feed.s3_page:
            self.delete_page_s3()
        MFeedPage.objects(feed_id=self.feed.pk).delete()
        return True

    def save_page_node(self, html):
        url = self.node_page_url
        compressed_html = zlib.compress(smart_bytes(html))
        response = requests.post(
            url,
            files={
                "original_page": compressed_html,
                # 'original_page': html,
            },
        )
        if response.status_code == 200:
            return True
        else:
            logging.debug(
                "   ---> [%-30s] ~FRFailed to save page to node: %s (%s bytes)"
                % (self.feed.log_title[:30], response.status_code, len(compressed_html))
            )

    def save_page_s3(self, html):
        expires = datetime.datetime.utcnow() + datetime.timedelta(days=60)
        expires = expires.strftime("%a, %d %b %Y %H:%M:%S GMT")
        s3_object = settings.S3_CONN.Object(settings.S3_PAGES_BUCKET_NAME, self.feed.s3_pages_key)
        s3_object.put(
            Body=compress_string_with_gzip(html.encode("utf-8")),
            ContentType="text/html",
            ContentEncoding="gzip",
            Expires=expires,
            ACL="public-read",
        )

        try:
            feed_page = MFeedPage.objects.get(feed_id=self.feed.pk)
            feed_page.delete()
            logging.debug("   ---> [%-30s] ~FYTransfering page data to S3..." % (self.feed.log_title[:30]))
        except MFeedPage.DoesNotExist:
            pass

        if not self.feed.s3_page:
            self.feed.s3_page = True
            self.feed.save()

        return True

    def delete_page_s3(self):
        k = settings.S3_CONN.Bucket(settings.S3_PAGES_BUCKET_NAME).Object(key=self.feed.s3_pages_key)
        k.delete()

        self.feed.s3_page = False
        self.feed.save()
