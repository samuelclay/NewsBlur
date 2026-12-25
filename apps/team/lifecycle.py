"""What a team's state does when a seat ends, when the team lapses or comes back, and when its owner deletes their
account.

A team's sites are held on one account, its owner's (apps/team/sites.py), and every teammate reads them through it
(apps/team/accounts.py). So:
- A seat that ends leaves nothing of the team on the person's account (seat_ended). No team site is held there, and
  their read receipts and their training of team sites stay the team's. Their own subscription to a site that was a
  team site of theirs rested while it was, and holds the site again with the state it kept, counted afresh. Team
  stories leave their Read stories list, and the collapsed state and view settings they kept for the team's folders
  leave their profile. What else their own account keeps under a team folder's place, such as folder training saved
  before team folders kept theirs on the owner's account, a folder icon, a dashboard river or a briefing source,
  names a folder they no longer have and does nothing, as it does for a folder of their own they deleted.
- A lapse sets the team's sites aside (team_lapsed): each subscription the owner holds for the team alone, filed in
  none of their own folders, is muted and recorded (TeamParkedSite), so it is neither fetched nor counted against
  the owner's own plan, and its read state, training, saves and settings stay as they are. A site the owner also
  files in folders of their own is theirs and stays active. Teammates lose the team's folders on their next request,
  since every request reads the seat with the team's status (apps/team/folders.py active_seat), and their own copies
  of team sites are counted afresh.
- A revival brings back what the lapse set aside (team_revived), as far as the team's shared site limit admits
  (apps/team/sites.py TeamSites), with a timed mute that hasn't run out put back. A site the team had muted before
  the lapse was never set aside, so it stays muted.
- The owner can't delete their account while anyone else holds a seat on the team (account_deletion_refusal), and
  deleting it with nobody else on the team deletes the team with it (end_team_with_owner). A teammate's seat goes
  with their account, and the time they held it ends then (end_seat_with_account).

Setting aside and bringing back can touch every one of the team's sites, so they run in a task, PARKING_BATCH_SIZE
sites at a time, each batch in a short transaction under the team row lock, from a TeamParking row the lapse or the
revival writes in its own transaction (settle_parking). Every batch reads the team's status again, so a revival that
comes while a lapse's batches run turns the rest round, and the hourly sweep restarts work whose task was lost
(finish_left_parking)."""

import datetime

import redis
from django.conf import settings
from django.db import transaction
from django.db.models import Q, Subquery
from django.utils.translation import gettext_lazy

from apps.profile.models import Profile
from apps.reader.folders import iter_tree_paths
from apps.reader.models import UserSubscription
from apps.team.folders import TeamFolderTree, _personal_tree, publish_reload, team_seats
from apps.team.models import (
    Team,
    TeamFeed,
    TeamMember,
    TeamParkedSite,
    TeamParking,
    TeamSeatStint,
)
from apps.team.notify_rules import sync_markers_on_commit
from apps.team.read_rows import (
    end_person_read_rows,
    end_team_read_rows,
    settle_read_rows_on_commit,
)
from apps.team.sites import RECOUNT_BATCH_SIZE, TeamSites, _own_folder_feed_ids
from apps.team.story_state import release_teammate
from utils import json_functions as json
from utils import log as logging

# lifecycle.py: how many sites one transaction of settle_parking sets aside or brings back under the team row lock, so
# the team's other changes wait on it a short while at a time however many sites it has.
PARKING_BATCH_SIZE = 500
# lifecycle.py: a TeamParking that no batch has moved on for this long lost its task, and the hourly sweep queues it.
PARKING_LEFT_AFTER = datetime.timedelta(minutes=10)


def team_feed_ids(team_id):
    """A subquery of the team's sites, for a query on subscriptions, so no list of up to 10,000 ids is sent."""
    return Subquery(TeamFeed.objects.filter(team_id=team_id).values("feed_id"))


