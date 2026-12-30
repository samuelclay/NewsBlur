"""Team Groups (with folder sharing & Enterprise IdP/SCIM group sync), Client Workspaces, and
Preselected Folders/Groups at Invite Time (Step 23: Admin and security, Section 17).

Flat-team principle: strictly Owner + Member (no extra admin/viewer/billing-only roles). Every active teammate
can manage groups, workspaces, and invite preselections; Enterprise IdP group sync is gated to
Premium Team Enterprise (`PLAN_TEAM_ENTERPRISE`)."""

import re

from django.db import transaction

from apps.team.folders import TeamFolderTree, sees
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamFolderMember,
    TeamGroup,
    TeamGroupFolder,
    TeamGroupMember,
    TeamMember,
    TeamWorkspace,
)

MAX_GROUPS_PER_TEAM = 100
MAX_WORKSPACES_PER_TEAM = 100
HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _sync_group_folder_access(team, group):
    """Ensure every member of `group` has access (`TeamFolderMember`) to every folder shared with `group`.
    Rows created by a group record `granted_by_group_id=group.pk`; existing rows (such as direct shares
    with `granted_by_group_id=None`) are left untouched."""
    member_uids = list(TeamGroupMember.objects.filter(group=group).values_list("user_id", flat=True))
    folder_ids = list(TeamGroupFolder.objects.filter(group=group).values_list("team_folder_id", flat=True))
    if not member_uids or not folder_ids:
        return
    existing = set(
        TeamFolderMember.objects.filter(
            team_folder_id__in=folder_ids,
            user_id__in=member_uids,
            kind=TeamFolderMember.KIND_AUDIENCE,
        ).values_list("team_folder_id", "user_id")
    )
    to_create = [
        TeamFolderMember(
            team_folder_id=fid,
            user_id=uid,
            kind=TeamFolderMember.KIND_AUDIENCE,
            granted_by_group_id=group.pk,
        )
        for fid in folder_ids
        for uid in member_uids
        if (fid, uid) not in existing
    ]
    if to_create:
        TeamFolderMember.objects.bulk_create(to_create, ignore_conflicts=True)
        Team.bump_folders_version(team.pk)


def _revoke_group_folder_access(team, group_ids, user_ids=None, folder_ids=None):
    """Revoke `TeamFolderMember(kind=KIND_AUDIENCE)` rows previously granted by `group_ids`.
    Must be called after the corresponding `TeamGroupMember`, `TeamGroupFolder`, or `TeamGroup` deletions.
    If another remaining `TeamGroup` of `team` still links both the user and the folder, reassign
    `granted_by_group_id` to that group; otherwise delete the audience row and bump `team.folders_version`."""
    gids = [int(g) for g in group_ids if g is not None]
    if not gids:
        return 0
    qs = TeamFolderMember.objects.filter(
        team_folder__team_id=team.pk,
        kind=TeamFolderMember.KIND_AUDIENCE,
        granted_by_group_id__in=gids,
    )
    if user_ids is not None:
        qs = qs.filter(user_id__in=user_ids)
    if folder_ids is not None:
        qs = qs.filter(team_folder_id__in=folder_ids)
    candidates = list(qs)
    if not candidates:
        return 0

    cand_uids = {row.user_id for row in candidates}
    cand_fids = {row.team_folder_id for row in candidates}

    user_groups = {}
    for gid, uid in TeamGroupMember.objects.filter(group__team_id=team.pk, user_id__in=cand_uids).values_list(
        "group_id", "user_id"
    ):
        user_groups.setdefault(uid, set()).add(gid)

    folder_groups = {}
    for gid, fid in TeamGroupFolder.objects.filter(
        group__team_id=team.pk, team_folder_id__in=cand_fids
    ).values_list("group_id", "team_folder_id"):
        folder_groups.setdefault(fid, set()).add(gid)

    to_delete_pks = []
    for row in candidates:
        still_granted = user_groups.get(row.user_id, set()) & folder_groups.get(row.team_folder_id, set())
        if still_granted:
            replacement_gid = min(still_granted)
            if row.granted_by_group_id != replacement_gid:
                row.granted_by_group_id = replacement_gid
                row.save(update_fields=["granted_by_group_id"])
        else:
            to_delete_pks.append(row.pk)

    if to_delete_pks:
        TeamFolderMember.objects.filter(pk__in=to_delete_pks).delete()
        Team.bump_folders_version(team.pk)
    return len(to_delete_pks)


