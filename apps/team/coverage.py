"""The team's coverage (apps/team/views.py coverage): for each team folder the person asking can see, who is assigned
to it, how much of it is still to read, who last read in it and when, and when something new last arrived, with the
folders that need someone called out, and each teammate with the folders they are assigned to and when they last
read in one. Every teammate sees it, for the folders they see in their feed list, and the owner for every folder.

A folder's numbers are those of its sites and of the folders inside it that the person sees, each site once, the way
the feed list counts a folder (media/js/newsblur/models/folders.js unread_counts), muted sites left out. So the same
folder has the same numbers for everyone who sees the same folders inside it, and a folder inside it that someone
can't see adds nothing to theirs. Reads are the team's records of them (apps/team/reads.py): TL for each site's last
read, a bulk mark as read included, and TLR for each teammate's. What a folder's read mode lets Coverage show of it is
decided in one place, coverage_shows.

The whole answer costs the same few queries and Redis commands however many folders, sites and teammates the team
has: the folders and their people, the seats, the team's sites, the owner's subscriptions to them, both read records in
one round trip, and the names of former teammates who last read a folder when there are any."""

import datetime
import time

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Subquery

from apps.reader.models import UserSubscription
from apps.team.folders import TeamFolderTree, sees, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    profile_photos,
)
from apps.team.reads import coverage_reads

# coverage.py: how many days without a read Coverage waits before calling out a folder with stories still to read,
# unless someone who may change the team's folders chose another number within the bounds (set_stale_days).
STALE_DAYS_DEFAULT = 7
STALE_DAYS_MIN = 1
STALE_DAYS_MAX = 90

# coverage.py: what Coverage shows of a folder (coverage_shows): who is assigned to it, and the team's reading of it,
# what is still to read, who last read in it and when, and when something new last arrived.
SHOWS_ASSIGNEES = "assignees"
SHOWS_READING = "reading"

DAY_SECONDS = 24 * 60 * 60


def coverage_shows(read_mode):
    """What Coverage shows of a folder in this read mode. Every folder shows who is assigned, and is called out when it
    holds sites and nobody is. Only a shared folder, whose reading is the team's one read state, shows its reading,
    and only a folder that shows its reading is called out for going unread. A personal folder keeps each teammate's
    reading their own, so it shows who is assigned and nothing else, and a read receipts folder does the same until
    Coverage counts what nobody has read in one."""
    if read_mode == TeamFolder.MODE_SHARED:
        return frozenset((SHOWS_ASSIGNEES, SHOWS_READING))
    return frozenset((SHOWS_ASSIGNEES,))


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

    rows = {}
    if folder_ids:
        for feed_id, active, positive, neutral, negative, last_story_date in UserSubscription.objects.filter(
            user_id=team.state_holder_id,
            feed_id__in=Subquery(TeamFeed.objects.filter(team_id=team.pk).values("feed_id")),
        ).values_list(
            "feed_id",
            "active",
            "unread_count_positive",
            "unread_count_neutral",
            "unread_count_negative",
            "feed__last_story_date",
        ):
            rows[feed_id] = (active, positive, neutral, negative, last_story_date)
    last_reads, reader_reads = coverage_reads(team.pk)

    def counted(sites):
        """The sites the feed list counts: those the team hasn't muted."""
        return [feed_id for feed_id in sites if rows.get(feed_id, (True,))[0]]

    folders = []
    for folder_id in folder_ids:
        folder = tree.folders[folder_id]
        shows = coverage_shows(folder["read_mode"])
        assignees = sorted(tree.assignees(folder_id) & set(usernames))
        audience = audiences[folder_id]
        audience = TeamFolder.AUDIENCE_EVERYONE if audience is None else sorted(audience & set(usernames))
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
        }
        if SHOWS_READING in shows:
            sites = counted(sites_in[folder_id])
            unread = {"ps": 0, "nt": 0, "ng": 0}
            for feed_id in sites:
                _, positive, neutral, negative, _ = rows.get(feed_id, (True, 0, 0, 0, None))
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
            read_sites.update(counted(sites_in[entry["id"]]))
    last_read_by = {}
    for (reader_id, feed_id), when in reader_reads.items():
        if feed_id in read_sites and when > last_read_by.get(reader_id, 0):
            last_read_by[reader_id] = when
    people = [
        {
            "user_id": user_id,
            "username": username,
            "role": role,
            "photo_url": photos.get(user_id),
            "assigned": [entry["id"] for entry in folders if user_id in entry["assignees"]],
            "last_read": last_read_by.get(user_id),
        }
        for user_id, username, role in seats
    ]

    return {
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


def _unix(date):
    return int(date.strftime("%s")) if isinstance(date, datetime.datetime) else 0
