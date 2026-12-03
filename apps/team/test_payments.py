"""The payment rows, receipts and refunds of a team's Stripe charges (apps/team/payments.py), through Stripe's webhook,
the history sync (Profile.setup_premium_history), the receipt view and the staff refund, against FakeStripeBilling. Every
charge for a team is one row of its own with the plan its invoice names, whatever else was charged that day, so revenue
counts it once, and a charge for a month's teammates alone gives nobody time of any plan whatever its amount."""

import datetime
import re
import threading
from unittest.mock import patch

import stripe
from django.db import transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.profile.models import PaymentHistory
from apps.profile.tasks import EmailStaffNotification
from apps.team import months, payments
from apps.team.models import Team, TeamBillingMonth, TeamCharge, TeamOwnPlanCredit
from apps.team.month_bill import SPAN_METADATA
from apps.team.test_month_bill import MonthBillMixin
from apps.team.tests import TeamStripeMixin


class Test_TeamPayments(MonthBillMixin, TestCase):
    """apps/team/payments.py: a team's charges as payment rows and receipts."""

    def rows(self, user):
        """apps/team/test_payments.py: the account's Stripe payments, oldest first, as (dollars, plan, the end of the
        period paid for, refunded)."""
        return list(
            PaymentHistory.objects.filter(user=user, payment_provider="stripe", payment_amount__gt=0)
            .order_by("payment_date", "pk")
            .values_list("payment_amount", "plan", "period_end", "refunded")
        )

    def local(self, unix_time):
        return months.as_datetime(unix_time)

    def charge_row(self, charge):
        return PaymentHistory.objects.get(payment_identifier=charge.id)

    def receipt(self, user, row):
        """apps/team/test_payments.py: the receipt page of a payment row, the cents of each amount it lists, and its total
        in cents."""
        html = self.client_for(user).get(reverse("profile-invoice", args=[row.pk])).content.decode()
        amounts = [self.cents(amount) for amount in re.findall(r'<td class="amount">([^<]+)</td>', html)]
        [total] = re.findall(r'Total Paid</span>\s*<span class="value">([^<]+)</span>', html)
        return re.sub(r"\s+", " ", html), amounts, self.cents(total)

    def cents(self, amount):
        sign = -1 if amount.startswith("-") else 1
        return sign * int(round(float(amount.lstrip("-$")) * 100))

    def paid_invoice(self, user, invoice_id):
        """apps/team/test_payments.py: Stripe tells NewsBlur an invoice of the account's was paid."""
        self.stripe_event("invoice.paid", {"id": invoice_id, "customer": self.stripe.customer_id(user)})

    def teammates_invoice(self, user, cents, plan, span_start, span_end):
        """apps/team/test_payments.py: a month's teammates charged on an invoice of their own, as the hourly backstop,
        a hand over or a cancelled team's last month bills them (apps/team/month_bill.py), and Stripe's notice that
        it was paid. Returns its charge."""
        key = "team-teammates-%s-%s" % (self.team.pk, span_start)
        customer = self.stripe.customer_id(user)
        invoice = stripe.Invoice.create(
            customer=customer,
            collection_method="charge_automatically",
            auto_advance=False,
            pending_invoice_items_behavior="exclude",
            metadata={SPAN_METADATA: key},
        )
        stripe.InvoiceItem.create(
            customer=customer,
            invoice=invoice.id,
            amount=cents,
            currency="usd",
            period={"start": span_start, "end": span_end},
            metadata={SPAN_METADATA: key, "newsblur_plan": plan},
        )
        stripe.Invoice.finalize_invoice(invoice.id, auto_advance=True)
        stripe.Invoice.pay(invoice.id)
        self.paid_invoice(user, invoice.id)
        return self.stripe.charges[-1]

    def cancelled_with_teammates(self, username, teammates):
        """apps/team/test_payments.py: a Premium Team bought on October 10 whose teammates each read in November, all of
        which they held a seat for, and which its owner cancelled. Stripe ends it on December 1, and a few minutes on
        its last month's teammates are charged on an invoice of their own. Returns the owner, the subscription and that
        invoice."""
        owner, subscription, team = self.bought(username, self.at(10, 10, 12))
        readers = [
            self.joins("%s%s" % (username, number), team, self.at(10, 10, 13)) for number in range(teammates)
        ]
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        for reader in readers:
            self.reads(reader, self.at(11, 2))
        self.pin_clock(self.at(11, 10))
        self.profile_post(owner, "cancel_premium")
        self.pin_clock(self.at(12, 1))
        subscription["status"] = "canceled"
        self.stripe_event("customer.subscription.deleted", self.stripe.subscription_event(subscription))
        self.run_bills(self.at(12, 1, 0, 5))
        [invoice] = self.stripe.own_invoices(owner)
        self.paid_invoice(owner, invoice["id"])
        return owner, subscription, invoice

    def test_a_charge_for_a_months_teammates_alone_names_its_team_plan_and_buys_no_time_at_any_amount(self):
        # Two teammates held a seat all of November: $12, on December 1, after the team's last paid month.
        owner, subscription, invoice = self.cancelled_with_teammates("deskowner", 2)

        self.assertEqual(self.stripe.charged(owner)[-1], 1200)
        self.assertEqual(self.premium_expire(owner), self.local(self.at(12, 1)))
        self.assertEqual(self.rows(owner)[-1], (12, Team.PLAN_TEAM, self.local(self.at(12, 1)), None))

        # An old owner on no team of their own pays their last teammates at every price a year of a plan once cost,
        # each on November 20, after a hand over.
        former = self.reader("formerowner")
        self.stripe.known_customer(former)
        amounts = (1200, 2400, 3600, 9900, 15900, 29900)
        for hour, cents in enumerate(amounts):
            self.pin_clock(self.at(11, 20, hour + 1))
            last = self.teammates_invoice(
                former, cents, Team.PLAN_TEAM_ENTERPRISE, self.at(11, 1), self.at(11, 20)
            )

        self.assertEqual(
            self.rows(former),
            [
                (cents // 100, Team.PLAN_TEAM_ENTERPRISE, self.local(self.at(11, 20)), None)
                for cents in amounts
            ],
        )
        self.assertEqual((self.plan_of(former), self.premium_expire(former)), ("free", None))
        html, line_amounts, total = self.receipt(former, self.charge_row(last))
        self.assertIn("Active teammates for November %s" % self.year, html)
        self.assertEqual((line_amounts, total), ([29900], 29900))

    def test_two_charges_on_one_day_keep_a_row_each_and_each_its_plan(self):
        # November's renewal at 01:00, its base and October's teammates, and a switch to Enterprise at 09:00.
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        ana = self.joins("ana", team, self.at(10, 11))
        self.reads(ana, self.at(10, 12))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.pin_clock(self.at(11, 1, 9))
        self.profile_post(owner, "switch_stripe_subscription", plan=Team.PLAN_TEAM_ENTERPRISE)

        renewal, switch = self.stripe.charged(owner)[1:]
        self.assertEqual(renewal, 2900 + 400)
        self.assertEqual(
            self.rows(owner)[1:],
            [
                (33, Team.PLAN_TEAM, self.local(self.at(12, 1)), None),
                (round(switch / 100), Team.PLAN_TEAM_ENTERPRISE, self.local(self.at(12, 1)), None),
            ],
        )
        self.assertEqual(TeamCharge.objects.filter(payment__user=owner).count(), 3)

        # A cancelled team's last teammates are charged at 00:05 on December 1, and its owner, who bought Premium
        # Archive of their own while owning it, renews it at 06:00 the same day.
        owner, subscription, invoice = self.cancelled_with_teammates("cancelled", 1)
        self.pin_clock(self.at(12, 1, 6))
        archive = self.stripe.subscribe(owner, "archive")
        self.stripe_event("invoice.paid", self.stripe.invoice_event(archive))

        self.assertEqual(
            [(amount, plan) for amount, plan, _, _ in self.rows(owner)[-2:]],
            [(6, Team.PLAN_TEAM), (99, "archive")],
        )
        self.assertGreater(self.premium_expire(owner), self.local(self.at(12, 1)) + self.days(360))

    def test_a_renewal_row_pays_for_the_month_its_base_began_and_its_receipt_adds_up_to_the_charge(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        ana = self.joins("ana", team, self.at(10, 10, 13))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        ben = self.joins("ben", team, self.at(11, 20))
        self.reads(ana, self.at(11, 5))
        self.reads(ben, self.at(11, 21))

        december = self.renews(subscription, self.at(12, 1))
        self.run_bills(self.at(12, 1, 0, 5))
        self.charge_draft(subscription, december, self.at(12, 1, 1))

        # December's base and November's teammates in one charge, paying for December.
        charge = self.stripe.latest_charge(subscription)
        self.assertEqual(charge.amount, 3700)
        row = self.charge_row(charge)
        self.assertEqual(
            (row.payment_amount, row.plan, row.period_end),
            (37, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year))),
        )
        # $6 for Ana's month and $2.20 for Ben's 11 days of 30 are $8.20, rounded down to $8.
        html, amounts, total = self.receipt(owner, row)
        self.assertIn("Premium Team base for December %s" % self.year, html)
        self.assertIn("December 1 to December 31, %s" % self.year, html)
        self.assertIn("Active teammates for November %s" % self.year, html)
        self.assertIn("ana: November 1 to November 30", html)
        self.assertIn("ben: November 20 to November 30", html)
        self.assertIn("Rounded down to whole dollars", html)
        self.assertEqual((amounts, total), ([2900, 600, 220, -20], 3700))
        self.assertEqual(sum(amounts), total)

        # December's teammates are never charged: its renewal draft is charged without them and Stripe refuses the
        # backstop's invoice for three days, so their span is failed. January's receipt says so.
        self.reads(ana, self.at(12, 3))
        january = self.renews(subscription, utc_new_year(self.year), notify=False)
        self.charge_draft(subscription, january, utc_new_year(self.year) + 3600)
        self.stripe.deleted_customers.add(subscription.customer)
        for day in (1, 2, 4):
            self.backstop(utc_new_year(self.year) + (day - 1) * 86400 + 3 * 3600)
        self.assertEqual(self.span(team, self.at(12, 1)).status, TeamBillingMonth.STATUS_FAILED)

        html, amounts, total = self.receipt(owner, self.charge_row(self.stripe.latest_charge(subscription)))
        self.assertIn("Premium Team base for January %s" % (self.year + 1), html)
        self.assertIn("Active teammates for December %s: not charged" % self.year, html)
        self.assertEqual((amounts, total), ([2900], 2900))

    def test_an_own_plan_turned_to_credit_is_counted_once_and_pays_for_no_time_once_the_team_starts(self):
        # Premium Archive of their own, bought on February 20 and running to February 20 of the next year.
        self.pin_clock(self.at(2, 20, 12))
        archive_end = self.at(2, 20, 12) + 365 * 86400
        owner = self.reader("deskowner", "archive", premium_expire=self.local(archive_end))
        self.stripe.known_customer(owner)
        archive = self.stripe.subscribe(owner, "archive", period_end=self.local(archive_end))
        self.stripe_event("invoice.paid", self.stripe.invoice_event(archive))

        # Premium Team bought on October 20 at noon: its 123 days left of Archive's 365 are $33.36 of credit.
        self.pin_clock(self.at(10, 20, 12))
        subscription = self.buy_team(owner)
        team = self.owned_team(owner)
        self.assertEqual((archive.status, self.stripe.balance(owner)), ("canceled", -3336))
        self.assertEqual(self.premium_expire(owner), self.local(self.at(11, 1)))
        ana = self.joins("ana", team, self.at(10, 21))
        self.reads(ana, self.at(10, 22))
        # November's renewal, $29 and October's $2 of teammates, is paid from the credit with nothing charged.
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.reads(ana, self.at(11, 5))
        # December's, $29 and November's $6, takes the last $2.36 of it.
        december = self.renews(subscription, self.at(12, 1))
        self.run_bills(self.at(12, 1, 0, 5))
        self.charge_draft(subscription, december, self.at(12, 1, 1))

        # Each charge is one row: Archive's, whose time ended where the team began, the first part month's, and
        # December's, for what Stripe charged. November's, which nothing was charged for, has none.
        self.assertEqual(self.stripe.charged(owner), [9900, 1076, 3264])
        self.assertEqual(
            self.rows(owner),
            [
                (99, "archive", self.local(self.at(10, 20, 12)), None),
                (11, Team.PLAN_TEAM, self.local(self.at(11, 1)), None),
                (33, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year)), None),
            ],
        )
        self.assertEqual(
            list(
                TeamCharge.objects.filter(payment__user=owner)
                .order_by("pk")
                .values_list("charged_cents", flat=True)
            ),
            [1076, 3264],
        )
        self.assertEqual(self.premium_expire(owner), months.as_datetime(utc_new_year(self.year)))
        html, amounts, total = self.receipt(owner, self.charge_row(self.stripe.latest_charge(subscription)))
        self.assertIn("Paid from your account credit", html)
        self.assertEqual((amounts, total), ([2900, 600, -236], 3264))

    def test_an_own_plan_ended_as_credit_whose_invoices_stripe_wont_give_has_its_rows_ended_by_a_later_hour_once(
        self,
    ):
        self.pin_clock(self.at(2, 20, 12))
        archive_end = self.at(2, 20, 12) + 365 * 86400
        owner = self.reader("deskowner", "archive", premium_expire=self.local(archive_end))
        self.stripe.known_customer(owner)
        archive = self.stripe.subscribe(owner, "archive", period_end=self.local(archive_end))
        self.stripe_event("invoice.paid", self.stripe.invoice_event(archive))
        # Stripe can't be reached the first time Archive's invoices are asked for.
        list_invoices = stripe.Invoice.list
        asked = []

        def unreachable_once(**params):
            if params.get("subscription") == archive.id:
                asked.append(params)
                if len(asked) == 1:
                    raise stripe.error.APIConnectionError("Stripe can't be reached")
            return list_invoices(**params)

        self.patch(stripe.Invoice, "list", side_effect=unreachable_once)

        # Premium Team bought on October 20 at noon ends Archive at once, its unused part credited, and its row still
        # pays for Archive's year until its invoices can be read.
        self.pin_clock(self.at(10, 20, 12))
        self.buy_team(owner)
        self.assertEqual((archive.status, self.stripe.balance(owner)), ("canceled", -3336))
        credit = TeamOwnPlanCredit.objects.get(subscription_id=archive.id)
        self.assertEqual((credit.ended_date, credit.settled_date), (self.local(self.at(10, 20, 12)), None))
        self.assertEqual(self.premium_expire(owner), self.local(archive_end))

        # The next hour ends Archive's row where Archive ended, and its premium_expire comes back to the team's.
        self.backstop(self.at(10, 20, 13))
        self.assertEqual(self.rows(owner)[0], (99, "archive", self.local(self.at(10, 20, 12)), None))
        self.assertEqual(self.premium_expire(owner), self.local(self.at(11, 1)))
        settled = TeamOwnPlanCredit.objects.get(pk=credit.pk).settled_date
        self.assertIsNotNone(settled)

        # The hour after reads nothing more and changes nothing.
        self.backstop(self.at(10, 20, 14))
        self.assertEqual(len(asked), 2)
        self.assertEqual(TeamOwnPlanCredit.objects.get(pk=credit.pk).settled_date, settled)
        self.assertEqual(self.premium_expire(owner), self.local(self.at(11, 1)))

    def test_a_renewal_whose_base_line_comes_on_its_invoices_second_page_is_named_by_it(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        ana = self.joins("ana", team, self.at(10, 10, 13))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.reads(ana, self.at(11, 5))
        # Staff add eleven $1 items in Stripe's dashboard, which wait for the next invoice. Stripe lists them first,
        # so December's renewal comes with ten of them, and its base and teammates lines are on the next page.
        self.pin_clock(self.at(11, 20))
        for _ in range(11):
            stripe.InvoiceItem.create(
                customer=subscription.customer, amount=100, currency="usd", description="Adjustment"
            )
        december = self.renews(subscription, self.at(12, 1))
        self.run_bills(self.at(12, 1, 0, 5))
        self.charge_draft(subscription, december, self.at(12, 1, 1))

        charge = self.stripe.latest_charge(subscription)
        self.assertEqual(charge.amount, 1100 + 2900 + 600)
        row = PaymentHistory.objects.filter(user=owner, payment_amount__gt=0).latest("payment_date")
        self.assertEqual(
            (row.payment_amount, row.plan, row.period_end, row.payment_identifier),
            (46, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year)), charge.id),
        )
        html, amounts, total = self.receipt(owner, row)
        self.assertIn("Premium Team base for December %s" % self.year, html)
        self.assertEqual((amounts, total), ([100] * 11 + [2900, 600], 4600))

    def test_a_plans_first_charge_carrying_the_teams_last_month_pays_for_that_plans_month_alone(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10))
        kim = self.joins("kim", team, self.at(5, 10, 1))
        self.reads(kim, self.at(5, 12))
        self.pin_clock(self.at(5, 15))
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        # At the 1st the team's subscription moves to Pro of the owner's own, whose first invoice carries May's
        # teammates.
        self.pin_clock(self.at(6, 1))
        self.stripe.reach_next_phase(subscription, invoice_status="draft")
        pro = subscription.latest_invoice
        self.stripe_event("invoice.created", self.stripe.invoice_created_event(pro))
        self.run_bills(self.at(6, 1, 0, 5))
        self.charge_draft(subscription, pro, self.at(6, 1, 1))

        # $29 for Pro's month and $4 of teammates: a month of Pro, not a year at an amount no plan sells at.
        pro_end = subscription.current_period_end
        self.assertEqual(self.premium_expire(owner), self.local(pro_end))
        row = self.charge_row(self.stripe.latest_charge(subscription))
        self.assertEqual((row.payment_amount, row.plan, row.period_end), (33, "pro", self.local(pro_end)))
        html, amounts, total = self.receipt(owner, row)
        self.assertIn("NewsBlur Premium Pro Subscription", html)
        self.assertIn("Active teammates for May %s" % self.year, html)
        self.assertIn("kim: May 10 to May 31", html)
        self.assertEqual((amounts, total), ([2900, 425, -25], 3300))

    def test_a_staff_refund_of_the_latest_payment_refunds_the_teams_base_not_its_teammates_alone(self):
        owner, subscription, team = self.bought("deskowner", self.at(9, 10))
        jo = self.joins("jo", team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        # October's renewal is charged with its base alone, and the backstop charges September's teammates after it.
        october = self.renews(subscription, self.at(10, 1), notify=False)
        self.charge_draft(subscription, october, self.at(10, 1, 1))
        self.backstop(self.at(10, 1, 3))
        [teammates_invoice] = self.stripe.own_invoices(owner)
        self.paid_invoice(owner, teammates_invoice["id"])
        renewal, teammates = [
            charge for charge in self.stripe.charges if charge.customer == subscription.customer
        ][1:]
        self.assertEqual((renewal.amount, teammates.amount), (2900, 400))

        # The teammates' charge refunded in Stripe's dashboard is that charge's row alone, and the team goes on.
        self.pin_clock(self.at(10, 3))
        self.stripe.refund(teammates.id)
        self.stripe_event("charge.refunded", {"id": teammates.id, "customer": teammates.customer})
        self.assertEqual(
            (self.charge_row(renewal).refunded, self.charge_row(teammates).refunded), (None, True)
        )
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

        # Staff refunding the latest payment refund the base October was paid with, which ends the team now and
        # bills nobody for the month it cut short, which Jo read in.
        self.reads(jo, self.at(10, 4))
        self.profile_post(self.staff, "refund_premium", user_id=owner.pk)

        self.assertEqual((renewal.amount_refunded, teammates.amount_refunded), (2900, 400))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.span(team, self.at(10, 1)).status, TeamBillingMonth.STATUS_WAIVED)
        self.assertTrue(self.charge_row(renewal).refunded)

    def test_a_hand_over_whose_refund_stripe_refuses_in_part_tells_staff_what_went_back_and_what_didnt(self):
        self.settle_hand_overs()
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.pin_clock(self.at(11, 11))
        self.profile_post(owner, "switch_stripe_subscription", plan=Team.PLAN_TEAM_ENTERPRISE)
        self.pin_clock(self.at(11, 15))
        heir, team = self.heir_of(owner)
        mail_sent = len(self.mail_to(owner))
        # Stripe refunds the switch's charge and refuses the renewal's.
        refund = stripe.Refund.create

        def refuses_the_renewals(charge, amount=None):
            if charge == self.stripe.charges[1].id:
                raise stripe.error.InvalidRequestError("This charge can't be refunded now.", "charge")
            return refund(charge=charge, amount=amount)

        with patch.object(stripe.Refund, "create", side_effect=refuses_the_renewals):
            self.pin_clock(self.at(11, 20))
            self.stripe.known_customer(heir)
            self.team_checkout(heir)
            self.stripe.complete_checkout(heir)
            self.stripe_event("invoice.paid", self.stripe.invoice_event(self.stripe.subscriptions[-1]))

        # Of Enterprise's $17.96 for the 11 days left, the switch's charge gave back $7.33 and the renewal's $10.63
        # wasn't.
        self.assertEqual(self.staff_events(), ["team_handover_partly_refunded"])
        body = EmailStaffNotification.delay.call_args.kwargs["body"]
        for amount in ("$17.96", "$7.33", "$10.63"):
            self.assertIn(amount, body)
        self.assertEqual(
            list(
                PaymentHistory.objects.filter(user=owner, payment_amount__lt=0).values_list(
                    "payment_amount", flat=True
                )
            ),
            [-7],
        )
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been refunded $7.33", old_owner_email.body)
        self.assertIn(
            "You paid $49 a month for the team, plus $9 for each other teammate", old_owner_email.body
        )

    def test_a_payment_recorded_before_charges_were_named_at_a_retired_team_price_names_its_plan_and_gives_none(
        self,
    ):
        # A charge on the archived $79 Premium Team price, which the sync recorded as a row of no plan before it named
        # charges.
        self.pin_clock(self.at(4, 10))
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        subscription = self.stripe._new_subscription(
            buyer, ["price_team_79"], self.at(4, 10), self.at(4, 10), self.at(5, 10)
        )
        self.stripe.invoice(subscription, "paid", 7900, "subscription_create")
        charge = self.stripe.latest_charge(subscription)
        PaymentHistory.objects.create(
            user=buyer,
            payment_date=datetime.datetime.fromtimestamp(charge.created),
            payment_amount=79,
            payment_provider="stripe",
        )

        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))

        self.assertEqual((self.plan_of(buyer), self.premium_expire(buyer)), ("free", None))
        self.assertEqual(
            list(
                PaymentHistory.objects.filter(user=buyer).values_list(
                    "payment_amount", "plan", "payment_identifier"
                )
            ),
            [(79, Team.PLAN_TEAM, charge.id)],
        )
        html, amounts, total = self.receipt(buyer, self.charge_row(charge))
        self.assertEqual(total, 7900)


