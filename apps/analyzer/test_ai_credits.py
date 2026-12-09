"""Tests for monthly AI credits and usage billing past them (apps/analyzer/ai_credits.py)."""

import datetime
import uuid
from contextlib import contextmanager
from unittest.mock import patch

import redis
import stripe
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import TransactionTestCase, override_settings

from apps.analyzer import ai_credits
from apps.analyzer.models import MClassifierPrompt
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed

AI_CREDIT_SETTINGS = dict(
    AI_CREDITS_USAGE_BILLING=True,
    STRIPE_PRICE_TEXT_CLASSIFICATION="price_text_classifier",
    STRIPE_PRICE_IMAGE_CLASSIFICATION="price_image_classifier",
)


def isolate_ai_credits(test):
    """Count a test's AI credits under Redis keys of its own, with Stripe usage billing set up.

    test_ai_credits.py: Test user ids repeat across runs in the shared dev Redis, and CI's
    settings have no Stripe prices, which would make credits unlimited (ai_credits.is_unlimited).
    """
    prefix = "AICRTEST%s" % uuid.uuid4().hex[:8]
    prefix_patch = patch.object(ai_credits, "KEY_PREFIX", prefix)
    prefix_patch.start()
    test.addCleanup(prefix_patch.stop)
    credit_settings = override_settings(**AI_CREDIT_SETTINGS)
    credit_settings.enable()
    test.addCleanup(credit_settings.disable)

    def delete_keys():
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        for key in r.scan_iter(match=prefix + ":*"):
            r.delete(key)

    test.addCleanup(delete_keys)


@contextmanager
def at(when):
    """Run as if the reader's clock reads `when`."""
    with patch("apps.analyzer.ai_credits._now_local", return_value=when):
        yield


NOV_10 = datetime.datetime(2026, 11, 10, 9, 0)
DEC_1 = datetime.datetime(2026, 12, 1, 0, 5)
DEC_10 = datetime.datetime(2026, 12, 10, 9, 0)
JAN_1 = datetime.datetime(2027, 1, 1, 0, 5)
FEB_1 = datetime.datetime(2027, 2, 1, 0, 5)


