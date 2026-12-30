"""Intelligence trainer views: save and retrieve per-user classifiers for story scoring.

Handles saving classifier rules (by title, author, tag, feed, and AI prompt)
and populating the trainer modal with current classifier state.
"""

import datetime
from types import SimpleNamespace

import redis
from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext, ngettext
from django.views.decorators.http import require_POST
from mongoengine.queryset import NotUniqueError

from apps.analyzer.forms import PopularityQueryForm
from apps.analyzer.hidden_text import HiddenTextFilters, compile_hidden_text_pattern
from apps.analyzer.models import (
    SCOPED_CLASSIFIER_CLASSES,
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierHiddenText,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    MPopularityQuery,
    get_classifiers_for_user,
    save_classifier_score,
    validate_regex_pattern,
)
from apps.profile.models import Profile
from apps.reader.folders import resolve_folders
from apps.reader.models import FeedCredential, UserSubscription
from apps.relevance import forgetting
from apps.rss_feeds.models import Feed, MStory
from apps.social.models import MSocialSubscription
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import site_accounts
from apps.team.training import FocusRules, team_site_names, trainers_by_feed
from utils import json_functions as json
from utils import log as logging
from utils.ratelimit import ratelimit
from utils.user_functions import ajax_login_required, get_user
from vendor.timezones.utilities import localtime_for_timezone

# save_classifier's Hide Text keys: (is_regex, score). Score 0 removes the pattern. They
# follow the like_<type> naming of the other classifiers so the trainers' generic save
# code works for them, though a Hide Text pattern is only ever on or off.
HIDDEN_TEXT_KEYS = {
    "like_hidden_text": (False, 1),
    "like_hidden_text_regex": (True, 1),
    "remove_like_hidden_text": (False, 0),
    "remove_like_hidden_text_regex": (True, 0),
}
# save_classifier keys that say where a classifier goes rather than what it is.
SAVE_CONTEXT_KEYS = ("feed_id", "scope", "folder_name", "story_id")


def index(request):
    # /classifier/ has no page of its own, the trainer lives inside the reader.
    return redirect("index")


