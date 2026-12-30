"""The team's coverage (apps/team/views.py coverage): for each team folder the person asking can see, who is assigned
to it, how much of it is still to read, who last read in it and when, and when something new last arrived, with the
folders that need someone called out, and each teammate with the folders they are assigned to and when they last
read in one. Every teammate sees it, for the folders they see in their feed list, and the owner for every folder.

A folder's numbers are those of its sites and of the folders inside it that the person sees, each site once, the way
the feed list counts a folder (media/js/newsblur/models/folders.js unread_counts), muted sites left out. So the same
folder has the same numbers for everyone who sees the same folders inside it, and a folder inside it that someone
can't see adds nothing to theirs. Reads are the team's records of them (apps/team/reads.py): TL for each site's last
read, a bulk mark as read included, and TLR for each teammate's. What a folder's read mode lets Coverage show of it is
decided in one place, coverage_shows, and each folder says which it is in its reading key:
- a shared folder (READING_TEAM) shows the team's one read state: its unread, last read, last arrival and stale,
  counting only the sites the team reads as one, those in a shared folder;
- a read receipts folder (READING_EACH) shows each assignee's own backlog (backlogs): their own counts of its sites
  they read with the team or in read receipts, their last read in it from TLR, whether they are caught up, and
  whether they have left it unread for the team's days, with how many are caught up and who is called out;
- a personal folder (READING_PRIVATE) shows who is assigned and nothing of anyone's reading.

A shared folder also shows its time to first read over the team's last counted days (apps/team/folder_days.py), and
is called out when its median is past SLOW_FIRST_READ_SECONDS, and each assignee's backlog in a read receipts folder
shows their own. Someone who sees every folder inside one gets the figure of all of them, and anyone else the figure of
the folder's own sites, so nothing of a folder they don't get reaches them.

The whole answer costs the same few queries and Redis commands however many folders, sites and teammates the team
has: the folders and their people, the seats, the team's sites, the owner's subscriptions to them, both read records in
one round trip, the names of former teammates who last read a folder when there are any, when a read receipts
folder with assignees is shown, one more for the assignees' own counts (_own_counts), and for a team whose days have
been counted, one for the last counted days (recent_figures)."""

import datetime
import time

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Exists, OuterRef, Subquery

from apps.reader.models import UserSubscription
from apps.team.folder_days import (
    SLOW_FIRST_READ_SECONDS,
    first_read_summary,
    reader_summary,
    recent_figures,
    trend_weeks,
)
from apps.team.folders import TEAM_SITE_MODES, TeamFolderTree, sees, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamReadRow,
    profile_photos,
)
from apps.team.reads import coverage_reads

# coverage.py: how many days without a read Coverage waits before calling out a folder with stories still to read,
# unless someone who may change the team's folders chose another number within the bounds (set_stale_days).
STALE_DAYS_DEFAULT = 7
STALE_DAYS_MIN = 1
STALE_DAYS_MAX = 90

# coverage.py: what Coverage shows of a folder (coverage_shows): who is assigned to it; the team's reading of it,
# what is still to read, who last read in it and when, and when something new last arrived; and each assignee's own
# backlog of it, what they have still to read, when they last read in it and whether they are caught up.
SHOWS_ASSIGNEES = "assignees"
SHOWS_READING = "reading"
SHOWS_BACKLOGS = "backlogs"

# coverage.py: how a folder's reading is shown (its "reading" key), for the web to say: the team's one read state
# (READING_TEAM), each assignee's own (READING_EACH), or nobody's, since reading in it is each teammate's own and
# private (READING_PRIVATE).
READING_TEAM = "team"
READING_EACH = "each"
READING_PRIVATE = "private"

DAY_SECONDS = 24 * 60 * 60


def coverage_shows(read_mode):
    """What Coverage shows of a folder in this read mode. Every folder shows who is assigned, and is called out when it
    holds sites and nobody is. A shared folder, whose reading is the team's one read state, shows that reading, and is
    called out for going unread. A read receipts folder, where everyone sees who read each story, shows each
    assignee's own backlog, and calls out each assignee who leaves it unread. A personal folder keeps each teammate's
    reading their own, so it shows who is assigned and nothing else."""
    if read_mode == TeamFolder.MODE_SHARED:
        return frozenset((SHOWS_ASSIGNEES, SHOWS_READING))
    if read_mode == TeamFolder.MODE_RECEIPTS:
        return frozenset((SHOWS_ASSIGNEES, SHOWS_BACKLOGS))
    return frozenset((SHOWS_ASSIGNEES,))