def _site_of(story_hash):
    try:
        return int(story_hash.split(":")[0])
    except ValueError:
        return None


def seat_ended(member):
    """A seat ends (apps/team/models.py TeamMember.mark_removed): call it in that transaction, under the team row lock.
    The person's own subscriptions to the team's sites rested while those were team sites of theirs, and hold the
    sites again from the next request, counted afresh with the state they kept. A hand over's move of the team records
    it when the person is its previous owner (apps/team/state_move.py previous_owner_left). Once the end commits, a task
    takes the team's stories off their Read stories list and the team's folders off their profile
    (clear_team_from_account)."""
    # lifecycle.py: apps/team/tasks.py imports apps/team/grants.py, which imports this module.
    from apps.team.state_move import previous_owner_left
    from apps.team.tasks import ClearTeamFromAccount

    # lifecycle.py: their own read states of team sites in read receipts and personal folders were the team's to keep,
    # and end with the seat, but for a subscription their own folders place (apps/team/read_rows.py).
    end_person_read_rows(member.team_id, member.user_id)
    UserSubscription.objects.filter(user_id=member.user_id, feed_id__in=team_feed_ids(member.team_id)).update(
        needs_unread_recalc=True
    )
    previous_owner_left(member.team_id, member.user_id)
    from apps.team.schedules import cleanup_departed_member_schedules
    from apps.team.time_off import cleanup_departed_member_time_off

    cleanup_departed_member_time_off(member.team_id, member.user_id)
    cleanup_departed_member_schedules(member.team_id, member.user_id)
    team_id, user_id = member.team_id, member.user_id
    root_title = member.folder_title or member.team.name
    transaction.on_commit(
        lambda: ClearTeamFromAccount.delay(team_id=team_id, user_id=user_id, root_title=root_title)
    )


def clear_team_from_account(team_id, user_id, root_title):
    """What a person's own account kept of a team whose seat they no longer hold, cleared once the seat's end has
    committed (ClearTeamFromAccount): the team's stories leave their Read stories list, unless they read the story on
    their own account as well, and the names of the team's folders, under root_title, the title the team's top level
    folder had in their feed list, leave their collapsed folders and view settings, wherever no folder of their own
    has that name. The stories they claimed for the team are free again, and those assigned to them nobody's
    (apps/team/story_state.py release_teammate). Nothing is cleared for someone who holds a seat on the team again.
    Returns how many stories and settings went."""
    if TeamMember.objects.filter(team_id=team_id, user_id=user_id, status=TeamMember.STATUS_ACTIVE).exists():
        return 0, 0
    team = Team.objects.filter(pk=team_id).first()
    if not team:
        return 0, 0
    release_teammate(team_id, user_id)
    from apps.team.models import TeamNoticeChoice
    from apps.team.presence import clear_presence

    TeamNoticeChoice.objects.filter(team_id=team_id, user_id=user_id).delete()
    clear_presence(team_id, user_id)
    sites = set(TeamFeed.objects.filter(team_id=team_id).values_list("feed_id", flat=True))
    stories = _clear_team_reads(user_id, sites)
    settings_cleared = _clear_team_folder_settings(team, user_id, root_title)
    if stories or settings_cleared:
        logging.info(
            " ---> Cleared %s team stories and %s team folder settings from %s's account for team %s"
            % (stories, settings_cleared, user_id, team_id)
        )
    return stories, settings_cleared


