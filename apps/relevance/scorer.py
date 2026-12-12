"""The scorer: the tier of each story for a relevance profile, from Highly relevant (+2) to Not at all relevant (-2),
with the score before the cuts and the reasons, and the cache that keeps them.

score_stories(key, stories) decides each story by these rules, the strongest first:

1. A press on the story itself (apps/relevance/models.py MRelevanceFeedback): More like this is Highly relevant and
   Less like this Not at all relevant, whatever else the story is, so a story training hides that someone pressed
   More on is Highly relevant, and Less beats a story level like.
2. The story's own training (apps/relevance/training.py), read as the story views read it: liked on its title, author,
   a tag, its text, its URL or by an AI filter's cached verdict is Highly relevant, and disliked or hidden Not at all
   relevant, scored and returned like every other story. Training of a whole site sets no tier: it is one of the site
   habits the site's affinity is learned from (apps/relevance/builder.py), so on its own it reaches Likely relevant at
   most.
3. Otherwise the score. Each part the profile can measure the story by is a value between -1 and 1 counted with its
   weight, and the sum is divided by the weights of the parts present, held between -1 and 1, rounded to SCORE_PLACES
   and cut into tiers (tier_for). The parts:
   - similarity, tanh(z / SIMILARITY_SCALE) of the story's calibrated similarity z to what the profile learned
     (apps/relevance/learned.py), when the profile has similarity and the story has an embedding;
   - interests (interest_part), once AI matching answered anything about the story for the profile's interests
     (apps/relevance/matching.py): the interests it matched, each its direction times its weight, twice for one set
     by hand, or 0 when it matched none;
   - the site's affinity, once the profile has been built: its learned value, or 0 for a site with none.
   A story with no part that carries anything, from a profile that learned nothing or with no embedding on a site
   without an affinity, is Neutral with the reason REASON_NOTHING. A story with interests not answered yet whose tier
   the answers could change, with every one of them matched one way or the other, carries REASON_UNPLACED, which is
   what AI matching asks about; one its training places, or whose tier no answer can change, is never asked about.

The training is the profile's own: a person's own profile is scored with their own training, and a team's with the
team's, kept on its owner's account (the owner's training on each team site and on the team folders that hold it, and
none of anyone's global training), the training the story views score team sites with (apps/team/accounts.py
classifier_contexts). The stories given must be on sites the profile ranks (apps/relevance/access.py
relevance_profile_for), and any other is left out of the answer.

Reasons are short codes, the one that decided the tier first and the rest by how much they counted:
- V+, V-: More like this or Less like this was pressed on the story.
- T+<kind>, T-<kind>: the story's own training likes or dislikes it, by its title, title_regex, author, author_regex,
  tags, text, text_regex, url or url_regex (apps/relevance/training.py STORY_KINDS); H-<kind>: a Hide.
- A+, A-: an AI filter's cached verdict, a Focus filter that matched or a hidden filter that matched.
- S+<n>, S-<n>: similar to what the profile likes, nearest its positive centroid n, or to what it doesn't, nearest its
  negative centroid n (the examples of each centroid are on the profile, apps/relevance/models.py
  MRelevanceExample.centroid); S+ or S- alone when the profile has no centroid of that sign.
- F+, F-: the site's affinity lifts or lowers it.
- I:<interest id>: it matches that interest of the profile's; I0: AI matching was answered for it and it matches none;
  I?: AI matching hasn't been answered for it yet and its answer can change its tier.
- N: nothing to go on.
- M<amount>@<story hash>: a More or Less press on that story, made in a list in relevance order, nudged this similar
  one by amount ten thousandths of a score (apps/relevance/moves.py), written into its kept score ahead of the other
  reasons. A kept score with nudges keeps its score without them and is cut into its tier with all of them together,
  at most NUDGE_LIMIT, until it is computed again, which no nudge survives.

The cache. Each profile keeps the scores of each site's stories in a hash, RLV:<account>:<scope>:<feed id>
(apps/relevance/models.py scores_key), by story hash, each "tier|score|reasons|revision": the tier and score without
any press, the reasons comma separated, and the profile's revision they were computed under. Presses are read fresh on
every call and put on top, so a press, its switch and its clearing count at once and never leave a kept score behind.
score_stories reads every site's kept scores in one round trip, computes only the stories with none, and keeps those
in one more. A story kept under an older revision is still answered, marked stale, for the background work that
rescores lists, rather than computed again in the caller's time. A change to the training a kept score was decided by
forgets it (apps/relevance/forgetting.py), so the next ask computes it again, and a scoring that read the training
before the change keeps nothing it computed from it: each forgetting gives the sites it forgets, or every site, a new
score generation (RLVv:<account>:<scope>, apps/relevance/models.py score_generations_key), which a scoring reads in
the round trip that reads the kept scores, before the learned profile and any training, and its keep, one script
atomic on the server, keeps a site's scores only while that site's generation and every site's are still the ones it
read. What it computed is answered all the same. A story whose embedding isn't ready yet, on a site
indexed for discovery, is scored without its similarity, marked pending and not kept, so the next ask scores it whole;
a story on a site with no embeddings at all is scored on what there is and kept. A site's hash lives as long as its
stories can stay unread for the profile's account (score_days), from its first score: it is never lengthened, so a
busy site's hash holds at most one window of stories and then starts again, and every write gives it that lifetime
when it has none, in the same transaction. The set RLVk:<account>:<scope>
(scored_sites_key) lists the sites a profile has scores for, kept SCORE_DAYS_CAP days from its last write, so a
profile's scores are found and forgotten (forget_scores) without searching the keyspace.

What one call costs, for an account without a team or scoped training (a team's adds its seat lookup and the team's
folders): one SQL query for the account; one Redis round trip reading the kept scores and their sites' score
generations; one Mongo find of the profile's revision (and one of the profile the first time a process sees that
revision); one Mongo find of the presses. Only
when a story has no kept score: one SQL query of the account's subscriptions to the sites, the training's own queries
(six classifier finds when a site is trained, and for AI filters the story views' count, prompts and verdict reads),
one SQL query of which sites are indexed and one Elasticsearch request for the missing embeddings when the profile
has similarity, waited for at most apps/relevance/vectors.py REQUEST_WAIT_SECONDS, one Redis round trip reading what AI
matching answered when the profile has interests (apps/relevance/verdicts.py), and one Redis round trip keeping the new
scores. Nothing here asks a model anything: AI matching asks, in tasks, and the scores it changes are computed again.

A list opened in relevance order (apps/relevance/order.py) asks score_list instead, which reads every kept score the
same way and computes at most as many missing ones as the request can afford, leaving the rest Neutral for now.

Many profiles scoring the same stories of one site, as a fetch's new stories are (apps/relevance/fetched.py), share a
SiteBatch: the trained accounts' training on the site is read for all of them with six finds, and the stories'
embeddings with one request, in place of the finds and the request each profile would make. Their score generations
are read together, before any of that training, in the round trip that reads the first profile's kept scores, and
each profile keeps against those, so a training change made while the batch runs keeps nothing computed from the
training read before it. score_stories answers the same with it as without."""

