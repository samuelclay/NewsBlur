"""Time to first read for each team folder, counted a day at a time into TeamFolderDay rows (apps/team/models.py), which
Coverage reads (apps/team/coverage.py).

For each story that came in on a team site in a shared or read receipts folder: the time from when it came in to its
first read by anyone on the team, and in a read receipts folder each reader's own first read too. A personal folder
counts how many stories came in and nothing of its reading, which stays each teammate's own.

- Came in is when NewsBlur first stored the story: the time in its Mongo id, which pymongo makes as the feed fetcher,
  a newsletter or a briefing first saves it (apps/rss_feeds/models.py add_update_stories), whatever date the site gave
  it. The candidates are found in each site's zF set, scored by that date, from a week before the counted days start
  (ARRIVAL_LOOKBACK_SECONDS); a story whose document is gone keeps its date there.
- Read is the team's record of each teammate's first read of each story (apps/team/reads.py write_team_reads, TR), kept
  30 days. A mark as read of a site or of chosen stories records no reader, so a story it cleared counts as not read.
- A day is a day of the owner's time zone, counted once the owner's clock has passed 3 AM two days after it, so every
  story of the day had a day to be read, and never counted again: a count writes only the rows that aren't there.

Nothing here runs on a reading or sending path: the hourly team-folder-days task (apps/team/tasks.py) queues
CountTeamFolderDays for each team due a count."""

import bisect
import datetime
import time

import pytz
import redis
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q

from apps.rss_feeds.models import MStory
from apps.team.folders import TEAM_SITE_MODES, TeamFolderTree
from apps.team.models import Team, TeamFolder, TeamFolderDay
from apps.team.reads import LATEST_READ_FIELD, receipts_key

# folder_days.py: the edges of a figure's "within" counts, in seconds. Each count is of first reads that came within
# its edge and after the edge before it; a read later than the last edge is in "read" alone.
WITHIN_EDGES = (
    5 * 60,
    15 * 60,
    30 * 60,
    60 * 60,
    2 * 60 * 60,
    4 * 60 * 60,
    8 * 60 * 60,
    12 * 60 * 60,
    24 * 60 * 60,
    48 * 60 * 60,
)
HOUR_SECONDS = 60 * 60
# folder_days.py: a day is counted once the owner's clock has passed this hour this many days after it.
COUNT_HOUR = 3
COUNT_AFTER_DAYS = 2
# folder_days.py: the most days one count catches up after an outage. The days before them are left uncounted.
CATCH_UP_DAYS = 7
# folder_days.py: how long a folder's day is kept, so a year can be compared with the one before.
KEEP_DAYS = 400
# folder_days.py: sites, stories and Mongo lookups per round trip.
BATCH_SIZE = 1000
# folder_days.py: how long before a counted day a story may be dated and still be found as one that came in that day.
ARRIVAL_LOOKBACK_SECONDS = CATCH_UP_DAYS * 24 * 60 * 60
# folder_days.py: a story dated in the future is dated when it was fetched, plus up to a minute
# (utils/story_functions.py extract_story_date), so one that came in by the end of a day is dated at most this long
# after it.
FUTURE_DATE_SECONDS = 60
# folder_days.py: Coverage's time to first read is over the team's last seven counted days, its callout is for a
# folder whose median is past four hours, and a folder's trend is its last twelve weeks of seven counted days.
COVERAGE_DAYS = 7
SLOW_FIRST_READ_SECONDS = 4 * 60 * 60
TREND_WEEKS = 12


def now_unix():
    return time.time()


def owner_zone(timezone):
    """The owner's time zone as pytz has it, UTC for one it doesn't know."""
    try:
        return pytz.timezone(str(timezone or "UTC"))
    except pytz.UnknownTimeZoneError:
        return pytz.utc


def last_countable_day(zone, now):
    """The last day of this time zone that can be counted at now, a Unix time: the day whose 3 AM two days on has
    passed."""
    local_now = datetime.datetime.fromtimestamp(now, zone)
    return (local_now - datetime.timedelta(hours=COUNT_HOUR)).date() - datetime.timedelta(
        days=COUNT_AFTER_DAYS
    )


