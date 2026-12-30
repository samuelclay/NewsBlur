"""Team views: teams, members, roles, invites and join links (apps/team/models.py), and the team's folders and
their sites (apps/team/folder_edits.py, apps/team/sites.py)."""

import datetime
import json as stdlib_json
import re
from urllib.parse import urlencode

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound, HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.cache import add_never_cache_headers
from django.utils.translation import gettext, gettext_lazy, ngettext
from django.views.decorators.clickjacking import xframe_options_exempt
from django.views.decorators.csrf import csrf_exempt

from apps.api.social_auth import APP_SCHEMES, AppRedirect
from apps.notifications.origins import from_this_site
from apps.reader.folders import resolve_folders
from apps.reader.subscription_batch import team_site_refusals
from apps.reader.views import BANNED_URLS, _clean_icon_payload, _process_icon_upload
from apps.rss_feeds.models import Feed
from apps.team import channel_secrets, slack_api, sso_accounts, sso_recovery, sso_require
from apps.team.billing import accept_comped_transfer, comp_refusal, comp_team, end_comp, start_comp_team
from apps.team.channel_edits import (
    channels_listing,
    check_webhook_address,
    clean_channel_name,
    connect_webhook,
    reconnect_webhook,
    remove_channel,
    rename_channel,
    roll_webhook_secret,
    try_channel_again,
)
from apps.team.channel_posts import send_channel_test
from apps.team.coverage import coverage_trend as folder_coverage_trend
from apps.team.coverage import set_stale_days, team_coverage
from apps.team.coverage_report import set_coverage_report_pref, turn_off_by_token
from apps.team.folder_edits import (
    create_team_folder,
    delete_team_folder,
    folder_failure,
    move_team_folder,
    rename_team_folder,
    set_folder_assignees,
    set_folder_audience,
    set_folder_icon,
    set_folder_read_mode,
)
from apps.team.folders import forget_seat, places_seen_by, team_folder_listing, visible_team_site_ids
from apps.team.grants import own_plan_on_join
from apps.team.handoffs import add_handoff, delete_handoff, list_handoffs
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamInvite,
    TeamMember,
    TeamNotificationRule,
    TeamReadUndo,
    TeamSlackWorkspace,
)
from apps.team.move_to_team import MoveRequest
from apps.team.move_to_team import move_to_team as make_move_to_team
from apps.team.move_to_team import preview_move
from apps.team.notify_checkup import team_checkup
from apps.team.notify_edits import (
    CHOICE_FIELDS,
    RULE_ACTIONS,
    delete_rule,
    notifications_listing,
    parse_limits,
    parse_rule,
    save_rule,
    set_choice,
    set_limits,
)
from apps.team.notify_estimate import rule_estimate
from apps.team.notify_feedlist import feed_notifications
from apps.team.notify_test_send import parse_recipients, send_team_test, team_test_results
from apps.team.reads import (
    BULK_ACTIONS,
    UNDOABLE_ACTIONS,
    as_seen_by_member,
    bulk_changes_seen_by,
    sites_seen_by,
    undo_bulk_read,
)
from apps.team.reorganize import ACTION as REORGANIZED
from apps.team.reorganize import UNDO_ACTION as REORGANIZATION_UNDONE
from apps.team.reorganize import UNDONE_CODE, standing_undo, undo_team_reorganization
from apps.team.schedules import (
    SCHEDULE_FOLDER_ACTIONS,
    TIME_OFF_ACTIONS,
    delete_schedule,
    hand_on_rotation,
    save_schedule,
)
from apps.team.sites import add_team_site, move_team_site, personal_site_reason, remove_team_site
from apps.team.slack_edits import (
    APP_CHALLENGE,
    disconnect_workspace,
    finish_app_install,
    finish_install,
    land_app_install,
    pick_channel,
    read_app_state,
    slack_channels,
    start_app_install,
    start_install,
)
from apps.team.story_state import MUST_READ_ACTIONS
from apps.team.time_off import end_time_off, save_time_off
from utils import json_functions as json
from utils.folder_paths import InvalidFolderPath, validate_folder_path
from utils.url_safety import UnsafeUrlError, validate_public_url
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import is_true, required_params

# views.py: expected outcomes are answered with a reason and a message, never raised or sent to Sentry.
FAILURE_MESSAGES = {
    "not_found": gettext_lazy("That team or teammate wasn't found."),
    "not_allowed": gettext_lazy("Your role on this team can't do that."),
    "invalid_name": gettext_lazy("Give the team a name of up to 100 characters."),
    "invalid_plan": gettext_lazy("That plan isn't available."),
    "invalid_role": gettext_lazy("Teammates join as team members."),
    "invalid_email": gettext_lazy("Check the email addresses and try again."),
    "invite_limit": gettext_lazy("This team has sent a lot of invites today. Try again tomorrow."),
    # views.py: what someone joining a team at its maximum size is told when it has no owner to name (accept_invite).
    "seat_limit": gettext_lazy("This team is at its maximum size. Ask the team's owner to raise it."),
    # views.py: Team.add_seat's refusal of an account another team's single sign-on closed, which only a seat on that
    # team opens (apps/team/sso_accounts.py). Its sentence there, kept for when the closing team isn't named.
    "account_closed": sso_accounts.CLOSED_BY_ENDED_TEAM_MESSAGE,
    # views.py: what someone inviting past the team's maximum size is told, with how many more it has room for
    # (_team_full).
    "team_full": gettext_lazy("This team is at its maximum size. The team's owner can raise it."),
    "invite_not_found": gettext_lazy("This invite isn't valid. Ask the team for a new one."),
    "invite_expired": gettext_lazy("This invite has expired. Ask the team for a new one."),
    "invite_revoked": gettext_lazy("This invite was cancelled. Ask the team for a new one."),
    "invite_used": gettext_lazy("This invite has already been used. Ask the team for a new one."),
    "already_member": gettext_lazy("You're already on this team."),
    "already_on_team": gettext_lazy("You can only be on one team at a time. Leave your current team first."),
    "already_owns_team": gettext_lazy("You already have a team. Each account can own one team."),
    "removed_by_team": gettext_lazy("You were removed from this team. Ask a manager for a new invite."),
    "owner_cannot_leave": gettext_lazy("Transfer ownership to a teammate before you leave the team."),
    "team_moving": gettext_lazy(
        "The team is moving to its new owner's account, which takes a few minutes. Try again once it's done."
    ),
    "team_inactive": gettext_lazy("This team's plan has ended, so it can't take new teammates right now."),
    "on_team": gettext_lazy("You can only be on one team at a time. Leave your current team first."),
    "no_transfer": gettext_lazy("That request to take over the team isn't open anymore."),
    "transfer_needs_payment": gettext_lazy("To take over this team, buy its plan."),
    # views.py: what staff are told in the User Admin dialog (media/js/newsblur/reader/reader_admin.js).
    "account_not_found": gettext_lazy("That account doesn't exist."),
    # views.py: what the owner or staff setting the team's maximum size are told (seat_limit, staff_seat_limit).
    "invalid_seat_limit": gettext_lazy("Give the maximum team size as a whole number of at least 1."),
    "seat_limit_below_seats": gettext_lazy("The team has more teammates than that. Remove some first."),
    "plan_follows_payments": gettext_lazy(
        "This team's plan follows what it pays for. Only a comped team's plan can be changed here."
    ),
    "comp_not_owner": gettext_lazy(
        "This account is on a team it doesn't own. Comp it from the owner's account."
    ),
    "already_comped": gettext_lazy("This team is comped already."),
    "team_billed": gettext_lazy("A subscription pays for this team. Cancel it first, then comp the team."),
    "not_comped": gettext_lazy("This team isn't comped."),
    # views.py: what someone undoing a mark as read of team sites is told (undo_mark_read).
    "undo_not_found": gettext_lazy("That change wasn't found."),
    "already_undone": gettext_lazy("That change was already undone."),
    "undo_expired": gettext_lazy("That change is more than 7 days old, so it can't be undone."),
    # views.py: what someone undoing a reorganization of the team's folders is told (undo_reorganize), besides the
    # three above and the folder changes' own refusals (apps/team/folder_edits.py).
    "superseded": gettext_lazy(
        "The team's folders were reorganized again since, so only the newest reorganization can be undone."
    ),
    "handed_over": gettext_lazy(
        "The team has changed owners since this reorganization, so it can't be undone."
    ),
    # views.py: what the owner or a manager setting when Coverage calls out a folder is told (coverage_stale_days).
    "invalid_stale_days": gettext_lazy("Choose a number of days from 1 to 90."),
    # views.py: what someone changing the team's notification rules, their own choice on one, or the team's
    # notification limits is told (apps/team/notify_edits.py).
    "notifications_inactive": gettext_lazy(
        "This team's plan has ended, so its notifications can't be changed right now."
    ),
    "rule_not_found": gettext_lazy("That notification rule wasn't found."),
    "invalid_rule": gettext_lazy("Check the notification settings and try again."),
    "rule_people": gettext_lazy("Choose one or more teammates who get this folder or site."),
    "rule_required": gettext_lazy(
        "These notifications are required, so they can't be turned off for you. Anyone on the team can make them "
        "optional."
    ),
    "rule_not_reaching": gettext_lazy("These notifications don't reach you, so there's nothing to turn off."),
    # views.py: the owner's limit outside its range, told with the range (notification_limits).
    "invalid_limit": gettext_lazy("Choose a number from %(least)s to %(most)s."),
    # views.py: what someone reading the notification checkup or sending a test notification is told
    # (apps/team/notify_checkup.py, apps/team/notify_test_send.py). A refusal that ends at a time carries it as
    # retry_date, which each client words in its own language.
    "notifications_paused": gettext_lazy(
        "This team's plan has ended, so its notifications aren't sent right now."
    ),
    "invalid_test": gettext_lazy("Choose who to send the test notification to."),
    "test_too_soon": gettext_lazy("You sent a test notification less than 5 minutes ago."),
    "test_recipient_limit": gettext_lazy("They've had 5 test notifications in the last hour."),
    "test_limit": gettext_lazy("Your team has sent 20 test notifications in the last 24 hours."),
    "test_not_found": gettext_lazy("That test notification wasn't found."),
    # views.py: what someone listing or changing the team's channels is told (apps/team/channel_edits.py,
    # apps/team/channel_posts.py), besides not_found and notifications_inactive.
    "channels_unavailable": gettext_lazy("Posting to channels isn't available right now."),
    "channel_not_found": gettext_lazy("That channel wasn't found."),
    "invalid_channel_name": gettext_lazy("Give the channel a name of up to 80 characters."),
    "invalid_address": gettext_lazy(
        "Paste the webhook's full https address, with no username, password or port of its own."
    ),
    "address_not_public": gettext_lazy("NewsBlur can't reach that address on the public internet."),
    "address_newsblur": gettext_lazy("A webhook can't post to NewsBlur itself."),
    "invalid_kind": gettext_lazy("That can't be changed on this kind of channel."),
    "too_many_channels": gettext_lazy("A team can connect up to 20 channels. Remove one to connect another."),
    "channel_test_too_soon": gettext_lazy("A test post went to this channel less than a minute ago."),
    # views.py: what someone connecting Slack, picking a Slack channel or disconnecting a workspace is told
    # (apps/team/slack_edits.py), besides the channel refusals above.
    "slack_unavailable": gettext_lazy("Slack isn't available right now."),
    "workspace_not_found": gettext_lazy("That Slack workspace wasn't found."),
    "slack_revoked": gettext_lazy(
        "NewsBlur was removed from this Slack workspace. Reconnect Slack to post there."
    ),
    "slack_missing_scope": gettext_lazy(
        "Slack didn't give NewsBlur the permissions it needs. Reconnect Slack, or ask your Slack admin."
    ),
    "slack_error": gettext_lazy("Slack didn't answer. Try again in a minute."),
    "slack_channel_not_found": gettext_lazy(
        "Slack doesn't list that channel. A private channel shows once someone invites @NewsBlur to it in Slack."
    ),
    "slack_channel_picked": gettext_lazy("That Slack channel is already one of the team's channels."),
    # views.py: what someone connecting Slack from the iOS or Android app is told (channel_slack_app_start,
    # channel_slack_app_finish), besides the Slack refusals above.
    "invalid_platform": gettext_lazy("This app can't connect Slack. Update NewsBlur and try again."),
    "invalid_challenge": gettext_lazy("Add to Slack couldn't start. Update NewsBlur and try again."),
    "invalid_handoff": gettext_lazy(
        "This Add to Slack was finished already or took more than 10 minutes. Start it again."
    ),
    "install_not_yours": gettext_lazy(
        "This Add to Slack was started by someone else or for another team. Start it again."
    ),
    "invalid_verifier": gettext_lazy("This Add to Slack wasn't started in this app. Start it again."),
    "enterprise_install": gettext_lazy(
        "NewsBlur connects one Slack workspace at a time, not a whole Enterprise Grid organization."
    ),
    "missing_scope": gettext_lazy(
        "Slack didn't give NewsBlur the permissions it needs. Try again, or ask your Slack admin."
    ),
    # views.py: Coverage and schedules (apps/team/schedules.py, time_off.py, handoffs.py, escalation.py).
    "invalid_schedule": gettext_lazy("Check the schedule settings and try again."),
    "invalid_timezone": gettext_lazy("Choose a valid time zone."),
    "schedule_not_assigned": gettext_lazy("Only teammates assigned to this folder can be on its schedule."),
    "schedule_not_rotation": gettext_lazy("This folder doesn't have a rotation schedule."),
    "schedule_no_next_person": gettext_lazy("Add at least two assigned teammates to hand a rotation on."),
    "schedule_already_on_duty": gettext_lazy("That teammate is already on duty."),
    "invalid_time_off_dates": gettext_lazy("Choose a start date and an end date on or after it."),
    "not_teammate": gettext_lazy("That person isn't on this team."),
    "time_off_overlap": gettext_lazy("That overlaps with existing Time off for this teammate."),
    "invalid_time_off_cover": gettext_lazy("Choose an active teammate to cover each folder."),
    "cover_cannot_see": gettext_lazy("A cover must be someone who sees the folder."),
    "cover_also_off": gettext_lazy("That teammate is also on Time off during those dates."),
    "invalid_handoff_note": gettext_lazy("Write a handoff note of up to 2,000 characters."),
    "escalation_personal_folder": gettext_lazy(
        "Escalation isn't available on personal folders because reading is private."
    ),
    # views.py: Step 19 Alerts and delivery (quiet_hours.py, keyword_alerts.py, channel_providers.py).
    "invalid_quiet_hours": gettext_lazy("Choose valid start and end times that differ."),
    "invalid_keyword_alert": gettext_lazy("Check the keyword alert settings and try again."),
    "invalid_regex": gettext_lazy("That regular expression isn't valid."),
    "too_many_keyword_alerts": gettext_lazy(
        "A team can have up to 50 keyword alerts. Remove one to add another."
    ),
    "invalid_channel_kind": gettext_lazy("That channel type isn't supported."),
    "invalid_credentials": gettext_lazy("Check the credentials and try again."),
    "replay_unsupported": gettext_lazy("Replay isn't available for this channel type."),
    # views.py: Step 20 Digests and reports (branding.py, digests.py, team_briefing.py, reports.py, publishing.py).
    "invalid_logo": gettext_lazy(
        "Upload a PNG, JPEG, WebP, or GIF image under 512 KB, or enter an https image URL."
    ),
    "invalid_branding": gettext_lazy("Choose a valid hex color such as #3B6B46."),
    "enterprise_only": gettext_lazy("White label branding is available on Premium Team Enterprise."),
    "invalid_digest": gettext_lazy("Check the digest name, layout, and schedule settings and try again."),
    "too_many_digests": gettext_lazy("A team can have up to 25 digests. Remove one to add another."),
    "too_many_recipients": gettext_lazy("A digest can have up to 200 recipients."),
    "invalid_briefing_settings": gettext_lazy(
        "Choose a valid hour (0-23) and time zone for the team briefing."
    ),
    "invalid_publish": gettext_lazy("Check the folder publishing settings and try again."),
    # views.py: Step 21 Sources (library.py, newsletters.py, page_watchers.py, imports.py, starter_folders.py, media_sources.py).
    "invalid_source_url": gettext_lazy(
        "Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL."
    ),
    "unsafe_source_url": gettext_lazy("NewsBlur can't connect to private or internal addresses."),
    "library_full": gettext_lazy(
        "A team library can hold up to 500 submitted sites. Remove one to add another."
    ),
    "too_many_suggestions": gettext_lazy("There are too many pending site suggestions. Resolve a few first."),
    "invalid_suggestion_action": gettext_lazy("Choose approve or dismiss for this suggestion."),
    "invalid_watcher": gettext_lazy("Check the page watcher name, URL, and check interval and try again."),
    "invalid_selector": gettext_lazy("That CSS selector isn't valid."),
    "too_many_watchers": gettext_lazy("A team can have up to 50 page watchers. Remove one to add another."),
    "invalid_google_alerts": gettext_lazy(
        "Paste one or more Google Alerts RSS URLs or a Google Alerts OPML export."
    ),
    "invalid_opml": gettext_lazy("That file doesn't look like a valid OPML document."),
    "invalid_transcript": gettext_lazy("Provide a story with audio/video or transcript text to save."),
    "not_by_id": gettext_lazy("This site can't be added by its id. Add it by its address."),
    "transcription_limit": gettext_lazy(
        "This team has reached its daily transcription limit. Try again tomorrow."
    ),
    # views.py: Step 22 Search and AI (prompt_filters.py, folder_ask.py, search_trackers.py, usage_breakdown.py, ai_keys.py).
    "invalid_prompt_filter": gettext_lazy(
        "Write an AI prompt filter of up to 500 characters and choose Focus or Hide."
    ),
    "too_many_prompt_filters": gettext_lazy(
        "A team folder can have up to 25 AI prompt filters. Remove one first."
    ),
    "invalid_question": gettext_lazy("Ask a question of up to 1,000 characters."),
    "invalid_language": gettext_lazy("Choose one of the supported languages for translation."),
    "invalid_saved_search": gettext_lazy("Give the saved search both a name and a search query."),
    "too_many_saved_searches": gettext_lazy("A team can keep up to 100 saved searches. Remove one first."),
    "invalid_entity_tracker": gettext_lazy("Enter a company, person, or topic name to track."),
    "too_many_entity_trackers": gettext_lazy(
        "A team can track up to 100 companies, people, or topics. Remove one first."
    ),
    "invalid_ai_key": gettext_lazy("Choose a supported provider and enter a valid API key."),
    "ai_keys_unavailable": gettext_lazy("Custom AI keys aren't available on this server right now."),
    "ai_quota_exceeded": gettext_lazy(
        "Your team has reached its Ask AI limit for now. Add a Bring Your Own AI Key or try again after it resets."
    ),
    # views.py: Step 23 Admin & security (groups_workspaces.py, auth_security.py, compliance.py).
    "invalid_group": gettext_lazy("Give the group a name of up to 80 characters."),
    "duplicate_group_name": gettext_lazy("Your team already has a group with that name."),
    "too_many_groups": gettext_lazy("A team can have up to 100 groups. Remove one first."),
    "invalid_workspace": gettext_lazy("Give the client workspace a name of up to 120 characters."),
    "duplicate_workspace_name": gettext_lazy("Your team already has a workspace with that name."),
    "too_many_workspaces": gettext_lazy("A team can have up to 100 workspaces. Remove one first."),
    "invalid_social_oidc": gettext_lazy("Choose Google Workspace or Microsoft Entra ID with a valid domain."),
    "two_factor_unavailable": gettext_lazy(
        "Two-factor authentication isn't available on this server right now."
    ),
    "two_factor_already_enabled": gettext_lazy(
        "Two-factor authentication is already turned on for this account. Disable it first to reset."
    ),
    "two_factor_not_started": gettext_lazy("Start two-factor setup first to get your authenticator secret."),
    "invalid_two_factor_code": gettext_lazy("That 6-digit authenticator code or recovery code isn't valid."),
    "two_factor_rate_limited": gettext_lazy("Too many failed two-factor attempts. Try again in 15 minutes."),
    "owner_only": gettext_lazy("Only the team owner can change this billing setting."),
    "ip_not_allowed": gettext_lazy(
        "Requests from this IP address aren't permitted by the team's IP allowlist."
    ),
    "csrf_failed": gettext_lazy("Cross-site request verification failed."),
    "invalid_siem_stream": gettext_lazy(
        "Enter a public https:// SIEM endpoint URL and choose JSON or CEF format."
    ),
    "invalid_ip_allowlist": gettext_lazy(
        "Enter valid IPv4 or IPv6 addresses or CIDR ranges (e.g. 203.0.113.0/24)."
    ),
    "invalid_retention_days": gettext_lazy(
        "Choose between 30 and 3,650 days, or leave blank to keep forever."
    ),
    # views.py: Step 24 More billing (billing_invoices.py).
    "invalid_billing_profile": gettext_lazy("Check the billing method and payment terms and try again."),
    "invalid_tax_id": gettext_lazy("Choose a valid Tax ID type and enter a valid tax registration number."),
    "duplicate_tax_id": gettext_lazy("Your team already has that Tax ID saved."),
    "too_many_tax_ids": gettext_lazy("A team can store up to 10 Tax IDs. Remove one first."),
    "missing_company_name": gettext_lazy("Enter a legal company or organization name for the invoice."),
    "invalid_purchase_order": gettext_lazy("Check the seat count, billing term, and payment terms."),
    "too_many_purchase_orders": gettext_lazy("Too many purchase orders exist on this team."),
    "purchase_order_paid": gettext_lazy("Paid purchase order invoices can't be voided."),
    # views.py: Step 25 Integrations (api_keys.py, connectors.py, calendar_feed.py, channel_providers.py).
    "invalid_api_key": gettext_lazy("Enter a name for the Team API key (or check that your key is valid)."),
    "missing_api_key": gettext_lazy("Provide a valid Team API key in Authorization: Bearer nb_team_..."),
    "insufficient_scope": gettext_lazy("That Team API key doesn't have permission for this action."),
    "too_many_api_keys": gettext_lazy("A team can have up to 50 active API keys. Revoke one first."),
    "folder_not_in_scope": gettext_lazy("That folder isn't within this Team API key's allowed folders."),
    "story_not_found": gettext_lazy("That story wasn't found in your team's folders."),
    "invalid_triage_action": gettext_lazy(
        "Choose a valid triage action (status, must_read, claim, release, comment)."
    ),
    "invalid_connector": gettext_lazy("Check the integration provider, name, and required credentials."),
    "too_many_connectors": gettext_lazy("A team can have up to 40 outbound connectors. Remove one first."),
    "connector_push_failed": gettext_lazy(
        "The destination service rejected that story push. Check the connector error."
    ),
    "invalid_automation_hook": gettext_lazy("Enter a public https:// webhook URL, platform, and event type."),
    "too_many_hooks": gettext_lazy("A team can have up to 50 automation hooks. Remove one first."),
}


