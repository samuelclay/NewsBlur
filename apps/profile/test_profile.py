import base64
import datetime
import hashlib
import hmac
import re
import time
from unittest.mock import MagicMock, call, patch
from urllib.parse import urlencode

import pytz
import stripe
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.test.client import Client
from django.urls import reverse
from kombu.exceptions import OperationalError

from apps.profile.models import PaymentHistory, Profile, StripeIds
from apps.profile.store_receipts import CONFIRMED, StoreCheck
from apps.social.models import MSocialProfile
from utils import json_functions as json


class Test_Profile(TestCase):
    def setUp(self):
        # MongoDB connection is handled by the test runner
        self.client = Client(HTTP_USER_AGENT="Mozilla/5.0")

    def tearDown(self):
        # Database cleanup is handled by the test runner
        pass

    def test_create_account(self):
        resp = self.client.get(reverse("load-feeds"))
        response = json.decode(resp.content)
        self.assertEquals(response["authenticated"], False)

        response = self.client.post(
            reverse("welcome-signup"),
            {
                "signup-username": "test",
                "signup-password": "password",
                "signup-email": "test@newsblur.com",
            },
        )
        self.assertEquals(response.status_code, 302)

        resp = self.client.get(reverse("load-feeds"))
        response = json.decode(resp.content)
        self.assertEquals(response["authenticated"], True)


class Test_TierProtection(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tiertest", password="password", email="tier@test.com")
        self.profile = self.user.profile

    @patch("apps.profile.tasks.EmailNewPremium.delay")
    def test_activate_premium_does_not_downgrade_archive(self, mock_email):
        self.profile.is_premium = True
        self.profile.is_archive = True
        self.profile.is_pro = False
        self.profile.save()

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertTrue(self.profile.is_premium)
        self.assertTrue(result)
        mock_email.assert_not_called()

    @patch("apps.profile.tasks.EmailNewPremium.delay")
    def test_activate_premium_does_not_downgrade_pro(self, mock_email):
        self.profile.is_premium = True
        self.profile.is_archive = True
        self.profile.is_pro = True
        self.profile.save()

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_pro)
        self.assertTrue(self.profile.is_archive)
        self.assertTrue(self.profile.is_premium)
        self.assertTrue(result)
        mock_email.assert_not_called()

    @patch("apps.profile.tasks.EmailNewPremium.delay")
    def test_activate_premium_works_for_free_user(self, mock_email):
        self.profile.is_premium = False
        self.profile.is_archive = False
        self.profile.is_pro = False
        self.profile.save()

        self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_premium)
        self.assertFalse(self.profile.is_archive)
        self.assertFalse(self.profile.is_pro)

    def test_plan_to_paypal_plan_id_pro_returns_paypal_id(self):
        plan_id = Profile.plan_to_paypal_plan_id("pro")
        self.assertTrue(
            plan_id.startswith("P-"), "Pro PayPal plan ID should start with 'P-', got: %s" % plan_id
        )


class Test_ArchiveRedisThrottling(TestCase):
    """Tests for premium archive upgrade Redis throttling (apps/profile/models.py activate_archive)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="archivetest", password="password", email="archive@test.com"
        )
        self.profile = self.user.profile

    @patch("apps.profile.models.SchedulePremiumSetup")
    @patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    def test_activate_archive_passes_allow_skip_resync_to_premium_setup(
        self, mock_queue_new, mock_schedule_archive, mock_schedule_premium
    ):
        """activate_archive should pass allow_skip_resync=True to SchedulePremiumSetup
        so that sync_redis is skipped for large feeds during the concurrent archive fetch."""
        self.profile.is_premium = False
        self.profile.is_archive = False
        self.profile.save()

        self.profile.activate_archive()

        mock_schedule_premium.apply_async.assert_called_once()
        kwargs = mock_schedule_premium.apply_async.call_args[1]["kwargs"]
        self.assertTrue(
            kwargs.get("allow_skip_resync"),
            "activate_archive must pass allow_skip_resync=True to SchedulePremiumSetup",
        )

    @patch("apps.profile.models.SchedulePremiumSetup")
    @patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    def test_activate_archive_schedules_archive_fetch(
        self, mock_queue_new, mock_schedule_archive, mock_schedule_premium
    ):
        """activate_archive should trigger the archive feed fetch."""
        self.profile.is_premium = False
        self.profile.is_archive = False
        self.profile.save()

        self.profile.activate_archive()

        mock_schedule_archive.assert_called_once_with(self.user.pk)

    @patch("apps.profile.models.SchedulePremiumSetup")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    @patch("apps.profile.tasks.EmailNewPremium.delay")
    def test_activate_premium_does_not_pass_allow_skip_resync(
        self, mock_email, mock_queue_new, mock_schedule_premium
    ):
        """activate_premium (non-archive) should NOT pass allow_skip_resync, because
        there is no concurrent archive fetch to conflict with."""
        self.profile.is_premium = False
        self.profile.is_archive = False
        self.profile.save()

        self.profile.activate_premium()

        mock_schedule_premium.apply_async.assert_called_once()
        kwargs = mock_schedule_premium.apply_async.call_args[1]["kwargs"]
        self.assertNotIn(
            "allow_skip_resync",
            kwargs,
            "activate_premium should not pass allow_skip_resync",
        )


class Test_UpgradePaths(TestCase):
    """Tier upgrade paths invoked from Stripe/PayPal/in-app webhooks.

    Sean Welsh hit the trial→premium regression in May 2026: the dedupe added
    in 4181413df short-circuited activate_premium for any user with
    is_premium=True, but trial users have is_premium=True too, so the trial
    flag never cleared and the new-premium email never fired.

    These tests cover every starting tier × every paid target so a future
    dedupe change can't silently regress trial conversions again.
    """

    def setUp(self):
        self.user = User.objects.create_user(
            username="upgradepaths", password="password", email="upgrade@test.com"
        )
        self.profile = self.user.profile

    def _start_patches(self):
        """Returns the started mocks as a dict keyed by the attribute name we care about."""
        email_premium = patch("apps.profile.tasks.EmailNewPremium.delay").start()
        email_pro = patch("apps.profile.tasks.EmailNewPremiumPro.delay").start()
        email_staff = patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay").start()
        schedule_setup = patch("apps.profile.models.SchedulePremiumSetup").start()
        queue_feeds = patch("apps.reader.models.UserSubscription.queue_new_feeds").start()
        archive_fetch = patch(
            "apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user"
        ).start()
        setup_history = patch.object(Profile, "setup_premium_history").start()
        self.addCleanup(patch.stopall)
        return {
            "email_premium": email_premium,
            "email_pro": email_pro,
            "email_staff": email_staff,
            "schedule_setup": schedule_setup,
            "queue_feeds": queue_feeds,
            "archive_fetch": archive_fetch,
            "setup_history": setup_history,
        }

    def _set_state(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self.profile, k, v)
        self.profile.save()

    # --- free → paid ------------------------------------------------------

    def test_free_to_premium(self):
        m = self._start_patches()
        self._set_state(is_premium=False, is_premium_trial=None)

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_premium)
        self.assertFalse(self.profile.is_archive)
        self.assertFalse(self.profile.is_pro)
        m["email_premium"].assert_called_once_with(user_id=self.user.pk)
        # Staff only get archive/pro upgrade emails, not plain premium.
        m["email_staff"].assert_not_called()
        # Free→premium relies on the downstream charge.succeeded webhook to
        # sync history. Calling setup_premium_history here would double the
        # Stripe API calls per signup.
        m["setup_history"].assert_not_called()

    def test_free_to_archive(self):
        m = self._start_patches()
        self._set_state(is_premium=False, is_archive=False, is_premium_trial=None)

        result = self.profile.activate_archive()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_premium)
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_pro)
        m["email_staff"].assert_called_once()
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "free")

    def test_free_to_pro(self):
        m = self._start_patches()
        self._set_state(is_premium=False, is_archive=False, is_pro=False, is_premium_trial=None)

        result = self.profile.activate_pro()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_premium)
        self.assertTrue(self.profile.is_archive)
        self.assertTrue(self.profile.is_pro)
        m["email_pro"].assert_called_once_with(user_id=self.user.pk)
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "free")

    # --- trial → paid (the regression Sean hit) ---------------------------

    def test_trial_to_premium_clears_trial_flag(self):
        """The bug: trial users have is_premium=True, the old dedupe skipped them.

        After the fix, activate_premium must clear is_premium_trial, send the
        new-premium email, report 'trial' as the previous tier, and sync
        history so premium_expire flips off the trial date immediately.
        """
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=True)

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_premium)
        self.assertFalse(self.profile.is_premium_trial, "trial flag must clear on paid upgrade")
        m["email_premium"].assert_called_once_with(user_id=self.user.pk)
        # Staff only get archive/pro upgrade emails, not plain premium.
        m["email_staff"].assert_not_called()
        m["setup_history"].assert_called_once()

    def test_trial_to_archive_clears_trial_flag(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=True, is_archive=False)

        result = self.profile.activate_archive()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_premium_trial)
        m["email_staff"].assert_called_once()
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "trial")

    def test_trial_to_pro_clears_trial_flag(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=True, is_pro=False)

        result = self.profile.activate_pro()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_pro)
        self.assertFalse(self.profile.is_premium_trial)
        m["email_pro"].assert_called_once_with(user_id=self.user.pk)
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "trial")

    # --- paid → higher paid tier -----------------------------------------

    def test_premium_to_archive(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=False, is_archive=False)

        result = self.profile.activate_archive()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_archive)
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "premium")

    def test_premium_to_pro(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=False, is_archive=False, is_pro=False)

        result = self.profile.activate_pro()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_pro)
        m["email_pro"].assert_called_once()
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "premium")

    def test_archive_to_pro(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=False, is_archive=True, is_pro=False)

        result = self.profile.activate_pro()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_pro)
        self.assertEqual(m["email_staff"].call_args.kwargs["previous_tier"], "archive")

    # --- idempotency: duplicate webhooks ---------------------------------

    def test_activate_premium_idempotent_for_paid_premium(self):
        """Stripe sometimes fires the same subscription event twice. The second
        activate_premium call must be a no-op: no email, no flag flips."""
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=False)

        result = self.profile.activate_premium()

        self.assertTrue(result)
        m["email_premium"].assert_not_called()
        m["email_staff"].assert_not_called()

    def test_activate_archive_idempotent_for_paid_archive(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_premium_trial=False)

        result = self.profile.activate_archive()

        self.assertTrue(result)
        m["email_staff"].assert_not_called()

    def test_activate_pro_idempotent_for_paid_pro(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_pro=True, is_premium_trial=False)

        result = self.profile.activate_pro()

        self.assertTrue(result)
        m["email_pro"].assert_not_called()
        m["email_staff"].assert_not_called()

    # --- Archive <-> Archive Extra ----------------------------------------

    def test_free_to_archive_extra_sets_up_the_archive(self):
        m = self._start_patches()
        self._set_state(is_premium=False, is_archive=False, is_premium_trial=None)

        self.profile.activate_archive_extra()

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertTrue(self.profile.is_archive_extra)
        m["archive_fetch"].assert_called_once()
        self.assertEqual(m["email_staff"].call_args.kwargs["tier"], "archive_extra")

    def test_archive_and_archive_extra_switch_without_redoing_the_archive(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_archive_extra=False, is_premium_trial=False)

        self.profile.activate_archive_extra()
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

        # A plain Archive activation (an Archive gift, a late notification) keeps the Extra hours someone paid for.
        self.profile.activate_archive()
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

        self.profile.activate_archive(downgrade_extra=True)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_archive_extra)
        m["archive_fetch"].assert_not_called()
        m["schedule_setup"].apply_async.assert_not_called()

    def test_pro_and_deactivation_clear_archive_extra(self):
        self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_archive_extra=True, is_premium_trial=False)

        self.profile.activate_pro()
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_pro)
        self.assertFalse(self.profile.is_archive_extra)

        self.profile.activate_archive_extra()
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_archive_extra, "a late Archive Extra event must not touch Pro")

        self._set_state(is_pro=False, is_archive_extra=True)
        self.profile.deactivate_premium()
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.is_archive_extra)

    # --- downgrade prevention --------------------------------------------

    def test_activate_premium_does_not_clear_archive(self):
        """A late-arriving customer.subscription.created event for the original
        premium plan must not strip archive/pro from a user who already
        upgraded past premium."""
        m = self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_premium_trial=False)

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_archive, "archive must survive late premium webhook")

    def test_activate_premium_does_not_clear_pro(self):
        m = self._start_patches()
        self._set_state(is_premium=True, is_archive=True, is_pro=True, is_premium_trial=False)

        result = self.profile.activate_premium()

        self.profile.refresh_from_db()
        self.assertTrue(result)
        self.assertTrue(self.profile.is_pro, "pro must survive late premium webhook")

    # --- concurrent webhook race ------------------------------------------

    def test_concurrent_trial_to_premium_only_emails_once(self):
        """Two Stripe webhooks fire activate_premium in parallel for the same
        trial→paid conversion. Only one should send the new-premium email and
        clear the flag; the second must dedupe."""
        m = self._start_patches()
        self._set_state(is_premium=True, is_premium_trial=True)

        # First call wins the atomic update and clears the trial flag.
        self.profile.activate_premium()

        # Second call: same in-memory profile still has stale is_premium_trial=True,
        # but the DB row was updated to is_premium_trial=False by the first call.
        # The select_for_update inside the atomic block must observe the fresh
        # row and short-circuit.
        second_profile = Profile.objects.get(pk=self.profile.pk)
        # Simulate webhook racing: caller still thinks user is on trial
        second_profile.is_premium_trial = True
        second_profile.activate_premium()

        self.assertEqual(m["email_premium"].call_count, 1, "new-premium email must send exactly once")
        m["email_staff"].assert_not_called()


class Test_ArchiveExtraReferralCredit(TestCase):
    def test_archive_extra_referrer_is_credited_against_159(self):
        """A $99 referral is 99/159 of an Archive Extra year, so the referrer gets 7 months, not the 12 the
        $99 Archive price would give."""
        from apps.profile.models import MReferral

        referrer = User.objects.create_user(
            username="extrareferrer", password="password", email="xr@test.com"
        )
        Profile.objects.filter(user=referrer).update(is_premium=True, is_archive=True, is_archive_extra=True)
        referred = User.objects.create_user(
            username="extrareferred", password="password", email="xd@test.com"
        )
        MReferral.objects(referred_user_id=referred.pk).delete()
        MReferral(referrer_user_id=referrer.pk, referred_user_id=referred.pk, status="pending").save()

        with patch.object(Profile, "extend_premium_by_days") as extend, patch(
            "apps.profile.tasks.EmailReferralCredit.delay"
        ):
            MReferral.award_credit(referred.pk, 99, "archive")

        extend.assert_called_once_with(210, tier="archive_extra")


class Test_ConcurrentArchiveActivation(TestCase):
    """Four PayPal webhooks for one archive upgrade each ran setup_premium_history and
    activate_archive at once on 2026-10-10, and every one of them scheduled the archive
    backfill for all 3,910 of the user's feeds. A handler still holding the profile it
    loaded before the upgrade saved the whole row back, which turned is_archive off again
    so the next handler's guard let it through (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="archiverace", password="password", email="archiverace@test.com"
        )
        self.profile = self.user.profile
        self.profile.is_premium = True
        self.profile.is_premium_trial = False
        self.profile.is_archive = False
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=10)
        self.profile.save()

        patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay").start()
        patch("apps.profile.models.SchedulePremiumSetup").start()
        patch("apps.reader.models.UserSubscription.queue_new_feeds").start()
        self.archive_fetch = patch(
            "apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user"
        ).start()
        self.addCleanup(patch.stopall)

    def test_a_stale_premium_history_save_does_not_reopen_the_archive_upgrade(self):
        # A second webhook loaded the profile before the upgrade landed.
        stale_profile = Profile.objects.get(pk=self.profile.pk)

        self.profile.activate_archive()
        self.assertTrue(Profile.objects.get(pk=self.profile.pk).is_archive)

        # The upgrade payment moves premium_expire forward, so the stale handler's history
        # sync has something to save.
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now(),
            payment_amount=99,
            payment_provider="paypal",
        )
        stale_profile.setup_premium_history()

        self.assertTrue(
            Profile.objects.get(pk=self.profile.pk).is_archive,
            "a history sync on a stale profile must not turn archive back off",
        )

        Profile.objects.get(pk=self.profile.pk).activate_archive()
        self.assertEqual(self.archive_fetch.call_count, 1, "the archive backfill must be scheduled once")


class Test_StaleProfileSaves(TestCase):
    """A request that loaded a profile before another request changed it doesn't write the old values back."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="stalesave", password="password", email="stale@test.com"
        )
        self.now = datetime.datetime.now()

    def test_a_partly_loaded_profile_saves_in_one_query_and_keeps_the_plan(self):
        profile = Profile.objects.only("is_pro", "last_seen_on", "secret_token").get(user=self.user)
        Profile.objects.filter(user=self.user).update(is_pro=True, is_archive=True, is_premium_trial=False)
        profile.last_seen_on = self.now.replace(microsecond=0)

        with self.assertNumQueries(1):
            profile.save()

        saved = Profile.objects.get(user=self.user)
        self.assertEqual((saved.last_seen_on, saved.is_pro), (self.now.replace(microsecond=0), True))

    def test_a_payment_synced_while_a_reader_tab_polls_keeps_its_new_date(self):
        yesterday = self.now - datetime.timedelta(days=1)
        Profile.objects.filter(user=self.user).update(
            is_premium_trial=False,
            premium_expire=self.now + datetime.timedelta(days=5),
            last_seen_on=yesterday,
        )
        PaymentHistory.objects.create(
            user=self.user, payment_date=self.now, payment_amount=36, payment_provider="paypal"
        )
        client = Client(HTTP_USER_AGENT="Mozilla/5.0")
        client.force_login(self.user)

        # The payment webhook syncs the history while LastSeenMiddleware (apps/profile/middleware.py), holding the
        # profile it loaded, queues CleanupUser for a visitor back after an hour.
        with patch(
            "apps.profile.tasks.CleanupUser.delay",
            side_effect=lambda **kwargs: Profile.objects.get(user=self.user).setup_premium_history(),
        ):
            client.get("/reader/refresh_feeds")

        saved = Profile.objects.get(user=self.user)
        self.assertGreater(saved.premium_expire, self.now + datetime.timedelta(days=300))
        self.assertGreater(saved.last_seen_on, yesterday)


class Test_SetupPremiumHistoryStripe(TestCase):
    """Tests for Stripe subscription handling in setup_premium_history (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="stripehisttest", password="password", email="stripehisttest@test.com"
        )
        self.profile = self.user.profile
        self.profile.stripe_id = "cus_test123"
        self.profile.save()

    def _make_plan(self, active=True, plan_id="price_premium"):
        plan = MagicMock()
        plan.active = active
        plan.id = plan_id
        return plan

    def _make_subscription(self, plan=None, cancel_at=None, items_data=None):
        sub = MagicMock()
        sub.plan = plan
        sub.cancel_at = cancel_at
        if items_data is not None:
            sub.get.return_value = MagicMock(data=items_data)
        else:
            sub.get.return_value = None
        return sub

    def _charge(self, charge_id, amount, invoice_purpose=None, days_ago=0):
        created = datetime.datetime.now() - datetime.timedelta(days=days_ago)
        invoice = {
            "id": "in_" + charge_id,
            "metadata": {"purpose": invoice_purpose} if invoice_purpose else {},
        }
        return stripe.Charge.construct_from(
            {
                "id": charge_id,
                "object": "charge",
                "amount": amount,
                "created": int(created.timestamp()),
                "status": "succeeded",
                "refunded": False,
                "invoice": invoice,
            },
            "sk_test",
        )

    @patch("stripe.Subscription.list")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    @patch.object(Profile, "retrieve_stripe_ids")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_an_ai_credits_charge_is_not_a_premium_payment(
        self, mock_paypal_ids, mock_stripe_ids, mock_customer, mock_charges, mock_subs
    ):
        """Usage billing charges AI credits on the same Stripe customer (apps/analyzer/ai_credits.py).
        A $1.50 charge must not give a free reader premium time."""
        from apps.profile.models import StripeIds

        Profile.objects.filter(pk=self.profile.pk).update(is_premium=False, premium_expire=None)
        StripeIds.objects.create(user=self.user, stripe_id="cus_test123")
        mock_customer.return_value = MagicMock(id="cus_test123")
        mock_subs.return_value = MagicMock(data=[])
        mock_charges.return_value = MagicMock(data=[self._charge("ch_credits", 150, "ai_credits")])

        self.profile.setup_premium_history()

        self.assertFalse(PaymentHistory.objects.filter(user=self.user).exists())
        self.assertFalse(Profile.objects.get(pk=self.profile.pk).is_premium)

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_refunding_the_latest_payment_skips_ai_credit_charges(
        self, mock_customer, mock_charges, mock_refund
    ):
        mock_customer.return_value = MagicMock(id="cus_test123")
        # A reader whose filters keep reaching the $10 charge: more AI credit charges than a
        # small page of recent charges holds, all after the plan's payment.
        charges = [self._charge("ch_credits_%s" % n, 1000, "ai_credits", days_ago=n) for n in range(12)]
        charges.append(self._charge("ch_premium", 3600, days_ago=40))

        def list_charges(limit=10, starting_after=None, **kwargs):
            # Pages of 5 whatever's asked for, so the plan's payment is only on the third page.
            limit = min(limit, 5)
            start = [charge.id for charge in charges].index(starting_after) + 1 if starting_after else 0
            return MagicMock(data=charges[start : start + limit], has_more=start + limit < len(charges))

        mock_charges.side_effect = list_charges

        self.profile.refund_latest_stripe_payment()

        self.assertEqual(mock_refund.call_args.kwargs["charge"], "ch_premium")
        self.assertEqual(mock_charges.call_count, 3)

    @patch("stripe.Subscription.list")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    @patch.object(Profile, "retrieve_stripe_ids")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_stripe_subscription_with_none_plan_no_crash(
        self, mock_paypal_ids, mock_stripe_ids, mock_customer, mock_charges, mock_subs
    ):
        """Stripe subscriptions with plan=None should not raise AttributeError."""
        mock_customer.return_value = MagicMock(id="cus_test123")
        mock_charges.return_value = MagicMock(data=[])

        # Subscription with plan=None and no items fallback - the original crash
        sub = self._make_subscription(plan=None, items_data=None)
        mock_subs.return_value = MagicMock(data=[sub])

        from apps.profile.models import StripeIds

        StripeIds.objects.create(user=self.user, stripe_id="cus_test123")

        # Should not raise AttributeError: 'NoneType' object has no attribute 'active'
        self.profile.setup_premium_history()

    @patch("stripe.Subscription.list")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    @patch.object(Profile, "retrieve_stripe_ids")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_stripe_subscription_with_none_plan_uses_items_fallback(
        self, mock_paypal_ids, mock_stripe_ids, mock_customer, mock_charges, mock_subs
    ):
        """Stripe subscriptions with plan=None should fall back to items.data[0].plan."""
        mock_customer.return_value = MagicMock(id="cus_test123")
        mock_charges.return_value = MagicMock(data=[])

        item_plan = self._make_plan(active=True, plan_id="price_premium_from_items")
        sub = self._make_subscription(plan=None, cancel_at=None, items_data=[MagicMock(plan=item_plan)])
        mock_subs.return_value = MagicMock(data=[sub])

        from apps.profile.models import StripeIds

        StripeIds.objects.create(user=self.user, stripe_id="cus_test123")

        self.profile.setup_premium_history()

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.active_provider, "stripe")
        self.assertTrue(self.profile.premium_renewal)


