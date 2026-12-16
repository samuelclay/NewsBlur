"""What the team dialog's Notifications tab reads and changes (apps/team/views.py): the team's notification rules
(apps/team/models.py TeamNotificationRule), a teammate's own choices on the optional rules that reach them
(TeamNotificationChoice) and the owner's limits (apps/team/notify_rules.py LIMITS).

Who may do what:
- anyone holding a seat on an active team makes, changes and removes the rule of a folder they get or of a site in a
  folder they see, a required rule included, and names as its chosen teammates only seat holders who get that place;
- a choice is the teammate's own, only on an optional rule that reaches them;
- only the team's owner sets the limits.
A folder or site the asker doesn't get is answered as one that isn't there. Every change is made under the team row
lock, the first lock every team change takes, with the acting seat read again under it, and returns a failure reason
(apps/team/views.py FAILURE_MESSAGES) or None.

Every change to a rule or its chosen teammates calls rules_changed in its transaction, and every change to a choice
Team.bump_notifications_version, so nothing after its commit reads the rule map from before it. Each rule change and
each change of the limits is logged in the team's Activity with what changed; a rule made optional or removed while
required keeps who had made it required and when. A choice is the teammate's own and is not logged."""

import datetime

from django.db import transaction

from apps.notifications.checkups import DATE_FORMAT
from apps.rss_feeds.models import Feed
from apps.team.folders import TeamFolderTree, sees, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamFolder,
    TeamMember,
    TeamNotificationChoice,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamNotificationRulePerson,
)
from apps.team.notify_feedlist import person
from apps.team.notify_rules import LIMITS, build_rule_map, rules_changed, team_limits, team_rule_map
from utils.view_functions import is_true

# notify_edits.py: the channels a rule names, as its columns and the RuleEntry fields call them.
RULE_CHANNELS = ("phone", "browser", "email")
# notify_edits.py: what a teammate's choice turns off, as TeamNotificationChoice's columns call it.
CHOICE_FIELDS = ("off", "phone_off", "browser_off", "email_off")
# notify_edits.py: what a rule save may send besides its place and its chosen teammates, with the value a new rule
# takes for each one the save leaves out. A new rule must name its trigger.
RULE_DEFAULTS = {
    "trigger": None,
    "audience": TeamNotificationRule.AUDIENCE_EVERYONE,
    "phone": False,
    "browser": False,
    "email": False,
    "required": False,
    "frequency": TeamNotificationRule.FREQUENCY_IMMEDIATELY,
    "escalate_minutes": None,
    "escalate_to": None,
    "active_days": None,
    "active_start_minute": None,
    "active_end_minute": None,
    "active_timezone": None,
}
RULE_CHOICES = {
    "trigger": {name for name, _ in TeamNotificationRule.TRIGGER_CHOICES},
    "audience": {name for name, _ in TeamNotificationRule.AUDIENCE_CHOICES},
    "frequency": set(TeamNotificationRule.FREQUENCIES),
}
LIMITS_CHANGED = "notification_limits_changed"
# notify_edits.py: the Activity entries of a change to one rule, each naming its place as _place_details does, which a
# member lists for the folders they get and the sites they see now (decision 39, apps/team/views.py activity). The
# limits' changes and test notifications stay the owner's and managers'.
RULE_ACTIONS = (
    "notification_rule_created",
    "notification_rule_changed",
    "notification_rule_required",
    "notification_rule_optional",
    "notification_rule_deleted",
)


