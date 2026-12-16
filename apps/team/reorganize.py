"""Reorganize with AI applied to a team's folders: the team's one proposal (apps/reorganize/team_proposals.py),
applied by its owner or a manager through POST /reorganize/apply, which apps/reorganize/apply.py apply_proposal hands
over here.

One transaction, under the team row lock (apps/team/sites.py lock_folder_change), the only row lock it takes:
1. The seat is read again under the lock, and only the owner or a manager applies.
2. The proposal is claimed, ready to applying with applied_by, only while its decisions_version is the one the request
   sent, so an apply never uses choices the applier's screen did not show (DECISIONS_CHANGED), and only while it is
   within EXPIRES_AFTER of being made or last revised (PROPOSAL_EXPIRED).
3. The team's folders are read at one moment (apps/reorganize/team_scope.py read_team), and with them what the
   record keeps of them, before any write. Each folder key the proposal names means the TeamFolder its run stored the
   id of (apps/reorganize/generate.py same_team_keys), never whatever sits at its path now: an item that needs a
   folder gone, moved or renamed since is skipped as FOLDER_CHANGED, as is every new folder made inside one. A
   proposal kept without those ids is refused (PROPOSAL_OUTDATED). The plan engine (apps/reorganize/plan.py
   apply_plan) runs on the team's folders with the team's locks as they are now, which skip every folder that is not
   covered and pin every site also in one, and it runs again without the suggested sites the team can't add.
4. The changes, in this order: new folders; renames and moves of folders, with one TeamPathMove for the run; the
   sites' places, arrivals before departures; merges and removes, each merge giving its folder's assignees, and its
   notification rule while that folder has none, to the folder that stays at the end of its chain of merges, and
   every folder that leaves deleted once empty, after the
   leaving folders inside it; mutes; unsubscribes; the owner's subscriptions to added sites; icons; and last
   folders_version raised once, the record (TeamReorganization) and one Activity entry. Where the plan names a
   folder, it is told by its key, by its path in the tree read under the lock, or by its path in the new tree, which
   only a folder that stays has, never by the path a folder had when it left, which another may end up at.

Anything that fails before the commit rolls every write back and makes the proposal ready again with its choices.
After the commit everyone on the team is told to reload once, path keyed state moves in its task, the sites whose
subscription ended are recounted and the sites whose subscription started are set up, both in tasks, the proposal is
applied, and the team's other owners and managers are told (CHANGED).

A team apply never writes anyone's own folders, a folder icon or auto mark read setting of anyone's (MFolderIcon,
MFolderAutoMarkRead), a classifier or a profile setting, a teammate's own subscription, a TeamReadRow, or a folder's
audience or read mode. The owner's subscriptions change only as the team's sites: muted, ended when no folder of the
owner's own files them, and made or unmuted for an added site. Path keyed state moves only through TeamPathMove.
"""

import datetime
import uuid
from collections import defaultdict, namedtuple

import redis
from django.contrib.auth.models import User
from django.db import transaction
from kombu.exceptions import OperationalError
from mongoengine.queryset.visitor import Q

from apps.reader.folders import resolve_folders
from apps.reader.models import UserSubscription
from apps.reader.subscription_batch import (
    BANNED_URLS,
    TWITTER_ADDRESS,
    team_site_refusals,
)
from apps.reorganize import icons as folder_icons
from apps.reorganize import usage
from apps.reorganize.apply import (
    ALREADY_APPLIED,
    APPLIED_CODE,
    UNDONE_CODE,
    _turned_down,
)
from apps.reorganize.generate import (
    NOTHING_TO_ORGANIZE,
    same_team_folders,
    same_team_keys,
)
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    FAILED,
    PROPOSAL_EXPIRED,
    READY,
    UNDONE,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.plan import (
    FOLDER_CHANGED,
    INVALID,
    ROOT_KEY,
    SECTIONS,
    SITE_LIMIT,
    UNAVAILABLE,
    WOULD_CYCLE,
    PlanError,
    apply_plan,
)
from apps.reorganize.team_proposals import (
    DECISIONS_CHANGED,
    EXPIRES_AFTER,
    PROPOSAL_OUTDATED,
    release_team_apply,
    tell_others,
)
from apps.reorganize.team_scope import NOT_ALLOWED, read_team
from apps.rss_feeds.models import Feed
from apps.team.accounts import forget_site_accounts
from apps.team.folder_edits import clean_folder_title, put_folder_icon
from apps.team.folders import publish_reload, record_path_moves, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamNotificationRule,
    TeamReorganization,
    TeamSiteMute,
)
from apps.team.notify_places import (
    existing_user_ids,
    has_had_rules,
    remake_rule,
    rule_records,
    same_but_place,
)
from apps.team.notify_rules import rules_changed
from apps.team.read_rows import settle_read_rows_on_commit
from apps.team.search_indexing import index_search_on_commit
from apps.team.site_settings import mute_for_team
from apps.team.sites import (
    TeamSites,
    _own_folder_feed_ids,
    end_unplaced_sites,
    follow_team_sites,
    lock_folder_change,
    personal_site_reason,
    remove_site_rules,
    sites_left,
    team_change_refusal,
)
from utils import log as logging

# reorganize.py: the Activity entry of an apply, which only the team's owner and managers list (apps/team/views.py
# activity lists a member only the team's bulk marks).
ACTION = "folders_reorganized"
# reorganize.py: the Activity entry of an undo, which only the team's owner and managers list, as the apply's.
UNDO_ACTION = "folders_reorganization_undone"
# reorganize.py: the refusals of an undo (undo_team_reorganization), besides lock_folder_change's not_allowed,
# team_inactive and team_moving: no such record of this team, one undone already, one past its days
# (TeamReorganization.KEEP_DAYS), one applied while the team had another owner than it has now, and one that is not the
# team's newest reorganization still standing.
UNDO_NOT_FOUND = "undo_not_found"
ALREADY_UNDONE = "already_undone"
UNDO_EXPIRED = "undo_expired"
HANDED_OVER = "handed_over"
SUPERSEDED = "superseded"
# reorganize.py: why an undo leaves a folder or site the run changed as it is: it or the folder it would go into is not
# covered now, the team stopped following the site since, its folder before is gone, the team has no room to make it
# active (plan.SITE_LIMIT), a teammate put a site or folder in a folder the run made, or the folder it was in is
# inside it now (plan.WOULD_CYCLE, the reason the plan gives a move that would put a folder inside itself).
NOT_COVERED = "not_covered"
LEFT_TEAM = "left_team"
FOLDER_GONE = "folder_gone"
KEPT_FOR_TEAMMATES = "kept_for_teammates"
# reorganize.py: how long the work an apply or undo left for after its commit may still be on its record before the
# team's hourly task queues it again (finish_left_reorganization_work), as apps/team/folders.py PATH_MOVES_LEFT_AFTER
# waits for a path move.
WORK_LEFT_AFTER = datetime.timedelta(minutes=10)
# reorganize.py: how long work left on a record is tried for, from when it was left (pending_work's "since"), before a
# record past its days goes with it (delete_expired_reorganizations): the seven days a record keeps the work its apply
# left, so work an undo leaves late in the record's days is tried by the hourly task as long as an apply's.
WORK_TRIED_FOR = datetime.timedelta(days=TeamReorganization.KEEP_DAYS)
# reorganize.py: the dates among SUBSCRIPTION_FIELDS, kept in `before` as ISO text.
MOMENT_FIELDS = ("mute_expires_at", "last_read_date", "mark_read_date", "oldest_unread_story_date")
# reorganize.py: the title a folder holds for a moment inside the apply's transaction, when two folders trade titles
# or a ring of them does, so no step takes a title another still holds (_TeamApply._change_folders).
PLACEHOLDER_TITLE = "reorganizing %s"
# reorganize.py: what the record's `changes` holds, each a list in apply order (apps/team/models.py
# TeamReorganization).
CHANGE_KINDS = (
    "folders_created",
    "folders_changed",
    "folders_deleted",
    "placements_moved",
    "placements_added",
    "placements_deleted",
    "muted",
    "unsubscribed",
    "added",
    "icons",
    "assignees_moved",
    "rules_moved",
    "rules_removed",
    "schedules_moved",
    "schedules_removed",
)
# reorganize.py: the changes to notification rules an apply's Activity entry counts, each only when it made any, so the
# entry of a team without rules says what it always said.
RULE_CHANGE_KINDS = ("rules_moved", "rules_removed")
# reorganize.py: what the record's `before` keeps of the owner's subscription to each site the run mutes, unsubscribes
# or adds.
SUBSCRIPTION_FIELDS = (
    "user_title",
    "active",
    "mute_expires_at",
    "last_read_date",
    "mark_read_date",
    "oldest_unread_story_date",
    "auto_mark_read_days",
    "feed_opens",
    "is_trained",
)
FOLDER_FIELDS = (
    "id",
    "parent_id",
    "title",
    "read_mode",
    "read_mode_since",
    "audience",
    *TeamFolder.ICON_FIELDS,
    "created_by_id",
    "created_date",
)
# reorganize.py: the fields of a proposal's entries that name a folder by its key.
KEY_FIELDS = ("folder", "into", "parent", "from", "to")


def apply_team_proposal(seat, proposal_doc, decisions_version):
    """Apply `proposal_doc`, a team's proposal, to the team's folders as the holder of `seat`, read on this request,
    with the choices saved on it at `decisions_version`, as the request sent it. Returns {"code": APPLIED_CODE,
    "result", "folders": the applier's own folders with the team's merged in}, or {"code": a refusal}: NOT_ALLOWED,
    TEAM_INACTIVE or TEAM_MOVING (lock_folder_change), DECISIONS_CHANGED, ALREADY_APPLIED, PROPOSAL_EXPIRED,
    PROPOSAL_OUTDATED or NOTHING_TO_ORGANIZE. A refusal changes nothing and leaves the proposal as it was. Only a fault
    raises, and one before the commit leaves the proposal ready again with its choices."""
    sent_version = _sent_version(decisions_version)
    if sent_version is None:
        return {"code": DECISIONS_CHANGED}
    run = _TeamApply(proposal_doc)
    try:
        with transaction.atomic():
            refusal = run.begin(seat, sent_version)
            if refusal:
                return {"code": refusal}
            run.change()
    except Exception:
        # reorganize.py: rolled back, so nothing of the run is left but the claim, which this apply ends by its own
        # mark: a settle may have ended it since the lock went and another manager claimed the proposal again, and
        # that claim is left alone. One that committed before a callback after it raised stays applying with its
        # result and record id, which settle() in apps/reorganize/team_proposals.py finds applied.
        if run.claimed and not run.committed:
            release_team_apply(proposal_doc.id, run.claim)
        raise
    return run.finish()


def _sent_version(value):
    """The decisions_version a request sent, as a number, or None for one that is missing or not a count."""
    try:
        version = int(value)
    except (TypeError, ValueError):
        return None
    return version if version >= 0 else None


def _claim(proposal_doc, user, sent_version, claim):
    """Claim the team's ready proposal for this apply, READY to APPLYING with applied_by and `claim`, the apply's own
    mark (MReorganizeProposal.apply_claim), which every later change of the proposal for this apply names, in one
    update that also needs its decisions_version to be `sent_version` (a proposal nobody decided on yet has none,
    which is 0) and the proposal to be within EXPIRES_AFTER of being made or last revised. Made under the team row
    lock. Returns None once claimed, or why not: DECISIONS_CHANGED for a ready proposal whose choices changed since,
    PROPOSAL_EXPIRED for one past its days, and ALREADY_APPLIED for any other."""
    version = Q(decisions_version=sent_version)
    if sent_version == 0:
        version = version | Q(decisions_version__exists=False)
    now = datetime.datetime.now()
    claimed = MReorganizeProposal.objects(
        version,
        id=proposal_doc.id,
        team_id=proposal_doc.team_id,
        status=READY,
        finished_date__gte=usage.clock() - EXPIRES_AFTER,
    ).update_one(
        set__status=APPLYING,
        set__applied_by=user.pk,
        set__applied_date=now,
        set__updated_date=now,
        set__apply_claim=claim,
    )
    if claimed:
        return None
    proposal_doc.reload()
    if proposal_doc.status == FAILED and proposal_doc.error == PROPOSAL_EXPIRED:
        return PROPOSAL_EXPIRED
    if proposal_doc.status != READY:
        return ALREADY_APPLIED
    if not proposal_doc.finished_date or proposal_doc.finished_date < usage.clock() - EXPIRES_AFTER:
        return PROPOSAL_EXPIRED
    return DECISIONS_CHANGED


