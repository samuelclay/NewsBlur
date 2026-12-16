"""Duplicate story clustering for team alerts (Step 19: Alerts and delivery).

When Team.dedup_alerts is enabled (ON by default when None), duplicate stories arriving across multiple feeds or
republished within a 6-hour window alert only once:
- Checks NewsBlur's existing story cluster index (apps/clustering/models.py, Redis key sCL:<story_hash>) in the same
  atomic Lua script when a cluster already links the story.
- Also derives a canonical URL fingerprint (stripping UTM/tracking params) and normalized title fingerprint (for
  titles of at least MIN_TITLE_CHARS characters) so fast-arriving syndications collapse even before background
  clustering finishes.
- Uses a single atomic Lua script on REDIS_STORY_HASH_POOL so concurrent feed fetches never double-alert and each
  story adds only one pipeline round trip regardless of team size."""

import hashlib
import html
import re
import urllib.parse

import redis
from django.conf import settings

DEDUP_WINDOW_SECONDS = 6 * 60 * 60
MIN_TITLE_CHARS = 12
TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "utm_id",
    "fbclid",
    "gclid",
    "mc_cid",
    "mc_eid",
    "ref",
    "ref_src",
    "source",
}
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

# alert_dedup.py: atomic check-and-claim across NewsBlur's sCL:<story_hash> cluster pointer (KEYS[1], if non-empty)
# and the precomputed URL/title/cluster dedup keys (KEYS[2..]). Returns 1 if this story is the first in its duplicate
# group (or the same story_hash re-checking), or 0 if another story already claimed one of its fingerprints.
CLAIM_DEDUP_SCRIPT = """
local story_hash = ARGV[1]
local ttl = tonumber(ARGV[2])
local prefix = ARGV[3]
local keys = {}
if KEYS[1] and KEYS[1] ~= '' then
    local cid = redis.call('GET', KEYS[1])
    if cid and cid ~= '' then
        keys[#keys + 1] = prefix .. 'c:' .. cid
    end
end
for i = 2, #KEYS do
    keys[#keys + 1] = KEYS[i]
end
if #keys == 0 then
    return 1
end
for i = 1, #keys do
    local owner = redis.call('GET', keys[i])
    if owner and owner ~= '' and owner ~= story_hash then
        return 0
    end
end
for i = 1, #keys do
    redis.call('SET', keys[i], story_hash, 'EX', ttl, 'NX')
end
return 1
"""


def dedup_enabled(team):
    """Duplicate alert collapsing is ON by default (None -> True) unless explicitly disabled."""
    return team is not None and team.dedup_alerts is not False


def normalized_title_key(title):
    """Lowercased alphanumeric fingerprint of a story title, or None if too short to safely dedup."""
    clean = html.unescape(title or "").strip().lower()
    collapsed = _NON_ALNUM.sub(" ", clean).strip()
    if len(collapsed) < MIN_TITLE_CHARS:
        return None
    return "t:" + hashlib.sha256(collapsed.encode("utf-8")).hexdigest()[:24]


def canonical_url_key(url):
    """Normalized URL fingerprint stripping tracking query params and fragments, or None if empty."""
    raw = (url or "").strip()
    if not raw or "://" not in raw:
        return None
    try:
        parts = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    host = (parts.hostname or "").lower().removeprefix("www.")
    if not host:
        return None
    path = (parts.path or "/").rstrip("/") or "/"
    kept_query = sorted(
        (k, v)
        for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS
    )
    canonical = "%s%s%s" % (
        host,
        path,
        ("?" + urllib.parse.urlencode(kept_query)) if kept_query else "",
    )
    return "u:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]


def dedup_keys_for_story(story):
    """Return precomputed dedup fingerprints (explicit cluster_id, canonical URL, normalized title) for story."""
    if isinstance(story, dict):
        title = story.get("story_title") or ""
        url = story.get("story_permalink") or ""
        explicit_cid = story.get("cluster_id") or story.get("story_cluster_id")
    else:
        title = getattr(story, "story_title", "") or ""
        url = getattr(story, "story_permalink", "") or ""
        explicit_cid = None

    keys = []
    if explicit_cid:
        keys.append("c:%s" % explicit_cid)
    uk = canonical_url_key(url)
    if uk:
        keys.append(uk)
    tk = normalized_title_key(title)
    if tk:
        keys.append(tk)
    return keys


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _redis_prefix(team_id, scope):
    return "team:alert_dedup:%s:%s:" % (team_id, scope)


def claim_alert_dedup(team_id, story, scope="rule", ttl=DEDUP_WINDOW_SECONDS):
    """Atomically claim the story's duplicate fingerprints (including NewsBlur's sCL:<story_hash> cluster) for
    (team_id, scope) in a single Redis pipeline round trip.
    Returns True if this is the first story in its cluster/duplicate group (proceed to alert), or False if another
    story with the same cluster, canonical URL, or normalized title already alerted within the 6-hour window.
    """
    if isinstance(story, dict):
        story_hash = story.get("story_hash") or ""
    else:
        story_hash = getattr(story, "story_hash", "") or ""
    fps = dedup_keys_for_story(story)
    if not story_hash and not fps:
        return True
    prefix = _redis_prefix(team_id, scope)
    cluster_ptr = ("sCL:%s" % story_hash) if story_hash else ""
    keys = [cluster_ptr] + [prefix + fp for fp in fps]
    r = _redis()
    pipe = r.pipeline(transaction=False)
    r.register_script(CLAIM_DEDUP_SCRIPT)(
        keys=keys,
        args=[story_hash or "1", int(ttl), prefix],
        client=pipe,
    )
    res = pipe.execute()
    return bool(int(res[0])) if res else True
