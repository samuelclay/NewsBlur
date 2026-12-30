"""Team Library and flat-team Site Suggestions queue (Step 21: Sources, Section 15).

Decisions locked in with Sam:
- Team Library shows sites currently in team folders PLUS sites teammates explicitly submit to the library,
  with one-click Add to any team folder. A teammate's private feeds NEVER appear in the team library.
- Flat-team Suggestions queue: any active teammate can add directly OR drop a site in Suggestions with an
  optional note & target folder, and any active teammate can Approve & Add or Dismiss any suggestion."""

import datetime

from django.db import transaction

from apps.reader.subscription_batch import BANNED_URLS, team_site_refusals
from apps.rss_feeds.models import Feed
from apps.team.folders import TeamFolderTree, sees, visible_team_site_ids
from apps.team.media_sources import (
    classify_and_normalize_source,
    detect_source_kind,
    get_or_create_feed_for_url,
)
from apps.team.models import Team, TeamActivity, TeamFeed, TeamFolder, TeamLibraryEntry, TeamSiteSuggestion
from apps.team.sites import add_team_site, personal_site_reason

MAX_LIBRARY_ENTRIES = 500
MAX_PENDING_SUGGESTIONS = 200


def list_team_library(member, query="", category=""):
    """Build the team's shared library: feeds in team folders visible to `member` + explicitly submitted
    TeamLibraryEntry rows. Private personal UserSubscriptions and restricted team folders the member
    cannot see are NEVER read or returned here."""
    tree = TeamFolderTree(member.team)
    visible_folder_ids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    folder_links = (
        list(
            TeamFeed.objects.filter(
                team_id=member.team_id, team_folder_id__in=visible_folder_ids
            ).values_list("feed_id", "team_folder_id")
        )
        if visible_folder_ids
        else []
    )
    feed_folders = {}
    for feed_id, fid in folder_links:
        path = tree.path(fid) if fid in tree.folders else []
        feed_folders.setdefault(feed_id, []).append(
            {"folder_id": fid, "title": path[-1] if path else member.team.name}
        )

    feeds_by_id = {f.pk: f for f in Feed.objects.filter(pk__in=feed_folders.keys())}
    entries = list(
        TeamLibraryEntry.objects.filter(team_id=member.team_id)
        .select_related("feed", "submitted_by")
        .order_by("-created_date")
    )

    # Deduplicate by normalized feed_address while preserving folder membership + library metadata.
    by_address = {}
    for feed_id, folders in feed_folders.items():
        feed = feeds_by_id.get(feed_id)
        if not feed:
            continue
        addr = (feed.feed_address or "").strip()
        if not addr:
            continue
        by_address[addr] = {
            "entry_id": None,
            "feed_id": feed.pk,
            "feed_address": addr,
            "feed_link": feed.feed_link or "",
            "title": feed.feed_title or addr,
            "description": "",
            "category": "",
            "source_kind": detect_source_kind(addr, feed.feed_title or ""),
            "in_team_folders": folders,
            "submitted_by": None,
            "can_remove": False,
        }

    for entry in entries:
        addr = (entry.feed_address or "").strip()
        existing = by_address.get(addr)
        if existing:
            existing["entry_id"] = entry.pk
            existing["description"] = entry.description or existing["description"]
            existing["category"] = entry.category or existing["category"]
            existing["submitted_by"] = entry.submitted_by.username if entry.submitted_by else None
            existing["can_remove"] = True
            if entry.title and not existing["title"]:
                existing["title"] = entry.title
        else:
            feed = entry.feed
            by_address[addr] = {
                "entry_id": entry.pk,
                "feed_id": feed.pk if feed else None,
                "feed_address": addr,
                "feed_link": (feed.feed_link if feed else "") or "",
                "title": entry.title or (feed.feed_title if feed else "") or addr,
                "description": entry.description or "",
                "category": entry.category or "",
                "source_kind": entry.source_kind or detect_source_kind(addr, entry.title or ""),
                "in_team_folders": [],
                "submitted_by": entry.submitted_by.username if entry.submitted_by else None,
                "can_remove": True,
            }

    q_low = " ".join((query or "").split()).lower()
    cat_low = (category or "").strip().lower()
    items = []
    categories = set()
    for item in by_address.values():
        if item["category"]:
            categories.add(item["category"])
        if cat_low and item["category"].lower() != cat_low:
            continue
        if q_low:
            haystack = " ".join(
                [
                    item["title"],
                    item["feed_address"],
                    item["description"],
                    item["category"],
                    item["source_kind"],
                ]
            ).lower()
            if q_low not in haystack:
                continue
        items.append(item)

    items.sort(key=lambda x: (0 if x["in_team_folders"] else 1, x["title"].lower()))
    return {
        "items": items,
        "categories": sorted(categories),
        "can_edit": member.team.status == Team.STATUS_ACTIVE,
    }