class _TeamChange:
    """What a team's apply and its undo share once their change commits, in the order the change registers them."""

    def _committed(self, usernames):
        """The change committed: everyone holding a seat is told to reload once, as every covered folder is
        everyone's."""
        self.committed = True
        try:
            publish_reload(usernames)
        except redis.RedisError as error:
            logging.user(self.user, "~FBReorganize: ~FRcould not tell the team to reload: %s" % error)

    def _work_left(self, reorganization_id):
        """The work the change left on its record (queue_left_work) queued, a broker that refuses it logged rather
        than raised, so the change still finishes, and the hourly task queues it again."""
        try:
            queue_left_work(reorganization_id)
        except OperationalError as error:
            logging.user(
                self.user, "~FBReorganize: ~FRcould not queue the team's recounts and setup: %s" % error
            )


class _TeamApply(_TeamChange):
    """One apply of a team's proposal, in the order apply_team_proposal() runs it: begin(), change(), finish()."""

    def __init__(self, proposal_doc):
        self.proposal_doc = proposal_doc
        self.claimed = False
        self.committed = False
        self.changes = {kind: [] for kind in CHANGE_KINDS}
        self.add_feeds = {}
        self.placements = {}

    # The lock, the claim and the read

    def begin(self, seat, sent_version):
        """Lock the team row, read the seat again under it, claim the proposal and read the team's folders and the
        plan. Returns a refusal, or None to go on. A refusal after the claim makes the proposal ready again.
        """
        team, seat, refusal = lock_folder_change(seat)
        if refusal:
            return refusal
        if not seat.is_manager:
            return NOT_ALLOWED
        self.team, self.seat, self.user = team, seat, seat.user
        self.claim = uuid.uuid4().hex
        refusal = _claim(self.proposal_doc, self.user, sent_version, self.claim)
        if refusal:
            return refusal
        self.claimed = True
        # reorganize.py: the choices are read once the proposal is claimed, as they were at the version the claim
        # matched, since MReorganizeProposal.change_decisions saves none on a proposal that isn't ready.
        self.proposal_doc.reload()
        refusal = self._read()
        if refusal:
            release_team_apply(self.proposal_doc.id, self.claim)
            self.claimed = False
        return refusal

    def _read(self):
        """Read the team's folders under the lock (read_team, whose share lock the row this transaction holds lets
        through), the proposal as claimed, its plan and `before`, all before any write. Returns a refusal or None.
        """
        moment = read_team(self.team.pk, self.user)
        if moment.refusal:
            return moment.refusal
        answer = self.proposal_doc.answer if isinstance(self.proposal_doc.answer, dict) else {}
        if not isinstance(answer.get("folder_ids"), dict):
            return PROPOSAL_OUTDATED
        scope = moment.scope
        if scope.nothing_to_organize:
            return NOTHING_TO_ORGANIZE
        self.scope = scope
        self.key_ids = scope.key_ids()
        same_keys = same_team_keys(self.proposal_doc.proposal, answer, scope)
        in_play = self.proposal_doc.in_play()
        self.proposal = same_team_folders(in_play, same_keys)
        self.dropped_keys = _dropped_keys(in_play, same_keys)
        self.decisions = self.proposal_doc.decisions
        # reorganize.py: the team's locks as they are now, so one saved since the proposal was made holds.
        self.locks = scope.locks(MReorganizeTeamLocks.for_team(self.team.pk))
        self.own_feed_ids = _own_folder_feed_ids(self.team.owner_id)
        plan = apply_plan(scope.folders, self.proposal, self.decisions, self.locks)
        refused = self._refused_adds(plan)
        if refused:
            # reorganize.py: adds come after every other change in a plan, so leaving some out changes nothing else
            # it does, only which new folders end up empty.
            plan = apply_plan(scope.folders, self.proposal, self.decisions, self.locks, refused=refused)
        self.plan = plan
        self.before = self._before()
        return None

    def _refused_adds(self, plan):
        """{add id: reason} for each site `plan` adds that the team can't, in the plan's order. The plan has already
        skipped a site in any of the team's folders (ALREADY_SUBSCRIBED), since its tree holds every one. A site that
        is gone, written for one account (personal_site_reason), from Twitter, or that its suggestion could not add by
        id (team_site_refusals) is UNAVAILABLE. Then each takes the team's room, read under the lock, where a site
        a teammate follows takes none and the owner's subscriptions the plan mutes or ends free theirs (SITE_LIMIT).
        """
        if not plan.added:
            return {}
        feed_ids = [feed_id for _, feed_id, _ in plan.added]
        # reorganize.py: a Twitter site asks a remote account whether it may be followed, which nothing asks under the
        # team row lock, and no site is suggested from Twitter (apps/reorganize/suggest.py).
        self.add_feeds = {
            feed_id: feed
            for feed_id, feed in Feed.objects.in_bulk(feed_ids).items()
            if not TWITTER_ADDRESS.match(feed.feed_address) and personal_site_reason(feed) is None
        }
        refusals = team_site_refusals(self.user, self.scope.feed_ids, self.add_feeds, BANNED_URLS)
        room = TeamSites(self.team.pk).room_for(feed_ids, without_ids=self._leaving_subscription_ids(plan))
        refused = {}
        for entry_id, feed_id, _ in plan.added:
            if feed_id not in self.add_feeds or feed_id in refusals:
                refused[entry_id] = UNAVAILABLE
            elif not room.admits(feed_id):
                refused[entry_id] = SITE_LIMIT
        return refused

    def _leaving_subscription_ids(self, plan):
        """The owner's active subscriptions `plan` mutes, and those it unsubscribes that no folder of the owner's own
        files, which then stay the owner's own."""
        leaving = set(plan.mute_feed_ids) | (set(plan.unsubscribe_feed_ids) - self.own_feed_ids)
        return list(
            UserSubscription.objects.filter(
                user_id=self.team.owner_id, feed_id__in=list(leaving), active=True
            ).values_list("pk", flat=True)
        )

    def _before(self):
        """The record's `before`: the covered folders as they are, every column and people row, every placement in
        them, and the owner's subscription, mute and own placing of each site the run mutes, unsubscribes or adds.
        """
        covered = list(self.scope.covered)
        rows = {row["id"]: row for row in TeamFolder.objects.filter(pk__in=covered).values(*FOLDER_FIELDS)}
        people = defaultdict(list)
        for row in (
            TeamFolderMember.objects.filter(team_folder_id__in=covered)
            .order_by("pk")
            .values("team_folder_id", "user_id", "kind", "created_date")
        ):
            people[row.pop("team_folder_id")].append(_jsonable(row))
        placements = (
            TeamFeed.objects.filter(team_folder_id__in=covered)
            .order_by("pk")
            .values("id", "team_folder_id", "feed_id", "added_by_id", "created_date")
        )
        return {
            "covered": covered,
            "folders": [dict(_jsonable(rows[folder_id]), people=people[folder_id]) for folder_id in covered],
            "placements": [_jsonable(row) for row in placements],
            "sites": self._sites_before(),
        }

    def _sites_before(self):
        plan = self.plan
        feed_ids = list(
            dict.fromkeys(
                list(plan.mute_feed_ids)
                + list(plan.unsubscribe_feed_ids)
                + [feed_id for _, feed_id, _ in plan.added]
            )
        )
        if not feed_ids:
            return []
        subscriptions = {
            row.pop("feed_id"): _jsonable(row)
            for row in UserSubscription.objects.filter(
                user_id=self.team.owner_id, feed_id__in=feed_ids
            ).values("feed_id", *SUBSCRIPTION_FIELDS)
        }
        mutes = {
            row.pop("feed_id"): _jsonable(row)
            for row in TeamSiteMute.objects.filter(team_id=self.team.pk, feed_id__in=feed_ids).values(
                "feed_id", "muted_by_id", "muted_date"
            )
        }
        return [
            {
                "feed_id": feed_id,
                "subscription": subscriptions.get(feed_id),
                "mute": mutes.get(feed_id),
                "own_folders": feed_id in self.own_feed_ids,
            }
            for feed_id in feed_ids
        ]

    # The changes, in apply order

    def change(self):
        """Every change of the plan to the team's tables, rows 1 to 9 of the team reorganization design in order."""
        seats = team_seats(self.team)
        self.seat_user_ids = [user_id for user_id, _, _ in seats]
        usernames = [username for _, username, _ in seats]
        # reorganize.py: the first callback once the change commits, so whatever any later one does, a fault after the
        # commit never makes the proposal ready again, and the team reloads before anything else.
        transaction.on_commit(lambda: self._committed(usernames))
        self.final_ids = {(): self.scope.root_id}
        self.final_paths = {}
        for key, path in self.plan.final_paths.items():
            if key in self.key_ids:
                self.final_ids[tuple(path)] = self.key_ids[key]
                self.final_paths[self.key_ids[key]] = tuple(path)
        self._make_folders()
        self._change_folders()
        self._place_sites()
        self._delete_folders()
        self._mute()
        ended_feed_ids = self._unsubscribe()
        started = self._follow_added()
        self._give_icons()
        self._record(ended_feed_ids, started)

    def _make_folders(self):
        """Row 1: each new folder, parents first, under its parent's id, made by the applier, shared with everyone
        and read as one, as its covered parent is."""
        self.new_key_ids = {}
        new_folders = sorted(
            ((tuple(path), key) for key, path in self.plan.final_paths.items() if key not in self.key_ids),
            key=lambda new_folder: (len(new_folder[0]), new_folder[0]),
        )
        for path, key in new_folders:
            parent_id = self._final_id(path[:-1])
            title = _title(path[-1])
            folder = TeamFolder.objects.create(
                team=self.team, parent_id=parent_id, title=title, created_by=self.user
            )
            self.final_ids[path] = folder.pk
            self.new_key_ids[key] = folder.pk
            self.changes["folders_created"].append({"id": folder.pk, "parent_id": parent_id, "title": title})

    def _change_folders(self):
        """Row 2: each existing folder whose parent or title the plan changes, a merged folder's subfolders included.
        A step is taken only once no other folder that stays holds its title in its parent, without regard to case,
        and never into a folder inside the one it moves, the shallowest first; when every step left waits on another's
        title, one folder in that ring holds a placeholder title for a moment, as two folders trading titles do. Each
        step moves what every seat keeps under the folder's path to its path after the step, all in one TeamPathMove
        for the run, in step order (apps/team/folders.py record_path_moves)."""
        leaving = self._leaving_folder_ids()
        state = {}
        for folder_id, path in self.scope.paths.items():
            if path:
                state[folder_id] = [self.scope.folder_ids[tuple(path[:-1])], path[-1]]
        for created in self.changes["folders_created"]:
            state[created["id"]] = [created["parent_id"], created["title"]]
        self.places = _FolderPlaces(state, leaving)
        wanted = {}
        for folder_id, path in self.final_paths.items():
            target = [self._final_id(path[:-1]), _title(path[-1])]
            if state[folder_id] != target:
                wanted[folder_id] = target
        pending = sorted(wanted, key=lambda folder_id: (len(self.final_paths[folder_id]), folder_id))
        steps = self.places.move(wanted, pending)
        self.changes["folders_changed"].extend(step.change for step in steps)
        self._check_titles(leaving)
        if steps:
            record_path_moves(self.team, self.seat_user_ids, [step.paths for step in steps])

    def _leaving_folder_ids(self):
        """The folders the plan merges away or removes, which row 4 deletes once their sites and folders are out."""
        return {self.scope.folder_ids[tuple(entry["old"])] for entry in self.plan.merged} | {
            self.scope.folder_ids[tuple(path)] for path in self.plan.removed
        }

    def _path_of(self, folder_id):
        return self.places.path_of(folder_id)

    def _check_titles(self, leaving):
        """Every folder that stays at its place in the plan, and none the run made or changed sharing its title in its
        parent with another that stays, without regard to case. Anything else is a fault, so the whole apply rolls
        back."""
        for folder_id, path in self.final_paths.items():
            if tuple(self._path_of(folder_id)) != path:
                raise PlanError("Team folder %s is not where the plan puts it" % folder_id)
        touched = {
            change["id"] for kind in ("folders_created", "folders_changed") for change in self.changes[kind]
        }
        for folder_id in touched - leaving:
            if self.places.holders(self.places.state[folder_id], folder_id):
                raise PlanError("Team folder %s would share its title in its folder" % folder_id)

    def _place_sites(self):
        """Row 3: each site's placements, from the team folders holding it now to those the plan's tree puts it in.
        A move pairs with ApplyResult.moved where both of its folders are known, else in folder order, and moves the
        site's TeamFeed row in place, keeping who added it and when, as move_team_site does; every other arrival
        makes a row, added by the applier, and every other departure deletes one. All moves and arrivals go before
        any departure."""
        rows = defaultdict(dict)
        for row in TeamFeed.objects.filter(team_id=self.team.pk).order_by("pk"):
            rows[row.feed_id][row.team_folder_id] = row
        after = defaultdict(set)

        def walk(items, path):
            folder_id = self._final_id(path)
            for item in items:
                if isinstance(item, dict):
                    for title, inner in item.items():
                        walk(inner, path + (title,))
                else:
                    after[item].add(folder_id)

        walk(self.plan.folders, ())
        paired = self._moved_pairs()
        moving, arriving_rows, departing = [], [], []
        for feed_id in sorted(set(rows) | set(after)):
            before_ids = set(rows[feed_id])
            leaving = sorted(before_ids - after[feed_id])
            arriving = sorted(after[feed_id] - before_ids)
            for from_id, to_id in paired.get(feed_id, []):
                if from_id in leaving and to_id in arriving:
                    moving.append((rows[feed_id][from_id], to_id))
                    leaving.remove(from_id)
                    arriving.remove(to_id)
            while leaving and arriving:
                moving.append((rows[feed_id][leaving.pop(0)], arriving.pop(0)))
            arriving_rows += [(feed_id, folder_id) for folder_id in arriving]
            departing += [rows[feed_id][folder_id] for folder_id in leaving]
        for row, to_id in moving:
            from_id = row.team_folder_id
            row.team_folder_id = to_id
            row.save(update_fields=["team_folder"])
            self.placements[(to_id, row.feed_id)] = row.pk
            self.changes["placements_moved"].append(
                {"id": row.pk, "feed_id": row.feed_id, "from_folder_id": from_id, "to_folder_id": to_id}
            )
        for feed_id, folder_id in arriving_rows:
            row = TeamFeed.objects.create(
                team=self.team, team_folder_id=folder_id, feed_id=feed_id, added_by=self.user
            )
            self.placements[(folder_id, feed_id)] = row.pk
            self.changes["placements_added"].append(
                {"id": row.pk, "folder_id": folder_id, "feed_id": feed_id}
            )
        for row in departing:
            self.changes["placements_deleted"].append(
                {"id": row.pk, "folder_id": row.team_folder_id, "feed_id": row.feed_id}
            )
            row.delete()

    def _moved_pairs(self):
        """{feed id: [(from folder id, to folder id)]} of the plan's moves whose two folders are known, a folder the
        plan merges away or removes by its path before the run."""
        dropped = {
            tuple(entry["old"]): self.scope.folder_ids[tuple(entry["old"])] for entry in self.plan.merged
        }
        dropped.update({tuple(path): self.scope.folder_ids[tuple(path)] for path in self.plan.removed})
        pairs = defaultdict(list)
        for feed_id, from_path, to_path in self.plan.moved:
            if to_path is None:
                continue
            from_id = self.final_ids.get(tuple(from_path), dropped.get(tuple(from_path)))
            to_id = self.final_ids.get(tuple(to_path))
            if from_id is not None and to_id is not None:
                pairs[feed_id].append((from_id, to_id))
        return pairs

    def _delete_folders(self):
        """Row 4: every folder the plan merges away or removes is deleted, whatever order the plan lists them in.

        First each merge gives the merged folder's assignees, those who have left included, to the folder that takes
        them (_takers): the folder it merges into, or, when that one leaves in this plan too, the folder that one merges
        into, and so on to a folder that stays. Nobody already assigned there is given again, and the rows made are
        recorded. A merge whose chain ends at a removed folder, or at a new folder the plan dropped as empty, gives
        nobody anything. The folder a merge goes into is told by its key in the plan (ApplyResult.merged "into_key"),
        never by a path, so assignees never go to a folder that merely ends where another stood. Each leaving folder's
        notification rule goes to the same folder, or with the folder (_carry_rules).

        Then each leaving folder is deleted, every leaving folder inside it first, and checked empty of sites and
        folders as it goes; one that still holds a site or a folder that stays is a fault that rolls the whole apply
        back, never a cascade."""
        merged_into = {
            self.scope.folder_ids[tuple(entry["old"])]: self._key_id(entry["into_key"])
            for entry in self.plan.merged
        }
        removed = {self.scope.folder_ids[tuple(path)] for path in self.plan.removed}
        takers = self._takers(merged_into, removed)
        for folder_id in merged_into:
            if takers[folder_id] is not None:
                self._give_assignees(folder_id, takers[folder_id])
        self._carry_rules(takers)
        self._carry_schedules(takers)
        # reorganize.py: deepest first in the tree as row 2 left it, where a leaving folder is still where it was and
        # only the folders that stay have moved out of it.
        for folder_id in sorted(takers, key=lambda leaving_id: (-len(self._path_of(leaving_id)), leaving_id)):
            self._delete_empty(folder_id, takers[folder_id])

    def _key_id(self, key):
        """The id of the folder a plan's key names: the team's top level folder, an existing folder by the id the
        scope read under the lock gives its key, or a folder row 1 made. None for a new folder the plan dropped.
        """
        if key == ROOT_KEY:
            return self.scope.root_id
        if key in self.key_ids:
            return self.key_ids[key]
        return self.new_key_ids.get(key)

    def _takers(self, merged_into, removed):
        """{leaving folder id: the id of the folder that takes its assignees, or None}: a merged folder's chain of
        merges followed to a folder that stays, None where it ends at a folder removed or never made, and None for a
        removed folder."""
        takers = {}
        for folder_id in list(merged_into) + sorted(removed):
            taker, seen = folder_id, set()
            while taker in merged_into and taker not in seen:
                seen.add(taker)
                taker = merged_into[taker]
            takers[folder_id] = None if taker is None or taker in removed or taker in seen else taker
        return takers

    def _give_assignees(self, folder_id, into_id):
        assigned = list(
            TeamFolderMember.objects.filter(team_folder_id=folder_id, kind=TeamFolderMember.KIND_ASSIGNED)
            .order_by("pk")
            .values_list("user_id", flat=True)
        )
        already = set(
            TeamFolderMember.objects.filter(
                team_folder_id=into_id, kind=TeamFolderMember.KIND_ASSIGNED, user_id__in=assigned
            ).values_list("user_id", flat=True)
        )
        given = [user_id for user_id in assigned if user_id not in already]
        TeamFolderMember.objects.bulk_create(
            [
                TeamFolderMember(team_folder_id=into_id, user_id=user_id, kind=TeamFolderMember.KIND_ASSIGNED)
                for user_id in given
            ]
        )
        if given:
            self.changes["assignees_moved"].append(
                {"from_folder_id": folder_id, "to_folder_id": into_id, "user_ids": given}
            )

    def _carry_rules(self, takers):
        """Each leaving folder's notification rule, in the order _takers lists the folders, goes where its assignees
        go: to the folder that takes them, while that folder has no rule of its own, one moved there before included,
        since a place has one rule. Otherwise, the rule of a folder merged into one with a rule, or of a folder removed
        or whose chain of merges ends at none, goes with its folder. The record keeps each rule whole as it was before
        the run (apps/team/notify_places.py rule_records), its chosen teammates and every choice on it with it, under
        rules_moved with the folder it went to, or under rules_removed, so the undo makes it again. A team that has
        never had a rule reads nothing."""
        if not has_had_rules(self.team):
            return
        records = rule_records(
            TeamNotificationRule.objects.filter(team_id=self.team.pk, team_folder_id__in=list(takers))
        )
        if not records:
            return
        by_folder = {record["team_folder_id"]: record for record in records}
        holders = set(
            TeamNotificationRule.objects.filter(
                team_id=self.team.pk,
                team_folder_id__in=[taker for taker in takers.values() if taker is not None],
            ).values_list("team_folder_id", flat=True)
        )
        for folder_id, into_id in takers.items():
            record = by_folder.get(folder_id)
            if record is None:
                continue
            if into_id is None or into_id in holders:
                self.changes["rules_removed"].append(record)
                continue
            TeamNotificationRule.objects.filter(pk=record["id"]).update(team_folder_id=into_id)
            holders.add(into_id)
            self.changes["rules_moved"].append({"rule": record, "to_folder_id": into_id})
        rules_changed(self.team.pk)

    def _carry_schedules(self, takers):
        """Carry each leaving folder's schedule onto the folder it merges into when that target has no schedule of
        its own, and record moved/removed schedules so undo puts them back. Zero queries when schedules_since is None.
        """
        if self.team.schedules_since is None:
            return
        from apps.team.models import TeamSchedule
        from apps.team.schedules import schedule_records

        records = schedule_records(
            TeamSchedule.objects.filter(team_id=self.team.pk, team_folder_id__in=list(takers))
        )
        if not records:
            return
        by_folder = {record["team_folder_id"]: record for record in records}
        holders = set(
            TeamSchedule.objects.filter(
                team_id=self.team.pk,
                team_folder_id__in=[taker for taker in takers.values() if taker is not None],
            ).values_list("team_folder_id", flat=True)
        )
        for folder_id, into_id in takers.items():
            record = by_folder.get(folder_id)
            if record is None:
                continue
            if into_id is None or into_id in holders:
                self.changes["schedules_removed"].append(record)
                continue
            TeamSchedule.objects.filter(pk=record["id"]).update(team_folder_id=into_id)
            holders.add(into_id)
            self.changes["schedules_moved"].append({"schedule": record, "to_folder_id": into_id})
        Team.bump_notifications_version(self.team.pk)

    def _delete_empty(self, folder_id, into_id):
        if (
            TeamFeed.objects.filter(team_folder_id=folder_id).exists()
            or TeamFolder.objects.filter(parent_id=folder_id).exists()
        ):
            raise PlanError("Team folder %s still holds a site or a folder" % folder_id)
        TeamFolder.objects.filter(pk=folder_id, team_id=self.team.pk).delete()
        self.changes["folders_deleted"].append({"id": folder_id, "into_id": into_id})

    def _mute(self):
        """Row 5: each site the plan mutes that the team follows actively, muted for good as mute_team_site in
        apps/team/site_settings.py mutes it, with the applier as who muted it."""
        subscriptions = {
            subscription.feed_id: subscription
            for subscription in UserSubscription.objects.filter(
                user_id=self.team.owner_id, feed_id__in=list(self.plan.mute_feed_ids), active=True
            )
        }
        for feed_id in self.plan.mute_feed_ids:
            if feed_id in subscriptions:
                mute_for_team(self.team.pk, subscriptions[feed_id], self.user)
                self.changes["muted"].append({"feed_id": feed_id})

    def _unsubscribe(self):
        """Row 6: the team stops following each site the plan unsubscribes, whose placements row 3 took out. The
        owner's subscription ends unless a folder of the owner's own files the site, when it stays theirs, and the
        site's own notification rule goes, kept whole under rules_removed for the undo (end_unplaced_sites). Returns
        the feed ids whose subscription ended."""
        unplaced = end_unplaced_sites(self.team, list(self.plan.unsubscribe_feed_ids))
        for feed_id in self.plan.unsubscribe_feed_ids:
            self.changes["unsubscribed"].append(
                {"feed_id": feed_id, "owner_keeps": feed_id not in unplaced.ended_feed_ids}
            )
        self.changes["rules_removed"].extend(unplaced.rules)
        return unplaced.ended_feed_ids

    def _follow_added(self):
        """Row 7: the owner follows each added site as the team, whose placement row 3 made: the subscription made, or
        unmuted with its TeamSiteMute gone, as add_team_site does (follow_team_sites). Returns, for each whose
        subscription started, (feed, whether it was made, allow_skip_resync), for the setup the record keeps for after
        the commit (queue_left_work)."""
        feeds = [self.add_feeds[feed_id] for _, feed_id, _ in self.plan.added]
        started = []
        for (_, feed_id, to_path), (feed, created, began) in zip(
            self.plan.added, follow_team_sites(self.team, feeds)
        ):
            self.changes["added"].append(
                {
                    "feed_id": feed_id,
                    "placement_id": self.placements[(self._final_id(to_path), feed_id)],
                    "made": created,
                    "unmuted": began and not created,
                }
            )
            if began:
                # reorganize.py: as UserSubscription.add_subscription decides it for an Archive account, which every
                # owner of an active team is, read before the owner's subscription changed.
                started.append((feed, created, feed.active_premium_subscribers != 0))
        return started

    def _give_icons(self):
        """Row 8: each icon the plan gives a folder, still one the picker offers, on a folder that shows no icon read
        under the lock, so none a teammate chose is replaced."""
        entries = {
            entry.get("id"): entry for entry in self.proposal.get("icons") or [] if isinstance(entry, dict)
        }
        for icon_id, path in self.plan.icons:
            entry = entries.get(icon_id)
            if entry is None or not folder_icons.is_allowed(entry):
                continue
            folder = TeamFolder.objects.get(pk=self._final_id(path))
            if (
                TeamFolder.icon_json(*(getattr(folder, field) for field in TeamFolder.ICON_FIELDS))
                is not None
            ):
                continue
            icon = {
                "icon_type": "preset",
                "icon_data": entry["icon"],
                "icon_color": entry["color"],
                "icon_set": entry["set"],
            }
            if put_folder_icon(folder, icon):
                self.changes["icons"].append({"folder_id": folder.pk, "icon": icon})

    def _record(self, ended_feed_ids, started):
        """Row 9: folders_version raised once, the record with `before`, `changes` and the work left for after the
        commit (the recounts of `ended_feed_ids` and the setup of `started`, queued once it commits and again by the
        hourly task while any is left, queue_left_work), one Activity entry, the team's sites indexed for search once
        the change commits, and the result and record kept on the proposal while this apply's claim holds it, so a
        process that ends after the commit leaves it for settle() to find applied."""
        Team.bump_folders_version(self.team.pk)
        now = datetime.datetime.now()
        self.record = TeamReorganization.objects.create(
            team=self.team,
            actor=self.user,
            proposal_id=str(self.proposal_doc.id),
            owner_id=self.team.owner_id,
            created_date=now,
            expire_date=now + datetime.timedelta(days=TeamReorganization.KEEP_DAYS),
            before=self.before,
            changes=self.changes,
            pending_work=_left_work(None, ended_feed_ids, started, now),
        )
        record_id = self.record.pk
        transaction.on_commit(lambda: self._work_left(record_id))
        plan = self.plan
        counts = {
            "moved": len(plan.moved),
            "copied": len(plan.copied),
            "folders_created": len(plan.created),
            "folders_changed": len(plan.path_changes),
            "folders_merged": len(plan.merged),
            "folders_removed": len(plan.removed),
            "muted": len(self.changes["muted"]),
            "unsubscribed": len(plan.unsubscribe_feed_ids),
            "added": len(plan.added),
            "icons": len(self.changes["icons"]),
        }
        in_play = self.proposal_doc.in_play()
        self.result = dict(
            counts,
            skipped=self._skipped(),
            suggested=len(in_play.get("adds") or []),
            suggested_rejected=_turned_down(in_play, self.decisions),
            redirected=plan.redirected,
        )
        # reorganize.py: the notification rules it moved or removed are counted in its Activity entry alone
        # (media/js/newsblur/reader/reader_team.js activity_message words them), not in the apply's answer.
        rule_counts = {kind: len(self.changes[kind]) for kind in RULE_CHANGE_KINDS if self.changes[kind]}
        TeamActivity.log(
            self.team,
            self.user,
            ACTION,
            reorganization_id=self.record.pk,
            proposal_id=str(self.proposal_doc.id),
            made_by=self.proposal_doc.started_by,
            **counts,
            **rule_counts,
        )
        index_search_on_commit(self.team.pk)
        MReorganizeProposal.objects(
            id=self.proposal_doc.id, status=APPLYING, apply_claim=self.claim
        ).update_one(set__result=self.result, set__reorganization_id=self.record.pk)

    def _skipped(self):
        """The plan's skipped items, an item the engine skipped as INVALID for naming a folder key whose folder is
        not the one its run stored (same_team_keys), or a new folder made inside one, as FOLDER_CHANGED."""
        entries = defaultdict(list)
        for section in SECTIONS:
            for entry in self.proposal.get(section) or []:
                if isinstance(entry, dict):
                    entries[entry.get("id")].append(entry)
        skipped = []
        for item in self.plan.skipped:
            reason = item["reason"]
            if reason == INVALID and any(
                _names_any(entry, self.dropped_keys) for entry in entries.get(item["id"], [])
            ):
                reason = FOLDER_CHANGED
            skipped.append({"id": item["id"], "reason": reason})
        return skipped

    def _final_id(self, path):
        folder_id = self.final_ids.get(tuple(path))
        if folder_id is None:
            raise PlanError("No team folder at %s" % (list(path),))
        return folder_id

    def finish(self):
        """The proposal moved on to applied, by this apply's own claim, the team's other owners and managers told, and
        the answer."""
        MReorganizeProposal.objects(
            id=self.proposal_doc.id, status=APPLYING, apply_claim=self.claim
        ).update_one(
            set__status=APPLIED,
            set__result=self.result,
            set__reorganization_id=self.record.pk,
            set__updated_date=datetime.datetime.now(),
        )
        self.proposal_doc.reload()
        tell_others(self.team.pk, self.proposal_doc.id, self.user, by=self.user)
        return {"code": APPLIED_CODE, "result": self.result, "folders": resolve_folders(self.user).tree}