def parse_rule(post):
    """(what a rule save sent, None), or (None, "invalid_rule") when a value isn't one a rule takes. Fields the
    request leaves out are left out here too, so a change keeps what the rule had (save_rule). user_ids is the
    teammates it names, a list of user ids, when it sent any."""
    sent = {}
    for field in RULE_DEFAULTS:
        if field not in post:
            continue
        value = post.get(field, "")
        if field == "escalate_minutes":
            raw = str(value or "").strip().lower()
            if raw in ("", "0", "none", "null", "off", "false"):
                sent[field] = None
            elif raw.isdigit() and int(raw) in TeamNotificationRule.ESCALATE_MINUTES_CHOICES:
                sent[field] = int(raw)
            else:
                return None, "invalid_rule"
        elif field == "escalate_to":
            raw = str(value or "").strip().lower()
            if raw in ("", "none", "null"):
                sent[field] = None
            elif raw == TeamNotificationRule.ESCALATE_TO_MANAGERS:
                sent[field] = raw
            else:
                return None, "invalid_rule"
        elif field in ("active_days", "active_start_minute", "active_end_minute", "active_timezone"):
            continue
        elif field in RULE_CHOICES:
            if value not in RULE_CHOICES[field]:
                return None, "invalid_rule"
            sent[field] = value
        else:
            sent[field] = is_true(value)
    if "user_ids" in post or "user_ids[]" in post:
        values = [value for value in post.getlist("user_ids") + post.getlist("user_ids[]") if value != ""]
        if not all(str(value).isdigit() for value in values):
            return None, "invalid_rule"
        sent["user_ids"] = sorted({int(value) for value in values})
    # notify_edits.py: a rule's channels come as a whole list, sent only when the person changed them; an empty value
    # alone means none.
    if "channel_ids" in post or "channel_ids[]" in post:
        values = [
            value for value in post.getlist("channel_ids") + post.getlist("channel_ids[]") if value != ""
        ]
        if not all(str(value).isdigit() for value in values):
            return None, "invalid_rule"
        sent["channel_ids"] = sorted({int(value) for value in values})
    # notify_edits.py: optional rule active-hours schedule (Step 19); sending empty active_start_minute clears it.
    if any(k in post for k in ("active_days", "active_start_minute", "active_end_minute", "active_timezone")):
        from apps.team import quiet_hours

        s_raw = post.get("active_start_minute", "")
        e_raw = post.get("active_end_minute", "")
        tz_raw = post.get("active_timezone", "")
        d_raw = post.get("active_days", "")
        if str(s_raw or "").strip() == "" and str(e_raw or "").strip() == "":
            sent["active_days"] = None
            sent["active_start_minute"] = None
            sent["active_end_minute"] = None
            sent["active_timezone"] = None
        else:
            s_m, e_m, tz_name, err = quiet_hours.parse_quiet_hours_input(s_raw, e_raw, tz_raw)
            if err:
                return None, "invalid_rule"
            try:
                days_val = (
                    quiet_hours.ALL_DAYS_MASK if str(d_raw or "").strip() == "" else int(str(d_raw).strip())
                )
            except ValueError:
                return None, "invalid_rule"
            if not (1 <= days_val <= 127):
                return None, "invalid_rule"
            sent["active_days"] = days_val
            sent["active_start_minute"] = s_m
            sent["active_end_minute"] = e_m
            sent["active_timezone"] = tz_name
    return sent, None


def parse_limits(post):
    """({column: the number sent, or None for an empty value, which means the default}, None) of the limits a
    request sent, or (None, (reason, column, limit)) for the first one that isn't a whole number from its least to its
    most."""
    values = {}
    for column, limit in LIMITS.items():
        if column not in post:
            continue
        value = post.get(column, "").strip()
        if value == "":
            values[column] = None
            continue
        if not value.isdigit() or not limit.least <= int(value) <= limit.most:
            return None, ("invalid_limit", column, limit)
        values[column] = int(value)
    return values, None