import math
import re
import uuid
from collections import defaultdict, namedtuple

import numpy as np
from django.conf import settings
from django.contrib.auth.models import User

from apps.analyzer.models import ClassifierContext
from apps.reader.models import UserSubscription
from apps.relevance import vectors
from apps.relevance.access import has_relevance
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    PRESS_LESS,
    PRESS_MORE,
    MRelevanceFeedback,
    is_team_scope,
    relevance_redis,
    score_generations_key,
    scored_sites_key,
    scores_key,
    team_id_of_scope,
)
from apps.relevance.training import (
    AI_FILTER_KIND,
    UNTRAINED,
    site_classifiers,
    story_training,
    with_site_classifiers,
)
from apps.rss_feeds.models import Feed
from apps.team.accounts import feed_id_of, site_accounts

HIGHLY_RELEVANT = 2
LIKELY_RELEVANT = 1
NEUTRAL = 0
LESS_RELEVANT = -1
NOT_RELEVANT = -2

# scorer.py: a press on the story itself puts it in the top or the bottom tier, whatever its training or score says.
PRESS_TIERS = {PRESS_MORE: HIGHLY_RELEVANT, PRESS_LESS: NOT_RELEVANT}
# scorer.py: a story its own training likes is Highly relevant, and one its own training dislikes or hides Not at all
# relevant, whatever its score.
TRAINED_LIKE_TIER = HIGHLY_RELEVANT
TRAINED_DISLIKE_TIER = NOT_RELEVANT

# scorer.py: how much each part of the score counts when it is present: similarity to what the profile learned half,
# the interests a story matches a little over a third, and its site's affinity the rest. A part that is absent leaves
# its weight out, so the parts present always share the whole.
SIMILARITY_WEIGHT = 0.5
INTEREST_WEIGHT = 0.35
AFFINITY_WEIGHT = 0.15
# scorer.py: similarity's part is tanh(z / SIMILARITY_SCALE) of the calibrated similarity z, so a story two spreads
# closer than the profile's typical story counts about 0.76, and the part never passes 1 either way.
SIMILARITY_SCALE = 2.0

# scorer.py: the cuts on the score. At or above HIGHLY_RELEVANT_CUT is Highly relevant, at or above
# LIKELY_RELEVANT_CUT Likely relevant, above LESS_RELEVANT_CUT Neutral, above NOT_RELEVANT_CUT Less relevant, and
# anything lower Not at all relevant: a score exactly on a cut goes to the tier further from Neutral, either way.
HIGHLY_RELEVANT_CUT = 0.55
LIKELY_RELEVANT_CUT = 0.2
LESS_RELEVANT_CUT = -0.2
NOT_RELEVANT_CUT = -0.55
# scorer.py: the score is rounded to this many places before it is cut, so a kept score cuts the same as a fresh one.
SCORE_PLACES = 4

# scorer.py: what a More or Less press made in a list in relevance order does to the unread stories like the pressed
# one below the reader (apps/relevance/moves.py). A story whose embedding's cosine similarity to the pressed story's is
# at least NUDGE_SIMILARITY_CUT is nudged in the press's direction: its tier is cut as if its score moved by
# NUDGE_LIMIT at NUDGE_FULL_SIMILARITY and above, and in proportion between the two. NUDGE_LIMIT is the most all the
# nudges on one story count together, so two presses never move a story further than one press can, and it is under
# the width of Likely relevant, so a nudge moves a story one tier at most. The embeddings are text-embedding-3-small
# cut to 256 dimensions (apps/search/models.py DiscoverStory), on which two news stories about different things
# usually sit below 0.4 and two about the same event above 0.6: the cut sits between, and the full nudge is kept for
# a story that is all but the same one. Starting values, measured with the cuts before launch.
NUDGE_SIMILARITY_CUT = 0.5
NUDGE_FULL_SIMILARITY = 0.8
NUDGE_LIMIT = 0.35
# scorer.py: the most stories one press nudges, the most similar first, which bounds what it moves and keeps the list
# of moved stories it answers whole.
NUDGE_STORIES_CAP = 100
# scorer.py: a nudge is kept in a story's reasons as "M<signed amount in ten thousandths>@<pressed story hash>", one for
# each press that nudged the story, ahead of the other reasons, while its score stays the score without them.
NUDGE_REASON = "M"
NUDGE_CODE = re.compile(r"^M([+-]\d+)@(.+)$")

