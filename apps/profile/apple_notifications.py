"""Verify App Store Server Notifications V2 before updating any account."""

import json
import time
from functools import lru_cache
from pathlib import Path

import attrs
from appstoreserverlibrary.api_client import (
    APIError,
    APIException,
    AppStoreServerAPIClient,
)
from appstoreserverlibrary.models.Environment import Environment
from appstoreserverlibrary.models.Status import Status
from appstoreserverlibrary.signed_data_verifier import (
    SignedDataVerifier,
    VerificationException,
    VerificationStatus,
)
from django.conf import settings
from requests import RequestException

from apps.profile.apple_subscriptions import (
    apply_apple_purchase,
    apply_verified_apple_transaction,
)
from apps.profile.store_receipts import (
    CONFIRMED,
    ENDED,
    UNAVAILABLE,
    UNKNOWN,
    StoreCheck,
)
from utils import log as logging

APPLE_BUNDLE_ID = "com.newsblur.NewsBlur"
APPLE_APP_ID = 463981119
RENEWAL_NOTIFICATIONS = {"SUBSCRIBED", "DID_RENEW", "DID_RECOVER", "RENEWAL_EXTENDED"}


class AppleRestoreUnavailable(RuntimeError):
    pass


def _restore_client(environment=Environment.PRODUCTION):
    directory = Path(settings.NEWSBLUR_DIR) / "config" / "secrets"
    metadata = directory / "app_store_server.json"
    if not metadata.exists():
        return None
    config = json.loads(metadata.read_text())
    return AppStoreServerAPIClient(
        (directory / config["private_key_file"]).read_bytes(),
        config["key_id"],
        config["issuer_id"],
        APPLE_BUNDLE_ID,
        environment,
    )


def fetch_apple_restore_transactions(stored_identifier):
    """Resolve a stored purchase to the signed active period in that same Apple subscription."""
    try:
        client = _restore_client()
        if client is None:
            return None
        verifier = apple_verifier(Environment.PRODUCTION)
        receipt = client.get_transaction_info(stored_identifier)
        old = verifier.verify_and_decode_signed_transaction(receipt.signedTransactionInfo)
        if old.transactionId != stored_identifier or not old.originalTransactionId:
            return None
        statuses = client.get_all_subscription_statuses(old.originalTransactionId, status=[Status.ACTIVE])
        for group in statuses.data or []:
            for item in group.lastTransactions or []:
                if item.status != Status.ACTIVE or item.originalTransactionId != old.originalTransactionId:
                    continue
                current = verifier.verify_and_decode_signed_transaction(item.signedTransactionInfo)
                if current.originalTransactionId == old.originalTransactionId:
                    return attrs.asdict(old), attrs.asdict(current)
    except APIException as exc:
        if exc.api_error in (APIError.ORIGINAL_TRANSACTION_ID_NOT_FOUND, APIError.TRANSACTION_ID_NOT_FOUND):
            return None
        raise AppleRestoreUnavailable("Apple subscription lookup failed") from exc
    except (OSError, KeyError, ValueError, RequestException, VerificationException) as exc:
        raise AppleRestoreUnavailable("Could not verify Apple subscription") from exc
    return None


def _is_paid_now(transaction):
    return (
        transaction.revocationDate is None
        and not transaction.isUpgraded
        and (transaction.expiresDate or 0) > time.time() * 1000
    )


