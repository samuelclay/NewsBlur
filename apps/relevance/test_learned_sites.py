"""What relevance learned about a profile's sites (apps/relevance/habits.py, GET /relevance/sites), what the learned
dialog's header says of a profile (apps/relevance/summary.py, GET /relevance/profile), and the measuring command's
--why and --sites: strongest first with the habits behind each, a page at a time, a team's as totals of the folders each
person sees naming nobody, and the same cost whatever the profile's size."""

import datetime
import io
import json
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.relevance import builder, habits
from apps.relevance.learned import learned_profile
from apps.relevance.models import SCOPE_PERSONAL, MRelevanceProfile
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_why import WhyMixin

# apps/relevance/test_learned_sites.py: each class's own block of account, site and team ids.
SITES_IDS = (("auth_user", 916600), ("feeds", 991006600), ("team_team", 916600))
TEAM_SITES_IDS = (("auth_user", 916700), ("feeds", 991006700), ("team_team", 916700))
SITES_COST_IDS = (("auth_user", 916800), ("feeds", 991006800), ("team_team", 916800))
SUMMARY_IDS = (("auth_user", 916900), ("feeds", 991006900), ("team_team", 916900))
MEASURE_IDS = (("auth_user", 916950), ("feeds", 991006950), ("team_team", 916950))
# apps/relevance/test_learned_sites.py: what every JSON answer of the reader carries besides its own keys.
ANSWER_EXTRAS = ("result", "authenticated", "user_id")


class SitesMixin(WhyMixin):
    def sites(self, user, **params):
        return self.relevance(user, "sites", method="get", **params)

    def summary(self, user, **params):
        return self.relevance(user, "profile", method="get", **params)

    def reset(self, user, scope):
        return self.relevance(user, "reset", scope=scope, confirm="reset")

    def facts(self, answer):
        """{site title: its habits} of a Sites page."""
        self.assertEqual(answer["code"], 1, answer)
        titles = {int(feed_id): feed["feed_title"] for feed_id, feed in answer["feeds"].items()}
        return {
            titles[site["feed_id"]]: {k: v for k, v in site.items() if k != "feed_id"}
            for site in answer["sites"]
        }


