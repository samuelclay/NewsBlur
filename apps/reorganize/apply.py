"""Apply a reviewed reorganization proposal to a user's account, and undo it.

apply_proposal() claims the proposal, then runs apps/reorganize/plan.py with its stored decisions
against the stored tree and the user's locks as they are at that moment, saves the new tree,
carries folder settings with apps/reorganize/state.py, and mutes or unsubscribes the sites the plan
names. undo_proposal() puts the tree and those settings back and unmutes what the apply muted.
Sites the apply unsubscribed from stay unsubscribed. Both mark for recounting the subscriptions
whose sites changed folders.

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
from django.db import DatabaseError, transaction
from django.utils.translation import gettext_lazy
from mongoengine.errors import OperationError
from pymongo.errors import PyMongoError

from apps.reader.models import UserSubscription, UserSubscriptionFolders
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
from apps.reorganize.plan import FolderTree, apply_plan, restore_folders
from apps.reorganize.state import (
    FOLDER_AUTO_MARK_READ,
    PATH_SEPARATOR,
    mongo_records,
    plan_folder_state,
    revert_folder_state,
    write_folder_state,
)
from apps.rss_feeds.models import DuplicateFeed, Feed
from utils import json_functions as json
from utils import log as logging

UNDO_DAYS = 30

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


def apply_proposal(user, proposal_doc):
    """Apply `proposal_doc` with its stored decisions. Returns {"code", "result", "folders"}."""
    refusal = _apply_refusal(user, proposal_doc)
    if refusal:
        return {"code": refusal}

    with transaction.atomic():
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
            plan = apply_plan(
                folders_before,
                proposal_doc.proposal,
                proposal_doc.decisions,
                MReorganizeLocks.for_user(user.pk),
            )

            carried = plan_folder_state(user, plan.path_changes, folders_before, plan.folders)
            # A MongoDB write outlasts a Postgres rollback, so the moves are recorded before any is made.
            _record_undo(proposal_doc, carried=mongo_records(carried))

            # The web's bulk moves and deletes in apps/reader/views.py send the same backup first.
            user.profile.send_opml_export_email(reason=BACKUP_REASON)
        except Exception:
            # Nothing has changed yet that a Postgres rollback leaves behind, so the proposal can be
            # applied again.
            _release(proposal_doc)
            raise

        try:
            # A savepoint, so that after a failure the transaction can still run the queries
            # that put MongoDB back.
            with transaction.atomic():
                user_folders.folders = json.encode(plan.folders)
                user_folders.save(update_fields=["folders"])
                written = write_folder_state(user, carried)
                _recount_sites_that_changed_folders(user, folders_before, plan.folders, written)
                muted_feed_ids = _mute(user, plan.mute_feed_ids)
                unsubscribed_feed_ids = _unsubscribe(user, plan.unsubscribe_feed_ids)
            # The profile's moves and the mutes are kept in Postgres, so they are recorded once they
            # hold. Only what was written is recorded, so undo never sets back an entry the user
            # changed before the apply reached it.
            _record_undo(proposal_doc, carried=written, muted_feed_ids=muted_feed_ids)
        except Exception:
            # Whatever failed, Postgres rolls back, and only MongoDB keeps what moved.
            _put_back(user, carried)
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
        "skipped": plan.skipped,
    }
    _finish(proposal_doc, [APPLYING], set__status=APPLIED, set__result=result)
    return {"code": APPLIED_CODE, "result": result, "folders": plan.folders}


def undo_proposal(user, proposal_doc):
    """Put back the tree and folder settings `proposal_doc` changed. Returns {"code", "folders"}."""
    refusal = undo_refusal(user, proposal_doc)
    if refusal:
        return {"code": refusal}

    with transaction.atomic():
        user_folders = UserSubscriptionFolders.objects.select_for_update().get(user=user)
        # Checked again under the lock, which an apply of a later proposal also holds.
        proposal_doc.reload()
        refusal = undo_refusal(user, proposal_doc)
        if refusal:
            return {"code": refusal}

        subscribed_feed_ids = UserSubscription.objects.filter(user=user).values_list("feed_id", flat=True)
        folders_before = json.decode(user_folders.folders) or []
        folders = restore_folders(
            json.decode(proposal_doc.undo["folders"]) or [],
            folders_before,
            subscribed_feed_ids,
        )
        carried = proposal_doc.undo.get("carried")
        reverted = []
        try:
            # A savepoint, as in apply_proposal(), so that after a failure the transaction can still
            # run the queries that move MongoDB forward again.
            with transaction.atomic():
                user_folders.folders = json.encode(folders)
                user_folders.save(update_fields=["folders"])
                revert_folder_state(user, carried, reverted)
                _recount_sites_that_changed_folders(user, folders_before, folders, carried)
                _unmute(user, proposal_doc.undo.get("muted_feed_ids", []))
        except Exception:
            # Postgres rolls back to the reorganized tree, so the folder settings MongoDB put back
            # follow it again, and the proposal stays applied for the undo to be tried again.
            _move_forward(user, reverted)
            raise
        _reload_feeds_on_commit(user)

    _finish(proposal_doc, [APPLYING, APPLIED], set__status=UNDONE, set__undone_date=datetime.datetime.now())
    return {"code": UNDONE_CODE, "folders": folders}


def _apply_refusal(user, proposal_doc):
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
        set__undo={"folders": stored_folders, "carried": [], "muted_feed_ids": []},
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


def _put_back(user, carried):
    """Move back, as far as MongoDB allows now, what write_folder_state() moved there before an
    apply failed. What stays moved is on the undo snapshot for undo_proposal()."""
    try:
        revert_folder_state(user, mongo_records(carried))
    except (PyMongoError, OperationError, DatabaseError) as error:
        logging.user(user, "~FBReorganize: ~FRcould not put back folder settings: %s" % type(error).__name__)


def _move_forward(user, reverted):
    """Move again to their new keys, as far as MongoDB allows now, the folder settings an undo put
    back before it failed. One that stays back is already where the next undo would put it."""
    try:
        write_folder_state(user, mongo_records(reverted))
    except (PyMongoError, OperationError, DatabaseError) as error:
        logging.user(
            user, "~FBReorganize: ~FRcould not move folder settings forward again: %s" % type(error).__name__
        )


def _recount_sites_that_changed_folders(user, folders_before, folders_after, carried):
    """Mark for recounting each subscription whose site sits in different folders, or in the same
    folders in another order, since the first of them with an auto mark read setting sets its unread
    cutoff (UserSubscription.get_effective_auto_mark_read_days in apps/reader/models.py).

    That setting is looked up by each folder's full path and own name, then its parent's. A site is
    also marked when `carried` moved such a setting to or from one of the names its folders are
    looked up by, as when a site moves into a folder renamed to the name its old folder had.
    """
    paths_before = FolderTree.from_list(folders_before).feed_folder_paths()
    paths_after = FolderTree.from_list(folders_after).feed_folder_paths()
    moved_settings = {
        record[side]
        for record in mongo_records(carried)
        if record["store"] == FOLDER_AUTO_MARK_READ
        for side in ("old", "new")
    }
    changed = [
        feed_id
        for feed_id in set(paths_before) | set(paths_after)
        if paths_before.get(feed_id) != paths_after.get(feed_id)
        or moved_settings & _setting_titles(paths_before.get(feed_id, []) + paths_after.get(feed_id, []))
    ]
    if changed:
        UserSubscription.objects.filter(user=user, feed_id__in=changed).update(needs_unread_recalc=True)


def _setting_titles(paths):
    """Every title UserSubscription._resolve_folder_auto_mark_read in apps/reader/models.py can look
    up a setting by for a site in the folders at `paths`."""
    titles = set()
    for path in paths:
        for depth in range(1, len(path) + 1):
            titles.add(PATH_SEPARATOR.join(path[:depth]))
            titles.add(path[depth - 1])
    return titles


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
    mutes a site with no end date, and return the feed ids muted."""
    muted = []
    for subscription in UserSubscription.objects.filter(user=user, feed_id__in=feed_ids, active=True):
        subscription.active = False
        subscription.mute_expires_at = None
        subscription.save(update_fields=["active", "mute_expires_at"])
        muted.append(subscription.feed_id)
    return muted


