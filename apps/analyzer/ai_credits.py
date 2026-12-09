"""Monthly usage credits for natural language classifiers and X feeds.

ai_credits.py: A credit is a thousandth of a cent ($0.00001), so 1 cent buys 1,000 credits.
A text classifier uses about 1.4 credits a story, an image classifier about 10, an X post
750 credits ($0.0075, 1.5x the $0.005 X API v2 Post read), and an X profile lookup 1,500
credits ($0.015, cached 30 days, 1.5x the $0.010 User read). Every paid plan includes credits
each month, in the reader's own calendar month. Once they're used, classifiers pause until the
1st, unless the reader turned on usage billing. X feeds always require usage billing (available
on any plan, including Free) and share the same credit pool, monthly limit, and Stripe invoice
(apps/profile/views.py setup_usage_billing). Readers who set up usage billing before credits
keep their metered subscription, and its card pays for their credits.

Spending is counted in Redis in millionths of a dollar. Whole credits past the included ones
add up as unbilled credits, kept by the month they were used in. Once a month is over
(ChargeMonthlyAICreditOverage in apps/profile/tasks.py) a Stripe invoice charges the past
months' credits, if they come to at least $5 (MINIMUM_CHARGE_CREDITS); a smaller amount waits
for a later month. Within a month, the reader's first invoice charges right away once unbilled
credits reach $5 (FIRST_IMMEDIATE_CHARGE_CREDITS); subsequent invoices charge right away at
$10 (IMMEDIATE_CHARGE_CREDITS), keeping Stripe fees bounded while capping runaway bills.
"""

import calendar
import datetime
import json
import math
from collections import namedtuple

import redis
from django.conf import settings

from utils import log as logging
from vendor.timezones.utilities import localtime_for_timezone

# ai_credits.py: Credits included each month. Premium Pro is checked first since it
# sets is_archive and is_premium too, then Premium Archive, then Premium.
MONTHLY_CREDITS_PRO = 100_000
MONTHLY_CREDITS_ARCHIVE = 10_000
MONTHLY_CREDITS_PREMIUM = 100

# ai_credits.py: A team's owner holds the credits everyone on the team spends, this many for each person active on it
# in a month, the owner included, and never fewer than Premium Pro's (team_credits).
MONTHLY_CREDITS_PER_TEAMMATE = 10_000

# ai_credits.py: Premium included 1,000 credits a month when credits began in November 2026, and
# 100 from December on. Premium readers keep the 1,000 they started with until November ends.
PREMIUM_LAUNCH_MONTH = "2026-11"
MONTHLY_CREDITS_PREMIUM_LAUNCH_MONTH = 1_000

CREDIT_USD = 0.00001
MICRODOLLARS_PER_CREDIT = 10
CREDITS_PER_CENT = 1_000

# ai_credits.py: Sort by relevance's AI matching of stories against a reader's interests, and the learning of those
# interests from their More and Less presses (apps/relevance/matching.py, apps/relevance/interests.py). They spend
# only the credits a plan includes, and only while less than INCLUDED_ONLY_FRACTION of the month's are used, so
# natural language classifiers keep the rest: each request is reserved before it is made (reserve_included_only) and
# never made when its most possible cost would take the month past that line. Their spending is settled apart
# (_SPEND_INCLUDED_ONLY): the month counts it only as far as keeps the month below the included credits, even when
# classifiers spent past them while the request was in flight, so it never creates or enlarges credits past the plan,
# and none of it is ever charged, usage billing or not. It is counted in full by feature (included_only_state), so
# the credits screen can tell it from classifiers.
INCLUDED_ONLY_FEATURES = ("relevance_matching", "relevance_interests")

# ai_credits.py: The features LLMCostTracker records for AI filters and relevance. Ask AI, briefings and
# the rest are part of their plans and never spend credits.
CREDIT_FEATURES = (
    "story_classification",
    "vision_classification",
    "classifier_description",
) + INCLUDED_ONLY_FEATURES

# ai_credits.py: What one story costs a filter, from Jev's charges on real readers' filters:
# about $0.000014 through a text filter and $0.0001 through an image filter, which reads up to
# three images (apps/analyzer/jev.py MAX_IMAGES_PER_STORY). The trainer multiplies these by how
# many stories a site published last month to estimate a filter.
TEXT_STORY_CREDITS = 1.4
IMAGE_STORY_CREDITS = 10

# ai_credits.py: The reader sees a notice once this much of the month's credits is used.
WARNING_FRACTION = 0.8
# ai_credits.py: The share of the month's included credits the INCLUDED_ONLY_FEATURES may take the month to, the one
# where readers are warned, so a reader's classifiers always have the last fifth of the month to themselves.
INCLUDED_ONLY_FRACTION = WARNING_FRACTION
# ai_credits.py: How long what the INCLUDED_ONLY_FEATURES' requests in flight reserve is kept from the last
# reservation, should a worker stop before giving its reservation back: far longer than any request takes.
HELD_SECONDS = 10 * 60

# ai_credits.py: The forecast projects the pace of the last week onto the rest of the month,
# so a filter added mid-month predicts from the days it has run, not from the whole month.
PACE_DAYS = 7

# ai_credits.py: A charge is never under $5 (keeps Stripe's $0.30 fixed fee under 9%).
# Smaller amounts wait across months until they reach $5.
MINIMUM_CHARGE_CREDITS = 500_000

# ai_credits.py: First immediate usage charge fires at $5; once the reader has at least one
# paid usage invoice, subsequent immediate charges fire at $10.
FIRST_IMMEDIATE_CHARGE_CREDITS = 500_000
IMMEDIATE_CHARGE_CREDITS = 1_000_000

# ai_credits.py: X API v2 wholesale rates and default 1.5x markup (50% profit on cost).
X_PRICE_MULTIPLIER = 1.5
X_RAW_POST_USD = 0.005
X_RAW_LOOKUP_USD = 0.010
X_POST_MICRODOLLARS = 7_500  # $0.0075 = 750 credits per post
X_LOOKUP_MICRODOLLARS = 15_000  # $0.015 = 1,500 credits per 30-day profile lookup
X_POST_CREDITS = X_POST_MICRODOLLARS // MICRODOLLARS_PER_CREDIT
X_LOOKUP_CREDITS = X_LOOKUP_MICRODOLLARS // MICRODOLLARS_PER_CREDIT
X_CHARGE_DEDUP_TTL = 7 * 24 * 60 * 60

# ai_credits.py: Marks the Stripe invoices usage billing creates, for the account dialog's list
# of charges and the payment webhooks (apps/profile/models.py).
INVOICE_PURPOSE = "ai_credits"

KEY_PREFIX = "AICR"
MONTH_KEY_TTL = 100 * 24 * 60 * 60
DAY_KEY_TTL = (PACE_DAYS + 2) * 24 * 60 * 60
UNBILLED_KEY_TTL = 400 * 24 * 60 * 60

