"""apps/describe/models.py: Mongo documents behind the Describe feed search.

A Describe search turns a written description of what someone wants to read
("reviews of iOS apps with lots of screenshots") into a ranked list of feeds.
Every search is stored per user so the history rail can replay it instantly
without re-running the pipeline in apps/describe/pipeline.py.
"""

import datetime
import hashlib
import html
import re
from urllib.parse import urlparse

import mongoengine as mongo
from bson.objectid import ObjectId
from django.utils.html import escape, strip_tags
from django.utils.translation import gettext

# apps/describe/models.py: only the most recent searches are kept per user.
HISTORY_LIMIT = 20
# apps/describe/models.py: a finished search never shows more feeds than this.
MAX_RESULTS = 24

# apps/describe/models.py: a search that has not written progress for this long has lost its task
# (worker killed, task dropped, hard time limit). The task's hard limit is 420 seconds and the
# longest single step is a 120 second model call with one retry, so ten quiet minutes means dead.
STALE_AFTER_SECONDS = 600

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_COMPLETE = "complete"
STATUS_ERROR = "error"

# apps/describe/models.py: plain text kept per story for the card's content preview (three lines at most).
STORY_PREVIEW_CHARS = 300
IMAGE_SRC_RE = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.IGNORECASE)
# apps/describe/models.py: characters that end a quoted HTML attribute or CSS url() early, plus control
# characters. story_title_view.js writes a story's image into style="...url('...')" and its permalink
# into an href without escaping either, so a URL holding any of these is not kept.
URL_BREAKOUT_RE = re.compile(r"[\"'()\\<>\s\x00-\x1f\x7f]")

SOURCE_INDEX = "index"
SOURCE_WEB = "web"


def result_key(prompt):
    # apps/describe/models.py: 500 Unicode characters can exceed MongoDB 4.0's index key limit.
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