def apply_invite_preselections(team, user, invite):
    """Called inside `TeamInvite.accept` once the joiner gets their seat: joins preselected TeamGroups and
    grants access to preselected TeamFolders that the inviter can see."""
    tree = TeamFolderTree(team)
    inviter_id = getattr(invite, "created_by_id", None)

    def _inviter_can_see(fid):
        if fid not in tree.folders:
            return False
        audience = tree.effective_audience(fid)
        if inviter_id is not None:
            return sees(audience, inviter_id)
        return audience is None

    direct_fids = sorted(
        {int(f) for f in (invite.folder_ids or ()) if str(f).isdigit() and _inviter_can_see(int(f))}
    )
    group_ids = [int(g) for g in (invite.group_ids or ()) if str(g).isdigit()]

    changed = False
    for gid in group_ids:
        grp = TeamGroup.objects.filter(team_id=team.pk, pk=gid).first()
        if not grp:
            continue
        grp_fids = list(TeamGroupFolder.objects.filter(group=grp).values_list("team_folder_id", flat=True))
        if any(fid in tree.folders and not _inviter_can_see(fid) for fid in grp_fids):
            continue
        TeamGroupMember.objects.get_or_create(group=grp, user=user, defaults={"added_by": invite.created_by})
        for fid in grp_fids:
            if _inviter_can_see(fid):
                _, created = TeamFolderMember.objects.get_or_create(
                    team_folder_id=fid,
                    user=user,
                    kind=TeamFolderMember.KIND_AUDIENCE,
                    defaults={"granted_by_group_id": grp.pk},
                )
                if created:
                    changed = True

    for fid in direct_fids:
        row, created = TeamFolderMember.objects.get_or_create(
            team_folder_id=fid,
            user=user,
            kind=TeamFolderMember.KIND_AUDIENCE,
            defaults={"granted_by_group_id": None},
        )
        if created:
            changed = True
        elif row.granted_by_group_id is not None:
            row.granted_by_group_id = None
            row.save(update_fields=["granted_by_group_id"])

    if changed:
        Team.bump_folders_version(team.pk)


# ---------------------------------------------------------------------------
# Team Groups
# ---------------------------------------------------------------------------


def serialize_group(group, tree=None):
    members = [
        {"user_id": gm.user_id, "username": gm.user.username}
        for gm in group.members.select_related("user").order_by("user__username")
    ]
    folders = []
    for gf in group.folders.all():
        fid = gf.team_folder_id
        title = None
        if tree and fid in tree.folders:
            path = tree.path(fid)
            title = path[-1] if path else group.team.name
        folders.append({"folder_id": fid, "title": title or ("Folder #%s" % fid)})
    return {
        "id": group.pk,
        "name": group.name,
        "description": group.description or "",
        "external_id": group.external_id or "",
        "synced_from_idp": bool(group.synced_from_idp),
        "member_ids": [m["user_id"] for m in members],
        "members": members,
        "folder_ids": [f["folder_id"] for f in folders],
        "folders": folders,
        "created_at": int(group.created_date.timestamp()) if group.created_date else None,
    }


def list_groups(member):
    tree = TeamFolderTree(member.team)
    qs = TeamGroup.objects.filter(team_id=member.team_id).select_related("team").order_by("name")
    return {
        "groups": [serialize_group(g, tree=tree) for g in qs],
        "idp_sync_eligible": (
            member.team.plan == Team.PLAN_TEAM_ENTERPRISE and member.team.status == Team.STATUS_ACTIVE
        ),
        "can_edit": member.team.status == Team.STATUS_ACTIVE,
    }