class Test_SetupPremiumHistoryPaypal(TestCase):
    """Tests for PayPal subscription handling in setup_premium_history (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="paypalhisttest", password="password", email="paypalhisttest@test.com"
        )
        self.profile = self.user.profile
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.save()
        self.user.paypal_ids.create(paypal_sub_id="I-SUB123")

    def _paypal_api(self, transaction_time):
        api = MagicMock()

        def get(path):
            if path == "/v1/billing/subscriptions/I-SUB123?fields=plan":
                return {
                    "status": "ACTIVE",
                    "plan_id": Profile.plan_to_paypal_plan_id("premium"),
                }
            if path.startswith("/v1/billing/subscriptions/I-SUB123/transactions"):
                return {
                    "transactions": [
                        {
                            "time": transaction_time,
                            "status": "COMPLETED",
                            "amount_with_breakdown": {
                                "gross_amount": {
                                    "value": "36.00",
                                },
                            },
                        }
                    ]
                }
            raise AssertionError("Unexpected PayPal API path: %s" % path)

        api.get.side_effect = get
        return api

    @patch("apps.profile.tasks.EmailNewPremium.delay")
    @patch("apps.profile.models.SchedulePremiumSetup")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    @patch.object(Profile, "paypal_api")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_paypal_payment_converts_trial_to_paid(
        self, mock_paypal_ids, mock_paypal_api, mock_queue_new, mock_schedule_setup, mock_email
    ):
        transaction_time = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S.000Z")
        mock_paypal_api.return_value = self._paypal_api(transaction_time)

        self.profile.is_premium = True
        self.profile.is_premium_trial = True
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=30)
        self.profile.save()

        self.profile.setup_premium_history()

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_premium)
        self.assertFalse(self.profile.is_premium_trial)
        self.assertTrue(self.profile.premium_renewal)
        self.assertEqual(self.profile.active_provider, "paypal")
        mock_email.assert_called_once_with(user_id=self.user.pk)


class Test_StripeIdSync(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="stripeidsync",
            password="password",
            email="stripeidsync@test.com",
        )
        self.profile = self.user.profile
        self.profile.stripe_id = "cus_test123"
        self.profile.save()

    @patch("stripe.Customer.list")
    @patch("stripe.Customer.retrieve")
    def test_retrieve_stripe_ids_ignores_deleted_user(self, mock_customer_retrieve, mock_customer_list):
        mock_customer_retrieve.return_value = MagicMock(email="stripeidsync@test.com")
        mock_customer_list.side_effect = [
            [MagicMock(stripe_id="cus_test123")],
            [MagicMock(stripe_id="cus_test456")],
        ]

        # Keep the related user cached on the Profile instance so the stale-object
        # race matches the webhook path in apps/profile/models.py.
        self.assertEqual(self.profile.user.pk, self.user.pk)
        deleted_user_id = self.user.pk
        User.objects.filter(pk=deleted_user_id).delete()

        self.profile.retrieve_stripe_ids()

        self.assertFalse(StripeIds.objects.filter(user_id=deleted_user_id).exists())


class Test_AndroidSubscriptionActivation(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="androidsubtest",
            password="password",
            email="androidsub@test.com",
        )
        self.profile = self.user.profile
        # No store to ask, as on a machine without the store keys (apps/profile/store_receipts.py)
        for target in (
            "apps.profile.models.Profile._google_play_service",
            "apps.profile.apple_notifications._restore_client",
        ):
            patcher = patch(target, side_effect=ValueError("not configured"))
            patcher.start()
            self.addCleanup(patcher.stop)

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_archive")
    def test_activate_android_archive_uses_product_id(self, mock_activate_archive, mock_setup):
        result = self.profile.activate_android_premium(
            order_id="GPA.1000-0000-0000-00001",
            product_id="nb.premium.archive.99",
        )

        self.assertTrue(result)
        mock_setup.assert_called_once()
        mock_activate_archive.assert_called_once()
        self.assertTrue(
            PaymentHistory.objects.filter(
                user=self.user,
                payment_identifier="GPA.1000-0000-0000-00001",
                payment_provider="android-archive",
            ).exists()
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_pro")
    def test_activate_android_pro_uses_product_id(self, mock_activate_pro, mock_setup):
        result = self.profile.activate_android_premium(
            order_id="GPA.1000-0000-0000-00002",
            product_id="nb.premium.pro.299",
        )

        self.assertTrue(result)
        mock_setup.assert_called_once()
        mock_activate_pro.assert_called_once()
        self.assertTrue(
            PaymentHistory.objects.filter(
                user=self.user,
                payment_identifier="GPA.1000-0000-0000-00002",
                payment_provider="android-pro",
            ).exists()
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_archive")
    def test_activate_android_archive_extra_is_not_mistaken_for_archive(
        self, mock_activate_archive, mock_setup
    ):
        # nb.premium.archive.extra.159 contains "premium.archive", so a check for Archive first would sell
        # Archive Extra as plain Archive.
        result = self.profile.activate_android_premium(
            order_id="GPA.1000-0000-0000-00004", product_id="nb.premium.archive.extra.159"
        )

        self.assertTrue(result)
        mock_activate_archive.assert_called_once_with(never_expire=False, extra=True)
        self.assertTrue(
            PaymentHistory.objects.filter(
                user=self.user,
                payment_identifier="GPA.1000-0000-0000-00004",
                payment_provider="android-archive-extra",
                payment_amount=159,
            ).exists()
        )

    def _play_notice(self, notification_type, product_id, purchase_token, latest_order_id, status=200):
        """A subscription notification as Google's Pub/Sub pushes it, for a purchase token whose latest order at
        Google is latest_order_id."""
        notification = {
            "version": "1.0",
            "packageName": "com.newsblur",
            "subscriptionNotification": {
                "notificationType": notification_type,
                "purchaseToken": purchase_token,
                "subscriptionId": product_id,
            },
        }
        body = {"message": {"data": base64.b64encode(json.encode(notification).encode()).decode()}}
        subscription_info = {
            "latestOrderId": latest_order_id,
            "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
            "lineItems": [{"productId": product_id}],
        }
        client = Client(raise_request_exception=False)
        with patch("apps.profile.views.get_google_play_subscription", return_value=subscription_info):
            response = client.post(
                reverse("google-play-rtdn"), data=json.encode(body), content_type="application/json"
            )
        self.assertEqual(response.status_code, status)

    @patch("apps.profile.views.EmailStaffNotification")
    @patch.object(Profile, "setup_premium_history")
    def test_a_renewal_finds_an_archive_subscriber_whose_token_was_never_stored(self, mock_setup, mock_staff):
        """The app sent the purchase without its token. A year on, Google's renewal carries a token no account has
        and an order numbered after the purchase. The renewal is recorded, and the token is the account's from then
        on."""
        self.client.login(username="androidsubtest", password="password")
        self.client.post(
            reverse("save-android-receipt"),
            {"order_id": "GPA.2000-0000-0000-00001", "product_id": "nb.premium.archive.99"},
        )
        self.client.logout()
        self.assertFalse(self.user.google_play_ids.exists())
        a_year = datetime.timedelta(days=365)
        payments = PaymentHistory.objects.filter(user=self.user, payment_provider="android-archive")
        payments.update(payment_date=datetime.datetime.now() - a_year)

        self._play_notice(2, "nb.premium.archive.99", "renewal-token", "GPA.2000-0000-0000-00001..0")

        self.assertEqual(
            sorted(
                PaymentHistory.objects.filter(user=self.user, payment_provider="android-archive").values_list(
                    "payment_identifier", flat=True
                )
            ),
            ["GPA.2000-0000-0000-00001", "GPA.2000-0000-0000-00001..0"],
        )
        self.assertEqual(
            list(self.user.google_play_ids.values_list("purchase_token", flat=True)), ["renewal-token"]
        )

        # Another year on, the next renewal is numbered after the first. An account whose purchase was recorded
        # without its order is found through the renewal it does have, even without the token.
        self.user.google_play_ids.all().delete()
        for payment in payments.all():
            PaymentHistory.objects.filter(pk=payment.pk).update(payment_date=payment.payment_date - a_year)
        payments.filter(payment_identifier="GPA.2000-0000-0000-00001").update(payment_identifier=None)
        self._play_notice(2, "nb.premium.archive.99", "renewal-token", "GPA.2000-0000-0000-00001..1")
        self.assertEqual(
            sorted(payments.all().values_list("payment_identifier", flat=True), key=str),
            ["GPA.2000-0000-0000-00001..0", "GPA.2000-0000-0000-00001..1", None],
        )
        mock_staff.delay.assert_not_called()

    def _forget_unmatched_orders(self, *order_ids):
        for order_id in order_ids:
            cache.delete("google_play_order_unmatched:%s" % order_id)
            self.addCleanup(cache.delete, "google_play_order_unmatched:%s" % order_id)

    @patch("apps.profile.views.EmailStaffNotification")
    def test_staff_hear_once_of_a_play_payment_no_account_has_on_record(self, mock_staff):
        self._forget_unmatched_orders("GPA.2000-0000-0000-00009..0", "GPA.2000-0000-0000-00010..0")
        for _ in range(2):
            self._play_notice(2, "nb.premium.36", "stray-token", "GPA.2000-0000-0000-00009..0")
        # A cancellation and a restart take no payment, so they tell nobody.
        for notification_type in (3, 7):
            self._play_notice(
                notification_type, "nb.premium.36", "other-stray-token", "GPA.2000-0000-0000-00010..0"
            )

        self.assertEqual(mock_staff.delay.call_count, 1)
        self.assertIn("GPA.2000-0000-0000-00009..0", mock_staff.delay.call_args.kwargs["body"])
        self.assertFalse(PaymentHistory.objects.filter(payment_identifier__startswith="GPA.2000").exists())

    @patch("apps.profile.views.EmailStaffNotification")
    @patch.object(Profile, "setup_premium_history")
    def test_a_renewal_of_a_purchase_two_accounts_filed_goes_to_staff_and_neither_account(
        self, mock_setup, mock_staff
    ):
        """One purchase, sent from two accounts. Its renewal names neither, so no token is stored, no payment is
        recorded, and staff get both accounts to choose between."""
        self._forget_unmatched_orders("GPA.2000-0000-0000-00020..0")
        other = User.objects.create_user(username="androidsubtwin", password="password")
        for user in (self.user, other):
            self.client.login(username=user.username, password="password")
            self.client.post(
                reverse("save-android-receipt"),
                {"order_id": "GPA.2000-0000-0000-00020", "product_id": "nb.premium.36"},
            )
            self.client.logout()
        payments = PaymentHistory.objects.filter(payment_identifier__startswith="GPA.2000-0000-0000-00020")
        payments.update(payment_date=datetime.datetime.now() - datetime.timedelta(days=365))

        self._play_notice(2, "nb.premium.36", "shared-token", "GPA.2000-0000-0000-00020..0")

        self.assertEqual(payments.all().count(), 2)
        self.assertFalse(self.user.google_play_ids.exists() or other.google_play_ids.exists())
        body = mock_staff.delay.call_args.kwargs["body"]
        self.assertIn(str(self.user.pk), body)
        self.assertIn(str(other.pk), body)

    def test_a_notice_staff_could_not_be_told_of_is_asked_for_again(self):
        self._forget_unmatched_orders("GPA.2000-0000-0000-00030..0")
        with patch("apps.profile.views.EmailStaffNotification") as mock_staff:
            mock_staff.delay.side_effect = OperationalError("broker is away")
            self._play_notice(2, "nb.premium.36", "stray-token", "GPA.2000-0000-0000-00030..0", status=500)
        with patch("apps.profile.views.EmailStaffNotification") as mock_staff:
            self._play_notice(2, "nb.premium.36", "stray-token", "GPA.2000-0000-0000-00030..0")
            self.assertEqual(mock_staff.delay.call_count, 1)

    def _make_archive_extra(self):
        Profile.objects.filter(pk=self.profile.pk).update(
            is_premium=True, is_archive=True, is_archive_extra=True
        )

    def _play_notification(self, product_id, subscription_info):
        from apps.profile.views import handle_google_play_notification

        # google_play_rtdn looks the user up fresh from the purchase token.
        with patch("apps.profile.views.get_google_play_subscription", return_value=subscription_info):
            handle_google_play_notification(User.objects.get(pk=self.user.pk), 4, "play-token", product_id)
        self.profile.refresh_from_db()

    @patch.object(Profile, "setup_premium_history")
    def test_a_play_crossgrade_from_archive_extra_to_archive_removes_extra(self, mock_setup):
        """The app posts its receipt first, so the notification's order is already recorded by then."""
        self._make_archive_extra()
        self.client.login(username="androidsubtest", password="password")
        self.client.post(
            reverse("save-android-receipt"),
            {"order_id": "GPA.1000-0000-0000-00005", "product_id": "nb.premium.archive.99"},
        )
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra, "an unverified receipt keeps Extra")

        self._play_notification(
            "nb.premium.archive.99",
            {
                "latestOrderId": "GPA.1000-0000-0000-00005",
                "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
                "lineItems": [{"productId": "nb.premium.archive.99"}],
            },
        )
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_archive_extra)

    @patch.object(Profile, "setup_premium_history")
    def test_a_late_play_archive_notification_keeps_extra_unless_google_confirms_it(self, mock_setup):
        self._make_archive_extra()
        replaced = {
            "latestOrderId": "GPA.1000-0000-0000-00006",
            "subscriptionState": "SUBSCRIPTION_STATE_EXPIRED",
            "lineItems": [{"productId": "nb.premium.archive.99"}],
        }
        self._play_notification("nb.premium.archive.99", replaced)
        self.assertTrue(self.profile.is_archive_extra, "the old Archive token is no longer live")

        self._play_notification("nb.premium.archive.99", None)
        self.assertTrue(self.profile.is_archive_extra, "Google's lookup failed")

    @patch.object(Profile, "setup_premium_history")
    def test_a_play_archive_renewal_keeps_extra_that_stripe_bills_for(self, mock_setup):
        """An old Play Archive subscription can keep renewing after the account upgraded on the web, and Google
        can deliver the same renewal again."""
        self._make_archive_extra()
        Profile.objects.filter(pk=self.profile.pk).update(active_provider="stripe")
        live_archive = {
            "latestOrderId": "GPA.1000-0000-0000-00007",
            "subscriptionState": "SUBSCRIPTION_STATE_ACTIVE",
            "lineItems": [{"productId": "nb.premium.archive.99"}],
        }
        for _ in range(2):
            self._play_notification("nb.premium.archive.99", live_archive)
            self.assertTrue(self.profile.is_archive_extra)

    @patch.object(Profile, "setup_premium_history")
    def test_an_unsigned_ios_archive_receipt_keeps_extra(self, mock_setup):
        """Restore Purchases resends an old Archive purchase under a new transaction id."""
        self._make_archive_extra()
        self.client.login(username="androidsubtest", password="password")

        self.client.post(
            reverse("save-ios-receipt"),
            {"product_identifier": "newsblur_premium_archive", "transaction_identifier": "230000000000009"},
        )

        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertTrue(self.profile.is_archive_extra)

    def test_save_android_receipt_passes_product_id(self):
        self.client.login(username="androidsubtest", password="password")

        google_check = StoreCheck(CONFIRMED, product_id="nb.premium.pro.299", purchase_token="play-token")
        with patch.object(Profile, "activate_android_premium", return_value=True) as mock_activate, patch(
            "apps.profile.store_receipts.check_google_purchase", return_value=google_check
        ):
            response = self.client.post(
                reverse("save-android-receipt"),
                {
                    "order_id": "GPA.1000-0000-0000-00003",
                    "product_id": "nb.premium.pro.299",
                },
            )

        self.assertEqual(response.status_code, 200)
        mock_activate.assert_called_once_with("GPA.1000-0000-0000-00003", product_id="nb.premium.pro.299")


class Test_ProratedProviderSwitchRefund(TestCase):
    """When an App Store / Google Play subscriber upgrades or switches to a
    Stripe subscription, the unused days of their store payment should be
    refunded against the new Stripe charge.
    """

    def setUp(self):
        self.user = User.objects.create_user(
            username="storeswitchtest",
            password="password",
            email="storeswitch@test.com",
        )
        self.profile = self.user.profile
        self.profile.stripe_id = "cus_storeswitch"
        self.profile.save()

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_refunds_unused_store_days_against_new_stripe_charge(
        self, mock_customer, mock_charges, mock_refund
    ):
        # Paid $36 for Android Premium 27 days ago, then upgraded to $99 Archive via Stripe
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=27),
            payment_amount=36,
            payment_provider="android-subscription",
            payment_identifier="GPA.0000-0000-0000-00001",
        )
        mock_customer.return_value = MagicMock(id="cus_storeswitch")
        mock_charges.return_value = MagicMock(
            data=[MagicMock(id="ch_archive", amount=9900, amount_refunded=0)]
        )
        mock_refund.return_value = MagicMock(id="re_storeswitch")

        refunded = self.profile.refund_prorated_store_payment_for_provider_switch()

        # 338 of 365 unused days of $36 = $33.34
        mock_refund.assert_called_once_with(charge="ch_archive", amount=3334)
        self.assertAlmostEqual(refunded, 33.34, places=2)
        self.assertTrue(
            PaymentHistory.objects.filter(
                user=self.user,
                payment_provider="stripe",
                payment_amount=-33,
                payment_identifier="re_storeswitch",
                refunded=True,
            ).exists()
        )

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_no_refund_without_store_payment(self, mock_customer, mock_charges, mock_refund):
        # A plain free-to-Stripe signup has no store payment to prorate
        mock_customer.return_value = MagicMock(id="cus_storeswitch")
        mock_charges.return_value = MagicMock(
            data=[MagicMock(id="ch_archive", amount=9900, amount_refunded=0)]
        )

        refunded = self.profile.refund_prorated_store_payment_for_provider_switch()

        self.assertIsNone(refunded)
        mock_refund.assert_not_called()

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_no_double_refund_when_charge_already_refunded(self, mock_customer, mock_charges, mock_refund):
        # A retried webhook (or a manual refund) must not refund twice
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=27),
            payment_amount=36,
            payment_provider="android-subscription",
        )
        mock_customer.return_value = MagicMock(id="cus_storeswitch")
        mock_charges.return_value = MagicMock(
            data=[MagicMock(id="ch_archive", amount=9900, amount_refunded=3334)]
        )

        refunded = self.profile.refund_prorated_store_payment_for_provider_switch()

        self.assertIsNone(refunded)
        mock_refund.assert_not_called()

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_no_refund_when_store_payment_too_old(self, mock_customer, mock_charges, mock_refund):
        # A store payment older than a year has no unused days left to refund
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=400),
            payment_amount=36,
            payment_provider="ios-subscription",
        )
        mock_customer.return_value = MagicMock(id="cus_storeswitch")
        mock_charges.return_value = MagicMock(
            data=[MagicMock(id="ch_archive", amount=9900, amount_refunded=0)]
        )

        refunded = self.profile.refund_prorated_store_payment_for_provider_switch()

        self.assertIsNone(refunded)
        mock_refund.assert_not_called()

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch.object(Profile, "stripe_customer")
    def test_no_refund_for_a_purchase_made_in_the_app_store_sandbox(
        self, mock_customer, mock_charges, mock_refund
    ):
        # TestFlight and App Review buy in Apple's sandbox, where nobody is charged
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=2),
            payment_amount=29,
            payment_provider="ios-pro-subscription",
            sandbox=True,
        )
        mock_customer.return_value = MagicMock(id="cus_storeswitch")
        mock_charges.return_value = MagicMock(
            data=[MagicMock(id="ch_archive", amount=9900, amount_refunded=0)]
        )

        refunded = self.profile.refund_prorated_store_payment_for_provider_switch()

        self.assertIsNone(refunded)
        mock_refund.assert_not_called()