@require_POST
@ajax_login_required
@json.json_view
def save_classifier(request):
    post = request.POST
    feed_id = post.get("feed_id")
    if not feed_id:
        return dict(code=-1, message=gettext("Missing feed_id"))
    feed = None
    social_user_id = None

    # Scope controls: 'feed' (default), 'folder', or 'global'
    scope = post.get("scope", "feed")

    # Feed ids arrive as either a numeric feed id or a 'social:<user id>' blurblog id,
    # so reject anything else instead of blowing up on int().
    if feed_id.startswith("social:"):
        try:
            social_user_id = int(feed_id.replace("social:", ""))
        except ValueError:
            return dict(code=-1, message="Invalid feed_id: %s" % feed_id)
        feed_id = None
    else:
        try:
            feed_id = int(feed_id)
        except ValueError:
            return dict(code=-1, message="Invalid feed_id: %s" % feed_id)
        if feed_id:
            feed = get_object_or_404(Feed, pk=feed_id)
    code = 0
    message = "OK"
    payload = {}
    scope_folder_name = post.get("folder_name", "")
    if scope not in ("feed", "folder", "global"):
        scope = "feed"

    # Archive gating for folder/global scope
    if scope != "feed" and not request.user.profile.is_archive:
        return dict(code=-1, message=gettext("Premium Archive required for folder and global classifiers"))

    # Hide Text patterns can quote a private feed's text, so the log counts them instead.
    logged_post = {
        key: ("[%s hidden text]" % len(post.getlist(key)) if key in HIDDEN_TEXT_KEYS else post.getlist(key))
        for key in post.keys()
    }
    logging.user(
        request,
        "~FGSaving classifier: ~SB%s~SN (scope=%s%s) ~FW%s"
        % (feed, scope, " folder=%s" % scope_folder_name if scope == "folder" else "", logged_post),
    )

    # Hide Text patterns change what a story shows, not its score, so a save of only those
    # skips the unread recount below. A save with no changes at all still marks the site
    # trained, as it did before Hide Text.
    only_hidden_text = any(key in HIDDEN_TEXT_KEYS for key in post.keys()) and all(
        key in HIDDEN_TEXT_KEYS or key in SAVE_CONTEXT_KEYS for key in post.keys()
    )

    # views.py: training on a team site, or on a team folder, is the team's, saved on the team owner's account by
    # whoever on the team trains it, a team folder's under the owner's path for it (apps/team/accounts.py). Global
    # training and training on anything else stays the person's own.
    accounts = site_accounts(request.user)
    trained_user_id = request.user.pk
    told_feed_ids = [feed_id]
    # views.py: a folder rule's sites, and the team folder it names when it is the team's.
    folder_feed_ids = []
    team_folder = None

    # Mark subscription as dirty, so unread counts can be recalculated
    usersub = None
    socialsub = None
    if only_hidden_text:
        pass
    elif social_user_id:
        socialsub = MSocialSubscription.objects.get(
            user_id=request.user.pk, subscription_user_id=social_user_id
        )
        if not socialsub.needs_unread_recalc:
            socialsub.needs_unread_recalc = True
            socialsub.save()
    elif scope == "feed":
        usersub = accounts.subscription(feed) if feed else None
        team_site = bool(feed) and accounts.is_team_site(feed.pk)
        if team_site:
            trained_user_id = accounts.state_user_id(feed.pk)
        if usersub and (not usersub.needs_unread_recalc or not usersub.is_trained):
            usersub.needs_unread_recalc = True
            usersub.is_trained = True
            if team_site:
                usersub.save(update_fields=["needs_unread_recalc", "is_trained"])
            else:
                usersub.save()
        if team_site:
            # views.py: every teammate's own read state of the site counts with the team's training too
            # (apps/team/read_rows.py).
            accounts.dirty_read_rows([feed.pk])
    elif scope == "global":
        # Mark all user subscriptions as needing recalc
        UserSubscription.objects.filter(user=request.user).update(needs_unread_recalc=True)
    elif scope == "folder":
        # Mark subscriptions in the folder as needing recalc, a team folder's on the owner's account
        resolved_folders = resolve_folders(request.user)
        team_folder = accounts.team_folder(scope_folder_name, resolved_folders)
        folder_path = team_folder.reader if team_folder else scope_folder_name
        folder_feed_ids = resolved_folders.flatten_folders().get(folder_path, [])
        if team_folder:
            trained_user_id = accounts.owner_id
            scope_folder_name = team_folder.owner
            told_feed_ids = told_feed_ids + list(folder_feed_ids)
        if folder_feed_ids:
            UserSubscription.objects.filter(user_id=trained_user_id, feed_id__in=folder_feed_ids).update(
                needs_unread_recalc=True
            )
            if team_folder:
                accounts.dirty_read_rows(folder_feed_ids)

    def rule_user_id(use_scope, site_id):
        """The account a rule is saved on: a rule on a folder, the folder's; a global rule, the person's own; a rule
        on a site, the account _rule_user_id gives for site_id, the site it scores. Every rule a request sent from a
        blurblog saves is the person's own, folder and global rules too, as trained_user_id stays theirs."""
        if use_scope:
            return trained_user_id if scope == "folder" else request.user.pk
        return _rule_user_id(accounts, social_user_id, site_id)

    def rule_trainer(use_scope, site_id):
        """Who the rule records as setting it: the person saving it, for a rule of the team's training on a team folder
        or on a team site (_team_trainer), and nobody for anyone's own rule."""
        if use_scope:
            return request.user.pk if scope == "folder" and team_folder and not social_user_id else None
        return _team_trainer(accounts, social_user_id, site_id)

    # Tag and author collections have unique indexes on (user_id, feed_id, social_user_id,
    # value), and every global and folder classifier has feed_id 0, so one tag or author
    # can only be trained in one of those scopes. MClassifierTag declares its index;
    # the author index predates the current MClassifierAuthor model but still exists in
    # production Mongo. Report the conflict instead of dropping the save.
    scope_conflicts = []
    # views.py: the sites other than the request's that its site rules name. A request sent from a blurblog names
    # none: its rules are the person's own and score only in that blurblog (_rule_user_id).
    named_feed_ids = []
    # views.py: the sites whose own rules the request changed, and whether it changed a folder or all sites rule, for
    # the relevance scores kept from them (apps/relevance/forgetting.py).
    trained_feed_ids = set()
    scoped_changes = []

    def _changed(use_scope, site_id):
        if use_scope:
            scoped_changes.append(scope)
        elif site_id:
            trained_feed_ids.add(site_id)

    def _save_classifier(ClassifierCls, content_type):
        # Standard classifiers (non-regex)
        classifiers = {
            "like_" + content_type: (1, False),
            "dislike_" + content_type: (-1, False),
            "super_dislike_" + content_type: (-2, False),
            "remove_like_" + content_type: (0, False),
            "remove_dislike_" + content_type: (0, False),
            "remove_super_dislike_" + content_type: (0, False),
        }
        # Add regex classifier for title, text, url, and author types
        if content_type in ("title", "text", "url", "author"):
            classifiers.update(
                {
                    "like_" + content_type + "_regex": (1, True),
                    "dislike_" + content_type + "_regex": (-1, True),
                    "super_dislike_" + content_type + "_regex": (-2, True),
                    "remove_like_" + content_type + "_regex": (0, True),
                    "remove_dislike_" + content_type + "_regex": (0, True),
                    "remove_super_dislike_" + content_type + "_regex": (0, True),
                }
            )

        # Determine scope fields for this classifier type (not applicable to feed classifier)
        use_scope = content_type != "feed" and scope != "feed"

        for opinion, (score, is_regex) in classifiers.items():
            if opinion in post:
                post_contents = post.getlist(opinion)
                for post_content in post_contents:
                    if not post_content:
                        continue

                    # Validate regex patterns before saving
                    if is_regex and score != 0:
                        is_valid, error_msg = validate_regex_pattern(post_content)
                        if not is_valid:
                            logging.user(
                                request, "~FRInvalid regex pattern: %s - %s" % (post_content, error_msg)
                            )
                            continue

                    classifier_dict = {
                        "user_id": rule_user_id(use_scope, feed_id),
                        "feed_id": 0 if use_scope else (feed_id or 0),
                        "social_user_id": social_user_id or 0,
                    }
                    trainer = rule_trainer(use_scope, feed_id)
                    if use_scope:
                        classifier_dict["scope"] = scope
                        classifier_dict["folder_name"] = scope_folder_name if scope == "folder" else ""
                    if content_type in ("author", "tag", "title", "text", "url"):
                        max_length = ClassifierCls._fields[content_type].max_length
                        classifier_dict.update({content_type: post_content[:max_length]})
                        # Add is_regex for title, text, url, and author classifiers
                        if content_type in ("title", "text", "url", "author"):
                            classifier_dict["is_regex"] = is_regex
                        _changed(use_scope, feed_id)
                    elif content_type == "feed":
                        if not post_content.startswith("social:"):
                            classifier_dict["feed_id"] = post_content
                            # views.py: a rule on a site names the site it scores, and is saved on the account that
                            # holds that site's training for the person, whichever site the request was sent from:
                            # the team owner's for a team site they see, their own for any other. A rule sent from a
                            # blurblog scores only in that blurblog, so it is the person's own and changes no site's
                            # training (_rule_user_id).
                            named_feed_id = _site_id(post_content)
                            classifier_dict["user_id"] = rule_user_id(use_scope, named_feed_id)
                            trainer = rule_trainer(use_scope, named_feed_id)
                            if not social_user_id and named_feed_id and named_feed_id != feed_id:
                                named_feed_ids.append(named_feed_id)
                            _changed(use_scope, named_feed_id)
                    try:
                        save_classifier_score(ClassifierCls, classifier_dict, score, trained_by=trainer)
                    except NotUniqueError:
                        if use_scope:
                            scope_conflicts.append(post_content)

    _save_classifier(MClassifierAuthor, "author")
    _save_classifier(MClassifierTag, "tag")
    _save_classifier(MClassifierTitle, "title")
    _save_classifier(MClassifierText, "text")
    _save_classifier(MClassifierUrl, "url")
    _save_classifier(MClassifierFeed, "feed")
    named_feed_ids = list(dict.fromkeys(named_feed_ids))
    _mark_trained(accounts, named_feed_ids)

    # Hide Text patterns (apps/analyzer/hidden_text.py) are Premium Archive, checked here
    # like classifier scope. Regex patterns save like other regex classifiers and only
    # apply for Premium Pro (HiddenTextFilters), so a lapsed Pro account can re-save them.
    hidden_text_error = None
    for key, (is_regex, score) in HIDDEN_TEXT_KEYS.items():
        for pattern in post.getlist(key):
            pattern = pattern.strip()
            if not pattern:
                continue
            if score:
                if not request.user.profile.is_archive:
                    hidden_text_error = gettext("Hide Text requires Premium Archive")
                    continue
                if (
                    len(pattern) > MClassifierHiddenText._fields["text"].max_length
                    or compile_hidden_text_pattern(pattern, is_regex) is None
                ):
                    hidden_text_error = gettext('"%(pattern)s" can\'t be used to hide text.') % {
                        "pattern": pattern
                    }
                    continue
            identity = {
                "user_id": request.user.pk,
                "feed_id": 0 if scope != "feed" else (feed_id or 0),
                "social_user_id": social_user_id or 0,
                "text": pattern,
                "is_regex": is_regex,
            }
            if scope != "feed":
                identity["scope"] = scope
                identity["folder_name"] = scope_folder_name if scope == "folder" else ""
            save_classifier_score(MClassifierHiddenText, identity, score)

    # Handle AI prompt classifiers (content and image)
    # Content prompts: like_prompt / dislike_prompt (include_images=False)
    # Image prompts: like_image_prompt / dislike_image_prompt (include_images=True)
    prompt_opinions = {
        "like_prompt": ("focus", False),
        "dislike_prompt": ("hidden", False),
        "remove_like_prompt": (None, False),
        "remove_dislike_prompt": (None, False),
        "like_image_prompt": ("focus", True),
        "dislike_image_prompt": ("hidden", True),
        "remove_like_image_prompt": (None, True),
        "remove_dislike_image_prompt": (None, True),
    }
    for opinion, (classifier_type, include_images) in prompt_opinions.items():
        if opinion in post:
            for prompt_text in post.getlist(opinion):
                if not prompt_text:
                    continue
                if len(prompt_text) > 500:
                    continue
                use_scope = scope != "feed"
                MClassifierPrompt.set_training(
                    user_id=rule_user_id(use_scope, feed_id),
                    feed_id=0 if use_scope else (feed_id or 0),
                    folder_id=scope_folder_name if scope == "folder" else "",
                    prompt=prompt_text,
                    include_images=include_images,
                    classifier_type=classifier_type,
                )
                _changed(use_scope, feed_id)

    # Prompt classifiers only apply to new stories going forward (no backlog classification)

    # Update has_scoped_classifiers flag on profile, the team owner's for a team folder's training
    if scope != "feed":
        if trained_user_id != request.user.pk:
            Profile.objects.filter(user_id=trained_user_id, has_scoped_classifiers=False).update(
                has_scoped_classifiers=True
            )
        elif not request.user.profile.has_scoped_classifiers:
            request.user.profile.has_scoped_classifiers = True
            request.user.profile.save()

    # views.py: the relevance scores kept from the training this request changed are forgotten, so the next ask
    # scores those stories with it: a site's in the profile that ranks the site, a team folder's in the team's, and
    # the person's own folder's or all sites' in their own (apps/relevance/forgetting.py). A rule trained from a
    # blurblog scores only in that blurblog and forgets nothing.
    if not social_user_id:
        folder_changed = "folder" in scoped_changes
        forgetting.forget_trained_scores(
            request.user,
            accounts,
            sites=sorted(trained_feed_ids),
            own=folder_feed_ids if folder_changed and not team_folder else ("global" in scoped_changes),
            team=folder_feed_ids if folder_changed and team_folder else (),
        )

    # views.py: everyone who sees a team site hears that its training, and so its counts, changed, each told only of
    # the sites they see, the sites the request's site rules named among them.
    changed_feed_ids = [site for site in [feed_id] + named_feed_ids if site] if named_feed_ids else [feed_id]
    accounts.announce_sites(told_feed_ids + named_feed_ids, "feed:%s" % ",".join(map(str, changed_feed_ids)))

    story_id = post.get("story_id")
    # Hiding a story's boilerplate isn't praise for the story, so Hide Text keys don't count.
    has_positive_classifier = any(
        key.startswith("like_") and key not in HIDDEN_TEXT_KEYS and post.getlist(key) for key in post.keys()
    )
    if story_id and feed_id and has_positive_classifier:
        story, _ = MStory.find_story(story_feed_id=feed_id, story_id=story_id)
        if story:
            RTrendingStory.record_quality_action(story.story_hash, request.user.pk)

    if hidden_text_error:
        code = -1
        message = hidden_text_error
    if scope_conflicts:
        code = -1
        message = gettext(
            '"%(value)s" is already trained for all sites or in another folder. '
            "Change the scope on that classifier instead."
        ) % {"value": scope_conflicts[0]}

    response = dict(code=code, message=message, payload=payload)
    return response