def undo_team_reorganization(seat, reorganization_id):
    """Undo the team's reorganization `reorganization_id` (TeamReorganization) as the holder of `seat`, read on this
    request: every item the run changed goes back to its value in the record's `before`, over whatever a teammate did
    to that same item since, and every item the run did not change stays as teammates left it, within the limits of
    the team reorganization design (section 4).

    Returns {"code": UNDONE_CODE, "outcome": {"put_back", "replaced", "left", "left_items", "renamed"}}, or {"code": a
    refusal}: NOT_ALLOWED, TEAM_INACTIVE or TEAM_MOVING (lock_folder_change), UNDO_NOT_FOUND, ALREADY_UNDONE,
    UNDO_EXPIRED, HANDED_OVER or SUPERSEDED. A refusal changes nothing. Only a fault raises, and it rolls every write
    back, so the record can be undone again."""
    run = _TeamUndo()
    with transaction.atomic():
        refusal = run.begin(seat, reorganization_id)
        if refusal:
            return {"code": refusal}
        run.change()
    return run.finish()


def undo_team_proposal(user, seat, proposal_doc):
    """POST /reorganize/undo of a team's proposal, which apps/reorganize/apply.py undo_proposal hands over here: the
    team's undo of the proposal's record (undo_team_reorganization) by `user` through `seat`, their seat on its team as
    their request read it. Returns its answer, with "folders", the undoer's own folders with the team's merged in, once
    undone. A proposal that names no record, one never applied or one whose apply is not settled yet
    (apps/reorganize/team_proposals.py settle), is refused UNDO_NOT_FOUND, as a record that is gone is."""
    if proposal_doc.reorganization_id is None:
        return {"code": UNDO_NOT_FOUND}
    undone = undo_team_reorganization(seat, proposal_doc.reorganization_id)
    if undone["code"] == UNDONE_CODE:
        # reorganize.py: the seat `user` kept for this request names the team's folders as they were before the undo.
        forget_site_accounts(user)
        undone["folders"] = resolve_folders(user).tree
    return undone


