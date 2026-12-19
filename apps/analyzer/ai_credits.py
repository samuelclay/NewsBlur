"""Monthly usage credits for natural language classifiers and X feeds.

ai_credits.py: A credit is a cent. Natural language classifiers cost a flat price for each story
they read, whatever the request cost: 1 credit for every 50 stories through text classifiers and
1 for every 10 through image classifiers, however many of the reader's classifiers the request
carries. Writing a classifier's description costs nothing. An X post delivered to a reader costs
1 credit, 2 when it has its own photos or video, and 1 more when a post it quotes is expanded
into it; profile lookups and checks that find nothing new cost nothing. Every paid plan includes
credits each month (Premium 10, Premium Archive 100, Premium Pro 1,000), in the reader's own
calendar month. Once they're used, classifiers pause until the 1st, unless the reader turned on
usage billing. X feeds always require usage billing (available on any plan, including Free) and
share the same credit pool, monthly limit, and Stripe invoice (apps/profile/views.py
setup_usage_billing). Readers who set up usage billing before credits keep their metered
subscription, and its card pays for their credits.

Spending is counted in Redis in millionths of a dollar. What's past the included credits adds up
as unbilled millicents, thousandths of a cent, kept by the month they were used in, so fractions
of a credit add up exactly. Millicents were the credit before credits became cents, and the
overage counter, the unbilled and pending invoice hashes, a Stripe invoice's metadata["credits"]
and the threshold ChargeAICreditOverage is queued with all stay in them, so web and Celery
servers deployed at different moments read and write the same numbers. Once a month is over
(ChargeMonthlyAICreditOverage in apps/profile/tasks.py) a Stripe invoice charges the past months'
millicents in whole cents, if they come to at least $5 (MINIMUM_CHARGE_MILLICENTS); a smaller
amount waits for a later month. Within a month, the reader's first invoice charges right away once
unbilled credits reach $5 (FIRST_IMMEDIATE_CHARGE_MILLICENTS); subsequent invoices charge right
away at $10 (IMMEDIATE_CHARGE_MILLICENTS), keeping Stripe fees bounded while capping runaway bills.

Two payloads describe a reader's month from one read of Redis (payloads): usage_credits in
credits, which state() also returns alone, and ai_credits in millicents for the iOS and Android
builds that count 1,000 credits to the cent.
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
MONTHLY_CREDITS_PRO = 1_000
MONTHLY_CREDITS_ARCHIVE = 100
MONTHLY_CREDITS_PREMIUM = 10

# ai_credits.py: A team's owner holds the credits everyone on the team spends, this many for each person active on it
# in a month, the owner included, and never fewer than Premium Pro's (team_credits).
MONTHLY_CREDITS_PER_TEAMMATE = 100

CREDIT_USD = 0.01
MICRODOLLARS_PER_CREDIT = 10_000

# ai_credits.py: The unit kept in Redis, in Stripe invoice metadata and in Celery task arguments:
# a thousandth of a cent, which was the credit before credits became cents.
MILLICENT_USD = 0.00001
MICRODOLLARS_PER_MILLICENT = 10
MILLICENTS_PER_CREDIT = 1_000
MILLICENTS_PER_CENT = 1_000

# ai_credits.py: Sort by relevance's AI matching of stories against a reader's interests (apps/relevance/matching.py).
# It spends only the credits a plan includes, and only while less than INCLUDED_ONLY_FRACTION of the month's are used,
# so natural language classifiers keep the rest: each request is reserved before it is made (reserve_included_only),
# at what its stories will spend, and never made when that would take the month past that line. Its spending is
# settled apart (_SPEND_INCLUDED_ONLY): the month counts it only as far as keeps the month below the included credits,
# even when classifiers spent past them while the request was in flight, so it never creates or enlarges credits past
# the plan, and none of it is ever charged, usage billing or not. It is counted in full by feature
# (included_only_state), so the credits screen can tell it from classifiers. Like classifiers it spends a flat price
# for each story it asks about (STORY_MICRODOLLARS), whatever the request cost. Learning a reader's interests from
# their More and Less presses and rewriting one they type (apps/relevance/interests.py) spend no credits at all.
INCLUDED_ONLY_FEATURES = ("relevance_matching",)

# ai_credits.py: The features LLMCostTracker records that spend credits, natural language classifiers and Sort by
# relevance's AI matching, and what one story read costs in each, however many of the reader's classifiers or
# interests the request carries. Matching is priced apart from text classifiers on purpose. Ask AI, briefings, writing
# a classifier's description, learning or rewriting relevance interests and the rest never spend credits.
TEXT_STORIES_PER_CREDIT = 50
IMAGE_STORIES_PER_CREDIT = 10
RELEVANCE_STORIES_PER_CREDIT = 20
TEXT_STORY_MICRODOLLARS = MICRODOLLARS_PER_CREDIT // TEXT_STORIES_PER_CREDIT
IMAGE_STORY_MICRODOLLARS = MICRODOLLARS_PER_CREDIT // IMAGE_STORIES_PER_CREDIT
RELEVANCE_STORY_MICRODOLLARS = MICRODOLLARS_PER_CREDIT // RELEVANCE_STORIES_PER_CREDIT
STORY_MICRODOLLARS = {
    "story_classification": TEXT_STORY_MICRODOLLARS,
    "vision_classification": IMAGE_STORY_MICRODOLLARS,
    "relevance_matching": RELEVANCE_STORY_MICRODOLLARS,
}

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
MINIMUM_CHARGE_MILLICENTS = 500_000

# ai_credits.py: First immediate usage charge fires at $5; once the reader has at least one
# paid usage invoice, subsequent immediate charges fire at $10.
FIRST_IMMEDIATE_CHARGE_MILLICENTS = 500_000
IMMEDIATE_CHARGE_MILLICENTS = 1_000_000

# ai_credits.py: What an X post delivered to a reader costs: one with its own photos or video
# attached costs X_MEDIA_POST_CREDITS instead of X_POST_CREDITS, and a quoted post expanded into
# it adds X_QUOTED_POST_CREDITS, whatever media the quoted post has. Profile lookups are free.
X_POST_CREDITS = 1
X_MEDIA_POST_CREDITS = 2
X_QUOTED_POST_CREDITS = 1
X_CHARGE_DEDUP_TTL = 7 * 24 * 60 * 60

# ai_credits.py: Marks the Stripe invoices usage billing creates, for the account dialog's list
# of charges and the payment webhooks (apps/profile/models.py).
INVOICE_PURPOSE = "ai_credits"

KEY_PREFIX = "AICR"
MONTH_KEY_TTL = 100 * 24 * 60 * 60
DAY_KEY_TTL = (PACE_DAYS + 2) * 24 * 60 * 60
UNBILLED_KEY_TTL = 400 * 24 * 60 * 60

# ai_credits.py: In one step, so two workers finishing requests at the same moment can't both
# count the same millicent: raises this month's count of overage millicents (KEYS[1]) to the
# number due, adds the new ones to the month's field (ARGV[4]) in the reader's unbilled hash
# (KEYS[2]), and returns all of the reader's unbilled millicents.
_COUNT_OVERAGE_MILLICENTS = """
local due = tonumber(ARGV[1])
local counted = tonumber(redis.call('GET', KEYS[1]) or '0')
if due > counted then
    redis.call('SET', KEYS[1], due, 'EX', tonumber(ARGV[2]))
    redis.call('HINCRBY', KEYS[2], ARGV[4], due - counted)
    redis.call('EXPIRE', KEYS[2], tonumber(ARGV[3]))
