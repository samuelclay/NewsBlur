"""What AI matching (apps/relevance/matching.py) keeps for a profile, named by the profile's document so a hand over
that moves the document to the team's new owner moves it all with it (apps/relevance/handover.py), and a reset, which
replaces the profile's interests with none, leaves nothing that is read again (apps/relevance/reset.py forgets it).

The hot sites. RLVh:<profile id> (apps/relevance/models.py hot_sites_key) is a sorted set of the sites a list in
relevance order ranked by the profile was opened with, each scored with when it last was (apps/relevance/order.py
writes it as the list's snapshot, and only for a profile with interests). A site is hot while it was opened in the
last HOT_DAYS, and only a hot site's stories are asked about: the stories of a site nobody ranks by relevance cost no
credits. A member is kept HOT_SITES_KEPT_DAYS from its last opening, as long as anything asked while it was hot is
kept, so the set lists every site the profile has answers for.

The answers. RLVt:<profile id>:<feed id> (verdicts_key) is a hash of what matching answered about one site's stories,
field "<interest token>:<story hash>", MATCH for a match and MISS for a miss, by the interest's token, which a new
description replaces (apps/relevance/models.py MRelevanceInterest.token), so what was asked about an old description
is never read again. A hash lives as long as its stories can stay unread for the profile's account, from its first
answer, as the scorer keeps a site's scores (apps/relevance/scorer.py score_days), and is never lengthened.

Claims. Before a request asks about a story, the fields it lacks are claimed in one step on the server for that run
(CLAIM_SCRIPT): a story whose fields another run holds is left to it, so two requests that meet one story, a fetch's
and an opening's or two openings', ask it once. A claim holds "?<Unix time>|<run>" until the run writes the answer or
gives it back, and one older than CLAIM_SECONDS was left by a run that stopped, which the next run takes over. An
answer is kept only over its own run's claim (WRITE_SCRIPT), so one that arrives after its hash ended or was reset,
or after another run took the field over, is dropped. A story
a request didn't answer, because it failed, timed out or answered for some stories only, is given back, never kept as
a miss, and asked again later."""

import time

from apps.relevance.models import hot_sites_key, relevance_redis, verdicts_key
from apps.relevance.scorer import SCORE_DAYS_CAP
from apps.team.accounts import feed_id_of

# verdicts.py: how recently a list ranked by a profile must have been opened with a site for its stories to be asked
# about.
HOT_DAYS = 14
# verdicts.py: how long a site stays in a profile's hot sites from its last opening: while it is hot, and as long after
# as an answer asked then can be kept.
HOT_SITES_KEPT_DAYS = HOT_DAYS + SCORE_DAYS_CAP
DAY_SECONDS = 24 * 60 * 60

MATCH = "1"
MISS = "0"
# verdicts.py: how old a claim is when the run that made it is taken as stopped: far longer than any request and its
# retry take (apps/analyzer/jev.py REQUEST_TIMEOUT), and longer than a matching task may run.
CLAIM_SECONDS = 5 * 60

# verdicts.py: claim, for one run, the fields of each story it lacks. KEYS[i] is the answers' hash of story i. ARGV[1]
# is now, ARGV[2] the claim to write, ARGV[3] CLAIM_SECONDS, then for each story the lifetime its hash takes when it
# has none, how many fields, and the fields. A story is claimed whole, all its fields at once, when none of them holds
# an answer or a claim younger than ARGV[3]; any other story is left to whoever answered or holds it. Returns the
# places of the stories claimed, counted from 1.
CLAIM_SCRIPT = """
local now, claim, stale = tonumber(ARGV[1]), ARGV[2], tonumber(ARGV[3])
local claimed = {}
local at = 4
for story = 1, #KEYS do
  local lifetime, count = ARGV[at], tonumber(ARGV[at + 1])
  local fields = {}
  for place = at + 2, at + 1 + count do
    fields[#fields + 1] = ARGV[place]
  end
  at = at + 2 + count
  local free = true
  for _, value in ipairs(redis.call('HMGET', KEYS[story], unpack(fields))) do
    if value then
      local claimed_at = tonumber(string.match(value, '^%?(%d+)|'))
      if not claimed_at or claimed_at > now - stale then
        free = false
      end
    end
  end
  if free then
    for _, field in ipairs(fields) do
      redis.call('HSET', KEYS[story], field, claim)
    end
    redis.call('EXPIRE', KEYS[story], lifetime, 'NX')
    claimed[#claimed + 1] = story
  end
end
return claimed
"""
# verdicts.py: keep one run's answers. KEYS[i] is a hash, ARGV[1] the run's claim, then for each key how many fields
# and each field and its answer. A field is written only while it still holds that claim, which the claim gave its hash
# a lifetime with, so a hash that ended or was deleted meanwhile is never made again without one. Returns the fields
# written.
WRITE_SCRIPT = """
local written = {}
local at = 2
for key = 1, #KEYS do
  local count = tonumber(ARGV[at])
  for place = at + 1, at + 2 * count - 1, 2 do
    if redis.call('HGET', KEYS[key], ARGV[place]) == ARGV[1] then
      redis.call('HSET', KEYS[key], ARGV[place], ARGV[place + 1])
      written[#written + 1] = ARGV[place]
    end
  end
  at = at + 1 + 2 * count
end
return written
"""
# verdicts.py: give back the fields one run claimed and didn't answer. KEYS[i] is a hash, ARGV[1] the run's claim, then
# for each key how many fields and the fields. A field goes only while it still holds that claim.
RELEASE_SCRIPT = """
local at = 2
for key = 1, #KEYS do
  local count = tonumber(ARGV[at])
  for place = at + 1, at + count do
    if redis.call('HGET', KEYS[key], ARGV[place]) == ARGV[1] then
      redis.call('HDEL', KEYS[key], ARGV[place])
    end
  end
  at = at + 1 + count
end
return 0
"""


