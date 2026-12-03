"""Teams moving to newer rates (apps/team/rate_changes.py, apps/team/rates.py), through the hourly TeamProGrants, Stripe's
events and FakeStripeBilling. There is one rate version in the code, so each test offers a second one of its own: Premium
Team at $35 a month and $7 a teammate, Enterprise at $59 and $11, under lookup keys Stripe has prices for. An existing
team's owner is emailed once, and the team moves to the new rates at the first month that starts at least 30 days after
that email: its base on that month's renewal, its teammates from that month on, while the month before's teammates on
the same invoice keep the rates before. A team bought or taken over once the new rates are offered is on them from its
first day."""

import smtplib
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.test import TestCase

from apps.profile.tasks import EmailStaffNotification
from apps.team import months, rates
from apps.team.models import Team
from apps.team.rate_changes import tell_owner
from apps.team.rates import PlanRates, RateVersion
from apps.team.test_month_bill import MonthBillMixin


class RateChangeMixin(MonthBillMixin):
    def offer_new_rates(self, offered_from):
        """apps/team/test_rate_changes.py: a second rate version, offered from offered_from, a Unix time, as a deploy
        adds one, and its prices set up in Stripe."""
        self.patch(
            rates,
            "RATE_VERSIONS",
            new={
                1: rates.RATE_VERSIONS[1],
                2: RateVersion(
                    2,
                    {
                        Team.PLAN_TEAM: PlanRates(3500, 700, "newsblur-premium-team-base-35"),
                        Team.PLAN_TEAM_ENTERPRISE: PlanRates(
                            5900, 1100, "newsblur-premium-team-enterprise-base-59"
                        ),
                    },
                    offered_from,
                ),
            },
        )
        self.stripe.add_price("price_team_base_35", "newsblur-premium-team-base-35", 3500)
        self.stripe.add_price("price_enterprise_base_59", "newsblur-premium-team-enterprise-base-59", 5900)

    def hourly(self, at):
        """apps/team/test_rate_changes.py: TeamProGrants runs at at, a Unix time, as it does every hour."""
        self.backstop(at)

    def month(self, subscription, at):
        """apps/team/test_rate_changes.py: the renewal on the 1st at at, its month's teammates added to the draft and
        Stripe charging it an hour on."""
        draft = self.renews(subscription, at)
        self.run_bills(at + 5 * 60)
        self.charge_draft(subscription, draft, at + 60 * 60)

    def rate_emails(self, user):
        return [message for message in self.mail_to(user) if message.subject.startswith("The rates for")]

    def base_moves(self):
        """apps/team/test_rate_changes.py: each move of a subscription's base Stripe was asked for without proration."""
        return [
            call.args[0]
            for call in self.stripe.modify.call_args_list
            if call.kwargs.get("proration_behavior") == "none"
        ]

    def bill_of(self, team, start):
        span = self.span(team, start)
        return (span.rate_version, span.teammate_cents)


