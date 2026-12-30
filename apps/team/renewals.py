"""Stopping the renewals an account made before a team subscription billed its team, and finding whose PayPal sale a
refund or reversal was for. Both serve plans of an account's own as well as team plans: a team's first Stripe payment
or a hand over stops the owner's own Stripe and PayPal renewals (apps/team/tasks.py StopRenewalsMadeBefore), and
PayPal's refund notices for any plan name only the sale (apps/profile/views.py paypal_webhooks)."""

import stripe
from django.conf import settings
from django.contrib.auth.models import User

from apps.profile.models import PaypalIds, Profile
from apps.team import months
from apps.team.grants import PROVIDER_ERRORS, renewing_subscriptions
from apps.team.models import TeamOwnPlanCredit
from utils import log as logging


def stop_renewals_made_before(user, started_at, kept_id=None, credit_unused=False):
    """Run by StopRenewalsMadeBefore (apps/team/tasks.py): every Stripe and PayPal subscription this account made
    before started_at, a Unix time, that still renews stops at the end of the period paid for, one at a time, since
    Profile.cancel_premium_paypal stops only the first it finds. With credit_unused, for a team subscription that
    starts billing the account's team (apps/team/stripe_billing.py sync_stripe_event), a Stripe one ends at once
    instead and Stripe credits its unused part to the account's balance, which pays toward the account's next
    invoices, and its payment rows pay for no time after it ended (apps/team/payments.py settle_own_plan_credit), work
    recorded first (TeamOwnPlanCredit) so the hourly TeamProGrants finishes it if Stripe can't be read now; a PayPal one
    still runs to the end of its period. kept_id, the subscription that bills the team now,
    and the AI filter usage billing subscription keep running (apps/team/grants.py renewing_subscriptions). Returns
    True once Stripe and PayPal confirm none of them renews. Errors from Stripe or PayPal reach the task, which
    retries."""
    # renewals.py: apps/team/payments.py imports apps/team/tasks.py, which imports this module.
    from apps.team.payments import settle_own_plan_credit

    renewing = _renewing_except(user, started_at, kept_id)
    if renewing is None:
        return False
    profile = Profile.objects.get(user=user)
    for provider, subscription_id in renewing:
        if provider == "stripe" and credit_unused:
            stripe.api_key = settings.STRIPE_SECRET
            cancelled = stripe.Subscription.cancel(subscription_id, prorate=True, invoice_now=True)
            # renewals.py: the plan's payment rows stop paying for the time that turned to credit, now or, when
            # Stripe can't be read now, in a later hour, as the work is recorded first.
            ended_at = cancelled.get("ended_at")
            if not isinstance(ended_at, int):
                ended_at = months.now_unix()
            credit, _ = TeamOwnPlanCredit.objects.get_or_create(
                subscription_id=subscription_id,
                defaults=dict(user=user, ended_date=months.as_datetime(ended_at)),
            )
            settle_own_plan_credit(credit)
        elif provider == "stripe":
            profile.cancel_premium_stripe(subscription_ids=[subscription_id])
        else:
            profile.cancel_premium_paypal(force=True, subscription_ids=[subscription_id])
    if renewing:
        logging.user(user, "~FCStopped renewals made before a team subscription: %s" % renewing)
    return _renewing_except(user, started_at, kept_id) == []


def _renewing_except(user, started_at, kept_id):
    renewing = renewing_subscriptions(user, started_at)
    if renewing is None:
        return None
    return [
        (provider, subscription_id) for provider, subscription_id in renewing if subscription_id != kept_id
    ]


def refunded_sale_user(resource):
    """The account a refunded or reversed PayPal sale was for, from PayPal's own record of the sale and the
    subscription it billed, or None."""
    sale_id = resource.get("sale_id") or resource.get("id")
    if not sale_id:
        return None
    try:
        sale = Profile.paypal_app_api().get("/v1/payments/sale/%s" % sale_id)
    except PROVIDER_ERRORS as e:
        logging.debug(" ---> Couldn't read PayPal sale %s: %s" % (sale_id, e))
        return None
    subscription_id = sale.get("billing_agreement_id")
    if not subscription_id:
        return None
    user_ids = set(PaypalIds.objects.filter(paypal_sub_id=subscription_id).values_list("user_id", flat=True))
    if len(user_ids) != 1:
        return None
    return User.objects.filter(pk=user_ids.pop()).first()
