"""Changes to the team's folders (apps/team/views.py): making, renaming, moving and deleting a folder, who gets it, who
is assigned to it, its icon and its read mode. Sites go in and out of folders through apps/team/sites.py. The owner and managers
make them, and so do members while the team lets them (apps/team/models.py TeamMember.can_edit_folders). A member's
change acts only on the folders they see (apps/team/folders.py FolderReach): one they don't see is not found, and a
change that would take, move or narrow one along with a folder they see is refused with managed_by_team.

Every change locks the team row first (apps/team/sites.py lock_folder_change), so two teammates acting at once take
turns and each sees what the other changed. It raises the team's folders_version in its transaction, so nobody is
served their folders from before it, logs a TeamActivity naming who changed what, and once it commits tells everyone
whose feed list it changed to reload: those who saw the folder before the change or see it after. Each returns a
failure reason, or None once the change is made or there was nothing to change."""

import datetime

from django.db import transaction
from django.utils.translation import gettext_lazy

from apps.team.folders import (
    FolderReach,
    TeamFolderTree,
    reload_on_commit,
    seat_viewers,
    sees,
    team_folder_path_changed,
    team_seats,
)
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamNotificationRule,
)
from apps.team.notify_places import has_had_rules
from apps.team.notify_rules import rules_changed
from apps.team.read_rows import end_read_rows, settle_read_rows_on_commit
from apps.team.search_indexing import index_search_on_commit
from apps.team.sites import (
    TeamSites,
    end_unplaced_sites,
    lock_folder_change,
    sites_left,
)
from apps.team.x_feeds import X_SITE_REASONS, x_site_refusal_message
from utils.folder_paths import FOLDER_PATH_CHANGED

# folder_edits.py: a folder's flat path joins its titles with this (apps/reader/folders.py flatten_tree), and folder
# training, folder auto mark read and other settings are keyed by that path, so no title may hold it.
PATH_SEPARATOR = " - "

# folder_edits.py: what someone changing the team's folders is told for each failure reason here and in
# apps/team/sites.py, from the team dialog (apps/team/views.py) or a personal folder endpoint (apps/reader/views.py
# through apps/team/folder_requests.py).
FAILURE_MESSAGES = {
    "not_found": gettext_lazy("That team folder or site wasn't found. It may have just been changed."),
    "not_allowed": gettext_lazy("Only the team's owner and managers can change the team's folders."),
    # folder_edits.py: a member's change that would reach a team folder they don't see (apps/team/folders.py
    # FolderReach), told the way a member who can't change the team's folders is told, naming nothing of it.
    "managed_by_team": gettext_lazy("Managed by your team"),
    "team_inactive": gettext_lazy(
        "This team's plan has ended, so its folders can't be changed until the team is paid for again."
    ),
    "team_moving": gettext_lazy(
        "The team is moving to its new owner's account, which takes a few minutes. Try again once it's done."
    ),
    "invalid_folder_title": gettext_lazy("Give the folder a name of up to 255 characters, on one line."),
    "folder_title_dash": gettext_lazy("A folder's name can't contain \" - \". Try another name."),
    "folder_title_taken": gettext_lazy("There's already a folder with that name in the same place."),
    "folder_into_itself": gettext_lazy("A folder can't go inside itself or a folder inside it."),
    "top_level_folder": gettext_lazy(
        "The team's top level folder always holds the team's folders, so it can't be renamed, moved, deleted "
        "or shared with only some teammates."
    ),
    "invalid_audience": gettext_lazy("Share the folder with the whole team or with chosen teammates."),
    "not_teammate": gettext_lazy("Choose from the people on the team now."),
    "assignee_cannot_see": gettext_lazy("Only teammates who get this folder can be assigned to it."),
    "invalid_icon": gettext_lazy("That icon can't be used. Choose another one."),
    "invalid_read_mode": gettext_lazy("Choose how the folder is read: shared, read receipts or personal."),
    "missing_site": gettext_lazy("Enter a website address or a feed address."),
    "site_not_found": gettext_lazy(
        "That address doesn't point to an RSS feed or a website with an RSS feed."
    ),
    "site_banned": gettext_lazy("The publisher of this website has banned NewsBlur."),
    "private_address": gettext_lazy("This address points to a private or reserved network."),
    "not_by_id": gettext_lazy("This site can't be added by its id. Add it by its address."),
    "newsletter": gettext_lazy(
        "Newsletters arrive at one person's own address, so they stay in that person's folders."
    ),
    "daily_briefing": gettext_lazy(
        "A daily briefing is written for one person, so it stays in their folders."
    ),
    "private_branch": gettext_lazy(
        "This site's address is private to the person who follows it, so it stays in their folders."
    ),
    # folder_edits.py: what Move to team (apps/team/move_to_team.py) is told besides the reasons above.
    "missing_move": gettext_lazy("Choose one of your own folders or sites to move to the team."),
    "folder_changed": FOLDER_PATH_CHANGED,
    "nothing_to_move": gettext_lazy(
        "Everything in this folder stays in your own folders, so there's nothing to move to the team."
    ),
    "folder_not_shared": gettext_lazy(
        "This team folder isn't shared with you, so what you move into it would leave your feed list. Choose a "
        "folder you get, or have this one shared with you first."
    ),
}


