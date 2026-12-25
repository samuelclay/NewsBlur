"""The month's bill for a team's active teammates (apps/team/month_bill.py), through Stripe's webhook, BillTeamMonth and
the hourly TeamProGrants, against FakeStripeBilling. Every teammate other than the payer who read in a span of the
team's billing pays the teammate rate for the share of the whole calendar month in UTC they held a seat, kept to the
cent, and the span's total, rounded down to whole dollars, is one line on the renewal draft Stripe opens on the 1st, or
on an invoice of its own where no draft carries it. A span is billed once, or waived, however often Stripe sends its
events and whichever of the task and the backstop runs."""

from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import stripe
from django.db import DatabaseError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.profile.models import Profile
from apps.profile.tasks import EmailStaffNotification
from apps.team import months
from apps.team.billing import end_comp
from apps.team.models import (
    Team,
    TeamBillingMonth,
    TeamHandOverRefund,
    TeamMonthlyReader,
)
from apps.team.tasks import SettleHandOver, TeamProGrants
from apps.team.tests import TeamStripeMixin, utc_time


class MonthBillMixin(TeamStripeMixin):
    """apps/team/test_month_bill.py: dates in a year to come whose February has 28 days, so every month's length is
    known, and the bases Stripe charges for Premium Team and Premium Team Enterprise ($49 and $79)."""

    def setUp(self):
        super().setUp()
        self.year = self.common_year()
        self.base = self.stripe.amount(Team.PLAN_TEAM)
        self.enterprise_base = self.stripe.amount(Team.PLAN_TEAM_ENTERPRISE)

    def at(self, month, day, hour=0, minute=0):
        return utc_time(self.year, month, day, hour, minute)

    def bought(self, username, at, plan=Team.PLAN_TEAM):
        """apps/team/test_month_bill.py: an account buys a team through Stripe Checkout at at, a Unix time. Returns the
        owner, the subscription and the team."""
        self.pin_clock(at)
        owner = self.reader(username)
        subscription = self.buy_team(owner, plan)
        return owner, subscription, self.owned_team(owner)

    def span(self, team, start):
        return TeamBillingMonth.objects.get(team=team, span_start=months.as_datetime(start))

    def shares(self, span):
        return [(share["username"], share["cents"]) for share in span.shares]

    def handed_over(self, owner, asked_at, paid_at):
        """apps/team/test_month_bill.py: the owner asks a new teammate to take the team over at asked_at, who pays for it
        through Stripe Checkout at paid_at, Unix times. Returns the heir."""
        self.pin_clock(asked_at)
        heir, _ = self.heir_of(owner)
        self.pin_clock(paid_at)
        self.stripe.known_customer(heir)
        self.team_checkout(heir)
        self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(self.stripe.subscriptions[-1]))
        return heir

    def charges_of(self, subscription):
        """apps/team/test_month_bill.py: every charge Stripe made to the subscription's customer, oldest first."""
        return [charge for charge in self.stripe.charges if charge.customer == subscription.customer]

    def staff_notice(self, event_type):
        """apps/team/test_month_bill.py: the body of the one staff notice of event_type."""
        [body] = [
            call.kwargs["body"]
            for call in EmailStaffNotification.delay.call_args_list
            if call.kwargs["event_type"] == event_type
        ]
        return body


