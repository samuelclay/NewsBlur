"""Elasticsearch integration models for story and feed indexing.

SearchStory manages the Elasticsearch index lifecycle (create, drop, reindex)
and provides story search by keyword with feed-scoped queries. SearchFeed
indexes feed metadata for feed discovery search.
"""

import datetime
import html
import re
import time
import uuid
import zlib

import celery
import elasticsearch
import mongoengine as mongo
import numpy as np
import pymongo
import redis
import urllib3
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from mongoengine.queryset import NotUniqueError
from openai import APITimeoutError, OpenAI

from apps.search.projection_matrix import project_vector
from apps.search.tasks import (
    FinishIndexSubscriptionsForDiscover,
    FinishIndexSubscriptionsForSearch,
    IndexFeedsForSearch,
    IndexSubscriptionsChunkForDiscover,
    IndexSubscriptionsChunkForSearch,
    IndexSubscriptionsForDiscover,
    IndexSubscriptionsForSearch,
)
from utils import log as logging
from utils.ai_functions import setup_openai_model
from utils.feed_functions import chunks
from utils.llm_costs import LLMCostTracker


class MUserSearch(mongo.Document):
    """Search index state of a user's subscriptions."""

    user_id = mongo.IntField(unique=True)
    last_search_date = mongo.DateTimeField()
    last_discover_date = mongo.DateTimeField(null=True, blank=True)
    subscriptions_indexed = mongo.BooleanField(default=False)
    subscriptions_indexing = mongo.BooleanField(default=False)
    subscriptions_indexing_date = mongo.DateTimeField(null=True, blank=True)
    discover_indexed = mongo.BooleanField(default=False)
    discover_indexing = mongo.BooleanField(default=False)
    discover_indexing_date = mongo.DateTimeField(null=True, blank=True)

    meta = {
        "collection": "user_search",
        "indexes": ["user_id"],
        "allow_inheritance": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        return f"{user.username} ({self.user_id}), {'' if self.subscriptions_indexed else 'not '}indexed, {'' if self.subscriptions_indexing else 'not '}indexing, {'' if self.discover_indexed else 'not '}discover indexed, {'' if self.discover_indexing else 'not '}discover indexing"

    @classmethod
    def get_user(cls, user_id, create=True):
        try:
            user_search = cls.objects.read_preference(pymongo.ReadPreference.PRIMARY).get(user_id=user_id)
        except cls.DoesNotExist:
            if create:
                try:
                    user_search = cls.objects.create(user_id=user_id)
                except NotUniqueError:
                    # A concurrent request created it between the get and the create
                    user_search = cls.objects.read_preference(pymongo.ReadPreference.PRIMARY).get(
                        user_id=user_id
                    )
            else:
                user_search = None

        return user_search

    def touch_search_date(self):
        if not self.subscriptions_indexed and not self.subscriptions_indexing:
            self.schedule_index_subscriptions_for_search()
            self.subscriptions_indexing_date = datetime.datetime.now()
            self.subscriptions_indexing = True
        one_day = 60 * 60 * 24
        indexing_expired = (
            self.subscriptions_indexing_date is None
            or (datetime.datetime.now() - self.subscriptions_indexing_date).total_seconds() > one_day
        )
        if not self.subscriptions_indexed and self.subscriptions_indexing and indexing_expired:
            user = User.objects.get(pk=self.user_id)
            if self.subscriptions_indexing_date:
                logging.user(
                    user,
                    f"~FCScheduling indexing ~SBsearch~SN for ~SB%s~SN because it's been more than one day ({(datetime.datetime.now() - self.subscriptions_indexing_date).total_seconds()})..."
                    % self.user_id,
                )
            else:
                logging.user(
                    user,
                    f"~FCScheduling indexing ~SBsearch~SN for ~SB%s~SN, because it's never been indexed..."
                    % self.user_id,
                )
            self.schedule_index_subscriptions_for_search()
            self.subscriptions_indexing = True
            self.subscriptions_indexing_date = datetime.datetime.now()

        self.last_search_date = datetime.datetime.now()
        self.save()

    def touch_discover_date(self):
        if not self.discover_indexed and not self.discover_indexing:
            self.schedule_index_subscriptions_for_discover()
            self.discover_indexing_date = datetime.datetime.now()
            self.discover_indexing = True
        one_day = 60 * 60 * 24
        indexing_expired = (
            self.discover_indexing_date is None
            or (datetime.datetime.now() - self.discover_indexing_date).total_seconds() > one_day
        )
        if not self.discover_indexed and self.discover_indexing and indexing_expired:
            user = User.objects.get(pk=self.user_id)
            if self.discover_indexing_date:
                logging.user(
                    user,
                    f"~FCScheduling indexing ~SBdiscover~SN for ~SB%s~SN because it's been more than one day ({(datetime.datetime.now() - self.discover_indexing_date).total_seconds()})..."
                    % self.user_id,
                )
            else:
                logging.user(
                    user,
                    f"~FCScheduling indexing ~SBdiscover~SN for ~SB%s~SN, because it's never been indexed..."
                    % self.user_id,
                )
            self.schedule_index_subscriptions_for_discover()
            self.discover_indexing = True
            self.discover_indexing_date = datetime.datetime.now()

        self.last_discover_date = datetime.datetime.now()
        self.save()

    def schedule_index_subscriptions_for_search(self):
        IndexSubscriptionsForSearch.apply_async(
            kwargs=dict(user_id=self.user_id),
            queue="search_indexer",
            time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
        )

    def schedule_index_subscriptions_for_discover(self):
        IndexSubscriptionsForDiscover.apply_async(
            kwargs=dict(user_id=self.user_id),
            queue="discover_indexer",
            time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
        )

    @staticmethod
    def discover_claim_key(feed_id):
        return f"discover:index:feed:{feed_id}"

    @classmethod
    def claimed_discover_feeds(cls, feed_ids):
        if not feed_ids:
            return set()
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        claims = r.mget([cls.discover_claim_key(feed_id) for feed_id in feed_ids])
        return {feed_id for feed_id, claim in zip(feed_ids, claims) if claim}

    @classmethod
    def update_discover_claims(cls, feed_ids, expected, owner=None):
        # A delayed delivery from apps/search/tasks.py can reclaim an expired queue slot.
        # Only its current owner can release it, so a late cleanup cannot cancel newer work.
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        change = r.register_script(
            """local current = redis.call('get', KEYS[1])
               if current ~= ARGV[1] and (current or ARGV[2] == '') then return 0 end
               if ARGV[2] == '' then return redis.call('del', KEYS[1]) end
               redis.call('set', KEYS[1], ARGV[2], 'EX', ARGV[3])
               return 1"""
        )
        pipe = r.pipeline()
        for feed_id in feed_ids:
            change(
                keys=[cls.discover_claim_key(feed_id)],
                args=[expected, owner or "", settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH],
                client=pipe,
            )
        return [feed_id for feed_id, changed in zip(feed_ids, pipe.execute()) if changed]

    def schedule_remaining_discover_feeds(self, feed_ids, *, notify_done=False, account_run=False):
        """Share feed claims between automatic indexing and requests from apps/discover/views.py."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        claim_id = uuid.uuid4().hex
        limit = settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH
        pipe = r.pipeline()
        for feed_id in feed_ids:
            pipe.set(self.discover_claim_key(feed_id), claim_id, nx=True, ex=limit)
        claimed = [feed_id for feed_id, acquired in zip(feed_ids, pipe.execute()) if acquired]
        tasks = [
            IndexSubscriptionsChunkForDiscover.s(chunk, self.user_id, claim_id).set(
                queue="discover_indexer", soft_time_limit=limit - 60, time_limit=limit
            )
            for chunk in chunks(claimed, 6)
        ]
        published = 0
        try:
            if notify_done or account_run:
                # apps/search/tasks.py waits for feeds already owned by another run before sending "done".
                finish = FinishIndexSubscriptionsForDiscover.s(
                    user_id=self.user_id,
                    start=time.time(),
                    total=len(feed_ids),
                    notify_only=not account_run,
                    feed_ids=feed_ids,
                ).set(queue="discover_indexer")
                celery.chord(tasks)(finish)
            else:
                for task in tasks:
                    task.apply_async()
                    published += len(task.args[0])
        except Exception:
            self.update_discover_claims(claimed[published:], claim_id)
            raise

    # Should be run as a background task
    def index_subscriptions_for_search(self):
        self.index_subscriptions_for("search")

    # Should be run as a background task
    def index_subscriptions_for_discover(self):
        self.index_subscriptions_for("discover")

    def index_subscriptions_for(self, search_type):
        from apps.reader.models import UserSubscription
        from apps.rss_feeds.models import Feed

        if search_type == "search":
            SearchStory.create_elasticsearch_mapping()
        elif search_type == "discover":
            DiscoverStory.create_elasticsearch_mapping()

        start = time.time()
        user = User.objects.get(pk=self.user_id)
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(user.username, f"{search_type}_index_complete:start")

        subscriptions = UserSubscription.objects.filter(user=user).only("feed")
        if search_type == "discover":
            pending = subscriptions.exclude(feed__discover_indexed=True).values_list("feed_id", flat=True)
            self.schedule_remaining_discover_feeds(list(pending), account_run=True)
            return
        total = subscriptions.count()

        feed_ids = []
        for sub in subscriptions:
            try:
                feed_ids.append(sub.feed.pk)
            except Feed.DoesNotExist:
                continue
        # models.py: a teammate searches the team sites they see as well, held on the team owner's account
        # (apps/team/accounts.py), so those are indexed with their own. A site is indexed once for everyone
        # (Feed.index_stories_for_search), so a team site the owner or anyone else had indexed costs nothing more.
        from apps.team.accounts import site_accounts

        feed_ids += sorted(site_accounts(user).team_feed_ids - set(feed_ids))

        feed_id_chunks = [c for c in chunks(feed_ids, 6)]
        logging.user(
            user, f"~FCIndexing ~SB{total} feeds~SN for {search_type} in {len(feed_id_chunks)} chunks..."
        )

        if search_type == "search":
            # Create search indexing tasks
            search_chunks = [
                IndexSubscriptionsChunkForSearch.s(feed_ids=feed_id_chunk, user_id=self.user_id).set(
                    queue="search_indexer",
                    soft_time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH - 60,
                    time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
                )
                for feed_id_chunk in feed_id_chunks
            ]
            # Create the finish callbacks
            finish_search = FinishIndexSubscriptionsForSearch.s(user_id=self.user_id, start=start).set(
                queue="search_indexer"
            )
            celery.chord(search_chunks)(finish_search)

    def finish_index_subscriptions_for_search(self, start):
        from apps.reader.models import UserSubscription

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=self.user_id)
        subscriptions = UserSubscription.objects.filter(user=user).only("feed")
        total = subscriptions.count()
        duration = time.time() - start

        logging.user(user, "~FCIndexed ~SB%s feeds~SN in ~FM~SB%s~FC~SN sec." % (total, round(duration, 2)))
        r.publish(user.username, "search_index_complete:done")

        self.subscriptions_indexed = True
        self.subscriptions_indexing = False
        self.save()

    def finish_index_subscriptions_for_discover(self, start, total, notify_only=False):
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=self.user_id)
        r.publish(user.username, "discover_index_complete:done")
        if notify_only:
            return

        duration = time.time() - start
        logging.user(
            user,
            "~FCIndexed ~SB%s feeds~SN for discover in ~FM~SB%s~FC~SN sec." % (total, round(duration, 2)),
        )

        self.discover_indexed = True
        self.discover_indexing = False
        self.save()

    def index_subscriptions_chunk_for_search(self, feed_ids):
        from apps.rss_feeds.models import Feed

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=self.user_id)

        logging.user(user, "~FCIndexing %s feeds..." % len(feed_ids))

        for feed_id in feed_ids:
            feed = Feed.get_by_id(feed_id)
            if not feed:
                continue

            feed.index_stories_for_search()

        r.publish(user.username, "search_index_complete:feeds:%s" % ",".join([str(f) for f in feed_ids]))

    def index_subscriptions_chunk_for_discover(self, feed_ids):
        from apps.rss_feeds.models import Feed

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=self.user_id)

        logging.user(user, "~FCIndexing %s feeds for discover..." % len(feed_ids))

        for feed_id in feed_ids:
            try:
                feed = Feed.get_by_id(feed_id)
                if feed and feed.index_stories_for_discover():
                    r.publish(user.username, "discover_index_complete:feeds:%s" % feed_id)
            except SoftTimeLimitExceeded:
                raise
            except Exception as exc:
                logging.user(user, f"~FRDiscover indexing failed for feed {feed_id}: {exc}")

    @classmethod
    def schedule_index_feeds_for_search(cls, feed_ids, user_id):
        user_search = cls.get_user(user_id, create=False)
        if not user_search or not user_search.subscriptions_indexed or user_search.subscriptions_indexing:
            # User hasn't searched before.
            return

        if not isinstance(feed_ids, list):
            feed_ids = [feed_ids]
        IndexFeedsForSearch.apply_async(
            kwargs=dict(feed_ids=feed_ids, user_id=user_id), queue="search_indexer"
        )

    @classmethod
    def searchers_among(cls, user_ids):
        """The ids of these accounts that schedule_index_feeds_for_search would queue a newly read site for: those that
        have searched and whose first indexing is done. For sites many accounts read, a team's
        (apps/team/search_indexing.py). One query."""
        return set(
            cls.objects(
                user_id__in=sorted(user_ids), subscriptions_indexed=True, subscriptions_indexing__ne=True
            ).scalar("user_id")
        )

    @classmethod
    def schedule_index_feeds_in_chunks(cls, feed_ids, user_id):
        """Queue these sites for indexing as schedule_index_feeds_for_search queues them for user_id, a few to a task as
        a first search chunks a person's sites (index_subscriptions_for), so no task holds thousands of sites.
        """
        for feed_id_chunk in chunks(feed_ids, 6):
            IndexFeedsForSearch.apply_async(
                kwargs=dict(feed_ids=feed_id_chunk, user_id=user_id),
                queue="search_indexer",
                soft_time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH - 60,
                time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
            )

    @classmethod
    def index_feeds_for_search(cls, feed_ids, user_id):
        from apps.rss_feeds.models import Feed

        user = User.objects.get(pk=user_id)

        logging.user(user, "~SB~FCIndexing %s~FC by request..." % feed_ids)

        for feed_id in feed_ids:
            feed = Feed.get_by_id(feed_id)
            if not feed:
                continue

            feed.index_stories_for_search()

    @classmethod
    def remove_all(cls, drop_index=False, search=True, discover=True):
        # You only need to drop the index if there is data you want to clear.
        # A new search server won't need this, as there isn't anything to drop.
        if drop_index:
            logging.info(" ---> ~FRRemoving stories search index...")
            SearchStory.drop()

        user_searches = cls.objects.all()
        logging.info(" ---> ~SN~FRRemoving ~SB%s~SN user searches..." % user_searches.count())
        for user_search in user_searches:
            try:
                user_search.remove(search=search, discover=discover)
            except Exception as e:
                print(" ****> Error on search removal: %s" % e)

    def remove(self, search=True, discover=True):
        from apps.reader.models import UserSubscription
        from apps.rss_feeds.models import Feed

        try:
            user = User.objects.get(pk=self.user_id)
            username = user.username
        except User.DoesNotExist:
            user = None
            username = f"deleted user #{self.user_id}"

        subscriptions = UserSubscription.objects.filter(user=self.user_id)
        total = subscriptions.count()
        removed = 0

        for sub in subscriptions:
            try:
                feed = sub.feed
            except Feed.DoesNotExist:
                continue
            if search and not discover and not feed.search_indexed:
                continue
            if discover and not search and not feed.discover_indexed:
                continue
            if search and discover and not feed.search_indexed and not feed.discover_indexed:
                continue
            if search:
                feed.search_indexed = False
                feed.search_indexing = False
            if discover:
                feed.discover_indexed = False
                feed.discover_indexing = False
            feed.save()
            removed += 1

        index_type = (
            "search"
            if search and not discover
            else "discover"
            if discover and not search
            else "search+discover"
            if search and discover
            else "neither"
        )
        log_msg = (
            f"~FCRemoved ~SB{removed}/{total} feed's {index_type} indexes~SN for ~SB~FB{username}~FC~SN."
        )
        if user:
            logging.user(user, log_msg)
        else:
            logging.debug(log_msg)
        self.delete()


class SearchStory:
    _es_client = None
    name = "stories"

    @classmethod
    def ES(cls):
        if cls._es_client is None:
            cls._es_client = elasticsearch.Elasticsearch(settings.ELASTICSEARCH_STORY_HOST)
            cls.create_elasticsearch_mapping()
        return cls._es_client

    @classmethod
    def index_name(cls):
        return "%s-index" % cls.name

    @classmethod
    def doc_type(cls):
        if settings.DOCKERBUILD or getattr(settings, "ES_IGNORE_TYPE", True):
            return None
        return "%s-type" % cls.name

    @classmethod
    def create_elasticsearch_mapping(cls, delete=False):
        if delete:
            logging.debug(" ---> ~FRDeleting search index for ~FM%s" % cls.index_name())
            try:
                cls.ES().indices.delete(cls.index_name())
            except elasticsearch.exceptions.NotFoundError:
                logging.debug(f" ---> ~FBCan't delete {cls.index_name()} index, doesn't exist...")

        try:
            if cls.ES().indices.exists(cls.index_name()):
                return
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for index mapping check: {e}")
            return

        mapping = {
            "title": {
                "store": False,
                "type": "text",
                "analyzer": "snowball",
                "term_vector": "yes",
            },
            "content": {
                "store": False,
                "type": "text",
                "analyzer": "snowball",
                "term_vector": "yes",
            },
            "tags": {
                "store": False,
                "type": "text",
                "fields": {"raw": {"type": "text", "analyzer": "keyword", "term_vector": "yes"}},
            },
            "author": {
                "store": False,
                "type": "text",
                "analyzer": "default",
            },
            "feed_id": {"store": False, "type": "integer"},
            "date": {
                "store": False,
                "type": "date",
            },
        }

        try:
            cls.ES().indices.create(
                cls.index_name(), body={"mappings": {"_source": {"enabled": False}, "properties": mapping}}
            )
            logging.debug(" ---> ~FCCreating search index for ~FM%s" % cls.index_name())
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRCould not create search index for ~FM%s: %s" % (cls.index_name(), e))
            return
        except (
            elasticsearch.exceptions.ConnectionError,
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
        ) as e:
            logging.debug(f" ***> ~FRNo search server available for creating story mapping: {e}")
            return

        cls.ES().indices.flush(cls.index_name())

    @classmethod
    def index(
        cls,
        story_hash,
        story_title,
        story_content,
        story_tags,
        story_author,
        story_feed_id,
        story_date,
    ):
        cls.create_elasticsearch_mapping()

        doc = {
            "content": story_content,
            "title": story_title,
            "tags": ", ".join(story_tags),
            "author": story_author,
            "feed_id": story_feed_id,
            "date": story_date,
        }
        try:
            cls.ES().create(
                index=cls.index_name(), id=story_hash, body=doc, doc_type=cls.doc_type(), ignore=409
            )
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for story indexing: {e}")
        # if settings.DEBUG:
        #     logging.debug(f" ***> ~FBIndexed {story_hash}")

    @classmethod
    def remove(cls, story_hash):
        if not cls.ES().exists(index=cls.index_name(), id=story_hash, doc_type=cls.doc_type()):
            return

        try:
            cls.ES().delete(index=cls.index_name(), id=story_hash, doc_type=cls.doc_type())
        except elasticsearch.exceptions.NotFoundError:
            cls.ES().delete(index=cls.index_name(), id=story_hash, doc_type="story-type")
        except elasticsearch.exceptions.NotFoundError as e:
            logging.debug(f" ***> ~FRNo search server available for story deletion: {e}")

    @classmethod
    def drop(cls):
        try:
            cls.ES().indices.delete(cls.index_name())
        except elasticsearch.exceptions.NotFoundError:
            logging.debug(" ***> ~FBNo index found, nothing to drop.")

    @classmethod
    def _sanitize_query(cls, query):
        """Escape unbalanced quotes to prevent Elasticsearch query_string errors.

        Elasticsearch's query_string query requires balanced quotes for phrase searches.
        If a user enters an odd number of quotes (e.g., 'hello "world'), this will
        escape the last quote to prevent a parsing error.
        """
        quote_count = query.count('"')
        if quote_count % 2 != 0:
            last_quote_idx = query.rfind('"')
            query = query[:last_quote_idx] + '\\"' + query[last_quote_idx + 1 :]
        return query

    @classmethod
    def query(cls, feed_ids, query, order, offset, limit, strip=False):
        if strip:
            query = re.sub(
                r'([^\s\w_\-"])+', " ", query
            )  # Strip non-alphanumeric, preserve quotes for phrases
        query = html.unescape(query)
        query = cls._sanitize_query(query)

        body = {
            "query": {
                "bool": {
                    "must": [
                        {"query_string": {"query": query, "default_operator": "AND"}},
                        {"terms": {"feed_id": feed_ids[:2000]}},
                    ]
                }
            },
            "sort": [{"date": {"order": "desc" if order == "newest" else "asc"}}],
            "from": offset,
            "size": limit,
        }
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        # s = elasticsearch_dsl.Search(using=cls.ES(), index=cls.index_name())
        # string_q = elasticsearch_dsl.Q('query_string', query=query, default_operator="AND")
        # feed_q = elasticsearch_dsl.Q('terms', feed_id=feed_ids[:2000])
        # search_q = string_q & feed_q
        # s = s.query(search_q)
        # s = s.sort(sort)[offset:offset+limit]
        # results = s.execute()

        # string_q = pyes.query.QueryStringQuery(query, default_operator="AND")
        # feed_q   = pyes.query.TermsQuery('feed_id', feed_ids[:2000])
        # q        = pyes.query.BoolQuery(must=[string_q, feed_q])
        # try:
        #     results  = cls.ES().search(q, indices=cls.index_name(),
        #                                partial_fields={}, sort=sort, start=offset, size=limit)
        # except elasticsearch.exceptions.ConnectionError:
        #     logging.debug(" ***> ~FRNo search server available.")
        #     return []

        logging.info(
            " ---> ~FG~SNSearch ~FCstories~FG for: ~SB%s~SN, ~SB%s~SN results (across %s feed%s)"
            % (query, len(results["hits"]["hits"]), len(feed_ids), "s" if len(feed_ids) != 1 else "")
        )

        try:
            result_ids = [r["_id"] for r in results["hits"]["hits"]]
        except Exception as e:
            logging.info(' ---> ~FRInvalid search query "%s": %s' % (query, e))
            return []

        return result_ids

    @classmethod
    def query_tag(cls, feed_ids, tag, order, offset, limit):
        """Return story hashes with one exact tag in the selected feeds.

        ``tags.raw`` contains the entire comma-separated tag string. Match the
        requested tag in each possible token position so a tag does not also
        match a longer tag that merely contains it. ``None`` means the search
        failed; an empty list is a successful query with no matches.
        """
        tag = html.unescape(tag or "").strip()
        if not feed_ids or not tag:
            return []

        wildcard_tag = tag.replace("\\", "\\\\").replace("*", "\\*").replace("?", "\\?")
        tag_filter = {
            "bool": {
                "should": [
                    {"term": {"tags.raw": tag}},
                    {"wildcard": {"tags.raw": f"{wildcard_tag}, *"}},
                    {"wildcard": {"tags.raw": f"*, {wildcard_tag}"}},
                    {"wildcard": {"tags.raw": f"*, {wildcard_tag}, *"}},
                ],
                "minimum_should_match": 1,
            }
        }
        body = {
            "query": {
                "bool": {
                    "filter": [
                        {"terms": {"feed_id": feed_ids[:2000]}},
                        tag_filter,
                    ]
                }
            },
            "sort": [{"date": {"order": "desc" if order == "newest" else "asc"}}],
            "from": offset,
            "size": limit,
        }

        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
            return [result["_id"] for result in results["hits"]["hits"]]
        except (
            elasticsearch.exceptions.TransportError,
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
            KeyError,
            TypeError,
        ) as e:
            logging.error(" ***> ~FRUnable to query indexed story tags: %s" % e)
            return None

    @classmethod
    def query_briefing_custom(cls, feed_ids, phrase, date_start, date_end, limit=10):
        """Search stories by exact phrase within a date range, for briefing custom sections.

        Wraps the phrase in quotes so ES query_string treats it as an exact phrase match
        across title and content fields. Scoped to feed_ids and the briefing period.

        Returns list of story_hash strings, or empty list on error.
        """
        if not feed_ids or not phrase or not phrase.strip():
            return []

        clean_phrase = phrase.strip().replace('"', "")
        if not clean_phrase:
            return []
        quoted_phrase = '"%s"' % clean_phrase
        quoted_phrase = cls._sanitize_query(quoted_phrase)

        body = {
            "query": {
                "bool": {
                    "must": [
                        {"query_string": {"query": quoted_phrase, "default_operator": "AND"}},
                        {"terms": {"feed_id": feed_ids[:2000]}},
                        {"range": {"date": {"gte": date_start, "lte": date_end}}},
                    ]
                }
            },
            "sort": [{"date": {"order": "desc"}}],
            "from": 0,
            "size": limit,
        }

        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.debug(" ***> ~FRNo search server for briefing custom query: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRBriefing custom search query error: %s" % e)
            return []

        logging.debug(
            " ---> ~FG~SNBriefing custom search for: ~SB%s~SN, ~SB%s~SN results"
            % (quoted_phrase, len(results["hits"]["hits"]))
        )

        try:
            return [r["_id"] for r in results["hits"]["hits"]]
        except Exception as e:
            logging.debug(" ---> ~FRBriefing custom search result error: %s" % e)
            return []

    @classmethod
    def global_query(cls, query, order, offset, limit, strip=False):
        cls.create_elasticsearch_mapping()

        if strip:
            query = re.sub(
                r'([^\s\w_\-"])+', " ", query
            )  # Strip non-alphanumeric, preserve quotes for phrases
        query = html.unescape(query)
        query = cls._sanitize_query(query)

        body = {
            "query": {
                "bool": {
                    "must": [
                        {"query_string": {"query": query, "default_operator": "AND"}},
                    ]
                }
            },
            "sort": [{"date": {"order": "desc" if order == "newest" else "asc"}}],
            "from": offset,
            "size": limit,
        }
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        # sort     = "date:desc" if order == "newest" else "date:asc"
        # string_q = pyes.query.QueryStringQuery(query, default_operator="AND")
        # try:
        #     results  = cls.ES().search(string_q, indices=cls.index_name(),
        #                                partial_fields={}, sort=sort, start=offset, size=limit)
        # except elasticsearch.exceptions.ConnectionError:
        #     logging.debug(" ***> ~FRNo search server available.")
        #     return []

        logging.info(" ---> ~FG~SNSearch ~FCstories~FG for: ~SB%s~SN (across all feeds)" % (query))

        try:
            result_ids = [r["_id"] for r in results["hits"]["hits"]]
        except Exception as e:
            logging.info(' ---> ~FRInvalid search query "%s": %s' % (query, e))
            return []

        return result_ids

    @classmethod
    def more_like_this(cls, feed_ids, story_hash, order, offset, limit):
        body = {
            "query": {
                "bool": {
                    "filter": [
                        {
                            "more_like_this": {
                                "fields": ["title", "content"],
                                "like": [
                                    {
                                        "_index": cls.index_name(),
                                        "_id": story_hash,
                                    }
                                ],
                                "min_term_freq": 3,
                                "min_doc_freq": 2,
                                "min_word_length": 4,
                            },
                        },
                        {"terms": {"feed_id": feed_ids[:2000]}},
                    ],
                }
            },
            "sort": [{"date": {"order": "desc" if order == "newest" else "asc"}}],
            "from": offset,
            "size": limit,
        }
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        logging.info(
            " ---> ~FG~SNMore like this ~FCstories~FG for: ~SB%s~SN, ~SB%s~SN results (across %s feed%s)"
            % (story_hash, len(results["hits"]["hits"]), len(feed_ids), "s" if len(feed_ids) != 1 else "")
        )

        try:
            result_ids = [r["_id"] for r in results["hits"]["hits"]]
        except Exception as e:
            logging.info(' ---> ~FRInvalid more like this query "%s": %s' % (story_hash, e))
            return []

        return result_ids

    @classmethod
    def debug_index(cls, show_data=True, show_source=False):
        """Debug method to inspect index fields and entries.

        Args:
            show_data: If True, will show sample documents. Defaults to False to avoid large outputs.
        """
        try:
            # Check if index exists
            if not cls.ES().indices.exists(cls.index_name()):
                logging.info(f"~FR Index {cls.index_name()} does not exist")
                return

            # Get index mapping
            mapping = cls.ES().indices.get_mapping(index=cls.index_name())
            logging.info(f"~FB Index mapping for {cls.index_name()}:")
            logging.info(
                f"Properties: {list(mapping[cls.index_name()]['mappings'].get('properties', {}).keys())}"
            )
            logging.info(f"Full mapping: {mapping}")

            # Get index settings
            settings = cls.ES().indices.get_settings(index=cls.index_name())
            logging.info(f"~FB Index settings:")
            logging.info(settings)

            # Get index stats
            stats = cls.ES().indices.stats(index=cls.index_name())
            total_docs = stats["indices"][cls.index_name()]["total"]["docs"]["count"]
            logging.info(f"~FG Total documents in index: {total_docs}")

            if show_data:
                # Sample some documents
                body = {
                    "query": {"match_all": {}},
                    "size": 3,  # Limit to 3 documents for sample
                    "sort": [{"date": {"order": "desc"}}],
                }
                results = cls.ES().search(body=body, index=cls.index_name())

                logging.info("~FB Sample documents:")
                for hit in results["hits"]["hits"]:
                    logging.info(f"Document ID: {hit['_id']}")
                    logging.info(f"Fields: {list(hit.get('_source', {}).keys())}")
                    if show_source:
                        logging.info(f"Content: {hit.get('_source', {})}")
                    logging.info("---")

        except elasticsearch.exceptions.NotFoundError as e:
            logging.info(f"~FR Error accessing index: {e}")
        except Exception as e:
            logging.info(f"~FR Unexpected error: {e}")


class DiscoverStory:
    _es_client = None
    name = "discover-stories-openai"

    @classmethod
    def ES(cls):
        if cls._es_client is None:
            cls._es_client = elasticsearch.Elasticsearch(settings.ELASTICSEARCH_DISCOVER_HOST)
            cls.create_elasticsearch_mapping()
        return cls._es_client

    @classmethod
    def index_name(cls):
        return "%s-index" % cls.name

    @classmethod
    def doc_type(cls):
        if settings.DOCKERBUILD or getattr(settings, "ES_IGNORE_TYPE", True):
            return None
        return "%s-type" % cls.name

    @classmethod
    def create_elasticsearch_mapping(cls, delete=False):
        if delete:
            logging.debug(" ---> ~FRDeleting search index for ~FM%s" % cls.index_name())
            try:
                cls.ES().indices.delete(cls.index_name())
            except elasticsearch.exceptions.NotFoundError:
                logging.debug(f" ---> ~FBCan't delete {cls.index_name()} index, doesn't exist...")

        try:
            if cls.ES().indices.exists(cls.index_name()):
                return
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for index mapping check: {e}")
            return

        mapping = {
            "feed_id": {"store": False, "type": "integer"},
            "date": {
                "store": False,
                "type": "date",
            },
            "content_vector": {
                "type": "dense_vector",
                "dims": 256,  # Reduced from openai embedding size of 1536 to 256
                "index": True,
                "index_options": {"type": "bbq_hnsw"},  # Use bbq_hnsw index options for faster search
            },
        }

        try:
            cls.ES().indices.create(
                cls.index_name(), body={"mappings": {"_source": {"enabled": True}, "properties": mapping}}
            )
            logging.debug(" ---> ~FCCreating search index for ~FM%s" % cls.index_name())
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRCould not create search index for ~FM%s: %s" % (cls.index_name(), e))
            return
        except (
            elasticsearch.exceptions.ConnectionError,
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
        ) as e:
            logging.debug(f" ***> ~FRNo search server available for creating story mapping: {e}")
            return

        cls.ES().indices.flush(cls.index_name())

    @classmethod
    def index(
        cls,
        story_hash,
        story_feed_id,
        story_date,
        story_content_vector=None,
        verbose=False,
    ):
        cls.create_elasticsearch_mapping()

        # Check if already indexed to avoid expensive vector generation
        try:
            if cls.ES().exists(index=cls.index_name(), id=story_hash, doc_type=cls.doc_type()):
                if verbose:
                    logging.debug(f" ---> ~FBStory already indexed: {story_hash}")
                return
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for checking discover story: {e}")
            return

        if not story_content_vector:
            story_content_vector = cls.generate_story_content_vector(story_hash)

        if not story_content_vector:
            logging.debug(f" ***> ~FRNo content vector found for story {story_hash}")
            return

        doc = {
            "feed_id": story_feed_id,
            "date": story_date,
            "content_vector": story_content_vector,
        }
        try:
            if verbose:
                logging.debug(f" ---> ~SN~FCIndexing discover story: ~SB~FC{story_hash}")
            cls.ES().create(
                index=cls.index_name(), id=story_hash, body=doc, doc_type=cls.doc_type(), ignore=409
            )
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for discover story indexing: {e}")
        # if settings.DEBUG:
        #     logging.debug(f" ***> ~FBIndexed {story_hash}")

    @classmethod
    def remove(cls, story_hash):
        if not cls.ES().exists(index=cls.index_name(), id=story_hash, doc_type=cls.doc_type()):
            return

        try:
            cls.ES().delete(index=cls.index_name(), id=story_hash, doc_type=cls.doc_type())
        except elasticsearch.exceptions.NotFoundError:
            cls.ES().delete(index=cls.index_name(), id=story_hash, doc_type="story-type")
        except elasticsearch.exceptions.NotFoundError as e:
            logging.debug(f" ***> ~FRNo search server available for story deletion: {e}")

    @classmethod
    def drop(cls):
        try:
            cls.ES().indices.delete(cls.index_name())
        except elasticsearch.exceptions.NotFoundError:
            logging.debug(" ***> ~FBNo index found, nothing to drop.")

    @classmethod
    def vector_query(
        cls,
        query_vector,
        offset=0,
        max_results=10,
        feed_ids_to_include=None,
        feed_ids_to_exclude=None,
        story_hashes_to_exclude=None,
    ):
        must_clauses = [
            {
                "script_score": {
                    "query": {"match_all": {}},
                    "script": {
                        "source": "cosineSimilarity(params.query_vector, 'content_vector') + 1.0",
                        "params": {"query_vector": query_vector},
                    },
                }
            }
        ]
        must_not_clauses = []

        if feed_ids_to_include:
            must_clauses.append({"terms": {"feed_id": feed_ids_to_include}})
        if feed_ids_to_exclude:
            must_not_clauses.append({"terms": {"feed_id": feed_ids_to_exclude}})
        if story_hashes_to_exclude:
            must_not_clauses.append({"ids": {"values": story_hashes_to_exclude}})

        clauses = {}
        if must_clauses:
            clauses["must"] = must_clauses
        if must_not_clauses:
            clauses["must_not"] = must_not_clauses

        body = {
            "query": {
                "bool": clauses,
            },
            "size": max_results,
            "from": offset,
        }

        logging.debug(f"~FBVector query: {body}")
        try:
            results = cls.ES().search(body=body, index=cls.index_name())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        logging.info(
            f"~FGVector search ~FCstories~FG: ~SB{max_results}~SN requested{f'~SB offset {offset}~SN' if offset else ''}, ~SB{len(results['hits']['hits'])}~SN results"
        )

        return results["hits"]["hits"]

    @classmethod
    def fetch_story_content_vector(cls, story_hash):
        # Fetch the content vector from ES for the specified story_hash
        body = {"query": {"ids": {"values": [story_hash]}}}
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except elasticsearch.exceptions.ConnectionError as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []
        # logging.debug(f"Results: {results}")
        if len(results["hits"]["hits"]) == 0:
            logging.debug(f" ---> ~FRNo content vector found for story {story_hash}")
            return []
        return results["hits"]["hits"][0]["_source"]["content_vector"]

    @classmethod
    def generate_combined_story_content_vector(cls, story_hashes):
        vectors = []
        for story_hash in story_hashes:
            vector = cls.fetch_story_content_vector(story_hash)
            if not vector:
                vector = cls.generate_story_content_vector(story_hash)
            vectors.append(vector)

        combined_vector = np.mean(vectors, axis=0)
        normalized_combined_vector = combined_vector / np.linalg.norm(combined_vector)

        return normalized_combined_vector

    @classmethod
    def generate_story_content_vector(cls, story_hash):
        from apps.rss_feeds.models import MStory

        try:
            story = MStory.objects.get(story_hash=story_hash)
        except MStory.DoesNotExist:
            logging.debug(f" ***> ~FRNo story found for {story_hash}")
            return []

        story_title = story.story_title
        story_tags = ", ".join(story.story_tags)
        story_content = ""
        if story.story_original_content_z:
            story_content = zlib.decompress(story.story_original_content_z)
        elif story.story_content_z:
            story_content = zlib.decompress(story.story_content_z)
        else:
            story_content = story.story_content
        story_text = f"{story_title} {story_tags} {story_content}"

        # Remove URLs
        story_text = re.sub(r"http\S+", "", story_text)

        # Remove special characters
        story_text = re.sub(r"[^\w\s]", "", story_text)

        # Convert to lowercase
        story_text = story_text.lower()

        # Remove extra whitespace
        story_text = " ".join(story_text.split())

        # Send to OpenAI
        model_name = "text-embedding-3-small"
        encoding = setup_openai_model(model_name)

        # Truncate the text to the maximum number of tokens
        max_tokens = 8191  # Maximum for text-embedding-3-small
        encoded_text = encoding.encode(story_text)
        truncated_tokens = encoded_text[:max_tokens]
        truncated_text = encoding.decode(truncated_tokens)

        client = OpenAI(api_key=settings.OPENAI_API_KEY)

        try:
            response = client.embeddings.create(model=model_name, input=truncated_text)
        except APITimeoutError as e:
            logging.debug(f" ***> ~FROpenAI API timeout: {e}")
            return []

        # Track embedding cost
        LLMCostTracker.record_embedding(
            model=model_name,
            input_tokens=response.usage.total_tokens,
            feature="search_story_embedding",
            metadata={"story_hash": story_hash},
        )

        story_embedding = response.data[0].embedding

        # Project the embedding down to 256 dimensions
        projected_embedding = project_vector(story_embedding)

        return projected_embedding.tolist()

    @classmethod
    def debug_index(cls, show_data=True, show_source=False):
        """Debug method to inspect index fields and entries.

        Args:
            show_data: If True, will show sample documents. Defaults to False to avoid large outputs.
        """
        try:
            # Check if index exists
            if not cls.ES().indices.exists(cls.index_name()):
                logging.info(f"~FR Index {cls.index_name()} does not exist")
                return

            # Get index mapping
            mapping = cls.ES().indices.get_mapping(index=cls.index_name())
            logging.info(f"~FB Index mapping for {cls.index_name()}:")
            logging.info(
                f"Properties: {list(mapping[cls.index_name()]['mappings'].get('properties', {}).keys())}"
            )
            logging.info(f"Full mapping: {mapping}")

            # Get index settings
            settings = cls.ES().indices.get_settings(index=cls.index_name())
            logging.info(f"~FB Index settings:")
            logging.info(settings)

            # Get index stats
            stats = cls.ES().indices.stats(index=cls.index_name())
            total_docs = stats["indices"][cls.index_name()]["total"]["docs"]["count"]
            logging.info(f"~FG Total documents in index: {total_docs}")

            if show_data:
                # Sample some documents
                body = {
                    "query": {"match_all": {}},
                    "size": 3,  # Limit to 3 documents for sample
                    "sort": [{"date": {"order": "desc"}}],
                }
                results = cls.ES().search(body=body, index=cls.index_name())

                logging.info("~FB Sample documents:")
                for hit in results["hits"]["hits"]:
                    logging.info(f"Document ID: {hit['_id']}")
                    logging.info(f"Fields: {list(hit.get('_source', {}).keys())}")
                    if show_source:
                        logging.info(f"Content: {hit.get('_source', {})}")
                    logging.info("---")

        except elasticsearch.exceptions.NotFoundError as e:
            logging.info(f"~FR Error accessing index: {e}")
        except Exception as e:
            logging.info(f"~FR Unexpected error: {e}")


class SearchFeed:
    _es_client = None
    name = "discover-feeds-openai"
    model = None
    # content_vectors() fetches this many stored vectors per request, each about 30 KB of JSON.
    VECTOR_CHUNK = 500
    # Elasticsearch's default index.max_terms_count, the most ids one terms query may hold.
    MAX_EXCLUDED_FEEDS = 65536
    # How long content_vectors() and nearest_feeds() wait for each request. They take under a second
    # on production, and the reorganize run in apps/reorganize/generate.py that calls them has a
    # deadline, so a slow index should cost that run its suggested sites, not its proposal.
    REQUEST_TIMEOUT = 10

    @classmethod
    def ES(cls):
        if cls._es_client is None:
            cls._es_client = elasticsearch.Elasticsearch(settings.ELASTICSEARCH_FEED_HOST)
            cls.create_elasticsearch_mapping()
        return cls._es_client

    @classmethod
    def index_name(cls):
        # feeds-index
        return "%s-index" % cls.name

    @classmethod
    def doc_type(cls):
        if settings.DOCKERBUILD or getattr(settings, "ES_IGNORE_TYPE", True):
            return None
        return "%s-type" % cls.name

    @classmethod
    def create_elasticsearch_mapping(cls, delete=False):
        if delete:
            logging.debug(" ---> ~FRDeleting search index for ~FM%s" % cls.index_name())
            try:
                cls.ES().indices.delete(cls.index_name())
            except elasticsearch.exceptions.NotFoundError:
                logging.debug(f" ---> ~FBCan't delete {cls.index_name()} index, doesn't exist...")

        try:
            if cls.ES().indices.exists(cls.index_name()):
                return
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for index mapping check: {e}")
            return

        index_settings = {
            "index": {
                "analysis": {
                    "analyzer": {
                        "edgengram_analyzer": {
                            "filter": ["edgengram_analyzer"],
                            "tokenizer": "lowercase",
                            "type": "custom",
                        },
                    },
                    "filter": {
                        "edgengram_analyzer": {"max_gram": "15", "min_gram": "1", "type": "edge_ngram"},
                    },
                }
            }
        }

        try:
            cls.ES().indices.create(cls.index_name(), body={"settings": index_settings})
            logging.debug(" ---> ~FCCreating search index for ~FM%s" % cls.index_name())
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRCould not create search index for ~FM%s: %s" % (cls.index_name(), e))
            return
        except (
            elasticsearch.exceptions.ConnectionError,
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
        ) as e:
            logging.debug(f" ***> ~FRNo search server available for creating feed mapping: {e}")
            return

        mapping = {
            "feed_address": {
                "analyzer": "snowball",
                "store": False,
                "term_vector": "with_positions_offsets",
                "type": "text",
            },
            "feed_id": {"store": True, "type": "text"},
            "num_subscribers": {"store": True, "type": "long"},
            "title": {
                "analyzer": "snowball",
                "store": False,
                "term_vector": "with_positions_offsets",
                "type": "text",
            },
            "link": {
                "analyzer": "snowball",
                "store": False,
                "term_vector": "with_positions_offsets",
                "type": "text",
            },
            "content_vector": {
                "type": "dense_vector",
                "dims": 1536,  # Numbers of dims from text-embedding-3-small
            },
        }
        cls.ES().indices.put_mapping(
            body={
                "properties": mapping,
            },
            index=cls.index_name(),
        )
        cls.ES().indices.flush(cls.index_name())

    @classmethod
    def index(cls, feed_id, title, address, link, num_subscribers, content_vector):
        doc = {
            "feed_id": feed_id,
            "title": title,
            "feed_address": address,
            "link": link,
            "num_subscribers": num_subscribers,
            "content_vector": content_vector,
        }
        try:
            cls.ES().create(index=cls.index_name(), id=feed_id, body=doc, doc_type=cls.doc_type(), ignore=409)
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRNo search server available for feed indexing: {e}")

    @classmethod
    def drop(cls):
        try:
            cls.ES().indices.delete(cls.index_name())
        except elasticsearch.exceptions.NotFoundError:
            logging.debug(" ***> ~FBNo index found, nothing to drop.")

    @classmethod
    def query(cls, text, max_results=20):
        """
        Search for feeds by text matching on title, feed_address, and link.

        Uses a combination of:
        - Exact match on title (highest weight)
        - Wildcard matching on feed_address for URL substring matching
        - Wildcard matching on link
        - function_score to boost results by subscriber count while preserving relevance
        """
        # Escape all Elasticsearch query_string reserved characters
        escaped_text = re.sub(r'([+\-=&|!(){}\[\]^"~*?:\\/])', r"\\\1", text)

        body = {
            "query": {
                "function_score": {
                    "query": {
                        "bool": {
                            "should": [
                                # Title match with high boost (works well with snowball analyzer)
                                {
                                    "match": {
                                        "title": {
                                            "query": text,
                                            "boost": 3,
                                        }
                                    }
                                },
                                # Wildcard on feed_address for URL substring matching
                                # (snowball analyzer doesn't tokenize URLs well)
                                {
                                    "query_string": {
                                        "query": f"*{escaped_text}*",
                                        "fields": ["feed_address"],
                                        "boost": 2,
                                        "analyze_wildcard": True,
                                    }
                                },
                                # Wildcard on link for site URL matching
                                {
                                    "query_string": {
                                        "query": f"*{escaped_text}*",
                                        "fields": ["link"],
                                        "boost": 1.5,
                                        "analyze_wildcard": True,
                                    }
                                },
                            ],
                            "minimum_should_match": 1,
                        }
                    },
                    "functions": [
                        # Boost by subscriber count using log scale to prevent high-subscriber
                        # feeds from completely dominating relevance
                        {
                            "field_value_factor": {
                                "field": "num_subscribers",
                                "factor": 1.2,
                                "modifier": "log1p",
                                "missing": 1,
                            }
                        }
                    ],
                    "boost_mode": "multiply",
                }
            },
            "size": max_results,
        }
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except (elasticsearch.exceptions.ConnectionError, elasticsearch.exceptions.ConnectionTimeout) as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.NotFoundError as e:
            logging.debug(f" ***> ~FRSearch index not found: {e}")
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        logging.info(
            "~FGSearch ~FCfeeds~FG: ~SB%s~SN, ~SB%s~SN results" % (text, len(results["hits"]["hits"]))
        )

        return results["hits"]["hits"]

    @classmethod
    def vector_query(cls, query_vector, offset=0, max_results=10, feed_ids_to_exclude=None):
        must_not_clauses = []
        if feed_ids_to_exclude:
            must_not_clauses.append({"terms": {"feed_id": feed_ids_to_exclude}})

        body = {
            "query": {
                "bool": {
                    "must": {
                        "script_score": {
                            "query": {"match_all": {}},
                            "script": {
                                "source": "cosineSimilarity(params.query_vector, 'content_vector') + 1.0",
                                "params": {"query_vector": query_vector},
                            },
                        }
                    },
                    "must_not": must_not_clauses,
                }
            },
            "size": max_results,
            "from": offset,
        }
        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except (elasticsearch.exceptions.ConnectionError, elasticsearch.exceptions.ConnectionTimeout) as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.NotFoundError as e:
            logging.debug(f" ***> ~FRSearch index not found: {e}")
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        logging.info(
            f"~FGVector search ~FCfeeds~FG: ~SB{max_results}~SN requested{f'~SB offset {offset}~SN' if offset else ''}, ~SB{len(results['hits']['hits'])}~SN results"
        )

        return results["hits"]["hits"]

    @classmethod
    def hybrid_query(cls, text, max_results=20, text_weight=0.6, semantic_weight=0.4):
        """
        Hybrid search combining text matching with semantic similarity.

        This provides better results for:
        - Brand/name searches (e.g., "nytimes") - text matching dominates
        - Topic searches (e.g., "cooking recipes") - semantic search finds related feeds

        Args:
            text: Search query
            max_results: Maximum number of results to return
            text_weight: Weight for text search scores (default 0.6)
            semantic_weight: Weight for semantic search scores (default 0.4)

        Returns:
            List of feed results with combined scoring
        """
        from openai import OpenAI

        results = {}

        # Part 1: Text-based search
        text_results = cls.query(text, max_results=max_results)
        max_text_score = max((hit["_score"] for hit in text_results), default=1)

        for hit in text_results:
            fid = hit["_source"]["feed_id"]
            # Normalize text score to 0-1 range
            normalized_score = hit["_score"] / max_text_score if max_text_score > 0 else 0
            results[fid] = {
                "source": hit["_source"],
                "text_score": normalized_score,
                "semantic_score": 0,
            }

        # Part 2: Semantic search (generate embedding for query)
        try:
            # Hybrid search backs the interactive autocomplete endpoint, and the semantic
            # half only refines the text results gathered above. Cap the embedding call
            # instead of using the client defaults (600s read timeout, two retries), which
            # leave a typeahead request hanging when OpenAI is slow or unreachable.
            client = OpenAI(api_key=settings.OPENAI_API_KEY, timeout=5.0, max_retries=1)
            response = client.embeddings.create(model="text-embedding-3-small", input=text.lower())

            # Track embedding cost
            LLMCostTracker.record_embedding(
                model="text-embedding-3-small",
                input_tokens=response.usage.total_tokens,
                feature="search_query_embedding",
                metadata={"query": text[:100]},
            )

            query_vector = response.data[0].embedding

            semantic_results = cls.vector_query(query_vector, max_results=max_results)
            for hit in semantic_results:
                fid = hit["_source"]["feed_id"]
                # Cosine similarity is already 0-1 (the +1 offset is in the score)
                semantic_score = hit["_score"] - 1  # Remove the +1 offset from ES script

                if fid in results:
                    results[fid]["semantic_score"] = semantic_score
                else:
                    results[fid] = {
                        "source": hit["_source"],
                        "text_score": 0,
                        "semantic_score": semantic_score,
                    }
        except Exception as e:
            logging.debug(f" ***> ~FRSemantic search failed, using text-only: {e}")

        # Combine scores and rank
        combined = []
        for fid, data in results.items():
            combined_score = (data["text_score"] * text_weight) + (data["semantic_score"] * semantic_weight)
            combined.append(
                {
                    "feed_id": fid,
                    "_source": data["source"],
                    "_score": combined_score,
                    "text_score": data["text_score"],
                    "semantic_score": data["semantic_score"],
                }
            )

        # Sort by combined score descending
        combined.sort(key=lambda x: -x["_score"])

        logging.info(
            f"~FGHybrid search ~FCfeeds~FG: ~SB{text}~SN, ~SB{len(combined[:max_results])}~SN results "
            f"(text_weight={text_weight}, semantic_weight={semantic_weight})"
        )

        return combined[:max_results]

    @classmethod
    def fetch_feed_content_vector(cls, feed_id):
        # Fetch the content vector from ES for the specified feed_id
        body = {"query": {"term": {"feed_id": feed_id}}}

        try:
            results = cls.ES().search(body=body, index=cls.index_name(), doc_type=cls.doc_type())
        except (elasticsearch.exceptions.ConnectionError, elasticsearch.exceptions.ConnectionTimeout) as e:
            logging.error(" ***> ~FRNo search server available for querying: %s" % e)
            return []
        except elasticsearch.exceptions.NotFoundError as e:
            logging.debug(f" ***> ~FRSearch index not found: {e}")
            return []
        except elasticsearch.exceptions.RequestError as e:
            logging.debug(" ***> ~FRSearch query error: %s" % e)
            return []

        # logging.debug(f"Results: {results}")
        if len(results["hits"]["hits"]) == 0:
            logging.debug(f" ---> ~FRNo content vector found for feed {feed_id}")
            return []

        return results["hits"]["hits"][0]["_source"]["content_vector"]

    @classmethod
    def content_vectors(cls, feed_ids):
        """Yields (feed id, its stored content vector) for each of `feed_ids` the index has one for.

        index() makes each feed's document id its feed id, so the vectors come back by id,
        VECTOR_CHUNK ids per request, and each request's are yielded before the next is made. A
        caller that sums them as they come holds one request's vectors at a time. A feed with no
        stored vector is passed over: nothing here makes one, since that would ask OpenAI. A request
        that fails is logged, and its feeds passed over.
        """
        feed_ids = sorted({int(feed_id) for feed_id in feed_ids})
        for start in range(0, len(feed_ids), cls.VECTOR_CHUNK):
            chunk = feed_ids[start : start + cls.VECTOR_CHUNK]
            try:
                response = cls.ES().mget(
                    body={"ids": [str(feed_id) for feed_id in chunk]},
                    index=cls.index_name(),
                    _source_includes="content_vector",
                    request_timeout=cls.REQUEST_TIMEOUT,
                )
            except elasticsearch.exceptions.TransportError as error:
                logging.error(" ***> ~FRCould not fetch %s feed vectors: %s" % (len(chunk), error))
                continue
            for doc in response["docs"]:
                vector = (doc.get("_source") or {}).get("content_vector") if doc.get("found") else None
                if vector:
                    yield int(doc["_id"]), vector

    @classmethod
    def nearest_feeds(cls, queries, size):
        """The `size` feeds nearest each query, all queries in one request.

        `queries` is a list of (vector, feed ids to leave out). Returns one list per query, in their
        order, of (feed id, cosine similarity) best first. The similarity is exact: every document is
        scored, as vector_query() scores them. Only each hit's id comes back, not its vector. At most
        MAX_EXCLUDED_FEEDS ids are left out of a query, the most an Elasticsearch terms query takes
        (index.max_terms_count), so a caller that excludes more still finds some of them. A query, or
        the request, that fails is logged and finds nothing.
        """
        if not queries:
            return []
        # The script vector_query() scores with.
        similarity = "cosineSimilarity(params.query_vector, 'content_vector') + 1.0"
        body = []
        for vector, excluded in queries:
            excluded = sorted({int(feed_id) for feed_id in excluded})[: cls.MAX_EXCLUDED_FEEDS]
            body.append({})
            body.append(
                {
                    "query": {
                        "bool": {
                            "must": {
                                "script_score": {
                                    "query": {"match_all": {}},
                                    "script": {
                                        "source": similarity,
                                        "params": {"query_vector": [float(value) for value in vector]},
                                    },
                                }
                            },
                            "must_not": [{"terms": {"feed_id": excluded}}] if excluded else [],
                        }
                    },
                    "size": size,
                    "_source": ["feed_id"],
                }
            )
        try:
            response = cls.ES().msearch(
                body=body, index=cls.index_name(), request_timeout=cls.REQUEST_TIMEOUT
            )
        except elasticsearch.exceptions.TransportError as error:
            logging.error(" ***> ~FRCould not search for feeds near %s vectors: %s" % (len(queries), error))
            return [[] for _ in queries]

        results = []
        for answer in response.get("responses", []):
            if "error" in answer:
                logging.error(" ***> ~FRA search for nearby feeds failed: %s" % answer["error"])
                results.append([])
                continue
            # cosineSimilarity() + 1.0 keeps the score from going negative, which Elasticsearch refuses.
            results.append(
                [(int(hit["_source"]["feed_id"]), hit["_score"] - 1.0) for hit in answer["hits"]["hits"]]
            )
        return results + [[] for _ in range(len(queries) - len(results))]

    @classmethod
    def generate_combined_feed_content_vector(cls, feed_ids):
        vectors = []
        for feed_id in feed_ids:
            vector = cls.fetch_feed_content_vector(feed_id)
            if not vector:
                vector = cls.generate_feed_content_vector(feed_id)
            vectors.append(vector)

        combined_vector = np.mean(vectors, axis=0)
        normalized_combined_vector = combined_vector / np.linalg.norm(combined_vector)

        return normalized_combined_vector

    @classmethod
    def generate_feed_content_vector(cls, feed_id):
        from apps.rss_feeds.models import Feed

        feed = Feed.objects.get(id=feed_id)

        stories = feed.get_stories()
        stories_text = ""
        for story in stories:
            stories_text += f"{story['story_title']} {' '.join([tag for tag in story['story_tags']])}"
        text = f"{feed.feed_title} {feed.data.feed_tagline} {stories_text}"

        # Remove URLs
        text = re.sub(r"http\S+", "", text)

        # Remove special characters
        text = re.sub(r"[^\w\s]", "", text)

        # Convert to lowercase
        text = text.lower()

        # Remove extra whitespace
        text = " ".join(text.split())

        # Send to OpenAI
        model_name = "text-embedding-3-small"
        encoding = setup_openai_model(model_name)

        # Truncate the text to the maximum number of tokens
        max_tokens = 8191  # Maximum for text-embedding-3-small
        encoded_text = encoding.encode(text)
        truncated_tokens = encoded_text[:max_tokens]
        truncated_text = encoding.decode(truncated_tokens)

        client = OpenAI(api_key=settings.OPENAI_API_KEY)

        response = client.embeddings.create(model=model_name, input=truncated_text)

        # Track embedding cost
        LLMCostTracker.record_embedding(
            model=model_name,
            input_tokens=response.usage.total_tokens,
            feature="search_feed_embedding",
            metadata={"feed_id": feed_id},
        )

        embedding = response.data[0].embedding
        # normalized_embedding = np.array(embedding) / np.linalg.norm(embedding)

        return embedding

    @classmethod
    def generate_content_vector_from_text(cls, text, feature="search_feed_embedding", metadata=None):
        """Generate a content vector from arbitrary text using OpenAI embeddings.
        Used for indexing PopularFeed entries that may not have stories yet."""
        # Clean text
        text = re.sub(r"http\S+", "", text)
        text = re.sub(r"[^\w\s]", "", text)
        text = text.lower()
        text = " ".join(text.split())

        if not text.strip():
            return None

        model_name = "text-embedding-3-small"
        encoding = setup_openai_model(model_name)

        max_tokens = 8191
        encoded_text = encoding.encode(text)
        truncated_tokens = encoded_text[:max_tokens]
        truncated_text = encoding.decode(truncated_tokens)

        client = OpenAI(api_key=settings.OPENAI_API_KEY)
        response = client.embeddings.create(model=model_name, input=truncated_text)

        LLMCostTracker.record_embedding(
            model=model_name,
            input_tokens=response.usage.total_tokens,
            feature=feature,
            metadata=metadata or {},
        )

        return response.data[0].embedding

    @classmethod
    def export_csv(cls):
        import djqscsv

        from apps.rss_feeds.models import Feed

        qs = Feed.objects.filter(num_subscribers__gte=20).values(
            "id", "feed_title", "feed_address", "feed_link", "num_subscribers"
        )
        csv = djqscsv.render_to_csv_response(qs).content
        f = open("feeds.csv", "w+")
        f.write(csv)
        f.close()

    @classmethod
    def debug_index(cls, show_data=True, show_source=False):
        """Debug method to inspect index fields and entries.

        Args:
            show_data: If True, will show sample documents. Defaults to False to avoid large outputs.
        """
        try:
            # Check if index exists
            if not cls.ES().indices.exists(cls.index_name()):
                logging.info(f"~FR Index {cls.index_name()} does not exist")
                return

            # Get index mapping
            mapping = cls.ES().indices.get_mapping(index=cls.index_name())
            logging.info(f"~FB Index mapping for {cls.index_name()}:")
            logging.info(
                f"Properties: {list(mapping[cls.index_name()]['mappings'].get('properties', {}).keys())}"
            )
            logging.info(f"Full mapping: {mapping}")

            # Get index settings
            settings = cls.ES().indices.get_settings(index=cls.index_name())
            logging.info(f"~FB Index settings:")
            logging.info(settings)

            # Get index stats
            stats = cls.ES().indices.stats(index=cls.index_name())
            total_docs = stats["indices"][cls.index_name()]["total"]["docs"]["count"]
            logging.info(f"~FG Total documents in index: {total_docs}")

            if show_data:
                # Sample some documents
                body = {
                    "query": {"match_all": {}},
                    "size": 3,  # Limit to 3 documents for sample
                    "sort": [{"num_subscribers": {"order": "desc"}}],
                }
                results = cls.ES().search(body=body, index=cls.index_name())

                logging.info("~FB Sample documents:")
                for hit in results["hits"]["hits"]:
                    logging.info(f"Document ID: {hit['_id']}")
                    logging.info(f"Fields: {list(hit.get('_source', {}).keys())}")
                    if show_source:
                        logging.info(f"Content: {hit.get('_source', {})}")
                    logging.info("---")

        except elasticsearch.exceptions.NotFoundError as e:
            logging.info(f"~FR Error accessing index: {e}")
        except Exception as e:
            logging.info(f"~FR Unexpected error: {e}")
