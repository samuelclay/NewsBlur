"""A team site's notification setting is one for the team. A team is its owner's account (apps/team/accounts.py), so
the team's setting for a site is the owner's MUserFeedNotification for it: any teammate who sees the site changes it
there (apps/notifications/views.py), and the feed list gives every teammate who sees the site the team's setting.

When the site has new stories (apps/notifications/models.py push_feed_notifications), the owner's setting for a team
site reaches everyone who sees the site in a team folder, the owner included, each through their own devices, email
and browser and with their own checks: not seen in 90 days, their own plan, their own daily email limit, and their own
record of what they have been sent, so nobody is sent one story twice. A teammate's own setting for a site rests while
the site is a team site for them, so it never sends beside the team's, and it sends again once the site is no team
site of theirs. A setting on a site in no team folder, and every setting of an account on no team, sends as it always
has."""

import redis
from django.conf import settings
from django.contrib.auth.models import User

from apps.notifications.models import MUserFeedNotification
from apps.reader.models import UserSubscription
from apps.team.accounts import site_accounts


def feed_notifications(accounts):
    """The feed list's notification settings, {feed id: {"notification_types", "notification_filter",
    "notification_frequency"}}
    (MUserFeedNotification.feeds_for_user): the person's own, and for a teammate the team's on each team site they
    see in place of their own. One query, and one more for a teammate who sees team sites."""
    own = MUserFeedNotification.feeds_for_user(accounts.user_id)
    if not accounts.through_owner:
        return own
    team_sites = accounts.team_feed_ids
    found = {feed_id: setting for feed_id, setting in own.items() if feed_id not in team_sites}
    found.update(
        MUserFeedNotification.settings_by_feed(
            MUserFeedNotification.objects.filter(user_id=accounts.owner_id, feed_id__in=sorted(team_sites))
        )
    )
    return found


def announce_setting(accounts, feed_id):
    """Tell the open clients of everyone else who sees this team site that its notification setting changed, with
    the reload:feeds every client already handles. The person who changed it has the new settings in the answer.
    """
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    for username in sorted(accounts.teammates_seeing([feed_id])):
        ps.publish(username, "reload:feeds")


def team_recipients(user, feed_id):
    """Who a notification setting kept on this User's account for this site reaches: None when the setting is the
    User's own, sent as it always has been; [] when it rests, the User's own setting for a team site they see; or, for
    the team owner's setting on a team site, the Users who see the site in a team folder, the owner among them, each
    with their profile. Nothing is read for an account without Premium Pro, which every teammate has; an account with
    it pays its seat lookup, and the owner of a team site one cache read and one query for the teammates."""
    accounts = site_accounts(user)
    if not accounts.team_id or not accounts.is_team_site(feed_id):
        return None
    if not accounts.is_owner:
        return []
    viewer_ids = accounts.site_map()["viewers"].get(int(feed_id), [])
    return list(User.objects.select_related("profile").filter(pk__in=viewer_ids).order_by("pk"))


def team_deliveries(notification, usersub, recipients):
    """[(setting, subscription)] that send the team's setting for a site, notification on the owner's subscription
    usersub, to each of recipients: the owner's own, and for each teammate a copy of both that is never saved, read as
    theirs, so what is sent and checked is theirs: their devices (user_id), their email, plan and language
    (usersub.user), their record of what they have been sent, and their own window and held stories of the setting's
    frequency (apps/notifications/frequency.py)."""
    deliveries = []
    for recipient in recipients:
        if recipient.pk == notification.user_id:
            deliveries.append((notification, usersub))
            continue
        reader_notification = MUserFeedNotification(
            user_id=recipient.pk,
            feed_id=notification.feed_id,
            frequency=notification.frequency,
            is_focus=notification.is_focus,
            is_email=notification.is_email,
            is_web=notification.is_web,
            is_ios=notification.is_ios,
            is_android=notification.is_android,
            last_notification_date=notification.last_notification_date,
        )
        reader_subscription = UserSubscription(
            user=recipient,
            feed=usersub.feed,
            user_title=usersub.user_title,
            is_trained=usersub.is_trained,
        )
        deliveries.append((reader_notification, reader_subscription))
    return deliveries
