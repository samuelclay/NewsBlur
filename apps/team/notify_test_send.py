"""Test notifications between teammates, POST and GET /team/notifications/test (apps/team/views.py): anyone holding a
seat on an active team sends a test to one teammate, several, or everyone on the team, and reads what came of it.

Each recipient's test is a person's test as step 10 sends it (apps/notifications/checkups.py send_test): every device
of theirs and their email, whatever rules exist, saying who sent it, the email outside the email limits and at most
once an hour a person. A test is kept as a TeamNotificationTest row whose recipient_ids are the people it went to, so
someone skipped at their limit is not counted as having received it, and each recipient's MNotificationTest carries the
row's id (team_test_id), so the results read every recipient's test in one Mongo query.

The limits are fixed, and are not among the owner's limits:
- one test every 5 minutes from each sender, on the clock a person's own test keeps too (checkups.take_test_start):
  test_too_soon;
- at most RECIPIENT_HOUR_LIMIT tests in the last hour received by any one person from the team: a test to several
  people skips anyone at it and says so for them, and a test to that person alone, or to several who all are at it, is
  refused: test_recipient_limit;
- at most TEAM_DAY_LIMIT tests in the last 24 hours for the team: test_limit.
They are counted from the team's rows of the last 24 hours under the team row's lock, the first lock every team change
takes, so two requests at once cannot both pass; the sender's 5 minutes are taken last, so a refused test uses up
nothing. A refusal carries retry_date, when it ends, in UTC and checkups.DATE_FORMAT.

Each test logs notification_test_sent in the team's Activity with who it went to."""

import datetime
from collections import defaultdict

from django.contrib.auth.models import User
from django.db import transaction
from django.utils.translation import gettext

from apps.notifications import checkups
from apps.team.models import Team, TeamActivity, TeamMember, TeamNotificationTest
from apps.team.notify_feedlist import person
from utils.view_functions import is_true

TEAM_DAY_LIMIT = 20
RECIPIENT_HOUR_LIMIT = 5
HOUR = datetime.timedelta(hours=1)
DAY = datetime.timedelta(days=1)
# notify_test_send.py: named apart from apps/team/reorganize.py's ACTION, since node/tests/team_dialog.test.js reads
# each action constant of the team's sources by its name.
TEST_SENT = "notification_test_sent"
# notify_test_send.py: how a test's deliveries are named in its results, as a rule's channels are.
CHANNELS = ("phone", "browser", "email")
# notify_test_send.py: the outcomes of a channel's deliveries from the best to the worst, for its one line in the
# results; any other "refused:<reason>" comes next and any "skipped:<reason>" last.
OUTCOME_ORDER = (checkups.ACCEPTED, checkups.SENDING, checkups.PENDING)


def parse_recipients(post):
    """(everyone, user_ids, None) of what a test request sent, everyone=1 or one or more user_ids but not both, or
    (None, None, "invalid_test")."""
    everyone = is_true(post.get("everyone"))
    values = [value for value in post.getlist("user_ids") + post.getlist("user_ids[]") if value != ""]
    if not all(str(value).isdigit() for value in values) or everyone == bool(values):
        return None, None, "invalid_test"
    return everyone, sorted({int(value) for value in values}), None


def send_team_test(member, everyone, user_ids):
    """Send a test from the seat `member` to everyone on its team or to the teammates user_ids, each of whom must hold a
    seat now. Returns (the answer, None) or (None, (reason, {field: value} the refusal carries))."""
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        seats = list(
            TeamMember.objects.filter(team_id=member.team_id, status=TeamMember.STATUS_ACTIVE)
            .select_related("user")
            .order_by("joined_date")
        )
        users = {seat.user_id: seat.user for seat in seats}
        sender = users.get(member.user_id)
        if not team or not sender:
            return None, ("not_found", {})
        if team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, ("notifications_paused", {})
        if not everyone and any(user_id not in users for user_id in user_ids):
            return None, ("not_found", {})
        recipients = [seat.user for seat in seats if everyone or seat.user_id in user_ids]

        now = datetime.datetime.now()
        recent = list(
            TeamNotificationTest.objects.filter(team_id=team.pk, created_date__gt=now - DAY)
            .order_by("created_date")
            .values_list("created_date", "recipient_ids")
        )
        if len(recent) >= TEAM_DAY_LIMIT:
            return None, ("test_limit", {"retry_date": _utc(recent[-TEAM_DAY_LIMIT][0] + DAY, now)})
        received = defaultdict(list)
        for created_date, recipient_ids in recent:
            if created_date > now - HOUR:
                for user_id in recipient_ids:
                    received[user_id].append(created_date)
        sent, skipped = [], []
        for recipient in recipients:
            dates = received[recipient.pk]
            if len(dates) >= RECIPIENT_HOUR_LIMIT:
                skipped.append(
                    {
                        "user_id": recipient.pk,
                        "username": recipient.username,
                        "reason": "test_recipient_limit",
                        "retry_date": _utc(dates[-RECIPIENT_HOUR_LIMIT] + HOUR, now),
                        "message": _recipient_limit_message([recipient]),
                    }
                )
            else:
                sent.append(recipient)
        if not sent:
            return None, (
                "test_recipient_limit",
                {
                    "retry_date": min(skip["retry_date"] for skip in skipped),
                    "message": _recipient_limit_message(recipients),
                },
            )
        if not checkups.take_test_start(sender):
            wait = datetime.timedelta(seconds=checkups.test_start_wait(sender))
            return None, ("test_too_soon", {"retry_date": _date(datetime.datetime.utcnow() + wait)})

        row = TeamNotificationTest.objects.create(
            team=team,
            sender=sender,
            everyone=everyone,
            recipient_ids=[recipient.pk for recipient in sent],
            created_date=now,
        )
        TeamActivity.log(
            team,
            sender,
            TEST_SENT,
            test_id=row.pk,
            everyone=everyone,
            user_ids=[recipient.pk for recipient in sent],
            usernames=[recipient.username for recipient in sent],
        )
        # notify_test_send.py: each recipient's test is made and queued once the row is committed, so a test that
        # rolls back sends nothing.
        transaction.on_commit(lambda: _send(sent, sender, team, row.pk))
    return {
        "test_id": row.pk,
        "everyone": everyone,
        "sent": [person(recipient.pk, recipient.username) for recipient in sent],
        "skipped": skipped,
    }, None


