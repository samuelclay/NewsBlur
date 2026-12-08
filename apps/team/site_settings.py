"""What a teammate changes about a team site for the whole team. A team site is the team owner's subscription
(apps/team/accounts.py), so its mute and its name are that subscription's, and any teammate who sees the site
changes them there (apps/reader/views.py set_feed_mute, save_feed_chooser, rename_feed). Whoever may change the
team's folders (apps/team/models.py TeamMember.can_edit_folders) can also move the team's site onto another feed with
an exception fix (apps/rss_feeds/views.py). Each change saves only
the columns it changes, since teammates read and mark the same subscription at the same moment, tells everyone who
sees the site, and a mute, an unmute and a rename are written to the team's activity."""

import datetime

from django.contrib.auth.models import User
from django.db import transaction

from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from apps.team.folders import FolderReach, publish_reload, team_site_map
from apps.team.models import Team, TeamActivity, TeamFeed, TeamSiteMute
from apps.team.sites import TeamSites, lock_folder_change, personal_site_reason
from utils.twitter_fetcher import is_x_user_address, x_access_error


def _site_title(subscription):
    """The site as the team calls it."""
    return subscription.user_title or subscription.feed.feed_title


def mute_team_site(accounts, subscription, actor, mute_expires_at=None, days=None):
    """Mute a team site for everyone on the team, until mute_expires_at or for good, and keep who did it
    (TeamSiteMute). Under the team row lock, the first lock every team change takes, so a mute and an unmute made at
    the same moment end in one order, with who made the last."""
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=accounts.team_id).first()
        mute_for_team(accounts.team_id, subscription, actor, mute_expires_at)
        details = {"feed_id": subscription.feed_id, "feed_title": _site_title(subscription)}
        if days:
            details["days"] = days
        TeamActivity.log(accounts.team, actor, "site_muted", **details)
        # site_settings.py: every teammate's own read state of the site shows and counts it as the team does
        # (apps/team/read_rows.py).
        accounts.dirty_read_rows([subscription.feed_id])
    accounts.announce_state([subscription.feed_id], "reload:feeds")


def mute_for_team(team_id, subscription, actor, mute_expires_at=None):
    """The write of a team site's mute: subscription, the team owner's, made inactive until mute_expires_at or for
    good, and who muted it kept (TeamSiteMute), in a transaction that holds the team row lock. The Activity entry,
    teammates' read states and telling anyone are the caller's: mute_team_site does all three for one site, and a
    Reorganize with AI apply of the team's folders (apps/team/reorganize.py) writes one entry for its whole run.
    """
    subscription.active = False
    subscription.mute_expires_at = mute_expires_at
    subscription.save(update_fields=["active", "mute_expires_at"])
    TeamSiteMute.objects.update_or_create(
        team_id=team_id,
        feed_id=subscription.feed_id,
        defaults={"muted_by": actor, "muted_date": datetime.datetime.now()},
    )


def unmute_team_site(accounts, subscription, actor):
    """Bring a muted team site back for everyone on the team, as far as the team's shared site limit has room
    (apps/team/sites.py TeamSites), read with the team row locked. Returns the limit's message when it has none, or
    None once the site is back.

    site_settings.py: an X site comes back only while the team can pay for X feeds, asked of the actor, whose X feeds
    the team pays for (apps/team/x_feeds.py), under the user row lock a person's own unmute takes after the team row
    (apps/reader/views.py set_feed_mute). Returns what the actor is told when it can't."""
    with transaction.atomic():
        team_sites = TeamSites.lock_for(actor)
        if team_sites and not team_sites.fitting([subscription.feed_id]):
            return team_sites.refusal_message()
        if is_x_user_address(subscription.feed.feed_address):
            User.objects.select_for_update().get(pk=actor.pk)
            x_error = x_access_error(actor, refresh_profile=True)
            if x_error:
                return x_error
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
    accounts.dirty_read_rows([subscription.feed_id for subscription in subscriptions])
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


