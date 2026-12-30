"""Team plans billed through Stripe. A team plan is always a subscription of its own, sold through Stripe Checkout
(team_checkout) and anchored to the 1st of the month at 00:00 UTC, so every team renews on the 1st. Every Stripe event
ends in Profile.setup_premium_history, which reads the account's subscriptions from Stripe and hands them to
sync_team_subscriptions here, so a team starts, renews, comes back or ends only on what Stripe itself reports
(apps/team/billing.py record_team_payment). Premium Team and Premium Team Enterprise switch at once on that
subscription (switch_team_plan), and a switch from a team plan to a plan of the owner's own waits for the end of the
month already paid for, through a Stripe subscription schedule."""

import datetime
import math
import time
from typing import NamedTuple, Optional

import stripe
from django.conf import settings
from django.db import transaction

from apps.profile.models import PaymentHistory, Profile
from apps.profile.tasks import EmailStaffNotification
from apps.team import months, rates
from apps.team.billing import end_team_now, end_team_switched_down, finish_switch_down, record_team_payment
from apps.team.grants import STRIPE_ENDED_STATUSES
from apps.team.models import Team, TeamCharge, TeamMember, TeamRateAgreement, TeamShareRefund
from apps.team.month_bill import invoice_subscription
from apps.team.payments import all_invoice_lines, charge_invoice, record_team_charge
from apps.team.tasks import StopRenewalsMadeBefore
from utils import log as logging

# stripe_billing.py: lowest first. Every other plan is below both.
TEAM_PLANS = (Team.PLAN_TEAM, Team.PLAN_TEAM_ENTERPRISE)
# stripe_billing.py: Stripe Checkout keeps a session open for 30 minutes at the least and 24 hours at the most.
CHECKOUT_MIN_OPEN = 30 * 60
CHECKOUT_MAX_OPEN = 24 * 60 * 60
# stripe_billing.py: a team's checkout session closes by the 1st its subscription is anchored to, so none opens in the
# last half hour before a 1st, nor in the minute before that while the request reaches Stripe.
MONTH_TURNING = CHECKOUT_MIN_OPEN + 60
# stripe_billing.py: how far before a hand over its refund looks for the invoices that paid the base for the time after
# it: a month, and a day more for a first part month bought late on the last day of the month before.
BASE_LOOKBACK = 32 * 24 * 60 * 60
# stripe_billing.py: how long the amount a staff refund of a team charge's unused share decided is good for, from when
# it was decided (TeamShareRefund.created_date): a day, how long Stripe keeps a request's idempotency key. Inside it,
# Stripe asked again with the record's key and amount refunds once, even when its list of the charge's refunds hasn't
# caught up with a refund just made. Past it the key is gone and that list is the whole truth, so an amount Stripe never
# refunded is dropped and the next press decides afresh from its own day (_finish_share_refund). The kept amount
# finishes an interruption; it holds no price.
SHARE_REFUND_KEPT_FOR = datetime.timedelta(days=1)
# stripe_billing.py: why a kept share refund was dropped without asking Stripe (_kept_share_refund_lapsed).
SHARE_REFUND_TEAM_CHANGED = "the team changed hands or ended since it was decided"
SHARE_REFUND_DAY_PASSED = "decided a day ago or more"


class TeamCheckout(NamedTuple):
    """What team_checkout did: the Stripe Checkout address to send the buyer to, or why it refused, with the Unix time
    to try again from for "month_turning"."""

    url: Optional[str] = None
    refusal: Optional[str] = None
    retry_at: Optional[int] = None


def price_plan(price):
    """The plan a Stripe price is for, as Profile.stripe_price_plan names it: a team plan's by its lookup key. price is
    a price or plan object as Stripe's API or an event gives it, or None."""
    if not price:
        return None
    return Profile.stripe_price_plan(price)


def _stripe_field(obj, key, default=None):
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def subscription_plan(subscription):
    """The plan a Stripe subscription is on (price_plan): its first item's price, or its top level plan."""
    items_obj = _stripe_field(subscription, "items")
    items = _stripe_field(items_obj, "data") or []
    return price_plan(_stripe_field(items[0], "price") if items else None) or price_plan(
        _stripe_field(subscription, "plan")
    )


def team_purchase_refusal(user):
    """Why this account can't buy a team plan through Stripe, the one way team plans are sold, or None. Someone
    holding a seat on another person's team is on one team already, unless its owner asked them to take it over
    (Team.request_transfer): buying its plan is how they accept, except for a comp, which has nothing to pay. A team
    staff comp is already paid for. An owner whose team Stripe bills switches between the two team plans."""
    membership = TeamMember.active_membership(user)
    if membership and membership.team.owner_id != user.pk:
        if not membership.team.transfer_waits_for(user):
            return "on_team"
        if membership.team.is_comped:
            return "team_comped"
        return None
    paid_for = Team.paid_for(datetime.datetime.now()).filter(owner=user)
    if paid_for.exclude(billing_provider=Team.PROVIDER_STRIPE).exists():
        return "team_billed_elsewhere"
    return None