def submit_to_library(member, raw_url, title="", description="", category=""):
    """Submit a site into the team's shared library so teammates can browse and one-click add it."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    feed_url, kind, default_title, err = classify_and_normalize_source(raw_url)
    if err:
        return None, err

    clean_title = " ".join((title or "").split())[:200] or default_title
    clean_desc = (description or "").strip()[:500]
    clean_cat = " ".join((category or "").split())[:80]

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        existing = TeamLibraryEntry.objects.filter(team_id=team.pk, feed_address=feed_url).first()
        if not existing and TeamLibraryEntry.objects.filter(team_id=team.pk).count() >= MAX_LIBRARY_ENTRIES:
            return None, "library_full"
        feed = Feed.objects.filter(feed_address=feed_url).first()
        entry, created = TeamLibraryEntry.objects.update_or_create(
            team=team,
            feed_address=feed_url,
            defaults={
                "feed": feed,
                "title": clean_title,
                "description": clean_desc,
                "category": clean_cat,
                "source_kind": kind,
                "submitted_by": member.user,
            },
        )
        TeamActivity.log(
            team,
            member.user,
            "library_site_added",
            entry_id=entry.pk,
            title=entry.title,
            created=created,
        )
    return {
        "entry_id": entry.pk,
        "feed_id": entry.feed_id,
        "feed_address": entry.feed_address,
        "title": entry.title,
        "description": entry.description,
        "category": entry.category,
        "source_kind": entry.source_kind,
        "submitted_by": member.user.username,
        "can_remove": True,
    }, None


def remove_from_library(member, entry_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        entry = TeamLibraryEntry.objects.filter(team_id=team.pk, pk=entry_id).first()
        if not entry:
            return "not_found"
        title = entry.title or entry.feed_address
        entry.delete()
        TeamActivity.log(team, member.user, "library_site_removed", entry_id=entry_id, title=title)
    return None


def add_library_site_to_folder(member, folder_id, feed_id=None, feed_address="", entry_id=None):
    """One-click add a library site into a team folder."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    tree = TeamFolderTree(member.team)
    team_folder = None
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if fid not in tree.folders:
            return None, "not_found"
        team_folder = TeamFolder.objects.filter(team_id=member.team_id, pk=fid).first()
        if not team_folder:
            return None, "not_found"

    feed = None
    if entry_id:
        entry = (
            TeamLibraryEntry.objects.select_related("feed")
            .filter(team_id=member.team_id, pk=entry_id)
            .first()
        )
        if not entry:
            return None, "not_found"
        feed = entry.feed or get_or_create_feed_for_url(entry.feed_address, title=entry.title)
        if not entry.feed_id:
            TeamLibraryEntry.objects.filter(pk=entry.pk).update(feed=feed)
    elif feed_id:
        feed = Feed.objects.filter(pk=feed_id).first()
        if not feed:
            return None, "not_found"
        # library.py: adding by feed_id enforces the same private-feed refusal check as add_site in
        # apps/team/views.py so a teammate cannot pull another user's private feed by guessing its id.
        if not personal_site_reason(feed):
            team_feed_ids = set(
                TeamFeed.objects.filter(team_id=member.team_id, feed=feed).values_list("feed_id", flat=True)
            )
            if not member.is_manager:
                team_feed_ids &= visible_team_site_ids(member.user)
            if team_site_refusals(member.user, team_feed_ids, {feed.pk: feed}, BANNED_URLS):
                return None, "not_by_id"
    elif feed_address:
        norm_url, _, default_title, err = classify_and_normalize_source(feed_address)
        if err:
            return None, err
        feed = get_or_create_feed_for_url(norm_url, title=default_title)
    else:
        return None, "invalid_source_url"

    reason = add_team_site(member, team_folder, feed)
    if reason:
        return None, reason
    return {
        "feed_id": feed.pk,
        "title": feed.feed_title,
        "folder_id": team_folder.pk if team_folder else None,
    }, None