def folder_failure(reason, team_id=None):
    """The answer to a refused change to the team's folders: {"code": -1, "reason", "message"}. A site past the
    team's site limit is told TeamSites.refusal_message, which names the team and its owner."""
    if reason == "site_limit":
        message = TeamSites(team_id).refusal_message()
    elif reason in X_SITE_REASONS:
        message = x_site_refusal_message(reason, team_id)
    else:
        message = str(FAILURE_MESSAGES[reason])
    return {"code": -1, "reason": reason, "message": message}


def clean_folder_title(title):
    """(title, None) for a title a team folder can have, trimmed: one line of at most TeamFolder.TITLE_MAX_LENGTH
    characters without PATH_SEPARATOR. (None, failure reason) otherwise."""
    title = (title or "").strip()
    if not title or len(title) > TeamFolder.TITLE_MAX_LENGTH or len(title.splitlines()) > 1:
        return None, "invalid_folder_title"
    if PATH_SEPARATOR in title:
        return None, "folder_title_dash"
    return title, None


def _folder(team, folder_id, reach):
    """(folder, None) for one of the team's folders below its top level folder that the change reaches, or (None,
    failure reason). One it doesn't reach is not found, as one that isn't there."""
    folder = TeamFolder.objects.filter(pk=folder_id, team_id=team.pk).first()
    if not folder or not reach.folder(folder.pk):
        return None, "not_found"
    if folder.parent_id is None:
        return None, "top_level_folder"
    return folder, None


def _folder_or_root(team, folder_id, reach):
    """(folder, None) for one of the team's folders that the change reaches, its top level folder when folder_id is
    None, which everyone sees, or (None, failure reason)."""
    if folder_id is None:
        return TeamFolder.root_of(team), None
    folder = TeamFolder.objects.filter(pk=folder_id, team_id=team.pk).first()
    if not folder or not reach.folder(folder.pk):
        return None, "not_found"
    return folder, None


def _seat_names(team):
    return {user_id: username for user_id, username, _ in team_seats(team)}


def _drop_unseen_assignments(tree, team=None):
    """Take each assignment away from the person if they no longer see its folder, with tree read after the change
    that narrowed who sees it. Also prunes removed assignees from any folder schedule. Returns their user ids.
    """
    unassigned = set()
    for folder_id in tree.folders:
        audience = tree.effective_audience(folder_id)
        unseen = {user_id for user_id in tree.assignees(folder_id) if not sees(audience, user_id)}
        if unseen:
            TeamFolderMember.objects.filter(
                team_folder_id=folder_id, kind=TeamFolderMember.KIND_ASSIGNED, user_id__in=unseen
            ).delete()
            unassigned |= unseen
            if team is not None and team.schedules_since is not None:
                from apps.team.schedules import prune_removed_assignees

                prune_removed_assignees(team, folder_id, tree.assignees(folder_id) - unseen)
    return sorted(unassigned)


def create_team_folder(member, parent_id, title):
    """Make a folder inside one of the team's folders, or in its top level folder when parent_id is None. It is
    seen by everyone who sees its parent and starts in shared read status (TeamFolder). Returns (folder, None), or
    (None, failure reason)."""
    title, reason = clean_folder_title(title)
    if reason:
        return None, reason
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return None, reason
        reach = FolderReach(team, seat)
        parent, reason = _folder_or_root(team, parent_id, reach)
        if reason:
            return None, reason
        reason = reach.title_refusal(team, parent.pk, title)
        if reason:
            return None, reason
        folder = TeamFolder.objects.create(team=team, parent=parent, title=title, created_by=seat.user)
        Team.bump_folders_version(team.pk)
        tree = TeamFolderTree(team)
        TeamActivity.log(
            team, seat.user, "folder_created", folder_id=folder.pk, folder_path=tree.path(folder.pk)
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(folder.pk)).values())
    return folder, None