def team_checkout(user, plan, agreed_plan, agreed_rate_version, seat_limit, success_url, cancel_url):
    """A Stripe Checkout session that starts a team on plan, brings back the buyer's lapsed one, or takes over the team
    the buyer was asked to, as a new subscription of its own. It is refused for the reasons team_purchase_refusal
    gives; with "agree_to_rates" unless the team dialog's agreement, agreed_plan at agreed_rate_version, is to this
    plan at the rates offered now (apps/team/rates.py); with "choose_size" without a maximum team size, a whole number
    of people from 1 up, owner included (Team.chosen_seat_limit); with "seat_limit_below_seats" for a size below the
    seats the team holds now; with "confirm_size" when a teammate taking a team over gives any size but the one the
    team has, since a hand over keeps it; with "month_turning" in the last half hour before a 1st, with that 1st to try
    again from; and with "prices_unavailable" when Stripe has no active price for the plan.

    Otherwise the agreement is recorded with the rates shown (TeamRateAgreement), and its id rides in the session's
    and the subscription's metadata for the first payment to link it to the team and set its size
    (apps/team/billing.py record_team_payment). The subscription is anchored to the next 1st at 00:00 UTC, so Stripe
    charges the base prorated from the moment it starts to that 1st and renews it on every 1st after, and the session
    closes by that 1st, or a day after it opens when the 1st is further off, so it can't start a subscription after
    its anchor."""
    refusal = team_purchase_refusal(user)
    if refusal:
        return TeamCheckout(refusal=refusal)
    version = rates.offered_version()
    if agreed_plan != plan or str(agreed_rate_version) != str(version):
        return TeamCheckout(refusal="agree_to_rates")
    size = Team.chosen_seat_limit(seat_limit)
    if not size:
        return TeamCheckout(refusal="choose_size")
    if size < _seats_held(user):
        return TeamCheckout(refusal="seat_limit_below_seats")
    taken_over = _team_taken_over(user)
    if taken_over and size != taken_over.seat_limit:
        return TeamCheckout(refusal="confirm_size")
    now = int(months.now_unix())
    anchor = months.next_month_start(now)
    if anchor - now < MONTH_TURNING:
        return TeamCheckout(refusal="month_turning", retry_at=anchor)
    price_id = rates.base_price_id(plan, version)
    if not price_id:
        logging.user(user, "~BR~FRNo Stripe price for %s, so no team checkout" % plan)
        return TeamCheckout(refusal="prices_unavailable")

    agreement = TeamRateAgreement.record(user, plan, size, version)
    session = {
        "line_items": [{"price": price_id, "quantity": 1}],
        "mode": "subscription",
        "tax_id_collection": {"enabled": True},
        "metadata": {"newsblur_user_id": str(user.pk), "newsblur_rate_agreement": str(agreement.pk)},
        "subscription_data": {
            "billing_cycle_anchor": anchor,
            "proration_behavior": "create_prorations",
            "metadata": {"newsblur_plan": plan, "newsblur_rate_agreement": str(agreement.pk)},
        },
        "expires_at": min(anchor, now + CHECKOUT_MAX_OPEN),
        "success_url": success_url,
        "cancel_url": cancel_url,
    }
    stripe_id = Profile.objects.filter(user=user).values_list("stripe_id", flat=True).first()
    if stripe_id:
        session["customer"] = stripe_id
        session["customer_update"] = {"address": "auto", "name": "auto"}
    else:
        session["customer_email"] = user.email
    stripe.api_key = settings.STRIPE_SECRET
    checkout_session = stripe.checkout.Session.create(**session)
    TeamRateAgreement.objects.filter(pk=agreement.pk).update(checkout_session_id=checkout_session.id)
    logging.user(
        user,
        "~BM~FBTeam checkout for %s, %s people at most, anchored to %s"
        % (plan, size, datetime.datetime.fromtimestamp(anchor, months.UTC)),
    )
    return TeamCheckout(url=checkout_session.url)


def _team_taken_over(user):
    """The team the buyer was asked to take over (team_purchase_refusal let them buy only because of that request), or
    None for their own team or a new one."""
    membership = TeamMember.active_membership(user)
    if membership and membership.team.owner_id != user.pk:
        return membership.team
    return None


def _seats_held(user):
    """The seats held on the team a checkout is for: the buyer's own lapsed team, the one they were asked to take
    over, or just the buyer for a new team."""
    membership = TeamMember.active_membership(user)
    if not membership:
        return 1
    return TeamMember.objects.filter(team_id=membership.team_id, status=TeamMember.STATUS_ACTIVE).count()


class TeamSwitch(NamedTuple):
    """What switch_team_plan did: switched, or why the owner goes back to the team dialog ("rates_changed",
    "card_declined"), or neither when no team of theirs is billed for the caller to sell one through Stripe Checkout.
    """

    switched: bool = False
    refusal: Optional[str] = None


def switch_team_plan(profile, plan, agreed_rate_version=None):
    """The owner moves their team between Premium Team and Premium Team Enterprise, either way, at once, on the
    subscription that bills it, at the rates in force for the team this month, which the owner was shown at
    agreed_rate_version (the Billing tab's billing.rates, apps/team/client_billing.py). The version is needed exactly when
    Stripe would be asked to change the plan, a plan other than the one on the Stripe subscription: one missing or other
    than the version in force now, as when the month turned to newer rates after the owner was shown the old ones,
    changes nothing in Stripe and sends the owner back with "rates_changed" to look at the rates again. Choosing the
    plan the subscription is on needs no version, since nothing is charged. Stripe charges the difference in the
    base for what is left of the month, or credits it to the owner's balance on a move down, and invoices it now
    (always_invoice). The subscription keeps renewing on the 1st, and the team's plan changes once that invoice is
    paid (sync_team_subscriptions). A card Stripe declines for that invoice leaves the subscription and the team on
    the plan they had (error_if_incomplete), and the owner is sent back with "card_declined"; any other error Stripe
    answers reaches the caller. Either way a switch to a plan of the owner's own still waits for the month's end
    (_schedule_again). Choosing the plan the
    team is on drops a switch to a plan of the owner's own that waits for the month's end. In the month before newer
    rates reach the team (apps/team/rate_changes.py), the switch is made from the base this month was paid at, and the
    new plan's base then moves to its new rates for the renewal (move_base_for_renewal). Returns TeamSwitch, not
    switched when no active team of theirs is billed by a Stripe subscription on a team plan, for the caller to sell
    one through Stripe Checkout (team_checkout)."""
    team = (
        Team.objects.filter(
            owner_id=profile.user_id, status=Team.STATUS_ACTIVE, billing_provider=Team.PROVIDER_STRIPE
        )
        .exclude(billing_reference=None)
        .first()
    )
    if not team:
        return TeamSwitch()
    stripe.api_key = settings.STRIPE_SECRET
    subscription = stripe.Subscription.retrieve(team.billing_reference)
    current_plan = subscription_plan(subscription)
    if current_plan not in TEAM_PLANS or subscription.get("status") in STRIPE_ENDED_STATUSES:
        return TeamSwitch()
    now = months.now_unix()
    this_version = rates.rates_in_force(team, months.month_start(now)).version
    # stripe_billing.py: the version is needed exactly when Stripe is asked to change the plan, which is decided by the
    # plan on the subscription, not by the team's row, which a switch Stripe hasn't told NewsBlur of yet leaves behind.
    if plan != current_plan and str(agreed_rate_version) != str(this_version):
        logging.user(
            profile.user,
            "~FRTeam plan switch to %s shown at rate version %s, %s is in force: nothing switched"
            % (plan, agreed_rate_version, this_version),
        )
        return TeamSwitch(refusal="rates_changed")
    price_id = None
    rates_change = rates.rates_in_force(team, months.next_month_start(now)).version != this_version
    if plan != current_plan:
        price_id = rates.base_price_id(plan, this_version)
        if not price_id:
            logging.user(
                profile.user, "~BR~FRNo Stripe price for %s, so the team stays on %s" % (plan, current_plan)
            )
            return TeamSwitch()
    # stripe_billing.py: Stripe changes a subscription a schedule manages only through the schedule, so a switch to a
    # plan of the owner's own waiting for the month's end is released first, and made again from the subscription if
    # Stripe refuses this one.
    waiting_price = _scheduled_price(subscription) if price_id else None
    release_schedule(subscription)
    if price_id and rates_change:
        # stripe_billing.py: in the month before a rate change reaches the team, the base was moved to the new rates'
        # price for the renewal (move_base_for_renewal). It goes back to the price this month was paid at first, since
        # Stripe credits what is left of the month at the price on the subscription, and the hourly task moves it again
        # if the switch is refused.
        paid_price = rates.base_price_id(current_plan, this_version)
        if paid_price and _set_base_price(subscription, paid_price):
            Team.objects.filter(pk=team.pk).update(rate_price_moved_date=None)
    if price_id:
        try:
            stripe.Subscription.modify(
                subscription.id,
                cancel_at_period_end=False,
                proration_behavior="always_invoice",
                # stripe_billing.py: Stripe refuses the switch when it can't charge the difference, whatever API
                # version the account is on, rather than switching with an unpaid invoice.
                payment_behavior="error_if_incomplete",
                items=[{"id": subscription["items"]["data"][0]["id"], "price": price_id}],
            )
        except stripe.error.StripeError as e:
            # stripe_billing.py: whatever Stripe answered, the switch waiting for the month's end is made again from
            # the subscription as Stripe now has it, so it is never lost. A declined card sends the owner back to the
            # team dialog, and any other error reaches the view as it did.
            logging.user(
                profile.user,
                "~FRTeam plan switch from %s to %s refused, the team stays: %s" % (current_plan, plan, e),
            )
            if waiting_price:
                _schedule_again(profile, subscription.id, waiting_price)
            if not isinstance(e, stripe.error.CardError):
                raise
            return TeamSwitch(refusal="card_declined")
        logging.user(profile.user, "~FCTeam plan switched from %s to %s at once" % (current_plan, plan))
        if rates_change:
            # stripe_billing.py: and the renewal on the 1st charges the new plan's base at the new rates.
            move_base_for_renewal(team, now)
    profile.setup_premium_history()
    return TeamSwitch(switched=True)