# scorer.py: the most days a site's scores are kept, however long its stories can stay unread.
SCORE_DAYS_CAP = 30
DAY_SECONDS = 24 * 60 * 60

# scorer.py: the field of a profile's score generations (apps/relevance/models.py score_generations_key) that
# forgetting every site at once replaces. Every other field is a site's feed id.
EVERY_SITE = "*"
# scorer.py: how long a profile's score generations are kept after its last forgetting. Far longer than any scoring
# takes from reading them to keeping what it computed (a fetch's scoring ends within 90 seconds, a list's within its
# request), so a generation never ends under a scoring that read the one before it and keeps after it.
GENERATION_SECONDS = DAY_SECONDS
# scorer.py: keep a scoring's new scores (_keep). KEYS[1] is the profile's score generations, KEYS[2] its set of sites
# with scores, and each later key a site's hash of scores. ARGV[1] is the set's lifetime, ARGV[2] the field of every
# site's generation and ARGV[3] that generation as the scoring read it ("" for none); then for each site, in the order
# of its key, its feed id, its generation as read, its hash's lifetime, how many scores, and each story hash and value.
# Nothing is kept when every site's generation has changed, and a site's scores only while its own is the one read.
# Returns the feed ids kept.
KEEP_SCRIPT = """
local kept = {}
if (redis.call('HGET', KEYS[1], ARGV[2]) or '') ~= ARGV[3] then
  return kept
end
local at = 4
for site = 3, #KEYS do
  local feed_id, generation, lifetime = ARGV[at], ARGV[at + 1], ARGV[at + 2]
  local count = tonumber(ARGV[at + 3])
  at = at + 4
  if (redis.call('HGET', KEYS[1], feed_id) or '') == generation then
    for place = at, at + 2 * count - 1, 2 do
      redis.call('HSET', KEYS[site], ARGV[place], ARGV[place + 1])
    end
    redis.call('EXPIRE', KEYS[site], lifetime, 'NX')
    kept[#kept + 1] = feed_id
  end
  at = at + 2 * count
end
if #kept > 0 then
  redis.call('SADD', KEYS[2], unpack(kept))
  redis.call('EXPIRE', KEYS[2], ARGV[1])
end
return kept
"""

REASON_MORE = "V+"
REASON_LESS = "V-"
REASON_NOTHING = "N"
# scorer.py: an interest the story matched, "I:<interest id>", one for each, the heaviest first; none of the interests
# matched, once something about the story was answered; and a story AI matching should ask about (_decide).
REASON_INTEREST = "I:"
REASON_NO_INTEREST = "I0"
REASON_UNPLACED = "I?"

# scorer.py: the interest weight (apps/relevance/learned.py interest_weight) one match needs to count fully: one learned
# interest of strength 3, or one set by hand of strength 2 or more. A weaker match counts in proportion, and matches
# together add up, held between -1 and 1.
INTEREST_FULL_WEIGHT = 3
# scorer.py: the interests part of a story's score (interest_part): its value, its reasons, whether anything was
# answered so that it counts, and the least and the most its value can be once every interest is answered.
InterestPart = namedtuple("InterestPart", ["value", "reasons", "answered", "low", "high"])

# scorer.py: what score_stories answers for each story. tier is +2 to -2; score the score before the cuts, between -1
# and 1, without presses or training; reasons the codes, the deciding one first; revision the profile's revision it
# was computed under; stale whether that differs from the profile's revision now, which is one built since or a
# profile made again; cached whether it came from the cache; pending whether it was scored without its embedding, which isn't ready yet, and so was not kept.
StoryScore = namedtuple("StoryScore", ["tier", "score", "reasons", "revision", "stale", "cached", "pending"])


def score_stories(key, stories, batch=None, learned_into=None, recompute=False):
    """{story hash: StoryScore} of these stories for the profile key (apps/relevance/access.py RelevanceProfileKey),
    as the module docstring lays out. stories are dicts as apps/rss_feeds/models.py Feed.format_stories makes them,
    with story_content for text training. A story on a site the profile doesn't rank is left out, and so is every
    story when the profile's account has no relevance, or a team's profile isn't its account's own team's. batch is a
    SiteBatch of these stories that other profiles share, or None. learned_into, a dict, is given what the profile
    has learned (apps/relevance/learned.py LearnedProfile) under key once it is read. recompute computes and keeps
    every story whatever is kept for it, as AI matching does with stories it has answers for
    (apps/relevance/matching.py)."""
    return _scored(key, stories, batch=batch, learned_into=learned_into, recompute=recompute)[0]


