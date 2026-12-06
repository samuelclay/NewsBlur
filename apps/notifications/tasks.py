"""Notification tasks: queue push notifications for new feed stories, and send the summaries of held ones."""

from django.contrib.auth.models import User

from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from newsblur_web.celeryapp import app
from utils import log as logging


@app.task()
def QueueNotifications(feed_id, new_stories):
    MUserFeedNotification.push_feed_notifications(feed_id, new_stories)


# tasks.py: one story of a team site's setting for at most apps/notifications/budget.py TEAM_SEND_BATCH of its
# recipients, as apps/team/notifications.py send_team_story decided; queued as QueueNotifications is.
@app.task()
def SendTeamNotifications(feed_id, story_hash, holder_id, team_id, recipient_ids, force=False):
    # tasks.py: apps/team/notifications.py imports the team's accounts, loaded when the task runs.
    from apps.team.notifications import deliver_team_story

    deliver_team_story(feed_id, story_hash, holder_id, team_id, recipient_ids, force=force)


@app.task()
def QueueClassifierNotifications(feed_id, new_stories):
    MUserClassifierNotification.push_classifier_notifications(feed_id, new_stories)


# tasks.py: one test notification's pushes and email (apps/notifications/checkups.py send_test).
@app.task()
def SendTestNotification(test_id):
    # tasks.py: checkups.py loads when the task runs, as frequency.py does.
    from apps.notifications import checkups

    checkups.deliver_test(test_id)


# tasks.py: every 5 minutes, the summaries of the windows that ended (apps/notifications/frequency.py).
@app.task(name="notifications-flush-held")
def FlushHeldNotifications():
    # tasks.py: frequency.py imports the team's accounts and the reader's models, so it loads when the task runs,
    # not whenever a module that queues notifications (apps/newsletters/models.py, utils/feed_fetcher.py) loads this.
    from apps.notifications import frequency

    frequency.flush_held()
