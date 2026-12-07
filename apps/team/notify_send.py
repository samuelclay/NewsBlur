"""What a team's notification rules send when a team site gets new stories (apps/team/notify_rules.py holds the rules
and their map). MUserFeedNotification.push_feed_notifications (apps/notifications/models.py) sends every person's own
setting as it always has, then hands this the site's markers, one for each team whose rules cover it, with copies of
the stories as they were before. A site no team's rules cover has no marker, and nothing here runs for it.

A fetch's new stories take this path, for all of the site's teams together:
1. The teams of the markers that are active and have an owner: one query. A lapsed team sends nothing.
2. Each team's rule entries for the site: one Redis call a team (rule_entries). A team with none is done.
3. The stories newer than the team's marker's last notification, and the marker moved past them: one Mongo update a
   team that has any. So a later fetch never sends them again.
4. Everyone the entries reach, with their profiles: one query. Someone not seen for 90 days is sent nothing, as no
   notification goes to them, nor is an account without Premium Pro, to which the feed list shows no rule
   (apps/team/notify_feedlist.py).
5. Each team's subscription to the site, which a notification is sent on read as the person's, under the team's title
   for the site, to their own devices, address and plan (apps/team/notifications.py sending_subscription): one query.
6. Their devices: one query for each kind a rule sends, iOS and Android for phone and Web Push browsers for browser
   (models.py SendBatch).
7. Each story scored once a team under the team's training, as the team's story list scores it (team_scores): the
   team's folders, the site's training when the team's subscription to it is trained, and its AI filters' cached
   verdicts, each read once a team.

Then each story, newest first:
- Each rule whose trigger the story meets: every new story when the team's training doesn't hide it (a score of 0 or
  more, as the story list's Unread), and Focus when it is Focus (above 0), a liked site counting. Nobody's own
  training changes who is notified.
- For each person a rule reaches, what it sends them after their choices, the feed list's notification_types
  (notify_feedlist.py entry_state). Someone this fetch already sent the team's notify_fetch_limit stories of this site
  is sent no more of them, whichever rules sent them.
- The rule's hour: a rule sends at most source_hourly_limit stories at once in a clock hour (budget.py, the rule as its
  source, not the site). Past it, the story is held for each of them until the hour ends. Otherwise the rule's "how
  often" (frequency.py): held in an open window of the person's for the rule, its pair <person>:<site>:r<rule id>, or
  sent at once. Each held story comes in that pair's summary.
- What each person is sent at once is the union of what every rule sends them now, sent once. Their phone and browser
  count against their hour (notify_hourly_limit); past it, those are held until the hour ends under the rules that
  sent them, and email goes on, bounded by the person's own notification emails a day (models.py count_email).
- Every channel is claimed for everyone in one round trip, with the claims a person's own setting and their classifier
  notifications make, so a channel either of them already sent the story on is not sent it again. The claimed
  channels are sent, then marked sent for everyone in one more round trip, so neither sends it there afterwards, and
  what the senders recorded on devices is written in one write.
- A rule's slot that sent nobody anything at once, and a person's hour that sent them nothing on phone or browser,
  are given back.

So the queries are the same whatever the team's size; what grows with the people sent to is the sending itself: each
push, a browser's message to its open pages, the per destination count of a team's pushes (budget.py
take_destination_push) and each email's count."""

import collections
import datetime
import html

from django.contrib.auth.models import User
from mongoengine.queryset.visitor import Q

from apps.notifications import budget, frequency
from apps.notifications.models import (
    MUserClassifierNotification,
    MUserFeedNotification,
    NotificationFrequency,
    SendBatch,
)
from apps.reader.models import UserSubscription
from apps.team.models import Team, TeamNotificationRule
from apps.team.notifications import sending_subscription
from apps.team.notify_feedlist import entry_state, types_of
from apps.team.notify_rules import rule_entries, team_limits
from utils import log as logging

# notify_send.py: how recently someone must have been seen to be sent anything, as for every notification
# (apps/notifications/models.py push_feed_notifications).
SEEN_WITHIN = datetime.timedelta(days=90)
# notify_send.py: the notification types a teammate's hour counts (budget.py); email has its own daily limit.
HOURLY_TYPES = ("ios", "android", "web")
TYPE_FIELDS = {"email": "is_email", "web": "is_web", "ios": "is_ios", "android": "is_android"}


