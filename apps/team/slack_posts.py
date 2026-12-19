"""What a team's Slack channel is posted, and how Slack's answer is read (apps/team/channel_posts.py deliver, task
PostToTeamChannel, for a channel of kind slack).

Four posts are made here: a story a rule sends (story_message), a summary of what a rule's window held
(summary_message), a test someone on the team asks for, and the line a channel gets once it is picked
(EVENT_CONNECTED). Each goes out with chat.postMessage, as the NewsBlur bot, through
apps/team/slack_api.py call, which opens the workspace's token. Every string from a story or a site is escaped for
Slack's mrkdwn (&, < and >), so none of them can make a link or a mention; the story's own link and the "Open in
NewsBlur" button are the post's only links.

One post at a time goes to a channel: a try takes the channel's turn, a short Redis key, and a try that finds it taken
waits until the key ends (BUSY). A 429 keeps the key for the seconds its Retry-After asks, so no post to the channel
goes out before then, and the try is tried again after them without counting a failure (channel_posts.py
RATE_LIMITED). An answer saying the token is gone revokes the whole workspace (apps/team/slack_edits.py
revoke_workspace), which pauses each of its channels once."""

import contextlib
import html
import uuid

import redis
from django.conf import settings
from django.utils.text import slugify
from django.utils.translation import gettext, ngettext
from sentry_sdk import capture_message

from apps.profile.models import Profile
from apps.rss_feeds.models import Feed
from apps.team import slack_api
from apps.team.channel_posts import (
    ACCEPTED,
    ARCHIVED,
    EVENT_CONNECTED,
    EVENT_STORY,
    MISSING,
    MISSING_SCOPE,
    NOT_IN_CHANNEL,
    RATE_LIMITED,
    REJECTED,
    RESTRICTED,
    REVOKED,
    SLACK_ERROR,
    UNREACHABLE,
    UNREADABLE,
    _domain,
    _excerpt,
    test_payload,
)
from apps.team.folders import TeamFolderTree
from apps.team.models import TeamNotificationRule
from utils import log as logging
from utils.languages import account_translation

# slack_posts.py: a try that waits its turn at the channel (another post is going out, or a 429's Retry-After holds
# it), returned by post and never kept.
BUSY = "busy"
# slack_posts.py: how long a try holds its channel's turn at most, beyond the call's own 10 seconds.
TURN_SECONDS = 15
# slack_posts.py: Slack's limits on a post's parts (Block Kit reference: 3,000 characters of section text, 2,000 of
# alt text, 3,000 of a URL, 75 of a button's text), with the title, site, author and folder cut well inside them.
TITLE_CHARACTERS = 250
NAME_CHARACTERS = 100
REASON_CHARACTERS = 300
URL_CHARACTERS = 2000
OPEN_ACTION_ID = "nb_open"
MARK_READ_ACTION_ID = "nb_mark_read"
CLAIM_ACTION_ID = "nb_claim"
SAVE_ACTION_ID = "nb_save"
STORY_BLOCK_ID = "nb:story:%s"
# slack_posts.py: the most stories a summary lists, newest first, so it stays short in a channel.
SUMMARY_STORIES = 10
# slack_posts.py: releases a channel's turn only when this try still holds it.
RELEASE_TURN = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"
)


def message(channel, event, rule_id, story, sender_id, delivery_id, sent_at, focus_reason=None):
    """The post for one try: a story (story_message), a test, or the connected line, in the team owner's language."""
    team = channel.team
    owner_profile = Profile.objects.filter(user_id=team.owner_id).first()
    if event == EVENT_STORY:
        return story_message(team, rule_id, story, focus_reason, owner_profile)
    if event == EVENT_CONNECTED:
        with account_translation(owner_profile) if owner_profile else _nothing():
            text = gettext(
                "NewsBlur is connected. New stories from the folders you choose will show up here."
            )
        return {"text": mrkdwn(text)}
    return {"text": mrkdwn(test_payload(team, sender_id, delivery_id, sent_at)["text"])}


