"""Team billing: where a confirmed payment for a team plan lands, a Stripe payment (apps/team/stripe_billing.py) or a
staff comp. The team is its owner's account, so a team plan is a plan on the owner's own Profile (apps/team/models.py
Team)."""

import datetime
from typing import NamedTuple, Optional

import stripe
from django.db import transaction
from django.db.models import F
from django.utils.translation import gettext

from apps.profile.models import PaymentHistory, Profile
from apps.profile.tasks import EmailStaffNotification, EmailStaffPremiumUpgrade
from apps.team import months, rates
from apps.team.grants import (
    activate_team,
    deactivate_team,
    grant_team_pro,
    release_team_pro,
    seat_grant_for_former_owner,
)
from apps.team.models import (
    Team,
    TeamActivity,
    TeamBillingMonth,
    TeamHandOverRefund,
    TeamMember,
    TeamProGrant,
    TeamRateAgreement,
)
from apps.team.month_bill import queue_month_bill
from apps.team.state_move import start_state_move
from apps.team.tasks import (
    EmailTeamFormerOwner,
    EmailTeamNewOwner,
    EmailTeamWelcome,
    SettleHandOver,
    StopRenewalsMadeBefore,
)
from utils import log as logging
from utils.languages import account_translation

# billing.py: the columns that say which rate version the team is billed at in each month (apps/team/rates.py
# rates_in_force), which a payment that moves its billing to a new subscription writes (_start_rate_version).
RATE_VERSION_FIELDS = (
    "rate_version",
    "rate_notice_version",
    "rate_notice_date",
    "rate_change_month",
    "rate_price_moved_date",
)
# billing.py: how long after a hand over a refund Stripe failed before anything went back is tried again each hour,
# before staff are told and settle it by hand (retry_hand_over_refunds).
HAND_OVER_REFUND_TRIED_FOR = datetime.timedelta(days=1)
# billing.py: a try at a hand over's refund takes seconds, so one claimed this long ago without an outcome stopped part
# way, as when its worker restarted, and what it gave back is unknown.
HAND_OVER_REFUND_STOPPED_AFTER = datetime.timedelta(hours=1)


class TeamPayment(NamedTuple):
    """What record_team_payment did. reason is None when the payment was applied, and otherwise says why it
    changed nothing or only part: "on_team", "no_paid_through", "no_paid_at", "comped", "lapsed" or "ended".
    """

    team: Optional[Team]
    reason: Optional[str] = None
    created: bool = False
    reactivated: bool = False


def record_team_payment(
    user,
    plan,
    provider,
    paid_through,
    reference,
    paid_at,
    replaces_own_plan=False,
    rate_agreement_id=None,
    paid_from=None,
    charge_id=None,
):
    """Apply a payment for a team plan that the provider has confirmed. Stripe and staff comps call this, for the
    first purchase and for every renewal, and calling it again for the same payment changes nothing more.

    The buyer's team is started on the first payment, with a default name the owner is then asked to replace,
    and comes back if it had lapsed. The plan, provider and reference are the newest payment's, so a team paid
    for by two subscriptions is billed by the newest purchase, and staff are told. The owner holds Premium Pro
    through a team grant, without Profile.activate_pro's emails (_give_owner_pro).

    reference is the provider's id that stays the same across renewals: the Stripe subscription id, or the
    owner's username for a comp.

    paid_at is when the provider says this payment was made: the paid time of a Stripe invoice. It decides which
    payment is newest, so an older one arriving late or again can't change the plan, provider or reference a
    newer one set. Staff comps pass the moment they are made.

    paid_through only moves forward. A paid provider has to give one, or the payment changes nothing and staff
    are told. Only provider "comp" with an empty paid_through makes a team never lapse, and a team comped that
    way stays comped: a later payment from any provider changes nothing on it, and staff are told when a
    provider charged for it.

    A payment that leaves the team's paid period lapsed by Team.lapsed's rule is recorded on a team that exists,
    but starts no team, brings none back and gives no one Pro.

    replaces_own_plan is True when this purchase replaced a plan the owner paid for on their own with the same
    provider and credited what was left of it: a Stripe plan of their own that ends once the team's payment lands,
    its unused part a credit on their Stripe balance (apps/team/stripe_billing.py sync_stripe_event). The owner then
    has no plan of their own to go back to when the team ends.

    rate_agreement_id names the agreement to the rates and a maximum team size made before the checkout this payment
    came from (apps/team/models.py TeamRateAgreement). The first payment that names it links it to the team and sets
    the team's size (_link_rate_agreement).

    paid_from is when the period the payment paid for began, the start of a Stripe subscription's current period, or
    else paid_at. Each Stripe payment that bills the team opens the span of the calendar month in UTC its period began
    in, once (_open_span): from the purchase for a first part month, a team bought again after a lapse or a new owner's
    take over, and from the 1st for a renewal, whenever its notice arrives. A comp opens none.

    charge_id is the Stripe charge that made the payment, when there is one. A payment whose charge's row is marked
    refunded was taken back and ended the team (end_team_now), so it brings back no team it ended, though Stripe shows
    it paid, as it does a charge staff refunded the unused share of (apps/team/stripe_billing.py refund_unused_share).

    The teammate a team's owner asked to take it over pays for it this way too, and their payment hands them the
    team (_hand_over_on_payment).

    Someone holding a seat on another team gets no team of their own and nothing on their account changes. Staff
    are told, since the provider has already taken the payment, unless the buyer handed that team on themselves:
    the payment is then the subscription they paid for it with as its owner, which the hand over settled
    (settle_former_owners_plan)."""
    if plan not in dict(Team.PLAN_CHOICES) or provider not in dict(Team.PROVIDER_CHOICES):
        raise ValueError("Unknown team plan %r or provider %r" % (plan, provider))
    missing_date = None
    if provider != Team.PROVIDER_COMP and not paid_through:
        missing_date = "no_paid_through"
    elif not paid_at:
        missing_date = "no_paid_at"
    if missing_date:
        _tell_staff(
            "team_payment_without_date",
            "Team payment without a date: %s" % user.username,
            "%s paid for %s through %s (%s), but its paid through date or the time it was paid didn't come with "
            "it, so the team was not changed." % (user.username, plan, provider, reference),
        )
        return TeamPayment(None, missing_date)

    now = datetime.datetime.now()
    period_start = _paid_period_start(paid_from or paid_at, paid_through)
    with transaction.atomic():
        handed_over = _hand_over_on_payment(
            user,
            plan,
            provider,
            paid_through,
            reference,
            paid_at,
            replaces_own_plan,
            rate_agreement_id,
            period_start,
            now,
        )
        if handed_over:
            return handed_over
        team, created, reason = _owners_team(user, plan, Team.period_lapsed(paid_through, now))
        if team:
            return _apply_payment(
                team,
                user,
                plan,
                provider,
                paid_through,
                reference,
                paid_at,
                replaces_own_plan,
                rate_agreement_id,
                period_start,
                created,
                now,
                charge_id,
            )
    if reason == "on_team" and not _handed_on_their_team(user):
        _tell_staff_buyer_is_on_a_team(user, plan, provider, reference)
    return TeamPayment(None, reason)


