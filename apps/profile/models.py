"""User profile and subscription models: Profile, PaymentHistory, premium tiers, and billing.

Profile extends Django's User with subscription tier (Free/Premium/Archive/Pro),
payment integration (Stripe, PayPal), notification preferences, and usage limits.
PaymentHistory tracks all billing events.
"""

import datetime
import hashlib
import math
import re
import time
import uuid
from wsgiref.util import application_uri

import dateutil
import mongoengine as mongo
import paypalrestsdk
import redis
import requests
import stripe
from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, models, transaction
from django.db.models import Avg, Count, Q, Sum
from django.db.models.signals import post_save, pre_delete
from django.db.utils import DatabaseError
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.functional import cached_property
from django.utils.translation import gettext, ngettext
from paypal.standard.ipn.models import PayPalIPN
from paypal.standard.ipn.signals import invalid_ipn_received, valid_ipn_received
from zebra.signals import (
    zebra_webhook_charge_dispute_created,
    zebra_webhook_charge_refunded,
    zebra_webhook_charge_succeeded,
    zebra_webhook_checkout_session_completed,
    zebra_webhook_customer_subscription_created,
    zebra_webhook_customer_subscription_deleted,
    zebra_webhook_customer_subscription_updated,
    zebra_webhook_invoice_created,
    zebra_webhook_invoice_paid,
    zebra_webhook_invoice_payment_failed,
    zebra_webhook_invoice_payment_succeeded,
)

from apps.ask_ai.usage import AskAIUsageTracker
from apps.feed_import.models import OPMLExporter
from apps.listen.models import MListenDaily
from apps.reader.models import RUserStory, UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.rss_feeds.tasks import SchedulePremiumSetup
from apps.team import months as team_months
from apps.team.models import (
    Team,
    TeamAccountLock,
    TeamProGrant,
    active_team,
    team_plan_fields,
    team_pro_grant,
)
from apps.team.rates import dollars as rates_dollars
from apps.team.rates import lookup_key_plan, rates_in_force
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import chunks
from utils.languages import in_account_language, localized_number
from utils.user_functions import generate_secret_token
from vendor.paypalapi.exceptions import PayPalAPIResponseError
from vendor.paypalapi.interface import PayPalInterface
from vendor.timezones.fields import TimeZoneField

# models.py: the stored PayPal IPNs an account's subscriptions and payments are read from. A notice whose
# postback PayPal verified counts even when django-paypal flagged it for another reason. A flagged one PayPal
# answered otherwise is left out (paypal_payment_was_flagged), as is one django-paypal couldn't read, which it
# stores blank.
PAYPAL_IPNS_COUNTED = Q(flag=False) | Q(response="VERIFIED")