def _failure(reason, **extra):
    response = {"code": -1, "reason": reason, "message": str(FAILURE_MESSAGES[reason])}
    response.update(extra)
    return response


def _team_full(team, user):
    """views.py: an email invite past the team's maximum size (Team.invite_by_email), with how many more people it has
    room for counting the invites still waiting, and who can raise it: the inviter when they own the team."""
    team = Team.objects.get(pk=team.pk)
    places_left = team.places_left()
    if places_left:
        room = ngettext(
            "This team has room for %(count)s more person, counting the invites still waiting.",
            "This team has room for %(count)s more people, counting the invites still waiting.",
            places_left,
        ) % {"count": places_left}
    else:
        room = gettext("This team is at its maximum size, counting the invites still waiting.")
    if team.owner_id == user.pk:
        who_raises = gettext("You can raise the team's maximum size.")
    else:
        who_raises = gettext("The team's owner can raise its maximum size.")
    return _failure("team_full", message="%s %s" % (room, who_raises), places_left=places_left)


def _join_refused(team_invite, reason):
    """views.py: why someone couldn't join, naming the team's owner when it is at its maximum size, as the owner is the
    one who can raise it."""
    if reason != "seat_limit":
        return _failure(reason)
    owner = Team.objects.filter(pk=team_invite.team_id).values_list("owner__username", flat=True).first()
    if not owner:
        return _failure(reason)
    message = gettext("This team is at its maximum size. Ask %(owner)s, its owner, to raise it.") % {
        "owner": owner
    }
    return _failure(reason, message=message)


def _membership(user, team_id):
    return (
        TeamMember.objects.select_related("team")
        .filter(team_id=team_id, user=user, status=TeamMember.STATUS_ACTIVE)
        .first()
    )


def _team_response(user, team_id):
    membership = _membership(user, team_id)
    return {"code": 1, "team": membership.team.canonical(membership)}


def _clean_name(name):
    # views.py: one line only, since the name goes into email subjects.
    name = name.strip()
    if not name or len(name) > Team.NAME_MAX_LENGTH or len(name.splitlines()) > 1:
        return None
    return name


def _emails_from(post):
    """A list of addresses, or one string of them separated by commas, spaces or new lines, without
    repeats."""
    values = post.getlist("emails") or post.getlist("emails[]")
    emails = []
    for value in values:
        for email in re.split(r"[\s,;]+", value):
            email = email.strip().lower()
            if email and email not in emails:
                emails.append(email)
    return emails


def _is_valid_email(email):
    try:
        validate_email(email)
    except ValidationError:
        return False
    return True


@ajax_login_required
@json.json_view
def load_team(request):
    user = get_user(request)
    membership = TeamMember.active_membership(user)
    return {"code": 1, "team": membership.team.canonical(membership) if membership else None}


@required_params("name")
@ajax_login_required
@json.json_view
def create_team(request):
    # views.py: staff only until teams can be bought. A team started here is a comp (apps/team/billing.py).
    user = get_user(request)
    if not user.is_staff:
        return _failure("not_allowed")
    name = _clean_name(request.POST["name"])
    if not name:
        return _failure("invalid_name")
    plan = request.POST.get("plan", Team.PLAN_TEAM)
    if plan not in dict(Team.PLAN_CHOICES):
        return _failure("invalid_plan")

    team, reason = start_comp_team(user, name, plan)
    if reason:
        return _failure(reason)
    return _team_response(user, team.pk)


@required_params("name", team_id=int)
@ajax_login_required
@json.json_view
def rename_team(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    name = _clean_name(request.POST["name"])
    if not name:
        return _failure("invalid_name")

    membership.team.rename(user, name)
    return _team_response(user, membership.team_id)


@required_params("allowed", team_id=int)
@ajax_login_required
@json.json_view
def members_edit_folders(request):
    """views.py: the owner or a manager lets the team's members change its folders as they do, with allowed "true", or
    stops them with "false" (Team.set_members_edit_folders), answered with the team as it is after, which carries the
    setting. A member is refused before what they sent is read."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.is_manager:
        return _failure("not_allowed")

    reason = membership.team.set_members_edit_folders(membership, is_true(request.POST["allowed"]))
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params("seat_limit", team_id=int)
@ajax_login_required
@json.json_view
def seat_limit(request):
    """views.py: any active teammate sets the team's maximum size, the most people who may hold a seat on it, owner
    included, up with no ceiling or down to the seats held (Team.set_seat_limit), answered with the team as it is
    after."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")

    reason = membership.team.set_seat_limit(user, request.POST["seat_limit"], as_owner=True)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def invite(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    role = request.POST.get("role", TeamMember.ROLE_MEMBER)
    if role != TeamMember.ROLE_MEMBER:
        return _failure("invalid_role")
    emails = _emails_from(request.POST)
    invalid_emails = [email for email in emails if not _is_valid_email(email)]
    if not emails or invalid_emails:
        return _failure("invalid_email", invalid_emails=invalid_emails)

    folder_ids = [v for v in request.POST.getlist("folder_ids") + request.POST.getlist("folder_ids[]") if v]
    group_ids = [v for v in request.POST.getlist("group_ids") + request.POST.getlist("group_ids[]") if v]
    reason = membership.team.invite_by_email(
        user, emails, role, folder_ids=folder_ids or None, group_ids=group_ids or None
    )
    if reason == "team_full":
        return _team_full(membership.team, user)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int, invite_id=int)
