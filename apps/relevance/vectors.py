"""Story embeddings for relevance, read from the discovery index (apps/search/models.py DiscoverStory), where each
story of a site indexed for discovery keeps a 256 dimension vector under its story hash. story_vectors is the one
place relevance asks the index for them: by id, VECTOR_BATCH stories to a request, reading only the vector."""

import elasticsearch
import numpy as np
from django.conf import settings

from apps.search.models import DiscoverStory
from utils.feed_functions import chunks

# vectors.py: how many story hashes one request asks for. A vector is about 5 KB of JSON, so a full request answers
# with about 2.5 MB, and a profile's examples and calibration sample fit in two.
VECTOR_BATCH = 500
VECTOR_FIELD = "content_vector"


def discover_client():
    """An Elasticsearch client for the discovery index. Made here rather than through DiscoverStory.ES, which creates
    the index when it is missing, since relevance only reads it."""
    return elasticsearch.Elasticsearch(settings.ELASTICSEARCH_DISCOVER_HOST)


def story_vectors(story_hashes):
    """{story hash: its embedding as a unit length float32 array} for the ones of these stories the discovery index
    holds, each asked once. A story it doesn't hold, from a site not indexed or one that has expired, is left out.
    None when the index can't be read, so a caller can tell an index that is away from stories without vectors.
    """
    vectors = {}
    try:
        client = discover_client()
        for batch in chunks(sorted(set(story_hashes)), VECTOR_BATCH):
            docs = client.mget(
                body={"ids": batch}, index=DiscoverStory.index_name(), _source_includes=[VECTOR_FIELD]
            )["docs"]
            for doc in docs:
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