def _clear_team_reads(user_id, sites):
    """Take the stories of these team sites off the person's Read stories list (lRS, at most about 1,000 entries,
    apps/reader/models.py RUserStory.mark_read), but for those their own account has read too: a read of a team site
    is kept on the account holding it, so a story the person's own read set lacks was read for the team."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    key = "lRS:%s" % user_id
    team_stories = list(dict.fromkeys(h for h in r.lrange(key, 0, -1) if _site_of(h) in sites))
    if not team_stories:
        return 0
    pipeline = r.pipeline()
    for story_hash in team_stories:
        pipeline.sismember("RS:%s" % user_id, story_hash)
    read_on_own_account = pipeline.execute()
    leaving = [story_hash for story_hash, own in zip(team_stories, read_on_own_account) if not own]
    if leaving:
        pipeline = r.pipeline()
        for story_hash in leaving:
            pipeline.lrem(key, 0, story_hash)
        pipeline.execute()
    return len(leaving)


def _clear_team_folder_settings(team, user_id, root_title):
    """Take the team's folders off the person's collapsed folders and view settings (Profile.collapsed_folders,
    Profile.view_settings), each named by its title or its flat path under root_title, as the web and the apps name
    folders (apps/reader/folders.py move_folder_path). A name one of their own folders has too is theirs, and stays.
    """
    tree = TeamFolderTree(team)
    team_names = set()
    for folder_id in tree.walk():
        path = [root_title] + tree.path(folder_id)
        team_names.update((" - ".join(path), path[-1]))
    own_names = set()
    for path in iter_tree_paths(_personal_tree(user_id)):
        own_names.update((" - ".join(path), path[-1]))
    leaving = team_names - own_names
    profile = Profile.objects.filter(user_id=user_id).only("collapsed_folders", "view_settings").first()
    if not profile or not leaving:
        return 0

    collapsed = json.decode(profile.collapsed_folders or "[]")
    kept_collapsed = [name for name in collapsed if name not in leaving]
    view_settings = json.decode(profile.view_settings or "{}")
    kept_settings = {
        key: setting for key, setting in view_settings.items() if _river_name(key) not in leaving
    }
    changed = {}
    if kept_collapsed != collapsed:
        changed["collapsed_folders"] = json.encode(kept_collapsed)
    if kept_settings != view_settings:
        changed["view_settings"] = json.encode(kept_settings)
    if changed:
        # lifecycle.py: only these columns, so a profile loaded before a payment or a seat change writes nothing back.
        Profile.objects.filter(pk=profile.pk).update(**changed)
    return len(collapsed) - len(kept_collapsed) + len(view_settings) - len(kept_settings)


def _river_name(view_key):
    """The folder a view setting's key names: "river:<folder>", or a search of one, "search:river:<folder>:<query>",
    or None for a site's or anything else's."""
    if not isinstance(view_key, str):
        return None
    if view_key.startswith("search:"):
        view_key = view_key[len("search:") :].rpartition(":")[0]
    if not view_key.startswith("river:"):
        return None
    return view_key[len("river:") :]


def team_lapsed(team, member_ids):
    """The team, under its row lock, has just gone inactive (apps/team/grants.py deactivate_team), with member_ids
    holding seats. Their own subscriptions to the team's sites hold those sites again from their next request, counted
    afresh. The sites held for the team are set aside once the lapse commits (settle_parking), and a hand over's move
    of the team carries nothing more of the sites its previous owner keeps (apps/team/state_move.py)."""
    # lifecycle.py: apps/team/state_move.py imports this module's imports.
    from apps.team.state_move import previous_owner_left

    previous_owner_left(team.pk)
    # lifecycle.py: everyone's own read states of team sites in read receipts and personal folders end with the team,
    # and start again from the team's when it comes back (apps/team/read_rows.py).
    end_team_read_rows(team.pk)
    teammate_ids = [user_id for user_id in member_ids if user_id != team.state_holder_id]
    if teammate_ids:
        UserSubscription.objects.filter(user_id__in=teammate_ids, feed_id__in=team_feed_ids(team.pk)).update(
            needs_unread_recalc=True
        )
    _settle_parking_on_commit(team)


def team_revived(team):
    """The team, under its row lock, is active again (apps/team/grants.py activate_team). What its lapse set aside
    comes back once the revival commits (settle_parking), and so do the teammates' own read states of team sites in
    read receipts and personal folders, each started from the team's again (apps/team/read_rows.py)."""
    _settle_parking_on_commit(team)
    settle_read_rows_on_commit(team)


