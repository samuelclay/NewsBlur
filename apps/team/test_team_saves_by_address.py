"""A save made from outside the reader, by IFTTT's save action (apps/oauth/views.py api_save_new_story) or the
bookmarklet (apps/api/views.py save_story), names a story by its address. On a team site the person sees, when the
site holds a stored story at that address, it is saved for the team the way the reader saves it (apps/team/saves.py),
naming who saved it, counted, told to teammates and noted for relevance. Anywhere else it is the person's own, as it
has always been, and an account on no team runs exactly the commands it ran before.

Ways this can fail, listed before the code:
- a teammate's save of a team story by address stays on their own account, so nobody else sees it;
- the team's save names nobody, or the wrong teammate, as its saver;
- the counts of the next feed list are kept from before the save, for the saver or another teammate;
- teammates are not told, or relevance is told of a story that is not the one saved;
- an address that is no stored story of the site, a site of the person's own, a team site in a folder they can't see,
  or an account on no team is saved for a team;
- a save by address replaces the tags, notes or highlights of a story the team saved already in a way the same path
  doesn't treat the person's own save;
- the bookmarklet's save by token, with nobody signed in, names no saver;
- an account on no team pays more on either path."""

import contextlib
import datetime
import json as stdlib_json
import os
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from mongoengine.queryset import NotUniqueError

from apps.api import views as api_views
from apps.oauth import views as oauth_views
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.team import saves
from apps.team.saves import SavedStories
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_team_extras_cost import ExtrasRecordingMixin
from apps.team.test_team_saves import EVERYONE, TeamSavesMixin
from utils import json_functions as json

# apps/team/test_team_saves_by_address.py: what IFTTT's and the bookmarklet's saves ran for an account on no team, on
# the commit before such a save on a team site became the team's (Test_SavesByAddressCostOnNoTeam). Written by running
# that test with RECORD_SAVES_BY_ADDRESS_COMMANDS=1 on that commit.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_saves_by_address_commands.json")
# apps/team/test_team_saves_by_address.py: a query of the team's sites, which no account on no team makes on these paths.
TEAM_SITE_QUERY = 'FROM "team_teamfeed"'
PLANS = ("free", "premium", "archive", "pro")