def rename_team_folder(member, folder_id, title):
    """Give one of the team's folders a new title, for everyone who sees it. The team's top level folder takes the
    team's name (apps/team/models.py Team.rename)."""
    title, reason = clean_folder_title(title)
    if reason:
        return reason
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder(team, folder_id, reach)
        if reason:
            return reason
        if folder.title == title:
            return None
        reason = reach.title_refusal(team, folder.parent_id, title, folder.pk)
        if reason:
            return reason
        old_path = TeamFolderTree(team).path(folder.pk)
        new_path = old_path[:-1] + [title]
        folder.title = title
        folder.save(update_fields=["title", "updated_date"])
        TeamActivity.log(
            team, seat.user, "folder_renamed", folder_id=folder.pk, old_path=old_path, folder_path=new_path
        )
        team_folder_path_changed(team, old_path, new_path)
    return None


def move_team_folder(member, folder_id, parent_id):
    """Move one of the team's folders, with everything inside it, into another of its folders, or to its top level
    folder when parent_id is None, but never into itself or a folder inside it. Moved under a folder fewer people
    see, it is seen by fewer too, and whoever no longer sees a folder in it is no longer assigned to it. A member moves
    a folder they see into another they see, and never one holding a folder they don't see, whose place and audience
    would change with it."""
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder(team, folder_id, reach)
        if reason:
            return reason
        parent, reason = _folder_or_root(team, parent_id, reach)
        if reason:
            return reason
        if parent.pk == folder.parent_id:
            return None
        tree = reach.tree or TeamFolderTree(team)
        if parent.pk in tree.subtree(folder.pk):
            return "folder_into_itself"
        if not reach.whole(folder.pk):
            return "managed_by_team"
        reason = reach.title_refusal(team, parent.pk, folder.title, folder.pk)
        if reason:
            return reason
        old_path = tree.path(folder.pk)
        new_path = tree.path(parent.pk) + [folder.title]
        folder.parent = parent
        folder.save(update_fields=["parent", "updated_date"])
        unassigned = _drop_unseen_assignments(TeamFolderTree(team), team=team)
        TeamActivity.log(
            team,
            seat.user,
            "folder_moved",
            folder_id=folder.pk,
            old_path=old_path,
            folder_path=new_path,
            unassigned_user_ids=unassigned,
        )
        team_folder_path_changed(team, old_path, new_path)
        # folder_edits.py: moved under a folder more people see, its sites are seen by more people too.
        index_search_on_commit(team.pk)
        # folder_edits.py: and under one fewer see, fewer people read its sites (apps/team/read_rows.py).
        _read_rows_changed(team, tree.subtree(folder.pk))
    return None


def delete_team_folder(member, folder_id):
    """Delete one of the team's folders with every folder and site inside it, in one transaction. Its sites leave
    the team's folders the way apps/team/sites.py remove_team_site takes one out: the owner's subscription to a site
    no other team folder holds ends, unless one of the owner's own folders places it. The notification rules of the
    folders go with them, and the Activity entry counts them (rules), with the rule of each site no other team folder
    holds. Everyone who saw the folder is told to reload. A member deletes a folder they see, and never one holding a
    folder they don't see, which would go with it."""
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder(team, folder_id, reach)
        if reason:
            return reason
        if not reach.whole(folder.pk):
            return "managed_by_team"
        tree = reach.tree or TeamFolderTree(team)
        path = tree.path(folder.pk)
        folder_ids = tree.subtree(folder.pk)
        viewers = seat_viewers(team, tree.effective_audience(folder.pk))
        feed_ids = sorted(
            set(TeamFeed.objects.filter(team_folder_id__in=folder_ids).values_list("feed_id", flat=True))
        )
        rules = 0
        if has_had_rules(team):
            rules = TeamNotificationRule.objects.filter(
                team_id=team.pk, team_folder_id__in=folder_ids
            ).count()
        # folder_edits.py: the folders inside it, and every folder's sites, people and notification rule, go with it
        # (on_delete=CASCADE).
        folder.delete()
        if rules:
            rules_changed(team.pk)
        end_read_rows(team, feed_ids=feed_ids)
        settle_read_rows_on_commit(team)
        unplaced = end_unplaced_sites(team, feed_ids)
        rules += len(unplaced.rules)
        Team.bump_folders_version(team.pk)
        details = dict(
            folder_id=folder_id, folder_path=path, folder_count=len(folder_ids), site_count=len(feed_ids)
        )
        if rules:
            details["rules"] = rules
        TeamActivity.log(team, seat.user, "folder_deleted", **details)
        usernames = list(viewers.values())
        transaction.on_commit(lambda: sites_left(unplaced.ended_feed_ids, usernames))
    return None


