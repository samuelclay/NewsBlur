"""Live folder and site presence for teammates (Section 5 of Reading together, Q12): "Maya is reading this folder
now".

Stored in one small Redis hash per team (TP:{team} on REDIS_STORY_HASH_POOL), field <user id>, value
"<place>|<last touch unix>|<last announced unix>", expiring 15 minutes after its last write so an idle team keeps
nothing. Updated only by authenticated HTTP requests (page 1 of load_single_feed and load_river_stories__redis when
team_place is passed, and touches during marks of recorded team stories), never by the socket.

Personal folders and sites, unseen folders, private sites, and teammates with TeamMember.presence_hidden=True never
write or broadcast presence. An account on no team pays zero Redis commands or queries."""

import time

import redis
from django.conf import settings
from django.core.cache import cache

from apps.team.folders import TEAM_SITE_MODES, TeamFolderTree, sees
from apps.team.models import TeamMember

PRESENCE_SECONDS = 300
ANNOUNCE_SECONDS = 120
KEY_TTL_SECONDS = 900
FOLDER_VIEWERS_SECONDS = 60 * 60 * 6

# presence.py: atomically update or clear a user's presence entry in TP:{team} and return what to publish:
# - "" (nothing to announce)
# - "clear|<old_place>"
# - "announce|<place>"
# - "change|<old_place_or_empty>|<new_place>"
TOUCH_PRESENCE_SCRIPT = """
local key = KEYS[1]
local uid = ARGV[1]
local place = ARGV[2]
local now = tonumber(ARGV[3])
local announce_after = tonumber(ARGV[4])
local key_ttl = tonumber(ARGV[5])
local presence_ttl = tonumber(ARGV[6])

local raw = redis.call('HGET', key, uid)
local old_place = ''
local old_touch = 0
local old_ann = 0
if raw then
    local p1 = string.find(raw, '|', 1, true)
    local p2 = p1 and string.find(raw, '|', p1 + 1, true)
    if p1 and p2 then
        old_place = string.sub(raw, 1, p1 - 1)
        old_touch = tonumber(string.sub(raw, p1 + 1, p2 - 1)) or 0
        old_ann = tonumber(string.sub(raw, p2 + 1)) or 0
    end
end
local old_alive = (old_place ~= '') and ((now - old_touch) < presence_ttl)

if place == 'none' then
    if raw then
        redis.call('HDEL', key, uid)
    end
    if old_alive then
        return 'clear|' .. old_place
    end
    return ''
end

if place == '' then
    if not old_alive then
        return ''
    end
    if (now - old_ann) >= announce_after then
        redis.call('HSET', key, uid, old_place .. '|' .. now .. '|' .. now)
        redis.call('EXPIRE', key, key_ttl)
        return 'announce|' .. old_place
    end
    redis.call('HSET', key, uid, old_place .. '|' .. now .. '|' .. old_ann)
    redis.call('EXPIRE', key, key_ttl)
    return ''
end

if old_alive and old_place == place then
    if (now - old_ann) >= announce_after then
        redis.call('HSET', key, uid, place .. '|' .. now .. '|' .. now)
        redis.call('EXPIRE', key, key_ttl)
        return 'announce|' .. place
    end
    redis.call('HSET', key, uid, place .. '|' .. now .. '|' .. old_ann)
    redis.call('EXPIRE', key, key_ttl)
    return ''
end

redis.call('HSET', key, uid, place .. '|' .. now .. '|' .. now)
redis.call('EXPIRE', key, key_ttl)
if old_alive then
    return 'change|' .. old_place .. '|' .. place
end
return 'change||' .. place
"""


def presence_key(team_id):
    return "TP:%s" % team_id


def folder_viewers_cache_key(team_id, folders_version):
    return "team:fviewers:%s:%s" % (team_id, folders_version or 0)