class Profile(models.Model):
    # Feed limits by subscription tier
    FREE_FEED_LIMIT = 64
    PREMIUM_FEED_LIMIT = 1024
    ARCHIVE_FEED_LIMIT = 4096
    PRO_FEED_LIMIT = 10000

    user = models.OneToOneField(User, unique=True, related_name="profile", on_delete=models.CASCADE)
    is_premium = models.BooleanField(default=False)
    is_archive = models.BooleanField(default=False, blank=True, null=True)
    # Premium Archive Extra: Premium Archive with 10 hours of Listen a month instead of 1 (apps/listen/usage.py).
    # Always set together with is_archive, and cleared on Pro, on a switch back to Archive and on deactivation.
    is_archive_extra = models.BooleanField(default=False, blank=True, null=True)
    is_pro = models.BooleanField(default=False, blank=True, null=True)
    premium_expire = models.DateTimeField(blank=True, null=True)
    send_emails = models.BooleanField(default=True)
    preferences = models.TextField(default="{}")
    # models.py keeps acquisition language immutable; current device language can change independently.
    signup_language = models.CharField(max_length=16, null=True, blank=True)
    last_read_language = models.CharField(max_length=16, null=True, blank=True)
    view_settings = models.TextField(default="{}")
    collapsed_folders = models.TextField(default="[]")
    feed_pane_size = models.IntegerField(default=282)
    days_of_unread = models.IntegerField(default=settings.DAYS_OF_UNREAD, blank=True, null=True)
    tutorial_finished = models.BooleanField(default=False)
    hide_getting_started = models.BooleanField(default=False, null=True, blank=True)
    hide_trial_module = models.BooleanField(default=False, null=True, blank=True)
    has_setup_feeds = models.BooleanField(default=False, null=True, blank=True)
    has_found_friends = models.BooleanField(default=False, null=True, blank=True)
    has_trained_intelligence = models.BooleanField(default=False, null=True, blank=True)
    last_seen_on = models.DateTimeField(default=datetime.datetime.now)
    last_seen_ip = models.CharField(max_length=50, blank=True, null=True)
    # The language this account's devices last asked for, kept by apps/profile/language.py so emails reach
    # Automatic users in it (utils/languages.py:account_language).
    last_seen_language = models.CharField(max_length=16, blank=True, null=True)
    dashboard_date = models.DateTimeField(default=datetime.datetime.now)
    timezone = TimeZoneField(default="America/New_York")
    secret_token = models.CharField(max_length=12, blank=True, null=True)
    stripe_4_digits = models.CharField(max_length=4, blank=True, null=True)
    stripe_id = models.CharField(max_length=24, blank=True, null=True)
    paypal_sub_id = models.CharField(max_length=24, blank=True, null=True)
    # paypal_payer_id   = models.CharField(max_length=24, blank=True, null=True)
    premium_renewal = models.BooleanField(default=False, blank=True, null=True)
    active_provider = models.CharField(max_length=24, blank=True, null=True)
    is_premium_trial = models.BooleanField(default=None, blank=True, null=True)
    is_grandfathered = models.BooleanField(default=False, blank=True, null=True)
    grandfather_expires = models.DateTimeField(blank=True, null=True)
    has_scoped_classifiers = models.BooleanField(default=False, blank=True, null=True)
    # models.py: Usage billing for AI credits past the plan's monthly ones (apps/analyzer/ai_credits.py).
    # is_usage_billing turns on when the reader saves a card through Stripe Checkout and off when they
    # cancel it or an AI credits invoice is declined. usage_billing_limit is the optional monthly cap
    # on that overage: filters pause when it's reached and the bill stops there.
    is_usage_billing = models.BooleanField(default=False, blank=True, null=True)
    usage_billing_limit = models.DecimalField(
        max_digits=8,
        decimal_places=2,
        blank=True,
        null=True,
        help_text="Optional monthly spending limit in USD for AI classifiers",
    )

    # How much premium time one payment buys. NewsBlur bills annually for Premium and
    # Premium Archive and monthly for Premium Pro, so these are the only two periods.
    # The monthly figure runs a day long on purpose: expirations are compared against
    # the clock constantly, and 31 keeps a monthly subscriber covered through the gap
    # between two charges instead of lapsing for a day each month.
    MONTHLY_PERIOD_DAYS = 31
    ANNUAL_PERIOD_DAYS = 365
    # Gaps shorter than this read as a monthly cadence. Set well above 31 so a skipped
    # or retried charge doesn't misread a monthly subscriber as annual, and well below
    # 365 so an annual subscriber never reads as monthly.
    MONTHLY_GAP_CEILING_DAYS = 180
    # Every price NewsBlur has billed annually: $12 and $24 grandfathered, $36 Premium,
    # $99 Premium Archive, $299 Premium Pro yearly. The MONTHLY_PRICES, Premium Pro's $29
    # monthly, are absent here, which is what makes a charge at any of these mean a full year.
    # A team's charges are read by the plan and period recorded with them, never by their
    # amount (premium_expire_from_payments).
    ANNUAL_PRICES = {12, 24, 36, 99, 159, 299}
    # Prices only ever billed monthly: Premium Pro at $29. A charge at one of these buys a month
    # from its own date and doesn't stack with the account's other charges, so a first Premium
    # Pro charge, or one after an annual plan, doesn't read as a year.
    MONTHLY_PRICES = {29}
    # models.py: the PayPal plans the team plans had before NewsBlur sold them through Stripe alone, live and sandbox,
    # which PayPal still has. A payment PayPal takes on one is recorded as that team plan's (paypal_payment_period).
    RETIRED_PAYPAL_TEAM_PLANS = {
        "P-8S7370738J488325JNMEUTOI": "team",
        "P-26G78309H2256220LNMEUTOA": "team",
        "P-82711566SE765874KNMEUTOI": "team_enterprise",
        "P-4PW05904U2821301YNMEUTOI": "team_enterprise",
    }
    # A same-identifier store receipt arriving within this window is a duplicate
    # submission (relaunch, restore, race); beyond it, it's the next auto-renewal.
    # Old iOS clients (pre-14.4) send Apple's original_transaction_id, which is
    # identical for every renewal of a subscription, so an identifier match can't
    # be rejected forever — that silently expired paying subscribers whose yearly
    # renewals were dropped as duplicates (apps/profile/models.py, forum #13799).
    # 292 (80% of a year) and 24 (80% of a month) leave slack for renewals that
    # register early or rows that were recorded late.
    ANNUAL_RENEWAL_WINDOW_DAYS = 292
    MONTHLY_RENEWAL_WINDOW_DAYS = 24
    # Placeholder identifiers old iOS clients send when StoreKit gave them no
    # transaction id. They carry no uniqueness, so only the 3-day recent-payment
    # check can dedupe them.
    STORE_PLACEHOLDER_IDENTIFIERS = ("missing", "in-progress")
    # models.py: the columns that hold the account's plan, which save() writes only from an instance that changed
    # one of them.
    TIER_FLAG_FIELDS = ("is_premium", "is_premium_trial", "is_archive", "is_archive_extra", "is_pro")

    @classmethod
    def team_payments(cls):
        """models.py: the payment rows for a team plan, each of which names it: a team's Stripe charge, its teammates'
        alone included (apps/team/payments.py), and a payment on a team plan PayPal still has (paypal_payment_period).
        """
        return Q(plan__in=[plan for plan, _ in Team.PLAN_CHOICES])

    @cached_property
    def credits_profile(self):
        """The profile whose monthly credits this account's natural language classifiers spend, and whose usage
        billing pays for what goes past them (apps/analyzer/ai_credits.py). It's the account's own, or on an active
        team the owner's (apps/team/models.py team_owner_id): a team is one Premium Pro account, and every allowance
        Pro meters is the team's, counted on its owner's account. So every question about credits is asked of this
        profile and every spend counts on it, whoever on the team spent it, and nothing asks a teammate's own plan
        about credits while they hold a seat.

        models.py: it follows the seat as it is now. When a seat ends (leaving, removal, the team lapsing, the
        account's deletion) it is the account's own again at once, and what the account spent on the team stays
        counted on the owner's. From a hand over's flip it is the new owner's. Nothing carries over: what the team
        spent before the flip stays counted on the previous owner's month, and credits past the plan from before it
        stay the previous owner's to pay, by ai_credits.py's own rules (charge_last_month).

        It's looked up once for each Profile instance, which is one request's or one task's, so the credits fields one
        page or payload sends agree and cost one lookup. A seat that changes is seen by the next instance loaded, as
        every spend loads its own (ai_credits.py spend).
        """
        team = self.credits_team
        if not team or team.owner_id == self.user_id:
            return self
        owner = Profile.objects.get(user_id=team.owner_id)
        # models.py: the owner's credits grow with the team's active teammates (ai_credits.py monthly_credits), which
        # asks the owner's credits_team. The owner's own lookup would find this same team, so it is handed on.
        owner.__dict__["credits_team"] = team
        return owner

    @cached_property
    def credits_team(self):
        """The active team this account holds a seat on, whose owner's credits everyone on it spends (credits_profile),
        or None, looked up once for each Profile instance (apps/team/models.py active_team). Everyone on an active team
        carries the Pro flags, so other accounts skip the lookup. This runs for every profile payload (canonical).
        """
        if not self.is_pro:
            return None
        return active_team(self.user_id)

    @property
    def can_use_ai_classifiers(self):
        """Whether this account's natural language text and image filters score stories.

        models.py: Anyone can create and test AI filters. They run on every plan that includes
        monthly AI credits (Premium, Premium Archive and Premium Pro) and for anyone with usage
        billing, until the month's credits or limit run out (apps/analyzer/ai_credits.py).
        On a team they are the owner's credits and usage billing (credits_profile).
        """
        from apps.analyzer import ai_credits

        credits_profile = self.credits_profile
        # models.py: Premium Pro always includes credits, a team's however many are active on it, so they aren't
        # counted for every story list a team's owner or teammate loads (ai_credits.py team_credits).
        return bool(
            credits_profile.is_pro
            or ai_credits.monthly_credits(credits_profile)
            or ai_credits.has_usage_billing(credits_profile)
            or ai_credits.is_unlimited()
        )

    def credits_payloads(self, credits_profile=None, include_x_feeds=False):
        """This month's credits as this account sees them, in both payloads (apps/analyzer/ai_credits.py payloads:
        usage_credits in credits, which are cents, and ai_credits in millicents): those of the account whose credits it
        spends (credits_profile, which a caller that has it passes). is_managed_by_team_owner, in both, says that
        account is a team owner's other than this one, who alone turns usage billing on or off and sets its limit
        (apps/profile/views.py _team_billing_refusal), so no client offers a teammate those controls.
        include_x_feeds adds this month's X feeds site by site, and only to an account's own credits: on a team those
        sites are the owner's own subscriptions.

        models.py: for the owner of an active team both payloads also get x_feeds.teammates, each teammate's share of
        what the team spent this month on X feeds only teammates follow, which are never named (apps/team/x_feeds.py),
        once there is any, in each payload's own credits. The listed sites and the shares add up to the month's X
        credits."""
        from apps.analyzer import ai_credits

        credits_profile = credits_profile or self.credits_profile
        own_credits = credits_profile.user_id == self.user_id
        payloads = ai_credits.payloads(credits_profile, include_x_feeds=include_x_feeds and own_credits)
        for payload in payloads.values():
            # models.py: keep is_managed_by_team_owner for team wording ("your team's plan") while
            # granting flat-team billing controls via can_manage_usage_billing.
            payload["is_managed_by_team_owner"] = not own_credits
            payload["can_manage_usage_billing"] = True
        credits = payloads["usage_credits"]
        team = include_x_feeds and own_credits and credits["x_used"] and credits_profile.credits_team
        if team and team.owner_id == self.user_id:
            from apps.team.x_feeds import x_teammate_shares, x_teammates

            shares = x_teammate_shares(self.user_id, credits["month"])
            if shares:
                credits["x_feeds"]["teammates"] = x_teammates(shares, ai_credits._credits)
                payloads["ai_credits"]["x_feeds"]["teammates"] = x_teammates(shares, ai_credits._millicents)
        return payloads

    def ai_credits_state(self, credits_profile=None, include_x_feeds=False):
        """credits_payloads' usage_credits alone, in credits (cents), as the web reads them."""
        return self.credits_payloads(credits_profile, include_x_feeds=include_x_feeds)["usage_credits"]

    @property
    def usage_credits_json(self):
        """This month's usage credits in credits (cents), as this account sees them (ai_credits_state), for
        templates/base.html NEWSBLUR.Globals.usage_credits."""
        return json.encode(self.ai_credits_state())

    @property
    def is_self_hosted_ai(self):
        """True on a server that runs Jev without Stripe billing, like a self-hosted NewsBlur,
        where AI credits are never counted (apps/analyzer/ai_credits.py is_unlimited)."""
        from apps.analyzer import ai_credits, jev

        return ai_credits.is_unlimited() and jev.is_configured()

    def __str__(self):
        return "%s <%s>%s%s%s%s" % (
            self.user,
            self.user.email,
            " (Premium)" if self.is_premium and not self.is_archive and not self.is_pro else "",
            " (Premium ARCHIVE)" if self.is_archive and not self.is_archive_extra and not self.is_pro else "",
            " (Premium ARCHIVE EXTRA)" if self.is_archive_extra and not self.is_pro else "",
            " (Premium PRO)" if self.is_pro else "",
        )

    @classmethod
    def plan_to_stripe_price(cls, plan):
        price = None
        if plan == "premium":
            price = "newsblur-premium-36"
        elif plan == "archive":
            price = "price_0KK5a7wdsmP8XBlaHfbQNnaL"
            if settings.DEBUG:
                price = "price_0KK5tVwdsmP8XBlaXW1vYUn9"
        elif plan == "archive_extra":
            # $159/year "NewsBlur Premium Archive Extra Subscription", created 2026-11-24 (lookup key
            # newsblur-premium-archive-extra-159 in both live and test mode).
            price = "price_0UfXStwdsmP8XBla7MuFguMA"
            if settings.DEBUG:
                price = "price_0UfXTewdsmP8XBlaAvwxmzi1"
        elif plan == "pro":
            price = "price_0KK5cvwdsmP8XBla2tFdDhpy"
            if settings.DEBUG:
                price = "price_0KK5twwdsmP8XBlasifbX56Z"
        # models.py: a team plan's price is found in Stripe by its lookup key (apps/team/rates.py base_price_id).
        return price

    @classmethod
    def stripe_price_plan(cls, price):
        """The plan a Stripe price is for, or None. price is the price as Stripe gives it, or its id. A team plan's
        price is named by its lookup key (apps/team/rates.py), and every other plan's by the id plan_to_stripe_price
        gives it."""
        if price is not None and not isinstance(price, str):
            lookup_key = (
                price.get("lookup_key") if isinstance(price, dict) else getattr(price, "lookup_key", None)
            )
            team_plan = lookup_key_plan(lookup_key)
            if team_plan:
                return team_plan
            price = price.get("id") if isinstance(price, dict) else getattr(price, "id", None)
        return next(
            (plan for plan in cls.PAID_PLANS if price and price == cls.plan_to_stripe_price(plan)), None
        )

    @staticmethod
    def usage_billing_price_ids():
        """The per-classification metered prices usage billing used before AI credits, which
        billed through a subscription. AI credits are charged with invoices instead
        (apps/analyzer/ai_credits.py charge_unbilled). Readers who have one keep it, and its
        card pays for their credits."""
        return set(
            filter(
                None, [settings.STRIPE_PRICE_TEXT_CLASSIFICATION, settings.STRIPE_PRICE_IMAGE_CLASSIFICATION]
            )
        )

    @staticmethod
    def latest_subscription_charges(stripe_customer_id):
        """The customer's latest Stripe charge for a plan, as a list of at most one, for the refunds
        that refund the latest payment. Usage billing charges AI credits on the same customer
        (apps/analyzer/ai_credits.py), and a team's teammates of a month that has ended are charged
        on invoices of their own (apps/team/month_bill.py), and neither is a plan's payment: both
        paid for what was used. A renewal of a team carries the month before's teammates with its
        base, and is its plan's payment."""
        starting_after = None
        while True:
            params = {"customer": stripe_customer_id, "limit": 100, "expand": ["data.invoice"]}
            if starting_after:
                params["starting_after"] = starting_after
            page = stripe.Charge.list(**params)
            for charge in page.data:
                if not Profile.is_ai_credits_charge(charge) and not Profile.is_teammates_charge(charge):
                    return [charge]
            # A reader whose filters keep reaching the $10 charge can have many AI credit
            # charges after the plan's payment, so the search pages past them.
            if getattr(page, "has_more", False) is not True or not page.data:
                return []
            starting_after = page.data[-1].id

    @staticmethod
    def is_ai_credits_charge(payment):
        """True for a Stripe charge that paid an AI credits invoice (apps/analyzer/ai_credits.py
        charge_unbilled), given a charge listed with its invoice expanded."""
        from apps.analyzer import ai_credits

        invoice = payment.get("invoice")
        if not invoice or isinstance(invoice, str):
            return False
        return (invoice.get("metadata") or {}).get("purpose") == ai_credits.INVOICE_PURPOSE

    @staticmethod
    def is_teammates_charge(payment):
        """True for a Stripe charge that paid an invoice of a team's teammates alone, for a month that ended without a
        renewal to carry them (apps/team/month_bill.py), given a charge listed with its invoice expanded."""
        # models.py: apps/team/month_bill.py imports this module.
        from apps.team.month_bill import SPAN_METADATA

        invoice = payment.get("invoice")
        if not invoice or isinstance(invoice, str):
            return False
        key = (invoice.get("metadata") or {}).get(SPAN_METADATA)
        return isinstance(key, str) and bool(key)

    @staticmethod
    def is_usage_billing_subscription(subscription):
        """True for a metered sub from usage billing before AI credits.

        It shares the Stripe customer with the yearly tier sub, so switching, canceling, and
        reactivating the tier sub must all skip it while it lasts (apps/profile/models.py).
        """
        usage_price_ids = Profile.usage_billing_price_ids()
        if not usage_price_ids:
            return False
        items = (
            subscription.get("items")
            if isinstance(subscription, dict)
            else getattr(subscription, "items", None)
        )
        data = items.get("data") if isinstance(items, dict) else getattr(items, "data", None)
        for item in data or []:
            price = item.get("price") if isinstance(item, dict) else getattr(item, "price", None)
            price_id = price.get("id") if isinstance(price, dict) else getattr(price, "id", None)
            if price_id in usage_price_ids:
                return True
        return False

    @classmethod
    def plan_to_paypal_plan_id(cls, plan):
        price = None
        if plan == "premium":
            price = "P-48R22630SD810553FMHZONIY"
            if settings.DEBUG:
                price = "P-4RV31836YD8080909MHZROJY"
        elif plan == "archive":
            price = "P-5JM46230U31841226MHZOMZY"
            if settings.DEBUG:
                price = "P-2EG40290653242115MHZROQQ"
        elif plan == "archive_extra":
            # $159/year "NewsBlur Premium Archive Extra subscription". There is no sandbox plan, so local
            # development offers Archive Extra through Stripe only.
            price = None if settings.DEBUG else "P-42M09399PN6032344NMDG2LI"
        elif plan == "pro":
            price = "P-1AE0908250058421JM565SVY"
            if settings.DEBUG:
                price = "P-1AE0908250058421JM565SVY"
        return price

    @classmethod
    def stripe_payment_period(cls, charge):
        """(plan, end of the period paid for) from the invoice a Stripe charge paid, which comes expanded with a charge
        the history sync lists or is read from Stripe by its id: the first line, on any page of its lines, that charges
        for a plan (stripe_price_plan), with the service period Stripe gives it. (None, None) when the charge paid for no
        plan or Stripe can't say. A team's charges are recorded by apps/team/payments.py instead."""
        # models.py: apps/team/payments.py imports this module.
        from apps.team.payments import all_invoice_lines

        invoice = charge.get("invoice")
        try:
            if isinstance(invoice, str):
                invoice = stripe.Invoice.retrieve(invoice)
            lines = all_invoice_lines(invoice) if invoice else []
        except stripe.error.StripeError as e:
            logging.debug(
                " ---> Couldn't read the invoice of Stripe charge %s for its plan: %s" % (charge.get("id"), e)
            )
            return None, None
        for line in lines:
            plan = cls.stripe_price_plan(line.get("price"))
            if plan and (line.get("amount") or 0) > 0:
                return plan, datetime.datetime.fromtimestamp(line["period"]["end"])
        return None, None

    @classmethod
    def paypal_payment_period(cls, paypal_subscription, paid_on):
        """(plan, end of the period paid for) for a payment a PayPal subscription took on paid_on: the subscription's
        plan, a team plan PayPal still has among them (RETIRED_PAYPAL_TEAM_PLANS), and the billing cycle PayPal gives
        that plan when the subscription was read with it."""
        plan_id = paypal_subscription.get("plan_id")
        plan = cls.paypal_plan_id_to_plan(plan_id) or cls.RETIRED_PAYPAL_TEAM_PLANS.get(plan_id)
        for cycle in (paypal_subscription.get("plan") or {}).get("billing_cycles") or []:
            frequency = cycle.get("frequency") or {}
            unit = {"MONTH": "months", "YEAR": "years"}.get(frequency.get("interval_unit"))
            if cycle.get("tenure_type") == "REGULAR" and unit:
                interval = dateutil.relativedelta.relativedelta(
                    **{unit: int(frequency.get("interval_count") or 1)}
                )
                return plan, datetime.datetime.combine(paid_on, datetime.time()) + interval
        return plan, None

    # Paid plans from lowest to highest.
    PAID_PLANS = ("premium", "archive", "archive_extra", "pro")

    @classmethod
    def stripe_price_to_plan(cls, price):
        """The paid plan a current Stripe price sells, or None for any other price, such as a legacy
        newsblur-premium-24 that run_premium_pricing_migration moves to the $36 price."""
        if not price:
            return None
        for plan in cls.PAID_PLANS:
            if cls.plan_to_stripe_price(plan) == price:
                return plan
        return None

    @classmethod
    def paypal_plan_id_to_plan(cls, plan_id):
        """The paid plan a current PayPal plan id sells, or None for any other plan id."""
        if not plan_id:
            return None
        for plan in cls.PAID_PLANS:
            if cls.plan_to_paypal_plan_id(plan) == plan_id:
                return plan
        return None

    @classmethod
    def is_lower_plan(cls, plan, than_plan):
        """True when both are paid plans and plan sits below than_plan."""
        if plan not in cls.PAID_PLANS or than_plan not in cls.PAID_PLANS:
            return False
        return cls.PAID_PLANS.index(plan) < cls.PAID_PLANS.index(than_plan)

    @property
    def paid_plan(self):
        """The paid plan the account is on now, or None for a free or trial account."""
        if not self.is_premium or self.is_premium_trial:
            return None
        if self.is_pro:
            return "pro"
        if self.is_archive_extra:
            return "archive_extra"
        if self.is_archive:
            return "archive"
        return "premium"

    @property
    def can_switch_to_lower_plan(self):
        """True when the account's plan comes from a Stripe or PayPal subscription that can move to a lower
        plan's price. The upgrade dialog offers "Switch to" a lower plan only then
        (media/js/newsblur/reader/reader_premium_upgrade.js)."""
        return self.active_provider in ("stripe", "paypal")

    @property
    def can_register_oauth_application(self):
        return bool(
            self.is_pro
            and self.is_premium
            and not self.is_premium_trial
            and self.user.is_active
            and (
                self.premium_expire is None
                or self.premium_expire > datetime.datetime.now()
                or team_pro_grant(self.user_id)
            )
        )

    @property
    def premium_available_text_classifiers(self):
        return self.is_archive or self.is_pro

    @property
    def unread_cutoff(self, force_premium=False, force_archive=False):
        if self.is_archive or force_archive:
            days_of_unread = self.days_of_unread or settings.DAYS_OF_UNREAD
            return datetime.datetime.utcnow() - datetime.timedelta(days=days_of_unread)
        if self.is_premium or force_premium:
            return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD)

        return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD_FREE)

    @property
    def unread_cutoff_premium(self):
        return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD)

    @property
    def days_of_story_hashes(self):
        if self.is_archive:
            return settings.DAYS_OF_STORY_HASHES_ARCHIVE
        return settings.DAYS_OF_STORY_HASHES

    @property
    def is_on_trial(self):
        """Returns True if user is currently on a premium trial."""
        return self.is_premium_trial is True and self.is_premium

    @property
    def trial_days_remaining(self):
        """Returns number of days remaining in trial, or None if not on trial."""
        if not self.is_on_trial or not self.premium_expire:
            return None
        delta = self.premium_expire - datetime.datetime.now()
        return max(0, delta.days)

    @property
    def can_start_trial(self):
        """Returns True if user is eligible to start a premium trial."""
        if self.is_premium:
            return False
        if self.is_premium_trial is False:
            return False
        return True

    @property
    def is_feed_limit_temporarily_exempt(self):
        """
        Returns True if this premium user is temporarily exempt from feed limits.

        This applies to grandfathered users who had 2000+ feeds at launch.
        They get a one-year grace period (grandfather_expires) to either upgrade
        to Archive or mute down to the 2000 feed limit.
        """
        # Only applies to grandfathered premium users (not archive/pro)
        if not self.is_premium or self.is_archive or self.is_pro:
            return False
        if not self.is_grandfathered:
            return False

        # If grandfather_expires is set and in the future, user is temporarily exempt
        if self.grandfather_expires:
            expires = self.grandfather_expires
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=datetime.timezone.utc)
            now = datetime.datetime.now(datetime.timezone.utc)
            if now < expires:
                return True

        return False

    @property
    def max_feed_limit(self):
        """
        Returns the maximum number of feeds allowed for this user's subscription tier.

        Grandfathering: Users with > 1024 feeds at launch get 1 year grace period.
        During grace period (grandfather_expires in future), no limit applies.
        After grace period expires, standard 1024 limit applies.
        """
        if self.is_pro:
            return self.PRO_FEED_LIMIT
        if self.is_archive:
            return self.ARCHIVE_FEED_LIMIT
        if self.is_premium:
            # Grandfathered users in grace period have no limit
            if self.is_feed_limit_temporarily_exempt:
                return None
            return self.PREMIUM_FEED_LIMIT
        return self.FREE_FEED_LIMIT

    @property
    def premium_feed_limit(self):
        """Returns the Premium tier feed limit (for upgrade prompts)."""
        return self.PREMIUM_FEED_LIMIT

    @property
    def archive_feed_limit(self):
        """Returns the Archive tier feed limit (for upgrade prompts)."""
        return self.ARCHIVE_FEED_LIMIT

    @property
    def pro_feed_limit(self):
        """Returns the Pro tier feed limit (for upgrade prompts)."""
        return self.PRO_FEED_LIMIT

    @property
    def add_feed_limit(self):
        """
        Returns the feed limit for adding new feeds, or None if no limit.

        Grandfathered premium users have no limit (returns None).
        Same as max_feed_limit - grandfathered users can add feeds freely.
        """
        return self.max_feed_limit

    def can_use_ask_ai(self):
        return AskAIUsageTracker(self.user).can_use()

    def increment_ask_ai_usage(self, question_id=None, story_hash=None, request_id=None, cached=False):
        AskAIUsageTracker(self.user).record_usage(
            question_id=question_id, story_hash=story_hash, request_id=request_id, cached=cached
        )

    def get_ask_ai_usage_message(self):
        return AskAIUsageTracker(self.user).get_usage_message()

    @property
    def team_fields(self):
        """The team plan this account is on (apps/team/models.py team_plan_fields), for canonical and
        templates/base.html."""
        return team_plan_fields(self)

    @property
    def own_plan_store(self):
        """The store that bills the plan this account pays for on its own, "app_store" or "play", or None
        (apps/team/grants.py own_plan_store). templates/base.html asks only for an account on no active team, whose
        payments are its own and never a team's."""
        # models.py: apps/team/grants.py imports this module.
        from apps.team.grants import own_plan_store

        return own_plan_store(self)

    def canonical(self):
        # models.py: on a team every credits field is the owner's (credits_profile), looked up once here. A plan
        # pause is exactly can_use_ai_classifiers being false (apps/analyzer/ai_credits.py _pause_reason), as
        # reader_ai_credits.js reads it too.
        credits_profile = self.credits_profile
        credit_payloads = self.credits_payloads(credits_profile)
        return {
            "is_premium": self.is_premium,
            "is_archive": self.is_archive,
            "is_archive_extra": bool(self.is_archive_extra),
            "is_pro": self.is_pro,
            "is_premium_trial": self.is_premium_trial,
            "trial_days_remaining": self.trial_days_remaining,
            "can_start_trial": self.can_start_trial,
            "premium_expire": int(self.premium_expire.strftime("%s")) if self.premium_expire else 0,
            "preferences": json.decode(self.preferences or "{}"),
            # models.py: per-feed/folder layout and style overrides synced to iOS, macOS, and Android via /reader/feeds.
            "view_settings": json.decode(self.view_settings or "{}"),
            "tutorial_finished": self.tutorial_finished,
            "hide_getting_started": self.hide_getting_started,
            "hide_trial_module": self.hide_trial_module,
            "has_setup_feeds": self.has_setup_feeds,
            "has_found_friends": self.has_found_friends,
            "has_trained_intelligence": self.has_trained_intelligence,
            "dashboard_date": self.dashboard_date,
            # models.py: Whether natural language classifiers run on this account and how much
            # of this month's usage credits are left, for the iOS and Android apps, which read
            # user_profile from /reader/feeds. usage_credits counts credits in cents and
            # ai_credits in millicents for builds that count 1,000 credits to the cent
            # (apps/analyzer/ai_credits.py payloads). The web reads them from
            # templates/base.html NEWSBLUR.Globals.
            "can_use_ai_classifiers": credit_payloads["usage_credits"]["pause_reason"] != "plan",
            **credit_payloads,
            "is_usage_billing": bool(credits_profile.is_usage_billing),
            "is_self_hosted_ai": self.is_self_hosted_ai,
            "usage_billing_limit": (
                float(credits_profile.usage_billing_limit) if credits_profile.usage_billing_limit else None
            ),
            **self.team_fields,
        }

    @classmethod
    def from_db(cls, db, field_names, values):
        profile = super().from_db(db, field_names, values)
        profile._remember_tier_flags()
        return profile

    def refresh_from_db(self, using=None, fields=None):
        refreshed = None if fields is None else list(fields)
        super().refresh_from_db(using=using, fields=fields)
        self._remember_tier_flags(refreshed)

    def _remember_tier_flags(self, fields=None):
        """Note the loaded tier flags, or only those named, as this instance last read or wrote them. A deferred
        flag isn't loaded here."""
        remembered = dict(self.__dict__.get("_tier_flags_in_db") or {})
        for name in self.TIER_FLAG_FIELDS:
            if name in self.__dict__ and (fields is None or name in fields):
                remembered[name] = self.__dict__[name]
        self._tier_flags_in_db = remembered

    def _tier_flags_unchanged(self):
        remembered = self.__dict__.get("_tier_flags_in_db")
        loaded = {name: self.__dict__[name] for name in self.TIER_FLAG_FIELDS if name in self.__dict__}
        return remembered is not None and loaded == remembered

    def save(self, *args, **kwargs):
        if not self.secret_token:
            self.secret_token = generate_secret_token(self.user.username, 12)
        # models.py: a request or task that loaded this profile before the plan changed elsewhere (a team seat
        # starting or ending in apps/team/grants.py, another payment webhook) and saves the whole row after must
        # not write the old plan back, so the tier flags are written only when this instance changed one.
        if not args and kwargs.get("update_fields") is None and self._tier_flags_unchanged():
            kwargs["update_fields"] = [
                field.attname
                for field in self._meta.concrete_fields
                if not field.primary_key
                and field.attname in self.__dict__
                and field.attname not in self.TIER_FLAG_FIELDS
            ]
        try:
            super(Profile, self).save(*args, **kwargs)
        except DatabaseError as e:
            print(f" ---> Profile not saved: {e}")
        else:
            self._remember_tier_flags(kwargs.get("update_fields"))

    def archive_deleted_user(self):
        """Archive user data before deletion for analytics and tracking."""
        from apps.analyzer.models import (
            MClassifierAuthor,
            MClassifierFeed,
            MClassifierTag,
            MClassifierText,
            MClassifierTitle,
            MClassifierUrl,
        )
        from apps.social.models import MSharedStory, MSocialProfile

        # Get payment history
        payments = PaymentHistory.objects.filter(user=self.user).exclude(sandbox=True)
        payment_history = []
        total_payments = 0
        for payment in payments:
            if not payment.refunded:
                total_payments += payment.payment_amount
            payment_history.append(
                {
                    "date": payment.payment_date.isoformat() if payment.payment_date else None,
                    "amount": payment.payment_amount,
                    "provider": payment.payment_provider,
                    "refunded": payment.refunded,
                }
            )

        # Get feed stats
        feeds_count = UserSubscription.objects.filter(user=self.user).count()
        feed_opens = (
            UserSubscription.objects.filter(user=self.user).aggregate(sum=Sum("feed_opens"))["sum"] or 0
        )

        # Get story stats
        read_story_count = RUserStory.read_story_count(self.user.pk)
        starred_stories_count = MStarredStory.objects.filter(user_id=self.user.pk).count()
        shared_stories_count = MSharedStory.objects.filter(user_id=self.user.pk).count()

        # Get social stats
        following_count = 0
        follower_count = 0
        try:
            social_profile = MSocialProfile.objects.get(user_id=self.user.pk)
            following_count = social_profile.following_count
            follower_count = social_profile.follower_count
        except MSocialProfile.DoesNotExist:
            pass

        # Get training stats
        training = {
            "title_ps": MClassifierTitle.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "title_ng": MClassifierTitle.objects.filter(user_id=self.user.pk, score__lt=0).count(),
            "tag_ps": MClassifierTag.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "tag_ng": MClassifierTag.objects.filter(user_id=self.user.pk, score__lt=0).count(),
            "text_ps": MClassifierText.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "text_ng": MClassifierText.objects.filter(user_id=self.user.pk, score__lt=0).count(),
            "author_ps": MClassifierAuthor.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "author_ng": MClassifierAuthor.objects.filter(user_id=self.user.pk, score__lt=0).count(),
            "feed_ps": MClassifierFeed.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "feed_ng": MClassifierFeed.objects.filter(user_id=self.user.pk, score__lt=0).count(),
            "url_ps": MClassifierUrl.objects.filter(user_id=self.user.pk, score__gt=0).count(),
            "url_ng": MClassifierUrl.objects.filter(user_id=self.user.pk, score__lt=0).count(),
        }

        # Collect all PayPal and Stripe IDs before deletion
        self.retrieve_paypal_ids()
        paypal_ids = list(self.user.paypal_ids.values_list("paypal_sub_id", flat=True))
        stripe_ids = list(self.user.stripe_ids.values_list("stripe_id", flat=True))

        # Create the archived record
        deleted_user = MDeletedUser(
            user_id=self.user.pk,
            username=self.user.username,
            email=self.user.email,
            date_joined=self.user.date_joined,
            last_seen_on=self.last_seen_on,
            last_seen_ip=self.last_seen_ip,
            timezone=str(self.timezone) if self.timezone else None,
            is_premium=self.is_premium,
            is_premium_trial=self.is_premium_trial or False,
            is_archive=self.is_archive or False,
            is_pro=self.is_pro or False,
            premium_expire=self.premium_expire,
            premium_renewal=self.premium_renewal or False,
            payment_count=len(payments),
            total_payments=total_payments,
            payment_history=payment_history,
            stripe_id=self.stripe_id,
            stripe_ids=stripe_ids,
            paypal_email=self.latest_paypal_email,
            paypal_ids=paypal_ids,
            feeds_count=feeds_count,
            feed_opens=feed_opens,
            read_story_count=read_story_count,
            starred_stories_count=starred_stories_count,
            shared_stories_count=shared_stories_count,
            following_count=following_count,
            follower_count=follower_count,
            training=training,
        )
        deleted_user.save()

        logging.user(
            self.user,
            "~FBArchived deleted user data: %s feeds, %s payments ($%s), %s stories read"
            % (feeds_count, len(payments), total_payments, read_story_count),
        )

        return deleted_user

    def delete_user(self, confirm=False, fast=False):
        if not confirm:
            print(" ---> You must pass confirm=True to delete this user.")
            return

        # models.py: the owner of a team others are on keeps their account, which holds the team's sites, and a team
        # nobody else is on goes with its owner's account (apps/team/lifecycle.py). Every way of deleting an account
        # comes through here, so this holds for each.
        from apps.team.lifecycle import account_deletion_refusal, end_seat_with_account, end_team_with_owner

        refusal = account_deletion_refusal(self.user) or end_team_with_owner(self.user)
        if refusal:
            logging.user(self.user, "~FRNot deleting user: %s" % refusal["reason"])
            return False

        # Archive user data BEFORE deletion for analytics
        deleted_user = self.archive_deleted_user()

        logging.user(self.user, "Deleting user: %s / %s" % (self.user.email, self.user.profile.last_seen_ip))
        cancellation_succeeded = False
        try:
            if not fast:
                # A deleted account has nothing left to classify, so usage billing stops too.
                self.cancel_premium(force=True, include_usage_billing=True)
                cancellation_succeeded = True
        except Exception as e:
            logging.user(
                self.user,
                "~BR~SK~FWError cancelling premium renewal for: %s (%s)" % (self.user.username, e),
            )

        if deleted_user:
            try:
                deleted_user.cancellation_succeeded = cancellation_succeeded
                deleted_user.save()
            except Exception as e:
                logging.user(self.user, "~FRError updating deleted user archive: %s" % e)

        from apps.social.models import (
            MActivity,
            MInteraction,
            MSharedStory,
            MSocialProfile,
            MSocialSubscription,
        )

        try:
            social_profile = MSocialProfile.objects.get(user_id=self.user.pk)
            logging.user(
                self.user,
                "Unfollowing %s followings and %s followers"
                % (social_profile.following_count, social_profile.follower_count),
            )
            for follow in social_profile.following_user_ids:
                social_profile.unfollow_user(follow)
            for follower in social_profile.follower_user_ids:
                follower_profile = MSocialProfile.objects.get(user_id=follower)
                follower_profile.unfollow_user(self.user.pk)
            social_profile.delete()
        except (MSocialProfile.DoesNotExist, IndexError):
            logging.user(self.user, " ***> No social profile found. S'ok, moving on.")
            pass

        shared_stories = MSharedStory.objects.filter(user_id=self.user.pk)
        logging.user(self.user, "Deleting %s shared stories" % shared_stories.count())
        for story in shared_stories:
            try:
                if not fast:
                    original_story = MStory.objects.get(story_hash=story.story_hash)
                    original_story.sync_redis()
            except MStory.DoesNotExist:
                pass
            story.delete()

        subscriptions = MSocialSubscription.objects.filter(subscription_user_id=self.user.pk)
        logging.user(self.user, "Deleting %s social subscriptions" % subscriptions.count())
        subscriptions.delete()

        interactions = MInteraction.objects.filter(user_id=self.user.pk)
        logging.user(self.user, "Deleting %s interactions for user." % interactions.count())
        interactions.delete()

        interactions = MInteraction.objects.filter(with_user_id=self.user.pk)
        logging.user(self.user, "Deleting %s interactions with user." % interactions.count())
        interactions.delete()

        activities = MActivity.objects.filter(user_id=self.user.pk)
        logging.user(self.user, "Deleting %s activities for user." % activities.count())
        activities.delete()

        activities = MActivity.objects.filter(with_user_id=self.user.pk)
        logging.user(self.user, "Deleting %s activities with user." % activities.count())
        activities.delete()

        starred_stories = MStarredStory.objects.filter(user_id=self.user.pk)
        logging.user(self.user, "Deleting %s starred stories." % starred_stories.count())
        starred_stories.delete()

        from apps.relevance.models import delete_account_relevance

        presses, signals = delete_account_relevance(self.user.pk)
        logging.user(
            self.user, "Deleting %s relevance presses and %s relevance signals." % (presses, signals)
        )

        paypal_ids = PaypalIds.objects.filter(user=self.user)
        logging.user(self.user, "Deleting %s PayPal IDs." % paypal_ids.count())
        paypal_ids.delete()

        stripe_ids = StripeIds.objects.filter(user=self.user)
        logging.user(self.user, "Deleting %s Stripe IDs." % stripe_ids.count())
        stripe_ids.delete()

        from apps.timeless.models import cleanup_timeless_user_data

        cleanup_timeless_user_data(self.user.pk)

        logging.user(self.user, "Deleting user: %s" % self.user)
        user_id = self.user.pk
        # models.py: a teammate's seat is deleted with the account, and the time they held it ends in the same
        # transaction, so the team's billing counts it up to now (apps/team/lifecycle.py end_seat_with_account).
        with transaction.atomic():
            end_seat_with_account(self.user)
            self.user.delete()

        # models.py: the account's listed sessions end with it, and its list goes (apps/profile/session_index.py).
        from apps.profile.session_index import end_sessions

        try:
            end_sessions(user_id)
        except redis.RedisError as error:
            # models.py: the account is already gone, so the request that deleted it still answers when the session
            # server can't be reached, as the sign in and sign out receivers do (apps/profile/session_index.py).
            logging.info(
                " ***> ~FRSessions not ended at account deletion for user %s: %s"
                % (user_id, error.__class__.__name__)
            )

    def start_premium_trial(self):
        """Start a 30-day premium trial for existing free user."""
        from apps.profile.tasks import EmailNewPremiumTrial

        if self.is_premium:
            logging.user(self.user, "~FRCannot start trial - already premium")
            return False
        if self.is_premium_trial is False:
            logging.user(self.user, "~FRCannot start trial - already used trial")
            return False

        now = datetime.datetime.now()
        self.is_premium = True
        self.is_premium_trial = True
        self.premium_expire = now + datetime.timedelta(days=30)
        self.save()

        MPremiumTrial.record(
            user_id=self.user.pk,
            start_date=now,
            end_date=self.premium_expire,
        )
        self.make_user_active()

        subs = UserSubscription.objects.filter(user=self.user)
        for sub in subs:
            if not sub.active:
                sub.active = True
                try:
                    sub.save()
                except (IntegrityError, Feed.DoesNotExist):
                    pass

        try:
            scheduled_feeds = [sub.feed.pk for sub in subs]
        except Feed.DoesNotExist:
            scheduled_feeds = []
        logging.user(
            self.user,
            "~SN~FMTasking the scheduling immediate premium trial setup of ~SB%s~SN feeds..."
            % len(scheduled_feeds),
        )
        SchedulePremiumSetup.apply_async(kwargs=dict(feed_ids=scheduled_feeds))

        UserSubscription.queue_new_feeds(self.user)

        EmailNewPremiumTrial.delay(user_id=self.user.pk)

        logging.user(
            self.user,
            "~BY~SK~FW~SBNEW PREMIUM TRIAL! ~FR%s subscriptions, expires %s~SN!"
            % (subs.count(), self.premium_expire),
        )

        return True

    def activate_premium(self, never_expire=False, record_acquisition=True):
        from apps.profile.tasks import EmailNewPremium

        logging.user(
            self.user,
            "~FMTier change: activate_premium (was: premium=%s, archive=%s, pro=%s, trial=%s)"
            % (self.is_premium, self.is_archive, self.is_pro, self.is_premium_trial),
        )
        if self.record_plan_on_team_grant(TeamProGrant.TIER_PREMIUM):
            return True

        # Capture trial status before the atomic update clears it
        was_trial = self.is_premium_trial is True

        # Atomically convert to paid premium and dedupe concurrent webhooks. Skip
        # only when the user is *already paid premium* (is_premium and not on
        # trial) — trial users have is_premium=True too, so the dedupe must look
        # at the trial flag or trial→paid upgrades silently no-op.
        with transaction.atomic():
            fresh = Profile.objects.select_for_update().get(pk=self.pk)
            if fresh.is_premium and not fresh.is_premium_trial:
                logging.user(self.user, "~FMactivate_premium: already paid premium, skipping")
                return True
            Profile.objects.filter(pk=self.pk).update(is_premium=True, is_premium_trial=False)

        if self.is_archive or self.is_pro:
            logging.user(
                self.user,
                "~FRSkipping activate_premium() - user already at %s tier"
                % ("pro" if self.is_pro else "archive"),
            )
            return True

        # Mirror the atomic update onto the in-memory instance
        if was_trial:
            self.is_premium_trial = False
            logging.user(self.user, "~FMClearing trial status - converting to paid premium")

        EmailNewPremium.delay(user_id=self.user.pk)
        # No staff upgrade email for plain Premium — staff only watch Premium
        # Archive and Premium Pro upgrades (see activate_archive/activate_pro).

        subs = UserSubscription.objects.filter(user=self.user)

        was_premium = self.is_premium
        self.is_premium = True
        self.is_archive = False
        self.is_pro = False
        self.save()
        self.make_user_active()

        # Only auto-enable feeds if a free user is moving to premium, capped at tier limit
        if not was_premium:
            max_feeds = self.max_feed_limit
            activated = 0
            for sub in subs:
                if sub.active:
                    activated += 1
                    continue
                if max_feeds and activated >= max_feeds:
                    break
                sub.active = True
                try:
                    sub.save()
                    activated += 1
                except (IntegrityError, Feed.DoesNotExist):
                    pass

        try:
            scheduled_feeds = [sub.feed.pk for sub in subs]
        except Feed.DoesNotExist:
            scheduled_feeds = []
        logging.user(
            self.user,
            "~SN~FMTasking the scheduling immediate premium setup of ~SB%s~SN feeds..."
            % len(scheduled_feeds),
        )
        SchedulePremiumSetup.apply_async(kwargs=dict(feed_ids=scheduled_feeds))

        UserSubscription.queue_new_feeds(self.user)

        # Trial conversions need an immediate history sync so premium_expire flips
        # off the trial date and premium_renewal goes True. The downstream
        # charge.succeeded webhook will sync free→premium signups for us, but for
        # trial→paid we can't wait — the user paid expecting their account to
        # reflect the new period right away.
        if was_trial:
            self.setup_premium_history()

        if never_expire:
            self.premium_expire = None
            self.save()

        if not was_premium:
            logging.user(
                self.user,
                "~BY~SK~FW~SBNEW PREMIUM ACCOUNT! WOOHOO!!! ~FR%s subscriptions~SN!" % (subs.count()),
            )

        if record_acquisition:
            from apps.static.acquisition import MUserAcquisition

            MUserAcquisition.record_conversion(self.user.pk, tier="premium")

        return True

    def record_plan_on_team_grant(self, tier, downgrade_extra=False):
        """A teammate's flags show team Pro (apps/team/grants.py), so a plan they buy or are given on their own is
        recorded on their grant for when the seat ends, with no emails or flag changes, and its paid through date
        is synced from their payments as the activate_* methods do. Returns False when they hold no grant,
        including one whose seat ended while this ran."""
        team_grant = team_pro_grant(self.user_id)
        if not team_grant:
            return False
        if team_grant.record_own_plan(tier, downgrade_extra=downgrade_extra):
            self.setup_premium_history()
        return self.still_holds_team_grant()

    def still_holds_team_grant(self):
        """Asked once a plan of this account's own has been recorded on its team grant. A seat that ended in the
        meantime (apps/team/grants.py release_team_pro) may have missed it and has rewritten the tier flags, so
        they are reloaded for the caller to apply the plan to, as for anyone else."""
        if team_pro_grant(self.user_id):
            return True
        self.refresh_from_db(fields=list(self.TIER_FLAG_FIELDS))
        return False

    def extend_premium_by_days(self, days, tier=None):
        now = datetime.datetime.now()

        # Ensure user is at the required tier. A teammate's flags already show team Pro, so the credit's tier is
        # recorded on their grant (apps/team/grants.py) and applies once the seat ends.
        team_grant = team_pro_grant(self.user_id)
        if team_grant:
            team_grant.record_own_plan(tier or TeamProGrant.TIER_PREMIUM)
            team_grant.record_own_credit(days)
        if not team_grant or not self.still_holds_team_grant():
            if tier == "pro" and not self.is_pro:
                self.activate_pro()
            elif tier == "archive" and not self.is_archive:
                self.activate_archive()
            elif tier == "archive_extra" and not self.is_archive_extra:
                self.activate_archive_extra()
            elif not self.is_premium:
                self.activate_premium()

        # Extend premium_expire
        if self.premium_expire and self.premium_expire > now:
            self.premium_expire = self.premium_expire + datetime.timedelta(days=days)
        else:
            self.premium_expire = now + datetime.timedelta(days=days)
        self.save()

        # Push subscription billing date forward (Stripe and/or PayPal)
        self.delay_subscription_renewal(days)

        PaymentHistory.objects.create(
            user=self.user,
            payment_date=now,
            payment_amount=0,
            payment_provider="referral credit",
        )

        logging.user(
            self.user,
            "~FG~BBExtended premium by %s days (tier: %s, new expire: %s)~FW"
            % (days, tier or "premium", self.premium_expire),
        )

    def delay_subscription_renewal(self, days):
        """Push the next billing date forward for Stripe or PayPal subscriptions."""
        if self.stripe_id:
            self._delay_stripe_renewal(days)
        if self.paypal_sub_id:
            self._delay_paypal_renewal(days)

    def _delay_stripe_renewal(self, days):
        stripe.api_key = settings.STRIPE_SECRET
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return

        try:
            subscriptions = stripe.Subscription.list(customer=stripe_customer.id).data
            active_sub = None
            for sub in subscriptions:
                if sub.plan.active and sub.status in ("active", "trialing"):
                    active_sub = sub
                    break
            if not active_sub:
                return

            current_period_end = active_sub.current_period_end
            new_trial_end = current_period_end + (days * 86400)  # seconds

            stripe.Subscription.modify(
                active_sub.id,
                trial_end=new_trial_end,
                proration_behavior="none",
            )
            logging.user(
                self.user,
                "~FG~BBDelayed Stripe renewal by %s days (sub: %s)~FW" % (days, active_sub.id),
            )
        except Exception as e:
            logging.user(
                self.user,
                "~FR~BBFailed to delay Stripe renewal: %s~FW" % e,
            )

    def _delay_paypal_renewal(self, days):
        paypal_api = self.paypal_api()
        if not paypal_api:
            return

        try:
            # Suspend and reactivate to reset billing cycle
            paypal_api.post(
                f"/v1/billing/subscriptions/{self.paypal_sub_id}/suspend",
                {"reason": "Referral credit: %s days added" % days},
            )
            paypal_api.post(
                f"/v1/billing/subscriptions/{self.paypal_sub_id}/activate",
                {"reason": "Referral credit applied"},
            )
            logging.user(
                self.user,
                "~FG~BBReset PayPal billing cycle for %s days credit (sub: %s)~FW"
                % (days, self.paypal_sub_id),
            )
        except Exception as e:
            logging.user(
                self.user,
                "~FR~BBFailed to delay PayPal renewal: %s~FW" % e,
            )

    def activate_archive_extra(self, never_expire=False):
        return self.activate_archive(never_expire=never_expire, extra=True)

    def activate_archive(self, never_expire=False, extra=False, downgrade_extra=False):
        """Premium Archive, or with extra=True Premium Archive Extra (10 hours of Listen a month instead of 1).

        The two share everything else, so switching between them on an account that is already Archive only
        flips is_archive_extra and skips the archive setup below. A plain Archive call means "at least Archive"
        and leaves Archive Extra in place; callers pass downgrade_extra=True only once the provider confirms the
        subscription is on plain Archive now, since gifts, replayed notifications and late webhooks call it too.
        """
        tier = "archive_extra" if extra else "archive"
        logging.user(
            self.user,
            "~FMTier change: activate_%s (was: premium=%s, archive=%s, extra=%s, pro=%s, trial=%s)"
            % (
                tier,
                self.is_premium,
                self.is_archive,
                self.is_archive_extra,
                self.is_pro,
                self.is_premium_trial,
            ),
        )
        if self.record_plan_on_team_grant(tier, downgrade_extra=downgrade_extra):
            return True

        was_trial = self.is_premium_trial

        # Clear trial status when converting to paid archive
        if self.is_premium_trial:
            self.is_premium_trial = False
            logging.user(self.user, "~FMClearing trial status - converting to paid archive")

        # Atomically check archive to prevent duplicate processing from concurrent webhooks
        with transaction.atomic():
            fresh = Profile.objects.select_for_update().get(pk=self.pk)
            keeps_extra = fresh.is_archive_extra and not extra and not downgrade_extra
            if fresh.is_pro or (fresh.is_archive and (bool(fresh.is_archive_extra) == extra or keeps_extra)):
                logging.user(self.user, "~FMactivate_%s: already %s or higher, skipping" % (tier, tier))
                return True
            if fresh.is_archive:
                Profile.objects.filter(pk=self.pk).update(is_archive_extra=extra)
                switched = True
            else:
                switched = False
                was_premium = fresh.is_premium
                was_archive = fresh.is_archive
                was_pro = fresh.is_pro
                Profile.objects.filter(pk=self.pk).update(
                    is_premium=True, is_archive=True, is_archive_extra=extra, is_premium_trial=False
                )

        self.is_archive_extra = extra
        if switched:
            # Archive <-> Archive Extra: the archive itself is already set up, only the Listen allowance changes.
            if extra:
                from apps.profile.tasks import EmailStaffPremiumUpgrade

                EmailStaffPremiumUpgrade.delay(user_id=self.user.pk, tier=tier, previous_tier="archive")
            logging.user(self.user, "~FMSwitched to %s" % tier)
            return True

        UserSubscription.schedule_fetch_archive_feeds_for_user(self.user.pk)

        subs = UserSubscription.objects.filter(user=self.user)

        if not was_archive:
            from apps.profile.tasks import EmailStaffPremiumUpgrade

            staff_previous_tier = "trial" if was_trial else ("premium" if was_premium else "free")
            EmailStaffPremiumUpgrade.delay(user_id=self.user.pk, tier=tier, previous_tier=staff_previous_tier)
        self.is_premium = True
        self.is_archive = True
        self.is_premium_trial = False
        self.save()
        self.make_user_active()

        # Only auto-enable feeds if a free user is moving to premium, capped at tier limit
        if not was_premium:
            max_feeds = self.max_feed_limit
            activated = 0
            for sub in subs:
                if sub.active:
                    activated += 1
                    continue
                if max_feeds and activated >= max_feeds:
                    break
                sub.active = True
                try:
                    sub.save()
                    activated += 1
                except (IntegrityError, Feed.DoesNotExist):
                    pass

        # When upgrading to archive, reset MUserSearch discovery indexes
        if not was_archive:
            from apps.search.models import MUserSearch

            MUserSearch.objects.filter(user_id=self.user.pk).update(
                discover_indexed=False, discover_indexing=False
            )

        # Count subscribers to turn on archive_subscribers counts, then show that count to users
        # on the paypal_archive_return page.
        try:
            scheduled_feeds = [sub.feed.pk for sub in subs]
        except Feed.DoesNotExist:
            scheduled_feeds = []
        logging.user(
            self.user,
            "~SN~FMTasking the scheduling immediate premium setup of ~SB%s~SN feeds..."
            % len(scheduled_feeds),
        )
        SchedulePremiumSetup.apply_async(kwargs=dict(feed_ids=scheduled_feeds, allow_skip_resync=True))

        UserSubscription.queue_new_feeds(self.user)

        self.setup_premium_history()

        if never_expire:
            self.premium_expire = None
            self.save()

        if not was_archive:
            logging.user(
                self.user,
                "~BY~SK~FW~SBNEW PREMIUM ~BBARCHIVE~BY ACCOUNT! WOOHOO!!! ~FR%s subscriptions~SN!"
                % (subs.count()),
            )

        from apps.static.acquisition import MUserAcquisition

        MUserAcquisition.record_conversion(self.user.pk, tier=tier)

        return True

    def activate_pro(self, never_expire=False):
        from apps.profile.tasks import EmailNewPremiumPro

        logging.user(
            self.user,
            "~FMTier change: activate_pro (was: premium=%s, archive=%s, pro=%s, trial=%s)"
            % (self.is_premium, self.is_archive, self.is_pro, self.is_premium_trial),
        )
        if self.record_plan_on_team_grant(TeamProGrant.TIER_PRO):
            return True

        was_trial = self.is_premium_trial

        # Clear trial status when converting to paid pro
        if self.is_premium_trial:
            self.is_premium_trial = False
            logging.user(self.user, "~FMClearing trial status - converting to paid pro")

        # Atomically check pro to prevent duplicate processing from concurrent webhooks
        with transaction.atomic():
            fresh = Profile.objects.select_for_update().get(pk=self.pk)
            if fresh.is_pro:
                logging.user(self.user, "~FMactivate_pro: already pro, skipping")
                return True
            was_premium = fresh.is_premium
            was_archive = fresh.is_archive
            Profile.objects.filter(pk=self.pk).update(
                is_premium=True, is_archive=True, is_archive_extra=False, is_pro=True, is_premium_trial=False
            )

        subs = UserSubscription.objects.filter(user=self.user)
        was_pro = self.is_pro

        if not was_pro:
            EmailNewPremiumPro.delay(user_id=self.user.pk)
            from apps.profile.tasks import EmailStaffPremiumUpgrade

            staff_previous_tier = (
                "trial"
                if was_trial
                else ("archive" if was_archive else ("premium" if was_premium else "free"))
            )
            EmailStaffPremiumUpgrade.delay(
                user_id=self.user.pk, tier="pro", previous_tier=staff_previous_tier
            )
        self.is_premium = True
        self.is_archive = True
        self.is_archive_extra = False
        self.is_pro = True
        self.is_premium_trial = False
        self.save()
        self.make_user_active()

        # Only auto-enable feeds if a free user is moving to premium, capped at tier limit
        if not was_premium:
            max_feeds = self.max_feed_limit
            activated = 0
            for sub in subs:
                if sub.active:
                    activated += 1
                    continue
                if max_feeds and activated >= max_feeds:
                    break
                sub.active = True
                try:
                    sub.save()
                    activated += 1
                except (IntegrityError, Feed.DoesNotExist):
                    pass

        try:
            scheduled_feeds = [sub.feed.pk for sub in subs]
        except Feed.DoesNotExist:
            scheduled_feeds = []
        logging.user(
            self.user,
            "~SN~FMTasking the scheduling immediate premium setup of ~SB%s~SN feeds..."
            % len(scheduled_feeds),
        )
        SchedulePremiumSetup.apply_async(kwargs=dict(feed_ids=scheduled_feeds))

        UserSubscription.queue_new_feeds(self.user)

        self.setup_premium_history()

        if never_expire:
            self.premium_expire = None
            self.save()

        if not was_pro:
            logging.user(
                self.user,
                "~BY~SK~FW~SBNEW PREMIUM ~BGPRO~BY ACCOUNT! WOOHOO!!! ~FR%s subscriptions~SN!"
                % (subs.count()),
            )

        from apps.static.acquisition import MUserAcquisition

        MUserAcquisition.record_conversion(self.user.pk, tier="pro")

        return True

    def downgrade_to(self, plan, from_plan):
        """Lower the account from one paid plan to a lower one once Stripe or PayPal has moved its subscription
        there.

        The activate_* methods only ever raise the tier, since gifts, referrals, replayed notifications and
        late webhooks call them too. Callers first confirm with the provider that the subscription carrying
        from_plan now sells this lower plan (switch_stripe_subscription, and paypal_webhooks in
        apps/profile/views.py). An account that has left from_plan since then, such as one upgraded by another
        request, is left alone.
        """
        if not Profile.is_lower_plan(plan, from_plan):
            return False

        # models.py: a teammate's flags show team Pro (apps/team/grants.py), so the lower plan becomes the one they
        # go back to when the seat ends, as the activate_* methods record a higher one.
        team_grant = team_pro_grant(self.user_id)
        if team_grant:
            lowered = TeamProGrant.objects.filter(pk=team_grant.pk, own_tier=from_plan).update(
                own_tier=plan, own_lifetime=False
            )
            if self.still_holds_team_grant():
                if lowered:
                    logging.user(self.user, "~FMTeam Pro: own plan is now %s (was: %s)" % (plan, from_plan))
                return bool(lowered)

        flags = {
            "is_premium": True,
            "is_archive": plan in ("archive", "archive_extra"),
            "is_archive_extra": plan == "archive_extra",
            "is_pro": False,
        }
        # Only the tier flags, under the row lock: a whole-row save from this copy of the profile could write
        # back fields another webhook just changed, and a repeated notification must lower the account once.
        with transaction.atomic():
            fresh = Profile.objects.select_for_update().get(pk=self.pk)
            if fresh.paid_plan != from_plan:
                logging.user(self.user, "~FMdowngrade_to %s: no longer on %s, skipping" % (plan, from_plan))
                return False
            Profile.objects.filter(pk=self.pk).update(**flags)

        logging.user(self.user, "~FMTier change: downgrade_to %s (was: %s)" % (plan, from_plan))
        for field, value in flags.items():
            setattr(self, field, value)

        # Recount the premium, archive and pro subscribers on each of the user's feeds for the lower plan.
        scheduled_feeds = list(
            UserSubscription.objects.filter(user=self.user).values_list("feed_id", flat=True)
        )
        logging.user(
            self.user,
            "~SN~FMTasking the scheduling immediate premium setup of ~SB%s~SN feeds..."
            % len(scheduled_feeds),
        )
        SchedulePremiumSetup.apply_async(kwargs=dict(feed_ids=scheduled_feeds))

        return True

    def deactivate_premium(self):
        # A teammate keeps team Pro (apps/team/grants.py). The plan that ended was their own.
        team_grant = team_pro_grant(self.user_id)
        if team_grant:
            team_grant.record_own_plan_ended()
            if self.still_holds_team_grant():
                return

        logging.user(
            self.user,
            "~FMTier change: deactivate_premium (was: premium=%s, archive=%s, pro=%s)"
            % (self.is_premium, self.is_archive, self.is_pro),
        )
        self.is_premium = False
        self.is_pro = False
        self.is_archive = False
        self.is_archive_extra = False
        self.save()

        subs = UserSubscription.objects.filter(user=self.user)
        for sub in subs:
            sub.active = False
            try:
                sub.save()
                # Don't bother recalculating feed's subs, as it will do that on next fetch
                # sub.feed.setup_feed_for_premium_subscribers()
            except (IntegrityError, Feed.DoesNotExist):
                pass

        logging.user(
            self.user, "~BY~FW~SBBOO! Deactivating premium account: ~FR%s subscriptions~SN!" % (subs.count())
        )

    def activate_free(self):
        if self.user.is_active:
            return

        if not self.make_user_active():
            return
        self.send_new_user_queue_email()

    def make_user_active(self):
        """Turn the account on, as a payment, a trial, a staff upgrade and activate_free do, unless a team's single
        sign-on closed it, which only a seat on that team opens again (apps/team/sso_accounts.py). An active account is
        answered from what is loaded and pays nothing; an inactive one costs one query. Returns whether it is on.
        """
        if TeamAccountLock.closed_lock(self.user) is not None:
            logging.user(
                self.user, "~FC~SBAccount stays closed: only a seat on the team that closed it opens it"
            )
            return False
        self.user.is_active = True
        self.user.save()
        return True

    def paypal_change_billing_details_url(self):
        return "https://paypal.com"

    def switch_stripe_subscription(self, plan, proration_behavior="always_invoice"):
        # proration_behavior defaults to "always_invoice" for the user-facing upgrade flow
        # (the user actively changed tier and expects to pay the difference now). The
        # grandfathered pricing migration passes "none" so the new price simply applies at
        # the existing next renewal with no immediate charge (apps/profile/models.py).
        if plan in dict(Team.PLAN_CHOICES):
            # models.py: a team plan is a subscription of its own, sold through Stripe Checkout and switched between
            # the two team plans on that subscription (apps/team/stripe_billing.py switch_team_plan), never one this
            # account already has moved onto it.
            return
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return

        stripe_subscriptions = stripe.Subscription.list(customer=stripe_customer.id).data
        existing_subscription = None
        existing_plan = None
        for subscription in stripe_subscriptions:
            # Skip the AI classifier usage billing sub. Its monthly metered items can't take a
            # yearly tier price, and with no tier sub left the view falls back to a new checkout
            # (apps/profile/views.py).
            if Profile.is_usage_billing_subscription(subscription):
                continue
            plan_obj = subscription.plan
            if not plan_obj:
                # Newer subscriptions may not have a top-level plan; fall back to the
                # first item's plan, mirroring setup_premium_history (apps/profile/models.py).
                items = subscription.get("items")
                if items and items.data:
                    plan_obj = items.data[0].plan
            if plan_obj and plan_obj.active:
                existing_subscription = subscription
                existing_plan = plan_obj
                break
        if not existing_subscription:
            return

        # models.py: a switch from a team plan to a plan of the owner's own waits for the end of the month already
        # paid for (apps/team/stripe_billing.py). Anything else switches at once below.
        from apps.team.stripe_billing import switch_team_subscription

        if switch_team_subscription(self, existing_subscription, plan):
            self.setup_premium_history()
            return True

        target_price = Profile.plan_to_stripe_price(plan)
        # Idempotent: if already on the target price, do nothing (safe to re-run).
        if existing_plan and existing_plan.id == target_price:
            logging.user(
                self.user, f"~FBStripe subscription already on ~SB{target_price}~SN, skipping switch"
            )
            return True

        try:
            stripe.Subscription.modify(
                existing_subscription.id,
                cancel_at_period_end=False,
                proration_behavior=proration_behavior,
                items=[
                    {
                        "id": existing_subscription["items"]["data"][0].id,
                        "price": target_price,
                    }
                ],
            )
        except stripe.error.CardError as e:
            logging.user(self.user, f"~FRStripe switch subscription failed: ~SB{e}")
            return

        # A switch to a lower plan lowers the account now, but only when this subscription carried the
        # account's plan. A legacy price maps to no plan, so the pricing migration never lowers anyone, and a
        # plan held by something else (a gift, a store subscription) stays. The history sync below sees the
        # new price, which the activate_* methods treat as already reached.
        previous_plan = Profile.stripe_price_to_plan(existing_plan.id)
        if previous_plan == self.paid_plan and Profile.is_lower_plan(plan, previous_plan):
            self.downgrade_to(plan, from_plan=previous_plan)

        self.setup_premium_history()

        return True

    def cancel_and_prorate_existing_paypal_subscriptions(self, data):
        paypal_api = self.paypal_api()
        if not paypal_api:
            return

        canceled_paypal_sub_id = self.cancel_premium_paypal(cancel_older_subscriptions_only=True)
        if not canceled_paypal_sub_id:
            logging.user(self.user, f"~FRCould not cancel and prorate older paypal premium: {data}")
            return

        if isinstance(canceled_paypal_sub_id, str):
            self.refund_unused_paypal_payment(canceled_paypal_sub_id)

    def switch_paypal_subscription_approval_url(self, plan):
        paypal_api = self.paypal_api()
        if not paypal_api:
            return
        # Each return address waits for its own plan, and the Archive one tells Archive from Archive Extra
        # by the plan in its query string (paypal_archive_return in apps/profile/views.py).
        paypal_return = reverse("paypal-return")
        if plan in ("archive", "archive_extra"):
            paypal_return = "%s?plan=%s" % (reverse("paypal-archive-return"), plan)
        elif plan == "pro":
            paypal_return = reverse("paypal-pro-return")

        try:
            application_context = {
                "shipping_preference": "NO_SHIPPING",
                "user_action": "SUBSCRIBE_NOW",
            }
            if settings.DEBUG:
                application_context["return_url"] = f"https://a6d3-161-77-224-226.ngrok.io{paypal_return}"
            else:
                application_context[
                    "return_url"
                ] = f"https://{Site.objects.get_current().domain}{paypal_return}"
            paypal_subscription = paypal_api.post(
                f"/v1/billing/subscriptions",
                {
                    "plan_id": Profile.plan_to_paypal_plan_id(plan),
                    "custom_id": self.user.pk,
                    "application_context": application_context,
                },
            )
        except paypalrestsdk.ResourceNotFound as e:
            logging.user(
                self.user, f"~FRCouldn't create paypal subscription: {self.paypal_sub_id} {plan}: {e}"
            )
            paypal_subscription = None

        if not paypal_subscription:
            return
        logging.user(self.user, paypal_subscription)

        for link in paypal_subscription.get("links", []):
            if link["rel"] == "approve":
                return link["href"]

        logging.user(self.user, f"~FRFailed to switch paypal subscription: ~FC{paypal_subscription}")

    # The states in which PayPal still bills a subscription or is about to.
    PAYPAL_LIVE_STATUSES = ("ACTIVE", "APPROVED", "APPROVAL_PENDING")

    def paypal_subscription(self, paypal_sub_id):
        """PayPal's own record of a subscription, or None when PayPal can't be asked or has no answer."""
        paypal_api = self.paypal_api()
        if not paypal_api or not paypal_sub_id:
            return None
        try:
            return paypal_api.get(f"/v1/billing/subscriptions/{paypal_sub_id}?fields=plan")
        except paypalrestsdk.exceptions.ConnectionError as e:
            logging.user(self.user, f"~FRCouldn't read paypal sub {paypal_sub_id}: {e}")
            return None

    def lower_plan_from_paypal_activation(self, resource):
        """The switch to a lower plan that a freshly activated PayPal subscription makes, or None.

        A switch to a lower plan through PayPal is a new subscription (from
        switch_paypal_subscription_approval_url) that replaces the primary one. It counts only when PayPal's
        own records say the new subscription is live, belongs to this account and sells a plan below the
        account's, and that the primary subscription is live and carried the account's plan. The
        notification only says which subscription to look up. Call this before store_paypal_sub_id makes the
        new subscription the primary, and pass the result to finish_paypal_switch_to_lower_plan after
        cancel_and_prorate_existing_paypal_subscriptions.
        """
        from_plan = self.paid_plan
        replaced_sub_id = self.paypal_sub_id
        new_sub_id = resource.get("id")
        if self.active_provider != "paypal" or not replaced_sub_id or replaced_sub_id == new_sub_id:
            return None
        # Most activations are upgrades and new subscriptions, which need no lookups.
        if not Profile.is_lower_plan(Profile.paypal_plan_id_to_plan(resource.get("plan_id")), from_plan):
            return None

        new_subscription = self.paypal_subscription(new_sub_id)
        if not new_subscription or new_subscription.get("status") not in self.PAYPAL_LIVE_STATUSES:
            return None
        if str(new_subscription.get("custom_id")) != str(self.user.pk):
            return None
        plan = Profile.paypal_plan_id_to_plan(new_subscription.get("plan_id"))
        if not Profile.is_lower_plan(plan, from_plan):
            return None

        replaced_subscription = self.paypal_subscription(replaced_sub_id)
        if not replaced_subscription or replaced_subscription.get("status") not in self.PAYPAL_LIVE_STATUSES:
            return None
        if Profile.paypal_plan_id_to_plan(replaced_subscription.get("plan_id")) != from_plan:
            return None

        return {"plan": plan, "from_plan": from_plan, "replaced_sub_id": replaced_sub_id}

    def finish_paypal_switch_to_lower_plan(self, switch):
        """Lower the account once PayPal says the subscription it replaced has stopped. While that
        subscription is live the account keeps the plan it is still paying for."""
        replaced_subscription = self.paypal_subscription(switch["replaced_sub_id"])
        if not replaced_subscription or replaced_subscription.get("status") in self.PAYPAL_LIVE_STATUSES:
            logging.user(
                self.user,
                "~FRPaypal sub %s hasn't stopped, keeping %s"
                % (switch["replaced_sub_id"], switch["from_plan"]),
            )
            return False
        return self.downgrade_to(switch["plan"], from_plan=switch["from_plan"])

    def paypal_price_change_approval_url(self, plan):
        """Return a one-click PayPal approval URL to move the user's EXISTING subscription to
        the given plan's price (e.g. the $36 premium plan). PayPal requires the subscriber to
        approve any price increase, so we use the revise endpoint, which keeps the same
        subscription id (so existing dedup/webhook plumbing stays coherent). Returns None on
        failure (apps/profile/models.py).

        This only works for subscriptions created through the REST Subscriptions API, which carry a
        plan_id. Subscribers who signed up before that (Website Payments Standard subscribe buttons,
        ids like I-CTEJRJP477HW created in 2014) have no plan for revise to move them toward, and
        every route to repricing them is closed: GET on the subscription succeeds and reports ACTIVE,
        but POST .../revise answers 404 INVALID_RESOURCE_ID on that same id, and the Classic API
        refuses them outright with error 11592, "Subscription Profiles not supported by Recurring
        Payment APIs." They can only be cancelled and won back on a fresh subscription, which is what
        run_premium_pricing_migration does. Anything created today is plan-based and revisable, so a
        future price change can offer these subscribers an approval link instead."""
        self.retrieve_paypal_ids()
        if not self.paypal_sub_id:
            logging.user(self.user, "~FRNo PayPal subscription to revise for price change")
            return None
        paypal_api = self.paypal_api()
        if not paypal_api:
            return None

        paypal_return = reverse("paypal-return")
        application_context = {
            "shipping_preference": "NO_SHIPPING",
            "user_action": "SUBSCRIBE_NOW",
        }
        if settings.DEBUG:
            application_context["return_url"] = f"https://a6d3-161-77-224-226.ngrok.io{paypal_return}"
        else:
            application_context["return_url"] = f"https://{Site.objects.get_current().domain}{paypal_return}"

        try:
            revision = paypal_api.post(
                f"/v1/billing/subscriptions/{self.paypal_sub_id}/revise",
                {
                    "plan_id": Profile.plan_to_paypal_plan_id(plan),
                    "application_context": application_context,
                },
            )
        except paypalrestsdk.exceptions.ConnectionError as e:
            # Covers 404 (not found), 422 (subscription not active / not revisable), 5xx, etc.
            # A non-revisable sub just means we can't offer this user the approval link; skip them.
            logging.user(self.user, f"~FRPayPal revise failed: {self.paypal_sub_id} {plan}: {e}")
            return None

        if not revision:
            return None
        for link in revision.get("links", []):
            if link["rel"] == "approve":
                return link["href"]

        logging.user(self.user, f"~FRNo approve link in PayPal revise response: {revision}")
        return None

    def paypal_subscription_detail(self):
        """Return the live PayPal subscription dict for the primary sub (status, plan_id, and
        billing_info.next_billing_time), or None. Used by the pricing migration to tell whether a
        price-change revise was approved and when the next charge is due (apps/profile/models.py)."""
        if not self.paypal_sub_id:
            return None
        paypal_api = self.paypal_api()
        if not paypal_api:
            return None
        try:
            return paypal_api.get(f"/v1/billing/subscriptions/{self.paypal_sub_id}")
        except paypalrestsdk.exceptions.ConnectionError as e:
            logging.user(self.user, f"~FRCouldn't fetch paypal subscription {self.paypal_sub_id}: {e}")
            return None

    def store_paypal_sub_id(self, paypal_sub_id, skip_save_primary=False):
        if not paypal_sub_id:
            logging.user(self.user, "~FBPaypal sub id not found, ignoring")
            return

        if not skip_save_primary or not self.paypal_sub_id:
            self.paypal_sub_id = paypal_sub_id
            self.save()

        seen_paypal_ids = set(p.paypal_sub_id for p in self.user.paypal_ids.all())
        if paypal_sub_id in seen_paypal_ids:
            logging.user(self.user, f"~FBPaypal sub seen before, ignoring: {paypal_sub_id}")
            return

        self.user.paypal_ids.create(paypal_sub_id=paypal_sub_id)
        logging.user(self.user, f"~FBPaypal sub ~SBadded~SN: ~SB{paypal_sub_id}")

    def store_google_play_ids(self, purchase_token, product_id=None, order_id=None):
        if not purchase_token:
            logging.user(self.user, "~FBGoogle Play purchase token not found, ignoring")
            return

        existing = self.user.google_play_ids.filter(purchase_token=purchase_token).first()
        if existing:
            updated = False
            if order_id and existing.order_id != order_id:
                existing.order_id = order_id
                updated = True
            if product_id and existing.product_id != product_id:
                existing.product_id = product_id
                updated = True
            if updated:
                existing.save()
            return

        self.user.google_play_ids.create(
            purchase_token=purchase_token,
            product_id=product_id,
            order_id=order_id,
        )
        logging.user(self.user, f"~FBGoogle Play purchase token ~SBadded~SN: product={product_id}")

    @classmethod
    def billing_period_days(cls, payment_dates):
        """How many days of premium a single payment buys, inferred from how far apart the
        user's own recent payments fall. Cadence carries this rather than the amount because a
        prorated tier switch bills an odd figure (Premium Pro's $29/month invoiced at $8.39 once
        an unused annual credit is applied), so no amount-to-plan table gets every payment right.
        The median gap absorbs the one odd interval left by a mid-cycle switch, so a subscriber
        who moved from annual to monthly still reads as monthly (apps/profile/models.py)."""
        if len(payment_dates) < 2:
            return cls.ANNUAL_PERIOD_DAYS

        ordered = sorted(payment_dates)
        gaps = sorted(
            (later - earlier).days
            for earlier, later in zip(ordered, ordered[1:])
            if (later - earlier).days > 0
        )
        if not gaps:
            return cls.ANNUAL_PERIOD_DAYS

        median_gap = gaps[len(gaps) // 2]
        return (
            cls.MONTHLY_PERIOD_DAYS if median_gap < cls.MONTHLY_GAP_CEILING_DAYS else cls.ANNUAL_PERIOD_DAYS
        )

    @classmethod
    def premium_expire_from_payments(cls, payments):
        """The premium_expire implied by the payments in the trailing year, as
        (expiration, free_lifetime_premium, recent_payment_count). Returns a null expiration
        when nothing recent was paid.

        Each payment buys one billing period, not a flat year: NewsBlur sells annual Premium
        and Premium Archive alongside a monthly $29 Premium Pro, and charging a monthly
        subscriber a year of access per charge is what pushed expirations out to 2033.

        Two readings are taken and the longer wins, because the failure that actually hurts is
        cutting off someone who has paid. Cadence covers the steady case, but it lags for a year
        after a subscriber moves monthly-to-annual: the old monthly gaps still dominate the
        median, so cadence alone would expire them weeks after they bought a full year. A charge
        at one of the annual price points is unambiguous on its own, so it independently holds
        the account open for a year from the day it landed (apps/profile/models.py)."""
        last_year = datetime.datetime.now() - datetime.timedelta(days=364)
        recent_payment_dates = []
        latest_annual_payment_date = None
        free_lifetime_premium = False
        verified_apple_expiration = None
        verified_apple_count = 0
        monthly_price_expiration = None
        monthly_price_count = 0
        pro_monthly_dates = []
        payments = list(payments)
        verified_apple_periods = {}
        for payment in payments:
            if payment.apple_original_transaction_id and payment.apple_expires_date and not payment.refunded:
                key = (payment.payment_provider, payment.apple_original_transaction_id)
                verified_apple_periods[key] = max(
                    verified_apple_periods.get(key, payment.apple_expires_date), payment.apple_expires_date
                )

        for payment in payments:
            # Don't use free gift premiums in calculation for expiration
            if payment.payment_amount == 0:
                free_lifetime_premium = True
                continue
            # Skip refund records (negative amounts) and refunded payments so
            # a charge that was later refunded doesn't continue to extend the
            # user's premium expiration.
            if payment.payment_amount < 0 or payment.refunded:
                continue
            # Signed Apple periods from apps/profile/apple_subscriptions.py are
            # exact; do not turn monthly renewals into inferred extra days.
            if payment.apple_expires_date:
                if payment.apple_expires_date > datetime.datetime.now():
                    verified_apple_expiration = max(
                        verified_apple_expiration or payment.apple_expires_date,
                        payment.apple_expires_date,
                    )
                    verified_apple_count += 1
                continue
            # Older original-ID receipts in apps/profile/models.py belong to the
            # same signed subscription period, not another inferred entitlement.
            covered_until = verified_apple_periods.get((payment.payment_provider, payment.payment_identifier))
            if covered_until and payment.payment_date < covered_until:
                continue
            # Only update expiration if payment in the last year
            if payment.payment_date > last_year:
                # models.py: a payment recorded as a team plan's counts as one whatever its amount, since a switch
                # with proration charges part of a price (switch_stripe_subscription) and a renewal carries the month
                # before's teammates. So does a Stripe payment recorded by its charge (apps/team/payments.py), which
                # was recorded with the plan and period its invoice names: a team's charge, or a plan of the account's
                # own that ended early with its unused part turned to credit. It pays for the period recorded with
                # it, or else a month, and one for a period that ended before it was paid, a month's teammates
                # charged once the month was over, pays for nothing.
                team_plan = payment.plan in dict(Team.PLAN_CHOICES)
                by_charge = bool(
                    payment.payment_provider == "stripe" and payment.payment_identifier and payment.period_end
                )
                if team_plan or by_charge or payment.payment_amount in cls.MONTHLY_PRICES:
                    paid_until = payment.payment_date + datetime.timedelta(days=cls.MONTHLY_PERIOD_DAYS)
                    if (team_plan or by_charge) and payment.period_end:
                        paid_until = payment.period_end
                        if paid_until <= payment.payment_date:
                            continue
                    monthly_price_expiration = max(monthly_price_expiration or paid_until, paid_until)
                    monthly_price_count += 1
                    if not team_plan and not by_charge:
                        pro_monthly_dates.append(payment.payment_date)
                    continue
                recent_payment_dates.append(payment.payment_date)
                if payment.payment_amount in cls.ANNUAL_PRICES and (
                    not latest_annual_payment_date or payment.payment_date > latest_annual_payment_date
                ):
                    latest_annual_payment_date = payment.payment_date

        if not recent_payment_dates:
            expirations = [date for date in (verified_apple_expiration, monthly_price_expiration) if date]
            return (
                max(expirations, default=None),
                free_lifetime_premium,
                verified_apple_count + monthly_price_count,
            )

        period_days = cls.billing_period_days(recent_payment_dates + pro_monthly_dates)
        expiration = min(recent_payment_dates) + datetime.timedelta(
            days=period_days * len(recent_payment_dates)
        )
        if latest_annual_payment_date:
            expiration = max(
                expiration,
                latest_annual_payment_date + datetime.timedelta(days=cls.ANNUAL_PERIOD_DAYS),
            )
        if verified_apple_expiration:
            expiration = max(expiration, verified_apple_expiration)
        if monthly_price_expiration:
            expiration = max(expiration, monthly_price_expiration)
        return (
            expiration,
            free_lifetime_premium,
            len(recent_payment_dates) + verified_apple_count + monthly_price_count,
        )

    def setup_premium_history(self, alt_email=None, set_premium_expire=True, force_expiration=False):
        # Deduplicate payments: keep only one per provider per identifier, then per day.
        # Refund rows are never deduped — a charge and its same-day refund are distinct
        # events and the refund must remain visible in the user's history.
        for provider in [
            "paypal",
            "stripe",
            "ios-subscription",
            "ios-archive-subscription",
            "ios-archive-extra-subscription",
            "ios-pro-subscription",
            "android-subscription",
        ]:
            deleted_count = 0
            # First pass: dedup by payment_identifier (same receipt re-sent). Store
            # providers reuse identifiers legitimately: old iOS clients send Apple's
            # original_transaction_id for every renewal, so a same-identifier row a
            # billing period after the kept one is the next renewal and must survive.
            # PayPal/Stripe identifiers are unique per charge, so any reuse there is
            # a duplicate regardless of age.
            if provider in ("paypal", "stripe"):
                renewal_window = None
            elif provider == "ios-pro-subscription":
                renewal_window = datetime.timedelta(days=self.MONTHLY_RENEWAL_WINDOW_DAYS)
            else:
                renewal_window = datetime.timedelta(days=self.ANNUAL_RENEWAL_WINDOW_DAYS)
            last_kept_identifier_payments = {}
            for payment in list(
                PaymentHistory.objects.filter(user=self.user, payment_provider=provider)
                .exclude(payment_identifier__isnull=True)
                .exclude(payment_identifier__in=list(self.STORE_PLACEHOLDER_IDENTIFIERS))
                .exclude(refunded=True)
                .order_by("payment_date")
            ):
                last_kept = last_kept_identifier_payments.get(payment.payment_identifier)
                if last_kept and (
                    renewal_window is None or payment.payment_date - last_kept.payment_date < renewal_window
                ):
                    # Prefer signed dates from apps/profile/apple_subscriptions.py
                    # over a legacy client receipt for the same transaction.
                    if payment.apple_expires_date and not last_kept.apple_expires_date:
                        last_kept.delete()
                        last_kept_identifier_payments[payment.payment_identifier] = payment
                    else:
                        payment.delete()
                    deleted_count += 1
                else:
                    last_kept_identifier_payments[payment.payment_identifier] = payment
            # Second pass: dedup by date (race condition duplicates on same day). A Stripe row that
            # names its charge is that charge's alone (apps/team/payments.py), so two charges on one
            # day keep their two rows.
            dated_payments = PaymentHistory.objects.filter(
                user=self.user, payment_provider=provider, plan_before_check__isnull=True
            ).exclude(refunded=True)
            if provider == "stripe":
                dated_payments = dated_payments.filter(payment_identifier__isnull=True)
            seen_dates = set()
            for payment in sorted(
                dated_payments.order_by("payment_date"),
                key=lambda payment: (payment.apple_expires_date is None, payment.payment_date),
            ):
                payment_day = payment.payment_date.date()
                if payment_day in seen_dates and not payment.apple_expires_date:
                    payment.delete()
                    deleted_count += 1
                else:
                    seen_dates.add(payment_day)
            if deleted_count > 0:
                logging.user(
                    self.user,
                    f"~BY~SN~FRDeleting~FW duplicate {provider} history: ~SB{deleted_count} payments",
                )

        stripe_payments = []
        total_stripe_payments = 0
        total_paypal_payments = 0
        active_plan = None
        premium_renewal = False
        active_provider = None
        # Track whether PayPal has a non-suspended primary so the Stripe loop
        # below doesn't silently override it when both providers have rows.
        paypal_has_active_primary = False
        team_billed = False

        # Find modern Paypal payments
        self.retrieve_paypal_ids()
        if self.paypal_sub_id:
            seen_payments = set()
            seen_payment_history = PaymentHistory.objects.filter(
                user=self.user, payment_provider="paypal"
            ).exclude(refunded=True)
            deleted_paypal_payments = 0
            for payment in list(seen_payment_history):
                if payment.payment_date.date() in seen_payments:
                    payment.delete()
                    deleted_paypal_payments += 1
                else:
                    seen_payments.add(payment.payment_date.date())
                    total_paypal_payments += 1
            if deleted_paypal_payments > 0:
                logging.user(
                    self.user,
                    f"~BY~SN~FRDeleting~FW duplicate paypal history: ~SB{deleted_paypal_payments} payments",
                )
            paypal_api = self.paypal_api()
            for paypal_id_model in self.user.paypal_ids.all():
                paypal_id = paypal_id_model.paypal_sub_id
                try:
                    paypal_subscription = paypal_api.get(f"/v1/billing/subscriptions/{paypal_id}?fields=plan")
                except paypalrestsdk.ResourceNotFound:
                    logging.user(self.user, f"~FRCouldn't find paypal payments: {paypal_id}")
                    paypal_subscription = None

                if paypal_subscription:
                    if paypal_subscription["status"] in [
                        "APPROVAL_PENDING",
                        "APPROVED",
                        "ACTIVE",
                        "SUSPENDED",
                    ]:
                        # Don't let a SUSPENDED subscription overwrite an ACTIVE one's plan.
                        # When upgrading (e.g. Premium -> Archive), the old plan gets SUSPENDED
                        # and the new plan is ACTIVE. Without this check, iteration order could
                        # cause the SUSPENDED plan to overwrite active_plan, preventing the
                        # upgrade tier (archive/pro) from being detected.
                        is_active = paypal_subscription["status"] in [
                            "ACTIVE",
                            "APPROVED",
                            "APPROVAL_PENDING",
                        ]
                        if is_active:
                            paypal_has_active_primary = True
                        if is_active or not active_plan:
                            active_plan = paypal_subscription.get("plan_id", None)
                            if not active_plan:
                                active_plan = paypal_subscription["plan"]["name"]
                        active_provider = "paypal"
                        if paypal_subscription["status"] != "SUSPENDED":
                            premium_renewal = True

                    start_date = datetime.datetime(2009, 1, 1).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                    end_date = datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S.000Z")
                    try:
                        transactions = paypal_api.get(
                            f"/v1/billing/subscriptions/{paypal_id}/transactions?start_time={start_date}&end_time={end_date}"
                        )
                    except paypalrestsdk.exceptions.ResourceNotFound:
                        transactions = None
                    if not transactions or "transactions" not in transactions:
                        logging.user(self.user, f"~FRCouldn't find paypal transactions: ~SB{paypal_id}")
                        continue
                    for transaction in transactions["transactions"]:
                        created = dateutil.parser.parse(transaction["time"]).date()
                        if transaction["status"] not in ["COMPLETED", "PARTIALLY_REFUNDED", "REFUNDED"]:
                            continue
                        if created in seen_payments:
                            continue
                        seen_payments.add(created)
                        total_paypal_payments += 1
                        refunded = None
                        if transaction["status"] in ["PARTIALLY_REFUNDED", "REFUNDED"]:
                            refunded = True
                        plan, period_end = Profile.paypal_payment_period(paypal_subscription, created)
                        try:
                            row, row_created = PaymentHistory.objects.get_or_create(
                                user=self.user,
                                payment_date=created,
                                payment_amount=int(
                                    float(transaction["amount_with_breakdown"]["gross_amount"]["value"])
                                ),
                                payment_provider="paypal",
                                refunded=refunded,
                                defaults=dict(plan=plan, period_end=period_end),
                            )
                            if plan and not row_created and not row.plan:
                                # models.py: a row written before PayPal's plan was read for it names its plan
                                # once it is, so a payment on a team plan PayPal still has is read as that plan's.
                                PaymentHistory.objects.filter(pk=row.pk).update(
                                    plan=plan, period_end=period_end
                                )
                        except PaymentHistory.MultipleObjectsReturned:
                            pass  # Duplicate records exist, skip

                    ipns = PayPalIPN.objects.filter(
                        Q(custom=self.user.username)
                        | Q(payer_email=self.user.email)
                        | Q(custom=self.user.pk),
                        PAYPAL_IPNS_COUNTED,
                    ).order_by("-payment_date")
                    for transaction in ipns:
                        if transaction.txn_type != "subscr_payment":
                            continue
                        created = transaction.payment_date.date()
                        if created in seen_payments:
                            continue
                        seen_payments.add(created)
                        total_paypal_payments += 1
                        try:
                            PaymentHistory.objects.get_or_create(
                                user=self.user,
                                payment_date=created,
                                payment_amount=int(transaction.payment_gross),
                                payment_provider="paypal",
                            )
                        except PaymentHistory.MultipleObjectsReturned:
                            pass  # Duplicate records exist, skip
        else:
            logging.user(self.user, "~FBNo Paypal payments")

        # Record Stripe payments (additive: preserve existing records, only add new ones)
        if self.stripe_id:
            self.retrieve_stripe_ids()

            stripe.api_key = settings.STRIPE_SECRET
            from apps.team.payments import record_team_charge
            from apps.team.stripe_billing import sync_team_subscriptions

            # models.py: the charges for a plan of the account's own, recorded once a team's are.
            own_payments = []
            for stripe_id_model in self.user.stripe_ids.all():
                stripe_id = stripe_id_model.stripe_id
                stripe_customer = stripe.Customer.retrieve(stripe_id)
                # Each charge's invoice comes along, to leave out AI credit charges below.
                stripe_payments = stripe.Charge.list(
                    customer=stripe_customer.id, limit=100, expand=["data.invoice"]
                ).data
                stripe_subscriptions = stripe.Subscription.list(customer=stripe_customer.id).data
                # models.py: a team subscription Stripe shows as paid starts or renews the owner's team, whatever
                # else the customer pays for (apps/team/stripe_billing.py).
                if sync_team_subscriptions(self, stripe_subscriptions):
                    team_billed = True

                for subscription in stripe_subscriptions:
                    # models.py: the AI classifier usage billing sub isn't a plan, and Stripe lists it ahead of
                    # an older tier sub.
                    if Profile.is_usage_billing_subscription(subscription):
                        continue
                    plan = subscription.plan
                    if not plan:
                        # Newer subscriptions may not have a top-level plan;
                        # fall back to the first item's plan (apps/profile/models.py)
                        items = subscription.get("items")
                        if items and items.data:
                            plan = items.data[0].plan
                    if plan and plan.active:
                        # An active PayPal primary wins — don't let a stale Stripe
                        # sub (e.g. one that failed to cancel during a switch to
                        # PayPal) override active_plan/active_provider and mask
                        # the real tier.
                        if paypal_has_active_primary:
                            break
                        active_plan = plan.id
                        active_provider = "stripe"
                        if not subscription.cancel_at:
                            premium_renewal = True
                        break

                for payment in stripe_payments:
                    if payment.status == "failed":
                        continue
                    if Profile.is_ai_credits_charge(payment):
                        # Usage billing for AI credits isn't a subscription payment, so it
                        # never adds premium time (apps/analyzer/ai_credits.py).
                        continue
                    # models.py: a charge for anything of a team's gets a row of its own, found by the charge, with
                    # the plan its invoice names (apps/team/payments.py), however many other charges that day had.
                    if record_team_charge(self.user, payment):
                        total_stripe_payments += 1
                        continue
                    own_payments.append(payment)

            # models.py: the rows of a plan of the account's own are one a day, so a row a race wrote twice goes. A row
            # that names its charge, a team's or a plan's that turned to credit (apps/team/payments.py), is that
            # charge's alone and keeps its own.
            seen_payments = set()
            existing_stripe_history = PaymentHistory.objects.filter(
                user=self.user, payment_provider="stripe", payment_identifier__isnull=True
            ).exclude(refunded=True)
            deleted_stripe_payments = 0
            for payment in list(existing_stripe_history):
                if payment.payment_date.date() in seen_payments:
                    payment.delete()
                    deleted_stripe_payments += 1
                else:
                    seen_payments.add(payment.payment_date.date())
                    total_stripe_payments += 1
            if deleted_stripe_payments > 0:
                logging.user(
                    self.user,
                    f"~BY~SN~FRDeleting~FW duplicate stripe history: ~SB{deleted_stripe_payments} payments",
                )
            recorded_charges = set(
                PaymentHistory.objects.filter(user=self.user, payment_provider="stripe", payment_amount__gt=0)
                .exclude(payment_identifier__isnull=True)
                .values_list("payment_identifier", flat=True)
            )

            for payment in own_payments:
                created = datetime.datetime.fromtimestamp(payment.created)
                if payment.id in recorded_charges:
                    continue
                if created.date() in seen_payments:
                    continue
                seen_payments.add(created.date())
                total_stripe_payments += 1
                refunded = None
                # models.py: a disputed charge is taken back as a refunded one is (apps/team/billing.py).
                if payment.refunded or payment.get("disputed") is True:
                    refunded = True
                try:
                    row, row_created = PaymentHistory.objects.get_or_create(
                        user=self.user,
                        payment_date=created,
                        payment_amount=payment.amount / 100.0,
                        payment_provider="stripe",
                        refunded=refunded,
                    )
                    plan, period_end = Profile.stripe_payment_period(payment) if row_created else (None, None)
                    if plan:
                        PaymentHistory.objects.filter(pk=row.pk).update(plan=plan, period_end=period_end)
                except PaymentHistory.MultipleObjectsReturned:
                    pass  # Duplicate records exist, skip
        else:
            logging.user(self.user, "~FBNo Stripe payments")

        if team_billed:
            # models.py: apps/team/billing.py writes the owner's plan and premium_expire by queryset.
            self.refresh_from_db(fields=[*self.TIER_FLAG_FIELDS, "premium_expire"])

        # Calculate payments in last year, then add together
        payment_history = PaymentHistory.objects.filter(user=self.user)
        if not Team.objects.filter(owner_id=self.user_id).exists():
            # models.py: a team plan's payments pay for the team of the account that owns it, so they're no plan of
            # its own for an account that owns none, such as an owner who handed theirs on (apps/team/billing.py).
            payment_history = payment_history.exclude(Profile.team_payments())
        (
            new_premium_expire,
            free_lifetime_premium,
            recent_payments_count,
        ) = Profile.premium_expire_from_payments(payment_history)
        if free_lifetime_premium:
            logging.user(self.user, "~BY~SN~FWFree lifetime premium")

        if new_premium_expire:
            # Only move premium expire forward, never earlier. Also set expiration if not premium.
            if (
                force_expiration
                or (set_premium_expire and not self.premium_expire and not free_lifetime_premium)
                or (self.premium_expire and new_premium_expire > self.premium_expire)
            ):
                self.premium_expire = new_premium_expire
                # Only the field that changed: payment webhooks run this concurrently, and a
                # whole-row save from a profile loaded before another webhook's tier change
                # writes the old tier back (apps/profile/models.py activate_archive).
                self.save(update_fields=["premium_expire"])

        if self.premium_renewal != premium_renewal or self.active_provider != active_provider:
            active_sub_id = self.stripe_id
            if active_provider == "paypal":
                active_sub_id = self.paypal_sub_id
            logging.user(
                self.user,
                "~FCTurning ~SB~%s~SN~FC premium renewal (%s: %s)"
                % ("FRoff" if not premium_renewal else "FBon", active_provider, active_sub_id),
            )
            self.premium_renewal = premium_renewal
            self.active_provider = active_provider
            self.save(update_fields=["premium_renewal", "active_provider"])

        logging.user(
            self.user,
            "~BY~SN~FWFound ~SB~FB%s paypal~FW~SN and ~SB~FC%s stripe~FW~SN payments (~SB%s payments expire: ~SN~FB%s~FW)"
            % (total_paypal_payments, total_stripe_payments, len(payment_history), self.premium_expire),
        )

        # A teammate's flags show team Pro (apps/team/grants.py), so the plan they pay for is compared with the
        # tier they hold on their own, and the activate_* calls below record it on their grant.
        team_grant = team_pro_grant(self.user_id)
        own = team_grant.own_flags() if team_grant else self
        has_current_paid_period = self.premium_expire and self.premium_expire > datetime.datetime.now()
        has_recent_paid_payment = recent_payments_count > 0
        # models.py: a payment for a team plan starts the team or nothing, never Premium.
        if (
            set_premium_expire
            and has_current_paid_period
            and not team_billed
            and (not own.is_premium or (own.is_premium_trial and has_recent_paid_payment))
        ):
            self.activate_premium()

        logging.user(
            self.user,
            "~FCActive plan: %s, stripe/paypal: %s/%s, is_archive? %s"
            % (
                active_plan,
                Profile.plan_to_stripe_price("archive"),
                Profile.plan_to_paypal_plan_id("archive"),
                self.is_archive,
            ),
        )
        archive_plans = (Profile.plan_to_stripe_price("archive"), Profile.plan_to_paypal_plan_id("archive"))
        archive_extra_plans = (
            Profile.plan_to_stripe_price("archive_extra"),
            Profile.plan_to_paypal_plan_id("archive_extra"),
        )
        if active_plan == Profile.plan_to_stripe_price("pro") and not own.is_pro:
            self.activate_pro()
        elif active_plan == Profile.plan_to_paypal_plan_id("pro") and not own.is_pro:
            self.activate_pro()
        elif active_plan and active_plan in archive_extra_plans and not own.is_archive_extra:
            self.activate_archive_extra()
        elif active_plan and active_plan in archive_plans and (not own.is_archive or own.is_archive_extra):
            # Also covers an Archive Extra subscriber whose live subscription went back to plain Archive.
            self.activate_archive(downgrade_extra=True)

    def preference_value(self, key, default=None):
        preferences = json.decode(self.preferences)
        return preferences.get(key, default)

    @staticmethod
    def _google_play_service(timeout=60):
        import httplib2
        from google.oauth2 import service_account
        from google_auth_httplib2 import AuthorizedHttp
        from googleapiclient.discovery import build

        if not settings.GOOGLE_PLAY_SERVICE_ACCOUNT_INFO:
            raise ValueError("GOOGLE_PLAY_SERVICE_ACCOUNT_INFO not configured")

        credentials = service_account.Credentials.from_service_account_info(
            settings.GOOGLE_PLAY_SERVICE_ACCOUNT_INFO,
            scopes=["https://www.googleapis.com/auth/androidpublisher"],
        )
        http = AuthorizedHttp(credentials, http=httplib2.Http(timeout=timeout))
        return build("androidpublisher", "v3", http=http)

    def backfill_android_premium(self, dry_run=True, service=None):
        """Backfill missing Android subscription renewals for this user.

        Calls the Google Play Orders API to get the purchaseToken, then
        subscriptionsv2.get to determine actual subscription state and
        latest renewal order ID. Creates missing PaymentHistory records
        and stores GooglePlayIds for RTDN webhook mapping.

        Usage:
            user.profile.backfill_android_premium(dry_run=True)
            user.profile.backfill_android_premium(dry_run=False)
        """
        if service is None:
            service = Profile._google_play_service()
        package_name = settings.GOOGLE_PLAY_PACKAGE_NAME

        payments = list(
            PaymentHistory.objects.filter(
                user=self.user,
                payment_provider="android-subscription",
            ).order_by("payment_date")
        )
        if not payments:
            print(" ---> %s: No Android payments found" % self.user.username)
            return 0

        original = payments[0]
        order_id = original.payment_identifier
        if not order_id:
            print(" ---> %s: No order_id on original payment" % self.user.username)
            return 0

        existing_identifiers = set(p.payment_identifier for p in payments)

        # Step 1: Get the order to retrieve purchaseToken
        try:
            order = (
                service.orders()
                .get(
                    packageName=package_name,
                    orderId=order_id,
                )
                .execute()
            )
        except Exception as e:
            print(" ---> %s: Order lookup failed for %s: %s" % (self.user.username, order_id, e))
            return 0

        purchase_token = order.get("purchaseToken")
        if not purchase_token:
            print(" ---> %s: No purchaseToken for order %s" % (self.user.username, order_id))
            return 0

        # Step 2: Store GooglePlayIds for RTDN mapping
        product_id = None
        line_items = order.get("lineItems", [])
        if line_items:
            product_id = line_items[0].get("productId")

        if not dry_run:
            self.store_google_play_ids(
                purchase_token=purchase_token,
                product_id=product_id,
                order_id=order_id,
            )

        # Step 3: Get full subscription state via purchaseToken
        try:
            sub_info = (
                service.purchases()
                .subscriptionsv2()
                .get(
                    packageName=package_name,
                    token=purchase_token,
                )
                .execute()
            )
        except Exception as e:
            print(" ---> %s: Subscription lookup failed: %s" % (self.user.username, e))
            return 0

        # Step 4: Determine renewals from latestOrderId
        latest_order_id = sub_info.get("latestOrderId", "")
        sub_state = sub_info.get("subscriptionState", "")
        created_for_user = 0

        # Parse renewal count from latest order ID (e.g., GPA.xxx..4 means 5 renewals)
        if ".." in latest_order_id:
            base_id, renewal_str = latest_order_id.rsplit("..", 1)
            try:
                latest_renewal_num = int(renewal_str)
            except ValueError:
                latest_renewal_num = -1

            base_date = original.payment_date
            amount = original.payment_amount
            for renewal_num in range(latest_renewal_num + 1):
                renewal_order_id = "%s..%d" % (base_id, renewal_num)
                if renewal_order_id in existing_identifiers:
                    continue

                renewal_date = base_date + datetime.timedelta(days=365 * (renewal_num + 1))

                if dry_run:
                    print(
                        " ---> %s: [DRY RUN] date=%s order=%s"
                        % (self.user.username, renewal_date.date(), renewal_order_id)
                    )
                else:
                    PaymentHistory.objects.create(
                        user=self.user,
                        payment_date=renewal_date,
                        payment_amount=amount,
                        payment_provider="android-subscription",
                        payment_identifier=renewal_order_id,
                    )
                created_for_user += 1

        if not dry_run:
            self.setup_premium_history()
            if sub_state == "SUBSCRIPTION_STATE_ACTIVE":
                self.active_provider = "google-play"
                self.premium_renewal = True
                self.save()

        print(
            " ---> %s: %s%s payments, state=%s, latest=%s, expire=%s"
            % (
                self.user.username,
                "[DRY RUN] would create " if dry_run else "+",
                created_for_user,
                sub_state,
                latest_order_id,
                self.premium_expire,
            )
        )
        return created_for_user

    @classmethod
    def backfill_all_android_payments(cls, dry_run=True, skip=0):
        """Backfill missing Android subscription renewals for all users."""
        service = cls._google_play_service()

        user_ids = (
            PaymentHistory.objects.filter(payment_provider="android-subscription")
            .values_list("user", flat=True)
            .distinct()
            .order_by("user")
        )
        user_ids = list(user_ids)
        print(" ---> Found %s Android subscribers to process" % len(user_ids))

        total_created = 0
        total_users_updated = 0

        for i, user_id in enumerate(user_ids):
            if i < skip:
                continue
            try:
                user = User.objects.get(pk=user_id)
                created = user.profile.backfill_android_premium(dry_run=dry_run, service=service)
                total_created += created
                if created > 0:
                    total_users_updated += 1
            except Exception as e:
                print(" ---> [%s/%s] Error for user %s: %s" % (i, len(user_ids), user_id, e))

        print(
            "\n ---> %s: %s payments for %s users"
            % ("Would create" if dry_run else "Created", total_created, total_users_updated)
        )

    @classmethod
    def resync_stripe_and_paypal_history(cls, start_days=365, end_days=0, skip=0):
        start_date = datetime.datetime.now() - datetime.timedelta(days=start_days)
        end_date = datetime.datetime.now() - datetime.timedelta(days=end_days)
        payments = PaymentHistory.objects.filter(
            payment_date__gte=start_date, payment_date__lte=end_date, user__isnull=False
        )
        last_seen_date = None
        for p, payment in enumerate(payments):
            if p < skip:
                continue
            if p == skip and skip > 0:
                print(f" ---> Skipping {skip} payments...")
            if payment.payment_date.date() != last_seen_date:
                last_seen_date = payment.payment_date.date()
                print(f" ---> Payment date: {last_seen_date} (#{p})")

            payment.user.profile.setup_premium_history()

    @classmethod
    def reimport_stripe_history(cls, limit=10, days=7, starting_after=None):
        stripe.api_key = settings.STRIPE_SECRET
        week = (datetime.datetime.now() - datetime.timedelta(days=days)).strftime("%s")
        failed = []
        i = 0

        while True:
            logging.debug(" ---> At %s / %s" % (i, starting_after))
            i += 1
            try:
                data = stripe.Charge.list(created={"gt": week}, count=limit, starting_after=starting_after)
            except stripe.error.APIConnectionError:
                time.sleep(10)
                continue
            charges = data["data"]
            if not len(charges):
                logging.debug("At %s (%s), finished" % (i, starting_after))
                break
            starting_after = charges[-1]["id"]
            customers = [c["customer"] for c in charges if "customer" in c]
            for customer in customers:
                if not customer:
                    print(" ***> No customer!")
                    continue
                try:
                    profile = Profile.objects.get(stripe_id=customer)
                    user = profile.user
                except Profile.DoesNotExist:
                    logging.debug(" ***> Couldn't find stripe_id=%s" % customer)
                    failed.append(customer)
                    continue
                except Profile.MultipleObjectsReturned:
                    logging.debug(" ***> Multiple stripe_id=%s" % customer)
                    failed.append(customer)
                    continue
                try:
                    user.profile.setup_premium_history()
                except stripe.error.APIConnectionError:
                    logging.debug(" ***> Failed: %s" % user.username)
                    failed.append(user.username)
                    time.sleep(2)
                    continue

        return ",".join(failed)

    def refund_premium(self, partial=False, provider=None):
        refunded = False
        if provider == "paypal":
            refunded = self.refund_paypal_payment_from_subscription(self.paypal_sub_id, prorate=partial)
            self.cancel_premium_paypal()
        elif provider == "stripe":
            refunded = self.refund_latest_stripe_payment(partial=partial)
            # self.cancel_premium_stripe()
        else:
            # Find last payment, refund that
            payment_history = PaymentHistory.objects.filter(
                user=self.user, payment_provider__in=["paypal", "stripe"]
            )
            if payment_history.count():
                provider = payment_history[0].payment_provider
                if provider == "stripe":
                    refunded = self.refund_latest_stripe_payment(partial=partial)
                    # self.cancel_premium_stripe()
                elif provider == "paypal":
                    refunded = self.refund_paypal_payment_from_subscription(
                        self.paypal_sub_id, prorate=partial
                    )
                    self.cancel_premium_paypal()

        return refunded

    def refund_latest_stripe_payment(self, partial=False):
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return False

        stripe_payments = Profile.latest_subscription_charges(stripe_customer.id)
        if not stripe_payments:
            return False

        if not partial:
            # models.py: the latest payment of the active team the account owns gives back its unused share, ends the
            # team and stops the team's own subscription renewing, and no other (apps/team/stripe_billing.py). It
            # imports this module.
            from apps.team.stripe_billing import refund_unused_share

            team_refund = refund_unused_share(self.user, stripe_payments[0])
            if team_refund is not None:
                if team_refund:
                    self.setup_premium_history()
                return team_refund

        if partial:
            stripe.Refund.create(charge=stripe_payments[0].id, amount=1200)
            refunded = 12
        else:
            stripe.Refund.create(charge=stripe_payments[0].id)
            self.cancel_premium_stripe()
            refunded = stripe_payments[0].amount / 100
            # Flag the original charge's history row as refunded so it stops
            # extending premium_expire in setup_premium_history (which only skips
            # rows where refunded=True). The refund itself is recorded as a
            # separate negative row below. A row that names its charge, as a
            # team's do (apps/team/payments.py), is found by it, since a team's
            # teammates can have a row of their own after it. apps/profile/models.py
            stripe_rows = PaymentHistory.objects.filter(
                user=self.user,
                payment_provider="stripe",
                payment_amount__gt=0,
            ).exclude(refunded=True)
            original_payment = (
                stripe_rows.filter(payment_identifier=stripe_payments[0].id).first()
                or stripe_rows.filter(payment_identifier__isnull=True).order_by("-payment_date").first()
            )
            if original_payment:
                original_payment.refunded = True
                original_payment.save()
            if Team.objects.filter(
                owner_id=self.user_id, status=Team.STATUS_ACTIVE, billing_provider=Team.PROVIDER_STRIPE
            ).exists():
                # models.py: the sync ends at once a team this payment was for (apps/team/stripe_billing.py).
                self.setup_premium_history()

        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now(),
            payment_amount=-int(refunded),
            payment_provider="stripe",
            refunded=True,
        )
        logging.user(self.user, "~FRRefunding stripe payment: $%s" % refunded)
        return refunded

    def refund_paypal_payment_from_subscription(self, paypal_sub_id, prorate=False):
        if not paypal_sub_id:
            return

        paypal_api = self.paypal_api()
        refunded = False

        # Find transaction from subscription
        now = datetime.datetime.now() + datetime.timedelta(days=1)
        # 200 days captures Paypal's 180 day limit on refunds
        start_date = (now - datetime.timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
        end_date = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            transactions = paypal_api.get(
                f"/v1/billing/subscriptions/{paypal_sub_id}/transactions?start_time={start_date}&end_time={end_date}"
            )
        except paypalrestsdk.ResourceNotFound:
            transactions = {}
        if "transactions" not in transactions or not len(transactions["transactions"]):
            logging.user(
                self.user, f"~FRCouldn't find paypal transactions for refund: {paypal_sub_id} {transactions}"
            )
            return

        # Refund the latest transaction
        transaction = transactions["transactions"][0]
        today = datetime.datetime.now().strftime("%B %d, %Y")
        url = f"/v2/payments/captures/{transaction['id']}/refund"
        refund_amount = float(transaction["amount_with_breakdown"]["gross_amount"]["value"])
        if prorate:
            transaction_date = dateutil.parser.parse(transaction["time"])
            days_since = (datetime.datetime.now() - transaction_date.replace(tzinfo=None)).days
            period_days = self.paypal_paid_period_days(
                paypal_api, paypal_sub_id, transaction_date, int(refund_amount)
            )
            if not period_days:
                logging.user(
                    self.user, f"~FRCouldn't tell what paypal payment ~SB{transaction['id']}~SN paid for"
                )
                return "Couldn't tell how long PayPal payment %s paid for, so none of it was refunded" % (
                    transaction["id"]
                )
            if days_since < period_days:
                days_left = period_days - days_since
                pct_left = days_left / period_days
                refund_amount = pct_left * refund_amount
            elif period_days < 365:
                logging.user(self.user, f"~FRNothing left of the paypal payment's month: ~SB{transaction}")
                return
            else:
                logging.user(self.user, f"~FRCouldn't prorate paypal payment, too old: ~SB{transaction}")
        try:
            response = paypal_api.post(
                url,
                {
                    "reason": f"Refunded on {today}",
                    "amount": {
                        "currency_code": "USD",
                        "value": f"{refund_amount:.2f}",
                    },
                },
            )
        except paypalrestsdk.exceptions.ResourceInvalid as e:
            response = e.response.json()
            if len(response.get("details", [])):
                response = response["details"][0]["description"]
        if settings.DEBUG:
            logging.user(self.user, f"Paypal refund response: {response}")
        if "status" in response and response["status"] == "COMPLETED":
            refunded = int(float(transaction["amount_with_breakdown"]["gross_amount"]["value"]))
            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=-int(round(refund_amount)),
                payment_provider="paypal",
                payment_identifier=response.get("id"),
                refunded=True,
            )
            logging.user(self.user, "~FRRefunding paypal payment: $%s/%s" % (refund_amount, refunded))
        else:
            logging.user(self.user, "~FRCouldn't refund paypal payment: %s" % response)
            refunded = response

        return refunded

    def refund_unused_paypal_payment(self, paypal_sub_id):
        """Refunds what is left of the period the latest payment on a PayPal subscription of this account's paid
        for, when another plan of the account's own has replaced it. A refund that may be due and wasn't made is
        emailed to staff, who can make it by hand. Returns what refund_paypal_payment_from_subscription does.
        """
        from apps.profile.tasks import EmailStaffNotification

        try:
            refunded = self.refund_paypal_payment_from_subscription(paypal_sub_id, prorate=True)
        except (paypalrestsdk.exceptions.ConnectionError, requests.exceptions.RequestException) as e:
            # models.py: PayPal didn't answer, so whether the refund went out isn't known here.
            logging.user(self.user, f"~FRPayPal didn't answer a refund of {paypal_sub_id}: {e!r}")
            refunded = (
                "PayPal didn't answer (%r), so check there whether a refund went out before making one" % e
            )
        if refunded is not None and not isinstance(refunded, int):
            EmailStaffNotification.delay(
                event_type="paypal_refund_not_made",
                subject="PayPal refund not made: %s" % self.user.username,
                body="%s replaced their PayPal subscription %s, but the unused part of its last payment wasn't "
                "refunded (%s). It needs a look, and a refund by hand if one is due."
                % (self.user.username, paypal_sub_id, str(refunded)[:500]),
            )
        return refunded

    def paypal_paid_period_days(self, paypal_api, paypal_sub_id, paid_at, amount):
        """The days a payment of amount whole dollars made at paid_at pays for: the period its payment row records,
        the month after it at a monthly price and a year at an annual price, as premium_expire_from_payments reads
        them, and otherwise the billing cycle of the subscription's plan at PayPal, the month after it for a monthly
        plan, and a year for any other or when PayPal shows no plan, as for a subscription made before PayPal had
        plans. None when PayPal can't be read, so the period isn't known."""
        payment = PaymentHistory.objects.filter(
            user=self.user,
            payment_provider="paypal",
            payment_date__date=paid_at.date(),
            payment_amount=amount,
        ).first()
        if payment and payment.period_end:
            return (payment.period_end - payment.payment_date).days
        if amount in self.MONTHLY_PRICES:
            return (paid_at + dateutil.relativedelta.relativedelta(months=1) - paid_at).days
        if amount in self.ANNUAL_PRICES:
            return self.ANNUAL_PERIOD_DAYS
        try:
            plan_id = paypal_api.get(f"/v1/billing/subscriptions/{paypal_sub_id}").get("plan_id")
            plan = paypal_api.get(f"/v1/billing/plans/{plan_id}") if plan_id else {}
        except paypalrestsdk.exceptions.ConnectionError as e:
            logging.user(self.user, f"~FRCouldn't read the paypal plan of {paypal_sub_id}: {e}")
            return None
        for cycle in plan.get("billing_cycles") or []:
            frequency = cycle.get("frequency") or {}
            if cycle.get("tenure_type") == "REGULAR" and frequency.get("interval_unit") == "MONTH":
                months = int(frequency.get("interval_count") or 1)
                return (paid_at + dateutil.relativedelta.relativedelta(months=months) - paid_at).days
        return self.ANNUAL_PERIOD_DAYS

    def refund_prorated_stripe_payment(self):
        """Refund a prorated portion of the latest Stripe payment based on unused days.

        Used when a user switches from Stripe to another payment provider.
        Calculates (days_left / 365) * charge_amount and issues a partial refund.
        Returns the refunded dollar amount, or None if no refund was possible.
        """
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return None

        try:
            stripe_payments = Profile.latest_subscription_charges(stripe_customer.id)
        except stripe.error.InvalidRequestError as e:
            logging.user(self.user, "~FRFailed to retrieve Stripe charges for prorated refund: ~SB%s" % e)
            return None

        if not stripe_payments:
            logging.user(self.user, "~FRNo Stripe payments found for prorated refund")
            return None

        latest_charge = stripe_payments[0]
        if latest_charge.refunded:
            logging.user(self.user, "~FRLatest Stripe charge already refunded, skipping proration")
            return None

        charge_date = datetime.datetime.fromtimestamp(latest_charge.created)
        days_since = (datetime.datetime.now() - charge_date).days

        if days_since >= 365:
            logging.user(
                self.user,
                "~FRCouldn't prorate Stripe payment, too old: ~SB%s days since charge" % days_since,
            )
            return None

        days_left = 365 - days_since
        refund_amount_cents = int(round((days_left / 365) * latest_charge.amount))

        if refund_amount_cents <= 0:
            logging.user(self.user, "~FRProrated Stripe refund amount is zero or negative")
            return None

        try:
            refund = stripe.Refund.create(charge=latest_charge.id, amount=refund_amount_cents)
        except stripe.error.InvalidRequestError as e:
            logging.user(self.user, "~FRFailed to prorate Stripe refund: ~SB%s" % e)
            return None

        refund_dollars = refund_amount_cents / 100.0
        charge_dollars = latest_charge.amount / 100.0
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now(),
            payment_amount=-int(round(refund_dollars)),
            payment_provider="stripe",
            payment_identifier=refund.id,
            refunded=True,
        )
        logging.user(
            self.user,
            "~FRProrated Stripe refund: $%.2f (of $%.2f, %s days left)"
            % (refund_dollars, charge_dollars, days_left),
        )
        return refund_dollars

    def refund_prorated_paypal_for_provider_switch(self):
        """Refund a prorated portion of the latest PayPal payment when switching to Stripe.

        Delegates to refund_paypal_payment_from_subscription with prorate=True.
        Returns the refunded amount, or None if no refund was possible.
        """
        paypal_sub_id = self.paypal_sub_id
        if not paypal_sub_id:
            logging.user(self.user, "~FRNo PayPal sub ID for prorated refund during provider switch")
            return None

        last_paypal_payment = (
            PaymentHistory.objects.filter(
                user=self.user,
                payment_provider="paypal",
                payment_amount__gt=0,
            )
            .exclude(refunded=True)
            .order_by("-payment_date")
            .first()
        )

        if not last_paypal_payment:
            logging.user(self.user, "~FRNo unrefunded PayPal payment found for prorated refund")
            return None

        payment_date = last_paypal_payment.payment_date
        if payment_date.tzinfo:
            payment_date = payment_date.replace(tzinfo=None)
        days_since = (datetime.datetime.now() - payment_date).days
        if days_since >= 365:
            logging.user(
                self.user,
                "~FRPayPal payment too old for proration: ~SB%s days ago" % days_since,
            )
            return None

        refunded = self.refund_unused_paypal_payment(paypal_sub_id)
        if refunded and isinstance(refunded, (int, float)):
            logging.user(
                self.user,
                "~FRProrated PayPal refund for provider switch: $%s" % refunded,
            )
        return refunded

    def refund_prorated_store_payment_for_provider_switch(self):
        """Refund the unused portion of an App Store / Google Play subscription
        when a user upgrades or switches to a Stripe subscription.

        Apple and Google App Store charges can't be refunded through the Stripe
        API, and the stores won't refund them on our behalf. So when a store
        subscriber starts a Stripe subscription (e.g. upgrading Premium ->
        Archive on the website), we credit the unused days of their store
        payment back as a partial refund against the new Stripe charge. This
        mirrors refund_prorated_paypal_for_provider_switch, which does the same
        for a PayPal -> Stripe switch.

        Returns the refunded dollar amount, or None if no refund was possible.
        """
        # All paid App Store / Google Play subscription providers (apps/profile/models.py)
        store_providers = [
            "android-subscription",
            "android-archive",
            "android-archive-extra",
            "android-pro",
            "ios-subscription",
            "ios-archive-subscription",
            "ios-archive-extra-subscription",
            "ios-pro-subscription",
        ]
        last_store_payment = (
            PaymentHistory.objects.filter(
                user=self.user,
                payment_provider__in=store_providers,
                payment_amount__gt=0,
                plan_before_check__isnull=True,
            )
            .exclude(refunded=True)
            .exclude(sandbox=True)
            .order_by("-payment_date")
            .first()
        )
        if not last_store_payment:
            logging.user(self.user, "~FBNo App Store payment to prorate for provider switch")
            return None

        payment_date = last_store_payment.payment_date
        if payment_date.tzinfo:
            payment_date = payment_date.replace(tzinfo=None)
        days_since = (datetime.datetime.now() - payment_date).days
        if days_since >= 365:
            logging.user(
                self.user,
                "~FRApp Store payment too old to prorate: ~SB%s days ago" % days_since,
            )
            return None
        days_left = 365 - days_since

        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            logging.user(self.user, "~FRNo Stripe customer to refund prorated App Store payment against")
            return None
        try:
            stripe_payments = Profile.latest_subscription_charges(stripe_customer.id)
        except stripe.error.InvalidRequestError as e:
            logging.user(
                self.user, "~FRFailed to retrieve Stripe charges for prorated App Store refund: ~SB%s" % e
            )
            return None
        if not stripe_payments:
            logging.user(self.user, "~FRNo Stripe charge to refund prorated App Store payment against")
            return None

        latest_charge = stripe_payments[0]
        # If anything was already refunded on this charge (a retried webhook or
        # a manual refund), don't refund again.
        if latest_charge.amount_refunded:
            logging.user(self.user, "~FRLatest Stripe charge already partially refunded, skipping proration")
            return None

        # Prorated unused value of the store payment, capped at the new Stripe
        # charge so we never refund more than the user just paid.
        store_amount_cents = int(last_store_payment.payment_amount) * 100
        refund_amount_cents = int(round((days_left / 365) * store_amount_cents))
        refund_amount_cents = min(refund_amount_cents, latest_charge.amount)
        if refund_amount_cents <= 0:
            logging.user(self.user, "~FRProrated App Store refund amount is zero or negative")
            return None

        try:
            refund = stripe.Refund.create(charge=latest_charge.id, amount=refund_amount_cents)
        except stripe.error.InvalidRequestError as e:
            logging.user(self.user, "~FRFailed to issue prorated App Store refund: ~SB%s" % e)
            return None

        refund_dollars = refund_amount_cents / 100.0
        PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime.now(),
            payment_amount=-int(round(refund_dollars)),
            payment_provider="stripe",
            payment_identifier=refund.id,
            refunded=True,
        )
        logging.user(
            self.user,
            "~FRProrated App Store refund for provider switch: $%.2f (of $%s %s, %s days left)"
            % (
                refund_dollars,
                last_store_payment.payment_amount,
                last_store_payment.payment_provider,
                days_left,
            ),
        )
        return refund_dollars

    def cancel_premium(self, force=False, include_usage_billing=False):
        paypal_cancel = self.cancel_premium_paypal(force=force)
        stripe_cancel = self.cancel_premium_stripe(force=force, include_usage_billing=include_usage_billing)
        self.setup_premium_history()  # Sure, webhooks will force new history, but they take forever
        return stripe_cancel or paypal_cancel

    def cancel_premium_paypal(
        self, cancel_older_subscriptions_only=False, force=False, subscription_ids=None
    ):
        """subscription_ids, when given, are the only PayPal subscriptions this may suspend (apps/team/grants.py)."""
        self.retrieve_paypal_ids()
        if not self.paypal_sub_id:
            logging.user(self.user, "~FRUser doesn't have a Paypal subscription, how did we get here?")
            return
        if not force and not self.premium_renewal and not cancel_older_subscriptions_only:
            logging.user(
                self.user, "~FRUser ~SBalready~SN canceled Paypal subscription: %s" % self.paypal_sub_id
            )
            return

        paypal_api = self.paypal_api()
        today = datetime.datetime.now().strftime("%B %d, %Y")
        for paypal_id_model in self.user.paypal_ids.all():
            paypal_id = paypal_id_model.paypal_sub_id
            if subscription_ids is not None and paypal_id not in subscription_ids:
                continue
            if cancel_older_subscriptions_only and paypal_id == self.paypal_sub_id:
                logging.user(
                    self.user, "~FBNot canceling active Paypal subscription: %s" % self.paypal_sub_id
                )
                continue
            try:
                paypal_subscription = paypal_api.get(f"/v1/billing/subscriptions/{paypal_id}")
            except paypalrestsdk.ResourceNotFound:
                logging.user(self.user, f"~FRCouldn't find REST paypal subscription: {paypal_id}")
                if self.cancel_premium_paypal_classic(paypal_id, today=today):
                    return paypal_id
                continue
            if paypal_subscription["status"] not in ["ACTIVE", "APPROVED", "APPROVAL_PENDING"]:
                logging.user(self.user, "~FRUser ~SBalready~SN canceled Paypal subscription: %s" % paypal_id)
                continue

            url = f"/v1/billing/subscriptions/{paypal_id}/suspend"
            try:
                response = paypal_api.post(url, {"reason": f"Cancelled on {today}"})
            except paypalrestsdk.ResourceNotFound as e:
                logging.user(
                    self.user,
                    f"~FRCouldn't find paypal response during ~FB~SB{paypal_id}~SN~FR profile suspend: ~SB~FB{e}",
                )

            logging.user(self.user, "~FRCanceling Paypal subscription: %s" % paypal_id)
            return paypal_id

        return True

    def paypal_classic_api(self):
        username = getattr(settings, "PAYPAL_API_USERNAME", None)
        password = getattr(settings, "PAYPAL_API_PASSWORD", None)
        signature = getattr(settings, "PAYPAL_API_SIGNATURE", None)
        if not (username and password and signature):
            logging.user(self.user, "~FRCouldn't load classic PayPal API credentials")
            return None

        environment = "SANDBOX" if getattr(settings, "PAYPAL_TEST", False) or settings.DEBUG else "PRODUCTION"
        return PayPalInterface(
            API_ENVIRONMENT=environment,
            API_USERNAME=username,
            API_PASSWORD=password,
            API_SIGNATURE=signature,
        )

    def cancel_premium_paypal_classic(self, paypal_id, today=None):
        paypal_api = self.paypal_classic_api()
        if not paypal_api:
            return False

        today = today or datetime.datetime.now().strftime("%B %d, %Y")
        try:
            paypal_api.manage_recurring_payments_profile_status(
                paypal_id,
                "Cancel",
                note=f"Cancelled on {today}",
            )
        except PayPalAPIResponseError as e:
            logging.user(
                self.user,
                "~FRCouldn't cancel classic PayPal subscription %s: %s %s"
                % (paypal_id, e.error_code, e.message),
            )
            return False

        logging.user(self.user, "~FRCanceling classic Paypal subscription: %s" % paypal_id)
        return True

    def cancel_premium_stripe(self, force=False, include_usage_billing=False, subscription_ids=None):
        """subscription_ids, when given, are the only Stripe subscriptions this may turn off (apps/team/grants.py)."""
        if not self.stripe_id:
            if force:
                self.retrieve_stripe_ids()
            if not self.stripe_id:
                return

        from apps.team.stripe_billing import release_schedule

        stripe.api_key = settings.STRIPE_SECRET
        for stripe_id_model in self.user.stripe_ids.all():
            stripe_id = stripe_id_model.stripe_id
            stripe_customer = stripe.Customer.retrieve(stripe_id)
            try:
                subscriptions = stripe.Subscription.list(customer=stripe_customer)
                for subscription in subscriptions.data:
                    if subscription_ids is not None and subscription["id"] not in subscription_ids:
                        continue
                    # Switching to PayPal, refunding, or canceling renewal only stops the tier sub.
                    # The AI classifier usage billing sub keeps running unless the account is
                    # being deleted (apps/profile/models.py delete_user).
                    if not include_usage_billing and Profile.is_usage_billing_subscription(subscription):
                        logging.user(
                            self.user,
                            "~FBNot canceling Stripe usage billing subscription: %s" % subscription["id"],
                        )
                        continue
                    # models.py: a team plan's scheduled switch down is dropped so the cancel can go through.
                    release_schedule(subscription)
                    stripe.Subscription.modify(subscription["id"], cancel_at_period_end=True)
                    logging.user(self.user, "~FRCanceling Stripe subscription: %s" % subscription["id"])
            except stripe.error.InvalidRequestError:
                logging.user(self.user, "~FRFailed to cancel Stripe subscription: %s" % stripe_id)
                continue

        return True

    def retry_stripe_invoice(self):
        """Retry payment on any open (unpaid) Stripe invoices for this customer.

        Returns dict with 'paid' (bool), 'amount' (dollars), and 'invoice_id',
        or None if no open invoices found.
        """
        if not self.stripe_id:
            logging.user(self.user, "~FRNo Stripe ID, cannot retry invoice")
            return None

        stripe.api_key = settings.STRIPE_SECRET
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return None

        invoices = stripe.Invoice.list(customer=stripe_customer.id, status="open", limit=5)
        if not invoices.data:
            logging.user(self.user, "~FBNo open Stripe invoices to retry")
            return None

        invoice = invoices.data[0]
        try:
            result = stripe.Invoice.pay(invoice.id)
            paid = result.status == "paid"
            amount = result.amount_paid / 100.0
            logging.user(
                self.user,
                "~FG~BBRetried Stripe invoice ~SB%s~SN: %s ($%.2f)"
                % (invoice.id, "paid" if paid else "failed", amount),
            )
            if paid:
                self.setup_premium_history()
            return {"paid": paid, "amount": amount, "invoice_id": invoice.id}
        except stripe.error.CardError as e:
            logging.user(self.user, "~FRStripe invoice retry failed: ~SB%s" % e.user_message)
            return {"paid": False, "amount": 0, "invoice_id": invoice.id, "error": e.user_message}

    def reactivate_stripe_subscription(self, plan="premium"):
        """Reactivate a cancelled Stripe subscription by creating a new one.

        Anchors billing to the current premium_expire date so the user isn't
        double-charged. Sets up the default payment method and syncs premium history.

        Returns the new subscription ID, or None on failure.
        """
        if not self.stripe_id:
            logging.user(self.user, "~FRNo Stripe ID, cannot reactivate subscription")
            return None

        stripe.api_key = settings.STRIPE_SECRET
        stripe_customer = self.stripe_customer()
        if not stripe_customer:
            return None

        # Check if there's already an active subscription. The AI classifier usage billing sub
        # can be active alongside it but isn't a tier sub, so it doesn't count (apps/profile/models.py).
        existing_subs = stripe.Subscription.list(customer=stripe_customer.id, status="active")
        tier_subs = [sub for sub in existing_subs.data if not Profile.is_usage_billing_subscription(sub)]
        if tier_subs:
            logging.user(
                self.user,
                "~FBStripe subscription already active: ~SB%s" % tier_subs[0].id,
            )
            return tier_subs[0].id

        # Ensure default payment method is set
        payment_methods = stripe.PaymentMethod.list(customer=stripe_customer.id, type="card")
        if not payment_methods.data:
            logging.user(self.user, "~FRNo payment methods on file, cannot reactivate subscription")
            return None

        stripe.Customer.modify(
            stripe_customer.id,
            invoice_settings={"default_payment_method": payment_methods.data[0].id},
        )

        # Anchor billing to premium_expire so user isn't charged again immediately
        anchor = None
        if self.premium_expire and self.premium_expire > datetime.datetime.now():
            anchor = int(self.premium_expire.timestamp())

        try:
            sub_params = {
                "customer": stripe_customer.id,
                "items": [{"price": Profile.plan_to_stripe_price(plan)}],
                "proration_behavior": "none",
            }
            if anchor:
                sub_params["billing_cycle_anchor"] = anchor

            subscription = stripe.Subscription.create(**sub_params)
            logging.user(
                self.user,
                "~FG~BBReactivated Stripe subscription ~SB%s~SN (plan: %s, next billing: %s)"
                % (subscription.id, plan, self.premium_expire),
            )

            self.premium_renewal = True
            self.active_provider = "stripe"
            self.save()

            return subscription.id
        except stripe.error.StripeError as e:
            logging.user(self.user, "~FRFailed to reactivate Stripe subscription: ~SB%s" % str(e))
            return None

    def retrieve_stripe_ids(self):
        if not self.stripe_id or not self.user_id:
            return

        user_email = User.objects.filter(pk=self.user_id).values_list("email", flat=True).first()
        if not user_email:
            logging.debug(
                " ---> Couldn't sync Stripe IDs for deleted user_id=%s stripe_id=%s"
                % (self.user_id, self.stripe_id)
            )
            return

        stripe.api_key = settings.STRIPE_SECRET
        stripe_customer = stripe.Customer.retrieve(self.stripe_id)
        stripe_email = stripe_customer.email

        stripe_ids = set()
        for email in {stripe_email, user_email}:
            if not email:
                continue
            customers = stripe.Customer.list(email=email)
            for customer in customers:
                stripe_ids.add(customer.stripe_id)

        try:
            StripeIds.objects.filter(user_id=self.user_id).delete()
            for stripe_id in stripe_ids:
                StripeIds.objects.create(user_id=self.user_id, stripe_id=stripe_id)
        except IntegrityError:
            logging.debug(
                " ---> User disappeared while syncing Stripe IDs for user_id=%s stripe_id=%s"
                % (self.user_id, self.stripe_id)
            )

    def retrieve_paypal_ids(self):
        ipns = PayPalIPN.objects.filter(
            Q(custom=self.user.username) | Q(payer_email=self.user.email) | Q(custom=self.user.pk),
            PAYPAL_IPNS_COUNTED,
        ).order_by("-payment_date")
        if not len(ipns):
            return

        if not self.paypal_sub_id:
            self.paypal_sub_id = ipns[0].subscr_id
            # Only the field that changed, for the same concurrent webhook reason as
            # setup_premium_history (apps/profile/models.py).
            self.save(update_fields=["paypal_sub_id"])

        paypal_ids = set()
        for ipn in ipns:
            if not ipn.subscr_id:
                continue
            paypal_ids.add(ipn.subscr_id)

        seen_paypal_ids = set(p.paypal_sub_id for p in self.user.paypal_ids.all())
        for paypal_id in paypal_ids:
            if paypal_id in seen_paypal_ids:
                continue
            self.user.paypal_ids.create(paypal_sub_id=paypal_id)

    @property
    def latest_paypal_email(self):
        ipn = PayPalIPN.objects.filter(custom=self.user.username)
        if not len(ipn):
            ipn = PayPalIPN.objects.filter(payer_email=self.user.email)
        if not len(ipn):
            return

        return ipn[0].payer_email

    def update_email(self, new_email):
        from apps.social.models import MSocialProfile

        if self.user.email == new_email:
            return

        self.user.email = new_email
        self.user.save()

        sp = MSocialProfile.get_user(self.user.pk)
        sp.email = new_email
        sp.save()

        if self.stripe_id:
            stripe_customer = self.stripe_customer()
            stripe_customer.update({"email": new_email})
            stripe_customer.save()

    def stripe_customer(self):
        if self.stripe_id:
            stripe.api_key = settings.STRIPE_SECRET
            stripe_customer = stripe.Customer.retrieve(self.stripe_id)
            return stripe_customer

    def paypal_api(self):
        if self.paypal_sub_id:
            return Profile.paypal_app_api()

    @staticmethod
    def paypal_app_api():
        """PayPal's REST API with NewsBlur's own credentials, for calls about no one account in particular."""
        return paypalrestsdk.Api(
            {
                "mode": "sandbox" if settings.DEBUG else "live",
                "client_id": settings.PAYPAL_API_CLIENTID,
                "client_secret": settings.PAYPAL_API_SECRET,
            }
        )

    def _duplicate_store_receipt_reason(self, payment_provider, payment_identifier, renewal_window_days):
        """Why this store receipt should not create a payment, or None when it should.

        Store clients re-submit the same identifier in two situations that only time
        can tell apart: within days it's a duplicate (relaunch, restore, race); a
        billing period later it's the subscription's next auto-renewal. Old iOS
        clients re-send Apple's original_transaction_id for every renewal — or a
        placeholder when StoreKit gave them nothing — so a matching identifier only
        counts as a duplicate inside the renewal window (apps/profile/models.py).
        """
        now = datetime.datetime.now()
        real_identifier = payment_identifier and payment_identifier not in self.STORE_PLACEHOLDER_IDENTIFIERS
        if real_identifier:
            # A signed actual transaction is unique forever; an original ID is
            # already covered while its verified period is still active.
            verified_txn = PaymentHistory.objects.filter(
                Q(payment_identifier=payment_identifier)
                | Q(apple_original_transaction_id=payment_identifier, apple_expires_date__gt=now),
                user=self.user,
                payment_provider=payment_provider,
                apple_expires_date__isnull=False,
            ).exists()
            if verified_txn:
                return "verified txn"
            same_txn = PaymentHistory.objects.filter(
                Q(payment_identifier=payment_identifier)
                | Q(apple_original_transaction_id=payment_identifier),
                user=self.user,
                payment_provider=payment_provider,
                payment_date__gte=now - datetime.timedelta(days=renewal_window_days),
            ).exists()
            if same_txn:
                return "same txn"

        # A payment its store hasn't confirmed can't stand in the way of a real one
        recently_paid = PaymentHistory.objects.filter(
            user=self.user,
            payment_provider=payment_provider,
            payment_date__gte=now - datetime.timedelta(days=3),
            plan_before_check__isnull=True,
        ).exists()
        if recently_paid:
            return "recent"

        return None

    def activate_ios_premium(self, transaction_identifier=None, amount=36, payment_fields=None):
        with transaction.atomic():
            Profile.objects.select_for_update().filter(user=self.user).first()

            duplicate_reason = self._duplicate_store_receipt_reason(
                "ios-subscription", transaction_identifier, self.ANNUAL_RENEWAL_WINDOW_DAYS
            )
            if duplicate_reason:
                logging.user(
                    self.user,
                    "~FG~BBAlready paid iOS premium subscription (%s): $%s~FW"
                    % (duplicate_reason, transaction_identifier),
                )
                return False

            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=amount,
                payment_provider="ios-subscription",
                payment_identifier=transaction_identifier,
                **(payment_fields or {}),
            )

        self.setup_premium_history()

        if not self.is_premium:
            self.activate_premium()

        logging.user(self.user, "~FG~BBNew iOS premium subscription: $%s~FW" % amount)
        return True

    def activate_ios_archive(self, transaction_identifier=None, amount=99, payment_fields=None):
        with transaction.atomic():
            Profile.objects.select_for_update().filter(user=self.user).first()

            duplicate_reason = self._duplicate_store_receipt_reason(
                "ios-archive-subscription", transaction_identifier, self.ANNUAL_RENEWAL_WINDOW_DAYS
            )
            if duplicate_reason:
                logging.user(
                    self.user,
                    "~FG~BBAlready paid iOS archive subscription (%s): $%s~FW"
                    % (duplicate_reason, transaction_identifier),
                )
                return False

            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=amount,
                payment_provider="ios-archive-subscription",
                payment_identifier=transaction_identifier,
                **(payment_fields or {}),
            )

        self.setup_premium_history()
        # An unsigned receipt can't say what the subscription is on now: Restore Purchases resends old Archive
        # purchases under new transaction ids, and deferred purchases arrive as "in-progress". So this keeps
        # Archive Extra, and the signed notifications in apps/profile/apple_subscriptions.py move it back.
        self.activate_archive()

        logging.user(self.user, "~FG~BBNew iOS archive subscription: $%s~FW" % amount)
        return True

    def activate_ios_archive_extra(self, transaction_identifier=None, amount=159, payment_fields=None):
        with transaction.atomic():
            Profile.objects.select_for_update().filter(user=self.user).first()

            duplicate_reason = self._duplicate_store_receipt_reason(
                "ios-archive-extra-subscription", transaction_identifier, self.ANNUAL_RENEWAL_WINDOW_DAYS
            )
            if duplicate_reason:
                logging.user(
                    self.user,
                    "~FG~BBAlready paid iOS archive extra subscription (%s): $%s~FW"
                    % (duplicate_reason, transaction_identifier),
                )
                return False

            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=amount,
                payment_provider="ios-archive-extra-subscription",
                payment_identifier=transaction_identifier,
                **(payment_fields or {}),
            )

        self.setup_premium_history()
        self.activate_archive_extra()

        logging.user(self.user, "~FG~BBNew iOS archive extra subscription: $%s~FW" % amount)
        return True

    def activate_ios_pro(self, transaction_identifier=None, amount=29, payment_fields=None):
        with transaction.atomic():
            Profile.objects.select_for_update().filter(user=self.user).first()

            # iOS Premium Pro bills monthly, so its renewal window is the short one.
            duplicate_reason = self._duplicate_store_receipt_reason(
                "ios-pro-subscription", transaction_identifier, self.MONTHLY_RENEWAL_WINDOW_DAYS
            )
            if duplicate_reason:
                logging.user(
                    self.user,
                    "~FG~BBAlready paid iOS pro subscription (%s): $%s~FW"
                    % (duplicate_reason, transaction_identifier),
                )
                return False

            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=amount,
                payment_provider="ios-pro-subscription",
                payment_identifier=transaction_identifier,
                **(payment_fields or {}),
            )

        self.setup_premium_history()
        self.activate_pro()

        logging.user(self.user, "~FG~BBNew iOS pro subscription: $%s~FW" % amount)
        return True

    @staticmethod
    def android_payment(product_id):
        """The payment provider and price that a Google Play product is recorded under."""
        if product_id and "premium.archive.extra" in product_id:
            return "android-archive-extra", 159
        if product_id and "premium.archive" in product_id:
            return "android-archive", 99
        if product_id and "premium.pro" in product_id:
            return "android-pro", 299
        return "android-subscription", 36

    def activate_android_premium(self, order_id=None, product_id=None, amount=None, payment_fields=None):
        payment_provider, payment_amount = self.android_payment(product_id)
        if amount is not None:
            payment_amount = amount

        with transaction.atomic():
            Profile.objects.select_for_update().filter(user=self.user).first()

            duplicate_reason = self._duplicate_store_receipt_reason(
                payment_provider, order_id, self.ANNUAL_RENEWAL_WINDOW_DAYS
            )
            if duplicate_reason:
                logging.user(
                    self.user,
                    "~FG~BBAlready paid Android premium subscription (%s): $%s~FW"
                    % (duplicate_reason, payment_amount),
                )
                return False

            PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime.now(),
                payment_amount=payment_amount,
                payment_provider=payment_provider,
                payment_identifier=order_id,
                **(payment_fields or {}),
            )

        self.setup_premium_history()

        if product_id and "premium.pro" in product_id:
            self.activate_pro()
        elif product_id and "premium.archive.extra" in product_id:
            self.activate_archive_extra()
        elif product_id and "premium.archive" in product_id:
            # Keeps Archive Extra. A move back to plain Archive needs Google's own subscription record, which
            # handle_google_play_notification in apps/profile/views.py checks.
            self.activate_archive()
        elif not self.is_premium:
            self.activate_premium()

        logging.user(
            self.user,
            "~FG~BBNew Android premium subscription: $%s (%s)~FW" % (payment_amount, product_id),
        )
        return True

    @classmethod
    def clear_dead_spammers(self, days=30, confirm=False):
        users = User.objects.filter(
            date_joined__gte=datetime.datetime.now() - datetime.timedelta(days=days)
        ).order_by("-date_joined")
        usernames = set()
        numerics = re.compile(r"[0-9]+")
        for user in users:
            opens = UserSubscription.objects.filter(user=user).aggregate(sum=Sum("feed_opens"))["sum"]
            reads = RUserStory.read_story_count(user.pk)
            has_numbers = numerics.search(user.username)

            try:
                has_profile = user.profile.last_seen_ip
            except Profile.DoesNotExist:
                usernames.add(user.username)
                print(
                    " ---> Missing profile: %-20s %-30s %-6s %-6s" % (user.username, user.email, opens, reads)
                )
                continue

            if opens is None and not reads and has_numbers:
                usernames.add(user.username)
                print(" ---> Numerics: %-20s %-30s %-6s %-6s" % (user.username, user.email, opens, reads))
            elif not has_profile:
                usernames.add(user.username)
                print(" ---> No IP: %-20s %-30s %-6s %-6s" % (user.username, user.email, opens, reads))

        if not confirm:
            return usernames

        for username in usernames:
            try:
                u = User.objects.get(username=username)
            except User.DoesNotExist:
                continue
            u.profile.delete_user(confirm=True)

        RNewUserQueue.user_count()
        RNewUserQueue.activate_all()

    @classmethod
    def count_feed_subscribers(self, feed_id=None, user_id=None, verbose=True):
        SUBSCRIBER_EXPIRE = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)
        r = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        entire_feed_counted = False

        if verbose:
            feed = Feed.get_by_id(feed_id)
            logging.debug(
                "   ---> [%-30s] ~SN~FBCounting subscribers for feed:~SB~FM%s~SN~FB user:~SB~FM%s"
                % (feed.log_title[:30], feed_id, user_id)
            )

        if feed_id:
            feed_ids = [feed_id]
        elif user_id:
            feed_ids = [
                us["feed_id"]
                for us in UserSubscription.objects.filter(user=user_id, active=True).values("feed_id")
            ]
        else:
            assert False, "feed_id or user_id required"

        if feed_id and not user_id:
            entire_feed_counted = True

        for feed_id in feed_ids:
            total = 0
            premium = 0
            active = 0
            active_premium = 0
            archive = 0
            pro = 0
            key = "s:%s" % feed_id
            premium_key = "sp:%s" % feed_id
            archive_key = "sarchive:%s" % feed_id
            pro_key = "spro:%s" % feed_id

            if user_id:
                active = UserSubscription.objects.get(feed_id=feed_id, user_id=user_id).only("active").active
                user_active_feeds = dict([(user_id, active)])
            else:
                user_active_feeds = dict(
                    [
                        (us.user_id, us.active)
                        for us in UserSubscription.objects.filter(feed_id=feed_id).only("user", "active")
                    ]
                )
            profiles = Profile.objects.filter(user_id__in=list(user_active_feeds.keys())).values(
                "user_id", "last_seen_on", "is_premium", "is_archive", "is_pro"
            )
            feed = Feed.get_by_id(feed_id)

            if entire_feed_counted:
                pipeline = r.pipeline()
                pipeline.delete(key)
                pipeline.delete(premium_key)
                pipeline.delete(archive_key)
                pipeline.delete(pro_key)
                pipeline.execute()

            for profiles_group in chunks(profiles, 20):
                pipeline = r.pipeline()
                for profile in profiles_group:
                    last_seen_on = int(profile["last_seen_on"].strftime("%s"))
                    muted_feed = not bool(user_active_feeds[profile["user_id"]])
                    if muted_feed:
                        last_seen_on = 0
                    pipeline.zadd(key, {profile["user_id"]: last_seen_on})
                    total += 1
                    if profile["is_premium"]:
                        pipeline.zadd(premium_key, {profile["user_id"]: last_seen_on})
                        premium += 1
                    else:
                        pipeline.zrem(premium_key, profile["user_id"])
                    if profile["is_archive"]:
                        pipeline.zadd(archive_key, {profile["user_id"]: last_seen_on})
                        archive += 1
                    else:
                        pipeline.zrem(archive_key, profile["user_id"])
                    if profile["is_pro"]:
                        pipeline.zadd(pro_key, {profile["user_id"]: last_seen_on})
                        pro += 1
                    else:
                        pipeline.zrem(pro_key, profile["user_id"])
                    if profile["last_seen_on"] > SUBSCRIBER_EXPIRE and not muted_feed:
                        active += 1
                        if profile["is_premium"]:
                            active_premium += 1

                pipeline.execute()

            if entire_feed_counted:
                now = int(datetime.datetime.now().strftime("%s"))
                r.zadd(key, {-1: now})
                r.expire(key, settings.SUBSCRIBER_EXPIRE * 24 * 60 * 60)
                r.zadd(premium_key, {-1: now})
                r.expire(premium_key, settings.SUBSCRIBER_EXPIRE * 24 * 60 * 60)
                r.zadd(archive_key, {-1: now})
                r.expire(archive_key, settings.SUBSCRIBER_EXPIRE * 24 * 60 * 60)
                r.zadd(pro_key, {-1: now})
                r.expire(pro_key, settings.SUBSCRIBER_EXPIRE * 24 * 60 * 60)

            logging.info(
                "   ---> [%-30s] ~SN~FBCounting subscribers, storing in ~SBredis~SN: ~FMt:~SB~FM%s~SN a:~SB%s~SN p:~SB%s~SN ap:~SB%s~SN archive:~SB%s~SN pro:~SB%s"
                % (feed.log_title[:30], total, active, premium, active_premium, archive, pro)
            )

    @classmethod
    def count_all_feed_subscribers_for_user(self, user):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        if not isinstance(user, User):
            user = User.objects.get(pk=user)

        active_feed_ids = [
            us["feed_id"]
            for us in UserSubscription.objects.filter(user=user.pk, active=True).values("feed_id")
        ]
        muted_feed_ids = [
            us["feed_id"]
            for us in UserSubscription.objects.filter(user=user.pk, active=False).values("feed_id")
        ]
        logging.user(
            user,
            "~SN~FBRefreshing user last_login_on for ~SB%s~SN/~SB%s subscriptions~SN"
            % (len(active_feed_ids), len(muted_feed_ids)),
        )
        for feed_ids in [active_feed_ids, muted_feed_ids]:
            for feeds_group in chunks(feed_ids, 200):
                pipeline = r.pipeline()
                for feed_id in feeds_group:
                    key = "s:%s" % feed_id
                    premium_key = "sp:%s" % feed_id
                    archive_key = "sarchive:%s" % feed_id
                    pro_key = "spro:%s" % feed_id

                    last_seen_on = int(user.profile.last_seen_on.strftime("%s"))
                    if feed_ids is muted_feed_ids:
                        last_seen_on = 0
                    pipeline.zadd(key, {user.pk: last_seen_on})
                    if user.profile.is_premium:
                        pipeline.zadd(premium_key, {user.pk: last_seen_on})
                    else:
                        pipeline.zrem(premium_key, user.pk)
                    if user.profile.is_archive:
                        pipeline.zadd(archive_key, {user.pk: last_seen_on})
                    else:
                        pipeline.zrem(archive_key, user.pk)
                    if user.profile.is_pro:
                        pipeline.zadd(pro_key, {user.pk: last_seen_on})
                    else:
                        pipeline.zrem(pro_key, user.pk)
                pipeline.execute()

    @in_account_language
    def send_new_user_email(self):
        if not self.user.email or not self.send_emails:
            return

        user = self.user
        text = render_to_string("mail/email_new_account.txt", locals())
        html = render_to_string("mail/email_new_account.xhtml", locals())
        subject = gettext("Welcome to NewsBlur, %(username)s") % {"username": self.user.username}
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for new user: %s" % self.user.email)

    @in_account_language
    def send_opml_export_email(self, reason=None, force=False):
        if not self.user.email:
            return

        emails_sent = MSentEmail.objects.filter(receiver_user_id=self.user.pk, email_type="opml_export")
        day_ago = datetime.datetime.now() - datetime.timedelta(days=1)
        for email in emails_sent:
            if email.date_sent > day_ago and not force:
                logging.user(self.user, "~SN~FMNot sending opml export email, already sent today.")
                return

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="opml_export")

        exporter = OPMLExporter(self.user)
        opml = exporter.process()

        params = {
            "feed_count": UserSubscription.objects.filter(user=self.user).count(),
            "reason": reason,
        }
        user = self.user
        text = render_to_string("mail/email_opml_export.txt", params)
        html = render_to_string("mail/email_opml_export.xhtml", params)
        subject = gettext("Backup OPML file of your NewsBlur sites")
        filename = "NewsBlur Subscriptions - %s.xml" % datetime.datetime.now().strftime("%Y-%m-%d")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.attach(filename, opml, "text/xml")
        msg.send()

        from apps.social.models import MActivity

        MActivity.new_opml_export(user_id=self.user.pk, count=exporter.feed_count, automated=True)

        logging.user(self.user, "~BB~FM~SBSending OPML backup email to: %s" % self.user.email)

    @in_account_language
    def send_first_share_to_blurblog_email(self, force=False):
        from apps.social.models import MSharedStory, MSocialProfile

        if not self.user.email:
            return

        params = dict(receiver_user_id=self.user.pk, email_type="first_share")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        social_profile = MSocialProfile.objects.get(user_id=self.user.pk)
        params = {
            "shared_stories": MSharedStory.objects.filter(user_id=self.user.pk).count(),
            "blurblog_url": social_profile.blurblog_url,
            "blurblog_rss": social_profile.blurblog_rss,
        }
        user = self.user
        text = render_to_string("mail/email_first_share_to_blurblog.txt", params)
        html = render_to_string("mail/email_first_share_to_blurblog.xhtml", params)
        subject = gettext("Your shared stories on NewsBlur are available on your Blurblog")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending first share to blurblog email to: %s" % self.user.email)

    @in_account_language
    def send_ai_credits_paused_email(self, reason):
        """Tell the reader their AI filters stopped scoring stories for the rest of the month.

        models.py: reason is "credits" when the plan's monthly AI credits ran out without usage
        billing, or "limit" when usage billing reached the reader's monthly limit. Sent at most
        once a month for each, by apps/analyzer/ai_credits.py spend.
        """
        from apps.analyzer import ai_credits

        if not self.user.email or not self.send_emails:
            logging.user(self.user, "~FM~SB~FRNot~FM sending AI credits paused email: no email")
            return

        credits = ai_credits.state(self)
        forecast = credits["forecast"] or {}
        included = int(credits["included"])
        forecast_credits = int(math.ceil(forecast.get("credits") or credits["used"]))
        data = dict(
            user=self.user,
            reason=reason,
            included=included,
            included_display=localized_number(included),
            resets_on=datetime.datetime.strptime(credits["resets_on"], "%Y-%m-%d"),
            monthly_limit="%.2f" % (credits["monthly_limit"] or 0),
            forecast_credits=forecast_credits,
            forecast_credits_display=localized_number(forecast_credits),
            forecast_overage="%.2f" % forecast.get("overage_usd", 0),
        )
        text = render_to_string("mail/email_ai_credits_paused.txt", data)
        html = render_to_string("mail/email_ai_credits_paused.xhtml", data)
        if reason == "limit":
            subject = gettext("Your natural language classifiers reached your monthly limit")
        else:
            subject = gettext("Your natural language classifiers used this month's credits")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (self.user, self.user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="ai_credits_paused_%s" % reason)
        logging.user(self.user, "~BB~FM~SBSending credits paused email (%s): %s" % (reason, self.user.email))

    @in_account_language
    def send_new_premium_email(self, force=False):
        if not self.user.email or not self.send_emails:
            return

        params = dict(receiver_user_id=self.user.pk, email_type="new_premium")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        user = self.user
        text = render_to_string("mail/email_new_premium.txt", locals())
        html = render_to_string("mail/email_new_premium.xhtml", locals())
        subject = gettext("Thank you for subscribing to NewsBlur Premium!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for new premium: %s" % self.user.email)

    @in_account_language
    def send_new_premium_archive_email(self, total_story_count, pre_archive_count, force=False):
        if not self.user.email:
            return

        params = dict(receiver_user_id=self.user.pk, email_type="new_premium_archive")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                logging.user(
                    self.user,
                    "~BB~FMNot ~SBSending email for new premium archive: %s (%s to %s stories)"
                    % (self.user.email, pre_archive_count, total_story_count),
                )
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)
        feed_count = UserSubscription.objects.filter(user=self.user).count()
        user = self.user
        text = render_to_string("mail/email_new_premium_archive.txt", locals())
        html = render_to_string("mail/email_new_premium_archive.xhtml", locals())
        if total_story_count > pre_archive_count:
            subject = ngettext(
                "NewsBlur archive backfill is complete: from %(before)s to %(after)s story",
                "NewsBlur archive backfill is complete: from %(before)s to %(after)s stories",
                total_story_count,
            ) % {"before": localized_number(pre_archive_count), "after": localized_number(total_story_count)}
        else:
            subject = ngettext(
                "NewsBlur archive backfill is complete: %(count)s story",
                "NewsBlur archive backfill is complete: %(count)s stories",
                total_story_count,
            ) % {"count": localized_number(total_story_count)}
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending email for new premium archive: %s (%s to %s stories)"
            % (self.user.email, pre_archive_count, total_story_count),
        )

    @in_account_language
    def send_new_premium_pro_email(self, force=False):
        if not self.user.email or not self.send_emails:
            return

        params = dict(receiver_user_id=self.user.pk, email_type="new_premium_pro")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        user = self.user
        text = render_to_string("mail/email_new_premium_pro.txt", locals())
        html = render_to_string("mail/email_new_premium_pro.xhtml", locals())
        subject = gettext("Thanks for subscribing to NewsBlur Premium Pro!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for new premium pro: %s" % self.user.email)

    def send_staff_premium_upgrade_email(self, tier, previous_tier):
        from apps.social.models import MSharedStory, MSocialProfile

        user = self.user

        # Account age
        date_joined_naive = (
            user.date_joined.replace(tzinfo=None) if user.date_joined.tzinfo else user.date_joined
        )
        account_age_days = (datetime.datetime.now() - date_joined_naive).days
        if account_age_days >= 365:
            years = account_age_days // 365
            months = (account_age_days % 365) // 30
            account_age = (
                f"{years} year{'s' if years != 1 else ''}, {months} month{'s' if months != 1 else ''}"
            )
        elif account_age_days >= 30:
            months = account_age_days // 30
            account_age = f"{months} month{'s' if months != 1 else ''}"
        else:
            account_age = f"{account_age_days} day{'s' if account_age_days != 1 else ''}"

        # Feed stats
        subs = UserSubscription.objects.filter(user=user)
        feed_count = subs.count()
        active_feed_count = subs.filter(active=True).count()
        feed_opens = subs.aggregate(sum=Sum("feed_opens"))["sum"] or 0

        # Story stats
        stories_read = RUserStory.read_story_count(user.pk)
        starred_count = MStarredStory.objects.filter(user_id=user.pk).count()
        shared_count = MSharedStory.objects.filter(user_id=user.pk).count()

        # Listen stats (apps/listen/models.py): wall-clock minutes spent hearing stories read aloud
        listen_minutes_week = MListenDaily.minutes_listened(user.pk, days=7)
        listen_minutes_total = MListenDaily.minutes_listened(user.pk)

        # Social stats
        following_count = 0
        follower_count = 0
        try:
            social_profile = MSocialProfile.objects.get(user_id=user.pk)
            following_count = social_profile.following_count
            follower_count = social_profile.follower_count
        except MSocialProfile.DoesNotExist:
            pass

        # Payment history
        payments = PaymentHistory.objects.filter(user=user).exclude(sandbox=True)
        payment_count = payments.count()
        total_paid = sum(p.payment_amount for p in payments if not p.refunded)
        first_payment = payments.order_by("payment_date").first()
        first_payment_date = first_payment.payment_date if first_payment else None
        latest_payments = list(payments[:5])

        # Trial history
        trial = MPremiumTrial.objects.filter(user_id=user.pk).first()
        if trial:
            trial_entry = {
                "payment_date": trial.start_date,
                "payment_amount": 0,
                "payment_provider": "trial",
                "refunded": False,
                "is_trial": True,
                "trial_end": trial.end_date,
            }
            latest_payments.append(trial_entry)
            latest_payments.sort(
                key=lambda p: p.payment_date if hasattr(p, "payment_date") else p["payment_date"],
                reverse=True,
            )

        # Tier display
        tier_names = {
            "premium": "Premium",
            "archive": "Premium Archive",
            "archive_extra": "Premium Archive Extra",
            "pro": "Premium Pro",
            "team": "Premium Team",
            "team_enterprise": "Premium Team Enterprise",
        }
        previous_tier_names = {
            "free": "Free",
            "trial": "Trial",
            "premium": "Premium",
            "archive": "Premium Archive",
            "archive_extra": "Premium Archive Extra",
            "pro": "Premium Pro",
        }
        tier_display = tier_names.get(tier, tier)
        previous_tier_display = previous_tier_names.get(previous_tier, previous_tier)
        transition_label = f"{previous_tier_display} \u2192 {tier_display}"

        # Tier header colors
        tier_colors = {
            "premium": "#5ba4e5",
            "archive": "#2d5273",
            "archive_extra": "#2d5273",
            "pro": "#912d8d",
        }
        header_color = tier_colors.get(tier, "#5ba4e5")

        data = {
            "user": user,
            "tier": tier,
            "tier_display": tier_display,
            "previous_tier": previous_tier,
            "previous_tier_display": previous_tier_display,
            "transition_label": transition_label,
            "header_color": header_color,
            "account_age": account_age,
            "date_joined": user.date_joined,
            "feed_count": feed_count,
            "active_feed_count": active_feed_count,
            "feed_opens": feed_opens,
            "stories_read": stories_read,
            "listen_minutes_week": listen_minutes_week,
            "listen_minutes_total": listen_minutes_total,
            "starred_count": starred_count,
            "shared_count": shared_count,
            "following_count": following_count,
            "follower_count": follower_count,
            "payment_count": payment_count,
            "total_paid": total_paid,
            "first_payment_date": first_payment_date,
            "latest_payments": latest_payments,
            "stripe_id": self.stripe_id,
            "paypal_sub_id": self.paypal_sub_id,
            "email": user.email,
            "last_seen": self.last_seen_on,
            "premium_expire": self.premium_expire,
            "premium_renewal": self.premium_renewal,
        }

        text = render_to_string("mail/email_staff_premium_upgrade.txt", data)
        html = render_to_string("mail/email_staff_premium_upgrade.xhtml", data)
        subject = f"[Staff] {transition_label}: {user.username} ({feed_count:,} feeds, ${total_paid} paid)"
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.SERVER_EMAIL,
            to=["%s <%s>" % (name, email) for name, email in settings.ADMINS],
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending staff premium upgrade email: %s (%s)" % (transition_label, self.user.email),
        )

    def send_staff_pricing_would_cancel_email(self, old_amount=None, next_billing=None):
        """Shadow-mode staff notification for the pricing migration. Instead of actually cancelling a
        non-approving PayPal subscriber, email staff that we WOULD have cancelled them, with their
        full payment history, so we can verify targeting and volume before enabling real
        cancellations. Models on send_staff_premium_upgrade_email (apps/profile/models.py)."""
        user = self.user
        if old_amount is None:
            old_amount = self.latest_premium_payment_amount()

        date_joined_naive = (
            user.date_joined.replace(tzinfo=None) if user.date_joined.tzinfo else user.date_joined
        )
        account_age_days = (datetime.datetime.now() - date_joined_naive).days

        # Full payment history is the key thing to eyeball before we ever cancel anyone.
        payments = list(
            PaymentHistory.objects.filter(user=user).exclude(sandbox=True).order_by("-payment_date")
        )
        payment_count = len(payments)
        total_paid = sum(p.payment_amount for p in payments if not p.refunded)
        first_payment_date = payments[-1].payment_date if payments else None

        data = {
            "user": user,
            "email": user.email,
            "old_amount": old_amount,
            "new_amount": 36,
            "account_age_days": account_age_days,
            "date_joined": user.date_joined,
            "last_seen": self.last_seen_on,
            "paypal_sub_id": self.paypal_sub_id,
            "premium_expire": self.premium_expire,
            "premium_renewal": self.premium_renewal,
            "next_billing": next_billing,
            "payment_count": payment_count,
            "total_paid": total_paid,
            "first_payment_date": first_payment_date,
            "payments": payments,
        }
        text = render_to_string("mail/email_staff_pricing_would_cancel.txt", data)
        html = render_to_string("mail/email_staff_pricing_would_cancel.xhtml", data)
        subject = "[Staff] WOULD CANCEL PayPal: %s ($%s/yr, %s payment%s, $%s paid)" % (
            user.username,
            old_amount,
            payment_count,
            "s" if payment_count != 1 else "",
            total_paid,
        )
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.SERVER_EMAIL,
            to=["%s <%s>" % (name, email) for name, email in settings.ADMINS],
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending staff WOULD-CANCEL email: %s ($%s/yr)" % (user.username, old_amount),
        )

    @in_account_language
    def send_forgot_password_email(self, email=None, to=None):
        """to: the confirmed personal email a former teammate added (apps/team/sso_recovery.py reset_address), which
        the reset goes to instead of the account's email, and which no log line names."""
        if not self.user.email and not email and not to:
            print("Please provide an email address.")
            return

        if not self.user.email and email:
            self.user.email = email
            self.user.save()

        user = self.user
        text = render_to_string("mail/email_forgot_password.txt", locals())
        html = render_to_string("mail/email_forgot_password.xhtml", locals())
        subject = gettext("Forgot your password on NewsBlur?")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, to or user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        if to:
            logging.user(
                self.user, "~BB~FM~SBSending email for forgotten password to the personal email added"
            )
        else:
            logging.user(self.user, "~BB~FM~SBSending email for forgotten password: %s" % self.user.email)

    @in_account_language
    def send_new_user_queue_email(self, force=False):
        if not self.user.email:
            print("Please provide an email address.")
            return

        params = dict(receiver_user_id=self.user.pk, email_type="new_user_queue")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        user = self.user
        text = render_to_string("mail/email_new_user_queue.txt", locals())
        html = render_to_string("mail/email_new_user_queue.xhtml", locals())
        subject = gettext("Your free account is now ready to go on NewsBlur")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for new user queue: %s" % self.user.email)

    @in_account_language
    def send_upload_opml_finished_email(self, feed_count):
        if not self.user.email:
            print("Please provide an email address.")
            return

        user = self.user
        text = render_to_string("mail/email_upload_opml_finished.txt", locals())
        html = render_to_string("mail/email_upload_opml_finished.xhtml", locals())
        subject = gettext("Your OPML upload is complete. Get going with NewsBlur!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for OPML upload: %s" % self.user.email)

    @in_account_language
    def send_import_reader_finished_email(self, feed_count):
        if not self.user.email:
            print("Please provide an email address.")
            return

        user = self.user
        text = render_to_string("mail/email_import_reader_finished.txt", locals())
        html = render_to_string("mail/email_import_reader_finished.xhtml", locals())
        subject = gettext("Your Google Reader import is complete. Get going with NewsBlur!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending email for Google Reader import: %s" % self.user.email)

    @in_account_language
    def send_import_reader_starred_finished_email(self, feed_count, starred_count):
        if not self.user.email:
            print("Please provide an email address.")
            return

        user = self.user
        text = render_to_string("mail/email_import_reader_starred_finished.txt", locals())
        html = render_to_string("mail/email_import_reader_starred_finished.xhtml", locals())
        subject = gettext("Your Google Reader starred stories import is complete. Get going with NewsBlur!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user, "~BB~FM~SBSending email for Google Reader starred stories import: %s" % self.user.email
        )

    def send_launch_social_email(self, force=False):
        if not self.user.email or not self.send_emails:
            logging.user(
                self.user,
                "~FM~SB~FRNot~FM sending launch social email for user, %s: %s"
                % (self.user.email and "opt-out: " or "blank", self.user.email),
            )
            return

        params = dict(receiver_user_id=self.user.pk, email_type="launch_social")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                logging.user(
                    self.user,
                    "~FM~SB~FRNot~FM sending launch social email for user, sent already: %s"
                    % self.user.email,
                )
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        delta = datetime.datetime.now() - self.last_seen_on
        months_ago = delta.days / 30
        user = self.user
        data = dict(user=user, months_ago=months_ago)
        text = render_to_string("mail/email_launch_social.txt", data)
        html = render_to_string("mail/email_launch_social.xhtml", data)
        subject = "NewsBlur is now a social news reader"
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending launch social email for user: %s months, %s" % (months_ago, self.user.email),
        )

    def send_launch_turntouch_email(self, force=False):
        if not self.user.email or not self.send_emails:
            logging.user(
                self.user,
                "~FM~SB~FRNot~FM sending launch TT email for user, %s: %s"
                % (self.user.email and "opt-out: " or "blank", self.user.email),
            )
            return

        params = dict(receiver_user_id=self.user.pk, email_type="launch_turntouch")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                logging.user(
                    self.user,
                    "~FM~SB~FRNot~FM sending launch social email for user, sent already: %s"
                    % self.user.email,
                )
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        delta = datetime.datetime.now() - self.last_seen_on
        months_ago = delta.days / 30
        user = self.user
        data = dict(user=user, months_ago=months_ago)
        text = render_to_string("mail/email_launch_turntouch.txt", data)
        html = render_to_string("mail/email_launch_turntouch.xhtml", data)
        subject = "Introducing Turn Touch for NewsBlur"
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending launch TT email for user: %s months, %s" % (months_ago, self.user.email),
        )

    def send_launch_turntouch_end_email(self, force=False):
        if not self.user.email or not self.send_emails:
            logging.user(
                self.user,
                "~FM~SB~FRNot~FM sending launch TT end email for user, %s: %s"
                % (self.user.email and "opt-out: " or "blank", self.user.email),
            )
            return

        params = dict(receiver_user_id=self.user.pk, email_type="launch_turntouch_end")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                # Return if email already sent
                logging.user(
                    self.user,
                    "~FM~SB~FRNot~FM sending launch TT end email for user, sent already: %s"
                    % self.user.email,
                )
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        delta = datetime.datetime.now() - self.last_seen_on
        months_ago = delta.days / 30
        user = self.user
        data = dict(user=user, months_ago=months_ago)
        text = render_to_string("mail/email_launch_turntouch_end.txt", data)
        html = render_to_string("mail/email_launch_turntouch_end.xhtml", data)
        subject = "Last day to back Turn Touch: NewsBlur's beautiful remote"
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(
            self.user,
            "~BB~FM~SBSending launch TT end email for user: %s months, %s" % (months_ago, self.user.email),
        )

    def grace_period_email_sent(self, force=False):
        # Suppress duplicate grace emails for the *current* expiration cycle only.
        # Window is anchored to premium_expire (or now if missing) minus 180 days,
        # so a grace email sent for a previous year's expiration won't block the
        # email for this year's expiration, while still leaving plenty of margin
        # against same-cycle duplicates. apps/profile/models.py
        emails_sent = MSentEmail.objects.filter(
            receiver_user_id=self.user.pk, email_type="premium_expire_grace"
        )
        anchor = self.premium_expire or datetime.datetime.now()
        cycle_start = anchor - datetime.timedelta(days=180)
        for email in emails_sent:
            if email.date_sent > cycle_start and not force:
                logging.user(self.user, "~SN~FMNot sending premium expire grace email, already sent before.")
                return True

    @in_account_language
    def send_premium_expire_grace_period_email(self, force=False):
        if not self.user.email:
            logging.user(
                self.user, "~FM~SB~FRNot~FM~SN sending premium expire grace for user: %s" % (self.user)
            )
            return

        if self.grace_period_email_sent(force=force):
            return

        if self.premium_expire and self.premium_expire < datetime.datetime.now():
            self.premium_expire = datetime.datetime.now()
        self.save()

        delta = datetime.datetime.now() - self.last_seen_on
        months_ago = round(delta.days / 30)
        user = self.user
        data = dict(
            user=user,
            months_ago=months_ago,
            pricing_cancellation=self.pricing_migration_paypal_cancellation(),
        )
        text = render_to_string("mail/email_premium_expire_grace.txt", data)
        html = render_to_string("mail/email_premium_expire_grace.xhtml", data)
        subject = gettext("Your premium account on NewsBlur has one more month!")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="premium_expire_grace")
        logging.user(
            self.user,
            "~BB~FM~SBSending premium expire grace email for user: %s months, %s"
            % (months_ago, self.user.email),
        )

    @in_account_language
    def send_premium_expire_email(self, force=False):
        if not self.user.email:
            logging.user(self.user, "~FM~SB~FRNot~FM sending premium expire for user: %s" % (self.user))
            return

        emails_sent = MSentEmail.objects.filter(receiver_user_id=self.user.pk, email_type="premium_expire")
        day_ago = datetime.datetime.now() - datetime.timedelta(days=360)
        for email in emails_sent:
            if email.date_sent > day_ago and not force:
                logging.user(self.user, "~FM~SBNot sending premium expire email, already sent before.")
                return

        delta = datetime.datetime.now() - self.last_seen_on
        months_ago = round(delta.days / 30)
        user = self.user
        data = dict(
            user=user,
            months_ago=months_ago,
            pricing_cancellation=self.pricing_migration_paypal_cancellation(),
        )
        text = render_to_string("mail/email_premium_expire.txt", data)
        html = render_to_string("mail/email_premium_expire.xhtml", data)
        subject = gettext("Your premium account on NewsBlur has expired")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="premium_expire")
        logging.user(
            self.user,
            "~BB~FM~SBSending premium expire email for user: %s months, %s" % (months_ago, self.user.email),
        )

    @in_account_language
    def send_premium_trial_welcome_email(self, force=False):
        """Send welcome email for new premium trial users."""
        if not self.user.email or not self.send_emails:
            logging.user(self.user, "~FM~SBNot sending trial welcome - no email or send_emails disabled")
            return

        params = dict(receiver_user_id=self.user.pk, email_type="premium_trial_welcome")
        try:
            MSentEmail.objects.get(**params)
            if not force:
                return
        except MSentEmail.DoesNotExist:
            MSentEmail.objects.create(**params)

        user = self.user
        days_remaining = self.trial_days_remaining or 30
        data = dict(user=user, days_remaining=days_remaining)
        text = render_to_string("mail/email_premium_trial_welcome.txt", data)
        html = render_to_string("mail/email_premium_trial_welcome.xhtml", data)
        subject = gettext("Welcome to NewsBlur! Your 30-day premium trial has started")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        logging.user(self.user, "~BB~FM~SBSending trial welcome email: %s" % self.user.email)

    @in_account_language
    def send_premium_trial_expire_email(self, force=False):
        """Send email when premium trial expires."""
        if not self.user.email:
            logging.user(self.user, "~FM~SB~FRNot~FM sending trial expire for user: %s" % (self.user))
            return

        emails_sent = MSentEmail.objects.filter(
            receiver_user_id=self.user.pk, email_type="premium_trial_expire"
        )
        day_ago = datetime.datetime.now() - datetime.timedelta(days=360)
        for email in emails_sent:
            if email.date_sent > day_ago and not force:
                logging.user(self.user, "~FM~SBNot sending trial expire email, already sent before.")
                return

        user = self.user
        data = dict(user=user)
        text = render_to_string("mail/email_premium_trial_expire.txt", data)
        html = render_to_string("mail/email_premium_trial_expire.xhtml", data)
        subject = gettext("Your 30-day NewsBlur premium trial has ended")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="premium_trial_expire")
        logging.user(self.user, "~BB~FM~SBSending trial expire email for: %s" % self.user.email)

    def _team_renewal_rates(self):
        """(base cents, teammate cents) of the team this account owns, for its renewal notice: the base of the month
        its renewal starts and the teammate rate of the month it ends, at the rates in force for each month
        (apps/team/rates.py), for the plan the team is on."""
        team = Team.objects.filter(owner_id=self.user_id).first()
        renews_at = self.premium_expire.timestamp() if self.premium_expire else team_months.now_unix()
        base = rates_in_force(team, team_months.month_start(renews_at)).of(team.plan)
        teammate = rates_in_force(team, team_months.month_start(team_months.now_unix())).of(team.plan)
        return base.base_cents, teammate.teammate_cents

    @in_account_language
    def send_premium_renewal_notice_email(self, force=False):
        if not self.user.email:
            logging.user(
                self.user,
                "~FM~SB~FRNot~FM sending renewal notice for user: %s" % (self.user),
            )
            return

        emails_sent = MSentEmail.objects.filter(
            receiver_user_id=self.user.pk, email_type="premium_renewal_notice"
        )
        day_ago = datetime.datetime.now() - datetime.timedelta(days=300)
        for email in emails_sent:
            if email.date_sent > day_ago and not force:
                logging.user(
                    self.user,
                    "~FM~SBNot sending renewal notice email, already sent recently.",
                )
                return

        # Plan names reuse the pricing pages' translations (templates/static/pricing_*.xhtml).
        # A team owner's plan is the team's (apps/team/models.py team_plan_fields), which renews
        # on the 1st with the new month's base and this month's teammates (apps/team/rates.py).
        team = self.team_fields
        team_plan = team["team_plan"] if team["team_role"] == "owner" else None
        if team_plan in ("team", "team_enterprise"):
            tier_name = (
                gettext("Premium Team Enterprise")
                if team_plan == "team_enterprise"
                else gettext("Premium Team")
            )
            base_cents, teammate_cents = self._team_renewal_rates()
            amount = gettext(
                "$%(base)s for the next month, plus $%(teammate)s for each other teammate who reads a story "
                "this month"
            ) % {"base": rates_dollars(base_cents), "teammate": rates_dollars(teammate_cents)}
        elif self.is_pro:
            tier_name = gettext("Premium Pro")
            amount = gettext("$29/month")
        elif self.is_archive:
            tier_name = gettext("Premium Archive")
            amount = gettext("$99/year")
        else:
            tier_name = gettext("Premium")
            amount = gettext("$36/year")

        user = self.user
        renewal_date = self.premium_expire
        data = dict(
            user=user,
            renewal_date=renewal_date,
            tier_name=tier_name,
            amount=amount,
            is_pro=self.is_pro,
            is_archive=self.is_archive,
        )
        text = render_to_string("mail/email_premium_renewal_notice.txt", data)
        html = render_to_string("mail/email_premium_renewal_notice.xhtml", data)
        subject = gettext("Your %(tier_name)s subscription renews soon") % {"tier_name": tier_name}
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
            to=["%s <%s>" % (user, user.email)],
            headers=self.email_unsubscribe_headers(),
        )
        msg.attach_alternative(html, "text/html")
        msg.send()

        MSentEmail.record(receiver_user_id=self.user.pk, email_type="premium_renewal_notice")
        logging.user(
            self.user,
            "~BB~FM~SBSending renewal notice email for %s: %s" % (tier_name, self.user.email),
        )

    def latest_premium_payment_amount(self):
        """Most recent real (non-refunded, positive) payment amount, or None. Used to identify
        grandfathered $12/$24 subscribers (apps/profile/models.py)."""
        payment = (
            PaymentHistory.objects.filter(user=self.user, payment_amount__gt=0)
            .exclude(refunded=True)
            .exclude(sandbox=True)
            .order_by("-payment_date")
            .first()
        )
        return payment.payment_amount if payment else None

    @in_account_language
    def send_premium_pricing_upgrade_email(
        self,
        old_amount=None,
        renewal_date=None,
        approval_url=None,
        variant=None,
        force=False,
        preview=False,
        paypal_cancelled=False,
    ):
        """Email a grandfathered premium subscriber before their renewal moves to $36. Stripe
        users get the "automatic" variant; PayPal users get the "approve the new rate" variant
        with a one-click approval link when PayPal provides one. Legacy PayPal subscriptions that
        cannot be revised use the same PayPal template with cancellation/resubscribe copy. In
        preview mode, both variants are sent (with sample data) and nothing is recorded, so it is
        safe to show to a test user."""
        if not self.user.email:
            logging.user(
                self.user, "~FM~SB~FRNot~FM sending pricing upgrade email (no email): %s" % self.user
            )
            return

        if old_amount is None:
            old_amount = self.latest_premium_payment_amount()
        if renewal_date is None:
            renewal_date = self.premium_expire or (datetime.datetime.now() + datetime.timedelta(days=2))

        if preview:
            variants = ["stripe", "paypal"]
        else:
            if not variant:
                variant = "paypal" if self.active_provider == "paypal" else "stripe"
            variants = [variant]
            if (
                not force
                and MSentEmail.objects.filter(
                    receiver_user_id=self.user.pk, email_type="premium_pricing_upgrade"
                ).count()
            ):
                logging.user(self.user, "~FMNot sending pricing upgrade email, already sent.")
                return

        user = self.user
        for v in variants:
            v_approval_url = approval_url
            if v == "paypal" and not v_approval_url:
                if preview:
                    v_approval_url = "https://www.paypal.com/"
                elif not paypal_cancelled:
                    logging.user(self.user, "~FRNo PayPal approval URL for pricing upgrade email, skipping")
                    continue
            resubscribe_url = "https://newsblur.com/?next=premium"
            data = dict(
                user=user,
                old_amount=old_amount,
                new_amount=36,
                renewal_date=renewal_date,
                approval_url=v_approval_url,
                paypal_cancelled=paypal_cancelled,
                resubscribe_url=resubscribe_url,
            )
            text = render_to_string("mail/email_premium_pricing_upgrade_%s.txt" % v, data)
            html = render_to_string("mail/email_premium_pricing_upgrade_%s.xhtml" % v, data)
            subject = gettext("After years at the old price, NewsBlur Premium is moving to $36/year")
            if preview:
                subject = "[%s preview] %s" % (v, subject)
            msg = EmailMultiAlternatives(
                subject,
                text,
                from_email="NewsBlur <%s>" % settings.HELLO_EMAIL,
                to=["%s <%s>" % (user, user.email)],
                headers=self.email_unsubscribe_headers(),
            )
            msg.attach_alternative(html, "text/html")
            msg.send()
            logging.user(
                self.user, "~BB~FM~SBSending premium pricing upgrade email (%s): %s" % (v, user.email)
            )

        if not preview:
            MSentEmail.record(receiver_user_id=self.user.pk, email_type="premium_pricing_upgrade")

    def pricing_migration_paypal_cancellation(self):
        """The PremiumPricingMigration row when the pricing migration cancelled this subscriber's
        grandfathered PayPal subscription and nothing has been paid since, so the grace and expired
        emails can say why Premium is ending. A subscriber who misses the one pricing email
        otherwise sees a 13 year subscription lapse with no explanation. Rows the subscriber
        cancelled themselves have no paypal_canceled_date (apps/profile/models.py)."""
        row = PremiumPricingMigration.objects.filter(
            user=self.user, status="cancelled", paypal_canceled_date__isnull=False
        ).first()
        if not row:
            return None
        if PaymentHistory.objects.filter(user=self.user, payment_date__gt=row.paypal_canceled_date).exists():
            return None
        return row

    def is_dormant_for_paypal_cancel(self, now=None):
        """True when this subscriber has been inactive long enough that force-cancelling their
        PayPal subscription would almost certainly not lead to a resubscribe. Grandfathered payers
        who have not logged in for PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS resubscribed at
        ~0% in the first cohort, so cancelling them only converts a silent renewal into $0. A
        missing last_seen_on counts as dormant. A falsy threshold (0/None) disables the guard so
        everyone is cancelled regardless of activity (apps/profile/models.py)."""
        max_dormant_days = getattr(settings, "PREMIUM_PRICING_PAYPAL_CANCEL_MAX_DORMANT_DAYS", 30)
        if not max_dormant_days:
            return False
        if not self.last_seen_on:
            return True
        if now is None:
            now = datetime.datetime.now()
        return self.last_seen_on < now - datetime.timedelta(days=max_dormant_days)

    @staticmethod
    def _acquire_pricing_lock(name):
        """Acquire a short-lived redis lock so only one beat scheduler runs a pricing-migration
        task at a time (all three htask-work hosts run their own celery beat). Returns the held
        lock (release it when done), the string "skip" if another runner already holds it, or None
        if redis is unavailable (caller proceeds without locking rather than never running). The
        30-minute timeout releases the lock automatically if a run crashes (apps/profile/models.py)."""
        try:
            r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
            lock = r.lock(name, timeout=60 * 30)
            if lock.acquire(blocking=False):
                return lock
            return "skip"
        except Exception as e:
            logging.debug(" ---> Pricing migration lock unavailable (%s); proceeding without it" % e)
            return None

    @classmethod
    def run_premium_pricing_migration(cls, dry_run=False, limit=None, only_username=None):
        """Nightly campaign: move grandfathered $12/$24 premium subscribers to the $36 rate as
        they approach renewal. Stripe subscriptions are switched silently (new price applies at
        the existing next renewal, no charge now); PayPal subscriptions get an approval-link
        email. Idempotent via the PremiumPricingMigration tracking row. dry_run/limit/only_username
        exist so this can be exercised from the Django shell for testing (apps/profile/tasks.py)."""
        lock = None
        if not dry_run:
            lock = cls._acquire_pricing_lock("lock:premium_pricing_migration")
            if lock == "skip":
                logging.debug(" ---> Premium pricing migration already running elsewhere; skipping")
                return 0
        now = datetime.datetime.now()
        window_start = now + datetime.timedelta(hours=48)
        window_end = now + datetime.timedelta(hours=72)
        one_year_ago = now - datetime.timedelta(days=365)

        profiles = (
            cls.objects.filter(is_premium=True, is_archive=False, is_pro=False, premium_renewal=True)
            .exclude(is_premium_trial=True)
            .select_related("user")
        )
        if only_username:
            profiles = profiles.filter(user__username=only_username)
        else:
            profiles = profiles.filter(
                premium_expire__gte=window_start,
                premium_expire__lt=window_end,
                last_seen_on__gte=one_year_ago,
            )

        processed = 0
        try:
            for profile in profiles:
                if limit and processed >= limit:
                    break

                # Isolate each user: a failure on one (e.g. a PayPal sub that can't be revised)
                # must never abort the whole batch.
                try:
                    old_amount = profile.latest_premium_payment_amount()
                    if old_amount not in (12, 24):
                        continue

                    provider = profile.active_provider
                    if provider not in ("stripe", "paypal"):
                        logging.user(profile.user, "~FBSkipping pricing migration (provider=%s)" % provider)
                        continue

                    existing = PremiumPricingMigration.objects.filter(user=profile.user).first()
                    if existing and existing.status != "pending":
                        continue
                    if MSentEmail.objects.filter(
                        receiver_user_id=profile.user.pk, email_type="premium_pricing_upgrade"
                    ).count():
                        continue

                    if dry_run:
                        logging.user(
                            profile.user,
                            "~FC[dry-run] Would migrate %s ($%s/%s) renewing %s"
                            % (profile.user.username, old_amount, provider, profile.premium_expire),
                        )
                        processed += 1
                        continue

                    row, _ = PremiumPricingMigration.objects.get_or_create(
                        user=profile.user, defaults=dict(provider=provider, old_amount=old_amount)
                    )
                    row.provider = provider
                    row.old_amount = old_amount
                    row.renewal_date_at_send = profile.premium_expire

                    approval_url = None
                    paypal_cancelled = False
                    if provider == "stripe":
                        switched = profile.switch_stripe_subscription("premium", proration_behavior="none")
                        if not switched:
                            logging.user(profile.user, "~FRStripe price switch failed; not emailing")
                            continue
                        row.price_switched_date = now
                    else:  # paypal
                        approval_url = profile.paypal_price_change_approval_url("premium")
                        if not approval_url:
                            if not getattr(settings, "PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED", False):
                                # Shadow mode: leave their subscription alone, but never drop them
                                # without a trace. Recording would_cancel hands the row to
                                # reconcile_premium_pricing_migration, which rechecks it nightly and
                                # acts once cancelling is switched on. Leaving it "pending" here is
                                # what stranded 74 subscribers on the grandfathered rate for a whole
                                # renewal cycle in June 2026: no email, no staff notification, and
                                # nothing to look at until the dashboard started counting them.
                                logging.user(
                                    profile.user,
                                    "~FRPayPal approval URL failed and cancelling is off; marking would_cancel",
                                )
                                profile.send_staff_pricing_would_cancel_email(
                                    old_amount=old_amount, next_billing=profile.premium_expire
                                )
                                row.would_cancel_date = now
                                row.status = "would_cancel"
                                row.save()
                                continue
                            if profile.is_dormant_for_paypal_cancel(now=now):
                                logging.user(
                                    profile.user,
                                    "~FBSkipping PayPal cancel (dormant, last seen %s); leaving grandfathered"
                                    % profile.last_seen_on,
                                )
                                row.status = "skipped_dormant"
                                row.save()
                                continue
                            cancelled_paypal_sub_id = profile.cancel_premium_paypal()
                            if not isinstance(cancelled_paypal_sub_id, str):
                                logging.user(profile.user, "~FRPayPal cancellation failed; not emailing")
                                continue
                            profile.premium_renewal = False
                            profile.save(update_fields=["premium_renewal"])
                            row.paypal_canceled_date = now
                            paypal_cancelled = True

                    profile.send_premium_pricing_upgrade_email(
                        old_amount=old_amount,
                        renewal_date=profile.premium_expire,
                        approval_url=approval_url,
                        variant=provider,
                        paypal_cancelled=paypal_cancelled,
                    )
                    row.email_sent_date = now
                    row.status = "cancelled" if paypal_cancelled else "emailed"
                    row.save()
                    processed += 1
                except Exception as e:
                    logging.user(
                        profile.user,
                        "~FRPricing migration error for %s, skipping: %s" % (profile.user.username, e),
                    )
                    continue

            logging.debug(
                " ---> Premium pricing migration processed %s users%s"
                % (processed, " (dry-run)" if dry_run else "")
            )
            return processed
        finally:
            if lock and lock != "skip":
                try:
                    lock.release()
                except Exception:
                    pass

    @staticmethod
    def _parse_paypal_next_billing(detail):
        """Parse PayPal billing_info.next_billing_time (ISO 8601, UTC) into a naive-UTC datetime,
        or None (apps/profile/models.py)."""
        billing_info = (detail or {}).get("billing_info") or {}
        nb = billing_info.get("next_billing_time")
        if not nb:
            return None
        try:
            import dateutil.parser

            parsed = dateutil.parser.parse(nb)
        except (ValueError, TypeError):
            return None
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(datetime.timezone.utc).replace(tzinfo=None)
        return parsed

    @classmethod
    def reconcile_premium_pricing_migration(cls, paypal_cancel_window_hours=30):
        """Nightly reconciliation of the pricing migration. For each emailed row: mark it upgraded
        when a $36+ charge lands after the email; for PayPal non-approvers, suspend the old
        grandfathered subscription only once its next charge is imminent (so they keep the most time
        to approve the $36 rate and are never billed again at the old rate); otherwise mark cancelled
        when auto-renew is off. Records resubscribes for cancelled users so we can judge the PayPal
        experiment. Runs daily, so the cancel window is sized a little above the daily interval to
        guarantee we cancel before PayPal's next_billing_time without acting too early."""
        lock = cls._acquire_pricing_lock("lock:premium_pricing_reconcile")
        if lock == "skip":
            logging.debug(" ---> Premium pricing reconciliation already running elsewhere; skipping")
            return 0
        now = datetime.datetime.now()
        now_utc = datetime.datetime.utcnow()
        target_paypal_plan = Profile.plan_to_paypal_plan_id("premium")

        rows = list(
            PremiumPricingMigration.objects.filter(status__in=["emailed", "would_cancel"]).select_related(
                "user"
            )
        )
        for row in rows:
            # Isolate each row so one failure (PayPal API, email render) can't abort reconciliation.
            try:
                profile = row.user.profile

                # A would_cancel row can reach here without an email ever going out (PayPal gave us
                # no approval link while cancelling was switched off), so fall back to when the row
                # was opened. Passing None here would filter on payment_date__gt=None and drop the
                # row out of reconciliation for good.
                charged_since = row.email_sent_date or row.created_date
                upgraded = (
                    PaymentHistory.objects.filter(
                        user=row.user, payment_amount__gte=36, payment_date__gt=charged_since
                    )
                    .exclude(refunded=True)
                    .exclude(sandbox=True)
                    .exists()
                )
                if upgraded:
                    row.status = "upgraded"
                    if not row.price_switched_date:
                        row.price_switched_date = now
                    row.save()
                    continue

                # PayPal non-approvers: cancel the old grandfathered subscription, but only right
                # before its next charge, so they keep the most time to approve the $36 rate and are
                # never billed again at the old rate. Approval is detected from the live plan_id.
                if row.provider == "paypal":
                    detail = profile.paypal_subscription_detail()
                    if detail is not None:
                        status = detail.get("status")
                        plan_id = detail.get("plan_id")
                        if plan_id == target_paypal_plan:
                            # Approved the new rate; leave emailed until the $36 charge lands above.
                            continue
                        if status not in ("ACTIVE", "APPROVED", "APPROVAL_PENDING"):
                            # Subscriber already cancelled/suspended it themselves.
                            row.status = "cancelled"
                            row.save()
                            continue
                        next_billing = cls._parse_paypal_next_billing(detail)
                        if next_billing is not None and next_billing <= now_utc + datetime.timedelta(
                            hours=paypal_cancel_window_hours
                        ):
                            row_changed = False
                            if getattr(settings, "PREMIUM_PRICING_PAYPAL_CANCEL_ENABLED", False):
                                if profile.is_dormant_for_paypal_cancel(now=now):
                                    # Dormant non-approver: never resubscribes, so cancelling only
                                    # forfeits their grandfathered payment. Leave the old sub to
                                    # renew at the old rate and mark the row skipped_dormant so it
                                    # leaves the reconcile working set instead of being retried
                                    # nightly. (A later $36 approval by a dormant user is vanishingly
                                    # rare and would simply not be re-counted as an upgrade.)
                                    logging.user(
                                        row.user,
                                        "~FBSkipping PayPal cancel on reconcile (dormant, last seen %s); leaving grandfathered"
                                        % profile.last_seen_on,
                                    )
                                    row.status = "skipped_dormant"
                                    row.save()
                                    continue
                                profile.cancel_premium_paypal()
                                row.paypal_canceled_date = now
                                row.status = "cancelled"
                                row_changed = True
                            elif row.status != "would_cancel":
                                # Shadow mode (default): never touch PayPal. Email staff that we
                                # WOULD have cancelled this user, with their full payment history, so
                                # we can verify targeting before enabling real cancellations. Their
                                # old subscription renews untouched at the grandfathered rate.
                                profile.send_staff_pricing_would_cancel_email(
                                    old_amount=row.old_amount, next_billing=next_billing
                                )
                                row.would_cancel_date = now
                                row.status = "would_cancel"
                                row_changed = True
                            if row_changed:
                                row.save()
                            continue
                        # Not approved, but the charge isn't imminent yet: wait for a later run.
                        continue

                # General cancellation: auto-renew off, or well past renewal with no $36 charge.
                if not profile.premium_renewal:
                    row.status = "cancelled"
                    row.save()
                    continue
                if row.renewal_date_at_send and now > row.renewal_date_at_send + datetime.timedelta(days=33):
                    row.status = "cancelled"
                    row.save()
                    continue
            except Exception as e:
                logging.user(row.user, "~FRReconcile error for %s, skipping: %s" % (row.user.username, e))
                continue

        cancelled = PremiumPricingMigration.objects.filter(
            status="cancelled", resubscribed_date__isnull=True
        ).select_related("user")
        for row in cancelled:
            since = row.paypal_canceled_date or row.email_sent_date
            # >= 29 (not 36) so a pro-monthly resubscribe ($29/mo on iOS) still counts; the old
            # grandfathered rates were $12/$24, so 29 cleanly excludes a stale grandfathered charge.
            resub = (
                PaymentHistory.objects.filter(user=row.user, payment_amount__gte=29)
                .exclude(refunded=True)
                .exclude(sandbox=True)
            )
            if since:
                resub = resub.filter(payment_date__gt=since)
            resub = resub.order_by("payment_date").first()
            if resub:
                row.resubscribed_date = resub.payment_date
                row.resubscribed_provider = resub.payment_provider
                row.resubscribed_amount = resub.payment_amount
                row.save()

        if lock and lock != "skip":
            try:
                lock.release()
            except Exception:
                pass
        return len(rows)

    def secret_token_untold(self):
        """Whether this account's secret token must go in no email: a team's single sign-on closed the account, which
        holds a token nobody is told while its own waits (apps/team/sso_accounts.py). An active account pays nothing;
        an inactive one costs one query."""
        return TeamAccountLock.closed_lock(self.user) is not None

    def autologin_url(self, next=None):
        # models.py: a closed account's emails link to the front page instead, where it signs in as any account does.
        if self.secret_token_untold():
            return reverse("index")
        return reverse("autologin", kwargs={"username": self.user.username, "secret": self.secret_token}) + (
            "?" + next + "=1" if next else ""
        )

    def email_optout_url(self):
        """Tokened two-click unsubscribe link used in email footers. Auto-logs in the
        user, then unsubscribes on a button press (apps/profile/views.py email_optout_token). None for a closed account
        (secret_token_untold), whose footer links to the signed in page instead (templates/mail/email_base.xhtml).
        """
        if self.secret_token_untold():
            return None
        return reverse(
            "profile-email-optout-token",
            kwargs={"username": self.user.username, "secret": self.secret_token},
        )

    def email_unsubscribe_headers(self):
        """RFC 8058 one-click unsubscribe headers so mail clients can offer their own
        unsubscribe button. Providers POST to the tokened unsubscribe URL, which
        unsubscribes immediately (apps/profile/views.py email_optout_token). None for a closed account, whose token
        goes in no email (secret_token_untold)."""
        if self.secret_token_untold():
            return {}
        domain = Site.objects.get_current().domain
        return {
            "List-Unsubscribe": "<https://%s%s>" % (domain, self.email_optout_url()),
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }

    @classmethod
    def doublecheck_paypal_payments(cls, days=14):
        payments = PayPalIPN.objects.filter(
            txn_type="subscr_payment", updated_at__gte=datetime.datetime.now() - datetime.timedelta(days)
        ).order_by("-created_at")
        for payment in payments:
            try:
                profile = Profile.objects.get(user__username=payment.custom)
            except Profile.DoesNotExist:
                logging.debug(" ---> ~FRCouldn't find user: ~SB~FC%s" % payment.custom)
                continue
            profile.setup_premium_history()


