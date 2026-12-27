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
- A rule's slot that sent nobody anything at once and posted to no channel at once, and a person's hour that sent
  them nothing on phone or browser, are given back.

A rule's team channels (RuleEntry.channel_ids) get what passes its trigger under the team's training, whoever the
rule reaches: nobody's own training, choices, devices or limits change it. For each story, once a fetch, only when one
of the site's rules posts to a channel (post_to_channels), with no query:
- Each channel is decided once for the story, whichever and however many of its rules the story meets.
- The rule's hour (source_hourly_limit), shared with what it sends people: a slot is taken for each rule the people's
  step did not try, in one round trip. A channel whose rules are all past their hour has the story held until the
  hour ends, in its pair c<channel id>:<site>:r<rule id> (frequency.py channel_recipient).
- "How often": a rule sent Immediately posts the story at once; otherwise the rule with the shortest window holds it in
  the channel's pair, or posts it at once when it opens a quiet window, as for a person (frequency.py hold_stories, one
  round trip). When the window ends, the pair's stories are posted in one summary (frequency.py
  _post_channel_summary).
- The team's channel limits: a channel is posted at most channel_fetch_limit stories of the site at once a fetch, and
  channel_hourly_limit stories at once in a clock hour (budget.py, the channel as its source, one round trip). A story
  past either is held until the hour ends in the channel's pair and comes in its summary.
- Each story posted at once is queued once for each channel (apps/team/channel_posts.py queue_story_post), with why
  the team's training put it in Focus for a Focus rule (focus_why), worded in the team owner's language. The task
  claims it and refuses a paused or removed channel, an unlinked rule or a lapsed team.

So the queries are the same whatever the team's size; what grows with the people sent to is the sending itself: each
push, a browser's message to its open pages, the per destination count of a team's pushes (budget.py
take_destination_push) and each email's count."""

import collections
import datetime
import html

from django.contrib.auth.models import User
from django.utils.translation import gettext
from mongoengine.queryset.visitor import Q

from apps.notifications import budget, frequency
from apps.notifications.models import (
    MUserClassifierNotification,
    MUserFeedNotification,
    NotificationFrequency,
    SendBatch,
)
from apps.reader.models import UserSubscription
from apps.team import alert_dedup, quiet_hours
from apps.team.models import Team, TeamChannel, TeamMember, TeamNotificationRule
from apps.team.notifications import sending_subscription
from apps.team.notify_feedlist import entry_state, types_of
from apps.team.notify_rules import rule_entries, team_limits
from utils import log as logging
from utils.languages import account_translation

# notify_send.py: how recently someone must have been seen to be sent anything, as for every notification
# (apps/notifications/models.py push_feed_notifications).
SEEN_WITHIN = datetime.timedelta(days=90)
# notify_send.py: the notification types a teammate's hour counts (budget.py); email has its own daily limit.
HOURLY_TYPES = ("ios", "android", "web")
TYPE_FIELDS = {"email": "is_email", "web": "is_web", "ios": "is_ios", "android": "is_android"}
# notify_send.py: minimum normalized title length and word count for title-only duplicate collapsing, so generic
# recurring titles like "Weekly Roundup" or "Morning Briefing" never collapse across unrelated feeds.
MIN_DEDUP_TITLE_CHARS = 28
MIN_DEDUP_TITLE_WORDS = 5
# notify_send.py: a team channel's place in a rule's pair, standing where frequency.py takes a person's setting: the
# channel as the pair's recipient (frequency.py channel_recipient), the site and the rule's "how often".
ChannelHolder = collections.namedtuple("ChannelHolder", ["user_id", "feed_id", "frequency"])


