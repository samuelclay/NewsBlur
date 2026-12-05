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
   sites' places, arrivals before departures; merges and removes, each merge giving its folder's assignees to the
   folder that stays at the end of its chain of merges, and every folder that leaves deleted once empty, after the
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
from collections import defaultdict

import redis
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
from apps.reorganize.apply import ALREADY_APPLIED, APPLIED_CODE, _turned_down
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
from apps.team.folder_edits import clean_folder_title, put_folder_icon
from apps.team.folders import publish_reload, record_path_moves, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamReorganization,
    TeamSiteMute,
)
from apps.team.search_indexing import index_search_on_commit
from apps.team.site_settings import mute_for_team
from apps.team.sites import (
    TeamSites,
    _own_folder_feed_ids,
    end_unplaced_sites,
    follow_team_sites,
    lock_folder_change,
    personal_site_reason,
    set_up_team_sites_later,
    sites_left,
)
from utils import log as logging

# reorganize.py: the Activity entry of an apply, which only the team's owner and managers list (apps/team/views.py
# activity lists a member only the team's bulk marks).
ACTION = "folders_reorganized"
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
)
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
        # reorganize.py: rolled back, so nothing of the run is left but the claim. One that committed before a
        # callback after it raised stays applying with its result and record id, which settle() in
        # apps/reorganize/team_proposals.py finds applied.
        if run.claimed and not run.committed:
            release_team_apply(proposal_doc.id)
        raise
    return run.finish()


def _sent_version(value):
    """The decisions_version a request sent, as a number, or None for one that is missing or not a count."""
    try:
        version = int(value)
    except (TypeError, ValueError):
        return None
    return version if version >= 0 else None


def _claim(proposal_doc, user, sent_version):
    """Claim the team's ready proposal for this apply, READY to APPLYING with applied_by, in one update that also
    needs its decisions_version to be `sent_version` (a proposal nobody decided on yet has none, which is 0) and the
    proposal to be within EXPIRES_AFTER of being made or last revised. Returns None once claimed, or why not:
    DECISIONS_CHANGED for a ready proposal whose choices changed since, PROPOSAL_EXPIRED for one past its days, and
    ALREADY_APPLIED for any other."""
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


