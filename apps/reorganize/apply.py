"""Apply a reviewed reorganization proposal to a user's account, and undo it.

apply_proposal() claims the proposal, then runs apps/reorganize/plan.py with its stored decisions
against the stored tree and the user's locks as they are at that moment, saves the new tree,
carries folder settings with apps/reorganize/state.py, mutes or unsubscribes the sites the plan
names, subscribes the user to the suggested sites it adds, by the rules add_feed_ids() in
apps/reader/subscription_batch.py follows and up to the plan's site limit, and gives the folders it
names their icons (apps/reorganize/icons.py), never over an icon a folder shows. Only the suggested
sites the reader's level offers take part (MReorganizeProposal.in_play() in
apps/reorganize/models.py). undo_proposal() unsubscribes from the sites the apply added, takes away
the icons it gave that are still as it gave them, puts the tree and those settings back and unmutes
what the apply muted. Sites the apply unsubscribed from stay unsubscribed. Both mark for recounting
the subscriptions whose sites changed folders.

Neither touches the person's team (apps/reorganize/teams.py): no team folder is in the stored tree,
the team sites the person files in folders of their own stay where they are, and someone on an active
team adds and unmutes sites only as far as the room their team shares allows, as add_feed_ids() does.

Both hold the user's UserSubscriptionFolders row lock for the whole change. The proposal and most
folder settings live in MongoDB, outside the Postgres transaction, so the undo snapshot is saved
with the claim, and the folder settings MongoDB will move are added to it before any moves. If the
apply fails once it starts changing the account, it moves them back as far as it can before
raising, and leaves the proposal "applying", which undo_proposal() rolls back like an applied one.
An undo that fails moves the folder settings it put back forward again, as far as it can, and
leaves the proposal as it was, so the undo can be tried again.

Each returns {"code": ...}. A refusal changes nothing and returns one of the codes below. Only a
fault raises. A fault before the account starts changing, such as a PlanError from plan.py or a
backup email that could not be sent, makes the proposal ready again.
"""

import datetime

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import DatabaseError, transaction
from django.db.models import Case, Count, IntegerField, Value, When
from django.utils.translation import gettext_lazy
from kombu.exceptions import OperationalError
from mongoengine.errors import OperationError
from pymongo.errors import DuplicateKeyError, PyMongoError

from apps.reader.models import (
    MFolderAutoMarkRead,
    MFolderIcon,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.reader.subscription_batch import (
    BANNED_URLS,
    TWITTER_ADDRESS,
    _access_error,
    at_site_limit,
    public_catalog_ids,
    subscribe,
)
from apps.reader.tasks import MaintainFeedSubscriptions
from apps.reorganize import icons
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    FAILED,
    READY,
    UNDONE,
    WORKING,
    MReorganizeLocks,
    MReorganizeProposal,
)
from apps.reorganize.plan import (
    ALREADY_SUBSCRIBED,
    SITE_LIMIT,
    UNAVAILABLE,
    FolderTree,
    apply_plan,
    restore_folders,
    team_names,
)
from apps.reorganize.state import (
    PATH_SEPARATOR,
    mongo_records,
    plan_folder_state,
    revert_folder_state,
    write_folder_state,
)
from apps.reorganize.teams import restorable_sites, with_team
from apps.rss_feeds.models import DuplicateFeed, Feed
from apps.team.sites import TeamSites, owned_team_site
from utils import json_functions as json
from utils import log as logging

UNDO_DAYS = 30
# What the undo snapshot keeps of each icon an apply gave a folder (_icons_to_add).
ICON_FIELDS = ("folder_title", "icon_data", "icon_color", "icon_set")
# A site this apply or undo unsubscribed a user from gets its total of subscriptions written at once
# when its stored count is this or fewer. These are the sites whose count could decide whether they
# can be added by id (_access_error in apps/reader/subscription_batch.py refuses one with a single
# reader outside the public catalogue), and counting so few subscription rows is cheap.
COUNT_AT_ONCE_MAX_SUBSCRIBERS = 100

# The backup email's reason, the one move_feeds_by_folder_to_folder in apps/reader/views.py gives.
BACKUP_REASON = gettext_lazy(
    "You have moved a number of feeds at once, so here's a backup of all of your subscriptions just in case."
)

# Outcomes. Every code but APPLIED_CODE and UNDONE_CODE is a refusal.
APPLIED_CODE = "applied"
UNDONE_CODE = "undone"
NOT_FOUND = "not_found"  # the proposal belongs to another user
ARCHIVE_REQUIRED = "archive_required"  # applying needs Premium Archive or Premium Pro
NOT_READY = "not_ready"  # the proposal is still being made, or could not be made
ALREADY_APPLIED = "already_applied"  # the proposal was applied before, and maybe undone since
NOT_APPLIED = "not_applied"  # there is nothing to undo
EXPIRED = "expired"  # the apply started more than UNDO_DAYS ago
SUPERSEDED = "superseded"  # a later proposal has been applied since
# apply.py: a team's proposal (apps/reorganize/team_proposals.py). This apply and undo change only the asker's own
# stored tree and subscriptions, so they refuse one before reading or locking anything, and the run that would make
# one fails with it too (apps/reorganize/tasks.py). apply_proposal() hands one asked for through the asker's seat on
# its team to the team's apply instead (apps/team/reorganize.py), and undo_proposal() to the team's undo.
TEAM_PROPOSAL = "team_proposal"