def _hand_over_on_payment(
    user,
    plan,
    provider,
    paid_through,
    reference,
    paid_at,
    replaces_own_plan,
    rate_agreement_id,
    period_start,
    now,
):
    """A payment from the teammate a team's owner asked to take it over, while the request waits for them
    (Team.request_transfer), hands them the team (_hand_over). The team's plan and billing become this payment's,
    its paid through date included: this is the one payment that may move paid_through back, since the period before
    it was the old owner's, paid on their own subscription, whose unused part is refunded
    (settle_former_owners_plan). The new owner's subscription bills the team from the start of the period it paid
    for, where their span begins and the old owner's ends (_open_span). A comp has nothing to pay for, so a payment for
    one hands nothing over and staff are told, and one for a period that has already lapsed hands nothing over either.
    Returns what the payment did, or None when it is no such payment."""
    membership = TeamMember.active_membership(user)
    if not membership or membership.team.pending_owner_id != user.pk:
        return None
    team = membership.team.lock()
    if not team.transfer_waits_for(user, now):
        return None
    if team.is_comped:
        _tell_staff(
            "team_comp_paid",
            "Payment for a comped team: %s" % user.username,
            "%s paid for %s through %s (%s) to take over %s, but it is comped with no end, so it has nothing to pay "
            "and the team was not changed." % (user.username, plan, provider, reference, team.name),
        )
        return TeamPayment(None, "comped")
    if Team.period_lapsed(paid_through, now):
        return TeamPayment(None, "lapsed")

    grant = TeamProGrant.objects.filter(user=user).first()
    previous_tier = grant.own_tier if grant else TeamProGrant.tier_of(Profile.objects.get(user=user))
    former_billing = (team.billing_provider, team.billing_reference)
    reactivated = team.status == Team.STATUS_INACTIVE
    team.plan = plan
    team.billing_provider = provider
    team.billing_reference = reference
    team.last_payment_date = paid_at
    team.paid_through = paid_through
    team.billed_since = period_start
    # billing.py: the new owner pays at the rates they agreed to at checkout from their first day, a notice of a change
    # sent to the old owner included (_start_rate_version).
    _start_rate_version(team, user, rate_agreement_id)
    # billing.py: the old owner's month is settled up to where the new owner's period began, where their span ends.
    if not _hand_over(team, user, paid_through, replaces_own_plan, former_billing, period_start):
        return None
    # billing.py: the new owner confirmed the team's maximum size at checkout, and the team keeps it even if its old
    # owner changed it since (apps/team/stripe_billing.py team_checkout).
    _link_rate_agreement(team, user, rate_agreement_id, sets_size=False)
    _open_span(team, user, plan, period_start, newest=True)
    transaction.on_commit(
        lambda: EmailStaffPremiumUpgrade.delay(user_id=user.pk, tier=plan, previous_tier=previous_tier)
    )
    logging.user(
        user,
        "~FM~SBTeam %s payment~SN: %s through %s (%s), taking it over%s"
        % (team.pk, plan, provider, paid_through, ", reactivated" if reactivated else ""),
    )
    return TeamPayment(team, None, False, reactivated)


def accept_comped_transfer(user, team_id):
    """The teammate a comped team's owner asked to take it over accepts, with nothing to pay, and the team changes
    hands at once and stays comped (_hand_over). A team that is paid for changes hands only on its new owner's payment
    (record_team_payment). Returns a failure reason or None."""
    now = datetime.datetime.now()
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team or not team.transfer_waits_for(user, now):
            return "no_transfer"
        if not team.is_comped:
            return "transfer_needs_payment"
        if team.status != Team.STATUS_ACTIVE:
            return "team_inactive"
        former_billing = (team.billing_provider, team.billing_reference)
        if not _hand_over(team, user, None, False, former_billing, now):
            return "not_found"
    return None


