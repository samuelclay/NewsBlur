"""Add known public feeds without the URL discovery/fetch path in reader/views.py.

add_feed_ids() subscribes a user to feeds by id. Its checks and steps are also functions here, so
apps/reorganize/apply.py subscribes a reader to suggested sites by the same rules while it holds
the folder tree it is saving itself.
"""

import re

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.translation import gettext

from apps.discover.models import PopularFeed
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.reader.tasks import MaintainFeedSubscriptions
from apps.rss_feeds.models import Feed
from apps.team.sites import TeamSites
from utils import json_functions as json
from utils.folder_paths import InvalidFolderPath, resolve_folder_path
from utils.twitter_fetcher import is_x_host, is_x_user_address, mark_x_feed_enabled, x_access_error

# Domains whose publishers asked not to be read through NewsBlur. add_url in apps/reader/views.py
# refuses them too.
BANNED_URLS = [
    "brentozar.com",
]
TWITTER_ADDRESS = re.compile(r"(https?://)?(www\.|mobile\.)?(twitter|x)\.com/\w+/?$", re.IGNORECASE)


def _destination(tree, folder_path, folder, new_folder):
    if folder_path is None:
        paths = []

        def find_paths(children, parent):
            for item in children:
                if isinstance(item, dict):
                    for name, contents in item.items():
                        path = parent + [name]
                        if name.lower() == folder.lower():
                            paths.append(path)
                        find_paths(contents, path)

        if folder.strip():
            find_paths(tree, [])
            if len(paths) != 1:
                raise InvalidFolderPath("Please choose an unambiguous folder path.")
            folder_path = paths[0]
        else:
            folder_path = []
    parent = resolve_folder_path(tree, folder_path)
    if new_folder:
        # Reuse the same child on a retry, including its original spelling and contents.
        # Unlike blindly appending a new folder, this cannot replace an existing bundle.
        matches = [
            contents
            for item in parent
            if isinstance(item, dict)
            for name, contents in item.items()
            if name.lower() == new_folder.lower()
        ]
        if len(matches) > 1:
            raise InvalidFolderPath("Please choose an unambiguous folder path.")
        if matches:
            return matches[0]
        contents = []
        parent.append({new_folder: contents})
        return contents
    return parent


def _twitter_access_error(user, refresh_profile=False):
    return x_access_error(user, refresh_profile=refresh_profile)


def _access_error(user, feed, subscribed, public_catalog_ids, banned_urls, twitter_error):
    if subscribed:
        return None
    # subscription_batch.py protects potentially private feeds with zero or one subscriber.
    # PopularFeed is a curated public catalog, so its entries remain addable.
    if (
        feed.is_newsletter
        or feed.is_private_branch
        or (feed.num_subscribers <= 1 and feed.pk not in public_catalog_ids and not user.is_staff)
    ):
        return "This feed is not available to subscribe by ID."
    if any(domain in feed.feed_address for domain in banned_urls):
        return "The publisher of this website has banned NewsBlur."
    if is_x_host(feed.feed_address):
        if not is_x_user_address(feed.feed_address):
            return gettext("Only individual X user profiles (x.com/username) are supported.")
        return twitter_error
    return None


def twitter_error_for(user, feeds, subscribed_ids):
    """_access_error()'s refusal for an X user feed among `feeds` the user does not follow yet, or
    None. Checked once before any database lock is taken."""
    if any(feed.pk not in subscribed_ids and is_x_user_address(feed.feed_address) for feed in feeds):
        return _twitter_access_error(user)
    return None


def public_catalog_ids(feed_ids):
    """Those of `feed_ids` in the curated public catalog, which _access_error() lets anyone add."""
    return set(
        PopularFeed.objects.filter(is_active=True, feed_id__in=list(feed_ids)).values_list(
            "feed_id", flat=True
        )
    )


def at_site_limit(sub, active, active_count, limit):
    """Whether subscribing to a feed, or turning `sub` on, as `active` would take the user past `limit`
    active sites, the plan's add_feed_limit (None for no limit)."""
    return bool(active and (not sub or not sub.active) and limit and active_count >= limit)


def subscribe(user, feed, sub, active):
    """Create the user's subscription to `feed`, or turn `sub` on when `active`.

    Returns (subscription, created, activated), where `activated` says the user has one more
    active site than before."""
    created = sub is None
    was_active = sub.active if sub else False
    if created:
        sub = UserSubscription.objects.create(user=user, feed=feed, active=active, needs_unread_recalc=True)
    elif active and not sub.active:
        sub.active = True
        sub.needs_unread_recalc = True
        sub.save(update_fields=["active", "needs_unread_recalc"])
    return sub, created, active and not was_active