def notifications_listing(team, seat):
    """The Notifications tab's answer for one seat: the rules on the folders they get and on the sites in them, each
    with its place, its settings, who made it, who last changed it and who made it required, whether it reaches them
    and their own choice on it; and the team's limits, who last changed them, and whether this seat may. Rules are read
    in a fixed number of queries whatever the team's size, and whether each reaches the asker from the team's cached
    rule map (team_rule_map), so never call this inside a transaction that changes a rule or a choice."""
    rules = team_rules(team)
    listed = []
    if rules:
        tree = TeamFolderTree(team)
        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        chosen = {}
        for rule_id, user_id in TeamNotificationRulePerson.objects.filter(rule__team_id=team.pk).values_list(
            "rule_id", "user_id"
        ):
            chosen.setdefault(rule_id, set()).add(user_id)
        choices = {
            choice["rule_id"]: {field: choice[field] for field in CHOICE_FIELDS}
            for choice in TeamNotificationChoice.objects.filter(
                rule__team_id=team.pk, user_id=seat.user_id
            ).values("rule_id", *CHOICE_FIELDS)
        }
        reaching = {
            entry.rule_id
            for entries in team_rule_map(team).values()
            for entry in entries
            if seat.user_id in entry.recipient_ids
        }
        channels = rule_channels(team)
        for rule, place, viewers in rules_seen_by(tree, seat_ids, seat.user_id, rules):
            listed.append(
                {
                    "rule_id": rule["id"],
                    "place": place,
                    "trigger": rule["trigger"],
                    "audience": rule["audience"],
                    "user_ids": (
                        sorted(chosen.get(rule["id"], set()) & viewers)
                        if rule["audience"] == TeamNotificationRule.AUDIENCE_CHOSEN
                        else []
                    ),
                    "phone": rule["phone"],
                    "browser": rule["browser"],
                    "email": rule["email"],
                    "frequency": rule["frequency"],
                    "escalate_minutes": rule["escalate_minutes"],
                    "escalate_to": rule["escalate_to"],
                    "active_schedule": (
                        {
                            "days": 127 if rule["active_days"] is None else int(rule["active_days"]),
                            "start_minute": int(rule["active_start_minute"]),
                            "end_minute": int(rule["active_end_minute"]),
                            "timezone": rule["active_timezone"] or "UTC",
                        }
                        if rule["active_start_minute"] is not None and rule["active_end_minute"] is not None
                        else None
                    ),
                    "required": rule["required"],
                    "required_by": person(rule["required_by_id"], rule["required_by__username"]),
                    "required_date": _date(rule["required_date"]),
                    "set_by": person(rule["created_by_id"], rule["created_by__username"]),
                    "set_date": _date(rule["created_date"]),
                    "changed_by": person(rule["updated_by_id"], rule["updated_by__username"]),
                    "changed_date": _date(rule["updated_date"]) if rule["updated_by_id"] else None,
                    "channel_ids": [channel["channel_id"] for channel in channels.get(rule["id"], [])],
                    "channels": channels.get(rule["id"], []),
                    "reaches_you": rule["id"] in reaching,
                    "choice": choices.get(rule["id"]),
                }
            )
    in_force = team_limits(team)
    last_change = (
        TeamActivity.objects.filter(team_id=team.pk, action=LIMITS_CHANGED)
        .select_related("actor")
        .order_by("-created_date", "-pk")
        .first()
    )
    return {
        "rules": listed,
        "limits": {
            column: {
                "value": in_force[column],
                "default": limit.default,
                "least": limit.least,
                "most": limit.most,
            }
            for column, limit in LIMITS.items()
        },
        "limits_changed_by": (
            person(last_change.actor_id, last_change.actor.username)
            if last_change and last_change.actor
            else None
        ),
        "limits_changed_date": _date(last_change.created_date) if last_change else None,
        "can_set_limits": seat.role == TeamMember.ROLE_OWNER and team.status == Team.STATUS_ACTIVE,
    }


def team_rules(team):
    """Every rule of the team, oldest first, with what the Notifications tab shows of it: one query."""
    return list(
        TeamNotificationRule.objects.filter(team_id=team.pk)
        .order_by("pk")
        .values(
            "id",
            "team_folder_id",
            "feed_id",
            "feed__feed_title",
            "trigger",
            "audience",
            "phone",
            "browser",
            "email",
            "required",
            "required_by_id",
            "required_by__username",
            "required_date",
            "frequency",
            "escalate_minutes",
            "escalate_to",
            "active_days",
            "active_start_minute",
            "active_end_minute",
            "active_timezone",
            "created_by_id",
            "created_by__username",
            "created_date",
            "updated_by_id",
            "updated_by__username",
            "updated_date",
        )
    )


def rule_channels(team):
    """{rule_id: [{channel_id, name, kind, status}]} of the team channels each of its rules posts to, of any status, in
    the order the channel list gives them (apps/team/channel_edits.py channels_listing): one query."""
    channels = {}
    for rule_id, channel_id, name, kind, status in (
        TeamNotificationRuleChannel.objects.filter(rule__team_id=team.pk)
        .order_by("channel_id")
        .values_list("rule_id", "channel_id", "channel__name", "channel__kind", "channel__status")
    ):
        channels.setdefault(rule_id, []).append(
            {"channel_id": channel_id, "name": name, "kind": kind, "status": status}
        )
    return channels


def rules_seen_by(tree, seat_ids, user_id, rules):
    """[(rule, its place, the seat holders of seat_ids who get the place)] of the rules, of `rules` (team_rules), on the
    folders user_id gets and on the sites in them: the rules the Notifications tab lists for them
    (notifications_listing), and so the columns of their checkup (apps/team/notify_checkup.py). A site's place names
    the folders holding it that user_id sees."""
    seen = []
    for rule in rules:
        folder_id, feed_id = rule["team_folder_id"], rule["feed_id"]
        viewers = place_viewers(tree, seat_ids, folder_id, feed_id)
        if user_id not in viewers:
            continue
        if folder_id:
            place = {"kind": "folder", "folder_id": folder_id, "folder_path": tree.path(folder_id)}
        else:
            place = {
                "kind": "site",
                "feed_id": feed_id,
                "feed_title": rule["feed__feed_title"],
                "folder_ids": [
                    holder_id
                    for holder_id in tree.walk()
                    if feed_id in tree.feeds_of()[holder_id]
                    and sees(tree.effective_audience(holder_id), user_id)
                ],
            }
        seen.append((rule, place, viewers))
    return seen


