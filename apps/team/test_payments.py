"""The payment rows, receipts and refunds of a team's Stripe charges (apps/team/payments.py), through Stripe's webhook,
the history sync (Profile.setup_premium_history), the receipt view and the staff refund, against FakeStripeBilling. Every
charge for a team is one row of its own with the plan its invoice names, whatever else was charged that day, so revenue
counts it once, and a charge for a month's teammates alone gives nobody time of any plan whatever its amount."""

import datetime
import json
import re
import threading
from unittest.mock import patch

import stripe
from django.db import transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.profile.models import PaymentHistory, Profile
from apps.profile.tasks import EmailStaffNotification
from apps.team import months, payments, stripe_billing
from apps.team.models import (
    Team,
    TeamBillingMonth,
    TeamCharge,
    TeamOwnPlanCredit,
    TeamShareRefund,
)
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
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)

        renewal, switch = self.stripe.charged(owner)[1:]
        self.assertEqual(renewal, 4900 + 400)
        self.assertEqual(
            self.rows(owner)[1:],
            [
                (53, Team.PLAN_TEAM, self.local(self.at(12, 1)), None),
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
        self.assertEqual(charge.amount, 5700)
        row = self.charge_row(charge)
        self.assertEqual(
            (row.payment_amount, row.plan, row.period_end),
            (57, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year))),
        )
        # $6 for Ana's month and $2.20 for Ben's 11 days of 30 are $8.20, rounded down to $8.
        html, amounts, total = self.receipt(owner, row)
        self.assertIn("Premium Team base for December %s" % self.year, html)
        self.assertIn("December 1 to December 31, %s" % self.year, html)
        self.assertIn("Active teammates for November %s" % self.year, html)
        self.assertIn("ana: November 1 to November 30", html)
        self.assertIn("ben: November 20 to November 30", html)
        self.assertIn("Rounded down to whole dollars", html)
        self.assertEqual((amounts, total), ([4900, 600, 220, -20], 5700))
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
        self.assertEqual((amounts, total), ([4900], 4900))

    def test_an_own_plan_turned_to_credit_is_counted_once_and_pays_for_no_time_once_the_team_starts(self):
        # Premium Archive of their own, bought on May 10 and running to May 10 of the next year.
        self.pin_clock(self.at(5, 10, 12))
        archive_end = self.at(5, 10, 12) + 365 * 86400
        owner = self.reader("deskowner", "archive", premium_expire=self.local(archive_end))
        self.stripe.known_customer(owner)
        archive = self.stripe.subscribe(owner, "archive", period_end=self.local(archive_end))
        self.stripe_event("invoice.paid", self.stripe.invoice_event(archive))

        # Premium Team bought on October 20 at noon: its 202 days left of Archive's 365 are $54.79 of credit.
        self.pin_clock(self.at(10, 20, 12))
        subscription = self.buy_team(owner)
        team = self.owned_team(owner)
        self.assertEqual((archive.status, self.stripe.balance(owner)), ("canceled", -5479))
        self.assertEqual(self.premium_expire(owner), self.local(self.at(11, 1)))
        ana = self.joins("ana", team, self.at(10, 21))
        self.reads(ana, self.at(10, 22))
        # November's renewal, $49 and October's $2 of teammates, is paid from the credit with nothing charged.
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.reads(ana, self.at(11, 5))
        # December's, $49 and November's $6, takes the last $3.79 of it.
        december = self.renews(subscription, self.at(12, 1))
        self.run_bills(self.at(12, 1, 0, 5))
        self.charge_draft(subscription, december, self.at(12, 1, 1))

        # Each charge is one row: Archive's, whose time ended where the team began, the first part month's, and
        # December's, for what Stripe charged. November's, which nothing was charged for, has none.
        self.assertEqual(self.stripe.charged(owner), [9900, 1818, 5121])
        self.assertEqual(
            self.rows(owner),
            [
                (99, "archive", self.local(self.at(10, 20, 12)), None),
                (18, Team.PLAN_TEAM, self.local(self.at(11, 1)), None),
                (51, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year)), None),
            ],
        )
        self.assertEqual(
            list(
                TeamCharge.objects.filter(payment__user=owner)
                .order_by("pk")
                .values_list("charged_cents", flat=True)
            ),
            [1818, 5121],
        )
        self.assertEqual(self.premium_expire(owner), months.as_datetime(utc_new_year(self.year)))
        html, amounts, total = self.receipt(owner, self.charge_row(self.stripe.latest_charge(subscription)))
        self.assertIn("Paid from your account credit", html)
        self.assertEqual((amounts, total), ([4900, 600, -379], 5121))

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
        self.assertEqual(charge.amount, 1100 + 4900 + 600)
        row = PaymentHistory.objects.filter(user=owner, payment_amount__gt=0).latest("payment_date")
        self.assertEqual(
            (row.payment_amount, row.plan, row.period_end, row.payment_identifier),
            (66, Team.PLAN_TEAM, months.as_datetime(utc_new_year(self.year)), charge.id),
        )
        html, amounts, total = self.receipt(owner, row)
        self.assertIn("Premium Team base for December %s" % self.year, html)
        self.assertEqual((amounts, total), ([100] * 11 + [4900, 600], 6600))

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
        self.assertEqual((renewal.amount, teammates.amount), (4900, 400))

        # The teammates' charge refunded in Stripe's dashboard is that charge's row alone, and the team goes on.
        self.pin_clock(self.at(10, 3))
        self.stripe.refund(teammates.id)
        self.stripe_event("charge.refunded", {"id": teammates.id, "customer": teammates.customer})
        self.assertEqual(
            (self.charge_row(renewal).refunded, self.charge_row(teammates).refunded), (None, True)
        )
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

        # Staff refunding the latest payment on October 4 refund the unused share of the base October was paid with,
        # 28 of its 31 days, which ends the team now and bills nobody for the month it cut short, which Jo read in.
        self.reads(jo, self.at(10, 4))
        self.profile_post(self.staff, "refund_premium", user_id=owner.pk)

        share = int(renewal.amount * 28 / 31)
        self.assertEqual((renewal.amount_refunded, teammates.amount_refunded), (share, 400))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.span(team, self.at(10, 1)).status, TeamBillingMonth.STATUS_WAIVED)
        self.assertTrue(self.charge_row(renewal).refunded)
        self.assertEqual(self.refund_rows(owner), [-round(share / 100)])

    def refund_rows(self, user):
        """apps/team/test_payments.py: the dollars of the account's refund rows, oldest first."""
        return list(
            PaymentHistory.objects.filter(user=user, payment_amount__lt=0)
            .order_by("payment_date", "pk")
            .values_list("payment_amount", flat=True)
        )

    def renewal_with_teammates(self, username):
        """apps/team/test_payments.py: a team bought September 10 whose October renewal carries September's teammates
        with its base. Returns the owner, the subscription, the team and the renewal's charge."""
        owner, subscription, team = self.bought(username, self.at(9, 10))
        jo = self.joins("%sjo" % username, team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        october = self.renews(subscription, self.at(10, 1))
        self.run_bills(self.at(10, 1, 0, 5))
        self.charge_draft(subscription, october, self.at(10, 1, 1))
        renewal = self.stripe.latest_charge(subscription)
        self.assertGreater(renewal.amount, self.base)
        self.reads(jo, self.at(10, 5))
        return owner, subscription, team, renewal

    def staff_refund(self, owner, **post):
        """apps/team/test_payments.py: staff refund the account's latest payment in the User Admin dialog. Returns the
        answer."""
        return json.loads(self.profile_post(self.staff, "refund_premium", user_id=owner.pk, **post).content)

    def test_a_staff_refund_gives_back_the_unused_share_of_a_renewal_and_its_teammates_and_ends_the_team_for_good(
        self,
    ):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        # Staff refund the latest payment on October 11, and Stripe's notice of the refund arrives before their request
        # has finished.
        refund = stripe.Refund.create

        def notice_arrives_at_once(**params):
            made = refund(**params)
            self.stripe_event("charge.refunded", {"id": renewal.id, "customer": renewal.customer})
            return made

        self.pin_clock(self.at(10, 11))
        with patch.object(stripe.Refund, "create", side_effect=notice_arrives_at_once):
            answer = self.staff_refund(owner)

        # 21 of October's 31 days are left, and that share of the whole charge comes back, base and teammates alike,
        # which staff are shown.
        share = int(renewal.amount * 21 / 31)
        self.assertEqual(
            (renewal.amount_refunded, answer["code"], answer["refunded"]), (share, 1, share / 100)
        )
        # The team ends now, the month it cut short is waived, the charge stops carrying a plan beside a negative row of
        # what came back, and the subscription won't renew.
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.span(team, self.at(10, 1)).status, TeamBillingMonth.STATUS_WAIVED)
        self.assertTrue(self.charge_row(renewal).refunded)
        self.assertEqual(self.refund_rows(owner), [-round(share / 100)])
        self.assertTrue(subscription.cancel_at_period_end)

        # Stripe's later notices, which show the charge refunded only in part and October paid for, change nothing.
        self.stripe_event("charge.refunded", {"id": renewal.id, "customer": renewal.customer})
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        self.paid_invoice(owner, subscription.latest_invoice)

        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertTrue(self.charge_row(renewal).refunded)
        self.assertEqual(self.refund_rows(owner), [-round(share / 100)])
        # Staff asking again refund nothing more.
        self.assertEqual(self.staff_refund(owner)["refunded"], 0)
        self.assertEqual(len(self.stripe.refunds), 1)

    def test_a_staff_refund_of_a_first_part_month_gives_back_the_unused_share_of_its_own_period(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10, 12))
        purchase = self.stripe.latest_charge(subscription)

        self.pin_clock(self.at(5, 20))
        self.staff_refund(owner)

        # The purchase paid for May 10 at noon to June 1, 21 and a half days, of which 12 are left.
        self.assertEqual(purchase.amount_refunded, int(purchase.amount * 12 / 21.5))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)

    def test_a_staff_refund_after_a_partial_one_gives_back_no_more_than_the_charge_has_left(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        # Two hours into October staff refund $12 of it, which keeps the team, and then the latest payment, nearly all
        # of which is unused: more than the charge has left.
        self.pin_clock(self.at(10, 1, 2))
        self.staff_refund(owner, partial="true")
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        self.assertGreater(int(renewal.amount * (31 * 24 - 2) / (31 * 24)), renewal.amount - 1200)

        self.staff_refund(owner)

        # What the charge had left comes back, and the team ends.
        self.assertEqual(renewal.amount_refunded, renewal.amount)
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.refund_rows(owner), [-12, -round((renewal.amount - 1200) / 100)])

    def test_a_staff_refund_of_a_payment_whose_period_is_over_refunds_nothing_and_changes_nothing(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        # November's renewal is open as a draft that Stripe hasn't charged yet when staff refund the latest payment,
        # October's, whose month is over.
        self.renews(subscription, self.at(11, 1))
        self.pin_clock(self.at(11, 1, 0, 30))

        answer = self.staff_refund(owner)

        self.assertEqual((answer["code"], answer["refunded"]), (1, 0))
        self.assertEqual((self.stripe.refunds, self.refund_rows(owner)), ([], []))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        self.assertFalse(subscription.cancel_at_period_end)

    def test_a_receipt_of_a_payment_staff_refunded_the_unused_share_of_says_how_much_went_back_until_all_has(
        self,
    ):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        self.staff_refund(owner)

        # 21 of October's 31 days of the charge came back, and the receipt says how much of it.
        share = int(renewal.amount * 21 / 31)
        html, _, _ = self.receipt(owner, self.charge_row(renewal))
        self.assertIn(
            "$%.2f of this payment of $%.2f has been refunded." % (share / 100, renewal.amount / 100), html
        )
        self.assertNotIn("This payment has been refunded.", html)

        # The rest refunded later in Stripe's dashboard makes it a payment refunded whole.
        self.stripe.refund(renewal.id)
        self.stripe_event("charge.refunded", {"id": renewal.id, "customer": renewal.customer})

        html, _, _ = self.receipt(owner, self.charge_row(renewal))
        self.assertIn("This payment has been refunded.", html)
        self.assertNotIn("of this payment of", html)

    def assert_share_refund_finished(self, owner, subscription, team, renewal, share, month=10):
        """apps/team/test_payments.py: the unused share of the renewal, share cents, came back once, the team ended with
        the month it cut short, month, waived, the rows and the receipt say so, and the subscription won't renew.
        """
        self.assertEqual(self.stripe.refunds, [(renewal.id, share)])
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertEqual(self.span(team, self.at(month, 1)).status, TeamBillingMonth.STATUS_WAIVED)
        self.assertTrue(self.charge_row(renewal).refunded)
        self.assertEqual(self.refund_rows(owner), [-round(share / 100)])
        html, _, _ = self.receipt(owner, self.charge_row(renewal))
        self.assertIn(
            "$%.2f of this payment of $%.2f has been refunded." % (share / 100, renewal.amount / 100), html
        )
        self.assertTrue(subscription.cancel_at_period_end)

    def test_a_staff_refund_whose_renewal_stop_stripe_fails_stands_and_the_next_hour_stops_the_renewal(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        with patch.object(
            stripe.Subscription, "modify", side_effect=stripe.error.APIConnectionError("Timeout")
        ):
            answer = self.staff_refund(owner)

        # The refund stands and the team has ended, while the subscription still renews.
        share = int(renewal.amount * 21 / 31)
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertFalse(subscription.cancel_at_period_end)

        # The next hour stops it, and nothing more is refunded.
        self.backstop(self.at(10, 11, 1))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def stopped_before_stripe_was_asked(self, owner, at=None):
        """apps/team/test_payments.py: staff refund the owner's latest payment at at, a Unix time, or else on October
        11, and the request never reaches Stripe. Nothing is refunded and the team runs on."""
        self.pin_clock(at or self.at(10, 11))
        with patch.object(stripe.Refund, "create", side_effect=stripe.error.APIConnectionError("Timeout")):
            with self.assertRaises(stripe.error.APIConnectionError):
                self.staff_refund(owner)
        self.assertEqual((self.stripe.refunds, self.owned_team(owner).status), ([], Team.STATUS_ACTIVE))

    def test_a_staff_refund_stopped_before_stripe_was_asked_is_finished_within_the_day_for_its_first_amount(
        self,
    ):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.stopped_before_stripe_was_asked(owner)

        # Two hours on, when a little less of October is left, staff press again.
        self.pin_clock(self.at(10, 11, 2))
        answer = self.staff_refund(owner)

        # The 21 of October's 31 days the first press decided come back, once.
        share = int(renewal.amount * 21 / 31)
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def test_a_staff_refund_stopped_before_stripe_was_asked_is_decided_afresh_by_a_press_a_day_on(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.stopped_before_stripe_was_asked(owner)

        # Two days on, the team having run for them, staff press again.
        self.pin_clock(self.at(10, 13))
        answer = self.staff_refund(owner)

        # The 19 of October's 31 days left at this press come back, once.
        share = int(renewal.amount * 19 / 31)
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def test_a_staff_refund_stopped_after_stripe_refunded_is_finished_by_the_next_press_without_a_second_refund(
        self,
    ):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        # Stripe refunds the share, but its answer never arrives.
        refund = stripe.Refund.create

        def made_but_lost(**params):
            refund(**params)
            raise stripe.error.APIConnectionError("Timeout")

        with patch.object(stripe.Refund, "create", side_effect=made_but_lost):
            with self.assertRaises(stripe.error.APIConnectionError):
                self.staff_refund(owner)
        share = int(renewal.amount * 21 / 31)
        self.assertEqual(
            (renewal.amount_refunded, self.owned_team(owner).status), (share, Team.STATUS_ACTIVE)
        )

        # A day and an hour on, once Stripe has let go of the request's key, staff press again.
        self.pin_clock(self.at(10, 12, 1))
        answer = self.staff_refund(owner)

        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def test_a_staff_refund_stopped_before_the_renewal_was_stopped_is_finished_by_the_next_press(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        # The worker restarts once the refund and the end of the team have committed.
        with patch.object(
            stripe_billing, "_stop_share_refund_renewal", side_effect=RuntimeError("The worker restarted")
        ):
            with self.assertRaises(RuntimeError):
                self.staff_refund(owner)
        share = int(renewal.amount * 21 / 31)
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
        self.assertFalse(subscription.cancel_at_period_end)

        # Staff press again: nothing more is refunded, and the renewal stops.
        self.pin_clock(self.at(10, 11, 0, 10))
        answer = self.staff_refund(owner)

        self.assertEqual((answer["code"], answer["refunded"]), (1, 0))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def november_renews(self, subscription):
        """apps/team/test_payments.py: November renews the team, which no refund ended. Returns November's charge."""
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        return self.stripe.latest_charge(subscription)

    def test_a_staff_refund_stopped_before_stripe_was_asked_and_a_renewal_is_decided_afresh_for_the_newer_charge(
        self,
    ):
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        self.stopped_before_stripe_was_asked(owner)
        november = self.november_renews(subscription)

        self.pin_clock(self.at(11, 2))
        answer = self.staff_refund(owner)

        # The 29 of November's 30 days left come back from November's charge, once, and the team ends. October's
        # charge, whose month the team used, is left alone, and no refund of it waits.
        share = int(november.amount * 29 / 30)
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assert_share_refund_finished(owner, subscription, team, november, share, month=11)
        self.assertEqual(october.amount_refunded, 0)
        self.assertFalse(self.charge_row(october).refunded)
        self.assertFalse(TeamShareRefund.objects.filter(status=TeamShareRefund.STATUS_ASKED).exists())

    def test_a_staff_refund_stripe_made_before_a_renewal_is_finished_by_the_next_press_for_its_own_charge(
        self,
    ):
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        # Stripe refunds October's share, but its answer never arrives.
        refund = stripe.Refund.create

        def made_but_lost(**params):
            refund(**params)
            raise stripe.error.APIConnectionError("Timeout")

        with patch.object(stripe.Refund, "create", side_effect=made_but_lost):
            with self.assertRaises(stripe.error.APIConnectionError):
                self.staff_refund(owner)
        november = self.november_renews(subscription)

        self.pin_clock(self.at(11, 2))
        answer = self.staff_refund(owner)

        # The press finishes October's rows for the refund Stripe made on October 11, refunds nothing more, and leaves
        # November's charge, whose month the team keeps. The subscription won't renew after it.
        share = int(october.amount * 21 / 31)
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assertEqual(self.stripe.refunds, [(october.id, share)])
        self.assertEqual(november.amount_refunded, 0)
        self.assertTrue(self.charge_row(october).refunded)
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        self.assertTrue(subscription.cancel_at_period_end)

    def test_a_staff_refund_of_a_plan_of_the_owners_own_leaves_an_unfinished_team_refund_alone(self):
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        self.stopped_before_stripe_was_asked(owner)
        # Within the day, the owner buys Premium Archive of their own, and staff refund that payment, the latest.
        self.pin_clock(self.at(10, 11, 2))
        archive = self.stripe.subscribe(owner, "archive")
        self.stripe_event("invoice.paid", self.stripe.invoice_event(archive))
        archive_charge = self.stripe.latest_charge(archive)

        self.staff_refund(owner)

        # Only the Archive payment comes back, and the team runs on.
        self.assertEqual([charge_id for charge_id, _ in self.stripe.refunds], [archive_charge.id])
        self.assertEqual(october.amount_refunded, 0)
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

    def test_a_staff_refund_stopped_before_stripe_was_asked_then_a_hand_over_leaves_only_the_hand_overs_refund(
        self,
    ):
        self.settle_hand_overs()
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        # Late in October, so the charge has room left for the kept share after the hand over's refund.
        self.stopped_before_stripe_was_asked(owner, self.at(10, 25))
        # Within the day, the owner hands the team over, which gives back the unused base.
        self.handed_over(owner, self.at(10, 25, 1), self.at(10, 25, 2))
        hand_over_refunds = list(self.stripe.refunds)
        self.assertEqual([charge_id for charge_id, _ in hand_over_refunds], [october.id])

        self.pin_clock(self.at(10, 25, 3))
        answer = self.staff_refund(owner)

        # Nothing more is asked of Stripe, and no refund of the charge waits.
        self.assertEqual((answer["code"], answer["refunded"]), (1, 0))
        self.assertEqual(self.stripe.refunds, hand_over_refunds)
        self.assertFalse(TeamShareRefund.objects.filter(status=TeamShareRefund.STATUS_ASKED).exists())

    def test_a_staff_refund_stopped_before_stripe_was_asked_then_a_dispute_refunds_nothing_more(self):
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        self.stopped_before_stripe_was_asked(owner, self.at(10, 25))
        # Within the day, the owner disputes the charge, which ends the team.
        self.pin_clock(self.at(10, 25, 2))
        october["disputed"] = True
        self.stripe_event("charge.dispute.created", {"id": "dp_1", "charge": october.id})
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)

        self.pin_clock(self.at(10, 25, 3))
        answer = self.staff_refund(owner)

        self.assertEqual((answer["code"], answer["refunded"]), (1, 0))
        self.assertEqual(self.stripe.refunds, [])
        self.assertFalse(TeamShareRefund.objects.filter(status=TeamShareRefund.STATUS_ASKED).exists())

    def test_a_staff_refund_stripe_refuses_keeps_nothing_so_the_next_press_decides_afresh(self):
        owner, subscription, team, renewal = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 11))
        refusal = stripe.error.InvalidRequestError("This charge can't be refunded now.", "charge")
        with patch.object(stripe.Refund, "create", side_effect=refusal):
            answer = self.staff_refund(owner)

        # Staff hear Stripe's refusal, and nothing is kept or ended.
        self.assertEqual(answer["code"], -1)
        self.assertFalse(TeamShareRefund.objects.exists())
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

        # Two hours on, staff press again, and what is left of October at this press comes back.
        self.pin_clock(self.at(10, 11, 2))
        answer = self.staff_refund(owner)

        share = int(renewal.amount * (21 * 24 - 2) / (31 * 24))
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assert_share_refund_finished(owner, subscription, team, renewal, share)

    def test_a_staff_refund_stripe_made_before_a_hand_over_is_finished_by_the_next_press_asking_nothing_more(
        self,
    ):
        self.settle_hand_overs()
        owner, subscription, team, october = self.renewal_with_teammates("deskowner")
        self.pin_clock(self.at(10, 25))
        # Stripe refunds the share, but its answer never arrives.
        refund = stripe.Refund.create

        def made_but_lost(**params):
            refund(**params)
            raise stripe.error.APIConnectionError("Timeout")

        with patch.object(stripe.Refund, "create", side_effect=made_but_lost):
            with self.assertRaises(stripe.error.APIConnectionError):
                self.staff_refund(owner)
        share = int(october.amount * 7 / 31)
        # Within the day, the owner hands the team over. The share already given back covers the unused base, so the
        # hand over gives back nothing more.
        self.handed_over(owner, self.at(10, 25, 1), self.at(10, 25, 2))
        self.assertEqual(self.stripe.refunds, [(october.id, share)])

        self.pin_clock(self.at(10, 25, 3))
        answer = self.staff_refund(owner)

        # The press finishes the rows for the refund Stripe made, and asks Stripe for nothing more.
        self.assertEqual((answer["code"], answer["refunded"]), (1, share / 100))
        self.assertEqual(self.stripe.refunds, [(october.id, share)])
        self.assertTrue(self.charge_row(october).refunded)
        self.assertEqual(self.refund_rows(owner), [-round(share / 100)])
        self.assertEqual(
            list(TeamShareRefund.objects.values_list("status", flat=True)), [TeamShareRefund.STATUS_REFUNDED]
        )

    def test_a_hand_over_whose_refund_stripe_refuses_in_part_tells_staff_what_went_back_and_what_didnt(self):
        self.settle_hand_overs()
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.pin_clock(self.at(11, 11))
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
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

        # Of Enterprise's $28.96 for the 11 days left, the switch's charge gave back $11.00 and the renewal's $17.96
        # wasn't.
        self.assertEqual(self.staff_events(), ["team_handover_partly_refunded"])
        body = EmailStaffNotification.delay.call_args.kwargs["body"]
        for amount in ("$28.96", "$11.00", "$17.96"):
            self.assertIn(amount, body)
        self.assertEqual(
            list(
                PaymentHistory.objects.filter(user=owner, payment_amount__lt=0).values_list(
                    "payment_amount", flat=True
                )
            ),
            [-11],
        )
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been refunded $11, the unused part of the month", old_owner_email.body)
        self.assertIn(
            "You paid $79 a month for the team, plus $9 for each other teammate", old_owner_email.body
        )
        # Part of it went back, so it is never tried again: later hours refund nothing more and tell nobody more.
        for at in (self.at(11, 20, 1), self.at(11, 21, 1)):
            self.backstop(at)
        self.assertEqual(self.stripe.charges[1].amount_refunded, 0)
        self.assertEqual(self.staff_events(), ["team_handover_partly_refunded"])
        self.assertEqual(len(self.mail_to(owner)[mail_sent:]), 1)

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

    def test_two_staff_refunds_of_a_teams_latest_payment_at_once_refund_its_unused_share_once(self):
        self.pin_clock(self.mid_month())
        owner, subscription = self.team_owner("teamowner")
        charge = self.stripe.latest_charge(subscription)
        # Ten days on, staff refund the latest payment twice at once, and the second request waits on the team the
        # first has locked.
        self.pin_clock(self.mid_month() + 10 * 24 * 3600)
        first = []

        def refund_latest_payment():
            return Profile.objects.get(user=owner).refund_latest_stripe_payment()

        _, second = self.while_held(lambda: first.append(refund_latest_payment()), refund_latest_payment)

        self.assertEqual(second, 0)
        self.assertEqual(self.stripe.refunds, [(charge.id, round(first[0] * 100))])
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)


def utc_new_year(year):
    """apps/team/test_payments.py: January 1 of the year after year, 00:00 UTC, as a Unix time."""
    return int(datetime.datetime(year + 1, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
