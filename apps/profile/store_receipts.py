"""Ask Apple or Google about a purchase before it turns on a plan.

The receipt an app sends (save_ios_receipt and save_android_receipt in apps/profile/views.py) only says
which purchase to ask about. The store says whether it is real, which plan it bought and for how long.
"""

import datetime
import re
from collections import namedtuple

import dateutil.parser
from appstoreserverlibrary.models.Environment import Environment
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from google.auth.exceptions import GoogleAuthError
from googleapiclient.errors import HttpError
from httplib2 import HttpLib2Error

from apps.profile.apple_subscriptions import (
    APPLE_PRODUCTS,
    APPLE_PROVIDERS,
    apple_period,
    apply_verified_apple_transaction,
    recover_apple_restore,
)
from apps.profile.models import (
    GooglePlayIds,
    MGiftCode,
    MRedeemedCode,
    PaymentHistory,
    Profile,
)
from utils import log as logging

# What a store says about a purchase
CONFIRMED = "confirmed"
TEST = "test"  # Made in Apple's sandbox, where App Review and TestFlight buy for free
ENDED = "ended"  # Real, but expired, refunded or not paid for yet
UNKNOWN = "unknown"  # The store never made it
UNAVAILABLE = "unavailable"  # The store can't be asked right now

# What became of a receipt
ACTIVATED = "activated"
UNCHANGED = "unchanged"
REFUSED = "refused"

# transaction is Apple's signed record of the period paid for now, as a dict. The other two are Google's.
StoreCheck = namedtuple("StoreCheck", "answer transaction product_id purchase_token", defaults=(None,) * 3)

APPLE_PREMIUM = "newsblur_premium_auto_renew_36"
GOOGLE_TIMEOUT_SECONDS = 15
GOOGLE_ORDER_ID = re.compile(r"GPA\.[0-9.-]{1,60}")
PLANS = ("free", "trial", *Profile.PAID_PLANS)
STORE_PLANS = {
    "android-subscription": "premium",
    "android-archive": "archive",
    "android-archive-extra": "archive_extra",
    "android-pro": "pro",
    **{provider: plan for plan, provider, *_ in APPLE_PRODUCTS.values()},
}
IOS_ACTIVATIONS = {
    "premium": Profile.activate_ios_premium,
    "archive": Profile.activate_ios_archive,
    "archive_extra": Profile.activate_ios_archive_extra,
    "pro": Profile.activate_ios_pro,
}


def check_apple_purchase(identifier):
    from apps.profile.apple_notifications import look_up_apple_purchase

    # Apple's ids are 64-bit numbers
    if not identifier or not identifier.isascii() or not identifier.isdigit() or len(identifier) > 19:
        return StoreCheck(UNKNOWN)
    check = look_up_apple_purchase(identifier, Environment.PRODUCTION)
    if check.answer != UNKNOWN:
        return check
    # App Review buys in the sandbox with the live app. An unreachable sandbox doesn't make an id Apple
    # has never sold any more likely to be real, so only a purchase found there counts.
    sandbox = look_up_apple_purchase(identifier, Environment.SANDBOX)
    if sandbox.answer == CONFIRMED:
        return sandbox._replace(answer=TEST)
    return sandbox if sandbox.answer == ENDED else check


def live_google_product(subscription):
    """The product a subscriptionsv2 record is paid up for now, or None."""
    items = subscription.get("lineItems", [])
    state = subscription.get("subscriptionState")
    if state == "SUBSCRIPTION_STATE_CANCELED":
        # Canceling stops the renewal, and the plan runs to the end of the time already paid for
        now = datetime.datetime.now(datetime.timezone.utc)
        items = [
            item
            for item in items
            if item.get("expiryTime") and dateutil.parser.parse(item["expiryTime"]) > now
        ]
    elif state not in ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD"):
        return None
    if not items:
        return None
    return max(items, key=lambda item: item.get("expiryTime", "")).get("productId")


def check_google_purchase(order_id):
    if not order_id or not GOOGLE_ORDER_ID.fullmatch(order_id):
        return StoreCheck(UNKNOWN)
    package = settings.GOOGLE_PLAY_PACKAGE_NAME
    try:
        service = Profile._google_play_service(timeout=GOOGLE_TIMEOUT_SECONDS)
        order = service.orders().get(packageName=package, orderId=order_id).execute()
        purchase_token = order.get("purchaseToken")
        if not purchase_token or order.get("state") in ("CANCELED", "REFUNDED"):
            return StoreCheck(ENDED)
        subscription = (
            service.purchases().subscriptionsv2().get(packageName=package, token=purchase_token).execute()
        )
    except HttpError as exc:
        if exc.resp.status in (400, 404):
            return StoreCheck(UNKNOWN)
        if exc.resp.status == 410:  # Expired too long ago for Google to keep
            return StoreCheck(ENDED)
        logging.debug(" ---> ~FRGoogle Play can't check a purchase: %s" % exc)
        return StoreCheck(UNAVAILABLE)
    except (GoogleAuthError, HttpLib2Error, OSError, ValueError) as exc:
        logging.debug(" ---> ~FRGoogle Play can't check a purchase: %s" % exc)
        return StoreCheck(UNAVAILABLE)
    product_id = live_google_product(subscription)
    if not product_id:
        return StoreCheck(ENDED)
    return StoreCheck(CONFIRMED, product_id=product_id, purchase_token=purchase_token)