def save_rule(member, folder_id, feed_id, sent):
    """Make or change the rule on a team folder (folder_id) or on a team site (feed_id) as the seat member, with what
    parse_rule read from the request: a field it leaves out keeps what the rule had, or takes its default on a new
    rule. Returns (rule id, None), or (None, failure reason). Saving what the rule already is changes and logs nothing.

    Making a rule required records who did it and when; making it optional clears them, and its Activity entry keeps
    who had made it required. The rule's chosen teammates are kept to its chosen audience: another audience drops
    them. Its channels (channel_ids) are the whole list the save sent, each one of this team's channels of any status,
    or else what it had; the Activity entry names the channels added and taken away."""
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return None, reason
        tree = TeamFolderTree(team)
        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        viewers = place_viewers(tree, seat_ids, folder_id, feed_id)
        if seat.user_id not in viewers:
            return None, "not_found"
        place = {"team_folder_id": folder_id} if folder_id else {"feed_id": feed_id}
        rule = (
            TeamNotificationRule.objects.filter(team_id=team.pk, **place)
            .select_related("required_by")
            .first()
        )
        before = _rule_state(rule)
        if rule is None and "trigger" not in sent:
            return None, "invalid_rule"
        after = {
            field: sent.get(field, before.get(field, default)) for field, default in RULE_DEFAULTS.items()
        }
        if after["escalate_minutes"]:
            # notify_edits.py: Q4 - escalation is never offered on a personal folder.
            if folder_id:
                if tree.folders[folder_id]["read_mode"] == TeamFolder.MODE_PERSONAL:
                    return None, "escalation_personal_folder"
            else:
                holding = [fid for fid in tree.walk() if feed_id in tree.feeds_of()[fid]]
                if holding and all(
                    tree.folders[fid]["read_mode"] == TeamFolder.MODE_PERSONAL for fid in holding
                ):
                    return None, "escalation_personal_folder"
            after["escalate_to"] = after.get("escalate_to") or TeamNotificationRule.ESCALATE_TO_MANAGERS
        else:
            after["escalate_to"] = None
        if after["audience"] != TeamNotificationRule.AUDIENCE_CHOSEN:
            after["user_ids"] = []
        elif "user_ids" in sent:
            # notify_edits.py: the teammates a save names must get the place now. Those it kept from before may
            # have left or lost the folder since, which the rule map already passes over.
            if not sent["user_ids"] or not set(sent["user_ids"]) <= viewers:
                return None, "rule_people"
            after["user_ids"] = sent["user_ids"]
        else:
            after["user_ids"] = before.get("user_ids", [])
            if not after["user_ids"]:
                return None, "rule_people"
        after["channel_ids"] = sent.get("channel_ids", before.get("channel_ids", []))
        if "channel_ids" in sent and sent["channel_ids"]:
            # notify_edits.py: each must be one of this team's channels, of any status; a rule never posts to another
            # team's.
            owned = TeamChannel.objects.filter(team_id=team.pk, pk__in=sent["channel_ids"]).count()
            if owned != len(sent["channel_ids"]):
                return None, "channel_not_found"
        if rule is not None and after == before:
            return rule.pk, None

        now = datetime.datetime.now()
        was_required_by = (
            person(rule.required_by_id, rule.required_by.username) if rule and rule.required_by else None
        )
        was_required_date = rule.required_date if rule else None
        if rule is None:
            rule = TeamNotificationRule(team_id=team.pk, created_by=seat.user, created_date=now, **place)
        else:
            rule.updated_by = seat.user
        for field in RULE_DEFAULTS:
            setattr(rule, field, after[field])
        if after["required"] and not before.get("required"):
            rule.required_by = seat.user
            rule.required_date = now
        elif not after["required"]:
            rule.required_by = None
            rule.required_date = None
        rule.save()
        if after["user_ids"] != before.get("user_ids", []):
            TeamNotificationRulePerson.objects.filter(rule=rule).delete()
            TeamNotificationRulePerson.objects.bulk_create(
                [TeamNotificationRulePerson(rule=rule, user_id=user_id) for user_id in after["user_ids"]]
            )
        channels_named = _change_channels(rule, before.get("channel_ids", []), after["channel_ids"])
        rules_changed(team.pk)

        details = dict(_place_details(tree, folder_id, feed_id), rule_id=rule.pk)
        if not before:
            created = dict(details, **{field: after[field] for field in RULE_DEFAULTS})
            created["user_ids"] = after["user_ids"]
            created["channel_ids"] = after["channel_ids"]
            created.update(channels_named)
            TeamActivity.log(team, seat.user, "notification_rule_created", **created)
            return rule.pk, None
        changes = {
            field: [before[field], after[field]]
            for field in list(RULE_DEFAULTS) + ["user_ids", "channel_ids"]
            if field != "required" and before[field] != after[field]
        }
        if changes:
            TeamActivity.log(
                team,
                seat.user,
                "notification_rule_changed",
                **dict(details, changes=changes, **channels_named)
            )
        if after["required"] and not before["required"]:
            TeamActivity.log(team, seat.user, "notification_rule_required", **details)
        elif before["required"] and not after["required"]:
            optional = dict(details, required_by=was_required_by, required_date=_date(was_required_date))
            TeamActivity.log(team, seat.user, "notification_rule_optional", **optional)
    return rule.pk, None