@require_POST
@ajax_login_required
@json.json_view
def save_prompt_classifier(request):
    """Save or delete an AI prompt classifier with optional image vision support."""
    post = request.POST
    feed_id = int(post.get("feed_id", 0))
    prompt = post.get("prompt", "").strip()
    classifier_type = post.get("classifier_type", "focus")
    include_images = post.get("include_images", "false") == "true"
    action = post.get("action", "save")  # "save" or "delete"
    prompt_id = post.get("prompt_id", "")

    if classifier_type not in ("focus", "hidden"):
        return {"code": -1, "message": gettext("Invalid classifier_type")}

    # views.py: a prompt on a team site is the team's, saved on the team owner's account with the owner's score caches
    # by whoever on the team trains it (apps/team/accounts.py). A prompt on no site stays the person's own.
    accounts = site_accounts(request.user)
    trained_user_id = accounts.state_user_id(feed_id) if feed_id else request.user.pk

    if action == "delete" and prompt_id:
        try:
            deleted = MClassifierPrompt.delete_training_by_id(_prompt_user_id(accounts, prompt_id), prompt_id)
            logging.user(request, "~FGDeleted prompt classifier: ~SB%s" % prompt_id)
        except MClassifierPrompt.DoesNotExist:
            return {"code": -1, "message": gettext("Prompt classifier not found")}
        # views.py: the relevance scores the prompt's verdicts decided are forgotten (apps/relevance/forgetting.py):
        # its site's; for a prompt on a folder, its folder's sites in the profile the folder belongs to, the team's for
        # a team folder, read only once someone uses relevance; and for a prompt on all sites, every score of the
        # person's own profile and never the team's.
        if deleted.feed_id:
            forgetting.forget_trained_scores(request.user, accounts, sites=[deleted.feed_id])
        else:
            forgetting.forget_trained_scores(request.user, accounts, folder_prompt=deleted)
    elif action == "save" and prompt:
        if len(prompt) > 500:
            return {"code": -1, "message": gettext("Prompt too long (max 500 characters)")}

        MClassifierPrompt.set_training(
            user_id=trained_user_id,
            feed_id=feed_id,
            prompt=prompt,
            classifier_type=classifier_type,
            include_images=include_images,
        )
        logging.user(
            request,
            "~FGSaved prompt classifier: ~SB%s~SN (type=%s, images=%s) ~FW%s"
            % (feed_id, classifier_type, include_images, prompt[:50]),
        )

        # Mark subscription as needing recalc
        if feed_id:
            usersub = accounts.subscription(feed_id)
            if usersub:
                usersub.needs_unread_recalc = True
                if accounts.is_team_site(feed_id):
                    usersub.save(update_fields=["needs_unread_recalc"])
                    accounts.dirty_read_rows([feed_id])
                else:
                    usersub.save()

        # views.py: the relevance scores kept from the prompt's verdicts on the site, or on all of the person's own
        # sites for a prompt on none, are forgotten (apps/relevance/forgetting.py).
        if feed_id:
            forgetting.forget_trained_scores(request.user, accounts, sites=[feed_id])
        else:
            forgetting.forget_trained_scores(request.user, accounts, own=True)

        # Prompt classifiers only apply to new stories going forward (no backlog classification)
    else:
        return {"code": -1, "message": gettext("Missing prompt or prompt_id")}

    # Return current prompt classifiers for this feed
    prompts = MClassifierPrompt.objects.filter(user_id=trained_user_id, feed_id=feed_id)
    prompt_list = [
        {
            "id": str(p.id),
            "prompt": p.prompt,
            "classifier_type": p.classifier_type,
            "include_images": p.include_images,
        }
        for p in prompts
    ]

    accounts.announce_sites([feed_id], "feed:%s" % feed_id)

    return {
        "code": 0,
        "message": "OK",
        "prompt_classifiers": prompt_list,
    }


