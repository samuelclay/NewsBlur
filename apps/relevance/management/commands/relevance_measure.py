"""Print, for one account, what relevance would rank and learn from: per profile, its own sites (personal) and the
team's sites it sees (team), how many sites there are, how many have Premium Archive subscribers and are indexed for
discovery (so their new stories get the embedding similarity is measured on), how many stories they publish a month,
how many unread stories each site has in the unread window and how many of those have an embedding, and how many
saves, shares and read times there are to learn from.

Measuring only reads. Unread stories are the site's stories since its read date that its read set doesn't hold, read
without the unread cache's own bookkeeping, so stories marked unread by hand before the window aren't counted. Read
times are kept for 8 days (apps/statistics/rtrending.py), so those cover the last 8 days of the account's last 1,000
reads. On the team profile, saves, shares and read times are every active teammate's on the team's sites.

Then, for each profile, what it has learned (apps/relevance/builder.py): its revision and state, its examples by kind
and sign and how many have an embedding, its centroids, its calibration, and the sites with the highest and lowest
affinity. With --rebuild it first rebuilds each profile on the spot, making it if it doesn't exist yet.

With --score <feed id> it then scores that site's newest unread stories for the account (apps/relevance/scorer.py),
under the profile that ranks the site for them, and prints each one's tier and reasons and how many came from the
cache. Scoring keeps what it computes in the cache, as the reader will.

With --fetched <feed id>, and no account needed, it prints whether a fetch of that site's new stories scores them,
and for each subscriber to the site whether their profile is scored and why or why not (apps/relevance/fetched.py).

With --order <folder, feed id or "everything"> it prints, instead of all of that, the account's relevance order of
that folder, site or All Site Stories (apps/relevance/order.py) page by page: each story's tier, rank, date, title
and reasons, with the list's counts. It ranks as opening the list does, keeping no score it computes, marking no
profile used and queuing nothing, so all it writes is the list's snapshot, which lives an hour.

With --why <story hash> it prints, instead, what Why answers the account for that story (apps/relevance/why.py):
its tier, score and reasons, scored now, keeping nothing. With --sites it prints what the learned dialog's header
(apps/relevance/summary.py) and every page of its Sites tab (apps/relevance/habits.py) answer the account, for its own
profile and its team's. Both print the endpoints' own answers and write nothing.

With --press <story hash> --value 1|-1|0 --snapshot <id> --after <story hash> it prints what that press, made in the
account's list open in relevance order with that snapshot and the reader on the --after story, would move
(apps/relevance/moves.py): how many stories below the reader are alike enough, and for each story it would nudge, its
similarity, its kept score before and after and its place in the list before and after, then the list's counts. It is
a dry run by default (--dry-run): the press isn't saved and the moves are worked out by the press's own script, run
read-only, so nothing at all is written. --write saves the press and makes its moves, as pressing it in the list does.

With --evaluate it prints, instead, how the stories the account opened, read for 30 seconds or more, saved, shared,
pressed More or Less on and left unread in its last --days days fall across the five groups, under the current
constants and under each --alternative given (apps/relevance/evaluation.py), each scored with what its profile had
learned before those days, with a score for each setting, as a table or with --json as JSON. It names stories by
their hashes, and by their titles only with --titles, and writes nothing.

Without --rebuild, --score, --order or --press --write it writes nothing.

    python manage.py relevance_measure <username> [--rebuild] [--score <feed id>]
    python manage.py relevance_measure <username> --order <folder, feed id or everything> [--pages 3] [--limit 12]
    python manage.py relevance_measure <username> --press <story hash> --value 1 --snapshot <id> --after <story hash>
    python manage.py relevance_measure <username> --why <story hash>
    python manage.py relevance_measure <username> --sites
    python manage.py relevance_measure <username> --evaluate [--days 30] [--alternative "cuts=0.5,0.15,-0.15,-0.5
        weights=0.6,0.3,0.1 scale=2.5 nudge=0.45,0.75"] [--unread-sample 1000] [--titles] [--json]
    python manage.py relevance_measure --fetched <feed id>"""

import datetime
import json
import statistics
from collections import Counter, defaultdict

import elasticsearch
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.http import QueryDict

from apps.reader.folders import resolve_folders
from apps.reader.models import UnreadWindow, UserSubscription, team_window_user
from apps.relevance import evaluation, fetched, order
from apps.relevance.access import (
    RelevanceProfileKey,
    has_relevance,
    relevance_profile_for,
)
from apps.relevance.builder import rebuild_state, refresh_profile
from apps.relevance.feedback import record_press
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    SCOPE_PERSONAL,
    SCOPE_TEAM,
    SIGNAL_DAYS,
    MRelevanceProfile,
    public_scope,
    team_scope,
)
from apps.relevance.moves import announce_press, press_moves
from apps.relevance.scorer import (
    HIGHLY_RELEVANT,
    LESS_RELEVANT,
    LIKELY_RELEVANT,
    NEUTRAL,
    NOT_RELEVANT,
    score_stories,
)
from apps.relevance.views import profile_answer, sites_answer, why_answer
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.search.models import DiscoverStory
from apps.social.models import MSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import site_accounts
from apps.team.models import Team, TeamMember
from utils.feed_functions import chunks