@ajax_login_required
@json.json_view
def revoke_invite(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.is_manager:
        return _failure("not_allowed")
    pending_invite = membership.team.pending_invites().filter(pk=request.POST["invite_id"]).first()
    if not pending_invite:
        return _failure("not_found")

    pending_invite.revoke(user)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def create_join_link(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.is_manager:
        return _failure("not_allowed")

    reason = membership.team.create_join_link(user)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def revoke_join_link(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.is_manager:
        return _failure("not_allowed")

    membership.team.revoke_join_link(user)
    return _team_response(user, membership.team_id)


@required_params("token", method="GET")
@json.json_view
def invite_preview(request):
    # views.py: open to anyone holding the token, so the join screen can show it before signup or login.
    team_invite = (
        TeamInvite.objects.select_related("team", "created_by").filter(token=request.GET["token"]).first()
    )
    if not team_invite:
        return _failure("invite_not_found")
    reason = team_invite.refusal_reason()
    if reason:
        return _failure(reason)
    preview = team_invite.preview()
    # views.py: request.user, not get_user, which stands the homepage account in for a logged out visitor.
    if request.user.is_authenticated:
        preview["own_plan"] = own_plan_on_join(request.user)
        preview["sent_to_other_email"] = team_invite.sent_to_other_email(request.user)
        preview["relation"] = team_invite.relation_of(request.user)
    return {"code": 1, "invite": preview}


def join(request, token):
    """views.py: where an invite's link leads (TeamInvite.join_url). The apps open this path themselves, and the web
    sends every visitor, signed in or not, on to its join screen with the token, which asks invite_preview what the
    token is. A token that doesn't exist is sent on the same way."""
    query = urlencode({"next": "team_join", "team_invite": token})
    return HttpResponseRedirect("%s?%s" % (reverse("index"), query))


@required_params("token")
@ajax_login_required
@json.json_view
def accept_invite(request):
    user = get_user(request)
    team_invite = TeamInvite.objects.filter(token=request.POST["token"]).first()
    if not team_invite:
        return _failure("invite_not_found")

    # views.py: read before joining, since the join settles the person's own plan once it commits.
    own_plan = own_plan_on_join(user)
    # views.py: the session this is accepted in, a browser's or an app's, stays signed in on a team that requires
    # single sign-on, where the joiner's others end once the join commits (Team.add_seat).
    reason = team_invite.accept(user, session_key=request.session.session_key)
    if reason:
        return _join_refused(team_invite, reason)
    response = _team_response(user, team_invite.team_id)
    response["own_plan"] = own_plan
    # views.py: on a team that requires single sign-on the joiner is covered from now on (apps/team/sso_require.py):
    # this session stays, and the answer says how they sign in next time. None otherwise.
    response["sso_message"] = sso_require.joined_message(team_invite.team, user)
    return response


@required_params("role", team_id=int, user_id=int)
@ajax_login_required
@json.json_view
def change_role(request):
    """views.py: legacy role-change endpoint; teams are flat (Owner + Member only)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    member = _membership(request.POST["user_id"], membership.team_id)
    if not member:
        return _failure("not_found")
    return _failure("not_allowed")


@required_params(team_id=int, user_id=int)
@ajax_login_required
@json.json_view
def remove_member(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.is_manager:
        return _failure("not_allowed")
    member = _membership(request.POST["user_id"], membership.team_id)
    if not member:
        return _failure("not_found")
    if not membership.can_remove(member):
        return _failure("not_allowed")

    reason = membership.team.remove_member(membership, member)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def leave_team(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")

    reason = membership.leave()
    if reason:
        return _failure(reason)
    return {"code": 1}


@required_params(team_id=int, user_id=int)
@ajax_login_required
@json.json_view
def transfer_ownership(request):
    """views.py: the owner asks a teammate to take the team over (Team.request_transfer)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if membership.role != TeamMember.ROLE_OWNER:
        return _failure("not_allowed")
    member = _membership(request.POST["user_id"], membership.team_id)
    if not member:
        return _failure("not_found")

    reason = membership.team.request_transfer(membership, member)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def cancel_transfer(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")

    reason = membership.team.cancel_transfer(user)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def decline_transfer(request):
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")

    reason = membership.team.decline_transfer(user)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def accept_transfer(request):
    """views.py: the teammate asked takes over a comped team, which has nothing to pay. A team that is paid for is
    taken over by buying its plan (apps/team/billing.py record_team_payment)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")

    reason = accept_comped_transfer(user, membership.team_id)
    if reason:
        return _failure(reason)
    return _team_response(user, membership.team_id)


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def activity(request):
    user = get_user(request)
    membership = _membership(user, request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1

    offset = (page - 1) * TeamActivity.PAGE_SIZE
    listed = TeamActivity.objects.filter(team_id=membership.team_id)
    if not membership.is_manager:
        # views.py: a member lists only the team's bulk marks of sites they see, which anyone on the team can undo
        # (apps/team/reads.py), each counting only those sites, and the changes to the notification rules of the
        # folders they get and the sites they see now (decision 39), picked in the query so a page stays whole.
        seen_changes = bulk_changes_seen_by(membership)
        folder_ids, feed_ids = places_seen_by(membership)
        listed = listed.filter(
            Q(action__in=BULK_ACTIONS, details__undo_id__in=list(seen_changes))
            | Q(action__in=RULE_ACTIONS, details__folder_id__in=sorted(folder_ids))
            | Q(action__in=RULE_ACTIONS, details__feed_id__in=sorted(feed_ids))
            | Q(action__in=MUST_READ_ACTIONS, details__feed_id__in=sorted(feed_ids))
            | Q(action__in=SCHEDULE_FOLDER_ACTIONS, details__folder_id__in=sorted(folder_ids))
            | Q(action__in=TIME_OFF_ACTIONS)
        )
    activities = list(
        listed.select_related("actor").order_by("-created_date", "-pk")[
            offset : offset + TeamActivity.PAGE_SIZE + 1
        ]
    )
    entries = [entry.canonical() for entry in activities[: TeamActivity.PAGE_SIZE]]
    if not membership.is_manager:
        entries = [
            (
                as_seen_by_member(entry, seen_changes[entry["details"]["undo_id"]])
                if entry["action"] in BULK_ACTIONS
                else entry
            )
            for entry in entries
        ]
    # views.py: a bulk read or unread of team sites (apps/team/reads.py) can be undone from here while its undo
    # record lasts, read for the whole page in one query.
    undo_ids = {
        entry["details"]["undo_id"]
        for entry in entries
        if entry["action"] in UNDOABLE_ACTIONS and entry["details"].get("undo_id")
    }
    if undo_ids:
        undoable = set(
            TeamReadUndo.objects.filter(
                pk__in=undo_ids, undone_date__isnull=True, expire_date__gt=datetime.datetime.now()
            ).values_list("pk", flat=True)
        )
        for entry in entries:
            if entry["action"] in UNDOABLE_ACTIONS:
                entry["undoable"] = entry["details"].get("undo_id") in undoable
    if membership.is_manager:
        _reorganization_entries(entries, membership.team)
    return {
        "code": 1,
        "activities": entries,
        "has_more": len(activities) > TeamActivity.PAGE_SIZE,
    }


def _reorganization_entries(entries, team):
    """views.py: what the owner and managers are shown of the page's Reorganize with AI entries (apps/team/reorganize.py
    ACTION and UNDO_ACTION), which nobody else lists.

    Each apply's entry gets "undoable", whether an undo of it would go through now, and "undo_until", when its record
    runs out while it is undoable, else None, from the one reorganization an undo would take (standing_undo), read in
    one query for the whole page and without the record's before or changes. made_by in an apply's details and
    applied_by in an undo's, kept as user ids, are named {user_id, username} in one query for the page, or None for an
    account deleted since. A page without either entry costs nothing."""
    applies = [entry for entry in entries if entry["action"] == REORGANIZED]
    undos = [entry for entry in entries if entry["action"] == REORGANIZATION_UNDONE]
    if not applies and not undos:
        return
    standing = standing_undo(team) if applies else None
    for entry in applies:
        undoable = standing is not None and entry["details"].get("reorganization_id") == standing.pk
        entry["undoable"] = undoable
        entry["undo_until"] = standing.expire_date if undoable else None
    people = {entry["details"].get("made_by") for entry in applies}
    people |= {entry["details"].get("applied_by") for entry in undos}
    people.discard(None)
    names = dict(User.objects.filter(pk__in=people).values_list("pk", "username")) if people else {}

    def named(user_id):
        return {"user_id": user_id, "username": names[user_id]} if user_id in names else None

    for entry in applies:
        entry["details"] = dict(entry["details"], made_by=named(entry["details"].get("made_by")))
    for entry in undos:
        entry["details"] = dict(entry["details"], applied_by=named(entry["details"].get("applied_by")))


@required_params(team_id=int, undo_id=int)
@ajax_login_required
@json.json_view
def undo_mark_read(request):
    """Put back a bulk read or unread of team sites (apps/team/reads.py undo_bulk_read), for anyone holding a seat on
    the team, whoever made it, within 7 days. A site whose read date someone moved since, or that has left the team's
    folders, is left as it is."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    undo = TeamReadUndo.objects.filter(pk=request.POST["undo_id"], team_id=membership.team_id).first()
    if not undo:
        return _failure("undo_not_found")
    refusal, restored, left = undo_bulk_read(undo, membership, user)
    if refusal:
        return _failure(refusal)
    if not membership.is_manager:
        # views.py: a member isn't told of a team site in a folder they don't see.
        _, hidden = sites_seen_by(membership)
        restored = [feed_id for feed_id in restored if feed_id not in hidden]
        left = [feed_id for feed_id in left if feed_id not in hidden]
    return {"code": 1, "restored_feed_ids": restored, "unchanged_feed_ids": left}


@required_params(team_id=int, reorganization_id=int)
@ajax_login_required
@json.json_view
def undo_reorganize(request):
    """Undo a Reorganize with AI apply of the team's folders (apps/team/reorganize.py undo_team_reorganization), for
    the team's owner or any manager, whoever applied it, within 7 days, while it is the team's newest reorganization
    still standing and the team has the owner it had then. Answers {code: 1, put_back, replaced, left, left_items:
    [{kind: "folder" or "site", folder_id or feed_id, reason}], renamed: [{folder_id, title}]}, or a refusal with its
    reason and message."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    undone = undo_team_reorganization(membership, request.POST["reorganization_id"])
    if undone["code"] != UNDONE_CODE:
        return reorganization_undo_refused(undone["code"])
    return {"code": 1, **undone["outcome"]}


def reorganization_undo_refused(reason):
    """views.py: the answer to a refused undo of a reorganization of the team's folders, {"code": -1, "reason",
    "message"}, for undo_reorganize and for POST /reorganize/undo of a team's proposal (apps/reorganize/views.py
    undo_proposal), so both answer alike."""
    if reason in ("not_allowed", "team_inactive", "team_moving"):
        # views.py: the refusals of any change to the team's folders, told as the folder changes tell them.
        return folder_failure(reason)
    return _failure(reason)


# ============
# = Coverage =
# ============


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def coverage(request):
    """views.py: the team's Coverage tab (apps/team/coverage.py team_coverage), for anyone holding a seat, for the
    folders they see. An account on no team is answered after its seat lookup alone."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    response = {"code": 1}
    response.update(team_coverage(membership.team, membership))
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def coverage_stale_days(request):
    """views.py: someone who may change the team's folders (TeamMember.can_edit_folders) sets how many days Coverage
    waits before calling out a folder nobody has read (apps/team/coverage.py set_stale_days), answered with Coverage as
    it is after. Anyone else is refused before what they sent is read."""
    membership = _membership(get_user(request), request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    if not membership.can_edit_folders():
        return _failure("not_allowed")
    try:
        days = int(request.POST.get("days", ""))
    except ValueError:
        return _failure("invalid_stale_days")
    reason = set_stale_days(membership, days)
    if reason:
        return _failure(reason)
    response = {"code": 1}
    response.update(team_coverage(Team.objects.get(pk=membership.team_id), membership))
    return response


@required_params(team_id=int, folder_id=int, method="GET")
@ajax_login_required
@json.json_view
def coverage_trend(request):
    """views.py: one team folder's time to first read over its last weeks (apps/team/coverage.py coverage_trend), for
    anyone holding a seat who sees the folder. A folder they don't see is answered as one that isn't there."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    trend = folder_coverage_trend(membership.team, membership, int(request.GET["folder_id"]))
    if trend is None:
        return folder_failure("not_found")
    response = {"code": 1}
    response.update(trend)
    return response


# ======================
# = Team notifications =
# ======================

# views.py: the team dialog's Notifications tab (apps/team/notify_edits.py). Anyone holding a seat reads the rules of
# the folders they get and the sites in them, and makes, changes and removes those rules, a required one too; each
# makes their own choice on an optional rule that reaches them; the owner alone sets the limits. A rule change and a
# change of the limits answer with the tab as it is after, and a rule or choice change also with the asker's
# notifications_by_feed (apps/team/notify_feedlist.py), which a rule reaching them changes.


def _notifications_response(user, membership, with_feeds=True, **extra):
    response = {"code": 1}
    response.update(notifications_listing(Team.objects.get(pk=membership.team_id), membership))
    if with_feeds:
        # views.py: the seat kept for this request holds the team row from before the change, whose rule map is gone.
        forget_seat(user)
        response["notifications_by_feed"] = feed_notifications(user)
    response.update(extra)
    return response


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def notifications(request):
    """views.py: the Notifications tab for anyone holding a seat (notify_edits.notifications_listing). An account on
    no team is answered after its seat lookup alone."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    response = {"code": 1}
    response.update(notifications_listing(membership.team, membership))
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def notification_rule(request):
    """views.py: make or change the rule of the team folder folder_id or of the team site feed_id, one of the two
    (notify_edits.save_rule). A field the request leaves out keeps what the rule had, or its default on a new rule.
    """
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.POST.get("folder_id"))
    feed_id = _folder_id(request.POST.get("feed_id"))
    if (folder_id is None) == (feed_id is None):
        return _failure("invalid_rule")
    if not folder_id and not feed_id:
        return _failure("not_found")
    sent, reason = parse_rule(request.POST)
    if reason:
        return _failure(reason)
    rule_id, reason = save_rule(membership, folder_id, feed_id, sent)
    if reason:
        return _failure(reason)
    return _notifications_response(user, membership, rule_id=rule_id)


@required_params(team_id=int, rule_id=int)
@ajax_login_required
@json.json_view
def notification_rule_delete(request):
    """views.py: remove a rule whose place the asker gets, a required one too (notify_edits.delete_rule)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    reason = delete_rule(membership, int(request.POST["rule_id"]))
    if reason:
        return _failure(reason)
    return _notifications_response(user, membership)


@required_params(team_id=int, rule_id=int)
@ajax_login_required
@json.json_view
def notification_choice(request):
    """views.py: the asker's own choice on an optional rule that reaches them: any of off, phone_off, browser_off and
    email_off, each true or false, one left out keeping what it was (notify_edits.set_choice). Answers the choice as
    it is after, null once nothing is off, and the asker's notifications_by_feed. Nobody else's feed list changes.
    """
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    sent = {field: is_true(request.POST[field]) for field in CHOICE_FIELDS if field in request.POST}
    rule_id = int(request.POST["rule_id"])
    choice, reason = set_choice(membership, rule_id, sent)
    if reason:
        return _failure(reason)
    forget_seat(user)
    return {
        "code": 1,
        "rule_id": rule_id,
        "choice": choice,
        "notifications_by_feed": feed_notifications(user),
    }


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def notification_limits(request):
    """views.py: any active teammate sets any of the team's notification limits, each a whole number from its least to
    its most or empty for NewsBlur's default (notify_edits.set_limits), answered with the tab as it is after.
    """
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    values, refusal = parse_limits(request.POST)
    if refusal:
        reason, column, limit = refusal
        message = str(FAILURE_MESSAGES[reason]) % {"least": limit.least, "most": limit.most}
        return _failure(reason, message=message, limit=column, least=limit.least, most=limit.most)
    reason = set_limits(membership, values)
    if reason:
        return _failure(reason)
    return _notifications_response(user, membership, with_feeds=False)


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def notification_estimate(request):
    """views.py: the rule editor's volume estimate (notify_estimate.rule_estimate): about how many notifications a day
    a rule on the team folder folder_id or the team site feed_id, one of the two, would send each teammate it reaches,
    with the trigger and frequency the editor has now, saved or not, and which sites drive that number. The place is
    checked as a rule save checks it, and refused as a rule save refuses it."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.GET.get("folder_id"))
    feed_id = _folder_id(request.GET.get("feed_id"))
    if (folder_id is None) == (feed_id is None):
        return _failure("invalid_rule")
    if not folder_id and not feed_id:
        return _failure("not_found")
    sent, reason = parse_rule(request.GET)
    if reason or "trigger" not in sent:
        return _failure("invalid_rule")
    estimate, reason = rule_estimate(
        membership,
        folder_id,
        feed_id,
        sent["trigger"],
        sent.get("frequency", TeamNotificationRule.FREQUENCY_IMMEDIATELY),
        audience=sent.get("audience"),
    )
    if reason:
        return _failure(reason)
    response = {"code": 1}
    response.update(estimate)
    return response


def _notifications_paused(team):
    return team.status != Team.STATUS_ACTIVE or not team.owner_id


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def notification_checkup(request):
    """views.py: for anyone holding a seat on an active team, who the team's notifications reach and why not
    (notify_checkup.team_checkup): every teammate's row, or with own=1 the asker's alone. An account on no team is
    answered after its seat lookup alone."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    if _notifications_paused(membership.team):
        return _failure("notifications_paused")
    response = {"code": 1}
    response.update(team_checkup(membership.team, membership, own=is_true(request.GET.get("own"))))
    return response


@ajax_login_required
def notification_test(request):
    """views.py: POST sends a test notification to teammates, GET reads what came of one."""
    if request.method == "POST":
        return _send_notification_test(request)
    return _notification_test_results(request)


@required_params(team_id=int)
@json.json_view
def _send_notification_test(request):
    """views.py: anyone holding a seat on an active team sends a test notification to the teammates user_ids or, with
    everyone=1, to everyone on the team (notify_test_send.send_team_test). Answers {code: 1, test_id, everyone, sent,
    skipped}, a refusal, with retry_date when it ends at a time, and 403 to another site's page
    (apps/notifications/origins.py), as a person's own test does."""
    if not from_this_site(request):
        return HttpResponseForbidden()
    membership = _membership(get_user(request), request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    everyone, user_ids, reason = parse_recipients(request.POST)
    if reason:
        return _failure(reason)
    answer, refusal = send_team_test(membership, everyone, user_ids)
    if refusal:
        reason, extra = refusal
        return _failure(reason, **extra)
    response = {"code": 1}
    response.update(answer)
    return response


@required_params(team_id=int, test_id=int, method="GET")
@json.json_view
def _notification_test_results(request):
    """views.py: a test notification sent through the team, for its sender, the owner and managers
    (notify_test_send.team_test_results). Anyone else is answered as for a test that does not exist."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    results = team_test_results(membership, int(request.GET["test_id"]))
    if not results:
        return _failure("test_not_found")
    return {"code": 1, "test": results}


# =================
# = Team channels =
# =================

# views.py: the places outside NewsBlur the team's rules post stories to (apps/team/channel_edits.py), for anyone
# holding a seat, whatever their role. Every change answers with the list as it is after it. The refusals come in the
# order the checks run: not_found (no seat on the team), channels_unavailable (no TEAM_CHANNEL_KEYS), then what was sent
# (invalid_channel_name, invalid_address, address_newsblur, address_not_public), then under the team row lock not_found
# (the seat ended meanwhile), notifications_inactive (the plan has ended; removing is still allowed),
# channel_not_found, invalid_kind and too_many_channels.


def _channel_membership(request, params):
    """(seat, None) of a request about the team team_id, or (None, the refusal): not_found, then
    channels_unavailable."""
    membership = _membership(get_user(request), params["team_id"])
    if not membership:
        return None, _failure("not_found")
    if not channel_secrets.available():
        return None, _failure("channels_unavailable")
    return membership, None


def _channels_response(membership, **extra):
    response = {"code": 1}
    # views.py: whether the team has a Slack workspace rides on the team's own query, so the list of a team that
    # never connected Slack makes no query more (apps/team/channel_edits.py channels_listing).
    team = Team.objects.annotate(
        has_slack=Exists(TeamSlackWorkspace.objects.filter(team_id=OuterRef("pk")))
    ).get(pk=membership.team_id)
    response.update(channels_listing(team, membership))
    response.update(extra)
    return response


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def channels(request):
    """views.py: the team's channels (channel_edits.channels_listing). An account on no team is answered after its
    seat lookup alone."""
    membership, refusal = _channel_membership(request, request.GET)
    if refusal:
        return refusal
    return _channels_response(membership)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def channel_webhook(request):
    """views.py: connect a webhook, name and address. The answer carries its signing secret, which no later answer
    does, as secret, and its channel_id."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    name = clean_channel_name(request.POST.get("name"))
    if not name:
        return _failure("invalid_channel_name")
    address, hint, reason = check_webhook_address(request.POST.get("address"))
    if reason:
        return _failure(reason)
    channel_id, secret, reason = connect_webhook(membership, name, address, hint)
    if reason:
        return _failure(reason)
    return _channels_response(membership, channel_id=channel_id, secret=secret)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_rename(request):
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    name = clean_channel_name(request.POST.get("name"))
    if not name:
        return _failure("invalid_channel_name")
    reason = rename_channel(membership, int(request.POST["channel_id"]), name)
    if reason:
        return _failure(reason)
    return _channels_response(membership)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_reconnect(request):
    """views.py: a new address for a webhook, checked as connecting checks it. The webhook is active again."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    address, hint, reason = check_webhook_address(request.POST.get("address"))
    if reason:
        return _failure(reason)
    reason = reconnect_webhook(membership, int(request.POST["channel_id"]), address, hint)
    if reason:
        return _failure(reason)
    return _channels_response(membership)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_roll_secret(request):
    """views.py: a new signing secret for a webhook, answered as secret this once."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    secret, reason = roll_webhook_secret(membership, int(request.POST["channel_id"]))
    if reason:
        return _failure(reason)
    return _channels_response(membership, secret=secret)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_try_again(request):
    """views.py: a paused channel is active again; an active one is left as it is."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    reason = try_channel_again(membership, int(request.POST["channel_id"]))
    if reason:
        return _failure(reason)
    return _channels_response(membership)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_remove(request):
    """views.py: remove a channel, with what that does to the rules posting there (channel_edits.remove_channel)."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    reason = remove_channel(membership, int(request.POST["channel_id"]))
    if reason:
        return _failure(reason)
    return _channels_response(membership)


@required_params(team_id=int, channel_id=int)
@ajax_login_required
@json.json_view
def channel_test(request):
    """views.py: a test post to a channel, at most one a minute for each channel, queued after the request
    (channel_posts.send_channel_test). Its outcome shows in the list's last_post once it lands. A refusal for a test
    too soon carries retry_date."""
    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    reason, extra = send_channel_test(membership, int(request.POST["channel_id"]))
    if reason:
        return _failure(reason, **extra)
    return _channels_response(membership)


# ==============
# = Team Slack =
# ==============

# views.py: a team's Slack workspaces and the Slack channels it picks (apps/team/slack_edits.py), for anyone holding a
# seat. While the NewsBlur Slack app's four values or TEAM_CHANNEL_KEYS are missing (apps/team/slack_api.py available),
# Slack isn't offered: the list says so (slack_available), every endpoint below refuses, and the events and interact
# addresses answer 404. The install's start and callback are pages the browser opens, so they answer by sending it on:
# to Slack, or back to the team dialog (_slack_landing).


def _slack_membership(request, params):
    """(seat, None), or (None, the refusal): not_found, channels_unavailable, then slack_unavailable."""
    membership, refusal = _channel_membership(request, params)
    if refusal:
        return None, refusal
    if not slack_api.configured():
        return None, _failure("slack_unavailable")
    return membership, None


def _slack_landing(slack, reason=None):
    """views.py: where the install sends the browser back to, the team dialog's Notifications tab with slack the
    connected workspace's id, cancelled, or failed with a reason word the web words."""
    query = {"next": "team", "team_tab": "notifications", "slack": slack}
    if reason:
        query["reason"] = reason
    return HttpResponseRedirect("%s?%s" % (reverse("index"), urlencode(query)))


def channel_slack_start(request):
    """views.py: "Add to Slack" for the team team_id, which sends the browser to Slack's own screen, or back with
    slack=failed and not_found, slack_unavailable or notifications_inactive."""
    if not request.user.is_authenticated:
        return _slack_landing("failed", "not_found")
    try:
        team_id = int(request.GET.get("team_id") or "")
    except ValueError:
        return _slack_landing("failed", "not_found")
    membership = _membership(request.user, team_id)
    if not membership:
        return _slack_landing("failed", "not_found")
    if not slack_api.available():
        return _slack_landing("failed", "slack_unavailable")
    address, reason = start_install(request.session, membership)
    if reason:
        return _slack_landing("failed", reason)
    return HttpResponseRedirect(address)


def channel_slack_callback(request):
    """views.py: where Slack sends the browser back (slack_edits.finish_install), or an app's browser sheet back
    (_slack_app_landing), told apart by the state's signature alone (slack_edits.read_app_state)."""
    nonce, from_app = read_app_state(request.GET.get("state"))
    if from_app:
        return _slack_app_landing(nonce, request.GET)
    if not slack_api.available():
        return _slack_landing("failed", "slack_unavailable")
    user = request.user if request.user.is_authenticated else None
    workspace_id, reason = finish_install(user, request.session, request.GET)
    if reason == "cancelled":
        return _slack_landing("cancelled")
    if reason:
        return _slack_landing("failed", reason)
    return _slack_landing(workspace_id)


# views.py: "Add to Slack" from the iOS and Android apps, in three steps (apps/team/slack_edits.py, start_app_install
# and what follows it): the app's start answers Slack's authorize address for its browser sheet, the callback above
# sends the sheet to the app's own scheme with a handoff (_slack_app_landing), and the app's finish connects the
# workspace for whoever started it, given the secret behind the start's challenge.
SLACK_APP_LANDING_HOST = "team-slack"


def _slack_app_landing(nonce, params):
    """views.py: where an app's browser sheet goes from the callback: the scheme apps/api/social_auth.py APP_SCHEMES
    gives the platform word its install was started with, never one a request names, at SLACK_APP_LANDING_HOST with a
    handoff or a reason word, and nothing else. An install too old, gone or called back already gets a plain page.
    """
    platform, query = land_app_install(nonce, params) if nonce else (None, None)
    scheme = APP_SCHEMES.get(platform) if platform else None
    if scheme and query:
        response = AppRedirect("%s://%s?%s" % (scheme, SLACK_APP_LANDING_HOST, urlencode(query)))
    else:
        response = HttpResponse(
            gettext("This Add to Slack link is no longer good. Go back to the NewsBlur app and start again."),
            content_type="text/plain; charset=utf-8",
            status=400,
        )
    add_never_cache_headers(response)
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def channel_slack_app_start(request):
    """views.py: the start of "Add to Slack" in the app, with platform (a word of APP_SCHEMES) and challenge (the
    SHA-256 of a secret the app keeps, in base64url without padding). The answer's url is Slack's authorize address,
    for the app's browser sheet."""
    membership, refusal = _slack_membership(request, request.POST)
    if refusal:
        return refusal
    platform = request.POST.get("platform")
    if platform not in APP_SCHEMES:
        return _failure("invalid_platform")
    if not APP_CHALLENGE.match(request.POST.get("challenge") or ""):
        return _failure("invalid_challenge")
    address, reason = start_app_install(membership, platform, request.POST["challenge"])
    if reason:
        return _failure(reason)
    return {"code": 1, "url": address}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def channel_slack_app_finish(request):
    """views.py: the finish of "Add to Slack" in the app, with the handoff its scheme was given and the verifier, the
    secret itself. The answer is the list, as connecting on the web lands on it, and workspace_id."""
    membership, refusal = _slack_membership(request, request.POST)
    if refusal:
        return refusal
    workspace_id, reason = finish_app_install(
        membership, request.POST.get("handoff") or "", request.POST.get("verifier") or ""
    )
    if reason:
        return _failure(reason)
    return _channels_response(membership, workspace_id=workspace_id)


@required_params(team_id=int, workspace_id=int, method="GET")
@ajax_login_required
@json.json_view
def channel_slack_channels(request):
    """views.py: the picker, the channels Slack lists for one of the team's workspaces, read again past the minute
    they are kept with refresh."""
    membership, refusal = _slack_membership(request, request.GET)
    if refusal:
        return refusal
    listing, reason = slack_channels(
        membership, int(request.GET["workspace_id"]), refresh=is_true(request.GET.get("refresh"))
    )
    if reason:
        return _failure(reason)
    response = {"code": 1}
    response.update(listing)
    return response


@required_params(team_id=int, workspace_id=int, slack_channel_id=str)
@ajax_login_required
@json.json_view
def channel_slack_pick(request):
    """views.py: make a channel Slack lists one of the team's channels. The answer is the list and its channel_id."""
    membership, refusal = _slack_membership(request, request.POST)
    if refusal:
        return refusal
    channel_id, reason = pick_channel(
        membership, int(request.POST["workspace_id"]), request.POST["slack_channel_id"].strip()
    )
    if reason:
        return _failure(reason)
    return _channels_response(membership, channel_id=channel_id)


@required_params(team_id=int, workspace_id=int)
@ajax_login_required
@json.json_view
def channel_slack_disconnect(request):
    """views.py: disconnect a workspace and every channel of it (slack_edits.disconnect_workspace)."""
    membership, refusal = _slack_membership(request, request.POST)
    if refusal:
        return refusal
    reason = disconnect_workspace(membership, int(request.POST["workspace_id"]))
    if reason:
        return _failure(reason)
    return _channels_response(membership)


@csrf_exempt
def channel_slack_events(request):
    """views.py: Slack's Events API address. A request is verified over its raw body before anything else is read
    (slack_api.request_verified), and one that isn't answers 401 with nothing read, logged or queued. The address's
    challenge is answered; app_uninstalled and tokens_revoked for this app queue SlackWorkspaceRevoked, so Slack gets
    its 200 at once. Any other event is answered and does nothing."""
    if request.method != "POST" or not slack_api.available():
        return HttpResponseNotFound()
    body = request.body
    if not slack_api.request_verified(
        request.headers.get("X-Slack-Request-Timestamp"), request.headers.get("X-Slack-Signature"), body
    ):
        return HttpResponse(status=401)
    try:
        payload = stdlib_json.loads(body)
    except ValueError:
        return HttpResponse(status=400)
    if not isinstance(payload, dict):
        return HttpResponse(status=400)
    if payload.get("type") == "url_verification":
        challenge = payload.get("challenge")
        return HttpResponse(challenge if isinstance(challenge, str) else "", content_type="text/plain")
    event = payload.get("event") if isinstance(payload.get("event"), dict) else {}
    slack_team_id = payload.get("team_id")
    if (
        payload.get("type") != "event_callback"
        or payload.get("api_app_id") != slack_api.setting("SLACK_APP_ID")
        or not isinstance(slack_team_id, str)
    ):
        return HttpResponse(status=200)
    # views.py: apps/team/tasks.py imports most of the team's modules, so it loads when an event needs it.
    from apps.team.tasks import SlackWorkspaceRevoked

    if event.get("type") == "app_uninstalled":
        SlackWorkspaceRevoked.delay(slack_team_id=slack_team_id)
    elif event.get("type") == "tokens_revoked":
        tokens = event.get("tokens") if isinstance(event.get("tokens"), dict) else {}
        bots = [bot for bot in tokens.get("bot") or [] if isinstance(bot, str)]
        if bots:
            SlackWorkspaceRevoked.delay(slack_team_id=slack_team_id, bot_user_ids=bots)
    return HttpResponse(status=200)


@csrf_exempt
def channel_slack_interact(request):
    """views.py: Slack's interactivity endpoint (apps/team/slack_interact.py). Verifies Slack's signature, parses
    the block_actions payload, matches the Slack user's email to an active team seat, runs the action (Mark read,
    Claim, Save), updates the Slack message in place, and returns any ephemeral reply as JSON."""
    if request.method != "POST" or not slack_api.available():
        return HttpResponseNotFound()
    if not slack_api.request_verified(
        request.headers.get("X-Slack-Request-Timestamp"),
        request.headers.get("X-Slack-Signature"),
        request.body,
    ):
        return HttpResponse(status=401)
    raw_payload = request.POST.get("payload")
    if not raw_payload:
        return HttpResponse(status=200)
    try:
        payload = stdlib_json.loads(raw_payload)
    except (TypeError, ValueError):
        return HttpResponse(status=200)
    from apps.team.slack_interact import handle_interaction

    reply = handle_interaction(payload)
    if reply:
        return HttpResponse(stdlib_json.dumps(reply), content_type="application/json")
    return HttpResponse(status=200)


# ================
# = Team folders =
# ================

# views.py: the team's folders, for the team dialog's Folders tab and the folder dialog. Anyone holding a seat reads
# the folders they see in their feed list, and the owner and managers read every folder and change them. Members
# change the folders they see while the team lets them (TeamMember.can_edit_folders). Each change answers with the
# folders as they are after it, as the other team endpoints answer with the team, so the dialog redraws from that. A
# request that names no folder means the team's top level folder.


def _folders_response(membership, **extra):
    team = Team.objects.get(pk=membership.team_id)
    response = {"code": 1}
    response.update(team_folder_listing(team, membership))
    response.update(extra)
    return response


def _folder_id(value):
    """views.py: a folder id a request sent, or None when it sent none. Anything but a number names no folder, so
    the change is refused as not_found."""
    if value in (None, ""):
        return None
    return int(value) if str(value).isdigit() else 0


def _user_ids(post):
    """views.py: the teammates a request names, or None when one isn't a number."""
    values = post.getlist("user_ids") or post.getlist("user_ids[]")
    if not all(str(value).isdigit() for value in values):
        return None
    return [int(value) for value in values]


def _folder_editor_membership(request, params=None):
    """views.py: (membership, None) for someone who may change the folders of the team the request names, in params or
    else its POST (TeamMember.can_edit_folders, asked of the team read with the seat), or (None, the failure response).
    Each change reads the seat and the team again under the team row lock (apps/team/sites.py lock_folder_change);
    this answers a teammate who may not before anything is looked up for them."""
    params = request.POST if params is None else params
    membership = _membership(get_user(request), params["team_id"])
    if not membership:
        return None, _failure("not_found")
    if not membership.can_edit_folders():
        return None, folder_failure("not_allowed")
    return membership, None


def _team_folder(membership, folder_id):
    """views.py: (folder, None) for the team folder a site request names, where folder is None when it names none:
    the change reads that as the team's top level folder once it holds the team row lock and has checked the change
    may be made (apps/team/sites.py). (None, "not_found") when the team has no such folder."""
    if folder_id is None:
        return None, None
    folder = TeamFolder.objects.filter(pk=folder_id, team_id=membership.team_id).first()
    return (folder, None) if folder else (None, "not_found")


def _site_from(post, user):
    """views.py: (feed, None) for the site a request names by feed_id or by its address in url, found the way the
    reader's add_url finds one, or (None, failure reason)."""
    if post.get("feed_id"):
        feed = Feed.get_by_id(int(post["feed_id"])) if str(post["feed_id"]).isdigit() else None
        return (feed, None) if feed else (None, "site_not_found")
    url = post.get("url", "").strip()
    if not url:
        return None, "missing_site"
    if any(banned_url in url for banned_url in BANNED_URLS):
        return None, "site_banned"
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return None, "private_address"
    feed = Feed.get_feed_from_url(url, user=user)
    return (feed, None) if feed else (None, "site_not_found")


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def folders(request):
    """views.py: the team's folders as the person asking may see them (apps/team/folders.py team_folder_listing)."""
    membership = _membership(get_user(request), request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    return _folders_response(membership)


@required_params("title", team_id=int)
@ajax_login_required
@json.json_view
def create_folder(request):
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    folder, reason = create_team_folder(
        membership, _folder_id(request.POST.get("parent_id")), request.POST["title"]
    )
    if reason:
        return folder_failure(reason)
    return _folders_response(membership, folder_id=folder.pk)


@required_params("title", team_id=int, folder_id=int)
@ajax_login_required
@json.json_view
def rename_folder(request):
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    reason = rename_team_folder(membership, int(request.POST["folder_id"]), request.POST["title"])
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int, folder_id=int)
@ajax_login_required
@json.json_view
def move_folder(request):
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    reason = move_team_folder(
        membership, int(request.POST["folder_id"]), _folder_id(request.POST.get("parent_id"))
    )
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int, folder_id=int)
@ajax_login_required
@json.json_view
def delete_folder(request):
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    reason = delete_team_folder(membership, int(request.POST["folder_id"]))
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params("audience", team_id=int, folder_id=int)
@ajax_login_required
@json.json_view
def folder_audience(request):
    """views.py: audience is "everyone", or "chosen" with the teammates in user_ids."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    user_ids = _user_ids(request.POST)
    if user_ids is None:
        return folder_failure("not_teammate")
    reason = set_folder_audience(
        membership, int(request.POST["folder_id"]), request.POST["audience"], user_ids
    )
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def folder_assignees(request):
    """views.py: the teammates in user_ids become the folder's assignees. Sending none leaves it unassigned."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    user_ids = _user_ids(request.POST)
    if user_ids is None:
        return folder_failure("not_teammate")
    reason = set_folder_assignees(membership, _folder_id(request.POST.get("folder_id")), user_ids)
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params("read_mode", team_id=int)
@ajax_login_required
@json.json_view
def folder_read_mode(request):
    """views.py: read_mode is "shared", "receipts" or "personal", for folder_id or, with none, the team's top level
    folder (apps/team/folder_edits.py set_folder_read_mode)."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    reason = set_folder_read_mode(
        membership, _folder_id(request.POST.get("folder_id")), request.POST["read_mode"]
    )
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def folder_icon(request):
    """views.py: the payload a personal folder's icon takes (apps/reader/views.py save_folder_icon), or an image in
    photo, as apps/reader/views.py upload_folder_icon takes one."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    photo = request.FILES.get("photo")
    if photo:
        icon_data, error_message = _process_icon_upload(photo)
        icon = {"icon_type": "upload", "icon_data": icon_data, "icon_color": None, "icon_set": None}
    else:
        icon, error_message = _clean_icon_payload(
            request.POST.get("icon_type", "none"),
            request.POST.get("icon_data"),
            request.POST.get("icon_color"),
            request.POST.get("icon_set", "lucide"),
        )
    if error_message:
        return folder_failure("invalid_icon")
    reason = set_folder_icon(membership, _folder_id(request.POST.get("folder_id")), icon)
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def add_site(request):
    """views.py: a site, named by feed_id or by its address in url, joins a team folder for everyone who sees it
    (apps/team/sites.py add_team_site)."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    feed, reason = _site_from(request.POST, membership.user)
    if reason:
        return folder_failure(reason)
    # views.py: a site named by its id passes the checks for that (apps/reader/subscription_batch.py
    # team_site_refusals), after the reasons any site stays in its follower's own folders (add_team_site).
    if request.POST.get("feed_id") and not personal_site_reason(feed):
        team_feed_ids = set(
            TeamFeed.objects.filter(team_id=membership.team_id, feed=feed).values_list("feed_id", flat=True)
        )
        if not membership.is_manager:
            # views.py: a member counts only the team sites they see, so a site in a folder they don't see is asked
            # what any other site is, and its answer says nothing of that folder.
            team_feed_ids &= visible_team_site_ids(get_user(request))
        if team_site_refusals(membership.user, team_feed_ids, {feed.pk: feed}, BANNED_URLS):
            return folder_failure("not_by_id")
    team_folder, reason = _team_folder(membership, _folder_id(request.POST.get("folder_id")))
    if reason:
        return folder_failure(reason)
    reason = add_team_site(membership, team_folder, feed)
    if reason:
        return folder_failure(reason, team_id=membership.team_id)
    return _folders_response(membership, feed_id=feed.pk)


@required_params(team_id=int, feed_id=int)
@ajax_login_required
@json.json_view
def remove_site(request):
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    team_folder, reason = _team_folder(membership, _folder_id(request.POST.get("folder_id")))
    feed = Feed.get_by_id(int(request.POST["feed_id"]))
    if reason or not feed:
        return folder_failure("not_found")
    reason = remove_team_site(membership, team_folder, feed)
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


@required_params(team_id=int, feed_id=int)
@ajax_login_required
@json.json_view
def move_site(request):
    """views.py: a site moves from the team folder from_folder_id to to_folder_id."""
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    from_folder, from_reason = _team_folder(membership, _folder_id(request.POST.get("from_folder_id")))
    to_folder, to_reason = _team_folder(membership, _folder_id(request.POST.get("to_folder_id")))
    feed = Feed.get_by_id(int(request.POST["feed_id"]))
    if from_reason or to_reason or not feed:
        return folder_failure("not_found")
    reason = move_team_site(membership, from_folder, to_folder, feed)
    if reason:
        return folder_failure(reason)
    return _folders_response(membership)


def _move_request(params):
    """views.py: (the MoveRequest a Move to team sends, None), or (None, the failure response). folder_path is one of
    the person's own folders as a JSON list of its titles from their top level down, the way the personal folder
    endpoints take one, or feed_id one of their own sites. to_folder_id is a team folder to put it in, or title and
    parent_id a new one (apps/team/move_to_team.py MoveRequest)."""
    folder_path = None
    if params.get("folder_path"):
        try:
            folder_path = validate_folder_path(json.decode(params["folder_path"]))
        except (ValueError, TypeError, InvalidFolderPath):
            return None, folder_failure("folder_changed")
        # views.py: an empty path is the person's top level, which is no folder of theirs to move.
        if not folder_path:
            return None, folder_failure("folder_changed")
    feed_id = None
    if params.get("feed_id"):
        feed_id = int(params["feed_id"]) if str(params["feed_id"]).isdigit() else 0
    move_request = MoveRequest(
        folder_path=folder_path,
        feed_id=feed_id,
        to_folder_id=_folder_id(params.get("to_folder_id")),
        title=params.get("title") or None,
        parent_id=_folder_id(params.get("parent_id")),
    )
    return move_request, None


def move_to_team_preview(request):
    """views.py: what moving one of the person's own folders or sites to the team would do, site by site and folder
    by folder, with nothing changed (apps/team/move_to_team.py MovePlan.preview). A move that would be refused still
    shows its sites, with the refusal as its problem. The web asks with a GET, which it sends as a POST once its
    parameters run past 2,000 characters (media/js/newsblur/common/assetmodel.js make_request), as the path of a
    deeply nested folder can, so the parameters are read from whichever of the two the request is."""
    method = "POST" if request.method == "POST" else "GET"
    return required_params(team_id=int, method=method)(_move_to_team_preview)(request)


@ajax_login_required
@json.json_view
def _move_to_team_preview(request):
    params = request.POST if request.method == "POST" else request.GET
    membership, refusal = _folder_editor_membership(request, params)
    if refusal:
        return refusal
    move_request, refusal = _move_request(params)
    if refusal:
        return refusal
    return preview_move(membership, move_request)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def move_to_team(request):
    """views.py: one of the person's own folders or sites leaves their own folders for the team's
    (apps/team/move_to_team.py). It answers with the person's folders as the personal folder endpoints do, their own
    and the team's merged, which the feed list redraws from, and the team's folders as the Folders tab lists them.
    """
    membership, refusal = _folder_editor_membership(request)
    if refusal:
        return refusal
    move_request, refusal = _move_request(request.POST)
    if refusal:
        return refusal
    moved, refusal = make_move_to_team(membership, move_request)
    if refusal:
        return refusal
    team = Team.objects.get(pk=membership.team_id)
    response = {"code": 1, "folders": resolve_folders(request.user).tree}
    response["team_folder_listing"] = team_folder_listing(team, membership)
    response.update(moved)
    return response


def _staff_response(user):
    """views.py: the team this account is on for the staff User Admin dialog (Team.staff_canonical), or None, and
    whether staff can comp a team for it (apps/team/billing.py comp_refusal)."""
    membership = TeamMember.active_membership(user)
    return {
        "code": 1,
        "team": membership.team.staff_canonical(user.pk) if membership else None,
        "can_comp": comp_refusal(user) is None,
        # views.py: the account's closing by a team's single sign-on, or None for an account that isn't closed
        # (apps/team/sso_recovery.py closed_account_canonical).
        "closed_account": sso_recovery.closed_account_canonical(user),
    }


def _staff_team_action(request, action):
    """views.py: runs action(team) on the team the account user_id is on, and answers with its failure reason or the
    team as staff see it now."""
    user = User.objects.filter(pk=request.POST["user_id"]).first()
    if not user:
        return _failure("account_not_found")
    membership = TeamMember.active_membership(user)
    if not membership:
        return _failure("not_found")
    reason = action(membership.team)
    if reason:
        return _failure(reason)
    return _staff_response(user)


@staff_member_required
@required_params(user_id=int, method="GET")
@ajax_login_required
@json.json_view
def staff_team(request):
    """views.py: staff only, as the other User Admin dialog endpoints are (apps/profile/views.py refund_premium)."""
    user = User.objects.filter(pk=request.GET["user_id"]).first()
    if not user:
        return _failure("account_not_found")
    return _staff_response(user)


@staff_member_required
@required_params("seat_limit", user_id=int)
@ajax_login_required
@json.json_view
def staff_seat_limit(request):
    """views.py: staff set the team's maximum size as its owner does (seat_limit)."""
    return _staff_team_action(
        request, lambda team: team.set_seat_limit(request.user, request.POST["seat_limit"])
    )


@staff_member_required
@required_params("plan", user_id=int)
@ajax_login_required
@json.json_view
def staff_plan(request):
    plan = request.POST["plan"]
    if plan not in dict(Team.PLAN_CHOICES):
        return _failure("invalid_plan")
    return _staff_team_action(request, lambda team: team.set_comped_plan(request.user, plan))


@staff_member_required
@required_params("plan", user_id=int)
@ajax_login_required
@json.json_view
def staff_comp(request):
    """views.py: staff comp a team for the account, with no payment and no lapse date (apps/team/billing.py
    comp_team)."""
    plan = request.POST["plan"]
    if plan not in dict(Team.PLAN_CHOICES):
        return _failure("invalid_plan")
    user = User.objects.filter(pk=request.POST["user_id"]).first()
    if not user:
        return _failure("account_not_found")
    _, reason = comp_team(user, plan, request.user)
    if reason:
        return _failure(reason)
    return _staff_response(user)


@staff_member_required
@required_params(user_id=int)
@ajax_login_required
@json.json_view
def staff_end_comp(request):
    return _staff_team_action(request, lambda team: end_comp(team, request.user))


def _staff_closed_account_action(request, action):
    """views.py: runs action(user) on the closed account user_id, and answers with its refusal or the account as staff
    see it now."""
    user = User.objects.filter(pk=request.POST["user_id"]).first()
    if not user:
        return _failure("account_not_found")
    reason = action(user)
    if reason:
        return {"code": -1, "reason": reason, "message": sso_recovery.message(reason)}
    return _staff_response(User.objects.get(pk=user.pk))


@staff_member_required
@required_params("email", user_id=int)
@ajax_login_required
@json.json_view
def staff_closed_sites(request):
    """views.py: staff send a closed account's own sites and folders to the address they type, once the person has
    written in (apps/team/sso_recovery.py staff_send_closed_sites)."""
    response = _staff_closed_account_action(
        request, lambda user: sso_recovery.staff_send_closed_sites(request.user, user, request.POST["email"])
    )
    if response["code"] == 1:
        address = sso_recovery.clean_address(request.POST["email"])
        response["message"] = str(sso_recovery.STAFF_SITES_MESSAGE) % {"email": address}
    return response


@staff_member_required
@required_params(user_id=int)
@ajax_login_required
@json.json_view
def staff_open_closed_account(request):
    """views.py: staff open a closed account without a seat (apps/team/sso_recovery.py staff_open_closed_account).
    This view, that function and the route team-staff-open-closed-account come out together."""
    response = _staff_closed_account_action(
        request, lambda user: sso_recovery.staff_open_closed_account(request.user, user)
    )
    if response["code"] == 1:
        response["message"] = str(sso_recovery.STAFF_OPENED_MESSAGE)
    return response


# ==========================
# = Coverage and schedules =
# ==========================


def _parse_json_param(raw, default):
    if raw in (None, ""):
        return default, None
    if isinstance(raw, (dict, list)):
        return raw, None
    try:
        return stdlib_json.loads(raw), None
    except ValueError:
        return None, "invalid_schedule"


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def schedule_save(request):
    """views.py: create or update a folder's timetable or rotation schedule (apps/team/schedules.py save_schedule)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.POST.get("folder_id"))
    if folder_id == 0:
        return folder_failure("not_found")
    if "schedule" in request.POST:
        payload, err = _parse_json_param(request.POST.get("schedule"), {})
        if err or not isinstance(payload, dict):
            return _failure("invalid_schedule")
    else:
        payload = {"kind": request.POST.get("kind", "")}
        if request.POST.get("timezone"):
            payload["timezone"] = request.POST.get("timezone")
        if "shifts" in request.POST:
            shifts, err = _parse_json_param(request.POST.get("shifts"), [])
            if err:
                return _failure("invalid_schedule")
            payload["shifts"] = shifts
        for key in ("turn_days", "turn_minute", "turn_anchor", "per_turn"):
            if key in request.POST and request.POST.get(key) != "":
                payload[key] = request.POST.get(key)
        if "turn_order" in request.POST:
            order_raw = request.POST.get("turn_order", "").strip()
            if order_raw.startswith("["):
                order, err = _parse_json_param(order_raw, [])
                if err:
                    return _failure("invalid_schedule")
                payload["turn_order"] = order
            else:
                payload["turn_order"] = [v for v in request.POST.getlist("turn_order") if v != ""]
        elif "turn_order[]" in request.POST:
            payload["turn_order"] = [v for v in request.POST.getlist("turn_order[]") if v != ""]
    data, reason = save_schedule(membership, folder_id, payload)
    if reason:
        return (
            folder_failure(reason)
            if reason in ("not_found", "not_allowed", "managed_by_team", "team_inactive", "team_moving")
            else _failure(reason)
        )
    return {"code": 1, "schedule": data}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def schedule_delete(request):
    """views.py: remove a folder's schedule (apps/team/schedules.py delete_schedule)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.POST.get("folder_id"))
    if folder_id == 0:
        return folder_failure("not_found")
    reason = delete_schedule(membership, folder_id)
    if reason:
        return (
            folder_failure(reason)
            if reason in ("not_found", "not_allowed", "managed_by_team", "team_inactive", "team_moving")
            else _failure(reason)
        )
    return {"code": 1}


@required_params(team_id=int, folder_id=int)
@ajax_login_required
@json.json_view
def schedule_turn(request):
    """views.py: hand a folder's rotation on early ("Hand it on") as a one-off override until the next regular change."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = int(request.POST["folder_id"])
    to_user_id = None
    if request.POST.get("to_user_id"):
        try:
            to_user_id = int(request.POST["to_user_id"])
        except ValueError:
            return _failure("invalid_schedule")
    data, reason = hand_on_rotation(membership, folder_id, to_user_id=to_user_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "schedule": data}


@required_params(team_id=int, starts=str)
@ajax_login_required
@json.json_view
def time_off_save(request):
    """views.py: create or update Time off for yourself or (if can_edit_folders) any active teammate (Q9)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    target_user_id = user.pk
    if request.POST.get("user_id"):
        try:
            target_user_id = int(request.POST["user_id"])
        except ValueError:
            return _failure("not_found")
    time_off_id = None
    if request.POST.get("time_off_id"):
        try:
            time_off_id = int(request.POST["time_off_id"])
        except ValueError:
            return _failure("not_found")
    covers, err = _parse_json_param(request.POST.get("covers"), {})
    if err or not isinstance(covers, dict):
        return _failure("invalid_time_off_cover")
    data, reason = save_time_off(
        membership,
        user_id=target_user_id,
        starts_raw=request.POST.get("starts"),
        ends_raw=request.POST.get("ends"),
        covers=covers,
        time_off_id=time_off_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "time_off": data}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def time_off_end(request):
    """views.py: end active Time off early or cancel a planned Time off (apps/team/time_off.py end_time_off)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    time_off_id = None
    user_id = None
    if request.POST.get("time_off_id"):
        try:
            time_off_id = int(request.POST["time_off_id"])
        except ValueError:
            return _failure("not_found")
    if request.POST.get("user_id"):
        try:
            user_id = int(request.POST["user_id"])
        except ValueError:
            return _failure("not_found")
    reason = end_time_off(membership, time_off_id=time_off_id, user_id=user_id)
    if reason:
        return _failure(reason)
    return {"code": 1}


@required_params(team_id=int, text=str)
@ajax_login_required
@json.json_view
def handoff_add(request):
    """views.py: add a handoff note on a team folder (apps/team/handoffs.py add_handoff)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.POST.get("folder_id"))
    if folder_id == 0:
        return _failure("not_found")
    note, reason = add_handoff(membership, folder_id, request.POST.get("text"))
    if reason:
        return _failure(reason)
    return {"code": 1, "note": note}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def handoffs_list(request):
    """views.py: list handoff notes on a team folder, newest first (apps/team/handoffs.py list_handoffs)."""
    user = get_user(request)
    membership = _membership(user, request.GET["team_id"])
    if not membership:
        return _failure("not_found")
    folder_id = _folder_id(request.GET.get("folder_id"))
    if folder_id == 0:
        return _failure("not_found")
    try:
        page = max(int(request.GET.get("page", 1)), 1)
    except ValueError:
        page = 1
    data, reason = list_handoffs(membership, folder_id, page=page)
    if reason:
        return _failure(reason)
    return dict(code=1, **data)