# ai_credits.py: In one step, so two workers finishing requests at the same moment can't both
# count the same credit: raises this month's count of overage credits (KEYS[1]) to the number
# due, adds the new ones to the month's field (ARGV[4]) in the reader's unbilled credits hash
# (KEYS[2]), and returns all of the reader's unbilled credits.
_COUNT_OVERAGE_CREDITS = """
local due = tonumber(ARGV[1])
local counted = tonumber(redis.call('GET', KEYS[1]) or '0')
if due > counted then
    redis.call('SET', KEYS[1], due, 'EX', tonumber(ARGV[2]))
    redis.call('HINCRBY', KEYS[2], ARGV[4], due - counted)
    redis.call('EXPIRE', KEYS[2], tonumber(ARGV[3]))
end
local total = 0
for _, credits in ipairs(redis.call('HVALS', KEYS[2])) do
    total = total + tonumber(credits)
end
return total
"""

# ai_credits.py: Takes the reader's unbilled credits (KEYS[1]) from every month before ARGV[2],
# or from every month when ARGV[2] is empty, if they add up to at least ARGV[1]. In one step,
# so two charges running at once can't both take them. Returns month, credits, month, credits...
_TAKE_UNBILLED_CREDITS = """
local fields = redis.call('HGETALL', KEYS[1])
local taken = {}
local total = 0
for i = 1, #fields, 2 do
    if ARGV[2] == '' or fields[i] < ARGV[2] then
        table.insert(taken, fields[i])
        table.insert(taken, fields[i + 1])
        total = total + tonumber(fields[i + 1])
    end
end
if total == 0 or total < tonumber(ARGV[1]) then
    return {}
end
for i = 1, #taken, 2 do
    redis.call('HDEL', KEYS[1], taken[i])
end
return taken
"""


# ai_credits.py: Settles a pending invoice (ARGV[1]) whose credits can be charged again, in one
# step: removing it from the reader's pending invoices (KEYS[1]) claims its credits, and they go
# back to their months in the unbilled hash (KEYS[2]). Returns 0 when another charge got there
# first, so the credits only ever go back once.
_RETURN_PENDING_CREDITS = """
local taken = redis.call('HGET', KEYS[1], ARGV[1])
if not taken then
    return 0
end
redis.call('HDEL', KEYS[1], ARGV[1])
local months = cjson.decode(taken)
for month, credits in pairs(months) do
    redis.call('HINCRBY', KEYS[2], month, credits)
end
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[2]))
return 1
"""


# ai_credits.py: Drops the reader (ARGV[1]) from the readers with pending invoices (KEYS[2]) once
# their pending invoices (KEYS[1]) are all settled, in one step, so an invoice a charge leaves
# pending at the same moment keeps them on the list.
_FORGET_SETTLED_READER = """
if redis.call('HLEN', KEYS[1]) == 0 then
    redis.call('SREM', KEYS[2], ARGV[1])
end
return 0
"""


# ai_credits.py: Reserves the most an INCLUDED_ONLY_FEATURES request can cost (ARGV[2], in millionths of a dollar)
# before it is made, in one step, so requests made at the same moment by several workers each count the others'
# reservations: only when the month's spending so far (KEYS[1]), what the requests still in flight have reserved
# (KEYS[2]) and this cost together stay within the line (ARGV[1]) is it added to the reservations, which last ARGV[3]
# seconds from the last one. Returns 1 when it was reserved, 0 when the request must not be made.
_RESERVE_INCLUDED_ONLY = """
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
local held = tonumber(redis.call('GET', KEYS[2]) or '0')
if used + held + tonumber(ARGV[2]) > tonumber(ARGV[1]) then
    return 0
end
redis.call('INCRBY', KEYS[2], ARGV[2])
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[3]))
return 1
"""

# ai_credits.py: Settles what one INCLUDED_ONLY_FEATURES request cost (ARGV[1], in millionths of a dollar) in one step,
# whatever else is being spent at the same moment. The month's count (KEYS[1]) and the day's (KEYS[2]) take only the
# part that keeps the month below the plan's included credits (ARGV[2]), so this request never takes the month to them
# or past them, and so never creates or enlarges what _count_overage counts and never pauses classifiers. Its whole
# cost goes into its feature's field (ARGV[3]) of the month's hash by feature (KEYS[3]), and the part the month
# didn't take into that hash's past_included field. ARGV[4] and ARGV[5] are the month's and the day's lifetimes.
# Returns the part the month took.
_SPEND_INCLUDED_ONLY = """
local cost, included = tonumber(ARGV[1]), tonumber(ARGV[2])
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
local counted = math.min(cost, math.max(0, included - 1 - used))
if counted > 0 then
    redis.call('INCRBY', KEYS[1], counted)
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[4]))
    redis.call('INCRBY', KEYS[2], counted)
    redis.call('EXPIRE', KEYS[2], tonumber(ARGV[5]))
end
redis.call('HINCRBY', KEYS[3], ARGV[3], cost)
if cost > counted then
    redis.call('HINCRBY', KEYS[3], 'past_included', cost - counted)
end
redis.call('EXPIRE', KEYS[3], tonumber(ARGV[4]))
return counted
"""

# ai_credits.py: Gives back what one request reserved (ARGV[1]) once it is done, when the reservations (KEYS[1]) are
# still there, never below nothing.
_RELEASE_INCLUDED_ONLY = """
local held = tonumber(redis.call('GET', KEYS[1]) or '0')
if held <= 0 then
    return 0
end
local left = math.max(0, held - tonumber(ARGV[1]))
redis.call('SET', KEYS[1], left, 'KEEPTTL')
return left
"""


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_POOL)


def is_unlimited():
    """True on a server without Stripe usage billing, like a self-hosted NewsBlur, whose owner
    pays for Jev directly. Credits there are never counted against anyone.

    ai_credits.py: A server that still only has the per-classification prices from before
    credits counts them too, so a deploy that lands before AI_CREDITS_USAGE_BILLING is set
    can't leave filters running without a limit.
    """
    return not (
        getattr(settings, "AI_CREDITS_USAGE_BILLING", False)
        or getattr(settings, "STRIPE_PRICE_TEXT_CLASSIFICATION", "")
    )


def is_billing_available():
    """Whether readers can turn on usage billing for credits past their plan's."""
    return bool(getattr(settings, "AI_CREDITS_USAGE_BILLING", False))