def _unmute(user, feed_ids):
    """Unmute the subscriptions among `feed_ids` that are still muted, as set_feed_mute in
    apps/reader/views.py does."""
    for subscription in UserSubscription.objects.filter(user=user, feed_id__in=list(feed_ids), active=False):
        subscription.active = True
        subscription.mute_expires_at = None
        subscription.save(update_fields=["active", "mute_expires_at"])
        feed = subscription.feed
        if feed.active_subscribers <= 0:
            transaction.on_commit(feed.count_subscribers)


def _unsubscribe(user, feed_ids):
    """Delete the subscription behind each of `feed_ids`, which the new tree no longer lists, and
    return the feed ids of the subscriptions deleted.

    Each is found as UserSubscriptionFolders.delete_feed in apps/reader/models.py finds it: by the
    feed id, or else through the feed a merged duplicate's id now points to. Subscriber counts are
    recounted once the change commits, as delete_feed in apps/reader/views.py recounts them.
    """
    unsubscribed = []
    for feed_id in feed_ids:
        subscription = UserSubscription.objects.filter(user=user, feed_id=feed_id).first()
        if subscription is None:
            duplicate = DuplicateFeed.objects.filter(duplicate_feed_id=str(feed_id)).first()
            if duplicate is not None:
                subscription = UserSubscription.objects.filter(user=user, feed_id=duplicate.feed_id).first()
        if subscription is None:
            continue
        subscription.delete()
        unsubscribed.append(subscription.feed_id)
        transaction.on_commit(lambda feed_id=subscription.feed_id: _recount_subscribers(feed_id))
    return unsubscribed


def _recount_subscribers(feed_id):
    feed = Feed.objects.filter(pk=feed_id).first()
    if feed is not None:
        feed.count_subscribers()


def _reload_feeds_on_commit(user):
    """Tell the user's other open clients to reload their feeds, as the web's folder actions do."""
    transaction.on_commit(
        lambda: redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(user.username, "reload:feeds")
    )
