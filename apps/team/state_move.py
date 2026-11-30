"""Moving a team's state to its new owner's account when the team is handed to a teammate (apps/team/billing.py
_hand_over).

A team's sites are held on one account (apps/team/sites.py): each is that account's UserSubscription, with its read
state in Redis and its training, saved stories, notification setting and icon in Mongo, and teammates read them through
it (apps/team/accounts.py). Billing hands the plan, the roles and the grants over in one transaction. The state can't
move in it: it is up to 10,000 subscriptions with their Redis sets and Mongo documents. So the hand over leaves the
previous owner's account holding the state (Team.state_user) and writes a TeamStateMove, and a task moves it, a batch
of sites at a time (run_state_move):

- copy: the new owner's account gets the team's read state of each site, a copy that replaces whatever it had for
  the site, and whatever it kept of its own for a site that is the team's (training, AI prompts, a notification setting,
  an icon, settings under the team's folders) goes, since the team's state wins for the team's sites. Teammates, the
  new owner among them, keep reading and writing through the previous owner's account meanwhile.
- flip: the read state is copied once more, then in one transaction under the team row lock the subscriptions change
  account and Team.state_user is cleared, so from then on everyone reads and writes the new owner's account. A site the
  new owner followed on their own keeps their subscription, which takes the team's columns, and stays in their folders.
  A site the previous owner also files in folders of their own stays theirs as their own, with a copy of the team's.
- settle: the reads made on the previous account since its copy are added to the new one, and the training, prompts,
  notification settings, icons, folder settings and saved stories move. Where the new account already has one of
  these for the same thing, it was made since the flip and is the newer, so it stays.
- finish: a short while after the flip, what requests already under way at the flip wrote to the previous account is
  carried over once more, and the previous account's copy of the team's read state is cleared.

Every step finds what has already moved gone from where it was, or writes the same thing again, so a run that stops in
any batch is picked up from the batch it was in, by its task's retry or the hourly sweep (finish_left_state_moves), and
a move run again changes nothing. A run holds the team's move lock (a PostgreSQL advisory lock), so two never run at
once, and nothing holds a row lock across Redis work or a long Mongo loop: the team row is locked only for the flip,
which writes Postgres alone, and the accounts' classifier locks only for one site's training at a time, or for one
batch's deletes of the new owner's own training.

Until the flip, changes to the team's folders and the previous owner leaving or being removed are refused, and until
the move is done, a second hand over and deleting either owner's account, each with reason "team_moving"
(apps/team/sites.py lock_folder_change, apps/team/models.py, apps/team/lifecycle.py account_deletion_refusal). A lapse
goes ahead: the sites it sets aside are the previous account's, and the flip carries their records over
(apps/team/lifecycle.py).

A team's view settings, read receipts and last reads, mutes' "who muted", undo records, activity, parked sites'
records and path moves are kept by team, not by account, and stay where they are.

A saved story the team saved, on a story the new owner had saved on their own, can't sit beside it: an account keeps
one save of a story. The new owner's own save stays theirs, and the team's goes to the teammate who saved it, as their
own save with their tags and notes, so neither is lost."""

import datetime
from contextlib import contextmanager

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.db.models import Q, Subquery
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference

from apps.analyzer.models import (
    SCOPED_CLASSIFIER_CLASSES,
    MClassifierPrompt,
    classifier_write_lock,
    matching_classifiers,
    move_classifier,
)
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.profile.models import Profile
from apps.reader.models import MCustomFeedIcon, MFolderAutoMarkRead, UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStarredStoryCounts
from apps.team.folders import publish_reload, team_seats
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamParkedSite,
    TeamStateMove,
)
from apps.team.move_to_team import SITE_TRAINING_CLASSES, _classifier_locks
from apps.team.saves import team_saves_changed
from apps.team.sites import RECOUNT_BATCH_SIZE, _own_folder_feed_ids
from utils import log as logging