def monthly_credits(profile):
    """The credits this reader's plan includes each month: for the owner of an active team, the team's (team_credits)."""
    if profile.is_pro:
        # ai_credits.py: the team lookup credits_profile made already (apps/profile/models.py credits_team), so an
        # account on no team runs nothing more here.
        team = profile.credits_team
        if team and team.owner_id == profile.user_id:
            return team_credits(profile, team)
        return MONTHLY_CREDITS_PRO
    if profile.is_archive:
        return MONTHLY_CREDITS_ARCHIVE
    if profile.is_premium:
        if _month(_now_local(profile)) == PREMIUM_LAUNCH_MONTH:
            return MONTHLY_CREDITS_PREMIUM_LAUNCH_MONTH
        return MONTHLY_CREDITS_PREMIUM
    return 0


def team_credits(owner_profile, team):
    """The credits an active team's owner holds this credit month for everyone on the team: MONTHLY_CREDITS_PER_TEAMMATE
    for each person active in the busiest UTC billing month that counts for it (apps/team/credits.py active_people), and
    never fewer than MONTHLY_CREDITS_PRO. They grow as soon as another teammate first reads, and never drop until the
    owner's credit month turns."""
    from apps.team.credits import active_people

    people = active_people(team, _now_local(owner_profile), owner_profile.timezone)
    return max(MONTHLY_CREDITS_PRO, MONTHLY_CREDITS_PER_TEAMMATE * people)


def upgrade_credits(profile):
    """Premium Archive's monthly credits, for a reader whose plan is Premium alone, which the
    web, iOS and Android offer as an upgrade wherever they show the reader's credits."""
    if profile.is_premium and not profile.is_archive and not profile.is_pro:
        return MONTHLY_CREDITS_ARCHIVE
    return None


def has_usage_billing(profile):
    """Whether credits past the plan's are charged to the card the reader saved on Stripe."""
    return bool(profile.is_usage_billing and profile.stripe_id and is_billing_available())


def _now_local(profile):
    return localtime_for_timezone(datetime.datetime.now(), profile.timezone)


def _month(local_now):
    return local_now.strftime("%Y-%m")


def _month_key(user_id, month):
    return "%s:%s:%s" % (KEY_PREFIX, user_id, month)


def _day_key(user_id, day):
    return "%s:%s:d:%s" % (KEY_PREFIX, user_id, day.isoformat())


def _overage_key(user_id, month):
    return "%s:%s:%s:overage" % (KEY_PREFIX, user_id, month)


def _included_only_key(user_id, month):
    """The hash of what each of the INCLUDED_ONLY_FEATURES spent this month, by feature, in millionths of a dollar."""
    return "%s:%s:%s:included_only" % (KEY_PREFIX, user_id, month)


def _held_key(user_id, month):
    """What the INCLUDED_ONLY_FEATURES' requests in flight have reserved this month, in millionths of a dollar."""
    return "%s:%s:%s:held" % (KEY_PREFIX, user_id, month)


def _unbilled_key(user_id):
    return "%s:%s:unbilled" % (KEY_PREFIX, user_id)


def _charge_number_key(user_id):
    return "%s:%s:charges" % (KEY_PREFIX, user_id)


def _paid_charges_key(user_id):
    return "%s:%s:paid_charges" % (KEY_PREFIX, user_id)


def _x_month_key(user_id, month):
    return "%s:%s:%s:x" % (KEY_PREFIX, user_id, month)


def _x_feeds_micro_key(user_id, month):
    return "%s:%s:%s:x_feeds" % (KEY_PREFIX, user_id, month)


def _x_feeds_posts_key(user_id, month):
    return "%s:%s:%s:x_feed_posts" % (KEY_PREFIX, user_id, month)


def _x_charge_dedup_key(user_id, charge_id):
    return "%s:%s:x_chg:%s" % (KEY_PREFIX, user_id, charge_id)


def _x_spenders_key(month):
    return "%s:x_spenders:%s" % (KEY_PREFIX, month)


def x_markup():
    """Configured price multiplier on wholesale X API v2 costs (default 1.5x)."""
    raw = getattr(settings, "X_API_PRICE_MULTIPLIER", X_PRICE_MULTIPLIER)
    try:
        return max(1.0, float(raw))
    except (TypeError, ValueError):
        return X_PRICE_MULTIPLIER


def x_post_microdollars():
    return int(round(X_RAW_POST_USD * 1_000_000 * x_markup()))


def x_lookup_microdollars():
    return int(round(X_RAW_LOOKUP_USD * 1_000_000 * x_markup()))


def x_post_credits():
    return _credits(x_post_microdollars())


def x_lookup_credits():
    return _credits(x_lookup_microdollars())


def has_completed_charge(profile_or_user_id):
    """Whether the reader has at least one paid usage-billing invoice."""
    user_id = getattr(profile_or_user_id, "user_id", profile_or_user_id)
    return int(_redis().get(_paid_charges_key(user_id)) or 0) > 0


def immediate_charge_credits(profile_or_user_id):
    """$5 (500,000 credits) before the first paid usage charge, then $10 (1,000,000)."""
    if has_completed_charge(profile_or_user_id):
        return IMMEDIATE_CHARGE_CREDITS
    return FIRST_IMMEDIATE_CHARGE_CREDITS


def _pending_key(user_id):
    return "%s:%s:pending" % (KEY_PREFIX, user_id)


def _pending_readers_key():
    return "%s:pending_readers" % KEY_PREFIX


def has_pending_invoices(profile):
    """Whether a failed charge left an invoice Stripe couldn't be asked about, still unsettled."""
    return bool(_redis().hlen(_pending_key(profile.user_id)))


def readers_with_pending_invoices():
    """The user ids with a pending invoice, for ChargeMonthlyAICreditOverage to settle whether
    or not their usage billing is still on."""
    return [int(user_id) for user_id in _redis().smembers(_pending_readers_key())]


def _give_back(r, user_id, taken):
    """Return credits taken for a charge to the months they came from."""
    pipe = r.pipeline()
    for month, month_credits in taken.items():
        pipe.hincrby(_unbilled_key(user_id), month, month_credits)
    pipe.expire(_unbilled_key(user_id), UNBILLED_KEY_TTL)
    pipe.execute()


