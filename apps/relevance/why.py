"""Why a story is in its tier (GET /relevance/why): the one story scored now, with the profile that ranks its site for
the person (apps/relevance/access.py relevance_profile_for), their own for their own sites and their team's for a team
site in a folder they see, by the scorer's own rules (apps/relevance/scorer.py score_parts). Nothing is read from or
kept in the scores the lists keep, so asking never changes a score.

The answer gives reasons as data, never as sentences, since the web and the apps each write the sentence in the
reader's language. Each reason is a dict with its kind and what the sentence needs, the one that decided the tier
first, and a reason is given only when it decided the tier or moved it:
- press: More like this (value 1) or Less like this (-1) on the story itself, who pressed it (user_id, username) and
  when (date). It decides the tier, whatever else is true of the story.
- pressed_similar: More like this or Less like this pressed on stories like this one, in a list in relevance order,
  moved it to its tier (apps/relevance/moves.py), the profile not having learned those presses yet: sign, 1 up or -1
  down; nudge, how far they moved its score together; and examples, up to WHY_EXAMPLES of the pressed stories, the
  strongest nudge first, each with its hash, site, title, link and date, example more or less, and on a team's
  profile who pressed it. Only presses on sites the person sees are named. Given first, as it decided the tier, and
  only while those presses stand as they were made and the profile's kept score of the story still carries them.
- training: the story's own training that decided its tier, one reason a rule: what was trained (trained: title,
  author, tag, text, url or ai_filter, and regex for a pattern), the trained value to show (value: the phrase, the
  author's name, the tag, the address, or the AI filter's own words), sign (like, dislike or hide) and scope (feed,
  folder or global). value is None for a rule kept on a team folder the person doesn't see. Under a press, the
  training the press overruled follows it, with decided false.
- similar: the story is like what the profile learned to want (sign 1) or not to want (-1), with up to
  WHY_EXAMPLES of the examples nearest it among those it learned the nearest of its centroids from, the nearest first
  (examples, each with its story's hash, site, title, link and date, and for a story that has expired what the profile
  kept of it, with expired true; example, what made it one: more, less, save, share, read, open or trained; and on a
  team's profile, for a press only, who pressed it). On a team's profile only examples on sites the person sees are
  named.
- site: the site's affinity and the habits behind it (apps/relevance/habits.py facts_json): how much of it the
  person, or the team, reads, reads for long, saves and shares, and its own training.
- interest: the story matches one of the profile's interests (apps/relevance/interests.py), as AI matching answered
  (apps/relevance/matching.py), one reason for each interest it matches, the heaviest first: interest_id, label and
  description ("It matches your interest in <label>"), direction (1 More, -1 Less), strength and set_by_hand. On a
  team's profile, label and description are None for a learned interest none of whose presses is on a team site the
  person sees, as the interests list leaves it out for them.
- waiting: the story's embedding isn't ready yet, so it couldn't be compared with what the profile learned. Given
  only for a story its score places, since a press or its training decides a story whatever its embedding.
- interests_unasked: AI matching hasn't asked about the story for the profile's interests yet, and what it answers
  can move the story. Given only for a story neither a press nor its training decides.
- nothing: nothing to go on, with cause: nothing_learned (the profile has learned nothing yet), no_embedding (the
  story has no embedding to compare and its site no habits), no_habits (the profile has nothing to compare stories
  with and the site no habits), no_interest_match (AI matching was answered for the story and it matches none of the
  profile's interests), or weak (what there is points neither way enough to move the story).
A part of the score moved the tier when the story would sit in another tier without it, counted as having nothing to
say (0) and its weight kept, which is decided true. A story above or below Neutral by its score always gives one
reason at least: when no part alone moved it, the strongest part that pushed it there, with decided false. Which
profile ranked the story is the answer's ranked_by, its scope and, for a team's, the team's name.

A person asks only about a site they read: their own, or a team site in a folder they see. Any other site, a team site
in a folder hidden from them among them, is refused before its story is looked at, so the refusal says nothing of it.

What one answer costs, whatever the profile's size: the plan check; one SQL query of the subscription holding the
site, and for a teammate the team owner's account and seat; one Mongo find of the story; the training of its site
(the six classifier finds of a trained site, and the AI filters' verdict reads); one Mongo find of the profile's
revision (one more the first time a process sees it); one find of the press on the story; when the profile can
compare stories and the site's stories get embeddings, one SQL query of whether it does, one Mongo find of the
profile's examples and one Elasticsearch request of at most 301 embeddings, the story's and its examples', waiting
apps/relevance/vectors.py REQUEST_WAIT_SECONDS; for named examples one story find, one press find and, for those that
expired, one signal find; for a site reason the site's habits (apps/relevance/habits.py site_facts, two Redis round
trips and two Mongo finds); for an AI filter's reason the story views' verdict reads once more, with its words; one SQL
query of the sites to draw; and a username query only for a presser no longer on the team. For a story neither pressed
nor decided by its training, one Redis HGET of its kept score, for the nudges presses on similar stories made, and one
find of those presses only when there are any. For a profile with interests, one Redis round trip of what AI matching
answered about the story, and for an interest reason one find of the profile's interests, and on a team's one find of
their presses. No model is asked anything, and nothing is written."""