@required_params(team_id=int, note_id=int)
@ajax_login_required
@json.json_view
def handoff_delete(request):
    """views.py: delete a handoff note (author, owner, or manager; apps/team/handoffs.py delete_handoff)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    latest, folder_id, reason = delete_handoff(membership, int(request.POST["note_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "folder_id": folder_id, "latest": latest}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def coverage_report_pref(request):
    """views.py: toggle this teammate's weekly coverage report email preference (Q11)."""
    user = get_user(request)
    membership = _membership(user, request.POST["team_id"])
    if not membership:
        return _failure("not_found")
    val = set_coverage_report_pref(membership, is_true(request.POST.get("on", "1")))
    return {"code": 1, "coverage_report": val}


def _confirm_action_page(title, prompt_text, button_label):
    """views.py: safe GET confirmation page for signed email links so mail link scanners (Safe Links,
    Mimecast) never mutate state on GET; POST performs the action (including RFC 8058 one-click POST)."""
    from django.utils.html import escape

    response = HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title></head>"
        "<body style='font-family:-apple-system,Helvetica,Arial,sans-serif;padding:40px;color:#222;'>"
        "<p>%s</p>"
        "<form method='post'><button type='submit' "
        "style='padding:10px 18px;font-size:15px;border-radius:6px;border:1px solid #366944;"
        "background:#366944;color:#fff;cursor:pointer;'>%s</button></form>"
        "</body></html>" % (escape(title), prompt_text, escape(button_label)),
        content_type="text/html; charset=utf-8",
    )
    add_never_cache_headers(response)
    return response


