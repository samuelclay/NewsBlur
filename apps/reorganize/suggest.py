"""Sites a reader does not follow yet that fit their folders, for the model to vet.

Discover keeps one embedding vector per feed (SearchFeed in apps/search/models.py). A folder asked
about is the mean of its sites' vectors, and the feeds nearest that mean are its hits.
pick_candidates() filters the hits by the rules in RULES, in that order, and keeps the best of
what is left for each folder. It works on plain data and reads nothing. find_candidates() makes the
reads, each in bulk across every folder, and calls it.

A candidate passes every rule a suggestion has to: it exists, the reader does not follow it, it is
an ordinary public site that subscribing would not refuse (add_feed_ids in
apps/reader/subscription_batch.py), it is healthy and publishing, and it is not the same site as one
the reader follows or as a better candidate.

For a run on a team's folders (apps/reorganize/team_scope.py TeamRunScope, passed as `team`), the
team is the reader: its sites are every site in any of its folders, covered by the run or not, each
as the account holding the team's sites has it (the team's name for it and its mute), and nothing of
anyone's own subscriptions counts, the asker's included. A candidate must also be one the asker
could put in a team folder (team_site_refusals in apps/reader/subscription_batch.py), which no
newsletter, briefing or private branch is (personal_site_reason in apps/team/sites.py).
"""

import datetime
import re
import statistics
from collections import Counter
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

import numpy as np

from apps.reader.models import UserSubscription
from apps.reader.subscription_batch import (
    BANNED_URLS,
    TWITTER_ADDRESS,
    _access_error,
    public_catalog_ids,
    team_site_refusals,
)
from apps.reorganize import sites
from apps.rss_feeds.models import Feed, FeedData
from apps.search.models import SearchFeed
from apps.team.sites import personal_site_reason

# A folder is asked about when at least this many of the sites that will be directly in it are active.
MIN_ACTIVE_SITES = 3
# Hits fetched for each folder before the rules run, and candidates kept for it after them.
HITS_PER_FOLDER = 60
CANDIDATES_PER_FOLDER = 10
# A candidate needs a story at least this recent.
RECENT_DAYS = 90
# Of each folder's own sites, how many the model is shown, and of each candidate's headlines.
FOLDER_SITES_SHOWN = 25
HEADLINES_SHOWN = 3

# The rules, in the order they run. Each removes what it catches from what the ones before it left.
# dup_followed runs before dup_candidate, so a candidate only ever hides another candidate when it
# survives every other rule itself.
RULES = (
    "gone",  # the feed no longer exists, merged or deleted since Discover indexed it
    "followed",  # the reader follows it already
    "kind",  # not an ordinary public site: kind_of() names what it is
    "refused",  # subscribing to it would be refused, as add_feed_ids() refuses it
    "subscribers",  # one subscriber or none and not in the public catalog, so maybe someone's own
    "unhealthy",  # not fetching well: health_problem() says how
    "quiet",  # no story in RECENT_DAYS
    "dup_followed",  # the same title or site_key() as a site the reader follows
    "dup_candidate",  # the same title or site_key() as a candidate with a better score
)

# Hostnames that carry many unrelated sites, each named by the first part of its address there: a
# video channel, a subreddit, an account. site_key() keeps those sites apart. A hostname that is one
# publication with many sections, such as a newspaper's, is not one of these, so its sections count
# as one site.
PLATFORM_HOSTS = frozenset(
    [
        "youtube.com",
        "reddit.com",
        "old.reddit.com",
        "medium.com",
        "substack.com",
        "tumblr.com",
        "wordpress.com",
        "blogspot.com",
        "blogger.com",
        "github.com",
        "gitlab.com",
        "codeberg.org",
        "bsky.app",
        "mastodon.social",
        "threads.net",
        "twitter.com",
        "x.com",
        "instagram.com",
        "facebook.com",
        "linkedin.com",
        "vimeo.com",
        "twitch.tv",
        "soundcloud.com",
        "bandcamp.com",
        "flickr.com",
        "pinterest.com",
        "letterboxd.com",
        "goodreads.com",
        "patreon.com",
        "dev.to",
        "news.google.com",
        "google.com",
        "feeds.feedburner.com",
        "feedburner.com",
        "podcasts.apple.com",
        "open.spotify.com",
        "anchor.fm",
        "feeds.megaphone.fm",
        "feeds.simplecast.com",
        "feeds.libsyn.com",
        "feeds.buzzsprout.com",
        "feeds.transistor.fm",
        "rss.art19.com",
        "omny.fm",
        "rss.app",
        "rsshub.app",
        "fetchrss.com",
        "politepol.com",
        "buttondown.com",
        "buttondown.email",
    ]
)