def _settle_parking_on_commit(team):
    # lifecycle.py: apps/team/tasks.py imports apps/team/grants.py, which imports this module.
    from apps.team.tasks import SettleTeamParking

    now = datetime.datetime.now()
    TeamParking.objects.update_or_create(team_id=team.pk, defaults={"progress_date": now})
    team_id = team.pk
    transaction.on_commit(lambda: SettleTeamParking.delay(team_id=team_id))


def settle_parking(team_id):
    """Set aside a lapsed team's sites, or bring back a revived team's, PARKING_BATCH_SIZE at a time, until its
    TeamParking is done and deleted. Each batch reads the team's status again under the team row lock and goes the
    way it says, so it can run again after a failure at any batch, and two runs at once each do half the batches.
    After each batch the sites it changed are recounted off the worker (apps/team/tasks.py RecountTeamSites), and once
    a revival is done everyone with a seat is told to reload. Returns how many batches ran."""
    batches = 0
    while True:
        with transaction.atomic():
            team = Team.objects.select_for_update().filter(pk=team_id).first()
            parking = TeamParking.objects.filter(team_id=team_id).first()
            if not team or not parking:
                return batches
            if team.status == Team.STATUS_ACTIVE:
                changed, done = _bring_back_batch(team)
            else:
                changed, done = _set_aside_batch(team)
            if done:
                parking.delete()
                if team.status == Team.STATUS_ACTIVE:
                    usernames = [username for _, username, _ in team_seats(team)]
                    transaction.on_commit(lambda usernames=usernames: publish_reload(usernames))
            else:
                TeamParking.objects.filter(pk=parking.pk).update(progress_date=datetime.datetime.now())
            transaction.on_commit(lambda changed=changed: _recount(changed))
        batches += 1
        if done:
            return batches


def _recount(feed_ids):
    from apps.team.tasks import RecountTeamSites

    for start in range(0, len(feed_ids), RECOUNT_BATCH_SIZE):
        RecountTeamSites.delay(feed_ids=list(feed_ids[start : start + RECOUNT_BATCH_SIZE]))


def _set_aside_batch(team):
    """One batch of a lapsed team's sites set aside: the subscriptions its owner holds for the team alone, active or
    muted for a time, made muted for good and recorded with the timed mute they had. While a hand over moves the
    team's state, the previous owner's account holds them, and its subscriptions are set aside, which the move then
    carries to the new owner's with their records (apps/team/state_move.py). Returns (the feed ids set aside, whether
    none are left)."""
    holder_id = team.state_holder_id
    if not holder_id:
        return [], True
    rows = list(
        UserSubscription.objects.filter(user_id=holder_id, feed_id__in=team_feed_ids(team.pk))
        .filter(Q(active=True) | Q(mute_expires_at__isnull=False))
        .exclude(feed_id__in=_own_folder_feed_ids(holder_id))
        .exclude(feed_id__in=Subquery(TeamParkedSite.objects.filter(team_id=team.pk).values("feed_id")))
        .order_by("feed_id")
        .values_list("feed_id", "mute_expires_at")[:PARKING_BATCH_SIZE]
    )
    if not rows:
        return [], True
    feed_ids = [feed_id for feed_id, _ in rows]
    TeamParkedSite.objects.bulk_create(
        [
            TeamParkedSite(
                team_id=team.pk, user_id=holder_id, feed_id=feed_id, mute_expires_at=mute_expires_at
            )
            for feed_id, mute_expires_at in rows
        ],
        ignore_conflicts=True,
    )
    UserSubscription.objects.filter(user_id=holder_id, feed_id__in=feed_ids).update(
        active=False, mute_expires_at=None
    )
    return feed_ids, len(rows) < PARKING_BATCH_SIZE


