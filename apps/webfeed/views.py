import re
import uuid

import redis
from django.conf import settings
from django.db import transaction
from django.utils.translation import gettext
from django.views.decorators.http import require_http_methods

from apps.rss_feeds.models import Feed
from apps.statistics.rtrending_webfeeds import RTrendingWebFeed
from apps.team.sites import TeamSites
from utils import feedfinder_forman
from utils import json_functions as json
from utils import log as logging
from utils.url_safety import BLOCKED_PRIVATE_URL_MESSAGE, UnsafeUrlError, validate_public_url
from utils.user_functions import ajax_login_required
from utils.view_functions import required_params

from .models import MWebFeedConfig, is_degenerate_container_xpath
from .tasks import AnalyzeWebFeedPage

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")
URL_RE = re.compile(r"^https?://[^\s]+$")


@ajax_login_required
@require_http_methods(["POST"])
@required_params("url")
@json.json_view
def analyze(request):
    """Kick off a Celery task to analyze a web page for story patterns."""
    url = request.POST.get("url", "").strip()
    request_id = request.POST.get("request_id")
    story_hint = request.POST.get("story_hint", "").strip()[:200]

    if not URL_RE.match(url):
        return {"code": -1, "message": "Please enter a valid URL starting with http:// or https://"}
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return {"code": -1, "message": BLOCKED_PRIVATE_URL_MESSAGE}

    if request_id:
        if not REQUEST_ID_RE.match(request_id):
            return {"code": -1, "message": gettext("Invalid request identifier")}
    else:
        request_id = str(uuid.uuid4())

    # If the pasted URL is itself a real RSS/Atom/JSON feed, don't run the
    # Premium-Archive page-monitoring analysis on it. Hand it back to the client
    # so it can subscribe through the normal (free) add-feed flow. A web page that
    # merely links to a feed is left alone -- that feed may not be what they want.
    # Skip the check when refining with a hint: by then we know it's a page.
    if not story_hint and feedfinder_forman.url_is_feed(url):
        logging.user(request.user, f"~BB~FWWeb Feed: ~SB{url}~SN is already a feed, redirecting to subscribe")
        return {
            "code": 2,
            "message": gettext("This is already an RSS feed. Subscribing directly."),
            "feed_address": url,
        }

    logging.user(
        request.user,
        f"~BB~FWWeb Feed: Analyzing ~SB{url}~SN" + (f" (hint: {story_hint})" if story_hint else ""),
    )

    RTrendingWebFeed.record_analysis(request.user.pk, url, has_hint=bool(story_hint))

    AnalyzeWebFeedPage.apply_async(
        kwargs={
            "user_id": request.user.pk,
            "url": url,
            "request_id": request_id,
            "story_hint": story_hint or None,
        },
        queue="work_queue",
    )

    return {
        "code": 1,
        "message": gettext("Analyzing page"),
        "request_id": request_id,
    }