end
local total = 0
for _, millicents in ipairs(redis.call('HVALS', KEYS[2])) do
    total = total + tonumber(millicents)
end
return total
"""

# ai_credits.py: Takes the reader's unbilled millicents (KEYS[1]) from every month before
# ARGV[2], or from every month when ARGV[2] is empty, if they add up to at least ARGV[1]. In one
# step, so two charges running at once can't both take them. Returns month, millicents, month,
# millicents...
_TAKE_UNBILLED_MILLICENTS = """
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


# ai_credits.py: Settles a pending invoice (ARGV[1]) whose millicents can be charged again, in
# one step: removing it from the reader's pending invoices (KEYS[1]) claims its millicents, and
# they go back to their months in the unbilled hash (KEYS[2]). Returns 0 when another charge got
# there first, so they only ever go back once.
_RETURN_PENDING_MILLICENTS = """
local taken = redis.call('HGET', KEYS[1], ARGV[1])
if not taken then
    return 0
end
redis.call('HDEL', KEYS[1], ARGV[1])
local months = cjson.decode(taken)
for month, millicents in pairs(months) do
    redis.call('HINCRBY', KEYS[2], month, millicents)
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


# ai_credits.py: Reserves what an INCLUDED_ONLY_FEATURES request will spend (ARGV[2], in millionths of a dollar)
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

# ai_credits.py: Settles what one INCLUDED_ONLY_FEATURES request spends (ARGV[1], in millionths of a dollar) in one
# step, whatever else is being spent at the same moment. The month's count (KEYS[1]) and the day's (KEYS[2]) take only
# the part that keeps the month below the plan's included credits (ARGV[2]), so this request never takes the month to
# them or past them, and so never creates or enlarges what _count_overage counts and never pauses classifiers. All of
# it goes into its feature's field (ARGV[3]) of the month's hash by feature (KEYS[3]), and the part the month didn't
# take into that hash's past_included field. ARGV[4] and ARGV[5] are the month's and the day's lifetimes.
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


def _included_microdollars(profile):
    return monthly_credits(profile) * MICRODOLLARS_PER_CREDIT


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


def x_charge_microdollars(posts=0, media_posts=0, quoted_posts=0):
    """What delivering this many X posts costs a reader: media_posts of the posts have their own
    photos or video, and quoted_posts quoted posts were expanded into them."""
    posts = max(0, int(posts or 0))
    media_posts = min(posts, max(0, int(media_posts or 0)))
    quoted_posts = max(0, int(quoted_posts or 0))
    credits = (
        (posts - media_posts) * X_POST_CREDITS
        + media_posts * X_MEDIA_POST_CREDITS
        + quoted_posts * X_QUOTED_POST_CREDITS
    )
    return credits * MICRODOLLARS_PER_CREDIT


def prices():
    """What credits cost and what they buy, for every client that shows prices, so a change here
    needs no app release (apps/analyzer/ai_credits.py)."""
    return {
        "credit_usd": CREDIT_USD,
        "text_classifier_stories_per_credit": TEXT_STORIES_PER_CREDIT,
        "image_classifier_stories_per_credit": IMAGE_STORIES_PER_CREDIT,
        "relevance_stories_per_credit": RELEVANCE_STORIES_PER_CREDIT,
        # ai_credits.py: the percent of the plan's included credits used at which AI matching pauses for the rest of
        # the month (INCLUDED_ONLY_FRACTION), so a client says when without a number of its own.
        "relevance_included_percent": int(round(INCLUDED_ONLY_FRACTION * 100)),
        "x_post_credits": float(X_POST_CREDITS),
        "x_media_post_credits": float(X_MEDIA_POST_CREDITS),
        "x_quoted_post_credits": float(X_QUOTED_POST_CREDITS),
    }


def plan_credits():
    """The credits each plan includes a month, for the plan lists every client shows."""
    return {
        "free": 0.0,
        "premium": float(MONTHLY_CREDITS_PREMIUM),
        "archive": float(MONTHLY_CREDITS_ARCHIVE),
        "pro": float(MONTHLY_CREDITS_PRO),
    }


def legacy_x_prices():
    """X prices in millicents for /reader/add_url's denial, as iOS and Android builds that count
    1,000 credits to the cent read them. Profile lookups are free, so they read as 0."""
    post_micro = x_charge_microdollars(posts=1)
    return {
        "x_post_credits": post_micro // MICRODOLLARS_PER_MILLICENT,
        "x_post_usd": round(post_micro / 1_000_000, 4),
        "x_lookup_credits": 0,
        "x_lookup_usd": 0.0,
    }


def has_completed_charge(profile_or_user_id):
    """Whether the reader has at least one paid usage-billing invoice."""
    user_id = getattr(profile_or_user_id, "user_id", profile_or_user_id)
    return int(_redis().get(_paid_charges_key(user_id)) or 0) > 0


def immediate_charge_millicents(profile_or_user_id):
    """$5 (500,000 millicents) before the first paid usage charge, then $10 (1,000,000)."""
    if has_completed_charge(profile_or_user_id):
        return IMMEDIATE_CHARGE_MILLICENTS
    return FIRST_IMMEDIATE_CHARGE_MILLICENTS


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
    """Return millicents taken for a charge to the months they came from."""
    pipe = r.pipeline()
    for month, month_millicents in taken.items():
        pipe.hincrby(_unbilled_key(user_id), month, month_millicents)
    pipe.expire(_unbilled_key(user_id), UNBILLED_KEY_TTL)
    pipe.execute()


def settle_pending_invoices(profile):
    """Settle invoices a failed charge left behind that Stripe couldn't be asked about then.

    ai_credits.py: A paid one keeps its credits charged. Anything else is deleted or voided, and
    its millicents go back to be charged again. So does one Stripe says doesn't exist: a draft
    _cancel_invoice deleted while the answer to the delete was lost. One Stripe still can't answer
    about stays pending. Removing the pending entry and giving its millicents back happen in one
    step (_RETURN_PENDING_MILLICENTS), so two charges settling at once can't both give them back,
    and a worker stopping between the two can't lose them.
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
                _RETURN_PENDING_MILLICENTS,
                2,
                pending_key,
                _unbilled_key(profile.user_id),
                invoice_id,
                UNBILLED_KEY_TTL,
            )
    r.eval(_FORGET_SETTLED_READER, 2, pending_key, _pending_readers_key(), profile.user_id)


