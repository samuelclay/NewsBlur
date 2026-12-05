"""Story embeddings for relevance, read from the discovery index (apps/search/models.py DiscoverStory), where each
story of a site indexed for discovery keeps a 256 dimension vector under its story hash. story_vectors is the one
place relevance asks the index for them: by id, VECTOR_BATCH stories to a request, reading only the vector, through
one client per process, and waiting for each request as long as its caller can afford. similar_stories asks the index
how like one embedding some stories are, in one search that answers only their ids and similarities."""

import threading

import elasticsearch
import numpy as np
from django.conf import settings

from apps.search.models import DiscoverStory
from utils.feed_functions import chunks

# vectors.py: how many story hashes one request asks for. A vector is about 5 KB of JSON, so a full request answers
# with about 2.5 MB, and a profile's examples and calibration sample fit in two.
VECTOR_BATCH = 500
VECTOR_FIELD = "content_vector"

# vectors.py: how long one request waits for the index when its caller answers a person who is waiting, the scorer
# filling a list's missing scores inside a web request (apps/relevance/scorer.py). A healthy index answers a page's
# few hundred vectors in well under a tenth of that, and past it the stories are scored without similarity and
# asked again on the next ask, rather than holding the page for an index that is struggling.
REQUEST_WAIT_SECONDS = 1.0
# vectors.py: how long one request waits when its caller is a task: a rebuild (apps/relevance/builder.py), which
# asks for up to two full requests under a ten minute lease, and the scoring of a fetch's new stories
# (apps/relevance/fetched.py), under a one minute soft limit. A slow index is worth waiting for there, since giving up
# fails the rebuild or leaves the stories for their lists.
TASK_WAIT_SECONDS = 30.0
# vectors.py: how long each of a press's two requests waits (apps/relevance/moves.py), the pressed story's embedding
# and the search for the stories like it: the press itself is saved before either is asked, and past this the press
# simply moves nothing, so a person never waits on an index that is struggling for more than about a second.
PRESS_WAIT_SECONDS = 0.5
# vectors.py: how many more times the client tries a request whose connection failed, which is what a pooled
# connection the index has since closed needs. A request that waited out its time is not tried again, so a caller
# waits at most twice its wait, and that only when the index takes no connection at all.
CONNECTION_RETRIES = 1

_client = None
_client_lock = threading.Lock()


def discover_client():
    """The process's Elasticsearch client for the discovery index, made the first time it is needed and kept, as
    apps/search/models.py keeps its own, but here rather than through DiscoverStory.ES, which creates the index when
    it is missing, since relevance only reads it."""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = elasticsearch.Elasticsearch(
                    settings.ELASTICSEARCH_DISCOVER_HOST, max_retries=CONNECTION_RETRIES
                )
    return _client


def story_vectors(story_hashes, wait):
    """{story hash: its embedding as a unit length float32 array} for the ones of these stories the discovery index
    holds, each asked once, every request waiting at most wait seconds (REQUEST_WAIT_SECONDS or TASK_WAIT_SECONDS). A
    story the index says it doesn't hold, from a site not indexed or one that has expired, is left out. None when the
    index can't be read, a request waits out its time, or the index can't answer for some of the stories (a document
    that comes back with an error, from a shard that is away), so a caller can tell an index that is away from
    stories without vectors.
    """
    vectors = {}
    try:
        client = discover_client()
        for batch in chunks(sorted(set(story_hashes)), VECTOR_BATCH):
            docs = client.mget(
                body={"ids": batch},
                index=DiscoverStory.index_name(),
                _source_includes=[VECTOR_FIELD],
                request_timeout=wait,
            )["docs"]
            for doc in docs:
                if doc.get("error"):
                    return None
                vector = doc.get("found") and doc.get("_source", {}).get(VECTOR_FIELD)
                if not vector:
                    continue
                vector = np.asarray(vector, dtype=np.float32)
                norm = float(np.linalg.norm(vector))
                if norm > 0:
                    vectors[doc["_id"]] = vector / norm
    except elasticsearch.exceptions.ElasticsearchException:
        return None
    return vectors


def similar_stories(vector, story_hashes, cut, wait):
    """{story hash: cosine similarity to vector} of the ones of these stories (at most 2,000, the most a relevance list
    holds) whose embeddings are at least cut alike, in one search over those ids alone, scored on the server and
    answering ids and scores without any vector, waiting at most wait seconds. A story the index doesn't hold is left
    out. None when the index can't be read, waits out its time, or a shard couldn't answer."""
    story_hashes = sorted(set(story_hashes))
    if not story_hashes:
        return {}
    body = {
        "query": {
            "script_score": {
                "query": {
                    "bool": {
                        "filter": [{"ids": {"values": story_hashes}}, {"exists": {"field": VECTOR_FIELD}}]
                    }
                },
                # vectors.py: the index's own cosine, moved up by one as Elasticsearch takes no negative score.
                "script": {
                    "source": "cosineSimilarity(params.query_vector, '%s') + 1.0" % VECTOR_FIELD,
                    "params": {"query_vector": [float(value) for value in vector]},
                },
                "min_score": cut + 1.0,
            }
        },
        "size": len(story_hashes),
        "_source": False,
    }
    try:
        answer = discover_client().search(body=body, index=DiscoverStory.index_name(), request_timeout=wait)
    except elasticsearch.exceptions.ElasticsearchException:
        return None
    if answer.get("_shards", {}).get("failed"):
        return None
    return {hit["_id"]: hit["_score"] - 1.0 for hit in answer["hits"]["hits"]}