def move_base_for_renewal(team, now):
    """The subscription billing the team charges its renewal on the first 1st after now, a Unix time, at the rate version
    in force for the team in that month (apps/team/rates.py). In the month before a rate change reaches the team
    (apps/team/rate_changes.py) its base moves to the new version's price without proration, so nothing changes for the
    month already paid and the renewal charges the new base, and the team records when (Team.rate_price_moved_date).
    Returns True once the base is at that price, already or now, and False when the subscription doesn't bill the team on
    a team plan, a switch to a plan of the owner's own waits for the month's end, after which there is no renewal of the
    team, or Stripe has no active price for it. Errors from Stripe reach the caller."""
    stripe.api_key = settings.STRIPE_SECRET
    subscription = stripe.Subscription.retrieve(team.billing_reference)
    plan = subscription_plan(subscription)
    if (
        plan not in TEAM_PLANS
        or subscription.get("status") in STRIPE_ENDED_STATUSES
        or subscription.get("schedule")
    ):
        return False
    price_id = rates.base_price_id(plan, rates.rates_in_force(team, months.next_month_start(now)).version)
    if not price_id:
        logging.user(team.owner, "~BR~FRNo Stripe price for %s at the next rates, so the base stays" % plan)
        return False
    if _set_base_price(subscription, price_id):
        logging.user(
            team.owner, "~FCTeam %s base moved to %s for the renewal on the 1st" % (team.pk, price_id)
        )
    Team.objects.filter(pk=team.pk).update(rate_price_moved_date=months.as_datetime(now))
    return True


def _set_base_price(subscription, price_id):
    """Put the subscription's base on price_id without proration, which Stripe charges from the next renewal on.
    Returns whether it changed."""
    item = subscription["items"]["data"][0]
    if _phase_price_id(item) == price_id:
        return False
    stripe.Subscription.modify(
        subscription.id, items=[{"id": item["id"], "price": price_id}], proration_behavior="none"
    )
    return True


def _schedule_again(profile, subscription_id, price_id):
    """The switch to a plan of the owner's own that was waiting for the month's end, released for a switch between the
    team plans that Stripe then refused, is scheduled again from the subscription as Stripe has it (_schedule_switch),
    so the owner's team keeps its waiting switch. When Stripe can't make it, staff are told, since the team would
    renew on the 1st instead."""
    try:
        _schedule_switch(stripe.Subscription.retrieve(subscription_id), price_id)
    except stripe.error.StripeError as e:
        logging.user(profile.user, "~BR~FRTeam switch down to %s not scheduled again: %s" % (price_id, e))
        EmailStaffNotification.delay(
            event_type="team_switch_down_lost",
            subject="Team switch down not scheduled again: %s" % profile.user.username,
            body="%s's switch from their team to %s at the month's end was released for a switch between the team "
            "plans that Stripe refused, and Stripe refused to schedule it again (%s). Their team renews on the 1st "
            "unless it is scheduled by hand on subscription %s."
            % (profile.user.username, price_id, e, subscription_id),
        )


def is_team_subscription(profile, subscription):
    """Whether a Stripe subscription event, given the subscription as the event holds it, is a team plan's: the
    subscription is on a team price (subscription_plan), or it is the one that bills the account's team, which a
    switch down moves to a lower plan."""
    if subscription_plan(subscription) in TEAM_PLANS:
        return True
    subscription_id = subscription.get("id")
    return bool(subscription_id) and _team_billed_by(profile.user_id, subscription_id).exists()


def sync_stripe_event(profile):
    """What a Stripe subscription or payment event runs. When the sync moves the team's billing to a Stripe
    subscription, every Stripe and PayPal subscription the account made before that payment stops renewing, the
    subscription that billed the team before and the owner's own plan. A Stripe one ends at once and its unused part
    is a credit on the account's Stripe balance, which pays toward the team's next invoices; a PayPal one runs to the
    end of its period. Stopping retries until Stripe and PayPal confirm it, and staff are told when they can't
    (apps/team/tasks.py StopRenewalsMadeBefore)."""
    before = _team_billing(profile.user_id)
    profile.setup_premium_history()
    after = _team_billing(profile.user_id)
    if not after or after[0] != Team.PROVIDER_STRIPE or not after[1] or after[:2] == (before or ())[:2]:
        return
    user_id, subscription_id = profile.user_id, after[1]
    started_at = (after[2] or datetime.datetime.now()).timestamp()
    transaction.on_commit(
        lambda: StopRenewalsMadeBefore.delay(
            user_id=user_id, started_at=started_at, kept_id=subscription_id, credit_unused=True
        )
    )