def unbilled_millicents(profile):
    """Millicents past the plan's credits that haven't been charged yet, from every month."""
    return sum(int(millicents) for millicents in _redis().hvals(_unbilled_key(profile.user_id)))


def _limit_microdollars(profile):
    if not profile.usage_billing_limit:
        return None
    return int(round(float(profile.usage_billing_limit) * 1_000_000))


def _pause_reason(profile, used_micro):
    """Why filters aren't running this month, or None while they are."""
    if is_unlimited():
        return None
    included_micro = _included_microdollars(profile)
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
    """Reserve what an INCLUDED_ONLY_FEATURES request will spend, cost_micro millionths of a dollar, on the credits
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


def spend(user_id, feature, story_count=1):
    """Charge one natural language classifier or AI matching request to the reader's credits for this month.

    ai_credits.py: Called by LLMCostTracker.record_usage (utils/llm_costs.py) for every request,
    with how many stories it read (apps/analyzer/jev.py). Each story costs the flat price of its
    feature in STORY_MICRODOLLARS, whatever Jev charged for the request and however many of the
    reader's classifiers or interests it carried; a feature without a price there, or a request
    without a story, spends nothing. Counts what's past the included credits for usage billing,
    and emails the reader once a month when their classifiers pause.

    The credits are those of the account the reader's requests spend (apps/profile/models.py
    Profile.credits_profile): their own, or on an active team the owner's, so a teammate's request
    counts in the owner's month and day, goes past the plan onto the owner's unbilled millicents,
    and the owner is the one emailed. Returns that account's profile, or None when this request
    counts against no one's credits.

    ai_credits.py: An INCLUDED_ONLY_FEATURES request is settled apart (_SPEND_INCLUDED_ONLY): the
    month counts it only below the included credits, so it never counts overage, queues a charge
    or emails.
    """
    if not user_id or is_unlimited():
        return None
    story_micro = STORY_MICRODOLLARS.get(feature)
    story_count = max(0, int(story_count or 0))
    if not story_micro or not story_count:
        return None
    cost_micro = story_count * story_micro
    from apps.profile.models import Profile

    try:
        profile = Profile.objects.get(user_id=user_id).credits_profile
    except Profile.DoesNotExist:
        return None
    included_micro = _included_microdollars(profile)
    billing = has_usage_billing(profile)
    if not included_micro and not billing:
        # Free accounts test filters on NewsBlur's dime (apps/analyzer/views.py).
        return profile

    credits_user_id = profile.user_id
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


def spend_x(user_id, feed_id, posts=0, media_posts=0, quoted_posts=0, charge_id=None, shared_by=()):
    """Charge X posts delivered to one reader: X_POST_CREDITS each, X_MEDIA_POST_CREDITS for the
    media_posts among them with their own photos or video, and X_QUOTED_POST_CREDITS more for
    each of the quoted_posts expanded into them.

    Shares the reader's monthly credit pool, included plan credits, monthly limit, and
    Stripe invoice queue with natural language classifiers while keeping separate X
    totals and per-feed attribution. Never charges a reader whose usage billing is off.
    Returns microdollars charged. See apps/analyzer/ai_credits.py.

    ai_credits.py: shared_by are the teammates a team owner's charge is for when it is for a feed the owner doesn't
    follow, given with no feed_id: its cost is split between their shares of the owner's month in place of a feed's
    attribution, so a teammate's own feed is never named to the owner (apps/team/x_feeds.py add_x_shares).
    """
    posts = max(0, int(posts or 0))
    media_posts = min(posts, max(0, int(media_posts or 0)))
    quoted_posts = max(0, int(quoted_posts or 0))
    cost_micro = x_charge_microdollars(posts, media_posts, quoted_posts)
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

    included_micro = _included_microdollars(profile)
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
    if media_posts:
        pipe.hincrby(x_key, "media_posts", media_posts)
    if quoted_posts:
        pipe.hincrby(x_key, "quoted_posts", quoted_posts)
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

    Returns microdollars (total, overage past included plan credits, included), billed posts,
    media posts and expanded quoted posts, profile lookups billed before lookups became free,
    count of distinct spending users, and user_ids paused at their monthly spending limit. Used by
    apps/monitor/views/newsblur_x_api.py (apps/analyzer/ai_credits.py).
    """
    summary = {
        "micro": 0,
        "overage_micro": 0,
        "included_micro": 0,
        "posts": 0,
        "media_posts": 0,
        "quoted_posts": 0,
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
        used_raw, x_hash, overage_millicents_raw = results[idx * 3 : idx * 3 + 3]
        used_micro = int(used_raw or 0)
        decoded_x = {_text(k): int(v or 0) for k, v in (x_hash or {}).items()}
        x_micro = decoded_x.get("micro", 0)

        if has_usage_billing(p) and _pause_reason(p, used_micro) == "limit":
            summary["at_limit_user_ids"].add(p.user_id)

        if x_micro <= 0:
            continue

        summary["users_spending"] += 1
        summary["micro"] += x_micro
        for count in ("posts", "media_posts", "quoted_posts", "lookups"):
            summary[count] += decoded_x.get(count, 0)

        included_micro = _included_microdollars(p)
        if has_usage_billing(p):
            user_over_micro = max(0, used_micro - included_micro)
            limit_micro = _limit_microdollars(p)
            if limit_micro is not None:
                user_over_micro = min(user_over_micro, limit_micro)
        else:
            # Reader turned usage billing off after spending X credits; count what was already
            # booked to their overage ledger rather than dropping it. apps/analyzer/ai_credits.py
            user_over_micro = int(overage_millicents_raw or 0) * MICRODOLLARS_PER_MILLICENT
        x_over_micro = min(x_micro, user_over_micro)
        summary["overage_micro"] += x_over_micro
        summary["included_micro"] += x_micro - x_over_micro

    return summary


def _count_overage(profile, month, used_micro, included_micro):
    """Add the whole millicents past the included credits to the reader's unbilled ones, and
    charge them right away once they reach immediate_charge_millicents ($5 first time, $10
    after)."""
    over_micro = used_micro - included_micro
    limit_micro = _limit_microdollars(profile)
    if limit_micro is not None:
        over_micro = min(over_micro, limit_micro)
    due = over_micro // MICRODOLLARS_PER_MILLICENT
    if due <= 0:
        return
    unbilled = int(
        _redis().eval(
            _COUNT_OVERAGE_MILLICENTS,
            2,
            _overage_key(profile.user_id, month),
            _unbilled_key(profile.user_id),
            due,
            MONTH_KEY_TTL,
            UNBILLED_KEY_TTL,
            month,
        )
    )
    threshold = immediate_charge_millicents(profile.user_id)
    if unbilled >= threshold:
        from apps.profile.tasks import ChargeAICreditOverage

        ChargeAICreditOverage.delay(profile.user_id, threshold)


def charge_unbilled(profile, minimum_millicents=MINIMUM_CHARGE_MILLICENTS, before_month=None):
    """Charge the reader's unbilled millicents to their saved card with a Stripe invoice, if there
    are at least minimum_millicents. Only months before before_month ("YYYY-MM") are charged when
    it's given. Returns the millicents taken for the charge.

    ai_credits.py: The invoice charges whole cents, one a credit, and drops the fraction of a cent
    left over. Its metadata keeps the millicents, as invoices did before credits became cents.
    The invoice is created so that Stripe won't collect it on its own, and only finalized for
    collection once its line is on it. If a request fails partway, the invoice is deleted or
    voided before the millicents go back to be charged again, so an invoice that did get through
    can't charge the same credits twice. A declined card leaves the open invoice to Stripe's
    retries and turns usage billing off, so filters pause once the plan's credits are used
    instead of running up more.
    """
    import stripe

    if not profile.stripe_id:
        return 0
    settle_pending_invoices(profile)
    r = _redis()
    unbilled_key = _unbilled_key(profile.user_id)
    taken = r.eval(_TAKE_UNBILLED_MILLICENTS, 1, unbilled_key, minimum_millicents, before_month or "")
    taken = {_text(month): int(millicents) for month, millicents in zip(taken[::2], taken[1::2])}
    millicents = sum(taken.values())
    if not millicents:
        return 0
    # Whole cents; a fraction of a cent left over is never charged.
    cents = millicents // MILLICENTS_PER_CENT
    credits = millicents // MILLICENTS_PER_CREDIT

    charge_number = r.incr(_charge_number_key(profile.user_id))
    # The same charge can't be made twice, even when a request to Stripe is retried.
    idempotency_key = "ai-credits-%s-%s" % (profile.user_id, charge_number)
    description = "NewsBlur usage credits past your plan: {:,} credits at 1 cent each".format(credits)
    metadata = {"purpose": INVOICE_PURPOSE, "newsblur_user_id": profile.user_id, "credits": millicents}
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
            amount=cents,
            currency="usd",
            description=description,
            metadata=metadata,
            idempotency_key=idempotency_key + "-item",
        )
        stripe.Invoice.finalize_invoice(invoice_id, auto_advance=True)
    except stripe.error.StripeError as e:
        if invoice_id is None or _cancel_invoice(invoice_id):
            _give_back(r, profile.user_id, taken)
            logging.error(
                "~BR~FWCouldn't invoice %s usage credits, they'll be charged later: %s" % (credits, e)
            )
        else:
            # The invoice's state is unknown, so the next charge settles it before going on, and
            # the daily ChargeMonthlyAICreditOverage settles it even if usage billing is off by then.
            pipe = r.pipeline()
            pipe.hset(_pending_key(profile.user_id), invoice_id, json.dumps(taken))
            pipe.expire(_pending_key(profile.user_id), UNBILLED_KEY_TTL)
            pipe.sadd(_pending_readers_key(), profile.user_id)
            pipe.expire(_pending_readers_key(), UNBILLED_KEY_TTL)
            pipe.execute()
            logging.error(
                "~BR~FWCouldn't finish invoice %s for %s usage credits: %s" % (invoice_id, credits, e)
            )
        return 0
    try:
        stripe.Invoice.pay(invoice_id)
    except stripe.error.StripeError as e:
        # The invoice stays open for Stripe to retry, so the millicents are owed, not returned.
        profile.is_usage_billing = False
        profile.save()
        # Stripe's invoice.payment_failed webhook tells staff (apps/profile/models.py).
        logging.user(
            profile.user,
            "~BR~FWUsage credit charge of %s credits failed, usage billing off: %s" % (credits, e),
        )
        return 0
    r.incr(_paid_charges_key(profile.user_id))
    logging.user(profile.user, "~BC~SB~FBCharged %s usage credits past the plan" % credits)
    return millicents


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
    return charge_unbilled(profile, MINIMUM_CHARGE_MILLICENTS, before_month=_month(local_now))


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