# state_move.py: how many sites one batch of a move takes, so each batch's Redis and Mongo work and its bookkeeping
# stay short however many sites the team has.
MOVE_BATCH_SIZE = 500
# state_move.py: how long after the flip the finish waits, so requests under way at the flip, which still write to the
# previous account, have ended.
CATCH_UP_AFTER = datetime.timedelta(minutes=2)
# state_move.py: a move no batch has moved on for this long lost its task, and the hourly sweep queues it again.
MOVE_LEFT_AFTER = datetime.timedelta(minutes=10)
# state_move.py: the first key of the advisory lock one run of a team's move holds, "TSMV", so it never meets another
# lock taken on a team's id.
STATE_MOVE_LOCK = 0x54534D56
# state_move.py: what a subscription keeps of its site, copied from the previous account's onto the new one's.
COPIED_COLUMNS = (
    "user_title",
    "active",
    "last_read_date",
    "mark_read_date",
    "unread_count_neutral",
    "unread_count_positive",
    "unread_count_negative",
    "unread_count_updated",
    "oldest_unread_story_date",
    "needs_unread_recalc",
    "feed_opens",
    "is_trained",
    "auto_mark_read_days",
    "mute_expires_at",
)
# state_move.py: Lua sends members of a set to a command this many at a time.
LUA_BATCH = 5000

# state_move.py: the destination site set becomes the source's, the destination account's set losing the members only
# the destination site had and gaining the source's. KEYS: source site set, destination site set, destination account
# set. ARGV: seconds the sets are kept.
REPLACE_SET = """
local stale = redis.call('SDIFF', KEYS[2], KEYS[1])
for i = 1, #stale, %(batch)s do
  redis.call('SREM', KEYS[3], unpack(stale, i, math.min(i + %(batch)s - 1, #stale)))
end
redis.call('DEL', KEYS[2])
local members = redis.call('SMEMBERS', KEYS[1])
for i = 1, #members, %(batch)s do
  local last = math.min(i + %(batch)s - 1, #members)
  redis.call('SADD', KEYS[2], unpack(members, i, last))
  redis.call('SADD', KEYS[3], unpack(members, i, last))
end
if #members > 0 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
return #members
""" % {
    "batch": LUA_BATCH
}
# state_move.py: what the source site set has and the destination's lacks, added to the destination site set and the
# destination account's set. The same KEYS and ARGV as REPLACE_SET.
ADD_SET = """
local added = redis.call('SDIFF', KEYS[1], KEYS[2])
for i = 1, #added, %(batch)s do
  local last = math.min(i + %(batch)s - 1, #added)
  redis.call('SADD', KEYS[2], unpack(added, i, last))
  redis.call('SADD', KEYS[3], unpack(added, i, last))
end
if #added > 0 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
return #added
""" % {
    "batch": LUA_BATCH
}
# state_move.py: the destination site's manual unreads become the source's, as REPLACE_SET does for a set, each with its
# story's date. KEYS: source site, destination site and destination account sorted sets.
REPLACE_SORTED_SET = """
local stale = redis.call('ZRANGE', KEYS[2], 0, -1)
for _, member in ipairs(stale) do
  if not redis.call('ZSCORE', KEYS[1], member) then redis.call('ZREM', KEYS[3], member) end
end
redis.call('DEL', KEYS[2])
local entries = redis.call('ZRANGE', KEYS[1], 0, -1, 'WITHSCORES')
for i = 1, #entries, 2 do
  redis.call('ZADD', KEYS[2], entries[i + 1], entries[i])
  redis.call('ZADD', KEYS[3], entries[i + 1], entries[i])
end
return #entries / 2
"""
# state_move.py: the source site's manual unreads added to the destination site's and account's. The same KEYS.
ADD_SORTED_SET = """
local entries = redis.call('ZRANGE', KEYS[1], 0, -1, 'WITHSCORES')
for i = 1, #entries, 2 do
  redis.call('ZADD', KEYS[2], entries[i + 1], entries[i])
  redis.call('ZADD', KEYS[3], entries[i + 1], entries[i])
end
return #entries / 2
"""
# state_move.py: a site's read stories and manual unreads cleared from an account, its account wide sets losing them
# too. KEYS: site set, account set, site sorted set, account sorted set.
CLEAR_SITE = """
local members = redis.call('SMEMBERS', KEYS[1])
for i = 1, #members, %(batch)s do
  redis.call('SREM', KEYS[2], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
end
local entries = redis.call('ZRANGE', KEYS[3], 0, -1)
for i = 1, #entries, %(batch)s do
  redis.call('ZREM', KEYS[4], unpack(entries, i, math.min(i + %(batch)s - 1, #entries)))
end
redis.call('DEL', KEYS[1], KEYS[3])
return #members
""" % {
    "batch": LUA_BATCH
}


