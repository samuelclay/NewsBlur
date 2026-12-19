"""On an active team the team pays for its people's X feeds as it pays for their natural language classifiers. A
teammate's X feeds and the X sites in the team's folders run on the team owner's usage billing and spend the owner's
credits (apps/profile/models.py Profile.credits_profile, asked by apps/analyzer/ai_credits.py x_pause_reason), and a
fetch is charged once for everyone on the team it is for (utils/twitter_fetcher.py charge_x_feed_subscribers).

What the team spends on a feed its owner follows, which every X site in the team's folders is, is listed under that
feed as any of the owner's own. What it spends on a feed only teammates follow is split between their shares of the
owner's month, by teammate, and the feed is never named to the owner: a team never reads anyone's private account.

An account on no team, and anyone whose seat has ended, pays for their own X feeds as before."""

from django.contrib.auth.models import User
from django.utils.translation import gettext

from apps.analyzer import ai_credits
from apps.team.models import Team, TeamMember

# x_feeds.py: why a teammate can't follow, turn on or refresh X feeds now (apps/analyzer/ai_credits.py
# x_pause_reason), told apart from billing_off and limit, which are about an account's own usage billing.
TEAM_BILLING_OFF = "team_billing_off"
TEAM_LIMIT = "team_limit"
TEAM_REASONS = (TEAM_BILLING_OFF, TEAM_LIMIT)
# x_feeds.py: every reason an X site can't go in a team folder (apps/team/sites.py add_team_site), as
# utils/twitter_fetcher.py x_access_denial_reason gives them: a teammate's, and the owner's about their own billing.
X_SITE_REASONS = ("unavailable", "billing_unavailable", "billing_off", "limit") + TEAM_REASONS


def x_payers(profiles):
    """{user id: the Profile whose usage billing pays for that account's X feeds} for these Profiles of a feed's
    followers: on an active team its owner's, one Profile for each team, and otherwise the account's own.

    One query when any of them holds Premium Pro, which everyone on an active team does, and none otherwise. It sets
    each Pro profile's credits_team and credits_profile, and each owner's credits_team, so nothing asked of them about
    credits afterwards looks their team up again."""
    payers = {profile.user_id: profile for profile in profiles}
    pro_ids = [profile.user_id for profile in profiles if profile.is_pro]
    if not pro_ids:
        return payers
    seats = TeamMember.objects.select_related("team__owner__profile").filter(
        user_id__in=pro_ids,
        status=TeamMember.STATUS_ACTIVE,
        team__status=Team.STATUS_ACTIVE,
        team__owner__isnull=False,
    )
    team_ids = {}
    owners = {}
    for seat in seats:
        if seat.team_id not in owners:
            owner = payers.get(seat.team.owner_id) or seat.team.owner.profile
            owner.__dict__["credits_team"] = seat.team
            owners[seat.team_id] = owner
        team_ids[seat.user_id] = seat.team_id
    for profile in profiles:
        if not profile.is_pro:
            continue
        owner = owners.get(team_ids.get(profile.user_id))
        profile.__dict__["credits_team"] = owner and owner.credits_team
        if owner:
            profile.__dict__["credits_profile"] = owner
            payers[profile.user_id] = owner
    return payers


def x_charges(feed_id, payers):
    """The charges one fetch of feed_id makes, given {user id the fetch is for: the Profile that pays for them}
    (x_payers): [(charged user id, the feed id its X spending lists the charge under or None, the user ids it is shared
    between)], one for each account that pays, in user id order.

    A charge is listed under the feed when the charged account is among those it is for: an account on no team, or a
    team whose owner follows the feed. Otherwise it is for teammates alone, and shared between them (add_x_shares).
    """
    followers = {}
    for user_id, payer in payers.items():
        followers.setdefault(payer.user_id, set()).add(user_id)
    charges = []
    for payer_id in sorted(followers):
        user_ids = followers[payer_id]
        if payer_id in user_ids:
            charges.append((payer_id, feed_id, ()))
        else:
            charges.append((payer_id, None, sorted(user_ids)))
    return charges


def _shares_key(user_id, month):
    """The hash of each teammate's share of the X spending counted on their team owner's month, in microdollars."""
    return "%s:%s:%s:x_shares" % (ai_credits.KEY_PREFIX, user_id, month)


def _share_posts_key(user_id, month):
    """The hash of the posts in each teammate's share of the X spending on their team owner's month."""
    return "%s:%s:%s:x_share_posts" % (ai_credits.KEY_PREFIX, user_id, month)