def set_folder_audience(member, folder_id, audience, user_ids=()):
    """Share one of the team's folders with the whole team (TeamFolder.AUDIENCE_EVERYONE), or with the chosen
    teammates in user_ids (AUDIENCE_CHOSEN), each holding a seat now, and the owner always with them. The folders
    above it still narrow who sees it. Whoever no longer sees it, or a folder inside it, is no longer assigned to
    it. A member may leave themselves out, and the folder leaves their feed list with the change, as it would leave
    anyone else's. They never change who gets a folder holding one they don't see, whose audience would change with
    it."""
    if audience not in (TeamFolder.AUDIENCE_EVERYONE, TeamFolder.AUDIENCE_CHOSEN):
        return "invalid_audience"
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder(team, folder_id, reach)
        if reason:
            return reason
        seat_names = _seat_names(team)
        chosen = set(user_ids) if audience == TeamFolder.AUDIENCE_CHOSEN else set()
        if not chosen <= set(seat_names):
            return "not_teammate"
        if audience == TeamFolder.AUDIENCE_CHOSEN:
            chosen.add(team.owner_id)
        tree = reach.tree or TeamFolderTree(team)
        current = tree.people[TeamFolderMember.KIND_AUDIENCE][folder.pk] & set(seat_names)
        if folder.audience == audience and (
            audience == TeamFolder.AUDIENCE_EVERYONE or current | {team.owner_id} == chosen
        ):
            return None
        if not reach.whole(folder.pk):
            return "managed_by_team"
        audience_before = tree.effective_audience(folder.pk)
        folder.audience = audience
        folder.save(update_fields=["audience", "updated_date"])
        # folder_edits.py: the rows of someone who has left go too, so the audience is exactly what was chosen
        # without them.
        TeamFolderMember.objects.filter(team_folder=folder, kind=TeamFolderMember.KIND_AUDIENCE).delete()
        TeamFolderMember.objects.bulk_create(
            [
                TeamFolderMember(team_folder=folder, user_id=user_id, kind=TeamFolderMember.KIND_AUDIENCE)
                for user_id in sorted(chosen)
            ]
        )
        tree = TeamFolderTree(team)
        unassigned = _drop_unseen_assignments(tree, team=team)
        Team.bump_folders_version(team.pk)
        TeamActivity.log(
            team,
            seat.user,
            "folder_audience_changed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            audience=audience,
            user_ids=sorted(chosen),
            usernames=[seat_names[user_id] for user_id in sorted(chosen)],
            unassigned_user_ids=unassigned,
        )
        reload_on_commit(seat_viewers(team, audience_before, tree.effective_audience(folder.pk)).values())
        # folder_edits.py: shared with more people, its sites are seen by more people too.
        index_search_on_commit(team.pk)
        # folder_edits.py: and shared with fewer, fewer people read its sites (apps/team/read_rows.py).
        _read_rows_changed(team, tree.subtree(folder.pk))
    return None


def _read_rows_changed(team, folder_ids):
    """The people who see these folders may have changed: whoever no longer sees one of their sites in a team folder
    keeps no read state of their own for the team, and whoever reads one in a read receipts or personal folder now
    starts one once the change commits (apps/team/read_rows.py). Call it under the team row lock, once the change is
    made."""
    feed_ids = set(
        TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=folder_ids).values_list(
            "feed_id", flat=True
        )
    )
    if feed_ids:
        end_read_rows(team, feed_ids=feed_ids)
    settle_read_rows_on_commit(team)