def settle_pending_invoices(profile):
    """Settle invoices a failed charge left behind that Stripe couldn't be asked about then.

    ai_credits.py: A paid one keeps its credits charged. Anything else is deleted or voided, and
    its credits go back to be charged again. So does one Stripe says doesn't exist: a draft
    _cancel_invoice deleted while the answer to the delete was lost. One Stripe still can't answer
    about stays pending. Removing the pending entry and giving its credits back happen in one step
    (_RETURN_PENDING_CREDITS), so two charges settling at once can't both give them back, and a
    worker stopping between the two can't lose them.
    """
    import stripe

    r = _redis()
    pending_key = _pending_key(profile.user_id)
    pending = r.hgetall(pending_key)
    if pending:
        stripe.api_key = settings.STRIPE_SECRET
    for invoice_id in pending:
        invoice_id = _text(invoice_id)
        deleted = False
        try:
            paid = stripe.Invoice.retrieve(invoice_id).status == "paid"
        except stripe.error.InvalidRequestError as e:
            if e.code != "resource_missing":
                logging.error("~BR~FWStill can't check AI credits invoice %s: %s" % (invoice_id, e))
                continue
            paid, deleted = False, True
        except stripe.error.StripeError as e:
            logging.error("~BR~FWStill can't check AI credits invoice %s: %s" % (invoice_id, e))
            continue
        if paid:
            if r.hdel(pending_key, invoice_id):
                r.incr(_paid_charges_key(profile.user_id))
        elif deleted or _cancel_invoice(invoice_id):
            r.eval(
                _RETURN_PENDING_CREDITS,
                2,
                pending_key,
                _unbilled_key(profile.user_id),
                invoice_id,
                UNBILLED_KEY_TTL,
            )
    r.eval(_FORGET_SETTLED_READER, 2, pending_key, _pending_readers_key(), profile.user_id)


def unbilled_credits(profile):
    """Credits past the plan's that haven't been charged yet, from every month."""
    return sum(int(credits) for credits in _redis().hvals(_unbilled_key(profile.user_id)))


def _limit_microdollars(profile):
    if not profile.usage_billing_limit:
        return None
    return int(round(float(profile.usage_billing_limit) * 1_000_000))


def _pause_reason(profile, used_micro):
    """Why filters aren't running this month, or None while they are."""
    if is_unlimited():
        return None
    included_micro = monthly_credits(profile) * MICRODOLLARS_PER_CREDIT
    if used_micro < included_micro:
        return None
    if not has_usage_billing(profile):
        return "plan" if not included_micro else "credits"
    limit_micro = _limit_microdollars(profile)
    if limit_micro is not None and used_micro - included_micro >= limit_micro:
        return "limit"
    return None


def can_run(profile):
    """Whether this reader's AI filters score stories right now."""
    if is_unlimited():
        return True
    if not monthly_credits(profile) and not has_usage_billing(profile):
        return False
    used_micro = int(_redis().get(_month_key(profile.user_id, _month(_now_local(profile)))) or 0)
    return _pause_reason(profile, used_micro) is None


# ai_credits.py: what reserve_included_only holds for one request until release_included_only gives it back: the
# key it is held under (None where nothing is counted) and how much, in millionths of a dollar.
Hold = namedtuple("Hold", ["key", "micro"])


def included_only_line(profile):
    """The most, in millionths of a dollar, that the month's spending may reach with an INCLUDED_ONLY_FEATURES request
    in it: INCLUDED_ONLY_FRACTION of the credits the plan includes, and nothing for a plan without credits."""
    return int(monthly_credits(profile) * MICRODOLLARS_PER_CREDIT * INCLUDED_ONLY_FRACTION)


def reserve_included_only(profile, cost_micro):
    """Reserve the most an INCLUDED_ONLY_FEATURES request can cost, cost_micro millionths of a dollar, on the credits
    of profile, the account whose credits it spends (apps/profile/models.py Profile.credits_profile), before it is
    made. Returns a Hold to give back with release_included_only once the request is done, whatever happened to it,
    or None when it must not be made: when the plan includes no credits, or when the month's spending, what other such
    requests in flight have reserved and cost_micro would together pass included_only_line, which a plan with usage
    billing on is held to as well. One step on the server, so requests made at the same moment count each other. On a
    server where credits aren't counted (is_unlimited) a plan with credits may make it and nothing is held."""
    if not monthly_credits(profile):
        return None
    cost_micro = max(1, int(math.ceil(cost_micro)))
    if is_unlimited():
        return Hold(None, cost_micro)
    month = _month(_now_local(profile))
    held_key = _held_key(profile.user_id, month)
    reserved = _redis().eval(
        _RESERVE_INCLUDED_ONLY,
        2,
        _month_key(profile.user_id, month),
        held_key,
        included_only_line(profile),
        cost_micro,
        HELD_SECONDS,
    )
    return Hold(held_key, cost_micro) if reserved else None


def release_included_only(hold):
    """Give back what reserve_included_only held for a request that is done. Its spending, if it spent anything, is
    in the month by now (spend)."""
    if hold and hold.key:
        _redis().eval(_RELEASE_INCLUDED_ONLY, 1, hold.key, hold.micro)


def included_only_state(profile):
    """Whether the INCLUDED_ONLY_FEATURES rest on the credits of profile, the account whose credits they spend, and
    until when, with what each spent this month: {"resting": whether they make no request now, "reason": "plan" for a
    plan without credits, "credits" once the month's spending reached included_only_line, or None, "until": the day the
    month turns (YYYY-MM-DD) while they rest for credits, else None, "used": {feature: credits spent this month}}. One
    round trip."""
    local_now = _now_local(profile)
    month = _month(local_now)
    used_micro, by_feature = 0, {}
    if not is_unlimited():
        pipe = _redis().pipeline()
        pipe.get(_month_key(profile.user_id, month))
        pipe.hgetall(_included_only_key(profile.user_id, month))
        used, by_feature = pipe.execute()
        used_micro = int(used or 0)
    reason = None
    if not monthly_credits(profile):
        reason = "plan"
    elif not is_unlimited() and used_micro >= included_only_line(profile):
        reason = "credits"
    until = None
    if reason == "credits":
        last_day = calendar.monthrange(local_now.year, local_now.month)[1]
        until = (local_now.replace(day=1).date() + datetime.timedelta(days=last_day)).isoformat()
    return {
        "resting": reason is not None,
        "reason": reason,
        "until": until,
        "used": {feature: _credits(int(by_feature.get(feature) or 0)) for feature in INCLUDED_ONLY_FEATURES},
    }