class Test_RelevanceSites(SitesMixin, TestCase):
    first_ids = SITES_IDS

    def test_a_profiles_sites_come_strongest_first_with_the_habits_behind_each_a_page_at_a_time(self):
        user, site = self.solo["archive"]
        liked, disliked, saved = (self.site(name) for name in ("liked", "disliked", "saved"))
        self.own_folders(user, [site.pk, liked.pk, disliked.pk, saved.pk])
        liked_stories = [self.story(liked, "Liked %s" % number) for number in range(6)]
        disliked_stories = [self.story(disliked, "Disliked %s" % number) for number in range(6)]
        saved_story = self.story(saved, "Saved one")
        self.train_site(user, liked, 1)
        self.train_site(user, disliked, -1)
        for story in liked_stories[:2] + [saved_story]:
            self.save(user, story)
        self.signal_document(user, SCOPE_PERSONAL, user, liked_stories[2].story_hash, kind="read")
        self.mark_read(user, *liked_stories[3:5], disliked_stories[0])
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        affinity = learned_profile(self.key(user)).affinity

        with patch.object(habits, "SITES_PAGE_SIZE", 2):
            first = self.sites(user, scope="personal")
            second = self.sites(user, scope="personal", cursor=first["next_cursor"])

        # apps/relevance/test_learned_sites.py: strongest first either way, so the disliked site comes before the
        # one saved from once.
        self.assertEqual(
            [self.facts(first), self.facts(second)],
            [
                {
                    "liked": dict(
                        affinity=affinity[liked.pk],
                        direction=1,
                        stories=6,
                        read=2,
                        measured=True,
                        long_reads=1,
                        saves=2,
                        shares=0,
                        trained=1,
                    ),
                    "disliked": dict(
                        affinity=affinity[disliked.pk],
                        direction=-1,
                        stories=6,
                        read=1,
                        measured=True,
                        long_reads=0,
                        saves=0,
                        shares=0,
                        trained=-1,
                    ),
                },
                {
                    "saved": dict(
                        affinity=affinity[saved.pk],
                        direction=1,
                        stories=1,
                        read=0,
                        measured=False,
                        long_reads=0,
                        saves=1,
                        shares=0,
                        trained=0,
                    )
                },
            ],
        )
        self.assertEqual([site["feed_id"] for site in first["sites"]], [liked.pk, disliked.pk])
        self.assertIsNone(second["next_cursor"])

        # apps/relevance/test_learned_sites.py: a cursor works only for whom it was given, on that profile, unchanged,
        # until a rebuild changes what the profile learned.
        pro = self.solo["pro"][0]
        with patch.object(habits, "SITES_PAGE_SIZE", 2):
            for who, cursor in ((pro, first["next_cursor"]), (user, first["next_cursor"][:-2] + "xx")):
                with self.subTest(user=who.username):
                    refused = self.sites(who, scope="personal", cursor=cursor)
                    self.assertEqual((refused["code"], refused["reason"]), (-1, "cursor_expired"))
            self.pressed(user, liked_stories[5], 1)
            self.assertEqual(self.rebuild(user), builder.REBUILT)
            refused = self.sites(user, scope="personal", cursor=first["next_cursor"])
        self.assertEqual((refused["code"], refused["reason"]), (-1, "cursor_expired"))
        self.assertEqual(self.sites(user, scope="team")["reason"], "no_team")
        self.assertEqual(self.sites(user, scope="everyone")["reason"], "invalid_scope")

    def test_after_a_reset_a_sites_habits_are_the_reading_since_the_reset_its_affinity_was_learned_from(self):
        user, site = self.solo["archive"]
        self.train_site(user, site, 1)
        self.mark_read(user, *[self.story(site, "Before %s" % number, days_ago=2) for number in range(6)])
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertEqual(self.reset(user, "personal")["code"], 1)
        after = [self.story(site, "After %s" % number, days_ago=0) for number in range(5)]
        self.mark_read(user, *after[:2])
        self.assertEqual(self.rebuild(user), builder.REBUILT)

        # apps/relevance/test_learned_sites.py: the stories read before the reset stay read, and neither the Sites tab
        # nor Why counts them beside an affinity learned without them.
        since_reset = dict(
            affinity=learned_profile(self.key(user)).affinity[site.pk],
            direction=1,
            stories=5,
            read=2,
            measured=True,
            long_reads=0,
            saves=0,
            shares=0,
            trained=1,
        )
        self.assertEqual(self.facts(self.sites(user, scope="personal")), {site.feed_title: since_reset})
        self.assertEqual(
            self.reasons(self.why(user, after[4])),
            [dict(kind="site", decided=True, feed_id=site.pk, **since_reset)],
        )

    def test_a_sites_cursor_given_before_a_reset_leads_nowhere_after_it_and_a_new_one_pages(self):
        user, site = self.solo["archive"]
        sites = [site, self.site("second"), self.site("third")]
        self.own_folders(user, [each.pk for each in sites])
        for each in sites:
            self.train_site(user, each, 1)
        self.start(user)
        with patch.object(habits, "SITES_PAGE_SIZE", 2):
            self.assertEqual(self.rebuild(user), builder.REBUILT)
            before = self.sites(user, scope="personal")["next_cursor"]
            self.assertTrue(before)
            self.assertEqual(self.reset(user, "personal")["code"], 1)

            # apps/relevance/test_learned_sites.py: the profile counts its revisions again from nothing, and the
            # cursor is refused at each, the one it was given at among them.
            for revision in (0, 1, 2):
                if revision == 2:
                    self.pressed(user, self.story(site, "Pressed"), 1)
                if revision:
                    self.assertEqual(self.rebuild(user), builder.REBUILT)
                self.assertEqual(learned_profile(self.key(user)).revision, revision)
                with self.subTest(revision=revision):
                    refused = self.sites(user, scope="personal", cursor=before)
                    self.assertEqual((refused["code"], refused["reason"]), (-1, "cursor_expired"))
            first = self.sites(user, scope="personal")
            second = self.sites(user, scope="personal", cursor=first["next_cursor"])
        self.assertEqual(
            [row["feed_id"] for row in first["sites"] + second["sites"]], [each.pk for each in sites]
        )
        self.assertIsNone(second["next_cursor"])


