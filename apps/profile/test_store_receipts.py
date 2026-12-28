import base64
import datetime
import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httplib2
from appstoreserverlibrary.api_client import APIException
from appstoreserverlibrary.models.Environment import Environment
from appstoreserverlibrary.models.JWSTransactionDecodedPayload import (
    JWSTransactionDecodedPayload,
)
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, TransactionTestCase
from googleapiclient.errors import HttpError

from apps.profile import store_receipts
from apps.profile.models import (
    MGiftCode,
    MRedeemedCode,
    PaymentHistory,
    Profile,
    StripeIds,
)
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed

DAY = 86400
PREMIUM, ARCHIVE, PRO = "newsblur_premium_auto_renew_36", "newsblur_premium_archive", "newsblur_premium_pro"
PLAY_PREMIUM, PLAY_ARCHIVE, PLAY_PRO = "nb.premium.36", "nb.premium.archive.99", "nb.premium.pro.299"


def apple_transaction(identifier, product=PREMIUM, original=None, days_left=300, **changes):
    now = time.time()
    fields = {
        "environment": Environment.PRODUCTION,
        "productId": product,
        "transactionId": identifier,
        "originalTransactionId": original or identifier,
        "purchaseDate": int((now + (days_left - 365) * DAY) * 1000),
        "expiresDate": int((now + days_left * DAY) * 1000),
        "revocationDate": None,
        "isUpgraded": None,
        **changes,
    }
    return JWSTransactionDecodedPayload(**fields)


class FakeAppStore:
    """Answers apps/profile/apple_notifications.py as the App Store Server API does."""

    def __init__(self):
        self.purchases = {Environment.PRODUCTION: [], Environment.SANDBOX: []}
        self.is_down = False
        self.is_sandbox_down = False

    def sell(self, *args, environment=Environment.PRODUCTION, **kwargs):
        transaction = apple_transaction(*args, **kwargs)
        self.purchases[environment].append(transaction)
        return transaction

    def client(self, environment=Environment.PRODUCTION):
        def get_transaction_info(identifier):
            if self.is_down or (self.is_sandbox_down and environment == Environment.SANDBOX):
                raise APIException(500)
            if len(identifier) > 18:
                raise APIException(400, 4000006)
            for transaction in self.purchases[environment]:
                if transaction.transactionId == identifier:
                    return SimpleNamespace(signedTransactionInfo=transaction)
            raise APIException(404, 4040010)

        def get_all_subscription_statuses(original, status=None):
            live = [
                SimpleNamespace(status=1, originalTransactionId=original, signedTransactionInfo=transaction)
                for transaction in self.purchases[environment]
                if transaction.originalTransactionId == original
                and transaction.expiresDate > time.time() * 1000
            ]
            return SimpleNamespace(data=[SimpleNamespace(lastTransactions=live)])

        return SimpleNamespace(
            get_transaction_info=get_transaction_info,
            get_all_subscription_statuses=get_all_subscription_statuses,
        )

    def verifier(self, environment):
        return SimpleNamespace(verify_and_decode_signed_transaction=lambda signed: signed)


class FakePlayStore:
    """Answers Profile._google_play_service (apps/profile/models.py) as the Play Developer API does."""

    def __init__(self):
        self.orders_by_id = {}
        self.subscriptions = {}
        self.is_down = False

    def sell(self, order_id, product, days_left=300, state="SUBSCRIPTION_STATE_ACTIVE", order="PROCESSED"):
        token = "token-" + order_id
        expiry = datetime.datetime.utcnow() + datetime.timedelta(days=days_left)
        self.orders_by_id[order_id] = {"orderId": order_id, "state": order, "purchaseToken": token}
        self.subscriptions[token] = {
            "latestOrderId": order_id,
            "subscriptionState": state,
            "lineItems": [{"productId": product, "expiryTime": expiry.isoformat() + "Z"}],
        }
        return token

    def _request(self, answers, key, missing):
        def execute():
            if self.is_down:
                raise HttpError(httplib2.Response({"status": 503}), b"{}")
            if key not in answers:
                raise HttpError(httplib2.Response({"status": missing}), b"{}")
            return answers[key]

        return SimpleNamespace(execute=execute)

    def service(self, *args, **kwargs):
        service = MagicMock()
        service.orders().get = lambda packageName, orderId: self._request(self.orders_by_id, orderId, 404)
        service.purchases().subscriptionsv2().get = lambda packageName, token: self._request(
            self.subscriptions, token, 400
        )
        return service


