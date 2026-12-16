"""Slack interactive message actions (Step 19: Alerts and delivery).

Handles clicks on Slack Block Kit buttons attached to NewsBlur team story messages:
- nb_mark_read: marks the story read for the team (using the teammate's NewsBlur seat + realtime updates)
- nb_claim: claims the story via apps/team/story_state.py
- nb_save: adds the story to the team's saved stories board
- nb_open: link button (no-op 200)

Teammate resolution (Step 19 Q5):
1. Looks up Slack user email via Slack users.info (cached 1h in Redis).
2. Matches email (case-insensitive) against active TeamMember seats on the workspace's Team.
3. If no seat matches, answers with an ephemeral Slack prompt explaining how to match emails.
4. On success, updates the Slack message in-place via chat.update to show who acted ("Claimed by maya", etc.)."""

from types import SimpleNamespace

import redis
from django.conf import settings

from apps.rss_feeds.models import MStory
from apps.team import slack_api
from apps.team.accounts import site_accounts
from apps.team.models import Team, TeamMember, TeamSlackWorkspace

ACTION_MARK_READ = "nb_mark_read"
ACTION_CLAIM = "nb_claim"
ACTION_SAVE = "nb_save"
ACTION_OPEN = "nb_open"
SLACK_EMAIL_CACHE_SECONDS = 3600


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def resolve_slack_email(workspace, slack_user_id):
    """Look up a Slack user's email address via users.info, cached for 1 hour per (slack_team_id, slack_user_id)."""
    if not workspace or not slack_user_id:
        return None
    cache_key = "team:slack_email:%s:%s" % (workspace.slack_team_id, slack_user_id)
    r = _redis()
    cached = r.get(cache_key)
    if cached is not None:
        val = cached.decode("utf-8", errors="ignore") if isinstance(cached, bytes) else str(cached)
        return val or None
    answer = slack_api.call("users.info", sealed_token=workspace.token, params={"user": slack_user_id})
    email = None
    if answer.ok and isinstance(answer.data, dict):
        email = (
            ((answer.data.get("user") or {}).get("profile") or {}).get("email") or ""
        ).strip().lower() or None
    r.set(cache_key, email or "", ex=SLACK_EMAIL_CACHE_SECONDS)
    return email


def match_teammate_by_email(team, email):
    """Return the active TeamMember whose User.email matches email (case-insensitive), or None."""
    if not team or not email:
        return None
    return (
        TeamMember.objects.select_related("user", "team")
        .filter(
            team_id=team.pk,
            status=TeamMember.STATUS_ACTIVE,
            user__email__iexact=email.strip(),
        )
        .first()
    )


def _extract_story_hash(action, payload):
    val = (action.get("value") or "").strip()
    if val:
        return val
    block_id = action.get("block_id") or ""
    if block_id.startswith("nb:story:"):
        return block_id[len("nb:story:") :]
    return ""


def _append_status_to_blocks(blocks, status_text):
    """Append or update a NewsBlur action status context line at the bottom of Slack message blocks."""
    blocks = list(blocks or [])
    status_block_id = "nb:status"
    new_block = {
        "type": "context",
        "block_id": status_block_id,
        "elements": [{"type": "mrkdwn", "text": status_text}],
    }
    for i, b in enumerate(blocks):
        if isinstance(b, dict) and b.get("block_id") == status_block_id:
            prev = ((b.get("elements") or [{}])[0]).get("text", "")
            parts = [p.strip() for p in prev.split("·") if p.strip()]
            if status_text not in parts:
                parts.append(status_text)
            blocks[i] = {
                "type": "context",
                "block_id": status_block_id,
                "elements": [{"type": "mrkdwn", "text": " · ".join(parts)}],
            }
            return blocks
    blocks.append(new_block)
    return blocks


def _perform_mark_read(member, story_hash):
    """Mark a team story read on behalf of member using NewsBlur's team read path."""
    from apps.team.story_state import mark_team_story_read

    story = MStory.objects(story_hash=story_hash).first()
    if not story:
        return False, "Story not found."
    accounts = site_accounts(member.user)
    if not accounts or story.story_feed_id not in accounts.team_feed_ids:
        return False, "You don't have access to this story's folder."
    mark_team_story_read(accounts, story_hash)
    return True, "Marked read by %s" % member.user.username