def is_paying_for_another_account(user, user_ids):
    """
    Whether a subscription already recorded on user_ids can't also pay for this user's account.

    It can when it was recorded on this account before, and when the other account's plan has ended, since
    that is how a reader moves to a new account.
    """
    if user.pk in user_ids:
        return False
    return any(profile.paid_plan for profile in Profile.objects.filter(user_id__in=user_ids))


def unconfirmed(profile):
    """PaymentHistory fields for a purchase no store has confirmed, which recheck_payment settles later."""
    earlier = profile.user.payments.filter(plan_before_check__isnull=False).order_by("pk").first()
    if earlier:
        # The plan the account is on now may rest on that one, so it's no plan to go back to
        plan, expire = earlier.plan_before_check, earlier.expire_before_check
    else:
        plan = "trial" if profile.is_premium and profile.is_premium_trial else profile.paid_plan or "free"
        expire = profile.premium_expire
    return {"plan_before_check": plan, "expire_before_check": expire}


def activate_ios(profile, product_identifier, identifier, payment_fields=None):
    tier = APPLE_PRODUCTS.get(product_identifier, APPLE_PRODUCTS[APPLE_PREMIUM])[0]
    if IOS_ACTIVATIONS[tier](profile, identifier, payment_fields=payment_fields):
        return ACTIVATED
    recover_apple_restore(profile, product_identifier, identifier)
    return UNCHANGED


def apple_owners(transaction, except_payment=None):
    """The accounts an Apple subscription is recorded on."""
    original = transaction["originalTransactionId"]
    payments = PaymentHistory.objects.filter(
        Q(payment_identifier__in=(transaction["transactionId"], original))
        | Q(apple_original_transaction_id=original),
        payment_provider__in=APPLE_PROVIDERS,
        user__isnull=False,
    )
    if except_payment:
        payments = payments.exclude(pk=except_payment.pk)
    return set(payments.values_list("user_id", flat=True))


def record_apple_purchase(user, transaction):
    owners = apple_owners(transaction)
    if is_paying_for_another_account(user, owners):
        return REFUSED
    if owners == {user.pk}:
        # A renewal of a subscription this account already has
        result = apply_verified_apple_transaction(transaction)
        user.profile.refresh_from_db()
        if result.get("reason") not in ("cross-tier", "product"):
            return ACTIVATED if result["status"] == "processed" else UNCHANGED
    return activate_ios(
        user.profile, transaction["productId"], transaction["transactionId"], apple_period(transaction)
    )


def save_apple_receipt(user, product_identifier, identifier):
    profile = user.profile
    if identifier in Profile.STORE_PLACEHOLDER_IDENTIFIERS:
        # StoreKit gave the app no id, so there is nothing to ask Apple about. About one real buyer a
        # month arrives this way, so they keep their plan.
        return activate_ios(profile, product_identifier, identifier)
    check = check_apple_purchase(identifier)
    if check.answer == UNKNOWN:
        return REFUSED
    if check.answer == ENDED:
        return UNCHANGED
    if check.answer == CONFIRMED:
        return record_apple_purchase(user, check.transaction)
    if check.answer == TEST:
        product_identifier = check.transaction["productId"]
    return activate_ios(profile, product_identifier, identifier, unconfirmed(profile))


def google_owners(order_id, purchase_token, except_payment=None):
    """The accounts a Google Play subscription is recorded on."""
    first_order_id = order_id.split("..")[0]  # Renewals add ..0, ..1 and so on
    payments = PaymentHistory.objects.filter(
        Q(payment_identifier=first_order_id) | Q(payment_identifier__startswith=first_order_id + ".."),
        payment_provider__startswith="android",
        user__isnull=False,
    )
    if except_payment:
        payments = payments.exclude(pk=except_payment.pk)
    tokens = GooglePlayIds.objects.filter(purchase_token=purchase_token, user__isnull=False)
    return set(payments.values_list("user_id", flat=True)) | set(tokens.values_list("user_id", flat=True))


def store_google_token(user, order_id, check):
    """google_play_rtdn in apps/profile/views.py finds the account to renew by this token."""
    GooglePlayIds.objects.update_or_create(
        purchase_token=check.purchase_token,
        defaults={"user": user, "product_id": check.product_id, "order_id": order_id},
    )


def record_google_purchase(user, order_id, check):
    if is_paying_for_another_account(user, google_owners(order_id, check.purchase_token)):
        return REFUSED
    store_google_token(user, order_id, check)
    if user.profile.activate_android_premium(order_id, product_id=check.product_id):
        return ACTIVATED
    return UNCHANGED