from django.contrib.auth.models import User

from apps.analyzer.models import (
    ClassifierContext,
    apply_classifier_author_regex,
    apply_classifier_authors,
    apply_classifier_tags,
    apply_classifier_text_regex,
    apply_classifier_texts,
    apply_classifier_title_regex,
    apply_classifier_titles,
    apply_classifier_url_regex,
    apply_classifier_urls,
)
from apps.relevance import vectors
from apps.relevance.access import relevance_profile_for
from apps.relevance.habits import facts_json, site_drawings, site_facts
from apps.relevance.interests import visible
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    EXAMPLE_LESS,
    EXAMPLE_MORE,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    is_team_scope,
    public_scope,
)
from apps.relevance.scorer import (
    NEUTRAL,
    REASON_INTEREST,
    REASON_NO_INTEREST,
    REASON_UNPLACED,
    SCORE_PLACES,
    interest_part,
    kept_score,
    nudged_amount,
    nudged_tier,
    nudges_of,
    score_parts,
    tier_for,
)
from apps.relevance.training import AI_FILTER_KIND, story_training
from apps.relevance.verdicts import read_verdicts
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts

# why.py: how many of the nearest examples a similar reason names.
WHY_EXAMPLES = 3

KIND_PRESS = "press"
KIND_TRAINING = "training"
KIND_SIMILAR = "similar"
KIND_SITE = "site"
KIND_WAITING = "waiting"
KIND_NOTHING = "nothing"
KIND_PRESSED_SIMILAR = "pressed_similar"
KIND_INTEREST = "interest"
KIND_INTERESTS_UNASKED = "interests_unasked"

NOTHING_LEARNED = "nothing_learned"
NO_EMBEDDING = "no_embedding"
NO_HABITS = "no_habits"
NO_INTEREST_MATCH = "no_interest_match"
WEAK = "weak"

# why.py: what a story's own training (apps/relevance/training.py STORY_KINDS) is called in a reason, whether it is a
# pattern, the training each kind is kept in on a ClassifierContext, the function the story views match it with, and
# the field holding the trained value.
TRAINED_KINDS = {
    "title": ("title", False, "titles", apply_classifier_titles, "title"),
    "title_regex": ("title", True, "titles", apply_classifier_title_regex, "title"),
    "author": ("author", False, "authors", apply_classifier_authors, "author"),
    "author_regex": ("author", True, "authors", apply_classifier_author_regex, "author"),
    "tags": ("tag", False, "tags", apply_classifier_tags, "tag"),
    "text": ("text", False, "texts", apply_classifier_texts, "text"),
    "text_regex": ("text", True, "texts", apply_classifier_text_regex, "text"),
    "url": ("url", False, "urls", apply_classifier_urls, "url"),
    "url_regex": ("url", True, "urls", apply_classifier_url_regex, "url"),
}
AI_FILTER = "ai_filter"
TRAINED_SIGNS = {1: "like", -1: "dislike", -2: "hide"}