def story_message(team, rule_id, story, focus_reason=None, owner_profile=None):
    """A story a rule posts, as Slack's blocks: its linked title and the first 200 characters of its text beside its
    image or the site's icon; a line with the site, the author, the rule's folder and, for a Focus rule, why the team's
    training put the story in Focus (focus_reason, as its caller words it); and the "Open in NewsBlur" button, whose
    action_id and block_id name the story for buttons later. text is what Slack shows where blocks aren't shown.
    """
    rule = TeamNotificationRule.objects.filter(pk=rule_id, team_id=team.pk).first()
    feed = Feed.objects.filter(pk=story.story_feed_id).first()
    folder = None
    if rule and rule.team_folder_id:
        path = TeamFolderTree(team).path(rule.team_folder_id)
        folder = path[-1] if path else None
    site = (feed.feed_title if feed else "") or ""
    title = html.unescape(story.story_title or "").strip()
    with account_translation(owner_profile) if owner_profile else _nothing():
        title = title or gettext("Untitled story")
        open_label = gettext("Open in NewsBlur")
        mark_read_label = gettext("Mark read")
        claim_label = gettext("Claim")
        save_label = gettext("Save")
        focus = (
            gettext("In Focus for the team: %(reason)s") % {"reason": focus_reason[:REASON_CHARACTERS]}
            if focus_reason
            else None
        )
    title = title[:TITLE_CHARACTERS]
    link = _link(story.story_permalink)
    heading = "*<%s|%s>*" % (link, mrkdwn(title)) if link else "*%s*" % mrkdwn(title)
    excerpt = _excerpt(story)
    section = {"type": "section", "text": {"type": "mrkdwn", "text": heading}}
    if excerpt:
        section["text"]["text"] += "\n" + mrkdwn(excerpt)
    icon = _link(feed.favicon_url_fqdn) if feed else None
    picture = _link((story.image_urls or [None])[0]) or icon
    if picture:
        section["accessory"] = {
            "type": "image",
            "image_url": picture,
            "alt_text": (site or title)[:NAME_CHARACTERS],
        }
    parts = [part[:NAME_CHARACTERS] for part in (site, story.story_author_name or "", folder or "") if part]
    if focus:
        parts.append(focus)
    context = [{"type": "mrkdwn", "text": mrkdwn(" · ".join(parts))}] if parts else []
    if icon:
        context.insert(0, {"type": "image", "image_url": icon, "alt_text": (site or title)[:NAME_CHARACTERS]})
    blocks = [section]
    if context:
        blocks.append({"type": "context", "elements": context})
    newsblur_url = "https://%s/site/%s/%s?story=%s" % (
        _domain(),
        story.story_feed_id,
        slugify(site) or "site",
        story.story_hash,
    )
    blocks.append(
        {
            "type": "actions",
            "block_id": STORY_BLOCK_ID % story.story_hash,
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": mark_read_label},
                    "action_id": MARK_READ_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": claim_label},
                    "action_id": CLAIM_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": save_label},
                    "action_id": SAVE_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": open_label},
                    "url": newsblur_url,
                    "action_id": OPEN_ACTION_ID,
                },
            ],
        }
    )
    text = "%s: %s" % (site, title) if site else title
    return {"text": mrkdwn(text), "blocks": blocks}


def summary_message(team, rule_id, feed_id, stories, count):
    """A summary of the stories a rule's window held, as Slack's blocks, in the team owner's language: how many in all,
    the newest SUMMARY_STORIES of them each a link to the story, a line with the site and the rule's folder, and the
    "Open in NewsBlur" button to the site in NewsBlur."""
    rule = TeamNotificationRule.objects.filter(pk=rule_id, team_id=team.pk).first()
    feed = Feed.objects.filter(pk=feed_id).first()
    folder = None
    if rule and rule.team_folder_id:
        path = TeamFolderTree(team).path(rule.team_folder_id)
        folder = path[-1] if path else None
    site = (feed.feed_title if feed else "") or ""
    owner_profile = Profile.objects.filter(user_id=team.owner_id).first()
    with account_translation(owner_profile) if owner_profile else _nothing():
        heading = ngettext(
            "%(count)s new story from %(site)s", "%(count)s new stories from %(site)s", count
        ) % {"count": count, "site": site[:NAME_CHARACTERS]}
        untitled = gettext("Untitled story")
        open_label = gettext("Open in NewsBlur")
    lines = ["*%s*" % mrkdwn(heading)]
    for story in stories[:SUMMARY_STORIES]:
        title = (html.unescape(story.story_title or "").strip() or untitled)[:TITLE_CHARACTERS]
        link = _link(story.story_permalink)
        lines.append("• <%s|%s>" % (link, mrkdwn(title)) if link else "• %s" % mrkdwn(title))
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)}}]
    parts = [part[:NAME_CHARACTERS] for part in (site, folder or "") if part]
    if parts:
        blocks.append(
            {"type": "context", "elements": [{"type": "mrkdwn", "text": mrkdwn(" · ".join(parts))}]}
        )
    blocks.append(
        {
            "type": "actions",
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": open_label},
                    "url": "https://%s/site/%s/%s" % (_domain(), feed_id, slugify(site) or "site"),
                    "action_id": OPEN_ACTION_ID,
                }
            ],
        }
    )
    return {"text": mrkdwn(heading), "blocks": blocks}