def apply_proposal(user, proposal_doc, seat=None, decisions_version=None):
    """Apply `proposal_doc` with its stored decisions. Returns {"code", "result", "folders"}.

    A team's proposal is applied to the team's folders instead (apps/team/reorganize.py apply_team_proposal), through
    `seat`, the user's seat on its team as their request read it (apps/reorganize/team_proposals.py seat_for), with
    the `decisions_version` the request sent. Without a seat it is refused TEAM_PROPOSAL."""
    if proposal_doc.team_id is not None and seat is not None:
        # apply.py: imported here, since apps/team/reorganize.py imports this module.
        from apps.team.reorganize import apply_team_proposal

        return apply_team_proposal(seat, proposal_doc, decisions_version)
    refusal = _apply_refusal(user, proposal_doc)
    if refusal:
        return {"code": refusal}

    with transaction.atomic():
        # apply.py: for someone on an active team, the team's row comes first, as every change to the sites the team
        # shares takes it (apps/team/sites.py TeamSites.lock_for), and add_feed_ids() takes it too.
        team_sites = TeamSites.lock_for(user)
        # The user's row before the folder row, the order add_feed_ids() in
        # apps/reader/subscription_batch.py takes them in. Subscribing to an added site needs the
        # user's row, so taking the folder row first could leave an apply and an add of sites by
        # the same user each waiting on the other.
        User.objects.select_for_update().get(pk=user.pk)
        user_folders = UserSubscriptionFolders.objects.select_for_update().get(user=user)
        stored_before = user_folders.folders
        if not _start_apply(proposal_doc, stored_before):
            return {"code": ALREADY_APPLIED}
        try:
            # The decisions are read once the proposal is claimed. One saved before the claim is
            # stored by now, and MReorganizeProposal.change_decisions() in apps/reorganize/models.py
            # refuses one after it.
            proposal_doc.reload()
            folders_before = json.decode(stored_before) or []
            # apply.py: with what the apply leaves alone of the person's team as it is now, a folder that became a
            # team folder since the proposal was made included (apps/reorganize/teams.py).
            locks = with_team(user, MReorganizeLocks.for_user(user.pk), folders_before)
            # Only the suggested sites the reader's level offers are applied, or counted against the
            # plan's site limit.
            proposal = proposal_doc.in_play()
            plan = apply_plan(folders_before, proposal, proposal_doc.decisions, locks)
            refused = _refused_adds(user, plan, team_sites)
            if refused:
                # Adds come after every other change in the plan, so leaving some out changes
                # nothing else it does, only which new folders end up empty.
                plan = apply_plan(folders_before, proposal, proposal_doc.decisions, locks, refused=refused)

            carried = plan_folder_state(
                user, plan.path_changes, folders_before, plan.folders, team_names(locks)
            )
            # A MongoDB write outlasts a Postgres rollback, so the moves are recorded before any is made.
            _record_undo(proposal_doc, carried=mongo_records(carried))

            # The web's bulk moves and deletes in apps/reader/views.py send the same backup first.
            user.profile.send_opml_export_email(reason=BACKUP_REASON)
        except Exception:
            # Nothing has changed yet that a Postgres rollback leaves behind, so the proposal can be
            # applied again.
            _release(proposal_doc)
            raise

        added_icons = []
        try:
            # A savepoint, so that after a failure the transaction can still run the queries
            # that put MongoDB back.
            with transaction.atomic():
                user_folders.folders = json.encode(plan.folders)
                user_folders.save(update_fields=["folders"])
                settings_before = _folder_settings(user)
                written = write_folder_state(user, carried)
                # After the folder settings have moved, so an icon a folder carries through a rename
                # counts as its own. Unlike the folder settings, each is recorded only once it is
                # saved (_add_icons), so neither undo nor _put_back() can take away an icon the
                # reader saved, even one exactly like it, though one saved just as the process ends
                # may stay after an undo.
                _record_undo(proposal_doc, icons=[])
                _add_icons(user, _icons_to_add(user, proposal, plan, locks), added_icons, proposal_doc)
                _recount_sites_whose_cutoff_changed(user, folders_before, plan.folders, settings_before)
                muted_feed_ids = _mute(user, plan.mute_feed_ids)
                unsubscribed_feed_ids = _unsubscribe(user, plan.unsubscribe_feed_ids, plan.team_sites)
                _recount_subscribers_on_commit(user, unsubscribed_feed_ids)
                added_subscription_ids = _subscribe(user, plan.added)
            # The profile's moves, the mutes and the new subscriptions are kept in Postgres, so they
            # are recorded once they hold. Only what was written is recorded, so undo never sets back
            # an entry the user changed before the apply reached it.
            _record_undo(
                proposal_doc,
                carried=written,
                icons=added_icons,
                muted_feed_ids=muted_feed_ids,
                added_subscription_ids=added_subscription_ids,
            )
        except Exception:
            # Whatever failed, Postgres rolls back, and only MongoDB keeps what moved.
            _put_back(user, carried, added_icons, proposal_doc)
            raise
        _reload_feeds_on_commit(user)

    result = {
        "moved": len(plan.moved),
        "copied": len(plan.copied),
        "folders_created": len(plan.created),
        "folders_changed": len(plan.path_changes),
        "folders_merged": len(plan.merged),
        "folders_removed": len(plan.removed),
        "muted": len(muted_feed_ids),
        "unsubscribed": len(unsubscribed_feed_ids),
        "added": len(added_subscription_ids),
        "skipped": plan.skipped,
        # The suggested sites the reader's level offered, and those of them the reader turned down,
        # which /monitor/reorganize counts as what was suggested.
        "suggested": len(proposal.get("adds") or []),
        "suggested_rejected": _turned_down(proposal, proposal_doc.decisions),
        # The moves made into a folder the reader chose instead of the proposal's, which "moved" and
        # "copied" also count.
        "redirected": plan.redirected,
        "icons": len(added_icons),
    }
    _finish(proposal_doc, [APPLYING], set__status=APPLIED, set__result=result)
    return {"code": APPLIED_CODE, "result": result, "folders": plan.folders}


