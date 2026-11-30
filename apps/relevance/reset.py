"""Reset relevance (POST /relevance/reset): forget what one profile learned and start it again from nothing, the
person's own or their team's, which any teammate with a seat may reset, as any teammate may train.

What a reset forgets, of that one profile:
- every press on it (MRelevanceFeedback), whoever made it;
- every signal and contribution (MRelevanceSignal), those its people removed among them, and the reads still waiting
  to be collected (RLVe, and RLVd, the list a collection is working through);
- what it learned: its document is made again from nothing, with a new id, so no process answers from what the old one
  learned (apps/relevance/learned.py keys its cache by the document's id) and a rebuild that was working on the old one
  changes nothing (apps/relevance/builder.py Attempt writes by that id);
- every score kept for it (apps/relevance/scorer.py forget_scores);
- every open list it ranks (RLVs, RLVi), of the person, or for a team's of every teammate, each told
  relevance:ranked:<snapshot id> on its person's own channel, the message a background ranking ends with, so the list
  offers to sort again; a page asked of it afterwards asks for a refresh.
It leaves the person's training, saved stories, shares and read state, and their other profile, their own or their
team's, exactly as they are, and the account keeps using relevance (RLVa). A reset of the team's profile is recorded
in the team's Activity with who did it (apps/team/relevance.py).

Learning only from then on. The new document carries reset_date, which collections honour
(apps/relevance/signals.py): they mirror only saves and shares made after it, and remove any signal dated before it,
which only a collection running while the reset ran can have written. So a save made before the reset and still saved
teaches nothing again, and what is read, saved, shared and pressed afterwards teaches as always. The profile's training
stays, so it keeps teaching, as it does every profile.

What it costs: the plan check, the confirmation, one delete and one upsert of the profile, one delete of its presses and
one of its signals, one Redis round trip deleting its waiting reads, two forgetting its scores, three for the open lists
(their snapshots, what each holds, and deleting those it ranks), one publishing to those lists' people, one counting
the account among those using relevance, and for a team's one insert into the Activity, whatever the profile's
size."""

import datetime

import redis
from django.conf import settings
from mongoengine.errors import NotUniqueError

from apps.relevance.models import (
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    draining_reads_key,
    is_team_scope,
    relevance_redis,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
    waiting_reads_key,
)
from apps.relevance.scorer import forget_scores
from apps.team.folders import team_site_map
from apps.team.relevance import log_relevance_reset

# reset.py: the word a person types to confirm a reset, in any case, as deleting an account asks for "delete"
# (apps/profile/forms.py DeleteAccountForm).
CONFIRMATION = "reset"


def confirmed(typed):
    """Whether what the person typed confirms a reset."""
    return (typed or "").strip().lower() == CONFIRMATION


def reset_profile(user, key, accounts):
    """Reset the profile key for this person, whose SiteAccounts accounts are, as the module docstring lays it out.
    Returns {"presses", "signals", "sites", "lists"}: how many presses and signals were forgotten, how many sites had
    kept scores, and how many open lists were told to sort again."""
    now = datetime.datetime.utcnow()
    _make_again(key, now)
    presses = MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope).delete()
    signals = MRelevanceSignal.objects(account_id=key.account_id, scope=key.scope).delete()
    r = relevance_redis()
    r.delete(waiting_reads_key(*key), draining_reads_key(*key))
    sites = forget_scores(key)
    lists = _forget_lists(r, user, key, accounts)
    add_relevance_account(key.account_id)
    if is_team_scope(key.scope):
        log_relevance_reset(accounts.team, user)
    return {"presses": presses, "signals": signals, "sites": sites, "lists": lists}


def _make_again(key, now):
    """Delete the profile's document and make it again, holding only when it was made, reset and used. Made first, so
    a collection that starts while the rest is forgotten already sees the reset."""
    MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).delete()
    profiles = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
    fields = dict(set__reset_date=now, set__used_date=now, set_on_insert__created_date=now)
    try:
        profiles.update_one(upsert=True, **fields)
    except NotUniqueError:
        # reset.py: a press made the profile again a moment ago, so this one only marks it reset.
        profiles.update_one(**fields)


def _forget_lists(r, user, key, accounts):
    """Forget the open lists the profile ranks, and tell each one's person to sort it again: the person's own lists
    holding a site of their own for their own profile, and for a team's every teammate's lists holding a team site
    they see. Returns how many lists."""
    if is_team_scope(key.scope):
        viewers = team_site_map(accounts.team)["viewers"]
        names = dict(accounts.member_names)
        ranked = {
            person: {feed_id for feed_id, people in viewers.items() if person in people} for person in names
        }
    else:
        names = {user.pk: user.username}
        ranked = None
    people = sorted(names)
    pipeline = r.pipeline(transaction=False)
    for person in people:
        pipeline.smembers(snapshots_key(person))
    snapshots = [
        (person, snapshot) for person, held in zip(people, pipeline.execute()) for snapshot in sorted(held)
    ]
    if not snapshots:
        return 0
    pipeline = r.pipeline(transaction=False)
    for person, snapshot in snapshots:
        pipeline.hget(snapshot_info_key(person, snapshot), "feeds")
    forgotten = []
    for (person, snapshot), feeds in zip(snapshots, pipeline.execute()):
        sites = {int(feed_id) for feed_id in (feeds or "").split(",") if feed_id}
        if ranked is None:
            ranks = bool(sites - accounts.team_feed_ids)
        else:
            ranks = bool(sites & ranked[person])
        if ranks:
            forgotten.append((person, snapshot))
    if not forgotten:
        return 0
    pipeline = r.pipeline()
    for person, snapshot in forgotten:
        pipeline.delete(snapshot_key(person, snapshot), snapshot_info_key(person, snapshot))
        pipeline.srem(snapshots_key(person), snapshot)
    pipeline.execute()
    announce = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pipeline(transaction=False)
    for person, snapshot in forgotten:
        announce.publish(names[person], "relevance:ranked:%s" % snapshot)
    announce.execute()
    return len(forgotten)