def explain(user, story_hash, wait=vectors.REQUEST_WAIT_SECONDS):
    """Why the story is in its tier for this person, as the module docstring lays it out, for an account with
    relevance and a well formed story hash. Returns (reason, answer): reason None and answer the dict of the story's
    tier, score, ranked_by, reasons and the sites to draw (feeds), or reason "not_readable" for a site the person
    doesn't read and "not_found" for a story that no longer exists. wait is how long the embeddings request may
    wait."""
    feed_id = feed_id_of(story_hash)
    key = relevance_profile_for(user, feed_id)
    accounts = site_accounts(user)
    team = is_team_scope(key.scope)
    # why.py: the subscription that holds the site for the person, their own or, for a team site they see, the team
    # owner's, asked before the story, so a site they don't read says nothing of its stories.
    subscription = accounts.subscription(feed_id)
    if subscription is None:
        return "not_readable", None
    story_document = MStory.objects(story_hash=story_hash).first()
    if not story_document:
        return "not_found", None
    story = Feed.format_stories([story_document])[0]

    trained_sites = [feed_id] if subscription.is_trained else []
    if team:
        # why.py: the team's training, as the scorer scores a team's sites with it: the owner's on the site and on the
        # team folders that hold it, and no global training.
        owner = (
            user
            if user.pk == key.account_id
            else User.objects.select_related("profile").get(pk=key.account_id)
        )
        context = site_accounts(owner).classifier_contexts(trained_sites, [feed_id]).team
    else:
        context = ClassifierContext(user, trained_feed_ids=trained_sites)
    training = story_training(context, [story], [feed_id])[story_hash]
    learned = learned_profile(key)
    press = (
        MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope, story_hash=story_hash)
        .only("value", "user_id", "updated_date")
        .first()
    )
    answered = read_verdicts(learned, [story_hash]).get(story_hash)

    vector, pending, examples, found, same_revision = None, False, [], {}, True
    if learned.has_similarity and Feed.objects.filter(pk=feed_id, discover_indexed=True).exists():
        examples, same_revision = _examples(key, accounts, learned.revision, story_hash)
        asked = [story_hash] + [example["story_hash"] for example in examples if example.get("has_vector")]
        found = vectors.story_vectors(asked, wait=wait)
        pending = found is None or story_hash not in found
        found = found or {}
        vector = found.get(story_hash)
    entry, parts = score_parts(
        learned, story, training, vector, pending, press.value if press else None, verdicts=answered
    )
    nudged = None
    if not press and not training.score:
        nudged = _pressed_similar(key, accounts, team, feed_id, story_hash, learned, entry)

    names = {user.pk: user.username}
    names.update(getattr(accounts, "member_names", {}))
    reasons, people = [], set()
    if nudged:
        reasons.append(nudged[0])
    if press:
        people.add(press.user_id)
        reasons.append(
            {
                "kind": KIND_PRESS,
                "value": press.value,
                "user_id": press.user_id,
                "date": _utc_string(press.updated_date),
                "decided": True,
            }
        )
    if training.score:
        reasons.extend(_training_reasons(context, story, training, accounts, team, decided=not press))
    feed_ids = {feed_id}
    if not press and not training.score:
        for (_, value, code), decided in _moving_parts(entry, parts):
            if code.startswith(("S+", "S-")):
                sign = 1 if code[1] == "+" else -1
                nearest = _nearest(examples, sign, code[2:], found, vector, same_revision) if examples else []
                reasons.append({"kind": KIND_SIMILAR, "sign": sign, "examples": nearest, "decided": decided})
            elif code.startswith(("F+", "F-")):
                facts = site_facts(key, accounts, [feed_id], reset_date=learned.reset_date)[feed_id]
                reasons.append(dict(kind=KIND_SITE, decided=decided, **facts_json(feed_id, value, facts)))
            elif code.startswith(REASON_INTEREST):
                reasons.extend(_interest_reasons(key, accounts, team, learned, answered, decided))
    _draw_examples(key, team, reasons, people, feed_ids)
    if pending and not press and not training.score:
        reasons.append({"kind": KIND_WAITING})
    if REASON_UNPLACED in entry.reasons and not press and not training.score:
        reasons.append({"kind": KIND_INTERESTS_UNASKED})
    if not reasons:
        reasons.append({"kind": KIND_NOTHING, "cause": _nothing_cause(learned, parts, vector is not None)})

    missing = sorted(people - set(names))
    if missing:
        names.update(User.objects.filter(pk__in=missing).values_list("pk", "username"))
    for reason in reasons:
        if "user_id" in reason:
            reason["username"] = names.get(reason["user_id"])
        for example in reason.get("examples", ()):
            if "user_id" in example:
                example["username"] = names.get(example["user_id"])
    return None, {
        "story_hash": story_hash,
        "story_feed_id": feed_id,
        "tier": nudged[1] if nudged else entry.tier,
        "score": entry.score,
        "ranked_by": {
            "scope": public_scope(key.scope),
            "team_name": accounts.team.name if team else None,
        },
        "reasons": reasons,
        "feeds": site_drawings(feed_ids),
    }


