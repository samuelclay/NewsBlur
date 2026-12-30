"""Ask the model for a reorganization of a user's sites and folders, and turn its answer into a proposal.

generate_proposal() shows the model only what model_view() in apps/reorganize/derive.py allows,
described by apps/reorganize/sites.py. Unless the level is "tidy", which files sites into the folders
the user already has, a design call first decides the folders. Assign calls then file the sites into
them, ASSIGN_BATCH_SIZE at a time, with ASSIGN_WORKERS calls out at once. Their answers are taken
in batch order whatever order they arrive in, so the same answers always make the same proposal.
A caller can give a deadline by which every call must be back: each call's timeout and retries fit
the time left, a call with too little left is not sent, and one still out at the deadline is not
waited for. derive.build_proposal() turns the answer, with the dead sites sites.py finds by rule,
into a proposal for apps/reorganize/plan.py.

revise_proposal() makes the one change a reader asks for to a ready proposal, with a single call.
The model sees the proposal's design and where the proposal puts every site, and answers with the
design after the change and only the sites the change moves. Everything else carries over from the
earlier proposal: its other assignments, the sites the reader keeps at the top level, its dead sites
that still look dead, and its suggested sites for every folder that is still there with enough
active sites to be asked about. A revision that changes nothing the proposal does fails as
UNCHANGED, and the earlier proposal stays current. A whole new proposal is always a fresh
generate_proposal() run.

When the reader asks for new sites, apps/reorganize/suggest.py then finds candidates for the folders
the proposal leaves them, a revision's only for the folders it creates, and suggest calls,
SUGGEST_CALLS at most and through the same run, have the model pick from them. What it picks goes
into the proposal's "adds". Those calls can only ever cost suggestions: one that fails, is declined
or runs out of time loses its folders' suggestions, and the proposal is ready all the same.

Last, an icon call picks an icon for each folder the proposal leaves the reader that would show none
(apps/reorganize/icons.py), sent alongside the suggest calls when there are any. Its answer goes into
the proposal's "icons", and a revision keeps the icons of the earlier proposal for the folders it still
leaves without one, and asks only about the rest. Like the suggest calls, it can only cost icons.

A run on a team's folders (apps/reorganize/team_scope.py TeamRunScope, passed as `scope`) works the
same way on the content of the team's top level folder: its sites are described from the account
holding the team's sites, its folders show the icons kept on their TeamFolder rows, its suggested
sites are checked as sites for a team folder (apps/reorganize/suggest.py), its folder names are those
a team folder may have (plan.team_title_limit()), and its cost records carry the team's id. Nothing of
anyone's own folders or subscriptions is read for it, the asker's included, except where suggest.py
checks the asker may put a site in a team folder. A team's folders hold no email newsletters, so a
folder of the team's titled Newsletters is a folder like any other: it is not kept where it is
(pin_newsletters), it can get suggested sites (_suggestable_folders), and the prompts say nothing of
it. A team's run stores the TeamFolder id of each folder its proposal names with its answer
(_folder_ids), and a revision of a team's proposal takes from the earlier run only what it meant for
a folder that is still that same TeamFolder, open where it was (same_team_folders, _earlier_targets),
so the model is shown nothing the earlier design gave a folder that has left the run or its place.

Every outcome is a return value: {"code": READY, ...} or {"code": one of the failure codes below}.
"""

import json
import math
import queue
import threading
import time
import uuid
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import anthropic
import redis
from django.conf import settings
from django.db import DatabaseError
from pymongo.errors import PyMongoError

from apps.ask_ai.providers import AnthropicProvider
from apps.reader.models import UserSubscriptionFolders
from apps.reorganize import icons, prompts, suggest
from apps.reorganize.decisions import folder_identities
from apps.reorganize.derive import (
    build_proposal,
    final_folders,
    model_view,
    target_folders,
    with_adds,
)
from apps.reorganize.models import (
    DEFAULT_FOLDER_SIZE,
    DEFAULT_SITE_AMOUNT,
    SITES_FETCHED_PER_FOLDER,
    adds_in_play,
)
from apps.reorganize.plan import (
    ROOT_KEY,
    FolderTree,
    apply_plan,
    clean_folder_name,
    is_feed_id,
    lock_for,
    team_sites,
    team_title_limit,
)
from apps.reorganize.sites import TOP_LEVEL, dead_sites, folder_label, gather_sites
from apps.reorganize.teams import with_team
from utils import log as logging
from utils.llm_costs import LLMCostTracker
from utils.llm_models import ANTHROPIC_MODEL

READY = "ready"
NO_API_KEY = "no_api_key"  # no Anthropic key is configured, so the model was never called
NOTHING_TO_ORGANIZE = "nothing_to_organize"  # no site the model may see, or no folder to file into
MODEL_DECLINED = "model_declined"  # the model declined or ran out of room before answering
MODEL_FAILED = "model_failed"  # the call failed, or the answer was not in the expected shape
UNCHANGED = "unchanged"  # a revision whose answer changes nothing the proposal does (_does_the_same)

ASSIGN_BATCH_SIZE = 80
# Assign calls out at once. One after another, a large account's batches outlast the task's
# TIME_LIMIT in apps/reorganize/tasks.py.
ASSIGN_WORKERS = 4
DESIGN_SITE_LIMIT = 2000
INSTRUCTIONS_LIMIT = 4000
# The model thinks before it answers, and its thinking counts toward this, so it is a backstop that
# leaves a design call at DESIGN_EFFORT room for its answer, not a budget any call is expected to use.
MAX_TOKENS = 32000
# Measured on a 644-site account: at "high" the design call thought for over 100 seconds with no
# better folders, and at "low" it could ignore the split guidance in LEVEL_GUIDANCE
# (apps/reorganize/prompts.py). Filing at "medium" was slower and no better than at "low".
DESIGN_EFFORT = "medium"
ASSIGN_EFFORT = "low"
SUGGEST_EFFORT = "low"
REVISE_EFFORT = "medium"
ICON_EFFORT = "low"

# Suggest calls per run, each about an even share of the folders, and the most folders one call is
# about. Progress counts every one of the SUGGEST_CALLS whether it is needed or not, so the run's
# total is known before its folders are.
SUGGEST_CALLS = ASSIGN_WORKERS
FOLDERS_PER_SUGGEST_CALL = 12

# The progress steps generate_proposal() reports, in order. Each report says one more piece of
# work is done: "sites" once, "design" once unless the level is "tidy", "assign" once per batch of
# sites, and when the reader asks for new sites, "find_sites" once and "suggest" SUGGEST_CALLS
# times, with "icons" once among them, or on its own without them, then "proposal" once.
# revise_proposal() reports "sites" and "revise", then "find_sites", "suggest" and "icons" as
# generate_proposal() does, and "proposal".
SITES_STEP = "sites"
DESIGN_STEP = "design"
ASSIGN_STEP = "assign"
FIND_SITES_STEP = "find_sites"
SUGGEST_STEP = "suggest"
ICON_STEP = "icons"
REVISE_STEP = "revise"
PROPOSAL_STEP = "proposal"
REVISE_STEPS = (SITES_STEP, REVISE_STEP, ICON_STEP, PROPOSAL_STEP)

# A refusal and a max_tokens stop both leave no usable answer.
DECLINED_STOP_REASONS = ("refusal", "max_tokens")
# The stop reason call_model() reports when the request itself failed.
ERROR_STOP_REASON = "error"
# What an assign batch counts as when the run's time ran out first: too little was left to send it,
# or it had not answered by the deadline. It is never a run's outcome: a run that skips too many
# batches fails with MODEL_FAILED.
OUT_OF_TIME = "out_of_time"
# What a worker of _Run.call_all() tells the run: a call's answer, or the error it raised, and later,
# once the worker is done with the call however it ended, that it is free for another (_worker_ended).
ANSWERED = "answered"
FREE = "free"
# The most a call waits for its answer and the most times it is retried, which it gets while the
# run has time for them (call_limits). The SDK's own defaults, ten minutes a request and two
# retries, let one request outlast the task's TIME_LIMIT in apps/reorganize/tasks.py. Five minutes
# is more than the model takes to write MAX_TOKENS (a design call wrote 8,000 tokens in about 30
# seconds), and an answer that reaches MAX_TOKENS is declined anyway. One retry still covers a
# dropped connection or an overloaded server.
REQUEST_TIMEOUT = 300
REQUEST_RETRIES = 1
# How long each attempt may spend connecting before its wait for the answer starts, the SDK's own
# default.
CONNECT_TIMEOUT = 5
# The longest the SDK waits before a retry. It follows a server's retry-after of up to a minute
# (_calculate_retry_timeout in anthropic/_base_client.py).
RETRY_WAIT = 60
# The shortest wait for its answer a call is sent with, since a shorter one would cut off answers
# the model is still writing. A call with less time left than one such attempt is not sent.
MIN_ANSWER_TIMEOUT = 120