def reading_shown(shows):
    if SHOWS_READING in shows:
        return READING_TEAM
    if SHOWS_BACKLOGS in shows:
        return READING_EACH
    return READING_PRIVATE


def stale_days(team):
    return team.coverage_stale_days or STALE_DAYS_DEFAULT


def team_coverage(team, member, now=None):
    """Coverage as the seat member sees it: the folders they see, the team's first and each before the folders
    inside it, and everyone on the team now. Dates are Unix times."""
    now = int(now if now is not None else time.time())
    days = stale_days(team)
    tree = TeamFolderTree(team)
    seats = team_seats(team)
    usernames = {user_id: username for user_id, username, _ in seats}
    photos = profile_photos(list(usernames))
    feeds_of = tree.feeds_of()

    audiences = {folder_id: tree.effective_audience(folder_id) for folder_id in tree.walk()}
    folder_ids = [folder_id for folder_id, audience in audiences.items() if sees(audience, member.user_id)]
    shown = set(folder_ids)
    # coverage.py: each folder's sites and those of the folders inside it the person sees, the folders inside it
    # first, since the walk puts each folder before the folders inside it.
    sites_in = {}
    for folder_id in reversed(folder_ids):
        sites = set(feeds_of[folder_id])
        for child_id in tree.children[folder_id]:
            if child_id in shown:
                sites |= sites_in[child_id]
        sites_in[folder_id] = sites

    # coverage.py: the sites the team reads as one, those in a shared folder, whose read state is the subscription
    # holding them for the team. In a read receipts or personal folder alone that subscription is its holder's own
    # reading, which a folder's team numbers never count.
    team_read_sites = {
        feed_id
        for folder_id in tree.walk()
        if tree.folders[folder_id]["read_mode"] == TeamFolder.MODE_SHARED
        for feed_id in feeds_of[folder_id]
    }

    rows = {}
    if folder_ids:
        for (
            feed_id,
            active,
            positive,
            neutral,
            negative,
            last_story_date,
            waits,
        ) in UserSubscription.objects.filter(
            user_id=team.state_holder_id,
            feed_id__in=Subquery(TeamFeed.objects.filter(team_id=team.pk).values("feed_id")),
        ).values_list(
            "feed_id",
            "active",
            "unread_count_positive",
            "unread_count_neutral",
            "unread_count_negative",
            "feed__last_story_date",
            "needs_unread_recalc",
        ):
            rows[feed_id] = (active, positive, neutral, negative, last_story_date, waits)
    last_reads, reader_reads = coverage_reads(team.pk)

    def counted(sites):
        """The sites the feed list counts: those the team hasn't muted."""
        return [feed_id for feed_id in sites if rows.get(feed_id, (True,))[0]]

    def team_counted(sites):
        """The sites whose reading is the team's one read state, among those the feed list counts."""
        return [feed_id for feed_id in counted(sites) if feed_id in team_read_sites]

    # coverage.py: schedules and Time off, read only for teams that have ever used them (zero queries otherwise).
    schedules = {}
    open_time_off = []
    time_off_map = {}
    if team.schedules_since is not None:
        from apps.team.schedules import (
            active_time_off_map,
            evaluate_duty,
            load_open_time_off,
            load_team_schedules,
            nearest_schedule,
            weekly_gaps_hours,
        )

        schedules = load_team_schedules(team)
        open_time_off = load_open_time_off(team)
        for item in open_time_off:
            item["username"] = usernames.get(item["user_id"])
        time_off_map = active_time_off_map([row for row in open_time_off if row["active"]])

    # coverage.py: how each assignee of a read receipts folder this person sees reads each of its sites, and their own
    # counts of those they read on a read state of their own, asked only when there is such a folder.
    backlog_folders = [
        folder_id
        for folder_id in folder_ids
        if SHOWS_BACKLOGS in coverage_shows(tree.folders[folder_id]["read_mode"])
    ]
    seat_ids = set(usernames)
    backlog_people = {
        user_id
        for folder_id in backlog_folders
        for user_id in (
            tree.effective_assignees(folder_id, time_off_map, seat_ids=seat_ids)
            if time_off_map
            else (tree.assignees(folder_id) & seat_ids)
        )
    }
    backlog_sites = {feed_id for folder_id in backlog_folders for feed_id in counted(sites_in[folder_id])}
    modes = tree.site_modes(backlog_people, backlog_sites) if backlog_people and backlog_sites else {}
    own_counts = _own_counts(team, modes)

    # coverage.py: time to first read over the team's last counted days, for the folders whose reading or backlogs
    # this person sees.
    figures = recent_figures(
        team,
        [
            folder_id
            for folder_id in folder_ids
            if coverage_shows(tree.folders[folder_id]["read_mode"]) & {SHOWS_READING, SHOWS_BACKLOGS}
        ],
    )

    def first_read_figure(folder_id):
        """The folder's figure this person reads: of it and every folder inside it when they see them all, and else
        of its own sites."""
        own, whole = figures[folder_id]
        return whole if all(inner_id in shown for inner_id in tree.subtree(folder_id)) else own

    def backlog(folder, folder_id, user_id):
        """One assignee's own backlog of a read receipts folder: their counts of its sites they read with the team or
        in read receipts, never one they get only in a personal folder."""
        unread = {"ps": 0, "nt": 0, "ng": 0}
        recount_pending = False
        sites = []
        for feed_id in counted(sites_in[folder_id]):
            if modes.get((user_id, feed_id)) not in TEAM_SITE_MODES:
                continue
            sites.append(feed_id)
            if (user_id, feed_id) in own_counts:
                positive, neutral, negative, waits = own_counts[(user_id, feed_id)]
                recount_pending = recount_pending or waits
            else:
                # coverage.py: the team's counts, for a site they read with the team, for one whose own read state has
                # yet to start, which they read the team's until it does (apps/team/read_rows.py), and for the account
                # holding the team's sites, whose own reading the team's subscription is: waiting for a recount when
                # that subscription is.
                _, positive, neutral, negative, _, waits = rows.get(feed_id, (True, 0, 0, 0, None, False))
                recount_pending = recount_pending or waits
            unread["ps"] += positive
            unread["nt"] += neutral
            unread["ng"] += negative
        reads = [reader_reads[(user_id, feed_id)] for feed_id in sites if (user_id, feed_id) in reader_reads]
        last_read = max(reads) if reads else None
        # coverage.py: a count that waits for the person's next feed list may hold stories that arrived since it
        # was counted, so it is never taken for caught up.
        to_read = unread["ps"] + unread["nt"] > 0 or recount_pending
        # coverage.py: nobody has had the days to read a folder made, or one that stopped being personal, more
        # recently than that. Reading in a personal folder is never recorded.
        last_seen = max(last_read or 0, _unix(folder["created_date"]), _unix(folder["read_mode_since"]))
        return {
            "user_id": user_id,
            "unread": unread,
            "recount_pending": recount_pending,
            "last_read": last_read,
            "caught_up": not to_read,
            "stale": to_read and last_seen <= now - days * DAY_SECONDS,
        }

    folders = []
    for folder_id in folder_ids:
        folder = tree.folders[folder_id]
        shows = coverage_shows(folder["read_mode"])
        assignees = sorted(tree.assignees(folder_id) & seat_ids)
        eff_assignees = (
            sorted(tree.effective_assignees(folder_id, time_off_map, seat_ids=seat_ids))
            if time_off_map
            else assignees
        )
        audience = audiences[folder_id]
        viewers = seat_ids if audience is None else (audience & seat_ids)
        audience = TeamFolder.AUDIENCE_EVERYONE if audience is None else sorted(viewers)
        entry = {
            "id": folder_id,
            "parent_id": folder["parent_id"],
            "title": team.name if folder_id == tree.root_id else folder["title"],
            "path": tree.path(folder_id),
            "read_mode": folder["read_mode"],
            # coverage.py: who gets the folder, the folders above it counted, and its own sites, as the Folders
            # listing gives them (apps/team/folders.py team_folder_listing), for the folders this person sees.
            "audience": audience,
            "own_sites": len(feeds_of[folder_id]),
            "feed_ids": list(feeds_of[folder_id]),
            "shows_reading": SHOWS_READING in shows,
            "assignees": assignees,
            "sites": len(sites_in[folder_id]),
            "unread": None,
            "last_read": None,
            "last_story_date": None,
            "unassigned": SHOWS_ASSIGNEES in shows and not assignees and bool(feeds_of[folder_id]),
            "stale": False,
            "reading": reading_shown(shows),
            "backlogs": None,
            "caught_up": None,
            "stale_assignees": None,
        }
        if team.schedules_since is not None:
            entry["effective_assignees"] = eff_assignees
            own_sched = schedules.get(folder_id)
            sched_fid, inherited_plan = nearest_schedule(tree, schedules, folder_id)
            entry["schedule"] = own_sched
            entry["schedule_folder_id"] = sched_fid
            if inherited_plan is not None:
                sched_assignees = sorted(tree.assignees(sched_fid) & seat_ids)
                duty = evaluate_duty(
                    inherited_plan,
                    sched_fid,
                    sched_assignees,
                    at=now,
                    time_off_map=time_off_map,
                    viewers=viewers,
                )
                entry["on_duty"] = duty["scheduled"]
                entry["schedule_fallback"] = duty["fallback"]
                entry["next_change"] = duty["next_change"]
                entry["next_on_duty"] = duty["next_on_duty"]
                entry["gaps_hours"] = weekly_gaps_hours(inherited_plan, sched_assignees)
        if SHOWS_BACKLOGS in shows:
            backlogs = [backlog(folder, folder_id, user_id) for user_id in eff_assignees]
            # coverage.py: from the team's first counted day (apps/team/folder_days.py), each assignee's own time to
            # first read.
            if figures is not None:
                figure = first_read_figure(folder_id)
                for each in backlogs:
                    each["first_read"] = reader_summary(figure, each["user_id"])
            entry.update(
                backlogs=backlogs,
                caught_up=sum(1 for each in backlogs if each["caught_up"]),
                stale_assignees=[each["user_id"] for each in backlogs if each["stale"]],
            )
        if SHOWS_READING in shows:
            sites = team_counted(sites_in[folder_id])
            unread = {"ps": 0, "nt": 0, "ng": 0}
            for feed_id in sites:
                _, positive, neutral, negative, _, _ = rows.get(feed_id, (True, 0, 0, 0, None, False))
                unread["ps"] += positive
                unread["nt"] += neutral
                unread["ng"] += negative
            reads = [last_reads[feed_id] for feed_id in sites if feed_id in last_reads]
            last_read = max(reads, key=lambda read: (read[1], read[0])) if reads else None
            arrivals = [rows[feed_id][4] for feed_id in sites if feed_id in rows and rows[feed_id][4]]
            # coverage.py: nobody has had the days to read a folder made more recently than that.
            last_seen = max(last_read[1] if last_read else 0, _unix(folder["created_date"]))
            entry.update(
                unread=unread,
                last_read=last_read and {"user_id": last_read[0], "date": last_read[1]},
                last_story_date=_unix(max(arrivals)) if arrivals else None,
                stale=unread["ps"] + unread["nt"] > 0 and last_seen <= now - days * DAY_SECONDS,
            )
            # coverage.py: from the team's first counted day, the folder's time to first read, and whether it is slow
            # enough to call out.
            if figures is not None:
                first_read = first_read_summary(first_read_figure(folder_id))
                entry.update(
                    first_read=first_read,
                    slow=(first_read["median_seconds"] or 0) > SLOW_FIRST_READ_SECONDS,
                )
        folders.append(entry)

    # coverage.py: a folder's last reader may have left the team since, and is still named.
    reader_ids = {entry["last_read"]["user_id"] for entry in folders if entry["last_read"]}
    former = {}
    if reader_ids - set(usernames):
        former = dict(
            User.objects.filter(pk__in=sorted(reader_ids - set(usernames))).values_list("pk", "username")
        )
    for entry in folders:
        if entry["last_read"]:
            reader_id = entry["last_read"]["user_id"]
            entry["last_read"]["username"] = usernames.get(reader_id) or former.get(reader_id)

    # coverage.py: a teammate's last read counts only sites in folders the person sees whose reading Coverage shows.
    read_sites = set()
    for entry in folders:
        if entry["shows_reading"]:
            read_sites.update(team_counted(sites_in[entry["id"]]))
    last_read_by = {}
    for (reader_id, feed_id), when in reader_reads.items():
        if feed_id in read_sites and when > last_read_by.get(reader_id, 0):
            last_read_by[reader_id] = when
    time_off_by_user = {}
    for item in open_time_off:
        # coverage.py: prefer active Time off over an upcoming one when showing a teammate's status.
        prev = time_off_by_user.get(item["user_id"])
        if prev is None or (item["active"] and not prev["active"]):
            time_off_by_user[item["user_id"]] = item
    people = []
    for user_id, username, role in seats:
        person_entry = {
            "user_id": user_id,
            "username": username,
            "role": role,
            "photo_url": photos.get(user_id),
            "assigned": [entry["id"] for entry in folders if user_id in entry["assignees"]],
            "last_read": last_read_by.get(user_id),
        }
        if team.schedules_since is not None:
            person_entry["on_duty_in"] = [
                entry["id"] for entry in folders if user_id in (entry.get("on_duty") or ())
            ]
            person_entry["time_off"] = time_off_by_user.get(user_id)
        people.append(person_entry)

    answer = {
        "team_id": team.pk,
        "as_of": now,
        # coverage.py: who may assign and set the days is who may change the team's folders.
        "can_edit": member.can_edit_folders(team),
        "stale_days": days,
        "stale_days_editors": [
            user_id for user_id, _, role in seats if TeamMember.role_edits_folders(role, team)
        ],
        "people": people,
        "folders": folders,
    }
    if team.schedules_since is not None:
        answer["time_off"] = open_time_off
    return answer


