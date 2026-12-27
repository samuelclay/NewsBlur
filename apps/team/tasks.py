"""Team tasks: invite emails, what joining does to a teammate's own plan, handing a team to a new owner, the hourly
upkeep of teammates' Premium Pro (apps/team/grants.py), the month's bill for a team's teammates
(apps/team/month_bill.py), the work a change to the team's folders leaves for after its commit, a teammate's visit
counted as the owner's, the marker rows of the team's notification rules (apps/team/notify_rules.py), the team's
story state and comments when a teammate's account or the team itself goes (apps/team/story_state.py,
apps/team/story_comments.py), and each team folder's daily time to first read (apps/team/folder_days.py)."""

import datetime

from django.contrib.auth.models import User
from django.db import transaction

from apps.profile.models import Profile
from apps.profile.tasks import CleanupUser, EmailStaffNotification
from apps.rss_feeds.models import Feed
from apps.team.folder_days import count_team_folder_days, teams_due_a_count
from apps.team.folders import active_seat, apply_path_moves, finish_left_path_moves
from apps.team.grants import (
    deactivate_team,
    own_subscription,
    send_former_owner_email,
    send_new_owner_email,
    send_team_plan_ended_email,
    send_team_welcome_email,
    send_transfer_requested_email,
    settle_own_plan_on_join,
)
from apps.team.lifecycle import clear_team_from_account, finish_left_parking, settle_parking
from apps.team.models import Team, TeamInvite, TeamProGrant, TeamReadUndo
from apps.team.move_to_team import finish_left_moves, finish_team_move
from apps.team.notify_rules import resync_notification_markers, sync_notification_markers
from apps.team.read_rows import finish_left_read_rows, settle_read_rows
from apps.team.renewals import stop_renewals_made_before
from apps.team.scim import end_owed_seats
from apps.team.search_indexing import index_team_sites
from apps.team.sites import set_up_team_sites
from apps.team.sso_connection import refresh_connections
from apps.team.sso_domains import recheck_team_domains, send_domain_email
from apps.team.sso_recovery import send_closed_sites
from apps.team.sso_sessions import end_long_sessions, sign_out_removed
from apps.team.state_move import finish_left_state_moves, run_state_move
from apps.team.story_comments import delete_team_comments, remove_comments_of
from apps.team.story_state import delete_team_story_state, release_teammate
from newsblur_web.celeryapp import app
from utils import log as logging


# tasks.py: one task per invite, queued once the invite has committed (Team.invite_by_email), so a failed send
# retries only its own recipient.
@app.task(
    name="email-team-invite", autoretry_for=(Exception,), retry_backoff=60, retry_kwargs={"max_retries": 3}
)
def SendTeamInviteEmail(invite_id):
    invite = TeamInvite.objects.select_related("team", "created_by").filter(pk=invite_id).first()
    # tasks.py: an invite revoked, used or expired before its turn in the queue isn't sent.
    if not invite or not invite.created_by or invite.refusal_reason():
        return
    invite.send_email()


# tasks.py: queued once a join commits (TeamInvite.accept), with the time of the join, so the Stripe and PayPal
# subscriptions it turns off are the ones made before it, and only while the grant this join made is still held.
# Turning off a renewal again is harmless, so a retry repeats the whole thing. A renewal Stripe or PayPal can't read
# or confirm is off, and any other error, is retried, and after the last retry staff are told instead of the
# teammate. subscription is the kind of plan read on the first try, kept through the retries.
@app.task(name="team-own-plan-on-join", bind=True, max_retries=3)
def SettleOwnPlanOnJoin(self, grant_id, joined_at, subscription=None):
    grant = TeamProGrant.objects.select_related("user", "member__team").filter(pk=grant_id).first()
    # tasks.py: a seat that ended before the task's turn released this grant, and whatever the person pays for
    # since is theirs to keep.
    if not grant or not grant.member:
        return
    user, team = grant.user, grant.member.team
    subscription = subscription or own_subscription(user)
    if not subscription:
        return
    problem = "a renewal that isn't confirmed off"
    try:
        if settle_own_plan_on_join(user, team, subscription, joined_at):
            return
    except Exception as e:
        # tasks.py: whatever went wrong, the person's renewal may still be on, so this never ends silently.
        logging.user(user, "~FRCouldn't settle own plan on joining a team: %r" % e)
        problem = repr(e)
    if self.request.retries < self.max_retries:
        raise self.retry(
            kwargs=dict(grant_id=grant_id, joined_at=joined_at, subscription=subscription),
            countdown=60 * 2**self.request.retries,
        )
    EmailStaffNotification.delay(
        event_type="team_own_plan_unconfirmed",
        subject="Own renewal not confirmed off after joining a team: %s" % user.username,
        body="%s joined %s, which covers Premium Pro, but their own %s renewal could not be confirmed off (%s). "
        "They were not emailed about their own plan." % (user.username, team.name, subscription, problem),
    )