def score_list(
    key,
    stories,
    load,
    limit,
    account=None,
    wait=vectors.REQUEST_WAIT_SECONDS,
    keep=True,
    learned_into=None,
):
    """score_stories for a list opened in relevance order (apps/relevance/order.py), whose stories may be many more
    than a request can compute: ({story hash: StoryScore}, [story hashes left unscored]). stories are dicts holding
    only story_hash and story_feed_id, in the order their scores should be computed in. Every kept score is read, in
    the one round trip score_stories reads them in. Of the stories without one, the first limit are loaded,
    load(story hashes) giving them as Feed.format_stories makes them, and computed and kept as score_stories computes
    them; a story load doesn't give, which is gone, is left out. The rest are answered Neutral with REASON_NOTHING and
    pending, since nothing scored them, and listed as left, for the background ranking. The presses on every story go
    on top, those left included. account is the User the profile is kept on when the caller holds it already, which
    saves reading it again. wait is how long one embeddings request may wait, a person's wait unless the caller is a
    task (apps/relevance/vectors.py), and keep false computes without keeping anything, for measuring. learned_into
    as score_stories takes it."""
    return _scored(
        key,
        stories,
        load=load,
        limit=limit,
        account=account,
        wait=wait,
        keep=keep,
        learned_into=learned_into,
    )


def _scored(
    key,
    stories,
    batch=None,
    load=None,
    limit=None,
    account=None,
    wait=vectors.REQUEST_WAIT_SECONDS,
    keep=True,
    learned_into=None,
    recompute=False,
):
    """score_stories, and with load score_list: (answer, left)."""
    stories = {story["story_hash"]: story for story in stories if story.get("story_hash")}
    if not stories:
        return {}, []
    if account is None or account.pk != key.account_id:
        account = User.objects.select_related("profile").filter(pk=key.account_id).first()
    if not account or not has_relevance(account):
        return {}, []
    accounts = site_accounts(account)
    stories = {
        story_hash: story
        for story_hash, story in stories.items()
        if ranks_site(key, accounts, story["story_feed_id"])
    }
    if not stories:
        return {}, []

    # scorer.py: the score generations, read with the kept scores, come before the learned profile, so scores
    # computed from a profile read before a forgetting are never kept after it.
    generations = {}
    kept = _kept_scores(key, stories, generations, batch=batch)
    if recompute:
        kept = {}
    learned = learned_profile(key)
    if learned_into is not None:
        learned_into[key] = learned
    scores = {
        story_hash: entry._replace(stale=entry.revision != learned.revision)
        for story_hash, entry in kept.items()
    }
    missing = [story for story_hash, story in stories.items() if story_hash not in scores]
    left = []
    if load is not None and missing:
        left = [story["story_hash"] for story in missing[limit:]]
        asked = {story["story_hash"] for story in missing[:limit]}
        missing = [story for story in load(sorted(asked)) if story["story_hash"] in asked] if asked else []
        for story_hash in asked - {story["story_hash"] for story in missing}:
            del stories[story_hash]
        unscored = StoryScore(
            tier=NEUTRAL,
            score=0.0,
            reasons=(REASON_NOTHING,),
            revision=learned.revision,
            stale=False,
            cached=False,
            pending=True,
        )
        scores.update((story_hash, unscored) for story_hash in left)
    if missing:
        computed, days = _compute(key, account, accounts, learned, missing, batch, wait)
        if keep:
            _keep(key, stories, computed, days, generations)
        scores.update(computed)
    presses = _presses(key, sorted(stories))
    answer = {story_hash: _with_press(entry, presses.get(story_hash)) for story_hash, entry in scores.items()}
    return answer, left


def ranks_site(key, accounts, feed_id):
    """Whether the profile key ranks this site, for the account it is kept on (apps/team/accounts.py SiteAccounts):
    a person's own profile every site but the team sites they see, and a team's the sites in its folders, while its
    account owns that team."""
    if is_team_scope(key.scope):
        return (
            accounts.team_id == team_id_of_scope(key.scope)
            and accounts.is_owner
            and accounts.is_team_site(feed_id)
        )
    return not accounts.is_team_site(feed_id)


def tier_for(score):
    """The tier a score falls in, by the cuts."""
    if score >= HIGHLY_RELEVANT_CUT:
        return HIGHLY_RELEVANT
    if score >= LIKELY_RELEVANT_CUT:
        return LIKELY_RELEVANT
    if score > LESS_RELEVANT_CUT:
        return NEUTRAL
    if score > NOT_RELEVANT_CUT:
        return LESS_RELEVANT
    return NOT_RELEVANT


def score_days(account, auto_mark_read_days=None):
    """How many days a site's scores are kept for a profile kept on account: as long as the site's stories can stay
    unread, the site's own auto mark read days when it has them, or else the account's unread window, at most
    SCORE_DAYS_CAP. A folder's auto mark read setting only shortens how long its stories stay unread, so a site whose
    folder has one keeps its scores a little past their use, within the cap."""
    days = auto_mark_read_days or account.profile.days_of_unread or settings.DAYS_OF_UNREAD
    return max(1, min(SCORE_DAYS_CAP, days))