def look_up_apple_purchase(identifier, environment):
    """Ask Apple about a purchase, and find the period of its subscription that is paid for now.

    apps/profile/store_receipts.py calls this with the id an app sent, which can be the first purchase of
    a subscription that has renewed since.
    """
    try:
        client = _restore_client(environment)
        if client is None:
            return StoreCheck(UNAVAILABLE)
        verifier = apple_verifier(environment)
        receipt = client.get_transaction_info(identifier)
        bought = verifier.verify_and_decode_signed_transaction(receipt.signedTransactionInfo)
        if _is_paid_now(bought):
            return StoreCheck(CONFIRMED, transaction=attrs.asdict(bought))
        statuses = client.get_all_subscription_statuses(bought.originalTransactionId, status=[Status.ACTIVE])
        for group in statuses.data or []:
            for item in group.lastTransactions or []:
                current = verifier.verify_and_decode_signed_transaction(item.signedTransactionInfo)
                if current.originalTransactionId == bought.originalTransactionId and _is_paid_now(current):
                    return StoreCheck(CONFIRMED, transaction=attrs.asdict(current))
    except APIException as exc:
        retryable = exc.api_error is not None and exc.api_error.name.endswith("_RETRYABLE")
        if exc.http_status_code in (400, 404) and not retryable:
            return StoreCheck(UNKNOWN)
        logging.debug(" ---> ~FRApple can't check a purchase: %s %s" % (exc.http_status_code, exc.api_error))
        return StoreCheck(UNAVAILABLE)
    except (OSError, KeyError, ValueError, RequestException, VerificationException) as exc:
        logging.debug(" ---> ~FRApple can't check a purchase: %r" % exc)
        return StoreCheck(UNAVAILABLE)
    return StoreCheck(ENDED)


@lru_cache(maxsize=2)
def apple_verifier(environment):
    # AppleRootCA-G3.cer in apps/profile/certificates comes from Apple's PKI site.
    root = Path(__file__).with_name("certificates") / "AppleRootCA-G3.cer"
    return SignedDataVerifier([root.read_bytes()], True, environment, APPLE_BUNDLE_ID, APPLE_APP_ID)


def verify_apple_notification(signed_payload):
    """Try both real Apple environments; never enable unsigned local testing."""
    retryable = None
    for environment in (Environment.PRODUCTION, Environment.SANDBOX):
        verifier = apple_verifier(environment)
        try:
            notification = verifier.verify_and_decode_notification(signed_payload)
            return notification, verifier
        except VerificationException as exc:
            if exc.status == VerificationStatus.RETRYABLE_VERIFICATION_FAILURE:
                retryable = exc
    if retryable:
        raise retryable
    raise VerificationException(VerificationStatus.VERIFICATION_FAILURE)


def verify_apple_transaction(signed_transaction):
    """A transaction the app posted, verified as Apple's for this app in either real environment, as
    verify_apple_notification verifies a notification."""
    retryable = None
    for environment in (Environment.PRODUCTION, Environment.SANDBOX):
        try:
            return apple_verifier(environment).verify_and_decode_signed_transaction(signed_transaction)
        except VerificationException as exc:
            if exc.status == VerificationStatus.RETRYABLE_VERIFICATION_FAILURE:
                retryable = exc
    if retryable:
        raise retryable
    raise VerificationException(VerificationStatus.VERIFICATION_FAILURE)


def process_apple_purchase(user, signed_transaction):
    """A purchase the app posted with the transaction StoreKit signed (apps/profile/views.py save_ios_receipt). Returns
    None once the account's plan follows it, or why it doesn't (apply_apple_purchase)."""
    transaction = verify_apple_transaction(signed_transaction)
    return apply_apple_purchase(user, attrs.asdict(transaction))


def process_apple_notification(signed_payload):
    notification, verifier = verify_apple_notification(signed_payload)
    kind = notification.notificationType
    result = {"notification_type": kind, "notification_uuid": notification.notificationUUID}
    if kind == "TEST":
        return dict(result, status="test")
    if kind not in RENEWAL_NOTIFICATIONS:
        return dict(result, status="ignored", reason="not_a_renewal")
    if not notification.data or not notification.data.signedTransactionInfo:
        raise ValueError("Missing signed transaction")
    transaction = verifier.verify_and_decode_signed_transaction(notification.data.signedTransactionInfo)
    return dict(result, **apply_verified_apple_transaction(attrs.asdict(transaction)))