class Test_PremiumPricingMigration(TestCase):
    """Migrate grandfathered $12/$24 premium subscribers up to $36 (apps/profile/models.py).

    Covers the Stripe silent price switch (no early charge), the PayPal approval-link flow,
    both email variants, the cohort selection, idempotency, and the reconciliation that records
    upgraded/cancelled outcomes and cancels non-approving PayPal subscriptions.
    """

    def setUp(self):
        from django.core import mail

        mail.outbox = []
        self.user = User.objects.create_user(
            username="pricingmig", password="password", email="pricingmig@test.com"
        )
        self.profile = self.user.profile
        self.profile.is_premium = True
        self.profile.is_premium_trial = False
        self.profile.premium_renewal = True
        self.profile.active_provider = "stripe"
        self.profile.last_seen_on = datetime.datetime.now()
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(hours=60)
        self.profile.stripe_id = "cus_pricingmig"
        self.profile.save()
        # Default the redis lock to "proceed without lock" so tests don't depend on a live redis;
        # the dedicated lock tests override this to exercise the "skip" path.
        lock_patch = patch.object(Profile, "_acquire_pricing_lock", return_value=None)
        lock_patch.start()
        self.addCleanup(lock_patch.stop)

    def _add_payment(self, amount, days_ago=10, provider="stripe", refunded=None, user=None):
        return PaymentHistory.objects.create(
            user=user or self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=days_ago),
            payment_amount=amount,
            payment_provider=provider,
            refunded=refunded,
        )

    def _make_stripe_sub(self, plan_id="newsblur-premium-24", active=True):
        plan = MagicMock(active=active)
        plan.id = plan_id
        item = MagicMock()
        item.id = "si_1"
        item.plan = plan
        sub = MagicMock()
        sub.id = "sub_1"
        sub.plan = plan
        sub.__getitem__.side_effect = lambda key: {"items": {"data": [item]}}[key]
        return sub

    # --- Stripe silent price switch -----------------------------------------

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    @patch.object(Profile, "setup_premium_history")
    def test_stripe_switch_uses_no_proration_and_36_price(
        self, mock_history, mock_customer, mock_list, mock_modify
    ):
        mock_customer.return_value = MagicMock(id="cus_pricingmig")
        mock_list.return_value = MagicMock(data=[self._make_stripe_sub("newsblur-premium-24")])

        result = self.profile.switch_stripe_subscription("premium", proration_behavior="none")

        self.assertTrue(result)
        mock_modify.assert_called_once()
        _, kwargs = mock_modify.call_args
        self.assertEqual(kwargs["proration_behavior"], "none")
        self.assertNotIn("billing_cycle_anchor", kwargs)
        self.assertEqual(kwargs["items"][0]["price"], "newsblur-premium-36")

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    @patch.object(Profile, "setup_premium_history")
    def test_stripe_switch_default_still_always_invoice(
        self, mock_history, mock_customer, mock_list, mock_modify
    ):
        """The user-facing upgrade view depends on the always_invoice default; don't regress it."""
        mock_customer.return_value = MagicMock(id="cus_pricingmig")
        mock_list.return_value = MagicMock(data=[self._make_stripe_sub("newsblur-premium-24")])

        self.profile.switch_stripe_subscription("premium")

        _, kwargs = mock_modify.call_args
        self.assertEqual(kwargs["proration_behavior"], "always_invoice")

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    @patch.object(Profile, "setup_premium_history")
    def test_stripe_switch_noop_when_already_36(self, mock_history, mock_customer, mock_list, mock_modify):
        mock_customer.return_value = MagicMock(id="cus_pricingmig")
        mock_list.return_value = MagicMock(data=[self._make_stripe_sub("newsblur-premium-36")])

        result = self.profile.switch_stripe_subscription("premium", proration_behavior="none")

        self.assertTrue(result)
        mock_modify.assert_not_called()

    # --- PayPal approval link -----------------------------------------------

    @patch.object(Profile, "paypal_api")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_paypal_price_change_approval_url_uses_revise(self, mock_ids, mock_api):
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.save()
        api = MagicMock()
        api.post.return_value = {
            "links": [
                {"rel": "self", "href": "https://paypal/self"},
                {"rel": "approve", "href": "https://paypal/approve"},
            ]
        }
        mock_api.return_value = api

        url = self.profile.paypal_price_change_approval_url("premium")

        self.assertEqual(url, "https://paypal/approve")
        path, body = api.post.call_args[0]
        self.assertEqual(path, "/v1/billing/subscriptions/I-SUB123/revise")
        self.assertEqual(body["plan_id"], Profile.plan_to_paypal_plan_id("premium"))

    @patch.object(Profile, "paypal_api")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_paypal_price_change_approval_url_none_without_sub(self, mock_ids, mock_api):
        self.profile.paypal_sub_id = ""
        self.profile.save()

        self.assertIsNone(self.profile.paypal_price_change_approval_url("premium"))

    # --- Email variants render ----------------------------------------------

    def test_stripe_email_renders(self):
        from django.core import mail

        renewal = datetime.datetime(2026, 8, 1)
        self.profile.send_premium_pricing_upgrade_email(
            old_amount=24, renewal_date=renewal, variant="stripe", force=True
        )
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("$36", body)
        self.assertIn("$24", body)
        self.assertIn("August 1, 2026", body)

    def test_paypal_email_includes_approval_url(self):
        from django.core import mail

        self.profile.active_provider = "paypal"
        self.profile.save()
        self.profile.send_premium_pricing_upgrade_email(
            old_amount=12,
            renewal_date=datetime.datetime(2026, 8, 1),
            approval_url="https://paypal/approve-me",
            variant="paypal",
            force=True,
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("https://paypal/approve-me", mail.outbox[0].body)

    def test_paypal_cancelled_email_uses_resubscribe_url(self):
        from django.core import mail

        self.profile.active_provider = "paypal"
        self.profile.save()
        self.profile.send_premium_pricing_upgrade_email(
            old_amount=24,
            renewal_date=datetime.datetime(2026, 8, 1),
            variant="paypal",
            force=True,
            paypal_cancelled=True,
        )

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("I cancelled the old PayPal subscription", mail.outbox[0].body)
        self.assertIn("Re-subscribe at the new $36/year rate", mail.outbox[0].body)
        self.assertIn("https://newsblur.com/?next=premium", mail.outbox[0].body)
        self.assertNotIn("Approve the new $36/year rate", mail.outbox[0].body)

    def test_preview_sends_both_variants_no_record(self):
        from django.core import mail

        from apps.profile.models import MSentEmail

        self.profile.send_premium_pricing_upgrade_email(preview=True, old_amount=24)

        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(
            MSentEmail.objects.filter(
                receiver_user_id=self.user.pk, email_type="premium_pricing_upgrade"
            ).count(),
            0,
        )
        from apps.profile.models import PremiumPricingMigration

        self.assertFalse(PremiumPricingMigration.objects.filter(user=self.user).exists())

    def test_staff_would_cancel_email_renders(self):
        from django.core import mail

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.save()
        self._add_payment(24, days_ago=400, provider="paypal")
        self._add_payment(24, days_ago=35, provider="paypal")

        self.profile.send_staff_pricing_would_cancel_email(
            old_amount=24, next_billing=datetime.datetime(2026, 8, 1)
        )

        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn("WOULD CANCEL", msg.subject)
        self.assertIn(self.user.username, msg.subject)
        self.assertIn("$24", msg.body)
        self.assertIn("I-SUB123", msg.body)
        self.assertTrue(len(msg.to) >= 1)  # sent to staff/admins

    # --- Cohort selection ----------------------------------------------------

    def test_cohort_dry_run_selects_only_grandfathered(self):
        from apps.profile.models import PremiumPricingMigration

        # Target: the setUp user, stripe, $24, in window, active.
        self._add_payment(24)

        # Excluded: already at $36.
        u36 = User.objects.create_user(username="at36", password="p", email="at36@test.com")
        p36 = u36.profile
        p36.is_premium = True
        p36.is_premium_trial = False
        p36.premium_renewal = True
        p36.active_provider = "stripe"
        p36.last_seen_on = datetime.datetime.now()
        p36.premium_expire = datetime.datetime.now() + datetime.timedelta(hours=60)
        p36.save()
        self._add_payment(36, user=u36)

        # Excluded: renewal off.
        uoff = User.objects.create_user(username="renewoff", password="p", email="off@test.com")
        poff = uoff.profile
        poff.is_premium = True
        poff.is_premium_trial = False
        poff.premium_renewal = False
        poff.active_provider = "stripe"
        poff.last_seen_on = datetime.datetime.now()
        poff.premium_expire = datetime.datetime.now() + datetime.timedelta(hours=60)
        poff.save()
        self._add_payment(24, user=uoff)

        processed = Profile.run_premium_pricing_migration(dry_run=True)

        self.assertEqual(processed, 1)
        self.assertFalse(PremiumPricingMigration.objects.exists())

    # --- Live run + idempotency ---------------------------------------------

    @patch.object(Profile, "switch_stripe_subscription", return_value=True)
    def test_live_run_is_idempotent(self, mock_switch):
        from django.core import mail

        from apps.profile.models import PremiumPricingMigration

        self._add_payment(24)

        Profile.run_premium_pricing_migration(only_username="pricingmig")
        Profile.run_premium_pricing_migration(only_username="pricingmig")

        rows = PremiumPricingMigration.objects.filter(user=self.user)
        self.assertEqual(rows.count(), 1)
        row = rows.first()
        self.assertEqual(row.status, "emailed")
        self.assertEqual(row.provider, "stripe")
        self.assertEqual(row.old_amount, 24)
        self.assertIsNotNone(row.price_switched_date)
        self.assertEqual(len(mail.outbox), 1)
        mock_switch.assert_called_once_with("premium", proration_behavior="none")

    @patch.object(Profile, "switch_stripe_subscription", return_value=True)
    def test_dry_run_makes_no_writes_or_switch(self, mock_switch):
        from django.core import mail

        from apps.profile.models import PremiumPricingMigration

        self._add_payment(24)
        Profile.run_premium_pricing_migration(dry_run=True, only_username="pricingmig")

        mock_switch.assert_not_called()
        self.assertFalse(PremiumPricingMigration.objects.filter(user=self.user).exists())
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True)
    @patch.object(Profile, "cancel_premium_paypal", return_value="I-SUB123")
    @patch.object(Profile, "paypal_price_change_approval_url", return_value=None)
    def test_live_run_cancels_and_emails_legacy_paypal(self, mock_approval_url, mock_cancel):
        from django.core import mail

        from apps.profile.models import PremiumPricingMigration

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.save()
        self._add_payment(24, provider="paypal")

        Profile.run_premium_pricing_migration(only_username="pricingmig")

        mock_approval_url.assert_called_once_with("premium")
        mock_cancel.assert_called_once()
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.premium_renewal)
        row = PremiumPricingMigration.objects.get(user=self.user)
        self.assertEqual(row.status, "cancelled")
        self.assertEqual(row.provider, "paypal")
        self.assertIsNotNone(row.paypal_canceled_date)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("I cancelled the old PayPal subscription", mail.outbox[0].body)
        self.assertIn("https://newsblur.com/?next=premium", mail.outbox[0].body)

    @override_settings(
        PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True,
        PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS=30,
    )
    @patch.object(Profile, "cancel_premium_paypal", return_value="I-SUB123")
    @patch.object(Profile, "paypal_price_change_approval_url", return_value=None)
    def test_dormant_legacy_paypal_is_not_cancelled(self, mock_approval_url, mock_cancel):
        # A dormant grandfathered PayPal payer almost never resubscribes, so we leave their old
        # subscription alone rather than converting a silent renewal into $0.
        from django.core import mail

        from apps.profile.models import PremiumPricingMigration

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.last_seen_on = datetime.datetime.now() - datetime.timedelta(days=90)
        self.profile.save()
        self._add_payment(24, provider="paypal")

        Profile.run_premium_pricing_migration(only_username="pricingmig")

        mock_cancel.assert_not_called()
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.premium_renewal)  # left grandfathered, untouched
        self.assertEqual(len(mail.outbox), 0)
        row = PremiumPricingMigration.objects.get(user=self.user)
        self.assertEqual(row.status, "skipped_dormant")
        self.assertEqual(row.provider, "paypal")
        self.assertIsNone(row.paypal_canceled_date)

    @override_settings(
        PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True,
        PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS=30,
    )
    @patch.object(Profile, "cancel_premium_paypal", return_value="I-SUB123")
    @patch.object(Profile, "paypal_price_change_approval_url", return_value=None)
    def test_active_legacy_paypal_still_cancelled_with_guard(self, mock_approval_url, mock_cancel):
        # The dormancy guard must not block a recently-active subscriber from being cancelled.
        from apps.profile.models import PremiumPricingMigration

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.last_seen_on = datetime.datetime.now() - datetime.timedelta(days=5)
        self.profile.save()
        self._add_payment(24, provider="paypal")

        Profile.run_premium_pricing_migration(only_username="pricingmig")

        mock_cancel.assert_called_once()
        row = PremiumPricingMigration.objects.get(user=self.user)
        self.assertEqual(row.status, "cancelled")

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=False)
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_price_change_approval_url", return_value=None)
    def test_shadow_mode_records_would_cancel_instead_of_dropping_silently(
        self, mock_approval_url, mock_cancel
    ):
        # A legacy PayPal sub gives us no approval link. In shadow mode we must leave the
        # subscription alone but still record the row and tell staff -- leaving it "pending" is what
        # stranded 74 subscribers on the old rate for a full renewal cycle.
        from django.core import mail

        from apps.profile.models import PremiumPricingMigration

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-SUB123"
        self.profile.last_seen_on = datetime.datetime.now() - datetime.timedelta(days=5)
        self.profile.save()
        self._add_payment(24, provider="paypal")

        Profile.run_premium_pricing_migration(only_username="pricingmig")

        mock_cancel.assert_not_called()
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.premium_renewal)  # subscription untouched
        row = PremiumPricingMigration.objects.get(user=self.user)
        self.assertEqual(row.status, "would_cancel")
        self.assertIsNotNone(row.would_cancel_date)
        self.assertIsNone(row.paypal_canceled_date)
        self.assertTrue(len(mail.outbox))  # staff were told

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=False)
    def test_reconcile_handles_a_would_cancel_row_that_was_never_emailed(self):
        # The shadow-mode row above has no email_sent_date. Reconciliation has to fall back to the
        # row's creation date rather than filtering on payment_date__gt=None, which would drop the
        # row out of reconciliation permanently.
        from apps.profile.models import PremiumPricingMigration

        row = PremiumPricingMigration.objects.create(
            user=self.user, provider="paypal", old_amount=24, status="would_cancel"
        )
        self.assertIsNone(row.email_sent_date)
        self._add_payment(36, days_ago=0, provider="paypal")

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.status, "upgraded")

    # --- Reconciliation ------------------------------------------------------

    def _emailed_row(self, provider="stripe", renewal_offset_days=-1):
        from apps.profile.models import PremiumPricingMigration

        return PremiumPricingMigration.objects.create(
            user=self.user,
            provider=provider,
            old_amount=24,
            email_sent_date=datetime.datetime.now() - datetime.timedelta(days=2),
            renewal_date_at_send=datetime.datetime.now() + datetime.timedelta(days=renewal_offset_days),
            price_switched_date=datetime.datetime.now() - datetime.timedelta(days=2),
            status="emailed",
        )

    def test_reconcile_marks_upgraded_on_36_charge(self):
        row = self._emailed_row()
        self._add_payment(36, days_ago=0)  # charge after email_sent_date

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.status, "upgraded")

    def test_reconcile_marks_cancelled_when_renewal_off(self):
        row = self._emailed_row()
        self.profile.premium_renewal = False
        self.profile.save()

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")

    def _paypal_detail(self, plan_id="P-OLD-24", hours_until_billing=5, status="ACTIVE"):
        nb = (datetime.datetime.utcnow() + datetime.timedelta(hours=hours_until_billing)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        return {"status": status, "plan_id": plan_id, "billing_info": {"next_billing_time": nb}}

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=False)
    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_shadow_mode_notifies_staff_does_not_cancel(self, mock_detail, mock_cancel, mock_staff):
        # Default (shadow) mode: imminent non-approver -> notify staff, never touch PayPal.
        row = self._emailed_row(provider="paypal")
        mock_detail.return_value = self._paypal_detail(plan_id="P-OLD-24", hours_until_billing=5)

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_not_called()
        mock_staff.assert_called_once()
        row.refresh_from_db()
        self.assertEqual(row.status, "would_cancel")
        self.assertIsNotNone(row.would_cancel_date)

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True)
    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_cancels_previous_shadow_paypal_row_when_enabled(
        self, mock_detail, mock_cancel, mock_staff
    ):
        # A row shadowed before cancellation was enabled must still be cancellable later.
        row = self._emailed_row(provider="paypal")
        row.status = "would_cancel"
        row.would_cancel_date = datetime.datetime.now() - datetime.timedelta(days=1)
        row.save()
        mock_detail.return_value = self._paypal_detail(plan_id="P-OLD-24", hours_until_billing=5)

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_called_once()
        mock_staff.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")
        self.assertIsNotNone(row.paypal_canceled_date)

    @override_settings(PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True)
    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_real_cancel_when_enabled(self, mock_detail, mock_cancel, mock_staff):
        # Only when explicitly enabled: imminent non-approver -> actually cancel.
        row = self._emailed_row(provider="paypal")
        mock_detail.return_value = self._paypal_detail(plan_id="P-OLD-24", hours_until_billing=5)

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_called_once()
        mock_staff.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")
        self.assertIsNotNone(row.paypal_canceled_date)

    @override_settings(
        PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED=True,
        PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS=30,
    )
    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_does_not_cancel_dormant_paypal(self, mock_detail, mock_cancel, mock_staff):
        # Imminent non-approver, but dormant: cancelling forfeits their grandfathered payment for
        # ~0% resubscribe chance, so leave the row parked at "emailed" and never touch PayPal.
        row = self._emailed_row(provider="paypal")
        self.profile.last_seen_on = datetime.datetime.now() - datetime.timedelta(days=90)
        self.profile.save()
        mock_detail.return_value = self._paypal_detail(plan_id="P-OLD-24", hours_until_billing=5)

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_not_called()
        mock_staff.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "skipped_dormant")
        self.assertIsNone(row.paypal_canceled_date)

    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_does_not_touch_approved_paypal(self, mock_detail, mock_cancel, mock_staff):
        # Approved the $36 plan -> leave it alone; it will renew at $36 and become upgraded.
        row = self._emailed_row(provider="paypal")
        mock_detail.return_value = self._paypal_detail(
            plan_id=Profile.plan_to_paypal_plan_id("premium"), hours_until_billing=5
        )

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_not_called()
        mock_staff.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "emailed")

    @patch.object(Profile, "send_staff_pricing_would_cancel_email")
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "paypal_subscription_detail")
    def test_reconcile_does_not_touch_paypal_when_charge_far_off(self, mock_detail, mock_cancel, mock_staff):
        # Not approved, but the next charge is far away -> wait, do not act early.
        row = self._emailed_row(provider="paypal")
        mock_detail.return_value = self._paypal_detail(plan_id="P-OLD-24", hours_until_billing=24 * 10)

        Profile.reconcile_premium_pricing_migration()

        mock_cancel.assert_not_called()
        mock_staff.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "emailed")

    def test_reconcile_no_double_count(self):
        row = self._emailed_row()
        self._add_payment(36, days_ago=0)

        Profile.reconcile_premium_pricing_migration()
        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.status, "upgraded")

    # --- Resubscribes after cancellation (dashboard matrix) ------------------

    def _cancelled_row(self, provider="paypal", canceled_days_ago=2):
        from apps.profile.models import PremiumPricingMigration

        return PremiumPricingMigration.objects.create(
            user=self.user,
            provider=provider,
            old_amount=24,
            email_sent_date=datetime.datetime.now() - datetime.timedelta(days=canceled_days_ago + 1),
            paypal_canceled_date=datetime.datetime.now() - datetime.timedelta(days=canceled_days_ago),
            status="cancelled",
        )

    def test_reconcile_records_resubscribe_provider_and_amount(self):
        row = self._cancelled_row(provider="paypal")
        self._add_payment(36, days_ago=0, provider="paypal")  # fresh $36 sub after the cancel

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")  # a resubscribe never becomes an "upgrade"
        self.assertIsNotNone(row.resubscribed_date)
        self.assertEqual(row.resubscribed_provider, "paypal")
        self.assertEqual(row.resubscribed_amount, 36)

    def test_reconcile_records_pro_monthly_resubscribe_below_36(self):
        # A pro-monthly resubscribe ($29/mo on iOS) is below the old $36 floor but must still count.
        row = self._cancelled_row(provider="paypal")
        self._add_payment(29, days_ago=0, provider="ios-pro-subscription")

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertEqual(row.resubscribed_amount, 29)
        self.assertEqual(row.resubscribed_provider, "ios-pro-subscription")

    def test_reconcile_ignores_old_grandfathered_charge_as_resubscribe(self):
        # A stale $24 grandfathered charge after the cancel must not be treated as a resubscribe.
        row = self._cancelled_row(provider="paypal")
        self._add_payment(24, days_ago=0, provider="paypal")

        Profile.reconcile_premium_pricing_migration()

        row.refresh_from_db()
        self.assertIsNone(row.resubscribed_date)
        self.assertIsNone(row.resubscribed_amount)

    def _resubscribed(self, username, origin, dest_provider, amount):
        from apps.profile.models import PremiumPricingMigration

        user = User.objects.create_user(username=username, password="x", email="%s@t.com" % username)
        return PremiumPricingMigration.objects.create(
            user=user,
            provider=origin,
            old_amount=24,
            status="cancelled",
            resubscribed_date=datetime.datetime.now(),
            resubscribed_provider=dest_provider,
            resubscribed_amount=amount,
        )

    def test_resubscribed_switches_by_origin_dest_tier(self):
        from apps.profile.models import PremiumPricingMigration

        self.assertEqual(PremiumPricingMigration.resubscribed_switches(), {})

        self._resubscribed("sw_pp_pp", "paypal", "paypal", 36)
        self._resubscribed("sw_pp_pp2", "paypal", "paypal", 36)
        self._resubscribed("sw_pp_st", "paypal", "stripe", 36)
        self._resubscribed("sw_pp_arch", "paypal", "paypal", 99)
        self._resubscribed("sw_st_ios_pro", "stripe", "ios-pro-subscription", 29)

        switches = PremiumPricingMigration.resubscribed_switches()
        self.assertEqual(switches["paypal_to_paypal_premium"], 2)
        self.assertEqual(switches["paypal_to_stripe_premium"], 1)
        self.assertEqual(switches["paypal_to_paypal_archive"], 1)
        self.assertEqual(switches["stripe_to_ios_pro"], 1)
        # Zero-count combos are omitted entirely, not reported as 0.
        self.assertNotIn("stripe_to_paypal_premium", switches)

    def test_resubscribe_funnel_counts_returned_vs_still_cancelled(self):
        from apps.profile.models import PremiumPricingMigration

        # 3 paypal cancelled (2 came back, 1 still gone) + 1 stripe cancelled (still gone).
        self._resubscribed("fn_pp_back1", "paypal", "paypal", 36)
        self._resubscribed("fn_pp_back2", "paypal", "stripe", 36)
        for username, origin in [("fn_pp_gone", "paypal"), ("fn_st_gone", "stripe")]:
            user = User.objects.create_user(username=username, password="x", email="%s@t.com" % username)
            PremiumPricingMigration.objects.create(
                user=user, provider=origin, old_amount=24, status="cancelled"
            )

        funnel = PremiumPricingMigration.resubscribe_funnel()
        self.assertEqual(funnel["resubscribed_paypal"], 2)
        self.assertEqual(funnel["not_resubscribed_paypal"], 1)
        self.assertEqual(funnel["resubscribed_stripe"], 0)
        self.assertEqual(funnel["not_resubscribed_stripe"], 1)

    def _migration_row(self, username, provider, status, old_amount=24):
        from apps.profile.models import PremiumPricingMigration

        user = User.objects.create_user(username=username, password="x", email="%s@t.com" % username)
        return PremiumPricingMigration.objects.create(
            user=user, provider=provider, old_amount=old_amount, status=status
        )

    def test_revenue_delta_prices_upgrades_returns_and_losses(self):
        from apps.profile.models import PremiumPricingMigration

        self.assertEqual(
            PremiumPricingMigration.revenue_delta(),
            {
                "revenue_gain": 0,
                "revenue_loss": 0,
                "revenue_net": 0,
                "revenue_net_paypal": 0,
                "revenue_net_stripe": 0,
            },
        )

        self._migration_row("rev_st_up", "stripe", "upgraded")  # $24 -> $36 = +12
        self._migration_row("rev_st_gone", "stripe", "cancelled")  # lost a $24/yr sub = -24
        self._resubscribed("rev_pp_back", "paypal", "paypal", 36)  # $24 -> $36 = +12
        self._resubscribed("rev_pp_archive", "paypal", "stripe", 99)  # $24 -> $99 = +75
        self._migration_row("rev_pp_gone", "paypal", "cancelled", old_amount=12)  # -12

        revenue = PremiumPricingMigration.revenue_delta()
        self.assertEqual(revenue["revenue_gain"], 12 + 12 + 75)
        self.assertEqual(revenue["revenue_loss"], 24 + 12)
        self.assertEqual(revenue["revenue_net"], 99 - 36)
        self.assertEqual(revenue["revenue_net_stripe"], 12 - 24)
        self.assertEqual(revenue["revenue_net_paypal"], 12 + 75 - 12)

    def test_revenue_delta_ignores_rows_whose_price_has_not_changed(self):
        # pending/emailed subscribers haven't been charged the new price and skipped_dormant
        # subscribers were deliberately left on the old rate, so none of them move the bottom line.
        from apps.profile.models import PremiumPricingMigration

        self._migration_row("rev_pending", "paypal", "pending")
        self._migration_row("rev_emailed", "stripe", "emailed")
        self._migration_row("rev_dormant", "paypal", "skipped_dormant")
        self._migration_row("rev_shadow", "paypal", "would_cancel")

        revenue = PremiumPricingMigration.revenue_delta()
        self.assertEqual(revenue["revenue_gain"], 0)
        self.assertEqual(revenue["revenue_loss"], 0)
        self.assertEqual(revenue["revenue_net"], 0)

    def test_revenue_delta_annualizes_a_monthly_pro_resubscribe(self):
        # $29 is the monthly pro price, so it is worth $348/yr, not $29/yr.
        from apps.profile.models import PremiumPricingMigration

        self._resubscribed("rev_pro_monthly", "paypal", "ios-pro-subscription", 29)

        self.assertEqual(PremiumPricingMigration.revenue_delta()["revenue_net"], 29 * 12 - 24)

    # --- Redis lock (single-runner across the 3 beat schedulers) -------------

    @patch.object(Profile, "switch_stripe_subscription", return_value=True)
    @patch.object(Profile, "_acquire_pricing_lock", return_value="skip")
    def test_run_skips_when_lock_held(self, mock_lock, mock_switch):
        from apps.profile.models import PremiumPricingMigration

        self._add_payment(24)
        result = Profile.run_premium_pricing_migration(only_username="pricingmig")

        self.assertEqual(result, 0)
        mock_switch.assert_not_called()
        self.assertFalse(PremiumPricingMigration.objects.filter(user=self.user).exists())

    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "_acquire_pricing_lock", return_value="skip")
    def test_reconcile_skips_when_lock_held(self, mock_lock, mock_cancel):
        row = self._emailed_row()
        self._add_payment(36, days_ago=0)

        result = Profile.reconcile_premium_pricing_migration()

        self.assertEqual(result, 0)
        mock_cancel.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(row.status, "emailed")  # untouched

    # --- Resilience: a non-revisable PayPal sub or a per-user error must not crash the batch -----

    @patch.object(Profile, "paypal_api")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_paypal_approval_url_returns_none_on_api_error(self, mock_ids, mock_api):
        # PayPal revise raises ResourceInvalid (422) when a sub isn't active; we must return None,
        # not raise (which previously crashed the whole batch).
        import paypalrestsdk

        self.profile.paypal_sub_id = "I-SUB"
        self.profile.save()
        api = MagicMock()
        api.post.side_effect = paypalrestsdk.exceptions.ConnectionError(MagicMock())
        mock_api.return_value = api

        self.assertIsNone(self.profile.paypal_price_change_approval_url("premium"))

    @patch.object(Profile, "switch_stripe_subscription", side_effect=Exception("boom"))
    def test_run_isolates_per_user_errors(self, mock_switch):
        # A failure on one user must not abort the run; the row is left non-emailed (retryable).
        from apps.profile.models import PremiumPricingMigration

        self._add_payment(24)
        result = Profile.run_premium_pricing_migration(only_username="pricingmig")

        self.assertEqual(result, 0)
        row = PremiumPricingMigration.objects.filter(user=self.user).first()
        self.assertNotEqual(getattr(row, "status", None), "emailed")

    @patch.object(Profile, "paypal_classic_api")
    @patch.object(Profile, "paypal_api")
    @patch.object(Profile, "retrieve_paypal_ids")
    def test_paypal_cancel_falls_back_to_classic_when_rest_missing(
        self, mock_retrieve, mock_paypal_api, mock_classic_api
    ):
        import paypalrestsdk

        self.profile.active_provider = "paypal"
        self.profile.paypal_sub_id = "I-LEGACY"
        self.profile.save()
        self.user.paypal_ids.create(paypal_sub_id="I-LEGACY")
        rest_api = MagicMock()
        rest_api.get.side_effect = paypalrestsdk.ResourceNotFound(MagicMock())
        mock_paypal_api.return_value = rest_api
        classic_api = MagicMock()
        mock_classic_api.return_value = classic_api

        result = self.profile.cancel_premium_paypal()

        self.assertEqual(result, "I-LEGACY")
        classic_api.manage_recurring_payments_profile_status.assert_called_once()
        args, kwargs = classic_api.manage_recurring_payments_profile_status.call_args
        self.assertEqual(args[:2], ("I-LEGACY", "Cancel"))
        self.assertIn("note", kwargs)