def _kept_refusal(record, team_owner_id, now):
    """UNDO_EXPIRED for a record past its days at `now`, HANDED_OVER for one applied while the team had another owner
    than `team_owner_id`, or None. The undo asks it under the team row lock (_TeamUndo.begin), and standing_undo()
    without it."""
    if record.expire_date <= now:
        return UNDO_EXPIRED
    if record.owner_id is None or record.owner_id != team_owner_id:
        return HANDED_OVER
    return None


def standing_undo(team):
    """The reorganization of `team`'s folders an undo would take now, or None: the team's newest reorganization not
    undone, the only one an undo takes (SUPERSEDED), while it is within its days and the team has the owner it had at
    the apply (_kept_refusal), and while the team takes any change of its folders: active, with an owner, and no hand
    over moving it (apps/team/sites.py team_change_refusal, which lock_folder_change asks first). So an applied
    reorganization can be undone exactly when it is this one, by the owner or a manager, which the caller asks.

    reorganize.py: one query, and one more for a hand over under way (team_moving) only when there is a reorganization
    to offer. It is made without the team row lock, so it is advice for what a client offers: the undo asks again
    under the lock. `team` is the team's row as the caller's request read it. It reads the record's columns a client
    is shown (created_date, expire_date, owner and actor with the actor's username, None for an account deleted since)
    and never before or changes (TeamReorganization in apps/team/models.py)."""
    record = (
        TeamReorganization.objects.filter(team_id=team.pk, undone_date__isnull=True)
        .select_related("actor")
        .only("id", "created_date", "expire_date", "owner", "actor", "actor__username")
        .order_by("-created_date", "-pk")
        .first()
    )
    if record is None or _kept_refusal(record, team.owner_id, datetime.datetime.now()):
        return None
    if team_change_refusal(team):
        return None
    return record


