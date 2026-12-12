"""A person's own notification on a rule of their training, their bell (apps/notifications/models.py
MUserClassifierNotification), rings on the team sites they see (apps/team/bells.py), each test from a fetch's two
notification checks and the tasks they queue (test_team_classifier_bells_cost.py fetched), with every sender stood in
for and the model that gives natural language verdicts never asked.

Ways this can fail, listed before the code (design section 4.4, the owner's and the lead's decisions, and the brief):
- a teammate's bell on a team site never rings, or rings on a team site they don't see;
- a teammate's bell on a team folder never rings, since the fetch never collects it;
- a bell's email goes to the owner, or names the site by the teammate's own resting title;
- an all sites bell rings on a team site for the owner and not for a teammate, or the reverse, or rings on a team site
  the teammate doesn't see;
- a bell and a team rule send one teammate the same story twice on a channel, in either order;
- a natural language bell asks the model, spends credits, rings from the teammate's own resting classifier, or rings
  for a story the fetch did not classify;
- a bell keeps ringing after its holder leaves the folder's audience or the team, or after the team lapses, or never
  rings again once they see the site again;
- what tells the fetch a team holds a site for a bell holder goes stale when a bell is saved or removed, a seat begins
  or ends, or a site enters or leaves the team's folders;
- the owner's bells on team sites change (apps/notifications/tests.py, apps/team/test_folder_callers.py and
  apps/team/test_team_notify_send.py keep them);
- a fetch of a site no team holds, or a bell request of an account on no team, runs anything more
  (apps/team/test_team_classifier_bells_cost.py)."""

import datetime

from django.db import transaction
from django.test import TestCase

from apps.analyzer import jev
from apps.analyzer.models import MClassifierPrompt
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.notifications.tasks import QueueClassifierNotifications, QueueNotifications
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from apps.team.grants import activate_team, deactivate_team
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember
from apps.team.sites import add_team_site, remove_team_site
from apps.team.test_team_classifier_bells_cost import (
    BELL_IDS,
    FIRST_BELL_TEAM_ID,
    LAST_BELL_TEAM_ID,
    fetched,
)
from apps.team.test_team_notifications import WEEK_AGO
from apps.team.test_team_notify_send import NotifySendMixin, phone
from apps.team.tests import PLANS

CITY_HALL = "Harbor Dispatch - City Hall"


