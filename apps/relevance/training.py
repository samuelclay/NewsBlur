"""A story's own training, told apart from its site's, as relevance reads it: the floors of the scorer
(apps/relevance/scorer.py) and the trained examples of the profile builder (apps/relevance/builder.py).

The story views score a story (apps/reader/views.py load_single_feed and load_river_stories__redis) with
ClassifierContext.intelligence (apps/analyzer/models.py), one score per kind of training, and reduce those with
UserSubscription.score_story (apps/reader/models.py): a Hide (-2) of any kind beats everything, then the strongest like,
then the strongest dislike, and only when none of those match, the site's own training. story_training runs the same
two functions with the site's part set to 0, so what it gives is the story's own training alone: +1 when its title,
author, a tag, its text, its URL or a matching AI filter is liked, -1 when one is disliked, -2 for a Hide, and 0 when
nothing of the story itself is trained, whatever the site's training says. Training a whole site marks no story; it is
one of the site habits the builder learns each site's affinity from.

AI filters count with the verdicts already cached for them, read by the story views' own reader
(apps/reader/views.py get_prompt_scores_or_queue). Nothing here asks a model anything.

ClassifierContext reads an account's training on its trained sites with six finds of its own. When many accounts score
the same site's stories at once (apps/relevance/fetched.py), site_classifiers reads all of theirs with six finds in
all, and with_site_classifiers puts each account's where its own finds would have."""

from collections import namedtuple

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.reader.models import UserSubscription

# training.py: the kinds of a story's own training, as ClassifierContext.intelligence names them, in the order reasons
# list them. "prompt" is an AI filter's cached verdict.
STORY_KINDS = (
    "title",
    "title_regex",
    "author",
    "author_regex",
    "tags",
    "text",
    "text_regex",
    "url",
    "url_regex",
    "prompt",
)
AI_FILTER_KIND = "prompt"

# training.py: a story's own training: score is -2 (a Hide), -1 (disliked), 0 (nothing of the story trained) or 1
# (liked), and kinds are the kinds of training that gave that score, in STORY_KINDS order.
StoryTraining = namedtuple("StoryTraining", ["score", "kinds"])
UNTRAINED = StoryTraining(0, ())

# training.py: the six kinds of training ClassifierContext reads for an account's trained sites
# (apps/analyzer/models.py), by the attribute it keeps each in, with the document and the filter it reads it with.
SITE_CLASSIFIERS = (
    ("feeds", MClassifierFeed, {"social_user_id": 0}),
    ("authors", MClassifierAuthor, {}),
    ("titles", MClassifierTitle, {}),
    ("tags", MClassifierTag, {}),
    ("texts", MClassifierText, {}),
    ("urls", MClassifierUrl, {}),
)


def story_training(context, stories, feed_ids):
    """{story hash: StoryTraining} of these stories (dicts as apps/rss_feeds/models.py Feed.format_stories makes them,
    with story_content when context has text training) under context, the ClassifierContext of the account whose
    training scores them, and feed_ids, the sites whose AI filters' cached verdicts are read for them."""
    if not stories:
        return {}
    prompt_scores = cached_prompt_scores(context, stories, feed_ids)
    trained = {}
    for story in stories:
        intelligence = context.intelligence(story, prompt_score=prompt_scores.get(story["story_hash"], 0))
        score = UserSubscription.score_story(dict(intelligence, feed=0))
        if score <= -2:
            kinds = [kind for kind in STORY_KINDS if (intelligence.get(kind) or 0) <= -2]
        elif score > 0:
            kinds = [kind for kind in STORY_KINDS if (intelligence.get(kind) or 0) > 0]
        elif score < 0:
            kinds = [kind for kind in STORY_KINDS if (intelligence.get(kind) or 0) < 0]
        else:
            kinds = []
        trained[story["story_hash"]] = StoryTraining(score, tuple(kinds))
    return trained


def site_classifiers(feed_id, account_ids):
    """{account id: {kind: [classifiers]}} of these accounts' training on one site, by the kinds of SITE_CLASSIFIERS:
    the finds ClassifierContext makes for each account whose subscription to the site is trained, made once for all of
    them by user_id__in, six finds in all."""
    loaded = {account_id: {kind: [] for kind, _, _ in SITE_CLASSIFIERS} for account_id in account_ids}
    if not loaded:
        return loaded
    for kind, document, lookup in SITE_CLASSIFIERS:
        for classifier in document.objects(user_id__in=sorted(loaded), feed_id__in=[feed_id], **lookup):
            loaded[classifier.user_id][kind].append(classifier)
    return loaded


def with_site_classifiers(context, classifiers):
    """context, a ClassifierContext made without reading any site's training, with classifiers, its account's training
    on its trained site (site_classifiers), put where the context's own finds would have put it: ahead of the folder
    and global training it read itself."""
    for kind, _, _ in SITE_CLASSIFIERS:
        setattr(context, kind, list(classifiers[kind]) + getattr(context, kind))
    return context


def cached_prompt_scores(context, stories, feed_ids):
    """{story hash: +1 or -1} of the AI filters' verdicts already cached for these stories under context, as the story
    views read them: none of the owner's global filters on a team's sites. Nothing is asked of any model."""
    # training.py: the story views' own reader of cached verdicts, from a module of views, so it is imported only when
    # it is needed.
    from apps.reader.views import get_prompt_scores_or_queue

    return get_prompt_scores_or_queue(
        context.user,
        stories,
        feed_ids,
        folder_feed_ids=context.folder_feed_ids,
        include_global=not context.team,
    )["scores"]