def estimate_monthly_microdollars(stories_per_month, include_images):
    """About what classifiers on a site with this many stories a month spend, at the flat price
    per story. The trainer shows it next to each classifier section."""
    per_story = IMAGE_STORY_MICRODOLLARS if include_images else TEXT_STORY_MICRODOLLARS
    return max(0, int(stories_per_month or 0)) * per_story


def estimate_monthly_credits(stories_per_month, include_images):
    """estimate_monthly_microdollars in credits, to two decimals."""
    return _credits(estimate_monthly_microdollars(stories_per_month, include_images))


def _credits(microdollars):
    """Microdollars as credits, to two decimals, for state()."""
    return round(microdollars / MICRODOLLARS_PER_CREDIT, 2)


def _millicents(microdollars):
    """Microdollars as whole millicents, for the ai_credits payload."""
    return int(round(microdollars / MICRODOLLARS_PER_MILLICENT))


def _x_feed_breakdown(r, user_id, month, limit=25):
    """Return this month's per-feed X spending, highest first, in microdollars."""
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
                "micro": micro,
            }
        )
    return rows


def _snapshot(profile, include_x_feeds=False):
    """One read of the reader's month from Redis, in microdollars, that the usage_credits and
    ai_credits payloads each describe in their own unit (apps/analyzer/ai_credits.py payloads)."""
    local_now = _now_local(profile)
    month = _month(local_now)
    last_day = calendar.monthrange(local_now.year, local_now.month)[1]
    month_start = local_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = month_start + datetime.timedelta(days=last_day)
    included = monthly_credits(profile)
    included_micro = included * MICRODOLLARS_PER_CREDIT
    unlimited = is_unlimited()
    billing = has_usage_billing(profile)
    r = _redis()
    used_micro, unbilled = 0, 0
    x_counts = {}
    relevance_micro = 0
    has_charged = False
    x_feed_rows = []
    if not unlimited:
        # ai_credits.py: the month's total and the parts of it X and AI matching took are read in one transaction, so
        # they describe the same moment and the part classifiers took (_usage_credits) is what is left of the total.
        pipe = r.pipeline()
        pipe.get(_month_key(profile.user_id, month))
        pipe.hgetall(_x_month_key(profile.user_id, month))
        pipe.hgetall(_included_only_key(profile.user_id, month))
        used, x_hash, included_only = pipe.execute()
        used_micro = int(used or 0)
        x_counts = {_text(k): int(v or 0) for k, v in (x_hash or {}).items()}
        # ai_credits.py: what AI matching took from the month is what _SPEND_INCLUDED_ONLY counted in it: all it spent,
        # less what it spent past the included credits, which the month never took. It is the only
        # INCLUDED_ONLY_FEATURES, so past_included is all its own.
        included_only = {_text(k): int(v or 0) for k, v in (included_only or {}).items()}
        relevance_micro = max(
            0, included_only.get("relevance_matching", 0) - included_only.get("past_included", 0)
        )
        unbilled = unbilled_millicents(profile)
        has_charged = int(r.get(_paid_charges_key(profile.user_id)) or 0) > 0
        if include_x_feeds and x_counts.get("micro", 0) > 0:
            x_feed_rows = _x_feed_breakdown(r, profile.user_id, month)
    x_micro = x_counts.get("micro", 0)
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
            "micro": projected_micro,
            "micro_per_day": pace,
            "runs_out_on": runs_out_on,
            # What the month would cost with usage billing, before any limit.
            "overage_usd": round(
                math.ceil(projected_over_micro / MICRODOLLARS_PER_MILLICENT) * MILLICENT_USD, 2
            ),
        }

    if unlimited:
        x_reason = None
    elif not is_billing_available():
        x_reason = "billing_unavailable"
    elif not billing:
        x_reason = "billing_off"
    else:
        x_reason = "limit" if reason == "limit" else None
    x_enabled = bool(getattr(settings, "X_API_BEARER_TOKEN", None))
    upgrade = None if unlimited else upgrade_credits(profile)
    from apps.relevance.access import profile_has_relevance

    return {
        "include_x_feeds": include_x_feeds,
        "included": included,
        "included_micro": included_micro,
        "used_micro": used_micro,
        "x_micro": x_micro,
        "relevance_micro": relevance_micro,
        "has_relevance": profile_has_relevance(profile),
        "x_counts": x_counts,
        "x_feed_rows": x_feed_rows,
        "over_micro": over_micro,
        "unbilled_millicents": unbilled if billing else 0,
        "month": month,
        "resets_on": next_month.date().isoformat(),
        "is_unlimited": unlimited,
        "is_billing_available": is_billing_available(),
        "is_usage_billing": billing,
        "monthly_limit": float(profile.usage_billing_limit) if profile.usage_billing_limit else None,
        "has_completed_charge": has_charged,
        "reason": reason,
        "is_warning": is_warning,
        "forecast": forecast,
        "upgrade_credits": upgrade,
        "x_enabled": x_enabled,
        "x_reason": x_reason,
    }