class Test_TeamMonthBill(MonthBillMixin, TestCase):
    """apps/team/month_bill.py: a month's teammates on the renewal draft of the 1st."""

    def test_a_months_teammates_go_on_its_renewal_draft_as_one_line_rounded_down_to_whole_dollars(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 20, 12))
        ana = self.joins("ana", team, self.at(10, 21))
        self.joins("cal", team, self.at(10, 21))
        october = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, october, self.at(11, 1, 1))
        # November has 30 days. Ana holds a seat all of it, Ben joins on the 20th, Cal reads nothing, and the owner,
        # who pays for the month, reads too.
        ben = self.joins("ben", team, self.at(11, 20))
        self.reads(ana, self.at(11, 5))
        self.reads(ben, self.at(11, 21))
        self.reads(owner, self.at(11, 22))

        december = self.renews(subscription, self.at(12, 1))
        self.run_bills(self.at(12, 1, 0, 5))

        # $6 for Ana and 11 of 30 days of $6 for Ben come to $8.20, and the line charges $8.
        [item] = self.stripe.items
        self.assertEqual(
            (item.invoice, item.amount, item.description, dict(item.period)),
            (
                december,
                800,
                "Active teammates, November: 2",
                {"start": self.at(11, 1), "end": self.at(12, 1)},
            ),
        )
        november = self.span(team, self.at(11, 1))
        self.assertEqual(
            (november.status, november.teammates, november.teammates_cents, november.stripe_item_id),
            (TeamBillingMonth.STATUS_BILLED, 2, 800, item.id),
        )
        self.assertEqual(self.shares(november), [("ana", 600), ("ben", 220)])
        # Stripe charges the draft an hour on: December's base and November's teammates in one charge.
        self.charge_draft(subscription, december, self.at(12, 1, 1))
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base, self.base + 800])

    def test_a_first_part_months_teammates_pay_their_share_of_the_whole_month_on_the_first_1st(self):
        # February has 28 days, and the team starts on the 10th at noon.
        owner, subscription, team = self.bought("deskowner", self.at(2, 10, 12))
        dana = self.joins("dana", team, self.at(2, 10, 13))
        self.reads(dana, self.at(2, 11))

        march = self.renews(subscription, self.at(3, 1))
        self.run_bills(self.at(3, 1, 0, 5))

        # 18 days and 11 hours of February's 28 are $3.95 of $6, so $3.
        [item] = self.stripe.items_on(march)
        self.assertEqual((item.amount, item.period.start), (300, self.at(2, 10, 12)))
        self.assertEqual(self.shares(self.span(team, self.at(2, 10, 12))), [("dana", 395)])

    def test_a_teammate_pays_only_for_the_time_they_held_a_seat_however_often_they_came_and_went(self):
        owner, subscription, team = self.bought("deskowner", self.at(8, 20, 12))
        eve = self.joins("eve", team, self.at(8, 21))
        september = self.renews(subscription, self.at(9, 1))
        self.run_bills(self.at(9, 1, 0, 5))
        # September's renewal fails, the team lapses on the 3rd, and comes back on the 8th when Stripe collects it.
        self.stripe.declines.add(subscription.customer)
        self.pin_clock(self.at(9, 1, 1))
        self.stripe.finish_draft(september)
        self.reads(eve, self.at(9, 2))
        self.pin_clock(self.at(9, 3))
        self.lapse(owner)
        self.stripe.declines.clear()
        self.pin_clock(self.at(9, 8))
        self.stripe.pay_latest_invoice(subscription)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        # Eve leaves on the 16th, comes back on the 26th and reads again.
        self.pin_clock(self.at(9, 16))
        self.leave(eve, team)
        self.pin_clock(self.at(9, 26))
        self.join(eve, self.join_link_token(team, owner))
        self.reads(eve, self.at(9, 27))

        october = self.renews(subscription, self.at(10, 1))
        self.run_bills(self.at(10, 1, 0, 5))

        # She held a seat from the 1st to the 3rd, the 8th to the 16th and the 26th on: 15 of 30 days, $3.
        [item] = self.stripe.items_on(october)
        self.assertEqual(item.amount, 300)
        [share] = self.span(team, self.at(9, 1)).shares
        self.assertEqual(
            share["held"],
            [
                [self.at(9, 1), self.at(9, 3)],
                [self.at(9, 8), self.at(9, 16)],
                [self.at(9, 26), self.at(10, 1)],
            ],
        )

    def test_teammates_are_priced_at_the_plan_their_month_ended_on(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10))
        fay = self.joins("fay", team, self.at(5, 11))
        june = self.renews(subscription, self.at(6, 1))
        self.run_bills(self.at(6, 1, 0, 5))
        self.charge_draft(subscription, june, self.at(6, 1, 1))
        self.reads(fay, self.at(6, 2))
        # Enterprise from June 20, and back to Team two minutes into July, before June's teammates are billed.
        self.pin_clock(self.at(6, 20))
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)

        july = self.renews(subscription, self.at(7, 1))
        self.pin_clock(self.at(7, 1, 0, 2))
        self.switch_plan(owner, Team.PLAN_TEAM)
        self.run_bills(self.at(7, 1, 0, 5))

        # All of June at Enterprise's $9.
        [item] = self.stripe.items_on(july)
        self.assertEqual((item.amount, item.metadata["newsblur_plan"]), (900, Team.PLAN_TEAM_ENTERPRISE))
        self.assertEqual(self.owned_team(owner).plan, Team.PLAN_TEAM)

    def test_reading_while_staff_comped_the_team_is_not_billed_when_it_is_bought_later_that_month(self):
        # Staff comped the team (TeamProMixin). A teammate reads on April 5, the comp ends on the 10th, and the owner
        # buys the team on the 15th.
        member = self.reader("member")
        self.pin_clock(self.at(4, 1))
        self.join(member)
        self.reads(member, self.at(4, 5))
        self.pin_clock(self.at(4, 10))
        self.committed(end_comp, self.team, self.staff)
        self.pin_clock(self.at(4, 15))
        subscription = self.buy_team(self.owner)
        self.assertEqual(self.owned_team(self.owner).status, Team.STATUS_ACTIVE)

        may = self.renews(subscription, self.at(5, 1))
        self.run_bills(self.at(5, 1, 0, 5))

        self.assertEqual(self.stripe.items_on(may), [])
        april = self.span(self.team, self.at(4, 15))
        self.assertEqual((april.status, april.teammates), (TeamBillingMonth.STATUS_BILLED, 0))

    def test_teammates_who_come_to_less_than_a_dollar_add_no_line_and_their_month_is_billed_nothing(self):
        owner, subscription, team = self.bought("deskowner", self.at(4, 10))
        gus = self.joins("gus", team, self.at(4, 29))
        self.reads(gus, self.at(4, 29, 1))

        may = self.renews(subscription, self.at(5, 1))
        self.run_bills(self.at(5, 1, 0, 5))

        # Two days of April's 30 are 40 cents, rounded down to nothing.
        self.assertEqual(self.stripe.items, [])
        april = self.span(team, self.at(4, 10))
        self.assertEqual(
            (april.status, april.teammates, april.teammates_cents, april.stripe_invoice_id),
            (TeamBillingMonth.STATUS_BILLED, 1, 0, None),
        )
        self.assertEqual(self.shares(april), [("gus", 40)])
        self.charge_draft(subscription, may, self.at(5, 1, 1))
        self.backstop(self.at(5, 1, 3))
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base])
        self.assertEqual(self.stripe.own_invoices(owner), [])

    def test_a_month_is_billed_once_when_its_record_is_lost_and_stripe_sends_its_draft_again(self):
        owner, subscription, team = self.bought("deskowner", self.at(3, 10))
        hal = self.joins("hal", team, self.at(3, 10, 1))
        self.reads(hal, self.at(3, 11))
        april = self.renews(subscription, self.at(4, 1))
        # The task adds the line, and its record of it never commits.
        with patch.object(TeamBillingMonth, "save", side_effect=DatabaseError("the connection was lost")):
            with self.assertRaises(DatabaseError):
                self.run_bills(self.at(4, 1, 0, 5))

        # Stripe sends the draft's event again, and once more after its task has run.
        self.pin_clock(self.at(4, 1, 0, 6))
        self.stripe_event("invoice.created", self.stripe.invoice_created_event(april))
        self.run_bills(self.at(4, 1, 0, 10))
        self.pin_clock(self.at(4, 1, 0, 20))
        self.stripe_event("invoice.created", self.stripe.invoice_created_event(april))
        self.run_bills(self.at(4, 1, 0, 25))
        self.charge_draft(subscription, april, self.at(4, 1, 1))
        self.backstop(self.at(4, 1, 3))

        # 21 days and 23 hours of March's 31 are $4.25, so one line of $4.
        [item] = self.stripe.items
        march = self.span(team, self.at(3, 10))
        self.assertEqual(
            (march.status, march.stripe_invoice_id, march.stripe_item_id, item.invoice, item.amount),
            (TeamBillingMonth.STATUS_BILLED, april, item.id, april, 400),
        )
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base + 400])
        self.assertEqual(self.stripe.own_invoices(owner), [])

    def test_stripe_hears_no_error_from_a_draft_whatever_goes_wrong_queueing_its_bill(self):
        owner, subscription, team = self.bought("deskowner", self.at(9, 10))
        jo = self.joins("jo", team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        october = self.renews(subscription, self.at(10, 1), notify=False)
        self.queued_bills.side_effect = ConnectionError("the task queue can't be reached")

        # The webhook answers each of these with 200 (TeamStripeMixin.stripe_event).
        for event in (self.stripe.invoice_created_event(october), {"id": "in_of_no_subscription"}, {}):
            self.stripe_event("invoice.created", event)

        self.assertEqual(self.stripe.items, [])
        self.assertEqual(self.span(team, self.at(9, 10)).status, TeamBillingMonth.STATUS_OPEN)

    def test_a_declined_card_on_a_switch_between_the_team_plans_keeps_the_teams_plan_and_its_waiting_switch(
        self,
    ):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10))
        # The owner has asked to move to Pro of their own once the month paid for ends.
        self.pin_clock(self.at(5, 11))
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        self.stripe.declines.add(subscription.customer)
        self.pin_clock(self.at(5, 12))

        response = self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)

        query = parse_qs(urlparse(response["Location"]).query)
        self.assertEqual((query["next"], query["team_purchase"]), (["team"], ["card_declined"]))
        self.assertEqual(self.stripe.plan_of(subscription.plan.id), Team.PLAN_TEAM)
        self.assertEqual(subscription.status, "active")
        # Pro still waits for June 1 in Stripe, and Stripe's next notice leaves the team as it was.
        phases = self.stripe.schedules[subscription.schedule]["phases"]
        self.assertEqual(
            (phases[0]["end_date"], phases[1]["items"][0]["price"]),
            (self.at(6, 1), Profile.plan_to_stripe_price("pro")),
        )
        self.stripe_event("customer.subscription.updated", self.stripe.subscription_event(subscription))
        team = self.owned_team(owner)
        self.assertEqual((team.plan, team.pending_plan), (Team.PLAN_TEAM, "pro"))

    def test_an_individual_subscribers_renewal_draft_costs_the_webhook_one_lookup_of_open_spans(self):
        subscriber = self.reader("subscriber", "premium")
        self.stripe.known_customer(subscriber)
        subscription = self.stripe.subscribe(subscriber, "premium")
        self.stripe.renew(subscription)

        with CaptureQueriesContext(connection) as queries:
            self.stripe_event(
                "invoice.created", self.stripe.invoice_created_event(subscription.latest_invoice)
            )
            # An invoice of no subscription, as for credits, looks nothing up.
            self.stripe_event(
                "invoice.created", {"id": "in_of_no_subscription", "customer": subscription.customer}
            )

        [lookup] = [query["sql"] for query in queries.captured_queries]
        self.assertIn('FROM "team_teambillingmonth"', lookup)
        self.queued_bills.assert_not_called()

    def test_the_payer_is_never_billed_as_a_teammate_of_their_own_span(self):
        owner, subscription, team = self.bought("deskowner", self.at(7, 10))
        lin = self.joins("lin", team, self.at(7, 10, 1))
        self.reads(lin, self.at(7, 11))
        # The owner is a reader of the span they pay for, as a hand over at the turn of a month, or a fix made to the
        # data, can leave them.
        TeamMonthlyReader.objects.create(
            team=team,
            user_id=owner.pk,
            username=owner.username,
            span_start=months.as_datetime(self.at(7, 10)),
            first_read_date=months.as_datetime(self.at(7, 12)),
        )

        august = self.renews(subscription, self.at(8, 1))
        self.run_bills(self.at(8, 1, 0, 5))

        # Lin's 21 days and 23 hours of July's 31 are $4.25, so $4, and the owner's own seat adds nothing.
        [item] = self.stripe.items_on(august)
        self.assertEqual(item.amount, 400)
        self.assertEqual(self.shares(self.span(team, self.at(7, 10))), [("lin", 425)])

    def test_a_line_already_on_the_draft_is_kept_when_stripes_key_no_longer_answers(self):
        owner, subscription, team = self.bought("deskowner", self.at(3, 10))
        hal = self.joins("hal", team, self.at(3, 10, 1))
        self.reads(hal, self.at(3, 11))
        april = self.renews(subscription, self.at(4, 1))
        with patch.object(TeamBillingMonth, "save", side_effect=DatabaseError("the connection was lost")):
            with self.assertRaises(DatabaseError):
                self.run_bills(self.at(4, 1, 0, 5))
        # Stripe no longer gives back what the item's idempotency key made, as it doesn't a day on.
        self.stripe.idempotency.clear()

        self.pin_clock(self.at(4, 1, 0, 6))
        self.stripe_event("invoice.created", self.stripe.invoice_created_event(april))
        self.run_bills(self.at(4, 1, 0, 10))

        [item] = self.stripe.items_on(april)
        self.assertEqual(self.span(team, self.at(3, 10)).stripe_item_id, item.id)
        self.assertEqual((len(self.stripe.items), self.stripe.item_requests), (1, 1))