def days_to_count(through, created_date, zone, now):
    """The days a team is due to have counted at now, oldest first: those after through, the last day it counted, at
    most CATCH_UP_DAYS of them. A team never counted starts at the day it was made."""
    last = last_countable_day(zone, now)
    first = last - datetime.timedelta(days=CATCH_UP_DAYS - 1)
    if through is not None:
        first = max(first, through + datetime.timedelta(days=1))
    elif created_date is not None:
        made = datetime.datetime.fromtimestamp(time.mktime(created_date.timetuple()), zone).date()
        first = max(first, made)
    return [first + datetime.timedelta(days=offset) for offset in range((last - first).days + 1)]


def day_bounds(day, zone):
    """(start, end) of a day of this time zone, as Unix times."""
    start = zone.localize(datetime.datetime.combine(day, datetime.time()))
    end = zone.localize(datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time()))
    return int(start.timestamp()), int(end.timestamp())


def teams_due_a_count(now=None):
    """The ids of the active teams with days due a count (days_to_count), from one query of every active team."""
    now = now_unix() if now is None else now
    return [
        team_id
        for team_id, through, created_date, timezone in Team.objects.filter(
            status=Team.STATUS_ACTIVE, owner__isnull=False
        ).values_list("pk", "folder_days_through", "created_date", "owner__profile__timezone")
        if days_to_count(through, created_date, owner_zone(timezone), now)
    ]


def count_team_folder_days(team_id, now=None):
    """Count the days the team is due (days_to_count) into a TeamFolderDay row for each folder that had a story come in
    on each, then move the team's folder_days_through to the last of them and delete its rows older than KEEP_DAYS. A
    row already there is left as it is, so a count run twice, or two at once, write each row once. Fixed queries
    however many folders, sites and days; ZRANGEBYSCORE for each site and HGETALL for each story of a site whose reads
    the team records, both BATCH_SIZE to a round trip; one Mongo query for each BATCH_SIZE stories found. The days
    counted."""
    now = now_unix() if now is None else now
    team = (
        Team.objects.filter(pk=team_id, status=Team.STATUS_ACTIVE, owner__isnull=False)
        .annotate(owner_timezone=F("owner__profile__timezone"))
        .first()
    )
    if not team:
        return []
    zone = owner_zone(team.owner_timezone)
    days = days_to_count(team.folder_days_through, team.created_date, zone, now)
    if not days:
        return []

    tree = TeamFolderTree(team)
    feeds_of = tree.feeds_of()
    # folder_days.py: the team records reads of a site in a shared or read receipts folder (apps/team/accounts.py
    # records_reads), so those are the sites a folder's reading is counted from.
    modes = tree.team_site_modes()
    measured = {feed_id for feed_id, mode in modes.items() if mode in TEAM_SITE_MODES}
    bounds = [day_bounds(day, zone) for day in days]
    arrivals = _arrivals(sorted(modes), bounds[0][0], bounds[-1][1])
    first_reads = _first_reads(
        team.pk, sorted(story_hash for story_hash, (feed_id, _) in arrivals.items() if feed_id in measured)
    )

    # folder_days.py: each folder's sites and those of every folder inside it, each site once.
    walk = tree.walk()
    tree_sites = {}
    for folder_id in reversed(walk):
        sites = set(feeds_of[folder_id])
        for child_id in tree.children[folder_id]:
            sites |= tree_sites[child_id]
        tree_sites[folder_id] = sites

    # folder_days.py: per-day handoff note counts (only when the team has ever used schedules) and escalation counts
    # (only when the team has ever had notification rules).
    handoffs_by_day = _handoff_counts(team, days, bounds, zone)
    esc_by_day = _escalation_counts(team, days)

    rows = []
    for day, (start, end) in zip(days, bounds):
        site_figures = _site_figures(
            [
                (story_hash, feed_id, came_in)
                for story_hash, (feed_id, came_in) in arrivals.items()
                if start <= came_in < end
            ],
            measured,
            first_reads,
        )
        day_handoffs = handoffs_by_day.get(day, {})
        day_escalations = esc_by_day.get(day, {})
        for folder_id in walk:
            mode = tree.folders[folder_id]["read_mode"]
            reading = mode in TEAM_SITE_MODES
            per_reader = mode == TeamFolder.MODE_RECEIPTS
            whole = _figure(site_figures, tree_sites[folder_id], measured, reading, per_reader)
            own = _figure(site_figures, feeds_of[folder_id], measured, reading, per_reader)
            if reading:
                subtree_ids = tree.subtree(folder_id)
                own["handoffs"] = day_handoffs.get(folder_id, 0)
                whole["handoffs"] = sum(day_handoffs.get(fid, 0) for fid in subtree_ids)
                own["escalations"] = day_escalations.get(folder_id, 0)
                whole["escalations"] = sum(day_escalations.get(fid, 0) for fid in subtree_ids)
            if not whole["in"] and not whole["escalations"] and not whole["handoffs"]:
                continue
            rows.append(
                TeamFolderDay(team_id=team.pk, team_folder_id=folder_id, day=day, own=own, tree=whole)
            )

    # folder_days.py: under the team row lock, which every change to the team's folders takes, so a folder deleted
    # since its tree was read takes no row with it and none is written for it.
    with transaction.atomic():
        list(Team.objects.select_for_update().filter(pk=team.pk).values_list("pk", flat=True))
        folder_ids = set(TeamFolder.objects.filter(team_id=team.pk).values_list("pk", flat=True))
        TeamFolderDay.objects.bulk_create(
            [row for row in rows if row.team_folder_id in folder_ids], ignore_conflicts=True
        )
        Team.objects.filter(pk=team.pk).filter(
            Q(folder_days_through__isnull=True) | Q(folder_days_through__lt=days[-1])
        ).update(folder_days_through=days[-1])
    today = datetime.datetime.fromtimestamp(now, zone).date()
    TeamFolderDay.objects.filter(team_id=team.pk, day__lt=today - datetime.timedelta(days=KEEP_DAYS)).delete()
    if team.schedules_since is not None:
        from apps.team.handoffs import prune_old_handoffs

        prune_old_handoffs(team.pk, now_dt=datetime.datetime.utcfromtimestamp(now))
    return days