MENTION_CHARACTERS = 300
MENTION_DEDUP_SECONDS = 24 * 60 * 60


def mention_message(team, actor_name, recipient_names, story, comment_text, owner_profile=None):
    """A comment mentioning teammates on a story, as Slack blocks for the site's notification Slack channel (Q6 B):
    names the author and each mentioned teammate by their NewsBlur username, quotes the comment, links the story and
    adds an Open in NewsBlur button. Every string from a user, comment or story is escaped with mrkdwn so nothing can
    make a Slack link or Slack mention."""
    feed = Feed.objects.filter(pk=story.story_feed_id).first()
    site = (feed.feed_title if feed else "") or ""
    title = html.unescape(story.story_title or "").strip()
    with account_translation(owner_profile) if owner_profile else _nothing():
        title = title or gettext("Untitled story")
        mark_read_label = gettext("Mark read")
        claim_label = gettext("Claim")
        save_label = gettext("Save")
        open_label = gettext("Open in NewsBlur")
        mentioned_str = ", ".join("@%s" % name for name in recipient_names)
        lead = gettext("%(actor)s mentioned %(people)s on %(story)s") % {
            "actor": mrkdwn(actor_name),
            "people": mrkdwn(mentioned_str),
            "story": (
                "<%s|%s>" % (_link(story.story_permalink), mrkdwn(title[:TITLE_CHARACTERS]))
                if _link(story.story_permalink)
                else "*%s*" % mrkdwn(title[:TITLE_CHARACTERS])
            ),
        }
        plain_text = gettext("%(actor)s mentioned %(people)s on %(story)s") % {
            "actor": actor_name,
            "people": mentioned_str,
            "story": title[:TITLE_CHARACTERS],
        }
    excerpt = (comment_text or "").strip()[:MENTION_CHARACTERS]
    section_text = lead
    if excerpt:
        quoted = "\n".join("> %s" % mrkdwn(line) for line in excerpt.splitlines())
        section_text += "\n" + quoted
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": section_text}}]
    if site:
        blocks.append(
            {"type": "context", "elements": [{"type": "mrkdwn", "text": mrkdwn(site[:NAME_CHARACTERS])}]}
        )
    newsblur_url = "https://%s/site/%s/%s?story=%s" % (
        _domain(),
        story.story_feed_id,
        slugify(site) or "site",
        story.story_hash,
    )
    blocks.append(
        {
            "type": "actions",
            "block_id": STORY_BLOCK_ID % story.story_hash,
            "elements": [
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": mark_read_label},
                    "action_id": MARK_READ_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": claim_label},
                    "action_id": CLAIM_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": save_label},
                    "action_id": SAVE_ACTION_ID,
                    "value": story.story_hash,
                },
                {
                    "type": "button",
                    "text": {"type": "plain_text", "text": open_label},
                    "url": newsblur_url,
                    "action_id": OPEN_ACTION_ID,
                },
            ],
        }
    )
    return {"text": mrkdwn(plain_text), "blocks": blocks}