@dataclass
class FeedRow:
    """What the rules read about one hit, from its Feed row and its stories."""

    feed_id: int
    title: str
    site: Optional[str]  # site_key() of its link and address
    kind: Optional[str]  # kind_of(), or None for an ordinary public site
    refused: bool  # subscribing to it would be refused
    num_subscribers: int
    popular: bool  # in the curated public catalog, PopularFeed in apps/discover/models.py
    health: Optional[str]  # health_problem(), or None when it fetches well
    publishing: bool  # it has a story within RECENT_DAYS


@dataclass
class Followed:
    """The reader's sites, as the rules compare candidates with them."""

    feed_ids: set
    titles: set  # title_key() of each site's title and of the reader's own name for it
    sites: set  # site_key() of each


@dataclass
class Candidate:
    feed_id: int
    score: float  # cosine similarity to the folder's mean vector


@dataclass
class SuggestFolder:
    """One folder to ask the model about, as the vetting message describes it."""

    key: str
    path: list
    site_count: int  # active sites directly in it
    stories_per_month: int  # the median of its active sites'
    sites: list  # [title, address] of up to FOLDER_SITES_SHOWN of its active sites
    candidates: list  # the candidates' digests, best first

    def header(self):
        return {
            "id": self.key,
            "name": sites.folder_label(self.path),
            "site_count": self.site_count,
            "stories_per_month": self.stories_per_month,
            "sites": self.sites,
        }


def pick_candidates(hits, rows, followed, per_folder=CANDIDATES_PER_FOLDER):
    """The candidates for each folder from its `hits`, and how many feeds each rule removed.

    `hits` is {folder key: [(feed id, score), ...]}, `rows` is {feed id: FeedRow}, with no row for a
    feed that no longer exists, and `followed` is the reader's Followed. A feed that is a hit for
    several folders is judged once, by its best score, and stays only in the folder it scored best
    in, the first of them on a tie. Each folder keeps its `per_folder` best.

    Returns ({folder key: [Candidate, ...] best first}, {rule: feeds it removed}).
    """
    best = {}
    for key, folder_hits in hits.items():
        for feed_id, score in folder_hits:
            if feed_id not in best or score > best[feed_id][0]:
                best[feed_id] = (score, key)
    remaining = sorted(best, key=lambda feed_id: -best[feed_id][0])

    removed = Counter()
    for rule in RULES[:-1]:
        test = _RULE_TESTS[rule]
        kept = [feed_id for feed_id in remaining if not test(feed_id, rows.get(feed_id), followed)]
        removed[rule] = len(remaining) - len(kept)
        remaining = kept

    titles, site_keys, kept = set(), set(), []
    for feed_id in remaining:
        row = rows[feed_id]
        title = title_key(row.title)
        if (title and title in titles) or (row.site and row.site in site_keys):
            continue
        kept.append(feed_id)
        titles.add(title)
        site_keys.add(row.site)
    removed["dup_candidate"] = len(remaining) - len(kept)

    candidates = {key: [] for key in hits}
    for feed_id in kept:
        score, key = best[feed_id]
        if len(candidates[key]) < per_folder:
            candidates[key].append(Candidate(feed_id=feed_id, score=score))
    return candidates, dict(removed)


def _is_same_as_followed(row, followed):
    title = title_key(row.title)
    return bool((title and title in followed.titles) or (row.site and row.site in followed.sites))


_RULE_TESTS = {
    "gone": lambda feed_id, row, followed: row is None,
    "followed": lambda feed_id, row, followed: feed_id in followed.feed_ids,
    "kind": lambda feed_id, row, followed: row.kind is not None,
    "refused": lambda feed_id, row, followed: row.refused,
    "subscribers": lambda feed_id, row, followed: row.num_subscribers <= 1 and not row.popular,
    "unhealthy": lambda feed_id, row, followed: row.health is not None,
    "quiet": lambda feed_id, row, followed: not row.publishing,
    "dup_followed": lambda feed_id, row, followed: _is_same_as_followed(row, followed),
}


def unit_vector(total):
    """`total`, a sum of vectors, scaled to unit length, which is the direction of their mean. None
    when it is zero, as when the vectors cancel out."""
    norm = np.linalg.norm(total)
    return (total / norm).tolist() if norm else None


