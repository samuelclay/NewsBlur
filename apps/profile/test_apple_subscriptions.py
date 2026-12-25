import datetime
import json
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric import ec
from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from apps.profile.apple_subscriptions import apply_verified_apple_transaction
from apps.profile.fake_app_store import FakeAppStore
from apps.profile.models import PaymentHistory, Profile


class Test_AppleSubscriptions(TestCase):
    real_setup_premium_history = staticmethod(Profile.setup_premium_history)

    def setUp(self):
        for target in (
            "apps.profile.tasks.EmailNewPremiumTrial.delay",
            "apps.profile.tasks.EmailNewPremium.delay",
            "apps.profile.tasks.EmailNewPremiumPro.delay",
            "apps.profile.tasks.EmailStaffPremiumUpgrade.delay",
            "apps.profile.models.SchedulePremiumSetup.apply_async",
            "apps.profile.models.UserSubscription.queue_new_feeds",
            "apps.profile.models.UserSubscription.schedule_fetch_archive_feeds_for_user",
            "apps.profile.models.Profile.setup_premium_history",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.now = datetime.datetime.now().replace(microsecond=0)
        self.user = User.objects.create_user(username="apple-renewal")
        Profile.objects.filter(user=self.user).update(
            is_premium=False, is_premium_trial=False, premium_expire=self.now - datetime.timedelta(days=5)
        )
        self.original = PaymentHistory.objects.create(
            user=self.user,
            payment_date=self.now - datetime.timedelta(days=370),
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier="1000000000001",
        )
        self.purchase = self.now - datetime.timedelta(days=2)
        self.expiration = self.purchase + datetime.timedelta(days=365)
        self.payload = {
            "environment": "Production",
            "productId": "newsblur_premium_auto_renew_36",
            "transactionId": "1000000000002",
            "originalTransactionId": self.original.payment_identifier,
            "purchaseDate": int(self.purchase.timestamp() * 1000),
            "expiresDate": int(self.expiration.timestamp() * 1000),
        }

    def apply(self, **changes):
        return apply_verified_apple_transaction({**self.payload, **changes}, now=self.now)

    def replay_old_purchase(self):
        old_purchase = self.now - datetime.timedelta(days=740)
        old_transaction = {
            **self.payload,
            "transactionId": "1000000000099",
            "purchaseDate": int(old_purchase.timestamp() * 1000),
            "expiresDate": int((old_purchase + datetime.timedelta(days=365)).timestamp() * 1000),
        }
        # PremiumManager.m replayed an old purchase before delivering the current one.
        self.original.payment_identifier = old_transaction["transactionId"]
        self.original.payment_date = self.purchase - datetime.timedelta(seconds=49)
        self.original.save()
        self.client.force_login(self.user)
        return old_transaction

    def post_renewal_receipt(self):
        return self.client.post(
            "/profile/save_ios_receipt/",
            {
                "transaction_identifier": self.payload["transactionId"],
                "product_identifier": self.payload["productId"],
            },
        )

    def test_ios_restore_recovers_renewal_after_an_old_receipt_was_replayed(self):
        old_transaction = self.replay_old_purchase()
        with patch(
            "apps.profile.apple_notifications.fetch_apple_restore_transactions",
            return_value=(old_transaction, self.payload),
        ):
            for _ in range(2):
                response = self.post_renewal_receipt()
                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.json()["is_premium"])
        self.user.profile.refresh_from_db()
        self.assertTrue(self.user.profile.is_premium)
        self.assertEqual(self.user.profile.premium_expire, self.expiration)
        restored = self.user.payments.get(payment_identifier=self.payload["transactionId"])
        self.assertEqual(restored.apple_original_transaction_id, self.payload["originalTransactionId"])
        self.assertEqual(restored.apple_expires_date, self.expiration)
        self.original.refresh_from_db()
        self.assertEqual(self.original.payment_date, self.now - datetime.timedelta(days=740))
        self.assertEqual(self.user.payments.count(), 2)

    def test_ios_restore_leaves_conflicting_subscription_ownership_untouched(self):
        old_transaction = self.replay_old_purchase()
        other = User.objects.create_user(username="other-owner")
        other.payments.create(
            payment_date=self.purchase,
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier=self.payload["originalTransactionId"],
        )
        with patch(
            "apps.profile.apple_notifications.fetch_apple_restore_transactions",
            return_value=(old_transaction, self.payload),
        ):
            self.assertEqual(self.post_renewal_receipt().status_code, 200)
        self.original.refresh_from_db()
        self.assertIsNone(self.original.apple_original_transaction_id)
        self.assertEqual(self.user.payments.count(), 1)
        self.assertFalse(Profile.objects.get(user=self.user).is_premium)

    def test_renewal_for_a_new_account_ignores_payments_kept_from_a_deleted_one(self):
        """Payments outlive a deleted account (apps/profile/models.py). They aren't a competing owner of
        the Apple subscription when its reader comes back with a new account."""
        former = User.objects.create_user(username="former-account")
        former.payments.create(
            payment_date=self.now - datetime.timedelta(days=740),
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier=self.original.payment_identifier,
        )
        former.delete()

        self.apply()

        self.assertTrue(self.user.payments.filter(payment_identifier=self.payload["transactionId"]).exists())

    def test_renewal_of_a_deleted_account_matches_nobody(self):
        self.user.delete()

        self.assertEqual(self.apply()["status"], "unmatched")

    def test_ios_restore_links_renewal_after_legacy_receipt_activated_premium(self):
        old_transaction = self.replay_old_purchase()
        Profile.objects.filter(user=self.user).update(
            is_premium=True, premium_expire=self.expiration - datetime.timedelta(seconds=49)
        )
        with patch(
            "apps.profile.apple_notifications.fetch_apple_restore_transactions",
            return_value=(old_transaction, self.payload),
        ) as fetch:
            self.assertTrue(self.post_renewal_receipt().json()["is_premium"])
            self.assertTrue(self.post_renewal_receipt().json()["is_premium"])
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, self.expiration)
        self.assertEqual(self.user.payments.filter(apple_expires_date=self.expiration).count(), 1)
        self.assertEqual(fetch.call_count, 1)

    def test_ios_restore_can_retry_after_apple_is_unavailable(self):
        from apps.profile.apple_notifications import AppleRestoreUnavailable

        old_transaction = self.replay_old_purchase()
        with patch(
            "apps.profile.apple_notifications.fetch_apple_restore_transactions",
            side_effect=[AppleRestoreUnavailable(), (old_transaction, self.payload)],
        ):
            self.assertEqual(self.post_renewal_receipt().status_code, 503)
            self.assertEqual(self.user.payments.count(), 1)
            self.assertTrue(self.post_renewal_receipt().json()["is_premium"])

    def test_unrelated_restore_identifier_cannot_link_an_active_subscription(self):
        historical = self.replay_old_purchase()
        with patch(
            "apps.profile.apple_notifications.fetch_apple_restore_transactions",
            return_value=(historical, {**self.payload, "transactionId": "1888888999900"}),
        ):
            self.assertFalse(self.post_renewal_receipt().json()["is_premium"])
        self.original.refresh_from_db()
        self.assertIsNone(self.original.apple_original_transaction_id)

    def test_renewal_restores_free_account_with_verified_expiration(self):
        self.assertEqual(self.apply()["status"], "processed")
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.is_premium)
        self.assertFalse(profile.is_premium_trial)
        self.assertEqual(profile.premium_expire, self.expiration)
        payment = PaymentHistory.objects.get(payment_identifier=self.payload["transactionId"])
        self.assertEqual(payment.payment_date, self.purchase)
        self.assertEqual(payment.apple_expires_date, self.expiration)
        self.assertEqual(payment.apple_original_transaction_id, self.payload["originalTransactionId"])

    def test_replay_does_not_duplicate_payment_or_extend_expiration(self):
        self.apply()
        self.assertEqual(self.apply()["status"], "duplicate")
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 2)
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, self.expiration)

    def test_out_of_order_event_does_not_shorten_later_entitlement(self):
        later = self.expiration + datetime.timedelta(days=30)
        Profile.objects.filter(user=self.user).update(is_premium=True, premium_expire=later)
        self.apply()
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, later)

    def test_paid_cross_tier_purchase_is_left_for_manual_reconciliation(self):
        previous_expiration = self.now + datetime.timedelta(days=300)
        Profile.objects.filter(user=self.user).update(is_premium=True, premium_expire=previous_expiration)
        expiration = self.now + datetime.timedelta(days=30)
        result = self.apply(productId="newsblur_premium_pro", expiresDate=int(expiration.timestamp() * 1000))
        self.assertEqual(result["reason"], "cross-tier")
        profile = Profile.objects.get(user=self.user)
        self.assertFalse(profile.is_pro)
        self.assertEqual(profile.premium_expire, previous_expiration)

    def test_ambiguous_mapping_is_rejected(self):
        other = User.objects.create_user(username="other-apple-renewal")
        PaymentHistory.objects.create(
            user=other,
            payment_date=self.now,
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier=self.original.payment_identifier,
        )
        self.assertEqual(self.apply()["status"], "ambiguous")
        self.assertFalse(Profile.objects.get(user=self.user).is_premium)

    def test_unmatched_mapping_is_rejected(self):
        self.assertEqual(self.apply(originalTransactionId="999", transactionId="998")["status"], "unmatched")

    def test_same_period_legacy_receipt_is_reconciled_without_losing_mapping(self):
        self.original.payment_date = self.purchase + datetime.timedelta(days=1)
        self.original.save()
        self.apply()
        self.original.refresh_from_db()
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.original.payment_identifier, self.payload["transactionId"])
        self.assertEqual(self.original.apple_original_transaction_id, self.payload["originalTransactionId"])
        self.assertEqual(self.original.payment_date, self.purchase)
        self.assertEqual(self.apply(transactionId="1000000000003")["status"], "processed")

    def test_legacy_client_replay_matches_verified_original_id(self):
        self.original.delete()
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=self.purchase,
            payment_amount=36,
            payment_provider="ios-subscription",
            payment_identifier=self.payload["transactionId"],
            apple_original_transaction_id=self.payload["originalTransactionId"],
            apple_expires_date=self.expiration,
        )
        self.assertFalse(self.user.profile.activate_ios_premium(self.payload["originalTransactionId"]))
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 1)

    def test_ineligible_transactions_do_not_write_payments(self):
        for changes in (
            # Xcode's StoreKit testing, which Apple doesn't sign.
            {"environment": "Xcode"},
            {"revocationDate": self.payload["purchaseDate"]},
            {"isUpgraded": True},
            {"expiresDate": int((self.now - datetime.timedelta(days=1)).timestamp() * 1000)},
            {"productId": "unknown"},
        ):
            with self.subTest(changes=changes):
                self.assertEqual(self.apply(**changes)["status"], "ignored")
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 1)
        self.assertFalse(Profile.objects.get(user=self.user).is_premium)

    def test_archive_and_pro_activate_correct_tier(self):
        for product, archive, extra, pro in (
            ("newsblur_premium_archive", True, False, False),
            ("newsblur_premium_archive_extra", True, True, False),
            ("newsblur_premium_pro", True, False, True),
        ):
            with self.subTest(product=product):
                Profile.objects.filter(user=self.user).update(
                    is_premium=False, is_archive=False, is_archive_extra=False, is_pro=False
                )
                self.apply(productId=product, transactionId=product)
                profile = Profile.objects.get(user=self.user)
                self.assertEqual(profile.is_archive, archive)
                self.assertEqual(bool(profile.is_archive_extra), extra)
                self.assertEqual(profile.is_pro, pro)
                self.assertEqual(profile.premium_expire, self.expiration)

    def test_archive_subscriber_switching_to_archive_extra_gets_two_hours(self):
        Profile.objects.filter(user=self.user).update(
            is_premium=True,
            is_archive=True,
            is_archive_extra=False,
            premium_expire=self.now + datetime.timedelta(days=30),
        )
        result = self.apply(productId="newsblur_premium_archive_extra")
        self.assertNotEqual(result.get("reason"), "cross-tier")
        self.assertTrue(Profile.objects.get(user=self.user).is_archive_extra)

    def test_an_old_archive_replay_after_extra_keeps_extra_and_a_newer_archive_downgrades(self):
        def stamp(moment):
            return int(moment.timestamp() * 1000)

        Profile.objects.filter(user=self.user).update(
            is_premium=False, is_archive=False, is_archive_extra=False, is_pro=False
        )
        old_archive = {
            "productId": "newsblur_premium_archive",
            "transactionId": "archive-1",
            "purchaseDate": stamp(self.now - datetime.timedelta(days=20)),
            "expiresDate": stamp(self.now + datetime.timedelta(days=345)),
        }
        self.apply(**old_archive)
        extra = {
            "productId": "newsblur_premium_archive_extra",
            "transactionId": "extra-1",
            "purchaseDate": stamp(self.now - datetime.timedelta(days=2)),
        }
        self.apply(**extra)
        self.assertTrue(Profile.objects.get(user=self.user).is_archive_extra)

        self.apply(**old_archive)
        self.assertTrue(Profile.objects.get(user=self.user).is_archive_extra, "a replayed Archive kept Extra")

        self.apply(
            productId="newsblur_premium_archive",
            transactionId="archive-2",
            purchaseDate=stamp(self.now - datetime.timedelta(days=1)),
        )
        self.assertFalse(
            Profile.objects.get(user=self.user).is_archive_extra, "a newer Archive is a crossgrade"
        )

        self.apply(**extra)
        self.assertFalse(
            Profile.objects.get(user=self.user).is_archive_extra, "a replayed Extra kept Archive"
        )

    def test_an_apple_archive_transaction_keeps_extra_billed_by_another_store(self):
        """Extra bought through Stripe isn't in Apple's history, so a lingering Apple Archive can't undo it."""
        Profile.objects.filter(user=self.user).update(
            is_premium=True,
            is_archive=True,
            is_archive_extra=True,
            is_pro=False,
            active_provider="stripe",
            premium_expire=self.now + datetime.timedelta(days=200),
        )
        self.apply(
            productId="newsblur_premium_archive",
            transactionId="archive-1",
            purchaseDate=int((self.now - datetime.timedelta(days=1)).timestamp() * 1000),
        )
        self.assertTrue(Profile.objects.get(user=self.user).is_archive_extra)

    def test_lifetime_entitlement_is_preserved(self):
        Profile.objects.filter(user=self.user).update(is_premium=True, premium_expire=None)
        self.assertEqual(self.apply()["reason"], "lifetime")
        self.assertIsNone(Profile.objects.get(user=self.user).premium_expire)
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 1)

    def test_lower_tier_cannot_extend_higher_tier(self):
        expiry = self.now + datetime.timedelta(days=3)
        Profile.objects.filter(user=self.user).update(
            is_premium=True, is_archive=True, is_pro=True, premium_expire=expiry
        )
        self.apply()
        profile = Profile.objects.get(user=self.user)
        self.assertTrue(profile.is_pro)
        self.assertEqual(profile.premium_expire, expiry)

    def test_verified_expiration_is_not_reinferred_from_price_or_cadence(self):
        self.apply()
        payments = PaymentHistory.objects.filter(user=self.user)
        expiration, lifetime, count = Profile.premium_expire_from_payments(payments)
        self.assertEqual(expiration, self.expiration)
        self.assertFalse(lifetime)
        self.assertEqual(count, 1)

    def test_invalid_dates_raise_without_writes(self):
        with self.assertRaises(ValueError):
            self.apply(purchaseDate="not-a-date")
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 1)

    def test_original_id_client_replay_near_period_end_is_not_another_payment(self):
        self.apply()
        payment = PaymentHistory.objects.get(payment_identifier=self.payload["transactionId"])
        payment.payment_date = self.now - datetime.timedelta(days=340)
        payment.apple_expires_date = self.now + datetime.timedelta(days=25)
        payment.save()
        self.assertFalse(self.user.profile.activate_ios_premium(self.payload["originalTransactionId"]))
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 2)

    def test_history_dedup_keeps_verified_record_and_exact_expiration(self):
        self.apply()
        signed = PaymentHistory.objects.get(payment_identifier=self.payload["transactionId"])
        for identifier in (self.payload["transactionId"], "different-legacy-receipt"):
            PaymentHistory.objects.create(
                user=self.user,
                payment_date=self.purchase - datetime.timedelta(seconds=1),
                payment_amount=36,
                payment_provider="ios-subscription",
                payment_identifier=identifier,
            )
        self.real_setup_premium_history(self.user.profile)
        self.assertTrue(PaymentHistory.objects.filter(pk=signed.pk).exists())
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 2)
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, self.expiration)

    def test_prior_legacy_monthly_payment_cannot_infer_extra_year(self):
        self.original.payment_date = self.purchase - datetime.timedelta(days=30)
        self.original.payment_provider = "ios-pro-subscription"
        self.original.payment_amount = 29
        self.original.save()
        expiration = self.purchase + datetime.timedelta(days=30)
        self.apply(productId="newsblur_premium_pro", expiresDate=int(expiration.timestamp() * 1000))
        calculated, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )
        self.assertEqual(calculated, expiration)
        self.assertEqual(count, 1)

    def test_two_distinct_verified_same_day_transactions_survive_history_sync(self):
        self.apply()
        self.apply(transactionId="1000000000003")
        self.real_setup_premium_history(self.user.profile)
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, apple_expires_date__isnull=False).count(), 2
        )

    def test_stale_replay_preserves_verified_renewal_extension(self):
        extension = self.expiration + datetime.timedelta(days=14)
        self.apply(expiresDate=int(extension.timestamp() * 1000))
        self.apply()
        self.assertEqual(
            PaymentHistory.objects.get(payment_identifier=self.payload["transactionId"]).apple_expires_date,
            extension,
        )
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, extension)

    def test_retry_after_activation_failure_repairs_existing_payment(self):
        with patch.object(Profile, "activate_premium", side_effect=RuntimeError("activation failed")):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertTrue(
            PaymentHistory.objects.filter(payment_identifier=self.payload["transactionId"]).exists()
        )
        self.assertFalse(Profile.objects.get(user=self.user).is_premium)
        self.assertEqual(self.apply()["status"], "duplicate")
        self.assertTrue(Profile.objects.get(user=self.user).is_premium)
        self.assertEqual(PaymentHistory.objects.filter(user=self.user).count(), 2)

    def test_finalization_preserves_concurrent_paid_or_lifetime_extension(self):
        for expiration in (self.expiration + datetime.timedelta(days=30), None):
            with self.subTest(expiration=expiration):
                Profile.objects.filter(user=self.user).update(is_premium=False, premium_expire=self.now)

                def concurrent_renewal():
                    Profile.objects.filter(user=self.user).update(is_premium=True, premium_expire=expiration)

                with patch.object(Profile, "activate_premium", side_effect=concurrent_renewal):
                    self.apply()
                self.assertEqual(Profile.objects.get(user=self.user).premium_expire, expiration)

    def test_finalization_preserves_concurrent_tier_change(self):
        pro_expiration = self.now + datetime.timedelta(days=30)

        def concurrent_upgrade():
            Profile.objects.filter(user=self.user).update(
                is_premium=True, is_archive=True, is_pro=True, premium_expire=pro_expiration
            )

        with patch.object(Profile, "activate_premium", side_effect=concurrent_upgrade):
            self.apply()
        self.assertEqual(Profile.objects.get(user=self.user).premium_expire, pro_expiration)


