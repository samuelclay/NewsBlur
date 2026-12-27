"""apps/timeless/search.py: Elasticsearch BM25 + dense_vector index for Timeless Reads.

Mirrors apps/search/models.py:SearchFeed conventions (snowball text analyzer +
256-d projected OpenAI dense_vector cosineSimilarity script_score) with a clean
MongoDB fallback whenever Elasticsearch is unreachable or unindexed.
"""

import re

import elasticsearch
import urllib3
from django.conf import settings

from apps.timeless.models import MTimelessStory, strip_html_text
from apps.timeless.taxonomy import (
    FORMAT_BY_SLUG,
    READING_TIME_BUCKETS,
    match_exact_theme,
    normalize_theme,
)
from utils import log as logging

SEARCH_EXCLUDE_CAP = 2000


class SearchTimelessStory:
    _es_client = None
    name = "timeless-stories"
    REQUEST_TIMEOUT = 10

    @classmethod
    def ES(cls):
        if cls._es_client is None:
            cls._es_client = elasticsearch.Elasticsearch(settings.ELASTICSEARCH_FEED_HOST)
            cls.create_elasticsearch_mapping()
        return cls._es_client

    @classmethod
    def index_name(cls):
        return f"{cls.name}-index"

    @classmethod
    def doc_type(cls):
        if settings.DOCKERBUILD or getattr(settings, "ES_IGNORE_TYPE", True):
            return None
        return f"{cls.name}-type"

    @classmethod
    def create_elasticsearch_mapping(cls, delete=False):
        if delete:
            try:
                cls.ES().indices.delete(cls.index_name())
            except elasticsearch.exceptions.NotFoundError:
                pass
            except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError):
                return

        try:
            if cls.ES().indices.exists(cls.index_name()):
                return
        except (elasticsearch.exceptions.ConnectionError, urllib3.exceptions.NewConnectionError) as e:
            logging.debug(f" ***> ~FRTimeless ES unavailable for mapping check: {e}")
            return

        mapping = {
            "properties": {
                "story_hash": {"type": "keyword"},
                "title": {"type": "text", "analyzer": "snowball"},
                "hook": {"type": "text", "analyzer": "snowball"},
                "content": {"type": "text", "analyzer": "snowball"},
                "author": {
                    "type": "text",
                    "analyzer": "snowball",
                    "fields": {"raw": {"type": "keyword"}},
                },
                "site_domain": {"type": "keyword"},
                "site_name": {"type": "text", "analyzer": "snowball"},
                "theme": {"type": "keyword"},
                "subtopics": {
                    "type": "text",
                    "analyzer": "snowball",
                    "fields": {"raw": {"type": "keyword"}},
                },
                "style_tags": {
                    "type": "text",
                    "analyzer": "snowball",
                    "fields": {"raw": {"type": "keyword"}},
                },
                "saves_count": {"type": "integer"},
                "reading_minutes": {"type": "integer"},
                "evergreen_score": {"type": "float"},
                "junk_score": {"type": "float"},
                "topic_id": {"type": "integer"},
                "region_id": {"type": "integer"},
                "is_active": {"type": "boolean"},
                "content_vector": {"type": "dense_vector", "dims": 256},
            }
        }

        try:
            cls.ES().indices.create(index=cls.index_name(), body={"mappings": mapping})
            logging.debug(f" ---> ~FCCreated Elasticsearch index ~FM{cls.index_name()}")
        except (
            elasticsearch.exceptions.RequestError,
            elasticsearch.exceptions.ConnectionError,
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
        ) as e:
            logging.debug(f" ***> ~FRTimeless ES index creation skipped/failed: {e}")

    @classmethod
    def index_story(cls, story):
        """Index a single MTimelessStory document into Elasticsearch."""
        plain_text = strip_html_text(story.story_content)[:12000]
        doc = {
            "story_hash": story.story_hash,
            "title": story.story_title or "",
            "hook": story.hook or "",
            "content": plain_text,
            "author": story.story_author_name or "",
            "site_domain": story.site_domain or "",
            "site_name": story.site_name or story.site_domain or "",
            "theme": story.theme or "society",
            "subtopics": list(story.subtopics or []),
            "style_tags": list(story.style_tags or []),
            "saves_count": int(story.saves_count or 0),
            "reading_minutes": int(story.reading_minutes or 1),
            "evergreen_score": float(story.evergreen_score or 0.7),
            "junk_score": float(story.junk_score or 0.0),
            "topic_id": int(story.topic_id or 0),
            "region_id": int(story.region_id or 0),
            "is_active": bool(story.is_active),
        }
        if story.content_vector and len(story.content_vector) == 256:
            doc["content_vector"] = [float(x) for x in story.content_vector]

        kwargs = {"index": cls.index_name(), "id": story.story_hash, "body": doc}
        if cls.doc_type():
            kwargs["doc_type"] = cls.doc_type()
        try:
            cls.ES().index(**kwargs)
            return True
        except Exception as e:
            logging.debug(f" ***> ~FRTimeless ES index error for {story.story_hash}: {e}")
            return False

    @classmethod
    def delete_story(cls, story_hash):
        """Remove a deactivated essay from Elasticsearch so stale docs never occupy candidate slots."""
        kwargs = {"index": cls.index_name(), "id": story_hash, "ignore": [404]}
        if cls.doc_type():
            kwargs["doc_type"] = cls.doc_type()
        try:
            cls.ES().delete(**kwargs)
            return True
        except Exception as e:
            logging.debug(f" ***> ~FRTimeless ES delete error for {story_hash}: {e}")
            return False

    @classmethod
    def _build_filters(
        cls,
        theme=None,
        format_shortcut=None,
        tags=None,
        reading_time="all",
        muted_themes=None,
        exclude_hashes=None,
    ):
        filters = [{"term": {"is_active": True}}]
        must_not = []

        if theme:
            norm = normalize_theme(theme)
            if norm:
                filters.append({"term": {"theme": norm}})

        if format_shortcut and format_shortcut in FORMAT_BY_SLUG:
            if format_shortcut == "deep-dives":
                filters.append(
                    {
                        "bool": {
                            "should": [
                                {"terms": {"style_tags.raw": ["Deep Dive", "Research"]}},
                                {"range": {"reading_minutes": {"gte": 12}}},
                            ],
                            "minimum_should_match": 1,
                        }
                    }
                )
            elif format_shortcut == "personal-essays":
                filters.append({"terms": {"style_tags.raw": ["Personal Essay", "Firsthand"]}})
            elif format_shortcut == "short-reads":
                filters.append({"range": {"reading_minutes": {"lte": 5}}})

        min_m, max_m = READING_TIME_BUCKETS.get(reading_time or "all", (None, None))
        if min_m is not None or max_m is not None:
            rng = {}
            if min_m is not None:
                rng["gte"] = min_m
            if max_m is not None:
                rng["lte"] = max_m
            filters.append({"range": {"reading_minutes": rng}})

        for tag in tags or []:
            cleaned = str(tag).strip()
            if not cleaned:
                continue
            # apps/timeless/search.py: Only broaden to a parent theme when the tag explicitly
            # names a top-level theme slug or display name; subtopics like Biology stay narrow.
            theme_match = match_exact_theme(cleaned)
            should = [
                {"match_phrase": {"subtopics": cleaned}},
                {"match_phrase": {"style_tags": cleaned}},
                {"match_phrase": {"title": cleaned}},
            ]
            if theme_match:
                should.append({"term": {"theme": theme_match}})
            filters.append({"bool": {"should": should, "minimum_should_match": 1}})

        for muted in muted_themes or []:
            cleaned = str(muted).strip()
            if not cleaned:
                continue
            theme_match = match_exact_theme(cleaned)
            if theme_match:
                must_not.append({"term": {"theme": theme_match}})
            else:
                must_not.append({"match_phrase": {"subtopics": cleaned}})
                must_not.append({"match_phrase": {"style_tags": cleaned}})

        if exclude_hashes:
            must_not.append({"terms": {"story_hash": list(exclude_hashes)[:SEARCH_EXCLUDE_CAP]}})

        return filters, must_not

    @classmethod
    def is_index_empty(cls):
        """Return True when the Timeless ES index is absent, unreachable, or holds zero documents."""
        try:
            es = cls.ES()
            if not es.indices.exists(cls.index_name()):
                return True
            res = es.count(index=cls.index_name(), request_timeout=cls.REQUEST_TIMEOUT)
            return int(res.get("count", 0) or 0) == 0
        except Exception:
            return True

    @classmethod
    def query_hashes(
        cls,
        query_text=None,
        query_vector=None,
        theme=None,
        format_shortcut=None,
        tags=None,
        reading_time="all",
        muted_themes=None,
        exclude_hashes=None,
        offset=0,
        limit=60,
    ):
        """Search Timeless Reads via ES (semantic hybrid if query_vector is given, else BM25)."""
        filters, must_not = cls._build_filters(
            theme=theme,
            format_shortcut=format_shortcut,
            tags=tags,
            reading_time=reading_time,
            muted_themes=muted_themes,
            exclude_hashes=exclude_hashes,
        )

        must = []
        if query_text:
            must.append(
                {
                    "multi_match": {
                        "query": query_text,
                        "fields": [
                            "title^3",
                            "subtopics^2.5",
                            "style_tags^2",
                            "hook^2",
                            "author^1.5",
                            "site_name^1.2",
                            "content",
                        ],
                    }
                }
            )

        base_bool = {"filter": filters}
        if must:
            base_bool["must"] = must
        if must_not:
            base_bool["must_not"] = must_not

        if query_vector and len(query_vector) == 256:
            # Hybrid semantic vector similarity + BM25 / save prior
            vector_filter = list(filters) + [{"exists": {"field": "content_vector"}}]
            vec_bool = {"filter": vector_filter}
            if must_not:
                vec_bool["must_not"] = must_not
            if must:
                vec_bool["should"] = must
            es_query = {
                "script_score": {
                    "query": {"bool": vec_bool},
                    "script": {
                        "source": (
                            "(cosineSimilarity(params.query_vector, 'content_vector') + 1.0) "
                            "+ 0.15 * Math.log1p(_score) + 0.08 * Math.log1p(doc['saves_count'].value)"
                        ),
                        "params": {"query_vector": [float(x) for x in query_vector]},
                    },
                }
            }
        elif query_text:
            es_query = {
                "function_score": {
                    "query": {"bool": base_bool},
                    "functions": [
                        {
                            "field_value_factor": {
                                "field": "saves_count",
                                "factor": 0.4,
                                "modifier": "log1p",
                                "missing": 1,
                            }
                        }
                    ],
                    "boost_mode": "multiply",
                }
            }
        else:
            es_query = {"bool": base_bool}

        body = {
            "query": es_query,
            "size": limit,
            "from": offset,
            "_source": ["story_hash"],
        }
        if not query_text and not query_vector:
            body["sort"] = [
                {"saves_count": {"order": "desc"}},
                {"evergreen_score": {"order": "desc"}},
                {"story_hash": {"order": "asc"}},
            ]

        try:
            kwargs = {
                "index": cls.index_name(),
                "body": body,
                "request_timeout": cls.REQUEST_TIMEOUT,
            }
            if cls.doc_type():
                kwargs["doc_type"] = cls.doc_type()
            res = cls.ES().search(**kwargs)
            hits_obj = res.get("hits", {})
            hits = hits_obj.get("hits", [])
            if hits:
                return [h["_id"] for h in hits]
            total = hits_obj.get("total", 0)
            if isinstance(total, dict):
                total = total.get("value", 0)
            if int(total or 0) == 0 and cls.is_index_empty():
                # apps/timeless/search.py: Treat a reachable but unpopulated ES index the same as
                # unavailable ES so page 2+ and chunk 2+ stay on the MongoDB fallback.
                return None
            return []
        except Exception as e:
            logging.debug(f" ***> ~FRTimeless ES query fallback to Mongo: {e}")
            return None

    @classmethod
    def mongo_fallback_query(
        cls,
        query_text=None,
        theme=None,
        format_shortcut=None,
        tags=None,
        reading_time="all",
        muted_themes=None,
        exclude_hashes=None,
        offset=0,
        limit=60,
    ):
        """Deterministic MongoDB query fallback when ES is unavailable or empty."""
        mongo_filter = {"is_active": True}
        and_clauses = []

        if theme:
            norm = normalize_theme(theme)
            if norm:
                mongo_filter["theme"] = norm

        if format_shortcut and format_shortcut in FORMAT_BY_SLUG:
            fmt_clause = MTimelessStory.format_shortcut_mongo_filter(format_shortcut)
            if fmt_clause:
                and_clauses.append(fmt_clause)

        min_m, max_m = READING_TIME_BUCKETS.get(reading_time or "all", (None, None))
        if min_m is not None or max_m is not None:
            rng = {}
            if min_m is not None:
                rng["$gte"] = min_m
            if max_m is not None:
                rng["$lte"] = max_m
            and_clauses.append({"reading_minutes": rng})

        for tag in tags or []:
            cleaned = str(tag).strip()
            if not cleaned:
                continue
            regex = {"$regex": re.escape(cleaned), "$options": "i"}
            or_list = [
                {"subtopics": regex},
                {"style_tags": regex},
                {"story_tags": regex},
                {"story_title": regex},
            ]
            theme_match = match_exact_theme(cleaned)
            if theme_match:
                or_list.append({"theme": theme_match})
            and_clauses.append({"$or": or_list})

        for muted in muted_themes or []:
            cleaned = str(muted).strip()
            if not cleaned:
                continue
            regex = {"$regex": f"^{re.escape(cleaned)}$", "$options": "i"}
            theme_match = match_exact_theme(cleaned)
            if theme_match:
                and_clauses.append({"theme": {"$ne": theme_match}})
            else:
                and_clauses.append({"subtopics": {"$not": regex}})
                and_clauses.append({"style_tags": {"$not": regex}})

        if query_text:
            regex = {"$regex": re.escape(query_text.strip()), "$options": "i"}
            and_clauses.append(
                {
                    "$or": [
                        {"story_title": regex},
                        {"hook": regex},
                        {"subtopics": regex},
                        {"style_tags": regex},
                        {"story_author_name": regex},
                        {"site_name": regex},
                        {"site_domain": regex},
                    ]
                }
            )

        if exclude_hashes:
            and_clauses.append({"story_hash": {"$nin": list(exclude_hashes)[:SEARCH_EXCLUDE_CAP]}})

        if and_clauses:
            mongo_filter["$and"] = and_clauses

        cursor = (
            MTimelessStory._get_collection()
            .find(mongo_filter, {"story_hash": 1})
            .sort([("saves_count", -1), ("evergreen_score", -1), ("story_hash", 1)])
            .skip(offset)
            .limit(limit)
        )
        return [doc["story_hash"] for doc in cursor]
