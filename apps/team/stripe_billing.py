"""Team plans billed through Stripe. A team plan is always a subscription of its own, sold through Stripe Checkout
(team_checkout) and anchored to the 1st of the month at 00:00 UTC, so every team renews on the 1st. Every Stripe event
ends in Profile.setup_premium_history, which reads the account's subscriptions from Stripe and hands them to
sync_team_subscriptions here, so a team starts, renews, comes back or ends only on what Stripe itself reports
(apps/team/billing.py record_team_payment). Premium Team and Premium Team Enterprise switch at once on that
subscription (switch_team_plan), and a switch from a team plan to a plan of the owner's own waits for the end of the
month already paid for, through a Stripe subscription schedule."""

import datetime
from typing import NamedTuple, Optional

import stripe
from django.conf import settings
from django.db import transaction

from apps.profile.models import PaymentHistory, Profile
from apps.team import months, rates
from apps.team.billing import (
    end_team_now,
    end_team_switched_down,
    finish_switch_down,
    record_team_payment,
)
from apps.team.grants import STRIPE_ENDED_STATUSES
from apps.team.models import Team, TeamMember, TeamRateAgreement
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


def subscription_plan(subscription):
    """The plan a Stripe subscription is on (price_plan): its first item's price, or its top level plan."""
    items = (subscription.get("items") or {}).get("data") or []
    return price_plan(items[0].get("price") if items else None) or price_plan(subscription.get("plan"))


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
    if agreed_plan != plan or str(agreed_rate_version) != str(rates.OFFERED_VERSION):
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
    price_id = rates.base_price_id(plan)
    if not price_id:
        logging.user(user, "~BR~FRNo Stripe price for %s, so no team checkout" % plan)
        return TeamCheckout(refusal="prices_unavailable")

    agreement = TeamRateAgreement.record(user, plan, size)
    session = {
        "line_items": [{"price": price_id, "quantity": 1}],
        "mode": "subscription",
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
    """What switch_team_plan did: switched, or why the owner goes back to the team dialog ("card_declined"), or
    neither when no team of theirs is billed for the caller to sell one through Stripe Checkout."""

    switched: bool = False
    refusal: Optional[str] = None


def switch_team_plan(profile, plan):
    """The owner moves their team between Premium Team and Premium Team Enterprise, either way, at once, on the
    subscription that bills it, at the rates in force for the team this month: Stripe charges the difference in the
    base for what is left of the month, or credits it to the owner's balance on a move down, and invoices it now
    (always_invoice). The subscription keeps renewing on the 1st, and the team's plan changes once that invoice is
    paid (sync_team_subscriptions). A card Stripe declines for that invoice leaves the subscription and the team on
    the plan they had (error_if_incomplete), and the owner is sent back with "card_declined". Choosing the plan the
    team is on drops a switch to a plan of the owner's own that waits for the month's end. Returns TeamSwitch, not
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
    price_id = None
    if plan != current_plan:
        month = months.month_start(months.now_unix())
        price_id = rates.base_price_id(plan, rates.rates_in_force(team, month).version)
        if not price_id:
            logging.user(
                profile.user, "~BR~FRNo Stripe price for %s, so the team stays on %s" % (plan, current_plan)
            )
            return TeamSwitch()
    release_schedule(subscription)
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
        except stripe.error.CardError as e:
            logging.user(
                profile.user,
                "~FRTeam plan switch from %s to %s declined, the team stays: %s" % (current_plan, plan, e),
            )
            return TeamSwitch(refusal="card_declined")
        logging.user(profile.user, "~FCTeam plan switched from %s to %s at once" % (current_plan, plan))
    profile.setup_premium_history()
    return TeamSwitch(switched=True)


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


def refund_unused_month(user, subscription_id, at):
    """Refunds, on the charge a team's Stripe subscription last made, what is left after at of the base that charge
    paid, prorated over the period the base paid for, as when its owner hands the team on (apps/team/billing.py
    settle_former_owners_plan). The base is the invoice's line for a team plan's price (_base_line): the teammates of
    the month before, billed on the same invoice (apps/team/month_bill.py), were used and are never refunded.
    Profile.refund_prorated_stripe_payment prorates the account's latest charge over a year instead. What was refunded
    on the charge already counts toward it, and no more than the charge is ever refunded. Returns the dollars refunded,
    or None when Stripe shows nothing paid that is left to refund. Errors from Stripe reach the caller."""
    stripe.api_key = settings.STRIPE_SECRET
    status, _, invoice = _paid_period(stripe.Subscription.retrieve(subscription_id))
    charge = invoice.get("charge") if status == "paid" else None
    base = _base_line(invoice) if charge else None
    if not base or base[2] <= at:
        return None
    amount, start, end = base
    # stripe_billing.py: a period that began after at, as a renewal charged just before a hand over at the turn of a
    # month did, is unused whole, and never more than its base.
    unused = int(amount * min(1, (end - at) / (end - start)))
    cents = min(unused, charge["amount"]) - (charge.get("amount_refunded") or 0)
    if cents <= 0:
        return None
    refund = stripe.Refund.create(charge=charge["id"], amount=cents)
    dollars = cents / 100.0
    PaymentHistory.objects.create(
        user=user,
        payment_date=datetime.datetime.now(),
        payment_amount=-int(round(dollars)),
        payment_provider="stripe",
        payment_identifier=refund.id,
        refunded=True,
    )
    logging.user(
        user, "~FRRefunded the unused month of team subscription %s: $%.2f" % (subscription_id, dollars)
    )
    return dollars


def _base_line(invoice):
    """(cents, start, end) of the team plan's base an invoice charged and the service period it paid for: its first
    line that charged anything for a team plan's price (price_plan). None when it has none."""
    for line in (invoice.get("lines") or {}).get("data") or []:
        period = line.get("period") or {}
        if (
            price_plan(line.get("price")) in TEAM_PLANS
            and (line.get("amount") or 0) > 0
            and period.get("start")
            and period.get("end")
        ):
            return (
                line["amount"],
                datetime.datetime.fromtimestamp(period["start"]),
                datetime.datetime.fromtimestamp(period["end"]),
            )
    return None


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
    latest invoice is paid. Stripe starts a renewal's period before charging it, and a renewal it couldn't charge
    is past due, so neither counts. ("reversed", None, the invoice) when the latest invoice's charge was refunded
    in full or disputed, and (None, None, None) otherwise."""
    if subscription.get("status") != "active" or not subscription.get("latest_invoice"):
        return None, None, None
    invoice = stripe.Invoice.retrieve(subscription["latest_invoice"], expand=["charge"])
    if invoice.get("status") != "paid":
        return None, None, None
    charge = invoice.get("charge")
    if charge and (charge.get("refunded") or charge.get("disputed")):
        return "reversed", None, invoice
    period_end = subscription.get("current_period_end")
    if not period_end:
        # stripe_billing.py: newer Stripe API versions keep the period on each subscription item.
        items = (subscription.get("items") or {}).get("data") or []
        period_end = items[0].get("current_period_end") if items else None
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
    team = end_team_now(
        user,
        Team.PROVIDER_STRIPE,
        subscription.id,
        datetime.datetime.fromtimestamp(paid_at) if paid_at else None,
    )
    if team:
        logging.user(user, "~FRTeam %s ended: its Stripe payment was refunded or disputed" % team.pk)


def _end_team_switched_down(user, subscription, plan):
    """The team's own subscription is on a lower plan now, one of the owner's own, as a switch down leaves it once
    the month paid for ends. The team ends then, and the owner is on that plan once Stripe has collected its first
    payment, or on a higher one of their own they had besides (apps/team/billing.py end_team_switched_down). A plan
    Stripe collects only after the team ended starts then (finish_switch_down). Returns True when it ended the team or
    started the plan."""
    if not _team_billed_by(user.pk, subscription.id).exists():
        return False
    plan_paid = _paid_period(subscription)[0] == "paid"
    team, own_plan = end_team_switched_down(user, Team.PROVIDER_STRIPE, subscription.id, plan, plan_paid)
    if team:
        logging.user(user, "~FCTeam %s ended on its switch down to %s, now on %s" % (team.pk, plan, own_plan))
        return True
    if plan_paid and finish_switch_down(user, Team.PROVIDER_STRIPE, subscription.id, plan):
        logging.user(user, "~FCTeam switch down to %s finished once Stripe collected it" % plan)
        return True
    return False


def _scheduled_plan(subscription):
    """The plan a scheduled switch down moves the subscription to once its current phase ends, or None."""
    schedule_id = subscription.get("schedule")
    if not schedule_id:
        return None
    schedule = stripe.SubscriptionSchedule.retrieve(schedule_id)
    current_end = (schedule.get("current_phase") or {}).get("end_date")
    for phase in schedule.get("phases") or []:
        if current_end and phase.get("start_date", 0) >= current_end:
            return Profile.stripe_price_plan(_phase_price_id(phase["items"][0]))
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