def interest_part(learned, verdicts):
    """The interests part of a story's score (InterestPart) from what AI matching answered for the profile's counting
    interests about it, verdicts {interest token: 1 for a match, 0 for a miss} (apps/relevance/verdicts.py), or None
    for a profile without interests. Its value is the matched interests' directions times their weights
    (apps/relevance/learned.py interest_weight) over INTEREST_FULL_WEIGHT, held between -1 and 1; it counts in the
    score, with INTEREST_WEIGHT, once anything about the story was answered, a miss counting as 0, and is left out,
    with its weight, while nothing was. low and high are the least and the most it can be once every interest not
    answered yet is."""
    if not learned.interests:
        return None
    verdicts = verdicts or {}
    matched = [interest for interest in learned.interests if verdicts.get(interest.token) == 1]
    unknown = [interest for interest in learned.interests if interest.token not in verdicts]
    total = sum(interest.direction * interest.weight for interest in matched)
    reasons = tuple(
        REASON_INTEREST + interest.interest_id
        for interest in sorted(matched, key=lambda interest: (-interest.weight, interest.interest_id))
    )
    return InterestPart(
        value=_interest_value(total),
        reasons=reasons or (REASON_NO_INTEREST,),
        answered=len(unknown) < len(learned.interests),
        low=_interest_value(total + sum(i.direction * i.weight for i in unknown if i.direction < 0)),
        high=_interest_value(total + sum(i.direction * i.weight for i in unknown if i.direction > 0)),
    )


def _interest_value(total):
    return max(-1.0, min(1.0, total / INTEREST_FULL_WEIGHT))


def forget_scores(key, feed_ids=None, story_hashes=None, also=None):
    """Forget the profile key's kept scores of these sites, or of every site it has scores for when feed_ids is None,
    so the next ask scores their stories again. One Redis round trip for named sites, two for all of them. Returns
    how many sites' scores were kept. With story_hashes, only those stories' scores are forgotten, each from its own
    site's hash, in one round trip, and how many were kept is returned.

    Each forgetting first gives the sites it forgets, or every site, a new score generation in the same round trip
    (_new_generation), so a scoring that read their training before the change and keeps after this keeps nothing.
    also, when given, adds commands of its caller's own to the round trip every forgetting makes, the first, after
    the forgetting's own (apps/relevance/rescoring.py ask_rescore).
    """
    r = relevance_redis()
    if story_hashes is not None:
        by_site = defaultdict(list)
        for story_hash in sorted(set(story_hashes)):
            by_site[feed_id_of(story_hash)].append(story_hash)
        if not by_site:
            return 0
        pipeline = r.pipeline(transaction=False)
        _new_generation(pipeline, key, sorted(by_site))
        for feed_id, site_story_hashes in sorted(by_site.items()):
            pipeline.hdel(scores_key(key.account_id, key.scope, feed_id), *site_story_hashes)
        if also:
            also(pipeline)
        return sum(pipeline.execute()[2 : 2 + len(by_site)])
    index = scored_sites_key(key.account_id, key.scope)
    every_site = feed_ids is None
    if every_site:
        # scorer.py: every site's generation goes first, so a scoring that keeps after the list of sites is read
        # finds it changed, and one that kept before has its sites on the list.
        pipeline = r.pipeline(transaction=False)
        _new_generation(pipeline, key, [EVERY_SITE])
        pipeline.smembers(index)
        if also:
            also(pipeline)
        feed_ids = pipeline.execute()[2]
    feed_ids = sorted({int(feed_id) for feed_id in feed_ids})
    if not feed_ids:
        return 0
    pipeline = r.pipeline(transaction=False)
    if not every_site:
        _new_generation(pipeline, key, feed_ids)
    deleted = len(pipeline)
    pipeline.delete(*[scores_key(key.account_id, key.scope, feed_id) for feed_id in feed_ids])
    pipeline.srem(index, *feed_ids)
    if also and not every_site:
        also(pipeline)
    return pipeline.execute()[deleted]


def _new_generation(pipeline, key, fields):
    """Into a pipeline, ahead of the forgetting it guards: a new score generation for these fields of the profile key's
    score generations (sites' feed ids, or EVERY_SITE), which lives GENERATION_SECONDS from this forgetting. It goes
    before what it forgets, so a scoring that keeps between the two finds its generation changed and keeps nothing,
    and one that kept before it is forgotten."""
    generations = score_generations_key(key.account_id, key.scope)
    pipeline.hset(generations, mapping=dict.fromkeys(fields, uuid.uuid4().hex))
    pipeline.expire(generations, GENERATION_SECONDS)


class SiteBatch:
    """What every profile scoring the same stories of one site shares, read once for all of them the first time a
    profile needs it rather than once a profile: the training on the site of the accounts whose subscriptions to it
    are trained (apps/relevance/training.py site_classifiers), and the stories' embeddings. Each profile is given only
    these stories.

    keys are the profiles the batch scores. Their score generations are read together, in the round trip that reads
    the first one's kept scores (_kept_scores), so before the batch reads anyone's training or learned profile, and
    each of them keeps its scores only while its generations are still those (_keep). A training change made after
    the batch read the training it scores with, however late in the batch that profile's turn comes, has changed its
    generation since, and nothing computed from the training read before it is kept."""

    def __init__(self, feed_id, stories, trained_account_ids, keys=()):
        self.feed_id = feed_id
        self.stories = list(stories)
        self.trained_account_ids = sorted(set(trained_account_ids))
        self.keys = list(dict.fromkeys(keys))
        # scorer.py: {profile key: {EVERY_SITE or the site's feed id as a string: token or None}}, once read.
        self.generations = None
        self._classifiers = None
        self._vectors = None

    def classifiers(self, account_id):
        """The account's training on the site ({kind: [classifiers]}), or None for an account the batch doesn't read
        it for, one whose subscription wasn't trained as the batch began, which reads its own."""
        if account_id not in self.trained_account_ids:
            return None
        if self._classifiers is None:
            self._classifiers = site_classifiers(self.feed_id, self.trained_account_ids)
        return self._classifiers[account_id]

    def story_vectors(self, stories):
        """_story_vectors of these stories, from one ask for every story of the batch, which runs in a task and so
        waits as a task does."""
        if self._vectors is None:
            self._vectors = _asked_vectors(self.stories, wait=vectors.TASK_WAIT_SECONDS)
        found, waiting = self._vectors
        story_hashes = {story["story_hash"] for story in stories}
        return (
            {story_hash: vector for story_hash, vector in found.items() if story_hash in story_hashes},
            waiting & story_hashes,
        )