class _TeamUndo(_TeamChange):
    """One undo of a team's reorganization, in the order undo_team_reorganization() runs it: begin(), change(),
    finish().

    What it counts is each folder and each site the run changed, once: put back when every change the run made to it
    is back as it was before the run, replaced when it was put back over a value a teammate set since (one that
    differed both from what the run left and from what was there before), and left, with the first reason found,
    when some change of the run's to it is not put back."""

    def __init__(self):
        self.committed = False
        self.things = {}
        self.renamed = []
        self.followed_again = []
        self.ended_feed_ids = []
        # reorganize.py: the notification rules of the sites this undo takes out of the team's folders (_end_added).
        self.rules_removed = 0

    def begin(self, seat, reorganization_id):
        """Lock the team row, read the seat again under it, then the record, then the team's folders as they are now.
        Returns a refusal, or None to go on."""
        team, seat, refusal = lock_folder_change(seat)
        if refusal:
            return refusal
        if not seat.is_manager:
            return NOT_ALLOWED
        record = TeamReorganization.objects.filter(pk=reorganization_id, team_id=team.pk).first()
        if record is None:
            return UNDO_NOT_FOUND
        if record.undone_date is not None:
            return ALREADY_UNDONE
        refusal = _kept_refusal(record, team.owner_id, datetime.datetime.now())
        if refusal:
            return refusal
        newest = (
            TeamReorganization.objects.filter(team_id=team.pk, undone_date__isnull=True)
            .order_by("-created_date", "-pk")
            .values_list("pk", flat=True)
            .first()
        )
        if newest != record.pk:
            return SUPERSEDED
        self.team, self.seat, self.user = team, seat, seat.user
        moment = read_team(team.pk, self.user)
        if moment.refusal:
            return moment.refusal
        self.record, self.scope = record, moment.scope
        return None

    # Counting

    def _put_back(self, kind, thing_id, replaced=False):
        thing = self.things.setdefault((kind, thing_id), {"left": None, "replaced": False})
        thing["replaced"] = thing["replaced"] or replaced

    def _left(self, kind, thing_id, reason):
        thing = self.things.setdefault((kind, thing_id), {"left": None, "replaced": False})
        thing["left"] = thing["left"] or reason

    def _is_left(self, kind, thing_id):
        return bool(self.things.get((kind, thing_id), {}).get("left"))

    # The changes, steps 1 to 8 of the design's "Order, one transaction"

    def change(self):
        """Every change of the undo to the team's tables, steps 1 to 8 in order, each folder and site the record names
        found by its id, never by where it is."""
        record = self.record
        self.before, self.changes = record.before or {}, record.changes or {}
        self.before_folders = {folder["id"]: folder for folder in self.before.get("folders", [])}
        self.before_sites = {site["feed_id"]: site for site in self.before.get("sites", [])}
        self.left_out = set(self.scope.left_out)
        self.now = {
            row["id"]: row
            for row in TeamFolder.objects.filter(team_id=self.team.pk).values("id", "parent_id", "title")
        }
        seats = team_seats(self.team)
        self.seat_user_ids = [user_id for user_id, _, _ in seats]
        usernames = [username for _, username, _ in seats]
        # reorganize.py: the first callback once the undo commits, as in the apply.
        transaction.on_commit(lambda: self._committed(usernames))
        self._make_folders_again()
        self._places_back()
        self._placements_back()
        self._assignees_back()
        self._sites_back()
        self._rules_back()
        self._schedules_back()
        self._icons_back()
        self._delete_made_folders()
        self._record()

    def _exists(self, folder_id):
        """Whether the folder is there once step 1 has made folders again."""
        return folder_id in self.now or folder_id in self.made_again

    def _make_folders_again(self):
        """Step 1: each folder `before` has that is gone now and that the run merged away or removed, or whose place
        the run changed, and each folder `before` has inside one of those that is gone too, parents first, with its
        id, its columns and its people rows, those of people who have left included. One whose parent is not covered
        now, or is gone and not made again, is left (not_covered, folder_gone). Each is made under a placeholder
        title, and step 2 gives it its title."""
        changed_ids = {change["id"] for change in self.changes.get("folders_changed", [])}
        deleted_ids = {deleted["id"] for deleted in self.changes.get("folders_deleted", [])}
        self.made_again = {}
        user_ids = {
            person["user_id"]
            for folder in self.before_folders.values()
            for person in folder.get("people", [])
        } | {folder.get("created_by_id") for folder in self.before_folders.values()}
        existing_users = set(User.objects.filter(pk__in=user_ids - {None}).values_list("pk", flat=True))
        for folder_id in self.before.get("covered", []):
            folder = self.before_folders.get(folder_id)
            if folder is None or folder["parent_id"] is None or folder_id in self.now:
                continue
            parent_id = folder["parent_id"]
            run_changed = folder_id in changed_ids or folder_id in deleted_ids
            if not run_changed and parent_id not in self.made_again:
                continue
            if parent_id not in self.now and parent_id not in self.made_again:
                self._left("folder", folder_id, FOLDER_GONE)
                continue
            if parent_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            # reorganize.py: a TeamFolder id is never given twice, so one taken can only be a fault of the database;
            # the folder is then left, and the rest goes on.
            if TeamFolder.objects.filter(pk=folder_id).exists():
                self._left("folder", folder_id, FOLDER_GONE)
                continue
            placeholder = PLACEHOLDER_TITLE % uuid.uuid4().hex
            TeamFolder.objects.create(
                pk=folder_id,
                team=self.team,
                parent_id=parent_id,
                title=placeholder,
                read_mode=folder["read_mode"],
                read_mode_since=_moment(folder["read_mode_since"]),
                audience=folder["audience"],
                created_by_id=folder.get("created_by_id")
                if folder.get("created_by_id") in existing_users
                else None,
                created_date=_moment(folder["created_date"]),
                **{field: folder[field] for field in TeamFolder.ICON_FIELDS},
            )
            TeamFolderMember.objects.bulk_create(
                [
                    TeamFolderMember(
                        team_folder_id=folder_id,
                        user_id=person["user_id"],
                        kind=person["kind"],
                        created_date=_moment(person["created_date"]),
                    )
                    for person in folder.get("people", [])
                    if person["user_id"] in existing_users
                ]
            )
            self.made_again[folder_id] = [parent_id, placeholder]
            if run_changed:
                # reorganize.py: a folder the run merged away or removed is put back as the run left it gone; one a
                # teammate deleted since was replaced.
                self._put_back("folder", folder_id, replaced=folder_id not in deleted_ids)

    def _places_back(self):
        """Step 2: each folder made again, and each folder whose place the run changed that is still there and
        covered, goes to its parent and title before the run, over a teammate's later rename or move, newest change
        first among folders as deep, a title freed before it is taken and a swap through a placeholder
        (_FolderPlaces, which the apply's row 2 uses too). A title a folder the run did not change holds now takes the
        first free number in brackets, and is listed in `renamed`. All the steps go in one TeamPathMove for every seat
        (apps/team/folders.py record_path_moves)."""
        state = {
            folder_id: [row["parent_id"], row["title"]]
            for folder_id, row in self.now.items()
            if row["parent_id"] is not None
        }
        for folder_id, place in self.made_again.items():
            state[folder_id] = list(place)
        self.places = _FolderPlaces(state)
        newest, run_left = {}, {}
        for index, change in enumerate(self.changes.get("folders_changed", [])):
            newest[change["id"]] = index
            run_left[change["id"]] = [change["after"]["parent_id"], change["after"]["title"]]
        wanted = {
            folder_id: [place[0], self.before_folders[folder_id]["title"]]
            for folder_id, place in self.made_again.items()
        }
        for folder_id in newest:
            if folder_id in self.made_again or folder_id not in self.now:
                continue
            if folder_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            parent_id = self.before_folders[folder_id]["parent_id"]
            if not self._exists(parent_id):
                self._left("folder", folder_id, FOLDER_GONE)
                continue
            if parent_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            target = [parent_id, self.before_folders[folder_id]["title"]]
            replaced = state[folder_id] != run_left[folder_id] and state[folder_id] != target
            self._put_back("folder", folder_id, replaced)
            if state[folder_id] != target:
                wanted[folder_id] = target
        self._leave_folders_going_inside_themselves(wanted)
        depth = {folder_id: self._before_depth(folder_id) for folder_id in wanted}
        pending = sorted(
            wanted, key=lambda folder_id: (depth[folder_id], -newest.get(folder_id, -1), folder_id)
        )
        self._number_titles(wanted, pending)
        steps = self.places.move(wanted, pending)
        if steps:
            record_path_moves(self.team, self.seat_user_ids, [step.paths for step in steps])

    def _leave_folders_going_inside_themselves(self, wanted):
        """A folder whose folder before the run would be inside it once the undo has put every other folder back, as
        when a teammate moved that folder into it since, stays where it is, left as would_cycle, and the rest of the
        undo goes on. It is worked out on the places the undo leaves, one folder at a time, since a folder above that
        the undo also moves back may take itself out of the way, and leaving one folder where it is changes where the
        others end. A folder made again is never one: it goes under the folder it was in, which is not inside it.
        """
        while True:
            places = dict(self.places.state)
            places.update(wanted)
            looping = next(
                (
                    folder_id
                    for folder_id in sorted(wanted)
                    if folder_id not in self.made_again and _within(places, wanted[folder_id][0], folder_id)
                ),
                None,
            )
            if looping is None:
                return
            del wanted[looping]
            self._left("folder", looping, WOULD_CYCLE)

    def _before_depth(self, folder_id):
        depth = 0
        while folder_id in self.before_folders and self.before_folders[folder_id]["parent_id"] is not None:
            depth += 1
            folder_id = self.before_folders[folder_id]["parent_id"]
        return depth

    def _number_titles(self, wanted, pending):
        """Limit 4: a folder whose old title a folder the undo does not move holds in that parent now, without regard
        to case, takes its old title with the first free number in brackets, "Design (2)"."""
        taken = defaultdict(set)
        for folder_id, (parent_id, title) in self.places.state.items():
            if folder_id not in wanted:
                taken[parent_id].add(title.lower())
        for folder_id in pending:
            parent_id, title = wanted[folder_id]
            if title.lower() in taken[parent_id]:
                number = 2
                while _numbered(title, number).lower() in taken[parent_id]:
                    number += 1
                title = _numbered(title, number)
                wanted[folder_id] = [parent_id, title]
                self.renamed.append({"folder_id": folder_id, "title": title})
            taken[parent_id].add(title.lower())

    def _placements_back(self):
        """Step 3: each site whose placements the run changed, an unsubscribed and an added site's included, gets
        exactly its placements in `before` back, over a teammate's later move, copy or removal: a row the run moved
        goes back in place, a row the run deleted is made again with its id, and every other row of the site in a
        covered folder is deleted. Left as it is: a site that is not there any more, deleted or merged into another
        feed since, and one the team stopped following since whose following the run did not change (left_team); a
        site in a folder that is not covered now, or that would go into one (not_covered); and one whose folder before
        is gone (folder_gone). A folder made again gets back its placements of the sites the team still follows,
        except a site in a folder that is not covered now, which stays only where it is (not_covered). The writes go
        site by site (_place)."""
        rows = list(TeamFeed.objects.filter(team_id=self.team.pk).order_by("pk"))
        now_by_feed = defaultdict(list)
        for row in rows:
            now_by_feed[row.feed_id].append(row)
        self.followed_before_undo = set(now_by_feed)
        before_by_feed = defaultdict(list)
        for placement in self.before.get("placements", []):
            before_by_feed[placement["feed_id"]].append(placement)
        run_left = self._run_left_placements()
        changes = self.changes
        self.unsubscribed = {entry["feed_id"]: entry for entry in changes.get("unsubscribed", [])}
        run_sites = sorted(
            {
                entry["feed_id"]
                for kind in ("placements_moved", "placements_added", "placements_deleted")
                for entry in changes.get(kind, [])
            }
            | set(self.unsubscribed)
            | {entry["feed_id"] for entry in changes.get("added", [])}
        )
        # reorganize.py: a feed deleted since is gone, and so is one merged into another since, whose row the merge
        # deleted (apps/rss_feeds/models.py merge_feeds), so neither gets a row it would name.
        present = set(Feed.objects.filter(pk__in=run_sites).values_list("pk", flat=True))
        sites = []
        for feed_id in run_sites:
            now_rows, targets = now_by_feed[feed_id], before_by_feed[feed_id]
            reason = self._placements_refusal(feed_id, now_rows, targets, present)
            if reason:
                self._left("site", feed_id, reason)
                continue
            replaced = {(row.pk, row.team_folder_id) for row in now_rows} != run_left[feed_id] and {
                (row.pk, row.team_folder_id) for row in now_rows
            } != {(target["id"], target["team_folder_id"]) for target in targets}
            self._put_back("site", feed_id, replaced)
            sites.append((now_rows, targets))
        followed_after = self.followed_before_undo | {
            feed_id for feed_id in self.unsubscribed if not self._is_left("site", feed_id)
        }
        folders_back = []
        for placement in self.before.get("placements", []):
            feed_id = placement["feed_id"]
            if (
                placement["team_folder_id"] not in self.made_again
                or feed_id in run_sites
                or feed_id not in followed_after
            ):
                continue
            if feed_id in self.scope.pinned:
                # reorganize.py: limit 1: a site a teammate put in a folder that is not covered since stays only there,
                # so nobody outside that folder's audience is shown it in a folder made again.
                self._left("site", feed_id, NOT_COVERED)
                continue
            folders_back.append(placement)
        self._place(sites, folders_back)

    def _placements_refusal(self, feed_id, now_rows, targets, present):
        """Why a site's placements stay as they are, or None to put them back. `present` holds the run's sites that
        are still there."""
        if feed_id not in present:
            return LEFT_TEAM
        if feed_id in self.scope.pinned:
            return NOT_COVERED
        if any(target["team_folder_id"] in self.left_out for target in targets):
            return NOT_COVERED
        if any(not self._exists(target["team_folder_id"]) for target in targets):
            return FOLDER_GONE
        if not now_rows and feed_id not in self.unsubscribed:
            return LEFT_TEAM
        return None

    def _run_left_placements(self):
        """{feed id: {(TeamFeed id, folder id)}} as the run left each site's placements, from `before` and the run's
        placement changes."""
        placements = {placement["id"]: placement for placement in self.before.get("placements", [])}
        left = {
            row_id: (placement["feed_id"], placement["team_folder_id"])
            for row_id, placement in placements.items()
        }
        for moved in self.changes.get("placements_moved", []):
            left[moved["id"]] = (moved["feed_id"], moved["to_folder_id"])
        for added in self.changes.get("placements_added", []):
            left[added["id"]] = (added["feed_id"], added["folder_id"])
        for deleted in self.changes.get("placements_deleted", []):
            left.pop(deleted["id"], None)
        by_feed = defaultdict(set)
        for row_id, (feed_id, folder_id) in left.items():
            by_feed[feed_id].add((row_id, folder_id))
        return by_feed

    def _place(self, sites, folders_back):
        """Write step 3, one site of `sites`, (its rows now, its placements in `before`), at a time.

        Every row of the site that is not already where `before` has it is taken out first, a departure and a row
        going back to another folder alike, and then each placement of `before` not in place is made with its row's
        id, who added it and when. So no placement ever meets another row of its site in its folder (TeamFeed's
        unique_together), whatever order the rows are in and wherever a teammate left them, two rows that traded
        folders included. Nothing holds a TeamFeed row by its id, no foreign key names one, so a row taken out and made
        again with its id and fields is the row it was; and inside the undo's one transaction nobody sees the site in
        fewer folders for a moment. Then `folders_back`, the placements of the folders made again for the sites the
        team still follows, each in a folder that was empty."""
        added_by = {placement["added_by_id"] for _, targets in sites for placement in targets} | {
            placement["added_by_id"] for placement in folders_back
        }
        existing_users = set(User.objects.filter(pk__in=added_by - {None}).values_list("pk", flat=True))
        for now_rows, targets in sites:
            in_place = {(placement["id"], placement["team_folder_id"]) for placement in targets}
            staying = set()
            for row in now_rows:
                if (row.pk, row.team_folder_id) in in_place:
                    staying.add(row.pk)
                else:
                    row.delete()
            for placement in targets:
                if placement["id"] not in staying:
                    self._make_placement(placement, existing_users)
        for placement in folders_back:
            self._make_placement(placement, existing_users)

    def _make_placement(self, placement, existing_users):
        """A placement of `before` made again with its row's id, who added it and when."""
        fields = dict(
            team=self.team,
            team_folder_id=placement["team_folder_id"],
            feed_id=placement["feed_id"],
            added_by_id=placement["added_by_id"] if placement["added_by_id"] in existing_users else None,
            created_date=_moment(placement["created_date"]),
        )
        # reorganize.py: a TeamFeed id is never given twice, but a row can move to another site's feed when its site
        # is merged into another (TeamFeed.switch_feed), so a row made again whose id another site's row holds is made
        # with a new id.
        if not TeamFeed.objects.filter(pk=placement["id"]).exists():
            fields["pk"] = placement["id"]
        TeamFeed.objects.create(**fields)

    def _assignees_back(self):
        """Step 4: the assignment rows a merge gave the folder it merged into are removed, over a teammate's later
        change to those same people's assignment there. Someone else a teammate assigned there since stays."""
        for moved in self.changes.get("assignees_moved", []):
            folder_id = moved["to_folder_id"]
            if not self._exists(folder_id):
                self._put_back("folder", folder_id)
                continue
            if folder_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            removed, _ = TeamFolderMember.objects.filter(
                team_folder_id=folder_id, kind=TeamFolderMember.KIND_ASSIGNED, user_id__in=moved["user_ids"]
            ).delete()
            self._put_back("folder", folder_id, replaced=removed < len(moved["user_ids"]))

    def _sites_back(self):
        """Step 5: mutes, unsubscribes and adds back, in the run's order, a site becoming active again only while the
        team has room, counted as they go (TeamSites), the rest muted and left as site_limit. The room counts as freed
        only the places this step frees: the subscriptions to the run's adds that end or go back to muted
        (_frees_place). A site in a folder that is not covered now keeps its mute as it is (not_covered)."""
        owner_id = self.team.owner_id
        self.team_sites_after = set(
            TeamFeed.objects.filter(team_id=self.team.pk).values_list("feed_id", flat=True).distinct()
        )
        added = self.changes.get("added", [])
        own_feed_ids = _own_folder_feed_ids(owner_id)
        freeing = [
            entry["feed_id"]
            for entry in added
            if not self._is_left("site", entry["feed_id"])
            and self._frees_place(entry["feed_id"], own_feed_ids)
        ]
        coming_back = [entry["feed_id"] for entry in self.changes.get("muted", [])] + list(self.unsubscribed)
        self.room = TeamSites(self.team.pk).room_for(
            coming_back,
            without_ids=UserSubscription.objects.filter(
                user_id=owner_id, feed_id__in=freeing, active=True
            ).values_list("pk", flat=True),
        )
        for entry in self.changes.get("muted", []):
            feed_id = entry["feed_id"]
            if self._is_left("site", feed_id):
                continue
            if feed_id in self.scope.pinned:
                # reorganize.py: limit 1, for a site the run only muted, which step 3 never looked at.
                self._left("site", feed_id, NOT_COVERED)
                continue
            if feed_id not in self.team_sites_after:
                self._left("site", feed_id, LEFT_TEAM)
                continue
            subscription = UserSubscription.objects.filter(user_id=owner_id, feed_id=feed_id).first()
            if subscription is None:
                # reorganize.py: a team site always has its owner's subscription, so a site without one is one the team
                # no longer follows, however its rows were left.
                self._left("site", feed_id, LEFT_TEAM)
                continue
            replaced = bool(subscription.active or subscription.mute_expires_at)
            self._subscription_back(feed_id, subscription, replaced)
        for feed_id in self.unsubscribed:
            if self._is_left("site", feed_id):
                continue
            self._follow_again(feed_id)
        for entry in added:
            feed_id = entry["feed_id"]
            if self._is_left("site", feed_id):
                continue
            self._end_added(feed_id)

    def _frees_place(self, feed_id, own_feed_ids):
        """Whether undoing the run's add of a site leaves the owner's subscription to it ended or muted (_end_added),
        which frees its place in the team's room when it is active now. One the run made ends unless a team folder
        still holds the site after step 3 or the owner's own folders, `own_feed_ids`, file it (end_unplaced_sites);
        one the owner had before goes back to muted when it was."""
        before = (self.before_sites.get(feed_id) or {}).get("subscription")
        if before is None:
            return feed_id not in self.team_sites_after and feed_id not in own_feed_ids
        return not before.get("active")

    def _subscription_back(self, feed_id, subscription, replaced=False):
        """A site's mute as `before` has it: the owner's subscription's `active` and `mute_expires_at` and its
        TeamSiteMute row, active only while the team has room, else left muted (site_limit)."""
        site = self.before_sites.get(feed_id) or {}
        before = site.get("subscription") or {}
        active = bool(before.get("active"))
        if active and not self.room.admits(feed_id):
            self._left("site", feed_id, SITE_LIMIT)
            return
        subscription.active = active
        subscription.mute_expires_at = _moment(before.get("mute_expires_at"))
        subscription.save(update_fields=["active", "mute_expires_at"])
        self._mute_row_back(feed_id, site.get("mute"))
        self._put_back("site", feed_id, replaced)

    def _mute_row_back(self, feed_id, mute):
        if mute is None:
            TeamSiteMute.objects.filter(team_id=self.team.pk, feed_id=feed_id).delete()
            return
        muted_by = User.objects.filter(pk=mute["muted_by_id"]).first()
        TeamSiteMute.objects.update_or_create(
            team_id=self.team.pk,
            feed_id=feed_id,
            defaults={"muted_by": muted_by, "muted_date": _moment(mute["muted_date"])},
        )

    def _follow_again(self, feed_id):
        """A site the run unsubscribed, followed again with its placements back from step 3. One a teammate added back
        since is followed already, and only its mute goes back. Otherwise the owner's own subscription, which the
        owner's folders kept, is taken back for the team, or the subscription is made again from `before`, its name,
        read dates and settings with it, and set up off the request once the undo commits."""
        owner_id = self.team.owner_id
        subscription = UserSubscription.objects.filter(user_id=owner_id, feed_id=feed_id).first()
        if feed_id in self.followed_before_undo and subscription is not None:
            self._subscription_back(feed_id, subscription, replaced=True)
            return
        if subscription is not None:
            subscription.needs_unread_recalc = True
            subscription.save(update_fields=["needs_unread_recalc"])
            self._subscription_back(feed_id, subscription)
            return
        before = (self.before_sites.get(feed_id) or {}).get("subscription") or {}
        feed = Feed.objects.filter(pk=feed_id).first()
        if feed is None:
            self._left("site", feed_id, LEFT_TEAM)
            return
        subscription = UserSubscription.objects.create(
            user_id=owner_id,
            feed=feed,
            active=False,
            needs_unread_recalc=True,
            **{
                field: _moment(before[field]) if field in MOMENT_FIELDS else before[field]
                for field in SUBSCRIPTION_FIELDS
                if field in before and field not in ("active", "mute_expires_at")
            },
        )
        self.followed_again.append((feed, True, feed.active_premium_subscribers != 0))
        self._subscription_back(feed_id, subscription)

    def _end_added(self, feed_id):
        """A site the run added, whose placements step 3 took out: its subscription ends once no team folder holds it,
        unless the owner's own folders file it (end_unplaced_sites). One the run unmuted gets back its `active` and
        `mute_expires_at` and its TeamSiteMute row instead. One that was active before the run is left as it is now:
        the run did not change it, so a mute a teammate set since stays, and no site becomes active outside the room
        step 5 counts. Step 3 has left the site in no team folder (one it leaves as it is never comes here), so in
        each case a notification rule a teammate made on it since goes with it (remove_site_rules), over their change,
        counted in the undo's Activity entry."""
        site = self.before_sites.get(feed_id) or {}
        if site.get("subscription") is None:
            unplaced = end_unplaced_sites(self.team, [feed_id])
            self.ended_feed_ids += unplaced.ended_feed_ids
            self._site_rule_went(feed_id, unplaced.rules)
            return
        rules = remove_site_rules(self.team, [feed_id])
        if site["subscription"].get("active"):
            self._site_rule_went(feed_id, rules)
            return
        subscription = UserSubscription.objects.filter(user_id=self.team.owner_id, feed_id=feed_id).first()
        if subscription is not None:
            subscription.active = bool(site["subscription"].get("active"))
            subscription.mute_expires_at = _moment(site["subscription"].get("mute_expires_at"))
            subscription.save(update_fields=["active", "mute_expires_at"])
        self._mute_row_back(feed_id, site.get("mute"))
        self._site_rule_went(feed_id, rules)

    def _site_rule_went(self, feed_id, rules):
        """The site the run added is put back, replaced when its notification rule, which a teammate made since, went
        with it."""
        self.rules_removed += len(rules)
        self._put_back("site", feed_id, replaced=bool(rules))

    def _rules_back(self):
        """Step 5, last: each notification rule the run moved with a merged folder or removed with a folder or site
        (_TeamApply._carry_rules, _unsubscribe) is made again on its place as the record keeps it, with its id, its
        chosen teammates and every teammate's choice on it, over a teammate's later change to it, once its place is
        back: its folder made again in step 1, or its site in a team folder again after step 3 and followed by step 5
        (one left muted for the team's room included). A rule a merge moved goes back from the folder it went to,
        unless that folder is not covered now, where it stays (not_covered, as for that folder's assignees). A rule a
        teammate made since on a site whose rule comes back gives way to it, as a place has one rule; one a teammate
        made on the folder a rule went to, after removing that one, stays.

        A rule is counted with the folder or site it is back on, never as a thing of its own: replaced when it comes
        back over a teammate's change to it since, or over their rule on its site. The rule map and the marker rows
        follow once (rules_changed). A run that moved or removed no rule reads nothing."""
        moved = self.changes.get("rules_moved", [])
        removed = self.changes.get("rules_removed", [])
        if not moved and not removed:
            return
        users = existing_user_ids([entry["rule"] for entry in moved] + removed)
        rules = TeamNotificationRule.objects.filter(team_id=self.team.pk)
        standing = rule_records(
            rules.filter(pk__in=[entry["rule"]["id"] for entry in moved])
            | rules.filter(feed_id__in=[record["feed_id"] for record in removed if record["feed_id"]])
        )
        by_id = {record["id"]: record for record in standing}
        by_site = {record["feed_id"]: record for record in standing if record["feed_id"]}
        for entry in moved:
            record, into_id = entry["rule"], entry["to_folder_id"]
            folder_id = record["team_folder_id"]
            if folder_id not in self.made_again:
                continue
            now = by_id.get(record["id"])
            if now is not None and into_id in self.left_out:
                self._left("folder", into_id, NOT_COVERED)
                continue
            if now is not None:
                TeamNotificationRule.objects.filter(pk=record["id"]).delete()
            remake_rule(self.team.pk, record, users)
            self._put_back("folder", folder_id, replaced=now is None or not same_but_place(now, record))
        for record in removed:
            if record["team_folder_id"]:
                if record["team_folder_id"] in self.made_again:
                    remake_rule(self.team.pk, record, users)
                    self._put_back("folder", record["team_folder_id"])
                continue
            feed_id = record["feed_id"]
            left = (self.things.get(("site", feed_id)) or {}).get("left")
            if feed_id not in self.team_sites_after or left not in (None, SITE_LIMIT):
                continue
            now = by_site.get(feed_id)
            if now is not None:
                TeamNotificationRule.objects.filter(pk=now["id"]).delete()
            remake_rule(self.team.pk, record, users)
            self._put_back("site", feed_id, replaced=now is not None)
        rules_changed(self.team.pk)

    def _schedules_back(self):
        """Put back schedules moved or removed during apply when their folders are recreated by undo."""
        moved = self.changes.get("schedules_moved", [])
        removed = self.changes.get("schedules_removed", [])
        if not moved and not removed:
            return
        from django.contrib.auth.models import User

        from apps.team.models import TeamSchedule
        from apps.team.schedules import remake_schedule

        all_records = [entry["schedule"] for entry in moved] + removed
        user_ids = {
            uid
            for rec in all_records
            for uid in list(rec.get("turn_order") or []) + [s["user_id"] for s in rec.get("shifts") or []]
        }
        existing_users = (
            set(User.objects.filter(pk__in=user_ids).values_list("pk", flat=True)) if user_ids else set()
        )
        for entry in moved:
            record, into_id = entry["schedule"], entry["to_folder_id"]
            folder_id = record["team_folder_id"]
            if folder_id not in self.made_again:
                continue
            if into_id in self.left_out:
                continue
            TeamSchedule.objects.filter(pk=record["id"]).delete()
            remake_schedule(self.team.pk, record, existing_users)
        for record in removed:
            if record["team_folder_id"] in self.made_again:
                remake_schedule(self.team.pk, record, existing_users)
        Team.bump_notifications_version(self.team.pk)

    def _icons_back(self):
        """Step 6: each icon the run gave a folder goes back to the icon the folder had before the run, none, over an
        icon a teammate chose since. A folder the run made has none before."""
        for given in self.changes.get("icons", []):
            folder_id = given["folder_id"]
            if not self._exists(folder_id):
                if folder_id not in self.made_folder_ids():
                    self._left("folder", folder_id, FOLDER_GONE)
                continue
            if folder_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            before = self.before_folders.get(folder_id) or {}
            icon = {field: before.get(field) for field in TeamFolder.ICON_FIELDS}
            folder = TeamFolder.objects.get(pk=folder_id)
            now = {field: getattr(folder, field) for field in TeamFolder.ICON_FIELDS}
            put_folder_icon(folder, icon)
            self._put_back("folder", folder_id, replaced=now != given["icon"] and now != icon)

    def made_folder_ids(self):
        return [created["id"] for created in self.changes.get("folders_created", [])]

    def _delete_made_folders(self):
        """Step 7: each folder the run made is deleted once the run's sites have gone back, deepest first, with
        whatever a teammate set on it since (a name or place, an icon, assignees). One that holds a site or a folder
        then, which only a teammate put there, stays with what they put there (kept_for_teammates)."""
        created = {entry["id"]: entry for entry in self.changes.get("folders_created", [])}
        for folder_id in created:
            if folder_id not in self.now:
                self._put_back("folder", folder_id, replaced=True)
        remaining = [folder_id for folder_id in created if folder_id in self.now]
        for folder_id in sorted(remaining, key=lambda made_id: (-len(self.places.path_of(made_id)), made_id)):
            if folder_id in self.left_out:
                self._left("folder", folder_id, NOT_COVERED)
                continue
            if (
                TeamFeed.objects.filter(team_folder_id=folder_id).exists()
                or TeamFolder.objects.filter(parent_id=folder_id).exists()
            ):
                self._left("folder", folder_id, KEPT_FOR_TEAMMATES)
                continue
            made = created[folder_id]
            replaced = self.places.state.get(folder_id) != [made["parent_id"], made["title"]]
            TeamFolder.objects.filter(pk=folder_id, team_id=self.team.pk).delete()
            self._put_back("folder", folder_id, replaced)

    def _record(self):
        """Step 8: folders_version raised once, the work left for after the commit (the recounts of the sites whose
        subscription ended and the setup of those followed again) kept on the record and queued once the undo commits
        (queue_left_work), the team's sites indexed for search and its teammates' own read states settled once it
        commits, one Activity entry, and the record marked undone with its outcome."""
        Team.bump_folders_version(self.team.pk)
        now = datetime.datetime.now()
        # reorganize.py: the apply's own work left on the record is read again under the record's row lock, after the
        # team row, the order queue_left_work and take_left_set_up never cross, so none they take is put back.
        pending = (
            TeamReorganization.objects.select_for_update()
            .filter(pk=self.record.pk)
            .values_list("pending_work", flat=True)
            .first()
        )
        self.record.pending_work = _left_work(pending, self.ended_feed_ids, self.followed_again, now)
        record_id = self.record.pk
        transaction.on_commit(lambda: self._work_left(record_id))
        index_search_on_commit(self.team.pk)
        settle_read_rows_on_commit(self.team)
        left_items = [
            {
                "kind": kind,
                ("folder_id" if kind == "folder" else "feed_id"): thing_id,
                "reason": thing["left"],
            }
            for (kind, thing_id), thing in sorted(self.things.items())
            if thing["left"]
        ]
        put_back = [thing for thing in self.things.values() if not thing["left"]]
        self.outcome = {
            "put_back": len(put_back),
            "replaced": sum(1 for thing in put_back if thing["replaced"]),
            "left": len(left_items),
            "left_items": left_items,
            "renamed": self.renamed,
        }
        counts = {count: self.outcome[count] for count in ("put_back", "replaced", "left")}
        if self.rules_removed:
            counts["rules_removed"] = self.rules_removed
        TeamActivity.log(
            self.team,
            self.user,
            UNDO_ACTION,
            reorganization_id=self.record.pk,
            applied_by=self.record.actor_id,
            **counts,
        )
        self.record.undone_date = now
        self.record.undone_by = self.user
        self.record.outcome = self.outcome
        self.record.save(update_fields=["undone_date", "undone_by", "outcome", "pending_work"])

    def finish(self):
        """The record's proposal moved on to undone while it is still the applied one, the team's other owners and
        managers told, and the answer."""
        now = datetime.datetime.now()
        MReorganizeProposal.objects(
            id=self.record.proposal_id,
            team_id=self.team.pk,
            reorganization_id=self.record.pk,
            status__in=[APPLYING, APPLIED],
        ).update_one(set__status=UNDONE, set__undone_date=now, set__updated_date=now)
        tell_others(self.team.pk, self.record.proposal_id, self.user, by=self.user)
        return {"code": UNDONE_CODE, "outcome": self.outcome}