def save_group(member, payload, group_id=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())[:80]
    if not name:
        return None, "invalid_group"
    description = (payload.get("description") or "").strip()[:240]

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        active_uids = set(
            TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
                "user_id", flat=True
            )
        )

        dup = TeamGroup.objects.filter(team_id=team.pk, name__iexact=name)
        if group_id:
            dup = dup.exclude(pk=group_id)
        if dup.exists():
            return None, "duplicate_group_name"

        if group_id:
            group = TeamGroup.objects.filter(team_id=team.pk, pk=group_id).first()
            if not group:
                return None, "not_found"
            existing_group_fids = list(
                TeamGroupFolder.objects.filter(group=group).values_list("team_folder_id", flat=True)
            )
            if any(
                fid in tree.folders and not sees(tree.effective_audience(fid), member.user_id)
                for fid in existing_group_fids
            ):
                return None, "not_found"
            action = "group_changed"
        else:
            if TeamGroup.objects.filter(team_id=team.pk).count() >= MAX_GROUPS_PER_TEAM:
                return None, "too_many_groups"
            group = TeamGroup(team=team, created_by=member.user)
            action = "group_created"

        group.name = name
        group.description = description
        group.save()

        removed_uids = set()
        if "member_ids" in payload and payload["member_ids"] is not None:
            want_uids = {int(u) for u in payload["member_ids"] if str(u).isdigit() and int(u) in active_uids}
            existing_uids = set(TeamGroupMember.objects.filter(group=group).values_list("user_id", flat=True))
            removed_uids = existing_uids - want_uids
            if removed_uids:
                TeamGroupMember.objects.filter(group=group, user_id__in=removed_uids).delete()
            for uid in want_uids - existing_uids:
                TeamGroupMember.objects.create(group=group, user_id=uid, added_by=member.user)

        removed_fids = set()
        if "folder_ids" in payload and payload["folder_ids"] is not None:
            want_fids = {
                int(f)
                for f in payload["folder_ids"]
                if str(f).isdigit()
                and int(f) in tree.folders
                and sees(tree.effective_audience(int(f)), member.user_id)
            }
            existing_fids = set(
                TeamGroupFolder.objects.filter(group=group).values_list("team_folder_id", flat=True)
            )
            removed_fids = existing_fids - want_fids
            if removed_fids:
                TeamGroupFolder.objects.filter(group=group, team_folder_id__in=removed_fids).delete()
            for fid in want_fids - existing_fids:
                TeamGroupFolder.objects.create(group=group, team_folder_id=fid)

        if removed_uids:
            _revoke_group_folder_access(team, [group.pk], user_ids=removed_uids)
        if removed_fids:
            _revoke_group_folder_access(team, [group.pk], folder_ids=removed_fids)

        _sync_group_folder_access(team, group)
        TeamActivity.log(team, member.user, action, group_id=group.pk, name=group.name)

    return serialize_group(group, tree=TeamFolderTree(member.team)), None


