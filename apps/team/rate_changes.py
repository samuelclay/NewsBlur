"""Existing teams moving to a newer rate version (apps/team/rates.py). There are no rates for one team alone: once a newer
version is offered, every team its owner pays for through Stripe moves to it at the first month that starts at least
30 days after an email tells its owner. The hourly TeamProGrants (apps/team/tasks.py) runs move_teams_to_offered_rates,
so a version added to the code with the moment it is offered from needs nothing else.

Each run looks at what is recorded on each team and does what is still left, so running it every hour, twice in an
hour or not for a week leaves every team as one run on time would:
- tell_owner emails the owner of a team billed below the offered version, under the team's row lock, and records the
  version, the moment it was sent and the first month it applies to (Team.rate_notice_version, rate_notice_date,
  rate_change_month). The month is counted from the moment the email goes, so a team whose owner's email could not be
  sent is not moved: one that failed is tried again the next hour, and for an owner with no email address staff are
  told once and the email goes once they have one. Staff comps are billed by nobody and get neither.
- From the UTC month before that first month, apps/team/stripe_billing.py move_base_for_renewal moves the
  subscription's base to the new version's price without proration, so the 1st's renewal charges the new base, and the
  team records it (Team.rate_price_moved_date). The teammates of the month before, on that same invoice, keep the rates
  their span opened at (apps/team/billing.py _open_span). A run that missed that month moves it once it runs.
A team that starts, is bought again or changes hands is on the offered version from that payment on, which clears any
notice (apps/team/billing.py _start_rate_version)."""

import smtplib

import stripe
from django.db import transaction
from django.db.models import Q

from apps.profile.tasks import EmailStaffNotification
from apps.team import months, rates
from apps.team.grants import send_rate_change_email
from apps.team.models import Team
from apps.team.stripe_billing import move_base_for_renewal
from utils import log as logging

# rate_changes.py: how long before a newer version applies to a team its owner is told: the version starts on the first
# 1st at 00:00 UTC at least this long after the email.
NOTICE_SECONDS = 30 * 24 * 60 * 60


def change_month_after(sent_at):
    """The first month that starts at least NOTICE_SECONDS after sent_at, a Unix time: its 1st at 00:00 UTC, as a Unix
    time. An email at 10:00 UTC on December 2 starts the version on February 1, since January 1 is less than 30 days
    on."""
    earliest = sent_at + NOTICE_SECONDS
    start = months.month_start(earliest)
    return start if start == earliest else months.next_month_start(earliest)


def move_teams_to_offered_rates():
    """The hourly step: tell each owner left to tell, then move the base of each team whose change is a month or less
    away. A team that fails is logged and tried again the next hour, and holds up no other."""
    now = months.now_unix()
    offered = rates.offered_version()
    for team_id in _teams_billed_below(offered):
        try:
            tell_owner(team_id, offered, now)
        except (smtplib.SMTPException, OSError) as e:
            logging.debug(
                " ---> Team %s rate change email not sent, tried again next hour: %s" % (team_id, e)
            )
    for team in _teams_to_move(now):
        try:
            move_base_for_renewal(team, now)
        except stripe.error.StripeError as e:
            logging.debug(
                " ---> Team %s base not moved to its new rates, tried again next hour: %s" % (team.pk, e)
            )


def _teams_billed_below(offered):
    """The ids of the active teams Stripe bills whose subscription began billing them below the offered version, without
    an email sent about it: one query, which finds none while one version is offered. A team waiting for an older
    version to start is among them, and tell_owner leaves it until that version is in force."""
    billed_below = Q(rate_version__lt=offered)
    if offered > rates.FIRST_VERSION:
        # rate_changes.py: a team from before versions were recorded is billed at the first.
        billed_below |= Q(rate_version=None)
    return list(
        Team.objects.filter(billed_below, status=Team.STATUS_ACTIVE, billing_provider=Team.PROVIDER_STRIPE)
        .exclude(billing_reference=None)
        .exclude(rate_notice_version=offered, rate_notice_date__isnull=False)
        .values_list("pk", flat=True)
    )


def _teams_to_move(now):
    """The active teams Stripe bills whose owner was told of a change that starts on the next 1st, or started without
    their base moved, and whose base hasn't moved yet."""
    return list(
        Team.objects.filter(
            status=Team.STATUS_ACTIVE,
            billing_provider=Team.PROVIDER_STRIPE,
            rate_notice_date__isnull=False,
            rate_price_moved_date=None,
            rate_change_month__lte=months.as_datetime(months.next_month_start(now)),
        ).exclude(billing_reference=None)
    )


def tell_owner(team_id, offered, now):
    """Email the owner of the team that its plan moves to the offered version, and record it, under the team's row lock
    so two runs at once send one email. Nothing for a team with an email about an older version whose month hasn't come,
    or one already told, which the lock makes the second of two runs find. Once an older version is in force, it is the
    team's (Team.rate_version) before the newer one is told of. Sending raises what the mail server raised, and nothing
    is recorded."""
    month = months.month_start(now)
    with transaction.atomic():
        team = (
            Team.objects.select_for_update(of=("self",))
            .select_related("owner")
            .filter(pk=team_id, status=Team.STATUS_ACTIVE, billing_provider=Team.PROVIDER_STRIPE)
            .first()
        )
        if not team or not team.owner or rates.rates_in_force(team, month).version >= offered:
            return
        told = team.rate_notice_date is not None
        if told and (team.rate_notice_version == offered or months.as_unix(team.rate_change_month) > month):
            return
        if told:
            team.rate_version = team.rate_notice_version
        now_rates = rates.rates_in_force(team, month).of(team.plan)
        change_month = change_month_after(now)
        unsent_before = team.rate_notice_version == offered
        sent = send_rate_change_email(
            team, now_rates, rates.RATE_VERSIONS[offered].of(team.plan), change_month
        )
        team.rate_notice_version = offered
        team.rate_notice_date = months.as_datetime(now) if sent else None
        team.rate_change_month = months.as_datetime(change_month) if sent else None
        team.rate_price_moved_date = None
        team.save(
            update_fields=[
                "rate_version",
                "rate_notice_version",
                "rate_notice_date",
                "rate_change_month",
                "rate_price_moved_date",
                "updated_date",
            ]
        )
    if sent:
        logging.user(
            team.owner,
            "~FCTeam %s told of rate version %s from %s" % (team.pk, offered, team.rate_change_month),
        )
    elif not unsent_before:
        EmailStaffNotification.delay(
            event_type="team_rate_change_unsent",
            subject="Team rate change not sent: %s" % team.owner.username,
            body="%s owns %s, which is billed at rate version %s, and has no email address, so they can't be told of "
            "rate version %s. The team stays on its rates until they have one, and the email goes out the hour after."
            % (team.owner.username, team.name, rates.rates_in_force(team, month).version, offered),
        )