def queue_maintenance(user, changed, feed_ids):
    """Queue MaintainFeedSubscriptions in apps/reader/tasks.py for the subscriptions just made, once
    the outermost transaction commits. `changed` lists (feed id, created) for each subscription that
    is new or newly active, and `feed_ids` every feed added."""
    # subscription_batch.py queues maintenance only after the outermost transaction commits.
    has_new = any(created for _, created in changed)

    def _on_commit():
        MaintainFeedSubscriptions.delay(user.pk, changed, feed_ids)
        if has_new:
            from apps.static.acquisition import MUserAcquisition

            MUserAcquisition.record_activation(user.pk, method="add_feed")

    transaction.on_commit(_on_commit)


def _feed_numbers(feed_ids):
    """Each feed id a request sent as a number, or None where it isn't a feed id."""
    numeric_ids = []
    for value in feed_ids:
        try:
            number = int(value)
            if isinstance(value, bool) or str(number) != str(value) or not 0 < number <= 2147483647:
                raise ValueError
        except (ValueError, TypeError):
            number = None
        numeric_ids.append(number)
    return numeric_ids


def team_site_refusals(user, team_feed_ids, feeds, banned_urls=()):
    """Every path that puts sites a person names by feed id into one of their team's folders asks this first: the
    personal add_feeds (add_feed_ids_to_team), a personal move that files a site in a team folder from no folder
    (apps/team/folder_requests.py TeamFolderRequest.move_site) and the team dialog's add_site (apps/team/views.py).
    {feed_id: why it can't go in} for those of feeds, {feed_id: Feed}, that can't. A site the person follows, or sees
    in a team folder (team_feed_ids), can always go in, and any other passes the checks a site added to their own
    folders by id passes (_access_error). Nothing is read when every site is already in a team folder they see.
    """
    unseen = {feed_id: feed for feed_id, feed in feeds.items() if feed_id not in team_feed_ids}
    if not unseen:
        return {}
    followed_ids = set(team_feed_ids) | set(
        UserSubscription.objects.filter(user=user, feed_id__in=unseen).values_list("feed_id", flat=True)
    )
    # subscription_batch.py checks the remote account once, before acquiring either database lock.
    twitter_error = twitter_error_for(user, unseen.values(), followed_ids)
    public_ids = public_catalog_ids(unseen)
    refusals = {}
    for feed_id, feed in unseen.items():
        message = _access_error(user, feed, feed_id in followed_ids, public_ids, banned_urls, twitter_error)
        if message:
            refusals[feed_id] = message
    return refusals


def add_feed_ids_to_team(team_request, team_folders, feed_ids, new_folder="", banned_urls=()):
    """add_feed_ids for a folder of the team's, by someone who may change the team's folders
    (apps/team/folder_requests.py, apps/team/models.py TeamMember.can_edit_folders): each site
    passes the checks a site added by id to a team folder passes (team_site_refusals), then goes into the team folder,
    or into its subfolder new_folder, for everyone who sees it (apps/team/sites.py add_team_site). The answer has
    add_feed_ids' shape, without folders."""
    refused = team_request.refused(team_folders)
    if refused:
        return dict(refused, results=[])
    user = team_request.user
    numeric_ids = _feed_numbers(feed_ids)
    feeds = Feed.objects.in_bulk(number for number in numeric_ids if number is not None)
    access_errors = team_site_refusals(user, team_request.team.feed_ids, feeds, banned_urls)
    results = []
    addable = []
    seen = set()
    for value, feed_id in zip(feed_ids, numeric_ids):
        if feed_id is not None and feed_id in seen:
            continue
        seen.add(feed_id)
        feed = feeds.get(feed_id)
        message = "Invalid feed ID." if feed_id is None else "Feed not found." if feed is None else None
        if not message:
            message = access_errors.get(feed_id)
        if message:
            results.append({"feed_id": value if feed_id is None else feed_id, "code": -1, "message": message})
        else:
            results.append({"feed_id": feed_id, "code": 1, "message": "", "created": False})
            addable.append(feed)
    if addable:
        refused, site_refusals = team_request.add_sites(team_folders[0], new_folder, addable)
        if refused:
            return dict(refused, results=[])
        refusals = dict(zip([feed.pk for feed in addable], site_refusals))
        for result in results:
            site_refused = result["code"] == 1 and refusals[result["feed_id"]]
            if site_refused:
                result.update(code=-1, message=site_refused["message"])
    successful_ids = [result["feed_id"] for result in results if result["code"] == 1]
    return {
        "code": 1 if len(successful_ids) == len(results) else 0 if successful_ids else -1,
        "message": next((result["message"] for result in results if result["code"] == -1), ""),
        "results": results,
    }


