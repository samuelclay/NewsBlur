"""Notification tasks: queue push notifications for new feed stories, and send the summaries of held ones."""

from django.contrib.auth.models import User

from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from newsblur_web.celeryapp import app
from utils import log as logging


@app.task()
def QueueNotifications(feed_id, new_stories):
    MUserFeedNotification.push_feed_notifications(feed_id, new_stories)


@app.task()
def QueueClassifierNotifications(feed_id, new_stories):
    MUserClassifierNotification.push_classifier_notifications(feed_id, new_stories)


# tasks.py: one test notification's pushes and email (apps/notifications/checkups.py send_test).
@app.task()
def SendTestNotification(test_id):
    # tasks.py: checkups.py loads when the task runs, as frequency.py does.
    from apps.notifications import checkups

    checkups.deliver_test(test_id)


# tasks.py: one try of one post to a team channel (apps/team/channel_posts.py deliver), which queues its own next try
# of a post that failed for a passing reason. A post waits on the address for about 10 seconds; the soft limit ends a
# try an address answers more slowly than that, as a timeout.
@app.task(name="team-channel-post", soft_time_limit=30)
def PostToTeamChannel(
    channel_id,
    event,
    rule_id=None,
    story_hash=None,
    score=None,
    sender_id=None,
    delivery_id=None,
    sent_at=None,
    attempt=0,
    focus_reason=None,
    feed_id=None,
    story_hashes=None,
    count=None,
    summary_id=None,
    alert_title=None,
    alert_body=None,
    alert_url=None,
    alert_extra=None,
):
    # tasks.py: channel_posts.py imports the team's modules, so it loads when the task runs, as frequency.py does.
    from apps.team import channel_posts

    channel_posts.deliver(
        channel_id,
        event,
        rule_id=rule_id,
        story_hash=story_hash,
        score=score,
        sender_id=sender_id,
        delivery_id=delivery_id,
        sent_at=sent_at,
        attempt=attempt,
        focus_reason=focus_reason,
        feed_id=feed_id,
        story_hashes=story_hashes,
        count=count,
        summary_id=summary_id,
        alert_title=alert_title,
        alert_body=alert_body,
        alert_url=alert_url,
        alert_extra=alert_extra,
    )


# tasks.py: every 5 minutes, the summaries of the windows that ended (apps/notifications/frequency.py).
@app.task(name="notifications-flush-held")
def FlushHeldNotifications():
    # tasks.py: frequency.py imports the team's accounts and the reader's models, so it loads when the task runs,
    # not whenever a module that queues notifications (apps/newsletters/models.py, utils/feed_fetcher.py) loads this.
    from apps.notifications import frequency

    frequency.flush_held()