def _site_id(value):
    """A site id a training request sends, as an int, or None for anything else."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _rule_user_id(accounts, social_user_id, site_id):
    """The account a rule on a site is saved on, replaced on and removed from, by both training endpoints. A rule
    trained from a blurblog carries its social_user_id and scores stories only in that blurblog, which is the person's
    own subscription, so it is the person's own whatever site it names, as on an account on no team. Any other rule
    is saved on the account that holds site_id's training for the person: the team owner's for a team site they see
    (apps/team/accounts.py), their own for any other site and for a rule on no site."""
    if social_user_id or not site_id:
        return accounts.user_id
    return accounts.state_user_id(site_id)


def _team_trainer(accounts, social_user_id, site_id):
    """Who a rule on a site records as setting it (apps/analyzer/models.py MClassifierTitle.trained_by): the person
    saving it when it is the team's training on a team site they see, kept on the account holding the team's sites
    (_rule_user_id), and nobody for any other rule. Nothing is read for it."""
    if not accounts.team_id or social_user_id or not site_id or not accounts.is_team_site(site_id):
        return None
    return accounts.user_id


def _mark_trained(accounts, feed_ids):
    """Mark trained and due a recount the subscriptions that hold these sites for the person, their own or a team
    site's owner's row (apps/team/accounts.py), as a save marks the site it was sent for. A site rule naming another
    site changes that site's scores."""
    for feed_id in feed_ids:
        usersub = accounts.subscription(feed_id)
        if usersub and (not usersub.needs_unread_recalc or not usersub.is_trained):
            usersub.needs_unread_recalc = True
            usersub.is_trained = True
            usersub.save(update_fields=["needs_unread_recalc", "is_trained"])
    accounts.dirty_read_rows(feed_ids)


