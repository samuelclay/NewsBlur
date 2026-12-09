"""Stored reorganization proposals, the folder locks a user sets for them and those a team's owner and
managers set for the team's folders, and the daily counts of the growth prompt that invites readers
to reorganize.

A proposal is made in the background, reviewed in the web Organize sites dialog, then applied and
possibly undone by apps/reorganize/apply.py. `proposal`, `decisions` and `locks` hold the shapes
apps/reorganize/plan.py takes. Every document loads with "strict": False so a release that adds a
field never breaks one still reading the documents.
"""

import datetime

import mongoengine as mongo
from mongoengine.errors import NotUniqueError
from mongoengine.queryset.visitor import Q
from pymongo import ReadPreference

WORKING = "working"  # the model is still building the proposal
READY = "ready"  # waiting for the user's decisions
FAILED = "failed"  # no proposal could be made; `error` says why
APPLYING = "applying"  # the undo snapshot is saved and the apply has started
APPLIED = "applied"
UNDONE = "undone"
REPLACED = "replaced"  # a revision of it became ready, so it can no longer be decided on or applied
STATUSES = (WORKING, READY, FAILED, APPLYING, APPLIED, UNDONE, REPLACED)
# models.py: the error a team's ready proposal is failed with once it expires (settle() in
# apps/reorganize/team_proposals.py). Only expiry writes it, and only on a ready proposal, so unlike every
# other failure its run made a proposal, and an expired revision is never a revision that failed. It is a code of
# its own, apart from apps/reorganize/apply.py EXPIRED, the refusal of an undo after its days have passed.
PROPOSAL_EXPIRED = "proposal_expired"

LEVELS = ("tidy", "reorganize", "fresh")
# How many of the new sites suggested for each folder the review offers, the reader's level: none,
# each folder's best pick, its best three, or every pick. A proposal always fetches
# SITES_FETCHED_PER_FOLDER, so the level can change in the review with no new run (adds_in_play()).
SITE_AMOUNTS = ("none", "few", "some", "many")
DEFAULT_SITE_AMOUNT = "some"
SITES_PER_FOLDER = {"none": 0, "few": 1, "some": 3, "many": 5}
SITES_FETCHED_PER_FOLDER = SITES_PER_FOLDER["many"]
# The most sites a reader wants in one folder before it is split, from 20 to 200 in tens, or
# NO_FOLDER_LIMIT. The design call in apps/reorganize/generate.py splits folders that would hold more.
NO_FOLDER_LIMIT = 0
FOLDER_SIZES = (NO_FOLDER_LIMIT,) + tuple(range(20, 201, 10))
DEFAULT_FOLDER_SIZE = 50


