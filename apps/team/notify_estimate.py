"""The rule editor's volume estimate (apps/team/views.py notification_estimate): about how many notifications a day a
team notification rule would send each teammate it reaches, as the editor has the rule before anyone saves it, and
which sites drive that number (design 2, 3.4). It answers numbers and names; each client words them.

What is counted, for a teammate who sees what the asker sees of the place:
- The sites the rule would send for. A site's rule covers the site. A folder's rule covers the sites of the folder and
  of the folders inside it the asker sees, but not a folder inside it with a rule of its own, nor what is inside that
  one, nor a site with a rule of its own, since the nearest rule wins (apps/team/notify_rules.py). Of those, only the
  sites the account holding the team's sites follows, the one subscription the sender sends on
  (apps/team/notify_send.py).
- Each site's stories of the last DAYS days that meet the trigger under the team's training, scored as the sender
  scores them (notify_send.py scores_under and meets), with only the AI filter verdicts the fetch already cached.
  - A site that no training but its own like or dislike of the whole site applies to has every story scored alike.
    So one stand-in story with nothing in it is scored for it, and its stored count of the last DAYS days
    (Feed.stories_last_month) is taken whole or not at all, with none of its stories read. A site liked as a whole
    this way has every story in Focus.
  - Any other site's training can split its stories. Its stories are read, up to READ_STORIES_PER_SITE of the newest
    of each of the READ_SITES busiest such sites. A site whose stories were all read is counted. One with more is
    scaled from the share of those read that met the trigger to its stored count. Every other such site is scaled by
    the share of all the stories read. A scaled answer says approximate.

What reaches one teammate's phone from those stories (_deliveries) is worked out per day. Since nothing says how the
stories fell into checks and hours, each site's stories are taken as spread evenly over the DAYS days and over its
checks:
- The per check limit (notify_fetch_limit) bounds the stories of a site sent at once in one check, and a story past it
  is neither sent nor summarized. A site checked c times a day sends at most limit x c of its stories a day.
  CHECK_MINUTES says how often a site is checked. With "how often" past Immediately, at most the story that opens a
  window is sent at once in a check, so the limit cuts nothing.
- "How often" (frequency.py): the first story of a quiet window is sent at once, and the rest of the window come as
  one summary when it ends. A summary opens the next window. Stories further apart than a window are each sent at
  once. Closer ones make one summary a window, 24 / window hours a day.
- The hours: what this rule sends at once in a clock hour is bounded by the rule's own hour (source_hourly_limit) and
  the teammate's (notify_hourly_limit), the smaller binding. The estimate counts only this rule against the teammate's
  hour. A story past the hour is held until it ends, and each site holding one then sends a summary of its own, since
  a summary is per site.
Each story sent at once is one notification, and so is each summary.

A Focus estimate also names what the team's training likes there (_liked_rules): its liked titles, authors, tags,
texts and urls that cover one of those sites, and its Focus AI filters on them when its credits run them, newest first,
read from the training the count already loaded.

What one estimate reads, whatever the place holds and whatever the team's size:
- SQL: the seat, the team's row with its owner and state user, the team's folders, their people and their sites
  (TeamFolderTree), the team's rules for a folder's estimate, the holding account's subscriptions to the place's sites,
  and the holder's folders, which the team's training is read with (ClassifierContext).
- Mongo: the training of the place's trained sites and the team's folders (ClassifierContext), the team's AI filters
  on the place's sites, and one read of the stories read.
- Redis: one round trip for the newest story hashes of the sites read (each site's zF, the index the sender reads),
  and the cached verdicts of the AI filters on those sites (apps/reader/views.py get_prompt_scores_or_queue).
At most READ_SITES x READ_STORIES_PER_SITE stories are read and scored."""

import collections
import datetime
import time

import redis
from django.conf import settings

from apps.analyzer.models import (
    ClassifierContext,
    MClassifierAuthor,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    apply_classifier_feeds,
    classifier_matches_story_feed,
)
from apps.notifications.frequency import WINDOW_SECONDS
from apps.notifications.models import NotificationFrequency
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import TeamFolderTree, sees
from apps.team.models import Team, TeamNotificationRule
from apps.team.notify_edits import place_viewers
from apps.team.notify_rules import team_limits
from apps.team.notify_send import meets, scores_under, team_holder

