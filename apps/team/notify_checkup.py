"""The team's notification checkup, GET /team/notifications/checkup (apps/team/views.py): for each teammate holding a
seat, how notifications reach them (apps/notifications/checkups.py notification_health_many), and for each rule the
asker sees, whether it reaches them and how.

- The columns are the rules the asker sees, exactly those the Notifications tab lists for them (apps/team/notify_edits.py
  rules_seen_by): the owner every rule, everyone else the rules on the folders they get and the sites in them.
- The rows are the teammates holding a seat, in the order they joined, each with the state and reason of their phone
  (the better of their iOS and Android channels), browser and email; with `own`, the asker's row alone, for their own
  notifications dialog, read at what one person costs.
- A cell is one of:
  - not_seeing: they don't get the rule's folder or site;
  - not_included: they get it but aren't in the rule's audience;
  - not_covered: they get it and are in its audience, but the rule reaches them on no site: it is Off, each of its
    sites has a rule of its own or of a folder nearer it, or it covers no site;
  - turned_off: they turned the optional rule off, the grey "Turned off by them";
  - reached: the rule sends them something, with the state of each channel it sends them after their choices, the
    least severe of those as the cell's state, and the channels they dropped, which are reported as dropped and are
    never a problem. What it sends is entry_state's reading of the rule map (apps/team/notify_feedlist.py), the same
    the team's sender sends from (apps/team/notify_send.py). A required rule's entry carries no choices, so its
    channels are judged as the rule names them and one that won't arrive is a problem with its reason.
- Devices (each with its platform, name, state and reason, when it last reported and when something last reached it)
  go to the owner and managers on every row, and to a member on their own row only. Never a device's id, token, keys,
  app version or permission.

Cost, the same for a team of four or forty: the seats with their profiles (one query, or with `own` the asker's own
account and profile), the rules (one), the team's folders and people (two), its sites when a rule sits on a site (one),
the rules' chosen people (one), the rule map (one Redis read while cached), every device of the rows' people (one
Mongo query) and their email counts (one Redis read)."""

from collections import defaultdict

from django.contrib.auth.models import User

from apps.notifications.checkups import SEVERITY, best_channel, notification_health_many
from apps.team.folders import TeamFolderTree, sees
from apps.team.models import (
    TeamMember,
    TeamNotificationRule,
    TeamNotificationRulePerson,
)
from apps.team.notify_edits import RULE_CHANNELS, rules_seen_by, team_rules
from apps.team.notify_feedlist import entry_state
from apps.team.notify_rules import team_rule_map

NOT_SEEING = "not_seeing"
NOT_INCLUDED = "not_included"
NOT_COVERED = "not_covered"
TURNED_OFF = "turned_off"
TIME_OFF = "time_off"
NOT_SCHEDULED = "not_scheduled"
REACHED = "reached"