def add_feed_ids(
    user, feed_ids, folder_path=None, folder="", new_folder="", auto_active=True, banned_urls=()
):
    results = []
    changed = []
    numeric_ids = _feed_numbers(feed_ids)
    feeds = Feed.objects.in_bulk(number for number in numeric_ids if number is not None)
    subscribed_ids = set(
        UserSubscription.objects.filter(user=user, feed_id__in=feeds).values_list("feed_id", flat=True)
    )
    # subscription_batch.py checks the remote account once, before acquiring either database lock.
    twitter_error = twitter_error_for(user, feeds.values(), subscribed_ids)
    with transaction.atomic():
        # subscription_batch.py: a teammate's adds count against their team's shared site limit, checked with
        # the team row locked so two teammates' batches can't both take its last room (apps/team/sites.py).
        team_sites = TeamSites.lock_for(user)
        # Serialize bundle requests even before a user's folder row exists. Lock the
        # folder row too so other callers that lock it share the same serialization.
        User.objects.select_for_update().get(pk=user.pk)
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user)
        folders = UserSubscriptionFolders.objects.select_for_update().get(pk=folders.pk)
        tree = json.decode(folders.folders or "[]")
        destination = _destination(tree, folder_path, folder, new_folder)
        subscriptions = {
            sub.feed_id: sub for sub in UserSubscription.objects.filter(user=user, feed_id__in=feeds)
        }
        public_ids = public_catalog_ids(feeds)
        active_count = UserSubscription.objects.filter(user=user, active=True).count()
        limit = user.profile.add_feed_limit
        active = auto_active or user.profile.is_premium
        team_room = team_sites and team_sites.room_for(list(feeds))
        has_x_feeds = any(is_x_user_address(feed.feed_address) for feed in feeds.values())
        x_base_error = _twitter_access_error(user, refresh_profile=True) if has_x_feeds else None
        enabled_x_feed_ids = []
        seen = set()
        for value, feed_id in zip(feed_ids, numeric_ids):
            if feed_id is not None and feed_id in seen:
                continue
            seen.add(feed_id)
            feed = feeds.get(feed_id)
            sub = subscriptions.get(feed_id)
            message = "Invalid feed ID." if feed_id is None else "Feed not found." if feed is None else None
            if not message:
                message = _access_error(user, feed, sub is not None, public_ids, banned_urls, twitter_error)
            is_x_user = bool(feed and is_x_user_address(feed.feed_address))
            would_activate = active and (sub is None or not sub.active)
            if not message and is_x_user and would_activate and x_base_error:
                message = x_base_error
            if not message and would_activate:
                if team_room:
                    if not team_room.admits(feed_id):
                        message = team_sites.refusal_message()
                elif at_site_limit(sub, active, active_count, limit):
                    message = (
                        "You've reached your limit of %s sites. Mute some sites or upgrade your account to add more."
                        % limit
                    )
            if message:
                results.append(
                    {"feed_id": value if feed_id is None else feed_id, "code": -1, "message": message}
                )
                continue
            sub, created, activated = subscribe(user, feed, sub, active)
            if activated:
                active_count += 1
                if is_x_user:
                    enabled_x_feed_ids.append(feed.pk)
            if feed_id not in destination:
                destination.append(feed_id)
            if created or activated:
                changed.append((feed.pk, created))
            results.append({"feed_id": feed_id, "code": 1, "message": "", "created": created})
        successful_ids = [item["feed_id"] for item in results if item["code"] == 1]
        if successful_ids:
            folders.folders = json.encode(tree)
            folders.save(update_fields=["folders"])
            queue_maintenance(user, changed, successful_ids)
            for x_feed_id in enabled_x_feed_ids:
                transaction.on_commit(lambda fid=x_feed_id: mark_x_feed_enabled(fid))
            transaction.on_commit(
                lambda: redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(
                    user.username, "reload:feeds"
                )
            )
    # subscription_batch.py surfaces the first failure so clients can explain partial or failed batches.
    message = next((item["message"] for item in results if item["code"] == -1), "")
    return {
        "code": 1 if len(successful_ids) == len(results) else 0 if successful_ids else -1,
        "message": message,
        "results": results,
        "folders": json.decode(folders.folders or "[]"),
    }
