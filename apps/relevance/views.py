"""Relevance views: More like this and Less like this on a story, and the list of a profile's presses
(apps/relevance/feedback.py); each person's own contributions, what they read, saved and shared, and removing one
from what relevance learns (apps/relevance/contributions.py); why a story is in its tier (apps/relevance/why.py), what
a profile learned about its sites (apps/relevance/habits.py), what the learned dialog says of a profile
(apps/relevance/summary.py), a profile's interests and editing them (apps/relevance/interests.py), and resetting a
profile (apps/relevance/reset.py). Each refuses an account without relevance before it asks anything else."""

from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_POST

from apps.relevance import metrics
from apps.relevance.access import RelevanceProfileKey, has_relevance
from apps.relevance.contributions import (
    contribution_list,
    set_contribution_excluded,
    team_totals,
)
from apps.relevance.feedback import press_history, record_press
from apps.relevance.habits import sites_page
from apps.relevance.handover import reset_refusal
from apps.relevance.interests import ACTIONS as INTEREST_ACTIONS
from apps.relevance.interests import edit_interest, interests_answer
from apps.relevance.models import (
    SCOPE_PERSONAL,
    SCOPES,
    SIGNAL_KINDS,
    is_team_scope,
    public_scope,
    team_scope,
)
from apps.relevance.moves import announce_press, answer_keys, press_moves
from apps.relevance.refresh import request_refresh
from apps.relevance.reset import confirmed, reset_profile
from apps.relevance.summary import profile_summary
from apps.relevance.why import explain
from apps.rss_feeds.models import MStory
from apps.team.accounts import site_accounts
from utils import json_functions as json
from utils.user_functions import ajax_login_required, get_user

# views.py: expected outcomes are answered with a reason and a message, never raised.
FAILURE_MESSAGES = {
    "not_allowed": gettext_lazy("More like this and Less like this come with Premium Archive."),
    "invalid": gettext_lazy("That story or choice wasn't understood."),
    "not_readable": gettext_lazy("That story isn't on a site you read."),
    "not_found": gettext_lazy("That story is no longer available."),
    "invalid_scope": gettext_lazy("Choose your own presses or your team's."),
    "no_team": gettext_lazy("You aren't on a team."),
    "cursor_expired": gettext_lazy("This list has changed. Open it again to see the latest."),
}
# views.py: the same reasons where they name what a person taught relevance rather than a press.
CONTRIBUTION_MESSAGES = {
    "not_allowed": gettext_lazy("Relevance comes with Premium Archive."),
    "invalid": gettext_lazy("That story or contribution wasn't understood."),
    "invalid_scope": gettext_lazy("Choose what you taught yourself or what you taught your team."),
    "not_found": gettext_lazy("That contribution is no longer there."),
}
# views.py: the same reasons where they name what relevance learned, why a story is where it is, or a reset.
LEARNED_MESSAGES = {
    "not_allowed": gettext_lazy("Relevance comes with Premium Archive."),
    "invalid": gettext_lazy("That story wasn't understood."),
    "invalid_scope": gettext_lazy("Choose your own relevance or your team's."),
    "not_confirmed": gettext_lazy('Type "reset" to reset relevance.'),
    "team_moving": gettext_lazy(
        "The team is moving to its new owner's account, which takes a few minutes. Try again once it's done."
    ),
}
# views.py: the same reasons where they name the interests relevance learned or a person set.
INTEREST_MESSAGES = {
    "not_allowed": gettext_lazy("Relevance comes with Premium Archive."),
    "invalid_scope": gettext_lazy("Choose your own relevance or your team's."),
    "invalid": gettext_lazy(
        "Give the interest a description of up to 200 characters, More or Less, and a strength from 1 to 3."
    ),
    "not_found": gettext_lazy("That interest is no longer there."),
    "interests_changed": gettext_lazy(
        "These interests changed while you were editing. Your edit is still here, so save it again to apply it."
    ),
    "too_many": gettext_lazy("That's as many interests as relevance keeps. Remove one to add another."),
}
PRESS_VALUES = {"1": 1, "-1": -1, "0": 0}


def _failure(reason, messages=FAILURE_MESSAGES):
    return {"code": -1, "reason": reason, "message": str(messages.get(reason) or FAILURE_MESSAGES[reason])}


def _contribution_failure(reason):
    return _failure(reason, CONTRIBUTION_MESSAGES)


def _learned_failure(reason):
    return _failure(reason, LEARNED_MESSAGES)


def _interest_failure(reason):
    return _failure(reason, INTEREST_MESSAGES)