class Test_SavesByAddressCostOnNoTeam(ExtrasRecordingMixin, TestCase):
    """IFTTT's and the bookmarklet's saves are made by accounts on no team almost every time. A free, Premium or
    Premium Archive account on no team runs exactly the SQL queries, Redis commands and Mongo commands it ran on the
    commit before a save by address on a team site became the team's, with the same response keys, and a Premium Pro
    account the same with exactly one seat lookup in each request, whether or not the request tells relevance of a new
    save, which shares the lookup."""

    first_ids = (("auth_user", 931600), ("feeds", 993001600), ("team_team", 931600))

    def setUp(self):
        super().setUp()
        self.accounts = {}
        # apps/team/test_team_saves_by_address.py: a save of an address on no site is kept under no site, so the saves
        # these accounts made go by account.
        self.addCleanup(lambda: MStarredStory.objects(user_id__in=self.account_ids()).delete())
        for plan in PLANS:
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            # apps/team/test_team_saves_by_address.py: the bookmarklet names the account by its token in the address
            # it posts to, which goes into a query, so each account's is written out.
            Profile.objects.filter(user=user).update(secret_token="token%s" % plan)
            near = self.site("near-%s" % plan)
            self.own_folders(user, [near.pk])
            stored = self.story(near, "Harbor fair", days_ago=1)
            self.accounts[plan] = (user, near, stored)

    def account_ids(self):
        return [user.pk for user, _, _ in self.accounts.values()]

    def steps(self, plan):
        """(name, request) of each step, each a callable answering the response, made in turn on one account."""
        user, near, stored = self.accounts[plan]
        signed_in = self.client_for(User.objects.get(pk=user.pk))
        signed_out = Client(HTTP_USER_AGENT="Mozilla/5.0")
        address = "https://near-%s.example/%%s" % plan
        ifttt = {"story_title": "Tide", "story_content": "<p>High</p>"}
        page = {"title": "Ferry", "content": "<p>On time</p>", "feed_id": near.pk}

        def ifttt_save(story_url):
            return signed_in.post(
                "/oauth/actions/save-story",
                data=stdlib_json.dumps({"actionFields": dict(ifttt, story_url=story_url)}),
                content_type="application/json",
            )

        return (
            ("IFTTT save", lambda: ifttt_save(address % "tide")),
            ("IFTTT save again", lambda: ifttt_save(address % "tide")),
            ("IFTTT save of a stored story", lambda: ifttt_save(stored.story_permalink)),
            ("IFTTT save on no site", lambda: ifttt_save("https://elsewhere.example/tide")),
            (
                "bookmarklet save",
                lambda: signed_in.post(
                    "/api/save_story", dict(page, story_url=address % "ferry", user_tags=["harbor"])
                ),
            ),
            (
                "bookmarklet save again",
                lambda: signed_in.post(
                    "/api/save_story",
                    dict(page, story_url=address % "ferry", user_tags=["harbor", "boats"], user_notes="Late"),
                ),
            ),
            (
                "bookmarklet save of a stored story",
                lambda: signed_in.post("/api/save_story", dict(page, story_url=stored.story_permalink)),
            ),
            (
                "bookmarklet save by token",
                lambda: signed_out.post(
                    "/api/save_story/token%s" % plan, dict(page, story_url=address % "pier")
                ),
            ),
        )

    def recordings(self, plan):
        recorded = {}
        _, near, _ = self.accounts[plan]
        sites = {"https://near-%s.example/" % plan: near}

        def feed_from_url(url, *args, **kwargs):
            return next((feed for prefix, feed in sites.items() if url.startswith(prefix)), None)

        with patch.object(Feed, "get_feed_from_url", side_effect=feed_from_url):
            for name, step in self.steps(plan):
                sql, commands, mongo_commands, response = self.record_commands(step)
                answer = stdlib_json.loads(response.content)
                recorded[name] = (sql, commands, mongo_commands, [response.status_code, sorted(answer)])
        return recorded

    def test_an_account_on_no_team_saves_by_address_with_the_commands_it_ran_before(self):
        recorded = {plan: self.recordings(plan) for plan in PLANS}
        if os.environ.get("RECORD_SAVES_BY_ADDRESS_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in PLANS:
            for name, (sql, commands, mongo_commands, answer) in recorded[plan].items():
                with self.subTest(account=plan, step=name):
                    before_sql, before_commands, before_mongo, before_answer = before[plan][name]
                    self.assertEqual([query for query in sql if TEAM_SITE_QUERY in query], [])
                    # apps/team/test_team_saves_by_address.py: a Pro account's request made its seat lookup only when
                    # it told relevance of a new save, and now makes it in every one, which telling relevance shares.
                    if plan == "pro":
                        self.assertEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                        sql = [query for query in sql if SEAT_QUERY not in query]
                        before_sql = [query for query in before_sql if SEAT_QUERY not in query]
                    self.assertEqual(sorted(sql), sorted(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(answer, before_answer)


class SavesByAddressMixin(TeamSavesMixin):
    """apps/team/test_team_saves_by_address.py: Harbor Dispatch as TeamSavesMixin has it, in this file's block of ids:
    City Hall (city) and harbor seen by everyone, Competitors (rival) by marta and the owner. rosa files column of her
    own, and solo, a Premium Pro account on no team, files solo-site. Each address of a site's host is found as that
    site, as Feed.get_feed_from_url finds a site, and what relevance is told by each path is kept."""

    first_ids = (("auth_user", 931300), ("feeds", 993001300), ("team_team", 931300))

    def setUp(self):
        super().setUp()
        self.column, self.solo_site = self.site("column"), self.site("solo-site")
        self.own_folders(self.rosa, [self.column.pk])
        self.own_folders(self.solo, [self.solo_site.pk])
        sites = {
            "https://%s.example/" % feed.feed_title: feed
            for feed in (self.city, self.harbor, self.rival, self.column, self.solo_site)
        }
        self.patch(
            Feed,
            "get_feed_from_url",
            side_effect=lambda url, *args, **kwargs: next(
                (feed for prefix, feed in sites.items() if url.startswith(prefix)), None
            ),
        )
        self.ifttt_noted = self.patch(oauth_views, "note_saves_and_shares")
        self.bookmarklet_noted = self.patch(api_views, "note_saves_and_shares")

    def ifttt_save(self, user, story_url, user_tags=""):
        data = self.ifttt(
            user,
            "actions/save-story",
            actionFields={
                "story_url": story_url,
                "story_title": "Saved by IFTTT",
                "story_content": "<p>Saved by IFTTT</p>",
                "user_tags": user_tags,
            },
        )
        return data[0]["id"]

    def bookmarklet_save(self, user, feed, story_url, by_token=False, **data):
        """The bookmarklet's save, from a signed in page, or by_token from a page where nobody is signed in."""
        page = dict(
            title="Saved by the bookmarklet",
            content="<p>Page</p>",
            feed_id=feed.pk,
            story_url=story_url,
            **data,
        )
        if by_token:
            token = Profile.objects.get(user=user).secret_token
            response = Client(HTTP_USER_AGENT="Mozilla/5.0").post("/api/save_story/%s" % token, page)
        else:
            response = self.client_for(user).post("/api/save_story", page)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def saved_by_address(self, user, feed, address, **fields):
        """A save of the person's own of a page, kept under its address as a save by address keeps it."""
        return MStarredStory.objects.create(
            user_id=user.pk,
            story_feed_id=feed.pk,
            story_guid=address,
            story_permalink=address,
            story_title="Saved by address",
            story_date=datetime.datetime.now(),
            starred_date=datetime.datetime.now(),
            **fields,
        )

    def by_address_saves(self, address):
        return MStarredStory.objects(story_guid=address, user_id__ne=0)

    def by_address(self, address):
        """(account, team, saved by, tags, notes) of each save kept under an address."""
        return sorted(
            (save.user_id, save.team_id, save.saved_by, sorted(save.user_tags or []), save.user_notes)
            for save in self.by_address_saves(address)
        )

    def dated_story(self, feed, title, guid, days_ago):
        story = self.story_with_guid(feed, title, guid)
        story_date = datetime.datetime.now() - datetime.timedelta(days=days_ago)
        MStory.objects(story_hash=story.story_hash).update(set__story_date=story_date)
        story.story_date = story_date
        return story

    @contextlib.contextmanager
    def saved_by_tomas_meanwhile(self, **fields):
        """Between a save's look for the team's save of its story and its insert, tomas saves the story for the
        team."""
        save_to_team = SavedStories.save_to_team

        def tomas_saves_it_meanwhile(saved_stories, story):
            found = save_to_team(saved_stories, story)
            MStarredStory.objects.create(
                user_id=self.owner.pk,
                team_id=self.team.pk,
                saved_by=self.tomas.pk,
                story_feed_id=story.story_feed_id,
                story_guid=story.story_guid,
                story_title=story.story_title,
                story_date=story.story_date,
                starred_date=datetime.datetime.now(),
                **fields,
            )
            return found

        with patch.object(SavedStories, "save_to_team", autospec=True, side_effect=tomas_saves_it_meanwhile):
            yield

    def listed_with_savers(self, user):
        return sorted(
            (story["story_title"], (story.get("team_saved_by") or {}).get("username"))
            for story in self.reader_get(user, "starred_stories")["stories"]
        )


class Test_TeamSavesByAddress(SavesByAddressMixin, TestCase):
    def test_a_teammates_save_by_ifttt_or_the_bookmarklet_of_a_team_story_is_the_teams_on_every_next_feed_list(
        self,
    ):
        fair = self.story(self.harbor, "Harbor fair")
        tour = self.story_with_guid(self.city, "City tour", "https://city.example/tour")
        # apps/team/test_team_saves_by_address.py: marta's counts of the team's saves are kept from this feed list.
        self.assertEqual(self.counts(self.marta), (0, {}, {}, 0))
        self.messages.clear()

        # apps/team/test_team_saves_by_address.py: rosa's IFTTT applet names Harbor fair by its permalink, and tomas
        # saves City tour by its guid from a page where nobody is signed in.
        saved_id = self.ifttt_save(self.rosa, fair.story_permalink, user_tags="port, harbor")
        answer = self.bookmarklet_save(
            self.tomas, self.city, "https://city.example/tour", by_token=True, user_tags=["council"]
        )

        self.assertEqual(
            self.held_by_hash(fair),
            [(self.owner.pk, self.team.pk, self.rosa.pk, ["harbor", "port"], None, [])],
        )
        self.assertEqual(
            self.held_by_hash(tour), [(self.owner.pk, self.team.pk, self.tomas.pk, ["council"], None, [])]
        )
        team_saves = MStarredStory.objects(user_id=self.owner.pk, team_id=self.team.pk)
        self.assertEqual(str(saved_id), str(team_saves.get(story_hash=fair.story_hash).id))
        self.assertEqual(answer["code"], 1)
        self.assertEqual(MStarredStory.objects(user_id__in=[self.rosa.pk, self.tomas.pk]).count(), 0)
        self.assertEqual(self.told("story:starred:%s" % fair.story_hash), EVERYONE)
        self.assertEqual(self.told("story:starred:%s" % tour.story_hash), EVERYONE)
        self.assertEqual(
            [(call.args[0].pk, call.args[1]) for call in self.ifttt_noted.call_args_list],
            [(self.rosa.pk, [fair.story_hash])],
        )
        self.assertEqual(
            [(call.args[0].pk, call.args[1]) for call in self.bookmarklet_noted.call_args_list],
            [(self.tomas.pk, [tour.story_hash])],
        )
        for user in (self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(
                    self.counts(user),
                    (2, {"port": 1, "harbor": 1, "council": 1}, {self.harbor.pk: 1, self.city.pk: 1}, 0),
                )
                self.assertEqual(
                    self.listed_with_savers(user), [("City tour", "tomas"), ("Harbor fair", "rosa")]
                )

    def test_a_save_by_address_of_a_story_the_team_saved_keeps_it_as_each_path_keeps_a_save_of_ones_own(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.tomas, fair, user_tags=["port"], highlights=["fair"], user_notes="First")

        # apps/team/test_team_saves_by_address.py: IFTTT saves a story already saved as it is, and the bookmarklet
        # gives it its tags and notes and keeps its highlights.
        saved_id = self.ifttt_save(self.rosa, fair.story_permalink, user_tags="other")
        self.assertIsNone(saved_id)
        self.assertEqual(
            self.held_by_hash(fair),
            [(self.owner.pk, self.team.pk, self.tomas.pk, ["port"], "First", ["fair"])],
        )
        answer = self.bookmarklet_save(
            self.rosa, self.harbor, fair.story_permalink, user_tags=["harbor"], user_notes="Updated"
        )

        self.assertEqual(answer["code"], 1)
        self.assertEqual(
            self.held_by_hash(fair),
            [(self.owner.pk, self.team.pk, self.tomas.pk, ["harbor"], "Updated", ["fair"])],
        )
        self.assertEqual(self.counts(self.marta), (1, {"harbor": 1}, {self.harbor.pk: 1}, 1))
        self.ifttt_noted.assert_not_called()
        self.bookmarklet_noted.assert_not_called()

    def test_a_save_by_address_anywhere_but_a_stored_story_of_a_team_site_the_person_sees_is_their_own(self):
        note = self.story(self.column, "Column note")
        scoop = self.story(self.rival, "Rival scoop")
        walk = self.story_with_guid(self.harbor, "Harbor walk", "https://harbor.example/walk")
        self.own_save(self.rosa, walk)
        solo_story = self.story(self.solo_site, "Solo story")

        self.ifttt_save(self.rosa, note.story_permalink)
        self.bookmarklet_save(self.rosa, self.harbor, "https://harbor.example/not-stored")
        self.ifttt_save(self.rosa, scoop.story_permalink)
        self.bookmarklet_save(self.rosa, self.harbor, "https://harbor.example/walk", user_tags=["mine"])
        self.ifttt_save(self.solo, solo_story.story_permalink)
        # apps/team/test_team_saves_by_address.py: marta sees Competitors, so the same address is the team's for her.
        self.ifttt_save(self.marta, scoop.story_permalink)

        self.assertEqual(
            sorted(
                (save.user_id, save.story_feed_id, save.team_id)
                for save in MStarredStory.objects(user_id__in=[self.rosa.pk, self.solo.pk, self.owner.pk])
            ),
            sorted(
                [
                    (self.rosa.pk, self.column.pk, None),
                    (self.rosa.pk, self.harbor.pk, None),
                    (self.rosa.pk, self.rival.pk, None),
                    (self.rosa.pk, self.harbor.pk, None),
                    (self.solo.pk, self.solo_site.pk, None),
                    (self.owner.pk, self.rival.pk, self.team.pk),
                ]
            ),
        )
        self.assertEqual(self.held_by_hash(walk), [(self.rosa.pk, None, None, ["mine"], None, [])])
        self.assertEqual(
            self.held_by_hash(scoop), [(self.owner.pk, self.team.pk, self.marta.pk, [], None, [])]
        )

    def test_a_repeat_save_of_an_address_the_person_saved_on_their_own_stays_theirs(self):
        # apps/team/test_team_saves_by_address.py: harbor stores the walk under a guid that is not its address, and
        # rosa and the owner each saved its address on their own before, the way a save by address keeps it.
        walk = self.story_with_guid(self.harbor, "Harbor walk", "harbor-42")
        address = walk.story_permalink
        for user, tags in ((self.rosa, ["mine"]), (self.owner, ["desk"])):
            self.saved_by_address(user, self.harbor, address, user_tags=tags, user_notes="Before")
        self.messages.clear()

        answer = self.bookmarklet_save(
            self.rosa, self.harbor, address, user_tags=["harbor"], user_notes="Again"
        )
        self.ifttt_save(self.rosa, address, user_tags="later")
        self.bookmarklet_save(
            self.owner, self.harbor, address, user_tags=["desk", "walk"], user_notes="Owner"
        )

        self.assertTrue(answer["message"].startswith("Updating saved story from site"), answer)
        self.assertEqual(
            self.by_address(address),
            [
                (self.owner.pk, None, None, ["desk", "walk"], "Owner"),
                (self.rosa.pk, None, None, ["harbor"], "Again"),
            ],
        )
        self.assertEqual(self.held_by_hash(walk), [])
        self.assertEqual(self.told("story:starred:%s" % walk.story_hash), set())

        # apps/team/test_team_saves_by_address.py: tomas has no save of the address, so his is the team's, beside the
        # owner's own.
        self.bookmarklet_save(self.tomas, self.harbor, address, user_tags=["port"])

        self.assertEqual(
            self.held_by_hash(walk), [(self.owner.pk, self.team.pk, self.tomas.pk, ["port"], None, [])]
        )
        self.assertEqual(len(self.by_address(address)), 2)

    def test_a_save_by_address_meeting_a_team_save_made_a_moment_before_keeps_what_its_path_keeps(self):
        fair, tour, dredging = (
            self.story(self.harbor, title) for title in ("Harbor fair", "Harbor tour", "Harbor dredging")
        )
        self.messages.clear()

        with self.saved_by_tomas_meanwhile(user_tags=["tomas"], user_notes="Tomas", highlights=["fair"]):
            self.assertIsNone(self.ifttt_save(self.rosa, fair.story_permalink, user_tags="rosa"))
        with self.saved_by_tomas_meanwhile(user_tags=["tomas"], highlights=["tour"]):
            tour_answer = self.bookmarklet_save(
                self.rosa, self.harbor, tour.story_permalink, user_tags=["rosa"], user_notes="Rosa"
            )
        with self.saved_by_tomas_meanwhile(user_tags=["tomas"], highlights=["dredging"]):
            self.bookmarklet_save(self.rosa, self.harbor, dredging.story_permalink, user_tags=["rosa"])

        self.assertEqual(tour_answer["code"], 1)
        self.assertEqual(
            [self.held_by_hash(story) for story in (fair, tour, dredging)],
            [
                [(self.owner.pk, self.team.pk, self.tomas.pk, ["tomas"], "Tomas", ["fair"])],
                [(self.owner.pk, self.team.pk, self.tomas.pk, ["rosa"], "Rosa", ["tour"])],
                [(self.owner.pk, self.team.pk, self.tomas.pk, ["rosa"], None, ["dredging"])],
            ],
        )
        # apps/team/test_team_saves_by_address.py: the request that made each save told everyone; rosa's tells
        # nobody again.
        self.assertEqual(
            [self.told("story:starred:%s" % story.story_hash) for story in (fair, tour, dredging)],
            [set(), set(), set()],
        )
        self.ifttt_noted.assert_not_called()
        self.bookmarklet_noted.assert_not_called()

    def test_a_story_sharing_the_hash_of_an_address_but_not_its_guid_is_not_the_story_at_the_address(self):
        walk = self.story_with_guid(self.harbor, "Harbor walk", "https://harbor.example/walk")
        run = self.story_with_guid(self.harbor, "Harbor run", "harbor-77")
        feed_guid_hash_unsaved = MStory.feed_guid_hash_unsaved

        def sharing_the_walks_hash(feed_id, guid):
            if guid == run.story_permalink:
                return walk.story_hash
            return feed_guid_hash_unsaved(feed_id, guid)

        with patch.object(MStory, "feed_guid_hash_unsaved", side_effect=sharing_the_walks_hash):
            self.bookmarklet_save(self.rosa, self.harbor, run.story_permalink, user_tags=["run"])

        self.assertEqual(self.held_by_hash(walk), [])
        self.assertEqual(
            self.held_by_hash(run), [(self.owner.pk, self.team.pk, self.rosa.pk, ["run"], None, [])]
        )

    def test_ifttt_answers_with_an_error_when_the_teams_save_could_not_be_made(self):
        fair = self.story(self.harbor, "Harbor fair")

        with patch.object(MStarredStory, "save", side_effect=NotUniqueError("taken")):
            response = self.client_for(self.rosa).post(
                "/oauth/actions/save-story",
                data=json.encode(
                    {
                        "actionFields": {
                            "story_url": fair.story_permalink,
                            "story_title": "Saved by IFTTT",
                            "story_content": "<p>Saved by IFTTT</p>",
                        }
                    }
                ),
                content_type="application/json",
            )

        answer = json.decode(response.content)
        self.assertEqual(
            (answer.get("errors"), answer.get("data")), ([{"message": "Could not save story."}], None)
        )
        self.assertEqual(self.held_by_hash(fair), [])
        self.ifttt_noted.assert_not_called()


class Test_TeamSavesByAddressLookup(SavesByAddressMixin, ExtrasRecordingMixin, TestCase):
    first_ids = (("auth_user", 931700), ("feeds", 993001700), ("team_team", 931700))

    def test_a_story_is_found_by_its_permalink_among_the_sites_newest_stories_only(self):
        self.patch(saves, "ADDRESS_LOOKUP_STORIES", new=3)
        archived = self.dated_story(self.harbor, "Harbor archive", "harbor-1", days_ago=10)
        recent = [
            self.dated_story(
                self.harbor, "Harbor recent %s" % number, "harbor-%s" % (number + 1), days_ago=number
            )
            for number in range(1, 4)
        ]

        # apps/team/test_team_saves_by_address.py: an address that is no stored story reads the story at its hash and
        # the site's three newest stories, and no more.
        _, _, mongo_commands, _ = self.record_commands(
            lambda: self.bookmarklet_save(self.rosa, self.harbor, "https://harbor.example/not-stored")
        )
        story_finds = [
            command[1]
            for command in map(stdlib_json.loads, mongo_commands)
            if command[0] == "find" and command[1]["find"] == "stories"
        ]
        self.assertEqual(
            [(sorted(find["filter"]), find.get("limit")) for find in story_finds],
            [(["story_hash"], 1), (["story_feed_id"], 3)],
        )

        self.bookmarklet_save(self.rosa, self.harbor, recent[2].story_permalink, user_tags=["recent"])
        self.bookmarklet_save(self.rosa, self.harbor, archived.story_permalink, user_tags=["old"])

        self.assertEqual(
            self.held_by_hash(recent[2]), [(self.owner.pk, self.team.pk, self.rosa.pk, ["recent"], None, [])]
        )
        self.assertEqual(self.held_by_hash(archived), [])
        self.assertEqual(
            [(save.user_id, save.team_id) for save in self.by_address_saves(archived.story_permalink)],
            [(self.rosa.pk, None)],
        )