def team_test_results(member, test_id):
    """A team test as the seat `member` reads it, or None for a test of another team, one that does not exist, and
    one a member did not send, alike. For each recipient, each channel's one line (_channel_result); the owner and
    managers also get each device's delivery with its platform and name. One Mongo query for the whole test.
    """
    row = (
        TeamNotificationTest.objects.select_related("sender")
        .filter(pk=test_id, team_id=member.team_id)
        .first()
    )
    if not row or (row.sender_id != member.user_id and not member.is_manager):
        return None
    recipient_ids = list(row.recipient_ids)
    usernames = dict(User.objects.filter(pk__in=recipient_ids).values_list("pk", "username"))
    tests = checkups.team_test_tests(row.pk, recipient_ids)
    recipients = []
    for user_id in recipient_ids:
        test = tests.get(user_id) or {}
        deliveries = test.get("deliveries") or []
        recipient = {
            "user_id": user_id,
            "username": usernames.get(user_id),
            # notify_test_send.py: false until the recipient's deliveries are written, a moment after the test.
            "started": bool(test.get("delivery_started")),
            "channels": {
                channel: _channel_result(
                    [delivery for delivery in deliveries if _channel(delivery) == channel]
                )
                for channel in CHANNELS
            },
        }
        if member.is_manager:
            recipient["devices"] = [
                dict(
                    _delivery_result(delivery),
                    channel=_channel(delivery),
                    platform=delivery.get("platform"),
                    name=delivery.get("name"),
                )
                for delivery in deliveries
                if delivery.get("channel") == "push"
            ]
        recipients.append(recipient)
    return {
        "test_id": row.pk,
        "sender": person(row.sender_id, row.sender.username) if row.sender else None,
        "everyone": row.everyone,
        "created_date": _date(row.created_date),
        "recipients": recipients,
    }


def _send(recipients, sender, team, team_test_id):
    for recipient in recipients:
        checkups.send_test(recipient, sender, team, team_test_id=team_test_id)


def _recipient_limit_message(recipients):
    if len(recipients) == 1:
        return gettext("%(name)s has had 5 test notifications in the last hour.") % {
            "name": recipients[0].username
        }
    return gettext("Everyone you chose has had 5 test notifications in the last hour.")


def _channel(delivery):
    if delivery.get("channel") == "email":
        return "email"
    return "browser" if delivery.get("platform") == "web" else "phone"


def _channel_result(deliveries):
    """A channel's one line: its best delivery's, one a device acknowledged first, then by its outcome (OUTCOME_ORDER),
    or every field None when the recipient has nothing on the channel."""
    if not deliveries:
        return {"outcome": None, "sent_date": None, "acked_date": None, "shown": None}
    return _delivery_result(
        min(
            deliveries,
            key=lambda delivery: (delivery.get("acked_date") is None, _rank(delivery.get("outcome"))),
        )
    )


def _delivery_result(delivery):
    return {
        "outcome": delivery.get("outcome"),
        "sent_date": _date(delivery.get("sent_date")),
        "acked_date": _date(delivery.get("acked_date")),
        "shown": delivery.get("shown"),
    }


def _rank(outcome):
    if outcome in OUTCOME_ORDER:
        return OUTCOME_ORDER.index(outcome)
    return len(OUTCOME_ORDER) + (0 if (outcome or "").startswith("refused") else 1)


def _utc(local_date, now):
    """A date of this server's clock, as datetime.now() reads it, written in UTC as the answers write dates."""
    return _date(datetime.datetime.utcnow() + (local_date - now))


def _date(value):
    return value.strftime(checkups.DATE_FORMAT) if value else None