def _folder_vectors(sites_by_folder):
    """{folder key: the unit-length mean of its sites' stored vectors} for each folder of
    `sites_by_folder`, {folder key: feed ids}, with at least one. Each request's vectors are added
    into running sums as it arrives, so no more than one request's are held at a time."""
    folders_of = {}
    for key, feed_ids in sites_by_folder.items():
        for feed_id in feed_ids:
            folders_of.setdefault(feed_id, []).append(key)
    totals = {}
    for feed_id, vector in SearchFeed.content_vectors(folders_of):
        values = np.asarray(vector, dtype=np.float64)
        for key in folders_of[feed_id]:
            totals[key] = totals[key] + values if key in totals else values
    vectors = {}
    for key, total in totals.items():
        vector = unit_vector(total)
        if vector is not None:
            vectors[key] = vector
    return vectors


def title_key(title):
    """A title as the duplicate rules compare it, or None for a missing or placeholder title."""
    key = " ".join((title or "").split()).casefold()
    return key if key and key != "[untitled]" else None


def site_key(feed_link, feed_address):
    """What the duplicate rules compare sites by, or None when neither address names one.

    It is the hostname of the site's link, else of its feed's address, without "www." or "m.", so
    the feeds of one publication (its sections, or the site under another address) are one site,
    while each subdomain, such as each blog on a blogging service, is its own. On one of the
    PLATFORM_HOSTS it also holds the first two segments of the path and the query, which name the
    channel, account or community there. A platform's own home page names no site on it, so then the
    feed's address is tried instead.
    """
    for address in (feed_link, feed_address):
        parts = _url_parts(address)
        if parts is None:
            continue
        host = re.sub(r"^(www|m)\.", "", parts.hostname)
        if host not in PLATFORM_HOSTS:
            return host
        segments = [segment for segment in parts.path.split("/") if segment][:2]
        if segments or parts.query:
            return ("/".join([host] + segments) + ("?" + parts.query if parts.query else "")).lower()
    return None


def _url_parts(address):
    """The parts of an absolute http or https address with a hostname, or None, as _hostname() in
    apps/reorganize/sites.py reads an address."""
    if not isinstance(address, str) or not address.strip():
        return None
    try:
        parts = urlsplit(address.strip())
        hostname = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not hostname:
        return None
    return parts


def kind_of(feed):
    """What `feed` is when it is not an ordinary public site, or None: a reader's private copy of a
    feed, an email newsletter, a feed NewsBlur makes from a web page, a daily briefing, or a Twitter
    feed, which index_feed_for_search() in apps/rss_feeds/models.py and add_feed_ids() leave out."""
    if feed.is_private_branch:
        return "branch"
    if feed.is_newsletter:
        return "newsletter"
    if feed.is_webfeed:
        return "webfeed"
    if feed.is_daily_briefing:
        return "daily_briefing"
    if TWITTER_ADDRESS.match(feed.feed_address):
        return "twitter"
    return None


def health_problem(feed):
    """Why `feed` is not fetching well, or None."""
    if not feed.active:
        return "inactive"
    if feed.has_feed_exception:
        return "failing"
    if not feed.fetched_once:
        return "never_fetched"
    if feed.is_forbidden:
        return "forbidden"
    return None


def askable_folders(user, folders, muted=(), team=None):
    """The keys of the folders of `folders` that find_candidates() can ask about, with `folders`,
    `muted` and `team` as it takes them (_active_sites)."""
    return set(_active_sites(folders, _subscriptions(user, team), muted))


