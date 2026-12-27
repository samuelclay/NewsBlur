"""Intelligence classifier models stored in MongoDB.

Per-user classifiers (MClassifierTitle, MClassifierAuthor, MClassifierTag,
MClassifierFeed, MClassifierPrompt) that score stories as liked (+1),
neutral (0), or disliked (-1). Supports both keyword-based and AI prompt
classifiers.
"""

import datetime
import re
import threading
import unicodedata
from collections import defaultdict
from contextlib import contextmanager

import mongoengine as mongo
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import EmailMultiAlternatives
from django.db import models, transaction
from django.template.loader import render_to_string
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference

from apps.analyzer.tasks import EmailPopularityQuery
from apps.rss_feeds.models import Feed
from utils import log as logging
from utils.story_functions import strip_tags

# Regex timeout in seconds to prevent ReDoS attacks
REGEX_TIMEOUT = 0.1  # 100ms


def validate_regex_pattern(pattern):
    """
    Validate a regex pattern.
    Returns (is_valid, error_message).
    """
    try:
        re.compile(pattern)
        return True, None
    except re.error as e:
        return False, str(e)


def safe_regex_match(pattern, text, timeout=REGEX_TIMEOUT):
    """
    Safely perform regex matching with timeout protection.
    Returns True if pattern matches, False otherwise.
    Uses threading-based timeout (works on all platforms).
    """
    result = [False]
    exception = [None]

    def do_match():
        try:
            compiled = re.compile(pattern, re.IGNORECASE)
            if compiled.search(text):
                result[0] = True
        except Exception as e:
            exception[0] = e

    thread = threading.Thread(target=do_match)
    thread.daemon = True
    thread.start()
    thread.join(timeout)

    if thread.is_alive():
        # Thread is still running, regex timed out
        return False

    if exception[0]:
        # Regex raised an exception
        return False

    return result[0]


class FeatureCategory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    feed = models.ForeignKey(Feed, on_delete=models.CASCADE)
    feature = models.CharField(max_length=255)
    category = models.CharField(max_length=255)
    count = models.IntegerField(default=0)

    def __str__(self):
        return "%s - %s (%s)" % (self.feature, self.category, self.count)