class StripeIds(models.Model):
    user = models.ForeignKey(User, related_name="stripe_ids", on_delete=models.CASCADE, null=True)
    stripe_id = models.CharField(max_length=24, blank=True, null=True)

    def __str__(self):
        return "%s: %s" % (self.user.username, self.stripe_id)


class PaypalIds(models.Model):
    user = models.ForeignKey(User, related_name="paypal_ids", on_delete=models.CASCADE, null=True)
    paypal_sub_id = models.CharField(max_length=24, blank=True, null=True)

    def __str__(self):
        return "%s: %s" % (self.user.username, self.paypal_sub_id)


class GooglePlayIds(models.Model):
    user = models.ForeignKey(User, related_name="google_play_ids", on_delete=models.CASCADE, null=True)
    purchase_token = models.TextField(unique=True)
    product_id = models.CharField(max_length=64, blank=True, null=True)
    order_id = models.CharField(max_length=64, blank=True, null=True)

    def __str__(self):
        return "%s: %s (%s)" % (self.user.username, self.product_id, self.order_id or "")


def create_profile(sender, instance, created, **kwargs):
    if created:
        from apps.profile.tasks import EmailNewPremiumTrial

        now = datetime.datetime.now()
        profile = Profile.objects.create(
            user=instance,
            is_premium=True,
            is_premium_trial=True,
            premium_expire=now + datetime.timedelta(days=30),
        )
        # models.py also creates profiles inside apps/api/social_auth.py's signup transaction.
        transaction.on_commit(lambda: EmailNewPremiumTrial.delay(user_id=instance.pk))
        logging.user(
            instance,
            "~BY~SK~FW~SBNEW USER WITH PREMIUM TRIAL! Expires %s~SN" % profile.premium_expire,
        )
    else:
        Profile.objects.get_or_create(user=instance)