class Test_TeamPaymentsAtOnce(TeamStripeMixin, TransactionTestCase):
    """Real commits, so two notices of one charge can race."""

    def test_two_notices_of_one_charge_at_once_leave_one_payment_row(self):
        owner = self.reader("teamowner")
        self.stripe.known_customer(owner)
        subscription = self.stripe.subscribe(owner, Team.PLAN_TEAM)
        [charge] = stripe.Charge.list(customer=subscription.customer, expand=["data.invoice"]).data
        # The second notice looks for the charge's row before the first has committed one, and goes on only once it
        # has.
        first_committed = threading.Event()
        look_for_row = payments._charge_row

        def looks_before_the_first_commits(user, charge_id, paid_at):
            row = look_for_row(user, charge_id, paid_at)
            if threading.current_thread() is not threading.main_thread():
                first_committed.wait(timeout=10)
            return row

        self.patch(payments, "_charge_row", side_effect=looks_before_the_first_commits)

        def first_notice():
            payments.record_team_charge(owner, charge)
            transaction.on_commit(first_committed.set)

        self.while_held(first_notice, lambda: payments.record_team_charge(owner, charge))

        rows = PaymentHistory.objects.filter(user=owner, payment_identifier=charge.id)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(TeamCharge.objects.get(charge_id=charge.id).payment_id, rows.get().pk)


def utc_new_year(year):
    """apps/team/test_payments.py: January 1 of the year after year, 00:00 UTC, as a Unix time."""
    return int(datetime.datetime(year + 1, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