# relevance_measure.py: how many reads of the account's recent reads list (lRS) are looked up for read times.
RECENT_READS = 1000
# relevance_measure.py: how many story hashes one Elasticsearch request asks about.
EMBEDDING_BATCH = 500
# relevance_measure.py: how many read time lookups go to Redis in one round trip, outside a transaction, so the
# command never holds Redis for long.
READ_TIME_BATCH = 200
# relevance_measure.py: how many of a site's newest unread stories --score scores.
SCORE_STORIES = 500
# relevance_measure.py: the most pages of the Sites tab --sites prints for a profile.
SITES_PAGES = 100
TIER_NAMES = {
    HIGHLY_RELEVANT: "Highly relevant",
    LIKELY_RELEVANT: "Likely relevant",
    NEUTRAL: "Neutral",
    LESS_RELEVANT: "Less relevant",
    NOT_RELEVANT: "Not at all relevant",
}
# relevance_measure.py: what --fetched says of each subscriber, by why they are or aren't scored.
FETCHED_REASONS = {
    fetched.SCORED: "scored",
    fetched.PAST_CAP: "not scored: past the %(cap)s profiles a fetch scores, so their list scores it when it opens",
    fetched.NO_RELEVANCE: "not scored: %(plan)s has no relevance",
    fetched.MUTED: "not scored: muted",
    fetched.NOT_USED: "not scored: has never used relevance",
    fetched.TEAM_SITE: "not scored: a site of the team %(team)s, which the team's profile ranks",
}


def plan_name(profile):
    if profile.is_pro:
        return "Premium Pro"
    if profile.is_archive_extra:
        return "Archive Extra"
    if profile.is_archive:
        return "Premium Archive"
    if profile.is_premium:
        return "Premium"
    return "free"


def discover_client():
    """An Elasticsearch client for the discovery index. Made here rather than through DiscoverStory.ES, which makes
    the index when it is missing, since this command only reads."""
    return elasticsearch.Elasticsearch(settings.ELASTICSEARCH_DISCOVER_HOST)


def embedded_story_hashes(story_hashes):
    """The ones of these story hashes that have an embedding in the discovery index, asked by id without reading the
    vectors, or None when the index can't be read."""
    found = set()
    try:
        client = discover_client()
        for batch in chunks(list(story_hashes), EMBEDDING_BATCH):
            docs = client.mget(body={"ids": batch}, index=DiscoverStory.index_name(), _source=False)["docs"]
            found.update(doc["_id"] for doc in docs if doc.get("found"))
    except elasticsearch.exceptions.ElasticsearchException:
        return None
    return found