post_save.connect(create_profile, sender=User)


def paypal_signup(sender, **kwargs):
    ipn_obj = sender
    user = None
    if ipn_obj.custom:
        try:
            user = User.objects.get(username__iexact=ipn_obj.custom)
        except User.DoesNotExist:
            pass

    if not user and ipn_obj.payer_email:
        try:
            user = User.objects.get(email__iexact=ipn_obj.payer_email)
        except User.DoesNotExist:
            pass
        except User.MultipleObjectsReturned:
            user = User.objects.filter(email__iexact=ipn_obj.payer_email).order_by("-last_login").first()

    if not user and ipn_obj.custom:
        try:
            if str(ipn_obj.custom).isdigit():
                user = User.objects.get(pk=ipn_obj.custom)
            else:
                user = User.objects.get(username__iexact=ipn_obj.custom)
        except User.DoesNotExist:
            pass

    if not user and ipn_obj.subscr_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.subscr_id).user
        except PaypalIds.DoesNotExist:
            pass

    # Newer PayPal recurring payments use recurring_payment_id instead of subscr_id
    if not user and ipn_obj.recurring_payment_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.recurring_payment_id).user
        except PaypalIds.DoesNotExist:
            pass

    if not user:
        logging.debug(
            " ---> Paypal subscription not found during paypal_signup: %s/%s"
            % (ipn_obj.payer_email, ipn_obj.custom)
        )
        return {"code": -1, "message": "User doesn't exist."}

    logging.user(user, "~BC~SB~FBPaypal subscription signup")
    try:
        if not user.email:
            user.email = ipn_obj.payer_email
            user.save()
    except:
        pass
    # Store the PayPal subscription ID so setup_premium_history can query PayPal for payments.
    # IPN recurring payments use recurring_payment_id; older ones use subscr_id.
    paypal_sub_id = ipn_obj.recurring_payment_id or ipn_obj.subscr_id
    if paypal_sub_id:
        user.profile.store_paypal_sub_id(paypal_sub_id)
    user.profile.setup_premium_history()
    # Always cancel any existing Stripe sub when a new PayPal sub starts — the
    # previous guard `active_provider != "stripe"` incorrectly preserved old
    # Stripe subs for long-term Stripe customers switching to PayPal.
    user.profile.cancel_premium_stripe()


