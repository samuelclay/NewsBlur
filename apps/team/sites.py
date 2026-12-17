"""The shared site limit. A team follows at most as many sites as one Premium Pro account, counted as the distinct
active sites of its owner and everyone holding a seat (apps/team/models.py TeamScope). A site someone on the team
already follows costs nothing more, muted sites cost nothing, and a teammate's sites stop counting when their seat
ends. Accounts on no team keep the limits they have on their own.

Team sites, the sites in team folders, are held on the team owner's account: each is the owner's UserSubscription,
with the owner's read state, counts, mute, title and training, and teammates hold nothing for it. A site enters or
leaves a team folder only through add_team_site, remove_team_site, move_team_site and the deletion of a folder that
holds it (apps/team/folder_edits.py delete_team_folder). No folder of the owner's own places a team site
unless the owner files it there too, so the paths that file, delete or mute the owner's subscriptions ask
owned_team_site first."""

import datetime
from collections import namedtuple

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import BooleanField, Case, Exists, OuterRef, Q, Value, When
from django.utils.translation import gettext

from apps.profile.models import Profile
from apps.reader.folders import tree_feed_ids
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed
from apps.statistics.rtrending_subscriptions import RTrendingSubscription
from apps.team.folders import FolderReach, folder_viewers, publish_reload, reload_on_commit
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamNotificationRule,
    TeamReadRow,
    TeamSiteMute,
    TeamStateMove,
    team_scope,
)
from apps.team.notify_places import has_had_rules, rule_records
from apps.team.notify_rules import rules_changed
from apps.team.read_rows import end_read_rows, settle_read_rows_on_commit
from apps.team.search_indexing import index_search_on_commit
from utils import json_functions as json
from utils.languages import localized_number
from utils.twitter_fetcher import is_x_user_address, mark_x_feed_enabled, x_access_denial_reason

# sites.py: how many sites one recount task takes (sites_left), so each task ends well inside
# CELERY_TASK_TIME_LIMIT however many sites a change ends.
RECOUNT_BATCH_SIZE = 100
# sites.py: what end_unplaced_sites did to the sites that left the last of the team's folders holding them: the feed
# ids whose owner subscription ended, for sites_left, and the records of the notification rules that went with them
# (remove_site_rules).
Unplaced = namedtuple("Unplaced", ("ended_feed_ids", "rules"))


def site_limit():
    return Profile.PRO_FEED_LIMIT


def _active_sites(member_ids):
    return UserSubscription.objects.filter(user_id__in=member_ids, active=True)


class TeamRoom:
    """The room a team has for sites, asked one site at a time in the order they would become active."""

    def __init__(self, followed, room):
        self.followed = followed
        self.room = room

    def admits(self, feed_id):
        if feed_id in self.followed:
            return True
        if self.room <= 0:
            return False
        self.room -= 1
        self.followed.add(feed_id)
        return True


class TeamSites:
    """One team's shared sites, read with the team row locked until the surrounding transaction ends, so two
    teammates adding sites at once can't both take its last room."""

    def __init__(self, team_id):
        self.team_id = team_id
        self.member_ids = list(
            TeamMember.objects.filter(team_id=team_id, status=TeamMember.STATUS_ACTIVE).values_list(
                "user_id", flat=True
            )
        )

    @classmethod
    def lock_for(cls, user):
        """For someone on an active team, inside the transaction that makes their sites active. Taken before
        any other row lock, the order every team change locks in. None for everyone else."""
        scope = team_scope(user)
        if not scope:
            return None
        Team.objects.select_for_update().get(pk=scope.team_id)
        return cls(scope.team_id)

    def room_for(self, feed_ids, without_user_id=None, without_ids=()):
        """The team's room for these sites. without_user_id leaves one teammate's own sites out of the count,
        for a choice that replaces all of them. without_ids leaves out the subscriptions with those ids, which the
        change asking is about to mute or delete (apps/reorganize/apply.py)."""
        sites = _active_sites(self.member_ids)
        if without_user_id:
            sites = sites.exclude(user_id=without_user_id)
        if without_ids:
            sites = sites.exclude(pk__in=list(without_ids))
        followed = set(sites.filter(feed_id__in=feed_ids).values_list("feed_id", flat=True))
        return TeamRoom(followed, site_limit() - sites.values("feed_id").distinct().count())

    def fitting(self, feed_ids, without_user_id=None):
        """Of these sites, in order, the ones that can be active."""
        room = self.room_for(feed_ids, without_user_id)
        return [feed_id for feed_id in dict.fromkeys(feed_ids) if room.admits(feed_id)]

    def refusal_message(self):
        team = Team.objects.select_related("owner").get(pk=self.team_id)
        return gettext(
            "%(team)s has reached the %(limit)s sites everyone on the team shares. "
            "Mute a site, or ask %(owner)s, who owns the team, to make room."
        ) % {"team": team.name, "limit": localized_number(site_limit()), "owner": team.owner.username}