def send_team_rules(feed, stories, markers, force=False):
    """Send what the rules of the markers' teams send for a fetch's new stories of a site, newest first as
    push_feed_notifications has them, each team on copies of its own. force, a staff resend
    (apps/notifications/views.py force_push), sends the stories however old, ignoring windows and hours, and claims
    every channel anew, as it does for a person's own setting. Returns how many people were handed a story, a person
    counting once for each story."""
    marker_of = {-marker.user_id: marker for marker in markers}
    teams = (
        Team.objects.filter(pk__in=sorted(marker_of), status=Team.STATUS_ACTIVE, owner__isnull=False)
        .select_related("owner__profile", "state_user__profile")
        .order_by("pk")
    )
    plans = []
    for team in teams:
        entries = rule_entries(team, [feed.pk]).get(feed.pk)
        if not entries:
            continue
        new = _new_stories(marker_of[team.pk], stories, force)
        if new:
            plans.append(TeamNotificationPlan(team, feed, entries, new))
    if not plans:
        return 0

    people = _people({user_id for plan in plans for user_id in plan.recipient_ids()})
    holding = {
        usersub.user_id: usersub
        for usersub in UserSubscription.objects.filter(
            user_id__in=sorted({plan.holder.pk for plan in plans}), feed_id=feed.pk
        ).select_related("feed")
    }
    batch = SendBatch(
        people,
        ios=any(plan.names("phone") for plan in plans),
        android=any(plan.names("phone") for plan in plans),
        web=any(plan.names("browser") for plan in plans),
    )
    # notify_send.py: the stories of this site each person was sent at once in this fetch, all rules together.
    fetched = collections.Counter()
    sent = 0
    for plan in plans:
        usersub = holding.get(plan.holder.pk)
        if usersub:
            sent += plan.send(usersub, people, batch, fetched, force)
    return sent