valid_ipn_received.connect(paypal_signup)


def paypal_payment_history_sync(sender, **kwargs):
    ipn_obj = sender
    user = None
    try:
        user = User.objects.get(username__iexact=ipn_obj.custom)
    except User.DoesNotExist:
        pass

    if not user and ipn_obj.payer_email:
        try:
            user = User.objects.get(email__iexact=ipn_obj.payer_email)
        except User.DoesNotExist:
            pass
        except User.MultipleObjectsReturned:
            user = User.objects.filter(email__iexact=ipn_obj.payer_email).order_by("-last_login").first()

    if not user and ipn_obj.subscr_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.subscr_id).user
        except PaypalIds.DoesNotExist:
            pass

    # Newer PayPal recurring payments use recurring_payment_id instead of subscr_id
    if not user and ipn_obj.recurring_payment_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.recurring_payment_id).user
        except PaypalIds.DoesNotExist:
            pass

    if not user:
        logging.debug(
            " ---> Paypal subscription not found during payment sync: %s/%s"
            % (ipn_obj.payer_email, ipn_obj.custom)
        )
        return {"code": -1, "message": "User doesn't exist."}

    logging.user(user, "~BC~SB~FBPaypal subscription payment")
    try:
        paypal_sub_id = ipn_obj.recurring_payment_id or ipn_obj.subscr_id
        if paypal_sub_id:
            user.profile.store_paypal_sub_id(paypal_sub_id)
        user.profile.setup_premium_history()
    except:
        return {"code": -1, "message": "User doesn't exist."}