class Test_TeamLastMonth(MonthBillMixin, TestCase):
    """apps/team/month_bill.py: the last month of a team that switched down, lapsed or was taken back, and the hourly
    backstop. apps/team/tests.py Test_TeamStripeBilling has a cancelled team's and a handed over team's."""

    def test_a_team_switched_down_to_an_own_plan_bills_its_last_month_on_that_plans_first_invoice(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10))
        kim = self.joins("kim", team, self.at(5, 10, 1))
        self.reads(kim, self.at(5, 12))
        self.pin_clock(self.at(5, 15))
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")

        # At the 1st the schedule moves the subscription to Pro, and Stripe opens Pro's first invoice as a draft.
        self.pin_clock(self.at(6, 1))
        self.stripe.reach_next_phase(subscription, invoice_status="draft")
        pro = subscription.latest_invoice
        self.stripe_event("invoice.created", self.stripe.invoice_created_event(pro))
        self.run_bills(self.at(6, 1, 0, 5))
        self.pin_clock(self.at(6, 1, 1))
        self.stripe.finish_draft(pro)
        self.backstop(self.at(6, 1, 3))

        # 21 days and 23 hours of May's 31 are $4.25, so $4 beside Pro's first month.
        [item] = self.stripe.items_on(pro)
        self.assertEqual(item.amount, 400)
        self.assertEqual(len(self.stripe.items), 1)
        self.assertEqual(self.stripe.charged(owner)[1:], [self.stripe.amount("pro") + 400])

    def test_a_line_on_an_invoice_stripe_couldnt_charge_is_kept_through_the_lapse_and_recovery_and_billed_once(
        self,
    ):
        owner, subscription, team = self.bought("deskowner", self.at(6, 10))
        ivy = self.joins("ivy", team, self.at(6, 10, 1))
        self.reads(ivy, self.at(6, 11))
        july = self.renews(subscription, self.at(7, 1))
        # The task adds the line, and its record of it never commits.
        with patch.object(TeamBillingMonth, "save", side_effect=DatabaseError("the connection was lost")):
            with self.assertRaises(DatabaseError):
                self.run_bills(self.at(7, 1, 0, 5))
        # Stripe finalizes the draft an hour on and the card is declined.
        self.stripe.declines.add(subscription.customer)
        self.pin_clock(self.at(7, 1, 1))
        self.stripe.finish_draft(july)

        # The backstop finds the line on the open invoice and adds nothing.
        self.backstop(self.at(7, 1, 3))
        june = self.span(team, self.at(6, 10))
        self.assertEqual((june.status, june.stripe_invoice_id), (TeamBillingMonth.STATUS_BILLED, july))
        # The team lapses, and comes back once Stripe collects the invoice.
        self.pin_clock(self.at(7, 3))
        self.lapse(owner)
        self.stripe.declines.clear()
        self.pin_clock(self.at(7, 8))
        self.stripe.pay_latest_invoice(subscription)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(subscription))
        self.backstop(self.at(7, 8, 3))

        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)
        # 20 days and 23 hours of June's 30 are $4.19: one line of $4, collected once with July's base.
        [item] = self.stripe.items
        self.assertEqual((item.invoice, item.amount, june.stripe_item_id), (july, 400, item.id))
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base + 400])
        self.assertEqual(self.stripe.own_invoices(owner), [])

    def test_a_month_whose_payment_was_taken_back_is_never_billed(self):
        owners = {}
        for username in ("refunded", "disputed", "staffrefunded"):
            owner, subscription, team = self.bought(username, self.at(5, 10))
            teammate = self.joins("%smate" % username, team, self.at(5, 10, 1))
            self.reads(teammate, self.at(5, 11))
            owners[username] = (owner, subscription, team)
        self.pin_clock(self.at(5, 20))
        refunded_charge = self.stripe.latest_charge(owners["refunded"][1])
        self.stripe.refund(refunded_charge.id)
        self.stripe_event("charge.refunded", {"id": refunded_charge.id, "customer": refunded_charge.customer})
        disputed_charge = self.stripe.latest_charge(owners["disputed"][1])
        disputed_charge["disputed"] = True
        self.stripe_event("charge.dispute.created", {"id": "dp_1", "charge": disputed_charge.id})
        self.profile_post(self.staff, "refund_premium", user_id=owners["staffrefunded"][0].pk)

        # At the 1st two of the subscriptions renew, and the one staff refunded ends.
        for username in ("refunded", "disputed"):
            self.renews(owners[username][1], self.at(6, 1))
        ended = owners["staffrefunded"][1]
        self.assertTrue(ended.cancel_at_period_end)
        ended["status"] = "canceled"
        self.stripe_event("customer.subscription.deleted", self.stripe.subscription_event(ended))
        self.run_bills(self.at(6, 1, 0, 5))
        self.backstop(self.at(6, 1, 3))

        self.assertEqual(self.stripe.items, [])
        for owner, subscription, team in owners.values():
            self.assertEqual(self.owned_team(owner).status, Team.STATUS_INACTIVE)
            self.assertEqual(self.span(team, self.at(5, 10)).status, TeamBillingMonth.STATUS_WAIVED)
            self.assertEqual(self.stripe.own_invoices(owner), [])

    def test_the_hourly_backstop_bills_a_month_its_draft_was_charged_without_once_and_nothing_for_a_comp(
        self,
    ):
        owner, subscription, team = self.bought("deskowner", self.at(9, 10))
        jo = self.joins("jo", team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        # A teammate of the team staff comped reads too.
        comped = self.reader("comped")
        self.join(comped)
        self.reads(comped, self.at(9, 12))
        # Stripe's invoice.created never arrives, and the draft is charged with the base alone.
        october = self.renews(subscription, self.at(10, 1), notify=False)
        self.charge_draft(subscription, october, self.at(10, 1, 1))

        # Within two hours of the month's end the backstop leaves it alone, and after them bills it.
        self.backstop(self.at(10, 1, 1, 30))
        self.assertEqual(self.stripe.items, [])
        self.backstop(self.at(10, 1, 2, 30))
        self.backstop(self.at(10, 1, 3, 30))
        self.backstop(self.at(10, 2))

        # 20 days and 23 hours of September's 30 are $4.19, on one invoice of its own to the card the team is paid
        # with, charged once.
        [invoice] = self.stripe.own_invoices(owner)
        [item] = self.stripe.items
        self.assertEqual(
            (item.invoice, item.amount, invoice["status"], invoice["default_payment_method"]),
            (invoice["id"], 400, "paid", self.stripe.card(owner)),
        )
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base, 400])
        self.assertEqual(self.span(team, self.at(9, 10)).stripe_invoice_id, invoice["id"])
        self.assertFalse(TeamBillingMonth.objects.filter(team=self.team).exists())

    def test_a_month_stripe_can_never_bill_is_tried_for_three_days_then_left_to_staff_who_hear_once(self):
        owner, subscription, team = self.bought("deskowner", self.at(9, 10))
        jo = self.joins("jo", team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        october = self.renews(subscription, self.at(10, 1), notify=False)
        self.charge_draft(subscription, october, self.at(10, 1, 1))
        # The owner's Stripe customer is deleted, and Stripe bills it no more.
        self.stripe.deleted_customers.add(subscription.customer)

        # The hourly backstop tries it for three days.
        for at in (self.at(10, 1, 3), self.at(10, 2, 3), self.at(10, 3, 23)):
            self.backstop(at)
        september = self.span(team, self.at(9, 10))
        self.assertEqual((september.status, self.staff_events()), (TeamBillingMonth.STATUS_OPEN, []))
        self.backstop(self.at(10, 4, 0, 30))

        # Then it is failed with what it comes to, 20 days and 23 hours of September's 30, $4, and staff are told.
        september.refresh_from_db()
        self.assertEqual(
            (september.status, september.teammates, september.teammates_cents, september.stripe_invoice_id),
            (TeamBillingMonth.STATUS_FAILED, 1, 400, None),
        )
        self.assertEqual(self.staff_events(), ["team_span_not_billed"])
        body = EmailStaffNotification.delay.call_args.kwargs["body"]
        self.assertIn(team.name, body)
        self.assertIn("$4.00", body)
        # It is tried no more, and staff hear of it once.
        for at in (self.at(10, 4, 1, 30), self.at(10, 5, 3)):
            self.pin_clock(at)
            self.committed(TeamProGrants)
            self.queued_bills.assert_not_called()
        self.assertEqual(self.staff_events(), ["team_span_not_billed"])
        self.assertEqual(self.stripe.items, [])

    def test_a_hand_over_after_a_switch_up_refunds_all_the_base_paid_for_the_rest_of_the_month(self):
        self.settle_hand_overs()
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        # Enterprise from November 11: Stripe charges 20 of November's 30 days of the $30 difference, $20.
        self.pin_clock(self.at(11, 11))
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
        switch_charge = round((self.enterprise_base - self.base) * 20 / 30)
        self.assertEqual(self.stripe.charged(owner)[1:], [self.base, switch_charge])
        self.pin_clock(self.at(11, 15))
        heir, team = self.heir_of(owner)
        mail_sent = len(self.mail_to(owner))

        # The heir pays on November 20 at midnight, when 11 of its 30 days are left.
        self.pin_clock(self.at(11, 20))
        self.stripe.known_customer(heir)
        self.team_checkout(heir)
        self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(self.stripe.subscriptions[-1]))

        # The old owner gets back Enterprise's base for those 11 days, $28.96, from both of their November charges:
        # 11 of 30 days of Team's $49 from the renewal, $17.96, and 11 of the 20 days the switch's $20 paid for, $11.
        self.assertEqual(self.owned_team(heir).pk, team.pk)
        renewal, switch = [
            charge for charge in self.stripe.charges if charge.customer == subscription.customer
        ][1:]
        self.assertEqual(
            renewal.amount_refunded + switch.amount_refunded, int(self.enterprise_base * 11 / 30)
        )
        self.assertEqual(
            (renewal.amount_refunded, switch.amount_refunded),
            (int(self.base * 11 / 30), int(switch_charge * 11 / 20)),
        )
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("$28.96", old_owner_email.body)

    def test_a_hand_over_gives_back_nothing_of_a_disputed_renewal_and_takes_no_other_charge_for_it(self):
        self.settle_hand_overs()
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        # Enterprise from November 11, and the next day the owner disputes November's renewal. The team stays, since
        # the switch's payment, the subscription's latest, is not disputed.
        self.pin_clock(self.at(11, 11))
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
        renewal, switch = self.charges_of(subscription)[1:]
        self.pin_clock(self.at(11, 12))
        renewal["disputed"] = True
        self.stripe_event("charge.dispute.created", {"id": "dp_1", "charge": renewal.id})
        self.assertEqual(self.owned_team(owner).status, Team.STATUS_ACTIVE)

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))

        # Only 11 of the 20 days the switch's $20 paid for come back, $11. The renewal's base comes back through its
        # dispute, and no other charge gives it back again.
        self.assertEqual((renewal.amount_refunded, switch.amount_refunded), (0, int(switch.amount * 11 / 20)))
        self.assertNotIn("team_handover_partly_refunded", self.staff_events())

    def renewal_the_account_credit_paid(self):
        """apps/team/test_month_bill.py: a team bought October 25 whose November renewal $60 of credit on the owner's
        Stripe balance paid whole. Returns the owner, the subscription and the purchase's charge, the subscription's
        only one."""
        owner, subscription, team = self.bought("deskowner", self.at(10, 25, 12))
        self.stripe.balances[subscription.customer] = -6000
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        [purchase] = self.charges_of(subscription)
        return owner, subscription, purchase

    def test_a_hand_over_puts_a_base_the_account_credit_paid_back_as_credit_once_however_often_it_is_settled(
        self,
    ):
        self.settle_hand_overs()
        owner, subscription, purchase = self.renewal_the_account_credit_paid()
        balance = self.stripe.balance(owner)
        mail_sent = len(self.mail_to(owner))

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        # The settle task, delivered again, settles nothing more.
        [settle] = SettleHandOver.delay.call_args_list
        SettleHandOver.apply(kwargs=settle.kwargs).get()

        # 11 of November's 30 days of $49, $17.96, were paid from credit: they go back onto the balance once, nothing
        # comes back from the card that paid for October's days, and staff have nothing to do.
        self.assertEqual(purchase.amount_refunded, 0)
        self.assertEqual(self.stripe.balance(owner), balance - int(self.base * 11 / 30))
        self.assertEqual(len(self.stripe.balance_transactions), 1)
        self.assertEqual(self.staff_events(), [])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been given $17.96 back as credit on your account", old_owner_email.body)
        self.assertNotIn("refunded", old_owner_email.body)

    def test_a_credit_whose_answer_stripe_lost_is_made_once_when_the_next_hour_tries_again(self):
        self.settle_hand_overs()
        owner, subscription, purchase = self.renewal_the_account_credit_paid()
        balance = self.stripe.balance(owner)
        mail_sent = len(self.mail_to(owner))
        # Stripe makes the credit, but its answer never arrives.
        credit = stripe.Customer.create_balance_transaction

        def made_but_lost(customer, **params):
            credit(customer, **params)
            raise stripe.error.APIConnectionError("Timeout")

        with patch.object(stripe.Customer, "create_balance_transaction", side_effect=made_but_lost):
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        self.assertEqual((self.staff_events(), self.mail_to(owner)[mail_sent:]), ([], []))

        self.backstop(self.at(11, 20, 1))

        # The next hour asks again with the same key, and Stripe gives back the credit it made, made once.
        self.assertEqual(self.stripe.balance(owner), balance - int(self.base * 11 / 30))
        self.assertEqual(self.staff_events(), [])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been given $17.96 back as credit on your account", old_owner_email.body)

    def renewal_the_card_and_credit_paid(self):
        """apps/team/test_month_bill.py: a team bought October 25 whose November renewal, $49 and October's teammates
        $1, $45 of credit on the owner's Stripe balance paid part of, and the card $5. Returns the owner, the
        subscription, the purchase's charge and the renewal's."""
        owner, subscription, team = self.bought("deskowner", self.at(10, 25, 12))
        ana = self.joins("ana", team, self.at(10, 26))
        self.reads(ana, self.at(10, 27))
        self.stripe.balances[subscription.customer] = -4500
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        purchase, renewal = self.charges_of(subscription)
        self.assertEqual(renewal.amount, 500)
        return owner, subscription, purchase, renewal

    def test_a_hand_over_refunds_the_base_a_card_paid_credits_what_credit_paid_and_never_the_teammates(self):
        self.settle_hand_overs()
        owner, subscription, purchase, renewal = self.renewal_the_card_and_credit_paid()
        balance = self.stripe.balance(owner)
        mail_sent = len(self.mail_to(owner))

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))

        # Of the $17.96 of base left unused, the $4 of base the card paid comes back to the card, and the $13.96 the
        # credit paid goes back onto the balance. October's teammates' $1 stays, nothing comes from the card that paid
        # for October's days, and staff have nothing to do.
        unused = int(self.base * 11 / 30)
        self.assertEqual((purchase.amount_refunded, renewal.amount_refunded), (0, 400))
        self.assertEqual(self.stripe.balance(owner), balance - (unused - 400))
        self.assertEqual(self.staff_events(), [])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn(
            "You've been refunded $4 to your card and $13.96 as credit on your account", old_owner_email.body
        )

    def test_a_credit_stripe_refuses_tells_staff_what_still_needs_crediting_and_the_card_refund_stands(self):
        self.settle_hand_overs()
        owner, subscription, purchase, renewal = self.renewal_the_card_and_credit_paid()
        mail_sent = len(self.mail_to(owner))

        with patch.object(
            stripe.Customer, "create_balance_transaction", side_effect=stripe.error.APIError("Server error")
        ):
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        # Later hours give nothing more back, since part of it went back.
        for at in (self.at(11, 20, 1), self.at(11, 21, 1)):
            self.backstop(at)

        # The $4 the card paid came back, and staff are told the $13.96 the credit paid still needs crediting.
        self.assertEqual(renewal.amount_refunded, 400)
        self.assertEqual(self.stripe.balance_transactions, [])
        body = self.staff_notice("team_handover_partly_refunded")
        self.assertIn("$%.2f still needs an account credit" % ((int(self.base * 11 / 30) - 400) / 100), body)
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been refunded $4, the unused part of the month", old_owner_email.body)
        self.assertNotIn("credit", old_owner_email.body)

    def switched_down_on_november_10(self, balance=0):
        """apps/team/test_month_bill.py: an Enterprise team bought October 25 whose November renewal, $79, is paid by
        balance, Stripe credit on the owner's balance first and the card for the rest, and which switches down to
        Premium Team on November 10, when 21 of November's 30 days are left. Stripe credits the $21 that switch takes
        off the month to the balance, with no charge. Returns the owner, the subscription and its charges."""
        owner, subscription, team = self.bought(
            "deskowner", self.at(10, 25, 12), plan=Team.PLAN_TEAM_ENTERPRISE
        )
        self.stripe.balances[subscription.customer] = balance
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        self.pin_clock(self.at(11, 10))
        self.switch_plan(owner, Team.PLAN_TEAM)
        self.assertEqual(self.owned_team(owner).plan, Team.PLAN_TEAM)
        return owner, subscription, self.charges_of(subscription)

    def test_a_hand_over_after_a_switch_down_puts_back_on_the_balance_only_the_lower_plans_unused_base(self):
        self.settle_hand_overs()
        # The balance's $80 of credit pays the whole $79 renewal.
        owner, subscription, charges = self.switched_down_on_november_10(balance=-8000)
        self.assertEqual(len(charges), 1)
        balance = self.stripe.balance(owner)
        mail_sent = len(self.mail_to(owner))

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))

        # The renewal's Enterprise base for the last 11 days, less the switch's credit for them, is Premium Team's base
        # for those days, $17.96, and only that goes back onto the balance. No card paid any of it.
        self.assertEqual(self.stripe.balance(owner), balance - int(self.base * 11 / 30))
        self.assertEqual(self.stripe.refunds, [])
        self.assertEqual(self.staff_events(), [])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been given $17.96 back as credit on your account", old_owner_email.body)

    def test_a_hand_over_after_a_switch_down_refunds_the_card_only_the_lower_plans_unused_base(self):
        self.settle_hand_overs()
        owner, subscription, (purchase, renewal) = self.switched_down_on_november_10()
        self.assertEqual(renewal.amount, self.enterprise_base)
        balance = self.stripe.balance(owner)
        mail_sent = len(self.mail_to(owner))

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))

        # The card that paid the renewal gets back Premium Team's base for the last 11 days, $17.96, and the switch's
        # credit stays on the balance, where nothing more is put.
        self.assertEqual((purchase.amount_refunded, renewal.amount_refunded), (0, int(self.base * 11 / 30)))
        self.assertEqual((self.stripe.balance(owner), self.stripe.balance_transactions), (balance, []))
        self.assertEqual(self.staff_events(), [])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been refunded $17.96, the unused part of the month", old_owner_email.body)

    def test_any_stripe_error_on_a_switch_between_the_team_plans_keeps_the_waiting_switch(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 10))
        self.pin_clock(self.at(5, 11))
        self.profile_post(owner, "switch_stripe_subscription", plan="pro")
        modify = stripe.Subscription.modify

        for error in (
            stripe.error.RateLimitError("Too many requests."),
            stripe.error.APIConnectionError("Timeout"),
        ):
            with self.subTest(error=type(error).__name__):

                def refuses_the_switch(subscription_id, **changes):
                    if changes.get("items"):
                        raise error
                    return modify(subscription_id, **changes)

                self.pin_clock(self.at(5, 12))
                with patch.object(stripe.Subscription, "modify", side_effect=refuses_the_switch):
                    # The owner gets the server's error page, as for any error Stripe answers.
                    with self.assertRaises(type(error)):
                        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)

                # Pro still waits for June 1 in Stripe, and the team is as it was.
                phases = self.stripe.schedules[subscription.schedule]["phases"]
                self.assertEqual(
                    (phases[0]["end_date"], phases[1]["items"][0]["price"]),
                    (self.at(6, 1), Profile.plan_to_stripe_price("pro")),
                )
                self.assertEqual(self.stripe.plan_of(subscription.plan.id), Team.PLAN_TEAM)
                self.stripe_event(
                    "customer.subscription.updated", self.stripe.subscription_event(subscription)
                )
                team = self.owned_team(owner)
                self.assertEqual((team.plan, team.pending_plan), (Team.PLAN_TEAM, "pro"))

    def test_staff_hear_once_of_a_month_stripe_never_billed_when_the_queue_is_down_the_hour_it_fails(self):
        owner, subscription, team = self.bought("deskowner", self.at(9, 10))
        jo = self.joins("jo", team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        october = self.renews(subscription, self.at(10, 1), notify=False)
        self.charge_draft(subscription, october, self.at(10, 1, 1))
        self.stripe.deleted_customers.add(subscription.customer)
        for at in (self.at(10, 1, 3), self.at(10, 2, 3)):
            self.backstop(at)
        queue = {"down": True, "sent": []}

        def queue_notice(**notice):
            if queue["down"]:
                raise ConnectionError("the task queue can't be reached")
            queue["sent"].append(notice["event_type"])

        EmailStaffNotification.delay.side_effect = queue_notice

        # The month fails three days after it ended, while the task queue can't be reached.
        self.backstop(self.at(10, 4, 0, 30))
        september = self.span(team, self.at(9, 10))
        self.assertEqual((september.status, queue["sent"]), (TeamBillingMonth.STATUS_FAILED, []))

        # The next hour tells staff, and no hour after it.
        queue["down"] = False
        for at in (self.at(10, 4, 1, 30), self.at(10, 4, 2, 30), self.at(10, 5, 3)):
            self.backstop(at)
        self.assertEqual(queue["sent"], ["team_span_not_billed"])

    def renewal_with_its_base_on_the_second_page(self):
        """apps/team/test_month_bill.py: a team bought October 10 whose November renewal has eleven $1 items staff added
        in Stripe's dashboard. Stripe lists them first, so the invoice comes with ten of them and its base line is on
        the next page. Returns the owner, the subscription and the renewal's charge."""
        owner, subscription, team = self.bought("deskowner", self.at(10, 10, 12))
        self.pin_clock(self.at(10, 20))
        for _ in range(11):
            stripe.InvoiceItem.create(
                customer=subscription.customer, amount=100, currency="usd", description="Adjustment"
            )
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))
        self.charge_draft(subscription, november, self.at(11, 1, 1))
        first_page = stripe.Invoice.retrieve(november)["lines"]
        self.assertEqual(
            ([line["amount"] for line in first_page["data"]], first_page["has_more"]), ([100] * 10, True)
        )
        renewal = self.stripe.latest_charge(subscription)
        self.assertEqual(renewal.amount, 1100 + self.base)
        return owner, subscription, renewal

    def test_a_hand_over_refunds_the_unused_base_of_a_renewal_whose_base_line_is_on_its_second_page(self):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        mail_sent = len(self.mail_to(owner))

        self.handed_over(owner, self.at(11, 15), self.at(11, 20))

        # 11 of November's 30 days of the $49 base come back, $17.96, and none of the $11 of other items.
        self.assertEqual(renewal.amount_refunded, int(self.base * 11 / 30))
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("$17.96", old_owner_email.body)
        self.assertNotIn("team_handover_not_refunded", self.staff_events())

    def lines_refused(self):
        return patch.object(
            stripe.Invoice, "list_lines", side_effect=stripe.error.APIConnectionError("Timeout")
        )

    def test_a_hand_over_refund_stripe_wont_give_a_page_of_lines_for_waits_quietly_until_an_hour_it_does(
        self,
    ):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        mail_sent = len(self.mail_to(owner))

        with self.lines_refused():
            heir = self.handed_over(owner, self.at(11, 15), self.at(11, 20))
            # The next hour Stripe still won't give the page.
            self.backstop(self.at(11, 20, 1))

        # The hand over stands and the old owner's subscription won't renew. Nothing is refunded on a guess from the
        # page Stripe gave, and nobody has heard of it yet.
        self.assertEqual(self.owned_team(heir).billing_reference, self.stripe.subscriptions[-1].id)
        self.assertTrue(subscription.cancel_at_period_end)
        self.assertEqual(renewal.amount_refunded, 0)
        self.assertEqual((self.staff_events(), self.mail_to(owner)[mail_sent:]), ([], []))

        for at in (self.at(11, 20, 2), self.at(11, 20, 3), self.at(11, 22)):
            self.backstop(at)

        # The hour Stripe gives it, 11 of November's 30 days of the $49 base come back, once, and the old owner hears it
        # once.
        self.assertEqual(self.stripe.refunds, [(renewal.id, int(self.base * 11 / 30))])
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("You've been refunded $17.96", old_owner_email.body)
        self.assertEqual(self.staff_events(), [])

    def test_a_hand_over_refund_stripe_fails_for_a_day_goes_to_staff_once_and_is_tried_no_more(self):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        mail_sent = len(self.mail_to(owner))

        with self.lines_refused():
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
            for at in (self.at(11, 20, 1), self.at(11, 20, 23)):
                self.backstop(at)
            self.assertEqual(self.staff_events(), [])
            self.backstop(self.at(11, 21, 0, 30))
        # However Stripe answers after that, nothing more is tried.
        for at in (self.at(11, 21, 1, 30), self.at(11, 22)):
            self.backstop(at)

        # A day from the hand over staff are told once, with Stripe's last answer, and the old owner hears of the hand
        # over with no word of a refund, which staff settle by hand.
        self.assertEqual(renewal.amount_refunded, 0)
        self.assertEqual(self.staff_events(), ["team_handover_not_refunded"])
        self.assertIn("APIConnectionError", self.staff_notice("team_handover_not_refunded"))
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertIn("won't renew", old_owner_email.body)
        self.assertNotIn("refunded", old_owner_email.body)

    def test_a_settle_task_delivered_again_a_day_after_the_hand_over_asks_stripe_nothing_and_staff_hear_once(
        self,
    ):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        with self.lines_refused():
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        [settle] = SettleHandOver.delay.call_args_list

        # The settle task is delivered again half an hour past a day from the hand over, before the hourly run, and
        # Stripe would give every page now.
        self.pin_clock(self.at(11, 21, 0, 30))
        SettleHandOver.apply(kwargs=settle.kwargs).get()
        self.backstop(self.at(11, 21, 1))

        # Nothing is asked of Stripe, and staff hear of it once, with Stripe's answer to the one try.
        self.assertEqual((self.stripe.refunds, self.stripe.balance_transactions), ([], []))
        self.assertEqual(self.staff_events(), ["team_handover_not_refunded"])
        self.assertIn("APIConnectionError", self.staff_notice("team_handover_not_refunded"))

    def test_a_hand_over_refund_is_made_once_when_tries_of_it_overlap(self):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        mail_sent = len(self.mail_to(owner))
        with self.lines_refused():
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        [settle] = SettleHandOver.delay.call_args_list
        # The next hour's try reads Stripe and asks it for the refund, and before Stripe answers, another hourly run
        # starts and the settle task is delivered again.
        refund = stripe.Refund.create
        overlapped = []

        def others_start_before_stripe_answers(**params):
            if not overlapped:
                overlapped.append(True)
                self.committed(TeamProGrants)
                SettleHandOver.apply(kwargs=settle.kwargs).get()
            return refund(**params)

        with patch.object(stripe.Refund, "create", side_effect=others_start_before_stripe_answers):
            self.backstop(self.at(11, 20, 1))

        self.assertEqual(self.stripe.refunds, [(renewal.id, int(self.base * 11 / 30))])
        self.assertEqual(len(self.mail_to(owner)[mail_sent:]), 1)

    def test_a_hand_over_refund_whose_try_stopped_part_way_goes_to_staff_once_an_hour_on(self):
        self.settle_hand_overs()
        owner, subscription, renewal = self.renewal_with_its_base_on_the_second_page()
        mail_sent = len(self.mail_to(owner))
        with self.lines_refused():
            self.handed_over(owner, self.at(11, 15), self.at(11, 20))
        # The hourly run at 01:00 claims it, and its worker restarts after Stripe refunded it but before the run could
        # record that.
        TeamHandOverRefund.objects.update(
            status=TeamHandOverRefund.STATUS_SETTLING, claimed_date=months.as_datetime(self.at(11, 20, 1))
        )
        self.pin_clock(self.at(11, 20, 1))
        stripe.Refund.create(charge=renewal.id, amount=int(self.base * 11 / 30))
        self.backstop(self.at(11, 20, 1, 30))
        self.assertEqual(self.staff_events(), [])

        for at in (self.at(11, 20, 2, 5), self.at(11, 20, 3)):
            self.backstop(at)

        # An hour on, staff are told once to look in Stripe for what went back, nothing is refunded again, and the old
        # owner hears of the hand over with no word of a refund.
        self.assertEqual(len(self.stripe.refunds), 1)
        self.assertIn("stopped part way", self.staff_notice("team_handover_not_refunded"))
        [old_owner_email] = self.mail_to(owner)[mail_sent:]
        self.assertNotIn("refunded", old_owner_email.body)