class Test_RefundLatestStripePayment(TestCase):
    """A full Stripe refund must flag the original charge's history row as
    refunded so it stops extending premium_expire in setup_premium_history
    (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="refundtest", password="password", email="refundtest@test.com"
        )
        self.profile = self.user.profile
        self.profile.stripe_id = "cus_refund123"
        self.profile.save()

    def _charge(self, amount_cents=3600, charge_id="ch_refund_test"):
        return MagicMock(id=charge_id, amount=amount_cents)

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    def test_full_refund_flags_original_charge_as_refunded(self, mock_customer, mock_charges, mock_refund):
        mock_customer.return_value = MagicMock(id="cus_refund123")
        mock_charges.return_value = MagicMock(data=[self._charge(amount_cents=3600)])

        original = PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=30),
            payment_amount=36,
            payment_provider="stripe",
        )

        refunded = self.profile.refund_latest_stripe_payment(partial=False)

        self.assertEqual(refunded, 36)
        mock_refund.assert_called_once()
        # The original positive charge is now flagged refunded...
        original.refresh_from_db()
        self.assertTrue(original.refunded)
        # ...and the refund is recorded as a separate negative row.
        refund_row = PaymentHistory.objects.get(user=self.user, payment_amount=-36)
        self.assertTrue(refund_row.refunded)

    @patch.object(Profile, "retrieve_stripe_ids")
    @patch.object(Profile, "retrieve_paypal_ids")
    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    def test_full_refund_does_not_reextend_premium_expire(
        self, mock_customer, mock_charges, mock_refund, mock_paypal_ids, mock_stripe_ids
    ):
        """After a full refund, a setup_premium_history recompute (as the Stripe
        refund webhook triggers) must not push premium_expire back out to the
        original charge date + 365 days."""
        mock_customer.return_value = MagicMock(id="cus_refund123")
        mock_charges.return_value = MagicMock(data=[self._charge(amount_cents=3600)])

        payment_date = datetime.datetime.now() - datetime.timedelta(days=30)
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=payment_date,
            payment_amount=36,
            payment_provider="stripe",
        )
        # Premium is currently paid ~11 months into the future.
        self.profile.premium_expire = payment_date + datetime.timedelta(days=365)
        self.profile.save()

        self.profile.refund_latest_stripe_payment(partial=False)

        # Support gives a one-month grace period by expiring today.
        today = datetime.datetime.now()
        self.profile.premium_expire = today
        self.profile.save()

        # The refund webhook recompute must leave the grace date in place.
        self.profile.setup_premium_history()

        self.profile.refresh_from_db()
        self.assertEqual(self.profile.premium_expire.date(), today.date())

    @patch("stripe.Refund.create")
    @patch("stripe.Charge.list")
    @patch("stripe.Customer.retrieve")
    def test_partial_refund_leaves_original_charge_active(self, mock_customer, mock_charges, mock_refund):
        """A partial refund keeps premium active, so the original charge must
        stay unrefunded and continue to count toward premium_expire."""
        mock_customer.return_value = MagicMock(id="cus_refund123")
        mock_charges.return_value = MagicMock(data=[self._charge(amount_cents=3600)])

        original = PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=30),
            payment_amount=36,
            payment_provider="stripe",
        )

        self.profile.refund_latest_stripe_payment(partial=True)

        original.refresh_from_db()
        self.assertIsNot(original.refunded, True)


class Test_PremiumExpireEmailsAfterPricingCancel(TestCase):
    """The grace and expired emails must say why Premium is ending when the pricing migration
    cancelled a grandfathered PayPal subscription. A 13 year subscriber who missed the one pricing
    email only got the generic "maybe you didn't mean to transition back" copy, so the cancellation
    looked like a billing bug (apps/profile/models.py)."""

    EXPLANATION = "PayPal would not let NewsBlur move your older $24/year subscription to the new rate"

    def setUp(self):
        from django.core import mail

        mail.outbox = []
        self.user = User.objects.create_user(
            username="pricingexpire", password="password", email="pricingexpire@test.com"
        )
        self.profile = self.user.profile
        self.profile.is_premium = True
        self.profile.is_premium_trial = False
        self.profile.premium_renewal = False
        self.profile.active_provider = "paypal"
        self.profile.last_seen_on = datetime.datetime.now()
        self.profile.premium_expire = datetime.datetime.now() - datetime.timedelta(days=3)
        self.profile.save()
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=368),
            payment_amount=24,
            payment_provider="paypal",
        )

    def _migration_row(self, paypal_canceled_days_ago=5):
        from apps.profile.models import PremiumPricingMigration

        canceled_date = None
        if paypal_canceled_days_ago is not None:
            canceled_date = datetime.datetime.now() - datetime.timedelta(days=paypal_canceled_days_ago)
        return PremiumPricingMigration.objects.create(
            user=self.user,
            provider="paypal",
            old_amount=24,
            email_sent_date=canceled_date,
            paypal_canceled_date=canceled_date,
            status="cancelled",
        )

    def _sent_bodies(self):
        from django.core import mail

        self.assertEqual(len(mail.outbox), 1)
        html = mail.outbox[0].alternatives[0][0]
        return mail.outbox[0].body, html

    def test_grace_email_explains_pricing_cancellation(self):
        self._migration_row()

        self.profile.send_premium_expire_grace_period_email()

        text, html = self._sent_bodies()
        for body in (text, html):
            self.assertIn(self.EXPLANATION, body)
            self.assertNotIn("maybe you didn't mean to transition back", body)

    def test_expired_email_explains_pricing_cancellation(self):
        self._migration_row(paypal_canceled_days_ago=36)

        self.profile.send_premium_expire_email()

        text, html = self._sent_bodies()
        for body in (text, html):
            self.assertIn(self.EXPLANATION, body)

    def test_subscriber_who_cancelled_paypal_themselves_gets_generic_copy(self):
        """Reconcile marks a row cancelled without paypal_canceled_date when the subscriber ended
        the PayPal subscription on their own, so NewsBlur must not claim it cancelled it."""
        self._migration_row(paypal_canceled_days_ago=None)

        self.profile.send_premium_expire_grace_period_email()

        text, _ = self._sent_bodies()
        self.assertNotIn(self.EXPLANATION, text)
        self.assertIn("maybe you didn't mean to transition back", text)

    def test_payment_after_cancellation_gets_generic_copy(self):
        """A subscriber who paid again after the cancellation is expiring for some later reason."""
        self._migration_row(paypal_canceled_days_ago=400)

        self.profile.send_premium_expire_email()

        text, _ = self._sent_bodies()
        self.assertNotIn(self.EXPLANATION, text)


class Test_PremiumExpireBillingPeriod(TestCase):
    """A payment buys one billing period, not a flat year. Granting 365 days per
    charge pushed monthly Premium Pro subscribers out to expirations in the 2030s
    (apps/profile/test_profile.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="periodtest", password="password", email="period@test.com"
        )
        self.profile = self.user.profile

    def _pay(self, days_ago, amount=29, provider="stripe"):
        return PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now() - datetime.timedelta(days=days_ago),
            payment_amount=amount,
            payment_provider=provider,
        )

    def test_monthly_subscriber_expires_about_a_month_out(self):
        """Twelve monthly charges must buy about a month past the last one, not twelve years."""
        for month in reversed(range(12)):
            latest = self._pay(days_ago=30 * month)

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )

        self.assertEqual(count, 12)
        self.assertEqual(
            expiration, latest.payment_date + datetime.timedelta(days=Profile.MONTHLY_PERIOD_DAYS)
        )

    def test_annual_subscriber_still_gets_a_year(self):
        """The common case must be untouched by the fix."""
        self._pay(days_ago=10, amount=36)

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )

        self.assertEqual(count, 1)
        self.assertEqual(expiration.date(), (datetime.datetime.now() + datetime.timedelta(days=355)).date())

    def test_annual_subscriber_paying_twice_stacks_two_years(self):
        """Two annual charges a year apart still stack, as they did before the fix."""
        self._pay(days_ago=360, amount=36)
        self._pay(days_ago=1, amount=36)

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))

        days_out = (expiration - datetime.datetime.now()).days
        self.assertGreater(days_out, 300)
        self.assertLess(days_out, 400)

    def test_monthly_pro_switching_to_archive_extra_gets_a_year(self):
        """$159 Archive Extra is billed yearly, so it buys a year even after months of $29 Pro charges."""
        for month in range(3):
            self._pay(days_ago=90 - (30 * month))
        self._pay(days_ago=1, amount=159)

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))

        self.assertGreater((expiration - datetime.datetime.now()).days, 300)

    def test_annual_switching_to_monthly_reads_as_monthly(self):
        """Régis's case: a $36 annual charge that has since aged out of the trailing year, the
        prorated $8.39 that the mid-cycle switch to Premium Pro billed, then monthly $29
        charges. The odd gap left by the switch must not drag the read back to annual."""
        self._pay(days_ago=366, amount=36)
        self._pay(days_ago=210, amount=8)
        for month in range(6):
            self._pay(days_ago=179 - (30 * month))

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))

        days_out = (expiration - datetime.datetime.now()).days
        self.assertGreater(days_out, 0)
        self.assertLess(days_out, 90, "prorated switch misread as annual: %s" % expiration)

    def test_refunded_and_gift_payments_are_excluded(self):
        """Refunds and $0 gifts keep their existing meaning under the new calculation."""
        self._pay(days_ago=10, amount=0, provider="newsblur-gift")
        refunded = self._pay(days_ago=5, amount=36)
        refunded.refunded = True
        refunded.save()

        expiration, free_lifetime, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )

        self.assertTrue(free_lifetime)
        self.assertEqual(count, 0)
        self.assertIsNone(expiration)

    def test_single_payment_defaults_to_annual(self):
        """With one payment there is no cadence to read, so it must not shrink to a month."""
        self._pay(days_ago=5, amount=36)

        self.assertEqual(Profile.billing_period_days([datetime.datetime.now()]), Profile.ANNUAL_PERIOD_DAYS)
        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))
        self.assertGreater((expiration - datetime.datetime.now()).days, 300)

    def test_monthly_switching_back_to_annual_gets_a_full_year(self):
        """Moving monthly Pro -> annual Premium must grant a year immediately. Cadence alone
        still reads monthly here, since the old monthly gaps dominate the median for a year."""
        for month in range(6):
            self._pay(days_ago=190 - (30 * month))
        self._pay(days_ago=1, amount=36)

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))

        days_out = (expiration - datetime.datetime.now()).days
        self.assertGreater(days_out, 350, "annual charge did not buy a year: %s" % expiration)

    def test_annual_price_alone_does_not_inflate_a_monthly_subscriber(self):
        """The annual-price floor must not resurrect the bug: a run of $29 charges with no
        annual-priced charge among them stays on the monthly reading."""
        for month in range(12):
            self._pay(days_ago=30 * month)

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))

        self.assertLess((expiration - datetime.datetime.now()).days, 60)

    def test_a_team_charge_buys_the_period_recorded_with_it_whatever_its_amount(self):
        """A team's charge is recorded with its plan and the period its base paid for (apps/team/payments.py), so it
        buys that period, even at an annual price or after a yearly plan, and a charge for a month's teammates alone,
        whose period ended before it was charged, buys nothing."""
        renewal = self._pay(days_ago=2, amount=37)
        PaymentHistory.objects.filter(pk=renewal.pk).update(
            plan="team", period_end=renewal.payment_date + datetime.timedelta(days=20)
        )

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )
        self.assertEqual((expiration, count), (renewal.payment_date + datetime.timedelta(days=20), 1))

        PaymentHistory.objects.filter(user=self.user).delete()
        for amount in (12, 24, 36, 99, 159, 299):
            teammates = self._pay(days_ago=1, amount=amount)
            PaymentHistory.objects.filter(pk=teammates.pk).update(
                plan="team", period_end=teammates.payment_date - datetime.timedelta(minutes=5)
            )

            expiration, _, count = Profile.premium_expire_from_payments(
                PaymentHistory.objects.filter(user=self.user)
            )
            self.assertEqual((expiration, count), (None, 0), amount)
            PaymentHistory.objects.filter(user=self.user).delete()

        annual = self._pay(days_ago=300, amount=36)
        teammates = self._pay(days_ago=1, amount=12)
        PaymentHistory.objects.filter(pk=teammates.pk).update(
            plan="team", period_end=teammates.payment_date - datetime.timedelta(minutes=5)
        )

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )
        self.assertEqual(
            (expiration, count),
            (annual.payment_date + datetime.timedelta(days=Profile.ANNUAL_PERIOD_DAYS), 1),
        )

    def test_a_premium_pro_charge_buys_a_month_alone_and_leaves_an_annual_plans_year_as_it_is(self):
        """Premium Pro's $29 is only billed monthly, so one charge buys a month from its own date. After a
        yearly plan it neither shortens the year that plan bought nor adds another."""
        pro = self._pay(days_ago=2)

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )
        self.assertEqual(
            (expiration, count), (pro.payment_date + datetime.timedelta(days=Profile.MONTHLY_PERIOD_DAYS), 1)
        )

        # The gap between the two charges reads as yearly for the first, and as monthly for the second.
        for annual_price, days_ago in ((36, 300), (99, 100)):
            PaymentHistory.objects.filter(user=self.user).delete()
            annual = self._pay(days_ago=days_ago, amount=annual_price)
            self._pay(days_ago=1)

            expiration, _, count = Profile.premium_expire_from_payments(
                PaymentHistory.objects.filter(user=self.user)
            )
            self.assertEqual(
                (expiration, count),
                (annual.payment_date + datetime.timedelta(days=Profile.ANNUAL_PERIOD_DAYS), 2),
            )

    def test_an_odd_prorated_charge_reads_by_the_cadence_premium_pro_charges_set(self):
        """A switch to Premium Pro first bills an odd prorated amount. Alone it buys a year, as one charge at
        an amount no price list holds does. Followed a month later by a $29 charge, it reads as monthly."""
        prorated = self._pay(days_ago=40, amount=8.39)

        expiration, _, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=self.user))
        self.assertEqual(
            expiration, prorated.payment_date + datetime.timedelta(days=Profile.ANNUAL_PERIOD_DAYS)
        )

        pro = self._pay(days_ago=9)

        expiration, _, count = Profile.premium_expire_from_payments(
            PaymentHistory.objects.filter(user=self.user)
        )
        self.assertEqual(
            (expiration, count), (pro.payment_date + datetime.timedelta(days=Profile.MONTHLY_PERIOD_DAYS), 2)
        )