def unread_story_hashes(accounts, subscriptions):
    """{feed id: [story hashes]}: each site's stories since its read date, in its account's unread window, that the
    read set the person reads it with doesn't hold: the subscription's own, the team's read through its holder or the
    person's own read state of a team site, read in the team's unread window as the reader reads it
    (apps/reader/models.py team_window_user). Read only: the feed's story index and the read set."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline()
    for subscription in subscriptions:
        window_user = team_window_user(subscription, accounts.user_id) or accounts.user
        pipeline.zrangebyscore(
            "zF:%s" % subscription.feed_id, UnreadWindow.of(window_user).read_date(subscription), "+inf"
        )
    candidates = dict(zip([subscription.feed_id for subscription in subscriptions], pipeline.execute()))

    read_user_ids = {subscription.feed_id: subscription.user_id for subscription in subscriptions}
    pipeline = r.pipeline()
    asked = []
    for feed_id, story_hashes in candidates.items():
        if story_hashes:
            pipeline.smismember("RS:%s:%s" % (read_user_ids[feed_id], feed_id), story_hashes)
            asked.append(feed_id)
    unread = {feed_id: [] for feed_id in candidates}
    for feed_id, read_flags in zip(asked, pipeline.execute()):
        unread[feed_id] = [
            story_hash for story_hash, is_read in zip(candidates[feed_id], read_flags) if not is_read
        ]
    return unread


def read_times(user_id):
    """{story hash: the longest read of it in seconds} among the account's last RECENT_READS reads, from the 8 days
    of read times kept: one ZMSCORE per day and shard key for the stories kept under it, sent READ_TIME_BATCH at a
    time outside a transaction."""
    story_hashes = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).lrange(
        "lRS:%s" % user_id, 0, RECENT_READS - 1
    )
    if not story_hashes:
        return {}
    days = [
        (datetime.date.today() - datetime.timedelta(days=day)).strftime("%Y-%m-%d")
        for day in range(RTrendingStory.TTL_DAYS)
    ]
    by_shard = defaultdict(list)
    for story_hash in dict.fromkeys(story_hashes):
        by_shard[RTrendingStory._story_shard(story_hash)].append(story_hash)
    lookups = [
        ("%s:%s:%s" % (RTrendingStory.USER_DURATION_PREFIX, day, shard), shard_hashes)
        for day in days
        for shard, shard_hashes in sorted(by_shard.items())
    ]

    stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    longest = {}
    for batch in chunks(lookups, READ_TIME_BATCH):
        pipeline = stats.pipeline(transaction=False)
        for key, shard_hashes in batch:
            pipeline.zmscore(
                key, [RTrendingStory._story_user_member(story_hash, user_id) for story_hash in shard_hashes]
            )
        for (key, shard_hashes), scores in zip(batch, pipeline.execute()):
            for story_hash, seconds in zip(shard_hashes, scores):
                if seconds:
                    longest[story_hash] = max(longest.get(story_hash, 0), int(seconds))
    return longest


def signals(user_ids, feed_ids, since):
    """Saves, shares and read times of these accounts on these sites since since: (saves, shares, reads of 3 seconds
    or more, reads of 30 seconds or more)."""
    feed_ids = set(feed_ids)
    saves = sum(
        1
        for save in MStarredStory.objects(user_id__in=user_ids, starred_date__gte=since).only("story_feed_id")
        if save.story_feed_id in feed_ids
    )
    shares = sum(
        1
        for share in MSharedStory.objects(user_id__in=user_ids, shared_date__gte=since).only("story_feed_id")
        if share.story_feed_id in feed_ids
    )
    opened = read = 0
    for user_id in user_ids:
        for story_hash, seconds in read_times(user_id).items():
            if int(story_hash.split(":")[0]) not in feed_ids:
                continue
            opened += seconds >= RTrendingStory.MIN_READ_TIME_SECONDS
            read += seconds >= RTrendingStory.GOOD_READ_TIME_SECONDS
    return saves, shares, opened, read


def measure(user, top=10):
    """What relevance would size for this account, as a dict: its plan and team, and for each profile it has sites
    in, what the module docstring lists."""
    accounts = site_accounts(user)
    subscriptions = accounts.subscriptions(active=True, select_feed=True)
    by_scope = {SCOPE_PERSONAL: [], SCOPE_TEAM: []}
    for subscription in subscriptions:
        scope = SCOPE_TEAM if accounts.is_team_site(subscription.feed_id) else SCOPE_PERSONAL
        by_scope[scope].append(subscription)

    since = datetime.datetime.utcnow() - datetime.timedelta(days=SIGNAL_DAYS)
    teammates = []
    if accounts.team_id:
        teammates = list(
            TeamMember.objects.filter(team_id=accounts.team_id, status=TeamMember.STATUS_ACTIVE).values_list(
                "user_id", flat=True
            )
        )
    profiles = {}
    for scope, scope_subscriptions in by_scope.items():
        if not scope_subscriptions:
            continue
        feeds = {subscription.feed_id: subscription.feed for subscription in scope_subscriptions}
        embedded_sites = [
            feed for feed in feeds.values() if (feed.archive_subscribers or 0) > 0 and feed.discover_indexed
        ]
        unread = unread_story_hashes(accounts, scope_subscriptions)
        all_unread = [story_hash for story_hashes in unread.values() for story_hash in story_hashes]
        embedded = embedded_story_hashes(all_unread) if all_unread else set()
        counts = sorted((len(story_hashes) for story_hashes in unread.values()), reverse=True)
        people = teammates if scope == SCOPE_TEAM else [user.pk]
        saves, shares, opened, read = signals(people, feeds, since)
        profiles[scope] = {
            "account": accounts.owner.username if scope == SCOPE_TEAM else user.username,
            "sites": len(feeds),
            "sites_with_archive_subscribers": sum(
                1 for feed in feeds.values() if (feed.archive_subscribers or 0) > 0
            ),
            "sites_discover_indexed": sum(1 for feed in feeds.values() if feed.discover_indexed),
            "sites_with_embeddings": len(embedded_sites),
            "stories_per_month": sum(feed.average_stories_per_month or 0 for feed in feeds.values()),
            "stories_per_month_with_embeddings": sum(
                feed.average_stories_per_month or 0 for feed in embedded_sites
            ),
            "unread": len(all_unread),
            "sites_with_unread": sum(1 for count in counts if count),
            "unread_median_per_site": statistics.median(counts) if counts else 0,
            "unread_most_per_site": counts[0] if counts else 0,
            "unread_top_sites": sorted(
                ((feeds[feed_id].feed_title, len(story_hashes)) for feed_id, story_hashes in unread.items()),
                key=lambda site: -site[1],
            )[:top],
            "unread_with_embeddings": None if embedded is None else len(embedded),
            "people": len(people),
            "saves": saves,
            "shares": shares,
            "reads_3s": opened,
            "reads_30s": read,
        }
    return {
        "username": user.username,
        "plan": plan_name(user.profile),
        "relevance": user.profile.is_archive,
        "team": accounts.team.name if accounts.team_id else None,
        "unread_days": user.profile.days_of_unread or settings.DAYS_OF_UNREAD,
        "profiles": profiles,
    }


def profile_keys(user):
    """[(scope as clients name it, RelevanceProfileKey)] of the profiles this account teaches: its own, and its
    current team's, kept on the team owner's account."""
    keys = [(SCOPE_PERSONAL, RelevanceProfileKey(user.pk, SCOPE_PERSONAL))]
    accounts = site_accounts(user)
    if accounts.team_id:
        keys.append((SCOPE_TEAM, RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id))))
    return keys


def learned(user, rebuild=False, top=10):
    """{scope: what that profile of this account has learned} (describe_learned), each rebuilt first when rebuild is
    true, which makes a profile that doesn't exist yet. Writes nothing otherwise."""
    report = {}
    for scope, key in profile_keys(user):
        outcome = None
        if rebuild:
            MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).update_one(
                upsert=True, set_on_insert__created_date=datetime.datetime.utcnow()
            )
            outcome = refresh_profile(key)
        profile = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).first()
        report[scope] = describe_learned(profile, outcome, top)
    return report