def spend(user_id, feature, cost_usd):
    """Charge one AI filter request to the reader's credits for this month.

    ai_credits.py: Called by LLMCostTracker.record_usage (utils/llm_costs.py) for every request.
    Reports any whole credits past the included ones to Stripe, and emails the reader once a
    month when their filters pause.

    The credits are those of the account the reader's requests spend (apps/profile/models.py
    Profile.credits_profile): their own, or on an active team the owner's, so a teammate's request
    counts in the owner's month and day, goes past the plan onto the owner's unbilled credits, and
    the owner is the one emailed. Returns that account's profile, or None when this request counts
    against no one's credits.

    ai_credits.py: An INCLUDED_ONLY_FEATURES request is settled apart (_SPEND_INCLUDED_ONLY): the month
    counts it only below the included credits, so it never counts overage, queues a charge or emails.
    """
    if feature not in CREDIT_FEATURES or not user_id or is_unlimited():
        return None
    from apps.profile.models import Profile

    try:
        profile = Profile.objects.get(user_id=user_id).credits_profile
    except Profile.DoesNotExist:
        return None
    included_micro = monthly_credits(profile) * MICRODOLLARS_PER_CREDIT
    billing = has_usage_billing(profile)
    if not included_micro and not billing:
        # Free accounts test filters on NewsBlur's dime (apps/analyzer/views.py).
        return profile

    credits_user_id = profile.user_id
    cost_micro = max(1, int(round(cost_usd * 1_000_000)))
    local_now = _now_local(profile)
    month = _month(local_now)
    if feature in INCLUDED_ONLY_FEATURES:
        # ai_credits.py: their spending is settled apart, and never reaches what usage billing charges or what pauses
        # classifiers, so nothing below runs for it: no overage, no charge and no email come of it.
        _redis().eval(
            _SPEND_INCLUDED_ONLY,
            3,
            _month_key(credits_user_id, month),
            _day_key(credits_user_id, local_now.date()),
            _included_only_key(credits_user_id, month),
            cost_micro,
            included_micro,
            feature,
            MONTH_KEY_TTL,
            DAY_KEY_TTL,
        )
        return profile
    pipe = _redis().pipeline()
    pipe.incrby(_month_key(credits_user_id, month), cost_micro)
    pipe.expire(_month_key(credits_user_id, month), MONTH_KEY_TTL)
    pipe.incrby(_day_key(credits_user_id, local_now.date()), cost_micro)
    pipe.expire(_day_key(credits_user_id, local_now.date()), DAY_KEY_TTL)
    used_micro = pipe.execute()[0]
    previous_micro = used_micro - cost_micro

    if billing:
        _count_overage(profile, month, used_micro, included_micro)

    # The request that pauses filters is the only one whose spending crosses the line, since
    # INCRBY hands each request its own total, so the reader is emailed once.
    reason = _pause_reason(profile, used_micro)
    if reason in ("credits", "limit") and _pause_reason(profile, previous_micro) is None:
        from apps.profile.tasks import EmailAICreditsPaused

        EmailAICreditsPaused.delay(credits_user_id, reason)
    return profile


def x_pause_reason(profile):
    """Why this reader cannot add or fetch X feeds right now, or None when allowed.

    X feeds require usage billing on any plan (including Free) unless the server runs
    in self-hosted unlimited mode. See apps/analyzer/ai_credits.py.

    ai_credits.py: on an active team the team pays for X feeds as it pays for classifiers (apps/team/x_feeds.py), so a
    teammate is asked about the usage billing and month of the account whose credits they spend, the owner's
    (apps/profile/models.py Profile.credits_profile), and told apart: team_billing_off and team_limit.
    """
    if is_unlimited():
        return None
    if not is_billing_available():
        return "billing_unavailable"
    credits_profile = profile.credits_profile
    if credits_profile.user_id != profile.user_id:
        reason = x_pause_reason(credits_profile)
        return reason and "team_%s" % reason
    if not has_usage_billing(profile):
        return "billing_off"
    used_micro = int(_redis().get(_month_key(profile.user_id, _month(_now_local(profile)))) or 0)
    if _pause_reason(profile, used_micro) == "limit":
        return "limit"
    return None


def can_run_x(profile):
    """Whether this reader can subscribe to or trigger fetches on X feeds right now."""
    return x_pause_reason(profile) is None


def spend_x(user_id, feed_id, posts=0, lookups=0, charge_id=None, shared_by=()):
    """Charge X feed posts and/or profile lookups (at 1.5x wholesale cost) to one reader.

    Shares the reader's monthly credit pool, included plan credits, monthly limit, and
    Stripe invoice queue with natural language classifiers while keeping separate X
    totals and per-feed attribution. Never charges a reader whose usage billing is off.
    Returns microdollars charged. See apps/analyzer/ai_credits.py.

    ai_credits.py: shared_by are the teammates a team owner's charge is for when it is for a feed the owner doesn't
    follow, given with no feed_id: its cost is split between their shares of the owner's month in place of a feed's
    attribution, so a teammate's own feed is never named to the owner (apps/team/x_feeds.py add_x_shares).
    """
    posts = max(0, int(posts or 0))
    lookups = max(0, int(lookups or 0))
    cost_micro = posts * x_post_microdollars() + lookups * x_lookup_microdollars()
    if cost_micro <= 0 or not user_id or is_unlimited():
        return 0
    from apps.profile.models import Profile

    try:
        profile = Profile.objects.get(user_id=user_id)
    except Profile.DoesNotExist:
        return 0
    if not has_usage_billing(profile):
        return 0

    r = _redis()
    if charge_id and not r.set(_x_charge_dedup_key(user_id, charge_id), "1", nx=True, ex=X_CHARGE_DEDUP_TTL):
        return 0

    included_micro = monthly_credits(profile) * MICRODOLLARS_PER_CREDIT
    local_now = _now_local(profile)
    month = _month(local_now)
    x_key = _x_month_key(user_id, month)
    pipe = r.pipeline()
    pipe.incrby(_month_key(user_id, month), cost_micro)
    pipe.expire(_month_key(user_id, month), MONTH_KEY_TTL)
    pipe.incrby(_day_key(user_id, local_now.date()), cost_micro)
    pipe.expire(_day_key(user_id, local_now.date()), DAY_KEY_TTL)
    pipe.hincrby(x_key, "micro", cost_micro)
    if posts:
        pipe.hincrby(x_key, "posts", posts)
    if lookups:
        pipe.hincrby(x_key, "lookups", lookups)
    pipe.expire(x_key, MONTH_KEY_TTL)
    spenders_key = _x_spenders_key(month)
    pipe.sadd(spenders_key, user_id)
    pipe.expire(spenders_key, MONTH_KEY_TTL)
    if feed_id:
        fm_key = _x_feeds_micro_key(user_id, month)
        pipe.hincrby(fm_key, str(feed_id), cost_micro)
        pipe.expire(fm_key, MONTH_KEY_TTL)
        if posts:
            fp_key = _x_feeds_posts_key(user_id, month)
            pipe.hincrby(fp_key, str(feed_id), posts)
            pipe.expire(fp_key, MONTH_KEY_TTL)
    if shared_by:
        from apps.team.x_feeds import add_x_shares

        add_x_shares(pipe, user_id, month, shared_by, cost_micro, posts)
    used_micro = pipe.execute()[0]
    previous_micro = used_micro - cost_micro

    _count_overage(profile, month, used_micro, included_micro)

    reason = _pause_reason(profile, used_micro)
    if reason == "limit" and _pause_reason(profile, previous_micro) is None:
        from apps.profile.tasks import EmailAICreditsPaused

        EmailAICreditsPaused.delay(user_id, reason)

    return cost_micro