def fit_sites_on_join(member, reactivate_muted):
    """A new teammate's sites, fitted into the team's room as they join (apps/team/grants.py grant_team_pro),
    under the team row lock that TeamInvite.accept and activate_team hold. Joining is never refused: the active
    sites that don't fit are muted, newest first, for the teammate to choose from in the feed chooser. An account
    that wasn't premium also gets its muted sites back, oldest first, while the team has room. The subscriptions a
    team's owner holds for the team alone come back with the team as its lapse set them aside
    (apps/team/lifecycle.py), and those the team muted stay muted, so only the owner's own sites are fitted here.
    """
    subscriptions = UserSubscription.objects.filter(user_id=member.user_id)
    if member.role == TeamMember.ROLE_OWNER:
        team_only = set(owned_team_sites(member.user_id).values_list("feed_id", flat=True))
        subscriptions = subscriptions.exclude(feed_id__in=team_only - _own_folder_feed_ids(member.user_id))
    candidates = list(subscriptions.filter(active=True).order_by("pk").values_list("feed_id", flat=True))
    if reactivate_muted:
        candidates += list(
            subscriptions.filter(active=False).order_by("pk").values_list("feed_id", flat=True)
        )
    fitting = TeamSites(member.team_id).fitting(candidates, without_user_id=member.user_id)
    subscriptions.filter(active=True).exclude(feed_id__in=fitting).update(active=False)
    subscriptions.filter(active=False, feed_id__in=fitting).update(active=True)


def owned_team_sites(user_id):
    """The TeamFeed rows of the team this account owns, whether the team is active or has lapsed, or whose state it
    holds while a hand over moves it to the new owner's account (apps/team/state_move.py). A site in any of them is
    held by the account's subscription for the team. For a list of sites, filter on feed_id__in. A lapse puts the
    owner straight back on a plan of their own (apps/team/grants.py release_team_pro), which can be below Premium Pro,
    so this asks who owns the team and never which plan they are on."""
    return TeamFeed.objects.filter(Q(team__owner_id=user_id) | Q(team__state_user_id=user_id))


def owned_team_site(user_id):
    """For a query on this account's UserSubscription rows: whether a row is held for a team, so no path that files,
    deletes, mutes or exports the account's own sites takes it: its site is in owned_team_sites, or the row is the
    account's own read state of a team site in a read receipts or personal folder (apps/team/read_rows.py). Filtering,
    excluding or annotating with it asks inside a query the caller makes anyway, so no account pays a query more for
    it, whatever its plan."""
    return Case(
        When(Exists(owned_team_sites(user_id).filter(feed_id=OuterRef("feed_id"))), then=Value(True)),
        When(
            Exists(TeamReadRow.objects.filter(user_id=user_id, feed_id=OuterRef("feed_id"))), then=Value(True)
        ),
        default=Value(False),
        output_field=BooleanField(),
    )


def personal_site_reason(feed):
    """Why a site has to stay in its follower's own folders, or None. A personal newsletter and a briefing are
    written for one account, and a private branch can carry its reader's own address (apps/rss_feeds/models.py).
    Team newsletter feeds (`newsletter:team:<team_id>:...`, apps/team/newsletters.py) belong in team folders.
    """
    if feed.is_newsletter and not (feed.feed_address or "").startswith("newsletter:team:"):
        return "newsletter"
    if feed.is_daily_briefing:
        return "daily_briefing"
    if feed.is_private_branch:
        return "private_branch"
    return None