# Incoming newsletters are filed into a top-level folder of exactly this name, which apps/newsletters/
# models.py creates when it is missing, so the model never renames, nests or merges it away.
NEWSLETTERS_FOLDER = "Newsletters"
NEWSLETTERS_TARGET_ID = "newsletters"

COST_FEATURE = "reorganize"


def generate_proposal(
    user,
    level,
    find_dead,
    instructions,
    locks,
    language="en",
    progress=None,
    model_call=None,
    deadline=None,
    clock=time.monotonic,
    find_sites=False,
    max_folder_sites=DEFAULT_FOLDER_SIZE,
    scope=None,
):
    """Ask the model to reorganize `user`'s sites and folders at `level` and return its proposal.

    `level` is "tidy", "reorganize" or "fresh". `locks` is {"keep": [...], "skip": [...]} as
    apps/reorganize/plan.py takes it. `progress(step, done, total)`, when given, is called as the work
    goes, with `done` rising to `total`, one step name of the *_STEP names above per report.
    `model_call(system, content, schema, effort, timeout, retries)` is call_model() unless a caller
    passes its own. With `find_sites` the proposal also suggests up to SITES_FETCHED_PER_FOLDER new
    sites for each of its folders, best first, whatever the reader's level, which only decides how
    many of them the review offers (adds_in_play() in apps/reorganize/models.py). The design call splits a folder that would hold more than
    `max_folder_sites` sites, or none for size alone when it is NO_FOLDER_LIMIT (apps/reorganize/
    models.py); "tidy" keeps the folders as they are, so it has no use for it.

    `deadline`, when given, is the `clock()` reading by which every model call must be back. Each
    call is sent with a timeout and retries that fit the time left (call_limits), or not sent when
    too little is left, and a call still out at the deadline is not waited for. An assign batch the
    time ran out on counts as skipped, as a batch the model failed on does, and its sites get no
    move. A design call the time ran out on fails the run with MODEL_FAILED, as a failed design
    call does.

    Returns {"code": READY, "proposal", "answer": {"targets", "assignments", "folders"}, "stats"},
    where the targets and assignments are what build_proposal() was given and "folders" maps each
    folder key they could name to its path, or {"code": NO_API_KEY | NOTHING_TO_ORGANIZE |
    MODEL_DECLINED | MODEL_FAILED}. A team's answer also holds "folder_ids" (_folder_ids()).

    With `scope`, a TeamRunScope (apps/reorganize/team_scope.py), the run reorganizes that team's
    folders for `user`, its owner or a manager, and `locks` are the team's own (_run_input()).
    """
    if not AnthropicProvider().is_configured():
        return {"code": NO_API_KEY}
    tidy = level == "tidy"
    instructions = (instructions or "").strip()[:INSTRUCTIONS_LIMIT]

    folders, locks, holder_id = _run_input(user, locks, scope)
    view = model_view(folders, locks)
    sites = gather_sites(holder_id, view)
    files_sites = not tidy or bool(view["folders"])
    if not sites or not (files_sites or find_dead):
        return {"code": NOTHING_TO_ORGANIZE}

    batches = _batches(sites, ASSIGN_BATCH_SIZE) if files_sites else []
    run = _Run(
        user,
        model_call or call_model,
        progress,
        # "sites", "icons" and "proposal", then the design, the batches and the new sites.
        total=3 + (0 if tidy else 1) + len(batches) + (1 + SUGGEST_CALLS if find_sites else 0),
        deadline=deadline,
        clock=clock,
        team_id=scope.team_id if scope is not None else None,
    )
    run.report(SITES_STEP)

    targets = []
    if tidy:
        destinations = [
            {"id": folder["key"], "path": folder_label(folder["path"])} for folder in view["folders"]
        ]
    else:
        shown = _even_sample(sites, DESIGN_SITE_LIMIT)
        # Made like an assign call, in a worker thread, so the wait for it ends at the deadline too.
        [result] = run.call_all(
            [
                (
                    prompts.design_system(
                        level, instructions, language, max_folder_sites, team=scope is not None
                    ),
                    prompts.design_content(view["folders"], [site.line() for site in shown], len(sites)),
                    prompts.DESIGN_SCHEMA,
                    DESIGN_EFFORT,
                )
            ],
            DESIGN_STEP,
        )
        if result is None:
            # Not sent, or not back by the deadline: the run fails as when the design call fails.
            return {"code": MODEL_FAILED}
        failure, targets = _answer_entries(result, "targets")
        if failure:
            return {"code": failure}
        if scope is None:
            targets = pin_newsletters(targets, view)
        destinations = _target_destinations(targets, view, team_title_limit(locks))

    assignments, failures = [], []
    folder_names = _folder_names([(destination["id"], destination["path"]) for destination in destinations])
    system = prompts.assign_system(tidy, destinations, instructions, language)
    requests = [
        (
            system,
            prompts.assign_content([site.digest() for site in batch]),
            prompts.ASSIGN_SCHEMA,
            ASSIGN_EFFORT,
        )
        for batch in batches
    ]
    for batch, result in zip(batches, run.call_all(requests, ASSIGN_STEP)):
        failure, entries = _answer_entries(result, "assignments")
        if failure:
            failures.append(failure)
        else:
            batch_ids = {site.feed_id for site in batch}
            named = [_with_folder_id(entry, folder_names) for entry in entries]
            assignments += [entry for entry in named if _files_into_a_folder(entry, batch_ids)]
    if len(failures) * 2 > len(batches):
        return {"code": MODEL_DECLINED if set(failures) == {MODEL_DECLINED} else MODEL_FAILED}

    dead = dead_sites(sites) if find_dead else []
    proposal = build_proposal(folders, locks, targets, assignments, dead, allow_folder_changes=not tidy)
    icon_ask = _icon_ask(user, folders, locks, proposal, sites, scope=scope)
    suggested, icon_result = {}, None
    if find_sites:
        proposal, suggested, icon_result = _suggest_sites(
            run,
            user,
            folders,
            locks,
            proposal,
            instructions,
            language,
            icon_request=icon_ask["request"],
            scope=scope,
        )
    elif icon_ask["request"] is not None:
        [icon_result] = run.call_all([icon_ask["request"]], ICON_STEP)
    if icon_ask["request"] is None:
        # No folder needs an icon, so that step is done already.
        run.report(ICON_STEP)
    proposal, icon_stats = _with_icons(proposal, icon_ask, icon_result, folders)
    run.report(PROPOSAL_STEP)
    return {
        "code": READY,
        "proposal": proposal,
        "answer": {
            "targets": targets,
            "assignments": assignments,
            "folders": {folder["key"]: folder["path"] for folder in view["folders"]},
            **_folder_ids(scope),
        },
        "stats": {
            "sites": len(sites),
            "design_sites": None if tidy else min(len(sites), DESIGN_SITE_LIMIT),
            "batches": len(batches),
            "skipped_batches": len(failures),
            **suggested,
            **icon_stats,
            # The calls back when the run ends. One still out then records its usage when it returns.
            **run.spent(),
        },
    }