@ajax_login_required
@require_http_methods(["POST"])
@required_params("url", "variant_index")
@json.json_view
def subscribe(request):
    """Create a web feed subscription from a selected variant."""
    from apps.profile.models import Profile

    profile = Profile.objects.get(user=request.user)
    if not profile.is_archive:
        return {"code": -1, "message": gettext("Web Feed requires a Premium Archive subscription.")}

    url = request.POST.get("url", "").strip()
    variant_index = int(request.POST.get("variant_index", 0))
    folder = request.POST.get("folder", "")
    staleness_days = int(request.POST.get("staleness_days", 30))
    mark_unread_on_change = request.POST.get("mark_unread_on_change", "false") == "true"

    # Variant XPath data from the analysis
    story_container_xpath = request.POST.get("story_container_xpath", "")
    title_xpath = request.POST.get("title_xpath", "")
    link_xpath = request.POST.get("link_xpath", "")
    content_xpath = request.POST.get("content_xpath", "")
    image_xpath = request.POST.get("image_xpath", "")
    author_xpath = request.POST.get("author_xpath", "")
    date_xpath = request.POST.get("date_xpath", "")
    html_hash = request.POST.get("html_hash", "")
    feed_title = request.POST.get("feed_title", "").strip()

    if not URL_RE.match(url):
        return {"code": -1, "message": gettext("Invalid URL")}
    try:
        validate_public_url(url)
    except UnsafeUrlError:
        return {"code": -1, "message": BLOCKED_PRIVATE_URL_MESSAGE}

    if not story_container_xpath or not title_xpath:
        logging.user(
            request.user,
            "~BB~FWWeb Feed: ~FR~SBMissing XPaths~SN~FW - "
            "story_container=%s title=%s link=%s POST keys=%s"
            % (repr(story_container_xpath), repr(title_xpath), repr(link_xpath), list(request.POST.keys())),
        )
        return {"code": -1, "message": gettext("Missing XPath expressions for story extraction")}

    if is_degenerate_container_xpath(story_container_xpath):
        logging.user(
            request.user,
            "~BB~FWWeb Feed: ~FR~SBRejected degenerate container XPath~SN~FW - %s"
            % repr(story_container_xpath[:200]),
        )
        return {
            "code": -1,
            "message": (
                gettext(
                    "That story pattern is tied to the exact items on the page right now, "
                    "so it would never find new stories. Please analyze the page again."
                )
            ),
        }

    feed_address = f"webfeed:{url}"

    # Check if feed already exists
    try:
        feed = Feed.objects.get(feed_address=feed_address)
    except Feed.DoesNotExist:
        feed = Feed.objects.create(
            feed_address=feed_address,
            feed_link=url,
            feed_title=feed_title or url.split("//")[-1].split("/")[0],
            fetched_once=False,
            known_good=True,
        )
    except Feed.MultipleObjectsReturned:
        feed = Feed.objects.filter(feed_address=feed_address).first()

    # Create or update MWebFeedConfig
    try:
        config = MWebFeedConfig.objects.get(feed_id=feed.pk)
    except MWebFeedConfig.DoesNotExist:
        config = MWebFeedConfig(feed_id=feed.pk)

    config.url = url
    config.story_container_xpath = story_container_xpath
    config.title_xpath = title_xpath
    config.link_xpath = link_xpath
    config.content_xpath = content_xpath or ""
    config.image_xpath = image_xpath or ""
    config.author_xpath = author_xpath or ""
    config.date_xpath = date_xpath or ""
    config.staleness_days = staleness_days
    config.mark_unread_on_change = mark_unread_on_change
    config.variant_index = variant_index
    config.analysis_html_hash = html_hash
    config.consecutive_failures = 0
    config.needs_reanalysis = False
    config.save()

    # apps/webfeed/views.py: Step 21 Shared Web Feeds — when team_id is supplied, attach the Web Feed directly
    # into the chosen team folder instead of the caller's private folders.
    raw_team_id = request.POST.get("team_id")
    if raw_team_id:
        from apps.team.models import Team, TeamFolder, TeamMember
        from apps.team.sites import add_team_site

        try:
            team_id_int = int(raw_team_id)
        except (TypeError, ValueError):
            return {"code": -1, "message": gettext("Team not found.")}
        membership = (
            TeamMember.objects.select_related("team")
            .filter(user=request.user, team_id=team_id_int, status=TeamMember.STATUS_ACTIVE)
            .first()
        )
        if not membership or membership.team.status != Team.STATUS_ACTIVE:
            return {"code": -1, "message": gettext("Team not found.")}
        raw_folder_id = request.POST.get("team_folder_id")
        team_folder = None
        if raw_folder_id:
            try:
                team_folder = TeamFolder.objects.filter(team_id=team_id_int, pk=int(raw_folder_id)).first()
            except (TypeError, ValueError):
                team_folder = None
            if not team_folder:
                return {"code": -1, "message": gettext("Team folder not found.")}
        reason = add_team_site(membership, team_folder, feed)
        if reason:
            return {
                "code": -1,
                "reason": reason,
                "message": gettext("Couldn't add this Web Feed to the team."),
            }
        if profile.is_archive:
            from apps.webfeed.tasks import FetchWebFeed

            FetchWebFeed.apply_async(
                kwargs=dict(feed_id=feed.pk, user_id=membership.team.owner_id or request.user.pk),
                queue="discover_indexer",
            )
        return {
            "code": 1,
            "message": gettext("Added Web Feed to team"),
            "feed_id": feed.pk,
            "feed": feed.canonical(),
            "team_id": team_id_int,
            "team_folder_id": team_folder.pk if team_folder else None,
        }

    # Create user subscription
    from apps.reader.models import UserSubscription

    try:
        us = UserSubscription.objects.get(user=request.user, feed=feed)
    except UserSubscription.DoesNotExist:
        with transaction.atomic():
            # views.py: a teammate's new site counts against their team's shared site limit (apps/team/sites.py).
            team_sites = TeamSites.lock_for(request.user)
            if team_sites and not team_sites.fitting([feed.pk]):
                return {"code": -1, "message": team_sites.refusal_message()}
            us = UserSubscription.objects.create(
                user=request.user,
                feed=feed,
                active=True,
                user_title=feed.feed_title,
            )
        from apps.reader.folders import own_folder_leaf
        from apps.reader.models import UserSubscriptionFolders
        from utils import json_functions as json_util
        from utils.feed_functions import add_object_to_folder

        usf, created = UserSubscriptionFolders.objects.get_or_create(
            user=request.user, defaults={"folders": "[]"}
        )
        user_sub_folders = json_util.decode(usf.folders) if usf.folders else []
        # views.py: a folder named by its title is one of the person's own, never their team's
        # (apps/reader/folders.py).
        folder = own_folder_leaf(request.user, user_sub_folders, folder)
        user_sub_folders = add_object_to_folder(feed.pk, folder, user_sub_folders)
        usf.folders = json_util.encode(user_sub_folders)
        usf.save()

    # Import favicon for the new feed
    from apps.rss_feeds.icon_importer import IconImporter

    try:
        icon_importer = IconImporter(feed)
        icon_importer.save()
    except Exception as e:
        logging.user(request.user, f"~BB~FWWeb Feed: ~FR~SBFavicon import failed~SN~FW - {e}")

    RTrendingWebFeed.record_subscription(request.user.pk, url, variant_index)

    logging.user(request.user, f"~BB~FWWeb Feed: Subscribed to ~SB{url}~SN (feed {feed.pk})")

    # Trigger background fetch for archive subscribers
    if profile.is_archive:
        from apps.webfeed.tasks import FetchWebFeed

        FetchWebFeed.apply_async(
            kwargs=dict(feed_id=feed.pk, user_id=request.user.pk),
            queue="discover_indexer",
        )

    return {
        "code": 1,
        "feed": feed.canonical(),
        "message": gettext("Subscribed to web feed"),
    }