# notify_estimate.py: the days of stories counted, the days Feed.stories_last_month counts (apps/rss_feeds/models.py
# save_feed_stories_last_month).
DAYS = 30
# notify_estimate.py: the most sites whose stories one estimate reads, the busiest first, and the most of each site's
# stories it reads, the newest first.
READ_SITES = 8
READ_STORIES_PER_SITE = 40
# notify_estimate.py: how often a site a rule covers is checked at the least. A site with a notification setting, a
# rule's marker among them, is fetched at least every 30 minutes (apps/rss_feeds/models.py
# get_next_scheduled_update), and a site fetched more often keeps its own minutes (Feed.min_to_decay).
CHECK_MINUTES = 30
# notify_estimate.py: how many sites liked as a whole the answer names, and how many of the sites with the biggest
# shares.
LIKED_SITES_NAMED = 10
TOP_SITES_NAMED = 3
# notify_estimate.py: how many of the team's liked rules a Focus estimate names, and the kind each classifier is named
# as, with the field holding its value (the client contract's section 8).
LIKED_RULES_NAMED = 5
LIKED_KINDS = {
    MClassifierTitle: "title",
    MClassifierAuthor: "author",
    MClassifierTag: "tag",
    MClassifierText: "text",
    MClassifierUrl: "url",
}
# notify_estimate.py: how much a limit must lower the number a day for the answer to say it cut it: what the number's
# one decimal place can show.
SHOWN_CHANGE = 0.05
HOUR_LIMITS = ("source_hourly_limit", "notify_hourly_limit")


class SiteEstimate:
    """One site's part of an estimate: what is stored of it, then the stories of its last DAYS days that meet the
    trigger (stories, counted unless scaled) and the notifications a day they make (per_day)."""

    def __init__(self, feed_id, title, trained, stored, min_to_decay):
        self.feed_id = feed_id
        self.title = title
        self.trained = trained
        self.stored = stored
        self.check_minutes = min(min_to_decay, CHECK_MINUTES) if min_to_decay else CHECK_MINUTES
        self.liked = False
        self.stories = 0
        self.counted = True
        self.per_day = 0.0


def rule_estimate(member, folder_id, feed_id, trigger, frequency, audience=None):
    """(the estimate, None) for the seat member asking about a rule on the team folder folder_id or the team site
    feed_id with this trigger and "how often" (frequency, a NotificationFrequency name), or (None, failure reason):
    notifications_inactive while the team is not active or has no owner, not_found for a team that is gone or a place
    the asker doesn't get, as a rule save refuses them (apps/team/notify_edits.py save_rule). An Off rule sends nothing, and is answered
    with nothing read."""
    team = (
        Team.objects.select_related("owner__profile", "state_user__profile").filter(pk=member.team_id).first()
    )
    if not team:
        return None, "not_found"
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return None, "notifications_inactive"
    tree = TeamFolderTree(team)
    if member.user_id not in place_viewers(tree, {member.user_id}, folder_id, feed_id):
        return None, "not_found"
    sites = []
    liked = []
    if trigger != TeamNotificationRule.TRIGGER_OFF:
        sites = _sites(team, tree, member.user_id, folder_id, feed_id)
    if sites:
        liked = _count(team_holder(team), sites, trigger)
    answer = _answer(sites, frequency, team_limits(team))
    if audience == TeamNotificationRule.AUDIENCE_ON_DUTY:
        answer["on_duty"] = True
    if trigger == TeamNotificationRule.TRIGGER_FOCUS:
        answer["liked"] = [_liked_named(rule) for rule in liked[:LIKED_RULES_NAMED]]
        answer["liked_rule_count"] = len(liked)
    return answer, None


def _sites(team, tree, user_id, folder_id, feed_id):
    """[SiteEstimate] of the sites a rule on the place would send for that user_id sees there, of those the account
    holding the team's sites follows (the module docstring)."""
    feed_ids = [feed_id] if feed_id else _folder_sites(team, tree, user_id, folder_id)
    if not feed_ids:
        return []
    followed = UserSubscription.objects.filter(user_id=team.state_holder_id, feed_id__in=feed_ids).values(
        "feed_id", "is_trained", "feed__feed_title", "feed__stories_last_month", "feed__min_to_decay"
    )
    by_feed = {
        row["feed_id"]: SiteEstimate(
            row["feed_id"],
            row["feed__feed_title"],
            row["is_trained"],
            row["feed__stories_last_month"] or 0,
            row["feed__min_to_decay"],
        )
        for row in followed
    }
    return [by_feed[site_id] for site_id in feed_ids if site_id in by_feed]