def _bring_back_batch(team):
    """One batch of what a revived team's lapse set aside brought back, oldest first: a site with a timed mute that
    hasn't run out is muted again until then, and every other is active again while the team's shared site limit has
    room, staying muted for the team otherwise. Each record goes once it is read. Returns (the feed ids made active,
    whether none are left)."""
    records = list(TeamParkedSite.objects.filter(team_id=team.pk).order_by("pk")[:PARKING_BATCH_SIZE])
    if not records:
        return [], True
    now = datetime.datetime.now()
    waiting = []
    for record in records:
        if record.mute_expires_at and record.mute_expires_at > now:
            UserSubscription.objects.filter(user_id=record.user_id, feed_id=record.feed_id).update(
                active=False, mute_expires_at=record.mute_expires_at
            )
        else:
            waiting.append(record)
    activated = []
    for user_id in {record.user_id for record in waiting}:
        feed_ids = [record.feed_id for record in waiting if record.user_id == user_id]
        fitting = TeamSites(team.pk).fitting(feed_ids)
        UserSubscription.objects.filter(user_id=user_id, feed_id__in=fitting).update(active=True)
        activated.extend(fitting)
    TeamParkedSite.objects.filter(pk__in=[record.pk for record in records]).delete()
    return activated, len(records) < PARKING_BATCH_SIZE