# tasks.py: queued once a Stripe subscription starts billing a team (apps/team/stripe_billing.py), with when it was
# paid for, its id as kept_id and credit_unused, or once a hand over has settled the old owner's subscription
# (apps/team/billing.py settle_former_owners_plan), with when the team changed hands. The account's Stripe and PayPal
# subscriptions made before then, apart from kept_id, stop renewing, and with credit_unused a Stripe one ends at once
# with its unused part credited (apps/team/renewals.py). One Stripe or PayPal can't stop or confirm stopped is
# retried, and after the last retry staff are told, since the account would otherwise pay twice.
@app.task(name="team-stop-renewals-made-before", bind=True, max_retries=3)
def StopRenewalsMadeBefore(self, user_id, started_at, kept_id=None, credit_unused=False):
    user = User.objects.filter(pk=user_id).first()
    if not user:
        return
    problem = "a renewal that isn't confirmed off"
    try:
        if stop_renewals_made_before(user, started_at, kept_id, credit_unused):
            return
    except Exception as e:
        logging.user(user, "~FRCouldn't stop renewals made before a team subscription: %r" % e)
        problem = repr(e)
    if self.request.retries < self.max_retries:
        raise self.retry(
            kwargs=dict(user_id=user_id, started_at=started_at, kept_id=kept_id, credit_unused=credit_unused),
            countdown=60 * 2**self.request.retries,
        )
    EmailStaffNotification.delay(
        event_type="team_renewal_unconfirmed",
        subject="Renewal not confirmed off after a team billing change: %s" % user.username,
        body="%s changed how their team is billed through a subscription that started at %s, but their Stripe or "
        "PayPal subscriptions made before it could not be confirmed off (%s), so they may pay twice."
        % (user.username, datetime.datetime.fromtimestamp(started_at), problem),
    )