def revise_proposal(
    user,
    level,
    earlier_proposal,
    earlier_answer,
    request,
    locks,
    instructions="",
    language="en",
    max_folder_sites=DEFAULT_FOLDER_SIZE,
    site_amount=DEFAULT_SITE_AMOUNT,
    progress=None,
    model_call=None,
    deadline=None,
    clock=time.monotonic,
    find_sites=False,
    scope=None,
):
    """Make the change the reader's `request` asks for to a ready proposal and return the revision.

    `earlier_proposal` is that proposal at `level`, and `earlier_answer` the answer it was built from.
    The `instructions` the reader gave for the proposal still hold, and the call is told so, and so
    does `max_folder_sites`, for the folders the change creates or fills only.
    One call, sent with REVISE_EFFORT and bound by `deadline` as generate_proposal()'s calls are,
    answers with the design after the change, unless the level is "tidy", whose folders stay as they
    are, with the sites whose folder changes, with the sites the proposal files in another folder
    that should stay where they are now, and with the sites to keep at the top level or take off it
    again. Each change overrides its site's earlier assignment, and a site that stays loses its
    assignment. An assignment, earlier or new, that names a folder the design no longer has is
    dropped, so its site stays where it is. A site at the top level and in a folder that the answer
    keeps at the top level keeps that copy, which every proposal otherwise takes away
    (derive._copy_removals), and keeps it in every later revision until an answer takes it off. The model
    sees each site's title, hostname and folders only, so the sites are gathered without the rest.
    The earlier proposal's dead sites carry over while the rule in apps/reorganize/sites.py still
    finds them dead, as it finds them now (_still_dead), and so do its suggested sites for every
    folder still there (_carried_adds), every one of them at every rank, so the reader's level
    `site_amount` can still change, except for a folder the revision leaves with too few active
    sites to be asked about, whose suggestions go (_without_unaskable_suggestions). What the call is
    shown and whether the revision changed anything count only the suggested sites that level offers
    (adds_in_play() in apps/reorganize/models.py). The answer returned holds every assignment and
    every site kept at the top level, so a revision of the revision starts from all of it.

    With `find_sites`, which a revision takes from the proposal it revises, each folder the revision
    creates that the earlier proposal did not (_created_folders) is asked about as a proposal's
    folders are (_suggest_sites), once the revision is known to change something, so one that changes
    nothing or creates no folder makes no suggest call. A folder the earlier proposal already made is
    not asked about again. Those calls are bound by `deadline` too, and can only cost the new
    folders' suggestions. Progress reports REVISE_STEPS, one each, with "find_sites" once and
    "suggest" SUGGEST_CALLS times before the last when `find_sites` is set, all of them counted
    whether or not a folder is created, so the total is known from the first report.

    Its icons are chosen once the revision is known to change something too (_icon_ask): each folder
    it leaves without an icon keeps the earlier proposal's icon for the same folder, as `folder_now`
    (_folders_now) matches them, and the model is asked about the rest, alongside the suggest calls.

    Returns as generate_proposal() does, or {"code": UNCHANGED, "stats"} when the revision would
    leave the reader with the same folders holding the same sites as the earlier proposal at that
    level (_does_the_same), with the same stats a revision that changed something has but those of
    the suggestions it never looked for.

    With `scope`, a TeamRunScope, it revises a proposal of that team's folders, as
    generate_proposal() makes one, whoever made the proposal it revises. A folder the earlier run
    named is then the TeamFolder it was made from, by the id its answer stored (_folder_ids()), so
    everything the revision takes from that run, the design, where the proposal puts each site, the
    assignments, the suggested sites and the icons, follows only the folders still that same
    TeamFolder at the same path (same_team_folders()), never another folder at the path now.
    """
    if not AnthropicProvider().is_configured():
        return {"code": NO_API_KEY}
    tidy = level == "tidy"
    request = (request or "").strip()[:INSTRUCTIONS_LIMIT]
    instructions = (instructions or "").strip()[:INSTRUCTIONS_LIMIT]
    earlier_proposal = earlier_proposal if isinstance(earlier_proposal, dict) else {}
    same_keys = None
    if scope is not None:
        same_keys = same_team_keys(earlier_proposal, earlier_answer, scope)
        earlier_proposal = same_team_folders(earlier_proposal, same_keys)

    folders, locks, holder_id = _run_input(user, locks, scope)
    view = model_view(folders, locks)
    sites = gather_sites(holder_id, view, describe=False)
    if not sites:
        return {"code": NOTHING_TO_ORGANIZE}
    run = _Run(
        user,
        model_call or call_model,
        progress,
        total=len(REVISE_STEPS) + (1 + SUGGEST_CALLS if find_sites else 0),
        deadline=deadline,
        clock=clock,
        team_id=scope.team_id if scope is not None else None,
    )
    run.report(SITES_STEP)

    earlier_targets = [] if tidy else _earlier_targets(earlier_answer, view, same_keys)
    design = None if tidy else _design_lines(earlier_targets, view, team_title_limit(locks))
    [result] = run.call_all(
        [
            (
                prompts.revise_system(
                    tidy, request, instructions, language, max_folder_sites, team=scope is not None
                ),
                prompts.revise_content(
                    view["folders"],
                    design,
                    _site_groups(sites, folders, adds_in_play(earlier_proposal, site_amount), locks),
                ),
                prompts.REVISE_TIDY_SCHEMA if tidy else prompts.REVISE_SCHEMA,
                REVISE_EFFORT,
            )
        ],
        REVISE_STEP,
    )
    if result is None:
        # Not sent, or not back by the deadline: the revision fails as when the call fails.
        return {"code": MODEL_FAILED}
    targets = []
    if not tidy:
        failure, targets = _answer_entries(result, "targets")
        if failure:
            return {"code": failure}
        if scope is None:
            targets = pin_newsletters(targets, view)
    failure, entries = _answer_entries(result, "assignments")
    if failure:
        return {"code": failure}

    if tidy:
        destinations = [
            {"id": folder["key"], "path": folder_label(folder["path"])} for folder in view["folders"]
        ]
    else:
        destinations = _target_destinations(targets, view, team_title_limit(locks))
    folder_names = _folder_names([(destination["id"], destination["path"]) for destination in destinations])
    site_ids = {site.feed_id for site in sites}
    changes = {}
    for entry in entries:
        entry = _with_folder_id(entry, folder_names)
        if _files_into_a_folder(entry, site_ids):
            changes.setdefault(entry["feed_id"], entry)
    by_site = {
        entry["feed_id"]: entry
        for entry in _earlier_assignments(earlier_answer, view, tidy, same_keys, earlier_targets)
    }
    by_site.update(changes)
    # A site without an assignment stays where it is now. "stays" is the only way to cancel one of
    # the proposal's moves, since a site the answer leaves out keeps its earlier assignment, and an
    # assignment to the top level is dropped.
    for feed_id in _answer_ids(result, "stays"):
        by_site.pop(feed_id, None)
    # Keeping a site at the top level when that is its only place means not filing it in a folder,
    # so "keeps_top_level" cancels its move as "stays" would, whichever list the answer reached for.
    for feed_id in _answer_ids(result, "keeps_top_level"):
        if feed_id in site_ids and view["sites"][feed_id]["folders"] == [ROOT_KEY]:
            by_site.pop(feed_id, None)
    # build_proposal() would pass over one that names a folder the design no longer has, but the stored
    # answer must not keep it either, or a later revision that brings a folder back under that id would
    # move the site again.
    destination_ids = {destination["id"] for destination in destinations}
    assignments = [entry for entry in by_site.values() if entry["folder"] in destination_ids]
    # A site the answer keeps at the top level as well as in a folder keeps that copy through every
    # later revision, filed in another folder or not, until an answer lists it in "leaves_top_level".
    # Neither "stays" nor an assignment touches it, since keeping a site in its folder or filing it
    # says nothing about the top level.
    kept = (set(_earlier_kept(earlier_answer)) - _answer_ids(result, "leaves_top_level")) | _answer_ids(
        result, "keeps_top_level"
    )
    kept = sorted(feed_id for feed_id in kept if _at_top_level_and_in_a_folder(view, feed_id))

    proposal = build_proposal(
        folders,
        locks,
        targets,
        assignments,
        _still_dead(earlier_proposal, sites),
        allow_folder_changes=not tidy,
        kept_at_top_level=kept,
    )
    # Suggested sites come only with the reader's new site search, and the folders matched across the
    # two proposals are worked out only when there are some or there could be, or there are icons to
    # carry.
    folder_now = None
    if find_sites or earlier_proposal.get("adds") or earlier_proposal.get("icons"):
        folder_now = _folders_now(earlier_proposal, proposal, folders, locks, earlier_targets, targets)
        proposal = _carried_adds(earlier_proposal, proposal, folders, locks, folder_now)
        proposal = _without_unaskable_suggestions(user, folders, locks, proposal, scope)
    if _does_the_same(
        folders, locks, adds_in_play(earlier_proposal, site_amount), adds_in_play(proposal, site_amount)
    ):
        # The call was made all the same, so what it cost is kept with the run. No site is looked for,
        # and the reports that would have said so are made with the last one.
        run.report(PROPOSAL_STEP, run.total - run.done)
        return {"code": UNCHANGED, "stats": {"sites": len(sites), **run.spent()}}
    icon_ask = _icon_ask(
        user, folders, locks, proposal, sites, _carried_icons(earlier_proposal, folder_now), scope
    )
    suggested, icon_result = {}, None
    if find_sites:
        created = _created_folders(earlier_proposal, proposal, folders, locks, folder_now)
        proposal, suggested, icon_result = _suggest_sites(
            run,
            user,
            folders,
            locks,
            proposal,
            instructions,
            language,
            asked=created,
            icon_request=icon_ask["request"],
            scope=scope,
        )
    elif icon_ask["request"] is not None:
        [icon_result] = run.call_all([icon_ask["request"]], ICON_STEP)
    if icon_ask["request"] is None:
        # No folder needs an icon chosen, so that step is done already.
        run.report(ICON_STEP)
    proposal, icon_stats = _with_icons(proposal, icon_ask, icon_result, folders)
    run.report(PROPOSAL_STEP)
    return {
        "code": READY,
        "proposal": proposal,
        "answer": {
            "targets": targets,
            "assignments": assignments,
            "kept_at_top_level": kept,
            "folders": {folder["key"]: folder["path"] for folder in view["folders"]},
            **_folder_ids(scope),
        },
        "stats": {"sites": len(sites), **suggested, **icon_stats, **run.spent()},
    }