class Test_TeamRateChanges(RateChangeMixin, TestCase):
    def test_a_team_is_told_of_new_rates_once_and_moves_to_them_from_the_first_month_30_days_on(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        ana = self.joins("ana", team, self.at(5, 21))
        self.month(subscription, self.at(6, 1))
        self.offer_new_rates(self.at(6, 2, 9))

        # Before the new rates are offered nothing happens, and from then on the owner is told once, however often the
        # task runs, also by a run that found the team before the one that told them had committed.
        self.hourly(self.at(6, 2, 8))
        before_offered = len(self.rate_emails(owner))
        self.hourly(self.at(6, 2, 10))
        self.hourly(self.at(6, 2, 10, 30))
        tell_owner(team.pk, 2, self.at(6, 2, 10, 1))
        self.hourly(self.at(6, 2, 11))
        self.reads(ana, self.at(6, 10))
        self.month(subscription, self.at(7, 1))
        moves_in_june = len(self.base_moves())

        # The task doesn't run for the first week of July, then moves the base once for August's renewal.
        self.hourly(self.at(7, 8, 3))
        self.hourly(self.at(7, 8, 4))
        self.reads(ana, self.at(7, 10))
        most_in_july = Team.objects.get(pk=team.pk).most_a_month_cents()
        self.month(subscription, self.at(8, 1))
        self.reads(ana, self.at(8, 10))
        most_in_august = Team.objects.get(pk=team.pk).most_a_month_cents()
        self.month(subscription, self.at(9, 1))

        [email] = self.rate_emails(owner)
        self.assertEqual(before_offered, 0)
        # Sent at 10:00 UTC on June 2, 30 days on is 10:00 on July 2, so the new rates start on August 1.
        self.assertEqual(email.subject, "The rates for %s change on August 1, %s" % (team.name, self.year))
        for line in (
            "$35 a month, plus $7 for each other teammate",
            "$29 a month, plus $6 for each other teammate",
        ):
            self.assertIn(line, email.body)
        told = Team.objects.get(pk=team.pk)
        self.assertEqual(
            (told.rate_notice_version, told.rate_notice_date, told.rate_change_month),
            (2, months.as_datetime(self.at(6, 2, 10)), months.as_datetime(self.at(8, 1))),
        )
        self.assertEqual((moves_in_june, self.base_moves()), (0, [subscription.id]))
        # July's renewal is the old base with June's teammate, August's the new base with July's teammate at the old
        # rate, and September's the new base with August's teammate at the new rate.
        self.assertEqual(self.stripe.charged(owner)[1:], [2900, 2900 + 600, 3500 + 600, 3500 + 700])
        self.assertEqual(
            [self.bill_of(team, self.at(month, 1)) for month in (6, 7, 8)], [(1, 600), (1, 600), (2, 700)]
        )
        # The most a month can cost, with the five places the owner chose, follows the same months.
        self.assertEqual((most_in_july, most_in_august), (2900 + 4 * 600, 3500 + 4 * 700))

    def test_a_team_moves_only_once_an_email_reaches_its_owner_and_a_staff_comp_never_does(self):
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        quiet, quiet_subscription, quiet_team = self.bought("quietowner", self.at(5, 20, 13))
        User.objects.filter(pk=quiet.pk).update(email="")
        comp_owner = self.reader("compowner")
        comp = self.create_team(comp_owner, name="Comp desk")
        self.offer_new_rates(self.at(5, 31, 9))

        # The mail server refuses the email at 23:00 on May 31, which would have started the new rates on July 1, and
        # takes it two hours later, which starts them on August 1.
        with patch.object(EmailMultiAlternatives, "send", side_effect=smtplib.SMTPServerDisconnected("gone")):
            self.hourly(self.at(5, 31, 23))
        refused = Team.objects.get(pk=team.pk)
        self.hourly(self.at(6, 1, 1))
        for month in (6, 7):
            self.month(subscription, self.at(month, 1, 2))
            self.month(quiet_subscription, self.at(month, 1, 2))
        self.hourly(self.at(7, 2))
        self.month(subscription, self.at(8, 1))
        self.month(quiet_subscription, self.at(8, 1))
        # The owner with no email address adds one, and is told from then.
        User.objects.filter(pk=quiet.pk).update(email=quiet.email)
        self.hourly(self.at(8, 3))

        self.assertEqual((refused.rate_notice_version, refused.rate_notice_date), (None, None))
        self.assertEqual(Team.objects.get(pk=team.pk).rate_change_month, months.as_datetime(self.at(8, 1)))
        self.assertEqual(len(self.rate_emails(owner)), 1)
        self.assertEqual(self.stripe.charged(owner)[-1], 3500)
        # The team whose owner had no email address stayed on its rates, and staff heard of it once.
        self.assertEqual(self.stripe.charged(quiet)[-1], 2900)
        self.assertEqual(
            [call.kwargs["event_type"] for call in EmailStaffNotification.delay.call_args_list].count(
                "team_rate_change_unsent"
            ),
            1,
        )
        [email] = self.rate_emails(quiet)
        self.assertIn("change on October 1, %s" % self.year, email.subject)
        # A comp is billed by nobody, so its owner hears nothing and nothing about it changes.
        comp = Team.objects.get(pk=comp.pk)
        self.assertEqual(
            (self.rate_emails(comp_owner), comp.rate_version, comp.rate_notice_version), ([], None, None)
        )

    def test_a_team_bought_or_taken_over_once_new_rates_are_offered_is_on_them_from_its_first_day(self):
        self.settle_hand_overs()
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        ana = self.joins("ana", team, self.at(5, 21))
        self.month(subscription, self.at(6, 1))
        self.offer_new_rates(self.at(6, 2, 9))
        self.hourly(self.at(6, 2, 10))
        self.reads(ana, self.at(6, 5))

        # Once they are offered, a buyer agrees to the new rates and no others.
        self.pin_clock(self.at(6, 10, 12))
        late = self.reader("lateowner")
        self.stripe.known_customer(late)
        refusal = self.refusal(self.team_checkout(late, agreed_rate_version="1"))
        fresh_owner = self.reader("freshowner")
        fresh_subscription = self.buy_team(fresh_owner, agreed_rate_version="2")
        fresh = self.owned_team(fresh_owner)
        bo = self.joins("bo", fresh, self.at(6, 11))
        self.reads(bo, self.at(6, 12))

        # A teammate takes the old team over in its notice period, agreeing to the new rates, and Ana, who read before,
        # reads after too.
        self.pin_clock(self.at(6, 14))
        heir, _ = self.heir_of(owner)
        self.pin_clock(self.at(6, 15))
        self.stripe.known_customer(heir)
        self.team_checkout(heir, agreed_rate_version="2")
        heir_subscription = self.stripe.complete_checkout(heir)
        self.stripe_event("invoice.paid", self.stripe.invoice_event(heir_subscription))
        self.run_bills(self.at(6, 15, 0, 5))
        self.reads(ana, self.at(6, 20))
        most_for_heir = Team.objects.get(pk=team.pk).most_a_month_cents()
        self.month(fresh_subscription, self.at(7, 1))
        self.month(heir_subscription, self.at(7, 1))
        self.hourly(self.at(7, 5))

        self.assertEqual(refusal, "agree_to_rates")
        # June 10 at noon to July 1 is 20 and a half of June's 30 days of $35, and June 15 to July 1 is 16.
        self.assertEqual(self.stripe.charged(fresh_owner)[0], 2392)
        self.assertEqual(self.stripe.charged(heir)[0], 1867)
        self.assertEqual(self.bill_of(fresh, self.at(6, 10, 12)), (2, 700))
        # The old owner's part of June is billed at the rates they were on, and the heir's at the new ones.
        self.assertEqual(self.bill_of(team, self.at(6, 1)), (1, 600))
        self.assertEqual(self.bill_of(team, self.at(6, 15)), (2, 700))
        self.assertEqual(most_for_heir, 3500 + 4 * 700)
        self.assertEqual(self.stripe.charged(heir)[1:], [3500 + 300])
        handed = Team.objects.get(pk=team.pk)
        self.assertEqual(
            (handed.rate_version, handed.rate_notice_version, handed.rate_change_month), (2, None, None)
        )
        # Only the old owner was told of new rates, and nobody's base moves: both new subscriptions are at them.
        self.assertEqual([len(self.rate_emails(user)) for user in (owner, fresh_owner, heir)], [1, 0, 0])
        self.assertEqual(self.base_moves(), [])

    def test_a_switch_between_the_team_plans_in_the_month_before_new_rates_renews_at_the_new_plans_new_base(
        self,
    ):
        owner, subscription, team = self.bought("deskowner", self.at(5, 20, 12))
        self.month(subscription, self.at(6, 1))
        self.offer_new_rates(self.at(6, 2, 9))
        self.hourly(self.at(6, 2, 10))
        self.month(subscription, self.at(7, 1))
        self.hourly(self.at(7, 1, 3))

        # The owner switches to Enterprise, and the hourly task doesn't run again before August's renewal.
        self.pin_clock(self.at(7, 16))
        self.profile_post(owner, "switch_stripe_subscription", plan=Team.PLAN_TEAM_ENTERPRISE)
        switch = self.stripe.charged(owner)[-1]
        self.month(subscription, self.at(8, 1))

        # July was paid at $29, so what is left of it, 16 of 31 days, costs the $20 more Enterprise's $49 costs, and
        # August renews at Enterprise's new $59.
        self.assertEqual(switch, 1032)
        self.assertEqual(self.stripe.charged(owner)[-1], 5900)
        self.assertEqual(Team.objects.get(pk=team.pk).plan, Team.PLAN_TEAM_ENTERPRISE)