@ajax_login_required
@require_http_methods(["POST"])
@required_params("feed_id")
@json.json_view
def reanalyze(request):
    """Re-run LLM analysis for a broken web feed."""
    feed_id = int(request.POST.get("feed_id"))
    request_id = request.POST.get("request_id")

    if request_id:
        if not REQUEST_ID_RE.match(request_id):
            return {"code": -1, "message": gettext("Invalid request identifier")}
    else:
        request_id = str(uuid.uuid4())

    try:
        feed = Feed.objects.get(pk=feed_id)
    except Feed.DoesNotExist:
        return {"code": -1, "message": gettext("Feed not found")}

    if not feed.feed_address.startswith("webfeed:"):
        return {"code": -1, "message": gettext("Not a web feed")}

    url = feed.feed_address[len("webfeed:") :]

    RTrendingWebFeed.record_reanalysis(request.user.pk)

    logging.user(request.user, f"~BB~FWWeb Feed: Re-analyzing ~SB{url}~SN (feed {feed_id})")

    AnalyzeWebFeedPage.apply_async(
        kwargs={
            "user_id": request.user.pk,
            "url": url,
            "request_id": request_id,
        },
        queue="work_queue",
    )

    return {
        "code": 1,
        "message": gettext("Re-analyzing page"),
        "request_id": request_id,
        "feed_id": feed_id,
    }


@ajax_login_required
@require_http_methods(["GET"])
@json.json_view
def status(request):
    """Poll the status of a web feed analysis task (used by iOS which can't use WebSocket)."""
    request_id = request.GET.get("request_id", "")
    if not request_id or not REQUEST_ID_RE.match(request_id):
        return {"code": -1, "status": "invalid"}

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)

    # Read only this account's analysis written by apps/webfeed/tasks.py.
    status_data = r.get(f"webfeed:status:{request.user.pk}:{request_id}")
    if not status_data:
        return {"code": -1, "status": "unknown"}

    status_obj = json.decode(status_data)

    if status_obj.get("type") == "complete":
        results = r.get(f"webfeed:results:{request.user.pk}:{request_id}")
        if results:
            status_obj["variants_data"] = json.decode(results)

    return {"code": 1, **status_obj}
