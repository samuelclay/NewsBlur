"""Prometheus gauges for the Reorganize with AI tab of the web Organize sites dialog (apps/reorganize).

Every number but the growth prompt's is worked out from the MReorganizeProposal documents in
apps/reorganize/models.py, one per run, so nothing is counted as it happens:

- The funnel: distinct readers in the last 24 hours who asked for a proposal, got one, applied one
  and undid one, by plan, since applying needs Premium Archive or Pro (apps/reorganize/apply.py).
- The runs started in the last 24 hours: by level, kind and outcome, with their batches, and by kind
  (a first proposal or a revision) the tokens, cost and sites of every run that recorded its model
  calls' usage, whatever its outcome, their run time by whether they made a proposal, changed nothing
  or failed, and how readers set the folder size.
- What readers accept: over the proposals applied in the last 30 days, what became of the proposed
  site moves, folder changes, dead sites and suggested sites, counting the suggested sites the
  reader's level offered.
- The growth prompt that invites readers in: its rollout's share of readers today, and its daily
  counts in MReorganizePromptDay, totalled.

Requests to each of the dialog's endpoints are charted from the request metrics django-prometheus
already records (view_method:django_requests:rate2m in docker/prometheus/rules.yml).
"""

import datetime
import statistics
import time
from collections import Counter

from django.shortcuts import render
from django.views import View

from apps.reorganize import rollout, usage
from apps.reorganize.apply import ALREADY_APPLIED, NOT_FOUND, NOT_READY
from apps.reorganize.generate import (
    MODEL_DECLINED,
    MODEL_FAILED,
    NO_API_KEY,
    NOTHING_TO_ORGANIZE,
    UNCHANGED,
)
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    DEFAULT_FOLDER_SIZE,
    FAILED,
    LEVELS,
    NO_FOLDER_LIMIT,
    PROMPT_EVENTS,
    PROPOSAL_EXPIRED,
    READY,
    REPLACED,
    UNDONE,
    WORKING,
    MReorganizePromptDay,
    MReorganizeProposal,
)
from apps.reorganize.tasks import RUN_FAILED
from apps.reorganize.team_scope import NOT_ALLOWED, TEAM_INACTIVE, TEAM_MOVING

DAY = datetime.timedelta(hours=24)
MONTH = datetime.timedelta(days=30)

# The statuses of a run that made a proposal, whatever the reader has done with it since. A team's proposal that
# expired made one too, though it is stored as failed (Reorganize.made_proposal()).
MADE_STATUSES = (READY, REPLACED, APPLYING, APPLIED, UNDONE)
KINDS = ("proposal", "revision")
STEPS = ("asked", "got", "applied", "undid")
# Every error a failed run is stored with: generate_proposal()'s failures (apps/reorganize/generate.py),
# a run that raised or could not be queued (apps/reorganize/tasks.py), one failed as stale, and a team's
# run failed as stale that no task began (apps/reorganize/usage.py fail_stale_runs), a revision whose
# proposal stopped being ready while it worked
# (_Run.ready() in apps/reorganize/tasks.py), one whose proposal was gone when it started, and a team's
# run whose task found its asker no longer the team's owner or a manager, the team lapsed, or a hand over
# moving the team's sites (_team_scope() in apps/reorganize/tasks.py). Any other error counts as
# "other_error", so the outcome label keeps a fixed set of values.
ERRORS = (
    NO_API_KEY,
    NOTHING_TO_ORGANIZE,
    MODEL_DECLINED,
    MODEL_FAILED,
    RUN_FAILED,
    usage.NOT_QUEUED,
    usage.STALLED,
    usage.NOT_STARTED,
    REPLACED,
    NOT_READY,
    ALREADY_APPLIED,
    NOT_FOUND,
    NOT_ALLOWED,
    TEAM_INACTIVE,
    TEAM_MOVING,
)
# A run that made a proposal has the outcome "ready", even once it has been replaced or applied, or once
# a team's proposal expired unapplied (PROPOSAL_EXPIRED in apps/reorganize/models.py). A revision whose
# answer changed nothing the proposal does fails as UNCHANGED, and is no error of the model's or the run's,
# so it has an outcome of its own.
OUTCOMES = ("working", "ready", UNCHANGED) + ERRORS + ("other_error",)
# What acceptance() sums over the applied proposals, one value per proposal.
ACCEPTANCE_FIELDS = (
    "moves",
    "moves_applied",
    "moves_rejected",
    "moves_skipped",
    "moves_redirected",
    "ops",
    "ops_rejected",
    "ops_skipped",
    "dead",
    "dead_suggest_mute",
    "dead_suggest_unsubscribe",
    "muted",
    "unsubscribed",
    "adds",
    "adds_added",
    "adds_rejected",
    "adds_skipped",
)


