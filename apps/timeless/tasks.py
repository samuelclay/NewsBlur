"""apps/timeless/tasks.py: Periodic Celery tasks for Timeless Reads corpus growth and model updates."""

import datetime

from newsblur_web.celeryapp import app
from utils import log as logging


def _remove_inactive_from_search(limit=500):
    """Delete deactivated and post-merge stale essays from ES, stopping on the first ES failure."""
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    coll = MTimelessStory._get_collection()
    removed = 0
    for story in MTimelessStory.objects(is_active=False, indexed_at__ne=None).limit(limit):
        # apps/timeless/tasks.py: Bail out on the first failed delete so an ES outage never
        # loops 500 client timeouts and stalls cron_queue; the next run retries the remainder.
        if not SearchTimelessStory.delete_story(story.story_hash):
            return removed
        coll.update_one(
            {"_id": story.pk},
            {"$unset": {"indexed_at": ""}, "$pull": {"pending_es_delete_hashes": story.story_hash}},
        )
        removed += 1

    if removed >= limit:
        return removed

    remaining = limit - removed
    for story in MTimelessStory.objects(__raw__={"pending_es_delete_hashes": {"$gt": ""}}).limit(remaining):
        for stale_hash in list(story.pending_es_delete_hashes or []):
            if removed >= limit:
                return removed
            if not stale_hash or stale_hash == story.story_hash:
                coll.update_one({"_id": story.pk}, {"$pull": {"pending_es_delete_hashes": stale_hash}})
                continue
            # apps/timeless/tasks.py: Never delete an ES doc if another active essay now owns this hash.
            if MTimelessStory.objects(story_hash=stale_hash, is_active=True).only("id").first():
                coll.update_one({"_id": story.pk}, {"$pull": {"pending_es_delete_hashes": stale_hash}})
                continue
            if not SearchTimelessStory.delete_story(stale_hash):
                return removed
            coll.update_one({"_id": story.pk}, {"$pull": {"pending_es_delete_hashes": stale_hash}})
            removed += 1
    return removed


@app.task(name="sync-timeless-corpus", time_limit=30 * 60)
def SyncTimelessCorpus(flaneur_limit=500, newsblur_limit=200, fetch_limit=300, embed_limit=300):
    """Daily incremental sync: ingest new Flaneur & NewsBlur evergreen links, fetch, tag, embed, index."""
    from apps.timeless.enrich import embed_stories, submit_haiku_batch
    from apps.timeless.ingest import (
        crawl_outbound_links,
        fetch_pending_stories,
        sync_flaneur_index,
        sync_newsblur_evergreen,
    )
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    flaneur_res = sync_flaneur_index(limit=flaneur_limit)
    nb_res = sync_newsblur_evergreen(limit=newsblur_limit)
    link_res = crawl_outbound_links(limit=100)
    fetch_res = fetch_pending_stories(limit=fetch_limit)
    batch_job = submit_haiku_batch(limit=500)
    embed_res = embed_stories(limit=embed_limit)

    indexed = 0
    for story in MTimelessStory.objects(is_active=True, indexed_at=None).limit(500):
        # apps/timeless/tasks.py: Bail out on the first ES error so an outage never stalls cron_queue.
        if not SearchTimelessStory.index_story(story):
            break
        story.indexed_at = datetime.datetime.utcnow()
        story.save()
        indexed += 1

    removed = _remove_inactive_from_search(limit=500)

    MTimelessStory.invalidate_theme_counts_cache()

    logging.debug(
        " ---> SyncTimelessCorpus finished: flaneur=%s nb=%s links=%s fetch=%s batch=%s embed=%s indexed=%s removed=%s"
        % (
            flaneur_res,
            nb_res,
            link_res,
            fetch_res,
            batch_job.batch_id if batch_job else None,
            embed_res,
            indexed,
            removed,
        )
    )
    return {
        "flaneur": flaneur_res,
        "newsblur": nb_res,
        "links": link_res,
        "fetch": fetch_res,
        "batch_id": batch_job.batch_id if batch_job else None,
        "embed": embed_res,
        "indexed": indexed,
        "removed": removed,
    }


@app.task(name="poll-timeless-batches", time_limit=15 * 60)
def PollTimelessBatches():
    """Poll submitted Anthropic Message Batch jobs and index newly tagged stories."""
    from apps.timeless.enrich import poll_haiku_batches
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    res = poll_haiku_batches()
    indexed = 0
    if res.get("processed"):
        for story in MTimelessStory.objects(tagged_at__ne=None).order_by("-tagged_at").limit(1000):
            if not story.is_active:
                continue
            if story.indexed_at and story.tagged_at and story.indexed_at >= story.tagged_at:
                continue
            # apps/timeless/tasks.py: Stop indexing on the first ES failure and leave the rest pending.
            if not SearchTimelessStory.index_story(story):
                break
            story.indexed_at = datetime.datetime.utcnow()
            story.save()
            indexed += 1

    # apps/timeless/tasks.py: Always retry pending ES deletions for deactivated essays even when
    # no new batch results arrived, stopping on the first ES error so outages never stall cron_queue.
    removed = _remove_inactive_from_search(limit=500)

    if res.get("processed") or indexed or removed:
        MTimelessStory.invalidate_theme_counts_cache()
    res["indexed"] = indexed
    res["removed"] = removed
    return res


@app.task(name="fit-timeless-value-model", time_limit=10 * 60)
def FitTimelessValueModel():
    """Refit global ridge value model V(x) from accumulated reader dwell_credit observations."""
    from apps.timeless.models import MTimelessStory, MTimelessValueModel
    from apps.timeless.ranker import FLOW_VERSION, fit_ridge_value_model

    stories = [s.to_ranker_dict() for s in MTimelessStory.objects(is_active=True, dwell_n__gt=0).limit(50000)]
    fitted = fit_ridge_value_model(stories)
    if not fitted:
        return {"fitted": False, "n": len(stories)}

    MTimelessValueModel.objects(version=FLOW_VERSION).update_one(
        set__n=fitted["n"],
        set__w=fitted["w"],
        set__se=fitted["se"],
        set__updated_at=datetime.datetime.utcnow(),
        upsert=True,
    )
    logging.debug(f" ---> FitTimelessValueModel updated V(x) on {fitted['n']} stories")
    return {"fitted": True, "n": fitted["n"]}
