"""How many people a team's credits for natural language classifiers are sized for (apps/analyzer/ai_credits.py
team_credits). Everyone on an active team spends its owner's monthly credits, and they come to 10,000 for each person
active on the team, never fewer than 100,000.

The owner's credit month is their own calendar month, in their time zone, while the team's billing counts a teammate
as active in a calendar month in UTC (apps/team/models.py TeamMonthlyReader, apps/team/months.py). So the people are
counted by UTC month: the owner, and every other teammate with a reader row in that month, in any span of it. A credit
month is sized for the busiest of the UTC months that overlap it so far and the UTC month just before the first of
them (counted_months). A teammate who first reads in a month that counts makes the credits grow at once, and since a
UTC month that counts keeps counting until the credit month ends, the credits never drop inside it, wherever the owner
lives. Comps count the same way.

Each UTC month's readers are kept in the cache for READERS_SECONDS beside the version of that month's readers they
were counted at, and served only while it is the version now. A teammate's first read of a span replaces the month's
version once it has committed (forget_readers, apps/team/accounts.py TeamAccounts.note_reading), so readers counted
before that read, even ones a slower request writes to the cache after it, are never served, and a read never waits
for them to run out."""

import secrets

import pytz
from django.core.cache import cache

from apps.team import months
from apps.team.models import TeamMonthlyReader

# credits.py: how long the teammates who read in one UTC month are kept in the cache, so the owner's credits, asked
# before every classifier request, cost one cache read.
READERS_SECONDS = 5 * 60
# credits.py: how long a month's version of its readers is kept: longer than the readers counted at it, so they are
# served for their whole READERS_SECONDS. One that ran out only has them counted again.
READERS_VERSION_SECONDS = 24 * 60 * 60


def readers_key(team_id, month_start):
    """The cache key of the user ids of everyone with a reader row of the team in the UTC month that starts at
    month_start, a Unix time, kept with the version of the month's readers they were counted at."""
    return "team_credit_month_readers:%s:%s" % (team_id, month_start)


def readers_version_key(team_id, month_start):
    """The cache key of the version of the team's readers in the UTC month that starts at month_start, which
    forget_readers replaces."""
    return "team_credit_month_readers_version:%s:%s" % (team_id, month_start)


def forget_readers(team_id, span_start):
    """Retire the cached readers of the UTC month that holds span_start, a stored time (apps/team/months.py
    as_datetime), once a teammate's first read in a span of it has committed: one cache write, of a new version of
    the month's readers, so readers counted before that read are never served again (_readers)."""
    month = months.month_start(months.as_unix(span_start))
    cache.set(readers_version_key(team_id, month), secrets.token_hex(8), READERS_VERSION_SECONDS)


def counted_months(local_now, timezone):
    """The UTC months, as the Unix times they start, that a credit month is sized for at local_now, the owner's own
    clock (apps/analyzer/ai_credits.py _now_local) in their time zone: from the UTC month before the one the credit
    month began in, through the UTC month that holds now. Two months for an owner on UTC time, and three once the UTC
    month turns inside the credit month, for an owner east or west of it."""
    zone = pytz.timezone(str(timezone))
    wall_now = local_now.replace(tzinfo=None)
    now = local_now.timestamp() if local_now.tzinfo else zone.localize(wall_now).timestamp()
    credit_month_began = zone.localize(wall_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0))
    first = months.month_start(credit_month_began.timestamp())
    counted = [months.month_start(first - 1)]
    month = first
    while month <= now:
        counted.append(month)
        month = months.next_month_start(month)
    return counted


def active_people(team, local_now, timezone):
    """The most people active on the team in any one of the UTC months a credit month is sized for (counted_months):
    its owner, and every other teammate with a reader row in that month, whoever paid for its span. One cache read,
    kept on the team for the rest of a request, and one query for the months the cache didn't have."""
    counted = tuple(counted_months(local_now, timezone))
    kept = team.__dict__.setdefault("_credit_people", {})
    if counted not in kept:
        readers = _readers(team.pk, counted)
        kept[counted] = 1 + max(len(set(user_ids) - {team.owner_id}) for user_ids in readers.values())
    return kept[counted]


def _readers(team_id, counted):
    """The user ids with a reader row of the team in each of the counted months: from the cache where it has them at
    the month's version now, read with the versions in one cache read, and otherwise from the database, kept at the
    version read before the query. A first read that commits while they are counted replaces that version
    (forget_readers), so what was counted without it is never served."""
    keys = {month: readers_key(team_id, month) for month in counted}
    version_keys = {month: readers_version_key(team_id, month) for month in counted}
    cached = cache.get_many(list(keys.values()) + list(version_keys.values()))
    versions = {month: cached.get(version_keys[month]) for month in counted}
    readers = {}
    for month in counted:
        kept = cached.get(keys[month])
        if kept is not None and kept["version"] == versions[month]:
            readers[month] = kept["user_ids"]
    missing = [month for month in counted if month not in readers]
    if not missing:
        return readers
    found = {month: set() for month in missing}
    rows = TeamMonthlyReader.objects.filter(
        team_id=team_id,
        span_start__gte=months.as_datetime(min(missing)),
        span_start__lt=months.as_datetime(months.next_month_start(max(missing))),
    ).values_list("user_id", "span_start")
    for user_id, span_start in rows:
        month = months.month_start(months.as_unix(span_start))
        if month in found:
            found[month].add(user_id)
    cache.set_many(
        {
            keys[month]: {"version": versions[month], "user_ids": sorted(user_ids)}
            for month, user_ids in found.items()
        },
        READERS_SECONDS,
    )
    readers.update(found)
    return readers