@csrf_exempt
def coverage_report_off(request, token):
    """views.py: RFC 8058 one-click unsubscribe from the weekly coverage report email (no login required).
    GET shows a confirmation button so mail link scanners do not turn off reports; POST unsubscribes."""
    from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
    from django.utils.html import escape

    from apps.team.coverage_report import TOKEN_MAX_AGE, TOKEN_SALT
    from apps.team.models import TeamMember

    if request.method != "POST":
        try:
            raw = TimestampSigner(salt=TOKEN_SALT).unsign(token, max_age=TOKEN_MAX_AGE)
            team_str, user_str = raw.split(":", 1)
            seat = (
                TeamMember.objects.select_related("team")
                .filter(team_id=int(team_str), user_id=int(user_str))
                .first()
            )
        except (BadSignature, SignatureExpired, ValueError, TypeError):
            seat = None
        if not seat:
            return HttpResponseNotFound(gettext("That link isn't valid or has expired."))
        prompt = gettext("Turn off the weekly coverage report email for %(team)s?") % {
            "team": escape(seat.team.name)
        }
        return _confirm_action_page("NewsBlur", prompt, gettext("Unsubscribe"))

    team_name, ok = turn_off_by_token(token)
    if not ok:
        return HttpResponseNotFound(gettext("That link isn't valid or has expired."))
    message = gettext("You won't receive the weekly coverage report for %(team)s anymore.") % {
        "team": escape(team_name)
    }
    response = HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>NewsBlur</title></head>"
        "<body style='font-family:-apple-system,Helvetica,Arial,sans-serif;padding:40px;color:#222;'>"
        "<p>%s</p></body></html>" % message,
        content_type="text/html; charset=utf-8",
    )
    add_never_cache_headers(response)
    return response


# ========================
# = Alerts and delivery  =
# ========================


