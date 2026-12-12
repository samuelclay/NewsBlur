"""The team's endpoints for a story on a team site: its comments, private to the team and to the story's folder
(apps/team/story_comments.py). Each needs a seat on an active team and a story of a team site the person sees in a
team folder (apps/team/accounts.py team_feed_ids). Anything else is answered not_found, as a story or comment that
doesn't exist is, so a folder's audience is never widened through a story hash or a comment id. Expected outcomes are
answered with a reason and a message, never raised."""

from django.utils.translation import gettext_lazy

from apps.rss_feeds.models import MStory
from apps.team import story_comments
from apps.team.accounts import site_accounts
from apps.team.story_state import name_former_teammates
from utils import json_functions as json
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import required_params

FAILURE_MESSAGES = {
    "not_found": gettext_lazy("That story wasn't found."),
    "comment_not_found": gettext_lazy("That comment wasn't found."),
    "empty_comment": gettext_lazy("Write a comment first."),
    "comment_too_long": gettext_lazy("A comment can be up to 4,000 characters long."),
    "highlight_too_long": gettext_lazy("That highlight is too long to comment on."),
    "not_yours": gettext_lazy("You can only edit your own comments."),
    "not_allowed": gettext_lazy("Only the team's owner and managers can delete someone else's comment."),
    "comment_removed": gettext_lazy("That comment was deleted."),
}


def _failure(reason, message_key=None):
    """story_views.py: a refusal, its message looked up under message_key when one reason reads differently for a
    comment than for a story (not_found)."""
    return {"code": -1, "reason": reason, "message": str(FAILURE_MESSAGES[message_key or reason])}


def _comment_not_found():
    return _failure("not_found", "comment_not_found")


def _seen_story(accounts, story_hash):
    """story_views.py: the MStory of story_hash when it is a story of a team site the person sees, or None, as for one
    that doesn't exist. No query for an account on no team or a site the person doesn't see as a team site."""
    if accounts.team_id is None or not accounts.is_team_site(story_hash):
        return None
    story = (
        MStory.objects(story_hash=story_hash)
        .only("story_hash", "story_feed_id", "story_date", "story_title")
        .first()
    )
    if not story or not accounts.is_team_site(story.story_feed_id):
        return None
    return story


def _mentions(request):
    """story_views.py: the user ids a write names in mentions[], each a whole number; anything else is dropped, as a
    mention of someone the comment may not mention is (apps/team/story_comments.py allowed_mentions)."""
    mentioned = []
    for value in request.POST.getlist("mentions[]") or request.POST.getlist("mentions"):
        try:
            mentioned.append(int(value))
        except ValueError:
            continue
    return mentioned


@required_params("story_hash", "text")
@ajax_login_required
@json.json_view
def comment(request):
    """story_views.py: the person comments on a story of a team site they see, with text, mentions[] (teammates who
    see the site) and an optional highlight, the passage it is about. Answers {code: 1, comment, team_story}.
    """
    accounts = site_accounts(get_user(request))
    story = _seen_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    text, reason = story_comments.clean_text(request.POST["text"])
    if reason:
        return _failure(reason)
    highlight, reason = story_comments.clean_highlight(request.POST.get("highlight"))
    if reason:
        return _failure(reason)
    added, team_story = story_comments.add_comment(accounts, story, text, _mentions(request), highlight)
    return {"code": 1, "comment": added, "team_story": team_story}


@required_params("comment_id", "text")
@ajax_login_required
@json.json_view
def edit_comment(request):
    """story_views.py: the person changes the text and mentions[] of a comment of theirs. Answers {code: 1, comment,
    team_story}, or not_yours for someone else's comment, which nobody but its writer changes."""
    accounts = site_accounts(get_user(request))
    found = story_comments.seen_comment(accounts, request.POST["comment_id"])
    if not found:
        return _comment_not_found()
    if found.get("removed"):
        return _failure("comment_removed")
    if found["user_id"] != accounts.user_id:
        return _failure("not_yours")
    text, reason = story_comments.clean_text(request.POST["text"])
    if reason:
        return _failure(reason)
    edited = story_comments.edit_comment(accounts, found, text, _mentions(request))
    if edited is None:
        return _failure("comment_removed")
    changed, team_story = edited
    return {"code": 1, "comment": changed, "team_story": team_story}


@required_params("comment_id")
@ajax_login_required
@json.json_view
def delete_comment(request):
    """story_views.py: the person deletes a comment of theirs, or, as the team's owner or a manager, anyone's. It keeps
    its place in the thread with nothing it said. Answers {code: 1, comment, team_story}."""
    accounts = site_accounts(get_user(request))
    found = story_comments.seen_comment(accounts, request.POST["comment_id"])
    if not found:
        return _comment_not_found()
    if found.get("removed"):
        return _failure("comment_removed")
    if found["user_id"] != accounts.user_id and not accounts.seat.is_manager:
        return _failure("not_allowed")
    removed = story_comments.remove_comment(accounts, found)
    if removed is None:
        return _failure("comment_removed")
    gone, team_story = removed
    return {"code": 1, "comment": gone, "team_story": team_story}


@required_params("story_hash", method="GET")
@ajax_login_required
@json.json_view
def comments(request):
    """story_views.py: the comments of a story of a team site the person sees, older than the comment before names, or
    its newest without before, oldest first, as a story list gives them (team_story's comment_thread). Answers {code:
    1, comment_thread, comment_thread_more when it has older ones, team_former_readers naming writers who have left
    the team}. A story nobody commented on has an empty thread."""
    accounts = site_accounts(get_user(request))
    story_hash = request.GET["story_hash"]
    if accounts.team_id is None or not accounts.is_team_site(story_hash):
        return _failure("not_found")
    page = story_comments.thread_page(accounts, story_hash, request.GET.get("before"))
    if page is None:
        return _comment_not_found()
    thread, more = page
    response = {"code": 1, "comment_thread": thread}
    if more:
        response["comment_thread_more"] = True
    former_names = name_former_teammates(accounts, {comment["user_id"] for comment in thread}, {})
    if former_names:
        response["team_former_readers"] = former_names
    return response
