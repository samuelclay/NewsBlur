"""Print, for one account, what relevance would rank and learn from: per profile, its own sites (personal) and the
team's sites it sees (team), how many sites there are, how many have Premium Archive subscribers and are indexed for
discovery (so their new stories get the embedding similarity is measured on), how many stories they publish a month,
how many unread stories each site has in the unread window and how many of those have an embedding, and how many
saves, shares and read times there are to learn from.

It only reads. Unread stories are the site's stories since its read date that its read set doesn't hold, read
without the unread cache's own bookkeeping, so stories marked unread by hand before the window aren't counted. Read
times are kept for 8 days (apps/statistics/rtrending.py), so those cover the last 8 days of the account's last 1,000
reads. On the team profile, saves, shares and read times are every active teammate's on the team's sites.

    python manage.py relevance_measure <username>"""

import datetime
import statistics
from collections import defaultdict

import elasticsearch
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from apps.reader.models import UnreadWindow
from apps.relevance.models import SCOPE_PERSONAL, SCOPE_TEAM, SIGNAL_DAYS
from apps.rss_feeds.models import MStarredStory
from apps.search.models import DiscoverStory
from apps.social.models import MSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import site_accounts
from apps.team.models import TeamMember
from utils.feed_functions import chunks

# relevance_measure.py: how many reads of the account's recent reads list (lRS) are looked up for read times.
RECENT_READS = 1000
# relevance_measure.py: how many story hashes one Elasticsearch request asks about.
EMBEDDING_BATCH = 500
# relevance_measure.py: how many read time lookups go to Redis in one round trip, outside a transaction, so the
# command never holds Redis for long.
READ_TIME_BATCH = 200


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
    read set the person reads it with doesn't hold. Read only: the feed's story index and the read set."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline()
    for subscription in subscriptions:
        window_user = accounts.user if subscription.user_id == accounts.user_id else subscription.user
        pipeline.zrangebyscore(
            "zF:%s" % subscription.feed_id, UnreadWindow.of(window_user).read_date(subscription), "+inf"
        )
    candidates = dict(zip([subscription.feed_id for subscription in subscriptions], pipeline.execute()))

    pipeline = r.pipeline()
    asked = []
    for feed_id, story_hashes in candidates.items():
        if story_hashes:
            pipeline.smismember("RS:%s:%s" % (accounts.read_user_id(feed_id), feed_id), story_hashes)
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


class Command(BaseCommand):
    help = "Print what relevance would rank and learn from for one account. Reads only."

    def add_arguments(self, parser):
        parser.add_argument("username")
        parser.add_argument("--top", type=int, default=10, help="How many sites to list by unread stories.")

    def handle(self, *args, **options):
        try:
            user = User.objects.get(username=options["username"])
        except User.DoesNotExist:
            raise CommandError("No account is named %s." % options["username"])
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
