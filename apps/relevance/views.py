"""Relevance views: More like this and Less like this on a story, and the list of a profile's presses
(apps/relevance/feedback.py). Each refuses an account without relevance before it asks anything else."""

from django.utils.translation import gettext_lazy
from django.views.decorators.http import require_GET, require_POST

from apps.relevance.access import RelevanceProfileKey, has_relevance
from apps.relevance.feedback import press_history, record_press
from apps.relevance.models import SCOPE_PERSONAL, SCOPE_TEAM, SCOPES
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
PRESS_VALUES = {"1": 1, "-1": -1, "0": 0}


def _failure(reason):
    return {"code": -1, "reason": reason, "message": str(FAILURE_MESSAGES[reason])}


@ajax_login_required
@require_POST
@json.json_view
def save_feedback(request):
    """story_hash, and value: 1 for More like this, -1 for Less like this, 0 to clear the press. Answers the press's
    story_hash, value and the scope it was kept in, personal or team."""
    user = get_user(request)
    if not has_relevance(user):
        return _failure("not_allowed")
    story_hash = request.POST.get("story_hash", "")
    value = PRESS_VALUES.get(request.POST.get("value", ""))
    if value is None or not MStory.RE_STORY_HASH.fullmatch(story_hash):
        return _failure("invalid")

    reason, key = record_press(user, story_hash, value)
    if reason:
        return _failure(reason)
    return {"code": 1, "story_hash": story_hash, "value": value, "scope": key.scope}


@ajax_login_required
@require_GET
@json.json_view
def feedback_history(request):
    """The presses of the person's own profile (scope=personal) or their team's (scope=team), newest first, a page at
    a time: cursor is the next_cursor of the page before. On the team's, only presses on the team sites in folders the
    person sees."""
    user = get_user(request)
    if not has_relevance(user):
        return _failure("not_allowed")
    scope = request.GET.get("scope", SCOPE_PERSONAL)
    if scope not in SCOPES:
        return _failure("invalid_scope")

    feed_ids = None
    key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
    if scope == SCOPE_TEAM:
        accounts = site_accounts(user)
        if not accounts.team_id:
            return _failure("no_team")
        key = RelevanceProfileKey(accounts.owner_id, SCOPE_TEAM)
        feed_ids = accounts.team_feed_ids

    reason, page = press_history(user, key, cursor=request.GET.get("cursor"), feed_ids=feed_ids)
    if reason:
        return _failure(reason)
    return dict(code=1, scope=scope, **page)