# tasks.py: one task per teammate, queued once a lapse has committed (apps/team/grants.py deactivate_team), so a
# failed send retries only its own recipient.
@app.task(
    name="email-team-plan-ended",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamPlanEnded(user_id, team_id, plan):
    user = User.objects.filter(pk=user_id).first()
    team = Team.objects.filter(pk=team_id).first()
    # tasks.py: a payment that brought the team back before this email's turn makes it untrue.
    if not user or not team or team.status != Team.STATUS_INACTIVE:
        return
    send_team_plan_ended_email(user, team, plan)


# tasks.py: one task for each of the team's owner and managers, queued once the pause of a team channel has committed
# (apps/team/channel_posts.py), so a failed send retries only its own recipient.
@app.task(
    name="email-team-channel-paused",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamChannelPaused(channel_id, user_id):
    # tasks.py: channel_posts.py queues this task, so it loads when the task runs rather than with this module.
    from apps.team.channel_posts import send_channel_paused_email

    send_channel_paused_email(channel_id, user_id)


# tasks.py: one task for each of the team's owner and managers, queued once Slack's revocation of a workspace has
# committed (apps/team/slack_edits.py revoke_workspace): one email for the workspace, never one for each channel.
@app.task(
    name="email-team-slack-removed",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamSlackRemoved(workspace_id, user_id):
    # tasks.py: slack_edits.py queues this task, so it loads when the task runs rather than with this module.
    from apps.team.slack_edits import send_slack_removed_email

    send_slack_removed_email(workspace_id, user_id)


# tasks.py: what Slack's app_uninstalled or tokens_revoked event does, queued by apps/team/views.py
# channel_slack_events once the request is verified, so Slack gets its answer at once.
@app.task(name="team-slack-revoked")
def SlackWorkspaceRevoked(slack_team_id, bot_user_ids=None):
    from apps.team.slack_edits import revoke_from_event

    revoke_from_event(slack_team_id, bot_user_ids)


# tasks.py: queued once the first payment for a team has committed (apps/team/billing.py).
@app.task(
    name="email-team-welcome", autoretry_for=(Exception,), retry_backoff=60, retry_kwargs={"max_retries": 3}
)
def EmailTeamWelcome(team_id):
    team = Team.objects.select_related("owner").filter(pk=team_id).first()
    if not team or not team.owner:
        return
    send_team_welcome_email(team)


# tasks.py: queued once a request to hand a team over has committed (Team.request_transfer). One replaced, ended or
# run out before its turn isn't sent.
@app.task(
    name="email-team-transfer-requested",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamTransferRequested(team_id, pending_owner_id):
    team = Team.objects.select_related("owner", "pending_owner").filter(pk=team_id).first()
    if not team or not team.owner or not team.pending_owner:
        return
    if team.pending_owner_id != pending_owner_id or not team.transfer_waits_for(team.pending_owner):
        return
    send_transfer_requested_email(team)


# tasks.py: queued once a team has changed hands (apps/team/billing.py _hand_over), for its old owner, with the
# subscription that billed the team until then. Never retried by Celery: a refund Stripe failed before anything went
# back waits in its record for the hourly TeamProGrants, and only the run that claims that record asks Stripe, so it
# can't be made twice. The old owner is emailed what happened to that subscription once it is settled.
@app.task(name="team-settle-hand-over")
def SettleHandOver(team_id, user_id, provider, reference, handed_over_at):
    # tasks.py: apps/team/billing.py imports this module.
    from apps.team.billing import settle_former_owners_plan

    team = Team.objects.select_related("owner").filter(pk=team_id).first()
    user = User.objects.filter(pk=user_id).first()
    if not team or not user:
        return
    handed_over_at = datetime.datetime.fromtimestamp(handed_over_at)
    settle_former_owners_plan(user, team, provider, reference, handed_over_at)


# tasks.py: queued by apps/team/billing.py once a hand over is settled, with the dollars refunded to the old owner's
# card and put back on their Stripe balance as credit, either None when there was none.
@app.task(
    name="email-team-former-owner",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamFormerOwner(team_id, user_id, provider, refund=None, credit=None):
    team = Team.objects.select_related("owner").filter(pk=team_id).first()
    user = User.objects.filter(pk=user_id).first()
    if not team or not team.owner or not user:
        return
    send_former_owner_email(user, team, provider, refund, credit)


# tasks.py: queued once a team has changed hands (apps/team/billing.py _hand_over).
@app.task(
    name="email-team-new-owner", autoretry_for=(Exception,), retry_backoff=60, retry_kwargs={"max_retries": 3}
)
def EmailTeamNewOwner(team_id, user_id, former_owner_id):
    team = Team.objects.select_related("owner").filter(pk=team_id).first()
    # tasks.py: a team handed on again before this email's turn isn't theirs to be told about.
    if not team or team.owner_id != user_id:
        return
    send_new_owner_email(team, User.objects.filter(pk=former_owner_id).first())


@app.task(name="team-pro-grants")
def TeamProGrants():
    now = datetime.datetime.now()

    # tasks.py: a team lapses a day after its paid period ends without a payment, when it has no paid period and
    # isn't a comp, or when its owner's account was deleted (Team.owner is SET_NULL) and nobody pays for it.
    lapsed_teams = Team.objects.filter(Team.lapsed(now), status=Team.STATUS_ACTIVE)
    for team in lapsed_teams:
        logging.debug(" ---> Team %s lapsed, ending its teammates' Premium Pro" % team)
        deactivate_team(team, lapsed_at=now)

    # tasks.py: a request to hand a team over that its teammate didn't take up in time ends.
    for team in Team.transfers_run_out(now):
        team.expire_transfer(now)

    # tasks.py: a change to a teammate's own plan already under way when they join (PremiumExpire in
    # apps/profile/tasks.py ending a trial it loaded before the join, a payment webhook mid activation) writes
    # the plan it loaded over the Pro the join set, so Pro is put back on everyone holding a grant. Each profile is
    # locked before its grant is read, the order release_team_pro takes them in, so a profile whose grant was
    # released meanwhile keeps the plan the release wrote.
    pro_flags = TeamProGrant.TIER_FLAGS[TeamProGrant.TIER_PRO]
    overwritten = Profile.objects.filter(user__team_pro_grant__isnull=False).exclude(**pro_flags)
    restored = 0
    for profile_id in list(overwritten.values_list("pk", flat=True)):
        with transaction.atomic():
            profile = Profile.objects.select_for_update().filter(pk=profile_id).first()
            if profile and TeamProGrant.objects.filter(user_id=profile.user_id).exists():
                restored += Profile.objects.filter(pk=profile_id).exclude(**pro_flags).update(**pro_flags)
    if restored:
        logging.debug(" ---> Put team Premium Pro back on %s overwritten profiles" % restored)

    # tasks.py: a bulk read of team sites can be undone for 7 days (apps/team/reads.py), and its record goes after.
    TeamReadUndo.objects.filter(expire_date__lte=now).delete()

    # tasks.py: so can a Reorganize with AI apply of the team's folders, and its record goes after too, before the work
    # left on the records still kept is queued again below (apps/team/reorganize.py, imported here as SetUpTeamSites
    # imports it).
    from apps.team.reorganize import delete_expired_reorganizations

    delete_expired_reorganizations(now)

    # tasks.py: a lapse's or a revival's sites still waiting to be set aside or brought back some minutes after the
    # last step lost their task (apps/team/lifecycle.py).
    finish_left_parking(now)

    # tasks.py: a hand over's move of the team's state that no batch has moved on for some minutes lost its task
    # (apps/team/state_move.py).
    finish_left_state_moves(now)

    # tasks.py: teammates' own read states still waiting to start or end some minutes after the last step lost their
    # task (apps/team/read_rows.py).
    finish_left_read_rows(now)

    # tasks.py: the recounts and setup a Reorganize with AI apply or undo of the team's folders left for after its
    # commit, still on its record some minutes after, which a broker refused or a process that ended never queued
    # (apps/team/reorganize.py), imported here as SetUpTeamSites imports it.
    from apps.team.reorganize import finish_left_reorganization_work

    finish_left_reorganization_work(now)

    # tasks.py: a span of a team's billing still open a while after it ended, whose renewal draft was charged without
    # its teammates, is billed on an invoice of its own (apps/team/month_bill.py). It imports this module.
    from apps.team.month_bill import bill_spans_left_open, tell_staff_of_failed_spans

    bill_spans_left_open()
    # tasks.py: and staff hear of a span Stripe would never bill whose notice couldn't be queued when it failed.
    tell_staff_of_failed_spans()

    # tasks.py: a plan of an owner's own that ended as credit when their team began billing has its payment rows ended
    # where it ended, when Stripe couldn't be read at the time (apps/team/payments.py). It imports this module.
    from apps.team.payments import settle_own_plan_credits_left

    settle_own_plan_credits_left()

    # tasks.py: a hand over's refund Stripe failed before anything went back is tried again, until a day from the hand
    # over, when staff are told (apps/team/billing.py). It imports this module.
    from apps.team.billing import retry_hand_over_refunds

    retry_hand_over_refunds()

    # tasks.py: a team subscription whose charge staff refunded the unused share of is stopped from renewing again,
    # until Stripe confirms it won't (apps/team/stripe_billing.py). It imports this module.
    from apps.team.stripe_billing import stop_share_refund_renewals

    stop_share_refund_renewals()

    # tasks.py: once a newer rate version is offered, each team's owner is emailed about it once, and the team's base
    # moves to its price in the month before it starts for them (apps/team/rate_changes.py). It imports this module.
    from apps.team.rate_changes import move_teams_to_offered_rates

    move_teams_to_offered_rates()


# tasks.py: queued five minutes after Stripe opens a team subscription's renewal draft on the 1st, with that draft, so
# every read recorded before midnight has committed; five minutes after a team subscription ends or a hand over is
# settled, without one; and by the hourly TeamProGrants for a span still open two hours after it ended
# (apps/team/month_bill.py). It bills each ended span still open once, under the span's row lock, and one Stripe
# can't bill stays open for the next hour's TeamProGrants, so Celery never retries it.
@app.task(name="team-bill-month")
def BillTeamMonth(subscription_id, invoice_id=None):
    # tasks.py: apps/team/month_bill.py imports this module.
    from apps.team.month_bill import bill_ended_spans

    bill_ended_spans(subscription_id, invoice_id)


# tasks.py: queued once a seat's end commits (apps/team/lifecycle.py seat_ended). Clearing again what is already gone
# finds nothing, so a retry repeats it.
@app.task(
    name="team-clear-seat",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def ClearTeamFromAccount(team_id, user_id, root_title):
    clear_team_from_account(team_id, user_id, root_title)


# tasks.py: queued once the deletion of the account of someone who holds or held a seat on the team commits
# (apps/team/lifecycle.py end_seat_with_account): their claims and the assignments to them go, and their comments are
# removed. A claim, an assignment or a comment already gone is found no more, so a retry repeats it.
@app.task(
    name="team-release-story-state",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def ReleaseTeamStoryState(team_id, user_id):
    release_teammate(team_id, user_id)
    remove_comments_of(team_id, user_id)


# tasks.py: queued once a team's deletion with its owner's account commits (apps/team/lifecycle.py
# end_team_with_owner): its story state and its comments go. Deleting again what is gone finds nothing, so a retry
# repeats it.
@app.task(
    name="team-delete-story-state",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def DeleteTeamStoryState(team_id):
    delete_team_story_state(team_id)
    delete_team_comments(team_id)


# tasks.py: queued once a lapse or a revival commits (apps/team/lifecycle.py), and by the hourly TeamProGrants for one
# whose task was lost. Each batch commits on its own and reads the team's status again, so a retry carries on from the
# batch that failed.
@app.task(
    name="team-settle-parking",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def SettleTeamParking(team_id):
    settle_parking(team_id)


# tasks.py: queued once a change that starts or ends teammates' own read states of team sites in read receipts and
# personal folders commits (apps/team/read_rows.py settle_read_rows_on_commit), by itself a short while after it joined
# own read states to the team's for its catch up (catching_up), and by the hourly TeamProGrants for one whose task was
# lost. Each step commits on its own and does only what the team's folders still call for, so a retry carries on from
# the step that failed.
@app.task(
    name="team-settle-read-rows",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def SettleTeamReadRows(team_id, catching_up=False):
    settle_read_rows(team_id, catching_up=catching_up)


# tasks.py: queued once a team's hand over commits (apps/team/state_move.py start_state_move), again for the move's
# finish a short while after its flip, and by the hourly TeamProGrants for a move nothing has moved on. Each batch
# commits on its own and can be done again, so a retry carries on from the batch that failed, and a run that finds
# another running for the team leaves the move to it.
@app.task(
    name="team-move-state",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 5},
)
def MoveTeamState(team_id):
    run_state_move(team_id)


# tasks.py: queued once a rename or move of a team folder, or of the team, commits (apps/team/folders.py
# move_paths_on_commit), and by FinishTeamPathMoves for a team whose moves a crash left waiting. It applies every path
# move the team has waiting, oldest first, so they land in the order they were made however many of these run at once
# (apply_path_moves). Each account's move takes that account's classifier lock and never the team row lock. A move
# that fails stays first in line, and moving again what has already moved finds nothing at the old place, so a retry
# starts again from it.
@app.task(
    name="team-move-folder-paths",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def MoveTeamFolderPaths(team_id):
    apply_path_moves(team_id)


# tasks.py: hourly. A team folder's path move still waiting some minutes after its commit lost its task to a crash
# between the commit and the queue, or ran out of retries, and its team's moves are queued again here.
@app.task(name="team-finish-path-moves")
def FinishTeamPathMoves():
    finish_left_path_moves()


# tasks.py: queued once a change that took sites out of the team's folders commits (apps/team/sites.py sites_left),
# one task for each batch of the sites whose owner subscription ended, so a big folder's recounts stay off the web
# worker. Counting a site again is harmless, so a retry repeats the whole batch, and a site deleted since is skipped.
@app.task(
    name="team-recount-sites",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def RecountTeamSites(feed_ids):
    for feed in Feed.objects.filter(pk__in=feed_ids):
        feed.count_subscribers()


# tasks.py: queued once a Reorganize with AI apply of the team's folders, or its undo, commits with sites whose owner
# subscription started, and again by the hourly TeamProGrants while that setup is still left on its record
# (apps/team/reorganize.py queue_left_work), so the change's request waits on no fetch and no setup. It takes the
# sites off the record one at a time, each just before it is set up (take_left_set_up), so two queued for one record
# set each site up once between them, and a worker that ends leaves the sites after the one in hand on the record for
# the hourly task: counting a site as trending twice would count it twice, which is also why a failure is not
# retried, as MaintainFeedSubscriptions (apps/reader/tasks.py) isn't. Each stale site is queued for its fetch rather
# than fetched here.
@app.task(name="team-set-up-sites")
def SetUpTeamSites(reorganization_id):
    # tasks.py: imported here, since apps/team/reorganize.py brings in all of apps/reorganize, which no other team
    # task needs.
    from apps.team.reorganize import take_left_set_up

    while True:
        started = take_left_set_up(reorganization_id)
        if started is None:
            return
        set_up_team_sites([started], fetch_now=False)


# tasks.py: queued once a change that adds sites to the team, or lets someone see more of them, commits
# (apps/team/search_indexing.py index_search_on_commit). It queues the indexing of the team's sites that someone who
# sees them searches and nobody has indexed, a few sites to a task on the search indexer's queue, so a change of a
# team of thousands of sites queues one task from its request. Asking again is harmless, so a retry repeats it all.
@app.task(
    name="team-index-sites-for-search",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def IndexTeamSitesForSearch(team_id):
    index_team_sites(team_id)


# tasks.py: queued when someone with Premium Pro comes back after an hour away (apps/profile/middleware.py
# LastSeenMiddleware). Team sites are the owner's subscriptions, which the feed fetcher refreshes and recounts, and
# fetches as often as their followers are seen, only while the owner has been seen lately (utils/feed_fetcher.py,
# apps/profile/models.py count_all_feed_subscribers_for_user). So a teammate's visit counts as the owner's: their
# last seen moves forward and their account gets the upkeep a visit of theirs would, at most once an hour however
# many teammates come back, and not at all while the owner is around themselves.
@app.task(name="team-owner-seen")
def TeamOwnerSeen(user_id, away_seconds=None):
    seat = active_seat(user_id)
    if not seat:
        return
    if away_seconds is not None:
        from apps.team.while_away import record_away_return

        record_away_return(seat, away_seconds)
    # tasks.py: the account holding the team's sites, the previous owner's while a hand over moves them
    # (apps/team/state_move.py).
    owner_id = seat.team.state_holder_id
    if owner_id == user_id:
        return
    now = datetime.datetime.utcnow()
    hour_ago = now - datetime.timedelta(minutes=60)
    if Profile.objects.filter(user_id=owner_id, last_seen_on__lt=hour_ago).update(last_seen_on=now):
        CleanupUser(user_id=owner_id)


# tasks.py: queued once a Move to team handing over more than a few sites commits (apps/team/move_to_team.py), or one
# whose finish failed or left a site waiting in the request, and by FinishTeamMoves for one left unfinished. Each step
# finds what has already moved gone from where it was, so a retry repeats the whole move. A site whose read state
# keeps changing while it is handed over waits in its TeamMove for the hourly FinishTeamMoves.
@app.task(
    name="team-finish-move",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def FinishTeamMove(move_id):
    finish_team_move(move_id)


# tasks.py: hourly. A Move to team still unfinished some minutes after its commit lost its task to a crash between the
# commit and the queue, ran out of retries, or left a site whose read state kept changing, and is queued again here.
@app.task(name="team-finish-moves")
def FinishTeamMoves():
    finish_left_moves()


# tasks.py: queued once a change to a team's notification rules, or to its folders or who is on it while it has had a
# rule, commits (apps/team/notify_rules.py queue_marker_sync). A sync makes the team's markers the sites its rules
# cover, so a retry repeats it all.
@app.task(
    name="team-sync-notification-markers",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def SyncTeamNotificationMarkers(team_id):
    sync_notification_markers(team_id)


# tasks.py: hourly. Queues the marker sync of every team with rules or markers, for markers a sync lost to a crash
# left out or left behind (apps/team/notify_rules.py resync_notification_markers).
@app.task(name="team-resync-notification-markers")
def ResyncTeamNotificationMarkers():
    resync_notification_markers()


# tasks.py: hourly. Queues the count of each active team whose owner's clock has passed 3 AM two days after the last
# day it counted (apps/team/folder_days.py teams_due_a_count), one task per team.
@app.task(name="team-folder-days")
def TeamFolderDays():
    for team_id in teams_due_a_count():
        CountTeamFolderDays.delay(team_id=team_id)


# tasks.py: queued by the hourly TeamFolderDays. Counts each team folder's days due, up to seven, into its rows
# (apps/team/folder_days.py count_team_folder_days). A row already there is kept, so a count queued twice writes each
# once, and a count that fails leaves the team due, for the next hour's TeamFolderDays to queue again.
@app.task(name="team-count-folder-days")
def CountTeamFolderDays(team_id):
    count_team_folder_days(team_id)


# tasks.py: daily. Looks again for the DNS record of every verified domain of an active Premium Team Enterprise team,
# one lookup each (apps/team/sso_domains.py recheck_team_domains): a domain whose record went missing emails its
# owner once, and loses its verification once the record has been missing for 7 days.
@app.task(name="team-recheck-domains")
def RecheckTeamDomains():
    recheck_team_domains()


# tasks.py: one task for each email about a team's domain, queued once the daily check's change to the domain has
# committed (apps/team/sso_domains.py), so a failed send retries only itself. event is "failing" or "lost".
@app.task(
    name="email-team-domain-problem",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def EmailTeamDomainProblem(domain_id, event):
    send_domain_email(domain_id, event)


# tasks.py: daily. Reads again the settings of every identity provider an active Premium Team Enterprise team saved
# (apps/team/sso_connection.py refresh_connections): a provider whose settings can't be read keeps the last good ones
# and is marked as failing its check, which Activity says once, when it starts and when it ends.
@app.task(name="team-refresh-sso-metadata")
def RefreshTeamSSOMetadata():
    refresh_connections()


# tasks.py: every ten minutes. Ends the sessions of each teammate of an active Premium Team Enterprise team that set a
# session length limit, where a session signed in longer ago than the limit (apps/team/sso_sessions.py
# end_long_sessions). A team with no limit costs nothing.
@app.task(name="team-end-long-sessions")
def EndLongTeamSessions():
    end_long_sessions()


# tasks.py: every ten minutes. Ends each seat a deactivation in a Premium Team Enterprise team's directory still owes,
# one whose removal couldn't happen when the directory turned the person off (apps/team/scim.py end_owed_seats). A
# team without SCIM on costs nothing.
@app.task(name="team-end-owed-directory-seats")
def EndOwedDirectorySeats():
    end_owed_seats()


# tasks.py: queued by a removal that signs its teammate out (apps/team/sso_sessions.py), with the steps the session
# server or the database failed when the removal committed and that moment, ended_at. Each step ends only what was
# signed in or granted before ended_at, so a retry, however late, leaves a session the person signed in to since. A
# step that fails again is retried with backoff, alone, and after the last retry staff are told by the account's id.
@app.task(name="team-sign-out-removed-teammate", bind=True, max_retries=8)
def SignOutRemovedTeammate(self, user_id, team_id, ended_at, steps):
    failed = sign_out_removed(user_id, team_id, ended_at, steps)
    if not failed:
        return
    if self.request.retries < self.max_retries:
        raise self.retry(
            kwargs=dict(user_id=user_id, team_id=team_id, ended_at=ended_at, steps=failed),
            countdown=60 * 2**self.request.retries,
        )
    EmailStaffNotification.delay(
        event_type="team_sign_out_unfinished",
        subject="Removed teammate not fully signed out: user %s" % user_id,
        body="User %s was removed from team %s, but after every retry these steps of signing them out didn't finish: "
        "%s." % (user_id, team_id, ", ".join(failed)),
    )


# tasks.py: queued once a closed account's person asked for its sites from a door where they just proved it, or once
# staff sent them (apps/team/sso_recovery.py ask_for_sites, staff_send_closed_sites). Only the account's id and, for
# staff's, the cache key of the address staff typed ride here, never an address. A send that fails is retried; for the
# person's own asking, an ask already sent is never sent again (ask_for_sites allows one ask a day).
@app.task(
    name="team-export-closed-account",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def ExportClosedAccount(user_id, staff_key=None):
    send_closed_sites(user_id, staff_key=staff_key)


# tasks.py: queued when a teammate is mentioned in a comment, sent/assigned a story, a manager flags a must read, or
# a schedule/alert event fires (apps/team/notices.py). Re-checks seat, Time off (Q8), and visibility at delivery time
# and deduplicates by dedup_key so a retry never double-notifies.
@app.task(
    name="team-send-notice",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def SendTeamNotice(
    team_id,
    recipient_id,
    actor_id=None,
    kind=None,
    story_hash=None,
    story_feed_id=None,
    text="",
    due=None,
    comment_id=None,
    private_story=False,
    dedup_key=None,
    folder_id=None,
    extra=None,
):
    from apps.team.notices import send_team_notice

    return send_team_notice(
        team_id=team_id,
        recipient_id=recipient_id,
        actor_id=actor_id,
        kind=kind,
        story_hash=story_hash,
        story_feed_id=story_feed_id,
        text=text,
        due=due,
        comment_id=comment_id,
        private_story=private_story,
        dedup_key=dedup_key,
        folder_id=folder_id,
        extra=extra,
    )


# tasks.py: every five minutes. Starts and ends Time off in each person's local timezone and announces regular
# rotation turns (apps/team/time_off.py run_team_schedules). Skips teams that have never used schedules.
@app.task(name="team-schedules")
def TeamSchedules():
    from apps.team.time_off import run_team_schedules

    return run_team_schedules()


# tasks.py: every minute. Checks due unread-story escalations (apps/team/escalation.py process_due_escalations).
# One Redis call when nothing is due.
@app.task(name="team-escalations")
def TeamEscalations():
    from apps.team.escalation import process_due_escalations

    return process_due_escalations()


# tasks.py: hourly. Checks each active team at 9 AM in its owner's timezone for folders unread for coverage_stale_days
# and alerts once per unread episode (apps/team/unread_alerts.py run_unread_folder_alerts).
@app.task(name="team-unread-alerts")
def TeamUnreadAlerts():
    from apps.team.unread_alerts import run_unread_folder_alerts

    return run_unread_folder_alerts()


# tasks.py: hourly. Sends the weekly coverage report email on Friday at 4 PM in each recipient's local timezone
# (apps/team/coverage_report.py run_coverage_reports, Q12).
@app.task(name="team-coverage-reports")
def TeamCoverageReports():
    from apps.team.coverage_report import run_coverage_reports

    return run_coverage_reports()


# tasks.py: queued when a comment mentions teammates, posting a mention line naming their NewsBlur usernames to any
# active Slack channel linked to a notification rule covering the story's site (apps/team/slack_posts.py).
@app.task(
    name="team-post-slack-mention",
    autoretry_for=(Exception,),
    retry_backoff=60,
    retry_kwargs={"max_retries": 3},
)
def PostTeamSlackMention(
    team_id,
    actor_id,
    recipient_ids,
    story_hash,
    story_feed_id,
    comment_id,
    comment_text="",
):
    from apps.team.slack_posts import post_mention_to_channels

    return post_mention_to_channels(
        team_id=team_id,
        actor_id=actor_id,
        recipient_ids=recipient_ids,
        story_hash=story_hash,
        story_feed_id=story_feed_id,
        comment_id=comment_id,
        comment_text=comment_text,
    )


# tasks.py: every 6 hours. Checks every active team's feeds for >=24h exceptions or unusual silence and alerts once
# per outage, auto-resolving recovered feeds (apps/team/broken_feeds.py).
@app.task(name="team-broken-feeds")
def CheckTeamBrokenFeeds():
    from apps.team.broken_feeds import check_team_broken_feeds

    total = {"alerted": 0, "resolved": 0}
    teams = Team.objects.filter(status=Team.STATUS_ACTIVE, owner__isnull=False).exclude(
        broken_feed_alerts=False
    )
    for team in teams.iterator():
        res = check_team_broken_feeds(team)
        total["alerted"] += res["alerted"]
        total["resolved"] += res["resolved"]
    return total


# tasks.py: daily. Prunes channel delivery log rows older than 14 days (apps/team/channel_providers.py).
@app.task(name="team-prune-channel-deliveries")
def PruneTeamChannelDeliveries():
    from apps.team.channel_providers import prune_old_deliveries

    return prune_old_deliveries()


# tasks.py: every 15 minutes. Sends scheduled email digests for active teams when due in their timezone
# (apps/team/digests.py).
@app.task(name="team-send-digests")
def SendDueTeamDigests():
    from apps.team.digests import due_digests_sweep

    return due_digests_sweep()


# tasks.py: every 30 minutes. Generates daily AI team briefings for active teams at their configured hour
# (apps/team/team_briefing.py).
@app.task(name="team-daily-briefings")
def GenerateDueTeamBriefings():
    from apps.team.team_briefing import generate_due_team_briefings

    return generate_due_team_briefings()


# tasks.py: every 30 minutes. Finds due page change watchers on active teams in the DB and enqueues one
# CheckTeamPageWatcher task per due watcher (apps/team/page_watchers.py).
@app.task(name="team-page-watchers")
def CheckTeamPageWatchers():
    from apps.team.page_watchers import check_due_page_watchers

    return check_due_page_watchers()


# tasks.py: queued per due watcher by CheckTeamPageWatchers (apps/team/page_watchers.py) so a slow page
# never starves other watchers inside the sweep task.
@app.task(name="team-page-watcher-check")
def CheckTeamPageWatcher(watcher_id):
    from apps.team.models import TeamPageWatcher
    from apps.team.page_watchers import check_page_watcher

    watcher = (
        TeamPageWatcher.objects.select_related("team", "team_folder", "feed")
        .filter(
            pk=watcher_id,
            enabled=True,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .first()
    )
    if not watcher:
        return None
    return check_page_watcher(watcher)


# tasks.py: queued by apps/team/media_sources.py queue_transcription so media downloads and Whisper
# transcription run asynchronously outside web workers.
@app.task(name="team-transcribe-media")
def TranscribeTeamMedia(
    team_id,
    actor_id,
    story_hash,
    feed_id,
    story_title="",
    story_permalink="",
    media_kind="",
    media_url="",
    duration_seconds=0,
):
    from apps.team.media_sources import run_transcription

    return run_transcription(
        team_id=team_id,
        actor_id=actor_id,
        story_hash=story_hash,
        feed_id=feed_id,
        story_title=story_title,
        story_permalink=story_permalink,
        media_kind=media_kind,
        media_url=media_url,
        duration_seconds=duration_seconds,
    )


# tasks.py: daily. Enforces configured data retention policies on active Premium Team Enterprise teams
# (apps/team/compliance.py).
@app.task(name="team-enforce-retention")
def EnforceTeamDataRetention():
    from apps.team.compliance import enforce_all_teams_retention

    return enforce_all_teams_retention()


# tasks.py: queued by apps/team/api_keys.py queue_automation_hooks so outbound Zapier/IFTTT/n8n REST hooks
# run asynchronously off web and feed-fetch workers.
@app.task(name="team-dispatch-automation-hooks")
def DispatchTeamAutomationHooks(team_id, event, payload, folder_id=None, dedup_key=None):
    from apps.team.api_keys import dispatch_automation_hooks

    return dispatch_automation_hooks(
        team_id,
        event,
        payload,
        folder_id=folder_id,
        dedup_key=dedup_key,
    )
