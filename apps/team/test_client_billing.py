"""What the web, iOS and Android read of team billing (apps/team/client_billing.py), through GET /team/, the profile payload
and /profile/payment_history, against FakeStripeBilling: the owner's Billing tab in every state a team can be in, its
amounts the same as the month's bill on the 1st charges for the same reads (apps/team/month_bill.py), what a teammate
asked to take a team over is shown against what its checkout sells, and an owner's next invoice."""

from urllib.parse import urlparse

from django.db import connection
from django.test import TestCase
from django.urls import reverse

from apps.profile.models import PaymentHistory, Profile
from apps.team.client_billing import subscription_charges
from apps.team.models import Team, TeamBillingMonth, TeamCharge
from apps.team.month_bill import span_bill
from apps.team.test_rate_changes import RateChangeMixin
from utils import json_functions as json


class Test_TeamClientBilling(RateChangeMixin, TestCase):
    def billing(self, user, at):
        """apps/team/test_client_billing.py: the owner's Billing tab as GET /team/ answers it at at, a Unix time."""
        self.pin_clock(at)
        return self.get(user, "")["team"]["billing"]

    def payments(self, user):
        return json.decode(self.client_for(user).get(reverse("profile-payment-history")).content)

    def test_the_owner_sees_this_months_teammates_at_what_the_1st_bills_for_them(self):
        # The server's clock is 14 hours ahead of UTC, so its own date turns before the UTC month does.
        with self.settings(TIME_ZONE="Pacific/Kiritimati"):
            owner, subscription, team = self.bought("deskowner", self.at(9, 20, 12))
            ana = self.joins("ana", team, self.at(9, 21))
            self.reads(ana, self.at(9, 22))
            october = self.renews(subscription, self.at(10, 1))
            self.run_bills(self.at(10, 1, 0, 5))
            self.charge_draft(subscription, october, self.at(10, 1, 1))
            # In October Ana holds a seat all month, Ben joins on the 10th, Cal reads nothing, and the owner reads too.
            ben = self.joins("ben", team, self.at(10, 10))
            self.joins("cal", team, self.at(10, 11))
            self.reads(ana, self.at(10, 5))
            self.reads(ben, self.at(10, 12))
            self.reads(owner, self.at(10, 13))

            mid_october = self.billing(owner, self.at(10, 15, 12))
            # At 23:00 UTC on October 31 the server's own clock already says November 1.
            last_hour = self.billing(owner, self.at(10, 31, 23))
            november = self.renews(subscription, self.at(11, 1))
            first_minutes = self.billing(owner, self.at(11, 1, 0, 2))
            self.run_bills(self.at(11, 1, 0, 5))
            self.charge_draft(subscription, november, self.at(11, 1, 1))
            billed = self.billing(owner, self.at(11, 2))

        # What the owner was shown mid month is what the 1st billed: each teammate's share of the whole month they
        # held a seat, and the total rounded down to the one line on the renewal.
        [item] = self.stripe.items_on(november)
        shares = TeamBillingMonth.objects.get(
            team=team, status=TeamBillingMonth.STATUS_BILLED, teammates=2
        ).shares
        for shown in (mid_october, last_hour):
            self.assertEqual(
                [(teammate["username"], teammate["cents"]) for teammate in shown["active_teammates"]],
                [(share["username"], share["cents"]) for share in shares],
            )
            self.assertEqual(shown["teammates_so_far_cents"], sum(share["cents"] for share in shares))
            self.assertEqual(shown["teammates_so_far_rounded_cents"], item.amount)
        self.assertEqual(mid_october["active_teammates"][0]["first_read_date"], self.at(10, 5))
        self.assertEqual(
            (last_hour["month"], last_hour["month_start"], last_hour["month_end"], last_hour["span_start"]),
            ("%s-10" % self.year, self.at(10, 1), self.at(11, 1), self.at(10, 1)),
        )
        self.assertEqual(mid_october["billed_since"], self.at(9, 20, 12))
        # September's teammates went on October's first bill.
        self.assertEqual(
            (mid_october["last_month"]["status"], mid_october["last_month"]["billed_cents"]),
            ("billed", self.stripe.items[0].amount),
        )
        # In the first minutes of November nothing pays for it yet, and October's teammates are on their way to its
        # first bill, then on it.
        self.assertEqual((first_minutes["span_start"], first_minutes["active_teammates"]), (None, []))
        self.assertEqual(
            (first_minutes["last_month"]["status"], first_minutes["last_month"]["teammates_cents"]),
            ("open", item.amount),
        )
        self.assertEqual(
            (
                billed["last_month"]["month"],
                billed["last_month"]["status"],
                billed["last_month"]["teammates"],
                billed["last_month"]["billed_cents"],
            ),
            ("%s-10" % self.year, "billed", 2, item.amount),
        )

    def test_every_state_of_a_team_gives_its_owner_every_billing_field(self):
        seen = {}
        # A team in its first part month, which nobody has read in yet.
        new_owner, _, new_team = self.bought("newowner", self.at(10, 20, 12))
        seen["new"] = self.billing(new_owner, self.at(10, 22))
        # Staff comp the team TeamProMixin made, and a teammate reads.
        member = self.reader("member")
        self.pin_clock(self.at(10, 4))
        self.join(member)
        self.reads(member, self.at(10, 5))
        seen["comp"] = self.billing(self.owner, self.at(10, 22))
        # A team whose renewal on the 1st was declined, lapsed on the 3rd.
        lapsed_owner, lapsed_subscription, lapsed_team = self.bought("lapsedowner", self.at(8, 20, 12))
        eve = self.joins("eve", lapsed_team, self.at(8, 21))
        self.reads(eve, self.at(8, 22))
        september = self.renews(lapsed_subscription, self.at(9, 1))
        self.run_bills(self.at(9, 1, 0, 5))
        self.stripe.declines.add(lapsed_subscription.customer)
        self.pin_clock(self.at(9, 1, 1))
        self.stripe.finish_draft(september)
        self.pin_clock(self.at(9, 3))
        self.lapse(lapsed_owner)
        seen["lapsed"] = self.billing(lapsed_owner, self.at(9, 5))
        # A switch to a plan of the owner's own, waiting for the month's end.
        switching_owner, _, _ = self.bought("switchingowner", self.at(10, 20, 12))
        self.pin_clock(self.at(10, 21))
        self.profile_post(switching_owner, "switch_stripe_subscription", plan="pro")
        seen["switching"] = self.billing(switching_owner, self.at(10, 22))
        # A month Stripe never billed, failed for staff to settle (apps/team/month_bill.py).
        failed_owner, failed_subscription, failed_team = self.bought("failedowner", self.at(9, 10))
        jo = self.joins("jo", failed_team, self.at(9, 10, 1))
        self.reads(jo, self.at(9, 11))
        october = self.renews(failed_subscription, self.at(10, 1), notify=False)
        self.charge_draft(failed_subscription, october, self.at(10, 1, 1))
        self.stripe.deleted_customers.add(failed_subscription.customer)
        self.backstop(self.at(10, 4, 0, 30))
        seen["failed"] = self.billing(failed_owner, self.at(10, 5))
        # A request to hand the team over, waiting.
        handing_owner, _, _ = self.bought("handingowner", self.at(10, 20, 12))
        self.pin_clock(self.at(10, 21))
        self.heir_of(handing_owner)
        self.pin_clock(self.at(10, 22))
        handing = self.get(handing_owner, "")["team"]
        seen["handing"] = handing["billing"]
        # Newer rates the owner was told of, which start on August 1.
        changing_owner, changing_subscription, _ = self.bought("changingowner", self.at(5, 20, 12))
        self.month(changing_subscription, self.at(6, 1))
        self.offer_new_rates(self.at(6, 2, 9))
        self.hourly(self.at(6, 2, 10))
        seen["changing"] = self.billing(changing_owner, self.at(6, 10))

        # Every state gives the owner the same fields.
        for state, billing in seen.items():
            with self.subTest(state=state):
                self.assertEqual(set(billing), set(seen["new"]))

        new = seen["new"]
        self.assertEqual(
            (new["span_start"], new["billed_since"], new["month_start"], new["active_teammates"]),
            (self.at(10, 20, 12), self.at(10, 20, 12), self.at(10, 1), []),
        )
        self.assertEqual(new["last_payment"]["cents"], self.stripe.charged(new_owner)[0])
        self.assertEqual(
            (new["agreed"]["username"], new["agreed"]["seat_limit"], new["agreed"]["rate_version"]),
            ("newowner", Team.objects.get(pk=new_team.pk).seat_limit, new["rates"]["version"]),
        )
        comp = seen["comp"]
        self.assertEqual(
            (comp["provider"], comp["comped"], comp["base_cents"], comp["most_a_month_cents"]),
            (Team.PROVIDER_COMP, True, 0, 0),
        )
        self.assertEqual(
            [(teammate["username"], teammate["cents"]) for teammate in comp["active_teammates"]],
            [("member", 0)],
        )
        self.assertEqual((comp["last_payment"], comp["agreed"], comp["paid_through"]), (None, None, None))
        # Nothing pays for a lapsed team's month, and its last month's teammates went on the declined renewal.
        lapsed = seen["lapsed"]
        self.assertEqual(Team.objects.get(pk=lapsed_team.pk).status, Team.STATUS_INACTIVE)
        self.assertEqual((lapsed["span_start"], lapsed["active_teammates"]), (None, []))
        self.assertEqual((lapsed["last_month"]["status"], lapsed["last_month"]["teammates"]), ("billed", 1))
        self.assertEqual(seen["switching"]["pending_plan"], "pro")
        # A month Stripe never billed is shown with what it came to and as not charged.
        failed_span = TeamBillingMonth.objects.get(team=failed_team, status=TeamBillingMonth.STATUS_FAILED)
        failed = seen["failed"]["last_month"]
        self.assertEqual(
            (failed["status"], failed["teammates"], failed["teammates_cents"], failed["billed_cents"]),
            ("failed", failed_span.teammates, failed_span.teammates_cents, 0),
        )
        # And so is a month whose payment was taken back.
        TeamBillingMonth.objects.filter(pk=failed_span.pk).update(status=TeamBillingMonth.STATUS_WAIVED)
        waived = self.billing(failed_owner, self.at(10, 5))["last_month"]
        self.assertEqual((waived["status"], waived["billed_cents"]), ("waived", 0))
        self.assertEqual(
            handing["transfer"]["base_cents"], handing["billing"]["offered_rates"]["team"]["base_cents"]
        )
        # The team is billed at the rates it was bought at this month and told of the ones it moves to in August.
        changing = seen["changing"]
        self.assertEqual(
            (
                changing["rates"]["version"],
                changing["offered_rates"]["version"],
                changing["next_rates"]["version"],
                changing["next_rates"]["from_month"],
                changing["next_rates"]["base_cents"],
            ),
            (1, 2, 2, self.at(8, 1), self.SECOND_RATES.of(Team.PLAN_TEAM).base_cents),
        )
        for state in ("new", "comp", "lapsed", "switching", "failed", "handing"):
            with self.subTest(state=state):
                self.assertIsNone(seen[state]["next_rates"])

    def test_the_teammate_asked_to_take_a_team_over_sees_what_its_checkout_charges_and_the_size_it_confirms(
        self,
    ):
        owner, _, team = self.bought("deskowner", self.at(5, 20, 12))
        self.offer_new_rates(self.at(6, 2, 9))
        self.pin_clock(self.at(6, 10))
        heir, _ = self.heir_of(owner)
        self.stripe.known_customer(heir)

        transfer = self.get(heir, "")["team"]["transfer"]
        profile = Profile.objects.get(user=heir).canonical()

        self.assertEqual(
            (
                profile["team_transfer_base_cents"],
                profile["team_transfer_teammate_cents"],
                profile["team_transfer_seat_limit"],
            ),
            (transfer["base_cents"], transfer["teammate_cents"], transfer["seat_limit"]),
        )
        # Any size but the one it was told is refused, and the one it was told goes to Stripe at the base it said.
        other_size = self.team_checkout(
            heir,
            agreed_rate_version=str(transfer["rate_version"]),
            seat_limit=str(transfer["seat_limit"] + 1),
        )
        self.assertEqual(self.refusal(other_size), "confirm_size")
        location = self.team_checkout(
            heir, agreed_rate_version=str(transfer["rate_version"]), seat_limit=str(transfer["seat_limit"])
        )
        self.assertTrue(location.startswith("https://checkout.stripe.com/"), location)
        [line_item] = self.stripe.sessions[-1].line_items
        self.assertEqual(self.stripe.price_amount(line_item["price"]), transfer["base_cents"])
        # Once they pay, their teammates are billed at the teammate rate it said.
        self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(self.stripe.subscriptions[-1]))
        heirs_span = TeamBillingMonth.objects.get(team=team, payer_id=heir.pk)
        self.assertEqual(span_bill(heirs_span).teammate_cents, transfer["teammate_cents"])

    def test_an_owners_next_invoice_is_its_base_and_an_estimate_of_this_months_teammates(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 20, 12))
        ana = self.joins("ana", team, self.at(10, 21))
        self.reads(ana, self.at(10, 22))
        own_plan = self.reader("ownplan", "archive")
        self.stripe.known_customer(own_plan)
        self.stripe.subscribe(own_plan, "archive")

        self.pin_clock(self.at(10, 28))
        next_invoice = self.payments(owner)["next_invoice"]
        own_next_invoice = self.payments(own_plan)["next_invoice"]
        november = self.renews(subscription, self.at(11, 1))
        self.run_bills(self.at(11, 1, 0, 5))

        # The 1st's bill is the base Stripe previewed and the teammates' line added to it.
        base_line, teammates_line = self.stripe.invoices[november]["lines"]["data"]
        self.assertEqual(
            (
                next_invoice["team_base_cents"],
                next_invoice["team_teammates_so_far_cents"],
                next_invoice["team_teammates_estimate"],
            ),
            (base_line["amount"], teammates_line["amount"], True),
        )
        self.assertEqual(next_invoice["payment_amount"] * 100, base_line["amount"])
        self.assertEqual(next_invoice["payment_amount_cents"], base_line["amount"])
        # Someone paying for a plan of their own is told of its renewal alone.
        self.assertNotIn("team_base_cents", own_next_invoice)

    def test_a_teammate_who_read_near_the_months_end_is_said_to_have_read_though_they_come_to_nothing(self):
        owner, _, team = self.bought("deskowner", self.at(10, 20, 12))
        self.pin_clock(self.at(10, 29))
        nobody_read = (
            self.billing(owner, self.at(10, 29))["so_far_message"],
            self.payments(owner)["next_invoice"],
        )
        # Gus joins on the 30th and reads: two days of October's 31 are 38 cents, which the 1st rounds down to nothing.
        gus = self.joins("gus", team, self.at(10, 30))
        self.reads(gus, self.at(10, 30, 1))

        billing = self.billing(owner, self.at(10, 30, 2))
        next_invoice = self.payments(owner)["next_invoice"]

        self.assertEqual([teammate["username"] for teammate in billing["active_teammates"]], ["gus"])
        self.assertEqual(
            (billing["teammates_so_far_rounded_cents"], next_invoice["team_teammates_so_far_cents"]), (0, 0)
        )
        # Neither says what it says when nobody has read.
        self.assertNotEqual(billing["so_far_message"], nobody_read[0])
        self.assertNotEqual(next_invoice["message"], nobody_read[1]["message"])

    def test_the_owners_newest_charge_is_found_through_the_index_on_its_subscription(self):
        owner, _, team = self.bought("deskowner", self.at(10, 20, 12))
        # Other teams' charges, as years of them would be: two for each subscription.
        others = self.reader("others")
        payments = PaymentHistory.objects.bulk_create(
            PaymentHistory(user=others, payment_date=self.now, payment_amount=49, payment_provider="stripe")
            for _ in range(2000)
        )
        TeamCharge.objects.bulk_create(
            TeamCharge(
                payment=payment,
                charge_id="ch_other_%s" % number,
                invoice_id="in_other_%s" % number,
                subscription_id="sub_other_%s" % (number // 2),
                charged_cents=4900,
            )
            for number, payment in enumerate(payments)
        )
        with connection.cursor() as cursor:
            cursor.execute("ANALYZE team_teamcharge")
            cursor.execute("ANALYZE profile_paymenthistory")

        lookup, params = subscription_charges(Team.objects.get(pk=team.pk).billing_reference)[
            :1
        ].query.sql_with_params()
        with connection.cursor() as cursor:
            cursor.execute("EXPLAIN (FORMAT JSON) " + lookup, params)
            [plan] = cursor.fetchone()

        # Whichever way PostgreSQL scans an index, an index scan or a bitmap index scan, its node names the index.
        def index_names(node):
            names = [node["Index Name"]] if "Index Name" in node else []
            return names + [name for child in node.get("Plans", []) for name in index_names(child)]

        self.assertIn("team_charge_subscription", index_names(plan[0]["Plan"]))

    def test_the_largest_maximum_team_size_clients_are_told_is_the_largest_the_server_takes(self):
        self.pin_clock(self.at(10, 20, 12))
        buyer = self.reader("buyer")
        self.stripe.known_customer(buyer)
        largest = Profile.objects.get(user=buyer).canonical()["team_rates"]["max_seat_limit"]

        # The start step: the largest size goes to Stripe, and one more is refused before it does.
        self.assertEqual(self.refusal(self.team_checkout(buyer, seat_limit=str(largest + 1))), "choose_size")
        location = self.team_checkout(buyer, seat_limit=str(largest))
        self.assertTrue(location.startswith("https://checkout.stripe.com/"), location)
        # The size control of the team staff comped (TeamProMixin): the same bound, and the refusal keeps its sentence.
        self.assertEqual(self.get(self.owner, "")["team"]["max_seat_limit"], largest)
        too_large = self.post(self.owner, "seat_limit", team_id=self.team.pk, seat_limit=str(largest + 1))
        self.assertEqual(too_large["reason"], "invalid_seat_limit")
        self.assertTrue(too_large["message"])
        changed = self.post(self.owner, "seat_limit", team_id=self.team.pk, seat_limit=str(largest))
        self.assertEqual(changed["team"]["seat_limit"], largest)

    def test_a_switch_between_the_team_plans_is_charged_at_the_rates_the_billing_tab_gives_for_this_month(
        self,
    ):
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        fay = self.joins("fay", team, self.at(5, 21))
        self.month(subscription, self.at(6, 1))
        # Newer rates are sold from June 2, and the owner is told they reach the team on August 1.
        self.offer_new_rates(self.at(6, 2, 9))
        self.hourly(self.at(6, 2, 10))
        billing = self.billing(owner, self.at(6, 10))
        enterprise = billing["rates"][Team.PLAN_TEAM_ENTERPRISE]
        self.assertNotEqual(
            enterprise["base_cents"], billing["offered_rates"][Team.PLAN_TEAM_ENTERPRISE]["base_cents"]
        )
        self.assertEqual(billing["next_rates"]["from_month"], self.at(8, 1))

        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE)
        self.reads(fay, self.at(6, 11))
        july = self.renews(subscription, self.at(7, 1))
        self.run_bills(self.at(7, 1, 0, 5))

        # Stripe now bills the Enterprise base the Billing tab gave for June, and June's teammate at its teammate rate.
        self.assertEqual(
            self.stripe.price_amount(subscription["items"].data[0].price.id), enterprise["base_cents"]
        )
        [item] = self.stripe.items_on(july)
        self.assertEqual(item.amount, enterprise["teammate_cents"])

    def test_a_switch_shown_before_the_month_turns_to_newer_rates_and_sent_after_it_changes_nothing(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        self.month(subscription, self.at(6, 1))
        # Newer rates are sold from June 2, and reach the team on August 1.
        self.offer_new_rates(self.at(6, 2, 9))
        self.hourly(self.at(6, 2, 10))
        self.month(subscription, self.at(7, 1))
        self.hourly(self.at(7, 2))
        # The owner opens the switch at 23:50 on July 31 and confirms it after the month has turned.
        shown = self.billing(owner, self.at(7, 31, 23, 50))["rates"]
        self.month(subscription, self.at(8, 1))
        self.pin_clock(self.at(8, 1, 2))
        switches_before = self.stripe.modify.call_count
        charges_before = list(self.stripe.charges)

        for version in (shown["version"], None):
            with self.subTest(version=version):
                refused = self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version=version)
                self.assertEqual(self.refusal(refused["Location"]), "rates_changed")
        # Nothing changed in Stripe or on the team.
        self.assertEqual(
            (self.stripe.modify.call_count, self.stripe.charges), (switches_before, charges_before)
        )
        self.assertEqual(Team.objects.get(pk=team.pk).plan, Team.PLAN_TEAM)

        # Shown the rates in force now, the same switch goes through at them.
        now_in_force = self.billing(owner, self.at(8, 1, 2))["rates"]
        self.assertNotEqual(now_in_force["version"], shown["version"])
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version=now_in_force["version"])
        self.assertEqual(Team.objects.get(pk=team.pk).plan, Team.PLAN_TEAM_ENTERPRISE)
        self.assertEqual(
            self.stripe.price_amount(subscription["items"].data[0].price.id),
            now_in_force[Team.PLAN_TEAM_ENTERPRISE]["base_cents"],
        )

    def test_a_switch_needs_the_rates_shown_exactly_when_stripe_is_asked_to_change_the_plan(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 20, 12))
        in_force = self.billing(owner, self.at(10, 22))["rates"]["version"]
        # The team's row says Enterprise, as after a switch Stripe hasn't told NewsBlur of yet, while Stripe still bills
        # Premium Team.
        Team.objects.filter(pk=team.pk).update(plan=Team.PLAN_TEAM_ENTERPRISE)

        for version in (None, "0"):
            with self.subTest(version=version):
                refused = self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version=version)
                self.assertEqual(self.refusal(refused["Location"]), "rates_changed")
        self.stripe.modify.assert_not_called()

        # The plan Stripe already bills changes nothing there and needs no version.
        same = self.switch_plan(owner, Team.PLAN_TEAM, agreed_rate_version=None)
        self.assertEqual(urlparse(same["Location"]).path, reverse("stripe-return"))
        self.stripe.modify.assert_not_called()

        # Shown the rates in force, the switch goes through.
        self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version=in_force)
        self.assertEqual(
            self.stripe.plan_of(subscription["items"].data[0].price.id), Team.PLAN_TEAM_ENTERPRISE
        )

    def test_a_switch_on_a_subscription_that_has_ended_goes_to_the_checkout(self):
        owner, subscription, team = self.bought("deskowner", self.at(10, 20, 12))
        self.pin_clock(self.at(10, 22))
        subscription["status"] = "canceled"

        location = self.switch_plan(owner, Team.PLAN_TEAM_ENTERPRISE, agreed_rate_version="0")["Location"]

        # The checkout, not the switch, answers it: it asks for the rates agreed to, as for any team bought new.
        self.assertEqual(self.refusal(location), "agree_to_rates")
        self.stripe.modify.assert_not_called()