def find_candidates(user, folders, muted=(), folder_limit=None, asked=None, team=None):
    """The folders worth asking the model about, each with its candidates.

    `folders` is the list derive.final_folders() in apps/reorganize/derive.py returns, and `muted`
    the sites the proposal mutes. A folder can be asked about when at least MIN_ACTIVE_SITES of the
    sites that will be directly in it are active (_active_sites). With `asked`, only the folders
    whose keys it holds can be, as a revision asks only about the folders it creates; the others
    still count as the reader's, so no candidate is a site already in one of them, such as a site
    suggested for it. Of those, up to `folder_limit` are chosen, the ones with the
    most active sites and the first of them on a tie, before any vector is read, so only their
    sites' vectors are. A chosen folder is asked about when at least one of its active sites has a
    stored vector, and its vector is the mean of theirs. A chosen folder with none is not asked
    about, and no other takes its place.

    With `team`, a TeamRunScope (apps/reorganize/team_scope.py), the folders are the team's and the
    team is the reader, as the module's docstring says; `user`, who asked for the run, is only whom
    subscribing is checked for.

    Returns {"folders": [SuggestFolder] in the order of `folders`, holding only the folders with
    candidates, "queried": how many folders were asked about, "removed": {rule: feeds removed}}.
    """
    subscriptions = _subscriptions(user, team)
    active = _active_sites(folders, subscriptions, muted)
    chosen = [key for key in active if asked is None or key in asked]
    if folder_limit is not None and len(chosen) > folder_limit:
        chosen = sorted(chosen, key=lambda key: -len(active[key]))[:folder_limit]

    vectors = _folder_vectors({key: active[key] for key in chosen})
    queried = [folder for folder in folders if folder["key"] in vectors]
    if not queried:
        return {"folders": [], "queried": 0, "removed": {}}

    followed_ids = (
        set(subscriptions)
        | set(team.feed_ids if team is not None else ())
        | {feed_id for folder in folders for feed_id in folder["feed_ids"]}
    )
    found = SearchFeed.nearest_feeds(
        [(vectors[folder["key"]], followed_ids) for folder in queried], HITS_PER_FOLDER
    )
    hits = {folder["key"]: folder_hits for folder, folder_hits in zip(queried, found)}

    feeds = Feed.objects.in_bulk({feed_id for folder_hits in hits.values() for feed_id, _ in folder_hits})
    newest = sites._newest_stories(list(feeds))
    rows = _feed_rows(user, feeds, newest, team)
    followed_feeds = {
        row["id"]: row
        for row in Feed.objects.filter(pk__in=list(followed_ids)).values(
            "id", "feed_title", "feed_link", "feed_address", "average_stories_per_month"
        )
    }
    candidates, removed = pick_candidates(hits, rows, _followed(followed_ids, followed_feeds, subscriptions))

    described = _describe_candidates(feeds, newest, [item for items in candidates.values() for item in items])
    suggest_folders = []
    for folder in queried:
        if not candidates[folder["key"]]:
            continue
        feed_ids = active[folder["key"]]
        suggest_folders.append(
            SuggestFolder(
                key=folder["key"],
                path=folder["path"],
                site_count=len(feed_ids),
                stories_per_month=_median_stories(feed_ids, followed_feeds),
                sites=[
                    _site_line(followed_feeds[feed_id], subscriptions[feed_id])
                    for feed_id in feed_ids[:FOLDER_SITES_SHOWN]
                    if feed_id in followed_feeds
                ],
                candidates=[described[candidate.feed_id] for candidate in candidates[folder["key"]]],
            )
        )
    return {"folders": suggest_folders, "queried": len(queried), "removed": removed}


def _subscriptions(user, team=None):
    """{feed id: {"feed_id", "user_title", "active"}} for each of `user`'s subscriptions, or with
    `team` (TeamRunScope) for each of the team's sites, from the subscriptions of the account holding
    them, which hold the team's name for each and its mute. One query."""
    if team is not None:
        rows = UserSubscription.objects.filter(user_id=team.holder_id, feed_id__in=list(team.feed_ids))
    else:
        rows = UserSubscription.objects.filter(user=user)
    return {row["feed_id"]: row for row in rows.values("feed_id", "user_title", "active")}


def _active_sites(folders, subscriptions, muted):
    """{folder key: its active feed ids} for each folder of `folders` with at least MIN_ACTIVE_SITES
    of them. A site is active when the reader follows it, in `subscriptions`, and neither the reader
    nor the proposal has muted it, the proposal's mutes being `muted`. A suggested site in a folder
    is one the reader does not follow yet, so it never counts."""
    muted = set(muted)
    active = {}
    for folder in folders:
        feed_ids = [
            feed_id
            for feed_id in folder["feed_ids"]
            if feed_id in subscriptions and subscriptions[feed_id]["active"] and feed_id not in muted
        ]
        if len(feed_ids) >= MIN_ACTIVE_SITES:
            active[folder["key"]] = feed_ids
    return active