def _answer_ids(result, key):
    """The feed ids a revise answer lists under `key`, an empty set when it lists none."""
    ids = result["data"].get(key)
    return {feed_id for feed_id in (ids if isinstance(ids, list) else []) if is_feed_id(feed_id)}


def _earlier_kept(answer):
    """The feed ids of the sites an earlier revision's `answer` keeps at the top level as well as in
    a folder."""
    answer = answer if isinstance(answer, dict) else {}
    kept = answer.get("kept_at_top_level")
    return [feed_id for feed_id in kept if is_feed_id(feed_id)] if isinstance(kept, list) else []


def _at_top_level_and_in_a_folder(view, feed_id):
    """Whether the site is at the top level and in an open folder, the sites a proposal takes off the
    top level (_copy_removals() in apps/reorganize/derive.py)."""
    placement = view["sites"].get(feed_id)
    keys = placement["folders"] if placement else []
    return ROOT_KEY in keys and any(key != ROOT_KEY for key in keys)


def _does_the_same(folders, locks, earlier_proposal, proposal):
    """Whether `proposal` leaves the reader with the same folders, each holding the same sites, as
    `earlier_proposal`, with every item as proposed and every dead site kept, so neither a reason
    nor a refreshed list of dead sites counts as a change. A site's place within its folder doesn't
    count either."""

    def outcome(applied):
        decisions = {
            "dead": {
                entry.get("id"): "keep" for entry in applied.get("dead") or [] if isinstance(entry, dict)
            }
        }
        tree = FolderTree.from_list(apply_plan(folders, applied, decisions, locks).folders)
        folder_paths = [[]] + list(tree.folder_keys().values())
        return {tuple(path): sorted(tree.feeds_in(path)) for path in folder_paths}

    return outcome(earlier_proposal) == outcome(proposal)


def _site_groups(sites, folders, proposal, locks):
    """`sites` as prompts.revise_content() lists them: [(label, lines)], for TOP_LEVEL and each open
    folder `proposal` puts sites in, with every item as proposed, in the order of the tree it leaves,
    and last None for the sites it leaves in none of them. A line is [id, title,
    address], and for a site whose folders it changes, the labels of its folders now as well. The plan
    engine works out where each site ends up, so nothing here repeats its rules."""
    after = FolderTree.from_list(apply_plan(folders, proposal, {}, locks).folders)
    groups = {TOP_LEVEL: list(after.feeds_in([]))}
    for path in after.folder_keys().values():
        if lock_for(path, locks) is None:
            groups.setdefault(folder_label(path), []).extend(after.feeds_in(path))
    placed = {}
    for label, feed_ids in groups.items():
        for feed_id in feed_ids:
            placed.setdefault(feed_id, []).append(label)
    by_id = {site.feed_id: site for site in sites}
    unplaced = [site.feed_id for site in sites if site.feed_id not in placed]

    site_groups = []
    for label, feed_ids in list(groups.items()) + [(None, unplaced)]:
        lines = []
        for feed_id in feed_ids:
            site = by_id.get(feed_id)
            if site is None:
                continue
            line = [site.feed_id, site.title, site.address]
            if sorted(site.folders) != sorted(placed.get(feed_id, [])):
                line.append(site.folders)
            lines.append(line)
        if lines:
            site_groups.append((label, lines))
    return site_groups


def _still_dead(proposal, sites):
    """The dead entries for those of `sites` that `proposal` found dead, as the rule in
    apps/reorganize/sites.py finds them now, in the proposal's order. Only those sites are checked.
    One that has published since, or been muted, drops out, and one whose cause has changed, such
    as a failing site that works again but has been quiet for years, gets the cause, suggestion and
    month the rule gives it now. The reader's decisions follow their sites by feed id
    (carry_decisions() in apps/reorganize/decisions.py), whatever the entry says."""
    order = {}
    for entry in proposal.get("dead") or []:
        if isinstance(entry, dict):
            order.setdefault(entry.get("feed_id"), len(order))
    entries = dead_sites([site for site in sites if site.feed_id in order])
    return sorted(entries, key=lambda entry: order[entry["feed_id"]])


def _design_lines(targets, view, title_limit=None):
    """The design as the revise call shows it: each target an assign call could file into, with its
    id, name, parent and continues keys, and the path it will have, its names as
    _target_destinations() takes them with `title_limit`."""
    paths = {
        destination["id"]: destination["path"]
        for destination in _target_destinations(targets, view, title_limit)
    }
    lines = []
    for entry in targets:
        if entry.get("id") in paths:
            lines.append(
                {
                    "id": entry["id"],
                    "name": entry.get("name"),
                    "parent": entry.get("parent"),
                    "continues": entry.get("continues") or [],
                    "path": paths.pop(entry["id"]),
                }
            )
    return lines


def _earlier_assignments(answer, view, tidy, same_keys=None, earlier_targets=()):
    """The assignments of an earlier run's `answer` that can still name a folder. A tidy answer names
    folders by key, and the keys follow the tree's order, so each turns into the key the same folder
    has now, and one whose folder is gone or locked drops out. Any other answer names its targets by
    id, which a revision keeps.

    For a team's run, with `same_keys` (same_team_keys()), a tidy assignment keeps only a folder that
    is still the same TeamFolder at the same path, and any other only a target the revision keeps,
    `earlier_targets` (_earlier_targets()). So a site the earlier run filed into a folder that has
    left that path, or into a target made of one, is never filed into another folder that took the
    path or a new target the model gives the same id."""
    answer = answer if isinstance(answer, dict) else {}
    earlier_paths = answer.get("folders") if isinstance(answer.get("folders"), dict) else {}
    keys_now = {tuple(folder["path"]): folder["key"] for folder in view["folders"]}
    assignments = answer.get("assignments") if isinstance(answer.get("assignments"), list) else []
    kept_target_ids = {entry["id"] for entry in earlier_targets}

    earlier = []
    for entry in assignments:
        if not (isinstance(entry, dict) and is_feed_id(entry.get("feed_id"))):
            continue
        folder = entry.get("folder")
        if same_keys is not None and not (
            isinstance(folder, str) and folder in (same_keys if tidy else kept_target_ids)
        ):
            continue
        if tidy:
            path = earlier_paths.get(folder) if isinstance(folder, str) else None
            folder = keys_now.get(tuple(path)) if isinstance(path, list) else None
        if isinstance(folder, str):
            earlier.append(dict(entry, folder=folder))
    return earlier


def _carried_adds(earlier_proposal, proposal, folders, locks, folder_now):
    """`proposal` with each of the earlier proposal's suggested sites, for the same folder while the
    proposal still leaves the reader that folder, as `folder_now` (_folders_now) finds it. One whose
    folder is removed or merged away is dropped, and with_adds() in apps/reorganize/derive.py then
    drops any the proposal cannot make."""
    earlier_adds = [entry for entry in earlier_proposal.get("adds") or [] if isinstance(entry, dict)]
    if not earlier_adds:
        return proposal
    picks = []
    for entry in earlier_adds:
        key = folder_now(entry.get("to"))
        if key is not None:
            picks.append({"feed_id": entry.get("feed_id"), "to": key, "reason": entry.get("reason")})
    return with_adds(proposal, folders, locks, picks)


def _without_unaskable_suggestions(user, folders, locks, proposal, scope=None):
    """`proposal` without the suggested sites for each folder a proposal would not ask about: one
    inside a person's Newsletters (_suggestable_folders), or one it leaves with too few active sites
    (suggest.askable_folders(), the rule find_candidates() asks by, for the team of `scope` when
    there is one). So a folder a revision empties, or moves into Newsletters, loses the suggestions
    it carried. A read of the reader's subscriptions that fails leaves the counting out, so it never
    fails a revision, and where each folder ends up still decides."""
    if not proposal.get("adds"):
        return proposal
    after = final_folders(folders, proposal, locks)
    suggestable = _suggestable_folders(after, scope)
    askable = {folder["key"] for folder in suggestable}
    # The run is outside any transaction (apps/reorganize/tasks.py), so a failed Postgres read leaves
    # the queries after it working.
    try:
        # generate.py: a team site filed in a folder of the person's own neither counts nor is shown, as if muted.
        askable = suggest.askable_folders(user, suggestable, after["muted"] | team_sites(locks), team=scope)
    except DatabaseError as error:
        logging.error(
            " ---> ~FRReorganize could not count a revision's active sites: %s" % type(error).__name__
        )
    kept = [entry for entry in proposal["adds"] if entry["to"] in askable]
    if len(kept) == len(proposal["adds"]):
        return proposal
    return with_adds(proposal, folders, locks, kept)