valid_ipn_received.connect(paypal_payment_history_sync)


def paypal_payment_was_flagged(sender, **kwargs):
    ipn_obj = sender
    user = None
    try:
        user = User.objects.get(username__iexact=ipn_obj.custom)
    except User.DoesNotExist:
        pass

    if not user and ipn_obj.payer_email:
        try:
            user = User.objects.get(email__iexact=ipn_obj.payer_email)
        except User.DoesNotExist:
            pass
        except User.MultipleObjectsReturned:
            user = User.objects.filter(email__iexact=ipn_obj.payer_email).order_by("-last_login").first()

    if not user and ipn_obj.subscr_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.subscr_id).user
        except PaypalIds.DoesNotExist:
            pass

    # Newer PayPal recurring payments use recurring_payment_id instead of subscr_id
    if not user and ipn_obj.recurring_payment_id:
        try:
            user = PaypalIds.objects.get(paypal_sub_id=ipn_obj.recurring_payment_id).user
        except PaypalIds.DoesNotExist:
            pass

    if not user:
        logging.debug(
            " ---> Paypal subscription not found during flagging: %s/%s"
            % (ipn_obj.payer_email, ipn_obj.custom)
        )
        return {"code": -1, "message": "User doesn't exist."}

    # models.py: a notice PayPal's postback didn't verify attaches no subscription to the account and starts
    # no plan. One PayPal verified that django-paypal flagged for another reason, such as a txn_id it already
    # stored or an unexpected payment_status, still records its payment.
    if ipn_obj.response != "VERIFIED":
        logging.user(user, "~BC~SB~FBPaypal subscription payment flagged: %s" % ipn_obj.flag_info)
        return

    try:
        paypal_sub_id = ipn_obj.recurring_payment_id or ipn_obj.subscr_id
        if paypal_sub_id:
            user.profile.store_paypal_sub_id(paypal_sub_id)
        user.profile.setup_premium_history()
        logging.user(user, "~BC~SB~FBPaypal subscription payment flagged")
    except:
        return {"code": -1, "message": "User doesn't exist."}