def _turned_down(proposal, decisions):
    """How many of `proposal`'s adds the reader turned down in `decisions`."""
    rejected = (decisions or {}).get("adds") or {}
    return sum(1 for entry in proposal.get("adds") or [] if rejected.get(entry.get("id")) is False)


def undo_proposal(user, proposal_doc, seat=None):
    """Unsubscribe from the sites `proposal_doc` added, and put back the tree and folder settings it
    changed. Returns {"code", "folders"}.

    A team's proposal is undone by the team's undo of its record instead (apps/team/reorganize.py undo_team_proposal),
    through `seat`, the user's seat on its team as their request read it (apps/reorganize/team_proposals.py seat_for),
    which also answers "outcome". Without a seat it is refused TEAM_PROPOSAL."""
    if proposal_doc.team_id is not None and seat is not None:
        # apply.py: imported here, since apps/team/reorganize.py imports this module.
        from apps.team.reorganize import undo_team_proposal

        return undo_team_proposal(user, seat, proposal_doc)
    refusal = undo_refusal(user, proposal_doc)
    if refusal:
        return {"code": refusal}

    with transaction.atomic():
        # apply.py: the team's row first for someone on an active team, as in apply_proposal(), since unmuting makes
        # sites active again in the room the team shares.
        team_sites = TeamSites.lock_for(user)
        user_folders = UserSubscriptionFolders.objects.select_for_update().get(user=user)
        # Checked again under the lock, which an apply of a later proposal also holds.
        proposal_doc.reload()
        refusal = undo_refusal(user, proposal_doc)
        if refusal:
            return {"code": refusal}

        folders_before = json.decode(user_folders.folders) or []
        carried = proposal_doc.undo.get("carried")
        reverted, removed_icons = [], []
        try:
            # A savepoint, as in apply_proposal(), so that after a failure the transaction can still
            # run the queries that move MongoDB forward again, and the sites unsubscribed from here
            # are subscribed again.
            with transaction.atomic():
                # The subscriptions the apply made go first, so restore_folders() does not keep
                # their sites at the top level as sites subscribed to since. One the user has moved,
                # muted or renamed since was still made by the change being undone, so it goes too,
                # with the name the user gave it. One the user deleted and made again since is a
                # subscription of their own, and stays.
                unsubscribed = _unsubscribe_added(user, proposal_doc.undo.get("added_subscription_ids") or [])
                _recount_subscribers_on_commit(user, unsubscribed)
                # apply.py: the person's own sites, and the team sites they still file in folders of their own
                # (apps/reorganize/teams.py restorable_sites).
                subscribed_feed_ids = restorable_sites(
                    user, folders_before, with_team(user, {}, folders_before)
                )
                folders = restore_folders(
                    json.decode(proposal_doc.undo["folders"]) or [],
                    folders_before,
                    subscribed_feed_ids,
                )
                user_folders.folders = json.encode(folders)
                user_folders.save(update_fields=["folders"])
                settings_before = _folder_settings(user)
                # The icons go first: each is saved under a folder's name after the reorganization,
                # which a folder setting moving back may need.
                _remove_added_icons(user, proposal_doc.undo.get("icons") or [], removed_icons)
                revert_folder_state(user, carried, reverted)
                _recount_sites_whose_cutoff_changed(user, folders_before, folders, settings_before)
                _unmute(user, proposal_doc.undo.get("muted_feed_ids", []), team_sites)
        except Exception:
            # Postgres rolls back to the reorganized tree, so the folder settings MongoDB put back
            # follow it again, with the icons taken away, and the proposal stays applied for the undo
            # to be tried again.
            _move_forward(user, reverted, removed_icons)
            raise
        _reload_feeds_on_commit(user)

    _finish(proposal_doc, [APPLYING, APPLIED], set__status=UNDONE, set__undone_date=datetime.datetime.now())
    return {"code": UNDONE_CODE, "folders": folders}