def save_google_receipt(user, product_id, order_id):
    check = check_google_purchase(order_id)
    if check.answer == UNKNOWN:
        return REFUSED
    if check.answer == ENDED:
        return UNCHANGED
    if check.answer == CONFIRMED:
        return record_google_purchase(user, order_id, check)
    profile = user.profile
    paid = profile.activate_android_premium(
        order_id, product_id=product_id, payment_fields=unconfirmed(profile)
    )
    return ACTIVATED if paid else UNCHANGED


def running_plans(user):
    """
    The plans an account is paid up for. A purchase the store hasn't answered for yet counts until it does.

    A payment made anywhere else counts as Premium, whatever it bought. That keeps the account off the
    free plan, which mutes every site, until setup_premium_history asks Stripe and PayPal for the plan.
    """
    now = datetime.datetime.now()
    payments = user.payments.filter(payment_provider__in=STORE_PLANS, payment_amount__gt=0).exclude(
        refunded=True
    )
    for payment in payments:
        days = 31 if payment.payment_provider == "ios-pro-subscription" else 365
        if (payment.apple_expires_date or payment.payment_date + datetime.timedelta(days=days)) > now:
            yield STORE_PLANS[payment.payment_provider]

    paid_until = Profile.premium_expire_from_payments(
        user.payments.exclude(payment_provider__in=STORE_PLANS)
    )[0]
    if paid_until and paid_until > now:
        yield "premium"

    for redeemed in MRedeemedCode.objects.filter(user_id=user.pk):
        gift = MGiftCode.objects.filter(gift_code__iexact=redeemed.gift_code).first()
        if gift and redeemed.redeemed_date + datetime.timedelta(days=gift.duration_days or 365) > now:
            yield gift.gift_tier


def restore_plan(profile, plan, expire):
    """Put an account back on the plan it had before an unconfirmed payment, or a better one bought since."""
    plan = max([plan, *running_plans(profile.user)], key=PLANS.index)
    if plan == "free":
        profile.deactivate_premium()
    else:
        profile.is_premium = True
        profile.is_premium_trial = plan == "trial"
        profile.is_archive = plan in ("archive", "archive_extra", "pro")
        profile.is_archive_extra = plan == "archive_extra"
        profile.is_pro = plan == "pro"
    profile.premium_expire = expire
    profile.save(
        update_fields=[
            "is_premium",
            "is_premium_trial",
            "is_archive",
            "is_archive_extra",
            "is_pro",
            "premium_expire",
        ]
    )


def recheck_payment(payment):
    """Settle a payment that turned on a plan before its store could confirm it."""
    user, identifier = payment.user, payment.payment_identifier
    is_apple = payment.payment_provider in APPLE_PROVIDERS
    check = check_apple_purchase(identifier) if is_apple else check_google_purchase(identifier)
    if check.answer in (UNAVAILABLE, TEST):
        return

    confirmed = {}
    if check.answer == CONFIRMED and is_apple:
        provider = APPLE_PRODUCTS.get(check.transaction["productId"], APPLE_PRODUCTS[APPLE_PREMIUM])[1]
        owners = apple_owners(check.transaction, except_payment=payment)
        confirmed = {
            "payment_identifier": check.transaction["transactionId"],
            **apple_period(check.transaction),
        }
    elif check.answer == CONFIRMED:
        provider = Profile.android_payment(check.product_id)[0]
        owners = google_owners(identifier, check.purchase_token, except_payment=payment)

    is_confirmed = (
        check.answer == CONFIRMED
        and provider == payment.payment_provider
        and not is_paying_for_another_account(user, owners)
    )
    # Every beat server runs this task, and the reader may be buying something right now. The lock
    # keeps the plan written here in step with the payments it was worked out from.
    with transaction.atomic():
        profile = Profile.objects.select_for_update().get(user=user)
        unsettled = PaymentHistory.objects.filter(pk=payment.pk, plan_before_check__isnull=False)
        if is_confirmed:
            settled = unsettled.update(plan_before_check=None, expire_before_check=None, **confirmed)
        else:
            settled = unsettled.delete()[0]
        if not settled:
            return
        user = profile.user
        if not is_confirmed:
            restore_plan(profile, payment.plan_before_check, payment.expire_before_check)
        elif is_apple:
            # Swaps the year the payment was assumed to buy for the period Apple sold
            profile.premium_expire = payment.expire_before_check
            profile.save(update_fields=["premium_expire"])

    if is_confirmed and not is_apple:
        store_google_token(user, identifier, check)
    else:
        # Moves the expiration to the end of what is paid for, and asks Stripe and PayPal for their plans
        profile.setup_premium_history()
    if is_confirmed:
        logging.user(user, "~BM~FB%s confirmed: %s" % (payment.payment_provider, identifier))
        return

    logging.user(
        user,
        "~BM~FR%s not confirmed, back to %s: %s (%s)"
        % (payment.payment_provider, payment.plan_before_check, identifier, check.answer),
    )
    if check.answer == CONFIRMED and is_apple:
        record_apple_purchase(user, check.transaction)
    elif check.answer == CONFIRMED:
        record_google_purchase(user, identifier, check)
