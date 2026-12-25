"""A teammate's notifications on team sites as every client reads them: the feed lists (apps/reader/views.py
load_feeds, load_feeds_flat), GET /notifications/ and the answers of /notifications/feed/ (apps/notifications/views.py),
and the answers of the team's rule and choice changes (apps/team/views.py).

A team site they see that the team's rules reach them on, or that they have a setting of their own on, carries:
- notification_types: their own channels and what the rules reaching them send them after their choices, a rule's
  phone as ios and android both and its browser as web, in the order settings_by_feed gives them. A channel they
  dropped from an optional rule, or a rule they turned off, is not in it unless their own setting asks for it;
- notification_filter: unread when their own setting, or any rule that sends them anything there, is every new story,
  and focus otherwise;
- notification_frequency: their own setting's, or else the soonest of those rules';
- team_notifications: every rule reaching them there, each with what they turned off of it;
- notification_own: their own setting as settings_by_feed gives it, or None.
A site where every rule reaching them is turned off or has every channel dropped, with no setting of their own, carries
only the last two. Every other site carries what it always has.

An app released before rules shows notification_types as they are and sends the whole list back when the person
changes one channel. released_app_change makes that a change of their own setting alone, so it can't turn a rule off
or lose their own setting.

Cost: an account on no team pays only for its own settings (MUserFeedNotification.feeds_for_user), and a Pro account
its seat lookup, which the feed lists have already made (apps/team/folders.py seat_of). A teammate on a team that has
never had a rule pays nothing more; on one that has, one Redis call for the entries of the team sites they see
(apps/team/notify_rules.py rule_entries), and one query for who made the rules that reach them, when any do."""

from apps.notifications.models import MUserFeedNotification
from apps.reader.folders import tree_feed_ids
from apps.team.folders import seat_and_overlay_data, seat_of
from apps.team.models import NOTIFICATION_FREQUENCIES, TeamNotificationRule
from apps.team.notify_rules import rule_entries

# notify_feedlist.py: the channels a rule names (RuleEntry's phone, browser and email), and the notification types
# each one sends as.
RULE_CHANNELS = ("phone", "browser", "email")
CHANNEL_TYPES = {"phone": ("ios", "android"), "browser": ("web",), "email": ("email",)}
# notify_feedlist.py: the order MUserFeedNotification.settings_by_feed lists notification types in.
TYPE_ORDER = ("email", "web", "ios", "android")
UNREAD, FOCUS = "unread", "focus"


def feed_notifications(user):
    """{feed_id: setting} of a User's notifications as the feed lists and GET /notifications/ give them: their own
    settings, and on the team sites they see what the module docstring says."""
    own = MUserFeedNotification.feeds_for_user(user.pk)
    if not user.profile.is_pro:
        return own
    seat, data = seat_and_overlay_data(user)
    if not seat:
        return own
    team_site_ids = set(tree_feed_ids(data["tree"]))
    reaching = _reaching_entries(seat, user.pk, team_site_ids)
    names = _rule_names({entry.rule_id for entries in reaching.values() for entry in entries})
    folder_paths = {folder["id"]: folder["path"] for folder in data["folders"]}
    for feed_id in team_site_ids & (set(own) | set(reaching)):
        own[feed_id] = _team_site_setting(
            user.pk, own.get(feed_id), reaching.get(feed_id, []), names, folder_paths
        )
    return own


def rule_sends(user, feed_id):
    """(notification types, whether any is every new story) that the rules reaching a User send them on one site
    after their choices, or None when they send nothing there. Nothing is read for an account without Pro, and only the
    seat lookup for one on no team."""
    if not user.profile.is_pro:
        return None
    seat = seat_of(user)
    if not seat or seat.team.notifications_version is None:
        return None
    types, every = set(), False
    for entry in rule_entries(seat.team, [feed_id]).get(feed_id, []):
        if user.pk not in entry.recipient_ids:
            continue
        _, _, _, sending = entry_state(entry, user.pk)
        if sending:
            types.update(types_of(sending))
            every = every or entry.trigger == TeamNotificationRule.TRIGGER_EVERY
    return (types, every) if types else None