def _apply_refusal(user, proposal_doc):
    if proposal_doc.team_id is not None:
        return TEAM_PROPOSAL
    if proposal_doc.user_id != user.pk:
        return NOT_FOUND
    if not (user.profile.is_archive or user.profile.is_pro):
        return ARCHIVE_REQUIRED
    if proposal_doc.status in (WORKING, FAILED):
        return NOT_READY
    if proposal_doc.status != READY:
        return ALREADY_APPLIED
    return None


def undo_refusal(user, proposal_doc):
    """Why `proposal_doc` cannot be undone now, or None if it can."""
    if proposal_doc.team_id is not None:
        return TEAM_PROPOSAL
    if proposal_doc.user_id != user.pk:
        return NOT_FOUND
    if proposal_doc.status not in (APPLYING, APPLIED):
        return NOT_APPLIED
    if proposal_doc.applied_date < datetime.datetime.now() - datetime.timedelta(days=UNDO_DAYS):
        return EXPIRED
    last_applied = MReorganizeProposal.last_applied(user.pk)
    if last_applied is None or last_applied.id != proposal_doc.id:
        return SUPERSEDED
    return None


def _start_apply(proposal_doc, stored_folders):
    """Claim a ready proposal for this apply and save its undo snapshot. False if another took it."""
    now = datetime.datetime.now()
    claimed = MReorganizeProposal.objects(id=proposal_doc.id, status=READY).update_one(
        set__status=APPLYING,
        set__applied_date=now,
        set__updated_date=now,
        set__undo={
            "folders": stored_folders,
            "carried": [],
            "muted_feed_ids": [],
            "added_subscription_ids": [],
            "icons": [],
        },
    )
    return claimed == 1


def _release(proposal_doc):
    """Make a proposal _start_apply() claimed ready again, as it was before the claim."""
    MReorganizeProposal.objects(id=proposal_doc.id, status=APPLYING).update_one(
        set__status=READY,
        set__updated_date=datetime.datetime.now(),
        unset__applied_date=True,
        unset__undo=True,
    )
    proposal_doc.reload()


def _put_back(user, carried, added_icons, proposal_doc):
    """Take away the icons an apply gave, and move back what write_folder_state() moved, as far as
    MongoDB allows now, after the apply failed. What stays is on the undo snapshot for
    undo_proposal(). Each icon looked at leaves it, whether it was taken away or the reader had
    already changed it, and even when MongoDB fails before the rest are looked at, so a later undo
    never deletes an icon the reader gives the same folder since."""
    try:
        looked_at = 0
        try:
            for icon in added_icons:
                _remove_added_icons(user, [icon], [])
                looked_at += 1
        finally:
            _record_undo(proposal_doc, icons=added_icons[looked_at:])
        revert_folder_state(user, mongo_records(carried))
    except (PyMongoError, OperationError, DatabaseError) as error:
        logging.user(user, "~FBReorganize: ~FRcould not put back folder settings: %s" % type(error).__name__)


def _move_forward(user, reverted, removed_icons):
    """Move again to their new keys, as far as MongoDB allows now, the folder settings an undo put
    back before it failed, and give back the icons it took away. One that stays back is already
    where the next undo would put it."""
    try:
        write_folder_state(user, mongo_records(reverted))
        titles = icons.icon_titles(user.pk)
        _add_icons(user, [icon for icon in removed_icons if icon["folder_title"] not in titles], [])
    except (PyMongoError, OperationError, DatabaseError) as error:
        logging.user(
            user, "~FBReorganize: ~FRcould not move folder settings forward again: %s" % type(error).__name__
        )