class TeamBellsMixin(NotifySendMixin):
    """apps/team/test_team_classifier_bells.py: Harbor Dispatch as NotifySendMixin has it, in this block of ids: harbor
    in the team's top level folder, city in City Hall, which everyone sees, and rival in Competitors, which marta and
    the owner see. rosa and tomas follow nothing of their own. Teammates save their bells as every client saves them.
    """

    first_ids = BELL_IDS

    def setUp(self):
        super().setUp()
        # test_team_classifier_bells.py: a bell reads the verdicts the fetch cached and never asks the model for one
        # (apps/analyzer/models.py _run_classifiers), whose answers are what credits pay for.
        self.model_asked = self.patch(jev, "classify_stories", return_value={})
        self.addCleanup(lambda: self.assertFalse(self.model_asked.called))
        # test_team_classifier_bells.py: (account, classifier, site, {title: verdict}) cached as each story arrives.
        self.pending_verdicts = []

    def delete_rule_state(self):
        for document in (MUserFeedNotification, MUserClassifierNotification):
            document.objects(user_id__lte=-FIRST_BELL_TEAM_ID, user_id__gte=-LAST_BELL_TEAM_ID).delete()
        for pattern in (
            "team:nmap:v1:961[0-9][0-9][0-9]:*",
            "team:nsync:961[0-9][0-9][0-9]",
            "notify_budget:team:961[0-9][0-9][0-9]:*",
        ):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def age_markers(self):
        MUserFeedNotification.objects(
            user_id__lte=-FIRST_BELL_TEAM_ID, user_id__gte=-LAST_BELL_TEAM_ID
        ).update(set__last_notification_date=datetime.datetime.now() - WEEK_AGO)

    def set_bell(self, user, classifier_type, value, *types, scope="feed", feed=None, folder_name=""):
        """A bell saved, changed or, with no types, taken off, as every client sends it, with what the request queued
        for after its commit run in place."""
        form = {
            "classifier_type": classifier_type,
            "classifier_value": value,
            "scope": scope,
            "feed_id": feed.pk if feed else 0,
            "folder_name": folder_name,
            "notification_types": list(types),
        }
        response = self.committed(lambda: self.client_for(user).post("/notifications/classifier", form))
        self.assertEqual(response.status_code, 200)

    def focus_prompt(self, user, prompt, feed=None, folder_name=""):
        return MClassifierPrompt.objects.create(
            user_id=user.pk,
            feed_id=feed.pk if feed else 0,
            folder_id=folder_name,
            prompt=prompt,
            classifier_type="focus",
        )

    def cached_verdicts(self, user, prompt, feed, verdicts):
        """Verdicts the fetch cached on an account, {title: score}, for stories that arrive later in the test."""
        self.pending_verdicts.append((user, prompt, feed, verdicts))

    def stories_arriving(self, feed, titles):
        for title in titles:
            self.arrived += 1
            story = self.story(feed, title, days_ago=(10000 - self.arrived) / (24 * 60.0))
            self.stories[title] = story
            self.titles[story.story_hash] = title
        for user, prompt, verdict_feed, verdicts in self.pending_verdicts:
            scores = {
                self.stories[title].story_hash: score
                for title, score in verdicts.items()
                if title in self.stories
            }
            if scores:
                MClassifierPrompt.set_cached_scores(user.pk, str(prompt.id), verdict_feed.pk, scores)

    def fetch(self, feed, *titles):
        """New stories on a site, as the fetcher reports them, with what each person was sent."""
        self.stories_arriving(feed, titles)
        return self.sending(lambda: fetched(feed, len(titles)))

    def fetch_bells_first(self, feed, *titles):
        """New stories whose classifier notification task runs before the site's notification task."""
        self.stories_arriving(feed, titles)

        def run():
            if MUserClassifierNotification.feed_has_users(feed.pk):
                QueueClassifierNotifications(feed.pk, len(titles))
            if MUserFeedNotification.feed_has_users(feed.pk) > 0:
                QueueNotifications(feed.pk, len(titles))

        return self.sending(run)

    def bell_sites(self):
        """The titles of the sites the fetch is told the team holds for a bell holder."""
        feed_ids = list(MUserClassifierNotification.objects(user_id=-self.team.pk).distinct("feed_id"))
        return sorted(Feed.objects.filter(pk__in=feed_ids).values_list("feed_title", flat=True))

    def audience(self, folder, *people):
        """The folder's audience made these people, or everyone with none, as a manager's change makes it."""

        def change():
            with transaction.atomic():
                TeamFolder.objects.filter(pk=folder.pk).update(
                    audience=TeamFolder.AUDIENCE_CHOSEN if people else TeamFolder.AUDIENCE_EVERYONE
                )
                TeamFolderMember.objects.filter(
                    team_folder=folder, kind=TeamFolderMember.KIND_AUDIENCE
                ).delete()
                for person in people:
                    TeamFolderMember.objects.create(
                        team_folder=folder, user=person, kind=TeamFolderMember.KIND_AUDIENCE
                    )
                Team.bump_folders_version(self.team.pk)

        self.committed(change)

    def owner_seat(self):
        return TeamMember.objects.get(team=self.team, user=self.owner)