def _perform_claim(member, story_hash):
    """Claim a team story via apps/team/story_state.py."""
    from apps.team.story_state import claim_story

    story = MStory.objects(story_hash=story_hash).first()
    if not story:
        return False, "Story not found."
    accounts = site_accounts(member.user)
    if not accounts or story.story_feed_id not in accounts.team_feed_ids:
        return False, "You don't have access to this story's folder."
    state, err = claim_story(accounts, story, take=True)
    if err:
        return False, "Could not claim this story (%s)." % err
    return True, "Claimed by %s" % member.user.username


def _perform_save(member, story_hash):
    """Save a team story to the team's saved board."""
    from apps.team.saves import saved_stories

    story = MStory.objects(story_hash=story_hash).first()
    if not story:
        return False, "Story not found."
    accounts = site_accounts(member.user)
    if not accounts or story.story_feed_id not in accounts.team_feed_ids:
        return False, "You don't have access to this story's folder."
    fake_req = SimpleNamespace(user=member.user, POST={})
    answer, err = saved_stories(member.user).add_to_board(fake_req, story)
    if err or not answer:
        return False, "Could not save this story (%s)." % (err or "error")
    return True, "Saved to team board by %s" % member.user.username


def handle_interaction(payload):
    """Process a verified Slack block_actions payload.
    Returns dict suitable as JSON response (or None for empty 200)."""
    if not isinstance(payload, dict) or payload.get("type") != "block_actions":
        return None
    actions = payload.get("actions") or []
    if not actions:
        return None
    action = actions[0]
    action_id = action.get("action_id") or ""
    if action_id == ACTION_OPEN:
        return None
    if action_id not in (ACTION_MARK_READ, ACTION_CLAIM, ACTION_SAVE):
        return None

    slack_team_id = (payload.get("team") or {}).get("id") or ""
    slack_user_id = (payload.get("user") or {}).get("id") or ""
    channel_id = (payload.get("channel") or {}).get("id") or ""
    message = payload.get("message") or {}
    message_ts = message.get("ts") or ""

    workspace = (
        TeamSlackWorkspace.objects.select_related("team")
        .filter(slack_team_id=slack_team_id, status=TeamSlackWorkspace.STATUS_WORKING)
        .first()
    )
    if not workspace or workspace.team.status != Team.STATUS_ACTIVE:
        return {
            "response_type": "ephemeral",
            "replace_original": False,
            "text": "This Slack workspace is no longer connected to an active NewsBlur team.",
        }

    email = resolve_slack_email(workspace, slack_user_id)
    member = match_teammate_by_email(workspace.team, email)
    if not member:
        return {
            "response_type": "ephemeral",
            "replace_original": False,
            "text": (
                "We couldn't match your Slack email to a seat on %s. "
                "Make sure your NewsBlur account email matches your Slack email to use quick actions."
                % workspace.team.name
            ),
        }

    story_hash = _extract_story_hash(action, payload)
    if not story_hash:
        return {
            "response_type": "ephemeral",
            "replace_original": False,
            "text": "Could not identify the story for this button.",
        }

    if action_id == ACTION_MARK_READ:
        ok, status_text = _perform_mark_read(member, story_hash)
    elif action_id == ACTION_CLAIM:
        ok, status_text = _perform_claim(member, story_hash)
    else:
        ok, status_text = _perform_save(member, story_hash)

    if not ok:
        return {
            "response_type": "ephemeral",
            "replace_original": False,
            "text": status_text,
        }

    # Update the Slack message in place with who performed the action.
    if channel_id and message_ts:
        updated_blocks = _append_status_to_blocks(message.get("blocks"), status_text)
        slack_api.call(
            "chat.update",
            sealed_token=workspace.token,
            json_body={
                "channel": channel_id,
                "ts": message_ts,
                "text": message.get("text") or status_text,
                "blocks": updated_blocks,
            },
        )
    return None
