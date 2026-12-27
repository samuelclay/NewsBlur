"""Apply already verified App Store transactions to an existing NewsBlur account."""

import datetime

from django.db import transaction
from django.db.models import Max, Q

from apps.profile.models import PaymentHistory, Profile

APPLE_PRODUCTS = {
    "newsblur_premium_auto_renew_36": ("premium", "ios-subscription", 36, 1),
    "newsblur_premium_archive": ("archive", "ios-archive-subscription", 99, 2),
    # Archive Extra shares Archive's rank, so switching between them is a same-tier change of the Listen allowance.
    "newsblur_premium_archive_extra": ("archive_extra", "ios-archive-extra-subscription", 159, 2),
    "newsblur_premium_pro": ("pro", "ios-pro-subscription", 29, 3),
}
APPLE_PROVIDERS = tuple(product[1] for product in APPLE_PRODUCTS.values())


def _apple_date(value):
    try:
        if isinstance(value, bool) or value is None:
            raise ValueError("Missing Apple transaction date")
        return datetime.datetime.utcfromtimestamp(int(value) / 1000)
    except (TypeError, ValueError, OverflowError, OSError) as exc:
        raise ValueError("Invalid Apple transaction date") from exc


def apple_period(transaction):
    """PaymentHistory fields for the period a signed transaction paid for."""
    return {
        "apple_original_transaction_id": transaction["originalTransactionId"],
        "apple_expires_date": _apple_date(transaction["expiresDate"]),
    }


def _can_recover_apple_payment(profile, tier, payment, now):
    if not profile.paid_plan:
        return True
    # apps/profile/models.py may already have activated this tier on a replay
    # seen within its three-day duplicate window, before the real renewal arrived.
    return (
        profile.paid_plan == tier
        and profile.premium_expire is not None
        and not profile.active_provider
        and not payment.apple_expires_date
        and not payment.apple_original_transaction_id
        and payment.payment_date >= now - datetime.timedelta(days=3)
    )


def recover_apple_restore(profile, product_identifier, submitted_identifier):
    from apps.profile.apple_notifications import fetch_apple_restore_transactions

    product = APPLE_PRODUCTS.get(product_identifier)
    if (
        not product
        or not submitted_identifier
        or not submitted_identifier.isascii()
        or not submitted_identifier.isdigit()
    ):
        return
    # Look up a purchase already on this account, never a client-supplied claim.
    # PremiumManager.m can post several historical transactions before the renewal.
    stored = (
        PaymentHistory.objects.filter(
            user=profile.user, payment_provider=product[1], payment_identifier__regex=r"^[0-9]+$"
        )
        .exclude(refunded=True)
        .order_by("-payment_date", "-pk")
        .first()
    )
    if stored is None or not _can_recover_apple_payment(profile, product[0], stored, datetime.datetime.now()):
        return
    transactions = fetch_apple_restore_transactions(stored.payment_identifier)
    if transactions:
        historical, current = transactions
        if current.get("transactionId") == submitted_identifier:
            apply_verified_apple_transaction(current, restore_payment=stored, historical=historical)
    profile.refresh_from_db()