def start_state_move(team, from_user, to_user):
    """The team, under its row lock, was just handed from from_user to to_user (apps/team/billing.py _hand_over): call
    it in that transaction. from_user's account keeps holding the team's state (Team.state_user), which everyone reads
    through until the move flips it over, and once the hand over commits the move starts (run_state_move). A team whose
    state is still moving is never handed over again until the move is done (Team.request_transfer), so the account
    that holds it is always the one the move starts from. from_user, a manager now, is added to the audience of every
    folder shared with chosen teammates, so the team's folders they saw as its owner stay in their feed list.
    """
    # state_move.py: apps/team/tasks.py imports apps/team/billing.py's imports, which import this module.
    from apps.team.tasks import MoveTeamState

    if TeamStateMove.objects.filter(team_id=team.pk).exists():
        return
    # state_move.py: the previous owner saw every folder as the owner, and keeps each in their feed list as a manager,
    # so no folder shared with chosen teammates leaves it.
    shared_with = TeamFolderMember.objects.filter(user=from_user, kind=TeamFolderMember.KIND_AUDIENCE)
    chosen = TeamFolder.objects.filter(team_id=team.pk, audience=TeamFolder.AUDIENCE_CHOSEN).exclude(
        pk__in=shared_with.values("team_folder_id")
    )
    TeamFolderMember.objects.bulk_create(
        [
            TeamFolderMember(team_folder_id=folder_id, user=from_user, kind=TeamFolderMember.KIND_AUDIENCE)
            for folder_id in chosen.values_list("pk", flat=True)
        ],
        ignore_conflicts=True,
    )
    Team.objects.filter(pk=team.pk).update(state_user=from_user)
    team.state_user = from_user
    TeamStateMove.objects.create(team_id=team.pk, from_user=from_user, to_user=to_user)
    Team.bump_folders_version(team.pk)
    team_id = team.pk
    transaction.on_commit(lambda: MoveTeamState.delay(team_id=team_id))


def moving_team_refusal(user):
    """Whether this account's state is part of a team's move still running, as the move's reason, or None: an account
    whose subscriptions, training or saves a move has still to read can't be deleted until it is done
    (apps/team/lifecycle.py account_deletion_refusal)."""
    if TeamStateMove.objects.filter(Q(from_user=user) | Q(to_user=user)).exists():
        return "team_moving"
    return None