def _feed_rows(user, feeds, newest, team=None):
    """{feed id: FeedRow} for each of `feeds`, {feed id: Feed}, with `newest`, the newest stories
    _newest_stories() in apps/reorganize/sites.py found for them. With `team` (TeamRunScope), a feed
    is also refused when `user` could not put it in a team folder (_team_refusals)."""
    popular_ids = public_catalog_ids(feeds)
    team_refused = _team_refusals(user, feeds, team) if team is not None else set()
    recent = datetime.datetime.utcnow() - datetime.timedelta(days=RECENT_DAYS)
    newest_times = {feed_id: stories[0][1] for feed_id, stories in newest.items() if stories}
    suspects = [
        feed.pk
        for feed in feeds.values()
        if sites.might_be_dead(
            newest_times.get(feed.pk), feed.last_story_date, feed.stories_last_month, recent
        )
    ]
    with_recent_stories = sites.feeds_with_stories_since(suspects, recent)
    suspects = set(suspects)

    rows = {}
    for feed_id, feed in feeds.items():
        rows[feed_id] = FeedRow(
            feed_id=feed_id,
            title=feed.feed_title or "",
            site=site_key(feed.feed_link, feed.feed_address),
            kind=kind_of(feed),
            # The Twitter check asks the remote account, and kind_of() already leaves Twitter out.
            refused=_access_error(user, feed, False, popular_ids, BANNED_URLS, None) is not None
            or feed_id in team_refused,
            num_subscribers=feed.num_subscribers,
            popular=feed_id in popular_ids,
            health=health_problem(feed),
            publishing=feed_id not in suspects or feed_id in with_recent_stories,
        )
    return rows


def _team_refusals(user, feeds, team):
    """The ids of those of `feeds` that `user` could not put in a folder of `team`'s: one that
    team_site_refusals() in apps/reader/subscription_batch.py refuses, as every path that files a
    site in a team folder asks it, or that personal_site_reason() in apps/team/sites.py keeps in its
    follower's own folders. team_site_refusals() is asked only about ordinary public sites
    (kind_of()), since the "kind" rule leaves the rest out anyway and it would ask the remote account
    about a Twitter feed. Today the "refused" rule's own check refuses each feed it refuses, whoever
    asks, so the asker's own subscriptions, which it reads, can let nothing more through."""
    ordinary = {feed_id: feed for feed_id, feed in feeds.items() if kind_of(feed) is None}
    refused = set(team_site_refusals(user, team.feed_ids, ordinary, BANNED_URLS))
    return refused | {feed_id for feed_id, feed in feeds.items() if personal_site_reason(feed)}


def _followed(feed_ids, feeds, subscriptions):
    titles, site_keys = set(), set()
    for feed_id, feed in feeds.items():
        for title in (feed["feed_title"], (subscriptions.get(feed_id) or {}).get("user_title")):
            key = title_key(title)
            if key:
                titles.add(key)
        key = site_key(feed["feed_link"], feed["feed_address"])
        if key:
            site_keys.add(key)
    return Followed(feed_ids=set(feed_ids), titles=titles, sites=site_keys)


def _describe_candidates(feeds, newest, candidates):
    """{feed id: the candidate as the vetting message shows it}, from each Feed in `feeds`."""
    feed_ids = [candidate.feed_id for candidate in candidates]
    taglines = dict(FeedData.objects.filter(feed_id__in=feed_ids).values_list("feed_id", "feed_tagline"))
    story_hashes = {
        feed_id: [story_hash for story_hash, _ in newest.get(feed_id, [])[:HEADLINES_SHOWN]]
        for feed_id in feed_ids
    }
    titles = sites._story_titles([story_hash for hashes in story_hashes.values() for story_hash in hashes])

    described = {}
    for feed_id in feed_ids:
        feed = feeds[feed_id]
        digest = {
            "id": feed_id,
            "title": sites._text(feed.feed_title, sites.TITLE_LIMIT),
            "address": sites._address({"feed_link": feed.feed_link, "feed_address": feed.feed_address}),
        }
        tagline = sites._text(taglines.get(feed_id), sites.TAGLINE_LIMIT)
        if tagline:
            digest["tagline"] = tagline
        headlines = [
            sites._text(titles[story_hash], sites.HEADLINE_LIMIT)
            for story_hash in story_hashes[feed_id]
            if titles.get(story_hash)
        ]
        if headlines:
            digest["headlines"] = headlines
        digest["subscribers"] = feed.num_subscribers
        digest["stories_per_month"] = feed.average_stories_per_month or 0
        described[feed_id] = digest
    return described


def _site_line(feed, subscription):
    """One of a folder's own sites as the vetting message lists it: [title, address]."""
    title = subscription["user_title"] or feed["feed_title"]
    return [sites._text(title, sites.TITLE_LIMIT), sites._address(feed)]


def _median_stories(feed_ids, feeds):
    counts = [feeds[feed_id]["average_stories_per_month"] or 0 for feed_id in feed_ids if feed_id in feeds]
    return int(round(statistics.median(counts))) if counts else 0