def x_month_summary(billed_profiles=None):
    """Aggregate reader-billed X credits for the current month across all active usage-billing
    readers plus anyone who spent X credits this month before turning billing off.

    Returns microdollars (total, overage past included plan credits, included), billed post and
    lookup deliveries, count of distinct spending users, and user_ids paused at their monthly
    spending limit. Used by apps/monitor/views/newsblur_x_api.py (apps/analyzer/ai_credits.py).
    """
    summary = {
        "micro": 0,
        "overage_micro": 0,
        "included_micro": 0,
        "posts": 0,
        "lookups": 0,
        "users_spending": 0,
        "at_limit_user_ids": set(),
    }
    if is_unlimited():
        return summary

    from apps.profile.models import Profile

    r = _redis()
    profiles_by_id = {p.user_id: p for p in (billed_profiles or [])}
    now_utc = datetime.datetime.utcnow()
    candidate_months = {
        (now_utc - datetime.timedelta(days=1)).strftime("%Y-%m"),
        now_utc.strftime("%Y-%m"),
        (now_utc + datetime.timedelta(days=1)).strftime("%Y-%m"),
    }
    for p in profiles_by_id.values():
        candidate_months.add(_month(_now_local(p)))
    candidate_months = sorted(candidate_months)
    spender_ids = set()
    member_pipe = r.pipeline()
    for month_str in candidate_months:
        member_pipe.smembers(_x_spenders_key(month_str))
    for members in member_pipe.execute():
        for raw_uid in members or ():
            try:
                spender_ids.add(int(_text(raw_uid)))
            except (TypeError, ValueError):
                continue

    missing_ids = [uid for uid in spender_ids if uid not in profiles_by_id]
    if missing_ids:
        extra_profiles = Profile.objects.filter(user_id__in=missing_ids).only(
            "user_id",
            "is_premium",
            "is_archive",
            "is_pro",
            "is_usage_billing",
            "stripe_id",
            "usage_billing_limit",
            "timezone",
        )
        for p in extra_profiles:
            profiles_by_id[p.user_id] = p

    ordered_profiles = list(profiles_by_id.values())
    if not ordered_profiles:
        return summary
    # ai_credits.py: the teams of all these Premium Pro accounts in one query (apps/team/x_feeds.py x_payers), kept on
    # each profile, so monthly_credits and _pause_reason below look none of them up again.
    from apps.team.x_feeds import x_payers

    x_payers(ordered_profiles)

    pipe = r.pipeline()
    profile_months = []
    for p in ordered_profiles:
        p_month = _month(_now_local(p))
        profile_months.append((p, p_month))
        pipe.get(_month_key(p.user_id, p_month))
        pipe.hgetall(_x_month_key(p.user_id, p_month))
        pipe.get(_overage_key(p.user_id, p_month))
    results = pipe.execute()

    for idx, (p, _p_month) in enumerate(profile_months):
        used_raw, x_hash, overage_credits_raw = results[idx * 3 : idx * 3 + 3]
        used_micro = int(used_raw or 0)
        decoded_x = {_text(k): int(v or 0) for k, v in (x_hash or {}).items()}
        x_micro = decoded_x.get("micro", 0)
        x_posts = decoded_x.get("posts", 0)
        x_lookups = decoded_x.get("lookups", 0)

        if has_usage_billing(p) and _pause_reason(p, used_micro) == "limit":
            summary["at_limit_user_ids"].add(p.user_id)

        if x_micro <= 0:
            continue

        summary["users_spending"] += 1
        summary["micro"] += x_micro
        summary["posts"] += x_posts
        summary["lookups"] += x_lookups

        included_micro = monthly_credits(p) * MICRODOLLARS_PER_CREDIT
        if has_usage_billing(p):
            user_over_micro = max(0, used_micro - included_micro)
            limit_micro = _limit_microdollars(p)
            if limit_micro is not None:
                user_over_micro = min(user_over_micro, limit_micro)
        else:
            # Reader turned usage billing off after spending X credits; count what was already
            # booked to their overage ledger rather than dropping it. apps/analyzer/ai_credits.py
            user_over_micro = int(overage_credits_raw or 0) * MICRODOLLARS_PER_CREDIT
        x_over_micro = min(x_micro, user_over_micro)
        summary["overage_micro"] += x_over_micro
        summary["included_micro"] += x_micro - x_over_micro

    return summary


def _count_overage(profile, month, used_micro, included_micro):
    """Add the whole credits past the included ones to the reader's unbilled credits, and charge
    them right away once they reach immediate_charge_credits ($5 first time, $10 after)."""
    over_micro = used_micro - included_micro
    limit_micro = _limit_microdollars(profile)
    if limit_micro is not None:
        over_micro = min(over_micro, limit_micro)
    due = over_micro // MICRODOLLARS_PER_CREDIT
    if due <= 0:
        return
    unbilled = int(
        _redis().eval(
            _COUNT_OVERAGE_CREDITS,
            2,
            _overage_key(profile.user_id, month),
            _unbilled_key(profile.user_id),
            due,
            MONTH_KEY_TTL,
            UNBILLED_KEY_TTL,
            month,
        )
    )
    threshold = immediate_charge_credits(profile.user_id)
    if unbilled >= threshold:
        from apps.profile.tasks import ChargeAICreditOverage

        ChargeAICreditOverage.delay(profile.user_id, threshold)