def verdict_field(token, story_hash):
    return "%s:%s" % (token, story_hash)


def read_verdicts(learned, story_hashes):
    """{story hash: {interest token: 1 for a match or 0 for a miss}} of what was answered for the counting interests of
    learned (apps/relevance/learned.py LearnedProfile) about these stories, one HMGET a site in one round trip. A
    story nothing was answered for is left out, and so is a claim. Nothing is asked of a profile without interests.
    """
    if not learned.interests or not story_hashes:
        return {}
    by_site = {}
    for story_hash in sorted(set(story_hashes)):
        by_site.setdefault(feed_id_of(story_hash), []).append(story_hash)
    tokens = [interest.token for interest in learned.interests]
    pipeline = relevance_redis().pipeline(transaction=False)
    asked = []
    for feed_id, site_story_hashes in sorted(by_site.items()):
        fields = [(token, story_hash) for story_hash in site_story_hashes for token in tokens]
        asked.append(fields)
        pipeline.hmget(verdicts_key(learned.profile_id, feed_id), [verdict_field(*field) for field in fields])
    answered = {}
    for fields, values in zip(asked, pipeline.execute()):
        for (token, story_hash), value in zip(fields, values):
            if value in (MATCH, MISS):
                answered.setdefault(story_hash, {})[token] = int(value)
    return answered


def note_hot_sites(pipeline, profile_id, feed_ids, now):
    """Into a pipeline: these sites hot for the profile document from now, and those not opened for
    HOT_SITES_KEPT_DAYS let go, the set kept that long from this opening."""
    key = hot_sites_key(profile_id)
    pipeline.zadd(key, {feed_id: now for feed_id in feed_ids})
    pipeline.zremrangebyscore(key, "-inf", now - HOT_SITES_KEPT_DAYS * DAY_SECONDS)
    pipeline.expire(key, HOT_SITES_KEPT_DAYS * DAY_SECONDS)


def hot_sites(profile_id, feed_ids, now=None):
    """The ones of these sites hot for the profile document now, in one ZMSCORE."""
    feed_ids = sorted(set(feed_ids))
    if not feed_ids:
        return set()
    since = (time.time() if now is None else now) - HOT_DAYS * DAY_SECONDS
    opened = relevance_redis().zmscore(hot_sites_key(profile_id), feed_ids)
    return {feed_id for feed_id, when in zip(feed_ids, opened) if when is not None and when >= since}


def claim(profile_id, wanted, lifetimes, run, now=None):
    """The story hashes of wanted, {story hash: [interest tokens to ask]}, this run claims (CLAIM_SCRIPT), in one step,
    each story's hash given lifetimes[feed id] seconds when it has none yet. The claim is "?<now>|<run>"."""
    if not wanted:
        return []
    now = int(time.time() if now is None else now)
    stories = sorted(wanted)
    args = [now, claim_value(run, now), CLAIM_SECONDS]
    for story_hash in stories:
        tokens = wanted[story_hash]
        args.extend([lifetimes[feed_id_of(story_hash)], len(tokens)])
        args.extend(verdict_field(token, story_hash) for token in tokens)
    keys = [verdicts_key(profile_id, feed_id_of(story_hash)) for story_hash in stories]
    places = relevance_redis().eval(CLAIM_SCRIPT, len(keys), *keys, *args)
    return [stories[place - 1] for place in places]


def claim_value(run, now):
    return "?%s|%s" % (int(now), run)


def write_answers(profile_id, answers, run_claim):
    """Keep answers, {story hash: {interest token: True for a match}}, each field only while it still holds this run's
    claim (WRITE_SCRIPT), in one step. A hash that ended, or was deleted by a reset, while the request was out holds no
    claim, so an answer arriving late is dropped rather than made into a hash that would never end, and a field another
    run took over keeps that run's. Returns the story hashes all of whose answers were kept."""
    if not answers:
        return set()
    by_site = {}
    for story_hash, matched in answers.items():
        fields = by_site.setdefault(feed_id_of(story_hash), {})
        for token, match in matched.items():
            fields[verdict_field(token, story_hash)] = MATCH if match else MISS
    keys, args = [], [run_claim]
    for feed_id, fields in sorted(by_site.items()):
        keys.append(verdicts_key(profile_id, feed_id))
        args.append(len(fields))
        for field, value in sorted(fields.items()):
            args.extend([field, value])
    written = set(relevance_redis().eval(WRITE_SCRIPT, len(keys), *keys, *args))
    return {
        story_hash
        for story_hash, matched in answers.items()
        if all(verdict_field(token, story_hash) in written for token in matched)
    }


def release(profile_id, claimed, run_claim):
    """Give back what this run claimed and didn't answer, claimed {story hash: [interest tokens]}, while it still
    holds its claim (RELEASE_SCRIPT), in one step."""
    if not claimed:
        return
    by_site = {}
    for story_hash, tokens in claimed.items():
        by_site.setdefault(feed_id_of(story_hash), []).extend(
            verdict_field(token, story_hash) for token in tokens
        )
    keys, args = [], [run_claim]
    for feed_id, fields in sorted(by_site.items()):
        keys.append(verdicts_key(profile_id, feed_id))
        args.extend([len(fields), *fields])
    relevance_redis().eval(RELEASE_SCRIPT, len(keys), *keys, *args)