def _recount_sites_whose_cutoff_changed(user, folders_before, folders_after, settings_before):
    """Mark for recounting each subscription whose auto mark read days, which set its unread cutoff,
    differ between the folders and folder settings before the change and after it.

    A site's folders decide its days only through the folder settings, looked up as
    UserSubscription.get_effective_auto_mark_read_days in apps/reader/models.py looks them up: the
    first of its folders, in order, with a setting by its full path or own name or a parent's. So
    most moves change nothing to recount. Every site marked is recounted by the next feed refresh
    before it answers (refresh_feeds in apps/reader/views.py), which took a minute after an apply
    that marked every one of several hundred moved sites.

    `settings_before` is _folder_settings() read before the change moved any folder setting.
    """
    settings_after = _folder_settings(user)
    if not settings_before and not settings_after:
        return
    titles_before = _folder_titles(folders_before)
    titles_after = _folder_titles(folders_after)
    profile = user.profile
    changed = []
    for subscription in UserSubscription.objects.filter(
        user=user, feed_id__in=set(titles_before) | set(titles_after)
    ):
        days_before, _ = subscription.get_effective_auto_mark_read_days(
            settings_before, titles_before, profile
        )
        days_after, _ = subscription.get_effective_auto_mark_read_days(settings_after, titles_after, profile)
        if days_before != days_after:
            changed.append(subscription.pk)
    if changed:
        UserSubscription.objects.filter(pk__in=changed).update(needs_unread_recalc=True)


def _folder_settings(user):
    """{folder title: auto mark read days} for each of the user's folder settings, the shape
    UserSubscription.get_effective_auto_mark_read_days in apps/reader/models.py takes them in."""
    return {
        setting.folder_title: setting.auto_mark_read_days
        for setting in MFolderAutoMarkRead.get_folder_settings_for_user(user.pk)
    }


def _folder_titles(folders):
    """{feed id: the full titles of the folders it sits in, in order, "" for the top level}, as
    UserSubscriptionFolders.get_feed_folder_mapping in apps/reader/models.py gives them, stripped of
    the spaces around them, so a setting is found under the title the reader looks it up by."""
    return {
        feed_id: [PATH_SEPARATOR.join(path).strip() for path in paths]
        for feed_id, paths in FolderTree.from_list(folders).feed_folder_paths().items()
    }


def _icons_to_add(user, proposal, plan, locks=None):
    """The icons this apply gives folders, as {"folder_title", "icon_data", "icon_color", "icon_set"}:
    one for each of plan.icons (apps/reorganize/plan.py) whose entry in `proposal` still names an
    icon the picker offers (icons.is_allowed()), for a folder that needs one now (icons.needs_icon()),
    under the folder's own name, as the web saves a folder's icon. A name one of the person's team
    folders has (plan.team_names() of `locks`) is shared with it, so no icon is given under it. Reads
    the user's folder icons as they are once the folder settings have moved."""
    entries = {entry.get("id"): entry for entry in proposal.get("icons") or [] if isinstance(entry, dict)}
    titles = icons.icon_titles(user.pk)
    shared = icons.shared_names(plan.folders, team_names(locks))
    adding = []
    for icon_id, path in plan.icons:
        entry = entries.get(icon_id)
        if entry is None or not icons.is_allowed(entry) or not icons.needs_icon(path, titles, shared):
            continue
        titles.add(path[-1])
        adding.append(
            {
                "folder_title": path[-1],
                "icon_data": entry["icon"],
                "icon_color": entry["color"],
                "icon_set": entry["set"],
            }
        )
    return adding


