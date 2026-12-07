"""A team's Slack workspaces as the team dialog connects and changes them (apps/team/views.py, /team/channels/slack/...)
and as Slack's own events change them: "Add to Slack", reconnecting, the channel picker, picking a channel,
disconnecting, and a workspace Slack revoked. Posting is apps/team/slack_posts.py; every call to Slack is
apps/team/slack_api.py.

Anyone holding a seat, whatever their role, connects, reconnects, picks a channel and disconnects, as with every
channel (apps/team/channel_edits.py), and who did it is kept on the row and in Activity. A team whose plan has ended
disconnects and changes nothing else. Every change is made under the team row lock, with the seat read again under it;
no call to Slack is made while the lock is held.

The install (start_install, finish_install): the start keeps a nonce in the session and in Redis, bound to the team and
the person, and sends the browser to Slack with a state signed over the three. The callback accepts only that state,
in that session, for that person, once, within STATE_SECONDS, and checks the seat and the team again before it asks
Slack for the token. An install for a whole Enterprise Grid organization, or without each of the four scopes, is
refused and its token revoked, unless another team's working workspace holds that token (Slack gives one bot token for
the app in a workspace, so revoking it would end theirs too).

A workspace Slack revoked (revoke_workspace: the app was uninstalled, its token revoked, or a post answered that the
token is gone) loses its token, and its active channels are paused at once, in one change that logs one slack_removed
entry and queues one email to each of the team's owner and managers. A second word of the same revocation changes
nothing. Reconnecting brings the workspace back with a new token and makes active again each of its channels paused
for that or for a missing scope."""

import datetime
import json
import secrets
from urllib.parse import urlencode

import redis
from django.conf import settings
from django.contrib.sites.models import Site
from django.core import signing
from django.db import transaction
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext

from apps.profile.models import Profile
from apps.team import grants, slack_api
from apps.team.channel_edits import (
    CHANNEL_ADDED,
    CHANNELS_PER_TEAM,
    _active_again,
    _details,
    _locked_seat,
    _team_active,
    take_away_channels,
)
from apps.team.channel_posts import EVENT_CONNECTED, MISSING_SCOPE, REVOKED
from apps.team.models import TeamActivity, TeamChannel, TeamMember, TeamSlackWorkspace
from utils import log as logging
from utils.languages import account_translation

SLACK_CONNECTED = "slack_connected"
SLACK_RECONNECTED = "slack_reconnected"
SLACK_DISCONNECTED = "slack_disconnected"
SLACK_REMOVED = "slack_removed"

STATE_SALT = "team-slack-oauth"
STATE_SECONDS = 10 * 60
NONCE_SESSION_KEY = "team_slack_oauth_nonce"
# slack_edits.py: the picker reads conversations.list in pages of PICKER_PAGE, at most PICKER_PAGES of them for one
# reading, and keeps a reading for PICKER_SECONDS for a workspace unless asked to read it again.
PICKER_PAGE = 200
PICKER_PAGES = 10
PICKER_SECONDS = 60
# slack_edits.py: a channel paused for one of these is made active again when its workspace is reconnected.
RECONNECT_MENDS = (REVOKED, MISSING_SCOPE)


def callback_url():
    """The address Slack sends the browser back to, as the app registers it: this site's own, over https."""
    return "https://%s%s" % (Site.objects.get_current().domain, reverse("team-channels-slack-callback"))


def start_install(session, member):
    """Slack's authorize address for the seat member to connect a workspace to their team, with its nonce kept in
    session and in Redis, or (None, notifications_inactive) for a team whose plan has ended."""
    if not _team_active(member.team):
        return None, "notifications_inactive"
    nonce = secrets.token_urlsafe(24)
    _redis().set(_nonce_key(nonce), _bound(member.team_id, member.user_id), nx=True, ex=STATE_SECONDS)
    session[NONCE_SESSION_KEY] = nonce
    state = signing.dumps({"team": member.team_id, "user": member.user_id, "nonce": nonce}, salt=STATE_SALT)
    query = {
        "client_id": slack_api.setting("SLACK_CLIENT_ID"),
        "scope": ",".join(slack_api.SCOPES),
        "redirect_uri": callback_url(),
        "state": state,
    }
    return "%s?%s" % (slack_api.AUTHORIZE_URL, urlencode(query)), None