@contextmanager
def _move_lock(team_id):
    """Hold the team's move lock for one run of its move, a PostgreSQL session level advisory lock on the team's id, or
    yield False when another run holds it, which carries the move on itself. It is let go when the block ends, or with
    the connection if the worker dies."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", [STATE_MOVE_LOCK, team_id])
        held = cursor.fetchone()[0]
    try:
        yield held
    finally:
        if held:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s, %s)", [STATE_MOVE_LOCK, team_id])


def run_state_move(team_id):
    """Carry the team's move on from where it is, batch after batch, until it is done or waits for its finish
    (CATCH_UP_AFTER after the flip, when the task is queued again for then). Call it outside any transaction, as its
    task does. Returns whether the move is done."""
    # state_move.py: apps/team/tasks.py imports apps/team/billing.py's imports, which import this module.
    from apps.team.tasks import MoveTeamState

    with _move_lock(team_id) as held:
        if not held:
            return False
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        while True:
            move = TeamStateMove.objects.filter(team_id=team_id).first()
            if not move:
                return True
            if move.phase == TeamStateMove.PHASE_COPY:
                if move.cursor is None:
                    _drop_resting_folder_state(move)
                sites, done = _next_sites(move)
                _copy_read_state(r, move, sites)
                _drop_resting_site_state(move.to_user_id, sites)
                _advance(move, sites, done, TeamStateMove.PHASE_FLIP)
            elif move.phase == TeamStateMove.PHASE_FLIP:
                _copy_read_state(r, move, _all_sites(move))
                _flip(move)
            elif move.phase == TeamStateMove.PHASE_SETTLE:
                if move.cursor is None:
                    _move_folder_state(move)
                sites, done = _next_sites(move)
                _settle(r, move, sites)
                _advance(move, sites, done, TeamStateMove.PHASE_FINISH)
                if done:
                    _publish_to_seats(move.team_id)
            else:
                wait = (move.flipped_date + CATCH_UP_AFTER - datetime.datetime.now()).total_seconds()
                if wait > 0:
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=int(wait) + 1)
                    return False
                if move.cursor is None:
                    _move_folder_state(move)
                sites, done = _next_sites(move)
                _settle(r, move, sites)
                _clear_previous_read_state(r, move, sites)
                if done:
                    _finished(move)
                    return True
                _advance(move, sites, done, None)


def finish_left_state_moves(now=None):
    """Queue the move of every team whose move no batch has moved on for MOVE_LEFT_AFTER: its task was lost between the
    commit and the queue, or ran out of retries (apps/team/tasks.py MoveTeamState)."""
    from apps.team.tasks import MoveTeamState

    cutoff = (now or datetime.datetime.now()) - MOVE_LEFT_AFTER
    for team_id in list(
        TeamStateMove.objects.filter(progress_date__lt=cutoff)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        MoveTeamState.delay(team_id=team_id)


def _next_sites(move):
    """The next batch of the team's sites for the move's phase, after its cursor, and whether it is the last."""
    sites = TeamFeed.objects.filter(team_id=move.team_id)
    if move.cursor is not None:
        sites = sites.filter(feed_id__gt=move.cursor)
    batch = list(sites.order_by("feed_id").values_list("feed_id", flat=True).distinct()[:MOVE_BATCH_SIZE])
    return batch, len(batch) < MOVE_BATCH_SIZE


def _all_sites(move):
    return list(TeamFeed.objects.filter(team_id=move.team_id).values_list("feed_id", flat=True).distinct())


def _advance(move, sites, done, next_phase):
    """Commit a batch's place: the cursor at its last site, or the next phase from the start once it was the last. A
    run that stops before this does the batch again."""
    now = datetime.datetime.now()
    changes = {"progress_date": now}
    if done and next_phase:
        changes.update(phase=next_phase, cursor=None)
    elif sites:
        changes["cursor"] = sites[-1]
    TeamStateMove.objects.filter(pk=move.pk, phase=move.phase).update(**changes)


def _expires(sites):
    """{feed_id: seconds} each site's read stories are kept, as RUserStory.mark_read keeps them, in one query."""
    archived = dict(Feed.objects.filter(pk__in=sites).values_list("pk", "archive_subscribers"))
    return {
        feed_id: (
            settings.DAYS_OF_STORY_HASHES_ARCHIVE if archived.get(feed_id) else settings.DAYS_OF_STORY_HASHES
        )
        * 24
        * 60
        * 60
        for feed_id in sites
    }


def _site_keys(user_id, feed_id):
    return "RS:%s:%s" % (user_id, feed_id), "uU:%s:%s" % (user_id, feed_id)