class _FolderStep(namedtuple("_FolderStep", ("change", "paths"))):
    """One folder given a parent and title: change is {"id", "before", "after"}, each {"parent_id", "title"}, as the
    record keeps it, and paths (its path before, its path after) below the team's top level folder, as
    apps/team/folders.py record_path_moves takes them."""


class _FolderPlaces:
    """The places of a team's folders below its top level folder, `state` {folder id: [parent id, title]}, as a change
    of many of them leaves them step by step: the apply's row 2 and the undo's step 2. Each step writes its folder's
    row. `leaving` holds folders the change deletes later, which hold no title for the others meanwhile."""

    def __init__(self, state, leaving=()):
        self.state = state
        self.leaving = set(leaving)

    def move(self, wanted, pending):
        """Take each folder of `wanted`, {folder id: [parent id, title]}, to its place, trying them in the order of
        `pending`, and return the steps taken (_FolderStep), in order.

        A step is taken only once no other folder that stays holds its title in its parent, without regard to case,
        never into a folder inside the one it moves, and never into a folder still waiting for its own place, so a
        path a step records is one the folders above it end with. When every step left waits on another's title, one
        folder in that ring holds a placeholder title for a moment (PLACEHOLDER_TITLE), as two folders trading titles
        do. A ring found holding a folder with no step of its own, or steps that find no order, are a fault.
        """
        pending = list(pending)
        steps = []
        tries = 0
        while pending:
            tries += 1
            if tries > 4 * len(wanted) + 10:
                raise PlanError("The team's folder changes found no order to be made in")
            ready = next(
                (
                    folder_id
                    for folder_id in pending
                    if not self.holders(wanted[folder_id], folder_id)
                    and not self.inside(folder_id, wanted[folder_id][0])
                    and wanted[folder_id][0] not in pending
                ),
                None,
            )
            if ready is not None:
                steps.append(self.step(ready, wanted[ready]))
                pending.remove(ready)
                continue
            freeing = self._in_ring(pending, wanted)
            steps.append(self.step(freeing, [self.state[freeing][0], PLACEHOLDER_TITLE % uuid.uuid4().hex]))
        return steps

    def holders(self, target, folder_id):
        """The folders other than folder_id, and other than those leaving, holding target's title in target's parent
        now."""
        parent_id, title = target
        return sorted(
            other_id
            for other_id, (other_parent_id, other_title) in self.state.items()
            if other_parent_id == parent_id
            and other_title.lower() == title.lower()
            and other_id != folder_id
            and other_id not in self.leaving
        )

    def inside(self, folder_id, parent_id):
        """Whether parent_id is folder_id or a folder inside it now."""
        seen = set()
        while parent_id in self.state and parent_id not in seen:
            if parent_id == folder_id:
                return True
            seen.add(parent_id)
            parent_id = self.state[parent_id][0]
        return parent_id == folder_id

    def _in_ring(self, pending, wanted):
        """A folder holding the title another step waits for, in a ring of steps each waiting for the next's title,
        found from the first step left. A holder with no step of its own would keep a title the change gives another
        folder, which is a fault."""
        chain = [pending[0]]
        while True:
            holders = self.holders(wanted[chain[-1]], chain[-1])
            if not holders:
                return chain[-1]
            holder = holders[0]
            if holder in chain:
                return holder
            if holder not in wanted:
                raise PlanError("Team folder %s would share a title with %s" % (chain[-1], holder))
            chain.append(holder)

    def step(self, folder_id, target):
        """Give one folder its parent and title `target`, writing its row."""
        path_before = self.path_of(folder_id)
        before = {"parent_id": self.state[folder_id][0], "title": self.state[folder_id][1]}
        self.state[folder_id] = list(target)
        TeamFolder.objects.filter(pk=folder_id).update(
            parent_id=target[0], title=target[1], updated_date=datetime.datetime.now()
        )
        change = {"id": folder_id, "before": before, "after": {"parent_id": target[0], "title": target[1]}}
        return _FolderStep(change, (path_before, self.path_of(folder_id)))

    def path_of(self, folder_id):
        titles = []
        while folder_id in self.state:
            titles.insert(0, self.state[folder_id][1])
            folder_id = self.state[folder_id][0]
        return titles