def _pressed_similar(key, accounts, team, feed_id, story_hash, learned, entry):
    """(the pressed_similar reason, the tier it moved the story to), or None: when the profile's kept score of the
    story carries nudges from presses on similar stories made in lists (apps/relevance/moves.py) under the revision
    the profile has now, so it hasn't learned those presses yet, those presses still stand as they nudged, and
    together they move the story to another tier than its score gives it. One HGET, and one find of those presses
    only when the kept score carries nudges. On a team's profile only presses on sites the person sees are named.
    """
    kept = kept_score(key, feed_id, story_hash)
    if not kept or kept.revision != learned.revision:
        return None
    nudges = nudges_of(kept.reasons)
    if not nudges:
        return None
    presses = {
        press.story_hash: press
        for press in MRelevanceFeedback.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=sorted(nudges)
        ).only("story_hash", "value")
    }
    standing = {
        pressed: amount
        for pressed, amount in nudges.items()
        if pressed in presses and (amount > 0) == (presses[pressed].value > 0)
    }
    tier = nudged_tier(entry.score, standing.values())
    if not standing or tier == entry.tier:
        return None
    named = sorted(
        (pressed for pressed in standing if not team or accounts.is_team_site(feed_id_of(pressed))),
        key=lambda pressed: (-abs(standing[pressed]), pressed),
    )
    return {
        "kind": KIND_PRESSED_SIMILAR,
        "sign": 1 if tier > entry.tier else -1,
        "nudge": nudged_amount(standing.values()),
        "decided": True,
        "examples": [
            {"story_hash": pressed, "example": EXAMPLE_MORE if presses[pressed].value > 0 else EXAMPLE_LESS}
            for pressed in named[:WHY_EXAMPLES]
        ],
    }, tier


def _training_reasons(context, story, training, accounts, team, decided):
    """One training reason for each rule of the story's own training that gave it its training score."""
    reasons = []
    sign = max(training.score, -2)
    for kind in training.kinds:
        if kind == AI_FILTER_KIND:
            rules = _ai_filters(context, story, sign, accounts, team)
            trained, regex = AI_FILTER, False
        else:
            trained, regex, _, _, _ = TRAINED_KINDS[kind]
            rules = _trained_rules(context, story, kind, sign, accounts, team)
        for value, scope in rules or [(None, None)]:
            reasons.append(
                {
                    "kind": KIND_TRAINING,
                    "trained": trained,
                    "regex": regex,
                    "value": value,
                    "sign": TRAINED_SIGNS[sign],
                    "scope": scope,
                    "decided": decided,
                }
            )
    return reasons


def _matches(score, sign):
    if sign <= -2:
        return score <= -2
    return score > 0 if sign > 0 else score < 0


def _trained_rules(context, story, kind, sign, accounts, team):
    """[(trained value, scope)] of the rules of one kind under context that match the story with the training's sign,
    each asked alone of the story views' own matching function. A rule kept on a team folder the person doesn't see
    is given as (None, "folder"), naming nothing of it."""
    _, _, attribute, matching, field = TRAINED_KINDS[kind]
    rules, seen = [], set()
    for classifier in getattr(context, attribute):
        if classifier.pk in seen:
            continue
        seen.add(classifier.pk)
        if matching is apply_classifier_urls:
            score = matching(
                [classifier],
                story,
                user_is_premium=context.user.profile.is_premium,
                folder_feed_ids=context.folder_feed_ids,
            )
        else:
            score = matching([classifier], story, folder_feed_ids=context.folder_feed_ids)
        if not _matches(score, sign):
            continue
        scope = getattr(classifier, "scope", "feed") or "feed"
        hidden = team and scope == "folder" and classifier.folder_name not in accounts.owner_team_paths()
        rules.append((None if hidden else getattr(classifier, field), scope))
    return rules