def sync_team_subscriptions(profile, subscriptions):
    """Called by Profile.setup_premium_history with one Stripe customer's subscriptions. A team subscription Stripe
    shows as paid hands its period end to record_team_payment, one whose payment was refunded in full or disputed
    ends its team at once, and the team's subscription moved off a team plan by a switch down ends the team once its
    paid month is over. Returns True when a team plan decides the account's plan, so the caller reloads what these
    wrote and doesn't start Premium from a team's payment."""
    team_billed = False
    for subscription in subscriptions:
        plan = subscription_plan(subscription)
        if plan in TEAM_PLANS:
            team_billed = True
            _apply_team_subscription(profile.user, subscription, plan, subscriptions)
        elif plan and _end_team_switched_down(profile.user, subscription, plan):
            team_billed = True
    return team_billed


def switch_team_subscription(profile, subscription, plan):
    """Profile.switch_stripe_subscription's switch of the subscription that bills the owner's team to plan, one of
    the owner's own. A switch already scheduled is dropped first, and the switch waits for the end of the month
    already paid for. Returns True once the switch is made, or False when the subscription doesn't bill the team on a
    team plan, for the caller to switch it at once with proration, as for any plan. The team plans switch between
    each other at once instead (switch_team_plan)."""
    if not _team_billed_by(profile.user_id, subscription.id).exists():
        return False
    current_plan = subscription_plan(subscription)
    release_schedule(subscription)
    if current_plan not in TEAM_PLANS:
        return False
    _schedule_switch(subscription, Profile.plan_to_stripe_price(plan))
    logging.user(
        profile.user,
        "~FCTeam plan switches from %s to %s at the end of the paid month" % (current_plan, plan),
    )
    return True


def release_schedule(subscription):
    """Stripe refuses to change or cancel a subscription a schedule manages, so a scheduled switch down is dropped
    first. The subscription stays on the plan it is on."""
    schedule_id = subscription.get("schedule")
    if isinstance(schedule_id, str):
        stripe.SubscriptionSchedule.release(schedule_id)


class BaseRefund(NamedTuple):
    """What refund_unused_month gave back of the base left unused at a hand over: the dollars refunded, the dollars
    owed back to the cards that paid it, Stripe's error when it refused the rest, the dollars of it the owner paid from
    their Stripe balance, the dollars of those put back on it as credit, and Stripe's error when it refused that credit.
    """

    refunded: float
    owed: float
    error: Optional[str] = None
    from_credit: float = 0.0
    credited: float = 0.0
    credit_error: Optional[str] = None


def refund_unused_month(user, subscription_id, at, credit_key, credit_description):
    """Gives the old owner of a team handed on at at back the base they paid through the team's Stripe subscription
    for the time after at (apps/team/billing.py settle_former_owners_plan). Every paid invoice of the subscription from
    the month before at gives what its lines for a team plan's price paid for the time after at (_unused_base): a
    renewal's or a first payment's base, and a switch between the team plans, whose credit for the plan it left
    counts against the plan it moved to. An invoice whose payment is disputed counts for nothing, since the dispute
    takes that payment back. One the owner's Stripe balance paid in full has no charge to refund: a switch down's,
    which credited the balance, lowers what is refunded, and a base the balance paid goes back onto the balance. Of an
    invoice the balance paid part of, the card gives back what it paid of the base (_card_base) and the balance the
    rest. The teammates billed on a renewal (apps/team/month_bill.py) were used and are never refunded (_base_paid).
    What the cards give back and what the balance gives back together never come to more than the unused base net of
    every credit: a switch down's credit counts first against what the cards paid, and what is left of it once those
    come to nothing lowers what goes back onto the balance, never below nothing. What was refunded on the charges that
    paid for the time after at already counts toward the cards' part. The card's total, in cents with the fraction
    dropped, comes back from those charges, newest first, each up to its own share and never from one charge for
    another's (_spread_refund), and is one payment row. The balance's total, in cents with the
    fraction dropped, is one credit on the customer's balance, described for whoever reads it in Stripe as
    credit_description, and is no payment row: like the credit that paid the base, it moves no money until it pays an
    invoice. credit_key is its idempotency key, the same on every try of one hand over, so a credit whose answer was
    lost and asked for again is made once.

    Every read comes before the first refund. A Stripe error before anything went back reaches the caller, with nothing
    refunded and nothing credited, for it to try the whole again: a read, a page of an invoice's lines Stripe won't give
    among them, the first refund, or with no card refund the credit. Once something went back, a refund Stripe refuses
    stops the card refunds, the credit is still made, and the result says what didn't go back.
    Profile.refund_prorated_stripe_payment prorates the account's latest charge over a year instead. Returns a
    BaseRefund, or None when Stripe shows nothing paid that is left to give back."""
    stripe.api_key = settings.STRIPE_SECRET
    at = at.timestamp()
    shares, credits, from_credit, customer = [], 0.0, 0.0, None
    for invoice in stripe.Invoice.list(
        subscription=subscription_id,
        status="paid",
        created={"gte": int(at) - BASE_LOOKBACK},
        expand=["data.charge"],
        limit=100,
    ).auto_paging_iter():
        customer = customer or invoice.get("customer")
        charge = invoice.get("charge")
        charge = charge if isinstance(charge, dict) and charge.get("amount") else None
        if charge and charge.get("disputed"):
            # stripe_billing.py: a disputed payment comes back through its dispute, so nothing of it counts here.
            continue
        # stripe_billing.py: every page of the invoice's lines, read before anything is refunded, so a page Stripe
        # won't give stops the refund whole rather than refunding from part of an invoice.
        lines = all_invoice_lines(invoice)
        share = _unused_base(lines, at)
        if charge:
            card_share = min(share, _card_base(lines, charge)) if share > 0 else share
            from_credit += share - card_share
            shares.append((charge, card_share, _base_paid(lines, charge)))
        elif share < 0:
            credits += share
        else:
            from_credit += share
    refunded_before = sum(charge.get("amount_refunded") or 0 for charge, share, _ in shares if share > 0)
    card_net = sum(share for _, share, _ in shares) + credits
    total = max(0, int(card_net) - refunded_before)
    # stripe_billing.py: a switch down's credit larger than what the cards paid of the base lowers what goes back onto
    # the balance, so the two together never come to more than the unused base net of every credit.
    from_credit = int(max(0.0, from_credit + min(0.0, card_net)))
    if not total and not from_credit:
        return None

    refunded, refund_ids, error = 0, [], None
    try:
        for charge_id, cents in _spread_refund(total, shares):
            refund_ids.append(stripe.Refund.create(charge=charge_id, amount=cents).id)
            refunded += cents
    except stripe.error.StripeError as e:
        if not refunded:
            raise
        error = repr(e)
        logging.user(
            user,
            "~FRStripe refused part of the unused month of team subscription %s: %s" % (subscription_id, e),
        )
    finally:
        # stripe_billing.py: one row for all of it, so the day's rows sum to what went back, even when Stripe refused
        # a later part.
        if refunded:
            PaymentHistory.objects.create(
                user=user,
                payment_date=datetime.datetime.now(),
                payment_amount=-int(round(refunded / 100.0)),
                payment_provider="stripe",
                payment_identifier=refund_ids[0],
                refunded=True,
            )
    credited, credit_error = 0, None
    if from_credit:
        try:
            stripe.Customer.create_balance_transaction(
                customer if isinstance(customer, str) else customer.get("id"),
                amount=-from_credit,
                currency="usd",
                description=credit_description,
                idempotency_key=credit_key,
            )
            credited = from_credit
        except stripe.error.StripeError as e:
            if not refunded:
                raise
            credit_error = repr(e)
            logging.user(
                user, "~FRStripe refused the credit of team subscription %s: %s" % (subscription_id, e)
            )
    logging.user(
        user,
        "~FRGave back the unused month of team subscription %s: $%.2f of $%.2f refunded, $%.2f of $%.2f credited"
        % (subscription_id, refunded / 100.0, total / 100.0, credited / 100.0, from_credit / 100.0),
    )
    return BaseRefund(
        refunded / 100.0, total / 100.0, error, from_credit / 100.0, credited / 100.0, credit_error
    )