def _suggestable_folders(after, scope=None):
    """The folders of `after` (derive.final_folders()) that sites can be suggested for: every open
    one but a person's Newsletters folder and the folders inside it, which hold what arrives by email.
    Every open folder of a team's, the `scope`, whose folders hold no email newsletters."""
    if scope is not None:
        return list(after["folders"])
    return [folder for folder in after["folders"] if folder["path"][:1] != [NEWSLETTERS_FOLDER]]


def _created_folders(earlier_proposal, proposal, folders, locks, folder_now):
    """The keys of the new folders among `proposal`'s final folders (derive.final_folders()) that no
    final folder of the earlier proposal is now, as `folder_now` (_folders_now) matches them. A new
    folder the earlier proposal made is matched by the target that makes it or by its identity, so
    one the revision renames or moves is not created by it, whether or not it has suggestions."""
    paths = FolderTree.from_list(folders).folder_keys()
    earlier = {
        folder_now(folder["key"]) for folder in final_folders(folders, earlier_proposal, locks)["folders"]
    }
    return {
        folder["key"]
        for folder in final_folders(folders, proposal, locks)["folders"]
        if folder["key"] not in paths and folder["key"] not in earlier
    }


def _folders_now(earlier_proposal, proposal, folders, locks, earlier_targets, targets):
    """A function from a folder key of `earlier_proposal` to the key the same folder has among
    `proposal`'s final folders (derive.final_folders()), or None when `proposal` leaves the reader
    no such folder.

    A new folder the earlier proposal creates is the target in `earlier_targets` that creates it, so
    while `targets`, the proposal's, keep that target id, it is the folder that target makes, whatever
    it is now called. Every other folder is matched by the identity folder_identities() in
    apps/reorganize/decisions.py gives it, so a folder is found through a rename or a move.

    The earlier proposal numbered its new folders ("n0", "n1", ...) against the tree as it was then,
    and derive.target_folders() numbers them against the tree as it is now, so a folder the reader
    has made or deleted since can shift that numbering. A new folder is therefore found by its
    identity, its name and parent: the earlier target whose new folder now has the identity the
    earlier proposal gives the folder is the one that made it, wherever the numbering puts it. Two
    earlier new folders with the same identity can't be told apart, so neither is tied to a target,
    and they are matched by identity like the rest.
    """
    earlier_identity = folder_identities(earlier_proposal)
    # A folder the proposal has no entry for (a locked one, or every folder when the answer gave
    # nothing usable) is known by its path now.
    paths = FolderTree.from_list(folders).folder_keys()
    known = dict(
        proposal, folders={**{key: {"path": path} for key, path in paths.items()}, **proposal["folders"]}
    )
    identity = folder_identities(known)
    # A dict, so the folders keep their order and a key is looked up at the same cost however many
    # folders there are.
    final_keys = dict.fromkeys(folder["key"] for folder in final_folders(folders, proposal, locks)["folders"])
    keys = {}
    for key in final_keys:
        folder_identity = identity(key)
        if folder_identity is not None:
            keys[folder_identity] = key
    earlier_keys, earlier_folders_now = target_folders(folders, locks, earlier_targets)
    identity_now = folder_identities({"folders": earlier_folders_now})
    made_by = {}
    for target_id, key in earlier_keys.items():
        if key not in paths and identity_now(key) is not None:
            made_by.setdefault(identity_now(key), []).append(target_id)
    created_by = {made: target_ids[0] for made, target_ids in made_by.items() if len(target_ids) == 1}
    keys_by_target, _ = target_folders(folders, locks, targets)

    def folder_now(earlier_key):
        key = keys_by_target.get(created_by.get(earlier_identity(earlier_key)))
        if key not in final_keys:
            key = keys.get(earlier_identity(earlier_key))
        return key

    return folder_now


def pin_newsletters(targets, view):
    """`targets` with the open top-level Newsletters folder kept where and as it is.

    The target that is that folder (one named Newsletters at the top level, or else the first whose
    first open continues key is the folder) keeps the folder under its own name at the top level,
    and every other target loses the folder's key. With no such target, one is added. Sites still
    move in and out of the folder as the assignments say, and the targets inside that target stay
    inside it, so a large Newsletters folder can be split into subfolders.
    """
    key = next((folder["key"] for folder in view["folders"] if folder["path"] == [NEWSLETTERS_FOLDER]), None)
    if key is None:
        return targets

    open_keys = {folder["key"] for folder in view["folders"]}
    entries = [dict(entry) for entry in targets if isinstance(entry, dict)]
    for entry in entries:
        if not isinstance(entry.get("continues"), list):
            entry["continues"] = []
    named = [
        entry
        for entry in entries
        if entry.get("parent") is None
        and (clean_folder_name(entry.get("name")) or "").lower() == "newsletters"
    ]
    continuing = [
        entry
        for entry in entries
        if [other for other in entry["continues"] if other in open_keys][:1] == [key]
    ]
    pinned = (named + continuing + [None])[0]

    for entry in entries:
        entry["continues"] = [other for other in entry["continues"] if other != key]
    if pinned is None:
        used_ids = {entry.get("id") for entry in entries}
        pinned = {"id": NEWSLETTERS_TARGET_ID, "reason": ""}
        while pinned["id"] in used_ids:
            pinned["id"] += "_"
        entries.append(pinned)
    pinned.update(name=NEWSLETTERS_FOLDER, parent=None, continues=[key] + pinned.get("continues", []))
    return entries


def _suggest_sites(
    run, user, folders, locks, proposal, instructions, language, asked=None, icon_request=None, scope=None
):
    """`proposal` with the new sites the model picked for its folders, up to SITES_FETCHED_PER_FOLDER
    each and best first, after the suggested sites it holds already, what to add to the stats, and
    the answer to `icon_request` (_icon_ask), sent with the suggest calls so the two wait together,
    or None without one.

    The folders are the open ones the proposal leaves the reader with every item approved, so a
    folder it creates can get sites and one it removes or merges away gets none, and with `asked`,
    only those whose keys it holds, as a revision asks only about the folders it creates. A person's
    Newsletters folder and every folder inside it hold what arrives by email, so they get none
    either (_suggestable_folders). No site is suggested twice or is one already in a folder, a suggested one included
    (suggest.find_candidates()). Reading the candidates or asking
    the model can only cost suggestions: a store that cannot be read, Postgres included, means none,
    and a suggest call that fails, is declined or runs out of time costs its folders theirs.

    With too little time left to send a suggest call, or with no folder in `asked`, the candidates
    are not looked for at all, since the reads of Elasticsearch, Redis and MongoDB that find them are
    not bound by the run's deadline. Every step is still reported, so progress reaches its total.
    "suggestions" in the stats counts every suggested site the proposal holds, carried ones too.

    With `scope`, a TeamRunScope, the candidates are found for the team's folders as
    suggest.find_candidates() finds them for a team.
    """
    count = SITES_FETCHED_PER_FOLDER
    looks = asked is None or bool(asked)
    out_of_time = looks and run.limits() is None
    found = {"folders": [], "queried": 0, "removed": {}}
    if looks and not out_of_time:
        after = final_folders(folders, proposal, locks)
        open_folders = _suggestable_folders(after, scope)
        try:
            found = suggest.find_candidates(
                user,
                open_folders,
                # generate.py: a team site filed in a folder of the person's own is never shown to the model, and
                # never counts toward a folder's active sites, as a site the proposal mutes doesn't.
                after["muted"] | team_sites(locks),
                folder_limit=SUGGEST_CALLS * FOLDERS_PER_SUGGEST_CALL,
                asked=asked,
                team=scope,
            )
        # The run is outside any transaction (apps/reorganize/tasks.py), so a failed Postgres read
        # leaves the queries after it working.
        except (redis.RedisError, PyMongoError, DatabaseError) as error:
            logging.error(" ---> ~FRReorganize could not look for new sites: %s" % type(error).__name__)
    run.report(FIND_SITES_STEP)

    candidate_folders = found["folders"]
    batches = _batches(candidate_folders, math.ceil(len(candidate_folders) / SUGGEST_CALLS) or 1)
    if len(batches) < SUGGEST_CALLS:
        # The steps no call is needed for are done already.
        run.report(SUGGEST_STEP, SUGGEST_CALLS - len(batches))
    system = prompts.suggest_system(count, suggest.FOLDER_SITES_SHOWN, instructions, language)
    requests = [
        (
            system,
            prompts.suggest_content([(folder.header(), folder.candidates) for folder in batch]),
            prompts.SUGGEST_SCHEMA,
            SUGGEST_EFFORT,
        )
        for batch in batches
    ]

    # The icon call goes last, so a suggest call never waits for a worker behind it.
    extra = [icon_request] if icon_request is not None else []
    steps = [SUGGEST_STEP] * len(requests) + [ICON_STEP] * len(extra)
    results = run.call_all(requests + extra, steps) if steps else []
    icon_result = results[len(requests)] if extra else None

    picks, picked_ids, lost = [], set(), 0
    for batch, result in zip(batches, results[: len(requests)]):
        failure, entries = _answer_entries(result, "folders")
        if failure:
            lost += 1
            continue
        picks += _picked_sites(entries, batch, count, picked_ids)

    if picks:
        # The suggested sites the proposal holds come first, so with_adds() keeps them and their ranks.
        proposal = with_adds(proposal, folders, locks, (proposal.get("adds") or []) + picks)
    return (
        proposal,
        {
            "suggest_folders": found["queried"],
            "suggest_candidates": sum(len(folder.candidates) for folder in candidate_folders),
            "suggestions": len(proposal["adds"]),
            "suggest_batches": len(batches),
            "suggest_skipped_batches": lost,
            "suggest_removed": found["removed"],
            "suggest_out_of_time": out_of_time,
        },
        icon_result,
    )


