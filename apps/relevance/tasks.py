"""Relevance tasks: turning the reads waiting for each profile into signals and mirroring its people's saves and
shares (apps/relevance/signals.py collect_signals), for the profiles that have reads, saves or shares waiting, and
those whose last collection never finished."""

from apps.relevance.access import RelevanceProfileKey
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    WAITING_PROFILES_KEY,
    is_stored_scope,
    relevance_redis,
)
from apps.relevance.signals import collect_signals
from newsblur_web.celeryapp import app
from utils import log as logging


# tasks.py: hourly (newsblur_web/settings.py), which keeps every waiting list far below its cap of 2,000 reads and
# brings a person's reads, saves and shares to their contributions within the hour, while each run touches only the
# profiles waiting, read from their set rather than found by scanning, and those a collection began and never
# finished. Each profile is collected by a task of its own, so one that fails leaves only itself waiting for the next
# run, and two runs at once share the work through its lease: a profile whose collection is still running is skipped
# by the task this run queues for it.
@app.task(name="relevance-collect-signals")
def CollectRelevanceSignals():
    r = relevance_redis()
    for member in sorted(r.sunion(WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY)):
        account_id, _, scope = member.partition(":")
        if not account_id.isdigit() or not is_stored_scope(scope):
            # tasks.py: no code writes such a member, and nothing would ever take it out again.
            r.srem(WAITING_PROFILES_KEY, member)
            r.srem(COLLECTING_PROFILES_KEY, member)
            continue
        CollectProfileSignals.delay(account_id=int(account_id), scope=scope)


@app.task(name="relevance-collect-profile-signals")
def CollectProfileSignals(account_id, scope):
    changes = collect_signals(RelevanceProfileKey(account_id, scope))
    if changes:
        logging.debug(
            " ---> ~FBRelevance signals for ~SB%s:%s~SN: %s"
            % (
                account_id,
                scope,
                ", ".join("%s %s" % (count, name) for name, count in sorted(changes.items())),
            )
        )
