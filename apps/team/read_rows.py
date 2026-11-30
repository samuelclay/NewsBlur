"""Read receipts and personal folders: a teammate's own read state of a team site.

A team folder's read mode says whose read state its sites are read with (apps/team/models.py TeamFolder.read_mode). In
a shared folder it is the team's, held on the account that holds the team's sites (apps/team/accounts.py). In a read
receipts or a personal folder each teammate keeps their own, and everything else about the site stays the team's: its
title, mute, auto mark read setting, training, saved stories, notifications and view settings. A site in several
folders a person sees takes the most shared of their modes (apps/team/folders.py TeamFolderTree.site_modes), so
whether someone keeps their own read state of a site is a question of the person and the site, never of the folder
alone. The account holding the team's sites, the owner's, reads the team's own subscription in every mode.

A teammate's own read state is a subscription of theirs to the site, recorded as one (TeamReadRow). The team makes it,
placed in none of their folders, or takes the one they already have, and it starts as a copy of the team's at that
moment (start_read_rows): the stories read, the manual unreads and the read date, so nobody starts with thousands of
unread stories. Reading lays the team's title, mute, auto mark read days and training over it (lay_over), and it is
counted with the team's training, folder settings and unread window (apps/reader/models.py calculate_feed_scores). Until
a person's own read state of a site has started they read the team's, and a mark of theirs starts it first, so no read
is lost in between and none of theirs lands on the team's (apps/team/accounts.py ensure_read_rows).

What starts and ends them:
- Starting is a task, a page of sites at a time, each page a short transaction under the team row lock
  (settle_read_rows), after any change that can give someone a site in a read receipts or personal folder: a folder's
  read mode, a site added, moved or moved to the team, a folder moved or shared, someone joining, the team coming back.
  The change writes a TeamReadRowSettling in its own transaction and the hourly sweep restarts one whose task was lost.
- Ending is done in the transaction of the change that takes the reason away whenever the site may leave the person's
  team sites with it (end_read_rows): a site taken out, a folder deleted, moved or shared with fewer people, a seat
  that ends, a team that lapses. Whoever no longer gets the site gives the team nothing of their reading.
- A site whose most shared mode for someone keeping their own read state of it becomes shared again, whatever made it
  so (a folder's mode, a site moved into a shared folder, a second shared folder taking the site), is read by anyone,
  read for the team (shared_state_on_return): in the task, a page of sites at a time, everyone's own read state of the
  site who now reads it with the team joins the team's, and then ends. Meanwhile they read and mark the team's, and
  their own is hidden behind it.
A subscription the team made goes with its record. One the person's own folders place stays theirs, with the reads
it gathered, counted again. Its read stories in Redis are left to the lifetime every read set has, as when anyone
unsubscribes, so a read state that starts again for the same site begins with them rather than lose them.

Nothing of these subscriptions shows anywhere a person's own sites are listed: the feed list and every listing through
apps/team/accounts.py show the team's site in their place, and the paths that file, delete, mute or export a person's
subscriptions leave them out as they leave out the owner's team sites (apps/team/sites.py owned_team_site)."""

import datetime

import redis
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Q

from apps.reader.folders import tree_feed_ids
from apps.reader.models import (
    TEAM_COLUMNS_ATTR,
    TEAM_ROW_ATTR,
    TEAM_USER_ATTR,
    UserSubscription,
)
from apps.rss_feeds.models import Feed
from apps.team.folders import TeamFolderTree, _personal_tree
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamReadRow,
    TeamReadRowSettling,
)
from utils import log as logging

