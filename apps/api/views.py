"""External REST API views for third-party NewsBlur clients.

Provides the public API endpoints documented at newsblur.com/api -- feed
subscriptions, story loading, sharing, and user authentication for mobile
apps and browser extensions.
"""

import base64
import datetime
import hashlib
import os
import urllib.parse

import lxml.html
from django import forms
from django.conf import settings
from django.contrib.auth import logout as logout_user
from django.core.mail import mail_admins
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext
from mongoengine.queryset import NotUniqueError

from apps.notifications.devices import forget_at_sign_out
from apps.profile.models import Profile
from apps.profile.session_index import sign_in
from apps.reader.folders import own_folder_leaf, own_top_level_title, team_root_title
from apps.reader.forms import LoginForm, SignupForm
from apps.reader.models import RUserStory, UserSubscription, UserSubscriptionFolders
from apps.relevance.signals import note_saves_and_shares
from apps.rss_feeds.models import Feed, MStarredStory, MStarredStoryCounts
from apps.rss_feeds.text_importer import TextImporter
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from apps.team import sso_recovery
from apps.team.accounts import site_accounts
from apps.team.saves import save_by_address
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import relative_timesince
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import required_params


@json.json_view
def login(request):
    code = -1
    errors = None
    user_agent = request.environ.get("HTTP_USER_AGENT", "")
    ip = request.META.get("HTTP_X_FORWARDED_FOR", None) or request.META["REMOTE_ADDR"]

    if not user_agent or user_agent.lower() in ["nativehost"]:
        errors = dict(user_agent="You must set a user agent to login.")
        logging.user(request, "~FG~BB~SK~FRBlocked ~FGAPI Login~SN~FW: %s / %s" % (user_agent, ip))
    elif request.method == "POST":
        form = LoginForm(data=request.POST, from_app=True, request=request)
        if form.errors:
            errors = form.errors
        if form.is_valid():
            sign_in(request, form.get_user(), "password")
            logging.user(request, "~FG~BB~SKAPI Login~SN~FW: %s / %s" % (user_agent, ip))
            code = 1
        elif form.closed_user is not None:
            # views.py: the right password of an account a team's single sign-on closed also carries the way to ask
            # for its sites (apps/team/sso_recovery.py), which the app that proved it holds.
            key = sso_recovery.closed_sites_key(request, form.closed_user.pk, bound=False)
            return dict(code=code, errors=errors, closed_sites_key=key)
    else:
        errors = dict(method="Invalid method. Use POST. You used %s" % request.method)

    return dict(code=code, errors=errors)


@json.json_view
def signup(request):
    code = -1
    errors = None
    ip = request.META.get("HTTP_X_FORWARDED_FOR", None) or request.META["REMOTE_ADDR"]

    if request.method == "POST":
        form = SignupForm(data=request.POST, from_app=True, request=request)
        if form.errors:
            errors = form.errors
        if form.is_valid():
            try:
                new_user = form.save(request=request)
                sign_in(request, new_user, form.sign_in_method)
                logging.user(request, "~FG~SB~BBAPI NEW SIGNUP: ~FW%s / %s" % (new_user.email, ip))
                code = 1
            except forms.ValidationError as e:
                errors = [e.args[0]]
    else:
        errors = dict(method="Invalid method. Use POST. You used %s" % request.method)

    return dict(code=code, errors=errors)


@json.json_view
def logout(request):
    code = 1
    logging.user(request, "~FG~BBAPI Logout~FW")
    # views.py: the device a client names as device_id is forgotten while the login still holds
    # (apps/notifications/devices.py forget_at_sign_out); the sign out goes on whatever happens there.
    forget_at_sign_out(request)
    logout_user(request)

    return dict(code=code)