def _by_site(stories):
    """{feed id: [story hashes]} of {story hash: story}, each in order."""
    by_site = defaultdict(list)
    for story_hash in sorted(stories):
        by_site[stories[story_hash]["story_feed_id"]].append(story_hash)
    return dict(sorted(by_site.items()))


def _kept_scores(key, stories, generations=None, batch=None):
    """{story hash: StoryScore} of the scores kept for these stories, in one round trip. With generations, a dict, the
    profile's score generations of these stories' sites and of every site are read first in the same round trip,
    before anything is computed, and put in it, {feed id as a string or EVERY_SITE: token or None}, for _keep. For a
    profile of a SiteBatch's keys they are the batch's, read for all its profiles in the first one's round trip.
    """
    by_site = _by_site(stories)
    pipeline = relevance_redis().pipeline(transaction=False)
    fields = [EVERY_SITE] + [str(feed_id) for feed_id in by_site]
    shared = batch is not None and key in batch.keys
    read_for_batch = shared and batch.generations is None
    if read_for_batch:
        batch_fields = [EVERY_SITE, str(batch.feed_id)]
        for batch_key in batch.keys:
            pipeline.hmget(score_generations_key(batch_key.account_id, batch_key.scope), batch_fields)
    elif generations is not None and not shared:
        pipeline.hmget(score_generations_key(key.account_id, key.scope), fields)
    for feed_id, story_hashes in by_site.items():
        pipeline.hmget(scores_key(key.account_id, key.scope, feed_id), story_hashes)
    answers = pipeline.execute()
    if read_for_batch:
        batch.generations = {batch_key: dict(zip(batch_fields, answers.pop(0))) for batch_key in batch.keys}
    elif generations is not None and not shared:
        generations.update(zip(fields, answers.pop(0)))
    if generations is not None and shared:
        generations.update(batch.generations[key])
    kept = {}
    for story_hashes, values in zip(by_site.values(), answers):
        for story_hash, value in zip(story_hashes, values):
            entry = _parsed(value)
            if entry:
                kept[story_hash] = entry
    return kept


def _kept_value(entry):
    return "%d|%.*f|%s|%d" % (entry.tier, SCORE_PLACES, entry.score, ",".join(entry.reasons), entry.revision)


def _parsed(value):
    """The StoryScore a kept value holds, or None for none or one this version can't read."""
    if value is None:
        return None
    try:
        tier, score, reasons, revision = value.split("|")
        return StoryScore(
            tier=int(tier),
            score=float(score),
            reasons=tuple(reasons.split(",")) if reasons else (),
            revision=int(revision),
            stale=False,
            cached=True,
            pending=False,
        )
    except ValueError:
        return None


def _compute(key, account, accounts, learned, stories, batch=None, wait=vectors.REQUEST_WAIT_SECONDS):
    """({story hash: StoryScore} of these stories, computed now, {feed id: how many days its scores are kept})."""
    feed_ids = sorted({story["story_feed_id"] for story in stories})
    subscriptions = {
        feed_id: (is_trained, auto_mark_read_days)
        for feed_id, is_trained, auto_mark_read_days in UserSubscription.objects.filter(
            user_id=account.pk, feed_id__in=feed_ids
        ).values_list("feed_id", "is_trained", "auto_mark_read_days")
    }
    trained = [feed_id for feed_id in feed_ids if subscriptions.get(feed_id, (False, None))[0]]
    # scorer.py: the batch's reading of the site's training, when it read this account's, stands in for the context's
    # own finds.
    preloaded = batch.classifiers(account.pk) if batch is not None and trained == [batch.feed_id] else None
    finds = [] if preloaded is not None else trained
    if is_team_scope(key.scope):
        # scorer.py: the team's training, on the owner's account, which the owner's counts of these sites are scored
        # with, and no global training.
        context = accounts.classifier_contexts(finds, feed_ids).team
    else:
        context = ClassifierContext(account, trained_feed_ids=finds)
    if preloaded is not None:
        with_site_classifiers(context, preloaded)
    training = story_training(context, stories, feed_ids)
    found, waiting = _story_vectors(learned, stories, batch, wait)
    similarities = _similarities(learned, found)
    verdicts = {}
    if learned.interests:
        # scorer.py: apps/relevance/verdicts.py reads this module's SCORE_DAYS_CAP, so it is imported here, and only for
        # a profile with interests.
        from apps.relevance.verdicts import read_verdicts

        verdicts = read_verdicts(learned, [story["story_hash"] for story in stories])

    computed = {}
    for story in stories:
        story_hash = story["story_hash"]
        computed[story_hash] = _decide(
            learned,
            story_hash,
            story["story_feed_id"],
            training.get(story_hash, UNTRAINED),
            similarities.get(story_hash),
            pending=story_hash in waiting,
            verdicts=verdicts.get(story_hash),
        )
    days = {
        feed_id: score_days(account, subscriptions.get(feed_id, (False, None))[1]) for feed_id in feed_ids
    }
    return computed, days


