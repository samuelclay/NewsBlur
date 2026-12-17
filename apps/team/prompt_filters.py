"""Shared AI Prompt Filters on team folders (Step 22: Search and AI, Section 16).

Decisions locked in with Sam:
- Reuses NewsBlur's existing `MClassifierPrompt` stored under the team's shared training owner
  (`user_id = team.state_holder_id`, `feed_id = 0`, `folder_id = " - ".join([team.name] + tree.path(fid))`),
  matching `apps/team/accounts.py` and `apps/team/training.py` so filters score stories seamlessly across
  the whole team.
- Flat-team principle: any active teammate can add, edit, or delete shared AI prompt filters on any team
  folder they can see."""

from bson import ObjectId

from apps.analyzer.models import MClassifierPrompt
from apps.team.folders import TeamFolderTree, sees
from apps.team.models import Team, TeamActivity

MAX_PROMPT_LENGTH = 500
MAX_PROMPTS_PER_FOLDER = 25


def team_folder_classifier_key(team, tree, folder_id):
    """Canonical `MClassifierPrompt.folder_id` string for a team folder, matching `apps/team/accounts.py`."""
    path = tree.path(folder_id)
    return " - ".join([team.name] + list(path))


def _visible_folder_map(member):
    tree = TeamFolderTree(member.team)
    by_key = {}
    by_id = {}
    for fid in sorted(tree.folders.keys()):
        if not sees(tree.effective_audience(fid), member.user_id):
            continue
        key = team_folder_classifier_key(member.team, tree, fid)
        path = tree.path(fid)
        title = path[-1] if path else member.team.name
        info = {"folder_id": fid, "folder_key": key, "folder_title": title}
        by_key[key] = info
        by_id[fid] = info
    return tree, by_id, by_key


def serialize_prompt_filter(doc, folder_info):
    return {
        "id": str(doc.pk),
        "folder_id": folder_info["folder_id"],
        "folder_title": folder_info["folder_title"],
        "folder_key": doc.folder_id,
        "prompt": doc.prompt,
        "classifier_type": doc.classifier_type,
        "include_images": bool(doc.include_images),
        "created_at": int(doc.creation_date.timestamp()) if doc.creation_date else None,
    }


def list_folder_prompt_filters(member, folder_id=None):
    """List shared AI prompt filters on team folders visible to `member`."""
    owner_id = member.team.state_holder_id
    if not owner_id:
        return []
    _, by_id, by_key = _visible_folder_map(member)
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return []
        info = by_id.get(fid)
        if not info:
            return []
        target_keys = [info["folder_key"]]
    else:
        target_keys = list(by_key.keys())

    if not target_keys:
        return []

    rows = MClassifierPrompt.objects(user_id=owner_id, feed_id=0, folder_id__in=target_keys).order_by(
        "-creation_date"
    )
    out = []
    for doc in rows:
        info = by_key.get(doc.folder_id)
        if info:
            out.append(serialize_prompt_filter(doc, info))
    return out


def save_folder_prompt_filter(member, folder_id, prompt, classifier_type="focus", include_images=False):
    """Create or update a shared `MClassifierPrompt` on a visible team folder."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    owner_id = member.team.state_holder_id
    if not owner_id:
        return None, "team_inactive"

    clean_prompt = " ".join((prompt or "").split())
    if not clean_prompt or len(clean_prompt) > MAX_PROMPT_LENGTH:
        return None, "invalid_prompt_filter"
    ctype = (classifier_type or "focus").strip().lower()
    if ctype not in ("focus", "hidden"):
        return None, "invalid_prompt_filter"

    _, by_id, _ = _visible_folder_map(member)
    try:
        fid = int(folder_id)
    except (TypeError, ValueError):
        return None, "not_found"
    info = by_id.get(fid)
    if not info:
        return None, "not_found"

    existing_count = MClassifierPrompt.objects(
        user_id=owner_id, feed_id=0, folder_id=info["folder_key"]
    ).count()
    existing_same = MClassifierPrompt.objects(
        user_id=owner_id,
        feed_id=0,
        folder_id=info["folder_key"],
        prompt=clean_prompt,
        include_images=bool(include_images),
    ).first()
    if not existing_same and existing_count >= MAX_PROMPTS_PER_FOLDER:
        return None, "too_many_prompt_filters"

    MClassifierPrompt.set_training(
        user_id=owner_id,
        feed_id=0,
        prompt=clean_prompt,
        include_images=bool(include_images),
        classifier_type=ctype,
        folder_id=info["folder_key"],
    )
    doc = MClassifierPrompt.objects(
        user_id=owner_id,
        feed_id=0,
        folder_id=info["folder_key"],
        prompt=clean_prompt,
        include_images=bool(include_images),
    ).first()
    if not doc:
        return None, "invalid_prompt_filter"

    TeamActivity.log(
        member.team,
        member.user,
        "ai_prompt_filter_saved",
        folder_id=fid,
        folder_title=info["folder_title"],
        classifier_type=ctype,
        prompt=clean_prompt[:120],
    )
    return serialize_prompt_filter(doc, info), None


def delete_folder_prompt_filter(member, filter_id):
    """Delete a shared `MClassifierPrompt` on a visible team folder."""
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    owner_id = member.team.state_holder_id
    if not owner_id:
        return "team_inactive"
    try:
        oid = ObjectId(str(filter_id))
    except Exception:
        return "not_found"

    doc = MClassifierPrompt.objects(pk=oid, user_id=owner_id, feed_id=0).first()
    if not doc:
        return "not_found"
    _, _, by_key = _visible_folder_map(member)
    info = by_key.get(doc.folder_id)
    if not info:
        return "not_found"

    prompt_preview = (doc.prompt or "")[:120]
    doc.delete()
    TeamActivity.log(
        member.team,
        member.user,
        "ai_prompt_filter_deleted",
        folder_id=info["folder_id"],
        folder_title=info["folder_title"],
        prompt=prompt_preview,
    )
    return None