def add_site_load_script(request, token):
    code = 0
    usf = None
    profile = None
    user_profile = None
    starred_counts = {}

    def image_base64(image_name, path="icons/circular/"):
        image_file = open(os.path.join(settings.MEDIA_ROOT, "img/%s%s" % (path, image_name)), "rb")
        return base64.b64encode(image_file.read()).decode("utf-8")

    accept_image = image_base64("newuser_icn_setup.png")
    error_image = image_base64("newuser_icn_sharewith_active.png")
    new_folder_image = image_base64("g_icn_arrow_right.png")
    add_image = image_base64("g_icn_expand_hover.png")

    try:
        profiles = Profile.objects.filter(secret_token=token)
        if profiles:
            profile = profiles[0]
            usf = UserSubscriptionFolders.objects.get(user=profile.user)
            user_profile = MSocialProfile.get_user(user_id=profile.user.pk)
            starred_counts = MStarredStoryCounts.user_counts(profile.user.pk)
        else:
            code = -1
    except Profile.DoesNotExist:
        code = -1
    except UserSubscriptionFolders.DoesNotExist:
        code = -1

    return render(
        request,
        "api/share_bookmarklet.js",
        {
            "code": code,
            "token": token,
            "folders": (usf and usf.folders) or [],
            "user": profile and profile.user or {},
            "user_profile": user_profile and json.encode(user_profile.canonical()) or {},
            "starred_counts": json.encode(starred_counts),
            "accept_image": accept_image,
            "error_image": error_image,
            "add_image": add_image,
            "new_folder_image": new_folder_image,
        },
        content_type="application/javascript",
    )


def _own_new_folder(user, folder, new_folder):
    """Make the bookmarklet's new folder new_folder inside the person's own folder titled folder, and return both
    titles as made: a folder of the team's they name is one of their own instead, and a new top level folder doesn't
    take the title of the team's top level folder (apps/reader/folders.py)."""
    usf, _ = UserSubscriptionFolders.objects.get_or_create(user=user)
    tree = json.decode(usf.folders)
    folder = own_folder_leaf(user, tree, folder)
    if not (folder or "").strip():
        new_folder = own_top_level_title(new_folder, team_root_title(user, tree))
    usf.folders = json.encode(tree)
    usf.add_folder(folder, new_folder)
    return folder, new_folder


def add_site(request, token):
    code = 0
    profile = None
    message = None
    us = None
    get_post = getattr(request, request.method)
    url = get_post.get("url")
    folder = get_post.get("folder")
    new_folder = get_post.get("new_folder")
    callback = get_post.get("callback", "")

    if not url:
        code = -1
    else:
        try:
            profile = Profile.objects.get(secret_token=token)
            if new_folder:
                folder, new_folder = _own_new_folder(profile.user, folder, new_folder)
                folder = new_folder
            code, message, us = UserSubscription.add_subscription(
                user=profile.user, feed_address=url, folder=folder, bookmarklet=True
            )
        except Profile.DoesNotExist:
            code = -1

    if code > 0:
        message = "OK"

    if profile:
        logging.user(profile.user, "~FRAdding URL from site: ~SB%s (in %s)" % (url, folder), request=request)

    return HttpResponse(
        callback
        + "("
        + json.encode(
            {
                "code": code,
                "message": message,
                "usersub": us and us.feed_id,
            }
        )
        + ")",
        content_type="text/plain",
    )


@ajax_login_required
def add_site_authed(request):
    code = 0
    url = request.GET["url"]
    folder = request.GET["folder"]
    new_folder = request.GET.get("new_folder")
    callback = request.GET["callback"]
    user = get_user(request)

    if not url:
        code = -1
    else:
        if new_folder:
            folder, new_folder = _own_new_folder(user, folder, new_folder)
            folder = new_folder
        code, message, us = UserSubscription.add_subscription(
            user=user, feed_address=url, folder=folder, bookmarklet=True
        )

    if code > 0:
        message = "OK"

    logging.user(user, "~FRAdding authed URL from site: ~SB%s (in %s)" % (url, folder), request=request)

    return HttpResponse(
        callback
        + "("
        + json.encode(
            {
                "code": code,
                "message": message,
                "usersub": us and us.feed_id,
            }
        )
        + ")",
        content_type="text/plain",
    )