def _left_work(pending, ended_feed_ids, started, now):
    """`pending`, the work a record holds so far or None, with the recounts of `ended_feed_ids` and the setup of
    `started`, each (feed, whether its subscription was made, allow_skip_resync), added and left at `now`; None when
    there is none (TeamReorganization.pending_work)."""
    pending = dict(pending or {})
    recount = list(dict.fromkeys(list(pending.get("recount") or []) + list(ended_feed_ids)))
    set_up = list(pending.get("set_up") or []) + [
        [feed.pk, subscription_created, allow_skip_resync]
        for feed, subscription_created, allow_skip_resync in started
    ]
    if not recount and not set_up:
        return None
    work = {"since": now.isoformat()}
    if recount:
        work["recount"] = recount
    if set_up:
        work["set_up"] = set_up
    return work


def queue_left_work(reorganization_id):
    """Queue the work a team's apply or undo left on its record (TeamReorganization.pending_work) for after its commit.

    The recounts go in batches (apps/team/sites.py sites_left) and are taken off the record once queued: counting a
    site again only writes the counts it has, so a batch queued twice does no harm. The setup goes in one task
    (apps/team/tasks.py SetUpTeamSites) that takes it off the record itself as it runs, one site at a time
    (take_left_set_up), so a setup queued twice, by the change and by the hourly task, sets each site up once: a site
    is counted as trending, set up for premium subscribers and fetched once. It is all done under the record's row
    lock, which nothing else is taken under, so two callers queue it in turn. A broker that refuses raises, the
    transaction rolls back and the work stays on the record for the team's hourly task
    (finish_left_reorganization_work)."""
    # reorganize.py: the team's tasks are imported where they are queued, as apps/team/sites.py sites_left imports them.
    from apps.team.tasks import SetUpTeamSites

    with transaction.atomic():
        record = (
            TeamReorganization.objects.select_for_update()
            .filter(pk=reorganization_id)
            .only("pk", "pending_work")
            .first()
        )
        work = dict(record.pending_work or {}) if record else {}
        if not work:
            return
        if work.get("recount"):
            sites_left(work.pop("recount"), [])
        if work.get("set_up"):
            SetUpTeamSites.delay(reorganization_id=reorganization_id)
        record.pending_work = work if work.get("set_up") else None
        record.save(update_fields=["pending_work"])