def _prompt_user_id(accounts, prompt_id):
    """The account a prompt being deleted is kept on: the person's own, or for the team's training on a team site or
    a team folder they see, the team owner's. Any other prompt of the owner's is no prompt of theirs to delete.
    """
    if not accounts.team_id or accounts.is_owner:
        return accounts.user_id
    if MClassifierPrompt.objects.filter(id=prompt_id, user_id=accounts.user_id).count():
        return accounts.user_id
    prompt = MClassifierPrompt.objects.filter(id=prompt_id, user_id=accounts.owner_id).first()
    if prompt and accounts.holds_team_prompt(prompt):
        return accounts.owner_id
    return accounts.user_id


# views.py: How many of a story's images "Test on this story" judges. Each one is downloaded
# before Jev sees it, and the whole test has to finish inside one web request: five images
# download in one round (jev.IMAGE_FETCH_WORKERS) and go to Jev in one round of parallel
# requests (jev.IMAGE_REQUEST_WORKERS).
TEST_PROMPT_MAX_IMAGES = 5

# views.py: Readers whose filters aren't running can try AI filters this many times a day, to
# see whether a filter matches: free accounts, and plans whose monthly AI credits are used up
# (apps/analyzer/ai_credits.py). Otherwise tests spend credits like the filters do.
TEST_PROMPT_DAILY_LIMIT = 10


def _test_prompt_count_key(user):
    """Redis key counting today's prompt tests, where today is the reader's own day."""
    today = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone).date()
    return "AIT:%s:%s" % (user.pk, today.isoformat())


@require_POST
@ajax_login_required
@ratelimit(minutes=1, requests=20, use_path=True)
@json.json_view
def test_prompt_classifier(request):
    """Test an AI filter against one story with Jev, by its text or by each of its images.

    views.py: Open to every account. Anyone can write AI filters and see how they judge a
    story; they only score stories while the reader has AI credits, which the trainer shows
    next to them. Readers whose filters aren't running get TEST_PROMPT_DAILY_LIMIT tests a
    day. A test reserves its slot before Jev is called, so simultaneous tests can't all slip
    under the limit, and gives it back when it fails, so a failed request doesn't use one up.
    """
    from apps.analyzer import ai_credits, jev

    post = request.POST
    prompt_text = post.get("prompt", "").strip()
    story_hash = post.get("story_hash", "")
    include_images = post.get("include_images", "false") == "true"
    # Test the direction the reader is editing, so a hidden filter is described and
    # judged the way it will run.
    classifier_type = "hidden" if post.get("classifier_type") == "hidden" else "focus"

    if not prompt_text:
        return {"code": -1, "message": gettext("Missing prompt")}
    if len(prompt_text) > 500:
        return {"code": -1, "message": gettext("Prompt too long (max 500 characters)")}
    if not story_hash:
        return {"code": -1, "message": gettext("Missing story_hash")}
    if not jev.is_configured():
        return {
            "code": -1,
            "message": gettext("Natural language classifiers aren't available on this server"),
        }

    try:
        story_db = MStory.objects.get(story_hash=story_hash)
    except MStory.DoesNotExist:
        story_db = None
    if not FeedCredential.can_read_story(story_db, request.user):
        return {"code": -1, "message": gettext("Story not found")}

    image_urls = (story_db.image_urls or [])[:TEST_PROMPT_MAX_IMAGES]
    if include_images and not image_urls:
        return {"code": -1, "message": gettext("Story has no images")}

    # views.py: the free tests are each person's own, counted under their own key, while whether their classifiers
    # run is the answer for the credits they spend, the team owner's on a team (Profile.credits_profile).
    counted = not ai_credits.can_run(request.user.profile.credits_profile)
    if counted:
        count_key = _test_prompt_count_key(request.user)
        r = redis.Redis(connection_pool=settings.REDIS_POOL)
        reserved = r.incr(count_key)
        r.expire(count_key, 2 * 24 * 60 * 60)
        if reserved > TEST_PROMPT_DAILY_LIMIT:
            r.decr(count_key)
            logging.user(request, "~FRAI filter test limit reached")
            if request.user.profile.can_use_ai_classifiers:
                message = ngettext(
                    "You've used today's %(count)s free natural language classifier test. It resets at midnight, "
                    "and your credits reset on the 1st.",
                    "You've used today's %(count)s free natural language classifier tests. They reset at midnight, "
                    "and your credits reset on the 1st.",
                    TEST_PROMPT_DAILY_LIMIT,
                )
            else:
                message = ngettext(
                    "You've used today's %(count)s free natural language classifier test. It resets at midnight. "
                    "Premium includes monthly credits that run your classifiers on every new story.",
                    "You've used today's %(count)s free natural language classifier tests. They reset at midnight. "
                    "Premium includes monthly credits that run your classifiers on every new story.",
                    TEST_PROMPT_DAILY_LIMIT,
                )
            return {
                "code": -1,
                "test_limit_reached": True,
                "message": message % {"count": TEST_PROMPT_DAILY_LIMIT},
            }

    test_filter = SimpleNamespace(
        key="test", prompt=prompt_text, classifier_type=classifier_type, include_images=include_images
    )
    succeeded = False
    try:
        response = _run_prompt_test(request, test_filter, story_db, image_urls if include_images else None)
        succeeded = response["code"] == 0
    finally:
        if counted and not succeeded:
            r.decr(count_key)
    return response