def check_share_on_site(request, token):
    code = 0
    story_url = request.GET.get("story_url")
    rss_url = request.GET.get("rss_url")
    callback = request.GET.get("callback", "")
    other_stories = None
    same_stories = None
    usersub = None
    message = None
    user = None
    users = {}
    your_story = None
    same_stories = None
    other_stories = None
    previous_stories = None

    if not story_url:
        response = HttpResponse(
            callback + "(" + json.encode({"code": -1, "message": gettext("No story_url specified.")}) + ")",
            content_type="text/plain",
        )
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET"
        return response

    try:
        user_profile = Profile.objects.get(secret_token=token)
        user = user_profile.user
    except Profile.DoesNotExist:
        code = -1

    logging.user(request.user, "~FBFinding feed (check_share_on_site): %s" % rss_url)
    feed = Feed.get_feed_from_url(rss_url, create=False, fetch=False)
    if not feed:
        rss_url = urllib.parse.urljoin(story_url, rss_url)
        logging.user(request.user, "~FBFinding feed (check_share_on_site): %s" % rss_url)
        feed = Feed.get_feed_from_url(rss_url, create=False, fetch=False)
    if not feed:
        logging.user(request.user, "~FBFinding feed (check_share_on_site): %s" % story_url)
        feed = Feed.get_feed_from_url(story_url, create=False, fetch=False)
    if not feed:
        parsed_url = urllib.parse.urlparse(story_url)
        base_url = "%s://%s%s" % (parsed_url.scheme, parsed_url.hostname, parsed_url.path)
        logging.user(request.user, "~FBFinding feed (check_share_on_site): %s" % base_url)
        feed = Feed.get_feed_from_url(base_url, create=False, fetch=False)
    if not feed:
        logging.user(request.user, "~FBFinding feed (check_share_on_site): %s" % (base_url + "/"))
        feed = Feed.get_feed_from_url(base_url + "/", create=False, fetch=False)

    if feed and user:
        try:
            usersub = UserSubscription.objects.filter(user=user, feed=feed)
        except UserSubscription.DoesNotExist:
            usersub = None
    if user:
        feed_id = feed and feed.pk
        your_story, same_stories, other_stories = MSharedStory.get_shared_stories_from_site(
            feed_id, user_id=user.pk, story_url=story_url
        )
        previous_stories = MSharedStory.objects.filter(user_id=user.pk).order_by("-shared_date").limit(3)
        previous_stories = [
            {
                "user_id": story.user_id,
                "story_title": story.story_title,
                "comments": story.comments,
                "shared_date": story.shared_date,
                "relative_date": relative_timesince(story.shared_date),
                "blurblog_permalink": story.blurblog_permalink(),
            }
            for story in previous_stories
        ]

        user_ids = set([user_profile.user.pk])
        for story in same_stories:
            user_ids.add(story["user_id"])
        for story in other_stories:
            user_ids.add(story["user_id"])

        profiles = MSocialProfile.profiles(user_ids)
        for profile in profiles:
            users[profile.user_id] = {
                "username": profile.username,
                "photo_url": profile.photo_url,
            }

    logging.user(user, "~BM~FCChecking share from site: ~SB%s" % (story_url), request=request)

    response = HttpResponse(
        callback
        + "("
        + json.encode(
            {
                "code": code,
                "message": message,
                "feed": feed,
                "subscribed": bool(usersub),
                "your_story": your_story,
                "same_stories": same_stories,
                "other_stories": other_stories,
                "previous_stories": previous_stories,
                "users": users,
            }
        )
        + ")",
        content_type="text/plain",
    )
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "GET"

    return response


# views.py: The longest story URL, in UTF-8 bytes, that share_story stores as the shared story's
# guid. MSharedStory indexes story_guid, and MongoDB 4.0 refuses an index entry of 1024 bytes or
# more: next to the user id in the unique index, 1005 bytes is the longest guid it takes.
MAX_SHARED_STORY_GUID_BYTES = 1000