def _hand_over(team, new_owner, paid_through, replaces_own_plan, former_billing, now):
    """Hands the locked team to new_owner, the teammate its owner asked to take it over, in one transaction. The old
    owner becomes a manager and keeps their seat, the new owner's grant becomes an owner's (_owner_grant_from_seat)
    and the old owner's a teammate's (seat_grant_for_former_owner), and no grant is released, so nobody's Premium Pro
    or sites change on the way. The team's state moves to the new owner's account once this commits
    (apps/team/state_move.py). A team that had lapsed comes back. Once it commits, the old owner's subscription for
    the team, former_billing, is settled as of now (settle_former_owners_plan), which for a hand over on a payment is
    when the new owner's paid period began, where the old owner's span ends, and both of them are emailed. Returns the
    team, or None when either seat is gone and nothing was changed."""
    seats = TeamMember.objects.select_related("user").filter(team=team, status=TeamMember.STATUS_ACTIVE)
    old_seat = seats.filter(user_id=team.owner_id, role=TeamMember.ROLE_OWNER).first()
    new_seat = seats.filter(user=new_owner).exclude(role=TeamMember.ROLE_OWNER).first()
    if not old_seat or not new_seat:
        return None
    old_owner = old_seat.user
    reactivated = team.status == Team.STATUS_INACTIVE
    if not reactivated:
        seat_grant_for_former_owner(old_owner, held_as_owner=True)

    old_seat.role = TeamMember.ROLE_MANAGER
    old_seat.save(update_fields=["role"])
    new_seat.role = TeamMember.ROLE_OWNER
    new_seat.save(update_fields=["role"])
    team.owner = new_owner
    team.pending_owner = None
    team.transfer_requested_date = None
    # billing.py: a switch down the old owner scheduled was on their own subscription.
    team.pending_plan = None
    team.save(
        update_fields=[
            "owner",
            "pending_owner",
            "transfer_requested_date",
            "pending_plan",
            "plan",
            "billing_provider",
            "billing_reference",
            "last_payment_date",
            "paid_through",
            "billed_since",
            *RATE_VERSION_FIELDS,
            "updated_date",
        ]
    )
    TeamActivity.log(
        team, old_owner, "ownership_transferred", user_id=new_owner.pk, username=new_owner.username
    )
    # billing.py: the team's sites, read state and training stay on the old owner's account until a task has moved them
    # to the new owner's (apps/team/state_move.py), and everyone reads through it meanwhile.
    start_state_move(team, old_owner, new_owner)
    _owner_grant_from_seat(team, new_owner, paid_through, replaces_own_plan)
    if reactivated:
        activate_team(team)
        team.status = Team.STATUS_ACTIVE
        seat_grant_for_former_owner(old_owner, held_as_owner=False)

    provider, reference = former_billing
    handed_over_at = now.timestamp()
    transaction.on_commit(
        lambda: SettleHandOver.delay(
            team_id=team.pk,
            user_id=old_owner.pk,
            provider=provider,
            reference=reference,
            handed_over_at=handed_over_at,
        )
    )
    transaction.on_commit(
        lambda: EmailTeamNewOwner.delay(team_id=team.pk, user_id=new_owner.pk, former_owner_id=old_owner.pk)
    )
    return team


def _owner_grant_from_seat(team, user, paid_through, replaces_own_plan):
    """The grant of a teammate who now owns the team, shaped as _give_owner_pro and grant_team_pro shape a first
    payment's owner's: it keeps when the plan they have on their own ends (TeamProGrant.own_premium_expire), since
    their premium_expire follows the team's paid period from now on, and a purchase that replaced that plan leaves
    none to go back to. Someone whose grant a lapse released gets a new one from _give_owner_pro."""
    profile = Profile.objects.select_for_update().get(user=user)
    grant = TeamProGrant.objects.select_for_update().filter(user=user).first()
    if not grant:
        _give_owner_pro(team, user, profile, paid_through, replaces_own_plan)
        return
    own = dict(own_premium_expire=profile.premium_expire)
    if replaces_own_plan:
        own.update(own_tier=TeamProGrant.TIER_FREE, own_trial_expire=None, own_lifetime=False)
    TeamProGrant.objects.filter(pk=grant.pk).update(**own)
    own_tier = own.get("own_tier", grant.own_tier)
    # billing.py: the flags show team Pro, so whether their own plan never ends is read from the grant.
    open_ended_plan = profile.premium_expire is None and own_tier in TeamProGrant.PAID_TIERS
    if paid_through and not open_ended_plan:
        if profile.premium_expire is None or paid_through > profile.premium_expire:
            Profile.objects.filter(pk=profile.pk).update(premium_expire=paid_through)


def _handed_on_their_team(user):
    """Whether this account handed the team it holds a seat on to a teammate (_hand_over)."""
    membership = TeamMember.active_membership(user)
    return bool(membership) and (
        TeamActivity.objects.filter(
            team_id=membership.team_id, action="ownership_transferred", actor=user
        ).exists()
    )


def settle_former_owners_plan(user, team, provider, reference, handed_over_at):
    """Run by SettleHandOver (apps/team/tasks.py) once a team has changed hands (_hand_over), for its old owner, user,
    whose subscription provider billed it through reference. A Stripe subscription gives back the unused part of the
    base it last paid, prorated over the period that base paid for, and never any of the teammates billed with it: to
    the cards that paid it, and onto the owner's Stripe balance as credit what their account credit paid
    (apps/team/stripe_billing.py refund_unused_month). It is tried from the hand over's record (TeamHandOverRefund),
    which a second delivery of this task finds and leaves to whichever run claimed it (_try_hand_over_refund), and a
    try Stripe failed before anything went back waits for the hourly TeamProGrants (retry_hand_over_refunds). The
    subscription stops renewing, which is retried until Stripe confirms it (StopRenewalsMadeBefore). The old owner's
    span ended at the hand over, and its teammates are charged to them a few minutes on, on an invoice of its own
    (apps/team/month_bill.py). The hand over stands whatever Stripe answers. The old owner is emailed once
    (EmailTeamFormerOwner): at once when there is nothing to settle, as for a comp, and for Stripe once its refund is
    settled or left to staff, with what went back."""
    if provider != Team.PROVIDER_STRIPE:
        EmailTeamFormerOwner.delay(team_id=team.pk, user_id=user.pk, provider=provider)
        return
    record, _ = TeamHandOverRefund.objects.get_or_create(
        team=team, handed_over_date=handed_over_at, defaults=dict(user=user, reference=reference)
    )
    _try_hand_over_refund(record)
    StopRenewalsMadeBefore.delay(user_id=user.pk, started_at=handed_over_at.timestamp())
    queue_month_bill(reference)


