"""Team newsletter email addresses and inbound delivery into team folders (Step 21: Sources, Section 15).

Decisions locked in with Sam:
- One default team newsletter address (`team_folder=None`, landing in `default_folder` or the team's top-level
  folder) PLUS optional per-folder newsletter addresses (`team_folder=<folder>`).
- Rotatable unguessable tokens (`team-<slug>+<token>@newsletters.newsblur.com`): rotating invalidates the old
  address immediately.
- Hooked into `apps/newsletters/models.py:EmailNewsletter.receive_newsletter`: incoming newsletters land
  directly in the target team folder (never in any teammate's private folders)."""

import datetime
import re
import secrets

from django.conf import settings
from django.contrib.sites.models import Site
from django.db import transaction
from django.urls import reverse
from mongoengine.queryset import NotUniqueError

from apps.reader.models import UserSubscription
from apps.rss_feeds.models import (
    FETCH_LOCK_BLOCKING_SECONDS,
    FETCH_LOCK_TIMEOUT_SECONDS,
    Feed,
    MFetchHistory,
    MStory,
    feed_write_lock,
)
from apps.team.folders import TeamFolderTree
from apps.team.models import Team, TeamActivity, TeamFolder, TeamMember, TeamNewsletterAddress
from apps.team.sites import add_team_site

TEAM_NEWSLETTER_RE = re.compile(r"^team-[a-z0-9_-]+\+([A-Za-z0-9_-]{12,64})@", re.IGNORECASE)


def newsletter_domain():
    return getattr(settings, "NEWSLETTER_DOMAIN", "newsletters.newsblur.com")


def _new_token():
    return secrets.token_urlsafe(16)


def format_address(team, token):
    slug = re.sub(r"[^a-z0-9-]+", "-", (team.slug or team.name or "team").lower()).strip("-")[:28] or "team"
    return "team-%s+%s@%s" % (slug, token, newsletter_domain())


def serialize_newsletter_address(addr, tree=None):
    target_fid = addr.team_folder_id or addr.default_folder_id
    target_title = None
    if target_fid and tree and target_fid in tree.folders:
        path = tree.path(target_fid)
        target_title = path[-1] if path else None
    return {
        "id": addr.pk,
        "is_default": addr.team_folder_id is None,
        "folder_id": addr.team_folder_id,
        "default_folder_id": addr.default_folder_id,
        "target_folder_id": target_fid,
        "target_folder_title": target_title or addr.team.name,
        "email": format_address(addr.team, addr.token),
        "label": addr.label,
        "enabled": bool(addr.enabled),
        "received_count": int(addr.received_count or 0),
        "last_received_at": int(addr.last_received_date.timestamp()) if addr.last_received_date else None,
    }


def ensure_default_address(team, actor=None):
    """Ensure the team has its single default team-wide newsletter address (team_folder=None)."""
    with transaction.atomic():
        locked = Team.objects.select_for_update().get(pk=team.pk)
        addr = TeamNewsletterAddress.objects.filter(team_id=locked.pk, team_folder__isnull=True).first()
        if not addr:
            addr = TeamNewsletterAddress.objects.create(
                team=locked,
                team_folder=None,
                default_folder=TeamFolder.objects.filter(team_id=locked.pk, parent=None).first(),
                token=_new_token(),
                label="%s Newsletters" % locked.name,
                enabled=True,
                created_by=actor,
            )
    return addr


def list_newsletter_addresses(member):
    """List the team's default newsletter address (auto-provisioned for active teams) plus any per-folder ones."""
    if member.team.status == Team.STATUS_ACTIVE:
        ensure_default_address(member.team, actor=member.user)
    tree = TeamFolderTree(member.team)
    rows = list(
        TeamNewsletterAddress.objects.filter(team_id=member.team_id)
        .select_related("team", "team_folder", "default_folder")
        .order_by("team_folder_id", "pk")
    )
    # Put default (team_folder=None) first cleanly.
    rows.sort(key=lambda r: (0 if r.team_folder_id is None else 1, r.pk))
    return [serialize_newsletter_address(r, tree=tree) for r in rows]