def charge_unbilled(profile, minimum_credits=MINIMUM_CHARGE_CREDITS, before_month=None):
    """Charge the reader's unbilled credits to their saved card with a Stripe invoice, if there
    are at least minimum_credits. Only months before before_month ("YYYY-MM") are charged when
    it's given. Returns the credits charged.

    ai_credits.py: The invoice is created so that Stripe won't collect it on its own, and only
    finalized for collection once its line is on it. If a request fails partway, the invoice is
    deleted or voided before the credits go back to be charged again, so an invoice that did get
    through can't charge the same credits twice. A declined card leaves the open invoice to
    Stripe's retries and turns usage billing off, so filters pause once the plan's credits are
    used instead of running up more.
    """
    import stripe

    if not profile.stripe_id:
        return 0
    settle_pending_invoices(profile)
    r = _redis()
    unbilled_key = _unbilled_key(profile.user_id)
    taken = r.eval(_TAKE_UNBILLED_CREDITS, 1, unbilled_key, minimum_credits, before_month or "")
    taken = {_text(month): int(credits) for month, credits in zip(taken[::2], taken[1::2])}
    credits = sum(taken.values())
    if not credits:
        return 0

    charge_number = r.incr(_charge_number_key(profile.user_id))
    # The same charge can't be made twice, even when a request to Stripe is retried.
    idempotency_key = "ai-credits-%s-%s" % (profile.user_id, charge_number)
    description = "NewsBlur usage credits past your plan: {:,} credits at 1 cent per 1,000".format(credits)
    metadata = {"purpose": INVOICE_PURPOSE, "newsblur_user_id": profile.user_id, "credits": credits}
    stripe.api_key = settings.STRIPE_SECRET
    invoice_id = None
    try:
        invoice_params = {}
        card = _card_for_invoices(profile)
        if card:
            invoice_params["default_payment_method"] = card
        invoice = stripe.Invoice.create(
            customer=profile.stripe_id,
            collection_method="charge_automatically",
            auto_advance=False,
            pending_invoice_items_behavior="exclude",
            description=description,
            metadata=metadata,
            idempotency_key=idempotency_key + "-invoice",
            **invoice_params,
        )
        invoice_id = invoice.id
        stripe.InvoiceItem.create(
            customer=profile.stripe_id,
            invoice=invoice_id,
            # Whole cents; a fraction of a cent left over is never charged.
            amount=credits // CREDITS_PER_CENT,
            currency="usd",
            description=description,
            metadata=metadata,
            idempotency_key=idempotency_key + "-item",
        )
        stripe.Invoice.finalize_invoice(invoice_id, auto_advance=True)
    except stripe.error.StripeError as e:
        if invoice_id is None or _cancel_invoice(invoice_id):
            _give_back(r, profile.user_id, taken)
            logging.error("~BR~FWCouldn't invoice %s AI credits, they'll be charged later: %s" % (credits, e))
        else:
            # The invoice's state is unknown, so the next charge settles it before going on, and
            # the daily ChargeMonthlyAICreditOverage settles it even if usage billing is off by then.
            pipe = r.pipeline()
            pipe.hset(_pending_key(profile.user_id), invoice_id, json.dumps(taken))
            pipe.expire(_pending_key(profile.user_id), UNBILLED_KEY_TTL)
            pipe.sadd(_pending_readers_key(), profile.user_id)
            pipe.expire(_pending_readers_key(), UNBILLED_KEY_TTL)
            pipe.execute()
            logging.error("~BR~FWCouldn't finish invoice %s for %s AI credits: %s" % (invoice_id, credits, e))
        return 0
    try:
        stripe.Invoice.pay(invoice_id)
    except stripe.error.StripeError as e:
        # The invoice stays open for Stripe to retry, so the credits are owed, not returned.
        profile.is_usage_billing = False
        profile.save()
        # Stripe's invoice.payment_failed webhook tells staff (apps/profile/models.py).
        logging.user(
            profile.user, "~BR~FWAI credit charge of %s credits failed, usage billing off: %s" % (credits, e)
        )
        return 0
    r.incr(_paid_charges_key(profile.user_id))
    logging.user(profile.user, "~BC~SB~FBCharged %s usage credits past the plan" % credits)
    return credits


def _card_for_invoices(profile):
    """The card to charge when the customer has no default card for invoices, or None to let
    Stripe use the default.

    ai_credits.py: The card saved when the reader set up usage billing for credits is the
    customer's default for invoices, so Stripe uses it. Readers who set up usage billing before
    credits did it with a metered subscription, whose card is the subscription's own and can
    differ from the one their premium plan bills. They keep that subscription, and its card pays
    for their credits ahead of the customer's default source.
    """
    import stripe

    from apps.profile.models import Profile

    customer = stripe.Customer.retrieve(profile.stripe_id)
    if (customer.get("invoice_settings") or {}).get("default_payment_method"):
        return None
    for subscription in stripe.Subscription.list(customer=profile.stripe_id, status="active", limit=20).data:
        if Profile.is_usage_billing_subscription(subscription) and subscription.get("default_payment_method"):
            return subscription.get("default_payment_method")
    if customer.get("default_source"):
        return None
    cards = stripe.PaymentMethod.list(customer=profile.stripe_id, type="card", limit=1).data
    return cards[0].id if cards else None


def _cancel_invoice(invoice_id):
    """Make sure an AI credits invoice a failed request left behind can never collect. Returns
    whether that's certain: a draft is deleted and an open invoice voided, but a paid one, or
    one Stripe can't be asked about, has to be left alone."""
    import stripe

    try:
        invoice = stripe.Invoice.retrieve(invoice_id)
        if invoice.status == "draft":
            stripe.Invoice.delete(invoice_id)
            return True
        if invoice.status == "open":
            stripe.Invoice.void_invoice(invoice_id)
            return True
        return invoice.status == "void"
    except stripe.error.StripeError as e:
        logging.error("~BR~FWCouldn't check AI credits invoice %s: %s" % (invoice_id, e))
        return False


def _text(value):
    return value.decode() if isinstance(value, bytes) else value


def charge_last_month(profile, local_now=None):
    """Charge the unbilled credits from months that are over, if they come to at least $5.

    ai_credits.py: ChargeMonthlyAICreditOverage runs this daily for every reader with usage
    billing. The month that's still going is never charged here, however early in it the job
    runs, so a reader is charged once a month is over; a day the job misses or Stripe fails is
    made up the next day.
    """
    local_now = local_now or _now_local(profile)
    return charge_unbilled(profile, MINIMUM_CHARGE_CREDITS, before_month=_month(local_now))


def _pace_microdollars_per_day(profile, local_now):
    """The reader's spending per day over the last PACE_DAYS days, counted from their first
    day of spending in that window, so a filter added yesterday isn't averaged over a week."""
    days = [local_now.date() - datetime.timedelta(days=n) for n in range(PACE_DAYS)]
    values = _redis().mget([_day_key(profile.user_id, day) for day in days])
    spent = [int(v or 0) for v in values]
    if not any(spent):
        return 0
    first_index = max(i for i, micro in enumerate(spent) if micro)
    start_of_first_day = local_now.replace(hour=0, minute=0, second=0, microsecond=0) - datetime.timedelta(
        days=first_index
    )
    elapsed_days = max(1.0, (local_now - start_of_first_day).total_seconds() / 86400)
    return sum(spent) / elapsed_days


def estimate_monthly_credits(stories_per_month, include_images):
    """About how many credits a filter on a site with this many stories a month spends."""
    per_story = IMAGE_STORY_CREDITS if include_images else TEXT_STORY_CREDITS
    return int(round(stories_per_month * per_story))


def _credits(microdollars):
    return int(round(microdollars / MICRODOLLARS_PER_CREDIT))