class FakeStripeInvoices:
    """Stands in for the Stripe invoice calls ai_credits.charge_unbilled makes. `charged` holds
    the cents of every invoice paid and `cancelled` the invoices deleted or voided.
    `fail_create`, `fail_item`, `fail_finalize` and `decline` fail the next invoice at that step;
    a failed finalize goes through at Stripe but its response never comes back. `fail_retrieve`
    fails that many invoice lookups, and `lose_delete_response` loses the answer to the next
    delete of a draft. A deleted draft no longer exists at Stripe, whether or not the answer
    arrived, and a voided invoice stays there as void. `customer_card` is the customer's default
    card for invoices and `subscription_card` the card on a metered subscription from before AI
    credits; `created` keeps every invoice's parameters and `retrieved` every invoice looked up."""

    def __init__(self):
        self.charged = []
        self.cancelled = []
        self.items = {}
        self.status = {}
        self.fail_create = False
        self.fail_item = False
        self.fail_finalize = False
        self.fail_retrieve = 0
        self.lose_delete_response = False
        self.decline = False
        self.customer_card = "pm_default"
        self.customer_source = None
        self.subscription_card = None
        self.created = []
        self.retrieved = []

    @contextmanager
    def installed(self):
        with patch("stripe.Invoice.create", side_effect=self.create), patch(
            "stripe.InvoiceItem.create", side_effect=self.create_item
        ), patch("stripe.Invoice.finalize_invoice", side_effect=self.finalize), patch(
            "stripe.Invoice.pay", side_effect=self.pay
        ), patch(
            "stripe.Invoice.retrieve", side_effect=self.retrieve
        ), patch(
            "stripe.Invoice.delete", side_effect=self.delete
        ), patch(
            "stripe.Invoice.void_invoice", side_effect=self.cancel
        ), patch(
            "stripe.Customer.retrieve", side_effect=self.retrieve_customer
        ), patch(
            "stripe.Subscription.list", side_effect=self.list_subscriptions
        ), patch(
            "stripe.PaymentMethod.list",
            return_value=stripe.ListObject.construct_from({"data": []}, "sk_test"),
        ):
            yield self

    def retrieve_customer(self, customer_id):
        return {
            "id": customer_id,
            "invoice_settings": {"default_payment_method": self.customer_card},
            "default_source": self.customer_source,
        }

    def list_subscriptions(self, **kwargs):
        subscriptions = []
        if self.subscription_card:
            subscriptions.append(
                stripe.Subscription.construct_from(
                    {
                        "id": "sub_old_usage",
                        "default_payment_method": self.subscription_card,
                        "items": {"data": [{"id": "si_text", "price": {"id": "price_text_classifier"}}]},
                    },
                    "sk_test",
                )
            )
        return stripe.ListObject.construct_from({"data": subscriptions}, "sk_test")

    def create(self, **kwargs):
        self.created.append(kwargs)
        if self.fail_create:
            self.fail_create = False
            raise stripe.error.APIConnectionError("Stripe is down")
        invoice_id = "in_%s" % uuid.uuid4().hex[:8]
        self.status[invoice_id] = "draft"
        return stripe.Invoice.construct_from({"id": invoice_id}, "sk_test")

    def create_item(self, invoice=None, amount=None, **kwargs):
        if self.fail_item:
            self.fail_item = False
            raise stripe.error.APIConnectionError("Stripe is down")
        self.items[invoice] = amount

    def finalize(self, invoice_id, **kwargs):
        self.status[invoice_id] = "open"
        if self.fail_finalize:
            self.fail_finalize = False
            raise stripe.error.APIConnectionError("The response never came back")

    def retrieve(self, invoice_id):
        self.retrieved.append(invoice_id)
        if self.fail_retrieve:
            self.fail_retrieve -= 1
            raise stripe.error.APIConnectionError("Stripe is still down")
        if invoice_id not in self.status:
            raise stripe.error.InvalidRequestError(
                "No such invoice: '%s'" % invoice_id, "id", code="resource_missing"
            )
        return stripe.Invoice.construct_from({"id": invoice_id, "status": self.status[invoice_id]}, "sk_test")

    def cancel(self, invoice_id):
        self.cancelled.append(invoice_id)
        self.status[invoice_id] = "void"

    def delete(self, invoice_id):
        self.cancelled.append(invoice_id)
        del self.status[invoice_id]
        if self.lose_delete_response:
            self.lose_delete_response = False
            raise stripe.error.APIConnectionError("The response never came back")

    def pay(self, invoice_id):
        if self.decline:
            self.decline = False
            raise stripe.error.CardError("Your card was declined.", None, "card_declined")
        self.status[invoice_id] = "paid"
        self.charged.append(self.items[invoice_id])