def shared_story_guid(story_url):
    """The guid share_story gives a page shared from the bookmarklet: its URL, or the URL's SHA-1
    when the URL is too long to index (a Google search with all its tracking parameters). The
    full URL is kept in story_permalink either way. apps/api/views.py"""
    encoded_url = story_url.encode("utf-8")
    if len(encoded_url) <= MAX_SHARED_STORY_GUID_BYTES:
        return story_url
    return hashlib.sha1(encoded_url).hexdigest()


@required_params("story_url")
def share_story(request, token=None):
    code = 0
    story_url = request.POST["story_url"]
    comments = request.POST.get("comments", "")
    title = request.POST.get("title", None)
    content = request.POST.get("content", None)
    rss_url = request.POST.get("rss_url", None)
    feed_id = request.POST.get("feed_id", None) or 0
    feed = None
    message = None
    profile = None

    if request.user.is_authenticated:
        profile = request.user.profile
    else:
        try:
            profile = Profile.objects.get(secret_token=token)
        except Profile.DoesNotExist:
            code = -1
            if token:
                message = "Not authenticated, couldn't find user by token."
            else:
                message = "Not authenticated, no token supplied and not authenticated."

    if not profile:
        return HttpResponse(
            json.encode(
                {
                    "code": code,
                    "message": message,
                    "story": None,
                }
            ),
            content_type="text/plain",
        )

    if feed_id:
        feed = Feed.get_by_id(feed_id)
    else:
        if rss_url:
            logging.user(request.user, "~FBFinding feed (share_story): %s" % rss_url)
            feed = Feed.get_feed_from_url(rss_url, create=True, fetch=True)
        if not feed:
            logging.user(request.user, "~FBFinding feed (share_story): %s" % story_url)
            feed = Feed.get_feed_from_url(story_url, create=True, fetch=True)
        if feed:
            feed_id = feed.pk

    if content:
        content = lxml.html.fromstring(content)
        content.make_links_absolute(story_url)
        content = lxml.html.tostring(content)

    if not content or not title:
        importer = TextImporter(story=None, story_url=story_url, request=request, debug=settings.DEBUG)
        document = importer.fetch(skip_save=True, return_document=True)
        if document:
            if not content:
                content = document["content"]
            if not title:
                title = document["title"]

    story_guid = shared_story_guid(story_url)
    shared_story = (
        MSharedStory.objects.filter(user_id=profile.user.pk, story_feed_id=feed_id, story_guid=story_guid)
        .limit(1)
        .first()
    )
    created_share = not shared_story
    # views.py: a team site's story is read for the team (apps/team/accounts.py).
    accounts = site_accounts(profile.user)
    if not shared_story:
        story_db = {
            "story_guid": story_guid,
            "story_permalink": story_url,
            "story_title": title,
            "story_feed_id": feed_id,
            "story_content": content,
            "story_date": datetime.datetime.now(),
            "user_id": profile.user.pk,
            "comments": comments,
            "has_comments": bool(comments),
        }
        # views.py: a new share is reading the story, which a team bills a teammate for (apps/team/accounts.py
        # note_reading). The month is recorded first and the share made with it, in one transaction while the month is
        # unrecorded (reading_together), so a share refused when it is made rolls the month back, and a month that
        # can't be recorded makes no share for the next try to find. A share saved before that transaction failed to
        # commit is recorded by the next try, which finds it (below). Changing an existing share's comments is not
        # reading.
        with accounts.reading_together():
            accounts.note_reading()
            shared_story = MSharedStory.objects.create(**story_db)
        socialsubs = MSocialSubscription.objects.filter(subscription_user_id=profile.user.pk)
        for socialsub in socialsubs:
            socialsub.needs_unread_recalc = True
            socialsub.save()
        logging.user(profile.user, "~BM~FYSharing story from site: ~SB%s: %s" % (story_url, comments))
        message = "Sharing story from site: %s: %s" % (story_url, comments)
    else:
        # views.py: a share made in this span whose record of the month didn't commit is recorded now, and nothing
        # else about changing a share counts (apps/team/accounts.py note_share_found).
        accounts.note_share_found(shared_story.shared_date)
        shared_story.story_content = content
        shared_story.story_title = title
        shared_story.comments = comments
        shared_story.story_permalink = story_url
        shared_story.story_guid = story_guid
        shared_story.has_comments = bool(comments)
        shared_story.story_feed_id = feed_id
        shared_story.save()
        logging.user(
            profile.user, "~BM~FY~SBUpdating~SN shared story from site: ~SB%s: %s" % (story_url, comments)
        )
        message = "Updating shared story from site: %s: %s" % (story_url, comments)
    from apps.team.story_state import record_team_share

    record_team_share(profile.user, shared_story)
    try:
        socialsub = MSocialSubscription.objects.get(
            user_id=profile.user.pk, subscription_user_id=profile.user.pk
        )
    except MSocialSubscription.DoesNotExist:
        socialsub = None

    if socialsub:
        socialsub.mark_story_ids_as_read(
            [shared_story.story_hash],
            shared_story.story_feed_id,
            request=request,
            accounts=accounts,
            notes_reading=False,
        )
    else:
        RUserStory.mark_read(
            profile.user.pk,
            shared_story.story_feed_id,
            shared_story.story_hash,
            read_user_id=accounts.read_user_id(shared_story.story_feed_id),
            check_timeless=True,
        )
        accounts.record_reads([shared_story.story_hash])
        accounts.announce_reads([shared_story.story_hash])

    if created_share:
        # views.py: a new share teaches relevance at the next hourly collection (apps/relevance/signals.py
        # note_saves_and_shares). An account without relevance is asked nothing.
        note_saves_and_shares(profile.user, [shared_story.story_hash])

    shared_story.publish_update_to_subscribers()

    response = HttpResponse(
        json.encode(
            {
                "code": code,
                "message": message,
                "story": shared_story,
            }
        ),
        content_type="text/plain",
    )
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "POST"

    return response