class Test_StoreReceiptRenewals(TestCase):
    """Old iOS clients (pre-14.4, March 2026) re-send the same identifier for every
    auto-renewal: Apple's original_transaction_id, or the literal "missing" when
    StoreKit gave them nothing. A renewal is distinguishable from a duplicate
    submission only by time, so identifier rejection must be scoped to the billing
    period, not all-time. An all-time check silently expired paying subscribers when
    their yearly renewals were rejected as duplicates (forum #13799)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="iosrenewal", password="password", email="iosrenewal@test.com"
        )
        self.profile = self.user.profile

    def _backdate(self, days, provider="ios-subscription"):
        PaymentHistory.objects.filter(user=self.user, payment_provider=provider).update(
            payment_date=datetime.datetime.now() - datetime.timedelta(days=days)
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_premium")
    def test_annual_renewal_reusing_original_transaction_id_registers(self, *mocks):
        self.assertTrue(self.profile.activate_ios_premium("90001641336864"))
        self._backdate(366)

        self.assertTrue(self.profile.activate_ios_premium("90001641336864"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 2
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_premium")
    def test_annual_renewal_with_missing_identifier_registers(self, *mocks):
        self.assertTrue(self.profile.activate_ios_premium("missing"))
        self._backdate(366)

        self.assertTrue(self.profile.activate_ios_premium("missing"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 2
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_premium")
    def test_same_transaction_id_within_billing_period_is_a_duplicate(self, *mocks):
        self.assertTrue(self.profile.activate_ios_premium("90001641336864"))
        self._backdate(30)

        self.assertFalse(self.profile.activate_ios_premium("90001641336864"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 1
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_premium")
    def test_missing_identifier_within_three_days_is_a_duplicate(self, *mocks):
        self.assertTrue(self.profile.activate_ios_premium("missing"))

        self.assertFalse(self.profile.activate_ios_premium("missing"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 1
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_pro")
    def test_monthly_pro_renewal_reusing_transaction_id_registers(self, *mocks):
        self.assertTrue(self.profile.activate_ios_pro("70001234567890"))
        self._backdate(30, provider="ios-pro-subscription")

        self.assertTrue(self.profile.activate_ios_pro("70001234567890"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-pro-subscription").count(),
            2,
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_pro")
    def test_monthly_pro_same_transaction_id_within_month_is_a_duplicate(self, *mocks):
        self.assertTrue(self.profile.activate_ios_pro("70001234567890"))
        self._backdate(10, provider="ios-pro-subscription")

        self.assertFalse(self.profile.activate_ios_pro("70001234567890"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-pro-subscription").count(),
            1,
        )

    @patch.object(Profile, "setup_premium_history")
    @patch.object(Profile, "activate_premium")
    def test_android_renewal_reusing_order_id_registers(self, *mocks):
        self.assertTrue(self.profile.activate_android_premium(order_id="GPA.1000-0000-0000-00009"))
        self._backdate(366, provider="android-subscription")

        self.assertTrue(self.profile.activate_android_premium(order_id="GPA.1000-0000-0000-00009"))
        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="android-subscription").count(),
            2,
        )

    @patch.object(Profile, "activate_premium")
    def test_setup_premium_history_keeps_same_identifier_annual_renewals(self, *mocks):
        now = datetime.datetime.now()
        for years_ago in (2, 1, 0):
            PaymentHistory.objects.create(
                user=self.user,
                payment_date=now - datetime.timedelta(days=365 * years_ago),
                payment_amount=36,
                payment_provider="ios-subscription",
                payment_identifier="90001641336864",
            )

        self.profile.setup_premium_history()

        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 3
        )
        self.assertGreater(self.profile.premium_expire, now + datetime.timedelta(days=360))

    @patch.object(Profile, "activate_premium")
    def test_setup_premium_history_still_removes_same_identifier_duplicates(self, *mocks):
        now = datetime.datetime.now()
        for days_ago in (40, 30):
            PaymentHistory.objects.create(
                user=self.user,
                payment_date=now - datetime.timedelta(days=days_ago),
                payment_amount=36,
                payment_provider="ios-subscription",
                payment_identifier="90001641336864",
            )

        self.profile.setup_premium_history()

        self.assertEqual(
            PaymentHistory.objects.filter(user=self.user, payment_provider="ios-subscription").count(), 1
        )


class Test_StripeWebhookOrdering(TestCase):
    """Stripe webhook ordering for first-time Stripe customers (apps/profile/models.py).

    RomanMSK (Sep 2026) paid for Premium Archive through Stripe Checkout but stayed
    on the trial. Stripe fired customer.subscription.created, charge.succeeded and
    customer.subscription.updated a few seconds before checkout.session.completed.
    Those three handlers look the profile up by stripe_id, which only gets stored by
    the checkout handler, so they all hit Profile.DoesNotExist and returned silently.
    The checkout handler then stored the id but never activated the tier, and the
    account sat on the trial until the six-hourly Stripe history reimport ran.
    """

    STRIPE_ID = "cus_webhookorder"

    def setUp(self):
        self.user = User.objects.create_user(
            username="webhookorder", password="password", email="webhookorder@test.com"
        )
        self.profile = self.user.profile
        # A fresh signup: on the free trial and never seen by Stripe before.
        self.profile.is_premium = True
        self.profile.is_premium_trial = True
        self.profile.stripe_id = None
        self.profile.save()
        self.archive_price = Profile.plan_to_stripe_price("archive")

    def _start_patches(self):
        # Side effects of tier activation that would otherwise hit celery/redis/mongo.
        patch("apps.profile.tasks.EmailNewPremium.delay").start()
        patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay").start()
        patch("apps.profile.models.SchedulePremiumSetup").start()
        patch("apps.reader.models.UserSubscription.queue_new_feeds").start()
        patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user").start()
        patch("apps.profile.models.MReferral.award_credit").start()
        patch.object(Profile, "retrieve_paypal_ids").start()
        patch.object(Profile, "cancel_premium_paypal").start()
        patch.object(Profile, "refund_prorated_store_payment_for_provider_switch").start()

        # Stripe as it looks right after checkout: one active archive subscription
        # and one paid $99 charge on a brand-new customer.
        plan = MagicMock()
        plan.id = self.archive_price
        plan.active = True
        subscription = MagicMock()
        subscription.plan = plan
        subscription.cancel_at = None
        charge = MagicMock()
        charge.created = int(datetime.datetime.now().timestamp())
        charge.status = "succeeded"
        charge.amount = 9900
        charge.refunded = False
        customer = MagicMock(id=self.STRIPE_ID, email=self.user.email)
        customer.stripe_id = self.STRIPE_ID
        patch("stripe.Customer.retrieve", return_value=customer).start()
        patch("stripe.Customer.list", return_value=[customer]).start()
        patch("stripe.Subscription.list", return_value=MagicMock(data=[subscription])).start()
        patch("stripe.Charge.list", return_value=MagicMock(data=[charge])).start()
        self.addCleanup(patch.stopall)

    def _event(self, obj):
        return {"data": {"object": obj}}

    def _subscription_object(self):
        return {
            "id": "sub_webhookorder",
            "customer": self.STRIPE_ID,
            "plan": {"id": self.archive_price, "active": True},
            "cancel_at": None,
            "items": {"data": []},
        }

    def _checkout_object(self):
        return {
            "customer": self.STRIPE_ID,
            "subscription": "sub_webhookorder",
            "metadata": {"newsblur_user_id": str(self.user.pk)},
        }

    def _assert_archive_active(self):
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.stripe_id, self.STRIPE_ID)
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_premium_trial)
        self.assertEqual(self.profile.active_provider, "stripe")
        self.assertTrue(self.profile.premium_renewal)
        self.assertEqual(PaymentHistory.objects.filter(user=self.user, payment_provider="stripe").count(), 1)

    def test_checkout_completed_arriving_last_still_activates_archive(self):
        """The order Stripe actually used for RomanMSK: checkout.session.completed last."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_payment_history_sync,
            stripe_signup,
            stripe_subscription_updated,
        )

        stripe_signup(None, self._event(self._subscription_object()))
        stripe_payment_history_sync(None, self._event({"customer": self.STRIPE_ID}))
        stripe_subscription_updated(None, self._event(self._subscription_object()))
        stripe_checkout_session_completed(None, self._event(self._checkout_object()))

        self._assert_archive_active()

    def test_checkout_completed_arriving_first_still_activates_archive(self):
        """The usual order keeps working and doesn't double-activate or double-record."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_payment_history_sync,
            stripe_signup,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        stripe_signup(None, self._event(self._subscription_object()))
        stripe_payment_history_sync(None, self._event({"customer": self.STRIPE_ID}))
        stripe_subscription_updated(None, self._event(self._subscription_object()))

        self._assert_archive_active()

    def test_switching_the_subscription_between_archive_and_archive_extra(self):
        """The web toggle switches a Stripe subscription's price; the update webhook moves the tier with it."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        self._assert_archive_active()
        self.assertFalse(self.profile.is_archive_extra)

        extra = dict(self._subscription_object(), plan={"id": Profile.plan_to_stripe_price("archive_extra")})
        with patch("stripe.Subscription.retrieve", return_value={"status": "active", "plan": extra["plan"]}):
            stripe_subscription_updated(None, self._event(extra))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

        live_archive = {"status": "active", "plan": {"id": self.archive_price}}
        with patch("stripe.Subscription.retrieve", return_value=live_archive):
            stripe_subscription_updated(None, self._event(self._subscription_object()))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_archive_extra)

    def test_a_late_archive_extra_event_keeps_a_downgrade_to_archive(self):
        """The mirror case: after switching back to Archive, an older Archive Extra update must not restore Extra."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        self._assert_archive_active()
        stale_extra = dict(
            self._subscription_object(), plan={"id": Profile.plan_to_stripe_price("archive_extra")}
        )

        with patch(
            "stripe.Subscription.retrieve",
            return_value={"status": "active", "plan": {"id": self.archive_price}},
        ):
            stripe_subscription_updated(None, self._event(stale_extra))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive)
        self.assertFalse(self.profile.is_archive_extra)

        # When Stripe can't be asked, an upgrade goes ahead: granting the extra hours early beats withholding them.
        with patch("stripe.Subscription.retrieve", side_effect=stripe.error.APIConnectionError("down")):
            stripe_subscription_updated(None, self._event(stale_extra))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

    def test_a_stale_archive_snapshot_does_not_undo_a_concurrent_extra_upgrade(self):
        """An Archive webhook that read the profile before an Extra upgrade landed must not take Extra away."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        stale = Profile.objects.get(pk=self.profile.pk)
        Profile.objects.filter(pk=self.profile.pk).update(is_archive_extra=True)

        with patch("apps.profile.models.Profile.objects.get", return_value=stale):
            stripe_subscription_updated(None, self._event(self._subscription_object()))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

    def test_an_event_from_a_canceled_archive_subscription_keeps_archive_extra(self):
        """A late event for an old, canceled Archive subscription after a new Archive Extra one started."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        Profile.objects.filter(pk=self.profile.pk).update(is_archive_extra=True)
        canceled_archive = {"status": "canceled", "plan": {"id": self.archive_price}}
        with patch("stripe.Subscription.retrieve", return_value=canceled_archive):
            stripe_subscription_updated(None, self._event(self._subscription_object()))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

    def test_a_late_archive_event_keeps_archive_extra(self):
        """Stripe can deliver the Archive update from before an Extra upgrade after the upgrade itself."""
        self._start_patches()
        from apps.profile.models import (
            stripe_checkout_session_completed,
            stripe_subscription_updated,
        )

        stripe_checkout_session_completed(None, self._event(self._checkout_object()))
        extra_price = Profile.plan_to_stripe_price("archive_extra")
        live_extra = {"status": "active", "plan": {"id": extra_price}}
        with patch("stripe.Subscription.retrieve", return_value=live_extra):
            stripe_subscription_updated(
                None, self._event(dict(self._subscription_object(), plan={"id": extra_price}))
            )
            stripe_subscription_updated(None, self._event(self._subscription_object()))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)

        # When Stripe can't be asked, the account keeps the tier it has rather than trusting the old event.
        with patch("stripe.Subscription.retrieve", side_effect=stripe.error.APIConnectionError("down")):
            stripe_subscription_updated(None, self._event(self._subscription_object()))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_archive_extra)


@override_settings(
    STRIPE_PRICE_TEXT_CLASSIFICATION="price_text_classifier",
    STRIPE_PRICE_IMAGE_CLASSIFICATION="price_image_classifier",
)
class Test_UsageBillingSubscriptionIsolation(TestCase):
    """The AI classifier usage billing sub must not be mistaken for a tier sub (apps/profile/models.py).

    inovatiq (Oct 2026) set up usage billing, then clicked Upgrade to Premium. The
    switch found the usage billing sub first, since a two item sub has no top level
    plan and the fallback grabbed its first metered price, and tried to swap that
    monthly item to the yearly premium price. Stripe refuses mixed intervals, the
    InvalidRequestError went uncaught, and the user saw the error page twenty times
    before paying with PayPal. The PayPal activation then canceled every Stripe sub,
    usage billing included. PROmentor (Oct 2026) hit the same 500 switching Archive
    to Pro while paying for usage billing alongside it.
    """

    STRIPE_ID = "cus_usageisolation"

    def setUp(self):
        self.user = User.objects.create_user(
            username="usageisolation", password="password", email="usageisolation@test.com"
        )
        self.profile = self.user.profile
        self.profile.stripe_id = self.STRIPE_ID
        self.profile.is_usage_billing = True
        self.profile.save()
        StripeIds.objects.create(user=self.user, stripe_id=self.STRIPE_ID)

    def _subscription(self, sub_id, prices, interval):
        """A Stripe subscription as the API returns it: no top level plan once it has two items."""
        items = [
            {
                "id": "si_%s_%s" % (sub_id, index),
                "object": "subscription_item",
                "price": {"id": price, "object": "price", "recurring": {"interval": interval}},
                "plan": {"id": price, "object": "plan", "active": True},
            }
            for index, price in enumerate(prices)
        ]
        plan = items[0]["plan"] if len(items) == 1 else None
        return stripe.Subscription.construct_from(
            {
                "id": sub_id,
                "object": "subscription",
                "customer": self.STRIPE_ID,
                "status": "active",
                "plan": plan,
                "items": {"object": "list", "data": items},
            },
            "sk_test",
        )

    def _usage_sub(self):
        return self._subscription("sub_usage", ["price_text_classifier", "price_image_classifier"], "month")

    def _tier_sub(self, plan):
        return self._subscription("sub_%s" % plan, [Profile.plan_to_stripe_price(plan)], "year")

    def _mixed_interval_error(self, *args, **kwargs):
        raise stripe.error.InvalidRequestError(
            "All prices on a subscription must have the same `recurring.interval` and "
            "`recurring.interval_count` unless flexible billing mode is enabled.",
            param=None,
        )

    # --- Upgrading with only a usage billing sub ----------------------------

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    @patch.object(Profile, "setup_premium_history")
    def test_switch_ignores_usage_billing_sub(self, mock_history, mock_customer, mock_list, mock_modify):
        """With no tier sub to switch, the switch reports failure so the view falls back to checkout."""
        mock_customer.return_value = MagicMock(id=self.STRIPE_ID)
        mock_list.return_value = MagicMock(data=[self._usage_sub()])
        mock_modify.side_effect = self._mixed_interval_error

        result = self.profile.switch_stripe_subscription("premium")

        self.assertFalse(result)
        mock_modify.assert_not_called()

    @patch("stripe.checkout.Session.create")
    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    def test_upgrade_view_sends_usage_billing_user_to_checkout(
        self, mock_customer, mock_list, mock_modify, mock_session
    ):
        """The exact request inovatiq made: a premium checkout instead of the error page."""
        mock_customer.return_value = MagicMock(id=self.STRIPE_ID)
        mock_list.return_value = MagicMock(data=[self._usage_sub()])
        mock_modify.side_effect = self._mixed_interval_error
        mock_session.return_value = MagicMock(url="https://checkout.stripe.com/c/pay/cs_test")
        client = Client()
        client.login(username="usageisolation", password="password")

        response = client.post(reverse("switch-stripe-subscription"), {"plan": "premium"})

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], "https://checkout.stripe.com/c/pay/cs_test")
        _, kwargs = mock_session.call_args
        self.assertEqual(kwargs["line_items"][0]["price"], Profile.plan_to_stripe_price("premium"))
        self.assertEqual(kwargs["customer"], self.STRIPE_ID)
        mock_modify.assert_not_called()

    # --- Switching tiers with usage billing alongside ------------------------

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    @patch.object(Profile, "setup_premium_history")
    def test_switch_changes_tier_sub_not_usage_billing_sub(
        self, mock_history, mock_customer, mock_list, mock_modify
    ):
        """PROmentor's account: Stripe lists the newer usage billing sub ahead of the Archive sub."""
        mock_customer.return_value = MagicMock(id=self.STRIPE_ID)
        archive_sub = self._tier_sub("archive")
        mock_list.return_value = MagicMock(data=[self._usage_sub(), archive_sub])

        result = self.profile.switch_stripe_subscription("pro")

        self.assertTrue(result)
        mock_modify.assert_called_once()
        args, kwargs = mock_modify.call_args
        self.assertEqual(args[0], archive_sub.id)
        self.assertEqual(kwargs["items"][0]["id"], archive_sub["items"].data[0].id)
        self.assertEqual(kwargs["items"][0]["price"], Profile.plan_to_stripe_price("pro"))

    @patch("apps.profile.tasks.EmailNewPremiumPro.delay")
    @patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay")
    @patch("apps.profile.models.SchedulePremiumSetup")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    @patch.object(Profile, "retrieve_stripe_ids")
    @patch.object(Profile, "retrieve_paypal_ids")
    @patch("stripe.Charge.list", return_value=MagicMock(data=[]))
    @patch("stripe.Subscription.list")
    @patch("stripe.Customer.retrieve")
    def test_history_sync_reads_the_tier_sub_behind_a_newer_usage_billing_sub(
        self, mock_retrieve, mock_list, *mocks
    ):
        """An Archive subscriber switched to Pro, and Stripe lists the newer usage billing sub first."""
        Profile.objects.filter(pk=self.profile.pk).update(is_premium=True, is_archive=True)
        mock_retrieve.return_value = MagicMock(id=self.STRIPE_ID)
        pro_sub = self._tier_sub("pro")
        pro_sub["cancel_at"] = None
        usage_sub = self._usage_sub()
        usage_sub["cancel_at"] = None
        mock_list.return_value = MagicMock(data=[usage_sub, pro_sub])

        Profile.objects.get(pk=self.profile.pk).setup_premium_history()

        profile = Profile.objects.get(pk=self.profile.pk)
        self.assertTrue(profile.is_pro)
        self.assertEqual((profile.active_provider, profile.premium_renewal), ("stripe", True))

        # Turning off the Pro renewal turns off the account's, though usage billing still renews.
        pro_sub["cancel_at"] = 1900000000
        profile.setup_premium_history()
        self.assertFalse(Profile.objects.get(pk=self.profile.pk).premium_renewal)

    # --- Canceling Stripe ----------------------------------------------------

    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch("stripe.Customer.retrieve")
    def test_cancel_premium_stripe_keeps_usage_billing_sub(self, mock_retrieve, mock_list, mock_modify):
        """Switching to PayPal, refunding, or canceling renewal only stops the tier sub."""
        mock_retrieve.return_value = MagicMock(id=self.STRIPE_ID)
        premium_sub = self._tier_sub("premium")
        mock_list.return_value = MagicMock(data=[self._usage_sub(), premium_sub])

        self.assertTrue(self.profile.cancel_premium_stripe())

        mock_modify.assert_called_once_with(premium_sub.id, cancel_at_period_end=True)

    @patch.object(Profile, "archive_deleted_user", return_value=None)
    @patch.object(Profile, "cancel_premium_paypal")
    @patch.object(Profile, "setup_premium_history")
    @patch("stripe.Subscription.modify")
    @patch("stripe.Subscription.list")
    @patch("stripe.Customer.retrieve")
    def test_account_deletion_cancels_usage_billing_sub(
        self, mock_retrieve, mock_list, mock_modify, mock_history, mock_paypal, mock_archive
    ):
        """A deleted account has nothing left to classify, so usage billing stops with everything else."""
        mock_retrieve.return_value = MagicMock(id=self.STRIPE_ID)
        usage_sub = self._usage_sub()
        premium_sub = self._tier_sub("premium")
        mock_list.return_value = MagicMock(data=[usage_sub, premium_sub])

        self.profile.delete_user(confirm=True)

        self.assertCountEqual(
            mock_modify.call_args_list,
            [
                call(usage_sub.id, cancel_at_period_end=True),
                call(premium_sub.id, cancel_at_period_end=True),
            ],
        )

    # --- Reactivating --------------------------------------------------------

    @patch("stripe.Subscription.create")
    @patch("stripe.Customer.modify")
    @patch("stripe.PaymentMethod.list")
    @patch("stripe.Subscription.list")
    @patch.object(Profile, "stripe_customer")
    def test_reactivate_ignores_usage_billing_sub(
        self, mock_customer, mock_list, mock_payment_methods, mock_customer_modify, mock_create
    ):
        """An active usage billing sub is not an active Premium sub, so reactivation still creates one."""
        mock_customer.return_value = MagicMock(id=self.STRIPE_ID)
        mock_list.return_value = MagicMock(data=[self._usage_sub()])
        mock_payment_methods.return_value = MagicMock(data=[MagicMock(id="pm_test")])
        mock_create.return_value = MagicMock(id="sub_reactivated")

        result = self.profile.reactivate_stripe_subscription("premium")

        self.assertEqual(result, "sub_reactivated")
        _, kwargs = mock_create.call_args
        self.assertEqual(kwargs["items"], [{"price": Profile.plan_to_stripe_price("premium")}])