def describe_learned(profile, outcome=None, top=10):
    """What a profile holds, as a dict: whether it exists, the rebuild's outcome when one ran, its revision, state and
    dates, its examples by sign and kind and how many have an embedding, each centroid's weight, its calibration, and
    the top sites with the highest and the lowest affinity, by title."""
    if not profile:
        return {"exists": False, "outcome": outcome}
    examples = profile.examples or []
    affinity = sorted(
        ((int(feed_id), value) for feed_id, value in (profile.affinity or {}).items()),
        key=lambda site: (-site[1], site[0]),
    )
    highest = [site for site in affinity if site[1] > 0][:top]
    lowest = [site for site in reversed(affinity) if site[1] < 0][:top]
    titles = dict(
        Feed.objects.filter(pk__in=[feed_id for feed_id, _ in highest + lowest]).values_list(
            "pk", "feed_title"
        )
    )
    # relevance_measure.py: a rebuild whose worker stopped is shown as failed (apps/relevance/builder.py).
    state, failure = rebuild_state(profile)
    return {
        "exists": True,
        "outcome": outcome,
        "revision": profile.revision or 0,
        "state": state,
        "state_date": profile.state_date,
        "failure": failure,
        "built_date": profile.built_date,
        "used_date": profile.used_date,
        "positive": dict(Counter(example.kind for example in examples if example.sign > 0)),
        "negative": dict(Counter(example.kind for example in examples if example.sign < 0)),
        "with_vectors": sum(1 for example in examples if example.has_vector),
        "examples": len(examples),
        "positive_centroids": list(profile.positive_weights or []),
        "negative_centroids": list(profile.negative_weights or []),
        "calibration": dict(profile.calibration or {}),
        "highest": [(titles.get(feed_id, str(feed_id)), value) for feed_id, value in highest],
        "lowest": [(titles.get(feed_id, str(feed_id)), value) for feed_id, value in lowest],
        "sites_with_affinity": len(affinity),
    }


def score_site(user, feed_id, limit=SCORE_STORIES):
    """What scoring this site's newest unread stories gives for the account, as a dict, keeping the scores computed in
    the cache (apps/relevance/scorer.py score_stories): the site, the profile that ranks it and its revision, how many
    unread stories it has, and for up to limit of the newest, newest first within each tier from Highly relevant
    down, each one's tier, reasons and title, with how many came from the cache, were stale or wait for an
    embedding. None for a site the account doesn't read."""
    accounts = site_accounts(user)
    subscription = accounts.read_subscription(feed_id)
    if not subscription:
        return None
    key = relevance_profile_for(user, subscription.feed_id)
    unread = unread_story_hashes(accounts, [subscription])[subscription.feed_id]
    newest = list(reversed(unread))[:limit]
    stories = Feed.format_stories(MStory.objects(story_hash__in=newest)) if newest else []
    scores = score_stories(key, stories)
    scored = sorted(
        (story for story in stories if story["story_hash"] in scores),
        key=lambda story: (
            -scores[story["story_hash"]].tier,
            -int(story["story_timestamp"]),
            story["story_hash"],
        ),
    )
    return {
        "feed_title": subscription.feed.feed_title,
        "feed_id": subscription.feed_id,
        "scope": public_scope(key.scope),
        "account": User.objects.filter(pk=key.account_id).values_list("username", flat=True).first(),
        "revision": learned_profile(key).revision,
        "unread": len(unread),
        "scored": len(scores),
        "cached": sum(1 for entry in scores.values() if entry.cached),
        "stale": sum(1 for entry in scores.values() if entry.stale),
        "pending": sum(1 for entry in scores.values() if entry.pending),
        "tiers": Counter(entry.tier for entry in scores.values()),
        "stories": [
            (scores[story["story_hash"]].tier, scores[story["story_hash"]].reasons, story["story_title"])
            for story in scored
        ],
    }


def relevance_order(user, target, read_filter="unread", limit=12, pages=3):
    """The account's relevance order of a folder (by its path in the feed list or its own title), a site (by its feed
    id) or "everything", as a dict, or None when the account reads no such list: the list, its counts, and its first
    pages, each a list of (tier, rank, date, title, reasons). Made as opening the list in the river makes it
    (apps/relevance/order.py), with measuring on, so it writes only the snapshot."""
    accounts = site_accounts(user)
    if target.isdigit():
        kind, feed_ids = "feed", [int(target)]
    elif target == "everything":
        kind, feed_ids = "river", sorted(accounts.subscribed_feed_ids(active=True))
    else:
        folders = resolve_folders(user).flatten_folders()
        named = [
            path for path in folders if path.strip() and (path == target or path.split(" - ")[-1] == target)
        ]
        if not named:
            return None
        kind, feed_ids = "river", sorted(folders[named[0]])
    usersubs = UserSubscription.subs_for_feeds(
        user.pk, feed_ids=feed_ids, read_filter=read_filter, accounts=accounts, hidden_unread=True
    )
    if not usersubs:
        return None
    params = QueryDict(mutable=True)
    params["read_filter"] = read_filter
    listing = order.relevance_list(user, order.RELEVANCE, params, feed_ids, kind, measuring=True)
    if not listing.served:
        return {"served": False, "sites": len(usersubs)}
    report = {"served": True, "sites": len(usersubs), "pages": []}
    reasons = {}
    cursor = None
    for number in range(pages):
        if number:
            params["relevance_snapshot"] = report["snapshot"]
            params["relevance_cursor"] = cursor
            listing = order.relevance_list(user, order.RELEVANCE, params, feed_ids, kind, measuring=True)
        _, _, mstories, has_more = listing.page(
            usersubs, feed_ids, read_filter, None, None, limit, accounts, "other", read_states=False
        )
        reasons.update((story_hash, entry.reasons) for story_hash, entry in listing.scores.items())
        if not number:
            report.update(
                snapshot=listing.snapshot,
                counts={tier: int(listing.info.get("c%d" % tier) or 0) for tier in order.TIERS},
                hidden=int(listing.info.get("hidden") or 0),
                unranked=int(listing.info.get("unranked") or 0),
                older=listing.info.get("older") == "1",
            )
        ranks = dict(listing.page_entries)
        report["pages"].append(
            [
                (
                    order.tier_of(ranks[story.story_hash]),
                    ranks[story.story_hash],
                    story.story_date,
                    story.story_title,
                    reasons.get(story.story_hash, ()),
                )
                for story in mstories
            ]
        )
        cursor = listing.next_cursor
        if not has_more:
            break
    return report


