"""Relevance views: More like this and Less like this on a story, and the list of a profile's presses
(apps/relevance/feedback.py); each person's own contributions, what they read, saved and shared, and removing one
from what relevance learns (apps/relevance/contributions.py). Each refuses an account without relevance before it
asks anything else."""

from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_POST

from apps.relevance.access import RelevanceProfileKey, has_relevance
from apps.relevance.contributions import (
    contribution_list,
    set_contribution_excluded,
    team_totals,
)
from apps.relevance.feedback import press_history, record_press
from apps.relevance.models import (
    SCOPE_PERSONAL,
    SCOPES,
    SIGNAL_KINDS,
    is_team_scope,
    public_scope,
    team_scope,
)
from apps.relevance.refresh import request_refresh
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
PRESS_VALUES = {"1": 1, "-1": -1, "0": 0}


def _failure(reason, messages=FAILURE_MESSAGES):
    return {"code": -1, "reason": reason, "message": str(messages.get(reason, FAILURE_MESSAGES[reason]))}


def _contribution_failure(reason):
    return _failure(reason, CONTRIBUTION_MESSAGES)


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
    team."""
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

    reason, key = record_press(user, story_hash, value, key=key)
    if reason:
        return _failure(reason)
    # views.py: one Redis command, and the rebuild runs in a task (apps/relevance/refresh.py).
    request_refresh(key)
    return {"code": 1, "story_hash": story_hash, "value": value, "scope": public_scope(key.scope)}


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