# read_rows.py: the modes in which a teammate keeps their own read state of a site.
OWN_READ_MODES = (TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_PERSONAL)
# read_rows.py: the columns of a teammate's own subscription that are the team's while it holds their own read state
# of a team site, laid over it from the team's subscription (lay_over) and never written by its saves.
TEAM_COLUMNS = ("user_title", "active", "mute_expires_at", "auto_mark_read_days", "is_trained")
# read_rows.py: how many people's sites one page of settle_read_rows starts, in one transaction under the team row
# lock, so the team's other changes wait on it a short while at a time.
SETTLE_PAGE_SIZE = 500
# read_rows.py: a TeamReadRowSettling that no page has moved on for this long lost its task, and the hourly sweep
# queues it again (finish_left_read_rows).
READ_ROWS_LEFT_AFTER = datetime.timedelta(minutes=10)
# read_rows.py: Lua sends members of a set to a command this many at a time.
LUA_BATCH = 5000
# read_rows.py: how many sites one page of a return to shared joins to the team's read state, in one transaction under
# the team row lock, with everyone's own read state of each.
RETURN_PAGE_SIZE = 200
# read_rows.py: how long after joining a person's own read state of a site to the team's the join is made again for what
# reached their own since, and the read state ends: long enough for a request already running when the site became
# shared for them, which still marks their own, to have ended (shared_state_on_return).
RETURN_CATCH_UP = datetime.timedelta(minutes=2)
# read_rows.py: how long the record of what a return joined to the team's read state of a site, per person, is kept
# (returned_key): far longer than RETURN_CATCH_UP, so the catch up finds it, and cleared once it has run.
RETURNED_SECONDS = 24 * 60 * 60
# read_rows.py: the member every record of a return holds, no story's hash, so one of a site nobody read is still there.
RETURNED_MARK = "-"

# read_rows.py: one person's read state of one site started from the team's. Their site read set and account read set
# gain the team's read stories, their manual unreads gain the team's that they haven't read, and their stored unread
# story lists of the site go, to be listed again. KEYS: the team's site read set, the person's site read set, the
# person's read set, the team's site manual unreads, the person's site manual unreads, the person's manual unreads,
# the person's zU and zUP of the site. ARGV: seconds the read sets are kept. Returns how many read stories it copied.
START_SITE = """
local members = redis.call('SMEMBERS', KEYS[1])
for i = 1, #members, %(batch)s do
  local last = math.min(i + %(batch)s - 1, #members)
  redis.call('SADD', KEYS[2], unpack(members, i, last))
  redis.call('SADD', KEYS[3], unpack(members, i, last))
end
if #members > 0 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
local entries = redis.call('ZRANGE', KEYS[4], 0, -1, 'WITHSCORES')
for i = 1, #entries, 2 do
  if redis.call('SISMEMBER', KEYS[2], entries[i]) == 0 then
    redis.call('ZADD', KEYS[5], entries[i + 1], entries[i])
    redis.call('ZADD', KEYS[6], entries[i + 1], entries[i])
  end
end
redis.call('DEL', KEYS[7], KEYS[8])
return #members
""" % {
    "batch": LUA_BATCH
}

# read_rows.py: one site returning to shared (shared_state_on_return): each person's own read stories of it join the
# team's, read by anyone being read, and the team's manual unreads of the stories anyone read go. KEYS: the team's site
# read set, its account read set, its site manual unreads, its account manual unreads, its zU and zUP of the site, then
# for each person their site read set and the record of what this join took of it (returned_key). ARGV: seconds the read
# sets are kept, seconds the record is kept, RETURNED_MARK, and "1" to join only what each person read since the record
# was made, as the catch up does, deleting the record. Returns how many of their read stories the team lacked.
RETURN_SITE = """
local joined = 0
local function join(members)
  for i = 1, #members, %(batch)s do
    local last = math.min(i + %(batch)s - 1, #members)
    joined = joined + redis.call('SADD', KEYS[1], unpack(members, i, last))
    redis.call('SADD', KEYS[2], unpack(members, i, last))
  end
end
for person = 7, #KEYS, 2 do
  local own, returned = KEYS[person], KEYS[person + 1]
  if ARGV[4] == '1' then
    local since = {}
    for _, member in ipairs(redis.call('SDIFF', own, returned)) do
      if member ~= ARGV[3] then since[#since + 1] = member end
    end
    join(since)
    redis.call('DEL', returned)
  else
    local members = redis.call('SMEMBERS', own)
    join(members)
    redis.call('DEL', returned)
    for i = 1, #members, %(batch)s do
      redis.call('SADD', returned, unpack(members, i, math.min(i + %(batch)s - 1, #members)))
    end
    redis.call('SADD', returned, ARGV[3])
    redis.call('EXPIRE', returned, ARGV[2])
  end
end
if redis.call('EXISTS', KEYS[1]) == 1 then
  redis.call('EXPIRE', KEYS[1], ARGV[1])
  redis.call('EXPIRE', KEYS[2], ARGV[1])
end
for _, member in ipairs(redis.call('ZRANGE', KEYS[3], 0, -1)) do
  if redis.call('SISMEMBER', KEYS[1], member) == 1 then
    redis.call('ZREM', KEYS[3], member)
    redis.call('ZREM', KEYS[4], member)
  end
end
redis.call('DEL', KEYS[5], KEYS[6])
return joined
""" % {
    "batch": LUA_BATCH
}