def _copy_read_state(r, move, sites, adding=False):
    """The previous account's read stories and manual unreads of these sites onto the new account's: a copy that
    replaces what the new account had for them, or with adding, what the previous account has and the new one lacks
    added to it. The new account's stored unread story lists of them are dropped, to be listed again."""
    if not sites:
        return
    old, new = move.from_user_id, move.to_user_id
    replace_set = r.register_script(ADD_SET if adding else REPLACE_SET)
    replace_sorted_set = r.register_script(ADD_SORTED_SET if adding else REPLACE_SORTED_SET)
    expires = _expires(sites)
    pipeline = r.pipeline()
    for feed_id in sites:
        old_read, old_unread = _site_keys(old, feed_id)
        new_read, new_unread = _site_keys(new, feed_id)
        replace_set(keys=[old_read, new_read, "RS:%s" % new], args=[expires[feed_id]], client=pipeline)
        replace_sorted_set(keys=[old_unread, new_unread, "uU:%s" % new], client=pipeline)
        for user_id in (old, new):
            pipeline.delete("zU:%s:%s" % (user_id, feed_id), "zUP:%s:%s" % (user_id, feed_id))
    pipeline.execute()


def _clear_previous_read_state(r, move, sites):
    """The previous account's read stories and manual unreads of these sites cleared, but for the sites it keeps as its
    own (TeamStateMove.kept_feed_ids), whose read state is its own copy of the team's."""
    kept = set(move.kept_feed_ids)
    clear_site = r.register_script(CLEAR_SITE)
    pipeline = r.pipeline()
    old = move.from_user_id
    for feed_id in sites:
        if feed_id in kept:
            continue
        read, unread = _site_keys(old, feed_id)
        clear_site(keys=[read, "RS:%s" % old, unread, "uU:%s" % old], client=pipeline)
    pipeline.execute()


def _drop_resting_site_state(user_id, sites):
    """What the new owner kept of their own for these sites, the team's, which rested while each was a team site of
    theirs and gives way to the team's: site training, AI prompts and their cached scores, notification settings,
    training notifications and custom icons."""
    if not sites:
        return
    with classifier_write_lock(user_id):
        for model in SITE_TRAINING_CLASSES:
            model.objects(user_id=user_id, feed_id__in=sites, social_user_id__in=[0, None]).delete()
        for prompt in MClassifierPrompt.objects(user_id=user_id, feed_id__in=sites).read_preference(
            ReadPreference.PRIMARY
        ):
            MClassifierPrompt.invalidate_cache(user_id, str(prompt.pk), [prompt.feed_id])
            prompt.delete()
    MUserClassifierNotification.objects(user_id=user_id, scope__in=["feed", None], feed_id__in=sites).delete()
    MUserFeedNotification.objects(user_id=user_id, feed_id__in=sites).delete()
    MCustomFeedIcon.objects(user_id=user_id, feed_id__in=sites).delete()


def _root_title(team_id, user_id, team_name):
    """The title of the team's top level folder in this account's feed list, the first title of every path the team
    keeps its folder training and settings under on the account holding them (apps/team/accounts.py
    owner_root_title)."""
    folder_title = (
        TeamMember.objects.filter(team_id=team_id, user_id=user_id)
        .values_list("folder_title", flat=True)
        .first()
    )
    return folder_title or team_name


def _team_path_of(path, root):
    """The titles below the team's top level folder of a flat path under root, or None for a path of anything else."""
    if not isinstance(path, str):
        return None
    if path == root:
        return ""
    if path.startswith(root + " - "):
        return path[len(root) :]
    return None


def _folder_documents():
    """(model, path field, extra lookup) of everything an account keeps under a folder's flat path for the team."""
    return [(model, "folder_name", {"scope": "folder"}) for model in SCOPED_CLASSIFIER_CLASSES] + [
        (MClassifierPrompt, "folder_id", {"folder_id__ne": ""}),
        (MFolderAutoMarkRead, "folder_title", {}),
        (MUserClassifierNotification, "folder_name", {"scope": "folder"}),
    ]