def team_moving(team):
    """Whether a hand over is still moving this team's state to the new owner's account (apps/team/state_move.py),
    from the hand over until the move's record goes once it is done, the flip and its settling included: every phase
    of the move works on the team's sites as they were handed over, so they don't change until it is done."""
    return bool(team.state_user_id) or TeamStateMove.objects.filter(team_id=team.pk).exists()


def lock_folder_change(member):
    """Lock the team row, the first lock every team change takes, and read the acting seat again under it, so a
    seat that ended, a role that changed or a team that stopped letting its members change its folders since the
    caller looked can't change the team's folders. Call it inside the change's transaction. Returns (team, seat,
    None), or (None, None, failure reason) when the seat may no longer change them (TeamMember.can_edit_folders, asked
    of the team row read here), the team is not active, or a hand over is moving the team's state to the new owner's
    account (team_moving), which takes a few minutes and is done before the team's folders or their sites change. A
    move starts and ends its phases without the team's folders changing, so a site added during it is never taken
    for one the previous owner held for the team, and one taken out never ends halfway through being moved. A member
    then acts only on the folders they see (apps/team/folders.py FolderReach).
    """
    team = Team.objects.select_for_update().filter(pk=member.team_id).first()
    seat = (
        TeamMember.objects.select_related("user")
        .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not team or not seat or not seat.can_edit_folders(team):
        return None, None, "not_allowed"
    refusal = team_change_refusal(team)
    if refusal:
        return None, None, refusal
    return team, seat, None


def team_change_refusal(team):
    """Why no change of the team's folders can be made now, whoever asks: "team_inactive" while the team is not
    active or has no owner, "team_moving" while a hand over is moving its state (team_moving), or None. Free on a
    team row in hand but for team_moving's one query. lock_folder_change asks it of the row it locks, and what a client
    is told of whether a reorganization can be undone asks it without the lock (apps/team/reorganize.py
    standing_undo)."""
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return "team_inactive"
    if team_moving(team):
        return "team_moving"
    return None


def _locked_folder_change(member, *team_folders):
    """lock_folder_change, refused with not_found when a folder is not one of the team's, or is one a member doesn't
    see (FolderReach). A folder given as None is the team's top level folder, which the change reads under the lock
    and everyone sees."""
    team, seat, reason = lock_folder_change(member)
    if reason:
        return None, None, reason
    folder_ids = {team_folder.pk for team_folder in team_folders if team_folder}
    if TeamFolder.objects.filter(pk__in=folder_ids, team_id=team.pk).count() != len(folder_ids):
        return None, None, "not_found"
    if folder_ids and not seat.is_manager:
        reach = FolderReach(team, seat)
        if not all(reach.folder(folder_id) for folder_id in folder_ids):
            return None, None, "not_found"
    return team, seat, None


def _top_level_folder(team):
    """The team's top level folder, or None while the team has none. Of the site changes here only a site going in
    makes it (TeamFolder.root_of), so a refused change, or one that finds nothing to do, writes nothing."""
    return TeamFolder.objects.filter(team_id=team.pk, parent=None).first()


def add_team_site(member, team_folder, feed):
    """Put a site in a team folder, or in the team's top level folder when team_folder is None, as someone who may
    change the team's folders (member is the actor's TeamMember seat, TeamMember.can_edit_folders), in a folder they
    reach (_locked_folder_change). Returns a failure reason, or None once the site is in the folder. The top level
    folder is made the first time a site goes in it, once the change is allowed.

    The team's owner then follows the site, as the team: their subscription is made or unmuted, since the team is
    being asked to read it, and is filed in none of the owner's own folders and posted nowhere on their profile. A
    site anyone on the team already follows takes none of the team's shared room (TeamSites). Once the change
    commits, everyone who sees the folder is told to reload their feed list, and then what
    UserSubscription.add_subscription does for a new subscription is done once for the owner."""
    reason = personal_site_reason(feed)
    if reason:
        return reason
    # sites.py: as UserSubscription.add_subscription decides it for an Archive account, which every owner of an
    # active team is.
    allow_skip_resync = feed.active_premium_subscribers != 0
    with transaction.atomic():
        team, seat, reason = _locked_folder_change(member, team_folder)
        if reason:
            return reason
        team_folder = team_folder or _top_level_folder(team)
        if team_folder and TeamFeed.objects.filter(team_folder_id=team_folder.pk, feed=feed).exists():
            return None
        if not TeamSites(team.pk).fitting([feed.pk]):
            return "site_limit"
        is_x_feed = is_x_user_address(feed.feed_address)
        if is_x_feed:
            reason = _x_site_refusal(team, seat, feed)
            if reason:
                return reason
        team_folder = team_folder or TeamFolder.root_of(team)
        TeamFeed.objects.create(team=team, team_folder_id=team_folder.pk, feed=feed, added_by=seat.user)
        [(_, created, started)] = follow_team_sites(team, [feed])
        if is_x_feed and started:
            # sites.py: polled on the schedule from now on, as a person's own add of an X feed has it
            # (apps/reader/models.py add_subscription).
            transaction.on_commit(lambda: mark_x_feed_enabled(feed.pk))
        Team.bump_folders_version(team.pk)
        path, viewers = folder_viewers(team, team_folder.pk)
        TeamActivity.log(
            team,
            seat.user,
            "site_added",
            feed_id=feed.pk,
            feed_title=feed.feed_title,
            folder_id=team_folder.pk,
            folder_path=path,
        )
        usernames = list(viewers.values())
        transaction.on_commit(lambda: _site_added(feed, created, started, allow_skip_resync, usernames))
        index_search_on_commit(team.pk)
        # sites.py: the people who see it in a read receipts or personal folder start their own read state of it.
        settle_read_rows_on_commit(team)
    return None


def _x_site_refusal(team, seat, feed):
    """Why the person of seat can't put an X site in a team folder, an x_access_denial_reason (utils/twitter_fetcher.py)
    that apps/team/folder_edits.py folder_failure tells them, or None. A site the team follows already costs it nothing
    more. Any other is asked of the person, whose X feeds the team pays for (apps/team/x_feeds.py), under the user row
    lock a person's own add of an X feed takes after the team row (apps/reader/models.py add_subscription)."""
    if UserSubscription.objects.filter(user_id=team.owner_id, feed=feed, active=True).exists():
        return None
    User.objects.select_for_update().get(pk=seat.user_id)
    return x_access_denial_reason(seat.user, refresh_profile=True)


def follow_team_sites(team, feeds):
    """The team's owner follows these sites as the team, in the transaction that puts them in the team's folders,
    under the team row lock, once the team has room for them (TeamSites): each owner subscription is made, or
    unmuted when it was muted, with no mute end and its unread counts to work out again, and the site's TeamSiteMute
    goes. A subscription that was already active is left as it is. Returns [(feed, whether its subscription was made,
    whether it started: made or unmuted)] in the order of feeds, for set_up_team_sites once the change commits. Each
    site is asked about on its own, with the queries add_team_site makes for its one."""
    followed = []
    for feed in feeds:
        subscription, created = UserSubscription.objects.get_or_create(
            user_id=team.owner_id, feed=feed, defaults={"active": True, "needs_unread_recalc": True}
        )
        started = created or not subscription.active
        if not subscription.active:
            subscription.active = True
            subscription.mute_expires_at = None
            subscription.needs_unread_recalc = True
            subscription.save()
            # sites.py: the site is back for the team, so nobody has it muted (apps/team/site_settings.py).
            TeamSiteMute.objects.filter(team_id=team.pk, feed=feed).delete()
        followed.append((feed, created, started))
    return followed


def _site_added(feed, subscription_created, subscription_started, allow_skip_resync, usernames):
    """After the commit of a site joining a team folder: everyone who sees the folder is told to reload first, since
    the site is the team's whatever the slow work after it does. Then the rest of UserSubscription.add_subscription,
    for the owner's subscription to a new team site (set_up_team_sites). An owner who already followed the site has
    had all of it done."""
    publish_reload(usernames)
    if subscription_started:
        set_up_team_sites([(feed, subscription_created, allow_skip_resync)])


def set_up_team_sites(started, fetch_now=True):
    """After the commit of a change that started the owner's subscriptions to team sites (follow_team_sites), each of
    started (feed, whether its subscription was made, allow_skip_resync as UserSubscription.add_subscription decides
    it), in order: the rest of UserSubscription.add_subscription for each, fetched if stale, counted as trending, set
    up for premium subscribers, recounted and its archive fetched. The owner's folders and profile activity are what a
    team site skips. Telling the team to reload is the caller's, once for the whole change. Its stories are indexed for
    the searches of the teammates who see it as the team's other sites are (apps/team/search_indexing.py).

    A stale site is fetched here, as add_team_site's one site is, unless fetch_now is false, when it is put at the
    front of the fetch queue instead (Feed.schedule_feed_fetch_immediately), once it is set up and counted, so the
    schedule the setup writes doesn't push it back and the queue takes it for a site with readers. That is how a change
    that starts many is set up off the request, in a task (apps/team/tasks.py SetUpTeamSites), as a person's own apply
    leaves its new subscriptions to MaintainFeedSubscriptions (apps/reader/tasks.py)."""
    for feed, subscription_created, allow_skip_resync in started:
        stale = feed.last_update < datetime.datetime.utcnow() - datetime.timedelta(days=1)
        if stale and fetch_now:
            # sites.py: Feed.update returns no feed when the fetch leaves none it can name, so the site is read again
            # by its id, which follows a merge to the feed that took it over (Feed.get_by_id). A feed that is gone
            # has nothing left to set up.
            feed = feed.update(verbose=True) or Feed.get_by_id(feed.pk)
            if not feed:
                continue
        if subscription_created:
            RTrendingSubscription.add_subscription(feed_id=feed.pk)
        feed.setup_feed_for_premium_subscribers(allow_skip_resync=allow_skip_resync)
        feed.count_subscribers()
        if stale and not fetch_now:
            feed.schedule_feed_fetch_immediately()
        if feed.archive_count:
            feed.schedule_fetch_archive_feed()


def remove_team_site(member, team_folder, feed):
    """Take a site out of a team folder, or out of the team's top level folder when team_folder is None, as someone who
    may change the team's folders, from a folder they reach. Returns a failure reason, or None once the site is out of
    it. A team folder they don't reach that holds the site too keeps it.

    Once the site is in none of the team's folders, the owner's subscription stays as their own site if one of their
    own folders places it, and ends otherwise: left placed nowhere, cleanup would file it in the owner's top level
    folder (UserSubscriptionFolders.add_missing_feeds); and its notification rule goes (end_unplaced_sites). Everyone
    who saw the folder is told to reload."""
    with transaction.atomic():
        team, seat, reason = _locked_folder_change(member, team_folder)
        if reason:
            return reason
        team_folder = team_folder or _top_level_folder(team)
        if not team_folder:
            return "not_found"
        removed, _ = TeamFeed.objects.filter(team_folder_id=team_folder.pk, feed=feed).delete()
        if not removed:
            return "not_found"
        # sites.py: whoever no longer sees the site in a team folder keeps no read state of their own for the team.
        end_read_rows(team, feed_ids=[feed.pk])
        settle_read_rows_on_commit(team)
        unplaced = end_unplaced_sites(team, [feed.pk])
        Team.bump_folders_version(team.pk)
        path, viewers = folder_viewers(team, team_folder.pk)
        details = dict(
            feed_id=feed.pk, feed_title=feed.feed_title, folder_id=team_folder.pk, folder_path=path
        )
        if unplaced.rules:
            # sites.py: the site's notification rule went with it, out of the team's last folder holding it.
            details["rules"] = len(unplaced.rules)
        TeamActivity.log(team, seat.user, "site_removed", **details)
        usernames = list(viewers.values())
        transaction.on_commit(lambda: sites_left(unplaced.ended_feed_ids, usernames))
    return None


def move_team_site(member, from_folder, to_folder, feed):
    """Move a site from one team folder to another, as someone who may change the team's folders, between folders they
    both reach, either folder None for the team's top level folder. Returns a failure reason, or None once the site is
    in to_folder and out of from_folder.
    A site to_folder already holds is just taken out of from_folder. It stays a team site throughout, so the owner's
    subscription is left as it is. Everyone who saw either folder is told to reload."""
    with transaction.atomic():
        team, seat, reason = _locked_folder_change(member, from_folder, to_folder)
        if reason:
            return reason
        top_level = _top_level_folder(team) if None in (from_folder, to_folder) else None
        from_folder, to_folder = from_folder or top_level, to_folder or top_level
        if not from_folder or not to_folder:
            return "not_found"
        team_feed = TeamFeed.objects.filter(team_folder_id=from_folder.pk, feed=feed).first()
        if not team_feed:
            return "not_found"
        if from_folder.pk == to_folder.pk:
            return None
        if TeamFeed.objects.filter(team_folder_id=to_folder.pk, feed=feed).exists():
            team_feed.delete()
        else:
            team_feed.team_folder_id = to_folder.pk
            team_feed.save(update_fields=["team_folder"])
        Team.bump_folders_version(team.pk)
        from_path, from_viewers = folder_viewers(team, from_folder.pk)
        to_path, to_viewers = folder_viewers(team, to_folder.pk)
        TeamActivity.log(
            team,
            seat.user,
            "site_moved",
            feed_id=feed.pk,
            feed_title=feed.feed_title,
            from_folder_id=from_folder.pk,
            from_path=from_path,
            folder_id=to_folder.pk,
            folder_path=to_path,
        )
        reload_on_commit(list(from_viewers.values()) + list(to_viewers.values()))
        # sites.py: those who see the folder it went to and not the one it left see it now.
        index_search_on_commit(team.pk)
        # sites.py: and it may be read in another mode by everyone who sees either folder.
        end_read_rows(team, feed_ids=[feed.pk])
        settle_read_rows_on_commit(team)
    return None


def end_unplaced_sites(team, feed_ids):
    """These sites just left one or more of the team's folders. The owner's subscription to each that is now in none
    of the team's folders stays as their own site if one of their own folders places it, and ends otherwise: left
    placed nowhere, cleanup would file it in the owner's top level folder (UserSubscriptionFolders.add_missing_feeds).
    Each such site's own notification rule goes, whatever happens to the subscription (remove_site_rules). Call it
    under the team row lock. Returns Unplaced: the feed ids whose subscription ended, for sites_left, and the records
    of the rules that went."""
    still_team_sites = set(
        TeamFeed.objects.filter(team_id=team.pk, feed_id__in=feed_ids).values_list("feed_id", flat=True)
    )
    unplaced = set(feed_ids) - still_team_sites
    if not unplaced:
        return Unplaced([], [])
    ended_feed_ids = sorted(unplaced - _own_folder_feed_ids(team.owner_id))
    UserSubscription.objects.filter(user_id=team.owner_id, feed_id__in=ended_feed_ids).delete()
    return Unplaced(ended_feed_ids, remove_site_rules(team, sorted(unplaced)))


def remove_site_rules(team, feed_ids):
    """Decision 40: the own notification rules of these sites, which have just left the last of the team's folders
    holding them, go with their chosen teammates and every choice on them, in the change's transaction, so no rule is
    kept that nobody sees, to start sending again if the site comes back. A site that moves between team folders, or
    that another team folder still holds, keeps its rule, and a lapse, which leaves every site in its folders
    (apps/team/lifecycle.py), keeps every rule. Returns the records of the rules that went
    (apps/team/notify_places.py rule_records), for a reorganization's undo; [] with no query for a team that has never
    had a rule."""
    if not has_had_rules(team):
        return []
    rules = TeamNotificationRule.objects.filter(team_id=team.pk, feed_id__in=list(feed_ids))
    records = rule_records(rules)
    if records:
        rules.delete()
        rules_changed(team.pk)
    return records


def sites_left(ended_feed_ids, usernames):
    """After the commit of a change that took sites out of the team's folders: everyone who saw them is told to
    reload, then the sites whose owner subscription ended are recounted off the web worker, in tasks of at most
    RECOUNT_BATCH_SIZE sites each (apps/team/tasks.py RecountTeamSites), since deleting a folder can end thousands.
    """
    # sites.py: apps/team/tasks.py imports apps/team/grants.py, which imports this module.
    from apps.team.tasks import RecountTeamSites

    publish_reload(usernames)
    for start in range(0, len(ended_feed_ids), RECOUNT_BATCH_SIZE):
        RecountTeamSites.delay(feed_ids=list(ended_feed_ids[start : start + RECOUNT_BATCH_SIZE]))


def _own_folder_feed_ids(user_id):
    folders = (
        UserSubscriptionFolders.objects.filter(user_id=user_id).values_list("folders", flat=True).first()
    )
    return set(tree_feed_ids(json.decode(folders))) if folders else set()