def _run_prompt_test(request, test_filter, story_db, image_urls):
    """Judge one story's text, or each of its images when image_urls is given, with Jev."""
    from apps.analyzer import jev

    if image_urls:
        # Each image is judged as its own story, so the trainer can label every image.
        image_stories = [
            {"story_hash": "img_%d" % i, "image_urls": [url]} for i, url in enumerate(image_urls)
        ]
        scores = jev.classify_stories([test_filter], image_stories, user_id=request.user.pk).get("test", {})
        if len(scores) < len(image_stories):
            return {"code": -1, "message": gettext("Classification failed, please try again")}
        image_results = [1 if scores["img_%d" % i] else 0 for i in range(len(image_stories))]
        classification = 1 if any(image_results) else 0
    else:
        story_dict = {
            "story_hash": story_db.story_hash,
            "story_title": story_db.story_title or "",
            "story_content": story_db.story_content_str or "",
        }
        scores = jev.classify_stories([test_filter], [story_dict], user_id=request.user.pk).get("test", {})
        if story_db.story_hash not in scores:
            return {"code": -1, "message": gettext("Classification failed, please try again")}
        classification = 1 if scores[story_db.story_hash] else 0

    logging.user(
        request,
        "~FBTested %s prompt: ~SB%s~SN → %s ~FW%s"
        % ("image" if image_urls else "text", story_db.story_hash, classification, test_filter.prompt[:50]),
    )

    response = {
        "code": 0,
        "classification": classification,
        # The topic the filter was understood as, e.g. "sports" for "Hide anything about sports".
        "description": jev.describe_filter(
            test_filter.prompt,
            test_filter.classifier_type,
            include_images=test_filter.include_images,
            user_id=request.user.pk,
        ),
    }
    if image_urls:
        response["image_results"] = image_results
    return response


@json.json_view
def get_classifiers_feed(request, feed_id):
    user = get_user(request)
    code = 0

    # views.py: a team site's training is the team's, read on the owner's account the way its stories are scored
    # (apps/team/accounts.py classifier_contexts), and marked as the team's.
    accounts = site_accounts(user)
    if accounts.is_team_site(int(feed_id)):
        site = int(feed_id)
        context = accounts.classifier_contexts([site], [site], feed_id=site).for_feed(site)
        hidden_text_filters = HiddenTextFilters.for_user(user)
        answer = dict(
            code=code,
            payload=context.classifiers_for_feed(
                site, classifier_hidden_texts=hidden_text_filters.classifiers_for_feed(site)
            ),
            team=True,
        )
        # views.py: who on the team set each rule, under the keys the payload scores it under, and the Focus rule
        # the site's training sends (apps/team/training.py).
        trainers = trainers_by_feed(accounts, context, [site])
        if site in trainers:
            answer["trained_by"] = trainers[site]
        focus_rule = (
            FocusRules(accounts, [site])
            .answers(lambda site_ids: team_site_names(accounts, site_ids))
            .get(site)
        )
        if focus_rule:
            answer["focus_rule"] = focus_rule
        return answer

    payload = get_classifiers_for_user(user, feed_id=feed_id)

    response = dict(code=code, payload=payload)

    return response