def retry_hand_over_refunds():
    """Run by the hourly TeamProGrants (apps/team/tasks.py). A hand over's refund Stripe failed before anything went
    back is tried again (_try_hand_over_refund) until a day from the hand over, and then it is left to staff, who are
    told once, with Stripe's last answer, and no try is made after. A try claimed an hour ago that never finished
    stopped part way, so what it gave back is unknown, and it is left to staff too."""
    now = months.as_datetime(months.now_unix())
    open_records = (
        TeamHandOverRefund.objects.filter(
            status__in=(TeamHandOverRefund.STATUS_WAITING, TeamHandOverRefund.STATUS_SETTLING)
        )
        .select_related("user", "team__owner")
        .order_by("created_date")
    )
    for record in open_records:
        if record.status == TeamHandOverRefund.STATUS_SETTLING:
            if record.claimed_date and record.claimed_date <= now - HAND_OVER_REFUND_STOPPED_AFTER:
                _leave_hand_over_refund_to_staff(
                    record,
                    TeamHandOverRefund.STATUS_SETTLING,
                    "a try at it stopped part way through, so Stripe needs a look for what went back",
                )
        else:
            # billing.py: one a day old or more goes to staff from the claim itself (_try_hand_over_refund).
            _try_hand_over_refund(record)


def _try_hand_over_refund(record):
    """One try at what a hand over gives back (settle_former_owners_plan). Only the run that claims the record, by
    moving it from waiting to settling in one conditional update, asks Stripe for anything, so two runs never both
    give it back: the hourly retry overlapping itself, or a retry overlapping the first try. The claim holds the day's
    limit too, so no try starts a day or more after the hand over, whoever asks: the hourly retry, or a settle task
    delivered late or delivered again. A record still waiting past it goes to staff once instead
    (_leave_late_hand_over_refund_to_staff). A Stripe error before anything went back puts the record back to wait,
    quietly, for the next hour. Any other error, after which the old owner may be owed money nobody knows of, leaves
    it to staff at once. Otherwise it is settled: staff are told of what didn't go back, and the old owner is emailed
    what did, once, by this run alone."""
    # billing.py: apps/team/stripe_billing.py imports this module.
    from apps.team.stripe_billing import refund_unused_month

    now = months.as_datetime(months.now_unix())
    claimed = TeamHandOverRefund.objects.filter(
        pk=record.pk,
        status=TeamHandOverRefund.STATUS_WAITING,
        handed_over_date__gt=now - HAND_OVER_REFUND_TRIED_FOR,
    ).update(
        status=TeamHandOverRefund.STATUS_SETTLING,
        claimed_date=now,
        tries=F("tries") + 1,
    )
    if not claimed:
        _leave_late_hand_over_refund_to_staff(record, now)
        return
    record = TeamHandOverRefund.objects.select_related("user", "team__owner").get(pk=record.pk)
    handed_over = record.handed_over_date
    try:
        result = refund_unused_month(
            record.user,
            record.reference,
            handed_over,
            # billing.py: the credit's idempotency key and description are the same on every try of one hand over, so
            # a credit Stripe made whose answer was lost is given back by Stripe, never made twice.
            "team-hand-over-credit-%s" % record.pk,
            "Unused part of a Premium Team month paid by account credit, put back when team %s was handed over on "
            "%s %s, %s" % (record.team_id, handed_over.strftime("%B"), handed_over.day, handed_over.year),
        )
    except stripe.error.StripeError as e:
        logging.user(record.user, "~FRTeam hand over refund waits for the next hour: %s" % e)
        TeamHandOverRefund.objects.filter(pk=record.pk, status=TeamHandOverRefund.STATUS_SETTLING).update(
            status=TeamHandOverRefund.STATUS_WAITING, error=repr(e)
        )
        return
    except Exception as e:
        # billing.py: whatever went wrong, the old owner may be owed money, so this never ends silently.
        _leave_hand_over_refund_to_staff(record, TeamHandOverRefund.STATUS_SETTLING, repr(e))
        return
    settled = TeamHandOverRefund.objects.filter(
        pk=record.pk, status=TeamHandOverRefund.STATUS_SETTLING
    ).update(status=TeamHandOverRefund.STATUS_SETTLED, settled_date=months.as_datetime(months.now_unix()))
    if not settled:
        return
    if result is None or not (result.refunded or result.credited):
        _tell_staff_not_refunded(record, "nothing was refunded")
    else:
        _tell_staff_partly_refunded(record, result)
    EmailTeamFormerOwner.delay(
        team_id=record.team_id,
        user_id=record.user_id,
        provider=Team.PROVIDER_STRIPE,
        refund=result.refunded if result and result.refunded else None,
        credit=result.credited if result and result.credited else None,
    )


def _leave_late_hand_over_refund_to_staff(record, now):
    """A hand over's refund still waiting a day or more after the hand over, which no try may claim
    (_try_hand_over_refund), is left to staff once, with Stripe's last answer when a try was made."""
    late = (
        TeamHandOverRefund.objects.select_related("user", "team__owner")
        .filter(
            pk=record.pk,
            status=TeamHandOverRefund.STATUS_WAITING,
            handed_over_date__lte=now - HAND_OVER_REFUND_TRIED_FOR,
        )
        .first()
    )
    if not late:
        return
    if late.tries:
        problem = "Stripe failed each of %s tries over a day, the last with %s" % (late.tries, late.error)
    else:
        problem = "no try at it started within a day of the hand over"
    _leave_hand_over_refund_to_staff(late, TeamHandOverRefund.STATUS_WAITING, problem)


def _leave_hand_over_refund_to_staff(record, status, problem):
    """The hand over's refund, while still in status, is left to staff, who are told why once, and the old owner is
    emailed without a word of a refund, which staff settle by hand."""
    left = TeamHandOverRefund.objects.filter(pk=record.pk, status=status).update(
        status=TeamHandOverRefund.STATUS_STAFF,
        settled_date=months.as_datetime(months.now_unix()),
        error=problem,
    )
    if not left:
        return
    _tell_staff_not_refunded(record, problem)
    EmailTeamFormerOwner.delay(team_id=record.team_id, user_id=record.user_id, provider=Team.PROVIDER_STRIPE)


