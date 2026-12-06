"""A team site's notification setting is one for the team. A team is its owner's account (apps/team/accounts.py), so
the team's setting for a site is the owner's MUserFeedNotification for it: any teammate who sees the site changes it
there (apps/notifications/views.py), and the feed list gives every teammate who sees the site the team's setting.

When the site has new stories (apps/notifications/models.py push_feed_notifications), the owner's setting for a team
site reaches everyone who sees the site in a team folder, the owner included, each through their own devices, email
and browser and with their own checks: not seen in 90 days, their own plan, their own daily email limit, and their own
record of what they have been sent, so nobody is sent one story twice. A teammate's own setting for a site rests while
the site is a team site for them, so it never sends beside the team's, and it sends again once the site is no team
site of theirs. A setting on a site in no team folder, and every setting of an account on no team, sends as it always
has.

The team's setting for a site is a team source, which the team's notification budget counts and bounds
(apps/notifications/budget.py, send_team_story): stories an hour, pushes a day to each device, and the team's emails
a day."""

import html

import redis
from django.conf import settings
from django.contrib.auth.models import User
from kombu.exceptions import OperationalError

from apps.notifications import budget
from apps.notifications.models import MUserFeedNotification
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import site_accounts
from utils import log as logging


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
    viewer_ids = team_recipient_ids(user, feed_id)
    if not viewer_ids:
        return viewer_ids
    return list(User.objects.select_related("profile").filter(pk__in=viewer_ids).order_by("pk"))


def team_recipient_ids(user, feed_id):
    """team_recipients as user ids, read without loading anyone: None, [], or the ids of those who see the team site in
    a team folder."""
    accounts = site_accounts(user)
    if not accounts.team_id or not accounts.is_team_site(feed_id):
        return None
    if not accounts.is_owner:
        return []
    return list(accounts.site_map()["viewers"].get(int(feed_id), []))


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


def send_team_story(setting, owner, deliveries, story, classifiers, force=False):
    """Send one new story of the team's setting for a site, setting on its owner's account, to everyone deliveries
    (team_deliveries) reaches, deciding once for all of them. The story passes the setting's test once, with the
    team's classifiers. Within the source's budget for the clock hour (apps/notifications/budget.py), each recipient's
    own frequency then holds the story or sends it at once, and the story counts once against the hour if it is sent at
    once to anyone; past the budget it is held for every recipient until the hour ends
    (apps/notifications/frequency.py hold_until). With more than budget.TEAM_SEND_BATCH recipients the sending is
    spread over SendTeamNotifications sub tasks, which only send. A forced send, the staff's own resend that skips the
    claims, is never spread: it is sent here to everyone, so no broker can make it reach anyone twice. Returns whether
    the story was handed over at once to anyone (models.py send_story_now), or to sub tasks to be. A story sent here
    that reached nobody gives its slot back; one spread over sub tasks keeps it."""
    # notifications.py: frequency.py and tasks.py import this module.
    from apps.notifications import frequency
    from apps.notifications.tasks import SendTeamNotifications

    if not setting.passes_score(story, classifiers):
        return False
    team_id = site_accounts(owner).team_id
    source = budget.team_source(team_id, "site", setting.feed_id)
    hour = None
    if force:
        send_now = deliveries
    else:
        hour = budget.take_story_slot(source)
        if hour is None:
            until = budget.hour_start() + budget.HOUR_SECONDS
            for delivery, _ in deliveries:
                frequency.hold_until(delivery, story, setting.user_id, until)
            return False
        send_now = [
            (delivery, delivery_usersub)
            for delivery, delivery_usersub in deliveries
            if not frequency.holds_story(delivery, story, setting.user_id)
        ]
    if len(deliveries) > budget.TEAM_SEND_BATCH and send_now and not force:
        for start in range(0, len(send_now), budget.TEAM_SEND_BATCH):
            batch = send_now[start : start + budget.TEAM_SEND_BATCH]
            arguments = (
                setting.feed_id,
                story["story_hash"],
                setting.user_id,
                team_id,
                [delivery.user_id for delivery, _ in batch],
                force,
            )
            try:
                SendTeamNotifications.delay(*arguments)
            except OperationalError as error:
                # notifications.py: a batch the broker did not take is sent here, as its sub task would send it, and
                # the claims keep a batch that reached the broker after all from sending twice.
                logging.user(
                    owner, "~FBTeam notifications: ~FRsending a batch in place, not queued: %s" % error
                )
                deliver_team_story(*arguments)
        return True
    sent = False
    for delivery, delivery_usersub in send_now:
        sent = delivery.send_story_now(story, delivery_usersub, force=force, team_source=source) or sent
    if not sent and hour is not None:
        budget.give_back_story_slot(source, hour)
    return sent


def deliver_team_story(feed_id, story_hash, holder_id, team_id, recipient_ids, force=False):
    """A SendTeamNotifications sub task: send one story of the team's setting for a site, kept on holder_id's account,
    at once to these recipients, as send_team_story decided. It decides nothing again about the story, and each
    recipient's claims keep it to once a channel however often it runs. Who it reaches is read again when it runs: the
    holder must still hold the team's setting for the site, and each recipient must still be one of the site's readers
    on that team (team_recipient_ids); anyone else is sent nothing. Only the people of its own batch who are still
    readers are loaded, never the whole audience."""
    setting = MUserFeedNotification.objects(user_id=holder_id, feed_id=feed_id).first()
    usersub = (
        UserSubscription.objects.filter(user_id=holder_id, feed_id=feed_id).select_related("feed").first()
    )
    holder = User.objects.filter(pk=holder_id).first()
    found = MStory.objects(story_hash=story_hash).first()
    if not setting or not usersub or not holder or not found:
        return
    if site_accounts(holder).team_id != team_id:
        return
    readers = set(team_recipient_ids(holder, feed_id) or [])
    recipients = list(
        User.objects.select_related("profile")
        .filter(pk__in=sorted(readers & set(recipient_ids)))
        .order_by("pk")
    )
    story = Feed.format_stories([found])[0]
    story["story_content"] = html.unescape(story["story_content"])
    source = budget.team_source(team_id, "site", feed_id)
    for delivery, delivery_usersub in team_deliveries(setting, usersub, recipients):
        delivery.send_story_now(story, delivery_usersub, force=force, team_source=source)