def _charge_thresholds(snap):
    """The dollar amounts charges happen at, the same in both payloads."""
    next_immediate = (
        IMMEDIATE_CHARGE_MILLICENTS if snap["has_completed_charge"] else FIRST_IMMEDIATE_CHARGE_MILLICENTS
    )
    return {
        # Overage waiting to be charged: once its month is over if it's at least
        # minimum_charge_usd ($5), or right away at immediate_charge_usd ($5 first, $10 after).
        "unbilled_usd": round(snap["unbilled_millicents"] * MILLICENT_USD, 2),
        "minimum_charge_usd": round(MINIMUM_CHARGE_MILLICENTS * MILLICENT_USD, 2),
        "immediate_charge_usd": round(next_immediate * MILLICENT_USD, 2),
        "first_immediate_charge_usd": round(FIRST_IMMEDIATE_CHARGE_MILLICENTS * MILLICENT_USD, 2),
        "subsequent_immediate_charge_usd": round(IMMEDIATE_CHARGE_MILLICENTS * MILLICENT_USD, 2),
    }


def _shared_fields(snap):
    """The fields both payloads send the same way, in dollars, dates and flags."""
    over_millicents = snap["over_micro"] // MICRODOLLARS_PER_MILLICENT
    fields = {
        "month": snap["month"],
        "resets_on": snap["resets_on"],
        "is_unlimited": snap["is_unlimited"],
        "is_billing_available": snap["is_billing_available"],
        "is_usage_billing": snap["is_usage_billing"],
        "monthly_limit": snap["monthly_limit"],
        "overage_usd": round(over_millicents * MILLICENT_USD, 2),
        "has_completed_charge": snap["has_completed_charge"],
        "is_paused": snap["reason"] is not None,
        "pause_reason": snap["reason"],
        "is_warning": snap["is_warning"],
    }
    fields.update(_charge_thresholds(snap))
    return fields