AI_CREDIT_SETTINGS = dict(
    AI_CREDITS_USAGE_BILLING=True,
    STRIPE_PRICE_TEXT_CLASSIFICATION="price_text_classifier",
    STRIPE_PRICE_IMAGE_CLASSIFICATION="price_image_classifier",
)


@override_settings(**AI_CREDIT_SETTINGS)
class Test_ProfileCanonicalAIFilters(TestCase):
    """Profile.canonical() is the user_profile the iOS and Android apps load from
    /reader/feeds. can_use_ai_classifiers and ai_credits tell them whether AI filters run on
    the account and how much of the month's AI credits are left (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="canonicalai", password="password", email="canonicalai@test.com"
        )
        self.profile = self.user.profile

    def payload(self):
        return json.decode(json.encode(Profile.objects.get(pk=self.profile.pk)))

    def test_ai_filters_run_on_every_plan_with_credits_and_on_usage_billing(self):
        for flags, expected in (
            ({}, False),
            ({"is_premium": True}, True),
            ({"is_usage_billing": True, "stripe_id": "cus_canonical"}, True),
            ({"is_usage_billing": True, "stripe_id": None}, False),
        ):
            values = dict(
                is_premium=False, is_archive=False, is_pro=False, is_usage_billing=False, stripe_id=None
            )
            values.update(flags)
            Profile.objects.filter(pk=self.profile.pk).update(**values)
            payload = self.payload()
            self.assertIs(payload["can_use_ai_classifiers"], expected, flags)
            self.assertIs(payload["ai_credits"]["is_paused"], not expected, flags)

    def test_released_apps_still_see_usage_billing_and_its_limit(self):
        Profile.objects.filter(pk=self.profile.pk).update(
            is_premium=True, is_usage_billing=True, stripe_id="cus_canonical", usage_billing_limit="25.50"
        )

        payload = self.payload()

        self.assertIs(payload["is_usage_billing"], True)
        self.assertIs(payload["ai_credits"]["is_usage_billing"], True)
        self.assertEqual(payload["usage_billing_limit"], 25.5)


@override_settings(**AI_CREDIT_SETTINGS)
class Test_UsageBillingWebhooks(TestCase):
    """Stripe webhooks and views that turn usage billing for AI credits on and off
    (apps/profile/models.py, apps/profile/views.py)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="usagehooks", password="password", email="hooks@test.com"
        )
        self.profile = self.user.profile
        self.client = Client()
        self.client.login(username="usagehooks", password="password")

    @patch("stripe.Customer.modify")
    @patch("stripe.SetupIntent.retrieve")
    def test_checkout_saves_the_card_and_turns_usage_billing_on(self, retrieve_setup_intent, modify_customer):
        from apps.profile.models import stripe_checkout_session_completed

        retrieve_setup_intent.return_value = MagicMock(payment_method="pm_saved")
        stripe_checkout_session_completed(
            None,
            full_json={
                "data": {
                    "object": {
                        "metadata": {"newsblur_user_id": str(self.user.pk), "purpose": "usage_billing"},
                        "customer": "cus_hooks",
                        "setup_intent": "seti_hooks",
                    }
                }
            },
        )

        profile = Profile.objects.get(pk=self.profile.pk)
        self.assertTrue(profile.is_usage_billing)
        self.assertEqual(profile.stripe_id, "cus_hooks")
        modify_customer.assert_called_once_with(
            "cus_hooks", invoice_settings={"default_payment_method": "pm_saved"}
        )

    def test_a_failed_ai_credits_invoice_turns_usage_billing_off(self):
        from apps.profile.models import stripe_usage_billing_invoice_failed

        Profile.objects.filter(pk=self.profile.pk).update(is_usage_billing=True, stripe_id="cus_hooks")
        invoice = {"id": "in_hooks", "customer": "cus_hooks", "amount_due": 150}
        with patch("apps.profile.tasks.EmailStaffNotification.delay") as staff:
            stripe_usage_billing_invoice_failed(
                None, full_json={"data": {"object": dict(invoice, metadata={})}}
            )
            self.assertTrue(
                Profile.objects.get(pk=self.profile.pk).is_usage_billing, "A tier invoice isn't one"
            )

            stripe_usage_billing_invoice_failed(
                None, full_json={"data": {"object": dict(invoice, metadata={"purpose": "ai_credits"})}}
            )
        self.assertFalse(Profile.objects.get(pk=self.profile.pk).is_usage_billing)
        staff.assert_called_once()

    def test_turning_usage_billing_off_charges_what_is_past_the_minimum(self):
        """Turning it off charges what's past the plan now, but never under $5."""
        from apps.analyzer import ai_credits
        from apps.analyzer.test_ai_credits import (
            FakeStripeInvoices,
            isolate_ai_credits,
            spend_credits,
        )

        isolate_ai_credits(self)
        Profile.objects.filter(pk=self.profile.pk).update(is_premium=True, is_archive=False, is_pro=False)
        included = ai_credits.monthly_credits(Profile.objects.get(pk=self.profile.pk))
        # Premium's credits, then 300 past them ($3.00), then 250 more ($5.50 total).
        for credits, charged in ((included + 300, []), (250, [550])):
            Profile.objects.filter(pk=self.profile.pk).update(is_usage_billing=True, stripe_id="cus_hooks")
            spend_credits(self.user.pk, credits)
            with FakeStripeInvoices().installed() as invoices:
                response = json.decode(self.client.post(reverse("cancel-usage-billing")).content)
            self.assertEqual(invoices.charged, charged, credits)
            self.assertFalse(response["ai_credits"]["is_usage_billing"])
            self.assertFalse(Profile.objects.get(pk=self.profile.pk).is_usage_billing)

    def test_usage_billing_stays_on_when_stripe_cant_charge_what_is_due(self):
        """Otherwise the credits due would never be charged: the monthly charge only charges
        readers with usage billing on."""
        from apps.analyzer import ai_credits
        from apps.analyzer.test_ai_credits import (
            FakeStripeInvoices,
            isolate_ai_credits,
            spend_credits,
        )

        isolate_ai_credits(self)
        Profile.objects.filter(pk=self.profile.pk).update(
            is_premium=True, is_archive=False, is_pro=False, is_usage_billing=True, stripe_id="cus_hooks"
        )
        included = ai_credits.monthly_credits(Profile.objects.get(pk=self.profile.pk))
        spend_credits(self.user.pk, included + 550)
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_create = True
            response = json.decode(self.client.post(reverse("cancel-usage-billing")).content)

        self.assertEqual(response["code"], -1)
        self.assertTrue(Profile.objects.get(pk=self.profile.pk).is_usage_billing)
        self.assertEqual(response["ai_credits"]["unbilled_usd"], 5.5)

    def test_usage_billing_stays_on_while_an_invoice_stripe_couldnt_answer_about_is_pending(self):
        """The invoice's line failed and Stripe couldn't be asked about the draft, so the credits
        wait on that invoice rather than in the unbilled ones. Usage billing stays on until a
        charge settles it."""
        from apps.analyzer import ai_credits
        from apps.analyzer.test_ai_credits import (
            FakeStripeInvoices,
            isolate_ai_credits,
            spend_credits,
        )

        isolate_ai_credits(self)
        Profile.objects.filter(pk=self.profile.pk).update(
            is_premium=True, is_archive=False, is_pro=False, is_usage_billing=True, stripe_id="cus_hooks"
        )
        included = ai_credits.monthly_credits(Profile.objects.get(pk=self.profile.pk))
        spend_credits(self.user.pk, included + 550)
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.fail_retrieve = 1
            response = json.decode(self.client.post(reverse("cancel-usage-billing")).content)

        self.assertEqual(response["code"], -1)
        self.assertIn("Stripe", response["message"])
        self.assertTrue(Profile.objects.get(pk=self.profile.pk).is_usage_billing)
        self.assertEqual(invoices.charged, [])

    def test_turning_usage_billing_off_settles_a_draft_stripe_deleted_with_the_answer_lost(self):
        """Stripe saying the pending invoice doesn't exist settles it, so turning usage billing off
        charges its credits once and goes through instead of waiting on it."""
        from apps.analyzer import ai_credits
        from apps.analyzer.test_ai_credits import (
            FakeStripeInvoices,
            isolate_ai_credits,
            spend_credits,
        )

        isolate_ai_credits(self)
        Profile.objects.filter(pk=self.profile.pk).update(
            is_premium=True, is_archive=False, is_pro=False, is_usage_billing=True, stripe_id="cus_hooks"
        )
        included = ai_credits.monthly_credits(Profile.objects.get(pk=self.profile.pk))
        spend_credits(self.user.pk, included + 550)
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.lose_delete_response = True
            refused = json.decode(self.client.post(reverse("cancel-usage-billing")).content)
            response = json.decode(self.client.post(reverse("cancel-usage-billing")).content)

        profile = Profile.objects.get(pk=self.profile.pk)
        self.assertEqual(refused["code"], -1)
        self.assertEqual(response["code"], 0)
        self.assertEqual(invoices.charged, [550])
        self.assertFalse(ai_credits.has_pending_invoices(profile))
        self.assertFalse(profile.is_usage_billing)

    def test_a_monthly_limit_has_to_be_a_positive_amount(self):
        for value in ("-5", "0", "NaN", "Infinity", "five", "20000"):
            response = json.decode(
                self.client.post(reverse("save-usage-billing-limit"), {"limit": value}).content
            )
            self.assertEqual(response["code"], -1, value)
        self.assertIsNone(Profile.objects.get(pk=self.profile.pk).usage_billing_limit)

        response = json.decode(
            self.client.post(reverse("save-usage-billing-limit"), {"limit": "$7.5"}).content
        )
        self.assertEqual(response["limit"], 7.5)
        response = json.decode(self.client.post(reverse("save-usage-billing-limit"), {"limit": ""}).content)
        self.assertIsNone(Profile.objects.get(pk=self.profile.pk).usage_billing_limit)


@override_settings(**AI_CREDIT_SETTINGS)
class Test_UsageBillingAppMode(TestCase):
    """The iOS and Android apps post a platform to setup_usage_billing and
    manage_usage_billing and get the Stripe URL back as JSON, then open it in an
    in-app browser. Stripe returns that browser to usage_billing_app_return, which
    hands off to the app's fixed scheme (apps/profile/views.py)."""

    STRIPE_ID = "cus_usageappmode"
    CHECKOUT_URL = "https://checkout.stripe.com/c/pay/cs_test_app"
    PORTAL_URL = "https://billing.stripe.com/p/session/test_app"

    def setUp(self):
        self.user = User.objects.create_user(
            username="usageappmode", password="password", email="usageappmode@test.com"
        )
        self.profile = self.user.profile
        self.profile.stripe_id = self.STRIPE_ID
        self.profile.save()
        self.client = Client()
        self.client.login(username="usageappmode", password="password")
        self.domain = Site.objects.get_current().domain

    def _app_return_url(self, platform, status):
        return "https://%s%s?platform=%s&status=%s" % (
            self.domain,
            reverse("usage-billing-app-return"),
            platform,
            status,
        )

    # --- Setting up usage billing --------------------------------------------

    @patch("stripe.checkout.Session.create")
    def test_app_setup_returns_checkout_url_for_saving_a_card(self, mock_session):
        mock_session.return_value = MagicMock(url=self.CHECKOUT_URL)

        response = self.client.post(reverse("setup-usage-billing"), {"platform": "ios"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.decode(response.content), {"code": 0, "url": self.CHECKOUT_URL})
        _, kwargs = mock_session.call_args
        self.assertEqual(kwargs["mode"], "setup")
        self.assertEqual(kwargs["success_url"], self._app_return_url("ios", "setup_complete"))
        self.assertEqual(kwargs["cancel_url"], self._app_return_url("ios", "cancelled"))
        self.assertEqual(kwargs["metadata"], {"newsblur_user_id": self.user.pk, "purpose": "usage_billing"})
        self.assertEqual(kwargs["customer"], self.STRIPE_ID)

    @patch("stripe.checkout.Session.create")
    @patch("stripe.Customer.create")
    def test_a_reader_without_a_stripe_customer_gets_one_to_save_the_card_to(
        self, mock_customer, mock_session
    ):
        """Checkout's setup mode saves a card to an existing customer."""
        self.profile.stripe_id = None
        self.profile.save()
        mock_customer.return_value = MagicMock(id="cus_new")
        mock_session.return_value = MagicMock(url=self.CHECKOUT_URL)

        self.client.post(reverse("setup-usage-billing"), {"platform": "ios"})

        self.assertEqual(Profile.objects.get(pk=self.profile.pk).stripe_id, "cus_new")
        self.assertEqual(mock_session.call_args.kwargs["customer"], "cus_new")

    @patch("stripe.checkout.Session.create")
    def test_app_setup_already_active(self, mock_session):
        """A reader with usage billing on doesn't save a second card through checkout."""
        self.profile.is_usage_billing = True
        self.profile.save()

        response = self.client.post(reverse("setup-usage-billing"), {"platform": "android"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.decode(response.content), {"code": 0, "already_active": True})
        mock_session.assert_not_called()

    @override_settings(AI_CREDITS_USAGE_BILLING=False)
    @patch("stripe.checkout.Session.create")
    def test_app_setup_without_usage_billing_returns_error(self, mock_session):
        response = self.client.post(reverse("setup-usage-billing"), {"platform": "ios"})

        self.assertEqual(response.status_code, 200)
        content = json.decode(response.content)
        self.assertEqual(content["code"], -1)
        self.assertTrue(content["message"])
        self.assertNotIn("url", content)
        mock_session.assert_not_called()

    @patch("stripe.checkout.Session.create")
    def test_app_setup_stripe_failure_returns_error(self, mock_session):
        mock_session.side_effect = stripe.error.APIConnectionError("Stripe is down")

        response = self.client.post(reverse("setup-usage-billing"), {"platform": "ios"})

        self.assertEqual(response.status_code, 200)
        content = json.decode(response.content)
        self.assertEqual(content["code"], -1)
        self.assertTrue(content["message"])

    def test_app_setup_logged_out_returns_json_403(self):
        """An expired app session gets JSON, not a redirect to the login page."""
        response = Client().post(reverse("setup-usage-billing"), {"platform": "ios"})

        self.assertEqual(response.status_code, 403)
        self.assertEqual(json.decode(response.content)["code"], -1)

    def test_web_setup_logged_out_still_redirects_to_login(self):
        response = Client().post(reverse("setup-usage-billing"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(settings.LOGIN_URL, response["Location"])

    @patch("stripe.checkout.Session.create")
    def test_web_setup_redirects_to_checkout(self, mock_session):
        mock_session.return_value = MagicMock(url=self.CHECKOUT_URL)

        response = self.client.post(reverse("setup-usage-billing"))

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], self.CHECKOUT_URL)
        _, kwargs = mock_session.call_args
        index_url = "https://%s%s" % (self.domain, reverse("index"))
        self.assertEqual(kwargs["success_url"], index_url + "?next=ai_credits&usage_billing=setup_complete")
        self.assertEqual(kwargs["cancel_url"], index_url + "?next=ai_credits")

    @patch("stripe.checkout.Session.create")
    def test_unknown_platform_gets_the_web_redirect(self, mock_session):
        """Only the fixed app platforms switch to JSON; anything else is the web flow."""
        mock_session.return_value = MagicMock(url=self.CHECKOUT_URL)

        response = self.client.post(reverse("setup-usage-billing"), {"platform": "https://evil.example"})

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], self.CHECKOUT_URL)
        _, kwargs = mock_session.call_args
        self.assertNotIn("evil", kwargs["success_url"])

    # --- Managing usage billing ----------------------------------------------

    @patch("stripe.billing_portal.Session.create")
    def test_app_manage_returns_portal_url(self, mock_portal):
        mock_portal.return_value = MagicMock(url=self.PORTAL_URL)

        response = self.client.post(reverse("manage-usage-billing"), {"platform": "android-alpha"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.decode(response.content), {"code": 0, "url": self.PORTAL_URL})
        mock_portal.assert_called_once_with(
            customer=self.STRIPE_ID,
            return_url=self._app_return_url("android-alpha", "portal_return"),
        )

    @patch("stripe.billing_portal.Session.create")
    def test_app_manage_without_stripe_id_returns_error(self, mock_portal):
        self.profile.stripe_id = None
        self.profile.save()

        response = self.client.post(reverse("manage-usage-billing"), {"platform": "ios"})

        self.assertEqual(response.status_code, 200)
        content = json.decode(response.content)
        self.assertEqual(content["code"], -1)
        self.assertTrue(content["message"])
        mock_portal.assert_not_called()

    @patch("stripe.billing_portal.Session.create")
    def test_web_manage_still_redirects_to_portal(self, mock_portal):
        mock_portal.return_value = MagicMock(url=self.PORTAL_URL)

        response = self.client.post(reverse("manage-usage-billing"))

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], self.PORTAL_URL)
        mock_portal.assert_called_once_with(
            customer=self.STRIPE_ID,
            return_url="https://%s%s?next=ai_credits" % (self.domain, reverse("index")),
        )

    # --- Returning from Stripe to the app ------------------------------------

    def test_app_return_redirects_to_each_platform_scheme(self):
        """The in-app browser has no NewsBlur session, so this works logged out."""
        schemes = {
            "ios": "newsblur-auth",
            "android": "newsblur-auth-android",
            "android-alpha": "newsblur-auth-android-alpha",
        }
        for platform, scheme in schemes.items():
            for status in ("setup_complete", "cancelled", "portal_return"):
                with self.subTest(platform=platform, status=status):
                    response = Client().get(
                        reverse("usage-billing-app-return"), {"platform": platform, "status": status}
                    )

                    self.assertEqual(response.status_code, 302)
                    self.assertEqual(response["Location"], "%s://usage-billing?status=%s" % (scheme, status))

    def test_app_return_rejects_unknown_platform_or_status(self):
        for params in (
            {"platform": "evil", "status": "setup_complete"},
            {"platform": "javascript", "status": "cancelled"},
            {"platform": "ios", "status": "https://evil.example"},
            {"platform": "ios"},
            {"status": "setup_complete"},
            {},
        ):
            with self.subTest(params=params):
                response = Client().get(reverse("usage-billing-app-return"), params)

                self.assertEqual(response.status_code, 302)
                self.assertEqual(response["Location"], reverse("index"))