class TeamNotificationPlan:
    """One team's rules on one site for a fetch's new stories (the module docstring's steps)."""

    def __init__(self, team, feed, entries, stories):
        self.team = team
        self.feed = feed
        self.entries = entries
        self.stories = stories
        self.limits = team_limits(team)
        self.holder = team_holder(team)
        self.sources = {
            entry.rule_id: budget.team_source(team.pk, "rule", entry.rule_id) for entry in entries
        }

    def recipient_ids(self):
        return {user_id for entry in self.entries for user_id in entry.recipient_ids}

    def names(self, channel):
        """Whether any of the team's rules on the site names the channel."""
        return any(getattr(entry, channel) for entry in self.entries)

    def send(self, usersub, people, batch, fetched, force):
        """Send each story as the module docstring says, scored first. Returns how many people were handed one."""
        scores = team_scores(self.holder, self.feed, self.stories, trained=usersub.is_trained)
        sent = 0
        for story in self.stories:
            score = scores[story["story_hash"]]
            story["story_content"] = html.unescape(story["story_content"])
            sent += self.send_story(story, score, usersub, people, batch, fetched, force)
        return sent

    def send_story(self, story, score, usersub, people, batch, fetched, force):
        reaching = self.reaching(score, people, fetched)
        if not reaching:
            return 0
        hour_end = budget.hour_start() + budget.HOUR_SECONDS
        # notify_send.py: {user_id: {notification type: {rule ids sending it now}}}.
        now = collections.defaultdict(lambda: collections.defaultdict(set))
        rule_slots = {}
        if force:
            for entry, sends in reaching:
                for user_id, types in sends.items():
                    for kind in types:
                        now[user_id][kind].add(entry.rule_id)
        else:
            rule_slots = self.hold_or_send(story, reaching, now, hour_end)
        teammate_slots = {} if force else self.count_hours(story, now, hour_end)

        channels = {user_id: sorted(by_kind) for user_id, by_kind in now.items() if by_kind}
        claimed = MUserClassifierNotification.claim_story_for_people(
            story["story_hash"], channels, force=force
        )
        sent = 0
        for user_id, kinds in claimed.items():
            if kinds and self.send_now(story, usersub, people[user_id], kinds, now[user_id], batch):
                sent += 1
        MUserClassifierNotification.mark_story_sent_for_people(story["story_hash"], claimed)
        batch.write_stamps()

        sending_rules = {
            rule_id for user_id, kinds in claimed.items() for kind in kinds for rule_id in now[user_id][kind]
        }
        budget.give_back_story_slots(
            [
                (self.sources[rule_id], hour)
                for rule_id, hour in sorted(rule_slots.items())
                if rule_id not in sending_rules
            ]
        )
        budget.give_back_story_slots(
            [
                (self.teammate_source(user_id), hour)
                for user_id, hour in sorted(teammate_slots.items())
                if not set(claimed.get(user_id, ())) & set(HOURLY_TYPES)
            ]
        )
        for user_id, kinds in claimed.items():
            if kinds:
                fetched[user_id] += 1
        return sent

    def reaching(self, score, people, fetched):
        """[(entry, {user_id: notification types})] of the rules whose trigger the story meets, each with what it sends
        the people it reaches who may still be sent a story of this fetch."""
        fetch_limit = self.limits["notify_fetch_limit"]
        reaching = []
        for entry in self.entries:
            if not meets(entry.trigger, score):
                continue
            sends = {}
            for user_id in entry.recipient_ids:
                if user_id not in people or fetched[user_id] >= fetch_limit:
                    continue
                _, _, _, channels = entry_state(entry, user_id)
                if channels:
                    sends[user_id] = types_of(channels)
            if sends:
                reaching.append((entry, sends))
        return reaching

    def hold_or_send(self, story, reaching, now, hour_end):
        """Take each rule's slot of its hour, hold the story until the hour ends for everyone a rule past its hour
        reaches, and in each other rule's window for whoever has one open, and fill `now` with what the rest are sent
        at once. Returns {rule_id: the hour its slot was taken in}."""
        taken = budget.take_story_slots(
            [(self.sources[entry.rule_id], self.limits["source_hourly_limit"]) for entry, _ in reaching]
        )
        rule_slots = {entry.rule_id: hour for (entry, _), hour in zip(reaching, taken) if hour is not None}
        window_holds, windowed, hour_holds = [], [], []
        for entry, sends in reaching:
            source = frequency.rule_source(entry.rule_id)
            for user_id, types in sorted(sends.items()):
                hold = (rule_setting(self.feed.pk, entry, user_id), story, source)
                if entry.rule_id in rule_slots:
                    window_holds.append(hold)
                    windowed.append((entry.rule_id, user_id, types))
                else:
                    hour_holds.append(hold)
        held = frequency.hold_stories(window_holds, hour_holds, until=hour_end)
        for (rule_id, user_id, types), is_held in zip(windowed, held):
            if not is_held:
                for kind in types:
                    now[user_id][kind].add(rule_id)
        return rule_slots

    def count_hours(self, story, now, hour_end):
        """Take a slot of each person's hour who is to be sent the story at once on phone or browser. Someone past it is
        sent only its email now, and its phone and browser are held until the hour ends under each rule that sent them.
        Returns {user_id: the hour their slot was taken in}."""
        counted = sorted(user_id for user_id, by_kind in now.items() if set(by_kind) & set(HOURLY_TYPES))
        taken = budget.take_story_slots(
            [(self.teammate_source(user_id), self.limits["notify_hourly_limit"]) for user_id in counted]
        )
        teammate_slots = {}
        hour_holds = []
        entry_of = {entry.rule_id: entry for entry in self.entries}
        for user_id, hour in zip(counted, taken):
            if hour is not None:
                teammate_slots[user_id] = hour
                continue
            held_by = set()
            for kind in HOURLY_TYPES:
                held_by |= now[user_id].pop(kind, set())
            for rule_id in sorted(held_by):
                hour_holds.append(
                    (
                        rule_setting(self.feed.pk, entry_of[rule_id], user_id),
                        story,
                        frequency.rule_source(rule_id),
                    )
                )
        if hour_holds:
            frequency.hold_stories(hour_holds=hour_holds, until=hour_end)
        return teammate_slots

    def send_now(self, story, usersub, user, kinds, by_kind, batch):
        """Send a story on the channels claimed for the person, on the team's subscription read as theirs. Returns
        whether any channel handed it over."""
        sender = MUserFeedNotification(
            user_id=user.pk, feed_id=self.feed.pk, **{TYPE_FIELDS[kind]: True for kind in kinds}
        )
        sending_sub = sending_subscription(usersub, user)
        # notify_send.py: every rule of the team counts against the same push destinations (budget.py), so any of
        # the rules sending this is the source.
        source = self.sources[min(rule_id for kind in kinds for rule_id in by_kind[kind])]
        logging.user(
            user,
            "~FCSending team notification: %s/%s on %s"
            % (story["story_title"][:40], story["story_hash"], ",".join(kinds)),
        )
        delivered = [
            sender.send_web(story, user, sending_sub, team_source=source, batch=batch),
            sender.send_ios(story, user, sending_sub, team_source=source, batch=batch),
            sender.send_android(story, user, team_source=source, batch=batch),
            sender.send_email(story, sending_sub),
        ]
        return any(delivered)

    def teammate_source(self, user_id):
        return budget.team_source(self.team.pk, "teammate", user_id)


def meets(trigger, score):
    """Whether a story with this score under the team's training meets a rule's trigger."""
    if trigger == TeamNotificationRule.TRIGGER_EVERY:
        return score >= 0
    if trigger == TeamNotificationRule.TRIGGER_FOCUS:
        return score > 0
    return False


def team_holder(team):
    """The account holding the team's sites and training (apps/team/models.py Team.state_holder_id), from the team's
    row loaded with its owner and state user."""
    return team.state_user if team.state_user_id else team.owner