@require_POST
@ajax_login_required
@json.json_view
def save_all_classifiers(request):
    """
    Bulk save classifiers for multiple feeds in a single request.
    Expects JSON body with format:
    {
        "classifiers": {
            "feed_id": {
                "like_author": ["author1", "author2"],
                "dislike_tag": ["tag1"],
                "remove_like_title": ["title1"],
                ...
            },
            ...
        }
    }
    """
    try:
        body = json.decode(request.body)
    except (ValueError, TypeError):
        return {"code": -1, "message": gettext("Invalid JSON")}

    classifiers_by_feed = body.get("classifiers", {})
    if not classifiers_by_feed:
        return {"code": 0, "message": gettext("No classifiers to save")}

    logging.user(request, "~FGBulk saving classifiers for ~SB%s~SN feeds" % len(classifiers_by_feed))

    feeds_updated = []
    named_feed_ids = []
    # views.py: training on a team site is the team's, saved on the team owner's account (apps/team/accounts.py).
    accounts = site_accounts(request.user)

    for feed_id_str, classifier_data in classifiers_by_feed.items():
        feed_id = None
        social_user_id = None

        if feed_id_str.startswith("social:"):
            social_user_id = int(feed_id_str.replace("social:", ""))
        else:
            feed_id = int(feed_id_str)

        # Mark subscription as dirty for unread recalc
        if social_user_id:
            try:
                socialsub = MSocialSubscription.objects.get(
                    user_id=request.user.pk, subscription_user_id=social_user_id
                )
                if not socialsub.needs_unread_recalc:
                    socialsub.needs_unread_recalc = True
                    socialsub.save()
            except MSocialSubscription.DoesNotExist:
                pass
        else:
            usersub = accounts.subscription(feed_id)
            if usersub and (not usersub.needs_unread_recalc or not usersub.is_trained):
                usersub.needs_unread_recalc = True
                usersub.is_trained = True
                if accounts.is_team_site(feed_id):
                    usersub.save(update_fields=["needs_unread_recalc", "is_trained"])
                else:
                    usersub.save()
            accounts.dirty_read_rows([feed_id])

        # Process each classifier type
        trained_user_id = _rule_user_id(accounts, social_user_id, feed_id)
        for named_feed_id in _save_classifiers_for_feed(
            trained_user_id, feed_id, social_user_id, classifier_data, accounts
        ):
            if named_feed_id not in named_feed_ids:
                named_feed_ids.append(named_feed_id)
        feeds_updated.append(feed_id_str)

    # views.py: a site a rule named that the request sent no training for is marked and told of as save_classifier
    # marks and tells of it.
    keyed_feed_ids = {_site_id(feed_id_str) for feed_id_str in feeds_updated}
    named_feed_ids = [site for site in named_feed_ids if site not in keyed_feed_ids]
    _mark_trained(accounts, named_feed_ids)
    told = feeds_updated + [str(site) for site in named_feed_ids]

    # views.py: the relevance scores kept from each site's training are forgotten in the profile that ranks the site
    # (apps/relevance/forgetting.py). A blurblog's rules, keyed "social:<user id>", score only in that blurblog and
    # forget nothing.
    forgetting.forget_trained_scores(
        request.user, accounts, sites=sorted({site for site in keyed_feed_ids if site} | set(named_feed_ids))
    )

    # Publish update notification, to everyone who sees a team site among them, each told only of the sites they see
    accounts.announce_sites(told, "feed:%s" % ",".join(map(str, told)))

    return {"code": 0, "message": "OK", "feeds_updated": feeds_updated}


def _save_classifiers_for_feed(user_id, feed_id, social_user_id, classifier_data, accounts):
    """
    Helper function to save classifiers for a single feed, on user_id, the account that holds the feed's training.
    A site rule naming any other site is saved on the account that holds that site's training for the person
    (accounts, apps/team/accounts.py), as save_classifier saves it. Returns those other sites. A blurblog's rules,
    sent with its social_user_id, are all the person's own and name no other site (_rule_user_id). A rule of the
    team's training records who saved it, as save_classifier records it (_team_trainer).
    classifier_data is a dict like:
    {
        "like_author": ["author1"],
        "dislike_tag": ["tag1"],
        "like_title_regex": ["pattern.*"],
        ...
    }
    """
    classifier_types = {
        "author": MClassifierAuthor,
        "tag": MClassifierTag,
        "title": MClassifierTitle,
        "text": MClassifierText,
        "url": MClassifierUrl,
        "feed": MClassifierFeed,
    }

    # Types that support regex matching
    regex_types = ("title", "text", "url", "author")
    named_feed_ids = []

    # Same opinions as save_classifier, so super-dislikes from Manage Training's site pills save
    classifiers_config = {
        "like_": 1,
        "dislike_": -1,
        "super_dislike_": -2,
        "remove_like_": 0,
        "remove_dislike_": 0,
        "remove_super_dislike_": 0,
    }

    for content_type, ClassifierCls in classifier_types.items():
        for prefix, score in classifiers_config.items():
            # Build list of keys to check: standard and regex (for applicable types)
            keys_to_check = [(prefix + content_type, False)]
            if content_type in regex_types:
                keys_to_check.append((prefix + content_type + "_regex", True))

            for key, is_regex in keys_to_check:
                if key not in classifier_data:
                    continue

                values = classifier_data[key]
                if not isinstance(values, list):
                    values = [values]

                for value in values:
                    if not value:
                        continue

                    # Validate regex patterns before saving
                    if is_regex and score != 0:
                        is_valid, error_msg = validate_regex_pattern(value)
                        if not is_valid:
                            logging.info("Invalid regex pattern: %s - %s" % (value, error_msg))
                            continue

                    classifier_dict = {
                        "user_id": user_id,
                        "feed_id": feed_id or 0,
                        "social_user_id": social_user_id or 0,
                    }
                    trainer = _team_trainer(accounts, social_user_id, feed_id)

                    if content_type in ("author", "tag", "title", "text", "url"):
                        max_length = ClassifierCls._fields[content_type].max_length
                        classifier_dict[content_type] = value[:max_length]
                        # Set is_regex for types that support it
                        if content_type in regex_types:
                            classifier_dict["is_regex"] = is_regex
                    elif content_type == "feed":
                        if not str(value).startswith("social:"):
                            named_feed_id = _site_id(value)
                            if named_feed_id is None:
                                # Skip invalid feed IDs
                                continue
                            classifier_dict["feed_id"] = named_feed_id
                            classifier_dict["user_id"] = _rule_user_id(
                                accounts, social_user_id, named_feed_id
                            )
                            trainer = _team_trainer(accounts, social_user_id, named_feed_id)
                            if (
                                not social_user_id
                                and named_feed_id != feed_id
                                and named_feed_id not in named_feed_ids
                            ):
                                named_feed_ids.append(named_feed_id)

                    try:
                        save_classifier_score(ClassifierCls, classifier_dict, score, trained_by=trainer)
                    except NotUniqueError:
                        continue

    # Handle AI prompt classifiers (prompt = text-only, image_prompt = VLM)
    prompt_opinions = {
        "like_prompt": ("focus", False),
        "dislike_prompt": ("hidden", False),
        "remove_like_prompt": (None, False),
        "remove_dislike_prompt": (None, False),
        "like_image_prompt": ("focus", True),
        "dislike_image_prompt": ("hidden", True),
        "remove_like_image_prompt": (None, True),
        "remove_dislike_image_prompt": (None, True),
    }
    for opinion, (classifier_type, include_images) in prompt_opinions.items():
        if opinion not in classifier_data:
            continue
        values = classifier_data[opinion]
        if not isinstance(values, list):
            values = [values]
        for prompt_text in values:
            if not prompt_text:
                continue
            MClassifierPrompt.set_training(
                user_id=user_id,
                feed_id=feed_id or 0,
                prompt=prompt_text,
                include_images=include_images,
                classifier_type=classifier_type,
            )

    return named_feed_ids