def lay_over(read_row, team_row, team_user, reader):
    """A teammate's own subscription to a team site, read by reader, made to show the site as the team keeps it: the
    columns of team_row, the subscription holding the site for the team, in TEAM_COLUMNS, as far as both were read with
    them. It carries team_row, whose training scores it, and team_user, that subscription's account, whose unread window
    it is read with (apps/reader/models.py calculate_feed_scores, story_hashes), and its saves never write those columns.
    """
    deferred = read_row.get_deferred_fields() | team_row.get_deferred_fields()
    for column in TEAM_COLUMNS:
        if column not in deferred:
            setattr(read_row, column, getattr(team_row, column))
    setattr(read_row, TEAM_COLUMNS_ATTR, frozenset(TEAM_COLUMNS))
    setattr(read_row, TEAM_ROW_ATTR, team_row)
    setattr(read_row, TEAM_USER_ATTR, team_user)
    read_row.user = reader
    return read_row


def team_row_of(subscription):
    """The subscription holding the site for the team that a teammate's own read state carries (lay_over), or the
    subscription itself."""
    return getattr(subscription, TEAM_ROW_ATTR, None) or subscription


def seat_ids(team):
    return list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", flat=True
        )
    )


def wanted_read_rows(team, tree=None, feed_ids=None):
    """{(user_id, feed_id): mode} of everyone holding a seat on this active team, the account holding its sites aside,
    for each team site they see, or only those among feed_ids: the most shared mode of the folders holding it that they
    see. Those in OWN_READ_MODES keep their own read state of the site. Reads the team's folders (TeamFolderTree, three
    queries) unless tree is given, and its seats, one query."""
    holder_id = team.state_holder_id
    people = [user_id for user_id in seat_ids(team) if user_id != holder_id]
    if not people:
        return {}
    tree = tree or TeamFolderTree(team)
    return tree.site_modes(people, feed_ids=feed_ids)


def end_read_rows(team, feed_ids=None, user_ids=None, keep_shared=True):
    """End the teammates' own read states of these sites, or of every site, of these people, or of everyone, whose
    reason went: the person holds no seat, holds the team's sites, no longer sees the site in a team folder, or the
    team is not active. Call it in the transaction of the change that took the reason away, under the team row lock,
    once the change is made. With keep_shared, one whose site the person now sees in a shared folder is left for the
    task, which applies the rule for whose reads become the team's first (settle_read_rows): it is a team site of
    theirs still, so the team's read state is served in its place meanwhile. Returns how many ended. One query when
    there is nothing to end."""
    rows = TeamReadRow.objects.filter(team_id=team.pk)
    if feed_ids is not None:
        rows = rows.filter(feed_id__in=list(feed_ids))
    if user_ids is not None:
        rows = rows.filter(user_id__in=list(user_ids))
    existing = list(rows.values_list("pk", "user_id", "feed_id"))
    if not existing:
        return 0
    if team.status == Team.STATUS_ACTIVE and team.owner_id:
        modes = wanted_read_rows(team, feed_ids={feed_id for _, _, feed_id in existing})
    else:
        modes = {}
    return _end_unwanted(existing, modes, keep_shared)


def _end_unwanted(existing, modes, keep_shared):
    """Of existing, (TeamReadRow id, user_id, feed_id) each, end those modes, wanted_read_rows's answer, no longer calls
    for (end_read_rows). Returns how many ended."""
    ending = []
    for row_id, user_id, feed_id in existing:
        mode = modes.get((user_id, feed_id))
        if mode in OWN_READ_MODES or (keep_shared and mode == TeamFolder.MODE_SHARED):
            continue
        ending.append((row_id, user_id, feed_id))
    _end(ending)
    return len(ending)