def finish_left_parking(now=None):
    """Queue the settling of every team whose TeamParking no batch has moved on for PARKING_LEFT_AFTER: its task was
    lost between the commit and the queue, or ran out of retries (apps/team/tasks.py SettleTeamParking)."""
    from apps.team.tasks import SettleTeamParking

    cutoff = (now or datetime.datetime.now()) - PARKING_LEFT_AFTER
    for team_id in list(
        TeamParking.objects.filter(progress_date__lt=cutoff)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        SettleTeamParking.delay(team_id=team_id)


# lifecycle.py: what someone is told when their account can't be deleted (account_deletion_refusal).
DELETION_REFUSALS = {
    "owns_team_with_teammates": gettext_lazy(
        "You own a team that other people are on. Hand the team to one of them, or remove everyone else from it, "
        "before you delete your account."
    ),
    "team_moving": gettext_lazy(
        "Your team is moving to its new owner's account, which takes a few minutes. Try again once it's done."
    ),
    "account_kept": gettext_lazy("Your account was not deleted. Please try again in a moment."),
}


def account_deletion_refusal(user):
    """Why this account can't be deleted now, as {"code": -1, "reason", "message"}, or None. The owner of a team that
    anyone else holds a seat on, active or lapsed, can't delete their account, since the team's sites, read state,
    training and saved stories are kept on it (apps/team/sites.py), and nor can either owner while a hand over moves
    that state from one account to the other (apps/team/state_move.py). Every way of deleting an account asks first
    (apps/profile/models.py Profile.delete_user)."""
    # lifecycle.py: apps/team/state_move.py imports apps.analyzer, which loads after the apps that import this module
    # (apps/profile/views.py, apps/api/social_auth.py).
    from apps.team.state_move import moving_team_refusal

    reason = moving_team_refusal(user)
    if reason:
        return _deletion_refusal(reason)
    team = Team.objects.filter(owner=user).first()
    if not team:
        return None
    others = TeamMember.objects.filter(team=team, status=TeamMember.STATUS_ACTIVE).exclude(user=user)
    if others.exists():
        return _deletion_refusal("owns_team_with_teammates")
    return None


def kept_account_refusal(user):
    """Why an account that Profile.delete_user just kept (it answered False) was kept, as account_deletion_refusal
    answers it, for a way of deleting an account that asked first and found nothing in the way: a teammate joined or a
    hand over began in between. When nothing is in the way any more either, the refusal says the account was not
    deleted and to try again (reason "account_kept")."""
    return account_deletion_refusal(user) or _deletion_refusal("account_kept")


def _deletion_refusal(reason):
    return {"code": -1, "reason": reason, "message": str(DELETION_REFUSALS[reason])}


def end_team_with_owner(user):
    """The owner of a team nobody else holds a seat on is deleting their account (apps/profile/models.py
    Profile.delete_user): the team goes with it, read again under its row lock so a join that committed since keeps
    the account, returning the refusal then. Its folders, seats, invites and join link, activity, settings and undo
    records are deleted with the team row, and once that commits so is what Redis keeps for it, the last read of each
    site (apps/team/reads.py), and the marker rows of its notification rules (apps/team/notify_rules.py), and a task
    deletes every story's state the team kept and every comment of the team (apps/team/story_state.py,
    apps/team/story_comments.py). An invite or join link anyone kept then
    answers that it isn't valid, as an unknown one does (apps/team/views.py invite_preview). Returns None once nothing
    of a team is left."""
    # lifecycle.py: apps/team/tasks.py imports apps/team/grants.py, which imports this module.
    from apps.team.tasks import DeleteTeamStoryState

    with transaction.atomic():
        team = Team.objects.select_for_update().filter(owner=user).first()
        if not team:
            return None
        refusal = account_deletion_refusal(user)
        if refusal:
            return refusal
        team_id = team.pk
        had_rules = team.notifications_version is not None
        logging.user(user, "~FRDeleting team %s with its owner's account" % team_id)
        team.delete()
        transaction.on_commit(lambda: _delete_team_keys(team_id))
        transaction.on_commit(lambda: DeleteTeamStoryState.delay(team_id=team_id))
        # lifecycle.py: its rules go with the team row, and once that commits so do its markers, which a sync of a team
        # that is gone removes (apps/team/notify_rules.py).
        if had_rules:
            sync_markers_on_commit(team_id)
    return None


def end_seat_with_account(user):
    """A teammate is deleting their account (apps/profile/models.py Profile.delete_user), and their seat goes with it,
    deleted with the account rather than ended (TeamMember.mark_removed), which would email and settle an account that
    is going. The time they held it ends now (TeamSeatStint), so a span bills them for the part of the month they held
    a seat and no more, and what they read stays (TeamMonthlyReader keeps a plain user id). Call it in the transaction
    that deletes the account. The teams are those they hold a seat on, a lapsed one too, which has no open stint, and
    each is locked before any stint is closed, as every change to who holds a seat is made: a revival waits for the
    deletion to commit and then finds no seat to open a stint for, or committed first and its stint is closed here.
    Once the deletion commits, a task frees the stories they claimed for each team and clears those assigned to them,
    as leaving does (apps/team/story_state.py release_teammate), and removes their comments
    (apps/team/story_comments.py remove_comments_of), on each team they hold a seat on and each they held one on
    before, whose threads keep their comments after they left.
    """
    # lifecycle.py: apps/team/tasks.py imports apps/team/grants.py, which imports this module.
    from apps.team.tasks import ReleaseTeamStoryState

    seats = list(TeamMember.objects.filter(user=user).values_list("team_id", "status"))
    team_ids = sorted({team_id for team_id, status in seats if status == TeamMember.STATUS_ACTIVE})
    for team_id in team_ids:
        Team.objects.select_for_update().filter(pk=team_id).first()
    for team_id in team_ids:
        TeamSeatStint.close_seats(team_id, user_id=user.pk)
    user_id = user.pk
    for team_id in sorted({team_id for team_id, _ in seats}):
        transaction.on_commit(
            lambda team_id=team_id: ReleaseTeamStoryState.delay(team_id=team_id, user_id=user_id)
        )


def _delete_team_keys(team_id):
    # lifecycle.py: apps/team/reads.py imports apps.reader, which imports this app's models.
    from apps.team.handoffs import handoffs_key
    from apps.team.presence import presence_key
    from apps.team.reads import last_reads_key, reader_reads_key

    redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).delete(
        last_reads_key(team_id), reader_reads_key(team_id), presence_key(team_id), handoffs_key(team_id)
    )