def _drop_resting_folder_state(move):
    """What the new owner kept of their own under the team's folders' paths, as a teammate before team folders kept
    theirs on the owner's account. It scores nothing while they hold a seat, and gives way to the team's."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return
    new = move.to_user_id
    root = _root_title(team.pk, new, team.name)
    with classifier_write_lock(new):
        for model, field, lookup in _folder_documents():
            for document in model.objects(user_id=new, **lookup).read_preference(ReadPreference.PRIMARY):
                if _team_path_of(getattr(document, field), root) is not None:
                    document.delete()


def _move_folder_state(move):
    """The team's folder training, folder prompts, folder auto mark read and folder training notifications moved from
    the previous account's paths for the team's folders to the new account's, each path under that account's title for
    the team's top level folder. Where the new account has one for the same place already, it was set since the flip
    and stays. A folder prompt's cached scores, kept by site, stay behind, and its stories are classified again.
    """
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return
    old, new = move.from_user_id, move.to_user_id
    old_root = _root_title(team.pk, old, team.name)
    new_root = _root_title(team.pk, new, team.name)
    moved_training = False
    with _classifier_locks(old, new):
        for model, field, lookup in _folder_documents():
            for document in list(
                model.objects(user_id=old, **lookup).read_preference(ReadPreference.PRIMARY)
            ):
                below = _team_path_of(getattr(document, field), old_root)
                if below is None:
                    continue
                setattr(document, field, new_root + below)
                if model in SCOPED_CLASSIFIER_CLASSES or model is MClassifierPrompt:
                    move_classifier(document, "user_id", new)
                    moved_training = moved_training or model is not MClassifierPrompt
                    continue
                same_place = {"user_id": new, field: new_root + below}
                if model is MUserClassifierNotification:
                    same_place.update(
                        classifier_type=document.classifier_type, classifier_value=document.classifier_value
                    )
                if model.objects(**same_place).first():
                    model.objects(pk=document.pk).delete()
                    continue
                document.user_id = new
                try:
                    document.save()
                except NotUniqueError:
                    model.objects(pk=document.pk).delete()
    if moved_training:
        # state_move.py: folder training is read only for an account that has some (apps/analyzer/views.py).
        Profile.objects.filter(user_id=new, has_scoped_classifiers__in=[False, None]).update(
            has_scoped_classifiers=True
        )


def _flip(move):
    """The one moment the team's subscriptions change account, under the team row lock. For each site the previous
    account holds: a site the new owner already followed keeps their subscription, which takes the previous one's
    columns; any other moves to them as it is; a site the previous owner also files in folders of their own stays
    theirs, and the new owner gets a copy. Team.state_user is cleared and every member's cached team folders retired,
    so the next request of anyone on the team reads the new owner's account, and once it commits everyone is told to
    reload. A flip done already does nothing."""
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=move.team_id).first()
        current = TeamStateMove.objects.filter(pk=move.pk, phase=TeamStateMove.PHASE_FLIP).first()
        if not team or not current:
            return
        old, new = move.from_user_id, move.to_user_id
        team_sites = Subquery(TeamFeed.objects.filter(team_id=team.pk).values("feed_id"))
        held = set(
            UserSubscription.objects.filter(user_id=old, feed_id__in=team_sites).values_list(
                "feed_id", flat=True
            )
        )
        followed = set(
            UserSubscription.objects.filter(user_id=new, feed_id__in=held).values_list("feed_id", flat=True)
        )
        kept = held & _own_folder_feed_ids(old)
        both = sorted(held & followed)
        if both:
            assignments = ", ".join('"%s" = moved_from."%s"' % (column, column) for column in COPIED_COLUMNS)
            with connection.cursor() as cursor:
                cursor.execute(
                    'UPDATE "reader_usersubscription" AS moved_to SET %s '
                    'FROM "reader_usersubscription" AS moved_from '
                    "WHERE moved_to.user_id = %%s AND moved_from.user_id = %%s "
                    "AND moved_to.feed_id = moved_from.feed_id AND moved_to.feed_id = ANY(%%s)" % assignments,
                    [new, old, both],
                )
        copies = sorted(kept - followed)
        if copies:
            UserSubscription.objects.bulk_create(
                [
                    UserSubscription(
                        user_id=new, feed_id=row["feed_id"], **{c: row[c] for c in COPIED_COLUMNS}
                    )
                    for row in UserSubscription.objects.filter(user_id=old, feed_id__in=copies).values(
                        "feed_id", *COPIED_COLUMNS
                    )
                ]
            )
        moving = sorted(held - followed - kept)
        if moving:
            UserSubscription.objects.filter(user_id=old, feed_id__in=moving).update(user_id=new)
        dropped = sorted(set(both) - kept)
        if dropped:
            UserSubscription.objects.filter(user_id=old, feed_id__in=dropped).delete()
        TeamParkedSite.objects.filter(team_id=team.pk, user_id=old).update(user_id=new)
        Team.objects.filter(pk=team.pk).update(state_user=None)
        Team.bump_folders_version(team.pk)
        now = datetime.datetime.now()
        TeamStateMove.objects.filter(pk=move.pk).update(
            phase=TeamStateMove.PHASE_SETTLE,
            cursor=None,
            kept_feed_ids=sorted(kept),
            dropped_feed_ids=dropped,
            flipped_date=now,
            progress_date=now,
        )
        logging.info(
            " ---> Team %s's state is on %s's account now: %s sites moved, %s merged, %s copied"
            % (team.pk, new, len(moving), len(both), len(copies))
        )
        team_id = team.pk
        transaction.on_commit(lambda: _publish_to_seats(team_id))


def _publish_to_seats(team_id):
    team = Team.objects.filter(pk=team_id).first()
    if team:
        publish_reload([username for _, username, _ in team_seats(team)])


def _settle(r, move, sites):
    """One batch of sites settled on the new account: the reads made on the previous account since its copy added, and
    the site training, AI prompts, training notifications, notification settings, icons and saved stories moved. A
    site the previous owner keeps as their own gets copies and keeps its own. Training moves a site at a time, each
    under both accounts' classifier locks, so a teammate's training waits on one site's documents at most. A
    subscription counted again since the flip, before its site's training reached the new account, is counted again.
    """
    if not sites:
        return
    _copy_read_state(r, move, sites, adding=True)
    old, new = move.from_user_id, move.to_user_id
    kept = set(move.kept_feed_ids) & set(sites)
    by_site = {}
    for model in SITE_TRAINING_CLASSES:
        rules = model.objects(user_id=old, feed_id__in=sites, social_user_id__in=[0, None])
        for rule in rules.read_preference(ReadPreference.PRIMARY):
            by_site.setdefault(rule.feed_id, []).append(rule)
    for prompt in MClassifierPrompt.objects(user_id=old, feed_id__in=sites).read_preference(
        ReadPreference.PRIMARY
    ):
        by_site.setdefault(prompt.feed_id, []).append(prompt)
    cache = redis.Redis(connection_pool=settings.REDIS_POOL)
    for feed_id, documents in sorted(by_site.items()):
        with _classifier_locks(old, new):
            for document in documents:
                _move_training(document, new, feed_id in kept, cache)
    for model, lookup in (
        (MUserClassifierNotification, {"scope__in": ["feed", None]}),
        (MUserFeedNotification, {}),
        (MCustomFeedIcon, {}),
    ):
        for document in list(model.objects(user_id=old, feed_id__in=sites, **lookup)):
            _move_or_copy(model, document, new, keep=document.feed_id in kept)
    _move_saves(move, sites)
    if by_site:
        trained = UserSubscription.objects.filter(user_id=new, feed_id__in=sorted(by_site))
        trained.update(is_trained=True)
        trained.filter(unread_count_updated__gt=move.flipped_date).update(needs_unread_recalc=True)


def _move_training(document, user_id, keep, cache):
    """A rule or AI prompt of the team's site moved to the new account, its cached scores with it, or copied there
    with keep. Under both accounts' classifier locks (_settle)."""
    model = type(document)
    if keep:
        _copy_document(document, user_id, unique=lambda copy: matching_classifiers(model, copy))
        return
    if model is not MClassifierPrompt:
        move_classifier(document, "user_id", user_id)
        return
    cached_key = MClassifierPrompt._cache_key(document.user_id, str(document.pk), document.feed_id)
    move_classifier(document, "user_id", user_id)
    if MClassifierPrompt.objects(pk=document.pk, user_id=user_id).first() and cache.exists(cached_key):
        cache.rename(cached_key, MClassifierPrompt._cache_key(user_id, str(document.pk), document.feed_id))