def set_stale_days(member, days):
    """Someone who may change the team's folders (TeamMember.can_edit_folders) sets how many days Coverage waits before
    calling out a folder that goes unread, logged in the team's activity. A failure reason, or None once it is set or
    was already that number. The seat and the team are read again under the team row lock, so someone made a member,
    or a member whose team stopped letting members change its folders, while their change waits is refused."""
    if not STALE_DAYS_MIN <= days <= STALE_DAYS_MAX:
        return "invalid_stale_days"
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        seat = (
            TeamMember.objects.select_related("user")
            .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
            .first()
        )
        if not team or not seat:
            return "not_found"
        if not seat.can_edit_folders(team):
            return "not_allowed"
        old_days = stale_days(team)
        if days == old_days:
            return None
        Team.objects.filter(pk=team.pk).update(coverage_stale_days=days)
        TeamActivity.log(team, seat.user, "coverage_stale_days_changed", days=days, old_days=old_days)
    return None


def coverage_trend(team, member, folder_id):
    """One folder's time to first read over its last weeks (apps/team/folder_days.py trend_weeks) as the seat member
    sees it: of the folder and every folder inside it when they see them all, of its own sites otherwise, and for a
    personal folder only how many stories came in. None for a folder they don't see, as for one that isn't there. The
    folders and their people, and one query for the rows of a team whose days have been counted."""
    tree = TeamFolderTree(team)
    if folder_id not in tree.folders or not sees(tree.effective_audience(folder_id), member.user_id):
        return None
    whole = all(
        sees(tree.effective_audience(inner_id), member.user_id) for inner_id in tree.subtree(folder_id)
    )
    shows = coverage_shows(tree.folders[folder_id]["read_mode"])
    reading = reading_shown(shows)
    return {
        "folder_id": folder_id,
        "reading": reading,
        "whole": whole,
        "through": team.folder_days_through.isoformat() if team.folder_days_through else None,
        "weeks": trend_weeks(team, folder_id, whole, reading != READING_PRIVATE),
    }