class Test_AppleReceipts(TestCase):
    """apps/profile/views.py save_ios_receipt: a purchase the app posts, as a product id and a transaction id or as
    the transaction StoreKit signed, with Apple's signing made by apps/profile/fake_app_store.py."""

    def setUp(self):
        self.app_store = FakeAppStore()
        for target, kwargs in (
            ("apps.profile.apple_notifications.apple_verifier", dict(side_effect=self.app_store.verifier)),
            ("apps.profile.tasks.EmailNewPremium.delay", {}),
            ("apps.profile.tasks.EmailNewPremiumPro.delay", {}),
            ("apps.profile.tasks.EmailStaffPremiumUpgrade.delay", {}),
            ("apps.profile.models.SchedulePremiumSetup.apply_async", {}),
            ("apps.profile.models.UserSubscription.queue_new_feeds", {}),
            ("apps.profile.models.UserSubscription.schedule_fetch_archive_feeds_for_user", {}),
            ("apps.profile.models.Profile.setup_premium_history", {}),
        ):
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.user = User.objects.create_user(username="apple-receipts", password="password")
        Profile.objects.filter(user=self.user).update(
            is_premium=False, is_premium_trial=False, premium_expire=None
        )
        self.client.login(username="apple-receipts", password="password")

    def post(self, **data):
        return json.loads(self.client.post(reverse("save-ios-receipt"), data).content)

    def profile(self):
        return Profile.objects.get(user=self.user)

    def test_a_product_the_server_does_not_sell_starts_nothing(self):
        for product in ("missing", "newsblur_premium_team", "newsblur_premium_lifetime"):
            response = self.post(product_identifier=product, transaction_identifier="1000000000001")
            self.assertEqual(response["reason"], "unknown_product")
        self.assertFalse(self.profile().is_premium)
        self.assertFalse(PaymentHistory.objects.filter(user=self.user).exists())

        # A subscription to a Premium price no longer sold still renews.
        self.post(product_identifier="newsblur_premium_auto_renew_24", transaction_identifier="1000000000002")
        self.assertTrue(self.profile().is_premium)

    def test_a_signed_purchase_starts_or_upgrades_a_plan_and_an_ended_one_changes_nothing(self):
        premium = self.app_store.transaction(self.user, "newsblur_premium_auto_renew_36", "2000001", days=365)
        self.assertEqual(self.post(signed_transaction=self.app_store.sign(premium))["code"], 1)
        self.assertEqual((self.profile().is_premium, self.profile().is_pro), (True, False))

        pro = self.app_store.transaction(self.user, "newsblur_premium_pro", "2000002")
        self.post(signed_transaction=self.app_store.sign(pro))
        self.assertTrue(self.profile().is_pro)

        ended = self.app_store.transaction(
            self.user,
            "newsblur_premium_archive_extra",
            "2000003",
            purchased_at=datetime.datetime.now() - datetime.timedelta(days=40),
        )
        self.assertEqual(self.post(signed_transaction=self.app_store.sign(ended))["reason"], "ended")

    def test_a_signed_purchase_starts_nothing_unless_apple_signed_it_for_this_app_and_this_account(self):
        someone = User.objects.create_user(username="apple-someone", password="password")
        someone_client = Client()
        someone_client.force_login(someone)
        never_certified = ec.generate_private_key(ec.SECP256R1())
        refusals = []
        # App Review, TestFlight and sandbox testers buy in Apple's sandbox, whose purchases are checked the same way.
        for environment, transaction_id in (("Production", "2000001"), ("Sandbox", "2000002")):
            purchase = self.app_store.transaction(
                self.user, "newsblur_premium_pro", transaction_id, environment=environment
            )
            elsewhere = dict(purchase, bundleId="com.example.another")
            refusals += [
                self.post(signed_transaction=self.app_store.sign(purchase, never_certified))["reason"],
                self.post(signed_transaction=self.app_store.sign(elsewhere))["reason"],
                json.loads(
                    someone_client.post(
                        reverse("save-ios-receipt"), {"signed_transaction": self.app_store.sign(purchase)}
                    ).content
                )["reason"],
            ]

        self.assertEqual(refusals, ["not_verified", "not_verified", "other_account"] * 2)
        for user in (self.user, someone):
            self.assertFalse(Profile.objects.get(user=user).is_pro)
        self.assertFalse(PaymentHistory.objects.exists())

    def test_a_signed_sandbox_purchase_starts_its_plan_and_counts_as_no_revenue(self):
        """App Review and TestFlight buy in Apple's sandbox, without being charged."""
        # A real payment a year ago, the month PaymentHistory.report compares this one with.
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - relativedelta(years=1),
            payment_amount=36,
            payment_provider="stripe",
        )
        archive = self.app_store.transaction(
            self.user, "newsblur_premium_archive", "2000001", days=1, environment="Sandbox"
        )
        self.assertEqual(self.post(signed_transaction=self.app_store.sign(archive))["code"], 1)
        self.assertTrue(self.profile().is_archive)
        # Pro is above the Archive the account has now, so it starts as the app's purchases always have.
        pro = self.app_store.transaction(
            self.user, "newsblur_premium_pro", "2000002", days=1, environment="Sandbox"
        )
        self.post(signed_transaction=self.app_store.sign(pro))
        self.assertTrue(self.profile().is_pro)

        self.assertIn("Total: $36\n", PaymentHistory.report()["output"])
        self.assertFalse(self.profile().is_archive_extra)
        self.assertFalse(PaymentHistory.objects.filter(payment_identifier="2000003").exists())

    def paying_through_stripe(self, plan_flags, amount, paid_days_ago, period_days):
        """apps/profile/test_apple_subscriptions.py: the account pays for its plan through Stripe, last paid
        paid_days_ago for period_days. Returns when that period ends."""
        paid_at = datetime.datetime.now().replace(microsecond=0) - datetime.timedelta(days=paid_days_ago)
        PaymentHistory.objects.create(
            user=self.user, payment_date=paid_at, payment_amount=amount, payment_provider="stripe"
        )
        paid_through = paid_at + datetime.timedelta(days=period_days)
        Profile.objects.filter(user=self.user).update(
            is_premium=True, premium_expire=paid_through, **plan_flags
        )
        return paid_through

    def restore_three_days_before_it_ends(self, product, days):
        """apps/profile/test_apple_subscriptions.py: Restore Purchases posts a purchase of product for days, three days
        before Apple's expiry, with the history sync running. Returns the payment it recorded and Apple's dates.
        """
        bought = datetime.datetime.now().replace(microsecond=0) - datetime.timedelta(days=days - 3)
        restored = self.app_store.transaction(self.user, product, "3000001", purchased_at=bought, days=days)
        with patch.object(
            Profile, "setup_premium_history", Test_AppleSubscriptions.real_setup_premium_history
        ):
            self.post(signed_transaction=self.app_store.sign(restored))
        payment = PaymentHistory.objects.get(payment_identifier="3000001")
        return payment, bought, bought + datetime.timedelta(days=days)

    def test_a_restored_purchase_of_a_higher_plan_pays_only_until_apple_says_it_ends(self):
        paid_through = self.paying_through_stripe({}, 36, paid_days_ago=300, period_days=365)

        payment, bought, expires = self.restore_three_days_before_it_ends(
            "newsblur_premium_archive", days=365
        )

        self.assertTrue(self.profile().is_archive)
        # The Premium year paid through Stripe runs 65 more days. A year from now would be a year Apple never sold.
        self.assertEqual(self.profile().premium_expire, paid_through)
        self.assertEqual((payment.payment_date, payment.apple_expires_date), (bought, expires))

    def test_a_restored_purchase_of_a_lower_plan_pays_only_until_apple_says_it_ends(self):
        pro = dict(is_archive=True, is_pro=True)
        paid_through = self.paying_through_stripe(pro, 29, paid_days_ago=20, period_days=31)

        payment, bought, expires = self.restore_three_days_before_it_ends(
            "newsblur_premium_auto_renew_36", days=365
        )

        self.assertTrue(self.profile().is_pro)
        self.assertEqual(self.profile().premium_expire, paid_through)
        self.assertEqual((payment.payment_date, payment.apple_expires_date), (bought, expires))
