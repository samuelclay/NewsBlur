"""Calendar months in UTC, the months team plans are billed by: every team is charged on the 1st at 00:00:00 UTC
(apps/team/stripe_billing.py). Every boundary is a Unix time worked out in UTC, never from the server's clock or an
account's own time zone, so a team bought at 23:00 UTC on the 31st is anchored to the 1st an hour later wherever its
owner lives."""

import datetime
import time

UTC = datetime.timezone.utc


def now_unix():
    """Now, as a Unix time. Every month boundary in team billing is measured from this clock."""
    return time.time()


def month_start(unix_time):
    """00:00:00 UTC on the 1st of the month that holds unix_time, as a Unix time."""
    moment = datetime.datetime.fromtimestamp(unix_time, UTC)
    return int(datetime.datetime(moment.year, moment.month, 1, tzinfo=UTC).timestamp())


def next_month_start(unix_time):
    """00:00:00 UTC on the first 1st after unix_time, as a Unix time."""
    moment = datetime.datetime.fromtimestamp(unix_time, UTC)
    year, month = (moment.year + 1, 1) if moment.month == 12 else (moment.year, moment.month + 1)
    return int(datetime.datetime(year, month, 1, tzinfo=UTC).timestamp())