def _ai_filters(context, story, sign, accounts, team):
    """[(the AI filter's words, scope)] of the AI filters whose cached verdict on the story gave it its training
    score, read as the story views read them, without a filter kept on a team folder the person doesn't see.
    """
    # why.py: the story views' own reader of cached verdicts, from a module of views, so it is imported only here.
    from apps.reader.views import get_prompt_scores_or_queue

    details = get_prompt_scores_or_queue(
        context.user,
        [story],
        [story["story_feed_id"]],
        folder_feed_ids=context.folder_feed_ids,
        include_global=not context.team,
        sent_folder_paths=accounts.owner_team_paths() if team else None,
    )["details"].get(story["story_hash"], [])
    return [(detail["prompt"], None) for detail in details if _matches(detail["score"], max(sign, -1))]


def _moving_parts(entry, parts):
    """[(part, decided)] of the parts of a story's score (apps/relevance/scorer.py score_parts) a reason names, the
    strongest first: those without which the story would sit in another tier, and when none did for a story above or
    below Neutral, the strongest that pushed it there, not decided."""
    tier = tier_for(entry.score)
    weights = sum(weight for weight, _, _ in parts)
    total = sum(weight * value for weight, value, _ in parts)

    def tier_without(weight, value):
        score = (total - weight * value) / weights if weights else 0.0
        return tier_for(round(max(-1.0, min(1.0, score)), SCORE_PLACES) + 0.0)

    named = [part for part in parts if part[2]]
    moving = [(part, True) for part in named if tier_without(part[0], part[1]) != tier]
    if not moving and tier != NEUTRAL:
        pushing = [part for part in named if (part[1] > 0) == (tier > 0)]
        if pushing:
            moving = [(max(pushing, key=lambda part: abs(part[0] * part[1])), False)]
    return sorted(moving, key=lambda moved: -abs(moved[0][0] * moved[0][1]))


def _interest_reasons(key, accounts, team, learned, answered, decided):
    """One interest reason for each of the profile's interests the story matched, the heaviest first, from the
    interests as kept on the profile, one find, and on a team's profile one find of their presses: what Why names of
    it, its label and description, are None for a learned interest of the team's none of whose presses is on a team
    site the person sees, as the interests list leaves it out for them (apps/relevance/interests.py visible).
    """
    part = interest_part(learned, answered)
    matched = [code[len(REASON_INTEREST) :] for code in part.reasons if code.startswith(REASON_INTEREST)]
    profile = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).only("interests").first()
    stored = {interest.interest_id: interest for interest in (profile.interests if profile else None) or []}
    pressed = _interest_presses(
        key, [stored[interest_id] for interest_id in matched if interest_id in stored]
    )
    reasons = []
    for interest_id in matched:
        interest = stored.get(interest_id)
        if interest is None:
            continue
        shown = visible(interest, accounts, team, pressed)
        reasons.append(
            {
                "kind": KIND_INTEREST,
                "interest_id": interest_id,
                "label": interest.label if shown else None,
                "description": interest.description if shown else None,
                "direction": interest.direction,
                "strength": interest.strength,
                "set_by_hand": bool(interest.set_by_hand),
                "decided": decided,
            }
        )
    return reasons


def _interest_presses(key, interests):
    """{story hash: press} of the presses of these interests' evidence on a team's profile, in one find, or {} on a
    person's own, whose every interest the person sees."""
    evidence = sorted({story_hash for interest in interests for story_hash in interest.evidence})
    if not is_team_scope(key.scope) or not evidence:
        return {}
    return {
        press.story_hash: press
        for press in MRelevanceFeedback.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=evidence
        ).only("story_hash")
    }