def _tell_staff_not_refunded(record, problem):
    user, team = record.user, record.team
    logging.user(user, "~FRNo refund for a team handed over: %s" % problem)
    EmailStaffNotification.delay(
        event_type="team_handover_not_refunded",
        subject="Team handed over, unused month not refunded: %s" % user.username,
        body="%s handed %s to %s, but the unused part of the month their %s subscription %s last paid for wasn't "
        "refunded (%s). It needs a look, and a refund or an account credit by hand if one is due."
        % (
            user.username,
            team.name,
            team.owner.username if team.owner else "nobody",
            Team.PROVIDER_STRIPE,
            record.reference,
            problem,
        ),
    )


def _tell_staff_partly_refunded(record, result):
    """Staff hear what of a hand over's unused base went back and what still needs giving back by hand: a refund Stripe
    refused part of, or a credit it refused. Nothing is said when all of it went back."""
    card_left = int(round(result.owed * 100)) - int(round(result.refunded * 100))
    credit_left = int(round(result.from_credit * 100)) - int(round(result.credited * 100))
    if card_left <= 0 and credit_left <= 0:
        return
    went_back = []
    if result.refunded:
        went_back.append("$%.2f was refunded to their card" % result.refunded)
    if result.credited:
        went_back.append("$%.2f was put back on their Stripe balance as credit" % result.credited)
    still_owed = []
    if card_left > 0:
        still_owed.append(
            "$%.2f still needs a refund by hand (%s)."
            % (card_left / 100.0, result.error or "the charges that paid it had no more left to refund")
        )
    if credit_left > 0:
        still_owed.append(
            "$%.2f still needs an account credit by hand (%s)." % (credit_left / 100.0, result.credit_error)
        )
    user, team = record.user, record.team
    logging.user(user, "~FRPart of a team's unused month not given back: %s" % " ".join(still_owed))
    EmailStaffNotification.delay(
        event_type="team_handover_partly_refunded",
        subject="Team handed over, unused month partly refunded: %s" % user.username,
        body="%s handed %s to %s. Of the $%.2f unused of the month their %s subscription %s last paid for, %s. %s"
        % (
            user.username,
            team.name,
            team.owner.username if team.owner else "nobody",
            result.owed + result.from_credit,
            Team.PROVIDER_STRIPE,
            record.reference,
            " and ".join(went_back),
            " ".join(still_owed),
        ),
    )


def _owners_team(user, plan, lapsed):
    """The buyer's team, locked, whether this payment started it, and why there is none: "on_team" for someone
    holding a seat on another team, which is every holder of team Pro, and "lapsed" for a payment whose paid
    period has already lapsed, which starts no team."""
    team = Team.objects.select_for_update().filter(owner=user).first()
    if team:
        return team, False, None
    if lapsed:
        return None, False, "lapsed"
    team, reason = Team.create_team(user, _default_name(user), plan, name_confirmed=False)
    if reason == "already_owns_team":
        # billing.py: another notice of the same payment started the team first.
        return Team.objects.select_for_update().get(owner=user), False, None
    if reason:
        return None, False, "on_team"
    return team, True, None


def end_team_now(user, provider, reference, taken_back_at, charge_id=None):
    """A payment for the team provider bills through reference was taken back by a full refund, a dispute or a
    reversal, so the team ends at once (apps/team/grants.py deactivate_team) and the spans of reference still open,
    the one it cut short among them, are waived and never billed. taken_back_at is when that payment was made. The
    team row is read again under its lock, so a payment taken back from a subscription that no longer bills the team,
    or one made before the payment the team was last renewed by, ends nothing. An owner with no plan of their own
    expires from now, and the payment stops counting toward their paid through date (Profile.setup_premium_history):
    its row, found by charge_id, the Stripe charge, when a row names it (apps/team/payments.py), or else by its day,
    so another charge that day, such as a month's teammates, keeps its row as it is. Returns the team it ended, or
    None."""
    with transaction.atomic():
        team = _billed_teams(user, provider, reference, Team.STATUS_ACTIVE).first()
        # billing.py: PayPal's transaction and last payment times for one payment can differ a little.
        renewed_since = (
            team
            and team.last_payment_date
            and taken_back_at
            and team.last_payment_date > taken_back_at + datetime.timedelta(days=1)
        )
        if not team or renewed_since:
            return None
        Team.objects.filter(pk=team.pk).update(paid_through=datetime.datetime.now())
        deactivate_team(team, taken_back=True)
        # billing.py: nothing more is billed through a subscription whose payment was taken back, so the span it cut
        # short, and any of its spans not billed yet, are waived (apps/team/month_bill.py).
        TeamBillingMonth.objects.filter(
            team=team, billing_reference=reference, status=TeamBillingMonth.STATUS_OPEN
        ).update(status=TeamBillingMonth.STATUS_WAIVED)
        payments = PaymentHistory.objects.filter(user=user, payment_provider=provider, payment_amount__gt=0)
        if charge_id and payments.filter(payment_identifier=charge_id).exists():
            payments.filter(payment_identifier=charge_id).update(refunded=True)
        elif taken_back_at:
            payments.filter(payment_identifier=None, payment_date__date=taken_back_at.date()).update(
                refunded=True
            )
    return team