class Test_RelevanceTeamSites(SitesMixin, TestCase):
    first_ids = TEAM_SITES_IDS

    def test_a_teams_sites_and_header_are_totals_of_the_folders_each_person_sees_and_name_nobody(self):
        read, pressed = self.story(self.harbor, "Harbor read"), self.story(self.harbor, "Harbor pressed")
        rival = self.story(self.rival, "Rival saved")
        council = self.story(self.city, "Council")
        team = self.key(self.owner, self.team_scope)
        self.signal_document(self.owner, self.team_scope, self.rosa, read.story_hash, kind="read")
        self.save(self.marta, rival)
        self.train_site(self.owner, self.city, 1)
        self.pressed(self.tomas, pressed, 1)
        self.pressed(self.marta, rival, 1)
        self.press_document(self.owner, self.team_scope, self.marta, council.story_hash, -1)
        self.assertEqual(builder.refresh_profile(team), builder.REBUILT)
        affinity = learned_profile(team).affinity

        answers = {person.username: self.sites(person, scope="team") for person in (self.rosa, self.marta)}

        harbor = dict(
            affinity=affinity[self.harbor.pk],
            direction=1,
            stories=2,
            read=0,
            measured=False,
            long_reads=1,
            saves=0,
            shares=0,
            trained=0,
        )
        city = dict(
            affinity=affinity[self.city.pk],
            direction=1,
            stories=1,
            read=0,
            measured=False,
            long_reads=0,
            saves=0,
            shares=0,
            trained=1,
        )
        rival_site = dict(
            affinity=affinity[self.rival.pk],
            direction=1,
            stories=1,
            read=0,
            measured=False,
            long_reads=0,
            saves=1,
            shares=0,
            trained=0,
        )
        self.assertEqual(self.facts(answers["rosa"]), {"city": city, "harbor": harbor})
        self.assertEqual(self.facts(answers["marta"]), {"city": city, "harbor": harbor, "rival": rival_site})
        headers = {person.username: self.summary(person, scope="team") for person in (self.rosa, self.marta)}
        self.assertEqual(
            {
                name: (header["presses"], header["totals"], header["team_name"])
                for name, header in headers.items()
            },
            {
                "rosa": (
                    2,
                    {"stories_read": 1, "saves_and_shares": 0, "presses": 2, "people": 4},
                    "Harbor Dispatch",
                ),
                "marta": (
                    3,
                    {"stories_read": 1, "saves_and_shares": 1, "presses": 3, "people": 4},
                    "Harbor Dispatch",
                ),
            },
        )
        self.assertEqual(
            {name: header["examples"] for name, header in headers.items()},
            {
                "rosa": {"total": 3, "more": 1, "less": 1, "read": 1},
                "marta": {"total": 4, "more": 2, "less": 1, "read": 1},
            },
        )
        # apps/relevance/test_learned_sites.py: nothing in either answer says who read, saved or pressed anything.
        for answer in list(answers.values()) + list(headers.values()):
            written = json.dumps({k: v for k, v in answer.items() if k not in ANSWER_EXTRAS})
            for person in (self.owner, self.marta, self.rosa, self.tomas):
                self.assertNotIn('"%s"' % person.username, written)
                self.assertNotIn(str(person.pk), written)

    def test_after_a_reset_the_teams_habits_on_a_site_are_its_reading_since_the_reset(self):
        team = self.key(self.owner, self.team_scope)
        self.train_site(self.owner, self.harbor, 1)
        self.mark_read(
            self.rosa, *[self.story(self.harbor, "Before %s" % number, days_ago=2) for number in range(6)]
        )
        self.start(self.owner, self.team_scope)
        self.assertEqual(builder.refresh_profile(team), builder.REBUILT)
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)
        after = [self.story(self.harbor, "After %s" % number, days_ago=0) for number in range(5)]
        self.mark_read(self.rosa, *after[:2])
        self.assertEqual(builder.refresh_profile(team), builder.REBUILT)

        # apps/relevance/test_learned_sites.py: the team's totals on harbor since the reset, for whoever asks.
        since_reset = dict(
            affinity=learned_profile(team).affinity[self.harbor.pk],
            direction=1,
            stories=5,
            read=2,
            measured=True,
            long_reads=0,
            saves=0,
            shares=0,
            trained=1,
        )
        for person in (self.rosa, self.marta):
            with self.subTest(person=person.username):
                self.assertEqual(self.facts(self.sites(person, scope="team")), {"harbor": since_reset})
                self.assertEqual(
                    self.reasons(self.why(person, after[4])),
                    [dict(kind="site", decided=True, feed_id=self.harbor.pk, **since_reset)],
                )


class Test_RelevanceSitesCost(SitesMixin, TestCase):
    first_ids = SITES_COST_IDS

    def test_a_page_of_sites_costs_the_same_whatever_the_profiles_size(self):
        small = self.solo["archive"][0]
        big = self.reader("big", "archive", premium_expire=self.now + self.days(30))
        costs = {}
        for name, user, count in (("small", small, 2), ("big", big, 45)):
            sites = [self.site("%s %s" % (name, number)) for number in range(count)]
            self.own_folders(user, [site.pk for site in sites])
            for site in sites:
                story = self.story(site, "%s story" % site.feed_title)
                self.signal_document(user, SCOPE_PERSONAL, user, story.story_hash, kind="read")
            self.train_site(user, sites[0], 1)
            self.start(user)
            self.assertEqual(self.rebuild(user), builder.REBUILT)
            self.assertEqual(len(learned_profile(self.key(user)).affinity), count)
            client = self.client_for(User.objects.get(pk=user.pk))
            session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
            with CaptureQueriesContext(
                connection
            ) as queries, self.mongo_calls() as calls, self.round_trips() as trips:
                answer = self.relevance(user, "sites", method="get", client=client, scope="personal")
            self.assertEqual(len(answer["sites"]), min(count, habits.SITES_PAGE_SIZE))
            costs[name] = {
                "sql": [query["sql"].split(" FROM ")[1].split(" ")[0] for query in queries.captured_queries],
                "mongo": calls,
                "redis": [
                    sorted({command[0].upper() for command in trip})
                    for trip in trips
                    if not any(session_key in command for command in trip)
                ],
            }

        self.assertEqual(costs["small"], costs["big"])
        # apps/relevance/test_learned_sites.py: the profile's revision (this process holds the rest), the page's long
        # reads, saves and shares and its site training; the newest stories of the page's sites and their read state.
        self.assertEqual(
            costs["big"]["mongo"],
            [("relevance_profile", "find"), ("relevance_signal", "find"), ("classifier_feed", "find")],
        )
        self.assertEqual(costs["big"]["redis"], [["ZREVRANGEBYSCORE"], ["SMISMEMBER"]])