def released_app_change(own_row, sent_by_rules, requested_types, requested_filter):
    """(notification types, filter) to store as a person's own setting on a team site, from the whole list an app
    released before rules sent back. own_row is their setting as it was before this request, or None; sent_by_rules is
    rule_sends'. What the app showed them is their own channels and the rules' together: a channel it adds that it
    didn't show is added to their own setting, and one it showed and leaves out is taken from their own setting. A
    rule's channel it leaves out keeps coming from the rule. A filter changed from the one it showed is stored as their
    own; a new setting takes the filter the app sent."""
    rule_types, rule_every = sent_by_rules
    own_types = set()
    own_filter = None
    if own_row:
        own_types = {
            name
            for name, on in (
                ("email", own_row.is_email),
                ("web", own_row.is_web),
                ("ios", own_row.is_ios),
                ("android", own_row.is_android),
            )
            if on
        }
        own_filter = FOCUS if own_row.is_focus else UNREAD
    requested = set(requested_types) & set(TYPE_ORDER)
    requested_filter = FOCUS if requested_filter == FOCUS else UNREAD
    shown = own_types | rule_types
    shown_filter = UNREAD if own_filter == UNREAD or rule_every else FOCUS
    types = (own_types | (requested - shown)) - (shown - requested)
    if own_filter is None or requested_filter != shown_filter:
        own_filter = requested_filter
    return [name for name in TYPE_ORDER if name in types], own_filter


def person(user_id, username):
    """{user_id, username} of someone a rule or a change names, or None for nobody or an account deleted since."""
    return {"user_id": user_id, "username": username} if user_id else None


def _reaching_entries(seat, user_id, feed_ids):
    """{feed_id: [RuleEntry reaching the person]} of these team sites, for those with any. Nothing is read for a team
    that has never had a rule."""
    if seat.team.notifications_version is None or not feed_ids:
        return {}
    reaching = {}
    for feed_id, entries in rule_entries(seat.team, sorted(feed_ids)).items():
        mine = [entry for entry in entries if user_id in entry.recipient_ids]
        if mine:
            reaching[feed_id] = mine
    return reaching


def _rule_names(rule_ids):
    """{rule_id: {column: value}} of who made each rule, last changed it and made it required: one query, and none for
    no rules."""
    if not rule_ids:
        return {}
    return {
        names["id"]: names
        for names in TeamNotificationRule.objects.filter(pk__in=rule_ids).values(
            "id",
            "created_by_id",
            "created_by__username",
            "updated_by_id",
            "updated_by__username",
            "required_by_id",
            "required_by__username",
        )
    }


def entry_state(entry, user_id):
    """(channels the rule names, those the person dropped, whether they turned it off, those it sends them). A
    required rule's entry carries no choices (apps/team/notify_rules.py build_rule_map), so it sends every channel it
    names. The team's sender sends what this gives (apps/team/notify_send.py), so what the feed list shows a person is
    what arrives."""
    named = [channel for channel in RULE_CHANNELS if getattr(entry, channel)]
    choice = entry.choices.get(user_id)
    off = bool(choice and choice[0])
    dropped = (
        [channel for channel, is_off in zip(RULE_CHANNELS, choice[1:]) if is_off and channel in named]
        if choice
        else []
    )
    sending = [] if off else [channel for channel in named if channel not in dropped]
    return named, dropped, off, sending


def types_of(channels):
    """The notification types a rule's channels send as (CHANNEL_TYPES)."""
    return {name for channel in channels for name in CHANNEL_TYPES[channel]}


def _team_site_setting(user_id, own, entries, names, folder_paths):
    setting = dict(own) if own else {}
    types = set(own["notification_types"]) if own else set()
    every = bool(own) and own["notification_filter"] == UNREAD
    frequencies = []
    rules = []
    for entry in entries:
        named, dropped, off, sending = entry_state(entry, user_id)
        if sending:
            types.update(types_of(sending))
            every = every or entry.trigger == TeamNotificationRule.TRIGGER_EVERY
            frequencies.append(entry.frequency)
        kind, place_id = entry.place
        rule_names = names.get(entry.rule_id, {})
        rule_payload = {
            "rule_id": entry.rule_id,
            "place": (
                {"kind": "folder", "folder_id": place_id, "folder_path": folder_paths.get(place_id, [])}
                if kind == "folder"
                else {"kind": "site", "feed_id": place_id}
            ),
            "trigger": entry.trigger,
            "frequency": entry.frequency,
            "channels": named,
            "dropped": dropped,
            "off": off,
            "required": entry.required,
            "set_by": person(rule_names.get("created_by_id"), rule_names.get("created_by__username")),
            "changed_by": person(rule_names.get("updated_by_id"), rule_names.get("updated_by__username")),
            "required_by": person(rule_names.get("required_by_id"), rule_names.get("required_by__username")),
        }
        if entry.audience == TeamNotificationRule.AUDIENCE_ON_DUTY:
            rule_payload["on_duty"] = True
        if entry.escalate_minutes:
            rule_payload["escalate_minutes"] = entry.escalate_minutes
        rules.append(rule_payload)
    if types:
        setting["notification_types"] = [name for name in TYPE_ORDER if name in types]
        setting["notification_filter"] = UNREAD if every else FOCUS
        setting["notification_frequency"] = (
            own["notification_frequency"] if own else min(frequencies, key=NOTIFICATION_FREQUENCIES.index)
        )
    setting["team_notifications"] = rules
    setting["notification_own"] = own
    return setting