def _x_feed_breakdown(r, user_id, month, limit=25):
    """Return this month's per-feed X credit spend sorted highest first."""
    raw_micro = r.hgetall(_x_feeds_micro_key(user_id, month)) or {}
    if not raw_micro:
        return []
    raw_posts = r.hgetall(_x_feeds_posts_key(user_id, month)) or {}
    entries = []
    for key, val in raw_micro.items():
        try:
            fid = int(_text(key))
            micro = int(val or 0)
        except (TypeError, ValueError):
            continue
        if micro <= 0:
            continue
        posts = int(raw_posts.get(key) or raw_posts.get(str(fid)) or 0)
        entries.append((fid, micro, posts))
    entries.sort(key=lambda item: (-item[1], item[0]))
    entries = entries[:limit]
    if not entries:
        return []
    from apps.rss_feeds.models import Feed

    feeds_by_id = Feed.objects.in_bulk([fid for fid, _, _ in entries])
    rows = []
    for fid, micro, posts in entries:
        feed = feeds_by_id.get(fid)
        rows.append(
            {
                "feed_id": fid,
                "feed_title": (feed.feed_title if feed and feed.feed_title else "X feed #%s" % fid),
                "feed_address": feed.feed_address if feed else "",
                "posts": posts,
                "credits": _credits(micro),
                "usd": round(micro / 1_000_000, 4),
            }
        )
    return rows


def state(profile, include_x_feeds=False):
    """Everything the web, iOS and Android show about a reader's usage credits this month.

    ai_credits.py: Sent with the profile (apps/profile/models.py canonical) and by
    /analyzer/ai_classifier_usage and /profile/usage_billing_history. Those ask it of the account
    whose credits a reader spends, the team owner's on a team (Profile.ai_credits_state).
    """
    local_now = _now_local(profile)
    month = _month(local_now)
    last_day = calendar.monthrange(local_now.year, local_now.month)[1]
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = month_start + datetime.timedelta(days=last_day)
    included = monthly_credits(profile)
    unlimited = is_unlimited()
    billing = has_usage_billing(profile)
    r = _redis()
    used_micro, unbilled = 0, 0
    x_micro, x_posts, x_lookups = 0, 0, 0
    has_charged = False
    x_feed_rows = []
    if not unlimited:
        used_micro = int(r.get(_month_key(profile.user_id, month)) or 0)
        unbilled = unbilled_credits(profile)
        x_hash = r.hgetall(_x_month_key(profile.user_id, month)) or {}
        decoded_x = {_text(k): int(v or 0) for k, v in x_hash.items()}
        x_micro = decoded_x.get("micro", 0)
        x_posts = decoded_x.get("posts", 0)
        x_lookups = decoded_x.get("lookups", 0)
        has_charged = int(r.get(_paid_charges_key(profile.user_id)) or 0) > 0
        if include_x_feeds and x_micro > 0:
            x_feed_rows = _x_feed_breakdown(r, profile.user_id, month)
    ai_micro = max(0, used_micro - x_micro)
    included_micro = included * MICRODOLLARS_PER_CREDIT
    over_micro = max(0, used_micro - included_micro) if billing else 0
    limit_micro = _limit_microdollars(profile) if billing else None
    if limit_micro is not None:
        over_micro = min(over_micro, limit_micro)
    reason = _pause_reason(profile, used_micro)
    # Near the end of the included credits, or, with usage billing, which the reader turned on
    # to go past them, near the end of their monthly limit.
    if billing:
        is_warning = bool(limit_micro) and over_micro >= limit_micro * WARNING_FRACTION
    else:
        is_warning = bool(included_micro) and used_micro >= included_micro * WARNING_FRACTION

    forecast = None
    pace = 0 if unlimited else _pace_microdollars_per_day(profile, local_now)
    if pace:
        days_left = max(0.0, (next_month - local_now).total_seconds() / 86400)
        projected_micro = used_micro + pace * days_left
        runs_out_on = None
        if used_micro < included_micro and projected_micro > included_micro:
            runs_out = local_now + datetime.timedelta(days=(included_micro - used_micro) / pace)
            runs_out_on = runs_out.date().isoformat()
        projected_over_micro = max(0, projected_micro - included_micro)
        forecast = {
            "credits": _credits(projected_micro),
            "credits_per_day": _credits(pace),
            "runs_out_on": runs_out_on,
            # What the month would cost with usage billing, before any limit.
            "overage_usd": round(math.ceil(projected_over_micro / MICRODOLLARS_PER_CREDIT) * CREDIT_USD, 2),
        }

    post_micro = x_post_microdollars()
    lookup_micro = x_lookup_microdollars()
    x_reason = (
        None
        if unlimited
        else (
            "billing_unavailable"
            if not is_billing_available()
            else ("billing_off" if not billing else ("limit" if reason == "limit" else None))
        )
    )
    next_immediate_credits = IMMEDIATE_CHARGE_CREDITS if has_charged else FIRST_IMMEDIATE_CHARGE_CREDITS

    x_enabled = bool(getattr(settings, "X_API_BEARER_TOKEN", None))
    x_feeds_info = {
        "enabled": x_enabled,
        "can_use": x_enabled and x_reason is None,
        "pause_reason": x_reason,
        "used": _credits(x_micro),
        "used_usd": round(x_micro / 1_000_000, 4),
        "posts": x_posts,
        "lookups": x_lookups,
        "post_credits": _credits(post_micro),
        "post_usd": round(post_micro / 1_000_000, 4),
        "lookup_credits": _credits(lookup_micro),
        "lookup_usd": round(lookup_micro / 1_000_000, 4),
        "markup": x_markup(),
    }
    if include_x_feeds:
        x_feeds_info["feeds"] = x_feed_rows

    return {
        "included": included,
        "used": _credits(used_micro),
        "ai_used": _credits(ai_micro),
        "x_used": _credits(x_micro),
        "remaining": _credits(max(0, included_micro - used_micro)),
        "month": month,
        "resets_on": next_month.date().isoformat(),
        "is_unlimited": unlimited,
        "is_billing_available": is_billing_available(),
        "is_usage_billing": billing,
        "monthly_limit": float(profile.usage_billing_limit) if profile.usage_billing_limit else None,
        "overage_credits": over_micro // MICRODOLLARS_PER_CREDIT,
        "overage_usd": round((over_micro // MICRODOLLARS_PER_CREDIT) * CREDIT_USD, 2),
        # Overage waiting to be charged: once its month is over if it's at least
        # minimum_charge_usd ($5), or right away at immediate_charge_usd ($5 first, $10 after).
        "unbilled_usd": round(unbilled * CREDIT_USD, 2) if billing else 0.0,
        "minimum_charge_usd": round(MINIMUM_CHARGE_CREDITS * CREDIT_USD, 2),
        "immediate_charge_usd": round(next_immediate_credits * CREDIT_USD, 2),
        "first_immediate_charge_usd": round(FIRST_IMMEDIATE_CHARGE_CREDITS * CREDIT_USD, 2),
        "subsequent_immediate_charge_usd": round(IMMEDIATE_CHARGE_CREDITS * CREDIT_USD, 2),
        "has_completed_charge": has_charged,
        "is_paused": reason is not None,
        "pause_reason": reason,
        "is_warning": is_warning,
        "credit_usd": CREDIT_USD,
        "forecast": forecast,
        "upgrade_credits": None if unlimited else upgrade_credits(profile),
        "x_feeds": x_feeds_info,
    }