def refund_unused_share(user, charge):
    """The staff refund of an account's latest payment (Profile.refund_latest_stripe_payment) when that payment was
    charged by the Stripe subscription that bills the active team the account owns, for a team plan. What it refunds
    is the unused share of the whole charge, base and any month's teammates on it alike: the part of the period its
    team plan's lines paid for still ahead now, measured as a hand over measures it (_unused_base), of everything the
    charge took from the card, and never more than the charge has left after earlier refunds.

    It is made at most once for a charge, however a press is interrupted, in three steps. First, under the team's row
    lock, so staff asking twice at once decide it once, the amount is decided and committed (TeamShareRefund) before
    Stripe is asked. Then, under the team's row lock again, held from the first look through Stripe's answer to the
    commit (_finish_share_refund), Stripe is asked for that amount with a key named for the record, only while the team
    is still the one the amount was decided for, and the charge's row is recorded (apps/team/payments.py
    record_team_charge), the team ends now with the month it cut short waived and the charge's row marked refunded
    (apps/team/billing.py end_team_now), the charge keeps how much of it was refunded in all for its receipt
    (TeamCharge.refunded_cents), a negative row holds what was refunded, and the record says so, all in one commit. A
    hand over, a dispute's notice or a second press that waits on the lock meanwhile finds the team ended and the
    refund made. Last, the team's own subscription stops renewing (_stop_share_refund_renewal). A later press finishes
    whatever of that the first did not, with the refund Stripe made for the record, whatever its age, or else with the
    amount the first press decided while that amount is good (SHARE_REFUND_KEPT_FOR) and the team is the same. A team
    that has changed hands or ended meanwhile is asked for nothing more. Past its day, an amount Stripe never refunded is
    dropped and the press decides afresh for the charge staff pressed. A refund Stripe refuses ends nothing and keeps
    nothing, so a later press decides afresh. Stripe shows the charge refunded only in part, so its notices of the
    refund, before or after, find the team active and unchanged or ended on that payment, and change nothing
    (apps/team/billing.py _apply_payment).

    Returns the dollars refunded by the press that finished the refund; 0 when the period the charge paid for is over,
    or the refund was finished already, as when staff ask again once the team has ended, or the team is no longer the
    one a kept amount was decided for, so nothing more is refunded; or None when the charge isn't an active team's, for
    the caller's refund as for an account of no team."""
    record = TeamShareRefund.objects.filter(charge_id=charge["id"]).first() or _unfinished_share_refund(
        user, charge
    )
    if record:
        finished = _finish_share_refund(user, record, charge)
        if finished is not None:
            return finished
        # stripe_billing.py: the kept amount was past its day and Stripe never refunded it, so it was dropped, and
        # this press goes on as the first press on the charge staff pressed.
    if not Team.objects.filter(owner=user, billing_provider=Team.PROVIDER_STRIPE).exists():
        return None
    invoice = charge_invoice(charge)
    subscription_id = invoice_subscription(invoice) if invoice else None
    team = _team_billed_by(user.pk, subscription_id).first() if subscription_id else None
    if not team:
        return None
    if team.status != Team.STATUS_ACTIVE:
        refunded_already = PaymentHistory.objects.filter(
            user=user, payment_identifier=charge["id"], refunded=True
        ).exists()
        return 0 if refunded_already else None
    stripe_lines = all_invoice_lines(invoice)
    paid = _charged_team_plan_lines(stripe_lines)
    if not paid:
        return None
    unused = _unused_base(paid, months.now_unix()) / sum(line["amount"] for line in paid)
    left = charge["amount"] - (charge.get("amount_refunded") or 0)
    cents = max(0, min(int(charge["amount"] * unused), left))
    if not cents:
        logging.user(user, "~FRNo unused share of team charge %s to refund" % charge["id"])
        return 0
    with transaction.atomic():
        # stripe_billing.py: the team's row is locked before anything else of it, the order every change to a team
        # takes them in. A second press that waited on it finds the record the first one kept and finishes that.
        Team.objects.select_for_update().filter(pk=team.pk).first()
        record = TeamShareRefund.objects.filter(charge_id=charge["id"]).first()
        if not record:
            if not Team.objects.filter(pk=team.pk, status=Team.STATUS_ACTIVE).exists():
                return 0
            record = TeamShareRefund.objects.create(
                team=team,
                user=user,
                charge_id=charge["id"],
                subscription_id=subscription_id,
                cents=cents,
                refunded_before=charge.get("amount_refunded") or 0,
                created_date=months.as_datetime(months.now_unix()),
            )
    # stripe_billing.py: the amount is committed before Stripe is asked for it. A press at once that decided first,
    # moments ago, kept the record finished here, and None, only once another press dropped it, refunds nothing more.
    finished = _finish_share_refund(user, record, charge, stripe_lines)
    return finished if finished is not None else 0


def _unfinished_share_refund(user, charge):
    """A share refund of an earlier charge of the same team subscription as this one, which a press decided and never
    finished, so a press on the newer charge finishes it, while it can, instead of deciding another
    (_finish_share_refund). A payment of anything else, such as a plan of the account's own, leaves it be.
    """
    unfinished = TeamShareRefund.objects.filter(user=user, status=TeamShareRefund.STATUS_ASKED)
    if not unfinished.exists():
        return None
    invoice = charge_invoice(charge)
    subscription_id = invoice_subscription(invoice) if invoice else None
    if not subscription_id:
        return None
    return unfinished.filter(subscription_id=subscription_id).first()


