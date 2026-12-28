#!/usr/bin/env python
# -*- coding: utf-8 -*-


__version__ = "0.0.3"

try:
    __FEEDFINDER2_SETUP__
except NameError:
    __FEEDFINDER2_SETUP__ = False

if not __FEEDFINDER2_SETUP__:
    __all__ = ["find_feeds"]

    from bs4 import BeautifulSoup
    from six.moves.urllib import parse as urlparse

    from utils import log as logging
    from utils.url_safety import safe_requests_get


class FeedAuthenticationRequired(Exception):
    """The requested URL challenged the reader to sign in."""


def check_feed_auth(response):
    # A login page can advertise unrelated public feeds. Some sites also use 401
    # for bot blocks, so only stop discovery on a challenge. utils/feedfinder_forman.py
    if response.status_code == 401 and response.headers.get("WWW-Authenticate"):
        raise FeedAuthenticationRequired


def coerce_url(url):
    url = url.strip()
    if url.startswith("feed://"):
        return "http://{0}".format(url[7:])
    for proto in ["http://", "https://"]:
        if url.startswith(proto):
            return url
    return "http://{0}".format(url)


class FeedFinder(object):
    text = None

    def __init__(self, user_agent=None):
        if user_agent is None:
            user_agent = "NewsBlur Feed Finder"
        self.user_agent = user_agent

    def get_feed(self, url, skip_user_agent=False):
        try:
            r = safe_requests_get(
                url, headers={"User-Agent": self.user_agent if not skip_user_agent else None}, timeout=15
            )
        except Exception as e:
            logging.warning("Error while getting '{0}'".format(url))
            logging.warning("{0}".format(e))
            return None
        check_feed_auth(r)
        if not skip_user_agent and (r.status_code in [403, 204, 202] or not r.text.strip()):
            return self.get_feed(url, skip_user_agent=True)
        self.text = r.text
        return self.text

    def is_feed_data(self, text):
        data = text.lower()
        if data and data[:100].count("<html"):
            return False
        if self.is_wp_json_data(text):
            return True
        return data.count("<rss") + data.count("<rdf") + data.count("<feed") + data.count("jsonfeed.org")

    def is_wp_json_data(self, text):
        """Check if text looks like a WordPress REST API JSON response."""
        text = text.strip()
        if not text.startswith("["):
            return False
        snippet = text[:2000]
        return '"rendered"' in snippet and '"link"' in snippet and '"type"' in snippet

    def is_feed(self, url):
        try:
            text = self.get_feed(url)
        except FeedAuthenticationRequired:
            return False
        if text is None:
            return False
        return self.is_feed_data(text)

    def is_feed_url(self, url):
        return any(map(url.lower().endswith, [".rss", ".rdf", ".xml", ".atom", ".json"]))

    def is_feedlike_url(self, url):
        return any(map(url.lower().count, ["rss", "rdf", "xml", "atom", "feed", "json"]))


def url_is_feed(url, user_agent=None):
    """Return True only when the document at this URL is itself a feed.

    Unlike find_feeds(), this does NOT scrape <link>/<a> tags for a feed that a
    web *page* merely references -- it answers the narrower question "is the thing
    served at this URL already an RSS/Atom/JSON feed?" Used to short-circuit the
    Web Feed page-monitoring flow: when a user pastes a real feed URL we route
    them to a normal (free) subscription, but a page that only links to a feed is
    left alone because that referenced feed may not be the one they want.
    utils/feedfinder_forman.py
    """
    finder = FeedFinder(user_agent=user_agent)
    return bool(finder.is_feed(coerce_url(url)))


def find_feeds(url, check_all=False, user_agent=None):
    finder = FeedFinder(user_agent=user_agent)

    # Format the URL properly.
    url = coerce_url(url)

    # Download the requested URL.
    feed_text = finder.get_feed(url)
    if feed_text is None:
        return []

    # Check if it is already a feed.
    if finder.is_feed_data(feed_text):
        return [url]

    # Look for <link> tags.
    logging.info("Looking for <link> tags.")
    try:
        tree = BeautifulSoup(feed_text, features="lxml")
    except ValueError:
        return []
    links = []
    for link in tree.findAll("link"):
        if link.get("type") in [
            "application/rss+xml",
            "text/xml",
            "application/atom+xml",
            "application/x.atom+xml",
            "application/x-atom+xml",
            "application/json",
        ]:
            links.append(urlparse.urljoin(url, link.get("href", "")))

    # Check the detected links.
    urls = list(filter(finder.is_feed, links))
    logging.info("Found {0} feed <link> tags.".format(len(urls)))
    if len(urls) and not check_all:
        return sort_urls(urls)

    # Look for <a> tags.
    logging.info("Looking for <a> tags.")
    local, remote = [], []
    for a in tree.findAll("a"):
        href = a.get("href", None)
        if href is None:
            continue
        if "://" not in href and finder.is_feed_url(href):
            local.append(href)
        if finder.is_feedlike_url(href):
            remote.append(href)

    # Check the local URLs.
    local = [urlparse.urljoin(url, l) for l in local]
    urls += list(filter(finder.is_feed, local))
    logging.info("Found {0} local <a> links to feeds.".format(len(urls)))
    if len(urls) and not check_all:
        return sort_urls(urls)

    # Check the remote URLs.
    remote = [urlparse.urljoin(url, l) for l in remote]
    urls += list(filter(finder.is_feed, remote))
    logging.info("Found {0} remote <a> links to feeds.".format(len(urls)))
    if len(urls) and not check_all:
        return sort_urls(urls)

    # Guessing potential URLs.
    if not any(ignored_domain in url for ignored_domain in ["openrss", "feedburner"]):
        fns = ["atom.xml", "index.atom", "index.rdf", "rss.xml", "index.xml", "index.rss", "index.json"]
        urls += list(filter(finder.is_feed, [urlparse.urljoin(url, f) for f in fns]))
    return sort_urls(urls)


def url_feed_prob(url):
    if "comments" in url:
        return -2
    if "georss" in url:
        return -1
    kw = ["atom", "rss", "rdf", ".xml", "feed", "json"]
    for p, t in zip(list(range(len(kw), 0, -1)), kw):
        if t in url:
            return p
    return 0


def sort_urls(feeds):
    return sorted(list(set(feeds)), key=url_feed_prob, reverse=True)


if __name__ == "__main__":
    print(find_feeds("www.preposterousuniverse.com/blog/"))
    print(find_feeds("http://xkcd.com"))
    print(find_feeds("dan.iel.fm/atom.xml"))
    print(find_feeds("dan.iel.fm", check_all=True))
    print(find_feeds("kapadia.github.io"))
    print(find_feeds("blog.jonathansick.ca"))
    print(find_feeds("asdasd"))