def _folder_sites(team, tree, user_id, folder_id):
    """The sites of the folder and the folders inside it that user_id sees, in the order the tree walks them, leaving
    out a folder inside it with a rule of its own and what is inside that one, and every site with a rule of its own.
    A folder someone doesn't see hides every folder inside it from them, as an audience only narrows going down.
    """
    places = list(
        TeamNotificationRule.objects.filter(team_id=team.pk).values_list("team_folder_id", "feed_id")
    )
    ruled_folders = {place_id for place_id, _ in places if place_id and place_id != folder_id}
    ruled_sites = {site_id for _, site_id in places if site_id}
    feed_ids = []
    listed = set()
    waiting = [folder_id]
    while waiting:
        current = waiting.pop(0)
        if not sees(tree.effective_audience(current), user_id):
            continue
        for site_id in tree.feeds_of()[current]:
            if site_id not in ruled_sites and site_id not in listed:
                listed.add(site_id)
                feed_ids.append(site_id)
        waiting.extend(child_id for child_id in tree.children[current] if child_id not in ruled_folders)
    return feed_ids


def _count(holder, sites, trigger):
    """Set each site's stories that meet the trigger under the team's training, and whether it is liked as a whole
    (the module docstring). Returns the team's liked rules there for a Focus estimate (_liked_rules), and [] for any
    other."""
    context = ClassifierContext(
        holder, trained_feed_ids=[site.feed_id for site in sites if site.trained], team_folder_paths=[]
    )
    prompts_by_feed = {}
    if holder.profile.can_use_ai_classifiers:
        prompts_by_feed = MClassifierPrompt.get_prompts_by_feed(
            holder.pk,
            [site.feed_id for site in sites],
            folder_feed_ids=context.folder_feed_ids,
            include_global=False,
        )
    prompted = set(prompts_by_feed)
    trained = context.authors + context.titles + context.tags + context.texts + context.urls
    plain, split = [], []
    for site in sites:
        site.liked = apply_classifier_feeds(context.feeds, site.feed_id) > 0
        splits = site.feed_id in prompted or any(
            classifier_matches_story_feed(classifier, site.feed_id, context.folder_feed_ids)
            for classifier in trained
        )
        (split if splits else plain).append(site)
    split.sort(key=lambda site: (-site.stored, site.feed_id))
    read, unread = split[:READ_SITES], split[READ_SITES:]

    stories, more = _newest_stories([site.feed_id for site in read])
    stand_ins = [_stand_in(site.feed_id) for site in plain]
    scores = scores_under(holder, context, stories + stand_ins, [site.feed_id for site in read + plain])
    for site in plain:
        site.stories = site.stored if meets(trigger, scores[_stand_in(site.feed_id)["story_hash"]]) else 0

    read_of, met_of = collections.Counter(), collections.Counter()
    for story in stories:
        read_of[story["story_feed_id"]] += 1
        if meets(trigger, scores[story["story_hash"]]):
            met_of[story["story_feed_id"]] += 1
    for site in read:
        if site.feed_id in more:
            site.counted = False
            site.stories = _scaled(
                met_of[site.feed_id], read_of[site.feed_id], max(site.stored, read_of[site.feed_id])
            )
        else:
            site.stories = met_of[site.feed_id]
    for site in unread:
        site.counted = False
        site.stories = _scaled(sum(met_of.values()), sum(read_of.values()), site.stored)
    if trigger != TeamNotificationRule.TRIGGER_FOCUS:
        return []
    return _liked_rules(context, trained, prompts_by_feed, sites)


def _liked_rules(context, trained, prompts_by_feed, sites):
    """The team's rules that put stories of these sites in Focus, newest first: of the training the count loaded
    (trained, the context's titles, authors, tags, texts and urls, all of them the team's), each liked one that covers
    one of the sites, and of its AI filters on them (prompts_by_feed, read only when the team's credits run them),
    each Focus one, once however many sites it covers. A site liked as a whole is named as a site (_answer), not here.
    """
    feed_ids = [site.feed_id for site in sites]
    liked = [
        rule
        for rule in trained
        if (rule.score or 0) > 0
        and any(classifier_matches_story_feed(rule, feed_id, context.folder_feed_ids) for feed_id in feed_ids)
    ]
    focus_prompts = {
        prompt.pk: prompt
        for prompts in prompts_by_feed.values()
        for prompt in prompts
        if prompt.classifier_type == "focus"
    }
    liked.extend(focus_prompts.values())
    # notify_estimate.py: a document's id begins with the second it was made, and creation_date is not set on every
    # kind of rule (apps/analyzer/models.py save_classifier_score).
    return sorted(liked, key=lambda rule: rule.pk, reverse=True)


def _liked_named(rule):
    """How the answer names a liked rule: {"kind", "value", "is_regex"}."""
    if isinstance(rule, MClassifierPrompt):
        kind = "image_prompt" if rule.include_images else "prompt"
        return {"kind": kind, "value": rule.prompt, "is_regex": False}
    kind = LIKED_KINDS[type(rule)]
    return {"kind": kind, "value": getattr(rule, kind), "is_regex": bool(getattr(rule, "is_regex", False))}