def apply_verified_apple_transaction(transaction_data, now=None, *, restore_payment=None, historical=None):
    """Accept only signature-verified production transactions, never client claims.

    apps/profile/views.py verifies the signed notification and transaction before
    calling here. Existing payment history is the only account ownership evidence;
    an Apple account identifier or untrusted client account token is not sufficient.
    """
    now = now or datetime.datetime.now()
    if transaction_data.get("environment") != "Production":
        return {"status": "ignored", "reason": "environment"}
    product = APPLE_PRODUCTS.get(transaction_data.get("productId"))
    if product is None:
        return {"status": "ignored", "reason": "product"}
    if transaction_data.get("revocationDate") is not None or transaction_data.get("isUpgraded"):
        return {"status": "ignored", "reason": "revoked-or-upgraded"}
    purchase = _apple_date(transaction_data.get("purchaseDate"))
    expiration = _apple_date(transaction_data.get("expiresDate"))
    if purchase >= expiration or purchase > now:
        raise ValueError("Invalid Apple transaction period")
    if expiration <= now:
        return {"status": "ignored", "reason": "expired"}
    identifier = transaction_data.get("transactionId")
    original_identifier = transaction_data.get("originalTransactionId")
    if any(
        not isinstance(value, str) or not value or len(value) > 100
        for value in (identifier, original_identifier)
    ):
        raise ValueError("Invalid Apple transaction identifier")

    tier, provider, amount, rank = product
    ownership = Q(payment_identifier__in=(identifier, original_identifier)) | Q(
        apple_original_transaction_id=original_identifier
    )
    if restore_payment:
        historical_product = APPLE_PRODUCTS.get(historical.get("productId"))
        if (
            not historical_product
            or historical_product[1] != restore_payment.payment_provider
            or historical.get("environment") != "Production"
            or historical.get("revocationDate") is not None
            or historical.get("originalTransactionId") != original_identifier
            or historical.get("transactionId") != restore_payment.payment_identifier
        ):
            return {"status": "unmatched"}
        historical_purchase = _apple_date(historical.get("purchaseDate"))
        historical_expiration = _apple_date(historical.get("expiresDate"))
        if historical_purchase >= historical_expiration or historical_purchase > purchase:
            return {"status": "unmatched"}
        ownership |= Q(payment_identifier=restore_payment.payment_identifier)

    def owners():
        return set(
            # Payments kept from a deleted account (apps/profile/models.py) have no user to renew.
            PaymentHistory.objects.filter(
                ownership, payment_provider__in=APPLE_PROVIDERS, user__isnull=False
            ).values_list("user_id", flat=True)
        )

    with transaction.atomic():
        user_ids = owners()
        if not user_ids:
            return {"status": "unmatched"}
        if len(user_ids) != 1:
            return {"status": "ambiguous"}
        user_id = user_ids.pop()
        if restore_payment and user_id != restore_payment.user_id:
            return {"status": "unmatched"}
        profile = Profile.objects.select_for_update().select_related("user").get(user_id=user_id)
        if owners() != {user_id}:
            return {"status": "ambiguous"}
        paid = profile.is_premium and not profile.is_premium_trial
        if paid and profile.premium_expire is None:
            return {"status": "ignored", "reason": "lifetime", "user_id": user_id}
        current_rank = (3 if profile.is_pro else 2 if profile.is_archive else 1) if paid else 0
        if paid and current_rank != rank:
            # apps/profile/models.py has one shared tier/expiry, so a lower-tier
            # or upgrade transaction needs separate entitlement reconciliation.
            return {"status": "ignored", "reason": "cross-tier", "user_id": user_id}

        payments = PaymentHistory.objects.filter(user_id=user_id, payment_provider__in=APPLE_PROVIDERS)
        payment = payments.filter(payment_identifier=identifier).first()
        duplicate = bool(payment and payment.apple_expires_date)
        if payment and payment.refunded:
            return {"status": "ignored", "reason": "refunded", "user_id": user_id}
        if restore_payment:
            source = (
                payments.select_for_update()
                .filter(
                    pk=restore_payment.pk,
                    payment_identifier=restore_payment.payment_identifier,
                    payment_provider=historical_product[1],
                )
                .first()
            )
            if (
                source is None
                or source.refunded
                or source.apple_original_transaction_id not in (None, "", original_identifier)
                or payments.filter(ownership, refunded=True).exists()
            ):
                return {"status": "unmatched"}
            if not _can_recover_apple_payment(profile, tier, source, now):
                return {"status": "ignored", "reason": "already-paid", "user_id": user_id}
            # apps/profile/models.py timestamps legacy receipts at restore time.
            # Correct the replay's date so it cannot add another year to a signed renewal.
            # Legacy clients can also reuse the original ID for *every* period.
            # That row keeps its billing date and is reconciled below when current.
            if (
                source.payment_identifier not in (identifier, original_identifier)
                and not source.apple_expires_date
            ):
                source.payment_date = historical_purchase
                source.apple_expires_date = historical_expiration
                source.apple_original_transaction_id = original_identifier
                source.save(
                    update_fields=["payment_date", "apple_expires_date", "apple_original_transaction_id"]
                )
        if duplicate:
            expiration = max(expiration, payment.apple_expires_date)
        if payment is None:
            # Old clients post the original ID and local receipt time. Reconcile
            # that period in place in apps/profile/models.py's payment ledger.
            payment = (
                payments.filter(
                    payment_provider=provider,
                    payment_identifier=original_identifier,
                    apple_expires_date__isnull=True,
                    payment_date__gte=purchase - datetime.timedelta(minutes=5),
                    payment_date__lt=expiration,
                )
                .exclude(refunded=True)
                .order_by("payment_date")
                .first()
            )
        if payment is None:
            payment = PaymentHistory(user_id=user_id)
        payment.payment_identifier = identifier
        payment.apple_original_transaction_id = original_identifier
        payment.apple_expires_date = expiration
        payment.payment_date = purchase
        payment.payment_provider = provider
        # PaymentHistory stores integer USD plan prices, as the existing iOS
        # client receipt paths in apps/profile/models.py do, not Apple proceeds.
        payment.payment_amount = amount
        payment.save()

        previous_expiration = profile.premium_expire
        target_expiration = max(
            expiration,
            previous_expiration if current_rank == rank and previous_expiration else expiration,
        )
        profile.premium_expire = target_expiration
        profile.save(update_fields=["premium_expire"])

    # Commit the durable receipt before apps/profile/models.py sends activation
    # tasks. A failed activation can be retried even when the receipt exists.
    if tier in ("archive", "archive_extra"):
        # Archive and Archive Extra share a rank, so a replayed or late notification for an older transaction
        # of either one also gets here. Only the newer of the two verified purchases decides between them, which
        # is what an App Store crossgrade produces. Extra billed by Stripe, PayPal or Google Play
        # (Profile.active_provider in apps/profile/models.py) isn't in Apple's history, so an Apple Archive
        # transaction never takes that away.
        other_provider = (
            "ios-archive-subscription" if tier == "archive_extra" else "ios-archive-extra-subscription"
        )
        other_latest = (
            PaymentHistory.objects.filter(
                user_id=user_id, payment_provider=other_provider, apple_expires_date__isnull=False
            )
            .exclude(refunded=True)
            .aggregate(latest=Max("payment_date"))["latest"]
        )
        # Purchases at the same moment keep Extra rather than take it away.
        if not other_latest:
            newest_purchase = True
        elif tier == "archive_extra":
            newest_purchase = purchase >= other_latest
        else:
            newest_purchase = purchase > other_latest
        if tier == "archive_extra" and newest_purchase:
            profile.activate_archive_extra()
        else:
            downgrade = tier == "archive" and newest_purchase and not profile.active_provider
            profile.activate_archive(downgrade_extra=downgrade)
    else:
        getattr(profile, "activate_%s" % tier)()
    with transaction.atomic():
        profile = Profile.objects.select_for_update().get(user_id=user_id)
        fresh_rank = 3 if profile.is_pro else 2 if profile.is_archive else 1
        if profile.premium_expire is None or fresh_rank != rank:
            return {"status": "duplicate" if duplicate else "processed", "user_id": user_id}
        latest_expiration = (
            PaymentHistory.objects.filter(
                user_id=user_id,
                payment_provider=provider,
                apple_original_transaction_id=original_identifier,
            )
            .exclude(refunded=True)
            .aggregate(expiration=Max("apple_expires_date"))["expiration"]
        )
        # Activation can infer dates through setup_premium_history in
        # apps/profile/models.py. Concurrent signed renewals must also survive.
        profile.premium_expire = max(
            profile.premium_expire, target_expiration, latest_expiration or target_expiration
        )
        profile.save(update_fields=["premium_expire"])
    return {"status": "duplicate" if duplicate else "processed", "user_id": user_id}