def fetch_report(feed_id):
    """What a fetch of this site's new stories would score, as a dict, read only: the site, whether a fetch queues
    scoring at all (apps/rss_feeds/models.py Feed.add_update_stories links it to the embeddings of sites indexed for
    discovery with Premium Archive subscribers) and why not, and every subscriber with whether their profile is scored
    and why (apps/relevance/fetched.py fetch_candidates). None for no such site."""
    feed = Feed.objects.filter(pk=feed_id).first()
    if not feed:
        return None
    if not feed.discover_indexed:
        unqueued = "it isn't indexed for discovery"
    elif not (feed.archive_subscribers or 0) > 0:
        unqueued = "it counts no Premium Archive subscribers"
    else:
        unqueued = None
    candidates = fetched.fetch_candidates(feed.pk, everyone=True)
    users = {
        user.pk: user
        for user in User.objects.select_related("profile").filter(
            pk__in=[candidate.user_id for candidate in candidates]
        )
    }
    teams = dict(
        Team.objects.filter(
            pk__in={candidate.team_id for candidate in candidates if candidate.team_id}
        ).values_list("pk", "name")
    )
    subscribers = []
    for candidate in candidates:
        user = users[candidate.user_id]
        reason = FETCHED_REASONS[candidate.reason] % {
            "cap": fetched.FETCH_PROFILES_CAP,
            "plan": plan_name(user.profile),
            "team": teams.get(candidate.team_id, candidate.team_id),
        }
        if candidate.key and candidate.team_id:
            reason += ", under the team %s's profile, kept on its owner's account" % teams.get(
                candidate.team_id
            )
        elif candidate.key:
            reason += ", under their own profile"
        if candidate.last_used:
            reason += ", last used relevance %s" % _when(
                datetime.datetime.utcfromtimestamp(candidate.last_used)
            )
        subscribers.append((user.username, reason))
    return {
        "feed_title": feed.feed_title,
        "feed_id": feed.pk,
        "unqueued": unqueued,
        "scored": sum(1 for candidate in candidates if candidate.reason == fetched.SCORED),
        "with_relevance": sum(1 for candidate in candidates if users[candidate.user_id].profile.is_archive),
        "subscribers": subscribers,
    }


def press_report(user, story_hash, value, snapshot, after_story_hash, write=False):
    """What a press of value on story_hash, made by the account in its list open in relevance order (snapshot) with the
    reader on after_story_hash, moves (apps/relevance/moves.py press_moves): {"reason", "profile", "moves", "titles"},
    reason None or why nothing could be pressed, moves the PressMoves and titles {story hash: title} of the stories it
    names. Without write nothing is written: the press isn't saved, its rebuild isn't asked for, and the moves are
    worked out by the same script run read-only. With write the press is saved and made as the endpoint makes it.
    """
    if not has_relevance(user):
        return {"reason": "not_allowed", "profile": None, "moves": None, "titles": {}}
    key = relevance_profile_for(user, story_hash)
    if write:
        reason, key = record_press(user, story_hash, value)
        if reason:
            return {"reason": reason, "profile": key, "moves": None, "titles": {}}
    moves = press_moves(user, key, story_hash, value, snapshot, after_story_hash, dry=not write)
    if write:
        announce_press(user, key, story_hash, value)
    named = {story_hash} | set(moves.places) | {change[0] for change in moves.changes} | set(moves.similar)
    titles = {
        story.story_hash: story.story_title
        for story in MStory.objects(story_hash__in=sorted(named)).only("story_hash", "story_title")
    }
    return {"reason": None, "profile": key, "moves": moves, "titles": titles}


def sites_pages(user, scope):
    """Every page of what GET /relevance/sites answers the account for a scope, following each page's cursor, at most
    SITES_PAGES of them."""
    answers = [sites_answer(user, scope)]
    while answers[-1].get("next_cursor") and len(answers) < SITES_PAGES:
        answers.append(sites_answer(user, scope, cursor=answers[-1]["next_cursor"]))
    return answers


def _when(date):
    return date.strftime("%Y-%m-%d %H:%M UTC") if date else "never"


def _kinds(counts):
    return ", ".join("%s %s" % (count, kind) for kind, count in sorted(counts.items())) or "none"


