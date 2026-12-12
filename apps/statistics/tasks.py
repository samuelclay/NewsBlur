"""Statistics tasks: collect system statistics and user feedback."""

from apps.statistics.models import MFeedback, MStatistics
from apps.statistics.rtrending import RTrendingStory
from newsblur_web.celeryapp import app
from utils import log as logging


@app.task(name="collect-stats")
def CollectStats():
    logging.debug(" ---> ~FBCollecting stats...")
    MStatistics.collect_statistics()


@app.task(name="collect-feedback")
def CollectFeedback():
    logging.debug(" ---> ~FBCollecting feedback...")
    MFeedback.collect_feedback()


@app.task(name="refresh-trending-stories")
def RefreshTrendingStories():
    logging.debug(" ---> ~FBRefreshing diverse trending story feeds...")
    return RTrendingStory.refresh_trending_lists()


@app.task(name="collect-gsc-metrics")
def CollectGscMetrics(window_days=28):
    from apps.static.acquisition import collect_gsc_snapshot

    logging.debug(" ---> ~FBCollecting Google Search Console metrics...")
    snapshot = collect_gsc_snapshot(window_days=window_days)
    return snapshot.snapshot_date if snapshot else None