def _newest_stories(feed_ids):
    """(stories, the sites with more stories in the last DAYS days than were read): the newest READ_STORIES_PER_SITE
    stories of each site's last DAYS days, formatted as the sender formats them, in one Redis round trip for their
    hashes, from each site's index of its stories that the sender reads too (zF), and one Mongo read."""
    if not feed_ids:
        return [], set()
    since = time.mktime((datetime.datetime.utcnow() - datetime.timedelta(days=DAYS)).timetuple())
    pipe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
    for feed_id in feed_ids:
        pipe.zrevrangebyscore("zF:%s" % feed_id, "+inf", since, start=0, num=READ_STORIES_PER_SITE + 1)
    hashes, more = [], set()
    for feed_id, site_hashes in zip(feed_ids, pipe.execute()):
        if len(site_hashes) > READ_STORIES_PER_SITE:
            more.add(feed_id)
        hashes.extend(site_hashes[:READ_STORIES_PER_SITE])
    if not hashes:
        return [], more
    return Feed.format_stories(MStory.objects(story_hash__in=hashes)), more


def _stand_in(feed_id):
    """A story with nothing in it, of a site that no training but its own like or dislike applies to, so it scores
    what every story of the site scores."""
    return {"story_hash": "estimate:%s" % feed_id, "story_feed_id": feed_id, "story_tags": []}


def _scaled(met, read, stored):
    """The stories of stored that meet the trigger, scaled by the share of those read that met it; none when none
    were read."""
    return int(round(stored * met / float(read))) if read else 0


def _answer(sites, frequency, limits):
    """The estimate as the endpoint answers it (the client contract's section 8)."""
    limited_by = _deliveries(sites, frequency, limits)
    shares = sorted(sites, key=lambda site: (-site.per_day, -site.stories, site.feed_id))
    liked = [site for site in shares if site.liked]
    return {
        "per_day": round(sum(site.per_day for site in sites), 1),
        "stories": sum(site.stories for site in sites),
        "days": DAYS,
        "approximate": any(not site.counted for site in sites),
        "limited_by": limited_by,
        "site_count": len(sites),
        "liked_sites": [_named(site) for site in liked[:LIKED_SITES_NAMED]],
        "liked_site_count": len(liked),
        "sites": [
            dict(_named(site), liked=site.liked) for site in shares[:TOP_SITES_NAMED] if site.per_day > 0
        ],
    }


def _named(site):
    return {
        "feed_id": site.feed_id,
        "feed_title": site.title,
        "stories": site.stories,
        "per_day": round(site.per_day, 1),
    }


def _deliveries(sites, frequency, limits):
    """Set each site's notifications a day to one teammate's phone from its stories that meet the trigger, as the
    module docstring says, and return the limits that lowered the total, each {"limit": its name, "value": the number
    in force}, "frequency" with the rule's "how often" standing for that."""
    window_hours = WINDOW_SECONDS.get(NotificationFrequency[frequency], 0) / 3600.0
    fetch_limit = limits["notify_fetch_limit"]
    hour_name = HOUR_LIMITS[0] if limits[HOUR_LIMITS[0]] <= limits[HOUR_LIMITS[1]] else HOUR_LIMITS[1]
    stories = checked = windowed = 0.0
    at_once, summaries = {}, {}
    for site in sites:
        per_day = site.stories / float(DAYS)
        checks = 24 * 60.0 / site.check_minutes
        sent = per_day if window_hours else min(per_day, fetch_limit * checks)
        if window_hours and per_day * window_hours > 24:
            at_once[site.feed_id], summaries[site.feed_id] = 0.0, 24 / window_hours
        else:
            at_once[site.feed_id], summaries[site.feed_id] = sent, 0.0
        stories += per_day
        checked += sent
        windowed += at_once[site.feed_id] + summaries[site.feed_id]

    per_hour = sum(at_once.values()) / 24
    kept = min(1.0, limits[hour_name] / per_hour) if per_hour else 1.0
    for site in sites:
        held_per_hour = at_once[site.feed_id] / 24 * (1 - kept)
        site.per_day = at_once[site.feed_id] * kept + 24 * min(1.0, held_per_hour) + summaries[site.feed_id]
    sent_per_day = sum(site.per_day for site in sites)

    limited_by = []
    for name, value, before, after in (
        ("notify_fetch_limit", fetch_limit, stories, checked),
        ("frequency", frequency, checked, windowed),
        (hour_name, limits[hour_name], windowed, sent_per_day),
    ):
        if before - after >= SHOWN_CHANGE:
            limited_by.append({"limit": name, "value": value})
    return limited_by