class Test_StaffPremiumUpgradeEmail(TestCase):
    """The staff notification sent on every paid upgrade (send_staff_premium_upgrade_email, apps/profile/models.py)."""

    def setUp(self):
        from django.core import mail

        from apps.listen.models import MListenDaily

        mail.outbox = []
        MListenDaily.drop_collection()
        self.user = User.objects.create_user(
            username="staffupgrade", password="password", email="staffupgrade@test.com"
        )
        self.profile = self.user.profile
        self.profile.is_premium = True
        self.profile.is_pro = True
        self.profile.last_seen_on = datetime.datetime.now()
        self.profile.save()

    def _listened(self, days_ago, listen_seconds, story_hash):
        from apps.listen.models import MListenDaily

        day = datetime.datetime.utcnow() - datetime.timedelta(days=days_ago)
        MListenDaily.objects.create(
            user_id=self.user.pk,
            date=day.strftime("%Y-%m-%d"),
            story_hash=story_hash,
            feed_id=1,
            audio_seconds=listen_seconds,
            listen_seconds=listen_seconds,
        )

    def test_minutes_listened_past_week_and_all_time(self):
        from django.core import mail

        # 10 minutes last month only counts toward all time; 5 minutes today counts toward both.
        self._listened(days_ago=30, listen_seconds=600, story_hash="1:old")
        self._listened(days_ago=0, listen_seconds=300, story_hash="1:new")

        self.profile.send_staff_premium_upgrade_email(tier="pro", previous_tier="premium")

        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertIn("Premium → Premium Pro", msg.subject)
        self.assertIn("Listened:      5 min past week, 15 min all time", msg.body)
        html = msg.alternatives[0][0]
        self.assertIn("Minutes listened", html)
        self.assertIn("<strong>5</strong> past week, 15 all time", html)

    def test_minutes_listened_are_zero_for_a_user_who_never_listened(self):
        from django.core import mail

        self.profile.send_staff_premium_upgrade_email(tier="pro", previous_tier="premium")

        msg = mail.outbox[0]
        self.assertIn("Listened:      0 min past week, 0 min all time", msg.body)
        self.assertIn("<strong>0</strong> past week, 0 all time", msg.alternatives[0][0])


class Test_DefaultSiteDomain(TestCase):
    """New self-hosted installs take their Site domain from NEWSBLUR_URL (apps/profile/apps.py)."""

    def setUp(self):
        self.site = Site.objects.get(pk=settings.SITE_ID)

    @override_settings(NEWSBLUR_URL="https://news.example.org:8443")
    def test_migrate_replaces_django_placeholder_domain(self):
        self.site.domain = "example.com"
        self.site.save()

        call_command("migrate", verbosity=0)

        photo_url = MSocialProfile(user_id=1).email_photo_url
        self.assertEqual(
            photo_url, "https://news.example.org:8443/media/img/reader/default_profile_photo.png"
        )

    @override_settings(NEWSBLUR_URL="https://news.example.org")
    def test_migrate_keeps_a_domain_already_set(self):
        self.site.domain = "reader.mydomain.net"
        self.site.save()

        call_command("migrate", verbosity=0)

        self.assertEqual(Site.objects.get(pk=settings.SITE_ID).domain, "reader.mydomain.net")


class Test_AccountLogout(TestCase):
    """GET /account/logout (newsblur_web/urls.py) ends the session and returns to the homepage."""

    def test_account_logout_ends_the_session(self):
        user = User.objects.create_user(username="account_logout", password="password")
        self.client.force_login(user)

        response = self.client.get("/account/logout")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/")
        self.assertNotIn("_auth_user_id", self.client.session)


class Test_StripeWebhookSignature(TestCase):
    """vendor/zebra/views.py acts on a Stripe event only once its Stripe-Signature header matches the endpoint's
    secret, settings.STRIPE_WEBHOOK_SECRET."""

    SECRET = "whsec_newsblur_test"

    def setUp(self):
        self.user = User.objects.create_user(username="webhooksigned", email="webhooksigned@test.com")
        # test_profile.py: the usage billing checkout saves a card, which becomes the customer's default for
        # invoices (apps/profile/models.py stripe_checkout_session_completed).
        for call_to_stripe in ("stripe.SetupIntent.retrieve", "stripe.Customer.modify"):
            stand_in = patch(call_to_stripe)
            stand_in.start()
            self.addCleanup(stand_in.stop)
        self.body = json.encode(
            {
                "type": "checkout.session.completed",
                "data": {
                    "object": {
                        "customer": "cus_webhooksigned",
                        "mode": "setup",
                        "setup_intent": "seti_usage",
                        "metadata": {"newsblur_user_id": str(self.user.pk), "purpose": "usage_billing"},
                    }
                },
            }
        )

    def signature(self, secret, body=None):
        timestamp = int(time.time())
        signed = ("%d.%s" % (timestamp, body or self.body)).encode()
        return "t=%d,v1=%s" % (timestamp, hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest())

    def deliver(self, signature=None):
        headers = {"HTTP_USER_AGENT": "Stripe/1.0 (+https://stripe.com/docs/webhooks)"}
        if signature:
            headers["HTTP_STRIPE_SIGNATURE"] = signature
        response = Client().post(
            reverse("zebra:webhooks_v2"), self.body, content_type="application/json", **headers
        )
        return response.status_code, Profile.objects.get(user=self.user).is_usage_billing

    @override_settings(STRIPE_WEBHOOK_SECRET=SECRET)
    def test_only_an_event_stripe_signed_is_acted_on(self):
        self.assertEqual(self.deliver(), (400, False))
        self.assertEqual(self.deliver(self.signature("whsec_someone_else")), (400, False))
        self.assertEqual(
            self.deliver(self.signature(self.SECRET, body=self.body.replace("usage", "other"))), (400, False)
        )

        self.assertEqual(self.deliver(self.signature(self.SECRET)), (200, True))

    def test_without_a_secret_events_are_acted_on_and_each_is_reported_outside_development(self):
        with patch("utils.log.error") as report:
            # Development and tests say nothing.
            self.assertEqual(self.deliver(), (200, True))
            self.assertFalse(report.called)

            with self.settings(DEBUG=False, TEST_DEBUG=False):
                for _ in range(2):
                    self.assertEqual(self.deliver()[0], 200)

        self.assertEqual(report.call_count, 2)
        self.assertNotIn("cus_webhooksigned", str(report.call_args_list))


class Test_PaypalWebhookSignature(TestCase):
    """apps/profile/views.py paypal_webhooks acts on a notification only once PayPal verifies it sent it to the
    webhook settings.PAYPAL_WEBHOOK_ID names, and acts on it as sent while that setting is empty."""

    WEBHOOK_ID = "WH-NEWSBLUR-TEST"

    def setUp(self):
        self.user = User.objects.create_user(username="paypalsigned", email="paypalsigned@test.com")
        self.event = {
            "id": "WH-EVENT-1",
            "event_type": "BILLING.SUBSCRIPTION.CREATED",
            "resource": {"id": "I-SIGNED", "status": "APPROVAL_PENDING", "custom_id": str(self.user.pk)},
        }
        api = MagicMock()
        api.post.side_effect = self.verify
        api_patcher = patch("paypalrestsdk.Api", return_value=api)
        api_patcher.start()
        self.addCleanup(api_patcher.stop)

    def signature(self, webhook_id, event):
        return hashlib.sha256(("%s|%s" % (webhook_id, json.encode(event))).encode()).hexdigest()

    def verify(self, url, data):
        """PayPal's verify-webhook-signature: SUCCESS only for the signature PayPal made for this event and this
        webhook."""
        if url != "/v1/notifications/verify-webhook-signature":
            raise AssertionError("PayPal has no POST %s" % url)
        signed = data["transmission_sig"] == self.signature(data["webhook_id"], data["webhook_event"])
        return {"verification_status": "SUCCESS" if signed else "FAILURE"}

    def deliver(self, signature=None, event=None):
        headers = {}
        if signature:
            headers = {
                "HTTP_PAYPAL_TRANSMISSION_ID": "8f9a2e10-transmission",
                "HTTP_PAYPAL_TRANSMISSION_TIME": "2026-11-27T08:00:00Z",
                "HTTP_PAYPAL_TRANSMISSION_SIG": signature,
                "HTTP_PAYPAL_CERT_URL": "https://api.paypal.com/v1/notifications/certs/CERT-1",
                "HTTP_PAYPAL_AUTH_ALGO": "SHA256withRSA",
            }
        response = Client().post(
            reverse("paypal-webhooks"),
            json.encode(event or self.event),
            content_type="application/json",
            **headers,
        )
        return response.status_code, self.user.paypal_ids.exists()

    @override_settings(PAYPAL_WEBHOOK_ID=WEBHOOK_ID)
    def test_only_a_notification_paypal_verifies_is_acted_on(self):
        self.assertEqual(self.deliver(), (400, False))
        self.assertEqual(self.deliver(self.signature("WH-SOMEONE-ELSE", self.event)), (400, False))
        changed = dict(self.event, resource=dict(self.event["resource"], id="I-CHANGED"))
        self.assertEqual(
            self.deliver(self.signature(self.WEBHOOK_ID, self.event), event=changed), (400, False)
        )

        self.assertEqual(self.deliver(self.signature(self.WEBHOOK_ID, self.event)), (200, True))

    def test_without_a_webhook_id_notifications_are_acted_on_and_each_is_reported_outside_development(self):
        with patch("utils.log.error") as report:
            # Development and tests say nothing.
            self.assertEqual(self.deliver(), (200, True))
            self.assertFalse(report.called)

            with self.settings(DEBUG=False, TEST_DEBUG=False):
                for subscription_id in ("I-SECOND", "I-THIRD"):
                    event = dict(self.event, resource=dict(self.event["resource"], id=subscription_id))
                    self.assertEqual(self.deliver(event=event)[0], 200)

        self.assertEqual(self.user.paypal_ids.count(), 3)
        self.assertEqual(report.call_count, 2)
        self.assertNotIn("I-THIRD", str(report.call_args_list))


class Test_PaypalIpnVerification(TestCase):
    """apps/profile/models.py acts on a PayPal IPN only once PayPal's postback verifies it, even when
    django-paypal flags it for another reason. A notice PayPal doesn't verify attaches no subscription to an
    account and starts no plan, then or at a later sync."""

    def setUp(self):
        self.user = User.objects.create_user(username="ipnreader", email="ipnreader@test.com")
        Profile.objects.filter(user=self.user).update(
            is_premium=False, is_premium_trial=False, premium_expire=None
        )
        # test_profile.py: when today's payment was made. PayPal's API gives a payment's time in UTC and its IPN gives
        # it in Pacific time, and both name this one moment, whatever the time of day the test runs.
        self.paid_at = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        api = MagicMock()
        api.get.side_effect = self.paypal_get
        for patcher in (
            patch.object(Profile, "paypal_api", return_value=api),
            patch("apps.profile.tasks.EmailNewPremium.delay"),
            patch("apps.profile.models.SchedulePremiumSetup"),
            patch("apps.reader.models.UserSubscription.queue_new_feeds"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def paypal_get(self, path):
        """PayPal's record of I-PAID, a Premium subscription someone paid for today."""
        if path == "/v1/billing/subscriptions/I-PAID?fields=plan":
            return {"status": "ACTIVE", "plan_id": Profile.plan_to_paypal_plan_id("premium")}
        if path.startswith("/v1/billing/subscriptions/I-PAID/transactions"):
            return {
                "transactions": [
                    {
                        "time": self.paid_at.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                        "status": "COMPLETED",
                        "amount_with_breakdown": {"gross_amount": {"value": "36.00"}},
                    }
                ]
            }
        raise AssertionError("Unexpected PayPal API path: %s" % path)

    def deliver(self, postback, txn_id, days_ago=0, amount="36.00", payment_status="Completed"):
        """A subscription payment IPN for I-PAID naming this account, paid days_ago, whose postback PayPal answers
        with postback."""
        from paypal.standard.ipn.models import PayPalIPN

        paid_at = (self.paid_at - datetime.timedelta(days=days_ago)).astimezone(pytz.timezone("US/Pacific"))
        with patch.object(PayPalIPN, "_postback", return_value=postback):
            Client().post(
                reverse("paypal-ipn"),
                urlencode(
                    {
                        "txn_type": "subscr_payment",
                        "txn_id": txn_id,
                        "subscr_id": "I-PAID",
                        "custom": self.user.username,
                        "payer_email": self.user.email,
                        "payment_status": payment_status,
                        "payment_date": paid_at.strftime("%H:%M:%S %b %d, %Y ") + paid_at.tzname(),
                        "mc_gross": amount,
                        "payment_gross": amount,
                        "mc_currency": "USD",
                        "charset": "utf-8",
                    }
                ),
                content_type="application/x-www-form-urlencoded",
            )

    def attached(self):
        profile = Profile.objects.get(user=self.user)
        return profile.paypal_sub_id, self.user.paypal_ids.exists(), profile.is_premium

    def payments(self):
        return sorted(PaymentHistory.objects.filter(user=self.user).values_list("payment_amount", flat=True))

    def test_only_a_notice_paypal_verifies_attaches_a_subscription_or_starts_a_plan(self):
        self.deliver(b"INVALID", "TX-1")
        self.assertEqual(self.attached(), (None, False, False))

        # A sync for any other reason doesn't pick it up from the stored notice either.
        Profile.objects.get(user=self.user).setup_premium_history()
        self.assertEqual(self.attached(), (None, False, False))
        self.assertEqual(self.payments(), [])

        self.deliver(b"VERIFIED", "TX-2")
        self.assertEqual(self.attached(), ("I-PAID", True, True))
        self.assertEqual(self.payments(), [36])

        # On an account PayPal bills, a payment notice PayPal doesn't verify adds no payment.
        self.deliver(b"INVALID", "TX-3", days_ago=30, amount="299.00")
        Profile.objects.get(user=self.user).setup_premium_history()
        self.assertEqual(self.payments(), [36])

    def test_a_resent_notice_paypal_verifies_records_its_payment_though_its_txn_id_is_stored(self):
        from paypal.standard.ipn.models import PayPalIPN

        # The first delivery is stored, then fails before its payment is recorded, so PayPal sends it again.
        unreachable = ConnectionError("PayPal unreachable")
        with patch.object(Profile, "setup_premium_history", side_effect=unreachable):
            with self.assertRaises(ConnectionError):
                self.deliver(b"VERIFIED", "TX-1")
        self.assertEqual(self.payments(), [])

        self.deliver(b"VERIFIED", "TX-1")

        self.assertIn("Duplicate txn_id", PayPalIPN.objects.get(txn_id="TX-1", flag=True).flag_info)
        self.assertEqual(self.attached(), ("I-PAID", True, True))
        self.assertEqual(self.payments(), [36])

    def test_a_notice_paypal_verifies_with_a_payment_status_django_paypal_lacks_records_its_payment(self):
        from paypal.standard.ipn.models import PayPalIPN

        self.deliver(b"VERIFIED", "TX-1", days_ago=30, payment_status="In-Progress")

        self.assertIn("Invalid payment_status", PayPalIPN.objects.get(txn_id="TX-1").flag_info)
        self.assertEqual(self.attached(), ("I-PAID", True, True))
        # Today's payment from PayPal's API, and the one the notice names.
        self.assertEqual(self.payments(), [36, 36])


# The tier flags each paid plan sets on a Profile (apps/profile/models.py), for the lower plan tests below.
PLAN_FLAGS = {
    "premium": {"is_premium": True, "is_archive": False, "is_archive_extra": False, "is_pro": False},
    "archive": {"is_premium": True, "is_archive": True, "is_archive_extra": False, "is_pro": False},
    "archive_extra": {"is_premium": True, "is_archive": True, "is_archive_extra": True, "is_pro": False},
    "pro": {"is_premium": True, "is_archive": True, "is_archive_extra": False, "is_pro": True},
}


def set_plan(profile, plan):
    for field, value in PLAN_FLAGS[plan].items():
        setattr(profile, field, value)
    profile.is_premium_trial = False
    profile.save()


def saved_plan_flags(profile):
    saved = Profile.objects.get(pk=profile.pk)
    return {field: bool(getattr(saved, field)) for field in PLAN_FLAGS["premium"]}


class Test_StripeSwitchToLowerPlan(TestCase):
    """Switching a Stripe subscription to a lower plan lowers the account as soon as Stripe takes the new
    price (Profile.switch_stripe_subscription in apps/profile/models.py), and a plan below the account's own
    is never sold as a new checkout (apps/profile/views.py)."""

    STRIPE_ID = "cus_lowerplan"

    def setUp(self):
        self.user = User.objects.create_user(
            username="lowerplan", password="password", email="lowerplan@test.com"
        )
        self.profile = self.user.profile
        self.profile.stripe_id = self.STRIPE_ID
        self.profile.active_provider = "stripe"
        self.profile.premium_renewal = True
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=200)
        self.profile.save()
        StripeIds.objects.create(user=self.user, stripe_id=self.STRIPE_ID)

        patch("apps.profile.tasks.EmailNewPremium.delay").start()
        patch("apps.profile.tasks.EmailNewPremiumPro.delay").start()
        patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay").start()
        self.schedule_setup = patch("apps.profile.models.SchedulePremiumSetup").start()
        patch("apps.reader.models.UserSubscription.queue_new_feeds").start()
        patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user").start()
        patch.object(Profile, "retrieve_stripe_ids").start()
        patch("stripe.Customer.retrieve", return_value=MagicMock(id=self.STRIPE_ID)).start()
        patch("stripe.Charge.list", return_value=MagicMock(data=[])).start()
        # Stripe lists the subscription on its live price, and a modify moves it to the new one, so the
        # history sync that follows the switch sees what Stripe would report.
        self.live_price = None
        patch("stripe.Subscription.list", side_effect=self._list_subscriptions).start()
        patch("stripe.Subscription.modify", side_effect=self._modify_subscription).start()
        self.checkout = patch(
            "stripe.checkout.Session.create",
            return_value=MagicMock(url="https://checkout.stripe.com/c/pay/cs_lowerplan"),
        ).start()
        self.addCleanup(patch.stopall)

    def _list_subscriptions(self, **kwargs):
        if not self.live_price:
            return MagicMock(data=[])
        plan = {"id": self.live_price, "object": "plan", "active": True}
        subscription = stripe.Subscription.construct_from(
            {
                "id": "sub_lowerplan",
                "object": "subscription",
                "customer": self.STRIPE_ID,
                "status": "active",
                "cancel_at": None,
                "plan": plan,
                "items": {
                    "object": "list",
                    "data": [{"id": "si_lowerplan", "object": "subscription_item", "plan": plan}],
                },
            },
            "sk_test",
        )
        return MagicMock(data=[subscription])

    def _modify_subscription(self, subscription_id, **kwargs):
        self.live_price = kwargs["items"][0]["price"]

    def _switch(self, from_plan, to_plan):
        set_plan(self.profile, from_plan)
        self.live_price = Profile.plan_to_stripe_price(from_plan)
        self.assertTrue(self.profile.switch_stripe_subscription(to_plan))

    def _login(self):
        client = Client()
        client.login(username="lowerplan", password="password")
        return client

    # --- A subscription that carries the account's plan ---------------------

    def test_pro_subscriber_switching_to_archive_ends_on_archive(self):
        set_plan(self.profile, "pro")
        self.live_price = Profile.plan_to_stripe_price("pro")

        response = self._login().post(reverse("switch-stripe-subscription"), {"plan": "archive"})

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["archive"])
        # The return page tells the subscriber the account moved down to Archive.
        self.assertRedirects(
            response, reverse("stripe-return") + "?plan=archive&switched=1", fetch_redirect_response=False
        )
        # Per-feed premium, archive and pro subscriber counts are recounted for the lower plan.
        self.schedule_setup.apply_async.assert_called()

    def test_archive_subscriber_switching_to_premium_ends_on_premium(self):
        self._switch("archive", "premium")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["premium"])

    def test_pro_subscriber_switching_to_archive_extra_ends_on_archive_extra(self):
        self._switch("pro", "archive_extra")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["archive_extra"])

    # --- A plan the subscription doesn't carry -------------------------------

    def test_switching_a_subscription_below_the_account_plan_keeps_the_plan(self):
        """The account's Pro comes from somewhere else, so moving its Archive subscription to Premium keeps
        Pro."""
        set_plan(self.profile, "pro")
        self.live_price = Profile.plan_to_stripe_price("archive")

        self.assertTrue(self.profile.switch_stripe_subscription("premium"))

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["pro"])

    def test_pricing_migration_from_a_legacy_price_keeps_archive(self):
        """run_premium_pricing_migration moves legacy Premium prices to $36, which is not a switch of plan."""
        set_plan(self.profile, "archive")
        self.live_price = "newsblur-premium-24"

        self.assertTrue(self.profile.switch_stripe_subscription("premium", proration_behavior="none"))

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["archive"])

    def test_an_upgrade_that_lands_during_the_switch_is_kept(self):
        """Another request raised the account to Pro after this one read it as Archive."""
        set_plan(self.profile, "archive")
        self.live_price = Profile.plan_to_stripe_price("archive")
        Profile.objects.filter(pk=self.profile.pk).update(is_pro=True)

        self.profile.switch_stripe_subscription("premium")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["pro"])

    # --- Checkout -------------------------------------------------------------

    def test_switch_view_refuses_a_lower_plan_with_no_subscription_to_switch(self):
        """A Pro account from the App Store has no Stripe subscription, so Switch to Archive would be a new
        sale."""
        set_plan(self.profile, "pro")
        self.profile.stripe_id = None
        self.profile.active_provider = None
        self.profile.save()

        response = self._login().post(reverse("switch-stripe-subscription"), {"plan": "archive"})

        self.checkout.assert_not_called()
        self.assertRedirects(response, reverse("index") + "?next=premium", fetch_redirect_response=False)

    def test_stripe_checkout_refuses_a_plan_below_the_account_plan(self):
        set_plan(self.profile, "archive")

        response = self._login().post(reverse("stripe-checkout"), {"plan": "premium"})

        self.checkout.assert_not_called()
        self.assertRedirects(response, reverse("index") + "?next=premium", fetch_redirect_response=False)

    def test_switch_view_still_sends_an_upgrade_to_checkout(self):
        set_plan(self.profile, "premium")

        response = self._login().post(reverse("switch-stripe-subscription"), {"plan": "archive"})

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response["Location"], "https://checkout.stripe.com/c/pay/cs_lowerplan")