def delete_rule(member, rule_id):
    """Remove one of the team's rules as the seat member, who must get its place, a required rule too. Its chosen
    teammates and every teammate's choice on it go with it, and nobody's own notification settings change. Returns a
    failure reason, or None once it is gone."""
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return reason
        rule = (
            TeamNotificationRule.objects.filter(team_id=team.pk, pk=rule_id)
            .select_related("required_by")
            .first()
        )
        if rule is None:
            return "rule_not_found"
        tree = TeamFolderTree(team)
        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        if seat.user_id not in place_viewers(tree, seat_ids, rule.team_folder_id, rule.feed_id):
            return "rule_not_found"
        details = dict(
            _place_details(tree, rule.team_folder_id, rule.feed_id),
            rule_id=rule.pk,
            trigger=rule.trigger,
            required=rule.required,
        )
        if rule.required:
            details["required_by"] = person(
                rule.required_by_id, rule.required_by and rule.required_by.username
            )
            details["required_date"] = _date(rule.required_date)
        rule.delete()
        rules_changed(team.pk)
        TeamActivity.log(team, seat.user, "notification_rule_deleted", **details)
    return None


def set_choice(member, rule_id, sent):
    """The seat member's own choice on one optional rule that reaches them: sent is {field: bool} of the CHOICE_FIELDS
    the request named; one it leaves out keeps what the choice had. A channel can be dropped only while the rule names
    it. A choice with nothing off is deleted. Returns (the choice as stored, or None when nothing is off, None), or
    (None, failure reason): rule_required on a required rule, rule_not_reaching on one that doesn't reach them, and
    rule_not_found on one whose place they don't get."""
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return None, reason
        rule = TeamNotificationRule.objects.filter(team_id=team.pk, pk=rule_id).first()
        if rule is None:
            return None, "rule_not_found"
        # notify_edits.py: read from the tables, not the cache, which a change in this transaction must not fill.
        reaches = any(
            entry.rule_id == rule.pk and seat.user_id in entry.recipient_ids
            for entries in build_rule_map(team).values()
            for entry in entries
        )
        if not reaches:
            tree = TeamFolderTree(team)
            seat_ids = {user_id for user_id, _, _ in team_seats(team)}
            if seat.user_id not in place_viewers(tree, seat_ids, rule.team_folder_id, rule.feed_id):
                return None, "rule_not_found"
        if rule.required:
            return None, "rule_required"
        if not reaches:
            return None, "rule_not_reaching"
        choice = TeamNotificationChoice.objects.filter(rule=rule, user_id=seat.user_id).first()
        before = {field: getattr(choice, field) if choice else False for field in CHOICE_FIELDS}
        after = {field: sent.get(field, before[field]) for field in CHOICE_FIELDS}
        for channel in RULE_CHANNELS:
            # notify_edits.py: a channel the rule doesn't name can't be dropped now. One dropped while the rule named
            # it stays dropped until the teammate takes it back, in case the rule names it again.
            field = "%s_off" % channel
            if after[field] and not before[field] and not getattr(rule, channel):
                after[field] = False
        if after == before:
            return (after if any(after.values()) else None), None
        if not any(after.values()):
            choice.delete()
        elif choice is None:
            TeamNotificationChoice.objects.create(rule=rule, user_id=seat.user_id, **after)
        else:
            for field, value in after.items():
                setattr(choice, field, value)
            choice.save()
        Team.bump_notifications_version(team.pk)
    return (after if any(after.values()) else None), None