def save_newsletter_address(member, folder_id=None, default_folder_id=None, label=None, enabled=True):
    """Create or update the team's default newsletter address (folder_id=None) or a per-folder address."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"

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
            if not team_folder:
                return None, "not_found"

        default_folder = None
        if team_folder is None and default_folder_id not in (None, ""):
            try:
                dfid = int(default_folder_id)
            except (TypeError, ValueError):
                return None, "not_found"
            if dfid not in tree.folders:
                return None, "not_found"
            default_folder = TeamFolder.objects.filter(team_id=team.pk, pk=dfid).first()

        if team_folder is None:
            addr = TeamNewsletterAddress.objects.filter(team_id=team.pk, team_folder__isnull=True).first()
            if not addr:
                addr = TeamNewsletterAddress(
                    team=team, team_folder=None, token=_new_token(), created_by=member.user
                )
            if default_folder is not None or default_folder_id == "":
                addr.default_folder = default_folder
        else:
            addr = TeamNewsletterAddress.objects.filter(team_id=team.pk, team_folder=team_folder).first()
            if not addr:
                addr = TeamNewsletterAddress(
                    team=team, team_folder=team_folder, token=_new_token(), created_by=member.user
                )

        if label is not None:
            addr.label = " ".join(str(label).split())[:120]
        elif not addr.label:
            path = tree.path(team_folder.pk) if team_folder else [team.name]
            addr.label = "%s Newsletters" % (path[-1] if path else team.name)
        addr.enabled = bool(enabled)
        addr.save()

        TeamActivity.log(
            team,
            member.user,
            "newsletter_address_changed",
            address_id=addr.pk,
            folder_id=addr.team_folder_id or addr.default_folder_id,
            enabled=addr.enabled,
        )
    return serialize_newsletter_address(addr, tree=tree), None


def rotate_newsletter_token(member, address_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        addr = (
            TeamNewsletterAddress.objects.select_related("team")
            .filter(team_id=team.pk, pk=address_id)
            .first()
        )
        if not addr:
            return None, "not_found"
        addr.token = _new_token()
        addr.save(update_fields=["token"])
        TeamActivity.log(
            team,
            member.user,
            "newsletter_address_rotated",
            address_id=addr.pk,
            folder_id=addr.team_folder_id or addr.default_folder_id,
        )
    return serialize_newsletter_address(addr, tree=TeamFolderTree(team)), None


def delete_newsletter_address(member, address_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        addr = TeamNewsletterAddress.objects.filter(team_id=team.pk, pk=address_id).first()
        if not addr:
            return "not_found"
        if addr.team_folder_id is None:
            # Default team address is disabled instead of deleted so the team keeps its slot.
            addr.enabled = False
            addr.save(update_fields=["enabled"])
        else:
            addr.delete()
        TeamActivity.log(
            team,
            member.user,
            "newsletter_address_changed",
            address_id=address_id,
            enabled=False,
        )
    return None


def resolve_team_newsletter_recipient(recipient):
    """If `recipient` matches an active team newsletter address (`team-<slug>+<token>@...`), return it, else None."""
    raw = (recipient or "").strip()
    if "<" in raw and ">" in raw:
        raw = raw.split("<", 1)[1].split(">", 1)[0].strip()
    match = TEAM_NEWSLETTER_RE.match(raw)
    if not match:
        return None
    token = match.group(1)
    return (
        TeamNewsletterAddress.objects.select_related("team", "team__owner", "team_folder", "default_folder")
        .filter(token=token, enabled=True, team__status=Team.STATUS_ACTIVE, team__owner__isnull=False)
        .first()
    )


def deliver_team_newsletter(email_newsletter, addr, params):
    """Deliver an incoming email newsletter directly into `addr`'s target team folder using `EmailNewsletter`
    parsing/cleaning helpers. Never touches any teammate's personal newsletter folder."""
    team = addr.team
    owner_seat = (
        TeamMember.objects.select_related("user", "team")
        .filter(team_id=team.pk, user_id=team.owner_id, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not owner_seat:
        return None

    forwarded = email_newsletter._extract_forwarded_newsletter(params)
    if forwarded:
        params = email_newsletter._params_from_forwarded_newsletter(params, forwarded)

    sender_name, sender_username, sender_domain = email_newsletter._split_sender(params.get("from", ""))
    sender_email = "%s@%s" % (sender_username, sender_domain) if sender_domain else sender_username
    newsletter_headers = email_newsletter._extract_headers(params)
    if forwarded:
        merged_headers = {}
        email_newsletter._merge_headers(merged_headers, forwarded["headers"])
        email_newsletter._merge_headers(merged_headers, newsletter_headers)
        newsletter_headers = merged_headers

    identity, identity_source = email_newsletter._newsletter_identity(
        sender_name, sender_email, newsletter_headers
    )
    feed_address = "newsletter:team:%s:%s" % (team.pk, identity)
    feed_link = email_newsletter._feed_link(identity, sender_domain)

    feed = Feed.objects.filter(feed_address=feed_address).first()
    if not feed:
        feed = Feed.objects.create(
            feed_address=feed_address,
            feed_link=feed_link,
            feed_title=sender_name or sender_email or "Team Newsletter",
            fetched_once=True,
            known_good=True,
        )
    feed.last_update = datetime.datetime.now()
    feed.last_story_date = datetime.datetime.now()
    feed = feed.save() or feed
    if sender_name and feed.feed_title != sender_name:
        feed.feed_title = sender_name
        feed = feed.save() or feed

    target_folder = addr.team_folder or addr.default_folder or TeamFolder.root_of(team)
    add_team_site(owner_seat, target_folder, feed)

    story_guid = params.get("signature") or email_newsletter._fallback_story_guid(params)
    story_content = email_newsletter._get_content(params)
    story_content = email_newsletter._maybe_unescape_html(story_content)
    plain_content = email_newsletter._get_content(params, force_plain=True)
    if story_content and plain_content and len(plain_content) > len(story_content):
        story_content = plain_content
    elif plain_content and not story_content:
        story_content = plain_content
    story_content = email_newsletter._clean_content(story_content or "")

    with feed_write_lock(
        feed.pk, timeout=FETCH_LOCK_TIMEOUT_SECONDS, blocking_timeout=FETCH_LOCK_BLOCKING_SECONDS
    ) as locked_feed:
        if locked_feed is None:
            return None
        feed = locked_feed
        story_hash = MStory.ensure_story_hash(story_guid, feed.pk)
        try:
            domain = Site.objects.get_current().domain
        except Exception:
            domain = "newsblur.com"
        story_params = {
            "story_feed_id": feed.pk,
            "story_date": email_newsletter._clean_story_date(
                params.get("_story_date") or params.get("timestamp")
            ),
            "story_title": params.get("subject") or "Newsletter",
            "story_content": story_content,
            "story_author_name": params.get("from") or sender_name,
            "story_permalink": "https://%s%s"
            % (domain, reverse("newsletter-story", kwargs={"story_hash": story_hash})),
            "story_guid": story_guid,
            "newsletter_headers": newsletter_headers,
            "newsletter_identity": identity,
            "newsletter_identity_source": identity_source,
        }
        try:
            story = MStory.objects.get(story_hash=story_hash)
        except MStory.DoesNotExist:
            story = MStory(**story_params)
            try:
                story.save()
            except NotUniqueError:
                story = MStory.objects.get(story_hash=story_hash)

    UserSubscription.objects.filter(user_id=team.state_holder_id, feed_id=feed.pk).update(
        needs_unread_recalc=True
    )
    try:
        email_newsletter._publish_to_subscribers(feed, story.story_hash)
    except Exception:
        pass
    MFetchHistory.add(feed_id=feed.pk, fetch_type="push")
    TeamNewsletterAddress.objects.filter(pk=addr.pk).update(
        received_count=addr.received_count + 1,
        last_received_date=datetime.datetime.now(),
    )
    return story