invalid_ipn_received.connect(paypal_payment_was_flagged)


def stripe_checkout_session_completed(sender, full_json, **kwargs):
    metadata = full_json["data"]["object"].get("metadata", {})
    newsblur_user_id = metadata.get("newsblur_user_id")

    # If no newsblur_user_id in metadata, this is not a NewsBlur checkout (e.g., Crabigator)
    if not newsblur_user_id:
        logging.debug(" ---> Stripe checkout webhook for non-NewsBlur product, ignoring")
        return

    purpose = metadata.get("purpose", "")
    if purpose == "usage_billing":
        # models.py: The reader saved a card for usage billing on AI credits past their plan's
        # (apps/profile/views.py setup_usage_billing). It becomes the card their AI credit
        # invoices charge (apps/analyzer/ai_credits.py charge_unbilled).
        import stripe

        session = full_json["data"]["object"]
        stripe_id = session.get("customer")
        try:
            profile = User.objects.get(pk=int(newsblur_user_id)).profile
        except User.DoesNotExist:
            logging.debug(" ---> Couldn't find user for usage billing setup: %s" % newsblur_user_id)
            return
        stripe.api_key = settings.STRIPE_SECRET
        try:
            setup_intent = stripe.SetupIntent.retrieve(session.get("setup_intent"))
            stripe.Customer.modify(
                stripe_id, invoice_settings={"default_payment_method": setup_intent.payment_method}
            )
        except stripe.error.StripeError as e:
            logging.user(profile.user, "~BR~FRCouldn't save the usage billing card: %s" % e)
            return
        if stripe_id and not profile.stripe_id:
            profile.stripe_id = stripe_id
        profile.is_usage_billing = True
        profile.save()
        logging.user(profile.user, "~BC~SB~FBStripe usage billing setup complete")
        return

    # Handle gift purchase completion
    if purpose == "gift":
        gift_tier = metadata.get("gift_tier", "premium")
        try:
            import stripe

            stripe.api_key = settings.STRIPE_SECRET
            user = User.objects.get(pk=int(newsblur_user_id))
            payment_intent_id = full_json["data"]["object"].get("payment_intent")
            tier_prices = {"premium": 36, "archive": 99, "pro": 299}
            payment_amount = tier_prices.get(gift_tier, 36)
            duration = 365 if gift_tier != "pro" else 30
            if metadata.get("gift_duration") == "year":
                duration = 365

            gift = MGiftCode.add(
                gifting_user_id=user.pk,
                duration=duration,
                payment=payment_amount,
                gift_tier=gift_tier,
                stripe_payment_intent_id=payment_intent_id,
            )
            logging.user(
                user,
                "~BC~SB~FBStripe gift checkout complete: %s tier=%s code=%s"
                % (user.username, gift_tier, gift.gift_code),
            )
            from apps.profile.tasks import EmailGiftCreated, EmailStaffNotification

            domain = Site.objects.get_current().domain
            gift_url = "https://%s/gift/%s/%s/%s" % (domain, gift_tier, user.username, gift.gift_code)

            tier_names = {"premium": "Premium", "archive": "Premium Archive", "pro": "Premium Pro"}
            EmailGiftCreated.delay(
                gifter_user_id=user.pk,
                gift_url=gift_url,
                gift_tier=gift_tier,
            )
            EmailStaffNotification.delay(
                event_type="gift_purchased",
                subject="Gift purchased: %s bought %s gift ($%s)"
                % (user.username, tier_names.get(gift_tier, "Premium"), payment_amount),
                body="%s purchased a %s gift for $%s. Gift code: %s\nGift URL: %s"
                % (
                    user.username,
                    tier_names.get(gift_tier, "Premium"),
                    payment_amount,
                    gift.gift_code,
                    gift_url,
                ),
            )
        except User.DoesNotExist:
            logging.debug(" ---> Couldn't find user for gift checkout: %s" % newsblur_user_id)
        return

    stripe_id = full_json["data"]["object"]["customer"]
    profile = None
    try:
        profile = Profile.objects.get(stripe_id=stripe_id)
    except Profile.DoesNotExist:
        pass

    if not profile:
        try:
            profile = User.objects.get(pk=int(newsblur_user_id)).profile
            profile.stripe_id = stripe_id
            profile.save()
        except User.DoesNotExist:
            pass

    if profile:
        logging.user(profile.user, "~BC~SB~FBStripe checkout subscription signup")
        profile.retrieve_stripe_ids()
        # A first-time Stripe customer has no stripe_id until this handler stores it.
        # Stripe fires customer.subscription.created, charge.succeeded and
        # customer.subscription.updated a few seconds *before* checkout.session.completed,
        # and those handlers look the profile up by stripe_id, so for a new customer they
        # can't find it and bail. Sync from Stripe here so the paid tier is activated no
        # matter which webhook lands first. (apps/profile/models.py)
        from apps.team.stripe_billing import sync_stripe_event

        sync_stripe_event(profile)
    else:
        logging.debug(
            " ---> Couldn't find Stripe user for checkout: user_id=%s stripe_id=%s"
            % (newsblur_user_id, stripe_id)
        )
        return {"code": -1, "message": "User doesn't exist."}


zebra_webhook_checkout_session_completed.connect(stripe_checkout_session_completed)


def stripe_current_plan_id(subscription_id):
    """The price a Stripe subscription is on now, or None when Stripe can't say. The periodic Stripe history
    sync (setup_premium_history) settles anything left undecided from the live subscription."""
    if not subscription_id:
        return None
    stripe.api_key = settings.STRIPE_SECRET
    try:
        subscription = stripe.Subscription.retrieve(subscription_id)
    except stripe.error.StripeError as e:
        logging.debug(
            " ---> Couldn't fetch Stripe subscription %s, keeping the tier: %s" % (subscription_id, e)
        )
        return None
    if subscription.get("status") not in ("active", "trialing", "past_due"):
        # A canceled or expired subscription keeps its last price, which says nothing about what the account
        # pays for now, such as an old Archive subscription replaced by a new Archive Extra one.
        return None
    plan = subscription.get("plan")
    if not plan:
        items = (subscription.get("items") or {}).get("data") or []
        plan = (items[0].get("plan") or items[0].get("price")) if items else None
    return plan["id"] if plan else None


def stripe_confirmed_plan_id(profile, subscription_id, plan_id):
    """(plan_id, confirmed): the plan a webhook should act on, and whether Stripe itself just confirmed it.

    When an event would switch an account between Archive and Archive Extra, ask Stripe which one the
    subscription is on now, since events can arrive out of order. If Stripe can't say, a downgrade to Archive
    waits for the history sync (None leaves the tier alone) and an upgrade to Archive Extra goes ahead. Only a
    confirmed Archive plan may take Archive Extra away (activate_archive downgrade_extra), which also covers a
    concurrent Extra upgrade landing after this snapshot of the profile.
    """
    archive_price = Profile.plan_to_stripe_price("archive")
    extra_price = Profile.plan_to_stripe_price("archive_extra")
    # A teammate's flags show team Pro (apps/team/grants.py), so the event is compared with the tier they pay for
    # on their own, as in setup_premium_history.
    team_grant = team_pro_grant(profile.user_id)
    own = team_grant.own_flags() if team_grant else profile
    if plan_id not in (archive_price, extra_price) or not own.is_archive or own.is_pro:
        return plan_id, False
    current_price = extra_price if own.is_archive_extra else archive_price
    if plan_id == current_price:
        return plan_id, False
    live_plan_id = stripe_current_plan_id(subscription_id)
    if live_plan_id:
        return live_plan_id, True
    return (None if plan_id == archive_price else plan_id), False


def stripe_signup(sender, full_json, **kwargs):
    stripe_id = full_json["data"]["object"]["customer"]
    plan = full_json["data"]["object"].get("plan")
    plan_id = plan["id"] if plan else None

    # Metered usage subscriptions (AI classifiers) don't have a top-level plan.
    # They are handled by the checkout_session_completed webhook instead.
    if not plan_id:
        return

    try:
        profile = Profile.objects.get(stripe_id=stripe_id)
        logging.user(profile.user, "~BC~SB~FBStripe subscription signup")
        # models.py: a team plan starts only on what Stripe reports as paid, never on this event's contents
        # (apps/team/stripe_billing.py).
        from apps.team.stripe_billing import is_team_subscription, sync_stripe_event

        if is_team_subscription(profile, full_json["data"]["object"]):
            sync_stripe_event(profile)
            return
        plan_id, confirmed = stripe_confirmed_plan_id(profile, full_json["data"]["object"].get("id"), plan_id)
        # Prorate refund on old subscription before activating new tier
        if profile.paypal_sub_id and profile.active_provider == "paypal":
            profile.refund_prorated_paypal_for_provider_switch()
        else:
            # An App Store / Google Play subscriber upgrading or switching to
            # Stripe can't have their store charge refunded through Stripe, so
            # credit the unused days back against this new Stripe charge. No-ops
            # when there's no recent store payment (e.g. a plain free signup).
            profile.refund_prorated_store_payment_for_provider_switch()
        if plan_id == Profile.plan_to_stripe_price("premium"):
            profile.activate_premium()
            MReferral.award_credit(profile.user.pk, 36, "premium")
        elif plan_id == Profile.plan_to_stripe_price("archive"):
            profile.activate_archive(downgrade_extra=confirmed)
            MReferral.award_credit(profile.user.pk, 99, "archive")
        elif plan_id == Profile.plan_to_stripe_price("archive_extra"):
            profile.activate_archive_extra()
            MReferral.award_credit(profile.user.pk, 159, "archive_extra")
        elif plan_id == Profile.plan_to_stripe_price("pro"):
            profile.activate_pro()
            MReferral.award_credit(profile.user.pk, 29, "pro")
        profile.cancel_premium_paypal()
        profile.retrieve_stripe_ids()
    except Profile.DoesNotExist:
        # New customers land here when this webhook beats checkout.session.completed,
        # which is what stores the stripe_id. The checkout handler syncs the tier itself.
        logging.debug(
            " ---> Stripe subscription created for unknown stripe_id=%s (plan %s), "
            "deferring to checkout.session.completed" % (stripe_id, plan_id)
        )
        return {"code": -1, "message": "User doesn't exist."}


zebra_webhook_customer_subscription_created.connect(stripe_signup)


def stripe_subscription_updated(sender, full_json, **kwargs):
    stripe_id = full_json["data"]["object"]["customer"]
    plan = full_json["data"]["object"].get("plan")
    if plan is None:
        items = full_json["data"]["object"].get("items", {}).get("data", [])
        if items:
            plan = items[0].get("plan") or items[0].get("price")
    if plan is None:
        logging.debug("~BC~SB~FRStripe subscription updated but no plan found for customer %s" % stripe_id)
        return
    plan_id = plan["id"]
    try:
        profile = Profile.objects.get(stripe_id=stripe_id)
        # models.py: a team plan renews and switches only on what Stripe reports (apps/team/stripe_billing.py).
        from apps.team.stripe_billing import is_team_subscription, sync_stripe_event

        if is_team_subscription(profile, full_json["data"]["object"]):
            sync_stripe_event(profile)
            return
        active = not full_json["data"]["object"]["cancel_at"] and plan.get("active", True)
        plan_id, confirmed = stripe_confirmed_plan_id(profile, full_json["data"]["object"].get("id"), plan_id)
        logging.user(
            profile.user, "~BC~SB~FBStripe subscription updated: %s" % "active" if active else "cancelled"
        )
        if active:
            # If the user's current primary is PayPal, this UPDATED event is
            # likely a stale auto-renewal of an old Stripe sub (the one that
            # should have been cancelled when they switched to PayPal). Don't
            # nuke their PayPal sub or flip tiers on a mere renewal — just
            # sync history and bail. Real provider switches go through
            # stripe_signup (customer.subscription.created), which correctly
            # handles the switch.
            if profile.active_provider == "paypal" and profile.paypal_sub_id:
                logging.user(
                    profile.user,
                    "~FYStripe update ignored — user is on PayPal (%s); syncing history only"
                    % profile.paypal_sub_id,
                )
                profile.setup_premium_history()
                return
            if plan_id == Profile.plan_to_stripe_price("premium"):
                profile.activate_premium()
            elif plan_id == Profile.plan_to_stripe_price("archive"):
                profile.activate_archive(downgrade_extra=confirmed)
            elif plan_id == Profile.plan_to_stripe_price("archive_extra"):
                profile.activate_archive_extra()
            elif plan_id == Profile.plan_to_stripe_price("pro"):
                profile.activate_pro()
            profile.cancel_premium_paypal()
            profile.retrieve_stripe_ids()
        else:
            profile.setup_premium_history()
    except Profile.DoesNotExist:
        logging.debug(
            " ---> Stripe subscription updated for unknown stripe_id=%s (plan %s), "
            "deferring to checkout.session.completed" % (stripe_id, plan_id)
        )
        return {"code": -1, "message": "User doesn't exist."}


zebra_webhook_customer_subscription_updated.connect(stripe_subscription_updated)


def stripe_payment_history_sync(sender, full_json, **kwargs):
    from apps.team.billing_invoices import handle_po_invoice_paid
    from apps.team.stripe_billing import sync_stripe_event

    obj = full_json["data"]["object"]
    event_type = full_json.get("type", "")
    # models.py: Purchase Order invoices carry `newsblur_po_id` metadata; apply them to the Team PO and
    # keep them out of the owner's personal subscription history sync.
    if event_type == "invoice.paid" or obj.get("object") == "invoice":
        if handle_po_invoice_paid(obj):
            return
    if (obj.get("metadata") or {}).get("newsblur_po_id"):
        return

    stripe_id = obj["customer"]
    try:
        profile = Profile.objects.get(stripe_id=stripe_id)
        logging.user(profile.user, "~BC~SB~FBStripe subscription payment")
        sync_stripe_event(profile)
    except Profile.DoesNotExist:
        logging.debug(
            " ---> Stripe charge for unknown stripe_id=%s, deferring to checkout.session.completed"
            % stripe_id
        )
        return {"code": -1, "message": "User doesn't exist."}


zebra_webhook_charge_succeeded.connect(stripe_payment_history_sync)
zebra_webhook_charge_refunded.connect(stripe_payment_history_sync)
# models.py: a paid invoice, including a renewal recovered after failing, and a subscription that ended each change
# what the account has paid for (apps/team/stripe_billing.py).
zebra_webhook_invoice_paid.connect(stripe_payment_history_sync)
zebra_webhook_customer_subscription_deleted.connect(stripe_payment_history_sync)


def stripe_invoice_created(sender, full_json, **kwargs):
    """models.py: Stripe opens each renewal invoice as a draft and charges it about an hour later. A team subscription's
    gets the ended month's teammates added a few minutes on (apps/team/month_bill.py), and Stripe is never answered
    with an error, which would hold every invoice on the account for up to 72 hours."""
    from apps.team.month_bill import queue_month_bill_from_event

    queue_month_bill_from_event(full_json, draft=True)


def stripe_team_subscription_ended(sender, full_json, **kwargs):
    """models.py: a team subscription that ended on the 1st, as a cancelled one does, has no renewal draft to carry its
    last month's teammates, so they go on an invoice of their own (apps/team/month_bill.py)."""
    from apps.team.month_bill import queue_month_bill_from_event

    queue_month_bill_from_event(full_json, draft=False)


zebra_webhook_invoice_created.connect(stripe_invoice_created)
zebra_webhook_customer_subscription_deleted.connect(stripe_team_subscription_ended)


def stripe_charge_disputed(sender, full_json, **kwargs):
    """A dispute takes a payment back, so the account is synced from Stripe, which ends a team the payment was for
    (apps/team/stripe_billing.py). The dispute names only its charge, and the charge names the customer."""
    from apps.team.stripe_billing import sync_stripe_event

    stripe.api_key = settings.STRIPE_SECRET
    charge = stripe.Charge.retrieve(full_json["data"]["object"]["charge"])
    customer = charge.get("customer")
    profile = customer and Profile.objects.filter(stripe_id=customer).first()
    if not profile:
        logging.debug(" ---> Stripe dispute for unknown stripe_id=%s" % customer)
        return
    logging.user(profile.user, "~BC~SB~FRStripe charge disputed")
    sync_stripe_event(profile)


zebra_webhook_charge_dispute_created.connect(stripe_charge_disputed)


def _is_ai_credits_invoice(invoice):
    """models.py: Invoices apps/analyzer/ai_credits.py charge_unbilled creates."""
    from apps.analyzer import ai_credits

    return (invoice.get("metadata") or {}).get("purpose") == ai_credits.INVOICE_PURPOSE


def stripe_usage_billing_invoice_paid(sender, full_json, **kwargs):
    """Notify staff when an AI credits invoice is charged."""
    from apps.profile.tasks import EmailStaffNotification

    invoice = full_json["data"]["object"]
    if not _is_ai_credits_invoice(invoice):
        return

    stripe_customer_id = invoice.get("customer")
    amount_cents = invoice.get("amount_paid", 0)
    amount_dollars = amount_cents / 100.0
    invoice_id = invoice.get("id", "unknown")

    try:
        profile = Profile.objects.get(stripe_id=stripe_customer_id)
        username = profile.user.username
        logging.user(
            profile.user,
            "~BC~SB~FBStripe credits invoice paid: $%.2f" % amount_dollars,
        )
    except Profile.DoesNotExist:
        username = "unknown (stripe: %s)" % stripe_customer_id

    EmailStaffNotification.delay(
        event_type="usage_billing_threshold_charged",
        subject="Credits charge: %s charged $%.2f" % (username, amount_dollars),
        body="User %s was charged $%.2f for credits past their plan.\n"
        "Invoice: %s\nStripe customer: %s" % (username, amount_dollars, invoice_id, stripe_customer_id),
    )


def stripe_usage_billing_invoice_failed(sender, full_json, **kwargs):
    """Notify staff when a retried AI credits invoice still can't be paid, and keep usage billing
    off so filters stay within the plan's credits (apps/analyzer/ai_credits.py)."""
    from apps.profile.tasks import EmailStaffNotification

    invoice = full_json["data"]["object"]
    if not _is_ai_credits_invoice(invoice):
        return

    stripe_customer_id = invoice.get("customer")
    amount_cents = invoice.get("amount_due", 0)
    amount_dollars = amount_cents / 100.0
    invoice_id = invoice.get("id", "unknown")

    try:
        profile = Profile.objects.get(stripe_id=stripe_customer_id)
        username = profile.user.username
        if profile.is_usage_billing:
            profile.is_usage_billing = False
            profile.save()
        logging.user(
            profile.user,
            "~FC~SB~FRStripe credits invoice FAILED: $%.2f" % amount_dollars,
        )
    except Profile.DoesNotExist:
        username = "unknown (stripe: %s)" % stripe_customer_id

    EmailStaffNotification.delay(
        event_type="usage_billing_threshold_failed",
        subject="FAILED credits charge: %s $%.2f" % (username, amount_dollars),
        body="User %s FAILED to pay $%.2f for credits past their plan, so usage billing is off.\n"
        "Invoice: %s\nStripe customer: %s\n\n"
        "Action needed: check if their payment method is valid."
        % (username, amount_dollars, invoice_id, stripe_customer_id),
    )


zebra_webhook_invoice_payment_succeeded.connect(stripe_usage_billing_invoice_paid)
zebra_webhook_invoice_payment_failed.connect(stripe_usage_billing_invoice_failed)


def change_password(user, old_password, new_password, only_check=False):
    user_db = authenticate(username=user.username, password=old_password)
    if user_db is None:
        blank = blank_authenticate(user.username)
        if blank and not only_check:
            user.set_password(new_password or user.username)
            user.save()
    if user_db is None:
        user_db = authenticate(username=user.username, password=user.username)

    if not user_db:
        return -1
    else:
        if not only_check:
            user_db.set_password(new_password)
            user_db.save()
        return 1


class SocialIdentity(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="social_identities")
    provider = models.CharField(max_length=16)
    subject = models.CharField(max_length=255)
    email = models.EmailField()

    class Meta:
        unique_together = (("provider", "subject"),)


def blank_authenticate(username, password=""):
    try:
        user = User.objects.get(username__iexact=username)
    except User.DoesNotExist:
        return

    if user.password == "!":
        return user

    # apps/api/social_auth.py creates provider-only accounts with unusable passwords.
    if not user.has_usable_password():
        return None

    algorithm, salt, hash = user.password.split("$", 2)
    encoded_blank = hashlib.sha1((salt + password).encode(encoding="utf-8")).hexdigest()
    encoded_username = authenticate(username=username, password=username)
    if encoded_blank == hash or encoded_username == user:
        return user


# Unfinished
class MEmailUnsubscribe(mongo.Document):
    user_id = mongo.IntField()
    email_type = mongo.StringField()
    date = mongo.DateTimeField(default=datetime.datetime.now)

    EMAIL_TYPE_FOLLOWS = "follows"
    EMAIL_TYPE_REPLIES = "replies"
    EMAIL_TYOE_PRODUCT = "product"

    meta = {
        "collection": "email_unsubscribes",
        "allow_inheritance": False,
        "indexes": [
            "user_id",
            {
                "fields": ["user_id", "email_type"],
                "unique": True,
            },
        ],
    }

    def __str__(self):
        return "%s unsubscribed from %s on %s" % (self.user_id, self.email_type, self.date)

    @classmethod
    def user(cls, user_id):
        unsubs = cls.objects(user_id=user_id)
        return unsubs

    @classmethod
    def unsubscribe(cls, user_id, email_type):
        cls.objects.create()


class MPremiumTrial(mongo.Document):
    user_id = mongo.IntField(unique=True)
    start_date = mongo.DateTimeField()
    end_date = mongo.DateTimeField()

    meta = {
        "collection": "premium_trials",
        "allow_inheritance": False,
        "indexes": ["user_id"],
    }

    def __str__(self):
        return "%s trial %s - %s" % (self.user_id, self.start_date, self.end_date)

    @classmethod
    def record(cls, user_id, start_date, end_date):
        cls.objects(user_id=user_id).update_one(
            set__start_date=start_date,
            set__end_date=end_date,
            upsert=True,
        )


class MSentEmail(mongo.Document):
    sending_user_id = mongo.IntField()
    receiver_user_id = mongo.IntField()
    email_type = mongo.StringField()
    date_sent = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "sent_emails",
        "allow_inheritance": False,
        "indexes": ["sending_user_id", "receiver_user_id", "email_type"],
    }

    def __str__(self):
        sender_user = self.sending_user_id
        if sender_user:
            sender_user = User.objects.get(pk=self.sending_user_id)
        receiver_user = self.receiver_user_id
        if receiver_user:
            receiver_user = User.objects.get(pk=self.receiver_user_id)
        return "%s sent %s email to %s %s" % (
            sender_user,
            self.email_type,
            receiver_user,
            receiver_user.profile if receiver_user else receiver_user,
        )

    @classmethod
    def record(cls, email_type, receiver_user_id, sending_user_id=None):
        cls.objects.create(
            email_type=email_type, receiver_user_id=receiver_user_id, sending_user_id=sending_user_id
        )