def popularity_query(request):
    if request.method == "POST":
        form = PopularityQueryForm(request.POST)
        if form.is_valid():
            logging.user(
                request.user,
                '~BC~FRPopularity query: ~SB%s~SN requests "~SB~FM%s~SN~FR"'
                % (request.POST["email"], request.POST["query"]),
            )
            query = MPopularityQuery.objects.create(email=request.POST["email"], query=request.POST["query"])
            query.queue_email()

            response = render(
                request,
                "analyzer/popularity_query.xhtml",
                {
                    "success": True,
                    "popularity_query_form": form,
                },
            )
            response.set_cookie("newsblur_popularity_query", request.POST["query"])

            return response
        else:
            logging.user(
                request.user,
                '~BC~FRFailed popularity query: ~SB%s~SN requests "~SB~FM%s~SN~FR"'
                % (request.POST["email"], request.POST["query"]),
            )
    else:
        logging.user(request.user, "~BC~FRPopularity query form loading")
        form = PopularityQueryForm(initial={"query": request.COOKIES.get("newsblur_popularity_query", "")})

    response = render(
        request,
        "analyzer/popularity_query.xhtml",
        {
            "popularity_query_form": form,
        },
    )

    return response


@ajax_login_required
@json.json_view
def get_ai_classifier_usage(request):
    """This month's usage credits, and about how many a month classifiers on a site spend.

    views.py: The trainer shows the estimate next to each classifier section. usage_credits and
    the *_usage_credits_per_month estimates are in credits (cents). ai_credits and the
    *_credits_per_month estimates are in millicents for iOS and Android builds that count 1,000
    credits to the cent. avg_cost_per_text, avg_cost_per_image, current_cycle_spend,
    usage_billing_limit and is_limit_reached are for builds from before credits, which still
    read them (apps/analyzer/ai_credits.py). On a team the credits are the owner's
    (Profile.credits_payloads).
    """
    from apps.analyzer import ai_credits

    profile = request.user.profile
    credit_payloads = profile.credits_payloads()
    credits = credit_payloads["usage_credits"]
    feed_id = int(request.GET.get("feed_id", 0) or request.POST.get("feed_id", 0) or 0)
    stories_per_month = 0
    if feed_id:
        feed = Feed.get_by_id(feed_id)
        stories_per_month = (feed and feed.stories_last_month) or 0
    text_micro = ai_credits.estimate_monthly_microdollars(stories_per_month, False)
    image_micro = ai_credits.estimate_monthly_microdollars(stories_per_month, True)

    return {
        "code": 0,
        "can_use_ai": profile.can_use_ai_classifiers,
        "usage_credits": credits,
        "ai_credits": credit_payloads["ai_credits"],
        "stories_per_month": stories_per_month,
        "text_usage_credits_per_month": ai_credits.estimate_monthly_credits(stories_per_month, False),
        "image_usage_credits_per_month": ai_credits.estimate_monthly_credits(stories_per_month, True),
        "text_credits_per_month": text_micro // ai_credits.MICRODOLLARS_PER_MILLICENT,
        "image_credits_per_month": image_micro // ai_credits.MICRODOLLARS_PER_MILLICENT,
        "avg_cost_per_text": ai_credits.TEXT_STORY_MICRODOLLARS / 1_000_000,
        "avg_cost_per_image": ai_credits.IMAGE_STORY_MICRODOLLARS / 1_000_000,
        "current_cycle_spend": credits["overage_usd"],
        "usage_billing_limit": credits["monthly_limit"],
        "is_limit_reached": credits["pause_reason"] == "limit",
    }