def _dedup_fingerprints(story):
    """Dedup fingerprints for a rule story: explicit cluster_id, canonical URL, and normalized title only when
    specific enough (MIN_DEDUP_TITLE_CHARS chars and MIN_DEDUP_TITLE_WORDS words) to avoid collapsing generic
    titles like 'Weekly Roundup' or 'Morning Briefing' across unrelated feeds."""
    if isinstance(story, dict):
        title = story.get("story_title") or ""
        url = story.get("story_permalink") or ""
        explicit_cid = story.get("cluster_id") or story.get("story_cluster_id")
    else:
        title = getattr(story, "story_title", "") or ""
        url = getattr(story, "story_permalink", "") or ""
        explicit_cid = None

    keys = []
    if explicit_cid:
        keys.append("c:%s" % explicit_cid)
    uk = alert_dedup.canonical_url_key(url)
    if uk:
        keys.append(uk)
    clean_title = alert_dedup._NON_ALNUM.sub(" ", html.unescape(title).strip().lower()).strip()
    if len(clean_title) >= MIN_DEDUP_TITLE_CHARS and len(clean_title.split()) >= MIN_DEDUP_TITLE_WORDS:
        tk = alert_dedup.normalized_title_key(title)
        if tk:
            keys.append(tk)
    return keys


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
        has_kw = team.alerts_since is not None
        if not entries and not has_kw:
            continue
        new = _new_stories(marker_of[team.pk], stories, force)
        if not new:
            continue
        if has_kw and not force:
            from apps.team.keyword_alerts import evaluate_keyword_alerts

            evaluate_keyword_alerts(team, feed, new)
        if not force:
            from apps.team.api_keys import has_active_hook_event, queue_automation_hooks
            from apps.team.models import TeamAutomationHook, TeamFeed

            if has_active_hook_event(team.pk, TeamAutomationHook.EVENT_NEW_STORY):
                folder_id = next(
                    (
                        entry.place[1]
                        for entry in (entries or ())
                        if entry.place and entry.place[0] == "folder"
                    ),
                    None,
                )
                if folder_id is None:
                    folder_id = (
                        TeamFeed.objects.filter(team_id=team.pk, feed_id=feed.pk)
                        .values_list("team_folder_id", flat=True)
                        .first()
                    )
                for story in new:
                    story_hash = (
                        story.get("story_hash")
                        if isinstance(story, dict)
                        else getattr(story, "story_hash", "")
                    )
                    story_title = (
                        story.get("story_title")
                        if isinstance(story, dict)
                        else getattr(story, "story_title", "")
                    )
                    story_url = (
                        story.get("story_permalink")
                        if isinstance(story, dict)
                        else getattr(story, "story_permalink", "")
                    )
                    queue_automation_hooks(
                        team.pk,
                        TeamAutomationHook.EVENT_NEW_STORY,
                        {
                            "story_hash": story_hash,
                            "feed_id": feed.pk,
                            "feed_title": feed.feed_title or "",
                            "story_title": (story_title or "")[:300],
                            "story_permalink": story_url or "",
                        },
                        folder_id=folder_id,
                        dedup_key="new_story:%s" % story_hash if story_hash else None,
                    )
        if entries:
            plans.append(TeamNotificationPlan(team, feed, entries, new))
    if not plans:
        return 0

    people = _people({user_id for plan in plans for user_id in plan.recipient_ids()})
    # notify_send.py: Step 19 quiet hours & critical channel lookup — zero queries for teams without alerts_since
    # or without channels, and O(1) queries regardless of team size when enabled.
    alert_team_ids = sorted({plan.team.pk for plan in plans if plan.team.alerts_since is not None})
    quiet_by_team = collections.defaultdict(dict)
    if alert_team_ids:
        for member in TeamMember.objects.filter(
            team_id__in=alert_team_ids,
            status=TeamMember.STATUS_ACTIVE,
            quiet_hours_start__isnull=False,
            quiet_hours_end__isnull=False,
        ).only("team_id", "user_id", "quiet_hours_start", "quiet_hours_end", "quiet_hours_timezone"):
            quiet_by_team[member.team_id][member.user_id] = member
    channel_team_ids = sorted({plan.team.pk for plan in plans if plan.channel_entries})
    critical_by_team = collections.defaultdict(set)
    if channel_team_ids:
        for team_id, channel_id in TeamChannel.objects.filter(
            team_id__in=channel_team_ids, kind__in=TeamChannel.CRITICAL_KINDS
        ).values_list("team_id", "pk"):
            critical_by_team[team_id].add(channel_id)
    for plan in plans:
        plan.member_quiet = quiet_by_team.get(plan.team.pk, {})
        plan.critical_channel_ids = critical_by_team.get(plan.team.pk, set())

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
        # notify_send.py: the rules posting to team channels, and how many stories of this site each channel was
        # posted at once in this fetch, all its rules together.
        self.channel_entries = [entry for entry in entries if entry.channel_ids]
        self.channel_fetched = collections.Counter()
        self.member_quiet = {}
        self.critical_channel_ids = set()
        self._active_recipients_cache = {}
        self._duty_at = None

    def recipient_ids(self):
        return {user_id for entry in self.entries for user_id in entry.recipient_ids}

    def names(self, channel):
        """Whether any of the team's rules on the site names the channel."""
        return any(getattr(entry, channel) for entry in self.entries)

    def send(self, usersub, people, batch, fetched, force):
        """Send each story as the module docstring says, scored first. Returns how many people were handed one."""
        # notify_send.py: why each Focus story is in Focus, read from its score, only for a team with a Focus rule
        # posting to a channel.
        reasons = (
            {}
            if any(entry.trigger == TeamNotificationRule.TRIGGER_FOCUS for entry in self.channel_entries)
            else None
        )
        scores = team_scores(
            self.holder, self.feed, self.stories, trained=usersub.is_trained, reasons=reasons
        )
        sent = 0
        for story in self.stories:
            score = scores[story["story_hash"]]
            story["story_content"] = html.unescape(story["story_content"])
            why = reasons.get(story["story_hash"]) if reasons else None
            sent += self.send_story(story, score, usersub, people, batch, fetched, force, why)
        return sent

    def send_story(self, story, score, usersub, people, batch, fetched, force, why=None):
        reaching = self.reaching(score, people, fetched)
        posting = [entry for entry in self.channel_entries if meets(entry.trigger, score)]
        if not reaching and not posting:
            return 0
        # notify_send.py: Step 19 duplicate story clustering scoped per recipient and channel so a duplicate seen in
        # one folder never suppresses alerts for teammates or channels in another folder who were not yet notified.
        if not force and alert_dedup.dedup_enabled(self.team):
            reaching, posting = self._filter_deduped(story, reaching, posting)
            if not reaching and not posting:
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
        elif reaching:
            rule_slots = self.hold_or_send(story, reaching, now, hour_end)
        teammate_slots = {} if force or not reaching else self.count_hours(story, now, hour_end)

        sent = 0
        claimed = {}
        if reaching:
            channels = {user_id: sorted(by_kind) for user_id, by_kind in now.items() if by_kind}
            claimed = MUserClassifierNotification.claim_story_for_people(
                story["story_hash"], channels, force=force
            )
            for user_id, kinds in claimed.items():
                if kinds and self.send_now(story, usersub, people[user_id], kinds, now[user_id], batch):
                    sent += 1
            MUserClassifierNotification.mark_story_sent_for_people(story["story_hash"], claimed)
            batch.write_stamps()

        sending_rules = {
            rule_id for user_id, kinds in claimed.items() for kind in kinds for rule_id in now[user_id][kind]
        }
        if posting:
            tried = {entry.rule_id for entry, _ in reaching}
            sending_rules |= self.post_to_channels(
                story, score, posting, rule_slots, tried, hour_end, force, why
            )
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
        if not force and sending_rules:
            for entry in self.entries:
                if (
                    entry.rule_id in sending_rules
                    and entry.escalate_minutes
                    and not entry.personal_only
                    and entry.frequency == TeamNotificationRule.FREQUENCY_IMMEDIATELY
                ):
                    from apps.team.escalation import schedule_escalation

                    schedule_escalation(
                        self.team.pk, entry.rule_id, story["story_hash"], entry.escalate_minutes
                    )
        return sent

    def _filter_deduped(self, story, reaching, posting):
        """Claim duplicate fingerprints per individual recipient and channel in one Redis pipeline round trip so a
        duplicate seen in folder A never suppresses an alert for folder B's audience or another channel."""
        story_hash = (
            (story.get("story_hash") or "")
            if isinstance(story, dict)
            else (getattr(story, "story_hash", "") or "")
        )
        fps = _dedup_fingerprints(story)
        if not story_hash and not fps:
            return reaching, posting

        target_users = sorted({user_id for _, sends in reaching for user_id in sends})
        target_channels = sorted({channel_id for entry in posting for channel_id in entry.channel_ids})
        scopes = [("u:%s" % uid) for uid in target_users] + [("ch:%s" % cid) for cid in target_channels]
        if not scopes:
            return reaching, posting

        cluster_ptr = ("sCL:%s" % story_hash) if story_hash else ""
        r = alert_dedup._redis()
        script = r.register_script(alert_dedup.CLAIM_DEDUP_SCRIPT)
        pipe = r.pipeline(transaction=False)
        ttl = int(alert_dedup.DEDUP_WINDOW_SECONDS)
        for scope in scopes:
            prefix = alert_dedup._redis_prefix(self.team.pk, scope)
            keys = [cluster_ptr] + [prefix + fp for fp in fps]
            script(keys=keys, args=[story_hash or "1", ttl, prefix], client=pipe)
        results = pipe.execute()

        user_count = len(target_users)
        allowed_users = {uid for uid, ok in zip(target_users, results[:user_count]) if bool(int(ok))}
        allowed_channels = {cid for cid, ok in zip(target_channels, results[user_count:]) if bool(int(ok))}

        filtered_reaching = []
        for entry, sends in reaching:
            kept = {uid: types for uid, types in sends.items() if uid in allowed_users}
            if kept:
                filtered_reaching.append((entry, kept))

        filtered_posting = []
        for entry in posting:
            kept_channels = [cid for cid in entry.channel_ids if cid in allowed_channels]
            if kept_channels:
                filtered_posting.append(entry._replace(channel_ids=kept_channels))

        return filtered_reaching, filtered_posting

    def _active_recipients(self, entry, at=None):
        """The user ids entry actually sends to right now: excludes teammates on active Time off (Q8), and for
        AUDIENCE_ON_DUTY evaluates the schedule once per TeamNotificationPlan (with Q3 fallback to effective
        assignees)."""
        cache_key = (id(entry), at)
        cached = self._active_recipients_cache.get(cache_key)
        if cached is not None:
            return cached
        off = set(entry.off_users or ())
        if entry.audience == TeamNotificationRule.AUDIENCE_ON_DUTY and entry.duty:
            from apps.team.schedules import evaluate_duty, now_unix

            if at is None:
                if self._duty_at is None:
                    self._duty_at = now_unix()
                ts = self._duty_at
            else:
                ts = at
            on_duty_ids = set()
            for spec in entry.duty:
                tmap = {int(uid): covers for uid, covers in (spec.get("time_off") or {}).items()}
                duty = evaluate_duty(
                    spec.get("plan"),
                    spec["folder_id"],
                    spec["assignees"],
                    at=ts,
                    time_off_map=tmap,
                    viewers=set(spec["viewers"]),
                    include_next=False,
                )
                on_duty_ids.update(duty["on_duty"])
            result = [uid for uid in entry.recipient_ids if uid in on_duty_ids and uid not in off]
        elif not off:
            result = entry.recipient_ids
        else:
            result = [uid for uid in entry.recipient_ids if uid not in off]
        self._active_recipients_cache[cache_key] = result
        return result

    def reaching(self, score, people, fetched):
        """[(entry, {user_id: notification types})] of the rules whose trigger the story meets, each with what it sends
        the people it reaches who may still be sent a story of this fetch."""
        fetch_limit = self.limits["notify_fetch_limit"]
        reaching = []
        for entry in self.entries:
            if not meets(entry.trigger, score):
                continue
            sends = {}
            for user_id in self._active_recipients(entry):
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
        reaches, hold stories arriving during quiet hours or outside a rule's active hours until the window opens,
        and in each other rule's window for whoever has one open, and fill `now` with what the rest are sent at once.
        Returns {rule_id: the hour its slot was taken in}."""
        taken = budget.take_story_slots(
            [(self.sources[entry.rule_id], self.limits["source_hourly_limit"]) for entry, _ in reaching]
        )
        rule_slots = {entry.rule_id: hour for (entry, _), hour in zip(reaching, taken) if hour is not None}
        window_holds, windowed, hour_holds, timed_holds = [], [], [], []
        ts = quiet_hours.now_unix()
        for entry, sends in reaching:
            source = frequency.rule_source(entry.rule_id)
            active_until = None
            if entry.active_schedule:
                a_days, a_start, a_end, a_tz = entry.active_schedule
                active_until = quiet_hours.active_hold_until_epoch(ts, a_days, a_start, a_end, a_tz)
            for user_id, types in sorted(sends.items()):
                setting = rule_setting(self.feed.pk, entry, user_id)
                hold = (setting, story, source)
                q_until = quiet_hours.effective_quiet_until(self.team, self.member_quiet.get(user_id), ts)
                defer_until = (
                    max(x for x in (active_until, q_until) if x) if (active_until or q_until) else None
                )
                if defer_until is not None:
                    timed_holds.append(
                        (
                            setting,
                            story,
                            source,
                            max(defer_until, hour_end if entry.rule_id not in rule_slots else defer_until),
                        )
                    )
                elif entry.rule_id in rule_slots:
                    window_holds.append(hold)
                    windowed.append((entry.rule_id, user_id, types))
                else:
                    hour_holds.append(hold)
        held = frequency.hold_stories(window_holds, hour_holds, until=hour_end, timed_holds=timed_holds)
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

    def post_to_channels(self, story, score, posting, rule_slots, tried, hour_end, force, why):
        """Post the story once to each channel of the rules of `posting` whose trigger it meets, or hold it for the
        channel, as the module docstring's channel steps say. rule_slots ({rule_id: hour}) holds the rule slots the
        people's step took, of the rules in tried, and gets those taken here. Returns the ids of the rules that posted
        it at once."""
        # notify_send.py: {channel_id: the rules naming it that the story meets, by rule id}, so each channel is
        # decided once for the story however many rules name it.
        naming = collections.defaultdict(list)
        for entry in posting:
            for channel_id in entry.channel_ids:
                naming[channel_id].append(entry)
        if force:
            at_once = {channel_id: entries[0] for channel_id, entries in naming.items()}
        else:
            untried = [entry for entry in posting if entry.rule_id not in tried]
            taken = budget.take_story_slots(
                [(self.sources[entry.rule_id], self.limits["source_hourly_limit"]) for entry in untried]
            )
            rule_slots.update(
                {entry.rule_id: hour for entry, hour in zip(untried, taken) if hour is not None}
            )
            at_once = self.channel_limits(
                story, self.channel_windows(story, naming, rule_slots, hour_end), hour_end
            )
        # notify_send.py: channel_posts.py imports the team's channel modules, so it loads when a story is posted.
        from apps.team.channel_posts import queue_story_post

        for channel_id, entry in sorted(at_once.items()):
            focus_reason = (
                self.focus_sentence(why)
                if why and entry.trigger == TeamNotificationRule.TRIGGER_FOCUS
                else None
            )
            queue_story_post(
                channel_id, entry.rule_id, story["story_hash"], score=score, focus_reason=focus_reason
            )
        return {entry.rule_id for entry in at_once.values()}

    def channel_windows(self, story, naming, rule_slots, hour_end):
        """{channel_id: the rule entry it is posted at once by} of the channels the story goes to now by their rules'
        "how often", honoring team quiet hours and rule active-hours schedules (PagerDuty/Opsgenie critical channels
        bypass quiet hours per Step 19). A channel is decided by one of its rules with room in its hour: one sent
        Immediately, or else the one with the shortest window, which holds the story in the channel's pair for it
        unless the story opens a quiet window (frequency.py hold_stories). A channel all of whose rules are past their
        hour has the story held until the hour ends, under its first rule."""
        at_once = {}
        window_holds, deciding, hour_holds, timed_holds = [], [], [], []
        ts = quiet_hours.now_unix()
        team_q_until = quiet_hours.team_quiet_until(self.team, ts)
        for channel_id, entries in sorted(naming.items()):
            with_room = [entry for entry in entries if entry.rule_id in rule_slots]
            if not with_room:
                hour_holds.append(self.channel_hold(channel_id, entries[0], story))
                continue
            entry = min(with_room, key=lambda entry: (rule_window(entry), entry.rule_id))
            is_critical = channel_id in self.critical_channel_ids
            active_until = None
            if entry.active_schedule:
                a_days, a_start, a_end, a_tz = entry.active_schedule
                active_until = quiet_hours.active_hold_until_epoch(ts, a_days, a_start, a_end, a_tz)
            q_until = None if is_critical else team_q_until
            defer_until = max(x for x in (active_until, q_until) if x) if (active_until or q_until) else None
            if defer_until is not None:
                holder, held_story, source = self.channel_hold(channel_id, entry, story)
                timed_holds.append((holder, held_story, source, defer_until))
                continue
            if not rule_window(entry):
                at_once[channel_id] = entry
                continue
            window_holds.append(self.channel_hold(channel_id, entry, story))
            deciding.append((channel_id, entry))
        held = frequency.hold_stories(window_holds, hour_holds, until=hour_end, timed_holds=timed_holds)
        for (channel_id, entry), is_held in zip(deciding, held):
            if not is_held:
                at_once[channel_id] = entry
        return at_once

    def channel_limits(self, story, at_once, hour_end):
        """Of the channels at_once posts the story to now, those within the team's channel limits: under
        channel_fetch_limit stories of this site this fetch, and with room in the channel's clock hour
        (channel_hourly_limit, budget.py, the channel as its source). One past either is held until the hour ends in its
        pair under the rule that decided it, and comes in that pair's summary. Returns {channel_id: entry} of those
        posted at once, each counted once."""
        within = sorted(
            channel_id
            for channel_id in at_once
            if self.channel_fetched[channel_id] < self.limits["channel_fetch_limit"]
        )
        taken = budget.take_story_slots(
            [(self.channel_source(channel_id), self.limits["channel_hourly_limit"]) for channel_id in within]
        )
        posted = {
            channel_id: at_once[channel_id] for channel_id, hour in zip(within, taken) if hour is not None
        }
        past = [
            self.channel_hold(channel_id, entry, story)
            for channel_id, entry in sorted(at_once.items())
            if channel_id not in posted
        ]
        if past:
            frequency.hold_stories(hour_holds=past, until=hour_end)
        for channel_id in posted:
            self.channel_fetched[channel_id] += 1
        return posted

    def channel_hold(self, channel_id, entry, story):
        """(the channel's place in a rule's pair, the story, the rule's source) as frequency.py holds a story."""
        holder = ChannelHolder(
            frequency.channel_recipient(channel_id), self.feed.pk, NotificationFrequency[entry.frequency]
        )
        return holder, story, frequency.rule_source(entry.rule_id)

    def channel_source(self, channel_id):
        return budget.team_source(self.team.pk, "channel", channel_id)

    def focus_sentence(self, why):
        """Why the team's training put a story in Focus (focus_why), worded in the team owner's language."""
        kind, what = why
        with account_translation(self.team.owner.profile):
            if kind == "title":
                return gettext("“%(phrase)s” in the title") % {"phrase": what}
            if kind == "author":
                return gettext("the author %(author)s") % {"author": what}
            if kind == "tag":
                return gettext("the tag %(tag)s") % {"tag": what}
            return gettext("the site %(site)s") % {"site": what}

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


def team_scores(holder, feed, stories, trained=True, reasons=None):
    """{story_hash: score} of the stories under the team's training, as the team's story list scores the site
    (apps/reader/views.py load_single_feed with apps/team/accounts.py TeamAccounts.classifier_contexts): the holder's
    training on the site, read only when the team's subscription to it is trained, as the story list reads it, and on
    the team's folders, and the team's AI filters whose verdicts are cached, never the holder's own folders or global
    training. reasons, a dict, is filled with focus_why of each story in Focus."""
    # notify_send.py: apps.analyzer.models imports apps.reader, so it is imported only here.
    from apps.analyzer.models import ClassifierContext

    context = ClassifierContext(holder, feed_id=feed.pk if trained else None, team_folder_paths=[])
    return scores_under(holder, context, stories, [feed.pk], feed=feed, reasons=reasons)


def scores_under(holder, context, stories, feed_ids, feed=None, reasons=None):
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
    scores = {}
    for story in stories:
        intelligence = context.intelligence(
            story, prompt_score=prompts["scores"].get(story["story_hash"], 0), feed=feed
        )
        scores[story["story_hash"]] = UserSubscription.score_story(intelligence)
        if reasons is not None and scores[story["story_hash"]] > 0:
            reasons[story["story_hash"]] = focus_why(context, story, intelligence, feed)
    return scores


def focus_why(context, story, intelligence, feed):
    """(kind, what) of why the team's training put a story in Focus, read from the classifier scores its score was
    made of (intelligence): a liked phrase in its title ("title"), its author ("author"), a liked tag of its ("tag"),
    or, with no classifier liking or disliking it, its liked site ("site"). The phrase and the tag are the liked ones,
    among the classifiers the score was made with (context), that the score's own match finds in the story; no query
    is made. None when the score was made only by a kind no phrase can name: a pattern, its text, its link or an AI
    classifier."""
    # notify_send.py: apps.analyzer.models imports apps.reader, so it is imported only here.
    from apps.analyzer.models import classifier_matches_story_feed, classifier_title_matches

    def liked(classifiers):
        return [
            classifier
            for classifier in classifiers
            if classifier.score > 0
            and classifier_matches_story_feed(classifier, story["story_feed_id"], context.folder_feed_ids)
        ]

    if intelligence.get("title", 0) > 0:
        for classifier in liked(context.titles):
            if not getattr(classifier, "is_regex", False) and classifier_title_matches(
                story.get("story_title", ""), classifier.title
            ):
                return "title", classifier.title
    if (intelligence.get("author", 0) > 0 or intelligence.get("author_regex", 0) > 0) and story.get(
        "story_authors"
    ):
        return "author", story["story_authors"]
    if intelligence.get("tags", 0) > 0:
        for classifier in liked(context.tags):
            if classifier.tag in (story.get("story_tags") or []):
                return "tag", classifier.tag
    classified = [score for kind, score in intelligence.items() if kind != "feed" and score]
    if not classified and intelligence.get("feed", 0) > 0 and feed is not None:
        return "site", feed.feed_title
    return None


def rule_window(entry):
    """How long a window of the rule's "how often" lasts: 0 for Immediately."""
    return frequency.WINDOW_SECONDS.get(NotificationFrequency[entry.frequency], 0)


def channel_delivery(channel_id, feed_id, rule_id):
    """The window of the rule a team channel's held stories of a site are posted for when it ends (frequency.py
    _post_channel_summary), the rule read as it is now: 0 for Immediately, or None when the rule is gone, its team has
    lapsed, or it no longer covers the site or posts to the channel. Then frequency.py drops what was held. A paused
    channel is left to the post task, which refuses it (apps/team/channel_posts.py)."""
    rule = TeamNotificationRule.objects.select_related("team").filter(pk=rule_id).first()
    if not rule or rule.team.status != Team.STATUS_ACTIVE or not rule.team.owner_id:
        return None
    entry = next(
        (entry for entry in rule_entries(rule.team, [feed_id]).get(feed_id, []) if entry.rule_id == rule_id),
        None,
    )
    if not entry or channel_id not in entry.channel_ids:
        return None
    return rule_window(entry)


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
    if recipient_id in (entry.off_users or ()):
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