class PremiumPricingMigration(models.Model):
    """Tracks the campaign that moves grandfathered $12/$24 premium subscribers to $36. One row
    per user, created when they are emailed ~48h before renewal. `provider` lets the dashboard
    split outcomes by Stripe vs PayPal; `resubscribed_*` records whether a cancelled (esp. PayPal)
    user comes back, which tells us whether the PayPal cancel-non-approvers tactic is worth keeping
    (apps/profile/models.py)."""

    user = models.OneToOneField(User, related_name="pricing_migration", on_delete=models.CASCADE)
    provider = models.CharField(max_length=24)  # "stripe" | "paypal"
    old_amount = models.IntegerField()  # 12 or 24
    new_amount = models.IntegerField(default=36)
    renewal_date_at_send = models.DateTimeField(blank=True, null=True)
    email_sent_date = models.DateTimeField(blank=True, null=True)
    price_switched_date = models.DateTimeField(blank=True, null=True)  # Stripe: at send; PayPal: on approval
    paypal_canceled_date = models.DateTimeField(blank=True, null=True)  # set when we cancel a non-approver
    would_cancel_date = models.DateTimeField(
        blank=True, null=True
    )  # shadow mode: staff notified, not canceled
    resubscribed_date = models.DateTimeField(blank=True, null=True)  # later paid sub via any provider
    resubscribed_provider = models.CharField(max_length=24, blank=True, null=True)
    resubscribed_amount = models.IntegerField(blank=True, null=True)  # tier inferred from amount/provider
    # pending|emailed|upgraded|cancelled|would_cancel|skipped_dormant
    # (would_cancel = shadow mode, staff notified only; skipped_dormant = PayPal payer left on the
    # old plan because they were too inactive to be worth force-cancelling -- see
    # Profile.is_dormant_for_paypal_cancel)
    status = models.CharField(max_length=16, default="pending")
    status_changed_date = models.DateTimeField(auto_now=True)
    created_date = models.DateTimeField(auto_now_add=True)

    # Origin providers for the resubscribe switch breakdown: a grandfathered sub is only ever billed
    # via Stripe or PayPal, though it can resubscribe on any provider
    # (apps/monitor/views/newsblur_users.py).
    SWITCH_ORIGINS = ["paypal", "stripe"]

    # The only plan we can see in a resubscribe that isn't already billed yearly. Premium ($36),
    # archive ($99) and yearly pro ($299) charges are annual figures as-is, so this is the one
    # amount that has to be multiplied out to compare against a yearly grandfathered rate
    # (apps/profile/models.py annualized_resubscribe_amount).
    PRO_MONTHLY_AMOUNT = 29

    class Meta:
        indexes = [models.Index(fields=["status"]), models.Index(fields=["provider"])]

    def __str__(self):
        return "%s: $%s -> $%s (%s, %s)" % (
            self.user.username,
            self.old_amount,
            self.new_amount,
            self.provider,
            self.status,
        )

    @staticmethod
    def resub_provider_bucket(provider):
        """Map a resubscribe's PaymentHistory.payment_provider to a destination bucket
        (paypal/stripe/ios/android), or None if it isn't a recognized paid subscription provider
        (apps/profile/models.py)."""
        provider = provider or ""
        if provider == "paypal":
            return "paypal"
        if provider == "stripe":
            return "stripe"
        if provider.startswith("ios"):
            return "ios"
        if provider.startswith("android"):
            return "android"
        return None

    @staticmethod
    def resub_tier_bucket(provider, amount):
        """Map a resubscribe (provider + amount) to premium/archive/pro. Mobile providers encode the
        tier in their name (e.g. ios-pro-subscription, android-archive); Stripe/PayPal only tell us
        the amount, so the tier falls out of the price: $36 premium, $99 archive, $299/yr or $29/mo
        pro (apps/profile/models.py)."""
        provider = provider or ""
        amount = amount or 0
        if "pro" in provider or amount >= 299 or amount == 29:
            return "pro"
        if "archive" in provider or amount in (99, 159):
            return "archive"
        return "premium"

    @classmethod
    def resubscribed_switches(cls):
        """Origin-provider -> destination-provider x tier counts for cancelled subscribers who came
        back with a fresh paid subscription, keyed '<origin>_to_<dest>_<tier>' (e.g.
        'paypal_to_stripe_premium'). Only switches that actually happened are returned -- zero-count
        combos are omitted -- so the dashboard shows real moves instead of a wall of zeros. A
        resubscribe keeps the row's status="cancelled" (it never becomes an upgrade), so this is the
        only place the cancel-then-return outcome is broken down
        (apps/monitor/views/newsblur_users.py)."""
        switches = {}
        rows = cls.objects.filter(status="cancelled", resubscribed_date__isnull=False).only(
            "provider", "resubscribed_provider", "resubscribed_amount"
        )
        for row in rows:
            origin = row.provider if row.provider in cls.SWITCH_ORIGINS else None
            dest = cls.resub_provider_bucket(row.resubscribed_provider)
            if not origin or not dest:
                continue
            tier = cls.resub_tier_bucket(row.resubscribed_provider, row.resubscribed_amount)
            key = "%s_to_%s_%s" % (origin, dest, tier)
            switches[key] = switches.get(key, 0) + 1
        return switches

    @classmethod
    def resubscribe_funnel(cls):
        """Per-origin cancel-then-return funnel: of the subscribers we cancelled (PayPal
        non-approvers are forcibly cancelled), how many have come back on a fresh paid sub vs are
        still gone. Keyed 'resubscribed_<origin>' and 'not_resubscribed_<origin>', so the dashboard
        can chart the resubscribe rate against the forced cancellations -- the total cancelled per
        origin is already exposed as premium_pricing_cancellations_<origin>
        (apps/monitor/views/newsblur_users.py)."""
        funnel = {}
        for origin in cls.SWITCH_ORIGINS:
            cancelled = cls.objects.filter(status="cancelled", provider=origin)
            total = cancelled.count()
            resubscribed = cancelled.filter(resubscribed_date__isnull=False).count()
            funnel["resubscribed_%s" % origin] = resubscribed
            funnel["not_resubscribed_%s" % origin] = total - resubscribed
        return funnel

    @classmethod
    def annualized_resubscribe_amount(cls, provider, amount):
        """Yearly run rate of a resubscribe. Every plan that can show up here already bills yearly
        ($36 premium, $99 archive, $299 pro) except the $29/month pro plan, which has to be
        multiplied out before it can be compared against the yearly grandfathered rate it replaced
        (apps/profile/models.py revenue_delta)."""
        amount = amount or 0
        if cls.resub_tier_bucket(provider, amount) == "pro" and amount == cls.PRO_MONTHLY_AMOUNT:
            return amount * 12
        return amount

    @classmethod
    def revenue_delta(cls):
        """Yearly dollar impact of the whole migration, measured against what these subscribers were
        paying before it started -- the bottom line for whether forcing grandfathered subscribers off
        $12/$24 was worth doing.

        An upgraded subscriber earns (new rate - old rate). A cancelled subscriber who came back
        earns (their new tier's yearly rate - old rate), which is why the ones who return on archive
        are worth six times a plain premium return. A cancelled subscriber who never came back costs
        their entire old rate, because that is revenue we used to collect and no longer do.

        Rows still in flight are worth $0: 'pending' and 'emailed' subscribers haven't been charged
        the new price yet, and 'skipped_dormant' subscribers were deliberately left alone and keep
        paying exactly what they always did.

        Returns 'revenue_gain', 'revenue_loss' (both positive) and 'revenue_net', plus a
        'revenue_net_<origin>' per origin provider so Stripe's near-total success can be told apart
        from PayPal's losses (apps/monitor/views/newsblur_users.py)."""
        gain = 0
        loss = 0
        per_origin = dict((origin, 0) for origin in cls.SWITCH_ORIGINS)
        rows = cls.objects.filter(status__in=["upgraded", "cancelled"]).only(
            "provider",
            "old_amount",
            "new_amount",
            "status",
            "resubscribed_provider",
            "resubscribed_amount",
            "resubscribed_date",
        )
        for row in rows:
            old_amount = row.old_amount or 0
            if row.status == "upgraded":
                delta = (row.new_amount or 0) - old_amount
            elif row.resubscribed_date:
                delta = (
                    cls.annualized_resubscribe_amount(row.resubscribed_provider, row.resubscribed_amount)
                    - old_amount
                )
            else:
                delta = -old_amount
            if delta < 0:
                loss += -delta
            else:
                gain += delta
            if row.provider in per_origin:
                per_origin[row.provider] += delta

        revenue = {"revenue_gain": gain, "revenue_loss": loss, "revenue_net": gain - loss}
        for origin, delta in per_origin.items():
            revenue["revenue_net_%s" % origin] = delta
        return revenue


class PaymentHistory(models.Model):
    # A payment is a financial record, so it outlives the account that made it: deleting the user empties
    # user, and keep_payments_of_deleted_user (apps/profile/models.py) notes who it was in deleted_user_id,
    # the user_id of the account's MDeletedUser.
    user = models.ForeignKey(User, related_name="payments", null=True, blank=True, on_delete=models.SET_NULL)
    deleted_user_id = models.IntegerField(blank=True, null=True)
    payment_date = models.DateTimeField()
    payment_amount = models.IntegerField()
    payment_provider = models.CharField(max_length=32)
    payment_identifier = models.CharField(max_length=100, null=True)
    apple_original_transaction_id = models.CharField(max_length=100, blank=True, null=True, db_index=True)
    apple_expires_date = models.DateTimeField(blank=True, null=True)
    # Set while Apple or Google hasn't confirmed a payment: the plan and expiration to go back to if it never
    # does. recheck_payment (apps/profile/store_receipts.py) clears them or deletes the payment.
    plan_before_check = models.CharField(max_length=16, blank=True, null=True)
    expire_before_check = models.DateTimeField(blank=True, null=True)
    refunded = models.BooleanField(blank=True, null=True)
    # models.py: the plan and the end of the period the provider says this payment was for, as
    # Profile.setup_premium_history reads them from Stripe and PayPal, and as Apple signs them
    # (apps/profile/apple_subscriptions.py). Empty for any other store payment, one made before they were recorded, or
    # one the provider can't say.
    plan = models.CharField(max_length=32, blank=True, null=True)
    period_end = models.DateTimeField(blank=True, null=True)
    # models.py: a payment made in Apple's sandbox, where App Review, TestFlight and sandbox testers buy without being
    # charged (apps/profile/apple_subscriptions.py). It starts and renews a plan like any payment, and no revenue report
    # or payment total counts it.
    sandbox = models.BooleanField(blank=True, null=True)

    def __str__(self):
        return "[%s] $%s/%s %s" % (
            self.payment_date.strftime("%Y-%m-%d"),
            self.payment_amount,
            self.payment_provider,
            "<REFUNDED>" if self.refunded else "",
        )

    class Meta:
        ordering = ["-payment_date"]
        # models.py: finds the payments of one Google Play order and of its renewals, whose order ids are the first
        # order's with a count after two dots (apps/profile/views.py google_play_order_accounts), by an exact match or
        # by how they start.
        indexes = [
            models.Index(
                fields=["payment_identifier"],
                name="payment_identifier_like",
                opclasses=["varchar_pattern_ops"],
            )
        ]

    def canonical(self):
        return {
            "id": self.id,
            "payment_date": self.payment_date.strftime("%Y-%m-%d"),
            "payment_amount": self.payment_amount,
            "payment_provider": self.payment_provider,
            "refunded": self.refunded,
        }

    @classmethod
    def report(cls, months=26):
        output = ""

        def _counter(start_date, end_date, output, payments=None):
            if not payments:
                payments = PaymentHistory.objects.filter(
                    payment_date__gte=start_date, payment_date__lte=end_date
                ).exclude(sandbox=True)
                payments = payments.aggregate(
                    avg=Avg("payment_amount"), sum=Sum("payment_amount"), count=Count("id")
                )
            output += "%s-%02d-%02d - %s-%02d-%02d:\t$%.2f\t$%-6s\t%-4s\n" % (
                start_date.year,
                start_date.month,
                start_date.day,
                end_date.year,
                end_date.month,
                end_date.day,
                round(payments["avg"] if payments["avg"] else 0, 2),
                payments["sum"] if payments["sum"] else 0,
                payments["count"],
            )

            return payments, output

        output += "\nMonthly Totals:\n"
        for m in reversed(list(range(months))):
            now = datetime.datetime.now()
            start_date = datetime.datetime(now.year, now.month, 1) - dateutil.relativedelta.relativedelta(
                months=m
            )
            end_time = start_date + datetime.timedelta(days=31)
            end_date = datetime.datetime(end_time.year, end_time.month, 1) - datetime.timedelta(seconds=1)
            total, output = _counter(start_date, end_date, output)
            total = total["sum"]

        output += "\nMTD Totals:\n"
        years = datetime.datetime.now().year - 2009
        this_mtd_avg = 0
        last_mtd_avg = 0
        last_mtd_sum = 0
        this_mtd_sum = 0
        last_mtd_count = 0
        this_mtd_count = 0
        for y in reversed(list(range(years))):
            now = datetime.datetime.now()
            start_date = datetime.datetime(now.year, now.month, 1) - dateutil.relativedelta.relativedelta(
                years=y
            )
            end_date = now - dateutil.relativedelta.relativedelta(years=y)
            if end_date > now:
                end_date = now
            count, output = _counter(start_date, end_date, output)
            if end_date.year != now.year:
                last_mtd_avg = count["avg"] or 0
                last_mtd_sum = count["sum"] or 0
                last_mtd_count = count["count"]
            else:
                this_mtd_avg = count["avg"] or 0
                this_mtd_sum = count["sum"] or 0
                this_mtd_count = count["count"]

        output += "\nCurrent Month Totals:\n"
        years = datetime.datetime.now().year - 2009
        last_month_avg = 0
        last_month_sum = 0
        last_month_count = 0
        for y in reversed(list(range(years))):
            now = datetime.datetime.now()
            start_date = datetime.datetime(now.year, now.month, 1) - dateutil.relativedelta.relativedelta(
                years=y
            )
            end_time = start_date + datetime.timedelta(days=31)
            end_date = datetime.datetime(end_time.year, end_time.month, 1) - datetime.timedelta(seconds=1)
            if end_date > now:
                payments = {
                    "avg": this_mtd_avg / (max(1, last_mtd_avg) / float(max(1, last_month_avg))),
                    "sum": int(round(this_mtd_sum / (max(1, last_mtd_sum) / float(max(1, last_month_sum))))),
                    "count": int(
                        round(this_mtd_count / (max(1, last_mtd_count) / float(max(1, last_month_count))))
                    ),
                }
                _, output = _counter(start_date, end_date, output, payments=payments)
            else:
                count, output = _counter(start_date, end_date, output)
                last_month_avg = count["avg"] or 0
                last_month_sum = count["sum"] or 0
                last_month_count = count["count"]

        output += "\nYTD Totals:\n"
        years = datetime.datetime.now().year - 2009
        this_ytd_avg = 0
        last_ytd_avg = 0
        this_ytd_sum = 0
        last_ytd_sum = 0
        this_ytd_count = 0
        last_ytd_count = 0
        for y in reversed(list(range(years))):
            now = datetime.datetime.now()
            start_date = datetime.datetime(now.year, 1, 1) - dateutil.relativedelta.relativedelta(years=y)
            end_date = now - dateutil.relativedelta.relativedelta(years=y)
            count, output = _counter(start_date, end_date, output)
            if end_date.year != now.year:
                last_ytd_avg = count["avg"] or 0
                last_ytd_sum = count["sum"] or 0
                last_ytd_count = count["count"]
            else:
                this_ytd_avg = count["avg"] or 0
                this_ytd_sum = count["sum"] or 0
                this_ytd_count = count["count"]

        output += "\nYearly Totals:\n"
        years = datetime.datetime.now().year - 2009
        last_year_avg = 0
        last_year_sum = 0
        last_year_count = 0
        annual = 0
        for y in reversed(list(range(years))):
            now = datetime.datetime.now()
            start_date = datetime.datetime(now.year, 1, 1) - dateutil.relativedelta.relativedelta(years=y)
            end_date = (
                datetime.datetime(now.year, 1, 1)
                - dateutil.relativedelta.relativedelta(years=y - 1)
                - datetime.timedelta(seconds=1)
            )
            if end_date > now:
                payments = {
                    "avg": this_ytd_avg / (max(1, last_ytd_avg) / float(max(1, last_year_avg))),
                    "sum": int(round(this_ytd_sum / (max(1, last_ytd_sum) / float(max(1, last_year_sum))))),
                    "count": int(
                        round(this_ytd_count / (max(1, last_ytd_count) / float(max(1, last_year_count))))
                    ),
                }
                count, output = _counter(start_date, end_date, output, payments=payments)
                annual = count["sum"]
            else:
                count, output = _counter(start_date, end_date, output)
                last_year_avg = count["avg"] or 0
                last_year_sum = count["sum"] or 0
                last_year_count = count["count"]

        total = cls.objects.exclude(sandbox=True).aggregate(sum=Sum("payment_amount"))
        output += "\nTotal: $%s\n" % total["sum"]

        print(output)

        return {"annual": annual, "output": output}


def keep_payments_of_deleted_user(sender, instance, **kwargs):
    """Runs however the user is deleted, just before apps/profile/models.py PaymentHistory.user is emptied."""
    PaymentHistory.objects.filter(user=instance).update(deleted_user_id=instance.pk)


pre_delete.connect(keep_payments_of_deleted_user, sender=User)


class MGiftCode(mongo.Document):
    gifting_user_id = mongo.IntField()
    receiving_user_id = mongo.IntField()
    gift_code = mongo.StringField(max_length=12)
    duration_days = mongo.IntField()
    payment_amount = mongo.IntField()
    gift_tier = mongo.StringField(default="premium")  # "premium", "archive", "pro"
    stripe_payment_intent_id = mongo.StringField()
    stripe_refund_id = mongo.StringField()
    redeemed_date = mongo.DateTimeField()
    expires_date = mongo.DateTimeField()  # 90 days after creation for auto-refund
    is_staff_gift = mongo.BooleanField(default=False)
    created_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "gift_codes",
        "allow_inheritance": False,
        "indexes": ["gifting_user_id", "receiving_user_id", "gift_code", "created_date"],
    }

    TIER_PRICES = {
        "premium": 36,
        "archive": 99,
        "pro": 299,
    }

    def __str__(self):
        return "%s gifted %s on %s: %s (redeemed %s times)" % (
            self.gifting_user_id,
            self.receiving_user_id,
            self.created_date,
            self.gift_code,
            self.redeemed,
        )

    @property
    def redeemed(self):
        redeemed_code = MRedeemedCode.objects.filter(gift_code=self.gift_code)
        return len(redeemed_code)

    @staticmethod
    def create_code(gift_code=None):
        u = str(uuid.uuid4())
        code = u[:8] + u[9:13]
        if gift_code:
            code = gift_code + code[len(gift_code) :]
        return code

    @classmethod
    def add(
        cls,
        gift_code=None,
        duration=0,
        gifting_user_id=None,
        receiving_user_id=None,
        payment=0,
        gift_tier="premium",
        stripe_payment_intent_id=None,
        is_staff_gift=False,
    ):
        expires_date = datetime.datetime.now() + datetime.timedelta(days=90)
        return cls.objects.create(
            gift_code=cls.create_code(gift_code),
            gifting_user_id=gifting_user_id,
            receiving_user_id=receiving_user_id,
            duration_days=duration,
            payment_amount=payment,
            gift_tier=gift_tier,
            stripe_payment_intent_id=stripe_payment_intent_id,
            is_staff_gift=is_staff_gift,
            expires_date=expires_date,
        )


class MRedeemedCode(mongo.Document):
    user_id = mongo.IntField()
    gift_code = mongo.StringField()
    redeemed_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "redeemed_codes",
        "allow_inheritance": False,
        "indexes": ["user_id", "gift_code", "redeemed_date"],
    }

    def __str__(self):
        return "%s redeemed %s on %s" % (self.user_id, self.gift_code, self.redeemed_date)

    @classmethod
    def record(cls, user_id, gift_code):
        cls.objects.create(user_id=user_id, gift_code=gift_code)

    @classmethod
    def redeem(cls, user, gift_code):
        newsblur_gift_code = MGiftCode.objects.filter(gift_code__iexact=gift_code)
        if newsblur_gift_code:
            newsblur_gift_code = newsblur_gift_code[0]
            PaymentHistory.objects.create(
                user=user,
                payment_date=datetime.datetime.now(),
                payment_amount=newsblur_gift_code.payment_amount,
                payment_provider="newsblur-gift",
            )
            # Mark the gift code as redeemed
            newsblur_gift_code.redeemed_date = datetime.datetime.now()
            newsblur_gift_code.save()

        else:
            # Thinkup / Good Web Bundle
            PaymentHistory.objects.create(
                user=user,
                payment_date=datetime.datetime.now(),
                payment_amount=12,
                payment_provider="good-web-bundle",
            )
        cls.record(user.pk, gift_code)

        # Activate the appropriate tier based on the gift
        gift_tier = getattr(newsblur_gift_code, "gift_tier", "premium") if newsblur_gift_code else "premium"
        if gift_tier == "pro":
            user.profile.activate_pro()
        elif gift_tier == "archive":
            user.profile.activate_archive()
        else:
            user.profile.activate_premium()
        logging.user(user, "~FG~BBRedeeming gift code: %s (tier: %s)~FW" % (gift_code, gift_tier))

        from apps.profile.tasks import EmailStaffNotification

        gifter_username = "unknown"
        if newsblur_gift_code:
            try:
                gifter = User.objects.get(pk=newsblur_gift_code.gifting_user_id)
                gifter_username = gifter.username
            except User.DoesNotExist:
                pass
        tier_names = {"premium": "Premium", "archive": "Premium Archive", "pro": "Premium Pro"}
        EmailStaffNotification.delay(
            event_type="gift_redeemed",
            subject="Gift redeemed: %s claimed %s from %s"
            % (user.username, tier_names.get(gift_tier, "Premium"), gifter_username),
            body="%s redeemed gift code %s (%s) from %s."
            % (user.username, gift_code, tier_names.get(gift_tier, "Premium"), gifter_username),
        )


class MReferral(mongo.Document):
    referrer_user_id = mongo.IntField()
    referred_user_id = mongo.IntField(unique=True)
    referred_username = mongo.StringField()
    created_date = mongo.DateTimeField(default=datetime.datetime.now)
    payment_date = mongo.DateTimeField()
    payment_amount = mongo.IntField(default=0)
    payment_tier = mongo.StringField()  # "premium", "archive", "pro"
    credit_days_awarded = mongo.IntField(default=0)
    credit_awarded_date = mongo.DateTimeField()
    status = mongo.StringField(default="pending")  # "pending", "converted"

    meta = {
        "collection": "referrals",
        "allow_inheritance": False,
        "indexes": ["referrer_user_id", "referred_user_id", "status", "created_date"],
    }

    TIER_YEARLY_COST = {
        "premium": 36,
        "archive": 99,
        "archive_extra": 159,
        "pro": 299,
    }

    def __str__(self):
        return "%s referred %s on %s (status: %s)" % (
            self.referrer_user_id,
            self.referred_username,
            self.created_date,
            self.status,
        )

    @classmethod
    def create_referral(cls, referrer_user_id, referred_user_id, referred_username):
        if cls.check_circular(referrer_user_id, referred_user_id):
            logging.debug(" ---> Circular referral blocked: %s -> %s" % (referrer_user_id, referred_user_id))
            return None
        try:
            referral = cls.objects.create(
                referrer_user_id=referrer_user_id,
                referred_user_id=referred_user_id,
                referred_username=referred_username,
            )
            logging.debug(" ---> Referral created: %s referred %s" % (referrer_user_id, referred_username))
            from apps.profile.tasks import EmailStaffNotification

            try:
                referrer = User.objects.get(pk=referrer_user_id)
                referrer_username = referrer.username
            except User.DoesNotExist:
                referrer_username = str(referrer_user_id)
            EmailStaffNotification.delay(
                event_type="referral_signup",
                subject="Referral signup: %s signed up via %s" % (referred_username, referrer_username),
                body="%s signed up using %s's referral link. Pending until they subscribe."
                % (referred_username, referrer_username),
            )
            return referral
        except mongo.NotUniqueError:
            logging.debug(" ---> Referral already exists for user %s" % referred_user_id)
            return None

    @classmethod
    def check_circular(cls, referrer_user_id, referred_user_id):
        return cls.objects(referrer_user_id=referred_user_id, referred_user_id=referrer_user_id).count() > 0

    @classmethod
    def award_credit(cls, referred_user_id, payment_amount, payment_tier):
        from apps.profile.tasks import EmailReferralCredit

        referral = cls.objects(referred_user_id=referred_user_id, status="pending").first()
        if not referral:
            return

        # Atomically update to prevent double-awarding
        updated = cls.objects(id=referral.id, status="pending").update_one(set__status="converting")
        if not updated:
            return

        try:
            referrer = User.objects.get(pk=referral.referrer_user_id)
        except User.DoesNotExist:
            cls.objects(id=referral.id).update_one(set__status="pending")
            return

        # Determine referrer's current tier for credit calculation
        profile = referrer.profile
        team_grant = team_pro_grant(referrer.pk)
        if team_grant:
            # A teammate's flags show team Pro (apps/team/grants.py); their credit follows the plan they have.
            own_tier = team_grant.own_tier
            referrer_tier = own_tier if own_tier in cls.TIER_YEARLY_COST else "premium"
        elif profile.is_pro:
            referrer_tier = "pro"
        elif profile.is_archive and profile.is_archive_extra:
            referrer_tier = "archive_extra"
        elif profile.is_archive:
            referrer_tier = "archive"
        elif profile.is_premium:
            referrer_tier = "premium"
        else:
            referrer_tier = "premium"  # Free users get Premium time

        # Credit is proportional: (payment / referrer_yearly_cost) * 12 months,
        # capped at 12. Annual referrals (Premium/Archive) earn the referrer at
        # least 2 months; monthly referrals (Pro) earn at least 1 month.
        referrer_yearly = cls.TIER_YEARLY_COST.get(referrer_tier, 36)

        if payment_amount >= referrer_yearly:
            credit_months = 12
        else:
            is_annual_referral = payment_tier in ("premium", "archive", "archive_extra")
            min_months = 2 if is_annual_referral else 1
            credit_months = min(12, max(min_months, round(payment_amount / referrer_yearly * 12)))

        credit_days = credit_months * 30

        if credit_days > 0:
            profile.extend_premium_by_days(credit_days, tier=referrer_tier)

        cls.objects(id=referral.id).update_one(
            set__status="converted",
            set__payment_date=datetime.datetime.now(),
            set__payment_amount=payment_amount,
            set__payment_tier=payment_tier,
            set__credit_days_awarded=credit_days,
            set__credit_awarded_date=datetime.datetime.now(),
        )

        logging.debug(
            " ---> Referral credit awarded: %s gets %s days of %s (referred user %s paid $%s for %s)"
            % (referrer.username, credit_days, referrer_tier, referred_user_id, payment_amount, payment_tier)
        )

        EmailReferralCredit.delay(
            referrer_user_id=referral.referrer_user_id,
            referred_username=referral.referred_username,
            credit_days=credit_days,
            referrer_tier=referrer_tier,
        )

    @classmethod
    def get_referral_stats(cls, user_id):
        referrals = cls.objects(referrer_user_id=user_id)
        pending = referrals.filter(status="pending").count()
        converted = referrals.filter(status="converted").count()
        total_days = sum(r.credit_days_awarded for r in referrals.filter(status="converted"))
        return {
            "pending": pending,
            "converted": converted,
            "total_days_earned": total_days,
            "total_referrals": pending + converted,
            "referrals": [
                {
                    "username": r.referred_username,
                    "date": r.created_date.strftime("%Y-%m-%d") if r.created_date else None,
                    "status": r.status,
                    "credit_days": r.credit_days_awarded,
                    "payment_tier": r.payment_tier,
                }
                for r in referrals.order_by("-created_date")
            ],
        }


class MCustomStyling(mongo.Document):
    user_id = mongo.IntField(unique=True)
    custom_css = mongo.StringField()
    custom_js = mongo.StringField()
    updated_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "custom_styling",
        "allow_inheritance": False,
        "indexes": ["user_id"],
    }

    def __str__(self):
        return "%s custom style %s/%s %s" % (
            self.user_id,
            len(self.custom_css) if self.custom_css else "-",
            len(self.custom_js) if self.custom_js else "-",
            self.updated_date,
        )

    def canonical(self):
        return {
            "css": self.custom_css,
            "js": self.custom_js,
        }

    @classmethod
    def get_user(cls, user_id):
        try:
            styling = cls.objects.get(user_id=user_id)
        except cls.DoesNotExist:
            return None

        return styling

    @classmethod
    def save_user(cls, user_id, css, js):
        styling = cls.get_user(user_id)
        if not css and not js:
            if styling:
                styling.delete()
            return

        if not styling:
            styling = cls.objects.create(user_id=user_id)

        styling.custom_css = css
        styling.custom_js = js
        styling.save()


class MDashboardRiver(mongo.Document):
    user_id = mongo.IntField(unique_with=())
    river_id = mongo.StringField()
    river_side = mongo.StringField()
    river_order = mongo.IntField()

    meta = {
        "collection": "dashboard_river",
        "allow_inheritance": False,
        "indexes": [
            "user_id",
            {
                "fields": ["user_id", "river_id", "river_side", "river_order"],
                "unique": True,
            },
        ],
        "ordering": ["river_order"],
    }

    def __str__(self):
        try:
            u = User.objects.get(pk=self.user_id)
        except User.DoesNotExist:
            u = "<missing user>"
        return f"{u} ({self.river_side}/{self.river_order}): {self.river_id}"

    def canonical(self):
        return {
            "river_id": self.river_id,
            "river_side": self.river_side,
            "river_order": self.river_order,
        }

    @classmethod
    def get_user_rivers(cls, user_id):
        return cls.objects(user_id=user_id)

    @classmethod
    def remove_river(cls, user_id, river_side, river_order):
        try:
            river = cls.objects.get(user_id=user_id, river_side=river_side, river_order=river_order)
        except cls.DoesNotExist:
            return

        river.delete()

        for r, river in enumerate(cls.objects.filter(user_id=user_id, river_side=river_side)):
            if river.river_order != r:
                logging.debug(f" ---> Rebalancing {river} from {river.river_order} to {r}")
                river.river_order = r
                river.save()

    @classmethod
    def save_user(cls, user_id, river_id, river_side, river_order):
        try:
            river = cls.objects.get(user_id=user_id, river_side=river_side, river_order=river_order)
        except cls.DoesNotExist:
            river = None

        if not river:
            river = cls.objects.create(
                user_id=user_id, river_id=river_id, river_side=river_side, river_order=river_order
            )

        river.river_id = river_id
        river.river_side = river_side
        river.river_order = river_order
        river.save()


class RNewUserQueue:
    KEY = "new_user_queue"

    @classmethod
    def activate_next(cls):
        count = cls.user_count()
        if not count:
            return

        user_id = cls.pop_user()
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            logging.debug(
                "~FRCan't activate free account, can't find user ~SB%s~SN. ~FB%s still in queue."
                % (user_id, count - 1)
            )
            return

        logging.user(
            user,
            "~FBActivating free account (%s / %s). %s still in queue."
            % (user.email, user.profile.last_seen_ip, (count - 1)),
        )

        user.profile.activate_free()

    @classmethod
    def activate_all(cls):
        count = cls.user_count()
        if not count:
            logging.debug("~FBNo users to activate, sleeping...")
            return

        for i in range(count):
            cls.activate_next()

    @classmethod
    def add_user(cls, user_id):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        now = time.time()

        r.zadd(cls.KEY, {user_id: now})

    @classmethod
    def user_count(cls):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        count = r.zcard(cls.KEY)

        return count

    @classmethod
    def user_position(cls, user_id):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        position = r.zrank(cls.KEY, user_id)
        if position is None:
            return -1
        if position >= 0:
            return position + 1

    @classmethod
    def pop_user(cls):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        user = r.zrange(cls.KEY, 0, 0)[0]
        r.zrem(cls.KEY, user)

        return user


class MDeletedUser(mongo.Document):
    """Archive of deleted user data for analytics and tracking."""

    # User identifiers
    user_id = mongo.IntField(required=True)
    username = mongo.StringField(max_length=255)
    email = mongo.StringField(max_length=255)

    # Dates
    date_joined = mongo.DateTimeField()
    date_deleted = mongo.DateTimeField(default=datetime.datetime.now)
    last_seen_on = mongo.DateTimeField()
    last_seen_ip = mongo.StringField(max_length=50)
    timezone = mongo.StringField(max_length=50)

    # Subscription status at deletion
    is_premium = mongo.BooleanField(default=False)
    is_premium_trial = mongo.BooleanField(default=False)
    is_archive = mongo.BooleanField(default=False)
    is_pro = mongo.BooleanField(default=False)
    premium_expire = mongo.DateTimeField()
    premium_renewal = mongo.BooleanField(default=False)

    # Payment data
    payment_count = mongo.IntField(default=0)
    total_payments = mongo.IntField(default=0)  # in dollars
    payment_history = mongo.ListField(mongo.DictField())  # [{date, amount, provider}]
    stripe_id = mongo.StringField(max_length=255)
    stripe_ids = mongo.ListField(mongo.StringField())
    paypal_email = mongo.StringField(max_length=255)
    paypal_ids = mongo.ListField(mongo.StringField())
    cancellation_succeeded = mongo.BooleanField(default=False)

    # Usage stats
    feeds_count = mongo.IntField(default=0)
    feed_opens = mongo.IntField(default=0)
    read_story_count = mongo.IntField(default=0)
    starred_stories_count = mongo.IntField(default=0)
    shared_stories_count = mongo.IntField(default=0)

    # Social stats
    following_count = mongo.IntField(default=0)
    follower_count = mongo.IntField(default=0)

    # Training stats (from classifiers)
    training = mongo.DictField()  # {title_ps, title_ng, tag_ps, tag_ng, etc.}

    meta = {
        "collection": "deleted_users",
        "indexes": [
            "user_id",
            "date_deleted",
        ],
        "allow_inheritance": False,
    }