def post_mention_to_channels(
    team_id, actor_id, recipient_ids, story_hash, story_feed_id, comment_id, comment_text
):
    """Post a team comment mention line to every active Slack channel linked to a notification rule covering
    story_feed_id. Makes no Slack call when the team has no active Slack channel on the site. Returns
    {channel_id: outcome}."""
    from bson import ObjectId
    from bson.errors import InvalidId
    from django.contrib.auth.models import User

    from apps.rss_feeds.models import MStory
    from apps.team import channel_posts
    from apps.team.models import Team, TeamChannel, TeamMember, TeamSlackWorkspace
    from apps.team.notify_rules import rule_entries
    from apps.team.story_comments import MTeamComment

    team = Team.objects.filter(pk=team_id, status=Team.STATUS_ACTIVE, owner__isnull=False).first()
    if not team:
        return {}
    entries = rule_entries(team, [story_feed_id]).get(story_feed_id) or ()
    channel_ids = sorted({cid for entry in entries for cid in entry.channel_ids})
    if not channel_ids:
        return {}
    channels = list(
        TeamChannel.objects.select_related("workspace", "team").filter(
            pk__in=channel_ids,
            team_id=team.pk,
            kind=TeamChannel.KIND_SLACK,
            status=TeamChannel.STATUS_ACTIVE,
            workspace__status=TeamSlackWorkspace.STATUS_WORKING,
        )
    )
    if not channels:
        return {}

    if comment_id:
        try:
            oid = ObjectId(comment_id)
        except (InvalidId, TypeError):
            return {}
        comment = MTeamComment._get_collection().find_one(
            {"_id": oid, "team_id": team_id, "removed": {"$ne": True}}, {"_id": 1}
        )
        if not comment:
            return {}

    actor = User.objects.filter(pk=actor_id).only("username").first()
    if not actor:
        return {}
    active_ids = set(
        TeamMember.objects.filter(
            team_id=team.pk, status=TeamMember.STATUS_ACTIVE, user_id__in=recipient_ids
        ).values_list("user_id", flat=True)
    )
    ordered_ids = [uid for uid in dict.fromkeys(recipient_ids) if uid in active_ids and uid != actor_id]
    if not ordered_ids:
        return {}
    names_by_id = dict(User.objects.filter(pk__in=ordered_ids).values_list("pk", "username"))
    recipient_names = [names_by_id[uid] for uid in ordered_ids if uid in names_by_id]
    if not recipient_names:
        return {}

    story = (
        MStory.objects(story_hash=story_hash)
        .only("story_hash", "story_feed_id", "story_title", "story_permalink")
        .first()
    )
    if not story:
        return {}

    owner_profile = Profile.objects.filter(user_id=team.owner_id).first()
    body = mention_message(team, actor.username, recipient_names, story, comment_text, owner_profile)
    r = _redis()
    outcomes = {}
    recipient_tag = ",".join(str(uid) for uid in sorted(ordered_ids))
    for channel in channels:
        dedup_key = "team_slack_mention:%s:%s:%s" % (comment_id or story_hash, channel.pk, recipient_tag)
        if not r.set(dedup_key, 1, nx=True, ex=MENTION_DEDUP_SECONDS):
            continue
        outcome, _, _ = post(channel, body)
        outcomes[channel.pk] = outcome
        if outcome in channel_posts.PAUSE_AT_ONCE:
            channel_posts._record(channel, EVENT_STORY, outcome)
    return outcomes


def post(channel, body):
    """Post body (message) to the channel with chat.postMessage, one post at a time for the channel. Returns
    (outcome, Slack's ts of an accepted post, seconds to wait): BUSY with the seconds left of another try's turn or of
    a 429's wait, or an outcome of apps/team/channel_posts.py with, for rate_limited, the Retry-After seconds.
    """
    turn, wait = _take_turn(channel.pk)
    if turn is None:
        return BUSY, None, wait
    answer = slack_api.call(
        "chat.postMessage",
        channel.workspace.token,
        json_body=dict(body, channel=channel.slack_channel_id, unfurl_links=False, unfurl_media=False),
    )
    outcome = _outcome(channel, answer)
    _end_turn(channel.pk, turn, answer.retry_after if outcome == RATE_LIMITED else None)
    if outcome == SLACK_ERROR:
        logging.info(" ---> ~FRTeam channel ~SB%s~SN: Slack answered %s" % (channel.pk, answer.error))
        capture_message("Slack chat.postMessage answered %s" % answer.error)
    elif outcome == REJECTED:
        logging.info(
            " ---> ~FRTeam channel ~SB%s~SN: Slack refused the post: %s" % (channel.pk, answer.error)
        )
    elif outcome == REVOKED:
        # slack_posts.py: slack_edits.py imports the team's channel modules, so it loads when a token is gone.
        from apps.team.slack_edits import revoke_workspace

        revoke_workspace(channel.workspace_id)
    ts = answer.data.get("ts") if outcome == ACCEPTED else None
    return outcome, ts if isinstance(ts, str) else None, answer.retry_after