@ajax_login_required
@json.json_view
def alerts_settings(request):
    """views.py: GET/POST team alert settings (duplicate story dedup, broken feed alerts + channels, active outages)."""
    from apps.team.broken_feeds import get_alert_settings, save_alert_settings

    params = request.POST if request.method == "POST" else request.GET
    try:
        team_id = int(params.get("team_id") or "")
    except ValueError:
        return _failure("not_found")
    membership = _membership(get_user(request), team_id)
    if not membership:
        return _failure("not_found")
    if request.method != "POST":
        return dict(code=1, **get_alert_settings(membership))
    dedup = is_true(request.POST["dedup_alerts"]) if "dedup_alerts" in request.POST else None
    broken = is_true(request.POST["broken_feed_alerts"]) if "broken_feed_alerts" in request.POST else None
    channel_ids = None
    if "broken_feed_channel_ids" in request.POST or "broken_feed_channel_ids[]" in request.POST:
        raw_vals = request.POST.getlist("broken_feed_channel_ids") + request.POST.getlist(
            "broken_feed_channel_ids[]"
        )
        channel_ids = [int(v) for v in raw_vals if str(v).strip().isdigit()]
    data, reason = save_alert_settings(
        membership,
        dedup_alerts=dedup,
        broken_feed_alerts=broken,
        broken_feed_channel_ids=channel_ids,
    )
    if reason:
        return _failure(reason)
    return dict(code=1, **data)


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def quiet_hours_view(request):
    """views.py: read team-wide and personal quiet hours for the signed-in teammate."""
    from apps.team.quiet_hours import get_quiet_hours_payload

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return dict(code=1, **get_quiet_hours_payload(membership))


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def quiet_hours_team(request):
    """views.py: owner/manager updates team-wide quiet hours."""
    from apps.team.quiet_hours import save_team_quiet_hours

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    data, reason = save_team_quiet_hours(
        membership,
        request.POST.get("start_minute", ""),
        request.POST.get("end_minute", ""),
        request.POST.get("timezone", "UTC"),
    )
    if reason:
        return _failure(reason)
    return dict(code=1, **data)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def quiet_hours_personal(request):
    """views.py: teammate updates their own personal quiet hours."""
    from apps.team.quiet_hours import save_member_quiet_hours

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    data, reason = save_member_quiet_hours(
        membership,
        request.POST.get("start_minute", ""),
        request.POST.get("end_minute", ""),
        request.POST.get("timezone", "UTC"),
    )
    if reason:
        return _failure(reason)
    return dict(code=1, **data)


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def keyword_alerts_view(request):
    """views.py: list team keyword and spike alerts visible to the signed-in teammate."""
    from apps.team.keyword_alerts import list_keyword_alerts

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "alerts": list_keyword_alerts(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def keyword_alert_save(request):
    """views.py: create or update a TeamKeywordAlert (keyword or spike alert)."""
    from apps.team.keyword_alerts import list_keyword_alerts, save_keyword_alert

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    alert_id = None
    if request.POST.get("alert_id"):
        try:
            alert_id = int(request.POST["alert_id"])
        except ValueError:
            return _failure("not_found")
    match_fields = [
        v for v in request.POST.getlist("match_fields") + request.POST.getlist("match_fields[]") if v
    ]
    user_ids = [v for v in request.POST.getlist("user_ids") + request.POST.getlist("user_ids[]") if v]
    channel_ids = [
        v for v in request.POST.getlist("channel_ids") + request.POST.getlist("channel_ids[]") if v
    ]
    payload = {
        "name": request.POST.get("name", ""),
        "query": request.POST.get("query", ""),
        "is_regex": is_true(request.POST.get("is_regex", "0")),
        "match_fields": match_fields or None,
        "folder_id": request.POST.get("folder_id", ""),
        "enabled": is_true(request.POST.get("enabled", "1")),
        "spike_count": request.POST.get("spike_count", ""),
        "spike_window_minutes": request.POST.get("spike_window_minutes", ""),
        "spike_cooldown_minutes": request.POST.get("spike_cooldown_minutes", "60"),
        "audience": request.POST.get("audience", "everyone"),
        "user_ids": user_ids,
        "phone": is_true(request.POST.get("phone", "1")),
        "browser": is_true(request.POST.get("browser", "1")),
        "email": is_true(request.POST.get("email", "0")),
        "channel_ids": channel_ids,
        "active_days": request.POST.get("active_days", ""),
        "active_start_minute": request.POST.get("active_start_minute", ""),
        "active_end_minute": request.POST.get("active_end_minute", ""),
        "active_timezone": request.POST.get("active_timezone", ""),
    }
    alert, reason = save_keyword_alert(membership, payload, alert_id=alert_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "alert": alert, "alerts": list_keyword_alerts(membership)}


@required_params(team_id=int, alert_id=int)
@ajax_login_required
@json.json_view
def keyword_alert_delete(request):
    """views.py: delete a TeamKeywordAlert."""
    from apps.team.keyword_alerts import delete_keyword_alert, list_keyword_alerts

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = delete_keyword_alert(membership, int(request.POST["alert_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "alerts": list_keyword_alerts(membership)}


@required_params(team_id=int, kind=str, name=str)
@ajax_login_required
@json.json_view
def channel_provider(request):
    """views.py: connect a Discord, Telegram, Google Chat, PagerDuty, Opsgenie, or Email list TeamChannel."""
    from apps.team.channel_providers import connect_provider_channel

    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    channel, reason = connect_provider_channel(
        membership,
        request.POST["kind"].strip().lower(),
        request.POST["name"],
        request.POST,
    )
    if reason:
        return _failure(reason)
    return _channels_response(membership, channel_id=channel.pk)


@required_params(team_id=int, channel_id=int, method="GET")
@ajax_login_required
@json.json_view
def channel_deliveries(request):
    """views.py: return the last 50 delivery log rows for one team channel."""
    from apps.team.channel_providers import list_deliveries

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    rows, reason = list_deliveries(membership, int(request.GET["channel_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "deliveries": rows}


@required_params(team_id=int, channel_id=int, delivery_id=int)
@ajax_login_required
@json.json_view
def channel_delivery_replay(request):
    """views.py: manually replay a logged delivery on a team channel with a fresh delivery_id."""
    from apps.team.channel_providers import list_deliveries, replay_delivery

    membership, refusal = _channel_membership(request, request.POST)
    if refusal:
        return refusal
    row, reason = replay_delivery(
        membership, int(request.POST["channel_id"]), int(request.POST["delivery_id"])
    )
    if reason:
        return _failure(reason)
    rows, _ = list_deliveries(membership, int(request.POST["channel_id"]))
    return {"code": 1, "delivery": row, "deliveries": rows or []}


def channel_email_verify(request, token):
    """views.py: confirm an email_list TeamChannel via signed verification link (no login required)."""
    from django.core import signing
    from django.utils.html import escape

    from apps.team.channel_providers import EMAIL_VERIFY_MAX_AGE, EMAIL_VERIFY_SALT, verify_email_list_token
    from apps.team.models import TeamChannel

    if request.method != "POST":
        try:
            data = signing.loads(token, salt=EMAIL_VERIFY_SALT, max_age=EMAIL_VERIFY_MAX_AGE)
            cid = int(data["cid"])
            channel = (
                TeamChannel.objects.select_related("team")
                .filter(pk=cid, kind=TeamChannel.KIND_EMAIL_LIST)
                .first()
            )
        except Exception:
            channel = None
        if not channel:
            return HttpResponseNotFound(gettext("That verification link isn't valid or has expired."))
        prompt = gettext("Confirm %(channel)s to receive team alerts for %(team)s?") % {
            "channel": escape(channel.name),
            "team": escape(channel.team.name),
        }
        return _confirm_action_page("NewsBlur", prompt, gettext("Confirm address"))

    channel, ok = verify_email_list_token(token)
    if not ok:
        return HttpResponseNotFound(gettext("That verification link isn't valid or has expired."))
    message = gettext("%(channel)s is confirmed to receive team alerts for %(team)s.") % {
        "channel": escape(channel.name),
        "team": escape(channel.team.name),
    }
    response = HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>NewsBlur</title></head>"
        "<body style='font-family:-apple-system,Helvetica,Arial,sans-serif;padding:40px;color:#222;'>"
        "<p>%s</p></body></html>" % message,
        content_type="text/html; charset=utf-8",
    )
    add_never_cache_headers(response)
    return response


@csrf_exempt
def channel_email_unsubscribe(request, token):
    """views.py: RFC 8058 one-click unsubscribe for an email_list TeamChannel (no login required).
    GET shows a confirmation button so mail link scanners do not pause the channel; POST unsubscribes."""
    from django.core import signing
    from django.utils.html import escape

    from apps.team.channel_providers import EMAIL_UNSUB_SALT, unsubscribe_email_list_token
    from apps.team.models import TeamChannel

    if request.method != "POST":
        try:
            data = signing.loads(token, salt=EMAIL_UNSUB_SALT)
            cid = int(data["cid"])
            channel = (
                TeamChannel.objects.select_related("team")
                .filter(pk=cid, kind=TeamChannel.KIND_EMAIL_LIST)
                .first()
            )
        except Exception:
            channel = None
        if not channel:
            return HttpResponseNotFound(gettext("That link isn't valid or has expired."))
        prompt = gettext("Unsubscribe this address from %(channel)s alerts for %(team)s?") % {
            "channel": escape(channel.name),
            "team": escape(channel.team.name),
        }
        return _confirm_action_page("NewsBlur", prompt, gettext("Unsubscribe"))

    channel, ok = unsubscribe_email_list_token(token)
    if not ok:
        return HttpResponseNotFound(gettext("That link isn't valid or has expired."))
    message = gettext("This address has been unsubscribed from %(channel)s alerts for %(team)s.") % {
        "channel": escape(channel.name),
        "team": escape(channel.team.name),
    }
    response = HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>NewsBlur</title></head>"
        "<body style='font-family:-apple-system,Helvetica,Arial,sans-serif;padding:40px;color:#222;'>"
        "<p>%s</p></body></html>" % message,
        content_type="text/html; charset=utf-8",
    )
    add_never_cache_headers(response)
    return response


# ---------------------------------------------------------------------------
# Step 20: Digests and reports (branding, email digests, team briefing,
# weekly reports PDF/Excel/CSV, public folder pages, RSS/JSON, intranet widget)
# ---------------------------------------------------------------------------


@ajax_login_required
@json.json_view
def branding_view(request):
    """views.py: GET or POST team branding (logo upload/URL, accent color, sender name, Enterprise white label)."""
    from apps.team import branding

    data = request.POST if request.method == "POST" else request.GET
    try:
        team_id = int(data.get("team_id", ""))
    except (TypeError, ValueError):
        return _failure("not_found")
    membership = _membership(get_user(request), team_id)
    if not membership:
        return _failure("not_found")
    if request.method != "POST":
        return {"code": 1, "branding": branding.serialize_branding(membership)}

    payload = {}
    if "clear_logo" in request.POST:
        payload["clear_logo"] = is_true(request.POST.get("clear_logo"))
    if "logo_url" in request.POST:
        payload["logo_url"] = request.POST.get("logo_url", "")
    if "accent_color" in request.POST:
        payload["accent_color"] = request.POST.get("accent_color", "")
    if "sender_name" in request.POST:
        payload["sender_name"] = request.POST.get("sender_name", "")
    if "white_label" in request.POST:
        payload["white_label"] = is_true(request.POST.get("white_label"))

    result, reason = branding.save_branding(membership, payload, logo_file=request.FILES.get("logo"))
    if reason:
        return _failure(reason)
    return {"code": 1, "branding": result}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def digests_list(request):
    """views.py: list scheduled email digests and team branding for one team."""
    from apps.team import branding, digests

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "digests": digests.list_digests(membership),
        "branding": branding.serialize_branding(membership),
    }


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def digests_save(request):
    """views.py: create or update a TeamDigest and its recipients."""
    from apps.team import digests

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    digest_id = None
    if request.POST.get("digest_id"):
        try:
            digest_id = int(request.POST["digest_id"])
        except ValueError:
            return _failure("not_found")

    recipients_raw = None
    if "recipients_json" in request.POST:
        try:
            recipients_raw = stdlib_json.loads(request.POST.get("recipients_json") or "[]")
        except (TypeError, ValueError):
            return _failure("invalid_email")
    elif "recipients[]" in request.POST:
        recipients_raw = request.POST.getlist("recipients[]")
    elif "recipients" in request.POST:
        vals = request.POST.getlist("recipients")
        recipients_raw = vals if len(vals) > 1 else vals[0]

    payload = {
        "name": request.POST.get("name", ""),
        "folder_id": request.POST.get("folder_id", ""),
        "layout": request.POST.get("layout", "magazine"),
        "cadence": request.POST.get("cadence", "weekly"),
        "send_day": request.POST.get("send_day", "0"),
        "send_hour": request.POST.get("send_hour", "8"),
        "timezone": request.POST.get("timezone", "UTC"),
        "max_stories": request.POST.get("max_stories", "20"),
        "intro_note": request.POST.get("intro_note", ""),
        "include_ai_summary": is_true(request.POST.get("include_ai_summary", "0")),
        "track_opens_clicks": is_true(request.POST.get("track_opens_clicks", "1")),
        "enabled": is_true(request.POST.get("enabled", "1")),
    }
    if recipients_raw is not None:
        payload["recipients"] = recipients_raw

    saved, reason = digests.save_digest(membership, payload, digest_id=digest_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "digest": saved, "digests": digests.list_digests(membership)}


@required_params(team_id=int, digest_id=int)
@ajax_login_required
@json.json_view
def digests_delete(request):
    """views.py: delete a TeamDigest."""
    from apps.team import digests

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = digests.delete_digest(membership, int(request.POST["digest_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "digests": digests.list_digests(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def digests_preview(request):
    """views.py: render an HTML + plain-text preview for an existing or unsaved TeamDigest."""
    from apps.team import digests
    from apps.team.folders import TeamFolderTree
    from apps.team.models import TeamDigest

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    digest_id = request.POST.get("digest_id")
    if digest_id:
        try:
            digest = (
                TeamDigest.objects.select_related("team", "team_folder")
                .filter(team_id=membership.team_id, pk=int(digest_id))
                .first()
            )
        except ValueError:
            digest = None
        if not digest:
            return _failure("not_found")
    else:
        tree = TeamFolderTree(membership.team)
        raw_fid = request.POST.get("folder_id")
        folder_id = None
        if raw_fid not in ("", None):
            try:
                folder_id = int(raw_fid)
            except ValueError:
                return _failure("not_found")
            if folder_id not in tree.folders:
                return _failure("not_found")
        layout = (request.POST.get("layout") or TeamDigest.LAYOUT_MAGAZINE).strip().lower()
        if layout not in dict(TeamDigest.LAYOUT_CHOICES):
            layout = TeamDigest.LAYOUT_MAGAZINE
        try:
            max_stories = max(1, min(50, int(request.POST.get("max_stories") or 20)))
        except ValueError:
            max_stories = 20
        digest = TeamDigest(
            team=membership.team,
            team_folder_id=folder_id,
            name=(request.POST.get("name") or "%s Digest" % membership.team.name).strip()[:120],
            layout=layout,
            cadence=(request.POST.get("cadence") or TeamDigest.CADENCE_WEEKLY).strip().lower(),
            max_stories=max_stories,
            intro_note=(request.POST.get("intro_note") or "").strip()[:2000],
            include_ai_summary=is_true(request.POST.get("include_ai_summary", "0"))
            or layout == TeamDigest.LAYOUT_EXECUTIVE,
            track_opens_clicks=False,
        )

    stories = digests.collect_digest_stories(digest)
    ai_summary = digests._generate_executive_summary(digest, stories)
    html_body, plain_body, _ = digests.render_digest_email(digest, stories, ai_summary=ai_summary)
    return {
        "code": 1,
        "html": html_body,
        "plain": plain_body,
        "story_count": len(stories),
        "ai_summary": ai_summary,
    }


@required_params(team_id=int, digest_id=int)
@ajax_login_required
@json.json_view
def digests_send(request):
    """views.py: send one issue of a TeamDigest immediately to its active recipients."""
    from apps.team import digests
    from apps.team.models import TeamDigest

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    if membership.team.status != Team.STATUS_ACTIVE:
        return _failure("team_inactive")
    digest = (
        TeamDigest.objects.select_related("team", "team_folder")
        .filter(team_id=membership.team_id, pk=int(request.POST["digest_id"]))
        .first()
    )
    if not digest:
        return _failure("not_found")
    send = digests.send_digest_now(digest)
    if send is None:
        return {"code": 1, "send": None, "already_sent": True}
    TeamActivity.log(
        membership.team,
        membership.user,
        "digest_sent",
        digest_id=digest.pk,
        name=digest.name,
        recipient_count=send.recipient_count,
        story_count=send.story_count,
    )
    return {
        "code": 1,
        "send": {
            "id": send.pk,
            "subject": send.subject,
            "story_count": send.story_count,
            "recipient_count": send.recipient_count,
            "sent_at": int(send.sent_date.timestamp()),
        },
        "digests": digests.list_digests(membership),
    }


@required_params(team_id=int, digest_id=int, method="GET")
@ajax_login_required
@json.json_view
def digests_stats(request):
    """views.py: return send history and per-recipient open/click stats for one TeamDigest."""
    from apps.team import digests

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    stats, reason = digests.digest_stats(membership, int(request.GET["digest_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "stats": stats}


def digests_track_open(request, token):
    """views.py: public 1x1 tracking pixel for digest open stats (no login required)."""
    from apps.team import digests

    digests.record_open_by_token(token)
    response = HttpResponse(digests.TRANSPARENT_GIF, content_type="image/gif")
    add_never_cache_headers(response)
    return response


def digests_track_click(request, token):
    """views.py: public signed click redirect for digest click stats (no login required)."""
    from apps.team import digests

    target = digests.record_click_by_token(token)
    if not target:
        return HttpResponseNotFound(gettext("That link isn't valid or has expired."))
    response = HttpResponseRedirect(target)
    add_never_cache_headers(response)
    return response


@csrf_exempt
def digests_unsubscribe(request, token):
    """views.py: RFC 8058 one-click unsubscribe for a TeamDigestRecipient (no login required).
    GET shows a confirmation button so mail link scanners do not unsubscribe recipients; POST unsubscribes."""
    from django.core import signing
    from django.utils.html import escape

    from apps.team import digests
    from apps.team.models import TeamDigestRecipient

    if request.method != "POST":
        try:
            data = signing.loads(token, salt=digests.UNSUB_SALT)
            recipient = (
                TeamDigestRecipient.objects.select_related("digest").filter(pk=data.get("rid")).first()
            )
        except (signing.BadSignature, TypeError, ValueError):
            recipient = None
        if not recipient:
            return HttpResponseNotFound(gettext("That unsubscribe link isn't valid or has expired."))
        prompt = gettext("Unsubscribe from %(digest)s?") % {"digest": escape(recipient.digest.name)}
        return _confirm_action_page(recipient.digest.name, prompt, gettext("Unsubscribe"))

    digest_name, ok = digests.unsubscribe_by_token(token)
    if not ok:
        return HttpResponseNotFound(gettext("That unsubscribe link isn't valid or has expired."))
    message = gettext("You have been unsubscribed from %(digest)s.") % {"digest": escape(digest_name)}
    response = HttpResponse(
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>%s</title></head>"
        "<body style='font-family:-apple-system,Helvetica,Arial,sans-serif;padding:40px;color:#222;'>"
        "<p>%s</p></body></html>" % (escape(digest_name), message),
        content_type="text/html; charset=utf-8",
    )
    add_never_cache_headers(response)
    return response


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_briefing_view(request):
    """views.py: list recent shared AI daily team briefings plus settings."""
    from apps.team import team_briefing

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    briefings = team_briefing.list_team_briefings(membership)
    return {
        "code": 1,
        "settings": team_briefing.get_briefing_settings(membership),
        "briefings": briefings,
        "latest": briefings[0] if briefings else None,
    }


@ajax_login_required
@json.json_view
def team_briefing_settings_view(request):
    """views.py: GET or POST settings for the shared AI daily team briefing."""
    from apps.team import team_briefing

    data = request.POST if request.method == "POST" else request.GET
    try:
        team_id = int(data.get("team_id", ""))
    except (TypeError, ValueError):
        return _failure("not_found")
    membership = _membership(get_user(request), team_id)
    if not membership:
        return _failure("not_found")
    if request.method != "POST":
        return {"code": 1, "settings": team_briefing.get_briefing_settings(membership)}

    folder_ids = [v for v in request.POST.getlist("folder_ids") + request.POST.getlist("folder_ids[]") if v]
    payload = {
        "enabled": is_true(request.POST.get("enabled", "1")),
        "folder_ids": folder_ids,
        "hour": request.POST.get("hour", str(team_briefing.DEFAULT_BRIEFING_HOUR)),
        "timezone": request.POST.get("timezone", "UTC"),
        "email_teammates": is_true(request.POST.get("email_teammates", "0")),
    }
    saved, reason = team_briefing.save_briefing_settings(membership, payload)
    if reason:
        return _failure(reason)
    return {"code": 1, "settings": saved}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_briefing_generate_view(request):
    """views.py: generate (or refresh) today's shared AI daily team briefing now."""
    from apps.team import team_briefing

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    send_email = None
    if "send_email" in request.POST:
        send_email = is_true(request.POST.get("send_email"))
    briefing, reason = team_briefing.generate_team_briefing(
        membership.team, actor_id=membership.user_id, send_email=send_email
    )
    if reason:
        return _failure(reason)
    briefings = team_briefing.list_team_briefings(membership)
    return {
        "code": 1,
        "briefing": team_briefing.serialize_briefing(briefing),
        "briefings": briefings,
    }


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def weekly_report_view(request):
    """views.py: JSON weekly team report summary (folders, top feeds, teammates, broken feeds, digests)."""
    from apps.team import reports

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        days = max(1, min(90, int(request.GET.get("days") or 7)))
    except ValueError:
        days = 7
    report = reports.build_weekly_report(membership.team, days=days)
    return {"code": 1, "report": report}


def weekly_report_export_view(request):
    """views.py: download the weekly team report as PDF, Excel (.xlsx), or CSV."""
    from apps.team import reports

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to download this report."))
    user = get_user(request)
    try:
        team_id = int(request.GET.get("team_id", ""))
    except (TypeError, ValueError):
        return HttpResponseNotFound(gettext("Team not found."))
    membership = _membership(user, team_id)
    if not membership:
        return HttpResponseNotFound(gettext("Team not found."))
    try:
        days = max(1, min(90, int(request.GET.get("days") or 7)))
    except ValueError:
        days = 7
    fmt = (request.GET.get("format") or "pdf").strip().lower()
    report = reports.build_weekly_report(membership.team, days=days)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", membership.team.name).strip("-").lower() or "team"
    date_tag = report["period_end"]

    if fmt == "pdf":
        body = reports.render_weekly_report_pdf(report)
        content_type = "application/pdf"
        ext = "pdf"
    elif fmt in ("xlsx", "excel"):
        body = reports.render_weekly_report_xlsx(report)
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    elif fmt == "csv":
        body = reports.render_weekly_report_csv(report)
        content_type = "text/csv; charset=utf-8"
        ext = "csv"
    else:
        return HttpResponseNotFound(gettext("Unsupported export format."))

    response = HttpResponse(body, content_type=content_type)
    response["Content-Disposition"] = 'attachment; filename="%s-report-%s.%s"' % (slug, date_tag, ext)
    add_never_cache_headers(response)
    return response


@ajax_login_required
@json.json_view
def folder_publish_view(request):
    """views.py: GET or POST per-folder publishing settings (public page, RSS/JSON feeds, intranet widget)."""
    from apps.team import publishing

    data = request.POST if request.method == "POST" else request.GET
    try:
        team_id = int(data.get("team_id", ""))
    except (TypeError, ValueError):
        return _failure("not_found")
    membership = _membership(get_user(request), team_id)
    if not membership:
        return _failure("not_found")

    if request.method != "POST":
        if request.GET.get("folder_id"):
            try:
                folder_id = int(request.GET["folder_id"])
            except ValueError:
                return _failure("not_found")
            pub, reason = publishing.get_folder_publish(membership, folder_id)
            if reason:
                return _failure(reason)
            return {"code": 1, "publish": pub}
        return {"code": 1, "publishes": publishing.list_folder_publishes(membership)}

    try:
        folder_id = int(request.POST.get("folder_id", ""))
    except (TypeError, ValueError):
        return _failure("not_found")

    payload = {}
    if "public_page_enabled" in request.POST:
        payload["public_page_enabled"] = is_true(request.POST.get("public_page_enabled"))
    if "public_page_slug" in request.POST:
        payload["public_page_slug"] = request.POST.get("public_page_slug", "")
    if "public_page_title" in request.POST:
        payload["public_page_title"] = request.POST.get("public_page_title", "")
    if "public_page_description" in request.POST:
        payload["public_page_description"] = request.POST.get("public_page_description", "")
    if "feed_enabled" in request.POST:
        payload["feed_enabled"] = is_true(request.POST.get("feed_enabled"))
    if "widget_enabled" in request.POST:
        payload["widget_enabled"] = is_true(request.POST.get("widget_enabled"))
    if "widget_theme" in request.POST:
        payload["widget_theme"] = request.POST.get("widget_theme", "auto")
    if "widget_max_stories" in request.POST:
        payload["widget_max_stories"] = request.POST.get("widget_max_stories", "10")
    if "widget_show_summaries" in request.POST:
        payload["widget_show_summaries"] = is_true(request.POST.get("widget_show_summaries"))

    pub, reason = publishing.save_folder_publish(membership, folder_id, payload)
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "publish": pub,
        "publishes": publishing.list_folder_publishes(membership),
    }


@required_params(team_id=int, folder_id=int, surface=str)
@ajax_login_required
@json.json_view
def folder_publish_rotate_view(request):
    """views.py: rotate the unguessable token for a folder's public_page, feed, or widget surface."""
    from apps.team import publishing

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    pub, reason = publishing.rotate_publish_token(
        membership,
        int(request.POST["folder_id"]),
        request.POST["surface"].strip().lower(),
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "publish": pub,
        "publishes": publishing.list_folder_publishes(membership),
    }


def public_folder_page(request, token):
    """views.py: public read-only HTML page for one published team folder (no login required)."""
    from apps.team import publishing

    pub = publishing.lookup_public_page(token)
    if not pub:
        return HttpResponseNotFound(gettext("This published folder page isn't available."))
    response = HttpResponse(publishing.render_public_page_html(pub), content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "public, max-age=60"
    return response


def public_folder_rss(request, token):
    """views.py: public RSS 2.0 feed for one published team folder (no login required)."""
    from apps.team import publishing

    pub = publishing.lookup_feed(token)
    if not pub:
        return HttpResponseNotFound(gettext("This published folder feed isn't available."))
    response = HttpResponse(publishing.render_rss_xml(pub), content_type="application/rss+xml; charset=utf-8")
    response["Cache-Control"] = "public, max-age=60"
    return response


def public_folder_json(request, token):
    """views.py: public JSON Feed 1.1 for one published team folder (no login required)."""
    from apps.team import publishing

    pub = publishing.lookup_feed(token)
    if not pub:
        return HttpResponseNotFound(gettext("This published folder feed isn't available."))
    body = stdlib_json.dumps(publishing.render_json_feed(pub), indent=2)
    response = HttpResponse(body, content_type="application/feed+json; charset=utf-8")
    response["Cache-Control"] = "public, max-age=60"
    return response


@xframe_options_exempt
def public_folder_widget(request, token):
    """views.py: iframe-embeddable intranet widget for one published team folder (no login required)."""
    from apps.team import publishing

    pub = publishing.lookup_widget(token)
    if not pub:
        return HttpResponseNotFound(gettext("This widget isn't available."))
    html_body = publishing.render_widget_html(
        pub,
        theme_override=request.GET.get("theme"),
        limit_override=request.GET.get("limit"),
    )
    response = HttpResponse(html_body, content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "public, max-age=60"
    return response


def public_folder_widget_js(request, token):
    """views.py: embeddable JS snippet mounting the intranet widget iframe (no login required)."""
    from apps.team import publishing

    pub = publishing.lookup_widget(token)
    if not pub:
        return HttpResponseNotFound(gettext("This widget isn't available."))
    response = HttpResponse(
        publishing.render_widget_js(pub), content_type="application/javascript; charset=utf-8"
    )
    response["Cache-Control"] = "public, max-age=60"
    return response


# ---------------------------------------------------------------------------
# Step 21: Sources (team library, flat-team site suggestions, team newsletter
# addresses, page change watchers & shared web feeds, Google Alerts & OPML
# import/export, starter folders & folder suggestions, Reddit/YouTube/podcast
# sources & searchable transcripts)
# ---------------------------------------------------------------------------


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def library_view(request):
    """views.py: list the team's shared library (team folder feeds + submitted sites; never private feeds)
    plus flat-team site suggestions."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "library": library.list_team_library(
            membership,
            query=request.GET.get("q", ""),
            category=request.GET.get("category", ""),
        ),
        "suggestions": library.list_suggestions(membership, status=request.GET.get("status", "all")),
    }


@required_params(team_id=int, url=str)
@ajax_login_required
@json.json_view
def library_submit_view(request):
    """views.py: submit a site to the team's shared library."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    entry, reason = library.submit_to_library(
        membership,
        request.POST["url"],
        title=request.POST.get("title", ""),
        description=request.POST.get("description", ""),
        category=request.POST.get("category", ""),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "entry": entry, "library": library.list_team_library(membership)}


@required_params(team_id=int, entry_id=int)
@ajax_login_required
@json.json_view
def library_remove_view(request):
    """views.py: remove an explicitly submitted site from the team library."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = library.remove_from_library(membership, int(request.POST["entry_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "library": library.list_team_library(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def library_add_to_folder_view(request):
    """views.py: one-click add a team library site into a team folder."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    feed_id = None
    if request.POST.get("feed_id"):
        try:
            feed_id = int(request.POST["feed_id"])
        except ValueError:
            return _failure("not_found")
    entry_id = None
    if request.POST.get("entry_id"):
        try:
            entry_id = int(request.POST["entry_id"])
        except ValueError:
            return _failure("not_found")
    added, reason = library.add_library_site_to_folder(
        membership,
        request.POST.get("folder_id"),
        feed_id=feed_id,
        feed_address=request.POST.get("feed_address", ""),
        entry_id=entry_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "added": added, "library": library.list_team_library(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def suggestions_list_view(request):
    """views.py: list site suggestions for one team."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "suggestions": library.list_suggestions(membership, status=request.GET.get("status", "all")),
    }


@required_params(team_id=int, url=str)
@ajax_login_required
@json.json_view
def suggestions_create_view(request):
    """views.py: drop a site in the flat-team Suggestions queue with optional target folder and note."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    sugg, reason = library.suggest_site(
        membership,
        request.POST["url"],
        folder_id=request.POST.get("folder_id"),
        title=request.POST.get("title", ""),
        note=request.POST.get("note", ""),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "suggestion": sugg, "suggestions": library.list_suggestions(membership)}


@required_params(team_id=int, suggestion_id=int, decision=str)
@ajax_login_required
@json.json_view
def suggestions_resolve_view(request):
    """views.py: flat-team approve (adds to team folder) or dismiss a pending site suggestion."""
    from apps.team import library

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    sugg, reason = library.resolve_suggestion(
        membership,
        int(request.POST["suggestion_id"]),
        request.POST["decision"],
        folder_id=request.POST.get("folder_id"),
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "suggestion": sugg,
        "suggestions": library.list_suggestions(membership),
        "library": library.list_team_library(membership),
    }


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def newsletters_list_view(request):
    """views.py: list the team's default and per-folder newsletter addresses."""
    from apps.team import newsletters

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "addresses": newsletters.list_newsletter_addresses(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def newsletters_save_view(request):
    """views.py: create or update the team default or per-folder newsletter address."""
    from apps.team import newsletters

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    addr, reason = newsletters.save_newsletter_address(
        membership,
        folder_id=request.POST.get("folder_id"),
        default_folder_id=request.POST.get("default_folder_id"),
        label=request.POST.get("label") if "label" in request.POST else None,
        enabled=is_true(request.POST.get("enabled", "1")),
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "address": addr,
        "addresses": newsletters.list_newsletter_addresses(membership),
    }


@required_params(team_id=int, address_id=int)
@ajax_login_required
@json.json_view
def newsletters_rotate_view(request):
    """views.py: rotate the unguessable token on a team newsletter address."""
    from apps.team import newsletters

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    addr, reason = newsletters.rotate_newsletter_token(membership, int(request.POST["address_id"]))
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "address": addr,
        "addresses": newsletters.list_newsletter_addresses(membership),
    }


@required_params(team_id=int, address_id=int)
@ajax_login_required
@json.json_view
def newsletters_delete_view(request):
    """views.py: remove a per-folder newsletter address (or disable the default address)."""
    from apps.team import newsletters

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = newsletters.delete_newsletter_address(membership, int(request.POST["address_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "addresses": newsletters.list_newsletter_addresses(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def page_watchers_list_view(request):
    """views.py: list page change watchers and shared web feeds for one team."""
    from apps.team import page_watchers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "watchers": page_watchers.list_page_watchers(membership),
        "webfeeds": page_watchers.list_team_webfeeds(membership),
    }


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def page_watchers_save_view(request):
    """views.py: create or update a TeamPageWatcher."""
    from apps.team import page_watchers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    watcher_id = None
    if request.POST.get("watcher_id"):
        try:
            watcher_id = int(request.POST["watcher_id"])
        except ValueError:
            return _failure("not_found")
    payload = {
        "name": request.POST.get("name", ""),
        "url": request.POST.get("url", ""),
        "css_selector": request.POST.get("css_selector", ""),
        "folder_id": request.POST.get("folder_id", ""),
        "check_interval_minutes": request.POST.get("check_interval_minutes", "360"),
        "min_change_chars": request.POST.get("min_change_chars", "20"),
        "enabled": is_true(request.POST.get("enabled", "1")),
    }
    saved, reason = page_watchers.save_page_watcher(membership, payload, watcher_id=watcher_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "watcher": saved, "watchers": page_watchers.list_page_watchers(membership)}


@required_params(team_id=int, watcher_id=int)
@ajax_login_required
@json.json_view
def page_watchers_delete_view(request):
    """views.py: delete a TeamPageWatcher."""
    from apps.team import page_watchers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = page_watchers.delete_page_watcher(membership, int(request.POST["watcher_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "watchers": page_watchers.list_page_watchers(membership)}


@required_params(team_id=int, watcher_id=int)
@ajax_login_required
@json.json_view
def page_watchers_check_view(request):
    """views.py: manually trigger one check of a TeamPageWatcher now."""
    from apps.team import page_watchers
    from apps.team.folders import TeamFolderTree
    from apps.team.models import TeamPageWatcher

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    if membership.team.status != Team.STATUS_ACTIVE:
        return _failure("team_inactive")
    watcher = (
        TeamPageWatcher.objects.select_related("team", "team_folder", "feed")
        .filter(team_id=membership.team_id, pk=int(request.POST["watcher_id"]))
        .first()
    )
    if not watcher:
        return _failure("not_found")
    result = page_watchers.check_page_watcher(watcher, member=membership)
    return {
        "code": 1,
        "result": result,
        "watcher": page_watchers.serialize_watcher(watcher, tree=TeamFolderTree(membership.team)),
        "watchers": page_watchers.list_page_watchers(membership),
    }


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_webfeeds_list_view(request):
    """views.py: list shared Web Feeds in this team's folders."""
    from apps.team import page_watchers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "webfeeds": page_watchers.list_team_webfeeds(membership)}


@required_params(team_id=int, feed_id=int)
@ajax_login_required
@json.json_view
def team_webfeeds_share_view(request):
    """views.py: share an existing Web Feed directly into a team folder."""
    from apps.team import page_watchers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    shared, reason = page_watchers.share_webfeed_to_team(
        membership, int(request.POST["feed_id"]), folder_id=request.POST.get("folder_id")
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "webfeed": shared, "webfeeds": page_watchers.list_team_webfeeds(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def import_google_alerts_view(request):
    """views.py: bulk-import Google Alerts RSS URLs or Google Alerts OPML into a team folder."""
    from apps.team import imports

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    raw_input = request.POST.get("urls", "") or request.POST.get("opml_xml", "")
    if not raw_input and request.FILES.get("file"):
        raw_input = request.FILES["file"].read(imports.MAX_OPML_BYTES + 1).decode("utf-8", errors="replace")
    result, reason = imports.import_google_alerts(membership, request.POST.get("folder_id"), raw_input)
    if reason:
        return _failure(reason)
    return {"code": 1, "result": result}


def export_team_opml_view(request):
    """views.py: download one team folder (or all visible team folders) as OPML 2.0 XML."""
    from apps.team import imports

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to export team OPML."))
    try:
        team_id = int(request.GET.get("team_id", ""))
    except (TypeError, ValueError):
        return HttpResponseNotFound(gettext("Team not found."))
    membership = _membership(get_user(request), team_id)
    if not membership:
        return HttpResponseNotFound(gettext("Team not found."))
    xml_doc, filename, reason = imports.export_team_opml(membership, folder_id=request.GET.get("folder_id"))
    if reason:
        return HttpResponseNotFound(gettext("Folder not found."))
    response = HttpResponse(xml_doc.encode("utf-8"), content_type="application/xml; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="%s"' % filename
    add_never_cache_headers(response)
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def import_team_opml_view(request):
    """views.py: import an uploaded or pasted OPML 2.0 document into a team folder."""
    from apps.team import imports

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    opml_xml = request.POST.get("opml_xml", "")
    if not opml_xml and request.FILES.get("opml"):
        opml_xml = request.FILES["opml"].read(imports.MAX_OPML_BYTES + 1).decode("utf-8", errors="replace")
    elif not opml_xml and request.FILES.get("file"):
        opml_xml = request.FILES["file"].read(imports.MAX_OPML_BYTES + 1).decode("utf-8", errors="replace")
    result, reason = imports.import_team_opml(membership, request.POST.get("folder_id"), opml_xml)
    if reason:
        return _failure(reason)
    return {"code": 1, "result": result}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def starter_folders_list_view(request):
    """views.py: list curated starter folder packs by field."""
    from apps.team import starter_folders

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "packs": starter_folders.list_starter_packs()}


@required_params(team_id=int, pack_slug=str)
@ajax_login_required
@json.json_view
def starter_folders_install_view(request):
    """views.py: install a curated starter folder pack into the team."""
    from apps.team import starter_folders

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    feed_urls = [v for v in request.POST.getlist("feed_urls") + request.POST.getlist("feed_urls[]") if v]
    result, reason = starter_folders.install_starter_pack(
        membership,
        request.POST["pack_slug"],
        parent_folder_id=request.POST.get("parent_folder_id"),
        folder_title=request.POST.get("folder_title", ""),
        feed_urls=feed_urls or None,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "installed": result}


@required_params(team_id=int, folder_id=int, method="GET")
@ajax_login_required
@json.json_view
def folder_suggestions_view(request):
    """views.py: suggest relevant sites for a team folder based on what is already in it."""
    from apps.team import starter_folders

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        limit = int(request.GET.get("limit") or 12)
    except ValueError:
        limit = 12
    data, reason = starter_folders.suggest_sites_for_folder(
        membership, int(request.GET["folder_id"]), limit=limit
    )
    if reason:
        return _failure(reason)
    return {"code": 1, **data}


@required_params(team_id=int, url=str)
@ajax_login_required
@json.json_view
def add_media_source_view(request):
    """views.py: normalize and subscribe a Reddit, YouTube, podcast, or RSS source into a team folder."""
    from apps.team import media_sources

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    added, reason = media_sources.add_media_source(
        membership,
        request.POST.get("folder_id"),
        request.POST["url"],
        title=request.POST.get("title", ""),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "source": added}


@required_params(team_id=int, story_hash=str)
@ajax_login_required
@json.json_view
def transcribe_story_view(request):
    """views.py: save or generate a team-searchable podcast/video transcript for a team story."""
    from apps.team import media_sources

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    segments = None
    if request.POST.get("segments_json"):
        try:
            segments = stdlib_json.loads(request.POST["segments_json"])
        except (TypeError, ValueError):
            segments = None
    try:
        duration = int(request.POST.get("duration_seconds") or 0)
    except ValueError:
        duration = 0
    tr, reason = media_sources.save_or_transcribe_story(
        membership,
        request.POST["story_hash"],
        feed_id=request.POST.get("feed_id"),
        story_title=request.POST.get("story_title", ""),
        story_permalink=request.POST.get("story_permalink", ""),
        media_kind=request.POST.get("media_kind", ""),
        media_url=request.POST.get("media_url", ""),
        transcript_text=request.POST.get("transcript_text", ""),
        segments=segments,
        duration_seconds=duration,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "transcript": tr, "queued": bool(tr.get("queued"))}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def search_transcripts_view(request):
    """views.py: full-text search across team podcast and video transcripts in folders visible to the caller."""
    from apps.team import media_sources

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        limit = int(request.GET.get("limit") or 30)
    except ValueError:
        limit = 30
    results = media_sources.search_team_transcripts(
        membership,
        query=request.GET.get("q", ""),
        folder_id=request.GET.get("folder_id"),
        media_kind=request.GET.get("media_kind", ""),
        limit=limit,
    )
    return {"code": 1, "query": request.GET.get("q", ""), "results": results}


# ---------------------------------------------------------------------------
# Step 22: Search and AI (shared AI prompt filters, folder Ask AI Q&A,
# team-cached story translation, unified team archive search, shared saved
# searches, company/person/topic trackers, pooled AI & Listen usage breakdown,
# and Bring Your Own AI Key)
# ---------------------------------------------------------------------------


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def ai_prompt_filters_view(request):
    """views.py: list shared MClassifierPrompt AI filters on team folders visible to the caller."""
    from apps.team import prompt_filters

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "filters": prompt_filters.list_folder_prompt_filters(
            membership, folder_id=request.GET.get("folder_id")
        ),
        "can_edit": membership.team.status == Team.STATUS_ACTIVE,
    }


@required_params(team_id=int, folder_id=int, prompt=str)
@ajax_login_required
@json.json_view
def ai_prompt_filter_save_view(request):
    """views.py: create or update a shared AI prompt filter on a visible team folder."""
    from apps.team import prompt_filters

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    saved, reason = prompt_filters.save_folder_prompt_filter(
        membership,
        int(request.POST["folder_id"]),
        request.POST["prompt"],
        classifier_type=request.POST.get("classifier_type", "focus"),
        include_images=is_true(request.POST.get("include_images", "0")),
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "filter": saved,
        "filters": prompt_filters.list_folder_prompt_filters(membership),
    }


@required_params(team_id=int, filter_id=str)
@ajax_login_required
@json.json_view
def ai_prompt_filter_delete_view(request):
    """views.py: delete a shared AI prompt filter from a visible team folder."""
    from apps.team import prompt_filters

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = prompt_filters.delete_folder_prompt_filter(membership, request.POST["filter_id"])
    if reason:
        return _failure(reason)
    return {"code": 1, "filters": prompt_filters.list_folder_prompt_filters(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def folder_ask_history_view(request):
    """views.py: list shared Ask AI folder Q&A history visible to the caller."""
    from apps.team import folder_ask

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "history": folder_ask.list_folder_ask_history(membership, folder_id=request.GET.get("folder_id")),
    }


@required_params(team_id=int, question=str)
@ajax_login_required
@json.json_view
def folder_ask_run_view(request):
    """views.py: ask AI a question across a team folder (or all visible team folders) with citations."""
    from apps.team import folder_ask

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    ask, reason = folder_ask.ask_team_folder(
        membership,
        request.POST["question"],
        folder_id=request.POST.get("folder_id"),
        days=request.POST.get("days", "7"),
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "ask": ask,
        "history": folder_ask.list_folder_ask_history(membership),
    }


@required_params(team_id=int, ask_id=int)
@ajax_login_required
@json.json_view
def folder_ask_delete_view(request):
    """views.py: delete one saved team folder Q&A history item."""
    from apps.team import folder_ask

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = folder_ask.delete_folder_ask_history(membership, int(request.POST["ask_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "history": folder_ask.list_folder_ask_history(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def story_translate_list_view(request):
    """views.py: list supported translation languages and cached team translations for a story."""
    from apps.team import folder_ask

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    story_hash = request.GET.get("story_hash", "")
    return {
        "code": 1,
        "languages": [{"code": c, "name": n} for c, n in folder_ask.SUPPORTED_LANGUAGES],
        "translations": folder_ask.list_story_translations(membership, story_hash) if story_hash else [],
    }


@required_params(team_id=int, story_hash=str, target_language=str)
@ajax_login_required
@json.json_view
def story_translate_run_view(request):
    """views.py: translate a team story (or serve the team-cached translation)."""
    from apps.team import folder_ask

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    tr, cached, reason = folder_ask.translate_team_story(
        membership,
        request.POST["story_hash"],
        request.POST["target_language"],
        feed_id=request.POST.get("feed_id"),
        force=is_true(request.POST.get("force", "0")),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "translation": tr, "cached": cached}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_archive_search_view(request):
    """views.py: unified search across everything the team has received (stories + transcripts)."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        limit = int(request.GET.get("limit") or 40)
    except ValueError:
        limit = 40
    data, reason = search_trackers.search_team_archive(
        membership,
        query=request.GET.get("q", ""),
        folder_id=request.GET.get("folder_id"),
        days=request.GET.get("days"),
        include_transcripts=is_true(request.GET.get("include_transcripts", "1")),
        limit=limit,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, **data}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def saved_searches_list_view(request):
    """views.py: list shared saved searches for one team."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "saved_searches": search_trackers.list_saved_searches(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def saved_searches_save_view(request):
    """views.py: create or update a shared saved search."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    search_id = None
    if request.POST.get("search_id"):
        try:
            search_id = int(request.POST["search_id"])
        except ValueError:
            return _failure("not_found")
    payload = {
        "name": request.POST.get("name", ""),
        "query": request.POST.get("query", ""),
        "folder_id": request.POST.get("folder_id", ""),
        "include_transcripts": is_true(request.POST.get("include_transcripts", "1")),
        "pinned": is_true(request.POST.get("pinned", "0")),
    }
    saved, reason = search_trackers.save_saved_search(membership, payload, search_id=search_id)
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "saved_search": saved,
        "saved_searches": search_trackers.list_saved_searches(membership),
    }


@required_params(team_id=int, search_id=int)
@ajax_login_required
@json.json_view
def saved_searches_delete_view(request):
    """views.py: delete a shared saved search."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = search_trackers.delete_saved_search(membership, int(request.POST["search_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "saved_searches": search_trackers.list_saved_searches(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def entity_trackers_list_view(request):
    """views.py: list company, person, and topic trackers with recent 7-day match counts."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "trackers": search_trackers.list_entity_trackers(
            membership,
            kind=request.GET.get("kind", ""),
            include_counts=is_true(request.GET.get("include_counts", "1")),
        ),
    }


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def entity_trackers_save_view(request):
    """views.py: create or update a company, person, or topic entity tracker."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    tracker_id = None
    if request.POST.get("tracker_id"):
        try:
            tracker_id = int(request.POST["tracker_id"])
        except ValueError:
            return _failure("not_found")
    aliases_raw = request.POST.getlist("aliases[]") or request.POST.get("aliases", "")
    payload = {
        "name": request.POST.get("name", ""),
        "kind": request.POST.get("kind", "company"),
        "aliases": aliases_raw,
        "notes": request.POST.get("notes", ""),
        "folder_id": request.POST.get("folder_id", ""),
        "enabled": is_true(request.POST.get("enabled", "1")),
    }
    saved, reason = search_trackers.save_entity_tracker(membership, payload, tracker_id=tracker_id)
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "tracker": saved,
        "trackers": search_trackers.list_entity_trackers(membership),
    }


@required_params(team_id=int, tracker_id=int)
@ajax_login_required
@json.json_view
def entity_trackers_delete_view(request):
    """views.py: delete an entity tracker."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = search_trackers.delete_entity_tracker(membership, int(request.POST["tracker_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "trackers": search_trackers.list_entity_trackers(membership)}


@required_params(team_id=int, tracker_id=int, method="GET")
@ajax_login_required
@json.json_view
def entity_trackers_matches_view(request):
    """views.py: return recent stories matching one tracked company, person, or topic."""
    from apps.team import search_trackers

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        days = int(request.GET.get("days") or 30)
    except ValueError:
        days = 30
    data, reason = search_trackers.entity_tracker_matches(
        membership, int(request.GET["tracker_id"]), days=days
    )
    if reason:
        return _failure(reason)
    return {"code": 1, **data}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_usage_breakdown_view(request):
    """views.py: return pooled AI usage and pooled Listen hours with per-teammate breakdowns."""
    from apps.team import usage_breakdown

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        days = int(request.GET.get("days") or 30)
    except ValueError:
        days = 30
    return {"code": 1, "usage": usage_breakdown.build_usage_breakdown(membership, days=days)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def ai_keys_list_view(request):
    """views.py: list configured Bring Your Own AI Keys (masked hints only, never plaintext)."""
    from apps.team import ai_keys

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "ai_keys": ai_keys.list_ai_keys(membership)}


@required_params(team_id=int, provider=str)
@ajax_login_required
@json.json_view
def ai_keys_save_view(request):
    """views.py: store or update an encrypted BYOK AI key for Anthropic, OpenAI, Google Gemini, or xAI."""
    from apps.team import ai_keys

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    saved, reason = ai_keys.save_ai_key(
        membership,
        request.POST["provider"],
        api_key=request.POST.get("api_key", ""),
        label=request.POST.get("label") if "label" in request.POST else None,
        enabled=is_true(request.POST.get("enabled", "1")),
        is_default=is_true(request.POST.get("is_default", "0")),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "key": saved, "ai_keys": ai_keys.list_ai_keys(membership)}


@required_params(team_id=int, provider=str)
@ajax_login_required
@json.json_view
def ai_keys_delete_view(request):
    """views.py: remove one BYOK AI key from the team."""
    from apps.team import ai_keys

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = ai_keys.delete_ai_key(membership, request.POST["provider"])
    if reason:
        return _failure(reason)
    return {"code": 1, "ai_keys": ai_keys.list_ai_keys(membership)}


@required_params(team_id=int, provider=str)
@ajax_login_required
@json.json_view
def ai_keys_test_view(request):
    """views.py: validate a stored BYOK AI key against its provider API."""
    from apps.team import ai_keys

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    tested, reason = ai_keys.test_ai_key(membership, request.POST["provider"])
    if reason:
        return _failure(reason)
    return {"code": 1, "key": tested, "ai_keys": ai_keys.list_ai_keys(membership)}


# ---------------------------------------------------------------------------
# Step 23: Admin and security (groups & IdP sync, client workspaces, Premium
# Team Google/Microsoft OIDC, built-in TOTP 2FA, Usage dashboard, Enterprise
# audit CSV export, SIEM streaming, sign-in history, IP allowlist, data
# retention, and full team ZIP export)
# ---------------------------------------------------------------------------


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_groups_view(request):
    """views.py: list team groups (used to share folders) and Enterprise IdP sync eligibility."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, **groups_workspaces.list_groups(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_groups_save_view(request):
    """views.py: create or update a TeamGroup, its members, and its shared folders."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    group_id = None
    if request.POST.get("group_id"):
        try:
            group_id = int(request.POST["group_id"])
        except ValueError:
            return _failure("not_found")
    payload = {
        "name": request.POST.get("name", ""),
        "description": request.POST.get("description", ""),
    }
    if "member_ids" in request.POST or "member_ids[]" in request.POST or "members_present" in request.POST:
        payload["member_ids"] = [
            v for v in request.POST.getlist("member_ids") + request.POST.getlist("member_ids[]") if v
        ]
    if "folder_ids" in request.POST or "folder_ids[]" in request.POST or "folders_present" in request.POST:
        payload["folder_ids"] = [
            v for v in request.POST.getlist("folder_ids") + request.POST.getlist("folder_ids[]") if v
        ]
    saved, reason = groups_workspaces.save_group(membership, payload, group_id=group_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "group": saved, **groups_workspaces.list_groups(membership)}


@required_params(team_id=int, group_id=int)
@ajax_login_required
@json.json_view
def team_groups_delete_view(request):
    """views.py: delete a TeamGroup."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = groups_workspaces.delete_group(membership, int(request.POST["group_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, **groups_workspaces.list_groups(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_groups_idp_sync_view(request):
    """views.py: Enterprise-only IdP/SCIM group synchronization."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        groups_payload = stdlib_json.loads(request.POST.get("groups_json") or "[]")
    except (TypeError, ValueError):
        return _failure("invalid_group")
    res, reason = groups_workspaces.sync_idp_groups(membership, groups_payload)
    if reason:
        return _failure(reason)
    return {"code": 1, **res}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_workspaces_view(request):
    """views.py: list Client Workspaces inside one team."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {
        "code": 1,
        "workspaces": groups_workspaces.list_workspaces(membership),
        "can_edit": membership.team.status == Team.STATUS_ACTIVE,
    }


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_workspaces_save_view(request):
    """views.py: create or update a Client Workspace bundling folders, channels, teammates, and groups."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    workspace_id = None
    if request.POST.get("workspace_id"):
        try:
            workspace_id = int(request.POST["workspace_id"])
        except ValueError:
            return _failure("not_found")
    payload = {
        "name": request.POST.get("name", ""),
        "client_name": request.POST.get("client_name", ""),
        "description": request.POST.get("description", ""),
        "color": request.POST.get("color", ""),
        "folder_ids": [
            v for v in request.POST.getlist("folder_ids") + request.POST.getlist("folder_ids[]") if v
        ],
        "channel_ids": [
            v for v in request.POST.getlist("channel_ids") + request.POST.getlist("channel_ids[]") if v
        ],
        "member_ids": [
            v for v in request.POST.getlist("member_ids") + request.POST.getlist("member_ids[]") if v
        ],
        "group_ids": [
            v for v in request.POST.getlist("group_ids") + request.POST.getlist("group_ids[]") if v
        ],
    }
    saved, reason = groups_workspaces.save_workspace(membership, payload, workspace_id=workspace_id)
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "workspace": saved,
        "workspaces": groups_workspaces.list_workspaces(membership),
    }


@required_params(team_id=int, workspace_id=int)
@ajax_login_required
@json.json_view
def team_workspaces_delete_view(request):
    """views.py: delete a Client Workspace."""
    from apps.team import groups_workspaces

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = groups_workspaces.delete_workspace(membership, int(request.POST["workspace_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "workspaces": groups_workspaces.list_workspaces(membership)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_auth_security_view(request):
    """views.py: get Premium Team Google/Microsoft OIDC settings and team TOTP 2FA compliance status."""
    from apps.team import auth_security

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, "auth": auth_security.get_team_auth_settings(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_social_oidc_save_view(request):
    """views.py: configure Google Workspace or Microsoft Entra OIDC sign-in for Premium Team."""
    from apps.team import auth_security

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    auth, reason = auth_security.save_social_oidc(
        membership,
        request.POST.get("provider", ""),
        domain=request.POST.get("domain", ""),
        tenant_id=request.POST.get("tenant_id", ""),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "auth": auth}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_require_two_factor_view(request):
    """views.py: toggle team-wide TOTP 2FA requirement."""
    from apps.team import auth_security

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    auth, reason = auth_security.set_require_two_factor(
        membership, is_true(request.POST.get("required", "0"))
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "auth": auth}


@required_params(method="POST")
@ajax_login_required
@json.json_view
def two_factor_setup_start_view(request):
    """views.py: start TOTP 2FA enrollment for the signed-in account."""
    from apps.team import auth_security

    data, reason = auth_security.start_two_factor_enrollment(get_user(request))
    if reason:
        return _failure(reason)
    return {"code": 1, "two_factor": data}


@required_params(code=str)
@ajax_login_required
@json.json_view
def two_factor_setup_confirm_view(request):
    """views.py: confirm TOTP 2FA enrollment with a 6-digit code and return one-time recovery codes."""
    from apps.team import auth_security

    data, reason = auth_security.confirm_two_factor_enrollment(get_user(request), request.POST["code"])
    if reason:
        return _failure(reason)
    return {"code": 1, "two_factor": data}


@required_params(code=str)
@ajax_login_required
@json.json_view
def two_factor_disable_view(request):
    """views.py: disable TOTP 2FA for the signed-in account after verifying a code or recovery code."""
    from apps.team import auth_security

    reason = auth_security.disable_two_factor(get_user(request), request.POST["code"])
    if reason:
        return _failure(reason)
    return {"code": 1, "enabled": False}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_usage_dashboard_view(request):
    """views.py: Usage Dashboard showing active teammates, most-read sites, and sites nobody reads."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    try:
        days = int(request.GET.get("days") or 30)
    except ValueError:
        days = 30
    return {"code": 1, "dashboard": compliance.build_usage_dashboard(membership, days=days)}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_compliance_overview_view(request):
    """views.py: Enterprise compliance overview (SIEM stream, IP allowlist, retention policy, sign-in history)."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    eligible = compliance.is_enterprise_active(membership.team)
    sign_ins = []
    if eligible:
        sign_ins, _ = compliance.list_sign_in_history(membership, limit=50)
    return {
        "code": 1,
        "enterprise_eligible": eligible,
        "siem": compliance.get_siem_stream(membership),
        "ip_allowlist": compliance.get_ip_allowlist(membership),
        "retention": compliance.get_retention_policy(membership),
        "sign_in_history": sign_ins or [],
    }


def team_audit_csv_export_view(request):
    """views.py: Enterprise-only CSV export of the team's audit log."""
    from apps.team import compliance

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to export the audit log."))
    try:
        team_id = int(request.GET.get("team_id", ""))
    except (TypeError, ValueError):
        return HttpResponseNotFound(gettext("Team not found."))
    membership = _membership(get_user(request), team_id)
    if not membership:
        return HttpResponseNotFound(gettext("Team not found."))
    try:
        days = int(request.GET.get("days") or 90)
    except ValueError:
        days = 90
    body, filename, reason = compliance.export_audit_log_csv(membership, days=days)
    if reason == "enterprise_only":
        return HttpResponseForbidden(gettext("Audit log export is part of Premium Team Enterprise."))
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="%s"' % filename
    add_never_cache_headers(response)
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_siem_save_view(request):
    """views.py: Enterprise-only SIEM webhook streaming setup."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    siem, reason = compliance.save_siem_stream(
        membership,
        request.POST.get("endpoint_url", ""),
        auth_token=request.POST.get("auth_token") if "auth_token" in request.POST else None,
        fmt=request.POST.get("format", "json"),
        enabled=is_true(request.POST.get("enabled", "1")),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "siem": siem}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_siem_delete_view(request):
    """views.py: remove Enterprise SIEM webhook stream."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = compliance.delete_siem_stream(membership)
    if reason:
        return _failure(reason)
    return {"code": 1, "siem": compliance.get_siem_stream(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_siem_test_view(request):
    """views.py: dispatch a test event to the Enterprise SIEM endpoint."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    res, reason = compliance.test_siem_stream(membership)
    if reason:
        return _failure(reason)
    return {"code": 1, **res}


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def team_sign_in_history_view(request):
    """views.py: Enterprise-only sign-in history per teammate."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    rows, reason = compliance.list_sign_in_history(
        membership, user_id=request.GET.get("user_id"), limit=request.GET.get("limit", 100)
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "events": rows}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_ip_allowlist_save_view(request):
    """views.py: Enterprise-only IP allowlist (CIDR) configuration."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    cidrs_raw = request.POST.getlist("cidrs[]") or request.POST.get("cidrs", "")
    data, reason = compliance.save_ip_allowlist(membership, cidrs_raw)
    if reason:
        return _failure(reason)
    return {"code": 1, "ip_allowlist": data}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def team_retention_save_view(request):
    """views.py: Enterprise-only data retention policy (30..3650 days or forever)."""
    from apps.team import compliance

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    data, reason = compliance.save_retention_policy(membership, request.POST.get("retention_days"))
    if reason:
        return _failure(reason)
    return {"code": 1, "retention": data}


def team_full_export_view(request):
    """views.py: Enterprise-only full team export (.zip archive, excluding all secrets)."""
    from apps.team import compliance

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to download the team export."))
    try:
        team_id = int(request.GET.get("team_id", ""))
    except (TypeError, ValueError):
        return HttpResponseNotFound(gettext("Team not found."))
    membership = _membership(get_user(request), team_id)
    if not membership:
        return HttpResponseNotFound(gettext("Team not found."))
    body, filename, reason = compliance.build_full_team_export_zip(membership)
    if reason == "enterprise_only":
        return HttpResponseForbidden(gettext("Full team export is part of Premium Team Enterprise."))
    response = HttpResponse(body, content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="%s"' % filename
    add_never_cache_headers(response)
    return response


# ---------------------------------------------------------------------------
# Step 24: More billing (Pay by invoice / Purchase Orders & Tax IDs on invoices)
# ---------------------------------------------------------------------------


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def billing_invoices_overview_view(request):
    """views.py: get team billing profile, Tax IDs, purchase orders, and printable receipts."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    return {"code": 1, **billing_invoices.get_billing_invoices_overview(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def billing_profile_save_view(request):
    """views.py: save company billing details, standing PO number, card vs invoice mode, and Net terms."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    payload = {
        "company_name": request.POST.get("company_name", ""),
        "billing_email": request.POST.get("billing_email", ""),
        "billing_address": request.POST.get("billing_address", ""),
        "po_number": request.POST.get("po_number", ""),
        "billing_method": request.POST.get("billing_method", "card"),
        "net_days": request.POST.get("net_days", "30"),
        "notes": request.POST.get("notes", ""),
    }
    profile, stripe_synced, reason = billing_invoices.save_billing_profile(membership, payload)
    if reason:
        return _failure(reason)
    return {"code": 1, "profile": profile, "stripe_synced": stripe_synced}


@required_params(team_id=int, tax_type=str, value=str)
@ajax_login_required
@json.json_view
def billing_tax_id_add_view(request):
    """views.py: add a structured Tax ID (VAT, GST, EIN, ABN, etc.) to the team & sync to Stripe."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    saved, reason = billing_invoices.add_tax_id(membership, request.POST["tax_type"], request.POST["value"])
    if reason:
        return _failure(reason)
    return {"code": 1, "tax_id": saved, "tax_ids": billing_invoices.list_tax_ids(membership.team)}


@required_params(team_id=int, tax_id=int)
@ajax_login_required
@json.json_view
def billing_tax_id_delete_view(request):
    """views.py: remove a Tax ID from the team & Stripe Customer."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = billing_invoices.delete_tax_id(membership, int(request.POST["tax_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "tax_ids": billing_invoices.list_tax_ids(membership.team)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def billing_po_create_view(request):
    """views.py: create a Purchase Order / Pay-by-Invoice record with frozen billing & Tax ID snapshot."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    payload = {
        "po_number": request.POST.get("po_number", ""),
        "seat_count": request.POST.get("seat_count", ""),
        "billing_months": request.POST.get("billing_months", "12"),
        "net_days": request.POST.get("net_days", ""),
        "company_name": request.POST.get("company_name", ""),
        "billing_email": request.POST.get("billing_email", ""),
        "billing_address": request.POST.get("billing_address", ""),
        "notes": request.POST.get("notes", ""),
    }
    po, reason = billing_invoices.create_purchase_order(membership, payload)
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "purchase_order": po,
        "purchase_orders": billing_invoices.list_purchase_orders(membership.team),
        "profile": billing_invoices.serialize_billing_profile(membership.team),
    }


@required_params(team_id=int, po_id=int)
@ajax_login_required
@json.json_view
def billing_po_void_view(request):
    """views.py: void an unpaid Purchase Order invoice."""
    from apps.team import billing_invoices

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = billing_invoices.void_purchase_order(membership, int(request.POST["po_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "purchase_orders": billing_invoices.list_purchase_orders(membership.team)}


def billing_po_invoice_view(request, po_id):
    """views.py: printable HTML Invoice / Purchase Order accessible to any active teammate (or staff)."""
    from apps.team.models import TeamPurchaseOrder
    from apps.team.payments import receipt_amount

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to view this invoice."))
    user = get_user(request)
    po = TeamPurchaseOrder.objects.select_related("team", "team__owner").filter(pk=po_id).first()
    if not po:
        return HttpResponseNotFound(gettext("Invoice not found."))
    if not user.is_staff:
        membership = _membership(user, po.team_id)
        if not membership:
            return HttpResponseForbidden(gettext("You don't have access to this team's invoice."))

    if po.base_rate_cents is not None and po.teammate_rate_cents is not None:
        base_cents = int(po.base_rate_cents)
        teammate_cents = int(po.teammate_rate_cents)
    else:
        plan_rates = po.team.rates_this_month()
        base_cents = plan_rates.base_cents
        teammate_cents = plan_rates.teammate_cents
    base_total = base_cents * int(po.billing_months or 1)
    extra_seats = max(0, int(po.seat_count or 1) - 1)
    seats_total = extra_seats * teammate_cents * int(po.billing_months or 1)
    receipt_lines = [
        {
            "kind": "other",
            "description": gettext("%(plan)s base plan (%(months)s mo)")
            % {"plan": po.team.get_plan_display(), "months": po.billing_months},
            "amount": receipt_amount(base_total),
        }
    ]
    if extra_seats > 0:
        receipt_lines.append(
            {
                "kind": "other",
                "description": gettext("%(seats)s additional teammates (%(months)s mo)")
                % {"seats": extra_seats, "months": po.billing_months},
                "amount": receipt_amount(seats_total),
            }
        )

    team_billing = {
        "team_name": po.team.name,
        "company_name": po.company_name,
        "billing_email": po.billing_email,
        "billing_address": po.billing_address,
        "po_number": po.po_number,
        "net_days": po.net_days,
        "billing_method": "invoice",
        "notes": po.notes,
        "tax_ids": list(po.tax_ids_snapshot or []),
    }

    response = render(
        request,
        "profile/invoice.xhtml",
        {
            "payment": None,
            "purchase_order": po,
            "invoice_number": po.invoice_number,
            "invoice_text": "",
            "user": po.team.owner or user,
            "coverage_start": po.period_start,
            "coverage_end": po.period_end,
            "plan_name": po.team.get_plan_display(),
            "receipt_lines": receipt_lines,
            "total": receipt_amount(po.amount_cents),
            "refunded_part": None,
            "team_billing": team_billing,
        },
    )
    add_never_cache_headers(response)
    return response


# ---------------------------------------------------------------------------
# Step 25: Integrations (Team API keys, MCP/CLI, Zapier/IFTTT/n8n hooks &
# triggers, Jira/Linear/Asana/Trello/Notion/Sheets/Salesforce/HubSpot
# connectors, Microsoft Teams App manifest, and On-Duty .ics calendar feed)
# ---------------------------------------------------------------------------


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def integrations_overview_view(request):
    """views.py: unified Step 25 Integrations overview for the team dialog."""
    from apps.team import api_keys, calendar_feed, connectors
    from apps.team.models import TeamAutomationHook, TeamChannel

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    team = membership.team
    ms_teams_channels = [
        {
            "id": ch.pk,
            "name": ch.name,
            "address_hint": ch.address_hint,
            "status": ch.status,
            "channel_label": (ch.extra_config or {}).get("channel_label", ""),
        }
        for ch in TeamChannel.objects.filter(team_id=team.pk, kind=TeamChannel.KIND_MS_TEAMS).order_by("name")
    ]
    return {
        "code": 1,
        "can_edit": team.status == Team.STATUS_ACTIVE,
        "api_keys": api_keys.list_api_keys(membership),
        "mcp_config": api_keys.build_mcp_and_cli_config(team),
        "connectors": connectors.list_connectors(membership),
        "connector_providers": list(connectors.CONNECTOR_PROVIDERS),
        "automation_hooks": api_keys.list_hooks(team),
        "hook_platforms": [{"value": k, "label": v} for k, v in TeamAutomationHook.PLATFORM_CHOICES],
        "hook_events": [{"value": k, "label": v} for k, v in TeamAutomationHook.EVENT_CHOICES],
        "calendar_feed": calendar_feed.get_calendar_feed_info(membership),
        "ms_teams": {
            "channels": ms_teams_channels,
            "manifest_url": "%s?team_id=%s" % (reverse("team-integrations-ms-teams-manifest"), team.pk),
        },
    }


@required_params(team_id=int, name=str)
@ajax_login_required
@json.json_view
def integrations_api_key_create_view(request):
    """views.py: create a team-owned API key (nb_team_...) not tied to any individual teammate."""
    from apps.team import api_keys

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    scopes = [v for v in request.POST.getlist("scopes") + request.POST.getlist("scopes[]") if v]
    folder_ids = [v for v in request.POST.getlist("folder_ids") + request.POST.getlist("folder_ids[]") if v]
    saved, raw_key, reason = api_keys.create_api_key(
        membership, request.POST["name"], scopes=scopes, folder_ids=folder_ids
    )
    if reason:
        return _failure(reason)
    return {
        "code": 1,
        "api_key": saved,
        "raw_key": raw_key,
        "api_keys": api_keys.list_api_keys(membership),
    }


@required_params(team_id=int, key_id=int)
@ajax_login_required
@json.json_view
def integrations_api_key_revoke_view(request):
    """views.py: revoke a Team API key."""
    from apps.team import api_keys

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = api_keys.revoke_api_key(membership, int(request.POST["key_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "api_keys": api_keys.list_api_keys(membership)}


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def integrations_connector_save_view(request):
    """views.py: create or update an outbound story connector (Jira, Linear, Asana, Trello, Notion, Sheets,
    Salesforce, HubSpot)."""
    from apps.team import connectors

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    connector_id = None
    if request.POST.get("connector_id"):
        try:
            connector_id = int(request.POST["connector_id"])
        except ValueError:
            return _failure("not_found")
    try:
        config_dict = stdlib_json.loads(request.POST.get("config_json") or "{}")
        creds_dict = stdlib_json.loads(request.POST.get("credentials_json") or "{}")
    except (TypeError, ValueError):
        return _failure("invalid_connector")
    payload = {
        "provider": request.POST.get("provider", ""),
        "name": request.POST.get("name", ""),
        "enabled": is_true(request.POST.get("enabled", "1")),
        "config": config_dict,
        "credentials": creds_dict,
    }
    saved, reason = connectors.save_connector(membership, payload, connector_id=connector_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "connector": saved, "connectors": connectors.list_connectors(membership)}


@required_params(team_id=int, connector_id=int)
@ajax_login_required
@json.json_view
def integrations_connector_delete_view(request):
    """views.py: delete an outbound story connector."""
    from apps.team import connectors

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    reason = connectors.delete_connector(membership, int(request.POST["connector_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, "connectors": connectors.list_connectors(membership)}


@required_params(team_id=int, connector_id=int)
@ajax_login_required
@json.json_view
def integrations_connector_test_view(request):
    """views.py: send a test item to an outbound connector."""
    from apps.team import connectors

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    res, reason = connectors.test_connector(membership, int(request.POST["connector_id"]))
    if reason:
        return _failure(reason)
    return {"code": 1, **res, "connectors": connectors.list_connectors(membership)}


@required_params(team_id=int, connector_id=int, story_hash=str)
@ajax_login_required
@json.json_view
def integrations_connector_push_view(request):
    """views.py: push a visible team story to Jira, Linear, Asana, Trello, Notion, Sheets, Salesforce, or HubSpot."""
    from apps.team import connectors

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    push, reason = connectors.push_story_to_connector(
        membership,
        int(request.POST["connector_id"]),
        request.POST["story_hash"],
        note=request.POST.get("note", ""),
    )
    if reason:
        resp = _failure(reason)
        if push:
            resp["push"] = push
        return resp
    return {
        "code": 1,
        "push": push,
        "pushes": connectors.list_connector_pushes(membership, story_hash=request.POST["story_hash"]),
    }


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def integrations_connector_pushes_view(request):
    """views.py: list recent connector push records (optionally filtered by story_hash or connector_id)."""
    from apps.team import connectors

    membership = _membership(get_user(request), int(request.GET["team_id"]))
    if not membership:
        return _failure("not_found")
    conn_id = None
    if request.GET.get("connector_id"):
        try:
            conn_id = int(request.GET["connector_id"])
        except ValueError:
            return _failure("not_found")
    return {
        "code": 1,
        "pushes": connectors.list_connector_pushes(
            membership, story_hash=request.GET.get("story_hash"), connector_id=conn_id
        ),
    }


def _resolve_team_or_key(request, required_scope="read", enforce_csrf_for_session=False):
    """Accept either a Team API Key (`Authorization: Bearer nb_team_...`) or a signed-in teammate with `team_id`.

    For `@csrf_exempt` write endpoints, pass `enforce_csrf_for_session=True` so session-cookie requests
    still pass Django's CSRF verification while Bearer API keys remain exempt. Also enforces the team's
    Enterprise IP allowlist."""
    from django.middleware.csrf import CsrfViewMiddleware

    from apps.team import api_keys, auth_security, compliance

    raw_key = api_keys.extract_bearer_team_key(request)
    if raw_key:
        key, team, reason = api_keys.authenticate_team_api_key(request, required_scope=required_scope)
        if reason:
            return None, None, None, _failure(reason)
        if team.ip_allowlist and not compliance.is_ip_allowed(team, auth_security.extract_client_ip(request)):
            return None, None, None, _failure("ip_not_allowed")
        return team, key.created_by or team.owner, list(key.folder_ids or ()), None

    if not request.user.is_authenticated:
        return None, None, None, _failure("missing_api_key")
    if enforce_csrf_for_session:
        csrf_error = CsrfViewMiddleware(lambda req: None).process_view(request, lambda req: None, (), {})
        if csrf_error is not None:
            return None, None, None, _failure("csrf_failed")
    data = request.POST if request.method == "POST" else request.GET
    try:
        team_id = int(data.get("team_id", ""))
    except (TypeError, ValueError):
        return None, None, None, _failure("not_found")
    membership = _membership(get_user(request), team_id)
    if not membership:
        return None, None, None, _failure("not_found")
    if membership.team.ip_allowlist and not compliance.is_ip_allowed(
        membership.team, auth_security.extract_client_ip(request)
    ):
        return None, None, None, _failure("ip_not_allowed")
    return membership.team, membership.user, None, None


@csrf_exempt
@json.json_view
def integrations_hooks_list_view(request):
    """views.py: list Zapier/IFTTT/n8n REST hooks (session or Team API key)."""
    from apps.team import api_keys

    team, _, _, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    return {"code": 1, "hooks": api_keys.list_hooks(team)}


@csrf_exempt
@json.json_view
def integrations_hook_subscribe_view(request):
    """views.py: register a Zapier/IFTTT/n8n REST Hook (session or write-scoped Team API key)."""
    from apps.team import api_keys

    team, actor, _, err = _resolve_team_or_key(request, required_scope="write", enforce_csrf_for_session=True)
    if err:
        return err
    body = request.POST
    if not body and request.body:
        try:
            body = stdlib_json.loads(request.body.decode("utf-8"))
        except (TypeError, ValueError):
            body = {}
    hook, reason = api_keys.subscribe_hook(
        team,
        actor,
        body.get("platform", "zapier"),
        body.get("event", "new_story"),
        body.get("target_url", ""),
        folder_id=body.get("folder_id"),
        name=body.get("name", ""),
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "hook": hook, "hooks": api_keys.list_hooks(team)}


@csrf_exempt
@json.json_view
def integrations_hook_unsubscribe_view(request):
    """views.py: remove a Zapier/IFTTT/n8n REST Hook (session or write-scoped Team API key)."""
    from apps.team import api_keys

    team, actor, _, err = _resolve_team_or_key(request, required_scope="write", enforce_csrf_for_session=True)
    if err:
        return err
    body = request.POST
    if not body and request.body:
        try:
            body = stdlib_json.loads(request.body.decode("utf-8"))
        except (TypeError, ValueError):
            body = {}
    try:
        hook_id = int(body.get("hook_id", ""))
    except (TypeError, ValueError):
        return _failure("not_found")
    reason = api_keys.unsubscribe_hook(team, actor, hook_id)
    if reason:
        return _failure(reason)
    return {"code": 1, "hooks": api_keys.list_hooks(team)}


@csrf_exempt
@json.json_view
def integrations_triggers_stories_view(request):
    """views.py: Zapier / IFTTT / n8n polling trigger returning recent team folder stories."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    folder_id = None
    if request.GET.get("folder_id"):
        try:
            folder_id = int(request.GET["folder_id"])
        except ValueError:
            return _failure("not_found")
    rows, reason = api_keys.fetch_scoped_stories(
        team,
        scoped_fids=scoped_fids,
        folder_id=folder_id,
        limit=request.GET.get("limit", 25),
        since_unix=request.GET.get("since"),
        user_id=session_user_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "stories": rows}


def integrations_ms_teams_manifest_view(request):
    """views.py: download a ready-to-sideload Microsoft Teams App Manifest v1.17 JSON for this team."""
    from apps.team.channel_providers import build_ms_teams_app_manifest

    if not request.user.is_authenticated:
        return HttpResponseForbidden(gettext("Sign in to download the Microsoft Teams manifest."))
    try:
        team_id = int(request.GET.get("team_id", ""))
    except (TypeError, ValueError):
        return HttpResponseNotFound(gettext("Team not found."))
    membership = _membership(get_user(request), team_id)
    if not membership:
        return HttpResponseNotFound(gettext("Team not found."))
    manifest = build_ms_teams_app_manifest(membership.team)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", membership.team.name).strip("-").lower() or "team"
    response = HttpResponse(
        stdlib_json.dumps(manifest, indent=2),
        content_type="application/json; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="%s-ms-teams-manifest.json"' % slug
    add_never_cache_headers(response)
    return response


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def integrations_calendar_rotate_view(request):
    """views.py: rotate the team's live on-duty .ics / webcal calendar token."""
    from apps.team import calendar_feed

    membership = _membership(get_user(request), int(request.POST["team_id"]))
    if not membership:
        return _failure("not_found")
    info, reason = calendar_feed.rotate_calendar_token(membership)
    if reason:
        return _failure(reason)
    return {"code": 1, "calendar_feed": info}


def team_calendar_ics_view(request, token):
    """views.py: public live subscribing iCalendar (.ics) feed of a team's on-duty schedule (authenticated
    solely by high-entropy rotatable `calendar_token`)."""
    from apps.team import calendar_feed

    team = Team.objects.filter(calendar_token=token, status=Team.STATUS_ACTIVE).first()
    if not team:
        return HttpResponseNotFound("Calendar feed not found.")
    folder_id = None
    if request.GET.get("folder_id"):
        try:
            folder_id = int(request.GET["folder_id"])
        except ValueError:
            return HttpResponseNotFound("Folder not found.")
    try:
        days = int(request.GET.get("days") or calendar_feed.DEFAULT_CALENDAR_DAYS)
    except ValueError:
        days = calendar_feed.DEFAULT_CALENDAR_DAYS
    ics_text = calendar_feed.render_team_schedule_ics(team, folder_id=folder_id, days=days)
    response = HttpResponse(ics_text, content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = 'inline; filename="newsblur-on-duty.ics"'
    add_never_cache_headers(response)
    return response


# ---------------------------------------------------------------------------
# Team Agent / MCP / CLI REST v1 API (Team API Key Bearer OR Session auth)
# ---------------------------------------------------------------------------


@csrf_exempt
@json.json_view
def team_api_v1_folders_view(request):
    """views.py: list team folders visible to a Team API key (or signed-in teammate)."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    return {
        "code": 1,
        "team_id": team.pk,
        "team_name": team.name,
        "folders": api_keys.list_scoped_folders(team, scoped_fids=scoped_fids, user_id=session_user_id),
    }


@csrf_exempt
@json.json_view
def team_api_v1_stories_view(request):
    """views.py: list recent team stories with triage state for MCP/CLI agents."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    folder_id = None
    if request.GET.get("folder_id"):
        try:
            folder_id = int(request.GET["folder_id"])
        except ValueError:
            return _failure("not_found")
    rows, reason = api_keys.fetch_scoped_stories(
        team,
        scoped_fids=scoped_fids,
        folder_id=folder_id,
        limit=request.GET.get("limit", 25),
        since_unix=request.GET.get("since"),
        user_id=session_user_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "team_id": team.pk, "stories": rows}


@csrf_exempt
@json.json_view
def team_api_v1_triage_view(request):
    """views.py: triage a team story (status, must_read, claim, release, comment) via Team API key or MCP."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(
        request, required_scope="triage", enforce_csrf_for_session=True
    )
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    body = request.POST
    if not body and request.body:
        try:
            body = stdlib_json.loads(request.body.decode("utf-8"))
        except (TypeError, ValueError):
            body = {}
    res, reason = api_keys.triage_story_via_key(
        team,
        scoped_fids,
        body.get("story_hash", ""),
        body.get("action", ""),
        status_value=body.get("status"),
        comment_body=body.get("comment"),
        actor=actor,
        user_id=session_user_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, **res}


@csrf_exempt
@json.json_view
def team_api_v1_search_view(request):
    """views.py: search team archive & transcripts via Team API key or MCP."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    folder_id = None
    if request.GET.get("folder_id"):
        try:
            folder_id = int(request.GET["folder_id"])
        except ValueError:
            return _failure("not_found")
    rows, reason = api_keys.search_scoped_archive(
        team,
        scoped_fids,
        request.GET.get("q", ""),
        folder_id=folder_id,
        limit=request.GET.get("limit", 25),
        user_id=session_user_id,
    )
    if reason:
        return _failure(reason)
    return {"code": 1, "team_id": team.pk, "results": rows}


@csrf_exempt
@json.json_view
def team_api_v1_coverage_view(request):
    """views.py: return team on-duty coverage snapshot via Team API key or MCP."""
    from apps.team import api_keys

    team, actor, scoped_fids, err = _resolve_team_or_key(request, required_scope="read")
    if err:
        return err
    session_user_id = actor.pk if scoped_fids is None and actor else None
    return {
        "code": 1,
        **api_keys.get_team_coverage_snapshot(team, scoped_fids=scoped_fids, user_id=session_user_id),
    }