class Test_PaypalSwitchToLowerPlan(TestCase):
    """A new PayPal subscription on a lower plan that replaces the PayPal subscription carrying the account's
    plan lowers the account once PayPal activates it (paypal_webhooks in apps/profile/views.py)."""

    OLD_SUB = "I-LOWERPLANOLD"
    NEW_SUB = "I-LOWERPLANNEW"

    def setUp(self):
        self.user = User.objects.create_user(
            username="paypallowerplan", password="password", email="paypallowerplan@test.com"
        )
        self.profile = self.user.profile
        set_plan(self.profile, "pro")
        self.profile.active_provider = "paypal"
        self.profile.premium_renewal = True
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=20)
        self.profile.paypal_sub_id = self.OLD_SUB
        self.profile.save()
        self.user.paypal_ids.create(paypal_sub_id=self.OLD_SUB)

        patch("apps.profile.tasks.EmailNewPremium.delay").start()
        patch("apps.profile.tasks.EmailNewPremiumPro.delay").start()
        patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay").start()
        patch("apps.profile.models.SchedulePremiumSetup").start()
        patch("apps.reader.models.UserSubscription.queue_new_feeds").start()
        patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user").start()
        # PayPal's view of each subscription. Suspending one, as the older subscription is on activation of
        # its replacement, changes its status.
        self.subscriptions = {
            self.OLD_SUB: {"status": "ACTIVE", "plan_id": Profile.plan_to_paypal_plan_id("pro")},
        }
        self.suspend_takes = True
        self.paypal = MagicMock()
        self.paypal.get.side_effect = self._paypal_get
        self.paypal.post.side_effect = self._paypal_post
        patch.object(Profile, "paypal_api", return_value=self.paypal).start()
        self.addCleanup(patch.stopall)

    def _paypal_get(self, path):
        subscription_id = path.split("/")[4].split("?")[0]
        if "/transactions" in path:
            return {"transactions": []}
        return dict(self.subscriptions[subscription_id])

    def _paypal_post(self, path, body):
        if path.endswith("/suspend") and self.suspend_takes:
            self.subscriptions[path.split("/")[4]]["status"] = "SUSPENDED"
        return {}

    def _activate(self, plan, owner_on_record=None):
        plan_id = Profile.plan_to_paypal_plan_id(plan)
        self.subscriptions[self.NEW_SUB] = {
            "status": "ACTIVE",
            "plan_id": plan_id,
            "custom_id": str(owner_on_record or self.user.pk),
        }
        event = {
            "event_type": "BILLING.SUBSCRIPTION.ACTIVATED",
            "resource": {
                "id": self.NEW_SUB,
                "status": "ACTIVE",
                "plan_id": plan_id,
                "custom_id": str(self.user.pk),
            },
        }
        response = Client().post(
            reverse("paypal-webhooks"), data=json.encode(event), content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)

    def _login(self):
        client = Client()
        client.login(username="paypallowerplan", password="password")
        return client

    def test_activating_archive_in_place_of_the_pro_subscription_ends_on_archive(self):
        self._activate("archive")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["archive"])

    def test_activating_a_lower_plan_keeps_a_plan_paypal_did_not_carry(self):
        """The account's Pro comes from somewhere else; its PayPal subscription was on Premium."""
        self.subscriptions[self.OLD_SUB]["plan_id"] = Profile.plan_to_paypal_plan_id("premium")

        self._activate("archive")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["pro"])

    def test_a_subscription_paypal_has_under_another_account_keeps_the_plan(self):
        """The notification names this account, and PayPal's record of the subscription names another."""
        other = User.objects.create_user(username="paypalother", password="password", email="other@test.com")

        self._activate("archive", owner_on_record=other.pk)

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["pro"])

    def test_the_plan_stays_while_the_replaced_subscription_is_still_billing(self):
        self.suspend_takes = False

        self._activate("archive")

        self.assertEqual(saved_plan_flags(self.profile), PLAN_FLAGS["pro"])

    def test_paypal_returns_to_the_page_that_waits_for_the_plan_bought(self):
        return_pages = {
            "premium": "/profile/paypal_return",
            "archive": "/profile/paypal_archive_return?plan=archive",
            "archive_extra": "/profile/paypal_archive_return?plan=archive_extra",
            "pro": "/profile/paypal_pro_return",
        }
        for plan, return_page in return_pages.items():
            self.profile.switch_paypal_subscription_approval_url(plan)
            return_url = self.paypal.post.call_args[0][1]["application_context"]["return_url"]
            self.assertTrue(return_url.endswith(return_page), return_url)

    def test_switch_view_refuses_a_lower_plan_with_no_paypal_subscription_to_switch(self):
        """An App Store Pro account has no PayPal subscription to replace, so a PayPal Archive one would be a
        new sale."""
        self.profile.active_provider = None
        self.profile.save()

        response = self._login().post(reverse("switch-paypal-subscription"), {"plan": "archive"})

        self.paypal.post.assert_not_called()
        self.assertRedirects(response, reverse("index") + "?next=premium", fetch_redirect_response=False)

    def test_switch_view_without_an_approval_link_returns_to_the_upgrade_dialog(self):
        # PayPal answered without an approve link, so nothing was paid.
        response = self._login().post(reverse("switch-paypal-subscription"), {"plan": "archive"})

        self.assertRedirects(response, reverse("index") + "?next=premium", fetch_redirect_response=False)


class Test_LowerPlanSwitchButton(TestCase):
    """NEWSBLUR.Globals.can_switch_to_lower_plan (templates/base.html) decides whether the upgrade dialog
    offers Switch to a lower plan (media/js/newsblur/reader/reader_premium_upgrade.js)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="switchbutton", password="password", email="switchbutton@test.com"
        )
        self.profile = self.user.profile
        set_plan(self.profile, "pro")
        self.profile.active_provider = "stripe"
        self.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=200)
        self.profile.save()
        self.client.login(username="switchbutton", password="password")

    def _can_switch_to_lower_plan(self):
        content = self.client.get(reverse("index")).content.decode("utf-8")
        match = re.search(r"'can_switch_to_lower_plan'\s*:\s*(true|false)", content)
        self.assertIsNotNone(match, "the reader bootstraps can_switch_to_lower_plan")
        return match.group(1) == "true"

    def test_stripe_subscriber_can_switch(self):
        self.assertTrue(self._can_switch_to_lower_plan())

    def test_app_store_subscriber_cannot_switch(self):
        self.profile.active_provider = None
        self.profile.save()

        self.assertFalse(self._can_switch_to_lower_plan())


class Test_ClearViewSetting(TestCase):
    """/profile/clear_view_setting (apps/profile/views.py) reverts either a single feed/folder
    override when feed_id is passed (Style menu View switcher) or all overrides when omitted
    (Preferences)."""

    def setUp(self):
        self.user = User.objects.create_user(
            username="clearview", password="password", email="clearview@test.com"
        )
        self.profile = self.user.profile
        self.profile.view_settings = json.encode(
            {
                "42": {"l": "magazine", "v": "text", "o": "oldest"},
                "river:Apple News": {"l": "grid", "r": "all"},
                "99": "feed",
            }
        )
        self.profile.save()
        self.client.login(username="clearview", password="password")

    def test_clears_single_feed_layout_override_only(self):
        resp = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "layout", "feed_id": "42"},
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertEqual(data["removed"], 1)
        self.assertNotIn("l", data["view_settings"]["42"])
        self.assertEqual(data["view_settings"]["42"]["v"], "text")
        self.assertEqual(data["view_settings"]["42"]["o"], "oldest")
        self.assertEqual(data["view_settings"]["river:Apple News"]["l"], "grid")
        self.profile.refresh_from_db()
        stored = json.decode(self.profile.view_settings)
        self.assertNotIn("l", stored["42"])
        self.assertEqual(stored["river:Apple News"]["l"], "grid")

    def test_clears_all_layout_overrides_when_feed_id_omitted(self):
        resp = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "layout"},
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertEqual(data["removed"], 2)
        self.assertNotIn("l", data["view_settings"]["42"])
        self.assertNotIn("l", data["view_settings"]["river:Apple News"])
        self.assertEqual(data["view_settings"]["99"], {"v": "feed"})

    def test_set_and_clear_per_feed_style_overrides(self):
        resp = self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "river:Cooking",
                "feed_layout_setting": "grid",
                "feed_style_grid_setting": "cover",
                "feed_style_grid_variant_setting": "duotone",
                "feed_style_detail_setting": "poster",
                "feed_style_detail_variant_setting": "night",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        cooking = data["view_settings"]["river:Cooking"]
        self.assertEqual(cooking["l"], "grid")
        self.assertEqual(cooking["sg"], "cover")
        self.assertEqual(cooking["sgv"], "duotone")
        self.assertEqual(cooking["sd"], "poster")
        self.assertEqual(cooking["sdv"], "night")

        # Profile.canonical() exposes view_settings to mobile clients via /reader/feeds.
        self.profile.refresh_from_db()
        canonical = self.profile.canonical()
        self.assertEqual(canonical["view_settings"]["river:Cooking"]["sg"], "cover")
        self.assertEqual(canonical["view_settings"]["river:Cooking"]["sd"], "poster")

        # Clearing grid style override preserves layout and detail style overrides.
        clear_grid = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "style_grid", "feed_id": "river:Cooking"},
        )
        self.assertEqual(clear_grid.status_code, 200)
        grid_data = json.decode(clear_grid.content)
        self.assertEqual(grid_data["removed"], 1)
        cooking_after = grid_data["view_settings"]["river:Cooking"]
        self.assertEqual(cooking_after["l"], "grid")
        self.assertNotIn("sg", cooking_after)
        self.assertNotIn("sgv", cooking_after)
        self.assertEqual(cooking_after["sd"], "poster")
        self.assertEqual(cooking_after["sdv"], "night")

        # Setting split + titles + magazine overrides and verifying split vs titles clear independently.
        self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "42",
                "feed_style_split_setting": "gazette",
                "feed_style_split_variant_setting": "edition",
                "feed_style_titles_setting": "wire",
                "feed_style_titles_variant_setting": "titles-only",
                "feed_style_magazine_setting": "broadsheet",
                "feed_style_magazine_variant_setting": "sunday",
            },
        )
        clear_split = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "style_split", "feed_id": "42"},
        )
        self.assertEqual(clear_split.status_code, 200)
        split_data = json.decode(clear_split.content)
        self.assertEqual(split_data["removed"], 1)
        self.assertNotIn("sp", split_data["view_settings"]["42"])
        self.assertNotIn("spv", split_data["view_settings"]["42"])
        self.assertEqual(split_data["view_settings"]["42"]["st"], "wire")
        self.assertEqual(split_data["view_settings"]["42"]["stv"], "titles-only")

        # Re-add split override and verify clearing all style overrides removes sp/spv too.
        self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "42",
                "feed_style_split_setting": "gazette",
                "feed_style_split_variant_setting": "edition",
            },
        )
        clear_all = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "style"},
        )
        self.assertEqual(clear_all.status_code, 200)
        all_data = json.decode(clear_all.content)
        self.assertEqual(all_data["removed"], 4)
        self.assertNotIn("sp", all_data["view_settings"]["42"])
        self.assertNotIn("spv", all_data["view_settings"]["42"])
        self.assertNotIn("st", all_data["view_settings"]["42"])
        self.assertNotIn("sm", all_data["view_settings"]["42"])
        self.assertEqual(all_data["view_settings"]["42"]["l"], "magazine")
        self.assertNotIn("sd", all_data["view_settings"]["river:Cooking"])
        self.assertEqual(all_data["view_settings"]["river:Cooking"]["l"], "grid")

    def test_set_and_clear_dashboard_date_filter_view_settings(self):
        # Non-archive users cannot persist dashboard date filters via set_view_setting.
        self.profile.is_archive = False
        self.profile.save()
        resp = self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "river:",
                "feed_order_setting": "newest",
                "feed_dashboard_date_filter_start_setting": "1w",
                "feed_dashboard_date_filter_end_setting": "2025-06-01",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertEqual(data["view_settings"]["river:"]["o"], "newest")
        self.assertNotIn("dfs", data["view_settings"]["river:"])
        self.assertNotIn("dfe", data["view_settings"]["river:"])

        # Archive users can persist rolling presets (1d/1w/1m/1y) and exact YYYY-MM-DD dates, while invalid values are ignored.
        self.profile.refresh_from_db()
        self.profile.is_archive = True
        self.profile.save()
        resp = self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "river:",
                "feed_dashboard_date_filter_start_setting": "2025-99-99",
                "feed_dashboard_date_filter_end_setting": "1y",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertNotIn("dfs", data["view_settings"]["river:"])
        self.assertEqual(data["view_settings"]["river:"]["dfe"], "1y")

        resp = self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "river:",
                "feed_dashboard_date_filter_start_setting": "2025-01-15",
                "feed_dashboard_date_filter_end_setting": "",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertEqual(data["view_settings"]["river:"]["dfs"], "2025-01-15")
        self.assertNotIn("dfe", data["view_settings"]["river:"])
        self.assertEqual(data["view_settings"]["river:"]["o"], "newest")

        # Clearing remains permitted even if archive expires.
        self.profile.refresh_from_db()
        self.profile.is_archive = False
        self.profile.save()
        resp = self.client.post(
            "/profile/set_view_setting",
            {
                "feed_id": "river:",
                "feed_dashboard_date_filter_start_setting": "",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = json.decode(resp.content)
        self.assertNotIn("dfs", data["view_settings"]["river:"])

    def test_clear_view_setting_layout_feed_only_clears_target_feed(self):
        # Without feed_id, layout_feed must be a safe no-op so it can never wipe all feed layouts.
        noop = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "layout_feed"},
        )
        self.assertEqual(noop.status_code, 200)
        noop_data = json.decode(noop.content)
        self.assertEqual(noop_data["removed"], 0)
        self.assertEqual(noop_data["view_settings"]["42"]["l"], "magazine")
        self.assertEqual(noop_data["view_settings"]["river:Apple News"]["l"], "grid")

        # With feed_id, layout_feed clears only the targeted feed's layout override.
        scoped = self.client.post(
            "/profile/clear_view_setting",
            {"view_setting_type": "layout_feed", "feed_id": "42"},
        )
        self.assertEqual(scoped.status_code, 200)
        scoped_data = json.decode(scoped.content)
        self.assertEqual(scoped_data["removed"], 1)
        self.assertNotIn("l", scoped_data["view_settings"]["42"])
        self.assertEqual(scoped_data["view_settings"]["river:Apple News"]["l"], "grid")


class Test_PaymentsOutliveTheAccount(TestCase):
    """Deleting an account must never delete the record of money it paid (apps/profile/models.py)."""

    def setUp(self):
        self.user = User.objects.create_user(username="leaver", password="password", email="leaver@test.com")
        self.user_id = self.user.pk
        self.payment = PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime(2016, 3, 14, 9, 30),
            payment_amount=24,
            payment_provider="stripe",
        )

    @patch.object(Profile, "cancel_premium")
    def test_delete_user_keeps_payments_in_the_report(self, mock_cancel):
        self.user.profile.delete_user(confirm=True)

        self.assertFalse(User.objects.filter(pk=self.user_id).exists())
        payment = PaymentHistory.objects.get(pk=self.payment.pk)
        self.assertIsNone(payment.user_id)
        self.assertEqual(payment.deleted_user_id, self.user_id)
        self.assertEqual(payment.payment_amount, 24)
        report = PaymentHistory.report()["output"]
        yearly = report.split("Yearly Totals:")[1]
        line = next(line for line in yearly.splitlines() if line.startswith("2016-01-01"))
        self.assertEqual(line.split("\t")[2].strip(), "$24")
        self.assertEqual(line.split("\t")[3].strip(), "1")

    def test_any_other_way_of_deleting_the_user_keeps_payments(self):
        User.objects.filter(pk=self.user_id).delete()

        payment = PaymentHistory.objects.get(pk=self.payment.pk)
        self.assertEqual(payment.deleted_user_id, self.user_id)

    def test_staff_can_open_the_invoice_of_a_deleted_account(self):
        User.objects.create_user(username="boss", password="password", is_staff=True)
        self.user.delete()
        self.client.login(username="boss", password="password")

        response = self.client.get(reverse("profile-invoice", kwargs={"payment_id": self.payment.pk}))

        self.assertEqual(response.status_code, 200)