def _finish_share_refund(user, record, pressed_charge, stripe_lines=None):
    """Everything of a share refund (refund_unused_share) after its amount was decided and kept, done by the press that
    decided it or by a later one. The team's row lock, taken first as every change to a team takes it, is held from the
    first look through Stripe's answers to the commit, so a hand over, a dispute's notice or another press that waits
    on it then finds the team ended and the refund made, or the team as it was and nothing asked. The record is read
    again under it, and then:

    An earlier press finished it: only the renewal is made sure of, and nothing more is refunded. Otherwise the
    charge's refunds are read back first (_made_share_refund), and the refund Stripe made for the record is finished
    with, whatever the record's age and whatever became of the team, since Stripe moved the money and the rows follow
    it. With none made, the record is dropped and nothing is asked of Stripe once the team is no longer the one its
    amount was decided for, or once the amount is past its day (_kept_share_refund_lapsed). Otherwise Stripe is asked
    for the kept amount with the record's key (_ask_share_refund), and the refund is recorded in the same commit
    (_record_share_refund). A refund Stripe refuses drops the record in a commit of its own before the error reaches
    staff, so it leaves nothing; any other error, after which Stripe may or may not have refunded it, rolls back to the
    record as it was, for the next press to read back.

    Returns the dollars refunded when this press finished it; 0 when an earlier press had, or the team is no longer
    the one the amount was decided for; or None once the amount was past its day, or another press dropped it, so the
    press decides afresh for the charge staff pressed."""
    charge = pressed_charge
    if record.charge_id != pressed_charge["id"]:
        # stripe_billing.py: the refund was of an earlier charge of the same subscription, before a newer one came.
        charge = stripe.Charge.retrieve(record.charge_id)
        stripe_lines = None
    if stripe_lines is None:
        stripe_lines = all_invoice_lines(charge_invoice(charge))
    refused = None
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=record.team_id).first()
        record = TeamShareRefund.objects.select_for_update().filter(pk=record.pk).first()
        if not record:
            return None
        finished_before = record.status == TeamShareRefund.STATUS_REFUNDED
        if not finished_before:
            refund_id = _made_share_refund(record)
            lapsed = None if refund_id else _kept_share_refund_lapsed(record)
            if lapsed:
                record.delete()
                logging.user(
                    user,
                    "~FRDropped the unused share of team charge %s Stripe never refunded: %s"
                    % (record.charge_id, lapsed),
                )
                return 0 if lapsed == SHARE_REFUND_TEAM_CHANGED else None
            if not refund_id:
                try:
                    refund_id = _ask_share_refund(record)
                except (stripe.error.InvalidRequestError, stripe.error.CardError) as e:
                    record.delete()
                    refused = e
            if not refused:
                _record_share_refund(user, record, charge, stripe_lines, refund_id)
    if refused:
        raise refused
    _stop_share_refund_renewal(record)
    if finished_before:
        return 0
    logging.user(
        user,
        "~FRRefunded the unused share of team charge %s: $%.2f" % (record.charge_id, record.cents / 100.0),
    )
    return record.cents / 100.0


def _kept_share_refund_lapsed(record):
    """Why Stripe may no longer be asked for a kept share refund Stripe never made (_finish_share_refund), read under
    the team's row lock, or None while it may. SHARE_REFUND_TEAM_CHANGED once the team is no longer the one its amount
    was decided for: active, owned by the record's account and billed by the record's subscription, as after a hand
    over, which gave back its own part of the month (refund_unused_month), or a dispute, which takes the charge back.
    SHARE_REFUND_DAY_PASSED once the amount is past its day (SHARE_REFUND_KEPT_FOR), so a press decides afresh.
    """
    same_team = (
        _team_billed_by(record.user_id, record.subscription_id)
        .filter(pk=record.team_id, status=Team.STATUS_ACTIVE)
        .exists()
    )
    if not same_team:
        return SHARE_REFUND_TEAM_CHANGED
    if record.created_date + SHARE_REFUND_KEPT_FOR <= months.as_datetime(months.now_unix()):
        return SHARE_REFUND_DAY_PASSED
    return None


def _record_share_refund(user, record, charge, stripe_lines, refund_id):
    """The commit of a share refund Stripe made (_finish_share_refund), under the team's row lock: the charge's row
    recorded, the team ended with its month waived, the rows and the receipt right, and the record refunded.
    """
    record_team_charge(user, charge, stripe_lines)
    end_team_now(
        user,
        Team.PROVIDER_STRIPE,
        record.subscription_id,
        datetime.datetime.fromtimestamp(charge["created"]),
        charge_id=record.charge_id,
    )
    # stripe_billing.py: the charge's row says refunded, though part of it is left, even when the team had ended
    # by another way before this press, so it pays for no time and Stripe's notices change nothing.
    PaymentHistory.objects.filter(
        user=user, payment_provider="stripe", payment_identifier=record.charge_id, payment_amount__gt=0
    ).update(refunded=True)
    # stripe_billing.py: the receipt reads how much went back from here (apps/profile/views.py invoice).
    refunded_cents = record.refunded_before + record.cents
    TeamCharge.objects.filter(charge_id=record.charge_id).exclude(refunded_cents__gte=refunded_cents).update(
        refunded_cents=refunded_cents
    )
    PaymentHistory.objects.create(
        user=user,
        payment_date=datetime.datetime.now(),
        payment_amount=-int(round(record.cents / 100.0)),
        payment_provider="stripe",
        payment_identifier=refund_id,
        refunded=True,
    )
    TeamShareRefund.objects.filter(pk=record.pk).update(
        status=TeamShareRefund.STATUS_REFUNDED, refund_id=refund_id, refunded_date=datetime.datetime.now()
    )


def _made_share_refund(record):
    """The id of the refund Stripe made for a record an earlier press kept, its answer lost or the commit after it
    failed, found among the charge's own refunds by the metadata naming the record; or None when Stripe made none.
    """
    for refund in stripe.Refund.list(charge=record.charge_id, limit=100).auto_paging_iter():
        if (refund.get("metadata") or {}).get("team_share_refund") == str(record.pk):
            return refund["id"]
    return None


def _ask_share_refund(record):
    """The id of Stripe's refund of the record's kept amount, asked for with a key named for the record and the kept
    amount, the same on every press while the amount is good (SHARE_REFUND_KEPT_FOR), so two presses at once make one
    refund. Stripe's errors reach the caller (_finish_share_refund), which drops the record when Stripe refuses.
    """
    refund = stripe.Refund.create(
        charge=record.charge_id,
        amount=record.cents,
        metadata={"team_share_refund": str(record.pk)},
        idempotency_key="team-unused-share-%s" % record.pk,
    )
    return refund.id