class Category(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    feed = models.ForeignKey(Feed, on_delete=models.CASCADE)
    category = models.CharField(max_length=255)
    count = models.IntegerField(default=0)

    def __str__(self):
        return "%s (%s)" % (self.category, self.count)


class MPopularityQuery(mongo.Document):
    email = mongo.StringField()
    query = mongo.StringField()
    is_emailed = mongo.BooleanField()
    creation_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "popularity_query",
        "allow_inheritance": False,
    }

    def __str__(self):
        return '%s - "%s"' % (self.email, self.query)

    def queue_email(self):
        EmailPopularityQuery.delay(pk=str(self.pk))

    @classmethod
    def ensure_all_sent(cls, queue=True):
        for query in cls.objects.all().order_by("creation_date"):
            query.ensure_sent(queue=queue)

    def ensure_sent(self, queue=True):
        if self.is_emailed:
            logging.debug(" ---> Already sent %s" % self)
            return

        if queue:
            self.queue_email()
        else:
            self.send_email()

    def send_email(self, limit=5000):
        filename = Feed.xls_query_popularity(self.query, limit=limit)
        xlsx = open(filename, "r")

        params = {"query": self.query}
        text = render_to_string("mail/email_popularity_query.txt", params)
        html = render_to_string("mail/email_popularity_query.xhtml", params)
        subject = 'Keyword popularity spreadsheet: "%s"' % self.query
        msg = EmailMultiAlternatives(
            subject, text, from_email="NewsBlur <%s>" % settings.HELLO_EMAIL, to=["<%s>" % (self.email)]
        )
        msg.attach_alternative(html, "text/html")
        msg.attach(filename, xlsx.read(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        msg.send()

        self.is_emailed = True
        self.save()

        logging.debug(" -> ~BB~FM~SBSent email for popularity query: %s" % self)


class MClassifierTitle(mongo.Document):
    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    title = mongo.StringField(max_length=255)
    score = mongo.IntField()
    is_regex = mongo.BooleanField(default=False)
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training, on making it or changing its score
    # (apps/analyzer/views.py save_classifier). Empty for anyone's own rule and for a rule set before it was kept.
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_title",
        "indexes": [
            ("user_id", "feed_id"),
            "feed_id",
            ("user_id", "social_user_id"),
            "social_user_id",
            "is_regex",
            "scope",
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        regex_indicator = " [regex]" if self.is_regex else ""
        return "%s - %s/%s: (%s) %s%s" % (
            user,
            self.feed_id,
            self.social_user_id,
            self.score,
            self.title[:30],
            regex_indicator,
        )


class MClassifierUrl(mongo.Document):
    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    url = mongo.StringField(max_length=2048)  # URLs can be long
    score = mongo.IntField()
    is_regex = mongo.BooleanField(default=False)
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training (MClassifierTitle.trained_by).
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_url",
        "indexes": [
            ("user_id", "feed_id"),
            "feed_id",
            ("user_id", "social_user_id"),
            "social_user_id",
            "is_regex",
            "scope",
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        regex_indicator = " [regex]" if self.is_regex else ""
        return "%s - %s/%s: (%s) %s%s" % (
            user,
            self.feed_id,
            self.social_user_id,
            self.score,
            self.url[:50],
            regex_indicator,
        )


class MClassifierText(mongo.Document):
    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    text = mongo.StringField(max_length=255)
    score = mongo.IntField()
    is_regex = mongo.BooleanField(default=False)
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training (MClassifierTitle.trained_by).
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_text",
        "indexes": [
            ("user_id", "feed_id"),
            "feed_id",
            ("user_id", "social_user_id"),
            "social_user_id",
            "is_regex",
            "scope",
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        regex_indicator = " [regex]" if self.is_regex else ""
        return "%s - %s/%s: (%s) %s%s" % (
            user,
            self.feed_id,
            self.social_user_id,
            self.score,
            self.text[:30],
            regex_indicator,
        )


class MClassifierAuthor(mongo.Document):
    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    author = mongo.StringField(max_length=255)
    score = mongo.IntField()
    is_regex = mongo.BooleanField(default=False)
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training (MClassifierTitle.trained_by).
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_author",
        "indexes": [
            ("user_id", "feed_id"),
            "feed_id",
            ("user_id", "social_user_id"),
            "social_user_id",
            "is_regex",
            "scope",
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        regex_indicator = " [regex]" if self.is_regex else ""
        return "%s - %s/%s: (%s) %s%s" % (
            user,
            self.feed_id,
            self.social_user_id,
            self.score,
            self.author[:30],
            regex_indicator,
        )


class MClassifierTag(mongo.Document):
    user_id = mongo.IntField(unique_with=("feed_id", "social_user_id", "tag"))
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    tag = mongo.StringField(max_length=255)
    score = mongo.IntField()
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training (MClassifierTitle.trained_by).
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_tag",
        "indexes": [
            ("user_id", "feed_id"),
            "feed_id",
            ("user_id", "social_user_id"),
            "social_user_id",
            "scope",
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        return "%s - %s/%s: (%s) %s" % (user, self.feed_id, self.social_user_id, self.score, self.tag[:30])


class MClassifierHiddenText(mongo.Document):
    """A Hide Text pattern: text removed from story bodies, never a story score.

    models.py: Shaped like MClassifierText (text, is_regex, scope, score) so the
    shared helpers save_classifier_score, move_classifier and the folder rename in
    apps/reader/views.py treat it like any other scoped rule. score is always 1
    while the rule exists; apps/analyzer/hidden_text.py does the removing.
    """

    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    text = mongo.StringField(max_length=255)
    score = mongo.IntField()
    is_regex = mongo.BooleanField(default=False)
    scope = mongo.StringField(default="feed", choices=("feed", "folder", "global"))
    folder_name = mongo.StringField(default="")
    creation_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "classifier_hidden_text",
        "indexes": [
            ("user_id", "feed_id"),
            ("user_id", "scope", "folder_name"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        regex_indicator = " [regex]" if self.is_regex else ""
        return "%s - %s: %s%s" % (self.user_id, self.feed_id, self.text[:30], regex_indicator)


class MClassifierFeed(mongo.Document):
    user_id = mongo.IntField(unique_with=("feed_id", "social_user_id"))
    feed_id = mongo.IntField()
    social_user_id = mongo.IntField()
    score = mongo.IntField()
    creation_date = mongo.DateTimeField()
    # models.py: who on a team last set this rule of the team's training (MClassifierTitle.trained_by).
    trained_by = mongo.IntField()

    meta = {
        "collection": "classifier_feed",
        "indexes": [("user_id", "feed_id"), "feed_id", ("user_id", "social_user_id"), "social_user_id"],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        if self.feed_id:
            feed = Feed.get_by_id(self.feed_id)
        else:
            feed = User.objects.get(pk=self.social_user_id)
        return "%s - %s/%s: (%s) %s" % (user, self.feed_id, self.social_user_id, self.score, feed)


@contextmanager
def classifier_write_lock(user_id):
    """Serialize training edits across app servers, including first saves where no Mongo row exists."""
    with transaction.atomic():
        User.objects.select_for_update().only("pk").get(pk=user_id)
        yield


def matching_classifiers(model, identity):
    # Older Mongo documents lack fields now supplied by the trainer in views.py.
    # Include the missing representation only when looking for that field's default.
    defaults = {
        "feed_id": 0,
        "social_user_id": 0,
        "scope": "feed",
        "folder_name": "",
        "is_regex": False,
        "folder_id": "",
        "include_images": False,
    }
    lookup = identity.copy()
    for field, default in defaults.items():
        if field in model._fields and lookup.get(field, default) == default:
            lookup.pop(field, None)
            lookup[field + "__in"] = [default, None]
    return model.objects(**lookup).read_preference(ReadPreference.PRIMARY)


def save_classifier_score(model, identity, score, trained_by=None):
    """Apply an explicit trainer choice to every representation of the same rule. trained_by, given only for a rule
    of a team's training, is who on the team saves it: recorded when the rule is made and whenever its score changes,
    so saving a rule as it is keeps who set it."""
    with classifier_write_lock(identity["user_id"]):
        matches = matching_classifiers(model, identity)
        if score == 0:
            matches.delete()
            return

        # The feed scorer in apps/reader/models.py requires explicit numeric IDs. Prefer the copy
        # with both IDs already set so normalizing the keeper cannot collide with its own duplicate.
        ordered = matches.order_by("-feed_id", "-social_user_id", "id")
        if trained_by is None:
            ids = list(ordered.scalar("id"))
            kept_score = score
        else:
            # models.py: the keeper's score comes with the ids, so a team's save reads nothing more.
            rows = list(ordered.scalar("id", "score"))
            ids = [row[0] for row in rows]
            kept_score = rows[0][1] if rows else None
        if not ids:
            if trained_by is None:
                model.objects.create(**identity, score=score)
            else:
                model.objects.create(**identity, score=score, trained_by=trained_by)
            return

        changes = dict(
            set__feed_id=identity["feed_id"], set__social_user_id=identity["social_user_id"], set__score=score
        )
        if kept_score != score:
            changes["set__trained_by"] = trained_by
        model.objects(id=ids[0]).update_one(**changes)
        if len(ids) > 1:
            model.objects(id__in=ids[1:]).delete()


def move_classifier(classifier, location, destination, trained_by=None):
    """Move a rule under the caller's classifier_write_lock, keeping any existing destination rule. A rule moves
    whole, who set it included (MClassifierTitle.trained_by). trained_by, for a rule that becomes a team's
    (apps/team/move_to_team.py), is recorded as who set it when it records nobody."""
    if getattr(classifier, location) == destination:
        return
    model = type(classifier)
    identity = {
        field: getattr(classifier, field)
        for field in (
            "user_id",
            "feed_id",
            "social_user_id",
            "title",
            "text",
            "url",
            "tag",
            "author",
            "scope",
            "folder_name",
            "is_regex",
            "prompt",
            "folder_id",
            "include_images",
        )
        if field in model._fields
    }
    if "social_user_id" in identity:
        identity["social_user_id"] = classifier.social_user_id or 0
    identity[location] = destination
    if matching_classifiers(model, identity).only("id").first():
        if isinstance(classifier, MClassifierPrompt):
            MClassifierPrompt.invalidate_cache(classifier.user_id, str(classifier.pk))
        classifier.delete()
        return

    setattr(classifier, location, destination)
    if "social_user_id" in identity:
        classifier.social_user_id = identity["social_user_id"]
    if trained_by and not classifier.trained_by:
        classifier.trained_by = trained_by
    try:
        classifier.save()
    except NotUniqueError:
        # A narrower legacy Mongo index can reject two distinct rules (e.g. plain and regex authors).
        # Leave the source rule intact rather than deleting a different preference in models.py.
        logging.info(
            " ---> Could not move %s %s due to a conflicting unique index" % (model.__name__, classifier.pk)
        )


def move_feed_classifiers(user_id, old_feed_id, new_feed_id):
    with classifier_write_lock(user_id):
        for model in (
            MClassifierAuthor,
            MClassifierFeed,
            MClassifierTag,
            MClassifierText,
            MClassifierTitle,
            MClassifierHiddenText,
        ):
            rules = model.objects(user_id=user_id, feed_id=old_feed_id).read_preference(
                ReadPreference.PRIMARY
            )
            for rule in rules:
                move_classifier(rule, "feed_id", new_feed_id)


def classifier_matches_story_feed(classifier, story_feed_id, folder_feed_ids=None):
    """Check if a classifier applies to a story based on its scope.

    Args:
        classifier: A classifier object with feed_id and optional scope/folder_name
        story_feed_id: The feed_id of the story being scored
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        True if the classifier applies to this story's feed
    """
    scope = getattr(classifier, "scope", "feed")
    if scope == "global":
        return True
    if scope == "folder":
        if folder_feed_ids is None:
            return False
        folder = getattr(classifier, "folder_name", "")
        feeds_in_folder = folder_feed_ids.get(folder, set())
        return story_feed_id in feeds_in_folder
    # scope == 'feed' (default)
    return classifier.feed_id == story_feed_id


def load_folder_feed_ids(user_id, folder_paths=None):
    """Map each of the user's folder paths to the set of feed_ids filed directly in it.

    models.py: The same flatten_folders() map the story views build for folder-scoped
    classifiers, so a folder only covers the sites filed directly in it, not the sites in
    its subfolders ("Tech" does not cover a site in "Tech - Swift"). Returns {} when the
    user has no folders yet. Their team's folders are included (apps/reader/folders.py
    resolve_folders), looked up only when one of folder_paths, the paths the caller will
    look up, names none of the user's own folders.
    """
    from apps.reader.folders import resolve_folders

    resolved = resolve_folders(user_id, folder_paths=folder_paths)
    if not resolved.personal and not resolved.team:
        return {}
    return {name: set(fids) for name, fids in resolved.flatten_folders().items()}


class ScopedClassifiers:
    """Pre-bucketed classifier collection for fast per-story scoring.

    models.py: Per-story scoring calls classifier_matches_story_feed once per
    (story, classifier) pair. For users with tens of thousands of classifiers
    (trained over years) this becomes the dominant cost — mongoengine field
    access via __get__ on `scope` and `feed_id` multiplies into hundreds of
    millions of dereferences and breaches the briefing soft_time_limit. See
    Sentry TASK-317.

    Bucketing classifiers by (scope, feed_id) once turns per-story scoring
    into O(k) where k is the number of classifiers that apply to that story's
    feed, instead of O(N_total).

    Folder-scoped classifiers require folder_feed_ids; passing None drops them,
    matching classifier_matches_story_feed's contract.
    """

    def __init__(self, classifiers, folder_feed_ids=None):
        self._globals = []
        self._by_feed = {}
        for c in classifiers:
            scope = getattr(c, "scope", "feed")
            if scope == "global":
                self._globals.append(c)
            elif scope == "folder":
                if folder_feed_ids is None:
                    continue
                folder = getattr(c, "folder_name", "")
                for fid in folder_feed_ids.get(folder, ()):
                    self._by_feed.setdefault(fid, []).append(c)
            else:
                self._by_feed.setdefault(c.feed_id, []).append(c)

    def for_feed(self, story_feed_id):
        per_feed = self._by_feed.get(story_feed_id)
        if not per_feed:
            return self._globals
        if not self._globals:
            return per_feed
        return per_feed + self._globals

    def __iter__(self):
        # Backwards compat for callers that iterate without a feed context.
        # Tracks id() so a classifier referenced under multiple feed buckets
        # (folder scope) is yielded once.
        yielded = set()
        for c in self._globals:
            yielded.add(id(c))
            yield c
        for bucket in self._by_feed.values():
            for c in bucket:
                key = id(c)
                if key not in yielded:
                    yielded.add(key)
                    yield c

    def __len__(self):
        return sum(1 for _ in self)

    def __bool__(self):
        return bool(self._globals) or bool(self._by_feed)


def _applicable_classifiers(classifiers, story_feed_id, folder_feed_ids):
    """Return classifiers applicable to this story's feed.

    models.py: Fast path when caller passed a ScopedClassifiers index. Falls
    back to the flat-list scope check so existing callers keep working.
    """
    if isinstance(classifiers, ScopedClassifiers):
        return classifiers.for_feed(story_feed_id)
    return [c for c in classifiers if classifier_matches_story_feed(c, story_feed_id, folder_feed_ids)]


def compute_story_score(
    story,
    classifier_titles,
    classifier_authors,
    classifier_tags,
    classifier_feeds,
    classifier_texts=None,
    classifier_urls=None,
    prompt_score=None,
    user_is_premium=False,
    user_is_pro=False,
    folder_feed_ids=None,
):
    if classifier_texts is None:
        classifier_texts = []
    if classifier_urls is None:
        classifier_urls = []

    intelligence = {
        "feed": apply_classifier_feeds(classifier_feeds, story["story_feed_id"]),
        "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
        "author_regex": (
            apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
            if user_is_pro
            else 0
        ),
        "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
        "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
        "title_regex": (
            apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
            if user_is_pro
            else 0
        ),
        "text": apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids),
        "text_regex": (
            apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
            if user_is_pro
            else 0
        ),
        "url": apply_classifier_urls(
            classifier_urls, story, user_is_premium=user_is_premium, folder_feed_ids=folder_feed_ids
        ),
        "url_regex": (
            apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
            if user_is_pro
            else 0
        ),
    }

    # Include AI prompt classifier score if provided
    if prompt_score is not None:
        intelligence["prompt"] = prompt_score

    score = 0

    # models.py: Scoring order. The AI prompt is a classifier like any other: a
    # matching focus prompt is a +1 like, a matching hidden prompt is a -1 dislike,
    # and a prompt that didn't match is 0 and changes nothing. A manual Hide (-2)
    # beats everything, then the strongest like, then the strongest dislike, then
    # the feed classifier. Mirrored in apps/reader/models.py
    # UserSubscription.score_story and
    # media/js/newsblur/reader/reader_utils.js compute_story_score.
    classifier_scores = [
        intelligence["title"],
        intelligence["title_regex"],
        intelligence["author"],
        intelligence["author_regex"],
        intelligence["tags"],
        intelligence["text"],
        intelligence["text_regex"],
        intelligence["url"],
        intelligence["url_regex"],
        intelligence.get("prompt") or 0,
    ]
    score_max = max(classifier_scores)
    score_min = min(classifier_scores)
    if score_min <= -2:
        return score_min  # a Hide beats any like; keep -2 so clients can tell it from a -1 dislike

    if score_max > 0:
        score = score_max
    elif score_min < 0:
        score = score_min

    if score == 0:
        score = intelligence["feed"]

    return score


def _is_unicode_word_character(character):
    return character == "_" or character.isalnum() or unicodedata.category(character).startswith("M")


def classifier_title_matches(story_title, classifier_title):
    """Return whether a title classifier matches using classifier word-start semantics."""
    if not story_title or not classifier_title:
        return False

    story_title_lower = story_title.lower()
    classifier_title_lower = classifier_title.lower()
    match_index = story_title_lower.find(classifier_title_lower)
    classifier_starts_with_word = _is_unicode_word_character(classifier_title_lower[0])
    while (
        classifier_starts_with_word
        and match_index > 0
        and _is_unicode_word_character(story_title_lower[match_index - 1])
    ):
        match_index = story_title_lower.find(classifier_title_lower, match_index + 1)

    return match_index >= 0


def apply_classifier_titles(classifiers, story, folder_feed_ids=None):
    """
    Apply title classifiers to a story (non-regex only).

    Args:
        classifiers: List of MClassifierTitle objects
        story: Story dict with 'story_feed_id' and 'story_title'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_title = story.get("story_title", "")
    if not story_title:
        return score

    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        # Skip regex classifiers - they're handled by apply_classifier_regex
        if getattr(classifier, "is_regex", False):
            continue

        if classifier_title_matches(story_title, classifier.title):
            if classifier.score <= -2:
                return classifier.score  # super downvote beats everything
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_texts(classifiers, story, folder_feed_ids=None):
    """
    Apply text classifiers to a story (non-regex only).

    Args:
        classifiers: List of MClassifierText objects
        story: Story dict with 'story_feed_id' and 'story_content'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_content = story.get("story_content", "")
    if not story_content:
        return score

    # apps/analyzer/models.py: Check applicable non-regex classifiers before stripping HTML so
    # feeds with no matching text classifiers skip HTMLParser over long essays entirely.
    applicable = [
        classifier
        for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids)
        if not getattr(classifier, "is_regex", False)
    ]
    if not applicable:
        return score

    # Strip HTML tags so classifiers match visible text, not raw HTML.
    # Users train on rendered text, so tags like <em>/<a> inside a phrase
    # must not break substring matching.
    story_content_lower = strip_tags(story_content).lower()

    for classifier in applicable:
        # Standard substring matching (case-insensitive)
        if classifier.text.lower() in story_content_lower:
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_title_regex(classifiers, story, folder_feed_ids=None):
    """
    Apply title regex classifiers to a story. Matches title only.

    Args:
        classifiers: List of MClassifierTitle objects with is_regex=True
        story: Story dict with 'story_feed_id' and 'story_title'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_title = story.get("story_title", "")
    if not story_title:
        return score

    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        if not getattr(classifier, "is_regex", False):
            continue

        if safe_regex_match(classifier.title, story_title):
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_text_regex(classifiers, story, folder_feed_ids=None):
    """
    Apply text regex classifiers to a story. Matches content only.

    Args:
        classifiers: List of MClassifierText objects with is_regex=True
        story: Story dict with 'story_feed_id' and 'story_content'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_content = story.get("story_content", "")
    if not story_content:
        return score

    # apps/analyzer/models.py: Check applicable regex classifiers before stripping HTML so
    # feeds without text regex classifiers skip HTMLParser over full story bodies.
    applicable = [
        classifier
        for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids)
        if getattr(classifier, "is_regex", False)
    ]
    if not applicable:
        return score

    # Strip HTML tags so regex matches visible text, not raw HTML
    story_content = strip_tags(story_content)

    for classifier in applicable:
        if safe_regex_match(classifier.text, story_content):
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_urls(classifiers, story, user_is_premium=False, folder_feed_ids=None):
    """
    Apply URL classifiers to a story (non-regex only).

    Args:
        classifiers: List of MClassifierUrl objects
        story: Story dict with 'story_feed_id' and 'story_permalink'
        user_is_premium: Whether the user has Premium subscription (required for URL filters)
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    if not user_is_premium:
        return 0

    score = 0
    story_url = story.get("story_permalink", "")
    if not story_url:
        return score

    story_url_lower = story_url.lower()

    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        # Skip regex classifiers - they're handled by apply_classifier_url_regex
        if getattr(classifier, "is_regex", False):
            continue

        # Standard substring matching (case-insensitive)
        if classifier.url.lower() in story_url_lower:
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_url_regex(classifiers, story, folder_feed_ids=None):
    """
    Apply URL regex classifiers to a story. Matches permalink URL only.

    Args:
        classifiers: List of MClassifierUrl objects with is_regex=True
        story: Story dict with 'story_feed_id' and 'story_permalink'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_url = story.get("story_permalink", "")
    if not story_url:
        return score

    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        if not getattr(classifier, "is_regex", False):
            continue

        if safe_regex_match(classifier.url, story_url):
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_authors(classifiers, story, folder_feed_ids=None):
    score = 0
    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        # Skip regex classifiers - they're handled by apply_classifier_author_regex
        if getattr(classifier, "is_regex", False):
            continue
        if story.get("story_authors") and classifier.author == story.get("story_authors"):
            # print 'Authors: %s -- %s' % (classifier.author, story['story_authors'])
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score
    return score


def apply_classifier_author_regex(classifiers, story, folder_feed_ids=None):
    """
    Apply author regex classifiers to a story. Matches story_authors string.

    Args:
        classifiers: List of MClassifierAuthor objects with is_regex=True
        story: Story dict with 'story_feed_id' and 'story_authors'
        folder_feed_ids: Dict mapping folder_name -> set of feed_ids for folder-scoped classifiers

    Returns:
        Score (1 for like, -2 for super downvote, -1 for dislike, 0 for neutral)
    """
    score = 0
    story_authors = story.get("story_authors", "") or ""
    if not story_authors:
        return score

    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        if not getattr(classifier, "is_regex", False):
            continue

        if safe_regex_match(classifier.author, story_authors):
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score

    return score


def apply_classifier_tags(classifiers, story, folder_feed_ids=None):
    score = 0
    for classifier in _applicable_classifiers(classifiers, story["story_feed_id"], folder_feed_ids):
        if story["story_tags"] and classifier.tag in story["story_tags"]:
            # print 'Tags: (%s-%s) %s -- %s' % (classifier.tag in story['story_tags'], classifier.score, classifier.tag, story['story_tags'])
            if classifier.score <= -2:
                return classifier.score
            if classifier.score > 0:
                score = classifier.score
            elif classifier.score < 0 and score <= 0:
                score = classifier.score
    return score


def apply_classifier_feeds(classifiers, feed, social_user_ids=None):
    if not feed and not social_user_ids:
        return 0
    feed_id = None
    if feed:
        feed_id = feed if isinstance(feed, int) else feed.pk

    if social_user_ids and not isinstance(social_user_ids, list):
        social_user_ids = [social_user_ids]

    for classifier in classifiers:
        if classifier.feed_id == feed_id:
            # print 'Feeds: %s -- %s' % (classifier.feed_id, feed.pk)
            return classifier.score
        if social_user_ids and not classifier.feed_id and classifier.social_user_id in social_user_ids:
            return classifier.score
    return 0


class MClassifierPrompt(mongo.Document):
    user_id = mongo.IntField()
    feed_id = mongo.IntField(default=0)  # 0 means applies to folder level
    folder_id = mongo.StringField(default="")  # Empty string means applies to feed level
    prompt = mongo.StringField()
    classifier_type = mongo.StringField(choices=["focus", "hidden"])
    include_images = mongo.BooleanField(default=False)  # When True, the filter judges story images
    creation_date = mongo.DateTimeField(default=datetime.datetime.now)
    # models.py: who on a team last set this prompt of the team's training (MClassifierTitle.trained_by). Nothing
    # writes it yet: this document loads strictly, so a release that doesn't know the field must be gone before one
    # writes it (the repository's Mongo rule, CLAUDE.md). The trainer's listing names it once it is written
    # (apps/team/training.py).
    trained_by = mongo.IntField()

    meta = {
        "collection": "prompt_classifier",
        "indexes": [("user_id", "feed_id"), ("user_id", "folder_id")],
        "allow_inheritance": False,
    }

    CACHE_KEY_PREFIX = "AIC"
    CACHE_TTL_DEFAULT = settings.DAYS_OF_UNREAD * 24 * 60 * 60  # 30 days in seconds
    # models.py: the field beside a story's verdict in a prompt's cached verdicts that marks a matching verdict whose
    # story's kept relevance scores are still to be forgotten (classify_stories), "forget:<story hash>". It is written
    # with the verdict in one command and lives as long as the verdicts, until the forgetting is done.
    UNFORGOTTEN_PREFIX = "forget:"

    @classmethod
    def set_training(cls, user_id, feed_id, prompt, include_images, classifier_type, folder_id=""):
        identity = dict(
            user_id=user_id,
            feed_id=feed_id,
            folder_id=folder_id,
            prompt=prompt,
            include_images=include_images,
        )
        with classifier_write_lock(user_id):
            matches = list(matching_classifiers(cls, identity).order_by("id"))
            if classifier_type is not None:
                if not matches:
                    cls.objects.create(**identity, classifier_type=classifier_type)
                    return
                keeper = matches.pop(0)
                if keeper.classifier_type != classifier_type:
                    keeper.update(set__classifier_type=classifier_type)
                    cls.invalidate_cache(user_id, str(keeper.pk))
            cls._delete_training_rules(matches)

    @classmethod
    def delete_training_by_id(cls, user_id, prompt_id):
        """Delete a prompt and every copy of the same rule. Returns the prompt as it was, so the caller knows what it
        covered."""
        with classifier_write_lock(user_id):
            rule = cls.objects.read_preference(ReadPreference.PRIMARY).get(id=prompt_id, user_id=user_id)
            identity = dict(
                user_id=user_id,
                feed_id=rule.feed_id,
                folder_id=rule.folder_id,
                prompt=rule.prompt,
                include_images=rule.include_images,
            )
            cls._delete_training_rules(matching_classifiers(cls, identity))
        return rule

    @classmethod
    def _delete_training_rules(cls, rules):
        for rule in rules:
            cls.invalidate_cache(rule.user_id, str(rule.pk))
            rule.delete()

    def __str__(self):
        user = User.objects.get(pk=self.user_id)
        target = f"Feed: {self.feed_id}" if self.feed_id else f"Folder: {self.folder_id}"
        return f"{user} - {target}: ({self.classifier_type}) {self.prompt[:50]}..."

    @property
    def is_folder_scoped(self):
        return not self.feed_id and bool(self.folder_id)

    def applies_to_feed(self, feed_id, folder_feed_ids=None):
        """Whether this prompt covers stories from the given feed.

        models.py: A non-zero feed_id scopes the prompt to that one feed. feed_id=0 with a
        folder_id scopes it to the sites filed in that folder, checked against
        folder_feed_ids ({folder path: set(feed_ids)}, see load_folder_feed_ids), the same
        rule classifier_matches_story_feed applies to folder-scoped title, author, tag,
        text and url classifiers. feed_id=0 with no folder_id is global. Without a folder
        map a folder prompt covers nothing, so it can never run or score by accident.
        """
        if self.feed_id:
            return self.feed_id == feed_id
        if self.folder_id:
            if not folder_feed_ids:
                return False
            return feed_id in folder_feed_ids.get(self.folder_id, ())
        return True

    @classmethod
    def _cache_key(cls, user_id, prompt_id, feed_id):
        return f"{cls.CACHE_KEY_PREFIX}:{user_id}:{prompt_id}:{feed_id}"

    @classmethod
    def get_cached_scores(cls, user_id, prompt_id, feed_id, story_hashes, unforgotten=None):
        """Fetch cached classification scores from Redis.

        Returns dict of {story_hash: int_score} for cached stories only.

        models.py: with unforgotten, a dict, the marks of matching verdicts whose stories' kept relevance scores are
        still to be forgotten (UNFORGOTTEN_PREFIX) are read in the same command and added to it, {cache key: set of
        story hashes}.
        """
        if not story_hashes:
            return {}
        try:
            r = redis.Redis(connection_pool=settings.REDIS_POOL)
            key = cls._cache_key(user_id, prompt_id, feed_id)
            fields = list(story_hashes)
            if unforgotten is not None:
                fields += [cls.UNFORGOTTEN_PREFIX + sh for sh in story_hashes]
            values = r.hmget(key, fields)
            cached = {}
            for sh, val in zip(story_hashes, values):
                if val is not None:
                    cached[sh] = int(val)
            if unforgotten is not None:
                marked = {sh for sh, val in zip(story_hashes, values[len(story_hashes) :]) if val is not None}
                if marked:
                    unforgotten.setdefault(key, set()).update(marked)
            return cached
        except redis.ConnectionError:
            logging.debug("~BR~FK~SBRedis unavailable for AI classifier cache read")
            return {}

    @classmethod
    def set_cached_scores(cls, user_id, prompt_id, feed_id, scores, ttl_seconds=None, unforgotten=()):
        """Write classification scores to Redis cache. models.py: unforgotten are the story hashes among them whose
        matching verdict leaves their kept relevance scores to forget, each marked beside its verdict in the same
        command (UNFORGOTTEN_PREFIX)."""
        if not scores:
            return
        if ttl_seconds is None:
            ttl_seconds = cls.CACHE_TTL_DEFAULT
        try:
            r = redis.Redis(connection_pool=settings.REDIS_POOL)
            key = cls._cache_key(user_id, prompt_id, feed_id)
            str_scores = {sh: str(score) for sh, score in scores.items()}
            str_scores.update((cls.UNFORGOTTEN_PREFIX + sh, "1") for sh in unforgotten)
            r.hset(key, mapping=str_scores)
            r.expire(key, ttl_seconds)
        except redis.ConnectionError:
            logging.debug("~BR~FK~SBRedis unavailable for AI classifier cache write")

    @classmethod
    def invalidate_cache(cls, user_id, prompt_id, feed_ids=None):
        """Delete cached scores for a prompt across the user's feeds.

        Builds the exact keys rather than scanning for them. SCAN with MATCH
        walks the entire keyspace no matter how few keys can match, and this
        Redis holds millions of keys, so the old scan never reached the handful
        of keys it was looking for: stale verdicts survived, and every prompt
        delete spent a web request grinding through the keyspace.
        """
        if feed_ids is None:
            from apps.reader.models import UserSubscription

            feed_ids = set(UserSubscription.objects.filter(user_id=user_id).values_list("feed_id", flat=True))
            # A global prompt caches under each feed it ran against, which the
            # subscriptions above cover. A feed-scoped prompt may point at a feed
            # the user has since unsubscribed from, so add its own feed as well.
            try:
                prompt = cls.objects.filter(id=prompt_id).first()
            except (mongo.errors.ValidationError, ValueError):
                prompt = None
            if prompt and prompt.feed_id:
                feed_ids.add(prompt.feed_id)

        keys = [cls._cache_key(user_id, prompt_id, feed_id) for feed_id in set(feed_ids)]
        if not keys:
            return

        try:
            r = redis.Redis(connection_pool=settings.REDIS_POOL)
            r.delete(*keys)
        except redis.ConnectionError:
            pass

    @classmethod
    def feed_has_prompt_subscribers(cls, feed_id):
        """Quick check: which of this feed's subscribers have prompt classifiers that could apply?

        models.py: A prompt on this feed, or any global or folder prompt (feed_id=0), makes
        a user a candidate, and only the feed's active subscribers count, the same active
        filter count_unreads_for_subscribers in utils/feed_fetcher.py scores with, so a
        muted feed isn't classified either. Every user with a feed_id=0 prompt used to come
        back for every feed, so each fetch anywhere on NewsBlur ran their prompts against
        feeds they don't subscribe to. Anyone can save AI filters, but they only run on plans
        with monthly AI credits (every Premium tier sets is_premium) or with usage billing
        (apps/analyzer/ai_credits.py), so other accounts aren't candidates.

        Returns set of user_ids with applicable prompts, or empty set.
        """
        from django.db.models import Q

        from apps.analyzer import ai_credits
        from apps.reader.models import UserSubscription

        feed_users = set(cls.objects.filter(feed_id=feed_id).distinct("user_id"))
        global_users = set(cls.objects.filter(feed_id=0).distinct("user_id"))
        candidate_user_ids = feed_users | global_users
        if not candidate_user_ids:
            return set()
        subscribers = UserSubscription.objects.filter(
            feed_id=feed_id, active=True, user_id__in=candidate_user_ids
        )
        if not ai_credits.is_unlimited():
            subscribers = subscribers.filter(
                Q(user__profile__is_premium=True) | Q(user__profile__is_usage_billing=True)
            )
        return set(subscribers.values_list("user_id", flat=True))

    @classmethod
    def get_prompts_by_feed(cls, user_id, feed_ids, folder_feed_ids=None, include_global=True):
        """Map each feed to the user's prompt classifiers that apply to it. Without include_global, the user's global
        prompts apply to none, as for a team's sites, which no global training scores (ClassifierContext).

        models.py: One query fetches the prompts scoped to these feeds plus every feed_id=0
        prompt, then applies_to_feed() decides which ones cover each feed. Folder prompts
        are saved with feed_id=0 too, so without that check a prompt scoped to one folder
        ran, billed and scored on every feed the user reads.

        Args:
            user_id: The ID of the user
            feed_ids: Feed IDs to resolve prompts for
            folder_feed_ids: The user's {folder path: set(feed_ids)} map if the caller
                already has it. When None and a folder prompt turns up, the map is loaded
                once here. Users without folder prompts never pay for that lookup.

        Returns:
            {feed_id: [prompts]} for feeds with at least one applicable prompt. Global and
            folder prompts come before the feed's own prompts, so a feed prompt's verdict
            is applied last.
        """
        feed_ids = [int(feed_id) for feed_id in feed_ids]
        if not feed_ids:
            return {}
        prompts = list(cls.objects.filter(user_id=user_id, feed_id__in=feed_ids + [0]))
        if not include_global:
            prompts = [prompt for prompt in prompts if prompt.feed_id or prompt.folder_id]
        if not prompts:
            return {}

        if folder_feed_ids is None and any(prompt.is_folder_scoped for prompt in prompts):
            folder_feed_ids = load_folder_feed_ids(
                user_id, folder_paths={prompt.folder_id for prompt in prompts if prompt.is_folder_scoped}
            )

        prompts_by_feed = {}
        for feed_id in feed_ids:
            applicable = [prompt for prompt in prompts if prompt.applies_to_feed(feed_id, folder_feed_ids)]
            if applicable:
                prompts_by_feed[feed_id] = sorted(applicable, key=lambda prompt: bool(prompt.feed_id))
        return prompts_by_feed

    @classmethod
    def _compute_feed_ttl(cls, user_id, feed_id):
        """Compute cache TTL in seconds based on the feed's effective auto_mark_read_days."""
        from apps.reader.models import UserSubscription

        try:
            usersub = UserSubscription.objects.get(user_id=user_id, feed_id=feed_id)
            days, _source = usersub.get_effective_auto_mark_read_days()
            if days is not None:
                return days * 24 * 60 * 60
        except UserSubscription.DoesNotExist:
            pass
        return cls.CACHE_TTL_DEFAULT

    @classmethod
    def classify_stories(cls, user_id, stories, feed_ids=None, folder_feed_ids=None):
        """
        Apply AI-based classification to a list of stories based on user's prompts.
        Uses Redis caching so each story is only classified once per prompt.

        Called at FeedFetch time for each subscriber with prompt classifiers,
        so stories are always from a single feed.

        Args:
            user_id: The ID of the user
            stories: List of story dictionaries
            feed_ids: Optional list of feed IDs to classify stories for. Defaults to
                every feed the stories come from.
            folder_feed_ids: Optional {folder path: set(feed_ids)} map for the user, see
                get_prompts_by_feed. Loaded on demand when a folder prompt needs it.

        Returns:
            Dictionary mapping story_hashes to scores (1 for focus, 0 for neutral, -1 for hidden)
        """
        if not stories:
            return {}

        # AI filters run while the month's AI credits last, or past them with usage billing.
        # models.py: the credits are the team owner's for a teammate on an active team, so the whole team pauses when
        # the owner's do (Profile.credits_profile). A team site's prompts are held on the owner's account, which
        # subscribes to the site, so they run as the owner (utils/feed_fetcher.py classify_stories_for_subscribers).
        from apps.analyzer import ai_credits
        from apps.profile.models import Profile

        try:
            profile = Profile.objects.get(user_id=user_id)
        except Profile.DoesNotExist:
            return {}
        if not ai_credits.can_run(profile.credits_profile):
            return {}

        # Group stories by feed_id for efficient classification
        stories_by_feed = defaultdict(list)
        for story in stories:
            stories_by_feed[story["story_feed_id"]].append(story)

        # Only the prompts that cover each feed run: the feed's own prompts, global
        # prompts, and folder prompts whose folder holds the feed.
        if feed_ids is None:
            feed_ids = list(stories_by_feed.keys())
        prompts_by_feed = cls.get_prompts_by_feed(user_id, feed_ids, folder_feed_ids=folder_feed_ids)

        # Final classifications keyed by story_hash
        classifications = {story["story_hash"]: 0 for story in stories}
        # models.py: the stories matched by a verdict the model gave in this call, not one read from the cache.
        matched_now = {}
        # models.py: for an account with relevance, {cache key: story hashes} whose kept relevance scores are still to
        # be forgotten, marked in the verdicts' cache by this call or by an earlier one that stopped before forgetting
        # them (_run_classifiers). An account without relevance reads and writes no mark.
        from apps.relevance.access import profile_has_relevance

        unforgotten = {} if profile_has_relevance(profile) else None

        for feed_id, feed_stories in stories_by_feed.items():
            feed_prompts = prompts_by_feed.get(feed_id)
            if not feed_prompts:
                continue
            ttl_seconds = cls._compute_feed_ttl(user_id, feed_id)
            asked = {}
            results = cls._run_classifiers(
                feed_prompts,
                feed_stories,
                user_id=user_id,
                feed_id=feed_id,
                ttl_seconds=ttl_seconds,
                asked=asked,
                unforgotten=unforgotten,
            )
            for prompt in feed_prompts:
                prompt_results = results[str(prompt.id)]
                cls._update_classifications(classifications, prompt_results, prompt.classifier_type)
                cls._update_classifications(
                    matched_now,
                    {story_hash: prompt_results[story_hash] for story_hash in asked.get(str(prompt.id), ())},
                    prompt.classifier_type,
                )

        # models.py: a verdict that matched can land after relevance kept a score of its story, scored when its
        # embedding was ready (apps/relevance/fetched.py), which this fetch's classifying may outlast. That kept score
        # is forgotten, so the next ask scores the story with its verdict (apps/relevance/forgetting.py). Only a
        # verdict the model gave in this call can be newer than a kept score: one read from the cache, as the
        # notifications' call after the fetch's reads them, was there for the scoring to read, so a call whose
        # verdicts all came from the cache forgets nothing and asks nothing more. Nor does an account without
        # relevance. A verdict kept by a call that stopped before forgetting is marked so in the cache, and the next
        # call over its story forgets it; the marks go only once the forgetting is done.
        from apps.relevance.forgetting import forget_trained_scores

        marked = {story_hash for story_hashes in (unforgotten or {}).values() for story_hash in story_hashes}
        forget_trained_scores(profile, stories=sorted(set(matched_now) | marked))
        cls.clear_unforgotten(unforgotten)

        return classifications

    @classmethod
    def clear_unforgotten(cls, unforgotten):
        """Take the marks of verdicts whose stories' kept relevance scores have now been forgotten out of the
        verdicts' cache, {cache key: story hashes}, in one round trip, and none without marks. A mark left by a failure
        here is forgotten for again by the next call over its story, which forgets nothing more than it did.
        """
        if not unforgotten:
            return
        try:
            pipeline = redis.Redis(connection_pool=settings.REDIS_POOL).pipeline(transaction=False)
            for key, story_hashes in sorted(unforgotten.items()):
                pipeline.hdel(key, *[cls.UNFORGOTTEN_PREFIX + sh for sh in sorted(story_hashes)])
            pipeline.execute()
        except redis.ConnectionError:
            logging.debug("~BR~FK~SBRedis unavailable for clearing AI classifier forgetting marks")

    @classmethod
    def _run_classifiers(
        cls, prompts, stories, user_id=None, feed_id=None, ttl_seconds=None, asked=None, unforgotten=None
    ):
        """Score one feed's stories against every prompt that covers it, with Redis caching.

        models.py: Cached verdicts are read first. Every prompt with an uncached story then
        goes to Jev together (apps/analyzer/jev.py), since one request answers every prompt
        about every story for about the cost of reading the stories once. Only the verdicts
        that were missing are written back.

        asked, a dict, gets {prompt_id: story hashes} of the stories whose verdict Jev gave in
        this call, as against those read from the cache. unforgotten, a dict, gets {cache key:
        story hashes} of the stories whose kept relevance scores are still to be forgotten: those
        marked so in the cache, and those whose verdict Jev gave now and matches the prompt,
        marked as their verdicts are written.

        Returns {prompt_id: {story_hash: score}} with a score for every story: 1 for a
        focus match, -1 for a hidden match, 0 otherwise.
        """
        from apps.analyzer import jev

        story_hashes = [s["story_hash"] for s in stories]
        cached = {}
        uncached = {}
        for prompt in prompts:
            prompt_id = str(prompt.id)
            cached[prompt_id] = {}
            if user_id and feed_id:
                cached[prompt_id] = cls.get_cached_scores(
                    user_id, prompt_id, feed_id, story_hashes, unforgotten=unforgotten
                )
            missing = [sh for sh in story_hashes if sh not in cached[prompt_id]]
            if missing:
                uncached[prompt_id] = set(missing)

        new_results = {}
        if uncached:
            uncached_prompts = [prompt for prompt in prompts if str(prompt.id) in uncached]
            uncached_hashes = set().union(*uncached.values())
            uncached_stories = [s for s in stories if s["story_hash"] in uncached_hashes]
            new_results = jev.classify_stories(uncached_prompts, uncached_stories, user_id=user_id)

            classifier_types = {str(prompt.id): prompt.classifier_type for prompt in uncached_prompts}
            for prompt_id, missing in uncached.items():
                # A story Jev didn't answer, because its request failed, stays uncached
                # rather than cached as a "not a match" it never got. Only stories new to
                # a fetch are classified, so the notification pass for that same update
                # (apps/notifications/models.py) is the one other ask.
                scores = {sh: score for sh, score in new_results.get(prompt_id, {}).items() if sh in missing}
                if len(scores) < len(missing):
                    logging.debug(
                        "~BR~FKAI classifier left ~SB%s~SN stories unscored for prompt %s"
                        % (len(missing) - len(scores), prompt_id)
                    )
                if asked is not None:
                    asked[prompt_id] = set(scores)
                if user_id and feed_id and scores:
                    # models.py: a matching verdict marks its story's kept relevance scores as still to forget, in
                    # the write that keeps the verdict, so a worker that stops before the forgetting leaves the mark
                    # for the next call over these stories (classify_stories).
                    marks = []
                    if unforgotten is not None:
                        marks = sorted(cls._update_classifications({}, scores, classifier_types[prompt_id]))
                        if marks:
                            unforgotten.setdefault(cls._cache_key(user_id, prompt_id, feed_id), set()).update(
                                marks
                            )
                    cls.set_cached_scores(user_id, prompt_id, feed_id, scores, ttl_seconds, unforgotten=marks)

        all_results = {}
        for prompt in prompts:
            prompt_id = str(prompt.id)
            fresh = new_results.get(prompt_id, {})
            all_results[prompt_id] = {sh: cached[prompt_id].get(sh, fresh.get(sh, 0)) for sh in story_hashes}
        return all_results

    @classmethod
    def _update_classifications(cls, classifications, results, classifier_type):
        """
        Update the classification dictionary based on new results and classifier type.

        Args:
            classifications: Dictionary to update
            results: New classification results
            classifier_type: Type of classifier ("focus" or "hidden")

        Returns:
            Updated classifications dictionary
        """
        for story_id, result in results.items():
            # The AI returns 1 (Focus/match), 0 (Neutral), or -1 (Hidden/anti-match).
            # Use the AI's polarity directly: Focus classifiers use 1 for matches,
            # Hidden classifiers use -1 for matches. Ignore results that don't
            # align with the classifier's intent (e.g., AI returns -1 for a focus classifier).
            if classifier_type == "focus" and result == 1:
                classifications[story_id] = 1
            elif classifier_type == "hidden" and result == -1:
                classifications[story_id] = -1

        return classifications


SCOPED_CLASSIFIER_CLASSES = [
    MClassifierTitle,
    MClassifierText,
    MClassifierUrl,
    MClassifierAuthor,
    MClassifierTag,
]


def load_scoped_classifiers(user_id):
    """Load all global and folder-scoped classifiers for a user.

    Returns a dict with keys: 'titles', 'texts', 'urls', 'authors', 'tags'
    each containing a list of classifier objects with scope != 'feed'.
    """
    result = {
        "titles": [],
        "texts": [],
        "urls": [],
        "authors": [],
        "tags": [],
    }
    key_map = {
        MClassifierTitle: "titles",
        MClassifierText: "texts",
        MClassifierUrl: "urls",
        MClassifierAuthor: "authors",
        MClassifierTag: "tags",
    }
    for Cls in SCOPED_CLASSIFIER_CLASSES:
        classifiers = list(Cls.objects(user_id=user_id, scope__in=["folder", "global"]))
        result[key_map[Cls]] = classifiers
    return result


def get_classifiers_for_user(
    user,
    feed_id=None,
    social_user_id=None,
    classifier_feeds=None,
    classifier_authors=None,
    classifier_titles=None,
    classifier_tags=None,
    classifier_texts=None,
    classifier_urls=None,
    folder_feed_ids=None,
    sent_folder_paths=None,
    sent_folder_name=None,
    classifier_hidden_texts=None,
    classifier_prompts=None,
):
    """The classifiers payload a story view sends for a site. sent_folder_paths, for a team site read through the team
    owner's account (ClassifierContext), are the only folders the payload may name: folder training and folder
    prompts on any other folder and every global one are left out. sent_folder_name then names each of those folders
    as the reader's feed list does, when it titles the team's top level folder otherwise than the owner's."""
    folder_named = sent_folder_name or (lambda folder_name: folder_name)
    params = dict(user_id=user.pk)
    if isinstance(feed_id, list):
        params["feed_id__in"] = feed_id
    elif feed_id:
        params["feed_id"] = feed_id
    if social_user_id:
        if isinstance(social_user_id, str):
            social_user_id = int(social_user_id.replace("social:", ""))
        params["social_user_id"] = social_user_id

    if classifier_authors is None:
        classifier_authors = list(MClassifierAuthor.objects(**params))
    if classifier_titles is None:
        classifier_titles = list(MClassifierTitle.objects(**params))
    if classifier_tags is None:
        classifier_tags = list(MClassifierTag.objects(**params))
    if classifier_texts is None:
        classifier_texts = list(MClassifierText.objects(**params))
    if classifier_urls is None:
        classifier_urls = list(MClassifierUrl.objects(**params))
    if classifier_feeds is None:
        if not social_user_id and feed_id:
            params["social_user_id"] = 0
        classifier_feeds = list(MClassifierFeed.objects(**params))
    if classifier_hidden_texts is None:
        # apps/social/views.py asks for a blurblog without a feed. Hide Text has no
        # blurblog scope, so don't send the account's entire pattern list to that trainer.
        classifier_hidden_texts = (
            hidden_text_classifiers_for_feed(user.pk, feed_id, folder_feed_ids)
            if user.profile.is_archive and (feed_id or not social_user_id)
            else []
        )
        if sent_folder_paths is not None:
            classifier_hidden_texts = [
                c
                for c in classifier_hidden_texts
                if getattr(c, "scope", "feed") == "feed"
                or (getattr(c, "scope", "feed") == "folder" and c.folder_name in sent_folder_paths)
            ]

    # Filter scoped classifiers to only those applicable to the current feed.
    # Without this, folder-scoped classifiers bleed into other folders for
    # frontend text highlighting (intelligence scoring is unaffected since
    # it does its own scope check via classifier_matches_story_feed).
    if folder_feed_ids is not None and feed_id and not isinstance(feed_id, list):
        active_feed_id = int(feed_id)
        classifier_authors = [
            c for c in classifier_authors if classifier_matches_story_feed(c, active_feed_id, folder_feed_ids)
        ]
        classifier_titles = [
            c for c in classifier_titles if classifier_matches_story_feed(c, active_feed_id, folder_feed_ids)
        ]
        classifier_tags = [
            c for c in classifier_tags if classifier_matches_story_feed(c, active_feed_id, folder_feed_ids)
        ]
        classifier_texts = [
            c for c in classifier_texts if classifier_matches_story_feed(c, active_feed_id, folder_feed_ids)
        ]
        classifier_urls = [
            c for c in classifier_urls if classifier_matches_story_feed(c, active_feed_id, folder_feed_ids)
        ]

    if sent_folder_paths is not None:

        def sent(classifier):
            scope = getattr(classifier, "scope", "feed")
            return scope == "feed" or (scope == "folder" and classifier.folder_name in sent_folder_paths)

        classifier_authors = [c for c in classifier_authors if sent(c)]
        classifier_titles = [c for c in classifier_titles if sent(c)]
        classifier_tags = [c for c in classifier_tags if sent(c)]
        classifier_texts = [c for c in classifier_texts if sent(c)]
        classifier_urls = [c for c in classifier_urls if sent(c)]

    feeds = []
    for f in classifier_feeds:
        if f.social_user_id and not f.feed_id:
            feeds.append(("social:%s" % f.social_user_id, f.score))
        else:
            feeds.append((f.feed_id, f.score))

    # Build titles dict - only non-regex patterns
    titles_dict = {}
    title_regex_dict = {}
    for t in classifier_titles:
        if getattr(t, "is_regex", False):
            title_regex_dict[t.title] = t.score
        else:
            titles_dict[t.title] = t.score

    # Build texts dict - only non-regex patterns
    texts_dict = {}
    text_regex_dict = {}
    for t in classifier_texts:
        if getattr(t, "is_regex", False):
            text_regex_dict[t.text] = t.score
        else:
            texts_dict[t.text] = t.score

    # Build urls dict - only non-regex patterns
    urls_dict = {}
    url_regex_dict = {}
    for u in classifier_urls:
        if getattr(u, "is_regex", False):
            url_regex_dict[u.url] = u.score
        else:
            urls_dict[u.url] = u.score

    # Build authors dict - only non-regex patterns
    authors_dict = {}
    author_regex_dict = {}
    for a in classifier_authors:
        if getattr(a, "is_regex", False):
            author_regex_dict[a.author] = a.score
        else:
            authors_dict[a.author] = a.score

    # Build scope metadata for UI display
    def _scope_info(classifier):
        scope = getattr(classifier, "scope", "feed")
        if scope == "feed":
            return None
        return {"scope": scope, "folder_name": folder_named(getattr(classifier, "folder_name", ""))}

    titles_scope = {}
    for t in classifier_titles:
        info = _scope_info(t)
        if info:
            titles_scope[t.title] = info
    texts_scope = {}
    for t in classifier_texts:
        info = _scope_info(t)
        if info:
            texts_scope[t.text] = info
    urls_scope = {}
    for u in classifier_urls:
        info = _scope_info(u)
        if info:
            urls_scope[u.url] = info
    authors_scope = {}
    for a in classifier_authors:
        info = _scope_info(a)
        if info:
            authors_scope[a.author] = info
    tags_scope = {}
    for t in classifier_tags:
        info = _scope_info(t)
        if info:
            tags_scope[t.tag] = info

    # Fetch prompt classifiers for this user/feed, split into content vs image dicts
    # Include both feed-specific and folder-level (feed_id=0) prompts
    prompts_dict = {}
    image_prompts_dict = {}
    prompts_scope = {}
    image_prompts_scope = {}
    if classifier_prompts is not None:
        prompts = classifier_prompts
    elif feed_id and not isinstance(feed_id, list):
        prompts = MClassifierPrompt.objects.filter(user_id=user.pk, feed_id__in=[feed_id, 0])
    else:
        prompts = MClassifierPrompt.objects.filter(user_id=user.pk)
    for p in prompts:
        if sent_folder_paths is not None and not p.feed_id and p.folder_id not in sent_folder_paths:
            continue
        score = 1 if p.classifier_type == "focus" else -1
        # Derive scope from the prompt's feed_id/folder_id: a non-zero feed_id is
        # feed-scoped (the default, no entry needed), feed_id=0 with a folder_id
        # is folder-scoped, and feed_id=0 with no folder_id is global.
        if p.feed_id:
            scope_info = None
        elif p.folder_id:
            scope_info = {"scope": "folder", "folder_name": folder_named(p.folder_id)}
        else:
            scope_info = {"scope": "global", "folder_name": ""}
        if p.include_images:
            image_prompts_dict[p.prompt] = score
            if scope_info:
                image_prompts_scope[p.prompt] = scope_info
        else:
            prompts_dict[p.prompt] = score
            if scope_info:
                prompts_scope[p.prompt] = scope_info

    hidden_texts_dict = {}
    hidden_text_regex_dict = {}
    hidden_texts_scope = {}
    for h in classifier_hidden_texts:
        if h.is_regex:
            hidden_text_regex_dict[h.text] = 1
        else:
            hidden_texts_dict[h.text] = 1
        info = _scope_info(h)
        if info:
            hidden_texts_scope[h.text] = info

    payload = {
        "feeds": dict(feeds),
        "authors": authors_dict,
        "author_regex": author_regex_dict,
        "titles": titles_dict,
        "title_regex": title_regex_dict,
        "tags": dict([(t.tag, t.score) for t in classifier_tags]),
        "texts": texts_dict,
        "text_regex": text_regex_dict,
        "urls": urls_dict,
        "url_regex": url_regex_dict,
        "titles_scope": titles_scope,
        "texts_scope": texts_scope,
        "urls_scope": urls_scope,
        "authors_scope": authors_scope,
        "tags_scope": tags_scope,
        "prompts": prompts_dict,
        "image_prompts": image_prompts_dict,
        "prompts_scope": prompts_scope,
        "image_prompts_scope": image_prompts_scope,
        "hidden_texts": hidden_texts_dict,
        "hidden_text_regex": hidden_text_regex_dict,
        "hidden_texts_scope": hidden_texts_scope,
    }

    return payload


def hidden_text_classifiers_for_feed(user_id, feed_id, folder_feed_ids=None):
    """The Hide Text patterns that apply to feed_id: its own plus folder and global ones.

    models.py: feed_id may be a list (every pattern for any of them) or None (all of the
    user's patterns), matching how get_classifiers_for_user reads its other classifiers.
    """
    classifiers = list(MClassifierHiddenText.objects(user_id=user_id))
    if not feed_id:
        return classifiers
    if folder_feed_ids is None and any(c.scope == "folder" for c in classifiers):
        folder_feed_ids = load_folder_feed_ids(user_id)
    feed_ids = [int(f) for f in feed_id] if isinstance(feed_id, list) else [int(feed_id)]
    return [
        c for c in classifiers if any(classifier_matches_story_feed(c, f, folder_feed_ids) for f in feed_ids)
    ]


def sort_classifiers_by_feed(
    user,
    feed_ids=None,
    classifier_feeds=None,
    classifier_authors=None,
    classifier_titles=None,
    classifier_tags=None,
    classifier_texts=None,
    classifier_urls=None,
    folder_feed_ids=None,
    sent_folder_paths=None,
    sent_folder_name=None,
    hidden_text_filters=None,
):
    def sort_by_feed(classifiers):
        """Sort classifiers by feed_id, distributing global/folder classifiers to all relevant feeds."""
        feed_classifiers = defaultdict(list)
        if classifiers:
            for classifier in classifiers:
                scope = getattr(classifier, "scope", "feed")
                if scope == "global":
                    # Global classifiers apply to all feed_ids
                    for fid in feed_ids or []:
                        feed_classifiers[fid].append(classifier)
                elif scope == "folder" and folder_feed_ids:
                    # Folder classifiers apply to feeds in their folder
                    folder = getattr(classifier, "folder_name", "")
                    for fid in folder_feed_ids.get(folder, set()):
                        if feed_ids is None or fid in feed_ids:
                            feed_classifiers[fid].append(classifier)
                else:
                    feed_classifiers[classifier.feed_id].append(classifier)
        return feed_classifiers

    classifiers = {}

    if feed_ids:
        classifier_feeds = sort_by_feed(classifier_feeds)
        classifier_authors = sort_by_feed(classifier_authors)
        classifier_titles = sort_by_feed(classifier_titles)
        classifier_tags = sort_by_feed(classifier_tags)
        classifier_texts = sort_by_feed(classifier_texts)
        classifier_urls = sort_by_feed(classifier_urls)

        # apps/analyzer/models.py: Load prompt classifiers once for all feed_ids + global/folder (0)
        # instead of firing an MClassifierPrompt Mongo query per feed inside get_classifiers_for_user.
        all_prompts = list(
            MClassifierPrompt.objects.filter(user_id=user.pk, feed_id__in=list(feed_ids) + [0])
        )
        shared_prompts = [p for p in all_prompts if p.feed_id == 0]
        prompts_by_feed = defaultdict(list)
        for p in all_prompts:
            if p.feed_id:
                prompts_by_feed[p.feed_id].append(p)

        for feed_id in feed_ids:
            classifiers[feed_id] = get_classifiers_for_user(
                user,
                feed_id=feed_id,
                classifier_feeds=classifier_feeds[feed_id],
                classifier_authors=classifier_authors[feed_id],
                classifier_titles=classifier_titles[feed_id],
                classifier_tags=classifier_tags[feed_id],
                classifier_texts=classifier_texts[feed_id],
                classifier_urls=classifier_urls[feed_id],
                sent_folder_paths=sent_folder_paths,
                sent_folder_name=sent_folder_name,
                # HiddenTextFilters (apps/analyzer/hidden_text.py) already placed folder and global
                # patterns on each feed, which sort_by_feed can't without the folder map.
                classifier_hidden_texts=(
                    hidden_text_filters.classifiers_for_feed(feed_id)
                    if hidden_text_filters is not None
                    else []
                ),
                classifier_prompts=shared_prompts + prompts_by_feed[feed_id],
            )

    return classifiers


class ClassifierContext:
    """The training one account scores a view's stories with, read the way the story views (apps/reader/views.py)
    read it: the classifiers of the trained sites among them, by feed_id__in, or by feed_id for a single site's
    view, then, with folder or global training (Premium Archive), every scoped classifier of the account and its
    {folder path: set(feed ids)} map, its team's folders included (apps/reader/folders.py resolve_folders).

    With team_folder_paths it is the training of a team's sites (apps/team/accounts.py classifier_contexts): user is
    the team's owner, whose account holds those sites, and only the training the team shares scores, the owner's
    training on each site and on the team folders that hold it, under the owner's path for each folder, never global
    training and never the owner's own folders. The owner's counts of those sites are scored the same way
    (apps/reader/models.py UserSubscription.calculate_feed_scores). team_folder_paths are the team folders the reader
    sees, by their titles below the team's top level folder, and the training sent to them names no other folder.
    reader_root_title is the title of the team's top level folder in the reader's feed list, which can be another than
    the owner's (apps/team/folders.py settled_root_title): the training sent to them names each folder under it, the
    title the trainer sends back (apps/team/accounts.py TeamAccounts.team_folder).
    """

    def __init__(
        self,
        user,
        trained_feed_ids=None,
        feed_id=None,
        resolved_folders=None,
        team_folder_paths=None,
        reader_root_title=None,
    ):
        # models.py: apps.reader.folders imports apps.reader.models, which imports this module.
        from apps.reader.folders import resolve_folders, retitled_path

        self.user = user
        self.team = team_folder_paths is not None
        if feed_id:
            lookup = {"feed_id": feed_id}
        elif trained_feed_ids:
            lookup = {"feed_id__in": trained_feed_ids}
        else:
            lookup = None
        if lookup:
            self.feeds = list(MClassifierFeed.objects(user_id=user.pk, social_user_id=0, **lookup))
            self.authors = list(MClassifierAuthor.objects(user_id=user.pk, **lookup))
            self.titles = list(MClassifierTitle.objects(user_id=user.pk, **lookup))
            self.tags = list(MClassifierTag.objects(user_id=user.pk, **lookup))
            self.texts = list(MClassifierText.objects(user_id=user.pk, **lookup))
            self.urls = list(MClassifierUrl.objects(user_id=user.pk, **lookup))
        else:
            self.feeds, self.authors, self.titles, self.tags, self.texts, self.urls = [], [], [], [], [], []

        self.resolved_folders = resolved_folders
        self.folder_feed_ids = None
        self.sent_folder_paths = None
        self.sent_folder_name = None
        profile = user.profile
        has_scoped = profile.is_archive and profile.has_scoped_classifiers
        if has_scoped:
            scoped = load_scoped_classifiers(user.pk)
        if self.team:
            # models.py: the team's folders are read whatever the owner trains, since its folder prompts score by
            # the same map (MClassifierPrompt.get_prompts_by_feed).
            if self.resolved_folders is None:
                self.resolved_folders = resolve_folders(user)
            flat_folders = self.resolved_folders.team_flatten_folders()
            root = self.resolved_folders.team.root_title if self.resolved_folders.team else None
            self.sent_folder_paths = (
                {" - ".join([root] + list(path)) for path in team_folder_paths} if root else set()
            )
            if root and reader_root_title and reader_root_title != root:
                self.sent_folder_name = lambda folder_name: retitled_path(
                    folder_name, root, reader_root_title
                )
            if has_scoped:
                scoped = {
                    kind: [
                        classifier
                        for classifier in classifiers
                        if getattr(classifier, "scope", "feed") == "folder"
                        and classifier.folder_name in flat_folders
                    ]
                    for kind, classifiers in scoped.items()
                }
        elif has_scoped:
            if self.resolved_folders is None:
                self.resolved_folders = resolve_folders(user)
            flat_folders = self.resolved_folders.flatten_folders()
        if has_scoped:
            self.titles.extend(scoped["titles"])
            self.texts.extend(scoped["texts"])
            self.urls.extend(scoped["urls"])
            self.authors.extend(scoped["authors"])
            self.tags.extend(scoped["tags"])
        if has_scoped or self.team:
            self.folder_feed_ids = {name: set(feed_ids) for name, feed_ids in flat_folders.items()}

    def intelligence(self, story, prompt_score=None, feed=None):
        """A story's classifier scores, with the account's plan deciding which kinds apply, as the story views score
        them. feed is the site the view is of, when it is one site's, and the story's own otherwise. The AI prompt's
        score is added when given."""
        profile = self.user.profile
        user_is_pro = profile.is_pro
        folder_feed_ids = self.folder_feed_ids
        intelligence = {
            "feed": apply_classifier_feeds(self.feeds, feed or story["story_feed_id"]),
            "author": apply_classifier_authors(self.authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(self.authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(self.tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(self.titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(self.titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(self.texts, story, folder_feed_ids=folder_feed_ids)
                if profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(self.texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                self.urls,
                story,
                user_is_premium=profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(self.urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
        }
        if prompt_score is not None:
            intelligence["prompt"] = prompt_score
        return intelligence

    def classifiers_for_feed(self, feed_id, classifier_hidden_texts=None):
        """The classifiers payload of a single site's view."""
        return get_classifiers_for_user(
            self.user,
            feed_id=feed_id,
            classifier_feeds=self.feeds,
            classifier_authors=self.authors,
            classifier_titles=self.titles,
            classifier_tags=self.tags,
            classifier_texts=self.texts,
            classifier_urls=self.urls,
            folder_feed_ids=self.folder_feed_ids,
            sent_folder_paths=self.sent_folder_paths,
            sent_folder_name=self.sent_folder_name,
            classifier_hidden_texts=classifier_hidden_texts,
        )

    def classifiers_by_feed(self, feed_ids, hidden_text_filters=None):
        """{feed_id: classifiers payload} for a river's sites."""
        return sort_classifiers_by_feed(
            user=self.user,
            feed_ids=feed_ids,
            classifier_feeds=self.feeds,
            classifier_authors=self.authors,
            classifier_titles=self.titles,
            classifier_tags=self.tags,
            classifier_texts=self.texts,
            classifier_urls=self.urls,
            folder_feed_ids=self.folder_feed_ids,
            sent_folder_paths=self.sent_folder_paths,
            sent_folder_name=self.sent_folder_name,
            hidden_text_filters=hidden_text_filters,
        )

    def clustering_context(self):
        """The classifier lists apps/clustering/models.py apply_clustering_to_stories scores cluster members with."""
        return {
            "classifier_feeds": self.feeds,
            "classifier_authors": self.authors,
            "classifier_titles": self.titles,
            "classifier_tags": self.tags,
            "classifier_texts": self.texts,
            "classifier_urls": self.urls,
            "folder_feed_ids": self.folder_feed_ids,
            "user_is_pro": self.user.profile.is_pro,
        }
