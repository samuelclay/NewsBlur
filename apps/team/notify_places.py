"""A team's notification rules kept whole while their place changes (apps/team/models.py TeamNotificationRule).

A folder's rule goes with the folder (on_delete=CASCADE), and a Reorganize with AI run moves a merged folder's rule
to the folder that takes its assignees (apps/team/reorganize.py _TeamApply._carry_rules). A site's own rule goes when
the site leaves the last team folder holding it (apps/team/sites.py remove_site_rules). A run keeps each rule it moves
or removes as a record (rule_records), with its chosen teammates and every teammate's choice on it, so its undo makes
the rule again as it was (remake_rule).

A team that has never had a rule (Team.notifications_version empty) reads nothing here (has_had_rules)."""

import datetime
from collections import defaultdict

from django.contrib.auth.models import User
from django.db.models import Case, DateTimeField, Value, When

from apps.team.models import (
    TeamChannel,
    TeamNotificationChoice,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamNotificationRulePerson,
)

# notify_places.py: what a rule's record keeps of its row, of each of its chosen teammates and of each teammate's
# choice on it.
RULE_FIELDS = (
    "id",
    "team_folder_id",
    "feed_id",
    "trigger",
    "audience",
    "phone",
    "browser",
    "email",
    "required",
    "required_by_id",
    "required_date",
    "frequency",
    "created_by_id",
    "updated_by_id",
    "created_date",
    "updated_date",
)
PERSON_FIELDS = ("user_id", "created_date")
CHOICE_FIELDS = ("user_id", "off", "phone_off", "browser_off", "email_off")
CHOICE_DATES = ("created_date", "updated_date")
# notify_places.py: the columns of a rule naming an account, empty in a rule made again once that account is gone.
RULE_PEOPLE_FIELDS = ("required_by_id", "created_by_id", "updated_by_id")


def has_had_rules(team):
    """Whether the team has ever had a rule, read from the team row in hand: no query."""
    return team.notifications_version is not None


def rule_records(rules):
    """The rules of `rules` (a TeamNotificationRule queryset), oldest first, each as a record a JSONField keeps: its
    columns, dates as ISO text, with "people", its chosen teammates, "choices", every teammate's choice on it, and
    "channels", the ids of the team channels it posts to. Four queries however many rules, one when there are none.
    A record kept before channels has no "channels", which reads as none."""
    rows = list(rules.order_by("pk").values(*RULE_FIELDS))
    if not rows:
        return []
    rule_ids = [row["id"] for row in rows]
    channels = defaultdict(list)
    for rule_id, channel_id in (
        TeamNotificationRuleChannel.objects.filter(rule_id__in=rule_ids)
        .order_by("channel_id")
        .values_list("rule_id", "channel_id")
    ):
        channels[rule_id].append(channel_id)
    people = defaultdict(list)
    for row in (
        TeamNotificationRulePerson.objects.filter(rule_id__in=rule_ids)
        .order_by("pk")
        .values("rule_id", *PERSON_FIELDS)
    ):
        people[row.pop("rule_id")].append(_jsonable(row))
    choices = defaultdict(list)
    for row in (
        TeamNotificationChoice.objects.filter(rule_id__in=rule_ids)
        .order_by("pk")
        .values("rule_id", *CHOICE_FIELDS, *CHOICE_DATES)
    ):
        choices[row.pop("rule_id")].append(_jsonable(row))
    return [
        dict(
            _jsonable(row), people=people[row["id"]], choices=choices[row["id"]], channels=channels[row["id"]]
        )
        for row in rows
    ]


def remake_rule(team_id, record, existing_user_ids):
    """The rule `record` keeps (rule_records) made again on its place with its id, its columns and dates, its chosen
    teammates, every teammate's choice on it and its links to the team's channels. A column naming an account not in
    existing_user_ids is left empty, and that account's people row and choice are left out, as is the link to a
    channel removed since. The caller calls rules_changed."""
    rule = TeamNotificationRule.objects.create(
        pk=record["id"],
        team_id=team_id,
        team_folder_id=record["team_folder_id"],
        feed_id=record["feed_id"],
        trigger=record["trigger"],
        audience=record["audience"],
        phone=record["phone"],
        browser=record["browser"],
        email=record["email"],
        required=record["required"],
        required_date=_moment(record["required_date"]),
        frequency=record["frequency"],
        created_date=_moment(record["created_date"]),
        **{
            field: record[field] if record[field] in existing_user_ids else None
            for field in RULE_PEOPLE_FIELDS
        },
    )
    # notify_places.py: updated_date is auto_now, which a create and a bulk_create both set to now.
    TeamNotificationRule.objects.filter(pk=rule.pk).update(updated_date=_moment(record["updated_date"]))
    TeamNotificationRulePerson.objects.bulk_create(
        [
            TeamNotificationRulePerson(
                rule_id=rule.pk, user_id=person["user_id"], created_date=_moment(person["created_date"])
            )
            for person in record["people"]
            if person["user_id"] in existing_user_ids
        ]
    )
    choices = [choice for choice in record["choices"] if choice["user_id"] in existing_user_ids]
    if choices:
        TeamNotificationChoice.objects.bulk_create(
            [
                TeamNotificationChoice(
                    rule_id=rule.pk,
                    created_date=_moment(choice["created_date"]),
                    **{field: choice[field] for field in CHOICE_FIELDS},
                )
                for choice in choices
            ]
        )
        TeamNotificationChoice.objects.filter(rule_id=rule.pk).update(
            updated_date=Case(
                *[
                    When(user_id=choice["user_id"], then=Value(_moment(choice["updated_date"])))
                    for choice in choices
                ],
                output_field=DateTimeField(),
            )
        )
    if record.get("channels"):
        standing = TeamChannel.objects.filter(team_id=team_id, pk__in=record["channels"]).values_list(
            "pk", flat=True
        )
        TeamNotificationRuleChannel.objects.bulk_create(
            [
                TeamNotificationRuleChannel(rule_id=rule.pk, channel_id=channel_id)
                for channel_id in sorted(standing)
            ]
        )
    return rule


def existing_user_ids(records):
    """The accounts still there of those the rules of `records` name, in a column, as a chosen teammate or by a
    choice, for remake_rule: one query."""
    user_ids = set()
    for record in records:
        user_ids.update(record[field] for field in RULE_PEOPLE_FIELDS)
        user_ids.update(person["user_id"] for person in record["people"])
        user_ids.update(choice["user_id"] for choice in record["choices"])
    user_ids.discard(None)
    return set(User.objects.filter(pk__in=user_ids).values_list("pk", flat=True)) if user_ids else set()


def same_but_place(record, other):
    """Whether two records of a rule (rule_records) differ in nothing but the folder it sits on: its columns, its
    chosen teammates and every choice on it. A save, a change of its teammates or a teammate's choice since makes them
    differ, and a merge's move of the rule does not, since the move changes no column but its folder."""

    def compared(kept):
        # notify_places.py: a record kept before channels has no "channels", the same as none.
        return dict(
            {key: value for key, value in kept.items() if key != "team_folder_id"},
            channels=kept.get("channels", []),
        )

    return compared(record) == compared(other)


def _jsonable(row):
    return {
        name: value.isoformat() if isinstance(value, (datetime.datetime, datetime.date)) else value
        for name, value in row.items()
    }


def _moment(value):
    return datetime.datetime.fromisoformat(value) if value else None