def end_person_read_rows(team_id, user_id):
    """End every own read state this person keeps of the team's sites: their seat ended. Call it in that transaction.
    One query when they keep none."""
    _end(
        list(
            TeamReadRow.objects.filter(team_id=team_id, user_id=user_id).values_list(
                "pk", "user_id", "feed_id"
            )
        )
    )


def end_team_read_rows(team_id):
    """End every own read state anyone keeps of the team's sites: the team is no longer active. Call it in that
    transaction. One query when nobody keeps one."""
    _end(list(TeamReadRow.objects.filter(team_id=team_id).values_list("pk", "user_id", "feed_id")))


def _end(rows):
    """Each of rows, (TeamReadRow id, user_id, feed_id), ends: the record goes, and the subscription with it unless the
    person's own folders place the site, where it stays theirs with the reads it gathered, counted again. One query for
    each person's folders."""
    if not rows:
        return
    by_person = {}
    for _, user_id, feed_id in rows:
        by_person.setdefault(user_id, []).append(feed_id)
    dropped = Q(pk__in=[])
    kept = Q(pk__in=[])
    for user_id, feed_ids in by_person.items():
        placed = set(tree_feed_ids(_personal_tree(user_id)))
        dropped_ids = [feed_id for feed_id in feed_ids if feed_id not in placed]
        kept_ids = [feed_id for feed_id in feed_ids if feed_id in placed]
        if dropped_ids:
            dropped |= Q(user_id=user_id, feed_id__in=dropped_ids)
        if kept_ids:
            kept |= Q(user_id=user_id, feed_id__in=kept_ids)
    TeamReadRow.objects.filter(pk__in=[row_id for row_id, _, _ in rows]).delete()
    # read_rows.py: a subscription that holds a team's site for the team stays, such as one whose person took the team
    # over and holds its sites now (apps/team/state_move.py).
    held_for_a_team = Exists(
        TeamFeed.objects.filter(
            Q(team__owner_id=OuterRef("user_id")) | Q(team__state_user_id=OuterRef("user_id")),
            feed_id=OuterRef("feed_id"),
        )
    )
    UserSubscription.objects.filter(dropped).exclude(held_for_a_team).delete()
    UserSubscription.objects.filter(kept).update(needs_unread_recalc=True)
    logging.info(" ---> Ended %s own read states of team sites for %s people" % (len(rows), len(by_person)))


def returned_key(team_id, user_id, feed_id):
    """TRS:{team}:{user}:{feed}: what a return to shared joined of a person's own read stories of a site to the team's
    (RETURN_SITE), kept RETURNED_SECONDS for the catch up, which deletes it."""
    return "TRS:%s:%s:%s" % (team_id, user_id, feed_id)


def shared_state_on_return(team, returning, catching_up=False):
    """The rule for whose reads become the team's when sites that teammates read on their own are read with the team
    again, decided on 2026-11-30: read by anyone is read. returning is {feed_id: [user ids]}, for each site everyone who
    keeps their own read state of it and now reads it with the team, as the people who get it at that moment, the
    account holding the team's sites first among them. Call it under the team row lock.

    Each site's team read state becomes the union of theirs: a story any of them read is read for the team, and a manual
    unread of the team's of a story anyone read goes (RETURN_SITE). The team's read date of the site becomes the latest
    of theirs, since in a shared folder a mark by anyone is a mark for all, and the team's subscription is counted again
    once its people's own read states end. Who read a story stays what the team recorded of it (apps/team/reads.py):
    from read receipts the readers it named, and from a personal folder nobody, since nothing of a personal folder's
    reading was ever recorded. A person's own read state of a site they also follow on their own is the subscription
    that held it, the reading they brought to it when it started included.

    The moment a site is shared for someone, their reads and marks of it are the team's (apps/team/accounts.py). Their
    own read state is joined in, and catching_up joins again, RETURN_CATCH_UP later, only what reached their own since
    the first join, from a request already running when the site became shared, and only then do their own read
    states end. So no read is lost, and a story marked unread for the team in between is never read again by the
    join. Returns how many stories became read for the team."""
    holder_id = team.state_holder_id
    sites = sorted(returning)
    if not sites:
        return 0
    if not catching_up:
        dates = {
            (row["user_id"], row["feed_id"]): row["mark_read_date"]
            for row in UserSubscription.objects.filter(
                user_id__in=sorted(
                    {holder_id, *(user_id for people in returning.values() for user_id in people)}
                ),
                feed_id__in=sites,
            ).values("user_id", "feed_id", "mark_read_date")
        }
        for feed_id in sites:
            team_date = dates.get((holder_id, feed_id))
            latest = max(
                [date for date in [dates.get((user_id, feed_id)) for user_id in returning[feed_id]] if date]
                + ([team_date] if team_date else []),
                default=None,
            )
            if team_date and latest > team_date:
                UserSubscription.objects.filter(user_id=holder_id, feed_id=feed_id).update(
                    mark_read_date=latest
                )
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    return_site = r.register_script(RETURN_SITE)
    expires = _expires(sites)
    pipeline = r.pipeline()
    for feed_id in sites:
        keys = [
            "RS:%s:%s" % (holder_id, feed_id),
            "RS:%s" % holder_id,
            "uU:%s:%s" % (holder_id, feed_id),
            "uU:%s" % holder_id,
            "zU:%s:%s" % (holder_id, feed_id),
            "zUP:%s:%s" % (holder_id, feed_id),
        ]
        for user_id in returning[feed_id]:
            keys += ["RS:%s:%s" % (user_id, feed_id), returned_key(team.pk, user_id, feed_id)]
        return_site(
            keys=keys,
            args=[expires[feed_id], RETURNED_SECONDS, RETURNED_MARK, "1" if catching_up else ""],
            client=pipeline,
        )
    return sum(pipeline.execute())