def _usage_credits(snap):
    """state() from a snapshot: credits are cents, sent as numbers to two decimals."""
    x_micro = snap["x_micro"]
    x_counts = snap["x_counts"]
    x_feeds = {
        "enabled": snap["x_enabled"],
        "can_use": snap["x_enabled"] and snap["x_reason"] is None,
        "pause_reason": snap["x_reason"],
        "used": _credits(x_micro),
        "used_usd": round(x_micro / 1_000_000, 4),
        "posts": x_counts.get("posts", 0),
        "media_posts": x_counts.get("media_posts", 0),
        "quoted_posts": x_counts.get("quoted_posts", 0),
    }
    if snap["include_x_feeds"]:
        x_feeds["feeds"] = [
            {
                "feed_id": row["feed_id"],
                "feed_title": row["feed_title"],
                "feed_address": row["feed_address"],
                "posts": row["posts"],
                "credits": _credits(row["micro"]),
                "usd": round(row["micro"] / 1_000_000, 4),
            }
            for row in snap["x_feed_rows"]
        ]
    forecast = None
    if snap["forecast"]:
        forecast = {
            "credits": _credits(snap["forecast"]["micro"]),
            "credits_per_day": _credits(snap["forecast"]["micro_per_day"]),
            "runs_out_on": snap["forecast"]["runs_out_on"],
            "overage_usd": snap["forecast"]["overage_usd"],
        }
    used_micro = snap["used_micro"]
    relevance_micro = snap["relevance_micro"]
    payload = {
        "credit_usd": CREDIT_USD,
        "included": float(snap["included"]),
        "used": _credits(used_micro),
        # ai_credits.py: everything but X, natural language classifiers and AI matching together, as released apps
        # read it. classifier_used and relevance_used divide it, so the month is always classifier_used,
        # relevance_used and x_used. relevance_used is None, a row no client shows, only when the account has no Sort
        # by relevance (apps/relevance/access.py) and matching took nothing from its month: one that left Premium
        # Archive, or a team that changed plans, after matching spent this month keeps that figure until the month
        # turns.
        "ai_used": _credits(max(0, used_micro - x_micro)),
        "classifier_used": _credits(max(0, used_micro - x_micro - relevance_micro)),
        "relevance_used": _credits(relevance_micro) if snap["has_relevance"] or relevance_micro else None,
        "x_used": _credits(x_micro),
        "remaining": _credits(max(0, snap["included_micro"] - used_micro)),
        "overage_credits": _credits(snap["over_micro"]),
        "unbilled_credits": round(snap["unbilled_millicents"] / MILLICENTS_PER_CREDIT, 2),
        "forecast": forecast,
        "upgrade_credits": float(snap["upgrade_credits"]) if snap["upgrade_credits"] else None,
        "plan_credits": plan_credits(),
        "prices": prices(),
        "x_feeds": x_feeds,
    }
    payload.update(_shared_fields(snap))
    return payload