def finish_install(user, session, params):
    """The callback: (workspace id, None) once the workspace is connected or reconnected, or (None, reason):
    cancelled, invalid_state, expired, not_found, notifications_inactive, slack_error, enterprise_install or
    missing_scope. user is the signed in account or None, and params the callback's query."""
    nonce = session.pop(NONCE_SESSION_KEY, None)
    if params.get("error"):
        if nonce:
            _redis().delete(_nonce_key(nonce))
        return None, "cancelled" if params.get("error") == "access_denied" else "slack_error"
    try:
        state = signing.loads(params.get("state") or "", salt=STATE_SALT, max_age=STATE_SECONDS)
    except signing.SignatureExpired:
        return None, "expired"
    except signing.BadSignature:
        return None, "invalid_state"
    if not isinstance(state, dict) or not all(
        isinstance(state.get(key), (int, str)) for key in ("team", "user")
    ):
        return None, "invalid_state"
    if not nonce or state.get("nonce") != nonce:
        return None, "invalid_state"
    if _take_nonce(nonce) != _bound(state["team"], state["user"]):
        return None, "invalid_state"
    if user is None or user.pk != state["user"]:
        return None, "invalid_state"
    member = (
        TeamMember.objects.select_related("team")
        .filter(team_id=state["team"], user_id=user.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if member is None:
        return None, "not_found"
    if not _team_active(member.team):
        return None, "notifications_inactive"
    code = params.get("code")
    if not code:
        return None, "slack_error"
    answer = slack_api.call(
        "oauth.v2.access",
        form={
            "client_id": slack_api.setting("SLACK_CLIENT_ID"),
            "client_secret": slack_api.setting("SLACK_CLIENT_SECRET"),
            "code": code,
            "redirect_uri": callback_url(),
        },
    )
    if not answer.ok:
        logging.user(
            user, "~FRSlack install for team %s: oauth.v2.access answered %s" % (member.team_id, answer.error)
        )
        return None, "slack_error"
    data = answer.data
    sealed = data.get("access_token")
    slack_team = data.get("team") if isinstance(data.get("team"), dict) else {}
    slack_team_id = slack_team.get("id") if isinstance(slack_team.get("id"), str) else None
    if data.get("is_enterprise_install") or not slack_team_id:
        _let_go(sealed, None)
        return None, "enterprise_install"
    granted = set(str(data.get("scope") or "").split(","))
    if data.get("token_type") != "bot" or not sealed or not isinstance(data.get("bot_user_id"), str):
        _let_go(sealed, slack_team_id)
        return None, "slack_error"
    if not set(slack_api.SCOPES) <= granted:
        _let_go(sealed, slack_team_id)
        return None, "missing_scope"
    enterprise = data.get("enterprise") if isinstance(data.get("enterprise"), dict) else {}
    fields = {
        "slack_team_name": str(slack_team.get("name") or slack_team_id)[:255],
        "enterprise_id": (str(enterprise["id"])[:32] if enterprise.get("id") else None),
        "bot_user_id": data["bot_user_id"][:32],
        "app_id": str(data.get("app_id") or "")[:32],
        "scopes": ",".join(sorted(scope for scope in granted if scope))[:255],
        "token": sealed,
        "status": TeamSlackWorkspace.STATUS_WORKING,
        "revoked_date": None,
    }
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if not reason:
            workspace = (
                TeamSlackWorkspace.objects.select_for_update()
                .filter(team_id=team.pk, slack_team_id=slack_team_id[:32])
                .first()
            )
            fields.update(installed_by=seat.user, installed_date=datetime.datetime.now())
            name = fields["slack_team_name"]
            if workspace:
                TeamSlackWorkspace.objects.filter(pk=workspace.pk).update(**fields)
                TeamChannel.objects.filter(
                    workspace_id=workspace.pk,
                    status=TeamChannel.STATUS_PAUSED,
                    paused_reason__in=RECONNECT_MENDS,
                ).update(**_active_again())
                TeamActivity.log(team, seat.user, SLACK_RECONNECTED, workspace_id=workspace.pk, name=name)
            else:
                workspace = TeamSlackWorkspace.objects.create(
                    team=team, slack_team_id=slack_team_id[:32], **fields
                )
                TeamActivity.log(team, seat.user, SLACK_CONNECTED, workspace_id=workspace.pk, name=name)
    if reason:
        _let_go(sealed, slack_team_id)
        return None, reason
    return workspace.pk, None


def slack_channels(member, workspace_id, refresh=False):
    """The picker: ({workspace_id, channels, more}, None) with the channels Slack lists for one of the team's
    workspaces, each with whether this team picked it already (channel_id), or (None, reason): notifications_inactive,
    workspace_not_found, slack_revoked, slack_missing_scope or slack_error."""
    if not _team_active(member.team):
        return None, "notifications_inactive"
    workspace, reason = _working_workspace(member.team_id, workspace_id)
    if reason:
        return None, reason
    listing, reason = _read_channels(workspace, refresh)
    if reason:
        return None, reason
    picked = dict(
        TeamChannel.objects.filter(team_id=member.team_id, workspace_id=workspace.pk).values_list(
            "slack_channel_id", "pk"
        )
    )
    channels = [
        dict(channel, channel_id=picked.get(channel["slack_channel_id"])) for channel in listing["channels"]
    ]
    return {"workspace_id": workspace.pk, "channels": channels, "more": listing["more"]}, None


def pick_channel(member, workspace_id, slack_channel_id):
    """Make the Slack channel slack_channel_id, as Slack lists it for one of the team's workspaces, a channel of the
    team, posting the connected line to it once the request commits. Returns (channel id, None) or (None, reason):
    besides the picker's, slack_channel_not_found for a channel Slack doesn't list, not_found once the seat ended,
    slack_channel_picked for one the team has already and too_many_channels."""
    if not _team_active(member.team):
        return None, "notifications_inactive"
    workspace, reason = _working_workspace(member.team_id, workspace_id)
    if reason:
        return None, reason
    listing, reason = _read_channels(workspace, refresh=False)
    if reason:
        return None, reason
    found = next(
        (channel for channel in listing["channels"] if channel["slack_channel_id"] == slack_channel_id), None
    )
    if found is None:
        return None, "slack_channel_not_found"
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return None, reason
        workspace, reason = _working_workspace(team.pk, workspace.pk)
        if reason:
            return None, reason
        if TeamChannel.objects.filter(
            team_id=team.pk, workspace_id=workspace.pk, slack_channel_id=slack_channel_id
        ).exists():
            return None, "slack_channel_picked"
        if TeamChannel.objects.filter(team_id=team.pk).count() >= CHANNELS_PER_TEAM:
            return None, "too_many_channels"
        channel = TeamChannel.objects.create(
            team=team,
            kind=TeamChannel.KIND_SLACK,
            name=found["name"][:80],
            workspace=workspace,
            slack_channel_id=slack_channel_id,
            is_private=found["is_private"],
            created_by=seat.user,
            updated_by=seat.user,
        )
        TeamActivity.log(team, seat.user, CHANNEL_ADDED, workspace_id=workspace.pk, **_details(channel))
        transaction.on_commit(lambda: _queue_connected(channel.pk))
    return channel.pk, None


def disconnect_workspace(member, workspace_id):
    """Disconnect one of the team's workspaces, also while its plan has ended: in one transaction under the team row
    lock each of its channels goes as removing it does (apps/team/channel_edits.py take_away_channels), the workspace
    and its token are deleted, and one slack_disconnected entry names the channels, the places that stopped posting
    there and any rule that went. Then auth.revoke lets the token go, unless another team's working workspace holds
    it. Returns a reason or None."""
    with transaction.atomic():
        team, seat, reason = _locked_seat(member, lapsed=True)
        if reason:
            return reason
        workspace = TeamSlackWorkspace.objects.filter(pk=workspace_id, team_id=team.pk).first()
        if workspace is None:
            return "workspace_not_found"
        channels = list(TeamChannel.objects.filter(team_id=team.pk, workspace_id=workspace.pk).order_by("pk"))
        places = take_away_channels(team, [channel.pk for channel in channels]) if channels else []
        sealed = workspace.token if workspace.status == TeamSlackWorkspace.STATUS_WORKING else None
        workspace.delete()
        TeamActivity.log(
            team,
            seat.user,
            SLACK_DISCONNECTED,
            workspace_id=workspace_id,
            name=workspace.slack_team_name,
            channels=[channel.name for channel in channels],
            places=places,
        )
    _let_go(sealed, workspace.slack_team_id)
    _redis().delete(_picker_key(workspace_id))
    return None


def revoke_workspace(workspace_id):
    """Slack revoked the workspace: as the module says. Returns whether this call revoked it."""
    now = datetime.datetime.now()
    with transaction.atomic():
        revoked = TeamSlackWorkspace.objects.filter(
            pk=workspace_id, status=TeamSlackWorkspace.STATUS_WORKING
        ).update(status=TeamSlackWorkspace.STATUS_REVOKED, token="", revoked_date=now)
        if not revoked:
            return False
        workspace = TeamSlackWorkspace.objects.select_related("team").get(pk=workspace_id)
        active = list(
            TeamChannel.objects.filter(workspace_id=workspace_id, status=TeamChannel.STATUS_ACTIVE)
            .order_by("pk")
            .values_list("pk", "name")
        )
        TeamChannel.objects.filter(pk__in=[pk for pk, _ in active], status=TeamChannel.STATUS_ACTIVE).update(
            status=TeamChannel.STATUS_PAUSED, paused_reason=REVOKED, paused_date=now
        )
        TeamActivity.log(
            workspace.team,
            None,
            SLACK_REMOVED,
            workspace_id=workspace_id,
            name=workspace.slack_team_name,
            channels=[name for _, name in active],
        )
        user_ids = list(
            TeamMember.objects.filter(
                team_id=workspace.team_id,
                status=TeamMember.STATUS_ACTIVE,
                role__in=(TeamMember.ROLE_OWNER, TeamMember.ROLE_MANAGER),
            )
            .order_by("joined_date")
            .values_list("user_id", flat=True)
        )
        transaction.on_commit(lambda: _queue_removed_emails(workspace_id, user_ids))
    _redis().delete(_picker_key(workspace_id))
    return True


def revoke_from_event(slack_team_id, bot_user_ids=None):
    """What Slack's app_uninstalled (bot_user_ids None) or tokens_revoked event for the Slack workspace slack_team_id
    does: every working workspace row of it, or those whose bot is one of bot_user_ids, is revoked. Returns how many
    this revoked; a repeated event revokes none."""
    workspaces = TeamSlackWorkspace.objects.filter(
        slack_team_id=slack_team_id, status=TeamSlackWorkspace.STATUS_WORKING
    )
    if bot_user_ids is not None:
        workspaces = workspaces.filter(bot_user_id__in=bot_user_ids)
    return sum(
        1 for workspace_id in list(workspaces.values_list("pk", flat=True)) if revoke_workspace(workspace_id)
    )


def send_slack_removed_email(workspace_id, user_id):
    """The email to one of the team's owner and managers that NewsBlur was removed from a Slack workspace, in their
    language, naming the workspace and its paused channels. Nothing is sent once it is reconnected or gone, or to
    someone who no longer manages the team."""
    workspace = TeamSlackWorkspace.objects.select_related("team").filter(pk=workspace_id).first()
    if workspace is None or workspace.status != TeamSlackWorkspace.STATUS_REVOKED:
        return
    seat = (
        TeamMember.objects.select_related("user")
        .filter(team_id=workspace.team_id, user_id=user_id, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if seat is None or not seat.is_manager:
        return
    user = seat.user
    if not user.email:
        logging.user(user, "~FMNot sending team Slack removed email, no email address")
        return
    profile = Profile.objects.get(user=user)
    data = {
        "user": user,
        "team_name": workspace.team.name,
        "workspace_name": workspace.slack_team_name,
        "channels": TeamChannel.objects.filter(workspace_id=workspace.pk).count(),
    }
    with account_translation(profile):
        text = render_to_string("mail/email_team_slack_removed.txt", data)
        html_body = render_to_string("mail/email_team_slack_removed.xhtml", data)
        subject = gettext("NewsBlur was removed from the %(workspace)s Slack") % {
            "workspace": workspace.slack_team_name
        }
    grants._send(profile, subject, text, html_body, "team_slack_removed")


def _read_channels(workspace, refresh):
    """({channels, more}, None) as Slack lists the workspace's channels, kept PICKER_SECONDS unless refresh, or
    (None, reason). channels are {slack_channel_id, name, is_private, members}, by name; more says Slack had more than
    PICKER_PAGES pages."""
    r = _redis()
    key = _picker_key(workspace.pk)
    if not refresh:
        kept = r.get(key)
        if kept:
            return json.loads(kept), None
    channels, more, cursor = [], False, None
    for _ in range(PICKER_PAGES):
        params = {"types": "public_channel,private_channel", "exclude_archived": "true", "limit": PICKER_PAGE}
        if cursor:
            params["cursor"] = cursor
        answer = slack_api.call("conversations.list", workspace.token, params=params)
        if not answer.ok:
            return None, _picker_refusal(workspace, answer)
        for channel in answer.data.get("channels") or []:
            if not isinstance(channel, dict) or channel.get("is_archived"):
                continue
            if not isinstance(channel.get("id"), str) or not isinstance(channel.get("name"), str):
                continue
            channels.append(
                {
                    "slack_channel_id": channel["id"][:32],
                    "name": "#%s" % channel["name"],
                    "is_private": bool(channel.get("is_private")),
                    "members": channel.get("num_members")
                    if isinstance(channel.get("num_members"), int)
                    else None,
                }
            )
        metadata = answer.data.get("response_metadata")
        cursor = metadata.get("next_cursor") if isinstance(metadata, dict) else None
        if not cursor:
            break
    else:
        more = True
    listing = {"channels": sorted(channels, key=lambda channel: channel["name"].lower()), "more": more}
    r.set(key, json.dumps(listing), ex=PICKER_SECONDS)
    return listing, None


def _picker_refusal(workspace, answer):
    if answer.error in slack_api.TOKEN_GONE:
        revoke_workspace(workspace.pk)
        return "slack_revoked"
    if answer.error == "missing_scope":
        return "slack_missing_scope"
    logging.info(
        " ---> ~FRSlack workspace ~SB%s~SN: conversations.list answered %s" % (workspace.pk, answer.error)
    )
    return "slack_error"


def _working_workspace(team_id, workspace_id):
    workspace = TeamSlackWorkspace.objects.filter(pk=workspace_id, team_id=team_id).first()
    if workspace is None:
        return None, "workspace_not_found"
    if workspace.status != TeamSlackWorkspace.STATUS_WORKING:
        return None, "slack_revoked"
    return workspace, None


def _let_go(sealed, slack_team_id):
    """Revoke a token NewsBlur won't keep, unless another team's working workspace holds the same Slack workspace's
    token, which Slack gives once for the app."""
    if not sealed:
        return
    if (
        slack_team_id
        and TeamSlackWorkspace.objects.filter(
            slack_team_id=slack_team_id, status=TeamSlackWorkspace.STATUS_WORKING
        ).exists()
    ):
        logging.info(" ---> ~FBSlack workspace %s: token kept, another team holds it" % slack_team_id)
        return
    slack_api.revoke(sealed)


def _take_nonce(nonce):
    """What the start bound the nonce to, read and deleted at once, so a callback is accepted once."""
    pipe = _redis().pipeline(transaction=True)
    pipe.get(_nonce_key(nonce))
    pipe.delete(_nonce_key(nonce))
    value, deleted = pipe.execute()
    if not deleted or value is None:
        return None
    return value.decode("utf-8") if isinstance(value, bytes) else value


def _bound(team_id, user_id):
    return "%s:%s" % (team_id, user_id)


def _nonce_key(nonce):
    return "slackoauth:%s" % nonce


def _picker_key(workspace_id):
    return "team_slack_channels:%s" % workspace_id


def _queue_connected(channel_id):
    # slack_edits.py: apps/notifications/tasks.py loads the team's modules when its task runs, so it loads here too.
    from apps.notifications.tasks import PostToTeamChannel

    PostToTeamChannel.delay(channel_id=channel_id, event=EVENT_CONNECTED)


def _queue_removed_emails(workspace_id, user_ids):
    # slack_edits.py: apps/team/tasks.py imports most of the team's modules, so it is loaded only when needed.
    from apps.team.tasks import EmailTeamSlackRemoved

    for user_id in user_ids:
        EmailTeamSlackRemoved.delay(workspace_id=workspace_id, user_id=user_id)


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