def set_folder_read_mode(member, folder_id, read_mode):
    """Choose how one of the team's folders, or its top level folder when folder_id is None, is read: shared, with one
    read state for the team (TeamFolder.MODE_SHARED), read receipts, where each teammate keeps their own and everyone
    sees who has read each story, or personal, where each keeps their own and nobody sees anyone else's. A site in
    several folders someone sees takes the most shared of their modes. Everyone who sees the folder is told to reload,
    and once the change commits each teammate's own read state of its sites starts from the team's, or ends after the
    rule for whose reads become the team's when the folder returns to shared (apps/team/read_rows.py)."""
    if read_mode not in TeamFolder.MODE_ORDER:
        return "invalid_read_mode"
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder_or_root(team, folder_id, reach)
        if reason:
            return reason
        if folder.read_mode == read_mode:
            return None
        old_read_mode = folder.read_mode
        folder.read_mode = read_mode
        update_fields = ["read_mode", "updated_date"]
        if old_read_mode == TeamFolder.MODE_PERSONAL:
            # folder_edits.py: its reading is recorded from now on, which Coverage counts its assignees' days from
            # (apps/team/coverage.py). Its sites' reading teaches the team's relevance from the moment the task sees
            # the change (apps/team/read_rows.py _settle_taught).
            folder.read_mode_since = datetime.datetime.now()
            update_fields.append("read_mode_since")
        folder.save(update_fields=update_fields)
        Team.bump_folders_version(team.pk)
        tree = TeamFolderTree(team)
        TeamActivity.log(
            team,
            seat.user,
            "folder_read_mode_changed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            read_mode=read_mode,
            old_read_mode=old_read_mode,
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(folder.pk)).values())
        settle_read_rows_on_commit(team)
    return None


def set_folder_assignees(member, folder_id, user_ids):
    """Assign one of the team's folders, or its top level folder when folder_id is None, to exactly these
    teammates, each holding a seat and seeing the folder. Everyone who sees it is told to reload, since their feed
    list shows who is assigned."""
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder_or_root(team, folder_id, reach)
        if reason:
            return reason
        seat_names = _seat_names(team)
        assignees = set(user_ids)
        if not assignees <= set(seat_names):
            return "not_teammate"
        tree = TeamFolderTree(team)
        audience = tree.effective_audience(folder.pk)
        if not all(sees(audience, user_id) for user_id in assignees):
            return "assignee_cannot_see"
        if tree.assignees(folder.pk) & set(seat_names) == assignees:
            return None
        TeamFolderMember.objects.filter(team_folder=folder, kind=TeamFolderMember.KIND_ASSIGNED).delete()
        TeamFolderMember.objects.bulk_create(
            [
                TeamFolderMember(team_folder=folder, user_id=user_id, kind=TeamFolderMember.KIND_ASSIGNED)
                for user_id in sorted(assignees)
            ]
        )
        if team.schedules_since is not None:
            from apps.team.schedules import prune_removed_assignees

            prune_removed_assignees(team, folder.pk, assignees)
        Team.bump_folders_version(team.pk)
        TeamActivity.log(
            team,
            seat.user,
            "folder_assignees_changed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            user_ids=sorted(assignees),
            usernames=[seat_names[user_id] for user_id in sorted(assignees)],
        )
        reload_on_commit(seat_viewers(team, audience).values())
    return None


def set_folder_icon(member, folder_id, icon):
    """Give one of the team's folders, or its top level folder when folder_id is None, an icon: a payload cleaned
    by apps/reader/views.py _clean_icon_payload, the shape a personal folder's icon takes, where icon_type "none"
    takes the icon away. Everyone who sees the folder is told to reload."""
    values = {field: None if icon["icon_type"] == "none" else icon[field] for field in TeamFolder.ICON_FIELDS}
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        folder, reason = _folder_or_root(team, folder_id, reach)
        if reason:
            return reason
        if not put_folder_icon(folder, values):
            return None
        Team.bump_folders_version(team.pk)
        tree = TeamFolderTree(team)
        TeamActivity.log(
            team,
            seat.user,
            "folder_icon_changed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            icon_type=icon["icon_type"],
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(folder.pk)).values())
    return None


def put_folder_icon(folder, values):
    """Give one of the team's folders these icon fields, {field: value} for each of TeamFolder.ICON_FIELDS, all None
    for no icon, in the change's transaction under the team row lock. Only the icon fields are saved, and only when
    one of them differs. Returns whether they were. Raising folders_version, the Activity entry and telling anyone to
    reload are the caller's."""
    if all(getattr(folder, field) == value for field, value in values.items()):
        return False
    for field, value in values.items():
        setattr(folder, field, value)
    folder.save(update_fields=[*TeamFolder.ICON_FIELDS, "updated_date"])
    return True