def delete_group(member, group_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        group = TeamGroup.objects.filter(team_id=team.pk, pk=group_id).first()
        if not group:
            return "not_found"
        tree = TeamFolderTree(team)
        existing_fids = list(
            TeamGroupFolder.objects.filter(group=group).values_list("team_folder_id", flat=True)
        )
        if any(
            fid in tree.folders and not sees(tree.effective_audience(fid), member.user_id)
            for fid in existing_fids
        ):
            return "not_found"
        name = group.name
        deleted_gid = group.pk
        group.delete()
        _revoke_group_folder_access(team, [deleted_gid])
        TeamActivity.log(team, member.user, "group_deleted", group_id=group_id, name=name)
    return None


def sync_idp_groups(member, groups_payload):
    """Enterprise-only IdP / SCIM group sync: reconciles `synced_from_idp=True` groups by `external_id` and
    assigns active teammates matched by email or username."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    if member.team.plan != Team.PLAN_TEAM_ENTERPRISE:
        return None, "enterprise_only"
    if not isinstance(groups_payload, list):
        return None, "invalid_group"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.plan != Team.PLAN_TEAM_ENTERPRISE or team.status != Team.STATUS_ACTIVE:
            return None, "enterprise_only"

        seats = list(
            TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).select_related("user")
        )
        by_email = {(s.user.email or "").strip().lower(): s.user_id for s in seats if s.user.email}
        by_username = {s.user.username.lower(): s.user_id for s in seats}

        seen_ext_ids = set()
        synced_count = 0
        removed_by_group = []
        for item in groups_payload[:MAX_GROUPS_PER_TEAM]:
            if not isinstance(item, dict):
                continue
            ext_id = str(item.get("external_id") or item.get("id") or "").strip()[:128]
            name = " ".join(str(item.get("name") or item.get("displayName") or "").split())[:80]
            if not ext_id or not name:
                continue
            seen_ext_ids.add(ext_id)
            grp = TeamGroup.objects.filter(team_id=team.pk, external_id=ext_id).first()
            if not grp:
                grp = TeamGroup.objects.filter(team_id=team.pk, name__iexact=name).first()
            if grp:
                grp.name = name
                grp.external_id = ext_id
                grp.synced_from_idp = True
                grp.save(update_fields=["name", "external_id", "synced_from_idp", "updated_date"])
            else:
                grp = TeamGroup.objects.create(
                    team=team,
                    name=name,
                    external_id=ext_id,
                    synced_from_idp=True,
                    created_by=member.user,
                )

            raw_members = item.get("members") or []
            want_uids = set()
            for ident in raw_members:
                key = str(ident or "").strip().lower()
                if key in by_email:
                    want_uids.add(by_email[key])
                elif key in by_username:
                    want_uids.add(by_username[key])
            existing = set(TeamGroupMember.objects.filter(group=grp).values_list("user_id", flat=True))
            removed_uids = existing - want_uids
            if removed_uids:
                TeamGroupMember.objects.filter(group=grp, user_id__in=removed_uids).delete()
                removed_by_group.append((grp.pk, removed_uids))
            for uid in want_uids - existing:
                TeamGroupMember.objects.create(group=grp, user_id=uid, added_by=member.user)
            _sync_group_folder_access(team, grp)
            synced_count += 1

        # Prune previously IdP-synced groups omitted from the full directory sync.
        pruned_qs = TeamGroup.objects.filter(team_id=team.pk, synced_from_idp=True).exclude(
            external_id__in=seen_ext_ids
        )
        pruned_gids = list(pruned_qs.values_list("pk", flat=True))
        _, deleted_map = pruned_qs.delete()
        removed_count = deleted_map.get("team.TeamGroup", 0)

        for gid, removed_uids in removed_by_group:
            _revoke_group_folder_access(team, [gid], user_ids=removed_uids)
        if pruned_gids:
            _revoke_group_folder_access(team, pruned_gids)

        TeamActivity.log(
            team,
            member.user,
            "idp_groups_synced",
            synced_count=synced_count,
            removed_count=removed_count,
        )

    return {"synced_count": synced_count, "removed_count": removed_count, **list_groups(member)}, None


# ---------------------------------------------------------------------------
# Client Workspaces
# ---------------------------------------------------------------------------


def serialize_workspace(ws, tree=None, channels_map=None, members_map=None, groups_map=None):
    folders = []
    for fid in ws.folder_ids or ():
        if tree and fid in tree.folders:
            path = tree.path(fid)
            folders.append({"folder_id": fid, "title": path[-1] if path else ws.team.name})
    channels = []
    for cid in ws.channel_ids or ():
        if channels_map and cid in channels_map:
            channels.append({"channel_id": cid, "name": channels_map[cid]})
    members = []
    for uid in ws.member_ids or ():
        if members_map and uid in members_map:
            members.append({"user_id": uid, "username": members_map[uid]})
    groups = []
    for gid in ws.group_ids or ():
        if groups_map and gid in groups_map:
            groups.append({"group_id": gid, "name": groups_map[gid]})
    return {
        "id": ws.pk,
        "name": ws.name,
        "client_name": ws.client_name or "",
        "description": ws.description or "",
        "color": ws.color or "#3B6B46",
        "folder_ids": [f["folder_id"] for f in folders],
        "folders": folders,
        "channel_ids": [c["channel_id"] for c in channels],
        "channels": channels,
        "member_ids": [m["user_id"] for m in members],
        "members": members,
        "group_ids": [g["group_id"] for g in groups],
        "groups": groups,
        "created_at": int(ws.created_date.timestamp()) if ws.created_date else None,
    }


def list_workspaces(member):
    tree = TeamFolderTree(member.team)
    channels_map = dict(TeamChannel.objects.filter(team_id=member.team_id).values_list("pk", "name"))
    members_map = dict(
        TeamMember.objects.filter(team_id=member.team_id, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", "user__username"
        )
    )
    groups_map = dict(TeamGroup.objects.filter(team_id=member.team_id).values_list("pk", "name"))
    qs = TeamWorkspace.objects.filter(team_id=member.team_id).select_related("team").order_by("name")
    return [
        serialize_workspace(
            ws, tree=tree, channels_map=channels_map, members_map=members_map, groups_map=groups_map
        )
        for ws in qs
    ]


def save_workspace(member, payload, workspace_id=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())[:120]
    if not name:
        return None, "invalid_workspace"
    client_name = " ".join((payload.get("client_name") or "").split())[:120]
    description = (payload.get("description") or "").strip()[:1000]
    raw_color = (payload.get("color") or "").strip()
    color = raw_color.upper() if raw_color and HEX_COLOR_RE.match(raw_color) else "#3B6B46"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        valid_cids = set(TeamChannel.objects.filter(team_id=team.pk).values_list("pk", flat=True))
        valid_uids = set(
            TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
                "user_id", flat=True
            )
        )
        valid_gids = set(TeamGroup.objects.filter(team_id=team.pk).values_list("pk", flat=True))

        dup = TeamWorkspace.objects.filter(team_id=team.pk, name__iexact=name)
        if workspace_id:
            dup = dup.exclude(pk=workspace_id)
        if dup.exists():
            return None, "duplicate_workspace_name"

        if workspace_id:
            ws = TeamWorkspace.objects.filter(team_id=team.pk, pk=workspace_id).first()
            if not ws:
                return None, "not_found"
            action = "workspace_changed"
        else:
            if TeamWorkspace.objects.filter(team_id=team.pk).count() >= MAX_WORKSPACES_PER_TEAM:
                return None, "too_many_workspaces"
            ws = TeamWorkspace(team=team, created_by=member.user)
            action = "workspace_created"

        fids = sorted(
            {int(f) for f in (payload.get("folder_ids") or ()) if str(f).isdigit() and int(f) in tree.folders}
        )
        cids = sorted(
            {int(c) for c in (payload.get("channel_ids") or ()) if str(c).isdigit() and int(c) in valid_cids}
        )
        uids = sorted(
            {int(u) for u in (payload.get("member_ids") or ()) if str(u).isdigit() and int(u) in valid_uids}
        )
        gids = sorted(
            {int(g) for g in (payload.get("group_ids") or ()) if str(g).isdigit() and int(g) in valid_gids}
        )

        ws.name = name
        ws.client_name = client_name
        ws.description = description
        ws.color = color
        ws.folder_ids = fids
        ws.channel_ids = cids
        ws.member_ids = uids
        ws.group_ids = gids
        ws.updated_by = member.user
        ws.save()

        TeamActivity.log(team, member.user, action, workspace_id=ws.pk, name=ws.name)

    all_ws = list_workspaces(member)
    saved = next((w for w in all_ws if w["id"] == ws.pk), None)
    return saved, None


def delete_workspace(member, workspace_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        ws = TeamWorkspace.objects.filter(team_id=team.pk, pk=workspace_id).first()
        if not ws:
            return "not_found"
        name = ws.name
        ws.delete()
        TeamActivity.log(team, member.user, "workspace_deleted", workspace_id=workspace_id, name=name)
    return None