def folder_viewers_map(team):
    """{folder_id: [active user_ids who see that folder]} cached under the team's folders_version."""
    key = folder_viewers_cache_key(team.pk, team.folders_version)
    cached = cache.get(key)
    if cached is not None:
        return cached
    seat_ids = set(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", flat=True
        )
    )
    if team.owner_id:
        seat_ids.add(team.owner_id)
    tree = TeamFolderTree(team)
    viewers = {}
    for folder_id in tree.walk():
        audience = tree.effective_audience(folder_id)
        viewers[folder_id] = sorted(uid for uid in seat_ids if sees(audience, uid))
    cache.set(key, viewers, FOLDER_VIEWERS_SECONDS)
    return viewers


def _now_unix(now=None):
    return int(time.time() if now is None else now)


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _decode(value):
    return value.decode("utf-8") if isinstance(value, bytes) else (value or "")


def _validate_place(accounts, raw_place):
    """Validate a client-provided team_place string against what accounts actually sees in shared/read-receipts mode.
    Returns 'folder:<id>', 'feed:<id>', 'none', or None (ignored)."""
    if not raw_place or not isinstance(raw_place, str):
        return None
    raw = raw_place.strip()
    if raw == "none":
        return "none"
    if raw.startswith("folder:"):
        try:
            folder_id = int(raw.split(":", 1)[1])
        except ValueError:
            return "none"
        for entry in accounts.overlay_data["folders"]:
            if entry["id"] == folder_id:
                return ("folder:%s" % folder_id) if entry["read_mode"] in TEAM_SITE_MODES else "none"
        return "none"
    if raw.startswith("feed:"):
        try:
            feed_id = int(raw.split(":", 1)[1])
        except ValueError:
            return "none"
        return ("feed:%s" % feed_id) if feed_id in accounts.recorded_feed_ids else "none"
    return None


def _viewers_for_place(accounts, place):
    """Usernames of active teammates who see `place` (excluding nothing; self may have other tabs)."""
    if not place:
        return set()
    names = accounts.member_names
    if place.startswith("folder:"):
        try:
            folder_id = int(place.split(":", 1)[1])
        except ValueError:
            return set()
        uids = folder_viewers_map(accounts.team).get(folder_id, ())
        return {names[uid] for uid in uids if uid in names}
    if place.startswith("feed:"):
        try:
            feed_id = int(place.split(":", 1)[1])
        except ValueError:
            return set()
        uids = accounts.site_map()["viewers"].get(feed_id, ())
        return {names[uid] for uid in uids if uid in names}
    return set()


def _publish_outcome(accounts, outcome, at):
    outcome = _decode(outcome)
    if not outcome:
        return
    parts = outcome.split("|")
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    kind = parts[0]
    if kind == "clear" and len(parts) >= 2:
        old_place = parts[1]
        msg = "team:presence:%s:none:%s" % (accounts.user_id, at)
        for username in _viewers_for_place(accounts, old_place):
            ps.publish(username, msg)
    elif kind == "announce" and len(parts) >= 2:
        place = parts[1]
        msg = "team:presence:%s:%s:%s" % (accounts.user_id, place, at)
        for username in _viewers_for_place(accounts, place):
            ps.publish(username, msg)
    elif kind == "change" and len(parts) >= 3:
        old_place, new_place = parts[1], parts[2]
        new_viewers = _viewers_for_place(accounts, new_place)
        old_viewers = _viewers_for_place(accounts, old_place) if old_place else set()
        new_msg = "team:presence:%s:%s:%s" % (accounts.user_id, new_place, at)
        clear_msg = "team:presence:%s:none:%s" % (accounts.user_id, at)
        for username in new_viewers:
            ps.publish(username, new_msg)
        for username in old_viewers - new_viewers:
            ps.publish(username, clear_msg)


def note_place(accounts, raw_place, now=None):
    """Record or clear a teammate's active reading place from an authenticated story list request. Does nothing for
    accounts on no team, teammates with presence_hidden=True, or requests without team_place."""
    if accounts.team_id is None or not raw_place:
        return
    if accounts.seat.presence_hidden:
        return
    place = _validate_place(accounts, raw_place)
    if place is None:
        return
    at = _now_unix(now)
    r = _redis()
    outcome = r.eval(
        TOUCH_PRESENCE_SCRIPT,
        1,
        presence_key(accounts.team_id),
        str(accounts.user_id),
        place,
        str(at),
        str(ANNOUNCE_SECONDS),
        str(KEY_TTL_SECONDS),
        str(PRESENCE_SECONDS),
    )
    _publish_outcome(accounts, outcome, at)