def take_left_set_up(reorganization_id):
    """The next site whose setup a team's apply or undo left on its record, taken off it under the record's row lock
    just before it is set up, so each site is set up once however many tasks were queued for the record: (feed, whether
    its subscription was made, allow_skip_resync) for apps/team/sites.py set_up_team_sites, the site read by its id,
    which follows a merge to the feed that took it over. A site gone since is taken off and skipped. None once no
    site is left.

    reorganize.py: the sites after the one taken stay on the record, so a worker that ends, or a site whose setup
    raises, leaves them for the hourly task (finish_left_reorganization_work). Only the site in hand then may be left
    without its setup, and it is never set up twice, so never counted as trending twice."""
    while True:
        with transaction.atomic():
            record = (
                TeamReorganization.objects.select_for_update()
                .filter(pk=reorganization_id)
                .only("pk", "pending_work")
                .first()
            )
            work = dict(record.pending_work or {}) if record else {}
            set_up = list(work.get("set_up") or [])
            if not set_up:
                return None
            feed_id, subscription_created, allow_skip_resync = set_up.pop(0)
            if set_up:
                work["set_up"] = set_up
            else:
                del work["set_up"]
            record.pending_work = work if work.get("set_up") or work.get("recount") else None
            record.save(update_fields=["pending_work"])
        feed = Feed.get_by_id(feed_id)
        if feed:
            return feed, subscription_created, allow_skip_resync


def finish_left_reorganization_work(now=None):
    """Queue again the work still left on a team reorganization record WORK_LEFT_AFTER after it was left: a broker
    refused it, the process ended between the commit and the queue, or the setup's task was lost. The team's hourly
    task calls it (apps/team/tasks.py TeamProGrants). A broker that refuses one is logged, and the next hour tries it
    again."""
    cutoff = (now or datetime.datetime.now()) - WORK_LEFT_AFTER
    left = TeamReorganization.objects.filter(pending_work__isnull=False).values_list("pk", "pending_work")
    for reorganization_id, work in list(left):
        if not work or _moment(work.get("since")) > cutoff:
            continue
        try:
            queue_left_work(reorganization_id)
        except OperationalError as error:
            logging.debug(
                " ---> Couldn't queue reorganization %s's work again: %s" % (reorganization_id, error)
            )


def delete_expired_reorganizations(now):
    """Delete each team reorganization record past its expire_date at `now`, which no undo takes any more
    (UNDO_EXPIRED), once it holds no work for after a commit or the work it holds was left more than WORK_TRIED_FOR
    ago. The team's hourly task calls it (apps/team/tasks.py TeamProGrants). The Activity entries of the apply and its
    undo stay, and the listing offers no Undo on one whose record is gone (apps/team/views.py activity).

    reorganize.py: one query reads the expired records' ids, proposal ids, undone dates and work, never before or
    changes; one Mongo query finds their proposals that still read their state from them (_settle_before_deleting);
    and one DELETE takes the records that go without reading a row: nothing references the table and nothing listens
    for its deletes, so Django deletes it without collecting rows.

    A record past its days whose work is newer stays, refused to any undo as out of days and offered by no listing
    (standing_undo), while the hourly task queues its work again (finish_left_reorganization_work), which it runs after
    this, so it queues no task for a record that has just gone. That is work an undo left late in the record's days,
    whose setup task may still be waiting to take it. Work still there after WORK_TRIED_FOR goes with the record.
    Dropping it is right because it is upkeep the sites get anyway, a week late at worst: a site whose recount is lost
    keeps the owner in its stored counts until something next recounts it, which only keeps it fetched as often as
    before, and a site whose setup is lost is queued for a fetch, and recounted while it has no active subscriber, by
    the next feed list of the owner's or a teammate's that loads it (load_feeds in apps/reader/views.py,
    Feed.schedule_feed_fetches_immediately). Keeping a record for work that never queues would keep its before,
    hundreds of KB, and its retries forever."""
    work_cutoff = now - WORK_TRIED_FOR
    going = {}
    for reorganization_id, proposal_id, undone_date, work in TeamReorganization.objects.filter(
        expire_date__lte=now
    ).values_list("pk", "proposal_id", "undone_date", "pending_work"):
        since = _moment((work or {}).get("since"))
        if since is not None and since > work_cutoff:
            continue
        going[proposal_id] = (reorganization_id, undone_date)
    if not going:
        return
    _settle_before_deleting(going)
    TeamReorganization.objects.filter(
        pk__in=[reorganization_id for reorganization_id, _ in going.values()]
    ).delete()


def _settle_before_deleting(records):
    """Move each proposal that still reads its state from one of `records`, {proposal id: (record id, undone_date)},
    to the state its record gives, as settle() would (apps/reorganize/team_proposals.py _settle_applying), since once
    the record is gone nothing could:
    - one an apply left applying, its process ended after the commit, goes to applied with the record's id, or to
      undone with the record's undone_date when an undo of the record (POST /team/undo_reorganize) has committed since:
      without the record, settle() would take it for an apply that rolled back and make it ready again;
    - one left applied whose record an undo marked undone, its process ended before it moved the proposal on, goes to
      undone with the record's undone_date: without the record, it would stay applied for good.
    An applied proposal whose record is not undone, and an undone one, already say what the record says. No lock is
    needed: a proposal whose apply committed a record is never made ready again, so no other apply claims it.
    """
    now = datetime.datetime.now()
    left = MReorganizeProposal.objects(id__in=list(records), status__in=[APPLYING, APPLIED]).scalar(
        "id", "status", "reorganization_id"
    )
    for proposal_id, status, reorganization_id in list(left):
        record_id, undone_date = records[str(proposal_id)]
        if status == APPLYING:
            moved = {"set__status": UNDONE if undone_date else APPLIED, "set__reorganization_id": record_id}
            if undone_date:
                moved["set__undone_date"] = undone_date
            MReorganizeProposal.objects(id=proposal_id, status=APPLYING).update_one(
                set__updated_date=now, **moved
            )
        elif undone_date and reorganization_id == record_id:
            MReorganizeProposal.objects(
                id=proposal_id, status=APPLIED, reorganization_id=record_id
            ).update_one(set__status=UNDONE, set__undone_date=undone_date, set__updated_date=now)


def _within(places, folder_id, ancestor_id):
    """Whether folder_id is ancestor_id or a folder inside it, in `places` {folder id: [parent id, title]}."""
    seen = set()
    while folder_id in places and folder_id not in seen:
        if folder_id == ancestor_id:
            return True
        seen.add(folder_id)
        folder_id = places[folder_id][0]
    return folder_id == ancestor_id


def _moment(value):
    """A date `before` keeps as ISO text (_jsonable), or None."""
    return datetime.datetime.fromisoformat(value) if value else None


def _numbered(title, number):
    """`title` with `number` in brackets after it, cut short so it stays a title a team folder can have."""
    suffix = " (%d)" % number
    return title[: TeamFolder.TITLE_MAX_LENGTH - len(suffix)] + suffix


def _title(name):
    """A folder name the plan gives, as a team folder's title. The plan's names already pass the title check for a
    team's folders (apps/reorganize/plan.py team_title_limit), so one that doesn't is a fault."""
    title, reason = clean_folder_title(name)
    if reason or title != name:
        raise PlanError("A team folder cannot be titled %r" % (name,))
    return title


def _dropped_keys(proposal, same_keys):
    """The existing folder keys of `proposal` that are not in same_keys, and every new folder made inside one of
    them, however deep."""
    folders = proposal.get("folders") if isinstance(proposal.get("folders"), dict) else {}
    dropped = {
        key
        for key, entry in folders.items()
        if isinstance(entry, dict) and "path" in entry and key not in same_keys
    }
    grew = True
    while grew:
        grew = False
        for key, entry in folders.items():
            if (
                key not in dropped
                and isinstance(entry, dict)
                and "path" not in entry
                and entry.get("parent") in dropped
            ):
                dropped.add(key)
                grew = True
    return dropped


def _names_any(entry, keys):
    return any(isinstance(entry.get(field), str) and entry.get(field) in keys for field in KEY_FIELDS)


def _jsonable(row):
    """A row read with values(), its dates as ISO text, as a JSONField keeps them."""
    return {
        name: value.isoformat() if isinstance(value, (datetime.datetime, datetime.date)) else value
        for name, value in row.items()
    }