class StoreReceiptMixin:
    def setUp(self):
        self.app_store = FakeAppStore()
        self.play_store = FakePlayStore()
        for target, replacement in (
            ("apps.profile.apple_notifications._restore_client", self.app_store.client),
            ("apps.profile.apple_notifications.apple_verifier", self.app_store.verifier),
            ("apps.profile.models.Profile._google_play_service", self.play_store.service),
        ):
            patcher = patch(target, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in (
            "apps.profile.tasks.EmailNewPremiumTrial.delay",
            "apps.profile.tasks.EmailNewPremium.delay",
            "apps.profile.tasks.EmailNewPremiumPro.delay",
            "apps.profile.tasks.EmailStaffPremiumUpgrade.delay",
            "apps.profile.models.SchedulePremiumSetup.apply_async",
            "apps.profile.models.UserSubscription.queue_new_feeds",
            "apps.profile.models.UserSubscription.schedule_fetch_archive_feeds_for_user",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.reader = self.create_reader("reader")
        self.client.force_login(self.reader)

    def create_reader(self, username, **profile):
        user = User.objects.create_user(username=username)
        fields = {"is_premium": False, "is_premium_trial": False, "premium_expire": None, **profile}
        Profile.objects.filter(user=user).update(**fields)
        return user

    def plan(self, user=None):
        return Profile.objects.get(user=user or self.reader).paid_plan

    def post_ios(self, identifier, product=PREMIUM):
        return self.client.post(
            "/profile/save_ios_receipt/",
            {"transaction_identifier": identifier, "product_identifier": product},
        )

    def post_android(self, order_id, product=PLAY_PREMIUM):
        return self.client.post(
            "/profile/save_android_receipt/", {"order_id": order_id, "product_id": product}
        )

    def recheck(self):
        from apps.profile.tasks import RecheckStoreReceipts

        RecheckStoreReceipts()


class StoreReceiptTestCase(StoreReceiptMixin, TestCase):
    pass


class Test_AppleReceipts(StoreReceiptTestCase):
    def test_a_purchase_apple_never_made_is_refused(self):
        for identifier in ("999999999999999", "9" * 19, "9" * 40, "FAKE_TXN_1", "", "٣٣٣"):
            with self.subTest(identifier=identifier):
                self.assertEqual(self.post_ios(identifier, PRO).status_code, 403)
                self.assertIsNone(self.plan())
        self.assertFalse(self.reader.payments.exists())

    def test_a_sandbox_outage_does_not_make_an_unknown_purchase_pass(self):
        self.app_store.is_sandbox_down = True

        self.assertEqual(self.post_ios("999999999999999").status_code, 403)
        self.assertIsNone(self.plan())

    def test_the_plan_and_its_length_come_from_apple(self):
        bought = self.app_store.sell("230000000000001", ARCHIVE, days_left=200)

        response = self.post_ios(bought.transactionId, PRO)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.plan(), "archive")
        self.assertFalse(response.json()["is_pro"])
        payment = self.reader.payments.get()
        self.assertEqual((payment.payment_provider, payment.payment_amount), ("ios-archive-subscription", 99))
        expires = Profile.objects.get(user=self.reader).premium_expire
        self.assertEqual((expires - datetime.datetime.now()).days, 199)

    def test_an_expired_subscription_can_be_restored_but_buys_nothing(self):
        self.app_store.sell("230000000000001", days_left=-20)

        self.assertEqual(self.post_ios("230000000000001").status_code, 200)

        self.assertIsNone(self.plan())
        self.assertFalse(self.reader.payments.exists())

    def test_a_refunded_purchase_buys_nothing(self):
        self.app_store.sell("230000000000001", revocationDate=int(time.time() * 1000))

        self.post_ios("230000000000001")

        self.assertIsNone(self.plan())

    def test_a_renewal_sent_under_the_original_id_counts(self):
        """Old iOS clients send the first purchase's id for every renewal (forum #13799)."""
        self.app_store.sell("230000000000001", days_left=-65)
        self.app_store.sell("230000000000002", original="230000000000001", days_left=300)
        self.reader.payments.create(
            payment_date=datetime.datetime.now() - datetime.timedelta(days=430),
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier="230000000000001",
        )

        self.post_ios("230000000000001")

        self.assertEqual(self.plan(), "premium")
        self.assertEqual(self.reader.payments.count(), 2)

    def test_one_subscription_pays_for_one_account(self):
        self.app_store.sell("230000000000001")
        self.post_ios("230000000000001")
        friend = self.create_reader("friend")
        self.client.force_login(friend)

        self.assertEqual(self.post_ios("230000000000001").status_code, 403)
        self.assertIsNone(self.plan(friend))

        # Its owner can still move it to a new account once the old one's plan has ended.
        Profile.objects.filter(user=self.reader).update(is_premium=False)
        self.assertEqual(self.post_ios("230000000000001").status_code, 200)
        self.assertEqual(self.plan(friend), "premium")

    def test_a_later_renewal_cannot_pay_for_another_account_either(self):
        self.app_store.sell("230000000000001", days_left=-65)
        self.app_store.sell("230000000000002", original="230000000000001")
        self.post_ios("230000000000002")
        self.app_store.sell("230000000000003", original="230000000000001", days_left=364)
        friend = self.create_reader("friend")
        self.client.force_login(friend)

        for identifier in ("230000000000001", "230000000000002", "230000000000003"):
            with self.subTest(identifier=identifier):
                self.assertEqual(self.post_ios(identifier).status_code, 403)
                self.assertIsNone(self.plan(friend))

    def test_an_app_that_has_no_transaction_id_still_activates(self):
        """StoreKit gives some real buyers no id. Sam chose to keep activating them (December 2026)."""
        self.assertEqual(self.post_ios("missing").status_code, 200)

        self.assertEqual(self.plan(), "premium")


class Test_UncheckedReceipts(StoreReceiptTestCase):
    """While Apple or Google is down a purchase turns the plan on at once and is checked later."""

    def test_a_real_purchase_made_during_an_outage_stays(self):
        self.app_store.sell("230000000000001", days_left=200)
        self.app_store.is_down = True
        self.assertEqual(self.post_ios("230000000000001").status_code, 200)
        self.assertEqual(self.plan(), "premium")

        self.recheck()
        self.assertEqual(self.plan(), "premium", "Apple is still down")

        self.app_store.is_down = False
        self.recheck()
        self.assertEqual(self.plan(), "premium")
        self.assertIsNotNone(self.reader.payments.get().apple_expires_date)

        self.app_store.purchases[Environment.PRODUCTION].clear()
        self.recheck()
        self.assertEqual(self.plan(), "premium", "a confirmed purchase isn't checked again")

    def test_a_made_up_purchase_loses_its_plan_once_the_store_answers(self):
        for post, identifier in ((self.post_ios, "999999999999999"), (self.post_android, "GPA.1-2-3-4")):
            with self.subTest(identifier=identifier):
                self.app_store.is_down = self.play_store.is_down = True
                post(identifier)
                self.assertEqual(self.plan(), "premium")

                self.app_store.is_down = self.play_store.is_down = False
                self.recheck()

                self.assertIsNone(self.plan())
                self.assertFalse(self.reader.payments.exists())
                # The nightly history sync turns a plan on for anyone with paid time left.
                Profile.objects.get(user=self.reader).setup_premium_history()
                self.assertIsNone(self.plan())

    def test_losing_an_unconfirmed_upgrade_keeps_the_plan_already_paid_for(self):
        for number, (product, plan) in enumerate(((PREMIUM, "premium"), (ARCHIVE, "archive"))):
            with self.subTest(plan=plan):
                reader = self.create_reader("upgrader-%s" % plan)
                self.client.force_login(reader)
                bought = self.app_store.sell("23000000000000%s" % number, product, days_left=100)
                self.post_ios(bought.transactionId, product)
                paid_until = Profile.objects.get(user=reader).premium_expire
                self.play_store.is_down = True
                self.post_android("GPA.1-2-3-%s" % number, PLAY_PRO)
                self.assertEqual(self.plan(reader), "pro")

                self.play_store.is_down = False
                self.recheck()

                self.assertEqual(self.plan(reader), plan)
                self.assertEqual(Profile.objects.get(user=reader).premium_expire, paid_until)

    def test_several_made_up_purchases_do_not_vouch_for_each_other(self):
        self.app_store.is_down = self.play_store.is_down = True
        self.post_ios("999999999999991", PREMIUM)
        self.post_ios("999999999999992", ARCHIVE)
        self.post_android("GPA.1-2-3-4", PLAY_PRO)
        self.assertEqual(self.plan(), "pro")

        self.app_store.is_down = False
        self.recheck()
        self.play_store.is_down = False
        self.recheck()

        self.assertIsNone(self.plan())
        self.assertFalse(self.reader.payments.exists())

    def test_losing_an_unconfirmed_plan_puts_a_trial_back_as_it_was(self):
        trial_ends = datetime.datetime.now().replace(microsecond=0) + datetime.timedelta(days=20)
        reader = self.create_reader(
            "trial", is_premium=True, is_premium_trial=True, premium_expire=trial_ends
        )
        self.client.force_login(reader)
        self.app_store.is_down = True
        self.post_ios("999999999999999", PRO)
        self.assertEqual(self.plan(reader), "pro")

        self.app_store.is_down = False
        self.recheck()

        profile = Profile.objects.get(user=reader)
        self.assertEqual((profile.is_premium, profile.is_premium_trial, profile.is_pro), (True, True, False))
        self.assertEqual(profile.premium_expire, trial_ends)

    def test_a_plan_that_ran_out_does_not_come_back(self):
        lapsed = {
            "a yearly plan from the store": ("android-archive", "GPA.9-9-9-9", 99, (800,)),
            "a monthly plan from the web": ("stripe", None, 29, (240, 210, 180)),
        }
        for name, (provider, identifier, amount, days_ago) in lapsed.items():
            with self.subTest(name):
                reader = self.create_reader(provider)
                self.client.force_login(reader)
                for days in days_ago:
                    reader.payments.create(
                        payment_date=datetime.datetime.now() - datetime.timedelta(days=days),
                        payment_amount=amount,
                        payment_provider=provider,
                        payment_identifier=identifier,
                    )
                self.app_store.is_down = True
                self.post_ios("999999999999999")
                self.assertEqual(self.plan(reader), "premium")

                self.app_store.is_down = False
                self.recheck()

                self.assertIsNone(self.plan(reader))

    def test_a_real_purchase_outlasts_an_unconfirmed_one(self):
        """The real one can come first or second, and by itself or while the store is still down."""
        for number, order in enumerate((("real", "fake"), ("fake", "real"))):
            for is_down in (True, False):
                with self.subTest(order=order, is_down=is_down):
                    reader = self.create_reader("buyer-%s-%s" % (order[0], is_down))
                    self.client.force_login(reader)
                    real = "23000000000%s%s" % (number, int(is_down))
                    self.app_store.sell(real, ARCHIVE, days_left=200)
                    for purchase in order:
                        self.app_store.is_down = is_down or purchase == "fake"
                        self.post_ios(real if purchase == "real" else "999999999999991", PRO)
                        if purchase == "real" and not is_down:
                            self.assertIn(self.plan(reader), ("archive", "pro"))

                    self.app_store.is_down = False
                    self.recheck()

                    self.assertEqual(self.plan(reader), "archive")
                    self.assertEqual(reader.payments.get().payment_identifier, real)
                    expires = Profile.objects.get(user=reader).premium_expire
                    self.assertEqual((expires - datetime.datetime.now()).days, 199)

    def test_a_real_upgrade_survives_a_made_up_purchase_settled_before_it(self):
        self.app_store.sell("230000000000001", ARCHIVE, days_left=200)
        self.app_store.is_down = self.play_store.is_down = True
        self.post_android("GPA.1-2-3-4", PLAY_PREMIUM)
        self.post_ios("230000000000001", ARCHIVE)
        self.assertEqual(self.plan(), "archive")

        self.play_store.is_down = False
        self.recheck()
        self.assertEqual(self.plan(), "archive")

        self.app_store.is_down = False
        self.recheck()
        self.assertEqual(self.plan(), "archive")

    def test_a_plan_bought_on_the_web_keeps_its_muted_sites_muted(self):
        for name, is_active in (("read", True), ("muted", False)):
            feed = Feed.objects.create(
                feed_address="https://%s.test/rss" % name, feed_link="https://%s.test" % name, feed_title=name
            )
            UserSubscription.objects.create(user=self.reader, feed=feed, active=is_active)
        self.app_store.is_down = True
        self.post_ios("999999999999991", PRO)
        self.app_store.is_down = False
        UserSubscription.objects.filter(feed__feed_title="muted").update(active=False)

        # Buying Archive with Stripe, as its webhooks record it
        Profile.objects.filter(user=self.reader).update(stripe_id="cus_1")
        StripeIds.objects.create(user=self.reader, stripe_id="cus_1")
        now = datetime.datetime.now()
        PaymentHistory.objects.create(
            user=self.reader, payment_date=now, payment_amount=99, payment_provider="stripe"
        )
        plan = SimpleNamespace(id=Profile.plan_to_stripe_price("archive"), active=True)
        subscription = SimpleNamespace(plan=plan, cancel_at=None)
        with patch.object(Profile, "retrieve_stripe_ids"), patch(
            "stripe.Customer.retrieve", return_value=SimpleNamespace(id="cus_1")
        ), patch("stripe.Charge.list", return_value=SimpleNamespace(data=[])), patch(
            "stripe.Subscription.list", return_value=SimpleNamespace(data=[subscription])
        ):
            self.recheck()

        self.assertEqual(self.plan(), "archive")
        active = UserSubscription.objects.filter(user=self.reader, active=True)
        self.assertEqual([sub.feed.feed_title for sub in active], ["read"])

    def redeem_gift(self, tier, duration):
        gift = MGiftCode.add(gift_tier=tier, duration=duration, payment=MGiftCode.TIER_PRICES[tier])
        self.addCleanup(gift.delete)
        self.addCleanup(MRedeemedCode.objects.filter(gift_code=gift.gift_code).delete)
        with patch("apps.profile.tasks.EmailStaffNotification.delay"):
            MRedeemedCode.redeem(User.objects.get(pk=self.reader.pk), gift.gift_code)
        return MRedeemedCode.objects.get(gift_code=gift.gift_code)

    def test_a_gift_outlasts_an_unconfirmed_purchase(self):
        for tier in ("archive", "pro"):
            with self.subTest(tier):
                self.app_store.is_down = True
                self.post_ios("999999999999991", PREMIUM)
                self.redeem_gift(tier, duration=365)
                self.assertEqual(self.plan(), tier)

                self.app_store.is_down = False
                self.recheck()

                self.assertFalse(self.reader.payments.filter(payment_provider="ios-subscription").exists())
                self.assertEqual(self.plan(), tier)

    def test_a_gift_that_ran_out_does_not_come_back(self):
        redeemed = self.redeem_gift("archive", duration=30)
        long_ago = datetime.datetime.now() - datetime.timedelta(days=400)
        redeemed.update(redeemed_date=long_ago)
        self.reader.payments.update(payment_date=long_ago)
        Profile.objects.filter(user=self.reader).update(
            is_premium=False, is_archive=False, premium_expire=None
        )
        self.app_store.is_down = True
        self.post_ios("999999999999991", PREMIUM)

        self.app_store.is_down = False
        self.recheck()

        self.assertIsNone(self.plan())

    def test_app_review_can_buy_each_plan_in_turn(self):
        for number, (product, plan) in enumerate(((PREMIUM, "premium"), (ARCHIVE, "archive"), (PRO, "pro"))):
            bought = self.app_store.sell(
                "200000000000000%s" % number, product, environment=Environment.SANDBOX
            )
            self.assertEqual(self.post_ios(bought.transactionId, product).status_code, 200)
            self.assertEqual(self.plan(), plan)

        for bought in self.app_store.purchases[Environment.SANDBOX]:
            bought.expiresDate = int((time.time() - 60) * 1000)
        self.recheck()
        self.assertIsNone(self.plan())

    def test_a_purchase_that_turns_out_to_be_another_plan_gets_that_plan(self):
        self.app_store.sell("230000000000001", PREMIUM)
        self.app_store.is_down = True
        self.post_ios("230000000000001", PRO)
        self.assertEqual(self.plan(), "pro")

        self.app_store.is_down = False
        self.recheck()

        self.assertEqual(self.plan(), "premium")
        self.assertEqual(self.reader.payments.get().payment_provider, "ios-subscription")

    def test_a_test_purchase_works_until_its_test_subscription_ends(self):
        """App Review buys in Apple's sandbox with the live app, and has to see the plan turn on."""
        bought = self.app_store.sell("2000000000000001", ARCHIVE, environment=Environment.SANDBOX)
        self.post_ios(bought.transactionId, ARCHIVE)
        self.assertEqual(self.plan(), "archive")

        self.recheck()
        self.assertEqual(self.plan(), "archive")

        bought.expiresDate = int((time.time() - 60) * 1000)
        self.recheck()
        self.assertIsNone(self.plan())
        self.post_ios(bought.transactionId, ARCHIVE)
        self.assertIsNone(self.plan(), "an old test purchase can't be sent again")

    def test_an_unconfirmed_purchase_earns_no_credit_toward_a_stripe_plan(self):
        self.app_store.is_down = True
        self.post_ios("999999999999999", ARCHIVE)

        charge = SimpleNamespace(id="ch_1", amount=9900, amount_refunded=0)
        with patch.object(Profile, "stripe_customer", return_value=SimpleNamespace(id="cus_1")), patch.object(
            Profile, "latest_subscription_charges", return_value=[charge]
        ), patch("stripe.Refund.create", return_value=SimpleNamespace(id="re_1")) as refund:
            Profile.objects.get(user=self.reader).refund_prorated_store_payment_for_provider_switch()

        refund.assert_not_called()


class Test_OverlappingRechecks(StoreReceiptMixin, TransactionTestCase):
    """Three servers run RecheckStoreReceipts (apps/profile/tasks.py) at the same moment."""

    def settle(self, identifier):
        try:
            store_receipts.recheck_payment(PaymentHistory.objects.get(payment_identifier=identifier))
        finally:
            connection.close()

    def test_two_rejected_purchases_settled_at_once_leave_no_plan(self):
        self.app_store.is_down = True
        self.post_ios("999999999999991", PREMIUM)
        self.post_ios("999999999999992", ARCHIVE)
        self.assertEqual(self.plan(), "archive")
        self.app_store.is_down = False

        other = threading.Thread(target=self.settle, args=("999999999999992",))
        running_plans = store_receipts.running_plans

        def read_plans_while_the_other_server_works(user):
            plans = list(running_plans(user))
            if threading.current_thread() is not other and not other.ident:
                other.start()
                other.join(timeout=2)
            return plans

        with patch("apps.profile.store_receipts.running_plans", read_plans_while_the_other_server_works):
            store_receipts.recheck_payment(PaymentHistory.objects.get(payment_identifier="999999999999991"))
            other.join(timeout=20)

        self.assertFalse(other.is_alive())
        self.assertFalse(self.reader.payments.exists())
        self.assertIsNone(self.plan())

    def test_a_slower_server_leaves_a_settled_account_alone(self):
        self.app_store.is_down = True
        self.post_ios("999999999999991", PREMIUM)
        self.app_store.is_down = False
        slower_servers_copy = PaymentHistory.objects.get()
        self.recheck()
        self.assertIsNone(self.plan())
        Profile.objects.filter(user=self.reader).update(is_premium=True, is_archive=True)

        store_receipts.recheck_payment(slower_servers_copy)

        self.assertEqual(self.plan(), "archive")


class Test_GoogleReceipts(StoreReceiptTestCase):
    def notify(self, token, product, kind=4):
        message = {
            "subscriptionNotification": {
                "purchaseToken": token,
                "notificationType": kind,
                "subscriptionId": product,
            }
        }
        data = base64.b64encode(json.dumps(message).encode()).decode()
        return self.client.post(
            "/profile/google_play_rtdn/",
            json.dumps({"message": {"data": data}}),
            content_type="application/json",
        )

    def test_a_purchase_google_never_made_is_refused(self):
        for order_id in ("GPA.6429-8844-7390-8854-65858", ""):
            with self.subTest(order_id=order_id):
                self.assertEqual(self.post_android(order_id, PLAY_PRO).status_code, 403)
                self.assertIsNone(self.plan())
        self.assertFalse(self.reader.payments.exists())

    def test_the_plan_comes_from_google(self):
        self.play_store.sell("GPA.1000-0000-0000-00001", PLAY_ARCHIVE)

        self.assertEqual(self.post_android("GPA.1000-0000-0000-00001", PLAY_PRO).status_code, 200)

        self.assertEqual(self.plan(), "archive")
        self.assertEqual(self.reader.payments.get().payment_provider, "android-archive")

    def test_a_canceled_subscription_runs_to_the_end_of_its_paid_time(self):
        for order_id, days_left, plan in (("GPA.1-1-1-1", -1, None), ("GPA.1-1-1-2", 90, "premium")):
            with self.subTest(days_left=days_left):
                self.play_store.sell(
                    order_id, PLAY_PREMIUM, days_left=days_left, state="SUBSCRIPTION_STATE_CANCELED"
                )
                self.assertEqual(self.post_android(order_id).status_code, 200)
                self.assertEqual(self.plan(), plan)

    def test_a_refunded_order_buys_nothing(self):
        self.play_store.sell("GPA.1-1-1-1", PLAY_PREMIUM, order="REFUNDED")

        self.post_android("GPA.1-1-1-1")

        self.assertIsNone(self.plan())

    def test_one_subscription_pays_for_one_account(self):
        self.play_store.sell("GPA.1-1-1-1", PLAY_PREMIUM)
        self.post_android("GPA.1-1-1-1")
        friend = self.create_reader("friend")
        self.client.force_login(friend)

        self.assertEqual(self.post_android("GPA.1-1-1-1").status_code, 403)
        self.assertIsNone(self.plan(friend))

    def test_a_notification_cannot_name_a_better_plan_than_google_sold(self):
        """Anyone can post to the notification address, so only Google's own record sets the plan."""
        token = self.play_store.sell("GPA.1-1-1-1", PLAY_PREMIUM)
        self.post_android("GPA.1-1-1-1")
        with patch(
            "apps.profile.views.get_google_play_subscription",
            return_value=self.play_store.subscriptions[token],
        ):
            self.notify(token, PLAY_PRO)
        self.assertEqual(self.plan(), "premium")

        with patch("apps.profile.views.get_google_play_subscription", return_value=None):
            self.assertEqual(self.notify(token, PLAY_PRO).status_code, 503, "so that Google sends it again")
        self.assertEqual(self.plan(), "premium")