class Test_RelevanceProfileSummary(SitesMixin, TestCase):
    first_ids = SUMMARY_IDS

    def test_the_header_says_whether_a_profile_learned_anything_and_where_its_rebuilds_stand(self):
        user, site = self.solo["archive"]
        stories = [self.story(site, "Ferry %s" % number) for number in range(2)]

        def header():
            answer = self.summary(user, scope="personal")
            self.assertEqual((answer["code"], answer["scope"]), (1, "personal"), answer)
            return answer

        self.assertEqual(
            {k: v for k, v in header().items() if k in ("exists", "learned", "state", "presses")},
            {"exists": False, "learned": False, "state": None, "presses": 0},
        )
        self.pressed(user, stories[0], 1)
        pressed = header()
        self.assertEqual(
            (pressed["exists"], pressed["learned"], pressed["state"], pressed["presses"]),
            (True, False, None, 1),
        )
        self.signal_document(user, SCOPE_PERSONAL, user, stories[1].story_hash, kind="read")
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        built = header()
        self.assertEqual(
            {
                k: built[k]
                for k in ("learned", "revision", "state", "failure", "rebuilding", "examples", "totals")
            },
            {
                "learned": True,
                "revision": 1,
                "state": "built",
                "failure": None,
                "rebuilding": False,
                "examples": {"total": 2, "more": 1, "read": 1},
                "totals": {"stories_read": 1, "saves_and_shares": 0, "presses": 1, "people": 1},
            },
        )
        self.assertTrue(built["built_date"].endswith("Z"))

        profiles = MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL)
        profiles.update(set__state="building", set__state_date=datetime.datetime.utcnow())
        self.assertEqual((header()["state"], header()["rebuilding"]), ("building", True))
        # apps/relevance/test_learned_sites.py: a rebuild whose worker stopped reads as failed once its lease is over.
        profiles.update(
            set__state_date=datetime.datetime.utcnow()
            - datetime.timedelta(seconds=builder.LEASE_SECONDS + 60)
        )
        stopped = header()
        self.assertEqual(
            (stopped["state"], stopped["failure"], stopped["rebuilding"]), ("failed", builder.STOPPED, False)
        )
        self.assertEqual(self.summary(user, scope="team")["reason"], "no_team")


class Test_RelevanceMeasureLearned(SitesMixin, TestCase):
    first_ids = MEASURE_IDS

    def test_the_measure_prints_why_and_the_sites_as_the_endpoints_answer_them_and_writes_nothing(self):
        user, site = self.solo["archive"]
        stories = [self.story(site, "Harbor %s" % number) for number in range(6)]
        self.train_site(user, site, 1)
        self.save(user, stories[1])
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)

        def measured(*options):
            output = io.StringIO()
            call_command("relevance_measure", user.username, *options, stdout=output)
            return output.getvalue()

        with self.mongo_calls() as calls, self.redis_commands() as commands:
            why = measured("--why", stories[0].story_hash)
            sites = measured("--sites")

        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
        self.assertEqual([command for command in commands if command[0].upper() not in REDIS_READS], [])

        def endpoint(answer):
            return {k: v for k, v in answer.items() if k not in ANSWER_EXTRAS}

        self.assertEqual(json.loads(why), endpoint(self.why(user, stories[0])))
        decoder = json.JSONDecoder()
        printed, text = [], sites.split("\n", 1)[1]
        while text.strip():
            answer, end = decoder.raw_decode(text.strip())
            printed.append(answer)
            text = text.strip()[end:]
        self.assertTrue(sites.startswith("personal profile\n"))
        self.assertEqual(
            printed,
            [
                endpoint(self.summary(user, scope="personal")),
                endpoint(self.sites(user, scope="personal")),
            ],
        )