def _scope_profile(user, scope):
    """(reason, key): the person's own profile for scope "personal" and their current team's for "team", or why there
    is none."""
    if scope not in SCOPES:
        return "invalid_scope", None
    if scope == SCOPE_PERSONAL:
        return None, RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
    accounts = site_accounts(user)
    if not accounts.team_id:
        return "no_team", None
    return None, RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id))


@ajax_login_required
@require_POST
@json.json_view
def save_feedback(request):
    """story_hash, and value: 1 for More like this, -1 for Less like this, 0 to clear the press. scope, personal or
    team, names the history a press is switched or cleared in; without it the press goes to whoever's taste ranks
    the story's site for the person. Answers the press's story_hash, value and the scope it was kept in, personal or
    team.

    From a list open in relevance order, snapshot (its relevance_snapshot) and after_story_hash (the story the reader
    is on) also move the unread stories like it below the reader (apps/relevance/moves.py), and the answer gains moved,
    [{story_hash, tier, rank}] of each story that changed place, moved_count, and the list's relevance_counts and
    relevance_hidden after it. undo_moved, sent by an Undo with the value from before the press, only says the press
    is undone: its moves are put back from the server's own record, and undone says whether they were. A press on a
    team site is told to everyone who sees its folder (apps/relevance/moves.py announce_press)."""
    user = get_user(request)
    if not has_relevance(user):
        return _failure("not_allowed")
    story_hash = request.POST.get("story_hash", "")
    value = PRESS_VALUES.get(request.POST.get("value", ""))
    if value is None or not MStory.RE_STORY_HASH.fullmatch(story_hash):
        return _failure("invalid")
    key = None
    if request.POST.get("scope"):
        reason, key = _scope_profile(user, request.POST["scope"])
        if reason:
            return _failure(reason)
    snapshot = request.POST.get("snapshot", "").strip()
    undo = bool(request.POST.get("undo_moved"))

    reason, key = record_press(user, story_hash, value, key=key)
    if reason:
        return _failure(reason)
    answer = {"code": 1, "story_hash": story_hash, "value": value, "scope": public_scope(key.scope)}
    if snapshot or undo:
        # views.py: the rebuild's request rides the round trip that reads the snapshot (apps/relevance/moves.py).
        moves = press_moves(
            user,
            key,
            story_hash,
            value,
            snapshot=snapshot,
            after_story_hash=request.POST.get("after_story_hash", "").strip(),
            undo=undo,
        )
        answer.update(answer_keys(moves))
    else:
        # views.py: one Redis command, and the rebuild runs in a task (apps/relevance/refresh.py).
        request_refresh(key)
    announce_press(user, key, story_hash, value)
    metrics.count_action(metrics.ACTION_UNDO if undo else metrics.PRESS_ACTIONS[value])
    return answer


@ajax_login_required
@require_GET
@json.json_view
def feedback_history(request):
    """The presses of the person's own profile (scope=personal) or their team's (scope=team), newest first, a page at
    a time: cursor is the next_cursor of the page before, and mine=1 lists only the person's own. On the team's, only
    presses on the team sites in folders the person sees. Each press says whether its story is gone (story_gone), and
    the first page counts the list's presses and the person's own among them (press_count, own_press_count).
    """
    user = get_user(request)
    if not has_relevance(user):
        return _failure("not_allowed")
    reason, key = _scope_profile(user, request.GET.get("scope", SCOPE_PERSONAL))
    if reason:
        return _failure(reason)

    feed_ids = site_accounts(user).team_feed_ids if is_team_scope(key.scope) else None
    reason, page = press_history(
        user,
        key,
        cursor=request.GET.get("cursor"),
        feed_ids=feed_ids,
        mine=request.GET.get("mine") == "1",
    )
    if reason:
        return _failure(reason)
    return dict(code=1, scope=public_scope(key.scope), **page)


@ajax_login_required
@require_GET
@json.json_view
def contributions(request):
    """The person's own contributions to their own profile (scope=personal) or their team's (scope=team): the stories
    they opened and read, with for how long, saved and shared, newest first, a page at a time: cursor is the
    next_cursor of the page before. Each says whether the person removed it. On the team's, team_total is how many
    stories the whole team has taught it, and team_totals the stories it read or opened, its saves and shares, and
    its presses, on the first page only (no cursor): later pages leave them out, and a client keeps the first page's
    numbers for the whole list."""
    user = get_user(request)
    if not has_relevance(user):
        return _contribution_failure("not_allowed")
    reason, key = _scope_profile(user, request.GET.get("scope", SCOPE_PERSONAL))
    if reason:
        return _contribution_failure(reason)

    reason, page = contribution_list(user, key, cursor=request.GET.get("cursor"))
    if reason:
        return _contribution_failure(reason)
    return dict(code=1, scope=public_scope(key.scope), **page)