def _story_vectors(learned, stories, batch=None, wait=vectors.REQUEST_WAIT_SECONDS):
    """({story hash: embedding}, {story hashes whose embedding isn't ready}) of these stories, asked only when the
    profile has similarity and only for stories on sites indexed for discovery, the sites whose stories get
    embeddings. A story there without one, or every story there while the index can't be read, waits for it. With a
    batch, from the batch's one ask for all its stories. Without one the caller may be a web request, so the index is
    waited for only as long as a person can wait (apps/relevance/vectors.py REQUEST_WAIT_SECONDS), unless a task says
    it can wait longer (wait).
    """
    if not learned.has_similarity:
        return {}, set()
    if batch is not None:
        return batch.story_vectors(stories)
    return _asked_vectors(stories, wait=wait)


def _asked_vectors(stories, wait):
    """_story_vectors of these stories, asked now, each request waiting at most wait seconds."""
    feed_ids = sorted({story["story_feed_id"] for story in stories})
    indexed = set(Feed.objects.filter(pk__in=feed_ids, discover_indexed=True).values_list("pk", flat=True))
    asked = sorted(story["story_hash"] for story in stories if story["story_feed_id"] in indexed)
    if not asked:
        return {}, set()
    found = vectors.story_vectors(asked, wait=wait) or {}
    return found, {story_hash for story_hash in asked if story_hash not in found}


def _similarities(learned, found):
    """{story hash: (similarity's part, its reason)} of the stories with embeddings in found."""
    if not found:
        return {}
    story_hashes = sorted(found)
    matrix = np.array([found[story_hash] for story_hash in story_hashes], dtype=np.float32)
    calibrated = learned.similarity(matrix)
    nearest_positive = (
        np.argmax(matrix @ learned.positive.T, axis=1) if learned.positive is not None else None
    )
    nearest_negative = (
        np.argmax(matrix @ learned.negative.T, axis=1) if learned.negative is not None else None
    )
    parts = {}
    for row, story_hash in enumerate(story_hashes):
        value = math.tanh(float(calibrated[row]) / SIMILARITY_SCALE)
        reason = None
        if value > 0:
            reason = "S+" if nearest_positive is None else "S+%d" % nearest_positive[row]
        elif value < 0:
            reason = "S-" if nearest_negative is None else "S-%d" % nearest_negative[row]
        parts[story_hash] = (value, reason)
    return parts


def _combined(parts):
    """The score of these parts, [(weight, value, reason)]: their weighted values over the weights present, held
    between -1 and 1 and rounded to SCORE_PLACES."""
    weights = sum(weight for weight, _, _ in parts)
    score = sum(weight * value for weight, value, _ in parts) / weights if weights else 0.0
    # scorer.py: adding 0.0 turns a rounded -0.0 into 0.0.
    return round(max(-1.0, min(1.0, score)), SCORE_PLACES) + 0.0


def _decide(learned, story_hash, feed_id, training, similarity, pending, verdicts=None):
    """A story's StoryScore from its own training (apps/relevance/training.py StoryTraining), its similarity part
    (_similarities), or None for no embedding, and what AI matching answered about it, verdicts (interest_part), by
    the rules of the module docstring, without presses. A story its training doesn't decide, whose tier with every
    interest not answered yet matched one way differs from its tier with them matched the other, carries
    REASON_UNPLACED last among its reasons, for AI matching to ask about (apps/relevance/matching.py)."""
    parts = []
    if similarity is not None:
        parts.append((SIMILARITY_WEIGHT,) + similarity)
    if learned.revision:
        affinity = learned.affinity.get(feed_id, 0.0)
        parts.append((AFFINITY_WEIGHT, affinity, "F+" if affinity > 0 else "F-" if affinity < 0 else None))
    ranked = [(-abs(weight * value), reason, (reason,)) for weight, value, reason in parts if reason]
    interest = interest_part(learned, verdicts)
    counted = list(parts)
    if interest is not None and interest.answered:
        counted.append((INTEREST_WEIGHT, interest.value, interest.reasons[0]))
        ranked.append((-abs(INTEREST_WEIGHT * interest.value), interest.reasons[0], interest.reasons))
    score = _combined(counted)
    signals = [code for _, _, codes in sorted(ranked) for code in codes]

    if training.score:
        tier = TRAINED_LIKE_TIER if training.score > 0 else TRAINED_DISLIKE_TIER
        reasons = _trained_reasons(training) + signals
    else:
        tier = tier_for(score)
        reasons = signals or [REASON_NOTHING]
        if interest is not None and interest.low != interest.high:
            lowest = _combined(parts + [(INTEREST_WEIGHT, interest.low, None)])
            highest = _combined(parts + [(INTEREST_WEIGHT, interest.high, None)])
            if tier_for(lowest) != tier_for(highest):
                reasons.append(REASON_UNPLACED)
    return StoryScore(
        tier=tier,
        score=score,
        reasons=tuple(reasons),
        revision=learned.revision,
        stale=False,
        cached=False,
        pending=pending,
    )


def _trained_reasons(training):
    sign = "+" if training.score > 0 else "-"
    letter = "H" if training.score <= -2 else "T"
    return ["A" + sign if kind == AI_FILTER_KIND else letter + sign + kind for kind in training.kinds]