def end_team_switched_down(user, provider, reference, plan, plan_paid=True):
    """The owner switched the team provider bills through reference down to plan, one of their own, and the month
    paid for has passed. The team row is read again under its lock, so a payment that renewed the team or moved its
    billing meanwhile keeps it. The team ends, and the owner is on plan once the provider has collected its first
    payment (plan_paid), or on a higher one of their own they had besides (release_team_pro). Until it is collected,
    Team.pending_plan keeps plan for finish_switch_down. Once nothing of the switch is left the billing reference is
    cleared too, so later notices for the subscription are for the owner's own plan. Returns (the team, the plan the
    owner is on, or None while they wait for plan), or (None, None) when the team was kept."""
    with transaction.atomic():
        team = _billed_teams(user, provider, reference, Team.STATUS_ACTIVE).first()
        if not team or (team.paid_through and team.paid_through > datetime.datetime.now()):
            return None, None
        own_plan = release_team_pro(user, owner=True)
        switched = not own_plan or TeamProGrant.TIER_ORDER.index(plan) > TeamProGrant.TIER_ORDER.index(
            own_plan
        )
        if switched and plan_paid:
            own_plan = plan
            Profile.objects.filter(user=user).update(**TeamProGrant.TIER_FLAGS[plan])
        deactivate_team(team)
        if switched and not plan_paid:
            Team.objects.filter(pk=team.pk).update(pending_plan=plan)
        else:
            Team.objects.filter(pk=team.pk).update(pending_plan=None, billing_reference=None)
    return team, own_plan


def finish_switch_down(user, provider, reference, plan):
    """Finishes a switch down to plan, one of the owner's own, when the team provider billed through reference ended
    before the provider collected plan's first payment, as the hourly task ends a team a day after its month
    (apps/team/tasks.py). Once the provider has collected it the owner is on plan, unless a plan of their own above it
    is still valid, and the team's pending plan and billing reference are cleared so nothing of the switch stays on
    the team. Pro left from the team until it expires (release_team_pro) isn't a plan of their own. Returns True when
    it finished the switch."""
    with transaction.atomic():
        team = (
            _billed_teams(user, provider, reference, Team.STATUS_INACTIVE).filter(pending_plan=plan).first()
        )
        if not team:
            return False
        own = Profile.objects.select_for_update().get(user=user)
        own_tier = TeamProGrant.tier_of(own)
        keeps_own_plan = (
            own_tier != TeamProGrant.TIER_PRO
            and (own.premium_expire is None or own.premium_expire > datetime.datetime.now())
            and TeamProGrant.TIER_ORDER.index(own_tier) > TeamProGrant.TIER_ORDER.index(plan)
        )
        if not keeps_own_plan:
            Profile.objects.filter(pk=own.pk).update(**TeamProGrant.TIER_FLAGS[plan])
        Team.objects.filter(pk=team.pk).update(pending_plan=None, billing_reference=None)
    return True


def _billed_teams(user, provider, reference, status):
    """The account's team in status that provider bills through reference, locked until the transaction ends."""
    return Team.objects.select_for_update().filter(
        owner=user, status=status, billing_provider=provider, billing_reference=reference
    )


def start_comp_team(owner, name, plan):
    """A team staff start under a name they chose, as a comp that doesn't lapse on a date. With no name it gets the
    default one a bought team starts with, which its owner is asked to replace. Its owner gets Premium Pro through
    record_team_payment like every owner. Returns (team, None), or (None, failure reason) as Team.create_team
    does."""
    with transaction.atomic():
        team, reason = Team.create_team(owner, name or _default_name(owner), plan, name_confirmed=bool(name))
        if reason:
            return None, reason
        payment = record_team_payment(
            owner, plan, Team.PROVIDER_COMP, None, owner.username, datetime.datetime.now()
        )
    return payment.team, None


def comp_refusal(user):
    """Why staff can't comp this account's team (comp_team), or None: the account is on a team it doesn't own, the
    team is comped already, or a provider bills it for a period that hasn't lapsed. A comp ignores every later
    payment (record_team_payment), so that subscription is cancelled first."""
    membership = TeamMember.active_membership(user)
    if not membership:
        return None
    team = membership.team
    if membership.role != TeamMember.ROLE_OWNER:
        return "comp_not_owner"
    if team.is_comped:
        return "already_comped"
    if (
        team.billing_provider in Team.PAID_PROVIDERS
        and Team.paid_for(datetime.datetime.now()).filter(pk=team.pk).exists()
    ):
        return "team_billed"
    return None


def comp_team(user, plan, staff):
    """Staff comp a team on plan for this account: a new one, under the default name, for an account on no team, or
    the team it owns once its paid period has lapsed, which comes back with its teammates. A comp has no payment and
    no lapse date until staff end it (end_comp). Returns (team, None) or (None, failure reason)."""
    with transaction.atomic():
        owned = Team.objects.select_for_update().filter(owner=user).first()
        reason = comp_refusal(user)
        if reason:
            return None, reason
        if owned:
            payment = record_team_payment(
                user, plan, Team.PROVIDER_COMP, None, user.username, datetime.datetime.now()
            )
            team, reason = payment.team, payment.reason
        else:
            team, reason = start_comp_team(user, None, plan)
        if reason:
            return None, reason
        TeamActivity.log(team, staff, "comp_started", plan=plan)
    return team, None


def end_comp(team, staff):
    """Staff end a comp, and the team lapses now as a team whose paid period ended now does (deactivate_team): every
    teammate's Premium Pro ends with one email each, and its owner goes back to a plan of their own or keeps Pro
    through the usual expiry window from now. Returns a failure reason or None."""
    now = datetime.datetime.now()
    with transaction.atomic():
        team = team.lock()
        if not team.is_comped:
            return "not_comped"
        team.paid_through = now
        team.save(update_fields=["paid_through", "updated_date"])
        # billing.py: as each payment moves the owner's premium_expire up to its paid through date (_give_owner_pro),
        # the comp's end moves an older one up to now, so the owner's expiry window starts now. release_team_pro
        # starts it now for an owner who never had one.
        Profile.objects.filter(user_id=team.owner_id, premium_expire__lt=now).update(premium_expire=now)
        TeamActivity.log(team, staff, "comp_ended")
        deactivate_team(team)
    return None