def team_scores(holder, feed, stories, trained=True):
    """{story_hash: score} of the stories under the team's training, as the team's story list scores the site
    (apps/reader/views.py load_single_feed with apps/team/accounts.py TeamAccounts.classifier_contexts): the holder's
    training on the site, read only when the team's subscription to it is trained, as the story list reads it, and on
    the team's folders, and the team's AI filters whose verdicts are cached, never the holder's own folders or global
    training."""
    # notify_send.py: apps.analyzer.models imports apps.reader, so it is imported only here.
    from apps.analyzer.models import ClassifierContext

    context = ClassifierContext(holder, feed_id=feed.pk if trained else None, team_folder_paths=[])
    return scores_under(holder, context, stories, [feed.pk], feed=feed)


def scores_under(holder, context, stories, feed_ids, feed=None):
    """{story_hash: score} of stories of the sites feed_ids under the team's training in context, a ClassifierContext
    of the holder's built with team_folder_paths: its classifiers, and the team's AI filters' verdicts the fetch
    already cached, never a new AI call. feed is the one site the stories are all of, as the story list scores one
    site's view; without it each story is scored as of its own site. The sender (team_scores) and the rule editor's
    estimate (apps/team/notify_estimate.py) both score through this, so Focus is one reading for both."""
    # notify_send.py: the story views' reader of cached AI verdicts is in a module of views, so it is imported only
    # here.
    from apps.reader.views import get_prompt_scores_or_queue

    prompts = get_prompt_scores_or_queue(
        holder,
        stories,
        feed_ids=feed_ids,
        folder_feed_ids=context.folder_feed_ids,
        include_global=False,
        sent_folder_paths=context.sent_folder_paths,
    )
    return {
        story["story_hash"]: UserSubscription.score_story(
            context.intelligence(story, prompt_score=prompts["scores"].get(story["story_hash"], 0), feed=feed)
        )
        for story in stories
    }


def rule_setting(feed_id, entry, user_id, types=()):
    """A setting that is never saved, standing for what a rule sends one person on a site: its "how often", and these
    notification types on, as frequency.py reads a rule's pair."""
    return MUserFeedNotification(
        user_id=user_id,
        feed_id=feed_id,
        frequency=NotificationFrequency[entry.frequency],
        **{TYPE_FIELDS[kind]: True for kind in types},
    )


def rule_delivery(recipient_id, feed_id, rule_id):
    """(the setting a rule's held stories are sent to a person with, the subscription to send it on, the person, the
    rule's team source) as frequency.py's _delivery gives one, the rule read as it is now, or None when the rule is
    gone, its team has lapsed, it no longer reaches the person on the site or sends them nothing after their choices,
    or the person is gone or without Premium Pro. Then frequency.py drops what was held."""
    rule = TeamNotificationRule.objects.select_related("team").filter(pk=rule_id).first()
    if not rule or rule.team.status != Team.STATUS_ACTIVE or not rule.team.owner_id:
        return None
    team = rule.team
    entry = next(
        (entry for entry in rule_entries(team, [feed_id]).get(feed_id, []) if entry.rule_id == rule_id), None
    )
    if not entry or recipient_id not in entry.recipient_ids:
        return None
    _, _, _, channels = entry_state(entry, recipient_id)
    if not channels:
        return None
    recipient = User.objects.select_related("profile").filter(pk=recipient_id).first()
    if not recipient or not recipient.profile.is_pro:
        return None
    holding = (
        UserSubscription.objects.filter(user_id=team.state_holder_id, feed_id=feed_id)
        .select_related("feed")
        .first()
    )
    if not holding:
        return None
    return (
        rule_setting(feed_id, entry, recipient_id, types_of(channels)),
        sending_subscription(holding, recipient),
        recipient,
        budget.team_source(team.pk, "rule", rule_id),
    )


def _new_stories(marker, stories, force):
    """Copies of the stories newer than the marker's last notification, all of them with force, with the marker moved
    past them in one update."""
    last = marker.last_notification_date
    new = [dict(story) for story in stories if force or last is None or story["story_date"] > last]
    if new:
        newest = max(story["story_date"] for story in new)
        MUserFeedNotification.objects(
            Q(last_notification_date__lt=newest) | Q(last_notification_date=None), pk=marker.pk
        ).update(set__last_notification_date=newest)
    return new


def _people(user_ids):
    """{user_id: User with its profile} of those who may be sent anything: seen in the last 90 days, with Premium
    Pro."""
    seen = datetime.datetime.now() - SEEN_WITHIN
    users = User.objects.select_related("profile").filter(pk__in=sorted(user_ids))
    return {
        user.pk: user
        for user in users
        if user.profile.is_pro and user.profile.last_seen_on and user.profile.last_seen_on >= seen
    }