@required_params("story_url", "title")
def save_story(request, token=None):
    code = 0
    story_url = request.POST["story_url"]
    user_tags = request.POST.getlist("user_tags") or request.POST.getlist("user_tags[]") or []
    add_user_tag = request.POST.get("add_user_tag", None)
    title = request.POST["title"]
    content = request.POST.get("content", None)
    rss_url = request.POST.get("rss_url", None)
    user_notes = request.POST.get("user_notes", None)
    feed_id = request.POST.get("feed_id", None) or 0
    feed = None
    message = None
    profile = None

    if request.user.is_authenticated:
        profile = request.user.profile
    else:
        try:
            profile = Profile.objects.get(secret_token=token)
        except Profile.DoesNotExist:
            code = -1
            if token:
                message = "Not authenticated, couldn't find user by token."
            else:
                message = "Not authenticated, no token supplied and not authenticated."

    if not profile:
        return HttpResponse(
            json.encode(
                {
                    "code": code,
                    "message": message,
                    "story": None,
                }
            ),
            content_type="text/plain",
        )

    if feed_id:
        feed = Feed.get_by_id(feed_id)
    else:
        if rss_url:
            logging.user(request.user, "~FBFinding feed (save_story): %s" % rss_url)
            feed = Feed.get_feed_from_url(rss_url, create=True, fetch=True)
        if not feed:
            logging.user(request.user, "~FBFinding feed (save_story): %s" % story_url)
            feed = Feed.get_feed_from_url(story_url, create=True, fetch=True)
        if feed:
            feed_id = feed.pk

    if content:
        content = lxml.html.fromstring(content)
        content.make_links_absolute(story_url)
        content = lxml.html.tostring(content)
    else:
        importer = TextImporter(story=None, story_url=story_url, request=request, debug=settings.DEBUG)
        document = importer.fetch(skip_save=True, return_document=True)
        if document:
            content = document["content"]
            if not title:
                title = document["title"]
        else:
            # The original page couldn't be fetched or parsed, so save the story without content
            content = ""

    if add_user_tag:
        user_tags = user_tags + [tag for tag in add_user_tag.split(",")]

    # views.py: on a team site the person sees, the site's stored story at the address is saved for the team, as the
    # reader saves it, and one the team has saved already gets these tags and notes (apps/team/saves.py
    # save_by_address).
    team_saved = save_by_address(request, profile.user, feed, story_url, user_tags, user_notes, updates=True)
    if team_saved:
        answer, created, team_save = team_saved
        if created:
            # views.py: the team's saves are logged by their story, never by the address or tags the person sent.
            logging.user(
                profile.user, "~BM~FCStarring story from site for the team: ~SB%s" % team_save.story_hash
            )
            message = "Saving story from site: %s: %s" % (story_url, user_tags)
            note_saves_and_shares(profile.user, [team_save.story_hash])
        elif team_save:
            message = "Updating saved story from site: %s: %s" % (story_url, user_tags)
        else:
            message = answer.get("message")
        response = HttpResponse(
            json.encode({"code": answer["code"], "message": message, "story": team_save}),
            content_type="text/plain",
        )
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "POST"
        return response

    starred_story = (
        MStarredStory.objects.filter(user_id=profile.user.pk, story_feed_id=feed_id, story_guid=story_url)
        .limit(1)
        .first()
    )
    created = False
    if not starred_story:
        story_db = {
            "story_guid": story_url,
            "story_permalink": story_url,
            "story_title": title,
            "story_feed_id": feed_id,
            "story_content": content,
            "story_date": datetime.datetime.now(),
            "starred_date": datetime.datetime.now(),
            "user_id": profile.user.pk,
            "user_tags": user_tags,
            "user_notes": user_notes,
        }
        try:
            starred_story = MStarredStory.objects.create(**story_db)
            created = True
        except NotUniqueError:
            # Saved stories are unique on (user_id, story_guid), so the filter above misses
            # a story already saved under a different feed id, and a double-posting
            # bookmarklet can race two creates. Grab the existing story and update it.
            starred_story = (
                MStarredStory.objects.filter(user_id=profile.user.pk, story_guid=story_url).limit(1).first()
            )

    if created:
        logging.user(profile.user, "~BM~FCStarring story from site: ~SB%s: %s" % (story_url, user_tags))
        message = "Saving story from site: %s: %s" % (story_url, user_tags)
        # views.py: a new save teaches relevance at the next hourly collection (apps/relevance/signals.py
        # note_saves_and_shares). An account without relevance is asked nothing.
        note_saves_and_shares(profile.user, [starred_story.story_hash])
    elif starred_story:
        starred_story.story_content = content
        starred_story.story_title = title
        starred_story.user_tags = user_tags
        starred_story.story_permalink = story_url
        starred_story.story_guid = story_url
        starred_story.story_feed_id = feed_id
        starred_story.user_notes = user_notes
        starred_story.save()
        logging.user(
            profile.user, "~BM~FC~SBUpdating~SN starred story from site: ~SB%s: %s" % (story_url, user_tags)
        )
        message = "Updating saved story from site: %s: %s" % (story_url, user_tags)
    else:
        code = -1
        message = "Story is already saved, but it couldn't be found to update."

    MStarredStoryCounts.schedule_count_tags_for_user(request.user.pk)

    response = HttpResponse(
        json.encode(
            {
                "code": code,
                "message": message,
                "story": starred_story,
            }
        ),
        content_type="text/plain",
    )
    response["Access-Control-Allow-Origin"] = "*"
    response["Access-Control-Allow-Methods"] = "POST"

    return response


def ip_addresses(request):
    # Read local file /srv/newsblur/apps/api/ip_addresses.txt and return that
    with open("/srv/newsblur/apps/api/ip_addresses.txt", "r") as f:
        addresses = f.read()

    if request.user.is_authenticated:
        mail_admins(f"IP Addresses accessed from {request.META['REMOTE_ADDR']} by {request.user}", addresses)

    return HttpResponse(addresses, content_type="text/plain")