def _handoff_counts(team, days, bounds, zone):
    """{day: {folder_id: count}} of TeamHandoffNote created during these days. Zero queries when schedules_since is None."""
    if team.schedules_since is None or not days:
        return {}
    from apps.team.models import TeamHandoffNote

    start_dt = datetime.datetime.utcfromtimestamp(bounds[0][0])
    end_dt = datetime.datetime.utcfromtimestamp(bounds[-1][1])
    counts = {}
    for folder_id, created_date in TeamHandoffNote.objects.filter(
        team_id=team.pk, created_date__gte=start_dt, created_date__lt=end_dt
    ).values_list("team_folder_id", "created_date"):
        ts = int(datetime.datetime.replace(created_date, tzinfo=pytz.utc).timestamp())
        day = datetime.datetime.fromtimestamp(ts, zone).date()
        bucket = counts.setdefault(day, {})
        bucket[folder_id] = bucket.get(folder_id, 0) + 1
    return counts


def _escalation_counts(team, days):
    """{day: {folder_id: count}} from Redis team:esc_count:<team>:<day>. Zero Redis calls when no notification rules."""
    if team.notifications_version is None or not days:
        return {}
    from apps.team.escalation import read_day_counts

    return {day: read_day_counts(team.pk, day) for day in days}


def _batches(values):
    for start in range(0, len(values), BATCH_SIZE):
        yield values[start : start + BATCH_SIZE]


def _arrivals(feed_ids, start, end):
    """{story hash: (feed id, Unix time it came in)} of the stories of these sites that came in from start to before
    end, Unix times: those their zF sets date from ARRIVAL_LOOKBACK_SECONDS before start, each timed by its Mongo id.
    """
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    dated = {}
    for batch in _batches(feed_ids):
        pipeline = r.pipeline(transaction=False)
        for feed_id in batch:
            pipeline.zrangebyscore(
                "zF:%s" % feed_id,
                start - ARRIVAL_LOOKBACK_SECONDS,
                end + FUTURE_DATE_SECONDS,
                withscores=True,
            )
        for feed_id, stories in zip(batch, pipeline.execute()):
            for story_hash, score in stories:
                dated[story_hash] = (feed_id, int(score))

    stored = {}
    for batch in _batches(sorted(dated)):
        for story in MStory.objects(story_hash__in=batch).order_by().only("story_hash").as_pymongo():
            stored[story["story_hash"]] = int(story["_id"].generation_time.timestamp())

    arrivals = {}
    for story_hash, (feed_id, story_date) in dated.items():
        came_in = stored.get(story_hash, story_date)
        if start <= came_in < end:
            arrivals[story_hash] = (feed_id, came_in)
    return arrivals