def touch_on_read(accounts, now=None):
    """Refresh a teammate's existing presence TTL while they actively mark recorded team stories read, re-announcing
    every ANNOUNCE_SECONDS so teammates don't fade them out mid-session. No-op when presence_hidden=True."""
    if accounts.team_id is None or accounts.seat.presence_hidden:
        return
    at = _now_unix(now)
    r = _redis()
    outcome = r.eval(
        TOUCH_PRESENCE_SCRIPT,
        1,
        presence_key(accounts.team_id),
        str(accounts.user_id),
        "",
        str(at),
        str(ANNOUNCE_SECONDS),
        str(KEY_TTL_SECONDS),
        str(PRESENCE_SECONDS),
    )
    _publish_outcome(accounts, outcome, at)


def active_presence(accounts, now=None):
    """{str(user_id): {"place": place, "at": unix}} of active teammates currently reading a non-personal team place
    that accounts sees. One HGETALL on REDIS_STORY_HASH_POOL; empty for accounts on no team."""
    if accounts.team_id is None:
        return {}
    at = _now_unix(now)
    raw_map = _redis().hgetall(presence_key(accounts.team_id))
    if not raw_map:
        return {}
    visible_folders = {
        entry["id"]
        for entry in accounts.overlay_data["folders"]
        if entry["id"] is not None and entry["read_mode"] in TEAM_SITE_MODES
    }
    visible_feeds = accounts.recorded_feed_ids
    active = {}
    for raw_uid, raw_val in raw_map.items():
        try:
            uid = int(_decode(raw_uid))
        except ValueError:
            continue
        if uid not in accounts.member_ids:
            continue
        parts = _decode(raw_val).split("|")
        if len(parts) < 3:
            continue
        place = parts[0]
        try:
            touch = int(parts[1])
        except ValueError:
            continue
        if at - touch >= PRESENCE_SECONDS:
            continue
        if place.startswith("folder:"):
            try:
                fid = int(place.split(":", 1)[1])
            except ValueError:
                continue
            if fid not in visible_folders:
                continue
        elif place.startswith("feed:"):
            try:
                fid = int(place.split(":", 1)[1])
            except ValueError:
                continue
            if fid not in visible_feeds:
                continue
        else:
            continue
        active[str(uid)] = {"place": place, "at": touch}
    return active


def clear_presence(team_id, user_id, accounts=None, now=None):
    """Clear user_id's presence from TP:{team_id} and broadcast none to viewers if accounts is provided (or active
    members on team departure)."""
    at = _now_unix(now)
    r = _redis()
    outcome = r.eval(
        TOUCH_PRESENCE_SCRIPT,
        1,
        presence_key(team_id),
        str(user_id),
        "none",
        str(at),
        str(ANNOUNCE_SECONDS),
        str(KEY_TTL_SECONDS),
        str(PRESENCE_SECONDS),
    )
    decoded = _decode(outcome)
    if not decoded:
        return
    if accounts is not None:
        _publish_outcome(accounts, decoded, at)
        return
    # presence.py: teammate departed — notify active team members so any badge clears immediately.
    msg = "team:presence:%s:none:%s" % (user_id, at)
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    for username in TeamMember.objects.filter(team_id=team_id, status=TeamMember.STATUS_ACTIVE).values_list(
        "user__username", flat=True
    ):
        ps.publish(username, msg)


def set_presence_hidden(accounts, hidden):
    """Update TeamMember.presence_hidden for the caller and clear any live presence immediately when hidden."""
    hidden = bool(hidden)
    TeamMember.objects.filter(pk=accounts.seat.pk).update(presence_hidden=hidden)
    accounts.seat.presence_hidden = hidden
    if hidden:
        clear_presence(accounts.team_id, accounts.user_id, accounts=accounts)
    return hidden