def serialize_suggestion(sugg, tree=None):
    folder_title = None
    if sugg.team_folder_id and tree and sugg.team_folder_id in tree.folders:
        path = tree.path(sugg.team_folder_id)
        folder_title = path[-1] if path else None
    return {
        "id": sugg.pk,
        "url": sugg.url,
        "title": sugg.title or sugg.url,
        "note": sugg.note,
        "status": sugg.status,
        "folder_id": sugg.team_folder_id,
        "folder_title": folder_title,
        "feed_id": sugg.feed_id,
        "source_kind": detect_source_kind(sugg.url, sugg.title),
        "suggested_by": sugg.suggested_by.username if sugg.suggested_by else None,
        "resolved_by": sugg.resolved_by.username if sugg.resolved_by else None,
        "created_at": int(sugg.created_date.timestamp()) if sugg.created_date else None,
        "resolved_at": int(sugg.resolved_date.timestamp()) if sugg.resolved_date else None,
    }


def list_suggestions(member, status="all"):
    tree = TeamFolderTree(member.team)
    qs = (
        TeamSiteSuggestion.objects.filter(team_id=member.team_id)
        .select_related("suggested_by", "resolved_by", "team_folder")
        .order_by("-created_date")
    )
    if status in dict(TeamSiteSuggestion.STATUS_CHOICES):
        qs = qs.filter(status=status)
    return [serialize_suggestion(s, tree=tree) for s in qs[:100]]


def suggest_site(member, raw_url, folder_id=None, title="", note=""):
    """Drop a site into the flat-team Suggestions queue with optional target folder and note."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    feed_url, _, default_title, err = classify_and_normalize_source(raw_url)
    if err:
        return None, err

    clean_title = " ".join((title or "").split())[:200] or default_title
    clean_note = (note or "").strip()[:1000]

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        team_folder = None
        if folder_id not in (None, ""):
            try:
                fid = int(folder_id)
            except (TypeError, ValueError):
                return None, "not_found"
            if fid not in tree.folders:
                return None, "not_found"
            team_folder = TeamFolder.objects.filter(team_id=team.pk, pk=fid).first()
        if (
            TeamSiteSuggestion.objects.filter(
                team_id=team.pk, status=TeamSiteSuggestion.STATUS_PENDING
            ).count()
            >= MAX_PENDING_SUGGESTIONS
        ):
            return None, "too_many_suggestions"
        sugg = TeamSiteSuggestion.objects.create(
            team=team,
            team_folder=team_folder,
            url=feed_url,
            title=clean_title,
            note=clean_note,
            suggested_by=member.user,
        )
        TeamActivity.log(
            team,
            member.user,
            "site_suggested",
            suggestion_id=sugg.pk,
            title=sugg.title,
        )
    return serialize_suggestion(sugg, tree=tree), None


def resolve_suggestion(member, suggestion_id, decision, folder_id=None):
    """Flat-team: any active teammate can approve (adds to chosen team folder) or dismiss a pending suggestion."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    decision = (decision or "").strip().lower()
    if decision not in ("approve", "dismiss"):
        return None, "invalid_suggestion_action"

    sugg = (
        TeamSiteSuggestion.objects.select_related("team_folder", "suggested_by")
        .filter(team_id=member.team_id, pk=suggestion_id)
        .first()
    )
    if not sugg:
        return None, "not_found"
    if sugg.status != TeamSiteSuggestion.STATUS_PENDING:
        return serialize_suggestion(sugg, tree=TeamFolderTree(member.team)), None

    tree = TeamFolderTree(member.team)
    target_folder = sugg.team_folder
    if folder_id not in (None, ""):
        try:
            fid = int(folder_id)
        except (TypeError, ValueError):
            return None, "not_found"
        if fid not in tree.folders:
            return None, "not_found"
        target_folder = TeamFolder.objects.filter(team_id=member.team_id, pk=fid).first()

    feed = None
    if decision == "approve":
        feed = get_or_create_feed_for_url(sugg.url, title=sugg.title)
        reason = add_team_site(member, target_folder, feed)
        if reason:
            return None, reason
        sugg.status = TeamSiteSuggestion.STATUS_APPROVED
        sugg.feed = feed
        sugg.team_folder = target_folder
        action = "site_suggestion_approved"
    else:
        sugg.status = TeamSiteSuggestion.STATUS_DISMISSED
        action = "site_suggestion_dismissed"

    sugg.resolved_by = member.user
    sugg.resolved_date = datetime.datetime.now()
    sugg.save(update_fields=["status", "feed", "team_folder", "resolved_by", "resolved_date"])
    TeamActivity.log(
        member.team,
        member.user,
        action,
        suggestion_id=sugg.pk,
        title=sugg.title or sugg.url,
    )
    return serialize_suggestion(sugg, tree=tree), None