def switch_team_site(accounts, original_feed, feed, created_feed_id=None):
    """The team's site original_feed is followed as feed from now on, after an exception fix by someone who may change
    the team's folders left it on feed, or stays as it is when the fix left it on original_feed
    (apps/rss_feeds/views.py). created_feed_id is the id of the feed the fix made for its new address or link, a branch
    of the team's site, or None when it made none. Returns None once the team follows feed, or the reason the fix is
    refused with nothing of the team's moved: not_allowed when the fixer may no longer change the team's folders or
    the team no longer holds the site in a folder they reach, or what personal_site_reason (apps/team/sites.py) says of
    feed.

    feed is refused when it is a newsletter or a daily briefing, or a private branch the fix did not make: a branch
    made for another reader's subscription can carry an address of theirs. A branch the fix made from the team's site
    is the team's own. It is the one fix made only when it is the very feed the fetch left, so a made feed the fetch
    folded into another feed leaves that other feed to be judged as any other. A feed the team already holds in
    another folder is the team's already and isn't asked again: it takes original_feed's place in each folder, once
    per folder, and the owner's subscription merges into the one they keep for it, as UserSubscription.switch_feed
    merges any reader who follows both.

    The fix fetched the site over the network after the fixer's role and the site's place were read, so both are read
    again under the team row lock, which a role change and a site leaving the team take (lock_folder_change), whether
    or not the fix moved the site. In the same transaction the owner's subscription moves onto feed with its read
    state, training and folders (UserSubscription.switch_feed), and each team folder that held original_feed holds
    feed, who muted it staying named (TeamFeed.switch_feed). A merge during the fetch that folded original_feed into
    feed has moved all of that already (apps/rss_feeds/models.py merge_feeds), so nothing more moves. Everyone who saw
    the site, or saw feed in another team folder, is told to reload.
    """
    with transaction.atomic():
        team, seat, reason = lock_folder_change(accounts.seat)
        if reason:
            return reason if reason == "team_moving" else "not_allowed"
        # site_settings.py: a merge deletes the feed it folds into another, once everything on it has moved.
        if not Feed.objects.filter(pk=original_feed.pk).exists():
            return None
        held = set(
            TeamFeed.objects.filter(team_id=team.pk, feed_id__in=[original_feed.pk, feed.pk]).values_list(
                "feed_id", flat=True
            )
        )
        # site_settings.py: a member fixes a site in a team folder they see, read again under the lock as their seat
        # is (apps/team/folders.py FolderReach). The fix then moves it in every team folder that holds it, since it
        # is one site for the whole team.
        if original_feed.pk not in held or not FolderReach(team, seat).site(original_feed.pk):
            return "not_allowed"
        if feed.pk == original_feed.pk:
            return None
        # site_settings.py: the owner's row for the old feed itself, never the row a merge points to instead
        # (UserSubscriptionManager.get), which already follows feed and so is no row to move onto it.
        subscription = UserSubscription.objects.filter(
            user_id=team.owner_id, feed_id=original_feed.pk
        ).first()
        if not subscription:
            return None
        if feed.pk not in held:
            reason = personal_site_reason(feed)
            if reason == "private_branch" and feed.pk == created_feed_id:
                reason = None
            if reason:
                return reason
        # site_settings.py: who sees either feed, read before anything moves, since the move takes original_feed out
        # of its folders. A feed the team holds already is seen by its own viewers, who read the owner's subscription
        # that original_feed's read state and training merge into, whether or not the fixer sees a folder holding it.
        usernames = _viewer_usernames(team, accounts.user.username, [original_feed.pk, feed.pk])
        subscription.switch_feed(feed, original_feed)
        TeamFeed.switch_feed(feed.pk, original_feed.pk, team_id=team.pk)
    publish_reload(usernames)
    return None


def _viewer_usernames(team, username, feed_ids):
    """This username and everyone the team's site map (apps/team/folders.py team_site_map) lists as seeing any of
    these sites in a team folder, whichever of the team's folders the person asking sees."""
    site_map = team_site_map(team)
    usernames = {username}
    for feed_id in feed_ids:
        usernames.update(
            site_map["usernames"][user_id]
            for user_id in site_map["viewers"].get(feed_id, ())
            if user_id in site_map["usernames"]
        )
    return sorted(usernames)
