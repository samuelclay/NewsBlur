"""What the team plans cost, by rate version: a monthly base, and an amount for each teammate other than the owner who
read a story that month, in cents. A team's Stripe subscription charges only the base, through the monthly price that
the version's lookup key names in Stripe (base_price_id), so no price id is kept in the code or the settings.

A later version is added to RATE_VERSIONS with lookup keys of its own and becomes OFFERED_VERSION, the version a new
team agrees to (apps/team/models.py TeamRateAgreement) and is sold at, while rates_in_force says which version a team
is billed at in a given month."""

from typing import NamedTuple

import stripe
from django.conf import settings
from django.core.cache import cache

from apps.team.models import Team
from utils import log as logging


class PlanRates(NamedTuple):
    """One team plan's rates in cents, and the lookup key of the Stripe price that charges its base each month."""

    base_cents: int
    teammate_cents: int
    base_lookup_key: str


class RateVersion(NamedTuple):
    version: int
    plans: dict

    def of(self, plan):
        return self.plans[plan]


RATE_VERSIONS = {
    1: RateVersion(
        1,
        {
            Team.PLAN_TEAM: PlanRates(2900, 600, "newsblur-premium-team-base-29"),
            Team.PLAN_TEAM_ENTERPRISE: PlanRates(4900, 900, "newsblur-premium-team-enterprise-base-49"),
        },
    ),
}
# rates.py: the version a team is sold at and its owner agrees to.
OFFERED_VERSION = 1
# rates.py: the lookup keys of the flat monthly prices the team plans were sold at before rates by use, archived in
# Stripe. A payment made on one still names its team plan on its payment row (paid_lookup_key_plan).
RETIRED_LOOKUP_KEYS = {
    "newsblur-premium-team-79": Team.PLAN_TEAM,
    "newsblur-premium-team-enterprise-129": Team.PLAN_TEAM_ENTERPRISE,
}
# rates.py: how long the price a lookup key found is used before Stripe is asked again.
PRICE_CACHE_SECONDS = 24 * 60 * 60


def offered_rates():
    """The rates a team is sold at now, both plans'."""
    return RATE_VERSIONS[OFFERED_VERSION]


def rates_in_force(team, month_start):
    """The rates team is billed at for the UTC month that starts at month_start, a Unix time (apps/team/months.py).
    There has been one version, so every team is billed at it in every month."""
    return RATE_VERSIONS[1]


def base_price_id(plan, version=OFFERED_VERSION):
    """The id of the active Stripe price that charges plan's base at a rate version, found by its lookup key and used
    for a day, or None when Stripe has no active price with that key. Errors from Stripe reach the caller."""
    lookup_key = RATE_VERSIONS[version].of(plan).base_lookup_key
    cache_key = "team_base_price:%s" % lookup_key
    price_id = cache.get(cache_key)
    if price_id:
        return price_id
    stripe.api_key = settings.STRIPE_SECRET
    prices = stripe.Price.list(lookup_keys=[lookup_key], active=True, limit=1).data
    if not prices:
        logging.debug(" ---> No active Stripe price has the lookup key %s" % lookup_key)
        return None
    cache.set(cache_key, prices[0].id, PRICE_CACHE_SECONDS)
    return prices[0].id


def lookup_key_plan(lookup_key):
    """The team plan whose base a Stripe price with this lookup key charges, at any rate version, or None."""
    if not lookup_key:
        return None
    for rate_version in RATE_VERSIONS.values():
        for plan, plan_rates in rate_version.plans.items():
            if plan_rates.base_lookup_key == lookup_key:
                return plan
    return None


def paid_lookup_key_plan(lookup_key):
    """The team plan a payment on a Stripe price with this lookup key paid for (apps/team/payments.py): a base price's
    at any rate version, or one of the flat monthly prices the team plans had before, which Stripe keeps archived and
    no subscription bills a team on (RETIRED_LOOKUP_KEYS)."""
    return lookup_key_plan(lookup_key) or RETIRED_LOOKUP_KEYS.get(lookup_key)


def dollars(cents):
    """Cents as dollars for a price in a sentence: "29" for a whole number of dollars, "6.50" otherwise."""
    if cents % 100 == 0:
        return "%d" % (cents // 100)
    return "%.2f" % (cents / 100.0)
