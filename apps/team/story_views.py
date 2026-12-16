"""The team's endpoints for a story on a team site: its comments, private to the team and to the story's folder
(apps/team/story_comments.py). Each needs a seat on an active team and a story of a team site the person sees in a
team folder (apps/team/accounts.py team_feed_ids). Anything else is answered not_found, as a story or comment that
doesn't exist is, so a folder's audience is never widened through a story hash or a comment id. Expected outcomes are
answered with a reason and a message, never raised."""

from django.utils.translation import gettext_lazy

from apps.rss_feeds.models import MStory
from apps.team import notices as team_notices
from apps.team import story_comments, story_state
from apps.team.accounts import site_accounts
from apps.team.story_state import name_former_teammates
from utils import json_functions as json
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import is_true, required_params

FAILURE_MESSAGES = {
    "not_found": gettext_lazy("That story wasn't found."),
    "folder_not_found": gettext_lazy("That team folder wasn't found."),
    "comment_not_found": gettext_lazy("That comment wasn't found."),
    "empty_comment": gettext_lazy("Write a comment first."),
    "comment_too_long": gettext_lazy("A comment can be up to 4,000 characters long."),
    "highlight_too_long": gettext_lazy("That highlight is too long to comment on."),
    "not_yours": gettext_lazy("You can only edit your own comments."),
    "claim_not_yours": gettext_lazy("Only the person who claimed this story or a manager can release it."),
    "not_allowed": gettext_lazy("Only the team's owner and managers can delete someone else's comment."),
    "comment_removed": gettext_lazy("That comment was deleted."),
    "claimed": gettext_lazy("Someone else on your team has claimed this story."),
    "not_claimed": gettext_lazy("Nobody has claimed this story."),
    "bad_status": gettext_lazy("Choose New, In review, Done, or Ignored."),
    "not_manager": gettext_lazy("Only the team's owner and managers can flag a must read."),
    "not_must_read": gettext_lazy("This story isn't flagged as a must read."),
    "bad_reaction": gettext_lazy("Pick a single emoji to react with."),
    "too_many_reactions": gettext_lazy("This story already has the maximum number of reactions."),
    "missing_story_hash": gettext_lazy("Choose a story first."),
    "not_viewer": gettext_lazy("That teammate doesn't have access to this story's site."),
    "bad_due": gettext_lazy("Enter a due date as YYYY-MM-DD."),
    "note_too_long": gettext_lazy("A note can be up to 500 characters long."),
    "not_assigned": gettext_lazy("This story isn't assigned to anyone."),
    "conflict": gettext_lazy("That story couldn't be added to the team board."),
    "bad_away_hours": gettext_lazy("Choose between 0 (off) and 168 hours."),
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


def _seen_or_private_story(accounts, story_hash):
    """story_views.py: (MStory, is_private) when story_hash is on a team site the person sees (is_private=False), OR
    on a personal site the person subscribes to that is NOT in any folder of the team (is_private=True, per Q10).
    Returns (None, False) otherwise so hidden team folders and unsubscribed sites always answer not_found."""
    from apps.reader.models import UserSubscription
    from apps.team.accounts import feed_id_of
    from apps.team.models import TeamFeed

    if accounts.team_id is None:
        return None, False
    if accounts.is_team_site(story_hash):
        story = _seen_story(accounts, story_hash)
        return (story, False) if story else (None, False)
    try:
        feed_id = feed_id_of(story_hash)
    except (TypeError, ValueError):
        return None, False
    # story_views.py: never allow Q10 private send to bypass a hidden team folder's visibility.
    if TeamFeed.objects.filter(team_id=accounts.team_id, feed_id=feed_id).exists():
        return None, False
    if not UserSubscription.objects.filter(user_id=accounts.user_id, feed_id=feed_id, active=True).exists():
        return None, False
    story = (
        MStory.objects(story_hash=story_hash)
        .only("story_hash", "story_feed_id", "story_date", "story_title")
        .first()
    )
    if not story or story.story_feed_id != feed_id:
        return None, False
    return story, True


def _can_manage_assignment(accounts, story_hash):
    """story_views.py: (allowed, is_private) for unassign / assignment_done: any teammate who sees a team site's
    story, or for a private_story already sent on this team, any active teammate of the team."""
    if accounts.team_id is None:
        return False, False
    if accounts.is_team_site(story_hash):
        return True, False
    doc = story_state.MTeamStory._get_collection().find_one(
        {"team_id": accounts.team_id, "story_hash": story_hash, "private_story": True},
        {"_id": 1},
    )
    if doc:
        return True, True
    return False, False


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


@required_params("story_hash")
@ajax_login_required
@json.json_view
def claim(request):
    """story_views.py: claim a story of a team site the person sees. Pass take=1 to take over someone else's claim.
    Answers {code: 1, team_story}, or {code: -1, reason: 'claimed', claimed_by} when held by another teammate.
    """
    accounts = site_accounts(get_user(request))
    story = _seen_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    team_story, refusal = story_state.claim_story(accounts, story, take=is_true(request.POST.get("take")))
    if refusal:
        reason, holder_id = refusal
        response = _failure(reason)
        response["claimed_by"] = holder_id
        return response
    return {"code": 1, "team_story": team_story}


@required_params("story_hash")
@ajax_login_required
@json.json_view
def release(request):
    """story_views.py: release the claim on a story of a team site the person sees (own claim, or any claim for the
    owner and managers). Answers {code: 1, team_story}."""
    accounts = site_accounts(get_user(request))
    story_hash = request.POST["story_hash"]
    if accounts.team_id is None or not accounts.is_team_site(story_hash):
        return _failure("not_found")
    team_story, reason = story_state.release_story(accounts, story_hash)
    if reason:
        return _failure(reason, "claim_not_yours" if reason == "not_yours" else reason)
    return {"code": 1, "team_story": team_story}


@required_params("story_hash", "status")
@ajax_login_required
@json.json_view
def status(request):
    """story_views.py: set a story's triage status (new, in_review, done, ignored). Done and Ignored also mark the
    story read per the folder's read mode. Answers {code: 1, team_story}."""
    accounts = site_accounts(get_user(request))
    story = _seen_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    new_status = (request.POST.get("status") or "").strip()
    if new_status not in story_state.ALLOWED_STATUSES:
        return _failure("bad_status")
    team_story = story_state.set_status(accounts, story, new_status)
    return {"code": 1, "team_story": team_story}


@ajax_login_required
@json.json_view
def must_read(request):
    """story_views.py: GET lists must read stories of the sites the person sees (unacknowledged first, optional
    folder_id and page); POST flags or clears must read on story_hash (owner and managers only)."""
    if request.method == "POST":
        return _must_read_set(request)
    return _must_read_list(request)


def _must_read_set(request):
    accounts = site_accounts(get_user(request))
    story_hash = request.POST.get("story_hash")
    if not story_hash:
        return _failure("missing_story_hash")
    story = _seen_story(accounts, story_hash)
    if not story:
        return _failure("not_found")
    if not accounts.seat.is_manager:
        return _failure("not_manager")
    on = is_true(request.POST.get("on", "1"))
    team_story, _ = story_state.set_must_read(accounts, story, on)
    return {"code": 1, "team_story": team_story}


def _must_read_list(request):
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    folder_id_raw = request.GET.get("folder_id")
    folder_id = None
    if folder_id_raw not in (None, ""):
        try:
            folder_id = int(folder_id_raw)
        except ValueError:
            return _failure("not_found", "folder_not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    result = story_state.must_read_stories(accounts, folder_id=folder_id, page=page)
    if result is None:
        return _failure("not_found", "folder_not_found")
    stories, former_names, unacknowledged_count, total_count, has_more = result
    response = {
        "code": 1,
        "stories": stories,
        "unacknowledged_count": unacknowledged_count,
        "total_count": total_count,
        "has_more": has_more,
    }
    if former_names:
        response["team_former_readers"] = former_names
    return response


@required_params("story_hash")
@ajax_login_required
@json.json_view
def acknowledge(request):
    """story_views.py: explicitly acknowledge ("Got it") a must read story on a team site the person sees. Answers
    {code: 1, team_story}, or not_must_read when the story is not flagged."""
    accounts = site_accounts(get_user(request))
    story_hash = request.POST["story_hash"]
    if accounts.team_id is None or not accounts.is_team_site(story_hash):
        return _failure("not_found")
    team_story, reason = story_state.acknowledge_story(accounts, story_hash)
    if reason:
        return _failure(reason)
    return {"code": 1, "team_story": team_story}


@required_params("story_hash", "reaction")
@ajax_login_required
@json.json_view
def react(request):
    """story_views.py: add (on=1) or remove (on=0) any single emoji reaction on a story of a team site the person
    sees. Answers {code: 1, team_story}."""
    accounts = site_accounts(get_user(request))
    story = _seen_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    reaction, reason = story_state.clean_reaction(request.POST["reaction"])
    if reason:
        return _failure(reason)
    on = is_true(request.POST.get("on", "1"))
    team_story, reason = story_state.react_story(accounts, story, reaction, on)
    if reason:
        return _failure(reason)
    return {"code": 1, "team_story": team_story}


@ajax_login_required
@json.json_view
def notices(request):
    """story_views.py: list the person's team notices ("For you": mentions, stories sent or assigned to them, and
    must reads on sites they see). Optional page and mark_seen=1."""
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    mark_seen = is_true(request.GET.get("mark_seen"))
    data = team_notices.list_notices(accounts, page=page, mark_seen=mark_seen)
    return dict(code=1, **data)


@ajax_login_required
@json.json_view
def notices_seen(request):
    """story_views.py: mark all of the person's team notices seen now and tell their open clients."""
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    seen_at = team_notices.mark_notices_seen(accounts)
    return {"code": 1, "notices_seen_at": seen_at}


@ajax_login_required
@json.json_view
def notice_choices(request):
    """story_views.py: GET reads the person's team notice delivery choices (mentions/sent/assigned/must reads) plus
    schedule_choices (Q14) and coverage_report preference; POST updates any of phone, browser, email."""
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    if request.method == "POST":
        phone = is_true(request.POST["phone"]) if "phone" in request.POST else None
        browser = is_true(request.POST["browser"]) if "browser" in request.POST else None
        email = is_true(request.POST["email"]) if "email" in request.POST else None
        choices = team_notices.set_choices(
            accounts.team, accounts.user, phone=phone, browser=browser, email=email
        )
        return {
            "code": 1,
            "choices": choices,
            "schedule_choices": team_notices.schedule_choices_for(accounts.team_id, accounts.user_id),
            "coverage_report": accounts.seat.wants_coverage_report,
        }
    return {
        "code": 1,
        "choices": team_notices.choices_for(accounts.team_id, accounts.user_id),
        "schedule_choices": team_notices.schedule_choices_for(accounts.team_id, accounts.user_id),
        "coverage_report": accounts.seat.wants_coverage_report,
    }


@ajax_login_required
@json.json_view
def schedule_notice_choices(request):
    """story_views.py: GET reads the person's delivery choices for schedule and alert notices (covering, rotation
    turn, handoff note, escalation, unread folder; Q14, phone/browser/email all on by default); POST updates any.
    """
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    if request.method == "POST":
        phone = is_true(request.POST["phone"]) if "phone" in request.POST else None
        browser = is_true(request.POST["browser"]) if "browser" in request.POST else None
        email = is_true(request.POST["email"]) if "email" in request.POST else None
        schedule_choices = team_notices.set_schedule_choices(
            accounts.team, accounts.user, phone=phone, browser=browser, email=email
        )
        return {
            "code": 1,
            "schedule_choices": schedule_choices,
            "choices": schedule_choices,
        }
    schedule_choices = team_notices.schedule_choices_for(accounts.team_id, accounts.user_id)
    return {
        "code": 1,
        "schedule_choices": schedule_choices,
        "choices": schedule_choices,
    }


@required_params("story_hash", user_id=int)
@ajax_login_required
@json.json_view
def assign(request):
    """story_views.py: assign a story (with optional due YYYY-MM-DD and note) or hand it from the share menu
    (handed=1) to a teammate. Anyone on the team may assign or hand (Q1), including a story from one of their own
    private sites (Q10). Answers {code: 1, team_story}."""
    accounts = site_accounts(get_user(request))
    story, is_private = _seen_or_private_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    due, reason = story_state.clean_due(request.POST.get("due"))
    if reason:
        return _failure(reason)
    note, reason = story_state.clean_assign_note(request.POST.get("note"))
    if reason:
        return _failure(reason)
    team_story, reason = story_state.assign_story(
        accounts,
        story,
        assignee_id=int(request.POST["user_id"]),
        due=due,
        note=note,
        handed=is_true(request.POST.get("handed")),
        private_story=is_private,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "team_story": team_story}


@required_params("story_hash")
@ajax_login_required
@json.json_view
def unassign(request):
    """story_views.py: clear the assignment on a team story or a private story sent on this team."""
    accounts = site_accounts(get_user(request))
    story_hash = request.POST["story_hash"]
    allowed, is_private = _can_manage_assignment(accounts, story_hash)
    if not allowed:
        return _failure("not_found")
    team_story, reason = story_state.unassign_story(accounts, story_hash, private_story=is_private)
    if reason:
        return _failure(reason)
    return {"code": 1, "team_story": team_story}


@required_params("story_hash")
@ajax_login_required
@json.json_view
def assignment_done(request):
    """story_views.py: mark an assigned or handed story done (done=1, default) or reopen it (done=0)."""
    accounts = site_accounts(get_user(request))
    story_hash = request.POST["story_hash"]
    allowed, is_private = _can_manage_assignment(accounts, story_hash)
    if not allowed:
        return _failure("not_found")
    done = is_true(request.POST.get("done", "1"))
    team_story, reason = story_state.set_assignment_done(
        accounts, story_hash, done=done, private_story=is_private
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "team_story": team_story}


@ajax_login_required
@json.json_view
def assigned(request):
    """story_views.py: list open stories assigned or handed to the person on sites they see plus private stories
    explicitly sent to them. Optional page and include_done=1."""
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    include_done = is_true(request.GET.get("include_done"))
    stories, former_names, feeds, total_count, has_more = story_state.assigned_stories(
        accounts, page=page, include_done=include_done
    )
    response = {
        "code": 1,
        "stories": stories,
        "total_count": total_count,
        "has_more": has_more,
    }
    if feeds:
        response["feeds"] = feeds
    if former_names:
        response["team_former_readers"] = former_names
    return response


@required_params("story_hash")
@ajax_login_required
@json.json_view
def board_add(request):
    """story_views.py: add a story from a visible team site OR from one of the person's own private sites (Q10) to
    the team's board of saved stories."""
    from apps.team.saves import posted_list, saved_stories

    user = get_user(request)
    accounts = site_accounts(user)
    story, is_private = _seen_or_private_story(accounts, request.POST["story_hash"])
    if not story:
        return _failure("not_found")
    # story_views.py: load full MStory so MStarredStory preserves full content/permalink/authors.
    full_story = MStory.objects(story_hash=story.story_hash).first()
    if not full_story:
        return _failure("not_found")
    user_tags = posted_list(request.POST, "user_tags")
    highlights = posted_list(request.POST, "highlights")
    user_notes = request.POST.get("user_notes")
    answer, reason = saved_stories(user).add_to_board(
        request,
        full_story,
        user_tags=user_tags,
        user_notes=user_notes,
        highlights=highlights,
        private_story=is_private,
    )
    if reason:
        return _failure(reason)
    return answer


@required_params("story_hash")
@ajax_login_required
@json.json_view
def board_remove(request):
    """story_views.py: remove a team save (team site or private board save) from the team's board."""
    from apps.team.saves import saved_stories

    user = get_user(request)
    accounts = site_accounts(user)
    if accounts.team_id is None:
        return _failure("not_found")
    saves = saved_stories(user)
    removed = saves.remove_from_board(request, request.POST["story_hash"])
    if not removed:
        return _failure("not_found")
    return {"code": 1, "team_saved": saves.team_saved_payload()}


@required_params("story_hash")
@ajax_login_required
@json.json_view
def board_move(request):
    """story_views.py: move a card between Kanban tag columns on the team board (optional from_tag and to_tag)."""
    from apps.team.saves import saved_stories

    user = get_user(request)
    accounts = site_accounts(user)
    if accounts.team_id is None:
        return _failure("not_found")
    answer, reason = saved_stories(user).move_board_card(
        request,
        request.POST["story_hash"],
        from_tag=request.POST.get("from_tag"),
        to_tag=request.POST.get("to_tag"),
    )
    if reason:
        return _failure(reason)
    return answer


@ajax_login_required
@json.json_view
def shares(request):
    """story_views.py: list stories on visible team sites that teammates shared to their blurblogs ("Shared by the
    team", Q11 A). Private to teammates; a private blurblog's comment is withheld."""
    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    stories, former_names, total_count, has_more = story_state.team_shared_stories(accounts, page=page)
    response = {
        "code": 1,
        "stories": stories,
        "total_count": total_count,
        "has_more": has_more,
    }
    if former_names:
        response["team_former_readers"] = former_names
    return response


@ajax_login_required
@json.json_view
def presence(request):
    """story_views.py: GET returns the caller's presence opt-out flag and active team presence; POST updates
    presence_hidden (hidden=1|0) per Q12."""
    from apps.team import presence as team_presence

    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    if request.method == "POST":
        hidden = team_presence.set_presence_hidden(accounts, is_true(request.POST.get("hidden")))
        return {"code": 1, "presence_hidden": hidden}
    return {
        "code": 1,
        "presence_hidden": bool(accounts.seat.presence_hidden),
        "team_presence": team_presence.active_presence(accounts),
    }


@ajax_login_required
@json.json_view
def while_away(request):
    """story_views.py: return the "While you were out" catch-up summary for the caller's visible team sites."""
    import datetime

    from apps.team import while_away as team_while_away

    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    since = None
    if request.GET.get("since"):
        try:
            since = datetime.datetime.fromtimestamp(int(request.GET["since"]))
        except (ValueError, OSError, OverflowError):
            since = None
    data = team_while_away.while_away_summary(accounts, since=since)
    return dict(code=1, **data)


@ajax_login_required
@json.json_view
def while_away_dismiss(request):
    """story_views.py: dismiss "While you were out" for this teammate and notify open clients."""
    from apps.team import while_away as team_while_away

    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    team_while_away.dismiss_away(accounts)
    return {"code": 1}


@required_params("away_hours")
@ajax_login_required
@json.json_view
def while_away_settings(request):
    """story_views.py: save the teammate's per-person absence threshold in hours (0=off, or 1..168, Q13)."""
    from apps.team import while_away as team_while_away

    accounts = site_accounts(get_user(request))
    if accounts.team_id is None:
        return _failure("not_found")
    try:
        hours = int(request.POST["away_hours"])
    except (ValueError, TypeError):
        return _failure("bad_away_hours")
    if hours < team_while_away.MIN_AWAY_HOURS or hours > team_while_away.MAX_AWAY_HOURS:
        return _failure("bad_away_hours")
    saved = team_while_away.set_away_hours(accounts, hours)
    return {"code": 1, "away_hours": saved}