def _identity(document):
    data = document.to_mongo().to_dict()
    data.pop("_id", None)
    return data


def _copy_document(document, user_id, unique):
    """A copy of a document on another account, unless that account has one for the same thing already."""
    data = _identity(document)
    data["user_id"] = user_id
    identity = {
        key: value for key, value in data.items() if key not in ("score", "creation_date", "classifier_type")
    }
    if unique(identity).only("id").first():
        return
    try:
        type(document)(**data).save()
    except NotUniqueError:
        return


def _move_or_copy(model, document, user_id, keep):
    """A notification setting, training notification or icon of the team's site, moved to the new account, or copied
    there with keep, unless the new account has one for the site already, set since the flip, which stays."""
    lookup = {"user_id": user_id, "feed_id": document.feed_id}
    if model is MUserClassifierNotification:
        lookup.update(classifier_type=document.classifier_type, classifier_value=document.classifier_value)
    if model.objects(**lookup).first():
        if not keep:
            document.delete()
        return
    if keep:
        data = _identity(document)
        data["user_id"] = user_id
        try:
            model(**data).save()
        except NotUniqueError:
            return
        return
    document.user_id = user_id
    try:
        document.save()
    except NotUniqueError:
        document.delete()


def _move_saves(move, sites):
    """The team's saved stories of these sites moved to the new account, still the team's, with who saved them. A story
    the new owner saved on their own keeps their save, and the team's goes to the teammate who saved it, as their own
    save with their tags and notes, or under no account, as an unsave keeps it, when that account is gone or already
    has its own. The counts teammates keep of the team's saves are counted again once any has moved
    (apps/team/saves.py team_saves_changed)."""
    old, new = move.from_user_id, move.to_user_id
    saves = list(MStarredStory.objects(user_id=old, team_id=move.team_id, story_feed_id__in=sites))
    for save in saves:
        if not MStarredStory.objects(user_id=new, story_guid=save.story_guid).first():
            save.user_id = new
        else:
            saver = save.saved_by if User.objects.filter(pk=save.saved_by or 0).exists() else None
            if saver and not MStarredStory.objects(user_id=saver, story_guid=save.story_guid).first():
                save.user_id = saver
                if saver not in move.saver_ids:
                    # state_move.py: kept before the save moves, so a run that stops after it still counts them.
                    move.saver_ids = sorted(set(move.saver_ids) | {saver})
                    TeamStateMove.objects.filter(pk=move.pk).update(saver_ids=move.saver_ids)
            else:
                save.user_id = 0
            save.team_id = None
        try:
            save.save()
        except NotUniqueError:
            save.delete()
    if saves:
        team_saves_changed(move.team_id)


def _finished(move):
    """The move is done: the saved story counts of every account saves moved to or from are counted again, the
    followers of each site whose previous subscription the flip deleted are counted again off the worker, its record
    goes, and everyone on the team is told to reload."""
    from apps.team.tasks import RecountTeamSites

    for user_id in sorted({move.from_user_id, move.to_user_id} | set(move.saver_ids)):
        MStarredStoryCounts.count_for_user(user_id)
    dropped = move.dropped_feed_ids
    for start in range(0, len(dropped), RECOUNT_BATCH_SIZE):
        RecountTeamSites.delay(feed_ids=dropped[start : start + RECOUNT_BATCH_SIZE])
    # state_move.py: last, so a run that stops before it does all of the above again, which counts the same.
    TeamStateMove.objects.filter(pk=move.pk).delete()
    _publish_to_seats(move.team_id)
    logging.info(" ---> Team %s's state finished moving to %s" % (move.team_id, move.to_user_id))