def _add_icons(user, adding, saved, proposal_doc=None):
    """Save each of `adding`, as _icons_to_add() gives them, as a preset folder icon, adding each to
    `saved` as soon as it is, and to the undo snapshot of `proposal_doc` when one is given. Each is
    written in one conditional upsert, so an icon the reader saves with the icon
    picker after _icons_to_add() looked (save_folder_icon in apps/reader/views.py, which takes no
    lock this apply holds) is never replaced: the write only fills a title with no icon, or one set
    to show none, and the unique index on the user and title refuses an insert beside the reader's."""
    collection = MFolderIcon._get_collection()
    for icon in adding:
        now = datetime.datetime.now()
        try:
            collection.update_one(
                {
                    "user_id": user.pk,
                    "folder_title": icon["folder_title"],
                    "icon_type": {"$in": ["none", None]},
                },
                {
                    "$set": {
                        "icon_type": "preset",
                        "icon_data": icon["icon_data"],
                        "icon_color": icon["icon_color"],
                        "icon_set": icon["icon_set"],
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )
        except DuplicateKeyError:
            continue
        saved.append(icon)
        if proposal_doc is not None:
            MReorganizeProposal.objects(id=proposal_doc.id).update_one(push__undo__icons=icon)


def _remove_added_icons(user, added, removed):
    """Delete each icon of `added`, the icons an apply gave (_icons_to_add()), that is still exactly
    as it gave it, and add each deleted to `removed` as soon as it is. One the reader has changed or
    deleted since is theirs, and stays as it is."""
    for icon in added:
        if not isinstance(icon, dict) or not all(isinstance(icon.get(name), str) for name in ICON_FIELDS):
            continue
        deleted = MFolderIcon.objects(
            user_id=user.pk,
            folder_title=icon["folder_title"],
            icon_type="preset",
            icon_data=icon["icon_data"],
            icon_color=icon["icon_color"],
            icon_set=icon["icon_set"],
        ).delete()
        if deleted:
            removed.append(icon)


def _record_undo(proposal_doc, **fields):
    MReorganizeProposal.objects(id=proposal_doc.id).update_one(
        **{"set__undo__%s" % name: value for name, value in fields.items()}
    )


def _finish(proposal_doc, from_statuses, **updates):
    """Move the proposal on from `from_statuses`, unless a concurrent apply or undo already has."""
    MReorganizeProposal.objects(id=proposal_doc.id, status__in=from_statuses).update_one(
        set__updated_date=datetime.datetime.now(), **updates
    )
    proposal_doc.reload()


def _mute(user, feed_ids):
    """Mute every active subscription among `feed_ids`, as set_feed_mute in apps/reader/views.py
    mutes a site with no end date, and return the feed ids muted. They are muted in one update, so a
    proposal that mutes a hundred dead sites takes no longer to apply than one that mutes two."""
    muting = list(
        UserSubscription.objects.filter(user=user, feed_id__in=feed_ids, active=True).values_list(
            "pk", "feed_id"
        )
    )
    UserSubscription.objects.filter(pk__in=[pk for pk, _ in muting]).update(
        active=False, mute_expires_at=None
    )
    return [feed_id for _, feed_id in muting]


def _unmute(user, feed_ids, team_sites=None):
    """Unmute the subscriptions among `feed_ids` that are still muted, as set_feed_mute in
    apps/reader/views.py does. A subscription held for a team since (apps/team/sites.py
    owned_team_site), such as one whose site was moved to the team, keeps the team's mute. For
    someone on an active team, `team_sites` (TeamSites) unmutes only as many as the room the team
    shares holds, in the order the apply muted them."""
    muted = {
        subscription.feed_id: subscription
        for subscription in UserSubscription.objects.filter(
            user=user, feed_id__in=list(feed_ids), active=False
        ).exclude(owned_team_site(user.pk))
    }
    unmuting = [feed_id for feed_id in dict.fromkeys(feed_ids) if feed_id in muted]
    if team_sites is not None:
        unmuting = team_sites.fitting(unmuting)
    for subscription in (muted[feed_id] for feed_id in unmuting):
        subscription.active = True
        subscription.mute_expires_at = None
        subscription.save(update_fields=["active", "mute_expires_at"])
        feed = subscription.feed
        if feed.active_subscribers <= 0:
            transaction.on_commit(lambda feed=feed: _recount_without_raising(user, feed))


def _unsubscribe(user, feed_ids, team_site_ids=frozenset()):
    """Delete the subscription behind each of `feed_ids`, which the new tree no longer lists, and
    return the feed ids of the subscriptions deleted.

    Each is found as UserSubscriptionFolders.delete_feed in apps/reader/models.py finds it: by the
    feed id, or else through the feed a merged duplicate's id now points to. A subscription to one
    of `team_site_ids`, the team sites the plan leaves alone, stays (_subscription_to). The caller
    has their subscribers recounted (_recount_subscribers_on_commit), as delete_feed in
    apps/reader/views.py recounts them.
    """
    unsubscribed = []
    for feed_id in feed_ids:
        subscription = _subscription_to(user, feed_id, team_site_ids)
        if subscription is None:
            continue
        subscription.delete()
        unsubscribed.append(subscription.feed_id)
    return unsubscribed


def _refused_adds(user, plan, team_sites=None):
    """{add id: reason} for each site `plan` adds that this apply cannot subscribe the user to.

    The checks are add_feed_ids()'s in apps/reader/subscription_batch.py, made in the plan's order: a
    site the user follows already, one that no longer exists or that subscribing would refuse, and
    then each one past the plan's site limit. The limit counts the active sites the user will have
    once this apply has muted and unsubscribed from what it plans to. For someone on an active team,
    `team_sites` (TeamSites), the limit is the room the team shares, counted the same way, where a
    site a teammate follows already takes none."""
    if not plan.added:
        return {}
    feed_ids = [feed_id for _, feed_id, _ in plan.added]
    available = available_feeds(user, feed_ids)
    subscribed_ids = set(
        UserSubscription.objects.filter(user=user, feed_id__in=feed_ids).values_list("feed_id", flat=True)
    )
    team_room = active_count = limit = None
    if team_sites is not None:
        team_room = team_sites.room_for(feed_ids, without_ids=_leaving_subscriptions(user, plan))
    else:
        active_count = _active_sites_after(user, plan)
        limit = user.profile.add_feed_limit

    refused = {}
    for entry_id, feed_id, _ in plan.added:
        if feed_id in subscribed_ids:
            refused[entry_id] = ALREADY_SUBSCRIBED
        elif feed_id not in available:
            refused[entry_id] = UNAVAILABLE
        elif team_room is not None:
            if not team_room.admits(feed_id):
                refused[entry_id] = SITE_LIMIT
        elif at_site_limit(None, True, active_count, limit):
            refused[entry_id] = SITE_LIMIT
        else:
            active_count += 1
    return refused


def available_feeds(user, feed_ids):
    """{feed id: Feed} for those of `feed_ids` that still exist and that subscribing `user` would
    not refuse, by the checks add_feed_ids() in apps/reader/subscription_batch.py makes of each feed
    (_access_error). The plan's site limit and whether the user follows a site already are left to
    the caller.

    A Twitter feed is never available here, and no remote account is asked about it, as
    add_feed_ids() would ask. Suggestions never include one (kind_of() in apps/reorganize/suggest.py
    leaves them out), so nothing is lost."""
    feeds = Feed.objects.in_bulk(list(feed_ids))
    public_ids = public_catalog_ids(feeds)
    return {
        feed_id: feed
        for feed_id, feed in feeds.items()
        if not TWITTER_ADDRESS.match(feed.feed_address)
        and not _access_error(user, feed, False, public_ids, BANNED_URLS, None)
    }


def _active_sites_after(user, plan):
    """How many active sites the user will have once `plan`'s mutes and unsubscribes are made, each
    found as _mute() and _unsubscribe() find it."""
    leaving = _leaving_subscriptions(user, plan)
    return UserSubscription.objects.filter(user=user, active=True).exclude(pk__in=leaving).count()


def _leaving_subscriptions(user, plan):
    """The ids of the user's active subscriptions `plan`'s mutes and unsubscribes take away, each
    found as _mute() and _unsubscribe() find it, so a team site the plan leaves alone is not one of
    them."""
    leaving = set(
        UserSubscription.objects.filter(user=user, feed_id__in=plan.mute_feed_ids, active=True).values_list(
            "pk", flat=True
        )
    )
    for feed_id in plan.unsubscribe_feed_ids:
        subscription = _subscription_to(user, feed_id, plan.team_sites)
        if subscription is not None and subscription.active:
            leaving.add(subscription.pk)
    return leaving


def _subscribe(user, added):
    """Subscribe the user to each site of `added`, the plan's (add id, feed id, path) list, which
    _refused_adds() has checked, and return the ids of the subscriptions made, which undo deletes.
    Once the change commits, MaintainFeedSubscriptions in apps/reader/tasks.py sets them up, as it
    does after add_feed_ids()."""
    feeds = Feed.objects.in_bulk([feed_id for _, feed_id, _ in added])
    changed, feed_ids, subscription_ids = [], [], []
    for _, feed_id, _ in added:
        subscription, created, _ = subscribe(user, feeds[feed_id], None, active=True)
        changed.append((feed_id, created))
        feed_ids.append(feed_id)
        subscription_ids.append(subscription.pk)
    if feed_ids:
        # What queue_maintenance() in apps/reader/subscription_batch.py registers for add_feed_ids(),
        # though a broker that refuses the task is logged here rather than raised.
        _on_commit_logged(
            user,
            "queue the setup of %s new subscriptions" % len(feed_ids),
            OperationalError,
            lambda: MaintainFeedSubscriptions.delay(user.pk, changed, feed_ids),
        )
    return subscription_ids


def _unsubscribe_added(user, subscription_ids):
    """Delete those of the user's subscriptions whose ids are `subscription_ids`, the ones an apply
    made, and return their feed ids. A subscription the user deleted and made again since has a new
    id, so it stays, and so does one held for a team since (apps/team/sites.py owned_team_site), as
    one whose site was moved to the team is."""
    feed_ids = []
    for subscription in UserSubscription.objects.filter(user=user, pk__in=list(subscription_ids)).exclude(
        owned_team_site(user.pk)
    ):
        subscription.delete()
        feed_ids.append(subscription.feed_id)
    return feed_ids


def _subscription_to(user, feed_id, team_site_ids=frozenset()):
    """The user's subscription to `feed_id`, or else to the feed a merged duplicate's id now points
    to, as UserSubscriptionFolders.delete_feed in apps/reader/models.py finds it, or None. None too
    for a subscription to one of `team_site_ids`, the team sites a plan leaves alone
    (apps/reorganize/plan.py ApplyResult.team_sites), which a site's id reaches once its feed has
    been merged into a team site's."""
    subscription = UserSubscription.objects.filter(user=user, feed_id=feed_id).first()
    if subscription is None:
        duplicate = DuplicateFeed.objects.filter(duplicate_feed_id=str(feed_id)).first()
        if duplicate is not None:
            subscription = UserSubscription.objects.filter(user=user, feed_id=duplicate.feed_id).first()
    if subscription is not None and subscription.feed_id in team_site_ids:
        return None
    return subscription


def _recount_subscribers_on_commit(user, feed_ids):
    """Once the change commits, settle the subscriber counts of the sites in `feed_ids`, which the
    user was unsubscribed from (_settle_subscriber_counts)."""
    feed_ids = list(feed_ids)
    if feed_ids:
        transaction.on_commit(lambda: _settle_subscriber_counts(user, feed_ids))


def _settle_subscriber_counts(user, feed_ids):
    """Write at once the subscription totals of the sites in `feed_ids` whose stored count is
    COUNT_AT_ONCE_MAX_SUBSCRIBERS or fewer (_write_subscription_totals), and queue one
    RecountSubscribers in apps/reorganize/tasks.py for every site in it.

    The small sites are the ones whose count could decide whether they can be added by id, so
    theirs is right as soon as the change commits, in a few queries however many sites there are.
    The task then does the full recount of every site, rebuilding the subscriber sets in Redis and
    the counts by plan, and settles the exact figure, which also counts readers of a feed's branches
    (count_subscribers in apps/rss_feeds/models.py). Until it runs, a feed with branches can read
    low, which errs toward refusing an add by id.

    Nothing here raises. It runs among the commit callbacks apply_proposal() and undo_proposal()
    register: this one first, then MaintainFeedSubscriptions for added sites or the unmuted sites'
    recounts, then _reload_feeds_on_commit(). Django stops at the first that raises, so a failure
    here would skip those, and the proposal's move to applied or undone after them, though the
    change has committed. So the totals and the queueing are each guarded on their own and a failure
    is logged, and a database error in the totals still leaves the task queued."""
    try:
        _write_subscription_totals(feed_ids)
    except DatabaseError as error:
        logging.user(
            user, "~FBReorganize: ~FRcould not count the subscribers of %s sites: %s" % (len(feed_ids), error)
        )

    # Imported here, since apps/reorganize/tasks.py imports this module.
    from apps.reorganize.tasks import RecountSubscribers

    try:
        RecountSubscribers.apply_async(kwargs={"feed_ids": feed_ids}, queue=settings.REORGANIZE_QUEUE)
    except OperationalError as error:
        logging.user(
            user, "~FBReorganize: ~FRcould not queue a recount of %s sites: %s" % (len(feed_ids), error)
        )


def _write_subscription_totals(feed_ids):
    """Set num_subscribers, for each site in `feed_ids` whose stored count is
    COUNT_AT_ONCE_MAX_SUBSCRIBERS or fewer, to how many subscriptions it has now, 0 for none.

    The rows are counted in one grouped query and every total is written in one UPDATE, so the
    queries do not grow with the number of sites."""
    small = list(
        Feed.objects.filter(pk__in=feed_ids, num_subscribers__lte=COUNT_AT_ONCE_MAX_SUBSCRIBERS).values_list(
            "pk", flat=True
        )
    )
    if not small:
        return
    totals = dict(
        UserSubscription.objects.filter(feed_id__in=small)
        .order_by()
        .values("feed_id")
        .annotate(total=Count("id"))
        .values_list("feed_id", "total")
    )
    Feed.objects.filter(pk__in=small).update(
        num_subscribers=Case(
            *[When(pk=feed_id, then=Value(total)) for feed_id, total in totals.items()],
            default=Value(0),
            output_field=IntegerField(),
        )
    )


def _recount_without_raising(user, feed):
    """count_subscribers() for `feed`, logging a failure rather than raising it, since _unmute()
    runs it among an undo's commit callbacks, where a failure would stop the callbacks after it
    (_settle_subscriber_counts)."""
    try:
        feed.count_subscribers()
    except (DatabaseError, redis.RedisError) as error:
        logging.user(user, "~FBReorganize: ~FRcould not recount subscribers: %s" % error)


def _reload_feeds_on_commit(user):
    """Once the change commits, tell the user's other open clients to reload their feeds, as the
    web's folder actions do. A Redis that refuses the message is logged (_on_commit_logged)."""
    _on_commit_logged(
        user,
        "tell the other clients to reload their feeds",
        redis.RedisError,
        lambda: redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(
            user.username, "reload:feeds"
        ),
    )


def _on_commit_logged(user, action, errors, function):
    """Run `function` once the change commits, logging any of `errors` it raises as "could not
    `action`" rather than raising it.

    It runs among the commit callbacks apply_proposal() and undo_proposal() register, after the
    change has committed. Django stops at the first callback that raises and the error leaves the
    apply or undo before it moves the proposal on, so one failure would skip the callbacks after it,
    leave the proposal "applying" with no result, or not undone, and answer with an error for a
    change that went through (_settle_subscriber_counts)."""

    def run():
        try:
            function()
        except errors as error:
            logging.user(user, "~FBReorganize: ~FRcould not %s: %s" % (action, error))

    transaction.on_commit(run)