def _legacy_ai_credits(snap):
    """The ai_credits payload from a snapshot: every credit amount is a whole number of millicents, the
    credit iOS and Android builds that count 1,000 credits to the cent show, with the keys and
    types they parse (clients/ios/Classes/AIClassifiers.swift, clients/android AiClassifierResponses.kt)."""
    x_micro = snap["x_micro"]
    x_counts = snap["x_counts"]
    legacy_prices = legacy_x_prices()
    x_feeds = {
        "enabled": snap["x_enabled"],
        "can_use": snap["x_enabled"] and snap["x_reason"] is None,
        "pause_reason": snap["x_reason"],
        "used": _millicents(x_micro),
        "used_usd": round(x_micro / 1_000_000, 4),
        "posts": x_counts.get("posts", 0),
        "lookups": x_counts.get("lookups", 0),
        "post_credits": legacy_prices["x_post_credits"],
        "post_usd": legacy_prices["x_post_usd"],
        "lookup_credits": legacy_prices["x_lookup_credits"],
        "lookup_usd": legacy_prices["x_lookup_usd"],
    }
    if snap["include_x_feeds"]:
        x_feeds["feeds"] = [
            {
                "feed_id": row["feed_id"],
                "feed_title": row["feed_title"],
                "feed_address": row["feed_address"],
                "posts": row["posts"],
                "credits": _millicents(row["micro"]),
                "usd": round(row["micro"] / 1_000_000, 4),
            }
            for row in snap["x_feed_rows"]
        ]
    forecast = None
    if snap["forecast"]:
        forecast = {
            "credits": _millicents(snap["forecast"]["micro"]),
            "credits_per_day": _millicents(snap["forecast"]["micro_per_day"]),
            "runs_out_on": snap["forecast"]["runs_out_on"],
            "overage_usd": snap["forecast"]["overage_usd"],
        }
    used_micro = snap["used_micro"]
    payload = {
        "included": snap["included"] * MILLICENTS_PER_CREDIT,
        "used": _millicents(used_micro),
        "ai_used": _millicents(max(0, used_micro - x_micro)),
        "x_used": _millicents(x_micro),
        "remaining": _millicents(max(0, snap["included_micro"] - used_micro)),
        "overage_credits": snap["over_micro"] // MICRODOLLARS_PER_MILLICENT,
        "credit_usd": MILLICENT_USD,
        "forecast": forecast,
        "upgrade_credits": (
            snap["upgrade_credits"] * MILLICENTS_PER_CREDIT if snap["upgrade_credits"] else None
        ),
        "x_feeds": x_feeds,
    }
    payload.update(_shared_fields(snap))
    return payload


def state(profile, include_x_feeds=False):
    """Everything the web, iOS and Android show about a reader's usage credits this month, in
    credits (cents). Sent as usage_credits; see payloads."""
    return _usage_credits(_snapshot(profile, include_x_feeds))


def payloads(profile, include_x_feeds=False):
    """Both payloads from one read of Redis, so they always describe the same dollars.

    ai_credits.py: Sent with the profile (apps/profile/models.py canonical) and by
    /analyzer/ai_classifier_usage and the usage billing endpoints in apps/profile/views.py.
    Those ask it of the account whose credits a reader spends, the team owner's on a team
    (Profile.credits_payloads).
    """
    snap = _snapshot(profile, include_x_feeds)
    return {"usage_credits": _usage_credits(snap), "ai_credits": _legacy_ai_credits(snap)}