class MReorganizeProposal(mongo.Document):
    """One request to reorganize a user's sites and folders, from the model's answer to its undo.

    apps/reorganize/tasks.py makes the proposal. While it works, `progress` is {"step", "done",
    "total"}. Once ready, `answer` is the model's answer and `stats` what generate_proposal() in
    apps/reorganize/generate.py counted. `finished_date` is when the run became ready or failed, since
    `updated_date` moves on whenever the user saves a decision. A run apps/reorganize/usage.py
    failed as stale has none. `applied_date` is when the apply started. `result` counts
    what the apply did and lists the items plan.py skipped. `undo` is {"folders": the stored tree
    before, as its JSON text, "carried": what apps/reorganize/state.py moved, "muted_feed_ids": the
    sites the apply muted, "added_subscription_ids": the ids of the subscriptions it made}. With
    `find_sites` the proposal suggests up to SITES_FETCHED_PER_FOLDER new sites for each folder, and
    `site_amount`, the reader's level, says how many of each folder's best the review offers and an
    apply adds (in_play()).
    `max_folder_sites` is one of FOLDER_SIZES; a proposal made before there was a choice has none,
    which means DEFAULT_FOLDER_SIZE (folder_size()). `hand_kept` holds {id: True} for each dead site
    the reader kept with a control of their own rather than their group's Keep, which the review in
    apps/reorganize/review.py shows apart (dead_kept_by_hand()); the intents in
    apps/reorganize/intents.py set and clear it, one id at a time (change_decisions()).

    A revision is a proposal made again from an earlier one at the user's request: `revises` is the
    earlier proposal's id, `revision_request` what the user asked to change, and `revisions` how
    many revisions lead back to the first proposal.

    A team's proposal (apps/reorganize/team_proposals.py) reorganizes the team's folders, and its
    owner and managers share it: `team_id` is set on it and on each of its revisions, and never on a
    person's own. `user_id` stays whoever asked for this document, whose run it counts as: the
    starter of a first proposal, the reviser of a revision. `started_by` is the starter of the first
    proposal, copied into each revision, and `started_date` when that first proposal was made, which
    each revision copies too (made_date()). `decided_by` and `decided_date` say who saved a choice
    last, and when, and `decisions_version` rises by one with every saved choice or level
    (change_decisions), so an apply can tell the choices it was shown from later ones.
    `set_aside_by` is the owner or manager whose new run set a ready proposal aside, `applied_by`
    whoever applied it, and `reorganization_id` the team's record of that apply. `apply_claim` names
    the one apply that claimed a team's proposal (apps/team/reorganize.py), written by its claim and
    named by every later change of the proposal for that apply, so only that apply, or a settle
    holding the team row that found it abandoned, ever ends it. `began_date` is when
    the task began a team's run (apps/reorganize/tasks.py), and a team's run without one is one no task
    began (usage.fail_stale_runs in apps/reorganize/usage.py). A person's own run never has one.
    """

    user_id = mongo.IntField(required=True)
    request_id = mongo.StringField()
    status = mongo.StringField(choices=STATUSES, default=WORKING)
    level = mongo.StringField(choices=LEVELS)
    find_dead = mongo.BooleanField(default=False)
    find_sites = mongo.BooleanField(default=False)
    site_amount = mongo.StringField(choices=SITE_AMOUNTS)
    max_folder_sites = mongo.IntField(choices=FOLDER_SIZES)
    instructions = mongo.StringField()
    language = mongo.StringField()
    locks = mongo.DictField()
    progress = mongo.DictField()
    proposal = mongo.DictField()
    answer = mongo.DictField()
    stats = mongo.DictField()
    decisions = mongo.DictField()
    hand_kept = mongo.DictField()
    revisions = mongo.IntField(default=0)
    revises = mongo.ObjectIdField()
    revision_request = mongo.StringField()
    error = mongo.StringField()
    created_date = mongo.DateTimeField(default=datetime.datetime.now)
    updated_date = mongo.DateTimeField(default=datetime.datetime.now)
    finished_date = mongo.DateTimeField()
    applied_date = mongo.DateTimeField()
    undone_date = mongo.DateTimeField()
    result = mongo.DictField()
    undo = mongo.DictField()
    team_id = mongo.IntField()
    started_by = mongo.IntField()
    # models.py: set on a team's revision only; a first proposal's is its created_date (made_date()).
    started_date = mongo.DateTimeField()
    decided_by = mongo.IntField()
    decided_date = mongo.DateTimeField()
    decisions_version = mongo.IntField(default=0)
    set_aside_by = mongo.IntField()
    applied_by = mongo.IntField()
    reorganization_id = mongo.IntField()
    apply_claim = mongo.StringField()
    began_date = mongo.DateTimeField()

    meta = {
        "collection": "reorganize_proposals",
        "indexes": [
            {"fields": ["user_id", "-created_date"]},
            # models.py: a team's proposals, newest first (current_for_team, and settle() in
            # apps/reorganize/team_proposals.py), and only those: a query that names a team_id can use it. It
            # is partial, not sparse, because a sparse compound index still holds every document that has
            # any of its fields, and every proposal has a created_date.
            {
                "fields": ["team_id", "-created_date"],
                "name": "team_proposals_newest_first",
                "partialFilterExpression": {"team_id": {"$exists": True}},
            },
            # /monitor/reorganize (apps/monitor/views/newsblur_reorganize.py) reads every user's runs
            # started, applied or undone since a date.
            {"fields": ["created_date"]},
            {"fields": ["applied_date"], "sparse": True},
            {"fields": ["undone_date"], "sparse": True},
            # A user has one run working at a time, so of two starts at the same moment in different
            # processes, MongoDB saves one and refuses the other (_start in apps/reorganize/tasks.py).
            {
                "fields": ["user_id"],
                "name": "one_working_run_per_user",
                "unique": True,
                "partialFilterExpression": {"status": WORKING},
            },
            # models.py: and a team one run working at a time, whichever owner or manager started it. Only
            # documents that have a team_id are in it, so a person's own working runs never refuse each other.
            {
                "fields": ["team_id"],
                "name": "one_working_run_per_team",
                "unique": True,
                "partialFilterExpression": {"status": WORKING, "team_id": {"$exists": True}},
            },
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def last_applied(cls, user_id):
        """The user's own proposal whose apply started last, of those applied or still applying. A
        team's proposal is never one, whoever started or applied it."""
        return (
            cls.objects(user_id=user_id, team_id=None, status__in=[APPLYING, APPLIED])
            .read_preference(ReadPreference.PRIMARY)
            .order_by("-applied_date")
            .first()
        )

    @classmethod
    def current(cls, user_id):
        """The proposal the Organize sites dialog shows: the user's own latest, leaving out proposals a
        revision replaced and revisions that failed, since the proposal they revise is still current.
        A team's proposal is never one, whoever started it (current_for_team)."""
        return (
            cls.objects(_current_rule(), user_id=user_id, team_id=None)
            .read_preference(ReadPreference.PRIMARY)
            .order_by("-created_date", "-id")
            .first()
        )

    @classmethod
    def current_for_team(cls, team_id):
        """The team's one proposal, by the rule current() follows: its latest, leaving out proposals a
        revision or a new run replaced and revisions that failed. A proposal that expired stays current,
        a revision as much as a first proposal, so the team's status says it expired until a new run
        starts; a revision that failed in its run is still left out."""
        return (
            cls.objects(_current_rule() | Q(status=FAILED, error=PROPOSAL_EXPIRED), team_id=team_id)
            .read_preference(ReadPreference.PRIMARY)
            .order_by("-created_date", "-id")
            .first()
        )

    def made_date(self):
        """When the first proposal this one revises, or this one, was made: a first proposal's own created_date, the
        started_date a team's revision copies from the proposal it revises, or None for a revision stored before
        revisions copied it, or for a person's own revision."""
        if not self.revises:
            return self.created_date
        return self.started_date

    def folder_size(self):
        """The most sites the reader wants in one folder, NO_FOLDER_LIMIT for no limit."""
        return DEFAULT_FOLDER_SIZE if self.max_folder_sites is None else self.max_folder_sites

    def plain(self, name):
        """The DictField `name`, `proposal` or `decisions`, as plain dicts and lists, copied once
        while the document holds the same value, and never to be changed in place.

        mongoengine hands a DictField out as a BaseDict, walks all of it for references on every
        read, and wraps each nested value as it is reached, which for a few thousand moves costs more
        than working out their review (ReviewInputs in apps/reorganize/views.py). A reload or an
        assignment stores a new value, which is copied afresh."""
        stored = self._data.get(name)
        copies = self.__dict__.setdefault("_plain_copies", {})
        if name not in copies or copies[name][0] is not stored:
            copies[name] = (stored, _plain_copy(stored))
        return copies[name][1]

    def kept_by_hand(self):
        """The ids in `hand_kept`, sorted."""
        return sorted(self.hand_kept or {})

    def in_play(self):
        """The proposal with only the suggested sites its level offers (adds_in_play())."""
        return adds_in_play(self.proposal, self.site_amount)

    @classmethod
    def change_decisions(
        cls, proposal_id, before, after, site_amount=None, decided_by=None, kept_before=(), kept_after=None
    ):
        """Save the decisions `after` over `before`, the reader's level of suggested sites
        `site_amount` (one of SITE_AMOUNTS) when it is given, and the dead ids the reader kept by hand,
        `kept_after` over `kept_before`, when it is given, on a ready proposal, in one update, so an
        apply or a revision claiming the proposal sees all or none of them. Returns whether it was
        ready.

        Each choice is its own field in the update, and so is each dead id kept by hand, so two
        requests that change different choices at once both keep theirs. The same update raises
        decisions_version by one, and records `decided_by`, the user id of whoever saved, when it is
        given, as it is for a team's proposal.
        """
        now = datetime.datetime.now()
        before_fields, after_fields = _decision_fields(before), _decision_fields(after)
        kept_before = set(kept_before or ())
        kept_after = kept_before if kept_after is None else set(kept_after)
        update = {
            "$set": {
                "updated_date": now,
                **({"site_amount": site_amount} if site_amount is not None else {}),
                **({"decided_by": decided_by, "decided_date": now} if decided_by is not None else {}),
                **{"hand_kept.%s" % dead_id: True for dead_id in kept_after - kept_before},
                **{
                    name: value
                    for name, value in after_fields.items()
                    if name not in before_fields or before_fields[name] != value
                },
            },
            "$inc": {"decisions_version": 1},
        }
        removed = {name: "" for name in before_fields if name not in after_fields}
        removed.update({"hand_kept.%s" % dead_id: "" for dead_id in kept_before - kept_after})
        if removed:
            update["$unset"] = removed
        return cls.objects(id=proposal_id, status=READY).update_one(__raw__=update) == 1


def _current_rule():
    """models.py: the proposals current() and current_for_team() choose from: none a revision or a new run
    replaced, and no revision that failed, since the proposal it revises is still current."""
    return Q(status__ne=REPLACED) & (Q(revises__exists=False) | Q(status__ne=FAILED))


def _plain_copy(value):
    """`value` with every dict and list in it, mongoengine's BaseDict and BaseList included, copied
    as a plain one (MReorganizeProposal.plain())."""
    if isinstance(value, dict):
        return {key: _plain_copy(item) for key, item in dict.items(value)}
    if isinstance(value, list):
        return [_plain_copy(item) for item in list.__iter__(value)]
    return value


def adds_in_play(proposal, site_amount):
    """`proposal` with only the adds the level `site_amount` offers: each folder's best
    SITES_PER_FOLDER[site_amount] by "rank", none at "none". A proposal stored before adds had ranks
    ranks each by its place among its folder's adds, which is the order they were picked in. An
    unknown level is DEFAULT_SITE_AMOUNT.

    Everything that acts on a proposal reads it through this, the apply and the plan engine
    (apps/reorganize/plan.py) among them, so the engine never learns about levels, and adds past the
    level are not offered, counted or applied. The proposal keeps every add, so the level can go up
    again."""
    proposal = proposal if isinstance(proposal, dict) else {}
    adds = proposal.get("adds")
    if not isinstance(adds, list) or not adds:
        return proposal
    limit = SITES_PER_FOLDER.get(site_amount, SITES_PER_FOLDER[DEFAULT_SITE_AMOUNT])
    places, in_play = {}, []
    for entry in adds:
        if not isinstance(entry, dict):
            continue
        places[entry.get("to")] = places.get(entry.get("to"), 0) + 1
        rank = entry.get("rank")
        if not isinstance(rank, int) or isinstance(rank, bool):
            rank = places[entry.get("to")]
        if rank <= limit:
            in_play.append(entry)
    return dict(proposal, adds=in_play)


def _decision_fields(decisions):
    """{"decisions.<section>.<id>[.<side>]": value} for every choice in `decisions`."""
    fields = {}
    for section, entries in decisions.items():
        for entry_id, value in entries.items():
            if isinstance(value, dict):
                for side, side_value in value.items():
                    fields["decisions.%s.%s.%s" % (section, entry_id, side)] = side_value
            else:
                fields["decisions.%s.%s" % (section, entry_id)] = value
    return fields


class MReorganizeLocks(mongo.Document):
    """The folders a user keeps out of reorganizing, as lists of folder names from the top level.

    A "keep" folder only ever gains copies of sites the user accepts, and a "skip" folder is left
    alone entirely, with every folder inside each (lock_for in apps/reorganize/plan.py).
    """

    user_id = mongo.IntField(required=True, unique=True)
    keep = mongo.ListField(mongo.ListField(mongo.StringField()))
    skip = mongo.ListField(mongo.ListField(mongo.StringField()))
    updated_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "reorganize_locks",
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def for_user(cls, user_id):
        """The user's locks as apps/reorganize/plan.py takes them."""
        locks = cls.objects(user_id=user_id).read_preference(ReadPreference.PRIMARY).first()
        if locks is None:
            return {"keep": [], "skip": []}
        return {"keep": [list(path) for path in locks.keep], "skip": [list(path) for path in locks.skip]}

    @classmethod
    def save_locks(cls, user_id, keep, skip):
        """Replace the user's locks. Anything that is not a list of folder names is left out."""
        cls.objects(user_id=user_id).update_one(
            set__keep=_folder_paths(keep),
            set__skip=_folder_paths(skip),
            set__updated_date=datetime.datetime.now(),
            upsert=True,
        )


class MReorganizeTeamLocks(mongo.Document):
    """The folders a team's owner and managers keep out of reorganizing the team's folders, as lists of folder names
    below the team's top level folder (apps/reorganize/team_scope.py). One document per team, which its owner and
    every manager read and save alike. A "keep" folder and a "skip" folder mean what they mean in MReorganizeLocks.
    """

    team_id = mongo.IntField(required=True, unique=True)
    keep = mongo.ListField(mongo.ListField(mongo.StringField()))
    skip = mongo.ListField(mongo.ListField(mongo.StringField()))
    updated_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "reorganize_team_locks",
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def for_team(cls, team_id):
        """The team's locks as apps/reorganize/plan.py takes them."""
        locks = cls.objects(team_id=team_id).read_preference(ReadPreference.PRIMARY).first()
        if locks is None:
            return {"keep": [], "skip": []}
        return {"keep": [list(path) for path in locks.keep], "skip": [list(path) for path in locks.skip]}

    @classmethod
    def save_locks(cls, team_id, keep, skip):
        """Replace the team's locks. Anything that is not a list of folder names is left out."""
        update = dict(
            set__keep=_folder_paths(keep),
            set__skip=_folder_paths(skip),
            set__updated_date=datetime.datetime.now(),
            upsert=True,
        )
        try:
            cls.objects(team_id=team_id).update_one(**update)
        except NotUniqueError:
            # models.py: two managers saved the team's first locks at once, and the other request made the document
            # between this one finding none and inserting its own, so these locks replace that document's.
            cls.objects(team_id=team_id).update_one(**update)


def _folder_paths(paths):
    unique = []
    for path in paths or []:
        if (
            isinstance(path, (list, tuple))
            and path
            and all(isinstance(name, str) for name in path)
            and list(path) not in unique
        ):
            unique.append(list(path))
    return unique


# What became of the growth prompt that invites a reader into Reorganize with AI, as
# media/js/newsblur/reader/reader_growth_prompts.js reports it.
PROMPT_EVENTS = ("shown", "clicked", "dismissed")


class MReorganizePromptDay(mongo.Document):
    """How often that growth prompt was shown, clicked and dismissed on one UTC day, `date` as
    "YYYY-MM-DD". `counts` is {event: {plan: count}}, with the events in PROMPT_EVENTS and the plans
    in PLANS of apps/reorganize/usage.py. POST /reorganize/prompt (prompt_event in
    apps/reorganize/views.py) adds to it, and /monitor/reorganize totals every day.
    """

    date = mongo.StringField(required=True, unique=True)
    counts = mongo.DictField()

    meta = {
        "collection": "reorganize_prompt_days",
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def count(cls, day, event, plan):
        """Add one `event` by a reader on `plan` to the counts of `day`, a date."""
        update = {"$inc": {"counts.%s.%s" % (event, plan): 1}}
        try:
            cls.objects(date=day.isoformat()).update_one(__raw__=update, upsert=True)
        except NotUniqueError:
            # Another request made the day's document between this one finding none and inserting
            # its own, so this count goes onto that document.
            cls.objects(date=day.isoformat()).update_one(__raw__=update, upsert=True)