def _own_counts(team, modes):
    """{(user id, feed id): (positive, neutral, negative, whether the count waits for a recount)} of the own read
    states (apps/team/read_rows.py) that have started of the read receipts sites in modes, {(user id, feed id): the
    most shared mode that person reads the site in} (TeamFolderTree.site_modes), for everyone but the account holding
    the team's sites, who reads the team's own subscription. One query, and none when nobody keeps such a read state.
    The fetcher counts only the team's subscription of a site that has new stories and flags these for their person's
    next feed list (utils/feed_fetcher.py), so a flagged count is the one their last feed list or mark counted.
    """
    pairs = {
        pair
        for pair, mode in modes.items()
        if mode == TeamFolder.MODE_RECEIPTS and pair[0] != team.state_holder_id
    }
    if not pairs:
        return {}
    started = TeamReadRow.objects.filter(
        team_id=team.pk, user_id=OuterRef("user_id"), feed_id=OuterRef("feed_id")
    )
    counts = {}
    for user_id, feed_id, positive, neutral, negative, waits in (
        UserSubscription.objects.filter(
            user_id__in=sorted({user_id for user_id, _ in pairs}),
            feed_id__in=sorted({feed_id for _, feed_id in pairs}),
        )
        .filter(Exists(started))
        .values_list(
            "user_id",
            "feed_id",
            "unread_count_positive",
            "unread_count_neutral",
            "unread_count_negative",
            "needs_unread_recalc",
        )
    ):
        if (user_id, feed_id) in pairs:
            counts[(user_id, feed_id)] = (positive, neutral, negative, waits)
    return counts


def _unix(date):
    return int(date.strftime("%s")) if isinstance(date, datetime.datetime) else 0