class MDescribeSearch(mongo.Document):
    """One Describe search: the prompt, its progress and its ranked feed results.

    `results` holds light rows (feed id, scores, reasons, a few story titles).
    Feed details are hydrated on the way out by `hydrate_results` so a replayed
    search always shows current subscriber counts and favicons.
    """

    user_id = mongo.IntField(required=True)
    prompt = mongo.StringField(required=True)
    request_id = mongo.StringField(max_length=64)
    # apps/describe/models.py: the MDescribeUsage row this run was charged with, so a refund removes
    # exactly that row. request_id comes from the client and may repeat.
    usage_id = mongo.StringField()
    status = mongo.StringField(default=STATUS_QUEUED)
    phase = mongo.StringField(default=STATUS_QUEUED)
    phase_message = mongo.StringField()
    sub_queries = mongo.ListField(mongo.StringField())
    results = mongo.ListField(mongo.DictField())
    # apps/describe/models.py: presence identifies a replay; its rail and details read the current cache.
    cached_result_count = mongo.IntField()
    error = mongo.StringField()
    stats = mongo.DictField()
    created_date = mongo.DateTimeField(default=datetime.datetime.now)
    updated_date = mongo.DateTimeField(default=datetime.datetime.now)
    completed_date = mongo.DateTimeField()

    # apps/describe/models.py: set by touch() when the document no longer exists. Not a stored field.
    deleted = False

    meta = {
        "collection": "describe_searches",
        "indexes": [
            {"fields": ["user_id", "-created_date"]},
            {"fields": ["request_id"]},
            {"fields": ["#prompt"]},
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        return f"{self.user_id}: {self.prompt[:60]} ({self.status}, {len(self.results)} feeds)"

    # Lifecycle ---------------------------------------------------------------

    @classmethod
    def start(cls, user_id, prompt, request_id, search_id=None):
        """Create a search, or reset an existing one in place for "Search again".

        Re-running keeps the prompt's single history entry and bumps it to the
        top of the rail. Older entries beyond HISTORY_LIMIT are trimmed.
        """
        search = None
        if search_id:
            search = cls.for_user(user_id, search_id)
        now = datetime.datetime.now()
        if search:
            search.prompt = prompt
            search.results = []
            search.cached_result_count = None
            search.sub_queries = []
            search.error = None
            search.stats = {}
            search.completed_date = None
            search.created_date = now
        else:
            search = cls(user_id=user_id, prompt=prompt, created_date=now)
        search.request_id = request_id
        search.status = STATUS_QUEUED
        search.phase = STATUS_QUEUED
        search.phase_message = ""
        search.updated_date = now
        search.save()
        cls.trim_history(user_id)
        return search

    @classmethod
    def for_user(cls, user_id, search_id):
        """Return the user's search with this id, or None when it isn't theirs."""
        if not search_id or not ObjectId.is_valid(str(search_id)):
            return None
        search = cls.objects(id=ObjectId(str(search_id)), user_id=user_id).first()
        if search:
            search.expire_if_stale()
        return search

    @classmethod
    def running_for_user(cls, user_id):
        """The user's search that is still queued or running, if any. Stuck ones are expired first."""
        for search in cls.objects(user_id=user_id, status__in=[STATUS_QUEUED, STATUS_RUNNING]):
            if not search.expire_if_stale():
                return search
        return None

    @classmethod
    def trim_history(cls, user_id):
        """Delete every search past the user's HISTORY_LIMIT most recent ones."""
        stale = cls.objects(user_id=user_id).order_by("-created_date", "-id").skip(HISTORY_LIMIT)
        stale_ids = [search.id for search in stale.only("id")]
        if stale_ids:
            cls.objects(id__in=stale_ids).delete()
        return len(stale_ids)

    @classmethod
    def history_for_user(cls, user_id):
        searches = list(cls.objects(user_id=user_id).order_by("-created_date", "-id")[:HISTORY_LIMIT])
        for search in searches:
            search.expire_if_stale()
        keys = [result_key(search.prompt) for search in searches if search.cached_result_count is not None]
        results = MDescribeResult.objects(pk__in=keys).only(
            "prompt", "completed_date", "results.feed_id", "results.unsaved"
        )
        cached = {result.prompt: result for result in results} if keys else {}
        sources = [
            (search, cached.get(search.prompt) if search.cached_result_count is not None else search)
            for search in searches
        ]
        rows = (row for _, source in sources if source is not None for row in source.results)
        visible_ids = set(indexed_feeds_for_rows(rows).values_list("pk", flat=True))
        history = []
        for search, source in sources:
            rows = source.results if source is not None else []
            count = sum(1 for row in rows if row.get("unsaved") or row.get("feed_id") in visible_ids)
            history.append(search.summary(source, count))
        return history

    def mark_running(self):
        self.status = STATUS_RUNNING
        self.touch()

    def mark_phase(self, phase, message=""):
        self.phase = phase
        self.phase_message = message
        self.touch()

    def mark_complete(self, stats=None):
        self.status = STATUS_COMPLETE
        self.phase = STATUS_COMPLETE
        self.phase_message = ""
        self.completed_date = datetime.datetime.now()
        if stats:
            self.stats = stats
        self.touch()
        # apps/describe/pipeline.py preserves partial and empty results in the owner's history.
        if (
            not self.deleted
            and self.results
            and "note" not in self.stats
            and not self.stats.get("hunt_failed")
        ):
            MDescribeResult.store(self)

    def mark_error(self, error):
        self.status = STATUS_ERROR
        self.phase = STATUS_ERROR
        self.error = error
        self.completed_date = datetime.datetime.now()
        self.touch()
        self.refund_usage()

    def expire_if_stale(self):
        """Fail a search whose task went quiet, so it never blocks its owner. Returns True when expired.

        The update is conditional on the search still being unfinished and still
        quiet, so a task that writes progress at the same moment wins.
        """
        if not self.is_running:
            return False
        now = datetime.datetime.now()
        cutoff = now - datetime.timedelta(seconds=STALE_AFTER_SECONDS)
        if self.updated_date and self.updated_date > cutoff:
            return False
        message = gettext("This search stopped before it finished. Search again to retry.")
        expired = self.__class__.objects(
            id=self.id, status__in=[STATUS_QUEUED, STATUS_RUNNING], updated_date__lte=cutoff
        ).update_one(
            set__status=STATUS_ERROR,
            set__phase=STATUS_ERROR,
            set__error=message,
            set__completed_date=now,
            set__updated_date=now,
        )
        self.reload()
        if not expired:
            return False
        self.refund_usage()
        return True

    def refund_usage(self):
        """A search that failed does not count against the daily quota in apps/describe/usage.py."""
        if self.usage_id and ObjectId.is_valid(self.usage_id):
            MDescribeUsage.objects(id=ObjectId(self.usage_id), user_id=self.user_id).delete()
            # apps/describe/models.py: only forget the row just refunded. "Search again" can reset this
            # document and charge a new run while this refund is in flight; that run's row must stay.
            self.__class__.objects(id=self.id, usage_id=self.usage_id).update_one(unset__usage_id=True)
            self.usage_id = None

    def charge(self, usage_entry):
        """Remember which usage row paid for this run (apps/describe/views.py start_search)."""
        self.usage_id = str(usage_entry.id)
        self.__class__.objects(id=self.id).update_one(set__usage_id=self.usage_id)

    def touch(self):
        """Persist the mutable fields in place.

        An atomic update (not save()) so a search the user deleted while the
        pipeline was still running stays deleted instead of being re-inserted.
        `deleted` records that the document is gone, which the pipeline checks
        between phases so it stops working on a search nobody can see.
        """
        self.updated_date = datetime.datetime.now()
        self.deleted = not self.__class__.objects(id=self.id).update_one(
            set__status=self.status,
            set__phase=self.phase,
            set__phase_message=self.phase_message or "",
            set__sub_queries=list(self.sub_queries),
            set__results=list(self.results),
            set__error=self.error,
            set__stats=dict(self.stats or {}),
            set__updated_date=self.updated_date,
            set__completed_date=self.completed_date,
        )

    @property
    def is_running(self):
        return self.status in (STATUS_QUEUED, STATUS_RUNNING)

    @property
    def is_finished(self):
        return self.status in (STATUS_COMPLETE, STATUS_ERROR)

    # Serialization -----------------------------------------------------------

    def summary(self, source, result_count):
        """The light shape shown in the history rail."""
        completed_date = source.completed_date if source is not None else None
        return {
            "id": str(self.id),
            "prompt": self.prompt,
            "status": self.status if source is not None else STATUS_ERROR,
            "phase": self.phase if source is not None else STATUS_ERROR,
            "created_date": self.created_date.isoformat() if self.created_date else None,
            "completed_date": completed_date.isoformat() if completed_date else None,
            "result_count": result_count,
        }

    def to_payload(self, hydrate=True, cached=None):
        """The full shape the Describe tab and the mobile apps render."""
        source = self
        if self.cached_result_count is not None:
            source = cached or MDescribeResult.objects(pk=result_key(self.prompt)).first()
        rows = source.results if source is not None else []
        results = hydrate_results(rows) if hydrate else list(rows)
        payload = self.summary(source, len(results))
        payload.update(
            {
                "request_id": self.request_id,
                "phase_message": self.phase_message,
                "sub_queries": list(source.sub_queries) if source is not None else [],
                "error": self.error
                if source is not None
                else gettext("Something went wrong while searching. Please try again."),
                "stats": dict(self.stats or {}),
                "results": results,
            }
        )
        return payload


class MDescribeResult(mongo.Document):
    """The latest completed results for a prompt, independent of any reader's history."""

    id = mongo.StringField(primary_key=True)
    prompt = mongo.StringField(required=True)
    results = mongo.ListField(mongo.DictField())
    sub_queries = mongo.ListField(mongo.StringField())
    started_date = mongo.DateTimeField()
    source_search_id = mongo.ObjectIdField()
    completed_date = mongo.DateTimeField()

    meta = {"collection": "describe_results", "allow_inheritance": False}

    @classmethod
    def store(cls, search, legacy=False):
        fields = {
            name: getattr(search, name) for name in ("prompt", "results", "sub_queries", "completed_date")
        }
        fields["started_date"] = search.created_date
        fields["source_search_id"] = search.pk
        shared = cls.objects(pk=result_key(search.prompt))
        on_insert = {"set_on_insert__" + name: value for name, value in fields.items()}
        try:
            stored = shared.modify(upsert=True, new=legacy, **on_insert)
        except mongo.NotUniqueError:
            # apps/describe/models.py: MongoDB 4.0 can report a duplicate when another upsert wins.
            stored = shared.first()
        if legacy or stored is None:
            return stored
        # apps/describe/models.py: use the same (created_date, id) order as the history lookup below.
        replaceable = mongo.Q(started_date__lt=search.created_date) | mongo.Q(
            started_date=search.created_date, source_search_id__not__gt=search.pk
        )
        shared.filter(replaceable).update_one(**{"set__" + name: value for name, value in fields.items()})

    @classmethod
    def for_prompt(cls, prompt):
        result = cls.objects(pk=result_key(prompt)).first()
        if result:
            return result
        legacy = (
            MDescribeSearch.objects(
                prompt=prompt,
                status=STATUS_COMPLETE,
                cached_result_count=None,
                results__0__exists=True,
                stats__note__exists=False,
                stats__hunt_failed__ne=True,
            )
            .order_by("-created_date", "-id")
            .first()
        )
        return cls.store(legacy, legacy=True) if legacy else None

    def remember_for_user(self, user_id, request_id):
        """Record a replay in private history without copying the shared results or charging usage."""
        now = datetime.datetime.now()
        entry = (
            MDescribeSearch.objects(user_id=user_id, prompt=self.prompt, status=STATUS_COMPLETE)
            .order_by("-created_date")
            .modify(
                upsert=True,
                new=True,
                set__phase=STATUS_COMPLETE,
                set__request_id=request_id,
                set__created_date=now,
                set__updated_date=now,
                set__completed_date=self.completed_date,
                set__cached_result_count=len(self.results),
                unset__results=True,
                unset__sub_queries=True,
                unset__stats=True,
                unset__usage_id=True,
            )
        )
        MDescribeSearch.trim_history(user_id)
        return entry

    def to_payload(self, hydrate=True):
        results = hydrate_results(self.results) if hydrate else list(self.results)
        return {
            "prompt": self.prompt,
            "status": STATUS_COMPLETE,
            "phase": STATUS_COMPLETE,
            "sub_queries": list(self.sub_queries),
            "results": results,
            "result_count": len(results),
        }


class MDescribeUsage(mongo.Document):
    """One row per Describe search attempt, for the daily quota in apps/describe/usage.py."""

    user_id = mongo.IntField(required=True)
    search_id = mongo.StringField()
    request_id = mongo.StringField()
    plan_tier = mongo.StringField()
    over_quota = mongo.BooleanField(default=False)
    created_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "describe_usage",
        "indexes": [
            {"fields": ["user_id", "-created_at"]},
            {"fields": ["-created_at"]},
        ],
        "allow_inheritance": False,
        "strict": False,
    }


def story_snapshot(story):
    """The stored form of one story: what the Add Site feed card needs to draw its story row.

    add_site_view.js render_card_stories draws these with the site's story title
    rows, which read the same keys Feed.get_stories gives the other Discover tabs.
    story_hash and story_feed_id let a click open that story in the feed; a site
    from the web hunt has neither, and describe_feeds_view.js card_stories fills
    them in. A whole story body is far too big to keep on every row, so the
    content is cut down to its first image and a short run of plain text.
    """
    content = story.get("story_content") or ""
    image = first_safe_image(story.get("image_urls"), content)
    text = " ".join(html.unescape(strip_tags(content)).split())[:STORY_PREVIEW_CHARS]
    story_date = story.get("story_date")
    return {
        "story_title": story.get("story_title") or "",
        "story_permalink": safe_http_url(story.get("story_permalink")),
        "story_date": story_date.isoformat()
        if isinstance(story_date, datetime.datetime)
        else (story_date or None),
        "image_urls": [image] if image else [],
        "story_content": escape(text),
        "story_hash": story.get("story_hash") or "",
        "story_feed_id": story.get("story_feed_id"),
        "story_authors": story.get("story_authors") or "",
    }


def first_safe_image(image_urls, content):
    """The first of a story's image URLs that passes safe_http_url, else the first such <img> in its content.

    A src read out of the content is still HTML, so its character references are decoded first, the way
    a browser reads the attribute.
    """
    for url in image_urls or []:
        url = safe_http_url(url)
        if url:
            return url
    for match in IMAGE_SRC_RE.finditer(content):
        url = safe_http_url(html.unescape(match.group(1)))
        if url:
            return url
    return ""


def safe_http_url(url):
    """`url` when it is an absolute http(s) URL that can sit unescaped in a quoted attribute or CSS url().

    Anything else comes back as "". A URL is dropped rather than percent-encoded: encoding a paren or
    a backslash can change which resource it names, few real image or story URLs hold these characters,
    and the cost of dropping one is a story row without a thumbnail or a link. The check also runs on
    the URL as an HTML parser would decode it, because "&#39;" inside the style attribute becomes a
    quote before CSS reads it.
    """
    if not isinstance(url, str):
        return ""
    url = url.strip()
    if URL_BREAKOUT_RE.search(url) or URL_BREAKOUT_RE.search(html.unescape(url)):
        return ""
    try:
        parsed = urlparse(url)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return url


def make_result_row(feed, source, matched_query="", similarity=None, stories=None):
    """Build the stored row for a feed found by the pipeline.

    Rows stay small on purpose: ids, scores, the judge's reason and three
    story snapshots. Everything else is hydrated per request.
    """
    stories = stories or []
    return {
        "feed_id": feed.pk,
        "feed_title": feed.feed_title,
        "feed_address": feed.feed_address,
        "feed_link": feed.feed_link,
        "source": source,
        "matched_query": matched_query,
        "similarity": round(similarity, 4) if similarity is not None else None,
        "score": None,
        "reason": None,
        "judged": False,
        "stories": [story_snapshot(story) for story in stories[:3]],
    }


def make_unsaved_row(row_key, preview, matched_query=""):
    """Build the stored row for a site the web hunt found that NewsBlur has no Feed for.

    `row_key` is a negative number that identifies the row within its search,
    since there is no feed id yet. See apps/describe/web_preview.py: the Feed is
    only created when someone subscribes to or previews the site.
    """
    row = {
        "feed_id": row_key,
        "feed_title": preview["feed_title"],
        "feed_address": preview["feed_address"],
        "feed_link": preview["feed_link"],
        "tagline": preview.get("tagline") or "",
        "unsaved": True,
        "source": SOURCE_WEB,
        "matched_query": matched_query,
        "similarity": None,
        "score": None,
        "reason": None,
        "judged": False,
        "stories": [story_snapshot(story) for story in (preview.get("stories") or [])[:3]],
    }
    return row


def sort_results(results):
    """Judged feeds first by score, then similarity; unjudged candidates after, by similarity."""

    def sort_key(row):
        judged = bool(row.get("judged"))
        score = row.get("score") if row.get("score") is not None else -1
        similarity = row.get("similarity") if row.get("similarity") is not None else -1
        return (0 if judged else 1, -score, -similarity)

    return sorted(results, key=sort_key)


def indexed_feeds_for_rows(rows):
    """The saved feeds whose indexed results can still be displayed."""
    from apps.rss_feeds.models import Feed

    feed_ids = {row["feed_id"] for row in rows if not row.get("unsaved") and row.get("feed_id")}
    return Feed.objects.filter(pk__in=feed_ids, branch_from_feed=None)


def hydrate_results(results):
    """Attach current feed details (title, favicon, subscribers, freshness) to stored rows."""
    from apps.rss_feeds.models import Feed, MFeedIcon

    if not results:
        return []

    feeds = {feed.pk: feed for feed in indexed_feeds_for_rows(results).select_related("data")}

    # apps/describe/models.py: an unsaved web find becomes a real feed once someone subscribes to
    # or previews it, so look for one at its address before falling back to the stored snapshot.
    unsaved_addresses = [row["feed_address"] for row in results if row.get("unsaved")]
    saved_since = {}
    if unsaved_addresses:
        created = Feed.objects.filter(
            feed_address__in=unsaved_addresses, branch_from_feed=None
        ).select_related("data")
        for feed in created.order_by("num_subscribers"):
            saved_since[feed.feed_address] = feed

    icon_feed_ids = list(feeds) + [feed.pk for feed in saved_since.values()]
    icons = {icon.feed_id: icon for icon in MFeedIcon.objects.filter(feed_id__in=icon_feed_ids)}

    hydrated = []
    for row in results:
        if row.get("unsaved"):
            feed = saved_since.get(row["feed_address"])
            if not feed:
                hydrated_row = dict(row)
                hydrated_row["feed"] = {
                    "feed_title": row["feed_title"],
                    "feed_address": row["feed_address"],
                    "feed_link": row["feed_link"],
                    "tagline": row.get("tagline") or "",
                    "num_subscribers": 0,
                }
                hydrated.append(hydrated_row)
                continue
        else:
            feed = feeds.get(row.get("feed_id"))
        if not feed:
            continue
        feed_dict = feed.canonical(full=True, include_favicon=False, include_similar=False)
        icon = icons.get(feed.pk)
        if icon and icon.data:
            feed_dict["favicon"] = icon.data
            feed_dict["favicon_color"] = icon.color
        hydrated_row = dict(row)
        hydrated_row["feed"] = feed_dict
        hydrated.append(hydrated_row)
    return hydrated