def team_checkup(team, seat, own=False):
    """The checkup as `seat` reads it: {"rules": [each rule they see], "people": [each row]}. Never call it inside a
    transaction that changes a rule or a choice: it reads the cached rule map (team_rule_map)."""
    if own:
        people = [User.objects.select_related("profile").get(pk=seat.user_id)]
        roles = {seat.user_id: seat.role}
    else:
        seats = list(
            TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
            .select_related("user__profile")
            .order_by("joined_date")
        )
        people = [member.user for member in seats]
        roles = {member.user_id: member.role for member in seats}
    seat_ids = set(roles)

    rules = team_rules(team)
    seen = []
    tree = None
    if rules:
        tree = TeamFolderTree(team)
        seen = rules_seen_by(tree, seat_ids, seat.user_id, rules)
    chosen = defaultdict(set)
    reach = defaultdict(dict)
    if seen:
        chosen_rule_ids = [
            rule["id"] for rule, _, _ in seen if rule["audience"] == TeamNotificationRule.AUDIENCE_CHOSEN
        ]
        if chosen_rule_ids:
            for rule_id, user_id in TeamNotificationRulePerson.objects.filter(
                rule_id__in=chosen_rule_ids, user_id__in=sorted(seat_ids)
            ).values_list("rule_id", "user_id"):
                chosen[rule_id].add(user_id)
        # notify_checkup.py: {rule id: {user id: an entry of the rule that reaches them}}. A rule's entries on its
        # different sites name the same channels and carry the same choice of each person they reach, so any one of
        # them says what it sends that person.
        for entries in team_rule_map(team).values():
            for entry in entries:
                for user_id in entry.recipient_ids:
                    if user_id in seat_ids:
                        reach[entry.rule_id].setdefault(user_id, entry)

    healths = notification_health_many(people)
    time_off_by_user = {}
    on_duty_by_rule = {}
    if team.schedules_since is not None:
        from apps.team.schedules import evaluate_duty, load_active_time_off, now_unix

        for item in load_active_time_off(team):
            time_off_by_user[item["user_id"]] = item
        now_ts = now_unix()
        for rule_id, by_user in reach.items():
            sample = next(iter(by_user.values()), None)
            if sample and sample.audience == TeamNotificationRule.AUDIENCE_ON_DUTY and sample.duty:
                active_ids = set()
                next_change = None
                for spec in sample.duty:
                    tmap = {int(uid): covers for uid, covers in (spec.get("time_off") or {}).items()}
                    duty = evaluate_duty(
                        spec.get("plan"),
                        spec["folder_id"],
                        spec["assignees"],
                        at=now_ts,
                        time_off_map=tmap,
                        viewers=set(spec["viewers"]),
                    )
                    active_ids.update(duty["on_duty"])
                    if duty["next_change"] and (next_change is None or duty["next_change"] < next_change):
                        next_change = duty["next_change"]
                on_duty_by_rule[rule_id] = (active_ids, next_change)
    sees_devices = seat.is_manager
    rows = []
    for person in people:
        health = healths[person.pk]
        channels = {
            "phone": best_channel(health["channels"]["ios"], health["channels"]["android"]),
            "browser": health["channels"]["web"],
            "email": health["channels"]["email"],
        }
        row = {
            "user_id": person.pk,
            "username": person.username,
            "role": roles[person.pk],
            "channels": channels,
            "cells": {
                str(rule["id"]): _cell(
                    rule,
                    viewers,
                    person.pk,
                    reach,
                    chosen,
                    tree,
                    channels,
                    time_off_by_user,
                    on_duty_by_rule,
                )
                for rule, _, viewers in seen
            },
        }
        if person.pk in time_off_by_user:
            row["time_off"] = time_off_by_user[person.pk]
        if sees_devices or person.pk == seat.user_id:
            row["devices"] = [_device(device) for device in health["devices"]]
        rows.append(row)

    return {
        "rules": [
            {
                "rule_id": rule["id"],
                "place": place,
                "trigger": rule["trigger"],
                "audience": rule["audience"],
                "phone": rule["phone"],
                "browser": rule["browser"],
                "email": rule["email"],
                "required": rule["required"],
                "escalate_minutes": rule["escalate_minutes"],
            }
            for rule, place, _ in seen
        ],
        "people": rows,
    }


def _cell(rule, viewers, user_id, reach, chosen, tree, channels, time_off_by_user=None, on_duty_by_rule=None):
    """One person's cell for one rule (the module's docstring)."""
    if user_id not in viewers:
        return {"cell": NOT_SEEING}
    entry = reach[rule["id"]].get(user_id)
    if entry is None:
        return {"cell": NOT_COVERED if _in_audience(rule, user_id, chosen, tree) else NOT_INCLUDED}
    if time_off_by_user and user_id in time_off_by_user:
        return {"cell": TIME_OFF, "ends": time_off_by_user[user_id].get("ends")}
    if on_duty_by_rule and rule["id"] in on_duty_by_rule:
        active_ids, next_change = on_duty_by_rule[rule["id"]]
        if user_id not in active_ids:
            return {"cell": NOT_SCHEDULED, "next_change": next_change}
    _, dropped, off, sending = entry_state(entry, user_id)
    if off:
        return {"cell": TURNED_OFF}
    judged = {channel: channels[channel] for channel in RULE_CHANNELS if channel in sending}
    states = [channel["state"] for channel in judged.values()]
    return {
        "cell": REACHED,
        # notify_checkup.py: a rule whose channels they all dropped sends them nothing, so it has no state.
        "state": min(states, key=SEVERITY.get) if states else None,
        "channels": judged,
        "dropped": dropped,
    }


def _in_audience(rule, user_id, chosen, tree):
    """Whether the rule's audience holds this person, who gets its place: everyone, its chosen people, or the
    assignees of its folder (for a site's rule, of a folder holding the site that they see), as the rule map reads
    them (apps/team/notify_rules.py build_rule_map)."""
    if rule["audience"] == TeamNotificationRule.AUDIENCE_EVERYONE:
        return True
    if rule["audience"] == TeamNotificationRule.AUDIENCE_CHOSEN:
        return user_id in chosen[rule["id"]]
    if rule["team_folder_id"]:
        return user_id in tree.assignees(rule["team_folder_id"])
    return any(
        user_id in tree.assignees(holder_id)
        for holder_id in tree.walk()
        if rule["feed_id"] in tree.feeds_of()[holder_id] and sees(tree.effective_audience(holder_id), user_id)
    )


def _device(device):
    """A device as the checkup shows it, from notification_health's row, dates written as answers write them."""
    reached = [date for date in (device["last_sent_date"], device["last_ack_date"]) if date]
    return {
        "platform": device["platform"],
        "name": device["name"],
        "state": device["state"],
        "reason": device["reason"],
        "reported_date": device["reported_date"],
        # notify_checkup.py: dates in checkups.DATE_FORMAT sort as the times they write.
        "reached_date": max(reached) if reached else None,
    }