def _default_name(user):
    with account_translation(user.profile):
        name = gettext("%(username)s's team") % {"username": user.username}
    return name[: Team.NAME_MAX_LENGTH].strip()


def _apply_payment(
    team,
    user,
    plan,
    provider,
    paid_through,
    reference,
    paid_at,
    replaces_own_plan,
    rate_agreement_id,
    period_start,
    created,
    now,
    charge_id=None,
):
    if team.billing_provider == Team.PROVIDER_COMP and team.paid_through is None:
        if provider != Team.PROVIDER_COMP:
            _tell_staff(
                "team_comp_paid",
                "Payment for a comped team: %s" % user.username,
                "%s paid for %s through %s (%s), but %s is comped with no end, so the team was not changed."
                % (user.username, plan, provider, reference, team.name),
            )
        return TeamPayment(team, "comped")

    first_payment = team.billing_provider is None
    same_billing = (provider, reference) == (team.billing_provider, team.billing_reference)
    if (
        team.status == Team.STATUS_INACTIVE
        and same_billing
        and charge_id
        and PaymentHistory.objects.filter(
            user=user, payment_provider=provider, payment_identifier=charge_id, refunded=True
        ).exists()
    ):
        # billing.py: a payment taken back ended the team, and its row says so, while Stripe can still show it as paid,
        # as for the share of it staff refund (apps/team/stripe_billing.py refund_unused_share). Read under the team's
        # row lock, which that refund holds until its end of the team commits.
        return TeamPayment(team, "ended")
    newest = team.last_payment_date is None or paid_at >= team.last_payment_date
    # billing.py: a second subscription paying for a team whose month is already paid for. Stripe is the one paid
    # provider, so two places are two of its subscriptions.
    if (
        newest
        and team.billing_provider in Team.PAID_PROVIDERS
        and provider in Team.PAID_PROVIDERS
        and (provider, reference) != (team.billing_provider, team.billing_reference)
        and team.paid_through
        and team.paid_through > now
    ):
        _tell_staff(
            "team_paid_twice",
            "Team paid for in two places: %s" % user.username,
            "%s pays for %s through %s (%s) and now through %s (%s). The newest, %s, bills the team now."
            % (
                user.username,
                team.name,
                team.billing_provider,
                team.billing_reference,
                provider,
                reference,
                provider,
            ),
        )

    team.billed_since = _billed_since(team, provider, same_billing, newest, period_start)
    if newest and not same_billing and provider in Team.PAID_PROVIDERS:
        _start_rate_version(team, user, rate_agreement_id)
    if newest:
        team.plan = plan
        team.billing_provider = provider
        team.billing_reference = reference
        team.last_payment_date = paid_at
    if provider == Team.PROVIDER_COMP and paid_through is None:
        team.paid_through = None
    elif team.paid_through is None or paid_through > team.paid_through:
        team.paid_through = paid_through
    team.save(
        update_fields=[
            "plan",
            "billing_provider",
            "billing_reference",
            "last_payment_date",
            "paid_through",
            "billed_since",
            *RATE_VERSION_FIELDS,
            "updated_date",
        ]
    )
    # billing.py: a payment from the subscription that bills the team opens its span, even one for a period that has
    # lapsed, which was paid for all the same. One from a subscription the team has moved off opens none.
    if provider in Team.PAID_PROVIDERS and (newest or same_billing):
        _open_span(team, user, plan, period_start, newest)
    if Team.period_lapsed(team.paid_through, now):
        logging.user(
            user, "~FMTeam %s payment for a lapsed period: %s through %s" % (team.pk, plan, provider)
        )
        return TeamPayment(team, "lapsed")
    if newest:
        _link_rate_agreement(team, user, rate_agreement_id)

    profile = Profile.objects.select_for_update().get(user=user)
    previous_tier = TeamProGrant.tier_of(profile)
    _give_owner_pro(team, user, profile, paid_through, replaces_own_plan)
    reactivated = team.status == Team.STATUS_INACTIVE
    if reactivated:
        activate_team(team)
        team.status = Team.STATUS_ACTIVE

    if first_payment:
        transaction.on_commit(lambda: EmailTeamWelcome.delay(team_id=team.pk))
        transaction.on_commit(
            lambda: EmailStaffPremiumUpgrade.delay(user_id=user.pk, tier=plan, previous_tier=previous_tier)
        )
    logging.user(
        user,
        "~FM~SBTeam %s payment~SN: %s through %s (%s)%s%s"
        % (
            team.pk,
            plan,
            provider,
            team.paid_through,
            ", new team" if created else "",
            ", reactivated" if reactivated else "",
        ),
    )
    return TeamPayment(team, None, created, reactivated)


def _paid_period_start(paid_from, paid_through):
    """When the period a payment paid for began: paid_from, or a second before paid_through for a payment whose start
    isn't before its end, so the period is never empty."""
    if paid_through and paid_from >= paid_through:
        return paid_through - datetime.timedelta(seconds=1)
    return paid_from


def _billed_since(team, provider, same_billing, newest, period_start):
    """When the subscription billing the team after this payment began billing it (Team.billed_since), read before the
    payment's billing is written: the start of this payment's period when it moves the team to another subscription,
    and for a payment from the subscription billing it already, the earlier of what the team has and this period's
    start, as a first payment's notice arriving after a renewal's brings. An older payment from another subscription
    changes nothing, and a comp has none."""
    if not same_billing:
        if not newest:
            return team.billed_since
        return None if provider == Team.PROVIDER_COMP else period_start
    if provider == Team.PROVIDER_COMP:
        return None
    if team.billed_since is None or period_start < team.billed_since:
        return period_start
    return team.billed_since


