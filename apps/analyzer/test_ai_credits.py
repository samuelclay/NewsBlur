"""Tests for monthly usage credits and usage billing past them (apps/analyzer/ai_credits.py)."""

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


def spend_credits(user_id, credits):
    """The reader's text classifiers read enough stories to spend this many credits (cents), the
    way LLMCostTracker.record_usage charges each request (test_ai_credits.py)."""
    stories = round(credits * ai_credits.TEXT_STORIES_PER_CREDIT)
    ai_credits.spend(user_id, "story_classification", story_count=stories)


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
        """The reader's classifiers run up this many credits of Jev requests."""
        spend_credits((user or self.user).pk, credits)

    def turn_on_usage_billing(self, limit=None):
        Profile.objects.filter(user=self.user).update(
            is_usage_billing=True, stripe_id="cus_credits", usage_billing_limit=limit
        )

    def new_story(self):
        return {
            "story_hash": "%s:credit%s" % (self.feed.pk, uuid.uuid4().hex[:8]),
            "story_feed_id": self.feed.pk,
            "story_title": "Dodgers win in the 10th",
            "story_content": "<p>Baseball.</p>",
            "image_urls": [],
        }

    def jev_requests_for_new_stories(self):
        """How many Jev requests a fetch with new stories makes for the reader."""
        from apps.analyzer.test_jev import fake_jev

        with fake_jev() as api:
            MClassifierPrompt.classify_stories(self.user.pk, [self.new_story()])
        return len(api.requests)

    @contextmanager
    def jev_charging_credits(self, cost_usd):
        """Route Jev requests to a FakeJev whose every request costs cost_usd, and charge them
        through LLMCostTracker.record_usage as production does, keeping its cost records out
        of the shared analytics Mongo and Redis (test_ai_credits.py)."""
        from apps.analyzer.test_jev import fake_jev
        from utils.llm_costs import LLMCostTracker

        record_usage = LLMCostTracker.record_usage
        with fake_jev() as api, patch.object(LLMCostTracker, "calculate_cost", return_value=cost_usd), patch(
            "apps.monitor.models.MLLMCost.save"
        ), patch("apps.statistics.rllm_costs.RLLMCosts.record"):
            # fake_jev stubs record_usage out, so put the real one back behind the stub.
            LLMCostTracker.record_usage.side_effect = record_usage
            yield api

    def test_filters_pause_at_the_plans_credits_until_the_1st(self):
        """Premium includes 10 credits, $0.10: classifiers run until the reader has spent exactly
        that, then wait for the month to turn over."""
        with at(NOV_10):
            self.spend(9.98)
            self.assertEqual(self.jev_requests_for_new_stories(), 1)
            self.spend(0.02)
            self.assertEqual(self.jev_requests_for_new_stories(), 0)
            state = ai_credits.state(self.profile())
            self.assertEqual(state["used"], 10)
            self.assertEqual(state["pause_reason"], "credits")
            self.assertEqual(state["resets_on"], "2026-12-01")
        # The reader still subscribes to the feed, so their filters are picked up again.
        self.assertIn(self.user.pk, MClassifierPrompt.feed_has_prompt_subscribers(self.feed.pk))
        with at(DEC_1):
            self.assertEqual(self.jev_requests_for_new_stories(), 1)

    def test_fifty_stories_through_text_classifiers_cost_one_credit_whatever_jev_charged(self):
        """Jev reads text stories 20 to a request (apps/analyzer/jev.py), whatever each request
        costs and however many of the reader's classifiers it carries. The reader pays a flat
        credit for every 50 stories, and nothing for a classifier's description."""
        from utils.llm_costs import LLMCostTracker

        MClassifierPrompt.objects.create(
            user_id=self.user.pk, feed_id=self.feed.pk, prompt="politics", classifier_type="focus"
        )
        stories = [self.new_story() for _ in range(50)]
        with at(DEC_10), self.jev_charging_credits(cost_usd=0.37) as api:
            MClassifierPrompt.classify_stories(self.user.pk, stories)
            LLMCostTracker.record_usage(
                provider="anthropic",
                model="claude-haiku-4-5",
                feature="classifier_description",
                input_tokens=900,
                user_id=self.user.pk,
            )
        self.assertEqual(len(api.requests), 3)
        with at(DEC_10):
            self.assertEqual(ai_credits.state(self.profile())["used"], 1)

    def test_ten_stories_through_image_classifiers_cost_one_credit(self):
        """Each story's images go to Jev in a request of their own (apps/analyzer/jev.py)."""
        from utils.llm_costs import LLMCostTracker

        with at(DEC_10), self.jev_charging_credits(cost_usd=0.02):
            for _ in range(10):
                LLMCostTracker.record_usage(
                    provider="openrouter",
                    model="jev",
                    feature="vision_classification",
                    input_tokens=4000,
                    user_id=self.user.pk,
                    metadata={"story_count": 1, "filter_count": 2, "image_count": 3},
                )
            self.assertEqual(ai_credits.state(self.profile())["used"], 1)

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
                self.spend(120, user=user)
            self.assertFalse(ai_credits.can_run(self.profile()))
            self.assertFalse(ai_credits.can_run(self.profile(archive)))
            self.assertTrue(ai_credits.can_run(self.profile(pro)))
            self.assertFalse(ai_credits.can_run(self.profile(free)))
        self.assertNotIn(free.pk, MClassifierPrompt.feed_has_prompt_subscribers(self.feed.pk))

    def test_only_premium_alone_is_offered_premium_archives_credits(self):
        """Premium Pro and Archive Extra set is_archive, so neither is offered Archive."""
        archive = self.make_user("upgradearchive", is_premium=True, is_archive=True)
        extra = self.make_user("upgradeextra", is_premium=True, is_archive=True, is_archive_extra=True)
        pro = self.make_user("upgradepro", is_premium=True, is_archive=True, is_pro=True)
        free = self.make_user("upgradefree")
        with at(DEC_10):
            self.assertEqual(ai_credits.state(self.profile())["upgrade_credits"], 100)
            for user in (archive, extra, pro, free):
                self.assertIsNone(ai_credits.state(self.profile(user))["upgrade_credits"], user.username)

    def test_archive_extra_runs_on_premium_archives_credits(self):
        """Premium Archive Extra is Premium Archive with more Listen time, so it gets Archive's credits."""
        extra = self.make_user("creditextra", is_premium=True, is_archive=True, is_archive_extra=True)
        with at(NOV_10):
            self.spend(90, user=extra)
            self.assertTrue(ai_credits.can_run(self.profile(extra)))
            self.spend(30, user=extra)
            self.assertFalse(ai_credits.can_run(self.profile(extra)))

    def test_running_out_emails_the_reader_once_a_month(self):
        free = self.make_user("creditfreemail")
        with at(NOV_10):
            self.spend(9.8)
            self.emailed.assert_not_called()
            self.spend(0.4)
            self.spend(2)
            self.spend(6, user=free)
        self.assertEqual([c.args for c in self.emailed.call_args_list], [(self.user.pk, "credits")])
        with at(DEC_1):
            self.spend(10.2)
        self.assertEqual(self.emailed.call_count, 2)

    def test_the_paused_email_says_why_and_links_to_usage_billing(self):
        mail.outbox = []
        Profile.objects.filter(user=self.user).update(usage_billing_limit="2.00")
        with at(NOV_10):
            self.spend(10.2)
            self.profile().send_ai_credits_paused_email("credits")
            self.profile().send_ai_credits_paused_email("limit")
        self.assertEqual(len(mail.outbox), 2)
        credits_email, limit_email = mail.outbox
        # Premium's 10 credits, counted in cents rather than the old thousandths of a cent.
        self.assertIn("all 10 of this month's credits", credits_email.body)
        self.assertIn("December 1", credits_email.body)
        self.assertIn("usage billing", credits_email.body)
        self.assertIn("$2.00", limit_email.body)
        for email in mail.outbox:
            self.assertIn("?next=ai_credits", email.body)

    def run_immediate_charges(self):
        """Run the charge ai_credits queues at $5 or $10 of overage as it would run on Celery."""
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
                # First immediate charge fires at $5 (500 credits).
                self.spend(10 + 500)
                self.assertEqual(invoices.charged, [500])
                # Next $6 waits for month-end because subsequent immediate charges fire at $10.
                self.spend(600)
                self.assertEqual(self.jev_requests_for_new_stories(), 1)
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(invoices.charged, [500])
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(invoices.charged, [500, 600], "Charged once, 600 credits at 1 cent each")
        self.emailed.assert_not_called()

    def test_this_months_overage_waits_however_early_the_monthly_job_runs(self):
        """The job runs daily, so on Dec 3 it must still leave December's overage alone."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices, self.run_immediate_charges():
            with at(datetime.datetime(2026, 12, 2, 9, 0)):
                self.spend(10 + 500)
                self.spend(600)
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
                self.spend(ai_credits.MONTHLY_CREDITS_PREMIUM + 300)
            with at(JAN_1):
                ai_credits.charge_last_month(self.profile())
                self.assertEqual(invoices.charged, [])
                self.spend(ai_credits.MONTHLY_CREDITS_PREMIUM + 250)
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
                self.spend(10 + 499.98)
                self.assertEqual(invoices.charged, [])
                self.spend(0.02)
                self.assertEqual(invoices.charged, [500])
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 0)
                self.assertEqual(ai_credits.state(self.profile())["immediate_charge_usd"], 10.0)
                self.assertTrue(ai_credits.state(self.profile())["has_completed_charge"])

                # Second charge waits until $10 (1,000 credits), not $5.
                self.spend(600)
                self.assertEqual(invoices.charged, [500])
                self.spend(399.98)
                self.assertEqual(invoices.charged, [500])
                self.spend(0.02)
                self.assertEqual(invoices.charged, [500, 1000])
                self.spend(550)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [500, 1000, 550], "What came after is charged with the month")

    def test_the_monthly_limit_pauses_filters_and_caps_the_bill(self):
        self.turn_on_usage_billing(limit="6.00")
        with FakeStripeInvoices().installed() as invoices:
            with at(NOV_10):
                self.spend(10 + 400)
                self.assertEqual(self.jev_requests_for_new_stories(), 1)
                self.spend(400)
                self.assertEqual(self.jev_requests_for_new_stories(), 0)
                self.assertEqual(ai_credits.state(self.profile())["pause_reason"], "limit")
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [600])
        self.assertEqual([c.args for c in self.emailed.call_args_list], [(self.user.pk, "limit")])

    def test_an_invoice_for_a_fraction_of_a_credit_charges_whole_cents(self):
        """Credits add up in thousandths of a cent, so an invoice can come to a fraction of a
        credit. It charges the whole cents and says so, and its metadata keeps the thousandths of a
        cent invoices have always kept (apps/profile/views.py usage_billing_history reads them)."""
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            with at(NOV_10):
                self.spend(10 + 520.5)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
        self.assertEqual(invoices.charged, [520])
        self.assertEqual(invoices.created[0]["metadata"]["credits"], 520_500)
        self.assertIn("520 credits at 1 cent each", invoices.created[0]["description"])

    def test_credits_stripe_couldnt_invoice_are_charged_next_time(self):
        self.turn_on_usage_billing()
        with FakeStripeInvoices().installed() as invoices:
            invoices.fail_create = True
            with at(NOV_10):
                self.spend(10 + 520)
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
                self.spend(10 + 520)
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
                self.spend(10 + 520)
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
                self.spend(10 + 520)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
            self.assertEqual(ai_credits.unbilled_millicents(self.profile()), 0)

            cancel_invoice = ai_credits._cancel_invoice
            overlapping = []

            def settle_again_meanwhile(invoice_id):
                if not overlapping:
                    overlapping.append(True)
                    ai_credits.settle_pending_invoices(self.profile())
                return cancel_invoice(invoice_id)

            with patch("apps.analyzer.ai_credits._cancel_invoice", side_effect=settle_again_meanwhile):
                ai_credits.settle_pending_invoices(self.profile())
        self.assertEqual(ai_credits.unbilled_millicents(self.profile()), 520_000)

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
                self.spend(10 + 520)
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
                self.spend(10 + 520)
            with at(DEC_1):
                ChargeMonthlyAICreditOverage()
            self.assertEqual(ai_credits.unbilled_millicents(self.profile()), 0)
            with patch("apps.profile.tasks.EmailStaffNotification.delay"):
                stripe_usage_billing_invoice_failed(None, full_json={"data": {"object": declined}})
            self.assertFalse(self.profile().is_usage_billing)

            with at(DEC_1 + datetime.timedelta(days=1)):
                ChargeMonthlyAICreditOverage()
            self.assertEqual(len(invoices.cancelled), 1)
            self.assertEqual(ai_credits.unbilled_millicents(self.profile()), 520_000)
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
                self.spend(10 + 520)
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
                self.spend(10 + 520)
            with at(DEC_1):
                ai_credits.charge_last_month(self.profile())
                self.assertFalse(self.profile().is_usage_billing)
                self.assertFalse(ai_credits.has_completed_charge(self.profile()))
                self.assertEqual(ai_credits.state(self.profile())["unbilled_usd"], 0)
                self.spend(10.2)
                self.assertEqual(self.jev_requests_for_new_stories(), 0)

    def test_x_posts_with_media_cost_double_and_expanded_quotes_add_one(self):
        """X feeds require usage billing, consume included credits first at 1 credit a post, 2 for
        a post with its own photos or video and 1 more for each expanded quote, expose separate
        classifier vs X breakdown + per-feed attribution, and dedup retries by charge_id."""
        free = self.make_user("xfreebilling")
        self.assertFalse(ai_credits.can_run_x(self.profile(free)))
        self.assertEqual(ai_credits.x_pause_reason(self.profile(free)), "billing_off")

        x_feed = Feed.objects.create(feed_address="https://x.com/newsblur", feed_title="@NewsBlur on X")
        Profile.objects.filter(user=free).update(is_usage_billing=True, stripe_id="cus_xfree")
        self.assertTrue(ai_credits.can_run_x(self.profile(free)))

        with at(DEC_10):
            # 7 plain posts (7) + 3 with media (6) + 2 expanded quotes (2) = 15 credits ($0.15).
            charged = ai_credits.spend_x(
                free.pk, x_feed.pk, posts=10, media_posts=3, quoted_posts=2, charge_id="chg-1"
            )
            dup = ai_credits.spend_x(
                free.pk, x_feed.pk, posts=10, media_posts=3, quoted_posts=2, charge_id="chg-1"
            )
            self.assertEqual(charged, 150_000)
            self.assertEqual(dup, 0)
            st = ai_credits.state(self.profile(free), include_x_feeds=True)
            self.assertEqual(st["used"], 15)
            self.assertEqual(st["x_used"], 15)
            self.assertEqual(st["ai_used"], 0)
            self.assertEqual(
                (st["x_feeds"]["posts"], st["x_feeds"]["media_posts"], st["x_feeds"]["quoted_posts"]),
                (10, 3, 2),
            )
            self.assertEqual(st["x_feeds"]["feeds"][0]["feed_id"], x_feed.pk)
            self.assertEqual(st["x_feeds"]["feeds"][0]["credits"], 15)

        # Shared pool on a paid plan with included credits (Archive = 100 credits = $1.00).
        Profile.objects.filter(user=self.user).update(is_archive=True)
        self.turn_on_usage_billing()
        with at(DEC_10):
            self.spend(20)  # Classifiers: 20 credits
            ai_credits.spend_x(self.user.pk, x_feed.pk, posts=90, charge_id="chg-2")  # 90 credits
            st_arch = ai_credits.state(self.profile())
            self.assertEqual(st_arch["used"], 110)
            self.assertEqual(st_arch["ai_used"], 20)
            self.assertEqual(st_arch["x_used"], 90)
            self.assertEqual(st_arch["overage_credits"], 10)

    def test_the_legacy_payload_describes_the_same_dollars(self):
        """iOS and Android builds that count 1,000 credits to the cent read ai_credits with that
        rate hardcoded, and newer clients read usage_credits in cents. Both have to describe the
        same dollars, in the types the old builds parse (apps/analyzer/ai_credits.py payloads)."""
        x_feed = Feed.objects.create(feed_address="https://x.com/legacypayload", feed_title="@legacy on X")
        self.turn_on_usage_billing()
        with at(DEC_10):
            self.spend(7.5)
            ai_credits.spend_x(self.user.pk, x_feed.pk, posts=4, media_posts=1, charge_id="chg-legacy")
            both = ai_credits.payloads(self.profile(), include_x_feeds=True)
        new, legacy = both["usage_credits"], both["ai_credits"]

        self.assertEqual(legacy["credit_usd"] * 1000, 0.01, "1,000 credits = $0.01")
        self.assertEqual(new["credit_usd"], 0.01)
        for key in (
            "included",
            "used",
            "ai_used",
            "x_used",
            "remaining",
            "overage_credits",
            "upgrade_credits",
        ):
            self.assertIsInstance(legacy[key], int, key)
            self.assertAlmostEqual(legacy[key] * legacy["credit_usd"], new[key] * new["credit_usd"], 6, key)
        self.assertEqual((new["included"], legacy["included"]), (10, 10_000))
        # 7.5 credits of classifiers, then 3 plain X posts and 1 with a photo.
        self.assertEqual((new["used"], legacy["used"]), (12.5, 12_500))
        self.assertAlmostEqual(
            legacy["forecast"]["credits"] * legacy["credit_usd"],
            new["forecast"]["credits"] * new["credit_usd"],
            3,
        )
        legacy_x, new_x = legacy["x_feeds"], new["x_feeds"]
        self.assertAlmostEqual(legacy_x["used"] * legacy["credit_usd"], new_x["used"] * new["credit_usd"], 6)
        self.assertAlmostEqual(
            legacy_x["feeds"][0]["credits"] * legacy["credit_usd"],
            new_x["feeds"][0]["credits"] * new["credit_usd"],
            6,
        )
        self.assertAlmostEqual(
            legacy_x["post_credits"] * legacy["credit_usd"],
            new["prices"]["x_post_credits"] * new["credit_usd"],
            6,
        )
        self.assertEqual((legacy_x["lookup_credits"], legacy_x["lookup_usd"]), (0, 0.0), "Lookups are free")
        for key in (
            "overage_usd",
            "unbilled_usd",
            "minimum_charge_usd",
            "immediate_charge_usd",
            "monthly_limit",
        ):
            self.assertEqual(legacy[key], new[key], key)

    def test_the_forecast_follows_the_pace_since_filters_started(self):
        """Filters that started yesterday project from yesterday, not from a whole week."""
        Profile.objects.filter(user=self.user).update(is_archive=True)
        with at(datetime.datetime(2026, 11, 20, 8, 0)):
            self.spend(20)
        with at(datetime.datetime(2026, 11, 21, 8, 0)):
            self.spend(20)
        with at(datetime.datetime(2026, 11, 21, 12, 0)):
            forecast = ai_credits.state(self.profile())["forecast"]
        # 40 credits over a day and a half: the other 60 last until the evening of the 23rd.
        self.assertEqual(forecast["runs_out_on"], "2026-11-23")
        self.assertEqual(forecast["credits_per_day"], 26.67)
        # Through Nov 30 that pace spends about 293.33 credits, 193.33 past the plan's 100,
        # which usage billing charges at 1 cent each.
        self.assertEqual(forecast["overage_usd"], 1.93)

    def test_a_server_without_stripe_billing_never_counts_credits(self):
        """A self-hosted NewsBlur pays Jev itself, so filters run for everyone."""
        free = self.make_user("creditselfhosted")
        with override_settings(
            AI_CREDITS_USAGE_BILLING=False,
            STRIPE_PRICE_TEXT_CLASSIFICATION="",
            STRIPE_PRICE_IMAGE_CLASSIFICATION="",
        ), at(NOV_10):
            self.spend(50)
            self.assertTrue(ai_credits.can_run(self.profile()))
            self.assertTrue(ai_credits.can_run(self.profile(free)))
            self.assertEqual(ai_credits.state(self.profile())["used"], 0)