class Test_TeamBellsOnTeamSites(TeamBellsMixin, TestCase):
    def test_a_teammates_bell_on_a_team_site_they_see_rings_for_them_alone_on_the_teams_subscription(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(user_title="Harbor Desk")
        # test_team_classifier_bells.py: rosa kept her own subscription to harbor, which rests while it is the team's.
        self.follow(self.rosa, self.harbor)
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(user_title="My harbor")
        self.set_bell(self.rosa, "title", "fair", "email", "ios", feed=self.harbor)
        self.set_bell(self.rosa, "title", "scoop", "ios", feed=self.rival)
        self.set_bell(self.marta, "title", "scoop", "ios", feed=self.rival)

        self.assertEqual(
            self.fetch(self.harbor, "Harbor fair", "Harbor dredging"),
            {"rosa": ["email: Harbor Desk: Harbor fair", "iphone: Harbor fair"]},
        )
        self.assertEqual(self.fetch(self.rival, "Rival scoop"), {"marta": ["iphone: Rival scoop"]})

    def test_a_teammates_bell_on_a_team_folder_rings_for_the_sites_in_it(self):
        self.set_bell(self.tomas, "title", "budget", "web", "android", scope="folder", folder_name=CITY_HALL)

        self.assertEqual(
            self.fetch(self.city, "Budget vote"),
            {"tomas": ["android: Budget vote", "browser: Budget vote"]},
        )
        self.assertEqual(self.fetch(self.harbor, "Budget for the harbor"), {})

    def test_an_all_sites_bell_rings_on_each_team_site_its_holder_sees_whoever_holds_it(self):
        MUserClassifierNotification.objects.create(
            user_id=self.owner.pk,
            classifier_type="title",
            classifier_value="scoop",
            scope="global",
            is_ios=True,
        )
        self.set_bell(self.marta, "title", "scoop", "ios", scope="global")
        self.set_bell(self.rosa, "title", "scoop", "ios", scope="global")

        everyone = {username: ["iphone: Harbor scoop"] for username in ("marta", "owner", "rosa")}
        self.assertEqual(self.fetch(self.harbor, "Harbor scoop"), everyone)
        self.assertEqual(
            self.fetch(self.rival, "Rival scoop"),
            {"marta": ["iphone: Rival scoop"], "owner": ["iphone: Rival scoop"]},
        )

    def test_a_story_a_team_rule_sent_a_teammate_is_not_sent_again_by_their_bell_nor_the_reverse(self):
        # test_team_classifier_bells.py: a rule reaching rosa alone, so no one else's claims stand in for hers.
        self.rule(self.root, audience="chosen", people=[self.rosa], phone=True)
        self.set_bell(self.rosa, "title", "fair", "ios", "email", feed=self.harbor)
        self.set_bell(self.rosa, "title", "ferry", "ios", "email", feed=self.harbor)

        sent = self.fetch(self.harbor, "Harbor fair")
        self.assertEqual(sent, {"rosa": sorted(phone("Harbor fair") + ["email: harbor: Harbor fair"])})

        sent = self.fetch_bells_first(self.harbor, "Harbor ferry")
        self.assertEqual(sent, {"rosa": sorted(phone("Harbor ferry") + ["email: harbor: Harbor ferry"])})


class Test_TeamNaturalLanguageBells(TeamBellsMixin, TestCase):
    def test_a_natural_language_bell_rings_only_from_what_the_fetch_cached_for_the_team(self):
        team_prompt = self.focus_prompt(self.owner, "ferry news", feed=self.harbor)
        # test_team_classifier_bells.py: rosa's own classifier of the same words rests with her own subscription.
        self.follow(self.rosa, self.harbor)
        resting = self.focus_prompt(self.rosa, "ferry news", feed=self.harbor)
        self.cached_verdicts(self.owner, team_prompt, self.harbor, {"Ferry strike": 1, "Ferry art": 0})
        self.cached_verdicts(self.rosa, resting, self.harbor, {"Ferry fares": 1, "Ferry art": 1})
        self.set_bell(self.rosa, "prompt", "ferry news", "ios", feed=self.harbor)

        sent = self.fetch(self.harbor, "Ferry strike", "Ferry fares", "Ferry art")

        self.assertEqual(sent, {"rosa": ["iphone: Ferry strike"]})

    def test_a_natural_language_bell_on_a_team_folder_reads_the_teams_classifier_under_the_owners_title(self):
        # test_team_classifier_bells.py: tomas sees the team's top level folder under a title of his own.
        TeamMember.objects.filter(team=self.team, user=self.tomas).update(folder_title="Our Desk")
        self.committed(lambda: Team.bump_folders_version(self.team.pk))
        team_prompt = self.focus_prompt(self.owner, "council votes", folder_name=CITY_HALL)
        self.cached_verdicts(self.owner, team_prompt, self.city, {"Council vote": 1})
        self.set_bell(
            self.tomas, "prompt", "council votes", "ios", scope="folder", folder_name="Our Desk - City Hall"
        )

        self.assertEqual(
            self.fetch(self.city, "Council vote", "Council recess"), {"tomas": ["iphone: Council vote"]}
        )

    def test_an_all_sites_natural_language_bell_rings_on_a_team_site_only_from_a_verdict_cached_for_its_holder(
        self,
    ):
        own = self.focus_prompt(self.rosa, "port strikes")
        self.cached_verdicts(self.rosa, own, self.harbor, {"Port strike": 1})
        self.set_bell(self.rosa, "prompt", "port strikes", "ios", scope="global")

        self.assertEqual(
            self.fetch(self.harbor, "Port strike", "Port closure"), {"rosa": ["iphone: Port strike"]}
        )


class Test_TeamBellsFollowWhoSeesTheSite(TeamBellsMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.set_bell(self.rosa, "title", "vote", "ios", feed=self.city)
        self.set_bell(self.tomas, "title", "vote", "ios", scope="folder", folder_name=CITY_HALL)

    def test_a_bell_stops_outside_the_folders_audience_and_rings_again_inside_it(self):
        both = {"rosa": ["iphone: Council vote"], "tomas": ["iphone: Council vote"]}
        self.assertEqual(self.fetch(self.city, "Council vote"), both)
        self.assertEqual(self.bell_sites(), ["city", "harbor"])

        self.audience(self.city_hall, self.marta)
        self.assertEqual(self.fetch(self.city, "Recall vote"), {})
        self.assertEqual(self.bell_sites(), ["harbor"])

        self.audience(self.city_hall)
        self.assertEqual(self.bell_sites(), ["city", "harbor"])
        self.assertEqual(
            self.fetch(self.city, "Budget vote"),
            {"rosa": ["iphone: Budget vote"], "tomas": ["iphone: Budget vote"]},
        )

    def test_a_bell_stops_when_its_holder_leaves_and_rings_on_their_own_subscription_after(self):
        self.follow(self.rosa, self.harbor)
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(user_title="My harbor")
        self.set_bell(self.rosa, "title", "fair", "email", feed=self.harbor)

        self.leave(self.rosa)
        # test_team_classifier_bells.py: rosa keeps Premium Archive of her own, which bells need.
        Profile.objects.filter(user=self.rosa).update(**PLANS["archive"])

        self.assertEqual(self.fetch(self.city, "Council vote"), {"tomas": ["iphone: Council vote"]})
        self.assertEqual(self.fetch(self.harbor, "Harbor fair"), {"rosa": ["email: My harbor: Harbor fair"]})

    def test_a_bell_stops_while_the_team_is_lapsed_and_rings_again_once_it_is_back(self):
        self.committed(deactivate_team, Team.objects.get(pk=self.team.pk))
        # test_team_classifier_bells.py: both keep Premium Archive of their own, which bells need.
        Profile.objects.filter(user__in=[self.rosa, self.tomas]).update(**PLANS["archive"])
        self.assertEqual(self.fetch(self.city, "Council vote"), {})
        self.assertEqual(self.bell_sites(), [])

        self.committed(activate_team, Team.objects.get(pk=self.team.pk))
        self.assertEqual(
            self.fetch(self.city, "Budget vote"),
            {"rosa": ["iphone: Budget vote"], "tomas": ["iphone: Budget vote"]},
        )


class Test_TeamBellSites(TeamBellsMixin, TestCase):
    def test_the_sites_the_fetch_is_told_of_follow_bells_seats_and_the_teams_folders(self):
        self.assertEqual(self.bell_sites(), [])

        self.set_bell(self.rosa, "title", "fair", "ios", feed=self.harbor)
        self.assertEqual(self.bell_sites(), ["harbor"])
        self.set_bell(self.rosa, "author", "Ana", "ios", scope="global")
        self.assertEqual(self.bell_sites(), ["city", "harbor"])

        council = self.site("council")
        self.assertIsNone(self.committed(add_team_site, self.owner_seat(), self.city_hall, council))
        self.assertEqual(self.bell_sites(), ["city", "council", "harbor"])
        self.assertIsNone(self.committed(remove_team_site, self.owner_seat(), self.city_hall, self.city))
        self.assertEqual(self.bell_sites(), ["council", "harbor"])

        self.set_bell(self.rosa, "author", "Ana", scope="global")
        self.assertEqual(self.bell_sites(), ["harbor"])
        self.set_bell(self.rosa, "title", "fair", feed=self.harbor)
        self.assertEqual(self.bell_sites(), [])

        self.set_bell(self.rosa, "author", "Ana", "ios", scope="global")
        self.assertEqual(self.bell_sites(), ["council", "harbor"])
        self.leave(self.rosa)
        self.assertEqual(self.bell_sites(), [])

    def test_someone_with_a_bell_who_joins_a_team_that_never_had_one_hears_it_on_the_teams_sites(self):
        # test_team_classifier_bells.py: ines saved a bell on all sites before she joined.
        ines = self.reader("ines", "archive")
        Profile.objects.filter(user=ines).update(last_seen_on=datetime.datetime.now())
        MUserClassifierNotification.objects.create(
            user_id=ines.pk, classifier_type="title", classifier_value="Council", scope="global", is_web=True
        )

        self.join(ines)

        self.assertEqual(self.bell_sites(), ["city", "harbor"])
        self.assertEqual(self.fetch(self.city, "Council budget"), {"ines": ["browser: Council budget"]})