def _keep(key, stories, computed, days, generations):
    """Keep the computed scores that aren't pending, every site's in one round trip, and list the sites in the
    profile's set of sites with scores. The round trip is one script (KEEP_SCRIPT), atomic on the server, which keeps
    a site's scores only while its score generation and every site's are still those the scoring read before it
    computed them (generations, from _kept_scores), so a score computed from training that a forgetting has since
    changed is never kept, and it is answered all the same, unkept, as a pending story's is. Each site's hash is given
    its lifetime only when it has none (EXPIRE NX, Redis 7), so a hash always has a lifetime once written, whether it
    was there before or ended a moment ago and is made again, and a lifetime once set is never pushed out by later
    writes. Returns the feed ids whose scores were kept."""
    by_site = defaultdict(dict)
    for story_hash, entry in computed.items():
        if not entry.pending:
            by_site[stories[story_hash]["story_feed_id"]][story_hash] = _kept_value(entry)
    if not by_site:
        return set()
    keys = [score_generations_key(key.account_id, key.scope), scored_sites_key(key.account_id, key.scope)]
    args = [SCORE_DAYS_CAP * DAY_SECONDS, EVERY_SITE, generations.get(EVERY_SITE) or ""]
    for feed_id, values in sorted(by_site.items()):
        keys.append(scores_key(key.account_id, key.scope, feed_id))
        args.extend([feed_id, generations.get(str(feed_id)) or "", days[feed_id] * DAY_SECONDS, len(values)])
        for story_hash, value in sorted(values.items()):
            args.extend([story_hash, value])
    kept = relevance_redis().eval(KEEP_SCRIPT, len(keys), *keys, *args)
    return {int(feed_id) for feed_id in kept}


def _presses(key, story_hashes):
    """{story hash: 1 or -1} of the presses on these stories under the profile, in one find."""
    return {
        press.story_hash: press.value
        for press in MRelevanceFeedback.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=story_hashes
        ).only("story_hash", "value")
    }


def _with_press(entry, value):
    """A story's StoryScore with the press on it, if any, put on top."""
    if value not in PRESS_TIERS:
        return entry
    reason = REASON_MORE if value == PRESS_MORE else REASON_LESS
    return entry._replace(
        tier=PRESS_TIERS[value],
        reasons=(reason,) + tuple(other for other in entry.reasons if other != REASON_NOTHING),
    )


def kept_score(key, feed_id, story_hash):
    """The StoryScore the profile key keeps for one story, or None, in one HGET."""
    return _parsed(relevance_redis().hget(scores_key(key.account_id, key.scope, feed_id), story_hash))


def nudge_amount(similarity, value):
    """How far a press of value, 1 for More like this or -1 for Less like this, nudges a story whose embedding's cosine
    similarity to the pressed story's is similarity, in signed ten thousandths of a score: nothing below
    NUDGE_SIMILARITY_CUT, NUDGE_LIMIT from NUDGE_FULL_SIMILARITY on, and in proportion between."""
    if similarity < NUDGE_SIMILARITY_CUT:
        return 0
    share = min(1.0, (similarity - NUDGE_SIMILARITY_CUT) / (NUDGE_FULL_SIMILARITY - NUDGE_SIMILARITY_CUT))
    return int(round(value * share * NUDGE_LIMIT * 10**SCORE_PLACES))


def nudges_of(reasons):
    """{pressed story hash: signed amount in ten thousandths} of the nudges a kept score's reasons carry."""
    nudges = {}
    for reason in reasons:
        match = NUDGE_CODE.match(reason)
        if match:
            nudges[match.group(2)] = int(match.group(1))
    return nudges


def nudged_amount(amounts):
    """What these nudges (signed ten thousandths) move a score by together, held to NUDGE_LIMIT either way."""
    limit = round(NUDGE_LIMIT * 10**SCORE_PLACES)
    return max(-limit, min(limit, sum(amounts))) / 10**SCORE_PLACES


def nudged_tier(score, amounts):
    """The tier a score falls in with these nudges (signed ten thousandths) on it, as apps/relevance/moves.py cuts a
    nudged story."""
    return tier_for(round(score + nudged_amount(amounts), SCORE_PLACES))


def score_parts(learned, story, training, vector=None, pending=False, press=None, verdicts=None):
    """(StoryScore, parts) of one story decided now from what the caller read for it, by the rules score_stories
    decides by, reading and keeping no score, so apps/relevance/why.py can say what decides a story's tier without
    changing anything: learned is the profile's LearnedProfile, story a dict as Feed.format_stories makes it, training
    its own training (apps/relevance/training.py StoryTraining), vector its embedding or None, pending whether that
    embedding isn't ready yet, press the press on it, 1, -1 or None, and verdicts what AI matching answered about it
    (interest_part). parts are [(weight, value, reason)] of each part of the score that is present, as _decide counts
    them, a part with nothing to say having no reason; the interests part's reason is its first, the heaviest
    interest matched or REASON_NO_INTEREST."""
    story_hash = story["story_hash"]
    similarity = None
    if vector is not None and learned.has_similarity:
        similarity = _similarities(learned, {story_hash: vector}).get(story_hash)
    entry = _decide(learned, story_hash, story["story_feed_id"], training, similarity, pending, verdicts)
    parts = []
    if similarity is not None:
        parts.append((SIMILARITY_WEIGHT,) + similarity)
    interest = interest_part(learned, verdicts)
    if interest is not None and interest.answered:
        parts.append((INTEREST_WEIGHT, interest.value, interest.reasons[0]))
    if learned.revision:
        affinity = learned.affinity.get(story["story_feed_id"], 0.0)
        parts.append((AFFINITY_WEIGHT, affinity, "F+" if affinity > 0 else "F-" if affinity < 0 else None))
    return _with_press(entry, press), parts