def _start_rate_version(team, user, rate_agreement_id):
    """The rate version a payment that moves the locked team's billing to a new subscription bills it at from then on:
    a first payment, a team bought again after a lapse, or a new owner's take over. It is the version its buyer agreed to
    at checkout (apps/team/stripe_billing.py team_checkout), or the one offered now for a payment that names no
    agreement of theirs, and a notice of a change sent before has nothing left to change (apps/team/rate_changes.py).
    Set on the team, which the caller saves (RATE_VERSION_FIELDS)."""
    agreed = (
        TeamRateAgreement.objects.filter(pk=_agreement_id(rate_agreement_id), user_id=user.pk)
        .values_list("rate_version", flat=True)
        .first()
    )
    team.rate_version = agreed or rates.offered_version()
    team.rate_notice_version = None
    team.rate_notice_date = None
    team.rate_change_month = None
    team.rate_price_moved_date = None


def _agreement_id(rate_agreement_id):
    """A rate agreement's id as a payment's metadata carries it, or None."""
    try:
        return int(rate_agreement_id)
    except (TypeError, ValueError):
        return None


def _open_span(team, payer, plan, period_start, newest):
    """The span a payment's period paid the team's base for (apps/team/models.py TeamBillingMonth), opened on the locked
    team once the payment's billing is written: from the later of Team.billed_since and the 1st of the UTC month the
    period began in, to the next 1st. A notice of the same payment again finds the span it opened, and only the newest
    payment changes its plan, as a switch between the team plans does. Opening a span ends, where it starts, every open
    span of another subscription that runs past that moment, as the old owner's does on a hand over, and drops one
    that starts later, which the subscription billing the team pays for. Returns the span, or None when the period
    leaves no time in its month after billed_since or another subscription's span, past open, holds its start.
    """
    began = months.as_unix(period_start)
    start = months.span_start(began, team.billed_since)
    end = months.as_datetime(months.next_month_start(began))
    if start >= end:
        return None
    others = TeamBillingMonth.objects.filter(team=team, status=TeamBillingMonth.STATUS_OPEN).exclude(
        billing_reference=team.billing_reference
    )
    others.filter(span_start__gte=start).delete()
    others.filter(span_start__lt=start, span_end__gt=start).update(span_end=start)
    # billing.py: the span keeps the rate version in force for its month as it opens, which its teammates are billed at
    # (apps/team/month_bill.py span_bill), so a new owner taking over at newer rates leaves the old owner's span of the
    # same month at theirs.
    span, created = TeamBillingMonth.objects.get_or_create(
        team=team,
        span_start=start,
        defaults=dict(
            span_end=end,
            payer_id=payer.pk,
            billing_reference=team.billing_reference,
            plan=plan,
            rate_version=rates.rates_in_force(team, months.month_start(began)).version,
        ),
    )
    if span.billing_reference != team.billing_reference:
        logging.user(
            payer, "~FRTeam %s: the span from %s was billed for another subscription" % (team.pk, start)
        )
        return None
    if newest and not created and span.status == TeamBillingMonth.STATUS_OPEN and span.plan != plan:
        span.plan = plan
        span.save(update_fields=["plan"])
    return span


def _link_rate_agreement(team, user, rate_agreement_id, sets_size=True):
    """The agreement to the rates and a maximum team size that the payment's checkout recorded
    (apps/team/stripe_billing.py team_checkout), linked to the locked team the first time a payment names it, which
    sets the team's seat_limit to the size chosen unless sets_size is False, as for a hand over, which keeps the team's.
    The payment's own account made it, so another account's is never linked. A later payment naming it again, a
    renewal, changes neither, so a size the owner changed since stays. The size never drops below the seats the team
    holds, so nobody loses theirs."""
    agreement_id = _agreement_id(rate_agreement_id)
    if agreement_id is None:
        return
    agreement = (
        TeamRateAgreement.objects.select_for_update()
        .filter(pk=agreement_id, user_id=user.pk, team__isnull=True)
        .first()
    )
    if not agreement:
        return
    agreement.team = team
    agreement.save(update_fields=["team"])
    team.rate_agreement = agreement
    if sets_size:
        seats = TeamMember.objects.filter(team=team, status=TeamMember.STATUS_ACTIVE).count()
        team.seat_limit = max(agreement.seat_limit, seats)
    team.save(update_fields=["rate_agreement", "seat_limit", "updated_date"])


def _give_owner_pro(team, user, profile, paid_through, replaces_own_plan):
    """The owner holds Premium Pro through a team grant, as a teammate does (apps/team/grants.py grant_team_pro).
    The grant remembers the plan they have on their own and when it ends, records one they buy or are given while
    it lasts, and puts it back when the team's plan ends (release_team_pro). Their premium_expire moves forward to
    the paid through date, so an owner with no plan of their own expires through the usual PremiumExpire window once
    the team ends (apps/profile/tasks.py). A plan with no end of its own keeps its empty premium_expire."""
    if not TeamProGrant.objects.filter(user=user).exists():
        grant_team_pro(team.members.get(user=user), own_plan_replaced=replaces_own_plan)
    open_ended_plan = profile.premium_expire is None and profile.is_premium and not profile.is_premium_trial
    if paid_through and not open_ended_plan:
        if profile.premium_expire is None or paid_through > profile.premium_expire:
            Profile.objects.filter(pk=profile.pk).update(premium_expire=paid_through)


def _tell_staff_buyer_is_on_a_team(user, plan, provider, reference):
    membership = TeamMember.active_membership(user)
    other_team = membership.team if membership else None
    _tell_staff(
        "team_purchase_on_team",
        "Team purchase from someone on another team: %s" % user.username,
        "%s paid for %s through %s (%s) while on %s, owned by %s. An account is on one team at a time, so no "
        "team was started and nothing on their account changed."
        % (
            user.username,
            plan,
            provider,
            reference,
            other_team.name if other_team else "another team",
            other_team.owner.username if other_team and other_team.owner else "nobody",
        ),
    )


def _tell_staff(event_type, subject, body):
    transaction.on_commit(
        lambda: EmailStaffNotification.delay(event_type=event_type, subject=subject, body=body)
    )