def set_limits(member, values):
    """The team's owner sets any of its limits (LIMITS), values being {column: a number from the limit's least to its
    most, or None for NewsBlur's default} as parse_limits read them. A number equal to the default is kept as the
    default, so the team follows NewsBlur's default from then on. The seat is read again under the team row lock, so a
    hand over that lands while this waits refuses the previous owner. Returns a failure reason, or None once set or
    when nothing changed, which logs nothing."""
    with transaction.atomic():
        team, seat, reason = _locked_seat(member)
        if reason:
            return reason
        if seat.role != TeamMember.ROLE_OWNER:
            return "not_allowed"
        stored = {}
        changes = {}
        for column, value in values.items():
            limit = LIMITS[column]
            new_value = None if value is None or value == limit.default else value
            old_value = getattr(team, column)
            if new_value == old_value:
                continue
            stored[column] = new_value
            changes[column] = {
                "old": limit.default if old_value is None else old_value,
                "new": limit.default if new_value is None else new_value,
                "default": new_value is None,
            }
        if not changes:
            return None
        Team.objects.filter(pk=team.pk).update(**stored)
        TeamActivity.log(team, seat.user, "notification_limits_changed", limits=changes)
    return None


def place_viewers(tree, seat_ids, folder_id=None, feed_id=None):
    """The seat holders, of seat_ids, who get a place: who see the folder (TeamFolderTree.effective_audience, the
    owner always among a chosen audience), or who see a team folder holding the site. A site no team folder holds is
    seen by nobody."""
    if folder_id:
        if folder_id not in tree.folders:
            return set()
        audiences = [tree.effective_audience(folder_id)]
    else:
        audiences = [
            tree.effective_audience(holder_id)
            for holder_id in tree.walk()
            if feed_id in tree.feeds_of()[holder_id]
        ]
    return {user_id for user_id in seat_ids if any(sees(audience, user_id) for audience in audiences)}


def _locked_seat(member):
    """(team, seat, None) with the team row locked and the seat read again under the lock, or (None, None, reason):
    not_found once the seat ended, notifications_inactive while the team is not active or has no owner."""
    team = Team.objects.select_for_update().filter(pk=member.team_id).first()
    seat = (
        TeamMember.objects.select_related("user")
        .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not team or not seat:
        return None, None, "not_found"
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return None, None, "notifications_inactive"
    return team, seat, None


def _rule_state(rule):
    """{field: value} of a stored rule, its chosen teammates as sorted user ids, or {} for no rule."""
    if rule is None:
        return {}
    state = {field: getattr(rule, field) for field in RULE_DEFAULTS}
    state["user_ids"] = sorted(
        TeamNotificationRulePerson.objects.filter(rule=rule).values_list("user_id", flat=True)
    )
    state["channel_ids"] = sorted(
        TeamNotificationRuleChannel.objects.filter(rule=rule).values_list("channel_id", flat=True)
    )
    return state


def _change_channels(rule, before, after):
    """Link the rule to the channels after names and unlink those it no longer names. Returns what its Activity entry
    says of that: channels_added and channels_removed, the names of each, only those that changed, and never an
    address."""
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    if not added and not removed:
        return {}
    if removed:
        TeamNotificationRuleChannel.objects.filter(rule=rule, channel_id__in=removed).delete()
    if added:
        TeamNotificationRuleChannel.objects.bulk_create(
            [TeamNotificationRuleChannel(rule=rule, channel_id=channel_id) for channel_id in added]
        )
    names = dict(TeamChannel.objects.filter(pk__in=added + removed).values_list("pk", "name"))
    named = {}
    if added:
        named["channels_added"] = [names[channel_id] for channel_id in added]
    if removed:
        named["channels_removed"] = [names[channel_id] for channel_id in removed]
    return named


def _place_details(tree, folder_id, feed_id):
    """How an Activity entry names a rule's place: a folder by its id and its titles below the team's top level
    folder, as the folder changes log one (apps/team/folder_edits.py), or a site by its id and title."""
    if folder_id:
        return {"folder_id": folder_id, "folder_path": tree.path(folder_id)}
    title = Feed.objects.filter(pk=feed_id).values_list("feed_title", flat=True).first()
    return {"feed_id": feed_id, "feed_title": title}


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None