def settle_read_rows_on_commit(team):
    """Once the change being made to this team commits, start and end its teammates' own read states (settle_read_rows),
    in a task, so the change's request pays for one row and one queued task. Call it in the change's transaction.
    """
    # read_rows.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which imports
    # this module.
    from apps.team.tasks import SettleTeamReadRows

    now = datetime.datetime.now()
    TeamReadRowSettling.objects.update_or_create(
        team_id=team.pk, defaults={"created_date": now, "progress_date": now}
    )
    team_id = team.pk
    transaction.on_commit(lambda: SettleTeamReadRows.delay(team_id=team_id))


def settle_read_rows(team_id, catching_up=False):
    """Settle a team's own read states: end every one whose reason went, join to the team's every one whose site its
    person now reads with the team and end it after the catch up (shared_state_on_return), and start every one the
    team's folders call for that hasn't started, SETTLE_PAGE_SIZE at a time. catching_up is the run RETURN_CATCH_UP after
    a join, which this queues whenever a join is waiting for it. The team's TeamReadRowSettling is forgotten once
    nothing waits, unless a change wrote it again meanwhile. Each step is a short transaction under the team row lock
    that reads the team, its folders and its people again and does only what they still call for, so a run can stop at
    any step and run again, and two runs at once each do part of the work. Returns (how many started, how many ended).
    """
    # read_rows.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which imports
    # this module.
    from apps.team.tasks import SettleTeamReadRows

    run_started = datetime.datetime.now()
    started = ended = 0
    waiting = False
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team:
            return started, ended
        if team.status != Team.STATUS_ACTIVE or not team.owner_id:
            ended = TeamReadRow.objects.filter(team_id=team.pk).count()
            end_team_read_rows(team.pk)
            missing, returning_sites = [], []
        else:
            modes = wanted_read_rows(team)
            existing = list(
                TeamReadRow.objects.filter(team_id=team.pk).values_list("pk", "user_id", "feed_id")
            )
            # read_rows.py: whoever no longer gets the site, or holds the team's sites now, gives the team nothing.
            ended = _end_unwanted(existing, modes, keep_shared=True)
            kept = {(user_id, feed_id) for _, user_id, feed_id in existing}
            returning_sites = sorted(
                {
                    feed_id
                    for user_id, feed_id in kept
                    if modes.get((user_id, feed_id)) == TeamFolder.MODE_SHARED
                }
            )
            missing = sorted(
                pair for pair, mode in modes.items() if mode in OWN_READ_MODES and pair not in kept
            )
        TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    for start in range(0, len(returning_sites), RETURN_PAGE_SIZE):
        joined, page_ended = _return_page(
            team_id, returning_sites[start : start + RETURN_PAGE_SIZE], catching_up
        )
        waiting = waiting or joined
        ended += page_ended
    for start in range(0, len(missing), SETTLE_PAGE_SIZE):
        page = missing[start : start + SETTLE_PAGE_SIZE]
        with transaction.atomic():
            team = Team.objects.select_for_update().filter(pk=team_id).first()
            if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
                break
            modes = wanted_read_rows(team, feed_ids={feed_id for _, feed_id in page})
            started += start_read_rows(
                team, team.state_holder_id, [pair for pair in page if modes.get(pair) in OWN_READ_MODES]
            )
            TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    if waiting:
        SettleTeamReadRows.apply_async(
            kwargs={"team_id": team_id, "catching_up": True}, countdown=RETURN_CATCH_UP.total_seconds()
        )
    else:
        TeamReadRowSettling.objects.filter(team_id=team_id, created_date__lte=run_started).delete()
    if started or ended:
        logging.info(
            " ---> Settled team %s's own read states: %s started, %s ended" % (team_id, started, ended)
        )
    return started, ended