class Reorganize(View):
    def get(self, request):
        """Prometheus metrics endpoint for Reorganize with AI usage, as the module docstring describes."""
        start_time = time.time()
        # The documents store naive UTC dates, the ones usage.clock() reads.
        now = usage.clock()
        chart_name = "reorganize"
        chart_type = "gauge"
        lines = {}

        def metric(name, value, **labels):
            label_text = ",".join([f'metric="{name}"'] + [f'{key}="{val}"' for key, val in labels.items()])
            lines[label_text] = f"{chart_name}{{{label_text}}} {round(value, 2)}"

        runs = self.runs_since(now - DAY)
        self.funnel(metric, runs, now - DAY)
        self.run_counts(metric, runs)
        self.acceptance(metric, now - MONTH)
        self.prompt(metric)

        metric("scrape_duration_ms", (time.time() - start_time) * 1000)
        context = {
            "data": lines,
            "chart_name": chart_name,
            "chart_type": chart_type,
        }
        return render(request, "monitor/prometheus_data.html", context, content_type="text/plain")

    def runs_since(self, since):
        """One small row per run started since `since`: who asked, for what, and how it ended. The
        proposal, the model's answer and the undo snapshot stay in MongoDB."""
        return list(
            MReorganizeProposal._get_collection().aggregate(
                [
                    {"$match": {"created_date": {"$gte": since}}},
                    {
                        "$project": {
                            "_id": 0,
                            "user_id": 1,
                            "status": 1,
                            "level": 1,
                            "error": 1,
                            "revision": {"$gt": ["$revises", None]},
                            "find_dead": {"$eq": ["$find_dead", True]},
                            "find_sites": {"$eq": ["$find_sites", True]},
                            "max_folder_sites": 1,
                            "instructions": {"$gt": [{"$strLenCP": {"$ifNull": ["$instructions", ""]}}, 0]},
                            "sites": "$stats.sites",
                            "batches": "$stats.batches",
                            "skipped_batches": "$stats.skipped_batches",
                            "input_tokens": "$stats.input_tokens",
                            "output_tokens": "$stats.output_tokens",
                            "cost": "$stats.cost",
                            # A run failed as stale has no finished_date, so its time is unknown.
                            "seconds": {
                                "$divide": [{"$subtract": ["$finished_date", "$created_date"]}, 1000]
                            },
                        }
                    },
                ]
            )
        )

    def funnel(self, metric, runs, since):
        """Distinct readers at each step in the last 24 hours, by their plan now.

        "asked" started a run, a first proposal or a revision. "got" started a run that made a
        proposal. "applied" and "undid" started an apply or finished an undo, whenever the proposal
        was made.
        """
        collection = MReorganizeProposal._get_collection()
        steps = {
            "asked": {run["user_id"] for run in runs},
            "got": {run["user_id"] for run in runs if self.made_proposal(run)},
            "applied": set(collection.distinct("user_id", {"applied_date": {"$gte": since}})),
            "undid": set(collection.distinct("user_id", {"undone_date": {"$gte": since}})),
        }
        archive = usage.archive_readers(set().union(*steps.values()))
        for step in STEPS:
            metric("readers", len(steps[step] & archive), step=step, plan=usage.ARCHIVE_PLAN)
            metric("readers", len(steps[step] - archive), step=step, plan=usage.OTHER_PLAN)

    def prompt(self, metric):
        """The growth prompt that invites readers into Reorganize with AI: today's share of readers it
        reaches (apps/reorganize/rollout.py), and how often it was shown, clicked and dismissed by
        plan, totalled over every day so far, so Grafana's increase() gives any window."""
        metric("prompt_percent", rollout.current_percent())
        totals = list(
            MReorganizePromptDay._get_collection().aggregate(
                [
                    {
                        "$group": {
                            "_id": None,
                            **{
                                f"{event}_{plan}": {"$sum": f"$counts.{event}.{plan}"}
                                for event in PROMPT_EVENTS
                                for plan in usage.PLANS
                            },
                        }
                    }
                ]
            )
        )
        totals = totals[0] if totals else {}
        for event in PROMPT_EVENTS:
            for plan in usage.PLANS:
                metric("prompt_events", totals.get(f"{event}_{plan}", 0), event=event, plan=plan)

    def run_counts(self, metric, runs):
        """The runs started in the last 24 hours: how many of each level, kind and outcome, and for the
        runs that made a proposal, their batches. Tokens, cost and sites by kind cover every run of
        that kind that recorded its model calls' usage, whatever its outcome, in the totals and per
        run alike. Run time covers every finished run, by whether it made a proposal ("ready"), was a
        revision that changed nothing ("unchanged") or failed otherwise ("failed").

        A first proposal makes many model calls, and a revision one small call that edits a proposal,
        with suggest calls for the folders it creates when the proposal looked for new sites
        (apps/reorganize/generate.py), so tokens, cost, sites and run time are given by kind, which
        keeps a run of revisions from pulling a proposal's per-run figures down. Only first proposals
        choose to search for dead and new sites or take the reader's instructions, and only they
        have batches, so those count first proposals alone; a revision only copies the options of
        the proposal it revises.
        """
        kinds = Counter((run.get("level"), self.kind(run)) for run in runs)
        for level in LEVELS:
            for kind in KINDS:
                metric("runs", kinds[(level, kind)], level=level, kind=kind)

        outcomes = Counter(self.outcome(run) for run in runs)
        for outcome in OUTCOMES:
            metric("runs_by_outcome", outcomes[outcome], outcome=outcome)
        proposals = [run for run in runs if self.kind(run) == "proposal"]
        metric("runs_with", sum(1 for run in proposals if run["find_dead"]), option="find_dead")
        metric("runs_with", sum(1 for run in proposals if run["find_sites"]), option="find_sites")
        metric("runs_with", sum(1 for run in proposals if run["instructions"]), option="instructions")
        # How readers set the folder size: how many asked for no limit, and the middle of the limits
        # the others chose. A proposal made before there was a choice counts as the default.
        sizes = [run.get("max_folder_sites", DEFAULT_FOLDER_SIZE) for run in proposals]
        metric("runs_with", sizes.count(NO_FOLDER_LIMIT), option="no_folder_limit")
        if any(sizes):
            metric("folder_size", statistics.median(size for size in sizes if size), stat="median")

        made = [run for run in runs if self.made_proposal(run)]
        metric("batches", sum(run.get("batches") or 0 for run in made))
        metric("skipped_batches", sum(run.get("skipped_batches") or 0 for run in made))
        metric("runs_with_skipped_batches", sum(1 for run in made if run.get("skipped_batches")))
        # A revision that changed nothing is stored as failed, but it is timed apart from real failures.
        unchanged = [run for run in runs if run.get("status") == FAILED and run.get("error") == UNCHANGED]
        failed = [
            run
            for run in runs
            if run.get("status") == FAILED and run.get("error") != UNCHANGED and not self.made_proposal(run)
        ]
        # Every run that stored stats has input_tokens (_Run.spent() in apps/reorganize/generate.py),
        # and a run whose model calls never answered, or that failed before stats were kept for
        # failed runs, stored none.
        recorded = [run for run in runs if run.get("input_tokens") is not None]
        for kind in KINDS:
            made_of_kind = [run for run in made if self.kind(run) == kind]
            answered = [run for run in recorded if self.kind(run) == kind]
            for direction in ("input", "output"):
                tokens = sum(run.get(f"{direction}_tokens") or 0 for run in answered)
                metric("tokens", tokens, direction=direction, kind=kind, stat="total")
                if answered:
                    metric("tokens", tokens / len(answered), direction=direction, kind=kind, stat="per_run")
            cost = sum(run.get("cost") or 0 for run in answered)
            metric("cost_cents", cost * 100, kind=kind, stat="total")
            if answered:
                metric("cost_cents", cost * 100 / len(answered), kind=kind, stat="per_run")
                sites = [run.get("sites") or 0 for run in answered]
                metric("sites_per_run", sum(sites) / len(sites), kind=kind, stat="average")
                metric("sites_per_run", max(sites), kind=kind, stat="max")

            for outcome, finished in (("ready", made_of_kind), ("failed", failed), (UNCHANGED, unchanged)):
                seconds = [
                    run["seconds"]
                    for run in finished
                    if run.get("seconds") is not None and self.kind(run) == kind
                ]
                if seconds:
                    metric(
                        "run_seconds", statistics.median(seconds), outcome=outcome, kind=kind, stat="median"
                    )
                    metric("run_seconds", max(seconds), outcome=outcome, kind=kind, stat="max")

    def kind(self, run):
        return "revision" if run["revision"] else "proposal"

    def made_proposal(self, run):
        """Whether `run` made a proposal, whatever became of it since: still ready, replaced, applied or
        undone, or a team's proposal that expired before anyone applied it, which is stored as failed
        with PROPOSAL_EXPIRED (settle() in apps/reorganize/team_proposals.py)."""
        status = run.get("status")
        return status in MADE_STATUSES or (status == FAILED and run.get("error") == PROPOSAL_EXPIRED)

    def outcome(self, run):
        status = run.get("status")
        if status == WORKING:
            return "working"
        if status == FAILED and not self.made_proposal(run):
            return run.get("error") if run.get("error") in ERRORS + (UNCHANGED,) else "other_error"
        return "ready"

    def acceptance(self, metric, since):
        """What became of what the AI proposed, over the proposals applied since `since`.

        Applied proposals are those whose apply finished, undone since or not. Each item is counted
        once, by what the reader decided (apps/reorganize/plan.py resolve_decisions) and what the apply
        did (the result apps/reorganize/apply.py stores):

        - Site moves: "applied" moved or copied the site, into the proposal's folder or one the
          reader chose instead, and "moves_redirected" counts the latter apart. "rejected" is a
          move the reader turned down. "skipped" is one the apply could not make, such as a site no
          longer in its folder. "other" is the rest, which changed nothing: a copy the reader never
          accepted, a move into a new folder whose creation the reader turned down, or a site
          unsubscribed as dead.
        - Folder changes (create, rename, nest, merge, remove): "rejected" is one the reader turned
          down, "skipped" one the apply could not make, and "accepted" the rest, which the reader let
          stand. The result does not record which of those took effect, so "accepted" includes a new
          folder the apply dropped again because none of its sites arrived.
        - Dead sites: "suggested" is what the AI suggested for each, mute or unsubscribe. "done" is
          what the apply did: muted, unsubscribed, or kept, which covers the reader's choice to keep
          a site, a site in a locked folder and one that was muted already.
        - Suggested sites: "proposed" counts the ones the reader's level offered when they applied,
          not every one fetched, since the review shows no others (adds_in_play() in
          apps/reorganize/models.py). "added" is a site the apply subscribed the reader to.
          "rejected" is one offered that the reader turned down. "skipped" is one the apply could
          not add, such as one past the plan's site limit. "other" is the rest, which added
          nothing: a site for a new folder whose creation the reader turned down.
        """
        rows = list(
            MReorganizeProposal._get_collection().aggregate(
                [
                    # apply_proposal() in apps/reorganize/apply.py stores `result`, which always holds
                    # "moved", only once the apply finished. An undo of an interrupted apply takes the
                    # proposal from applying to undone without one, and status cannot tell them apart.
                    {"$match": {"applied_date": {"$gte": since}, "result.moved": {"$exists": True}}},
                    {
                        "$project": {
                            "moves": _size("$proposal.moves"),
                            "moves_applied": {
                                "$add": [
                                    {"$ifNull": ["$result.moved", 0]},
                                    {"$ifNull": ["$result.copied", 0]},
                                ]
                            },
                            "moves_rejected": _count_where(
                                {"$objectToArray": {"$ifNull": ["$decisions.moves", {}]}},
                                {"$eq": ["$$item.v.arrive", False]},
                            ),
                            "moves_skipped": _skipped_from("moves"),
                            "moves_redirected": {"$ifNull": ["$result.redirected", 0]},
                            "ops": _size("$proposal.ops"),
                            "ops_rejected": _count_where(
                                {"$objectToArray": {"$ifNull": ["$decisions.ops", {}]}},
                                {"$eq": ["$$item.v", False]},
                            ),
                            "ops_skipped": _skipped_from("ops"),
                            "dead": _size("$proposal.dead"),
                            "dead_suggest_mute": _count_where(
                                "$proposal.dead", {"$eq": ["$$item.suggest", "mute"]}
                            ),
                            "dead_suggest_unsubscribe": _count_where(
                                "$proposal.dead", {"$eq": ["$$item.suggest", "unsubscribe"]}
                            ),
                            "muted": {"$ifNull": ["$result.muted", 0]},
                            "unsubscribed": {"$ifNull": ["$result.unsubscribed", 0]},
                            # An apply stores the suggested sites the reader's level offered and
                            # those turned down. One stored before it had levels offered them all.
                            "adds": {"$ifNull": ["$result.suggested", _size("$proposal.adds")]},
                            "adds_added": {"$ifNull": ["$result.added", 0]},
                            "adds_rejected": {
                                "$ifNull": [
                                    "$result.suggested_rejected",
                                    _count_where(
                                        {"$objectToArray": {"$ifNull": ["$decisions.adds", {}]}},
                                        {"$eq": ["$$item.v", False]},
                                    ),
                                ]
                            },
                            "adds_skipped": _skipped_from("adds"),
                        }
                    },
                    {
                        "$group": {
                            "_id": None,
                            "proposals": {"$sum": 1},
                            **{field: {"$sum": f"${field}"} for field in ACCEPTANCE_FIELDS},
                        }
                    },
                ]
            )
        )
        totals = Counter(rows[0] if rows else {})

        metric("applied_proposals", totals["proposals"])
        moves_other = (
            totals["moves"] - totals["moves_applied"] - totals["moves_rejected"] - totals["moves_skipped"]
        )
        metric("moves", totals["moves"], state="proposed")
        metric("moves", totals["moves_applied"], state="applied")
        metric("moves", totals["moves_rejected"], state="rejected")
        metric("moves", totals["moves_skipped"], state="skipped")
        metric("moves", max(0, moves_other), state="other")
        # A count of its own rather than a state, since these are among the applied moves.
        metric("moves_redirected", totals["moves_redirected"])

        ops_accepted = totals["ops"] - totals["ops_rejected"] - totals["ops_skipped"]
        metric("folder_changes", totals["ops"], state="proposed")
        metric("folder_changes", max(0, ops_accepted), state="accepted")
        metric("folder_changes", totals["ops_rejected"], state="rejected")
        metric("folder_changes", totals["ops_skipped"], state="skipped")

        kept = totals["dead"] - totals["muted"] - totals["unsubscribed"]
        metric("dead_sites", totals["dead_suggest_mute"], state="suggested", action="mute")
        metric("dead_sites", totals["dead_suggest_unsubscribe"], state="suggested", action="unsubscribe")
        metric("dead_sites", max(0, kept), state="done", action="keep")
        metric("dead_sites", totals["muted"], state="done", action="mute")
        metric("dead_sites", totals["unsubscribed"], state="done", action="unsubscribe")

        adds_other = totals["adds"] - totals["adds_added"] - totals["adds_rejected"] - totals["adds_skipped"]
        metric("suggested_sites", totals["adds"], state="proposed")
        metric("suggested_sites", totals["adds_added"], state="added")
        metric("suggested_sites", totals["adds_rejected"], state="rejected")
        metric("suggested_sites", totals["adds_skipped"], state="skipped")
        metric("suggested_sites", max(0, adds_other), state="other")


def _size(array):
    return {"$size": {"$ifNull": [array, []]}}


def _count_where(array, condition):
    """How many items of `array`, each as $$item, meet `condition`."""
    return {"$size": {"$filter": {"input": {"$ifNull": [array, []]}, "as": "item", "cond": condition}}}


def _skipped_from(section):
    """How many of the apply's skipped items belong to one section of the proposal. result.skipped
    lists {"id", "reason"} for every section's items (ApplyResult in apps/reorganize/plan.py)."""
    return _count_where(
        "$result.skipped", {"$in": ["$$item.id", {"$ifNull": [f"$proposal.{section}.id", []]}]}
    )