def _picked_sites(entries, batch, count, picked_ids):
    """The picks of one suggest call's answer, as {"feed_id", "to", "reason"}: for each folder of
    `batch`, at most `count` of the candidates it was shown, in the answer's order. A site already
    in `picked_ids`, picked for a folder earlier in the run, stays there, and each pick taken here
    joins it."""
    by_key = {folder.key: folder for folder in batch}
    folder_names = _folder_names([(folder.key, folder_label(folder.path)) for folder in batch])
    taken = {key: 0 for key in by_key}
    picks = []
    for entry in entries:
        folder_id = _with_folder_id(entry, folder_names).get("folder") if isinstance(entry, dict) else None
        folder = by_key.get(folder_id) if isinstance(folder_id, str) else None
        if folder is None:
            continue
        shown = {candidate["id"] for candidate in folder.candidates}
        chosen = entry.get("picks") if isinstance(entry.get("picks"), list) else []
        for pick in chosen:
            feed_id = pick.get("feed_id") if isinstance(pick, dict) else None
            if taken[folder.key] >= count:
                break
            if not is_feed_id(feed_id) or feed_id not in shown or feed_id in picked_ids:
                continue
            picked_ids.add(feed_id)
            taken[folder.key] += 1
            picks.append({"feed_id": feed_id, "to": folder.key, "reason": pick.get("reason")})
    return picks


def _icon_ask(user, folders, locks, proposal, sites, earlier_icons=(), scope=None):
    """What choosing icons for `proposal` takes, as {"order": the keys of the folders that will
    show no icon (icons.bare_folders(), or for the team of `scope` icons.bare_team_folders()), in the
    new tree's order, "kept": {key: icon} from `earlier_icons` (_carried_icons) for those of them it
    has one for, "asked": the keys of the rest, "request": the call that asks about them, or None
    when there are none}.

    A read of the user's folder icons that fails, or an icon picker that can't be read, leaves every
    folder without a new icon, logged, since choosing icons never fails a run."""
    if scope is not None:
        bare = icons.bare_team_folders(folders, proposal, locks, scope.icon_paths)
    else:
        try:
            bare = icons.bare_folders(user.pk, folders, proposal, locks)
        except PyMongoError as error:
            logging.error(" ---> ~FRReorganize could not read folder icons: %s" % type(error).__name__)
            bare = []
    order = [folder["key"] for folder in bare]
    kept = {}
    for entry in earlier_icons:
        if entry["folder"] in order and entry["folder"] not in kept and icons.is_allowed(entry):
            kept[entry["folder"]] = entry
    asked = [folder for folder in bare if folder["key"] not in kept] if icons.choices()["colors"] else []
    request = None
    if asked:
        system, content, schema = icons.request(asked, sites)
        request = (system, content, schema, ICON_EFFORT)
    return {"order": order, "kept": kept, "asked": {folder["key"] for folder in asked}, "request": request}


def _carried_icons(earlier_proposal, folder_now):
    """The earlier proposal's icons, each with the key its folder has among the revision's final
    folders, as `folder_now` (_folders_now) finds it, and without one whose folder is gone."""
    carried = []
    for entry in earlier_proposal.get("icons") or []:
        key = folder_now(entry.get("folder")) if isinstance(entry, dict) and folder_now else None
        if key is not None:
            carried.append(dict(entry, folder=key))
    return carried


def _with_icons(proposal, ask, result, folders):
    """`proposal` with an icon for each folder of `ask` (_icon_ask) that kept one or that the model's
    `result` chose one for, in the new tree's order, and what to add to the stats. A call that
    failed, was declined or ran out of time leaves the folders it was about without one, and the
    proposal is ready all the same."""
    chosen, failed = {}, False
    if ask["request"] is not None:
        failure, entries = _answer_entries(result, "icons")
        if failure:
            failed = True
            logging.info(" ---> ~FYReorganize chose no folder icons: %s" % failure)
        else:
            chosen = {icon["folder"]: icon for icon in icons.chosen_icons(entries, ask["asked"])}
    picked = {**ask["kept"], **chosen}
    proposal = icons.with_icons(proposal, [picked[key] for key in ask["order"] if key in picked], folders)
    return proposal, {
        "icon_folders": len(ask["asked"]),
        "icons": len(proposal["icons"]),
        "icons_failed": failed,
    }


def _folder_ids(scope):
    """{"folder_ids": {folder key: TeamFolder id}} for a team's run on `scope`, for its answer, or {} for a person's
    own, whose answer stays as it was. Every existing folder key the run's proposal and answer hold is there, read
    from the scope the run worked on (TeamRunScope.key_ids()). The answer is stored with the run and never sent to a
    client (apps/reorganize/views.py summary()), and a revision of the run (same_team_keys()) and its apply read it.
    """
    if scope is None:
        return {}
    return {"folder_ids": scope.key_ids()}


def same_team_keys(proposal, answer, scope):
    """The existing folder keys of an earlier team run's `proposal` and `answer` whose folder is still the same
    TeamFolder at the same path in `scope` (TeamRunScope.same_folder_keys()), by the ids the answer stored
    (_folder_ids()). An answer stored before the ids were has none, and none of its keys is."""
    answer = answer if isinstance(answer, dict) else {}
    proposal_folders = proposal.get("folders") if isinstance(proposal.get("folders"), dict) else {}
    paths = {
        key: entry.get("path")
        for key, entry in proposal_folders.items()
        if isinstance(entry, dict) and "path" in entry
    }
    if isinstance(answer.get("folders"), dict):
        paths.update(answer["folders"])
    return scope.same_folder_keys(paths, answer.get("folder_ids"))


def same_team_folders(proposal, same_keys):
    """`proposal`, an earlier team run's, naming only the existing folders in `same_keys` (same_team_keys()): every
    other existing folder key leaves its "folders" map. The plan engine then applies none of the proposal's items
    that name such a key, or a new folder made inside one (apps/reorganize/plan.py skips an item whose key the map
    lacks), and folder_identities() in apps/reorganize/decisions.py gives it no identity, so no suggested site, icon
    or decision follows it to whichever folder sits at its path now."""
    proposal_folders = proposal.get("folders") if isinstance(proposal.get("folders"), dict) else {}
    kept = {
        key: entry
        for key, entry in proposal_folders.items()
        if not (isinstance(entry, dict) and "path" in entry) or key in same_keys
    }
    return dict(proposal, folders=kept)


def _earlier_targets(answer, view, same_keys=None):
    """The targets of an earlier run's `answer`, each "continues" key turned into the key the same
    folder has now. The keys follow the tree's order, so a folder added or removed since moves them;
    a folder that is gone or locked now drops out.

    For a revision of a team's proposal, with `same_keys` (same_team_keys()), a target that continued
    a folder which is not still open as the same TeamFolder at the path it had is dropped whole, its
    name included, and so is every target inside it: one left out of the team's runs since
    (apps/reorganize/team_scope.py), locked, moved, renamed or gone, one whose path another folder
    has taken since, and one of a run stored before the ids were, which cannot be checked. So the
    model is never shown the name of a folder outside the run or one the earlier proposal gave it,
    and never one meant for another folder as if it carried on the folder at that path now."""
    answer = answer if isinstance(answer, dict) else {}
    earlier_paths = answer.get("folders") if isinstance(answer.get("folders"), dict) else {}
    keys_now = {tuple(folder["path"]): folder["key"] for folder in view["folders"]}
    targets = answer.get("targets") if isinstance(answer.get("targets"), list) else []

    earlier = []
    dropped = set()
    for entry in targets:
        if not isinstance(entry, dict):
            continue
        continues = entry.get("continues") if isinstance(entry.get("continues"), list) else []
        continues = [key for key in continues if isinstance(key, str)]
        paths = [earlier_paths.get(key) for key in continues]
        if same_keys is not None and not all(
            key in same_keys and isinstance(path, list) and tuple(path) in keys_now
            for key, path in zip(continues, paths)
        ):
            if isinstance(entry.get("id"), str):
                dropped.add(entry["id"])
            continue
        earlier.append(
            {
                "id": entry.get("id"),
                "name": entry.get("name"),
                "parent": entry.get("parent"),
                "continues": [
                    keys_now[tuple(path)]
                    for path in paths
                    if isinstance(path, list) and tuple(path) in keys_now
                ],
                "reason": entry.get("reason"),
            }
        )
    # generate.py: a target inside a dropped one goes too, wherever the answer lists it.
    while dropped:
        inside = [
            entry for entry in earlier if isinstance(entry["parent"], str) and entry["parent"] in dropped
        ]
        earlier = [entry for entry in earlier if entry not in inside]
        dropped = {entry["id"] for entry in inside if isinstance(entry["id"], str)}
    return earlier