@ajax_login_required
@require_POST
@json.json_view
def remove_contribution(request):
    """story_hash, kind (open, read, save or share) and scope (personal or team) of one of the person's own
    contributions: removes it from what relevance learns, or with restore=1 puts it back. A save or share removed
    here stays saved or shared. A contribution that changed asks for a rebuild of its profile, which leaves it out
    or counts it again from then on (apps/relevance/refresh.py). On the team's profile the answer has the team's
    totals after the change, team_total and team_totals, as the first page of contributions gives them."""
    user = get_user(request)
    if not has_relevance(user):
        return _contribution_failure("not_allowed")
    story_hash = request.POST.get("story_hash", "")
    kind = request.POST.get("kind", "")
    if kind not in SIGNAL_KINDS or not MStory.RE_STORY_HASH.fullmatch(story_hash):
        return _contribution_failure("invalid")
    reason, key = _scope_profile(user, request.POST.get("scope", SCOPE_PERSONAL))
    if reason:
        return _contribution_failure(reason)

    excluded = request.POST.get("restore") != "1"
    found, changed = set_contribution_excluded(user, key, story_hash, kind, excluded)
    if not found:
        return _contribution_failure("not_found")
    if changed:
        # views.py: one Redis command, as for a press.
        request_refresh(key)
    answer = {
        "code": 1,
        "story_hash": story_hash,
        "kind": kind,
        "scope": public_scope(key.scope),
        "excluded": excluded,
    }
    if is_team_scope(key.scope):
        answer.update(team_totals(user, key))
    return answer


def why_answer(user, story_hash):
    """What GET /relevance/why answers this person for this story hash, shared with the measuring command."""
    if not has_relevance(user):
        return _learned_failure("not_allowed")
    if not MStory.RE_STORY_HASH.fullmatch(story_hash):
        return _learned_failure("invalid")
    reason, answer = explain(user, story_hash)
    if reason:
        return _learned_failure(reason)
    return dict(code=1, **answer)


def sites_answer(user, scope, cursor=None):
    """What GET /relevance/sites answers this person for this scope and cursor, shared with the measuring command."""
    if not has_relevance(user):
        return _learned_failure("not_allowed")
    reason, key = _scope_profile(user, scope)
    if reason:
        return _learned_failure(reason)
    reason, page = sites_page(user, key, site_accounts(user), cursor=cursor)
    if reason:
        return _learned_failure(reason)
    return dict(code=1, scope=public_scope(key.scope), **page)


def profile_answer(user, scope):
    """What GET /relevance/profile answers this person for this scope, shared with the measuring command."""
    if not has_relevance(user):
        return _learned_failure("not_allowed")
    reason, key = _scope_profile(user, scope)
    if reason:
        return _learned_failure(reason)
    accounts = site_accounts(user)
    answer = profile_summary(user, key, accounts)
    if is_team_scope(key.scope):
        answer["team_name"] = accounts.team.name
    return dict(code=1, scope=public_scope(key.scope), **answer)


@ajax_login_required
@require_GET
@json.json_view
def why(request):
    """story_hash: why that story is in its tier for the person, scored now with the profile that ranks its site for
    them, as data (apps/relevance/why.py explain): its tier, score, the profile that ranked it (ranked_by), its
    reasons and the sites to draw. Only for a site the person reads. Keeps and changes no score."""
    answer = why_answer(get_user(request), request.GET.get("story_hash", ""))
    if answer["code"] == 1:
        metrics.count_action(metrics.ACTION_WHY)
    return answer


@ajax_login_required
@require_GET
@json.json_view
def sites(request):
    """What the person's own profile (scope=personal) or their team's (scope=team) learned about its sites from their
    habits there, read only, strongest first, a page at a time: cursor is the next_cursor of the page before
    (apps/relevance/habits.py sites_page). On the team's, only team sites in folders the person sees, as the team's
    totals."""
    return sites_answer(
        get_user(request), request.GET.get("scope", SCOPE_PERSONAL), cursor=request.GET.get("cursor")
    )