def _return_page(team_id, feed_ids, catching_up):
    """One page of sites returning to shared (shared_state_on_return), under the team row lock, with the people who
    read each with the team now read again. A person's own read state of a site is joined to the team's the first time,
    and on the catch up joined again for what reached it since, then ended, the team's subscription marked to be
    counted again. Returns (whether a join waits for the catch up, how many ended)."""
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return False, 0
        modes = wanted_read_rows(team, feed_ids=feed_ids)
        rows = [
            (row_id, user_id, feed_id)
            for row_id, user_id, feed_id in TeamReadRow.objects.filter(
                team_id=team.pk, feed_id__in=feed_ids
            ).values_list("pk", "user_id", "feed_id")
            if modes.get((user_id, feed_id)) == TeamFolder.MODE_SHARED
        ]
        if not rows:
            return False, 0
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        pipeline = r.pipeline()
        for _, user_id, feed_id in rows:
            pipeline.exists(returned_key(team.pk, user_id, feed_id))
        joined_before = pipeline.execute()
        first, catch_up = {}, {}
        for (row_id, user_id, feed_id), was_joined in zip(rows, joined_before):
            if was_joined and catching_up:
                catch_up.setdefault(feed_id, []).append(user_id)
            elif not was_joined:
                first.setdefault(feed_id, []).append(user_id)
        if first:
            shared_state_on_return(team, first)
        ending = []
        if catch_up:
            shared_state_on_return(team, catch_up, catching_up=True)
            ending = [row for row in rows if row[2] in catch_up and row[1] in catch_up[row[2]]]
            _end(ending)
            UserSubscription.objects.filter(
                user_id=team.state_holder_id, feed_id__in=sorted(catch_up)
            ).update(needs_unread_recalc=True)
        TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    return len(rows) > len(ending), len(ending)