class _TeamApply:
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
        refusal = _claim(self.proposal_doc, self.user, sent_version)
        if refusal:
            return refusal
        self.claimed = True
        # reorganize.py: the choices are read once the proposal is claimed, as they were at the version the claim
        # matched, since MReorganizeProposal.change_decisions saves none on a proposal that isn't ready.
        self.proposal_doc.reload()
        refusal = self._read()
        if refusal:
            release_team_apply(self.proposal_doc.id)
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
        transaction.on_commit(lambda: self._sites_changed(ended_feed_ids, started))
        self._give_icons()
        self._record()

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
        self.state = {}
        for folder_id, path in self.scope.paths.items():
            if path:
                self.state[folder_id] = [self.scope.folder_ids[tuple(path[:-1])], path[-1]]
        for created in self.changes["folders_created"]:
            self.state[created["id"]] = [created["parent_id"], created["title"]]
        wanted = {}
        for folder_id, path in self.final_paths.items():
            target = [self._final_id(path[:-1]), _title(path[-1])]
            if self.state[folder_id] != target:
                wanted[folder_id] = target
        pending = sorted(wanted, key=lambda folder_id: (len(self.final_paths[folder_id]), folder_id))
        path_moves = []
        tries = 0
        while pending:
            tries += 1
            if tries > 4 * len(wanted) + 10:
                raise PlanError("The team's folder changes found no order to be made in")
            ready = next(
                (
                    folder_id
                    for folder_id in pending
                    if not self._holders(wanted[folder_id], folder_id, leaving)
                    and not self._inside(folder_id, wanted[folder_id][0])
                ),
                None,
            )
            if ready is not None:
                path_moves.append(self._step(ready, wanted[ready]))
                pending.remove(ready)
                continue
            freeing = self._in_ring(pending, wanted, leaving)
            path_moves.append(
                self._step(freeing, [self.state[freeing][0], PLACEHOLDER_TITLE % uuid.uuid4().hex])
            )
        self._check_titles(leaving)
        if path_moves:
            record_path_moves(self.team, self.seat_user_ids, path_moves)

    def _leaving_folder_ids(self):
        """The folders the plan merges away or removes, which row 4 deletes once their sites and folders are out."""
        return {self.scope.folder_ids[tuple(entry["old"])] for entry in self.plan.merged} | {
            self.scope.folder_ids[tuple(path)] for path in self.plan.removed
        }

    def _holders(self, target, folder_id, leaving):
        """The folders other than folder_id, and other than those row 4 deletes, holding target's title in target's
        parent now."""
        parent_id, title = target
        return sorted(
            other_id
            for other_id, (other_parent_id, other_title) in self.state.items()
            if other_parent_id == parent_id
            and other_title.lower() == title.lower()
            and other_id != folder_id
            and other_id not in leaving
        )

    def _inside(self, folder_id, parent_id):
        """Whether parent_id is folder_id or a folder inside it now."""
        seen = set()
        while parent_id in self.state and parent_id not in seen:
            if parent_id == folder_id:
                return True
            seen.add(parent_id)
            parent_id = self.state[parent_id][0]
        return parent_id == folder_id

    def _in_ring(self, pending, wanted, leaving):
        """A folder holding the title another step waits for, in a ring of steps each waiting for the next's title,
        found from the first step left. A holder with no step of its own would keep a title the plan gives another
        folder, which is a fault."""
        chain = [pending[0]]
        while True:
            holders = self._holders(wanted[chain[-1]], chain[-1], leaving)
            if not holders:
                return chain[-1]
            holder = holders[0]
            if holder in chain:
                return holder
            if holder not in wanted:
                raise PlanError("Team folder %s would share a title with %s" % (chain[-1], holder))
            chain.append(holder)

    def _step(self, folder_id, target):
        """Give one folder its parent and title `target`, and return (its path before, its path after)."""
        path_before = self._path_of(folder_id)
        before = {"parent_id": self.state[folder_id][0], "title": self.state[folder_id][1]}
        self.state[folder_id] = list(target)
        TeamFolder.objects.filter(pk=folder_id).update(
            parent_id=target[0], title=target[1], updated_date=datetime.datetime.now()
        )
        self.changes["folders_changed"].append(
            {"id": folder_id, "before": before, "after": {"parent_id": target[0], "title": target[1]}}
        )
        return path_before, self._path_of(folder_id)

    def _path_of(self, folder_id):
        titles = []
        while folder_id in self.state:
            titles.insert(0, self.state[folder_id][1])
            folder_id = self.state[folder_id][0]
        return titles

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
            if self._holders(self.state[folder_id], folder_id, leaving):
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
        never by a path, so assignees never go to a folder that merely ends where another stood.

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
        owner's subscription ends unless a folder of the owner's own files the site, when it stays theirs
        (end_unplaced_sites). Returns the feed ids whose subscription ended."""
        ended_feed_ids = end_unplaced_sites(self.team, list(self.plan.unsubscribe_feed_ids))
        for feed_id in self.plan.unsubscribe_feed_ids:
            self.changes["unsubscribed"].append(
                {"feed_id": feed_id, "owner_keeps": feed_id not in ended_feed_ids}
            )
        return ended_feed_ids

    def _follow_added(self):
        """Row 7: the owner follows each added site as the team, whose placement row 3 made: the subscription made, or
        unmuted with its TeamSiteMute gone, as add_team_site does (follow_team_sites). Returns, for each whose
        subscription started, (feed, whether it was made, allow_skip_resync), for set_up_team_sites_later."""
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

    def _record(self):
        """Row 9: folders_version raised once, the record with `before` and `changes`, one Activity entry, the team's
        sites indexed for search once the change commits, and the result and record kept on the proposal while it is
        still applying, so a process that ends after the commit leaves it for settle() to find applied."""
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
        )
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
        TeamActivity.log(
            self.team,
            self.user,
            ACTION,
            reorganization_id=self.record.pk,
            proposal_id=str(self.proposal_doc.id),
            made_by=self.proposal_doc.started_by,
            **counts,
        )
        index_search_on_commit(self.team.pk)
        MReorganizeProposal.objects(id=self.proposal_doc.id, status=APPLYING).update_one(
            set__result=self.result, set__reorganization_id=self.record.pk
        )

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

    # After the commit

    def _committed(self, usernames):
        """The change committed: everyone holding a seat is told to reload once, as every covered folder is
        everyone's."""
        self.committed = True
        try:
            publish_reload(usernames)
        except redis.RedisError as error:
            logging.user(self.user, "~FBReorganize: ~FRcould not tell the team to reload: %s" % error)

    def _sites_changed(self, ended_feed_ids, started):
        """The sites whose subscription ended recounted, and those whose subscription started set up, each in tasks,
        a broker that refuses either logged rather than raised, so the proposal still moves on to applied."""
        try:
            sites_left(ended_feed_ids, [])
        except OperationalError as error:
            logging.user(self.user, "~FBReorganize: ~FRcould not queue the team's recounts: %s" % error)
        try:
            set_up_team_sites_later(started)
        except OperationalError as error:
            logging.user(self.user, "~FBReorganize: ~FRcould not queue the team's new sites: %s" % error)

    def finish(self):
        """The proposal moved on to applied, the team's other owners and managers told, and the answer."""
        MReorganizeProposal.objects(id=self.proposal_doc.id, status=APPLYING).update_one(
            set__status=APPLIED,
            set__result=self.result,
            set__reorganization_id=self.record.pk,
            set__updated_date=datetime.datetime.now(),
        )
        self.proposal_doc.reload()
        tell_others(self.team.pk, self.proposal_doc.id, self.user, by=self.user)
        return {"code": APPLIED_CODE, "result": self.result, "folders": resolve_folders(self.user).tree}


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