def paused_sentence(channel):
    """Why Slack refused a paused Slack channel's posts and what mends it, as its email says, in the active language;
    None for a reason Slack's answers don't give."""
    values = {"channel": channel.name}
    reason = channel.paused_reason
    if reason == NOT_IN_CHANNEL:
        return (
            gettext(
                "NewsBlur was removed from the private channel %(channel)s. Invite @NewsBlur back in Slack, then press "
                "Try again."
            )
            % values
        )
    if reason == MISSING:
        return (
            gettext(
                "Slack can't find %(channel)s any more. If it's private, invite @NewsBlur back, then press Try again."
            )
            % values
        )
    if reason == ARCHIVED:
        return gettext("Slack says %(channel)s was archived.") % values
    if reason == RESTRICTED:
        values["workspace"] = channel.workspace.slack_team_name if channel.workspace else "Slack"
        return (
            gettext(
                "The %(workspace)s Slack doesn't let apps post in %(channel)s. Pick another channel, or ask your Slack "
                "admin."
            )
            % values
        )
    if reason == MISSING_SCOPE:
        return (
            gettext("NewsBlur needs more permissions in Slack to post in %(channel)s. Reconnect Slack.")
            % values
        )
    if reason == REVOKED:
        return gettext("NewsBlur was removed from Slack. Reconnect Slack.")
    return None


def mrkdwn(text):
    """text escaped for Slack's mrkdwn, so it shows as written and never makes a link or a mention."""
    return (text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _outcome(channel, answer):
    """The outcome of chat.postMessage's answer, as apps/team/channel_posts.py names them."""
    if answer.ok:
        return ACCEPTED
    error = answer.error
    if error == "ratelimited":
        return RATE_LIMITED
    if error == slack_api.UNREACHABLE:
        return UNREACHABLE
    if error == slack_api.UNREADABLE:
        return UNREADABLE
    if error == "not_in_channel":
        # slack_posts.py: with chat:write.public a public channel needs no invite, so a public channel answering
        # not_in_channel means the token lacks that scope, which reconnecting grants.
        return NOT_IN_CHANNEL if channel.is_private else MISSING_SCOPE
    if error == "channel_not_found":
        return MISSING
    if error == "is_archived":
        return ARCHIVED
    if error.startswith("restricted_action") or error == "ekm_access_denied":
        return RESTRICTED
    if error in slack_api.TOKEN_GONE:
        return REVOKED
    if error == "missing_scope":
        return MISSING_SCOPE
    if error in ("invalid_blocks", "invalid_arguments"):
        return REJECTED
    return SLACK_ERROR


def _link(url):
    """url as a link a post may carry: http or https, at most URL_CHARACTERS, with the characters that would end a
    mrkdwn link encoded; None otherwise."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")) or len(url) > URL_CHARACTERS:
        return None
    for character, encoded in (("|", "%7C"), ("<", "%3C"), (">", "%3E"), (" ", "%20")):
        url = url.replace(character, encoded)
    return url


def _take_turn(channel_id):
    """(the turn's token, None) once this try holds the channel's turn, or (None, seconds until it ends)."""
    r = _redis()
    key = _turn_key(channel_id)
    token = uuid.uuid4().hex
    if r.set(key, token, nx=True, ex=TURN_SECONDS):
        return token, None
    return None, max(r.ttl(key), 1)


def _end_turn(channel_id, token, wait):
    """Give the channel's turn back, or hold it for wait seconds when Slack asked every post to wait (a 429)."""
    r = _redis()
    if wait:
        r.set(_turn_key(channel_id), "wait", ex=wait)
    else:
        r.eval(RELEASE_TURN, 1, _turn_key(channel_id), token)


def _turn_key(channel_id):
    return "team_channel_slack:%s" % channel_id


def _nothing():
    return contextlib.nullcontext()


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
