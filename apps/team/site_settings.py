"""What a teammate changes about a team site for the whole team. A team site is the team owner's subscription
(apps/team/accounts.py), so its mute and its name are that subscription's, and any teammate who sees the site
changes them there (apps/reader/views.py set_feed_mute, save_feed_chooser, rename_feed). The owner and managers can
also move the team's site onto another feed with an exception fix (apps/rss_feeds/views.py). Each change saves only
the columns it changes, since teammates read and mark the same subscription at the same moment, tells everyone who
sees the site, and a mute, an unmute and a rename are written to the team's activity."""

import datetime

from django.db import transaction

from apps.team.folders import publish_reload
from apps.team.models import Team, TeamActivity, TeamFeed, TeamSiteMute
from apps.team.sites import TeamSites


def _site_title(subscription):
    """The site as the team calls it."""
    return subscription.user_title or subscription.feed.feed_title


def mute_team_site(accounts, subscription, actor, mute_expires_at=None, days=None):
    """Mute a team site for everyone on the team, until mute_expires_at or for good, and keep who did it
    (TeamSiteMute). Under the team row lock, the first lock every team change takes, so a mute and an unmute made at
    the same moment end in one order, with who made the last."""
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=accounts.team_id).first()
        subscription.active = False
        subscription.mute_expires_at = mute_expires_at
        subscription.save(update_fields=["active", "mute_expires_at"])
        TeamSiteMute.objects.update_or_create(
            team_id=accounts.team_id,
            feed_id=subscription.feed_id,
            defaults={"muted_by": actor, "muted_date": datetime.datetime.now()},
        )
        details = {"feed_id": subscription.feed_id, "feed_title": _site_title(subscription)}
        if days:
            details["days"] = days
        TeamActivity.log(accounts.team, actor, "site_muted", **details)
    accounts.announce_state([subscription.feed_id], "reload:feeds")


def unmute_team_site(accounts, subscription, actor):
    """Bring a muted team site back for everyone on the team, as far as the team's shared site limit has room
    (apps/team/sites.py TeamSites), read with the team row locked. Returns the limit's message when it has none, or
    None once the site is back."""
    with transaction.atomic():
        team_sites = TeamSites.lock_for(actor)
        if team_sites and not team_sites.fitting([subscription.feed_id]):
            return team_sites.refusal_message()
        unmute_team_sites(accounts, [subscription], actor)
    accounts.announce_state([subscription.feed_id], "reload:feeds")
    return None


def unmute_team_sites(accounts, subscriptions, actor):
    """Bring these muted team sites back for the team, the team owner's subscriptions to them, inside a transaction
    that holds the team row lock and has found room for them. Who muted each is forgotten, and each unmute logged.
    Telling the team is left to the caller, once its change commits."""
    for subscription in subscriptions:
        subscription.active = True
        subscription.mute_expires_at = None
        subscription.save(update_fields=["active", "mute_expires_at"])
        TeamActivity.log(
            accounts.team,
            actor,
            "site_unmuted",
            feed_id=subscription.feed_id,
            feed_title=_site_title(subscription),
        )
    TeamSiteMute.objects.filter(
        team_id=accounts.team_id, feed_id__in=[subscription.feed_id for subscription in subscriptions]
    ).delete()
    for subscription in subscriptions:
        if subscription.feed.active_subscribers <= 0:
            subscription.feed.count_subscribers()


def rename_team_site(accounts, subscription, actor, title):
    """Give a team site the title everyone on the team sees it under."""
    old_title = _site_title(subscription)
    subscription.user_title = title
    subscription.save(update_fields=["user_title"])
    if title != old_title:
        TeamActivity.log(
            accounts.team,
            actor,
            "site_renamed",
            feed_id=subscription.feed_id,
            feed_title=old_title,
            title=title,
        )
    accounts.announce_state([subscription.feed_id], "reload:feeds")


def switch_team_site(accounts, old_feed_id, new_feed_id):
    """The team's site old_feed_id is followed as new_feed_id from now on, after an exception fix by the owner or a
    manager moved the owner's subscription to it (apps/rss_feeds/views.py). Each team folder that held the old feed
    holds the new one (TeamFeed.switch_feed, under the team row lock), who muted it stays named, and everyone who saw
    the site is told to reload."""
    usernames = accounts.state_channels([old_feed_id])
    TeamFeed.switch_feed(new_feed_id, old_feed_id, team_id=accounts.team_id)
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=accounts.team_id).first()
        mutes = TeamSiteMute.objects.filter(team_id=accounts.team_id)
        if mutes.filter(feed_id=new_feed_id).exists():
            mutes.filter(feed_id=old_feed_id).delete()
        else:
            mutes.filter(feed_id=old_feed_id).update(feed_id=new_feed_id)
    publish_reload(usernames)