def finish_left_read_rows(now=None):
    """Queue the settling of every team whose TeamReadRowSettling no page has moved on for READ_ROWS_LEFT_AFTER: its
    task was lost between the commit and the queue, or ran out of retries (apps/team/tasks.py SettleTeamReadRows). Each
    is queued as a catch up, which READ_ROWS_LEFT_AFTER is well past."""
    from apps.team.tasks import SettleTeamReadRows

    cutoff = (now or datetime.datetime.now()) - READ_ROWS_LEFT_AFTER
    for team_id in list(
        TeamReadRowSettling.objects.filter(progress_date__lt=cutoff)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        SettleTeamReadRows.delay(team_id=team_id, catching_up=True)


def start_read_rows(team, holder_id, pairs):
    """Start these people's own read states of these sites, (user_id, feed_id) each, as copies of the team's read state
    on holder_id's subscriptions, in the caller's transaction or one of its own. Each pair is recorded first, so a pair
    another request or run is starting at the same moment waits for it and is then left to it, and only the pairs
    recorded here are copied: the person's subscription to the site is made from the team's, placed in none of their
    folders, or their own takes the later of the two read dates, and the team's read stories and manual unreads join
    theirs (START_SITE). Returns how many started."""
    if not pairs:
        return 0
    with transaction.atomic():
        team_rows = {
            row.feed_id: row
            for row in UserSubscription.objects.filter(
                user_id=holder_id, feed_id__in=sorted({feed_id for _, feed_id in pairs})
            ).only(
                "feed_id",
                "mark_read_date",
                "last_read_date",
                "oldest_unread_story_date",
                "unread_count_neutral",
                "unread_count_positive",
                "unread_count_negative",
            )
        }
        # read_rows.py: a site the holding account has no subscription to has no read state of the team's to start
        # from, and starts nothing.
        recorded = _record(team.pk, [pair for pair in pairs if pair[1] in team_rows])
        if not recorded:
            return 0
        feed_ids = sorted({feed_id for _, feed_id in recorded})
        people = sorted({user_id for user_id, _ in recorded})
        own_rows = {
            (row.user_id, row.feed_id): row
            for row in UserSubscription.objects.filter(user_id__in=people, feed_id__in=feed_ids).only(
                "user_id", "feed_id", "mark_read_date"
            )
        }
        made, moved = [], []
        for user_id, feed_id in recorded:
            team_row = team_rows[feed_id]
            own_row = own_rows.get((user_id, feed_id))
            if own_row is None:
                made.append(
                    UserSubscription(
                        user_id=user_id,
                        feed_id=feed_id,
                        active=True,
                        mark_read_date=team_row.mark_read_date,
                        last_read_date=team_row.last_read_date,
                        oldest_unread_story_date=team_row.oldest_unread_story_date,
                        unread_count_neutral=team_row.unread_count_neutral,
                        unread_count_positive=team_row.unread_count_positive,
                        unread_count_negative=team_row.unread_count_negative,
                        needs_unread_recalc=True,
                    )
                )
            else:
                own_row.mark_read_date = max(own_row.mark_read_date, team_row.mark_read_date)
                own_row.needs_unread_recalc = True
                moved.append(own_row)
        UserSubscription.objects.bulk_create(made, ignore_conflicts=True)
        if moved:
            UserSubscription.objects.bulk_update(moved, ["mark_read_date", "needs_unread_recalc"])
        _copy_read_state(holder_id, recorded)
    return len(recorded)


def _record(team_id, pairs):
    """Record these pairs as own read states of the team, each once whatever records it at the same moment: the pairs
    this insert recorded, in order. A pair a transaction not yet committed is recording waits for it."""
    now = datetime.datetime.now()
    values = []
    params = []
    for user_id, feed_id in pairs:
        values.append("(%s, %s, %s, %s)")
        params.extend([team_id, user_id, feed_id, now])
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO team_teamreadrow (team_id, user_id, feed_id, created_date) VALUES %s "
            "ON CONFLICT (user_id, feed_id) DO NOTHING RETURNING user_id, feed_id" % ", ".join(values),
            params,
        )
        return sorted(cursor.fetchall())


def _copy_read_state(holder_id, pairs):
    """The team's read stories and manual unreads of each site copied into the person's own (START_SITE), one script a
    pair, all in one round trip."""
    if not pairs:
        return
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    start_site = r.register_script(START_SITE)
    expires = _expires({feed_id for _, feed_id in pairs})
    pipeline = r.pipeline()
    for user_id, feed_id in pairs:
        start_site(
            keys=[
                "RS:%s:%s" % (holder_id, feed_id),
                "RS:%s:%s" % (user_id, feed_id),
                "RS:%s" % user_id,
                "uU:%s:%s" % (holder_id, feed_id),
                "uU:%s:%s" % (user_id, feed_id),
                "uU:%s" % user_id,
                "zU:%s:%s" % (user_id, feed_id),
                "zUP:%s:%s" % (user_id, feed_id),
            ],
            args=[expires[feed_id]],
            client=pipeline,
        )
    pipeline.execute()


def _expires(feed_ids):
    """{feed_id: seconds} each site's read stories are kept, as RUserStory.mark_read keeps them, in one query."""
    archived = dict(Feed.objects.filter(pk__in=list(feed_ids)).values_list("pk", "archive_subscribers"))
    return {
        feed_id: (
            settings.DAYS_OF_STORY_HASHES_ARCHIVE if archived.get(feed_id) else settings.DAYS_OF_STORY_HASHES
        )
        * 24
        * 60
        * 60
        for feed_id in feed_ids
    }