def _first_reads(team_id, story_hashes):
    """{story hash: {user id: Unix time of their first read}} of these stories that someone on the team read."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    first_reads = {}
    for batch in _batches(story_hashes):
        pipeline = r.pipeline(transaction=False)
        for story_hash in batch:
            pipeline.hgetall(receipts_key(team_id, story_hash))
        for story_hash, receipts in zip(batch, pipeline.execute()):
            readers = {
                int(user_id): int(when) for user_id, when in receipts.items() if user_id != LATEST_READ_FIELD
            }
            if readers:
                first_reads[story_hash] = readers
    return first_reads


def empty_figure(per_reader=False):
    """A figure with nothing counted: how many stories came in, how many were read, how many first reads came within
    each of WITHIN_EDGES, the seconds they waited in all, who read each first, who read each, and the escalations and
    handoff notes of the day. With per_reader, each reader's own within counts and seconds too. User ids are strings,
    as JSON keeps them."""
    figure = {
        "in": 0,
        "read": 0,
        "within": [0] * len(WITHIN_EDGES),
        "seconds": 0,
        "first": {},
        "reads": {},
        "escalations": 0,
        "handoffs": 0,
    }
    if per_reader:
        figure.update(reader_within={}, reader_seconds={})
    return figure


def add_figure(total, figure, reading=True, per_reader=False):
    """Add a figure's counts into total: how many came in, and with reading the rest of them, each reader's own counts
    too with per_reader. A key a figure lacks adds nothing."""
    if not figure:
        return total
    total["in"] += figure.get("in", 0)
    if not reading:
        return total
    for key in ("read", "seconds", "escalations", "handoffs"):
        total[key] += figure.get(key, 0)
    total["within"] = _added(total["within"], figure.get("within"))
    for key in ("first", "reads"):
        for user_id, count in (figure.get(key) or {}).items():
            total[key][user_id] = total[key].get(user_id, 0) + count
    if per_reader:
        for user_id, within in (figure.get("reader_within") or {}).items():
            total["reader_within"][user_id] = _added(total["reader_within"].get(user_id), within)
        for user_id, seconds in (figure.get("reader_seconds") or {}).items():
            total["reader_seconds"][user_id] = total["reader_seconds"].get(user_id, 0) + seconds
    return total


def _added(within, other):
    within = within or [0] * len(WITHIN_EDGES)
    return [count + other_count for count, other_count in zip(within, other or [0] * len(WITHIN_EDGES))]


def _count_within(within, seconds):
    edge = bisect.bisect_left(WITHIN_EDGES, seconds)
    if edge < len(WITHIN_EDGES):
        within[edge] += 1


def _site_figures(stories, measured, first_reads):
    """{feed id: figure} of one day's stories, each (story hash, feed id, Unix time it came in): how many came in, and
    for a site in measured, whose reads the team records, who read each and how long after it came in. A read before
    it came in waited no time."""
    figures = {}
    for story_hash, feed_id, came_in in stories:
        figure = figures.setdefault(feed_id, empty_figure(per_reader=True))
        figure["in"] += 1
        readers = first_reads.get(story_hash) if feed_id in measured else None
        if not readers:
            continue
        first_reader, first_when = min(readers.items(), key=lambda reader: (reader[1], reader[0]))
        wait = max(0, first_when - came_in)
        figure["read"] += 1
        figure["seconds"] += wait
        _count_within(figure["within"], wait)
        figure["first"][str(first_reader)] = figure["first"].get(str(first_reader), 0) + 1
        for user_id, when in readers.items():
            user_id = str(user_id)
            own_wait = max(0, when - came_in)
            figure["reads"][user_id] = figure["reads"].get(user_id, 0) + 1
            _count_within(figure["reader_within"].setdefault(user_id, [0] * len(WITHIN_EDGES)), own_wait)
            figure["reader_seconds"][user_id] = figure["reader_seconds"].get(user_id, 0) + own_wait
    return figures


def _figure(site_figures, sites, measured, reading, per_reader):
    """One folder's figure of a day over these sites: with reading, a shared or read receipts folder's, every count of
    its sites whose reads the team records; without, a personal folder's, how many came in to all its sites.
    """
    figure = empty_figure(per_reader)
    for feed_id in sites:
        if reading and feed_id not in measured:
            continue
        add_figure(figure, site_figures.get(feed_id), reading=reading, per_reader=per_reader)
    return figure


def median_seconds(within, read):
    """The median wait of read first reads, from their within counts: placed in its edges' span by how far into it
    the middle read falls, or the last edge when it waited longer. None when nothing was read."""
    if not read:
        return None
    middle = read / 2
    counted, low = 0, 0
    for edge, count in zip(WITHIN_EDGES, within or ()):
        if count and counted + count >= middle:
            return int(low + (edge - low) * (middle - counted) / count)
        counted += count
        low = edge
    return WITHIN_EDGES[-1]


def first_read_summary(figure):
    """A figure's time to first read as Coverage gives it: the median and mean wait in seconds, how many stories came
    in and were read, and how many were first read within an hour."""
    read = figure["read"]
    return {
        "median_seconds": median_seconds(figure["within"], read),
        "mean_seconds": figure["seconds"] // read if read else None,
        "in": figure["in"],
        "read": read,
        "within_hour": sum(
            count for edge, count in zip(WITHIN_EDGES, figure["within"]) if edge <= HOUR_SECONDS
        ),
    }


def reader_summary(figure, user_id):
    """One reader's own time to first read in a read receipts folder's figure: the median and mean wait in seconds of
    their first read of each story, and how many they read."""
    user_id = str(user_id)
    read = figure["reads"].get(user_id, 0)
    return {
        "median_seconds": median_seconds(figure.get("reader_within", {}).get(user_id), read),
        "mean_seconds": figure.get("reader_seconds", {}).get(user_id, 0) // read if read else None,
        "read": read,
    }


def recent_figures(team, folder_ids):
    """{folder id: (own, tree)}, each figure summed over the team's last COVERAGE_DAYS counted days, for these folders,
    a folder with no row then holding empty figures. One query, and None with none for a team never counted.
    """
    through = team.folder_days_through
    if through is None or not folder_ids:
        return None
    figures = {folder_id: (empty_figure(True), empty_figure(True)) for folder_id in folder_ids}
    for folder_id, own, whole in TeamFolderDay.objects.filter(
        team_id=team.pk,
        team_folder_id__in=sorted(folder_ids),
        day__gt=through - datetime.timedelta(days=COVERAGE_DAYS),
        day__lte=through,
    ).values_list("team_folder_id", "own", "tree"):
        add_figure(figures[folder_id][0], own, per_reader=True)
        add_figure(figures[folder_id][1], whole, per_reader=True)
    return figures


def trend_weeks(team, folder_id, whole, reading):
    """The folder's last TREND_WEEKS weeks, oldest first, each the seven counted days ending a week apart at the team's
    last counted day: {"start", "end", and its first_read_summary}, of the folder and every folder inside it when
    whole, else of its own sites, and with no reading but how many came in when not reading. One query, and none and no
    weeks for a team never counted."""
    through = team.folder_days_through
    if through is None:
        return []
    first_day = through - datetime.timedelta(days=TREND_WEEKS * 7 - 1)
    figures = dict(
        TeamFolderDay.objects.filter(
            team_folder_id=folder_id, day__gte=first_day, day__lte=through
        ).values_list("day", "tree" if whole else "own")
    )
    weeks = []
    for week in range(TREND_WEEKS):
        start = first_day + datetime.timedelta(days=week * 7)
        total = empty_figure()
        for offset in range(7):
            add_figure(total, figures.get(start + datetime.timedelta(days=offset)), reading=reading)
        summary = first_read_summary(total)
        if not reading:
            summary.update(read=None, within_hour=None)
        weeks.append(
            dict(summary, start=start.isoformat(), end=(start + datetime.timedelta(days=6)).isoformat())
        )
    return weeks