def _nothing_cause(learned, parts, compared):
    """Why nothing moved a story out of Neutral: compared is whether it had an embedding to compare."""
    if any(code == REASON_NO_INTEREST for _, _, code in parts):
        return NO_INTEREST_MATCH
    if not learned.has_similarity and not learned.affinity and not learned.interests:
        return NOTHING_LEARNED
    if not any(code for _, _, code in parts):
        if not learned.has_similarity:
            return NO_HABITS
        if not compared:
            return NO_EMBEDDING
    return WEAK


def _examples(key, accounts, revision, story_hash):
    """(the profile's examples a person may be shown, as stored, leaving out the story itself, whether they are of
    the revision the scorer read): on a team's profile only those on team sites the person sees."""
    profile = (
        MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
        .only("revision", "examples")
        .as_pymongo()
        .first()
    )
    if not profile:
        return [], False
    team = is_team_scope(key.scope)
    examples = [
        example
        for example in profile.get("examples") or []
        if example["story_hash"] != story_hash
        and (not team or accounts.is_team_site(feed_id_of(example["story_hash"])))
    ]
    return examples, profile.get("revision") == revision


def _nearest(examples, sign, centroid, found, vector, same_revision):
    """Up to WHY_EXAMPLES of the examples of this sign the profile learned its centroid from (centroid, the digits of
    a similar reason's code), the nearest the story first; those whose embedding the index no longer holds, a story
    that has expired among them, after, the heaviest and newest first. With examples of another revision than the
    scorer read, the examples of the sign. None without a centroid of the sign, when the story is only unlike what
    the profile learned on the other side."""
    if not centroid:
        return []
    members = [
        example
        for example in examples
        if example["sign"] == sign and (not same_revision or example.get("centroid") == int(centroid))
    ]

    def nearness(example):
        embedding = found.get(example["story_hash"])
        if embedding is not None and vector is not None:
            return (0, -float(embedding @ vector), example["story_hash"])
        return (1, -example["weight"], -(example["date"].timestamp() if example.get("date") else 0))

    return [
        {"story_hash": example["story_hash"], "example": example["kind"]}
        for example in sorted(members, key=nearness)[:WHY_EXAMPLES]
    ]


def _draw_examples(key, team, reasons, people, feed_ids):
    """Give each named example its story's site, title, link and date: from the story while it lasts, and once it has
    expired from what its press or signal kept of it (expired true). On a team's profile a press example says who
    pressed it, and no other example says who."""
    examples = [example for reason in reasons for example in reason.get("examples", ())]
    if not examples:
        return
    story_hashes = sorted({example["story_hash"] for example in examples})
    stories = {
        story.story_hash: story
        for story in MStory.objects(story_hash__in=story_hashes).only(
            "story_hash", "story_title", "story_permalink", "story_date"
        )
    }
    presses = {
        press.story_hash: press
        for press in MRelevanceFeedback.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=story_hashes
        ).only("story_hash", "user_id", "story_title", "story_permalink", "story_date")
    }
    expired = [
        story_hash for story_hash in story_hashes if story_hash not in stories and story_hash not in presses
    ]
    kept = {}
    if expired:
        for signal in MRelevanceSignal.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=expired
        ).only("story_hash", "story_title", "story_permalink", "story_date"):
            if signal.story_title and signal.story_hash not in kept:
                kept[signal.story_hash] = signal
    for example in examples:
        story_hash = example["story_hash"]
        snapshot = stories.get(story_hash) or presses.get(story_hash) or kept.get(story_hash)
        feed_ids.add(feed_id_of(story_hash))
        example.update(
            story_feed_id=feed_id_of(story_hash),
            story_title=snapshot.story_title if snapshot else None,
            story_permalink=snapshot.story_permalink if snapshot else None,
            story_date=_utc_string(snapshot.story_date) if snapshot else None,
            expired=story_hash not in stories,
        )
        press = presses.get(story_hash)
        if team and press and example["example"] in (EXAMPLE_MORE, EXAMPLE_LESS):
            example["user_id"] = press.user_id
            people.add(press.user_id)


def _utc_string(date):
    return date.isoformat() + "Z" if date else None