class Command(BaseCommand):
    help = (
        "Print what relevance would rank and learn from for one account, and what it has learned. Reads only, "
        "unless --rebuild, --score or --press with --write is given."
    )

    def add_arguments(self, parser):
        parser.add_argument("username", nargs="?")
        parser.add_argument("--top", type=int, default=10, help="How many sites to list by unread stories.")
        parser.add_argument(
            "--rebuild",
            action="store_true",
            help="Rebuild each of the account's relevance profiles first. Writes the profiles.",
        )
        parser.add_argument(
            "--score",
            type=int,
            metavar="FEED_ID",
            help="Score this site's newest unread stories for the account and print each one's tier and reasons. "
            "Keeps the scores in the cache.",
        )
        parser.add_argument(
            "--order",
            metavar="FOLDER_OR_FEED_ID",
            help='Print the account\'s relevance order of this folder, site or "everything", page by page. Writes '
            "only the list's snapshot.",
        )
        parser.add_argument("--pages", type=int, default=3, help="How many pages --order prints.")
        parser.add_argument(
            "--limit", type=int, default=12, help="How many stories a page --order prints holds."
        )
        parser.add_argument(
            "--read-filter", default="unread", choices=("unread", "all"), help="The list --order ranks."
        )
        parser.add_argument(
            "--why",
            metavar="STORY_HASH",
            help="Print what Why answers the account for this story: its tier, score and reasons, scored now. "
            "Writes nothing.",
        )
        parser.add_argument(
            "--sites",
            action="store_true",
            help="Print what the learned dialog's header and Sites tab answer the account, for its own profile and "
            "its team's. Writes nothing.",
        )
        parser.add_argument(
            "--fetched",
            type=int,
            metavar="FEED_ID",
            help="Print which subscribers' profiles a fetch of this site's new stories scores, and why or why not. "
            "Needs no account and writes nothing.",
        )
        parser.add_argument(
            "--press",
            metavar="STORY_HASH",
            help="Print what a press on this story, made in the list --snapshot with the reader on --after, would "
            "move and by how much. Writes nothing unless --write is given.",
        )
        parser.add_argument(
            "--value", type=int, default=1, choices=(1, -1, 0), help="The press --press makes."
        )
        parser.add_argument(
            "--snapshot", help="The relevance_snapshot of the account's open list for --press."
        )
        parser.add_argument("--after", metavar="STORY_HASH", help="The story the reader is on, for --press.")
        parser.add_argument(
            "--dry-run",
            action="store_true",
            default=True,
            help="--press writes nothing, the default: it reads the list and the index and prints what would move.",
        )
        parser.add_argument(
            "--write",
            action="store_true",
            help="--press saves the press and moves the stories, as pressing it in the list does.",
        )
        parser.add_argument(
            "--evaluate",
            action="store_true",
            help="Print how the stories the account opened, read long, saved, shared, pressed and left unread in its "
            "last --days days fall across the five groups, under the current constants and each --alternative. "
            "Writes nothing.",
        )
        parser.add_argument(
            "--days", type=int, default=evaluation.EVALUATED_DAYS, help="How many days --evaluate measures."
        )
        parser.add_argument(
            "--alternative",
            action="append",
            default=[],
            metavar="SETTING",
            help='Constants --evaluate also measures, any of "cuts=0.5,0.15,-0.15,-0.5 weights=0.6,0.3,0.1 '
            'scale=2.5 nudge=0.45,0.75", the current ones for those left out. Give it once for each setting.',
        )
        parser.add_argument(
            "--unread-sample",
            type=int,
            default=evaluation.UNREAD_SAMPLE,
            help="The most unread stories --evaluate measures.",
        )
        parser.add_argument(
            "--titles", action="store_true", help="--evaluate names the stories it lists by title too."
        )
        parser.add_argument("--json", action="store_true", help="--evaluate prints JSON.")

    def handle(self, *args, **options):
        if options["fetched"] is not None:
            self.write_fetched(options["fetched"])
            if not options["username"]:
                return
        if not options["username"]:
            raise CommandError("Name an account, or a site with --fetched.")
        try:
            user = User.objects.get(username=options["username"])
        except User.DoesNotExist:
            raise CommandError("No account is named %s." % options["username"])
        if options["evaluate"]:
            self.write_evaluation(user, options)
            return
        if options["order"]:
            self.write_order(user, options)
            return
        if options["why"]:
            self.write_answer(why_answer(user, options["why"]))
            return
        if options["press"]:
            self.write_press(user, options)
            return
        if options["sites"]:
            for scope, _ in profile_keys(user):
                self.stdout.write("%s profile" % scope)
                self.write_answer(profile_answer(user, scope))
                for answer in sites_pages(user, scope):
                    self.write_answer(answer)
            return
        report = measure(user, top=options["top"])
        write = self.stdout.write
        write(
            "%s: %s, %s, team %s"
            % (
                report["username"],
                report["plan"],
                "relevance open to it" if report["relevance"] else "relevance not open to it",
                report["team"] or "none",
            )
        )
        if not report["profiles"]:
            write("  follows no sites")
        for scope, profile in report["profiles"].items():
            embedded = profile["unread_with_embeddings"]
            write("")
            write("%s profile, kept on %s" % (scope, profile["account"]))
            write(
                "  sites: %s, with Archive subscribers: %s, discover indexed: %s, both (new stories embedded): %s"
                % (
                    profile["sites"],
                    profile["sites_with_archive_subscribers"],
                    profile["sites_discover_indexed"],
                    profile["sites_with_embeddings"],
                )
            )
            write(
                "  stories a month: %s, on sites with embeddings: %s"
                % (profile["stories_per_month"], profile["stories_per_month_with_embeddings"])
            )
            write(
                "  unread in the window: %s on %s sites (median %s, most %s per site), with an embedding: %s"
                % (
                    profile["unread"],
                    profile["sites_with_unread"],
                    profile["unread_median_per_site"],
                    profile["unread_most_per_site"],
                    "search index unavailable" if embedded is None else embedded,
                )
            )
            for title, count in profile["unread_top_sites"]:
                write("    %5s  %s" % (count, title))
            write(
                "  from %s %s in %s days: %s saves, %s shares; read times of the last 8 days: %s of 3s or more,"
                " %s of 30s or more"
                % (
                    profile["people"],
                    "person" if profile["people"] == 1 else "people",
                    SIGNAL_DAYS,
                    profile["saves"],
                    profile["shares"],
                    profile["reads_3s"],
                    profile["reads_30s"],
                )
            )

        if not report["relevance"]:
            return
        for scope, held in learned(user, rebuild=options["rebuild"], top=options["top"]).items():
            write("")
            write("%s profile, what it has learned" % scope)
            if held["outcome"]:
                write("  rebuilt just now: %s" % held["outcome"])
            if not held["exists"]:
                write("  no profile yet")
                continue
            write(
                "  revision %s, %s since %s, last built %s, last used %s%s"
                % (
                    held["revision"],
                    held["state"] or "never built",
                    _when(held["state_date"]),
                    _when(held["built_date"]),
                    _when(held["used_date"]),
                    ", failed: %s" % held["failure"] if held["failure"] else "",
                )
            )
            write(
                "  examples: %s, %s with an embedding; positive: %s; negative: %s"
                % (held["examples"], held["with_vectors"], _kinds(held["positive"]), _kinds(held["negative"]))
            )
            write(
                "  centroids: %s positive (weights %s), %s negative (weights %s)"
                % (
                    len(held["positive_centroids"]),
                    ", ".join("%.2f" % weight for weight in held["positive_centroids"]) or "none",
                    len(held["negative_centroids"]),
                    ", ".join("%.2f" % weight for weight in held["negative_centroids"]) or "none",
                )
            )
            calibration = held["calibration"]
            if calibration.get("mean") is not None:
                write(
                    "  calibration: mean %.4f, spread %.4f over %s stories"
                    % (calibration["mean"], calibration["spread"], calibration["stories"])
                )
            elif "stories" in calibration:
                write("  calibration: too few stories with an embedding (%s)" % calibration["stories"])
            else:
                write("  calibration: no centroid to calibrate")
            write("  sites with an affinity: %s" % held["sites_with_affinity"])
            for label, sites in (("highest", held["highest"]), ("lowest", held["lowest"])):
                write("  %s affinity:" % label)
                for title, value in sites:
                    write("    %+.3f  %s" % (value, title))
                if not sites:
                    write("    none")

        if options["score"] is not None:
            self.write_scores(user, options["score"])

    def write_press(self, user, options):
        if not options["snapshot"] or not options["after"]:
            raise CommandError("--press needs the list's --snapshot and the story the reader is on, --after.")
        write = self.stdout.write
        report = press_report(
            user,
            options["press"],
            options["value"],
            options["snapshot"],
            options["after"],
            write=options["write"],
        )
        if report["reason"]:
            write("%s can't press %s: %s" % (user.username, options["press"], report["reason"]))
            return
        moves, titles = report["moves"], report["titles"]
        write(
            "%s %s %s (%s) in list %s, the reader on %s, under %s:%s: %s"
            % (
                user.username,
                {1: "presses More like this on", -1: "presses Less like this on", 0: "clears the press on"}[
                    options["value"]
                ],
                options["press"],
                titles.get(options["press"], "gone"),
                options["snapshot"],
                options["after"],
                report["profile"].account_id,
                report["profile"].scope,
                "written" if options["write"] else "dry run, nothing written",
            )
        )
        if moves.counts is None:
            write("  the list is gone, isn't the account's, or doesn't hold both stories: nothing moves")
            return
        write("  stories below the reader alike enough to nudge: %s" % len(moves.similar))
        for change_hash, _, before, after in moves.changes:
            places = moves.places.get(change_hash)
            write(
                "  %-40s similarity %s  kept %s -> %s  %s"
                % (
                    titles.get(change_hash, change_hash)[:40],
                    "%.3f" % moves.similar[change_hash] if change_hash in moves.similar else "  -  ",
                    before,
                    after,
                    (
                        "moves from %s (%d) to %s (%d)"
                        % (
                            TIER_NAMES[order.tier_of(places[0])],
                            places[0],
                            TIER_NAMES[order.tier_of(places[1])],
                            places[1],
                        )
                        if places
                        else "keeps its place"
                    ),
                )
            )
        write(
            "  %s moved; the list's counts after: %s, %s hidden by training"
            % (
                len(moves.moved),
                ", ".join("%s %s" % (TIER_NAMES[int(tier)], count) for tier, count in moves.counts.items()),
                moves.hidden,
            )
        )

    def write_evaluation(self, user, options):
        alternatives = []
        for text in options["alternative"]:
            setting, problem = evaluation.parse_setting(text)
            if problem:
                raise CommandError("--alternative %s: %s." % (text, problem))
            alternatives.append(setting)
        reason, report = evaluation.evaluate(
            user,
            days=options["days"],
            alternatives=alternatives,
            unread_sample=options["unread_sample"],
            titles=options["titles"],
        )
        write = self.stdout.write
        if reason:
            write("%s can't be measured: %s" % (user.username, reason))
            return
        if options["json"]:
            self.write_answer(report)
            return
        write(
            "%s: stories published from %s to %s, each placed with what its profile had learned by %s"
            % (report["username"], report["since"], report["until"], report["since"])
        )
        for profile in report["profiles"]:
            write(
                "  %s profile: sites %s, examples %s, centroids %s positive and %s negative, %s, sites with an "
                "affinity %s"
                % (
                    profile["scope"],
                    profile["sites"],
                    profile["examples"],
                    profile["positive_centroids"],
                    profile["negative_centroids"],
                    "calibrated" if profile["calibrated"] else "not calibrated",
                    profile["sites_with_affinity"],
                )
            )
        write(
            "  stories: %s; no longer stored: %s"
            % (
                ", ".join("%s %s" % (kind, count) for kind, count in report["stories"].items()),
                report["gone"],
            )
        )
        titles = report.get("titles", {})
        for setting in report["settings"]:
            write("")
            write(
                "%s: cuts %s, weights %s, scale %s, nudge %s"
                % (
                    setting["name"],
                    " ".join("%g" % cut for cut in setting["cuts"]),
                    " ".join("%g" % weight for weight in setting["weights"]),
                    "%g" % setting["scale"],
                    " ".join("%g" % threshold for threshold in setting["nudge"]),
                )
            )
            write("  %-10s %6s %6s %6s %6s %6s %7s" % ("", "+2", "+1", "0", "-1", "-2", "top two"))
            for kind, counts in setting["groups"].items():
                total = sum(counts.values())
                top = counts["2"] + counts["1"]
                write(
                    "  %-10s %6s %6s %6s %6s %6s %7s"
                    % (
                        kind,
                        counts["2"],
                        counts["1"],
                        counts["0"],
                        counts["-1"],
                        counts["-2"],
                        "%d%%" % round(100.0 * top / total) if total else "-",
                    )
                )
            score = setting["score"]
            write(
                "  score: lift %s (opened in the top two %s, unread %s), pressed Less in the top two %s, pressed "
                "More in the bottom two %s"
                % (
                    "-" if score["lift"] is None else "%.2f" % score["lift"],
                    "-" if score["opened_top"] is None else "%d%%" % round(100 * score["opened_top"]),
                    "-" if score["unread_top"] is None else "%d%%" % round(100 * score["unread_top"]),
                    score["less_in_top"],
                    score["more_in_bottom"],
                )
            )
            for label, listed in (
                ("pressed Less, in the top two", setting["less_in_top_stories"]),
                ("pressed More, in the bottom two", setting["more_in_bottom_stories"]),
            ):
                for story_hash in listed:
                    write("    %s: %s %s" % (label, story_hash, titles.get(story_hash, "")))

    def write_answer(self, answer):
        self.stdout.write(json.dumps(answer, indent=2, sort_keys=True, default=str))

    def write_scores(self, user, feed_id):
        write = self.stdout.write
        scored = score_site(user, feed_id)
        write("")
        if scored is None:
            write("%s doesn't read site %s" % (user.username, feed_id))
            return
        write(
            "%s (%s) scored for %s under the %s profile kept on %s, revision %s"
            % (
                scored["feed_title"],
                scored["feed_id"],
                user.username,
                scored["scope"],
                scored["account"],
                scored["revision"],
            )
        )
        write(
            "  unread: %s, scored: %s of the newest; from the cache: %s, stale: %s, waiting for an embedding: %s"
            % (scored["unread"], scored["scored"], scored["cached"], scored["stale"], scored["pending"])
        )
        write(
            "  "
            + ", ".join("%s %s" % (name, scored["tiers"].get(tier, 0)) for tier, name in TIER_NAMES.items())
        )
        for tier, reasons, title in scored["stories"]:
            write("    %+d  %-24s %s" % (tier, ",".join(reasons), title))

    def write_order(self, user, options):
        write = self.stdout.write
        report = relevance_order(
            user,
            options["order"],
            read_filter=options["read_filter"],
            limit=options["limit"],
            pages=options["pages"],
        )
        if report is None:
            write("%s reads no list named %s" % (user.username, options["order"]))
            return
        if not report["served"]:
            write(
                "%s (%s) has no relevance: the list is in Newest first"
                % (user.username, plan_name(user.profile))
            )
            return
        write(
            "%s: relevance order of %s, %s sites, %s, snapshot %s"
            % (user.username, options["order"], report["sites"], options["read_filter"], report["snapshot"])
        )
        write(
            "  "
            + ", ".join("%s %s" % (name, report["counts"][tier]) for tier, name in TIER_NAMES.items())
            + "; %s hidden by training; unranked %s; older left out: %s"
            % (report["hidden"], report["unranked"], "yes" if report["older"] else "no")
        )
        for number, stories in enumerate(report["pages"], start=1):
            write("  page %s" % number)
            for tier, rank, date, title, reasons in stories:
                write(
                    "    %+d  %s  %s  %-24s %s"
                    % (tier, rank, date.strftime("%Y-%m-%d %H:%M"), ",".join(reasons), title)
                )

    def write_fetched(self, feed_id):
        write = self.stdout.write
        report = fetch_report(feed_id)
        if report is None:
            write("No site has the id %s" % feed_id)
            return
        write(
            "%s (%s): %s subscribers, %s with Premium Archive or higher"
            % (
                report["feed_title"],
                report["feed_id"],
                len(report["subscribers"]),
                report["with_relevance"],
            )
        )
        if report["unqueued"]:
            write(
                "  a fetch of new stories scores nothing, since %s: the lists below score them when they open"
                % report["unqueued"]
            )
        else:
            write("  a fetch of new stories scores them for %s profiles" % report["scored"])
        for username, reason in report["subscribers"]:
            write("    %-20s %s" % (username, reason))