def _stop_share_refund_renewal(record):
    """The team's own subscription, the one whose charge staff refunded the unused share of (refund_unused_share), and
    no other, stops renewing at the end of its period, a scheduled switch down dropped first (release_schedule). Tried
    by every staff press on the charge and by the hourly TeamProGrants (stop_share_refund_renewals) until Stripe
    confirms it won't renew, or no longer has it. A Stripe error waits for the next try. Returns True once confirmed.
    """
    if record.renewal_stopped_date:
        return True
    stripe.api_key = settings.STRIPE_SECRET
    try:
        subscription = stripe.Subscription.retrieve(record.subscription_id)
        if not _wont_renew(subscription):
            release_schedule(subscription)
            subscription = stripe.Subscription.modify(record.subscription_id, cancel_at_period_end=True)
        stopped = _wont_renew(subscription)
    except stripe.error.InvalidRequestError as e:
        stopped = e.code == "resource_missing"
        if not stopped:
            logging.user(
                record.user, "~FRTeam subscription %s still renews: %s" % (record.subscription_id, e)
            )
    except stripe.error.StripeError as e:
        logging.user(record.user, "~FRTeam subscription %s still renews: %s" % (record.subscription_id, e))
        stopped = False
    if stopped:
        TeamShareRefund.objects.filter(pk=record.pk, renewal_stopped_date=None).update(
            renewal_stopped_date=datetime.datetime.now()
        )
    return stopped


def _wont_renew(subscription):
    return bool(
        subscription.get("cancel_at_period_end") or subscription.get("status") in STRIPE_ENDED_STATUSES
    )


def stop_share_refund_renewals():
    """Run by the hourly TeamProGrants (apps/team/tasks.py): each team subscription whose charge staff refunded the
    unused share of and that Stripe hasn't confirmed won't renew is stopped again (_stop_share_refund_renewal).
    """
    renewing = TeamShareRefund.objects.filter(
        status=TeamShareRefund.STATUS_REFUNDED, renewal_stopped_date=None
    ).select_related("user")
    for record in renewing.order_by("created_date"):
        _stop_share_refund_renewal(record)


def _unused_base(lines, at):
    """The cents, unrounded, an invoice paid for a team plan's base for the time after at, a Unix time, from all its
    lines (apps/team/payments.py all_invoice_lines): each line for a team plan's price prorated by how much of its
    service period is after at, a credit counting against. A period that began after at, as a renewal charged just
    before a hand over at the turn of a month, is all unused."""
    unused = 0.0
    for line in lines:
        period = line.get("period") or {}
        start, end = period.get("start"), period.get("end")
        if price_plan(line.get("price")) not in TEAM_PLANS or not start or not end or end <= start:
            continue
        unused += (line.get("amount") or 0) * max(0, end - max(start, at)) / (end - start)
    return unused


def _charged_team_plan_lines(lines):
    """The lines of an invoice that charged a team plan's price for a service period, which say how much of what the
    invoice paid for is still ahead (refund_unused_share)."""
    charged = []
    for line in lines:
        period = line.get("period") or {}
        start, end = period.get("start"), period.get("end")
        if (
            price_plan(line.get("price")) in TEAM_PLANS
            and (line.get("amount") or 0) > 0
            and start
            and end
            and end > start
        ):
            charged.append(line)
    return charged


def _base_paid(lines, charge):
    """The cents of a charge that paid a team plan's base and are not yet refunded: the charge less what was refunded
    on it and less every other of its invoice's lines (all of them, apps/team/payments.py all_invoice_lines), the
    teammates of a renewal among them, so a refund never gives back teammates billed for a month already used. A
    balance that paid part of the invoice is taken to have paid its base, the least the card could have paid of it.
    """
    return max(0, _card_base(lines, charge) - (charge.get("amount_refunded") or 0))


def _card_base(lines, charge):
    """The cents of a charge that paid a team plan's base: the charge less every other of its invoice's lines, so a
    balance that paid part of the invoice is taken to have paid its base. What the base comes to beyond it, the balance
    paid, and a hand over puts that part back on the balance (refund_unused_month)."""
    others = sum(
        line.get("amount") or 0
        for line in lines
        if price_plan(line.get("price")) not in TEAM_PLANS and (line.get("amount") or 0) > 0
    )
    return max(0, charge["amount"] - others)


def _spread_refund(total, shares):
    """[(charge id, cents)] that refund total from the charges in shares, [(charge, unused cents, base cents left on
    it)] newest first: each charge up to its own share with the fraction dropped, and then the cents the dropped
    fractions leave, a cent at most for each, never past its share or the base left on it. What one charge can't give
    back is never taken from another."""
    taken = {}
    left = total
    for charge, share, base in shares:
        taken[charge["id"]] = max(0, min(int(share), base, left))
        left -= taken[charge["id"]]
    for charge, share, base in shares:
        more = max(0, min(math.ceil(share), base) - taken[charge["id"]])
        more = min(more, left)
        taken[charge["id"]] += more
        left -= more
    return [(charge_id, cents) for charge_id, cents in taken.items() if cents > 0]


def _team_billing(user_id):
    return (
        Team.objects.filter(owner_id=user_id)
        .values_list("billing_provider", "billing_reference", "last_payment_date")
        .first()
    )


def _team_billed_by(user_id, subscription_id):
    return Team.objects.filter(
        owner_id=user_id, billing_provider=Team.PROVIDER_STRIPE, billing_reference=subscription_id
    )


def _apply_team_subscription(user, subscription, plan, subscriptions):
    team = Team.objects.filter(owner=user).first()
    winding_down = subscription.get("cancel_at_period_end") or subscription.get("cancel_at")
    if winding_down and team and team.billing_reference and team.billing_reference != subscription.id:
        # stripe_billing.py: a subscription set to end doesn't take the team back from the one that bills it now.
        return
    status, paid_through, invoice = _paid_period(subscription)
    if status == "paid":
        paid_at = (invoice.get("status_transitions") or {}).get("paid_at")
        charge = invoice.get("charge")
        record_team_payment(
            user,
            plan,
            Team.PROVIDER_STRIPE,
            paid_through,
            subscription.id,
            datetime.datetime.fromtimestamp(paid_at) if paid_at else None,
            replaces_own_plan=_ends_own_plan(subscription, subscriptions, paid_at),
            rate_agreement_id=(subscription.get("metadata") or {}).get("newsblur_rate_agreement"),
            paid_from=_period_start(subscription),
            charge_id=charge.get("id") if isinstance(charge, dict) else charge,
        )
    elif status == "reversed":
        _end_team_now(user, subscription, invoice)
    _team_billed_by(user.pk, subscription.id).update(pending_plan=_scheduled_plan(subscription))