def add_x_shares(pipe, user_id, month, shared_by, cost_micro, posts):
    """Into the pipeline that counts an X charge on user_id's month (apps/analyzer/ai_credits.py spend_x), its cost and
    posts split equally between the teammates of shared_by, in whole microdollars and whole posts, with what doesn't
    split going to the lowest user id."""
    shared_by = sorted(set(shared_by))
    micro_each, micro_left = divmod(cost_micro, len(shared_by))
    posts_each, posts_left = divmod(posts, len(shared_by))
    shares_key = _shares_key(user_id, month)
    posts_key = _share_posts_key(user_id, month)
    for index, share_user_id in enumerate(shared_by):
        pipe.hincrby(shares_key, str(share_user_id), micro_each + (micro_left if index == 0 else 0))
        share_posts = posts_each + (posts_left if index == 0 else 0)
        if share_posts:
            pipe.hincrby(posts_key, str(share_user_id), share_posts)
    pipe.expire(shares_key, ai_credits.MONTH_KEY_TTL)
    if posts:
        pipe.expire(posts_key, ai_credits.MONTH_KEY_TTL)


def x_shares(user_id, month):
    """{teammate's user id: (microdollars, posts)} of the X spending on user_id's month that was shared."""
    r = ai_credits._redis()
    micro = r.hgetall(_shares_key(user_id, month)) or {}
    if not micro:
        return {}
    posts = {
        ai_credits._text(key): int(value or 0)
        for key, value in (r.hgetall(_share_posts_key(user_id, month)) or {}).items()
    }
    return {
        int(ai_credits._text(key)): (int(value or 0), posts.get(ai_credits._text(key), 0))
        for key, value in micro.items()
    }


def x_teammate_shares(user_id, month):
    """For a team owner (apps/profile/models.py Profile.credits_payloads): each teammate's share of what the team spent
    this month on X feeds only teammates follow, most first, with their username, microdollars and posts, and never a
    feed. A teammate who has since left keeps their row for the month."""
    shares = x_shares(user_id, month)
    if not shares:
        return []
    usernames = dict(User.objects.filter(pk__in=list(shares)).values_list("pk", "username"))
    ordered = sorted(shares.items(), key=lambda share: (-share[1][0], share[0]))
    return [
        {"user_id": share_user_id, "username": usernames.get(share_user_id), "micro": micro, "posts": posts}
        for share_user_id, (micro, posts) in ordered
        if micro > 0
    ]


def x_teammates(shares, credits):
    """x_teammate_shares as one payload's x_feeds.teammates, with credits, dollars and posts: credits turns microdollars
    into that payload's credits (apps/analyzer/ai_credits.py _credits for usage_credits, in cents, and _millicents for
    ai_credits)."""
    return [
        {
            "user_id": share["user_id"],
            "username": share["username"],
            "credits": credits(share["micro"]),
            "usd": round(share["micro"] / 1_000_000, 4),
            "posts": share["posts"],
        }
        for share in shares
    ]


def x_site_refusal_message(reason, team_id):
    """What someone refused an X site in a team folder for one of X_SITE_REASONS is told (apps/team/folder_edits.py
    folder_failure), as utils/twitter_fetcher.py x_denial_message words it. Only the team's owner is refused for a
    reason about an account's own usage billing, since a teammate's are the team's, so it is worded for the owner.
    """
    from utils.twitter_fetcher import x_denial_message

    owner = Team.objects.select_related("owner").get(pk=team_id).owner
    return x_denial_message(reason, owner)


def team_x_message(reason, user, for_refresh=False):
    """What a teammate is told when the team can't pay for X feeds now (utils/twitter_fetcher.py x_denial_message):
    that X feeds use the team's credits and its owner manages usage billing, or that the team reached the monthly limit
    its owner set."""
    if reason == TEAM_LIMIT:
        credits_profile = getattr(getattr(user, "profile", None), "credits_profile", None)
        limit = getattr(credits_profile, "usage_billing_limit", None)
        if limit:
            return gettext(
                "Your team's usage credits reached the $%(limit)s monthly limit its owner set. Ask your team's owner "
                "to raise or remove it to keep X feeds updating."
            ) % {"limit": ("%.2f" % float(limit))}
        return gettext(
            "Your team's usage credits reached the monthly limit its owner set. Ask your team's owner to raise or "
            "remove it."
        )
    if for_refresh:
        return gettext(
            "X feeds use your team's usage credits, and your team's owner manages usage billing. Ask them to turn "
            "it on to refresh X feeds."
        )
    return gettext(
        "X feeds use your team's usage credits, and your team's owner manages usage billing. Ask them to turn it on "
        "to follow X accounts."
    )