def call_limits(time_left):
    """{"timeout", "retries"} for a call that must be back within `time_left` seconds, or None.

    A call keeps as many of its REQUEST_RETRIES as fit with every attempt waiting at least
    MIN_ANSWER_TIMEOUT for its answer. Its attempts share the time left evenly, up to REQUEST_TIMEOUT
    each, after CONNECT_TIMEOUT for each connection and RETRY_WAIT before each retry, so all of them
    together end in time. None means not even one attempt with MIN_ANSWER_TIMEOUT fits.
    """
    for retries in range(REQUEST_RETRIES, -1, -1):
        attempts = retries + 1
        per_attempt = (time_left - retries * RETRY_WAIT) / attempts - CONNECT_TIMEOUT
        timeout = int(min(REQUEST_TIMEOUT, per_attempt))
        if timeout >= MIN_ANSWER_TIMEOUT:
            return {"timeout": timeout, "retries": retries}
    return None


def call_model(system, content, schema, effort, timeout=REQUEST_TIMEOUT, retries=REQUEST_RETRIES):
    """One request to ANTHROPIC_MODEL whose answer is JSON matching `schema`.

    Returns {"data": the answer as a dict, or None, "stop_reason", "input_tokens", "output_tokens"}.
    A failed request has stop_reason ERROR_STOP_REASON. A declined or cut off one has no data; a
    partial answer is never parsed. Each attempt connects within CONNECT_TIMEOUT and waits up to
    `timeout` seconds for the answer, and the SDK retries rate limits, server errors and timeouts on
    its own, `retries` times.
    """
    # A client made with its own timeout uses it as it is. The SDK works out a timeout of its own
    # from max_tokens only for a client left at its default (Messages.create in anthropic 0.75).
    client = anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY,
        timeout=anthropic.Timeout(timeout, connect=CONNECT_TIMEOUT),
        max_retries=retries,
    )
    try:
        response = client.messages.create(
            model=ANTHROPIC_MODEL,
            max_tokens=MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": content}],
            # anthropic 0.75 has no output_config parameter, so it goes in the body. ANTHROPIC_MODEL
            # has no server-side fallback, so a declined request stays declined.
            extra_body={
                "output_config": {"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            },
        )
    except anthropic.APIStatusError as error:
        logging.error(" ---> ~FRReorganize model call failed with status %s" % error.status_code)
        return {"data": None, "stop_reason": ERROR_STOP_REASON, "input_tokens": 0, "output_tokens": 0}
    except anthropic.APIError as error:
        logging.error(" ---> ~FRReorganize model call failed: %s" % type(error).__name__)
        return {"data": None, "stop_reason": ERROR_STOP_REASON, "input_tokens": 0, "output_tokens": 0}

    input_tokens, output_tokens = _usage_tokens(response.usage)
    result = {
        "data": None,
        "stop_reason": response.stop_reason,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
    }
    if response.stop_reason in DECLINED_STOP_REASONS:
        details = getattr(response, "stop_details", None)
        category = (
            details.get("category") if isinstance(details, dict) else getattr(details, "category", None)
        )
        logging.info(" ---> ~FYReorganize model call stopped: %s (%s)" % (response.stop_reason, category))
        return result

    text = next(
        (
            block.text
            for block in response.content
            if getattr(block, "type", None) == "text" and isinstance(getattr(block, "text", None), str)
        ),
        None,
    )
    try:
        data = json.loads(text) if text is not None else None
    except ValueError:
        data = None
    result["data"] = data if isinstance(data, dict) else None
    return result


class _Run:
    """The model calls of one generate_proposal() run: their tokens and cost, and the progress reports.

    Each call records its own usage once its answer is handed over, priced on its own prompt, since
    the price per token of ANTHROPIC_MODEL rises for a long prompt (MODEL_PRICING in
    utils/llm_costs.py) and the calls of a run are each short of that while their sum is not. So every
    answered call is recorded exactly once, whether the run finishes, fails, or stops waiting for it
    at its deadline. call_all() makes calls from worker threads, so the run's sums are kept under a
    lock; they count every answer the run has taken. Progress is only ever reported from the thread
    that runs generate_proposal(), so `progress` is never called from two threads at once, and the
    clock is only read there too.
    """

    def __init__(self, user, model_call, progress, total, deadline=None, clock=time.monotonic, team_id=None):
        self.user = user
        # generate.py: the team whose folders a team's run reorganizes, which its cost records name, or None.
        self.team_id = team_id
        self.model_call = model_call
        self.progress = progress
        self.total = total
        self.deadline = deadline
        self.clock = clock
        self.done = 0
        self.lock = threading.Lock()
        # Every usage record of the run carries it, so a run's records can be found together.
        self.run_id = uuid.uuid4().hex
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost = 0.0

    def ask(self, index, request, step, limits, messages):
        """Make the call for `request`, a (system, content, schema, effort), in a worker thread.

        It puts (ANSWERED, index, result, None) on `messages` the moment the model is back, with its
        tokens already in the run's sums, and only then records its usage, so however long that write
        takes, it never holds an answer the run is waiting for. Anything raised before the hand-off
        puts (ANSWERED, index, None, the error) there instead, for call_all() to raise in the run's
        thread. call_all() hears separately when the worker is done with the call (_worker_ended).
        """
        try:
            system, content, schema, effort = request
            result = self.model_call(system, content, schema, effort, **limits)
            input_tokens = _token_count(result.get("input_tokens"))
            output_tokens = _token_count(result.get("output_tokens"))
            cost = LLMCostTracker.calculate_cost(ANTHROPIC_MODEL, input_tokens, output_tokens)
            with self.lock:
                self.input_tokens += input_tokens
                self.output_tokens += output_tokens
                self.cost += cost
        # Whatever is raised before the hand-off has to reach the run's thread, or the run would wait
        # on an answer that never comes.
        except BaseException as error:
            messages.put((ANSWERED, index, None, error))
            return
        messages.put((ANSWERED, index, result, None))
        if not (input_tokens or output_tokens):
            return
        try:
            # utils/llm_costs.py writes this feature's usage to Redis and MongoDB only, with no Django
            # ORM query, so a worker thread can record it.
            LLMCostTracker.record_usage(
                provider="anthropic",
                model=ANTHROPIC_MODEL,
                feature=COST_FEATURE,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                user_id=self.user.pk,
                request_id=self.run_id,
                metadata={
                    "step": step,
                    "effort": effort,
                    "stop_reason": result.get("stop_reason"),
                    **({"team_id": self.team_id} if self.team_id is not None else {}),
                },
            )
        # The answer is in, so the run goes on, and what goes missing is the run's cost record for this
        # call. The failure is logged here, where it happens: call_all() may have taken its last answer
        # and stopped reading `messages` before this worker ends.
        except Exception as error:
            logging.error(
                " ---> ~FRReorganize could not record a model call's usage, so its cost record is missing: %s"
                % type(error).__name__
            )

    def call_all(self, requests, step):
        """ask() for each of `requests`, a list of (system, content, schema, effort), sent in order
        with up to ASSIGN_WORKERS out at once and each with the limits() of the moment it is sent,
        reporting `step` as each one answers, or with a list of steps, each request's own. Returns
        the results in the order of `requests`, with None for each one the run's time ran out on:
        not sent because too little was left, or still out at the deadline.

        A request is sent only when a worker is free to start it at once, and a worker still writing
        an earlier answer's usage is not, so the limits a call is sent with are the ones it starts
        with. A request whose turn comes once too little time is left for any call is not sent.

        The wait for the calls out ends at the deadline, however their requests are going, since the
        timeouts call_limits() gives them bound each read and write of a request but not its whole
        length. Answers already back when the run stops waiting are kept, even one that came back
        just after the deadline, since the deadline bounds the waiting and an answer that is back
        takes no time to use. A call still out then keeps its worker thread until its request ends,
        and nothing waits for that: its answer is never read, and ask() records its usage when it
        returns.

        A call that raises fails the run as soon as it is seen: the requests not yet sent never
        are, and the calls still out are not waited for.
        """
        steps = step if isinstance(step, list) else [step] * len(requests)
        results = [None] * len(requests)
        unsent = deque(enumerate(requests))
        # The requests sent whose answers have not been taken, and the workers making a call or
        # writing its usage.
        out = set()
        busy = 0
        messages = queue.SimpleQueue()
        sending = True
        executor = ThreadPoolExecutor(max_workers=ASSIGN_WORKERS, thread_name_prefix="reorganize-assign")
        try:
            while unsent or out:
                while sending and unsent and busy < ASSIGN_WORKERS:
                    limits = self.limits()
                    if limits is None:
                        # The time left only shrinks, so no later request would fit either.
                        sending = False
                        break
                    index, request = unsent.popleft()
                    future = executor.submit(self.ask, index, request, steps[index], limits, messages)
                    future.add_done_callback(partial(_worker_ended, messages, index))
                    out.add(index)
                    busy += 1
                if not out and not (sending and unsent):
                    break
                # The wait lasts as long as the run's clock says is left, and the clock is read
                # again after every wake, so a wait never runs past the deadline by that clock.
                # Once it has passed, only the answers already back are taken.
                time_left = self.time_left()
                time_up = time_left is not None and time_left <= 0
                try:
                    if time_up:
                        kind, index, result, error = messages.get_nowait()
                    else:
                        kind, index, result, error = messages.get(timeout=time_left)
                except queue.Empty:
                    if time_up:
                        break
                    continue
                if kind == FREE:
                    busy -= 1
                    if index in out:
                        # The worker ended without handing an answer over, so none is coming.
                        raise error or RuntimeError("A reorganize call ended without an answer")
                    continue
                out.discard(index)
                if error is not None:
                    raise error
                results[index] = result
                self.report(steps[index])
        finally:
            # Never waits for a call still out, so a request that will not end cannot hold the run.
            executor.shutdown(wait=False, cancel_futures=True)
        # One report for them all, a step at a time, since each report is a MongoDB write and a
        # published event in apps/reorganize/tasks.py, made just when the run is short of time.
        left = Counter(steps[index] for index in sorted(out) + [index for index, _ in unsent])
        for left_step, count in left.items():
            self.report(left_step, count)
        return results

    def time_left(self):
        """Seconds left before the run's deadline by its clock, or None without a deadline."""
        return None if self.deadline is None else self.deadline - self.clock()

    def limits(self):
        """The timeout and retries for a call sent now: call_limits() for the time left before the
        run's deadline, or REQUEST_TIMEOUT and REQUEST_RETRIES without one."""
        time_left = self.time_left()
        if time_left is None:
            return {"timeout": REQUEST_TIMEOUT, "retries": REQUEST_RETRIES}
        return call_limits(time_left)

    def report(self, step, count=1):
        self.done += count
        if self.progress:
            self.progress(step, self.done, self.total)

    def spent(self):
        """{"input_tokens", "output_tokens", "cost"} of the calls back so far, cost in dollars."""
        with self.lock:
            return {
                "input_tokens": self.input_tokens,
                "output_tokens": self.output_tokens,
                "cost": round(self.cost, 6),
            }


def _worker_ended(messages, index, future):
    """Put (FREE, index, None, what it raised or None) on `messages` once the worker making call
    `index` in _Run.call_all() is done with it.

    It runs when _Run.ask() has ended, however it ended, even by raising past its own handling, so
    the run always learns the worker is free and is never left waiting on an answer that cannot
    come. ask() puts its answer before it ends, so that answer is ahead of this on `messages`.
    """
    error = None if future.cancelled() else future.exception()
    messages.put((FREE, index, None, error))


def _answer_entries(result, key):
    """(failure code or None, the answer's list under `key`) for one model_call result, or for None,
    a call the run's time ran out on."""
    if result is None:
        return OUT_OF_TIME, None
    if result.get("stop_reason") in DECLINED_STOP_REASONS:
        return MODEL_DECLINED, None
    data = result.get("data")
    entries = data.get(key) if isinstance(data, dict) else None
    if not isinstance(entries, list):
        return MODEL_FAILED, None
    return None, entries


def _folder_names(folders):
    """{a value an answer may name a folder by: that folder's id}, for `folders` as (id, path label).

    The model is shown each folder's id beside its path and sometimes answers with the path. So a
    folder is named by its id, and also by its exact path label when no other folder has that label
    and it is not some folder's id. ROOT_KEY always means the top level, so a folder literally named
    "root" is named only by its id. A value that is neither names no folder.
    """
    ids = {folder_id for folder_id, _ in folders}
    label_counts = Counter(label for _, label in folders)
    names = {
        label: folder_id
        for folder_id, label in folders
        if label_counts[label] == 1 and label not in ids and label != ROOT_KEY
    }
    names.update((folder_id, folder_id) for folder_id in ids)
    return names


def _with_folder_id(entry, folder_names):
    """`entry` with its "folder" turned into the id it names in `folder_names`, or as it was."""
    folder = entry.get("folder") if isinstance(entry, dict) else None
    if isinstance(folder, str) and folder in folder_names:
        return dict(entry, folder=folder_names[folder])
    return entry


def _files_into_a_folder(entry, batch_ids):
    """Whether an assignment names a site of its batch and a folder. A proposal never moves a site
    out to the top level, so an assignment to it is dropped."""
    return isinstance(entry, dict) and entry.get("feed_id") in batch_ids and entry.get("folder") != ROOT_KEY


def _target_destinations(targets, view, title_limit=None):
    """The folders an assign call may file into: each target with its path and the current folders
    it carries on. A target's name counts only when clean_folder_name() takes it with `title_limit`
    (plan.team_title_limit()), as derive.build_proposal() takes it, so a target it would not make is
    not offered."""
    paths = {folder["key"]: folder["path"] for folder in view["folders"]}
    by_id = {}
    for entry in targets:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str) and entry["id"] != ROOT_KEY:
            by_id.setdefault(entry["id"], entry)

    def continued(entry):
        keys = entry.get("continues") if isinstance(entry.get("continues"), list) else []
        return [key for key in keys if isinstance(key, str) and key in paths]

    def name(entry):
        keys = continued(entry)
        return clean_folder_name(entry.get("name"), title_limit) or (paths[keys[0]][-1] if keys else None)

    def path(target_id):
        names, seen = [], set()
        while target_id in by_id and target_id not in seen:
            seen.add(target_id)
            names.insert(0, name(by_id[target_id]) or target_id)
            target_id = by_id[target_id].get("parent")
        return names

    destinations = []
    for target_id, entry in by_id.items():
        if name(entry) is None:
            continue
        destinations.append(
            {
                "id": target_id,
                "path": folder_label(path(target_id)),
                "continues": [folder_label(paths[key]) for key in continued(entry)],
            }
        )
    return destinations


def _batches(items, size):
    """`items` in order, in lists of `size` and a shorter last one."""
    batches = []
    for start in range(0, len(items), size):
        end = start + size
        batches.append(items[start:end])
    return batches


def _even_sample(items, limit):
    """`limit` of `items` spread evenly across them, in their order, or all of them if they fit."""
    if len(items) <= limit:
        return items
    return [items[index * len(items) // limit] for index in range(limit)]


def _run_input(user, locks, scope):
    """(the stored list a run reorganizes, the locks it works with, the account whose subscriptions
    describe its sites).

    For a person's own folders: their stored tree, `locks` with what the run leaves alone of their
    team, and the person. For a team's, `scope` (apps/reorganize/team_scope.py TeamRunScope), read as
    the run's task began: the content of the team's top level folder, `locks`, the team's own, with
    every folder the run does not cover and the sites those hold, and the account holding the team's
    sites. Nothing of anyone's own folders is read for a team's run."""
    if scope is not None:
        return scope.folders, scope.locks(locks), scope.holder_id
    folders = _stored_folders(user)
    # generate.py: what the run leaves alone of the person's team, read as the run starts (apps/reorganize/teams.py).
    return folders, with_team(user, locks, folders), user.pk


def _stored_folders(user):
    folders = UserSubscriptionFolders.objects.filter(user=user).values_list("folders", flat=True).first()
    return json.loads(folders) if folders else []


def _usage_tokens(usage):
    """(input tokens, output tokens) of a response. Cached input tokens count as input, so the input
    count is the whole prompt, the length that picks a price in LLMCostTracker.calculate_cost()."""
    input_tokens = sum(
        _token_count(getattr(usage, field, None))
        for field in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    return input_tokens, _token_count(getattr(usage, "output_tokens", None))


def _token_count(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0