def _ends_own_plan(team_subscription, subscriptions, paid_at):
    """Whether the account pays for a plan of its own through another of these Stripe subscriptions, made before the
    team's subscription was paid for at paid_at, a Unix time, and still renewing. Once that payment starts billing the
    team, StopRenewalsMadeBefore ends it at once and credits its unused part to the account's Stripe balance
    (sync_stripe_event), so the team's payment takes the place of that plan and there is none to go back to when the
    team ends (apps/team/billing.py record_team_payment)."""
    paid_at = paid_at or months.now_unix()
    for subscription in subscriptions:
        if (
            subscription.id == team_subscription.id
            or Profile.is_usage_billing_subscription(subscription)
            or subscription.get("status") in STRIPE_ENDED_STATUSES
            or subscription.get("cancel_at_period_end")
        ):
            continue
        if subscription_plan(subscription) in Profile.PAID_PLANS and subscription.get("created", 0) < paid_at:
            return True
    return False


def _paid_period(subscription):
    """("paid", the end of the period paid for, the latest invoice) while the subscription is active and its
    latest invoice is paid (or is an open `send_invoice` Net-terms invoice still before its `due_date`).
    Stripe starts a renewal's period before charging it, and a renewal it couldn't charge is past due, so
    neither counts. ("reversed", None, the invoice) when the latest invoice's charge was refunded in full
    or disputed, and (None, None, None) otherwise."""
    if _stripe_field(subscription, "status") != "active" or not _stripe_field(subscription, "latest_invoice"):
        return None, None, None
    invoice = stripe.Invoice.retrieve(_stripe_field(subscription, "latest_invoice"), expand=["charge"])
    status = _stripe_field(invoice, "status")
    if status != "paid":
        due_date = _stripe_field(invoice, "due_date")
        is_open_net_invoice = (
            status == "open"
            and _stripe_field(invoice, "collection_method") == "send_invoice"
            and due_date
            and due_date > time.time()
        )
        if not is_open_net_invoice:
            return None, None, None
    charge = _stripe_field(invoice, "charge")
    if charge and (_stripe_field(charge, "refunded") or _stripe_field(charge, "disputed")):
        return "reversed", None, invoice
    period_end = _stripe_field(subscription, "current_period_end")
    if not period_end:
        # stripe_billing.py: newer Stripe API versions keep the period on each subscription item.
        items_obj = _stripe_field(subscription, "items")
        items = _stripe_field(items_obj, "data") or []
        period_end = _stripe_field(items[0], "current_period_end") if items else None
    if not period_end:
        return None, None, None
    return "paid", datetime.datetime.fromtimestamp(period_end), invoice


def _period_start(subscription):
    """When the subscription's current period began, the period its latest invoice paid for, which says which month's
    span the payment opens (apps/team/billing.py record_team_payment), or None when Stripe doesn't say."""
    period_start = subscription.get("current_period_start")
    if not period_start:
        # stripe_billing.py: newer Stripe API versions keep the period on each subscription item.
        items = (subscription.get("items") or {}).get("data") or []
        period_start = items[0].get("current_period_start") if items else None
    return datetime.datetime.fromtimestamp(period_start) if period_start else None


def _end_team_now(user, subscription, invoice):
    """The latest invoice's payment was refunded in full or disputed, which ends the team the subscription bills
    (apps/team/billing.py end_team_now)."""
    paid_at = (invoice.get("status_transitions") or {}).get("paid_at")
    charge = invoice.get("charge")
    team = end_team_now(
        user,
        Team.PROVIDER_STRIPE,
        subscription.id,
        datetime.datetime.fromtimestamp(paid_at) if paid_at else None,
        charge_id=charge.get("id") if isinstance(charge, dict) else charge,
    )
    if team:
        logging.user(user, "~FRTeam %s ended: its Stripe payment was refunded or disputed" % team.pk)


def _end_team_switched_down(user, subscription, plan):
    """The team's own subscription is on a lower plan now, one of the owner's own, as a switch down leaves it once
    the month paid for ends. The team ends then, and the owner is on that plan once Stripe has collected its first
    payment, or on a higher one of their own they had besides (apps/team/billing.py end_team_switched_down). A plan
    Stripe collects only after the team ended starts then (finish_switch_down). Returns True when it ended the team or
    started the plan."""
    sub_id = _stripe_field(subscription, "id")
    if not sub_id or not _team_billed_by(user.pk, sub_id).exists():
        return False
    plan_paid = _paid_period(subscription)[0] == "paid"
    team, own_plan = end_team_switched_down(user, Team.PROVIDER_STRIPE, sub_id, plan, plan_paid)
    if team:
        logging.user(user, "~FCTeam %s ended on its switch down to %s, now on %s" % (team.pk, plan, own_plan))
        return True
    if plan_paid and finish_switch_down(user, Team.PROVIDER_STRIPE, sub_id, plan):
        logging.user(user, "~FCTeam switch down to %s finished once Stripe collected it" % plan)
        return True
    return False


def _scheduled_plan(subscription):
    """The plan a scheduled switch down moves the subscription to once its current phase ends, or None."""
    price_id = _scheduled_price(subscription)
    return Profile.stripe_price_plan(price_id) if price_id else None


def _scheduled_price(subscription):
    """The id of the price a scheduled switch down moves the subscription to once its current phase ends, or None."""
    schedule_id = subscription.get("schedule")
    if not schedule_id:
        return None
    schedule = stripe.SubscriptionSchedule.retrieve(schedule_id)
    current_end = (schedule.get("current_phase") or {}).get("end_date")
    for phase in schedule.get("phases") or []:
        if current_end and phase.get("start_date", 0) >= current_end:
            return _phase_price_id(phase["items"][0])
    return None


def _phase_price_id(item):
    price = item.get("price")
    return price if isinstance(price, str) else price.get("id")


def _schedule_switch(subscription, target_price):
    """The current phase runs to the end of the period already paid for, then the lower price starts and the
    subscription carries on without the schedule."""
    if subscription.get("cancel_at_period_end"):
        stripe.Subscription.modify(subscription.id, cancel_at_period_end=False)
    schedule = stripe.SubscriptionSchedule.create(from_subscription=subscription.id)
    current = schedule["phases"][0]
    stripe.SubscriptionSchedule.modify(
        schedule.id,
        end_behavior="release",
        proration_behavior="none",
        phases=[
            {
                "items": [
                    {"price": _phase_price_id(item), "quantity": item.get("quantity") or 1}
                    for item in current["items"]
                ],
                "start_date": current["start_date"],
                "end_date": current["end_date"],
            },
            {
                "items": [{"price": target_price, "quantity": 1}],
                "iterations": 1,
                "proration_behavior": "none",
            },
        ],
    )
