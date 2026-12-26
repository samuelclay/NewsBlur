"""apps/timeless/tasks.py: Periodic Celery tasks for Timeless Reads corpus growth and model updates."""

import datetime

from mongoengine import OperationError
from pymongo.errors import PyMongoError
from redis.exceptions import RedisError

from newsblur_web.celeryapp import app
from utils import log as logging


def _remove_inactive_from_search(limit=500):
    """Delete deactivated essays still carrying an ES indexed_at, stopping on the first ES failure."""
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    removed = 0
    for story in MTimelessStory.objects(is_active=False, indexed_at__ne=None).limit(limit):
        # apps/timeless/tasks.py: Bail out on the first failed delete so an ES outage never
        # loops 500 client timeouts and stalls cron_queue; the next run retries the remainder.
        if not SearchTimelessStory.delete_story(story.story_hash):
            break
        story.indexed_at = None
        story.save()
        removed += 1
    return removed


@app.task(name="sync-timeless-corpus", time_limit=30 * 60)
def SyncTimelessCorpus(flaneur_limit=500, newsblur_limit=200, fetch_limit=300, embed_limit=300):
    """Daily incremental sync: ingest new Flaneur & NewsBlur evergreen links, fetch, tag, embed, index."""
    from apps.timeless.enrich import embed_stories, submit_haiku_batch
    from apps.timeless.ingest import (
        crawl_outbound_links,
        fetch_pending_stories,
        retry_pending_identity_migrations,
        sync_flaneur_index,
        sync_newsblur_evergreen,
    )
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    identity_retries = retry_pending_identity_migrations(limit=200)
    flaneur_res = sync_flaneur_index(limit=flaneur_limit)
    nb_res = sync_newsblur_evergreen(limit=newsblur_limit)
    link_res = crawl_outbound_links(limit=100)
    fetch_res = fetch_pending_stories(limit=fetch_limit)
    batch_job = submit_haiku_batch(limit=500)
    embed_res = embed_stories(limit=embed_limit)

    indexed = 0
    for story in MTimelessStory.objects(is_active=True, indexed_at=None).limit(500):
        if SearchTimelessStory.index_story(story):
            story.indexed_at = datetime.datetime.utcnow()
            story.save()
            indexed += 1

    removed = _remove_inactive_from_search(limit=500)

    MTimelessStory.invalidate_theme_counts_cache()

    logging.debug(
        " ---> SyncTimelessCorpus finished: flaneur=%s nb=%s links=%s fetch=%s batch=%s embed=%s indexed=%s removed=%s identity_retries=%s"
        % (
            flaneur_res,
            nb_res,
            link_res,
            fetch_res,
            batch_job.batch_id if batch_job else None,
            embed_res,
            indexed,
            removed,
            identity_retries,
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
        "identity_retries": identity_retries,
    }


@app.task(name="poll-timeless-batches", time_limit=15 * 60)
def PollTimelessBatches():
    """Poll submitted Anthropic Message Batch jobs and index newly tagged stories."""
    from apps.timeless.enrich import poll_haiku_batches
    from apps.timeless.ingest import retry_pending_identity_migrations
    from apps.timeless.models import MTimelessStory
    from apps.timeless.search import SearchTimelessStory

    identity_retries = retry_pending_identity_migrations(limit=200)
    res = poll_haiku_batches()
    indexed = 0
    if res.get("processed"):
        for story in MTimelessStory.objects(tagged_at__ne=None).order_by("-tagged_at").limit(1000):
            if not story.is_active:
                continue
            if story.indexed_at and story.tagged_at and story.indexed_at >= story.tagged_at:
                continue
            if SearchTimelessStory.index_story(story):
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
    res["identity_retries"] = identity_retries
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


@app.task(
    bind=True,
    name="migrate-timeless-merge-read-state",
    time_limit=10 * 60,
    max_retries=3,
)
def MigrateTimelessMergeReadState(
    self,
    hash_map,
    original_feed_id,
    exclude_user_ids=None,
    include_all_profiles=True,
    remap_profiles=False,
    retry_saved_shared=False,
    **_extra,
):
    """Post-merge / post-GUID-change sweep migrating Redis RS/TLRS/lRS hashes outside the merge lock."""
    from apps.timeless.ingest import retry_pending_identity_migrations
    from apps.timeless.models import MTimelessUserProfile, TimelessSweepRetryError

    saved_shared_remaining = 0
    if retry_saved_shared:
        try:
            saved_shared_remaining = retry_pending_identity_migrations(
                limit=50, old_hashes=list((hash_map or {}).keys())
            ).get("remaining", 0)
        except Exception as exc:
            saved_shared_remaining = 1
            logging.info(
                f" ***> Timeless saved/shared identity migration retry failed ({original_feed_id}): {exc}"
            )

    try:
        swept = MTimelessUserProfile.sweep_redis_read_hashes_after_merge(
            hash_map=hash_map,
            original_feed_id=original_feed_id,
            exclude_user_ids=exclude_user_ids,
            include_all_profiles=include_all_profiles,
            remap_profiles=remap_profiles,
            raise_on_error=True,
        )
    except TimelessSweepRetryError as exc:
        if not isinstance(exc.cause, (PyMongoError, OperationError, RedisError)):
            raise exc.cause
        # apps/timeless/tasks.py: Retry only the phase(s) that failed so a completed global
        # profile sweep is never repeated while transient Redis/Mongo sweep failures still retry.
        retry_kwargs = {
            "hash_map": hash_map,
            "original_feed_id": original_feed_id,
            "exclude_user_ids": exclude_user_ids,
            "include_all_profiles": exc.retry_all_profiles,
            "remap_profiles": exc.retry_remap,
            "retry_saved_shared": bool(saved_shared_remaining),
        }
        countdown = min(300, 10 * (2 ** int(getattr(self.request, "retries", 0) or 0)))
        raise self.retry(exc=exc.cause, kwargs=retry_kwargs, countdown=countdown)
    logging.debug(
        f" ---> MigrateTimelessMergeReadState finished for feed {original_feed_id}: {swept} users checked"
    )
    return {
        "feed_id": original_feed_id,
        "swept_users": swept,
        "saved_shared_remaining": saved_shared_remaining,
    }