@ajax_login_required
@require_GET
@json.json_view
def profile(request):
    """What the learned dialog says of the person's own profile (scope=personal) or their team's (scope=team): whether
    it has learned anything, where its rebuilds stand, and how many presses, examples and sites it has, with the
    totals it learned from (apps/relevance/summary.py profile_summary). On the team's, team_name too."""
    return profile_answer(get_user(request), request.GET.get("scope", SCOPE_PERSONAL))


def interests_answer_for(user, scope):
    """What GET /relevance/interests answers this person for this scope."""
    if not has_relevance(user):
        return _interest_failure("not_allowed")
    reason, key = _scope_profile(user, scope)
    if reason:
        return _interest_failure(reason)
    accounts = site_accounts(user)
    answer = dict(code=1, scope=public_scope(key.scope), **interests_answer(user, key, accounts))
    if is_team_scope(key.scope):
        answer["team_name"] = accounts.team.name
    return answer


@ajax_login_required
@require_GET
@json.json_view
def interests(request):
    """The interests of the person's own profile (scope=personal) or their team's (scope=team), as data
    (apps/relevance/interests.py interests_answer): revision, which an edit names; interests, each with its id,
    label, description, direction (1 More, -1 Less), strength (1 to 3), source (learned or added), set_by_hand,
    paused, removed, counts (whether it counts now), added_by and edited_by with their usernames, updated_date, and
    evidence, the presses it was learned from, each with its story's hash, site, title, link and date, its value,
    supports (whether it is pressed the interest's way) and on a team's who pressed it; learning (available,
    learned_date, presses_since, learns_after); and matching, whether AI matching rests on the profile's credits
    (resting, reason plan or credits, until, the day it resumes) and the credits it spent this month (used,
    {relevance_matching: credits}), the only part of relevance that spends any. On a team's, only learned interests
    with a press on a team site the person sees, and team_name.
    """
    return interests_answer_for(get_user(request), request.GET.get("scope", SCOPE_PERSONAL))


@ajax_login_required
@require_POST
@json.json_view
def interest(request):
    """One edit to the interests of the person's own profile (scope=personal) or their team's (scope=team), any
    teammate's to make on the team's. revision is the interests' revision the person saw, and action one of add,
    edit, pause, resume, remove and restore. add takes text, the interest in the person's own words, which is
    rewritten into a neutral description (apps/analyzer/jev.py describe_filter), label (the text when not given),
    direction (1 or more, -1 or less) and strength (1 to 3, 2 when not given). The others take interest_id, and edit
    any of label, description, direction and strength. Answers as GET /relevance/interests does once it is made, and
    otherwise refuses with a reason: interests_changed when someone changed them since revision, with the interests as
    they are now beside it, so the person's draft can be kept and saved again."""
    user = get_user(request)
    if not has_relevance(user):
        return _interest_failure("not_allowed")
    reason, key = _scope_profile(user, request.POST.get("scope", SCOPE_PERSONAL))
    if reason:
        return _interest_failure(reason)
    action = request.POST.get("action", "")
    try:
        revision = int(request.POST.get("revision", ""))
    except ValueError:
        return _interest_failure("invalid")
    if action not in INTEREST_ACTIONS:
        return _interest_failure("invalid")
    fields = {
        name: request.POST[name]
        for name in ("interest_id", "label", "description", "text", "direction", "strength")
        if name in request.POST
    }
    accounts = site_accounts(user)
    reason = edit_interest(user, key, accounts, action, fields, revision)
    if reason == "interests_changed":
        return dict(_interest_failure(reason), **interests_answer(user, key, accounts))
    if reason:
        return _interest_failure(reason)
    return interests_answer_for(user, public_scope(key.scope))


@ajax_login_required
@require_POST
@json.json_view
def reset(request):
    """scope, personal or team, and confirm, the word "reset" typed by the person: forget what that profile learned
    and start it again from nothing (apps/relevance/reset.py), leaving training, saves, shares, read state and the
    other profile as they are. Any teammate with a seat may reset the team's, which the team's Activity records, except
    while a hand over moves the team's state to its new owner's account (apps/relevance/handover.py reset_refusal).
    """
    user = get_user(request)
    if not has_relevance(user):
        return _learned_failure("not_allowed")
    reason, key = _scope_profile(user, request.POST.get("scope", SCOPE_PERSONAL))
    if reason:
        return _learned_failure(reason)
    if not confirmed(request.POST.get("confirm")):
        return _learned_failure("not_confirmed")
    reason = reset_refusal(key, site_accounts(user))
    if reason:
        return _learned_failure(reason)
    reset_profile(user, key, site_accounts(user))
    metrics.count_action(metrics.ACTION_RESET)
    return {"code": 1, "scope": public_scope(key.scope)}