class Test_AICredits(TransactionTestCase):
    fixtures = [
        "apps/rss_feeds/fixtures/initial_data.json",
        "apps/rss_feeds/fixtures/rss_feeds.json",
    ]

    def setUp(self):
        isolate_ai_credits(self)
        self.user = self.make_user("creditreader", is_premium=True)
        self.feed = Feed.objects.get(pk=1)
        UserSubscription.objects.create(user=self.user, feed=self.feed, is_trained=True, active=True)
        self.prompt = MClassifierPrompt.objects.create(
            user_id=self.user.pk, feed_id=self.feed.pk, prompt="sports", classifier_type="hidden"
        )
        email_patch = patch("apps.profile.tasks.EmailAICreditsPaused.delay")
        self.emailed = email_patch.start()
        self.addCleanup(email_patch.stop)

    def tearDown(self):
        MClassifierPrompt.objects(user_id=self.user.pk).delete()

    def make_user(self, username, **tier):
        user = User.objects.create_user(username=username, password="x", email="%s@test.com" % username)
        flags = dict(is_premium=False, is_archive=False, is_pro=False)
        flags.update(tier)
        Profile.objects.filter(user=user).update(**flags)
        return user

    def profile(self, user=None):
        return Profile.objects.get(user=user or self.user)

    def spend(self, credits, user=None):
        """The reader's filters run up this many credits of Jev requests."""
        ai_credits.spend((user or self.user).pk, "story_classification", credits * ai_credits.CREDIT_USD)

    def turn_on_usage_billing(self, limit=None):
        Profile.objects.filter(user=self.user).update(
            is_usage_billing=True, stripe_id="cus_credits", usage_billing_limit=limit
        )

    def jev_requests_for_new_stories(self):
        """How many Jev requests a fetch with new stories makes for the reader."""
        from apps.analyzer.test_jev import fake_jev

        stories = [
            {
                "story_hash": "%s:credit%s" % (self.feed.pk, uuid.uuid4().hex[:8]),
                "story_feed_id": self.feed.pk,
                "story_title": "Dodgers win in the 10th",
                "story_content": "<p>Baseball.</p>",
                "image_urls": [],
            }
        ]
        with fake_jev() as api:
            MClassifierPrompt.classify_stories(self.user.pk, stories)
        return len(api.requests)

    def test_filters_pause_when_the_plans_credits_run_out_until_the_1st(self):
        with at(NOV_10):
            self.spend(980)
            self.assertEqual(self.jev_requests_for_new_stories(), 1)
            self.spend(40)
            self.assertEqual(self.jev_requests_for_new_stories(), 0)
            state = ai_credits.state(self.profile())
            self.assertEqual(state["pause_reason"], "credits")
            self.assertEqual(state["resets_on"], "2026-12-01")
        # The reader still subscribes to the feed, so their filters are picked up again.
        self.assertIn(self.user.pk, MClassifierPrompt.feed_has_prompt_subscribers(self.feed.pk))
        with at(DEC_1):
            self.assertEqual(self.jev_requests_for_new_stories(), 1)

    def test_each_plan_runs_on_its_own_credits(self):
        """Premium Pro sets is_archive too, so it has to be told apart before Archive."""
        archive = self.make_user("creditarchive", is_premium=True, is_archive=True)
        pro = self.make_user("creditpro", is_premium=True, is_archive=True, is_pro=True)
        free = self.make_user("creditfree")
        UserSubscription.objects.create(user=free, feed=self.feed, is_trained=True, active=True)
        MClassifierPrompt.objects.create(user_id=free.pk, feed_id=self.feed.pk, prompt="sports")
        self.addCleanup(lambda: MClassifierPrompt.objects(user_id=free.pk).delete())
        with at(NOV_10):
            for user in (self.user, archive, pro):
                self.spend(12_000, user=user)
            self.assertFalse(ai_credits.can_run(self.profile()))
            self.assertFalse(ai_credits.can_run(self.profile(archive)))
            self.assertTrue(ai_credits.can_run(self.profile(pro)))
            self.assertFalse(ai_credits.can_run(self.profile(free)))
        self.assertNotIn(free.pk, MClassifierPrompt.feed_has_prompt_subscribers(self.feed.pk))

    def test_premium_runs_on_100_credits_after_its_first_month_of_1000(self):
        """Premium included 1,000 credits in November 2026, when credits began, and 100 after."""
        with at(NOV_10):
            self.spend(500)
            self.assertTrue(ai_credits.can_run(self.profile()))
        with at(DEC_10):
            self.spend(99)
            self.assertTrue(ai_credits.can_run(self.profile()))
            self.spend(2)
            self.assertFalse(ai_credits.can_run(self.profile()))

    def test_only_premium_alone_is_offered_premium_archives_credits(self):
        """Premium Pro and Archive Extra set is_archive, so neither is offered Archive."""
        archive = self.make_user("upgradearchive", is_premium=True, is_archive=True)
        extra = self.make_user("upgradeextra", is_premium=True, is_archive=True, is_archive_extra=True)
        pro = self.make_user("upgradepro", is_premium=True, is_archive=True, is_pro=True)
        free = self.make_user("upgradefree")
        with at(DEC_10):
            self.assertEqual(ai_credits.state(self.profile())["upgrade_credits"], 10_000)
            for user in (archive, extra, pro, free):
                self.assertIsNone(ai_credits.state(self.profile(user))["upgrade_credits"], user.username)

    def test_archive_extra_runs_on_premium_archives_credits(self):
        """Premium Archive Extra is Premium Archive with more Listen time, so it gets Archive's credits."""
        extra = self.make_user("creditextra", is_premium=True, is_archive=True, is_archive_extra=True)
        with at(NOV_10):
            self.spend(9_000, user=extra)
            self.assertTrue(ai_credits.can_run(self.profile(extra)))
            self.spend(3_000, user=extra)
            self.assertFalse(ai_credits.can_run(self.profile(extra)))

    def test_running_out_emails_the_reader_once_a_month(self):
        free = self.make_user("creditfreemail")
        with at(NOV_10):
            self.spend(980)
            self.emailed.assert_not_called()
            self.spend(40)
            self.spend(200)
            self.spend(600, user=free)
        self.assertEqual([c.args for c in self.emailed.call_args_list], [(self.user.pk, "credits")])
        with at(DEC_1):
            self.spend(1020)
        self.assertEqual(self.emailed.call_count, 2)

    def test_the_paused_email_says_why_and_links_to_usage_billing(self):
        mail.outbox = []
        Profile.objects.filter(user=self.user).update(usage_billing_limit="2.00")
        with at(NOV_10):
            self.spend(1020)
            self.profile().send_ai_credits_paused_email("credits")
            self.profile().send_ai_credits_paused_email("limit")
        self.assertEqual(len(mail.outbox), 2)
        credits_email, limit_email = mail.outbox
        self.assertIn("December 1", credits_email.body)
        self.assertIn("usage billing", credits_email.body)
        self.assertIn("$2.00", limit_email.body)
        for email in mail.outbox:
            self.assertIn("?next=ai_credits", email.body)

    def run_immediate_charges(self):
        """Run the charge ai_credits queues at $10 of overage as it would run on Celery."""
        from apps.profile.tasks import ChargeAICreditOverage

        return patch(
            "apps.profile.tasks.ChargeAICreditOverage.delay",
            side_effect=lambda user_id, minimum: ChargeAICreditOverage(user_id, minimum),
        )

    def test_usage_billing_keeps_filters_running_and_charges_after_the_month(self):
        """After the first paid invoice ($5), an overage between $5 and $10 waits for the month to
        end and is charged once the next month begins."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices, self.run_immediate_charges():
            with at(NOV_10):
                # First immediate charge fires at $5 (500,000 credits).
                self.spend(1000 + 500_000)
                self.assertEqual(invoices.charged, [500])
                # Next $6 waits for month-end because subsequent immediate charges fire at $10.
                self.spend(600_000)
                self.assertEqual(self.jev_requests_for_new_stories(), 1)
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(invoices.charged, [500])
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(
                invoices.charged, [500, 600], "Charged once, 600,000 credits at 1 cent per 1,000"
            )
        self.emailed.assert_not_called()

    def test_this_months_overage_waits_however_early_the_monthly_job_runs(self):
        """The job runs daily, so on Dec 3 it must still leave December's overage alone."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices, self.run_immediate_charges():
            with at(datetime.datetime(2026, 12, 2, 9, 0)):
                self.spend(1000 + 500_000)
                self.spend(600_000)
            with at(datetime.datetime(2026, 12, 3, 9, 0)):
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(invoices.charged, [500])
            with at(JAN_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [500, 600])

    def test_overage_under_five_dollars_waits_for_a_later_month(self):
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            with at(DEC_10):
                self.spend(ai_credits.MONTHLY_CREDITS_PREMIUM + 300_000)
            with at(JAN_1):
                ai_credits.charge_last_month(self.profile())
                self.assertEqual(invoices.charged, [])
                self.spend(ai_credits.MONTHLY_CREDITS_PREMIUM + 250_000)
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 5.5)
            with at(FEB_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [550])

    def test_first_immediate_charge_is_five_dollars_then_ten_dollars_after(self):
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices, self.run_immediate_charges():
            with at(NOV_10):
                self.assertEqual(ai_credits.state(self.profile())["immediate_charge_usd"], 5.0)
                self.assertFalse(ai_credits.state(self.profile())["has_completed_charge"])
                self.spend(1000 + 499_999.5)
                self.assertEqual(invoices.charged, [])
                self.spend(1)
                self.assertEqual(invoices.charged, [500])
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 0)
                self.assertEqual(ai_credits.state(self.profile())["immediate_charge_usd"], 10.0)
                self.assertTrue(ai_credits.state(self.profile())["has_completed_charge"])

                # Second charge waits until $10 (1,000,000 credits), not $5 (0.5 credit carried over).
                self.spend(600_000)
                self.assertEqual(invoices.charged, [500])
                self.spend(399_999)
                self.assertEqual(invoices.charged, [500])
                self.spend(1)
                self.assertEqual(invoices.charged, [500, 1000])
                self.spend(550_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [500, 1000, 550], "What came after is charged with the month")

    def test_the_monthly_limit_pauses_filters_and_caps_the_bill(self):
        self.turn_on_usage_billing(limit="6.00")
        with FakeStripeInvoices().installed() as invoices:
            with at(NOV_10):
                self.spend(1000 + 400_000)
                self.assertEqual(self.jev_requests_for_new_stories(), 1)
                self.spend(400_000)
                self.assertEqual(self.jev_requests_for_new_stories(), 0)
                self.assertEqual(ai_credits.state(self.profile())["pause_reason"], "limit")
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [600])
        self.assertEqual([c.args for c in self.emailed.call_args_list], [(self.user.pk, "limit")])

    def test_credits_stripe_couldnt_invoice_are_charged_next_time(self):
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_create = True
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 5.2)
                self.assertFalse(ai_credits.state(self.profile())["has_completed_charge"])
            with at(DEC_1 + datetime.timedelta(days=1)):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [520])
        self.assertTrue(ai_credits.state(self.profile())["has_completed_charge"])

    def test_an_invoice_left_half_made_is_voided_before_the_credits_are_charged_again(self):
        """Finalizing can go through at Stripe with the response lost. That invoice is voided
        before the credits go back, so it can't collect them alongside the next charge."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_finalize = True
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(len(invoices.cancelled), 1)
            self.assertEqual(invoices.charged, [])
            with at(DEC_1 + datetime.timedelta(days=1)):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [520])

    def test_an_invoice_stripe_couldnt_answer_about_is_settled_before_the_next_charge(self):
        """The invoice's line failed and Stripe couldn't be asked about the draft, so its credits
        are neither charged nor dropped: the next charge deletes the draft and charges them."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.fail_retrieve = 1
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                self.assertEqual(invoices.charged, [])
            with at(DEC_1 + datetime.timedelta(days=1)):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(len(invoices.cancelled), 1)
        self.assertEqual(invoices.charged, [520])

    def test_two_charges_settling_one_invoice_give_its_credits_back_once(self):
        """The immediate charge and the monthly one can settle the same pending invoice at
        once. The second finds it already voided, and must not give its credits back again."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.fail_retrieve = 1
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(ai_credits.unbilled_credits(self.profile()), 0)

            cancel_invoice = ai_credits._cancel_invoice
            overlapping = []

            def settle_again_meanwhile(invoice_id):
                if not overlapping:
                    overlapping.append(True)
                    ai_credits.settle_pending_invoices(self.profile())
                return cancel_invoice(invoice_id)

            with patch("apps.analyzer.ai_credits._cancel_invoice", side_effect=settle_again_meanwhile):
                ai_credits.settle_pending_invoices(self.profile())
        self.assertEqual(ai_credits.unbilled_credits(self.profile()), 520_000)

    def test_a_draft_stripe_deleted_with_the_answer_lost_is_settled_as_cancelled(self):
        """Deleting a half-made invoice can go through at Stripe with the answer lost, so it stays
        pending. Once Stripe says it doesn't exist, its credits go back and are charged once; a
        lookup that fails any other way leaves it pending."""
        from apps.profile.tasks import ChargeMonthlyAICreditOverage

        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.lose_delete_response = True
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ChargeMonthlyAICreditOverage()
            self.assertTrue(ai_credits.has_pending_invoices(self.profile()))

            invoices.fail_retrieve = 1
            with at(DEC_1 + datetime.timedelta(days=1)):
                ChargeMonthlyAICreditOverage()
            self.assertTrue(ai_credits.has_pending_invoices(self.profile()))
            self.assertEqual(invoices.charged, [])

            with at(DEC_1 + datetime.timedelta(days=2)):
                ChargeMonthlyAICreditOverage()
                ChargeMonthlyAICreditOverage()
        self.assertEqual(invoices.charged, [520])
        self.assertFalse(ai_credits.has_pending_invoices(self.profile()))
        self.assertNotIn(self.user.pk, ai_credits.readers_with_pending_invoices())

    def test_the_daily_charge_settles_a_pending_invoice_once_a_declined_card_turns_billing_off(self):
        """A declined AI credits invoice turns usage billing off, which takes the reader out of the
        daily charge. An invoice an earlier charge left pending is still settled there, once."""
        from apps.profile.models import stripe_usage_billing_invoice_failed
        from apps.profile.tasks import ChargeMonthlyAICreditOverage

        self.turn_on_usage_billing()
        declined = {
            "id": "in_declined",
            "customer": "cus_credits",
            "amount_due": 1000,
            "metadata": {"purpose": ai_credits.INVOICE_PURPOSE},
        }
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_item = True
            invoices.fail_retrieve = 1
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ChargeMonthlyAICreditOverage()
            self.assertEqual(ai_credits.unbilled_credits(self.profile()), 0)
            with patch("apps.profile.tasks.EmailStaffNotification.delay"):
                stripe_usage_billing_invoice_failed(None, full_json={"data": {"object": declined}})
            self.assertFalse(self.profile().is_usage_billing)

            with at(DEC_1 + datetime.timedelta(days=1)):
                ChargeMonthlyAICreditOverage()
            self.assertEqual(len(invoices.cancelled), 1)
            self.assertEqual(ai_credits.unbilled_credits(self.profile()), 520_000)
            self.assertNotIn(self.user.pk, ai_credits.readers_with_pending_invoices())
            looked_up = len(invoices.retrieved)
            with at(DEC_1 + datetime.timedelta(days=2)):
                ChargeMonthlyAICreditOverage()
        self.assertEqual(len(invoices.retrieved), looked_up, "A settled reader isn't looked up again")
        self.assertEqual(len(invoices.cancelled), 1)
        self.assertEqual(invoices.charged, [])

    def test_a_reader_on_the_old_metered_subscription_is_charged_on_its_card(self):
        """Readers who set up usage billing before credits keep their metered subscription, and
        their credits are charged to its card, not the card their premium plan bills."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices, patch("stripe.Subscription.modify") as modify:
            # The premium plan bills an older card, the customer's default source.
            invoices.customer_card = None
            invoices.customer_source = "card_premium_plan"
            invoices.subscription_card = "pm_old_subscription"
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [520])
        self.assertEqual(invoices.created[0]["default_payment_method"], "pm_old_subscription")
        modify.assert_not_called()

    def test_a_declined_card_turns_usage_billing_off(self):
        """The open invoice is Stripe's to retry, so the credits aren't charged again, and filters
        stop running past the plan's credits."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.decline = True
            with at(NOV_10):
                self.spend(1000 + 520_000)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                self.assertFalse(self.profile().is_usage_billing)
                self.assertFalse(ai_credits.has_completed_charge(self.profile()))
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 0)
                self.spend(1020)
                self.assertEqual(self.jev_requests_for_new_stories(), 0)

    def test_x_spend_shares_pool_applies_markup_and_deduplicates_charge_id(self):
        """X feeds require usage billing, consume included credits first at 1.5x wholesale cost,
        expose separate AI vs X breakdown + per-feed attribution, and dedup retries by charge_id."""
        free = self.make_user("xfreebilling")
        self.assertFalse(ai_credits.can_run_x(self.profile(free)))
        self.assertEqual(ai_credits.x_pause_reason(self.profile(free)), "billing_off")

        x_feed = Feed.objects.create(feed_address="https://x.com/newsblur", feed_title="@NewsBlur on X")
        Profile.objects.filter(user=free).update(is_usage_billing=True, stripe_id="cus_xfree")
        self.assertTrue(ai_credits.can_run_x(self.profile(free)))

        with at(DEC_10):
            # 10 posts * 750 cr ($0.075) + 1 lookup * 1,500 cr ($0.015) = 9,000 cr ($0.09)
            charged = ai_credits.spend_x(free.pk, x_feed.pk, posts=10, lookups=1, charge_id="chg-1")
            dup = ai_credits.spend_x(free.pk, x_feed.pk, posts=10, lookups=1, charge_id="chg-1")
            self.assertEqual(charged, 90_000)
            self.assertEqual(dup, 0)
            st = ai_credits.state(self.profile(free), include_x_feeds=True)
            self.assertEqual(st["used"], 9000)
            self.assertEqual(st["x_used"], 9000)
            self.assertEqual(st["ai_used"], 0)
            self.assertEqual(st["x_feeds"]["posts"], 10)
            self.assertEqual(st["x_feeds"]["lookups"], 1)
            self.assertEqual(st["x_feeds"]["post_credits"], 750)
            self.assertEqual(st["x_feeds"]["lookup_credits"], 1500)
            self.assertEqual(st["x_feeds"]["feeds"][0]["feed_id"], x_feed.pk)
            self.assertEqual(st["x_feeds"]["feeds"][0]["credits"], 9000)

        # Shared pool on a paid plan with included credits (Archive = 10,000 cr = $0.10).
        Profile.objects.filter(user=self.user).update(is_archive=True)
        self.turn_on_usage_billing()
        with at(DEC_10):
            self.spend(2000)  # AI filters: 2,000 cr
            ai_credits.spend_x(self.user.pk, x_feed.pk, posts=12, lookups=1, charge_id="chg-2")  # 10,500 cr
            st_arch = ai_credits.state(self.profile())
            self.assertEqual(st_arch["used"], 12_500)
            self.assertEqual(st_arch["ai_used"], 2000)
            self.assertEqual(st_arch["x_used"], 10_500)
            self.assertEqual(st_arch["overage_credits"], 2500)

    def test_the_forecast_follows_the_pace_since_filters_started(self):
        """Filters that started yesterday project from yesterday, not from a whole week."""
        Profile.objects.filter(user=self.user).update(is_archive=True)
        with at(datetime.datetime(2026, 11, 20, 8, 0)):
            self.spend(2000)
        with at(datetime.datetime(2026, 11, 21, 8, 0)):
            self.spend(2000)
        with at(datetime.datetime(2026, 11, 21, 12, 0)):
            forecast = ai_credits.state(self.profile())["forecast"]
        # 4,000 credits over a day and a half: the other 6,000 last until the evening of the 23rd.
        self.assertEqual(forecast["runs_out_on"], "2026-11-23")
        self.assertEqual(forecast["credits_per_day"], 2667)
        # Through Nov 30 that pace spends about 29,333 credits, 19,333 past the plan's 10,000,
        # which usage billing charges at 1 cent per 1,000.
        self.assertEqual(forecast["overage_usd"], 0.19)

    def test_a_server_without_stripe_billing_never_counts_credits(self):
        """A self-hosted NewsBlur pays Jev itself, so filters run for everyone."""
        free = self.make_user("creditselfhosted")
        with override_settings(
            AI_CREDITS_USAGE_BILLING=False,
            STRIPE_PRICE_TEXT_CLASSIFICATION="",
            STRIPE_PRICE_IMAGE_CLASSIFICATION="",
        ), at(NOV_10):
            self.spend(500)
            self.assertTrue(ai_credits.can_run(self.profile()))
            self.assertTrue(ai_credits.can_run(self.profile(free)))
            self.assertEqual(ai_credits.state(self.profile())["used"], 0)
