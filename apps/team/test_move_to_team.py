"""Move to team (apps/team/move_to_team.py, apps/team/views.py move_to_team_preview and move_to_team): the owner or a
manager gives the team one of their own folders or sites. It leaves their own folders for a team folder with the same
sites, what each site's state was goes to the team as the site's owner holds it, newsletters, briefings and private
branches stay theirs, and the preview says all of that before anything moves.

Ways this can fail, listed before the code:
- a member, a lapsed team or someone on no team moves something;
- the team's tree loses the folders inside the moved one, or the mover's own list keeps the moved folder;
- the owner's read state, counts or training on the moved sites change;
- folder training, folder auto mark read or the folder icon stay on the old path, where nothing reads them;
- a manager's site the owner didn't follow loses its read state, manual unreads, training, prompts, title, mute, auto
  mark read or icon on the way, or the owner's older reads of it are overwritten;
- the manager's own notifications of a moved site, its setting and those of their training, go to the owner;
- a manager's moved site stays in another of their own folders with no subscription behind it;
- a manager's site the owner already follows overwrites the owner's read state or training;
- a newsletter, briefing or private branch reaches the team, or a folder holding only those is lost;
- a site the team folder already holds is added twice, or a folder inside the moved one is made twice;
- a new team folder takes a title a folder beside it has;
- the wrong people are told to reload;
- the preview writes something;
- a crash after the commit loses the read state still to move, or finishing it again undoes what moved;
- a manager moves a site into a team folder that isn't shared with them, and loses it from their feed list;
- a manager's folder inside the moved one joins a team folder of its title that isn't shared with them;
- a finish that runs late hands a site's state to an owner who no longer holds it for the team;
- a retry after the training moved leaves the site untrained, so its recounts ignore the training;
- a story marked read while the finish hands the read state over is lost;
- a site read on every try of its handover keeps the team row locked, or its read state is lost, handed over twice
  or shows unread until a later finish."""

import datetime
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from apps.analyzer.models import MClassifierAuthor, MClassifierPrompt, MClassifierTitle
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.reader.models import (
    MCustomFeedIcon,
    MFolderAutoMarkRead,
    MFolderIcon,
    RUserUnreadStory,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.relevance.models import (
    RELEVANCE_ACCOUNTS_KEY,
    SCOPE_PERSONAL,
    add_relevance_account,
    scores_key,
    team_scope,
)
from apps.rss_feeds.models import Feed
from apps.team import move_to_team
from apps.team.models import TeamFeed, TeamFolder, TeamMove
from apps.team.tasks import FinishTeamMove, FinishTeamMoves
from apps.team.test_folder_callers import FIRST_USER_ID
from apps.team.test_folder_edits import ROOT, TeamFolderEditsMixin
from utils import json_functions as json


class MoveToTeamMixin(TeamFolderEditsMixin):
    """apps/team/test_move_to_team.py: Harbor Dispatch as TeamFolderEditsMixin makes it: owner, marta the manager, rosa
    and tomas the members, City Hall (city) and harbor in the team's top level folder, and the owner's own Desk
    (weather)."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_move_documents)

    def delete_move_documents(self):
        user_ids = list(User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", flat=True))
        for document in (MClassifierAuthor, MUserFeedNotification, MCustomFeedIcon, MFolderIcon):
            document.objects(user_id__in=user_ids).delete()

    def preview(self, user, **data):
        return self.get(user, "folders/move_to_team_preview", team_id=self.team.pk, **self.encoded(data))

    def move(self, user, **data):
        return self.post(user, "folders/move_to_team", team_id=self.team.pk, **self.encoded(data))

    def encoded(self, data):
        if "folder_path" in data:
            data["folder_path"] = json.encode(data["folder_path"])
        return data

    def previewed_sites(self, preview):
        return {site["feed_title"]: site for site in preview["sites"]}

    def read(self, key):
        return {member.decode() if isinstance(member, bytes) else member for member in self.r.smembers(key)}

    def manual_unreads(self, key):
        return {
            member.decode() if isinstance(member, bytes) else member for member in self.r.zrange(key, 0, -1)
        }

    def hashes(self, feed, *names):
        return ["%s:%s" % (feed.pk, name) for name in names]

    def everything(self):
        """Everything a Move to team writes, for checking that nothing was."""
        return (
            self.folder_state(),
            dict(UserSubscriptionFolders.objects.values_list("user__username", "folders")),
            sorted(
                UserSubscription.objects.values_list(
                    "pk", "user_id", "feed_id", "active", "needs_unread_recalc"
                )
            ),
            TeamMove.objects.count(),
        )


class Test_MoveToTeamRoles(MoveToTeamMixin, TestCase):
    def test_a_former_teammate_a_lapsed_team_and_someone_on_no_team_move_nothing(self):
        # apps/team/test_move_to_team.py: flat-team principle — any active teammate can Move to team even when
        # legacy members_edit_folders is False; former teammates, outsiders and lapsed teams move nothing.
        self.stop_member_folder_edits()
        nieman = self.site("nieman")
        self.own_folders(self.rosa, [{"Reading": [nieman.pk]}])
        self.own_folders(self.marta, [{"Reading": [nieman.pk]}])
        self.own_folders(self.tomas, [{"Reading": [nieman.pk]}])
        self.leave(self.tomas)
        outsider = self.reader("outsider")
        self.own_folders(outsider, [{"Reading": [nieman.pk]}])
        self.reloaded()
        before = self.everything()

        for user in (self.tomas, outsider):
            for data in (dict(folder_path=["Reading"]), dict(feed_id=nieman.pk)):
                with self.subTest(user=user.username, data=data):
                    self.assertEqual(self.preview(user, **dict(data))["reason"], "not_found")
                    self.assertEqual(self.move(user, **dict(data))["reason"], "not_found")
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())

        self.assertEqual(self.preview(self.rosa, folder_path=["Reading"])["code"], 1)
        self.assertEqual(self.move(self.rosa, folder_path=["Reading"])["code"], 1)
        self.assertEqual(self.team_feed_ids(self.folder("Reading")), [nieman.pk])

        self.lapse(self.owner)
        before = self.everything()
        for user, folder_path in ((self.owner, ["Desk"]), (self.marta, ["Reading"])):
            with self.subTest(lapsed_user=user.username):
                self.assertEqual(self.preview(user, folder_path=folder_path)["reason"], "team_inactive")
                self.assertEqual(self.move(user, folder_path=folder_path)["reason"], "team_inactive")
        self.assertEqual(self.everything(), before)


class Test_MoveToTeamByTheOwner(MoveToTeamMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.nieman, self.poynter, self.ledger = (self.site(name) for name in ("nieman", "poynter", "ledger"))
        self.own_folders(
            self.owner,
            [
                {"Desk": [self.weather.pk]},
                {"Reading": [self.nieman.pk, self.poynter.pk, {"Long reads": [self.ledger.pk]}]},
            ],
        )

    def owners_sites(self):
        return list(
            UserSubscription.objects.filter(user=self.owner)
            .order_by("pk")
            .values("pk", "feed_id", "active", "unread_count_neutral", "user_title", "needs_unread_recalc")
        )

    def test_the_owners_folder_and_the_folder_inside_it_become_the_teams_with_the_owners_state(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.nieman).update(
            unread_count_neutral=4, user_title="Nieman Lab"
        )
        read_key = "RS:%s:%s" % (self.owner.pk, self.nieman.pk)
        self.r.sadd(read_key, *self.hashes(self.nieman, "read"))
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.poynter.pk, social_user_id=0, title="ethics", score=1
        )
        sites_before = self.owners_sites()

        response = self.move(self.owner, folder_path=["Reading"])

        self.assertEqual(response["code"], 1)
        # apps/team/test_move_to_team.py: before any teammate's feed list, which counts the owner's team sites again
        # (apps/reader/views.py load_feeds_flat).
        self.assertEqual(self.owners_sites(), sites_before)
        team_tree = [
            self.harbor.pk,
            {"City Hall": [self.city.pk]},
            {"Reading": [self.nieman.pk, self.poynter.pk, {"Long reads": [self.ledger.pk]}]},
        ]
        self.assertEqual(response["folders"], [{"Desk": [self.weather.pk]}, {ROOT: team_tree}])
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk]}])
        listed = {" - ".join(folder["path"]) for folder in response["team_folder_listing"]["folders"]}
        self.assertEqual(listed, {"", "City Hall", "Reading", "Reading - Long reads"})
        self.assertEqual(
            self.team_paths(self.rosa),
            {
                ROOT: [self.harbor.pk],
                ROOT + " - City Hall": [self.city.pk],
                ROOT + " - Reading": [self.nieman.pk, self.poynter.pk],
                ROOT + " - Reading - Long reads": [self.ledger.pk],
            },
        )
        self.assertEqual(self.read(read_key), set(self.hashes(self.nieman, "read")))
        self.assertEqual(
            list(MClassifierTitle.objects(feed_id=self.poynter.pk).scalar("user_id")), [self.owner.pk]
        )
        self.assertEqual(
            self.activities("moved_to_team"),
            [
                (
                    "owner",
                    "moved_to_team",
                    {
                        "kind": "folder",
                        "folder_id": self.folder("Reading").pk,
                        "folder_path": ["Reading"],
                        "joined": False,
                        "site_count": 3,
                    },
                )
            ],
        )

    def test_folder_training_auto_mark_read_and_the_icon_on_the_old_path_apply_on_the_team_path(self):
        self.train_folder(self.owner, "Reading", "budget")
        MFolderAutoMarkRead.objects.create(
            user_id=self.owner.pk, folder_title="Reading", auto_mark_read_days=7
        )
        MFolderIcon.save_folder_icon(self.owner.pk, "Reading", "emoji", icon_data="📚")
        self.story(self.nieman, "Budget talks")
        self.assertEqual(self.recount(self.owner, self.nieman).unread_count_positive, 1)

        self.assertEqual(self.move(self.owner, folder_path=["Reading"])["code"], 1)

        team_path = ROOT + " - Reading"
        self.assertEqual(
            list(MClassifierTitle.objects(user_id=self.owner.pk).scalar("folder_name")), [team_path]
        )
        self.assertEqual(
            list(MFolderAutoMarkRead.objects(user_id=self.owner.pk).scalar("folder_title")), [team_path]
        )
        self.assertEqual(self.recount(self.owner, self.nieman).unread_count_positive, 1)
        self.assertEqual(self.listed(self.rosa)["Reading"]["icon"]["icon_data"], "📚")
        self.assertFalse(TeamMove.objects.exists())


class Test_MoveToTeamByAManager(MoveToTeamMixin, TestCase):
    def test_a_site_the_owner_does_not_follow_becomes_theirs_with_everything_the_manager_kept_for_it(self):
        tips, other = self.site("tips"), self.site("other")
        self.own_folders(self.marta, [{"Tips": [tips.pk, other.pk]}, {"Weekend": [tips.pk]}])
        mute_expires_at = datetime.datetime.now() + datetime.timedelta(days=3)
        UserSubscription.objects.filter(user=self.marta, feed=tips).update(
            user_title="Tip line", active=False, mute_expires_at=mute_expires_at, auto_mark_read_days=3
        )
        tips_row = UserSubscription.objects.get(user=self.marta, feed=tips).pk
        read, manual, owners_old = (self.hashes(tips, name)[0] for name in ("read", "manual", "owners_old"))
        self.r.sadd("RS:%s:%s" % (self.marta.pk, tips.pk), read)
        self.r.sadd("RS:%s" % self.marta.pk, read)
        # apps/team/test_move_to_team.py: the owner followed tips long ago, and read a story marta marked unread.
        self.r.sadd("RS:%s:%s" % (self.owner.pk, tips.pk), owners_old)
        for key in ("uU:%s:%s" % (self.marta.pk, tips.pk), "uU:%s" % self.marta.pk):
            self.r.zadd(key, {manual: time.time(), owners_old: time.time()})
        MClassifierTitle.objects.create(
            user_id=self.marta.pk, feed_id=tips.pk, social_user_id=0, title="harbor", score=1
        )
        MClassifierAuthor.objects.create(
            user_id=self.marta.pk, feed_id=tips.pk, social_user_id=0, author="Ana", score=-1
        )
        prompt = MClassifierPrompt.objects.create(
            user_id=self.marta.pk, feed_id=tips.pk, prompt="about the port", classifier_type="focus"
        )
        MClassifierPrompt.set_cached_scores(self.marta.pk, str(prompt.pk), tips.pk, {read: 1})
        MUserFeedNotification.objects.create(user_id=self.marta.pk, feed_id=tips.pk, is_email=True)
        MUserClassifierNotification.objects.create(
            user_id=self.marta.pk,
            classifier_type="title",
            classifier_value="harbor",
            feed_id=tips.pk,
            is_email=True,
        )
        MCustomFeedIcon.objects.create(
            user_id=self.marta.pk, feed_id=tips.pk, icon_type="emoji", icon_data="⚓"
        )

        preview = self.preview(self.marta, feed_id=tips.pk, to_folder_id=self.city_hall.pk)
        self.assertEqual(
            {key: preview["sites"][0][key] for key in ("action", "keeps", "also_leaves")},
            {"action": "moves", "keeps": "yours", "also_leaves": []},
        )
        self.assertEqual(
            preview["destination"], {"folder_id": self.city_hall.pk, "path": ["City Hall"], "new": False}
        )

        self.assertEqual(self.move(self.marta, feed_id=tips.pk, to_folder_id=self.city_hall.pk)["code"], 1)

        row = UserSubscription.objects.get(user=self.owner, feed=tips)
        self.assertEqual(
            (row.pk, row.user_title, row.active, row.mute_expires_at, row.auto_mark_read_days),
            (tips_row, "Tip line", False, mute_expires_at, 3),
        )
        self.assertFalse(UserSubscription.objects.filter(user=self.marta, feed=tips).exists())
        self.assertEqual(self.own_folders_of(self.marta), [{"Tips": [other.pk]}, {"Weekend": []}])
        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, tips.pk])
        self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, tips.pk)), {read, owners_old})
        self.assertIn(read, self.read("RS:%s" % self.owner.pk))
        self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, tips.pk)), set())
        self.assertNotIn(read, self.read("RS:%s" % self.marta.pk))
        self.assertEqual(self.manual_unreads("uU:%s:%s" % (self.owner.pk, tips.pk)), {manual})
        self.assertEqual(self.manual_unreads("uU:%s" % self.marta.pk), set())
        for document, holder in (
            (MClassifierTitle, self.owner),
            (MClassifierAuthor, self.owner),
            (MClassifierPrompt, self.owner),
            (MCustomFeedIcon, self.owner),
            (MUserFeedNotification, self.marta),
            (MUserClassifierNotification, self.marta),
        ):
            with self.subTest(document=document.__name__):
                self.assertEqual(list(document.objects(feed_id=tips.pk).scalar("user_id")), [holder.pk])
        self.assertEqual(
            MClassifierPrompt.get_cached_scores(self.owner.pk, str(prompt.pk), tips.pk, [read]), {read: 1}
        )
        self.assertFalse(TeamMove.objects.exists())

    def test_a_site_the_owner_follows_keeps_the_owners_state_and_the_managers_training_fills_the_gaps(self):
        courts = self.site("courts")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, courts.pk]}])
        self.own_folders(self.marta, [{"Legal": [courts.pk]}, {"Weekend": [courts.pk]}])
        UserSubscription.objects.filter(user=self.owner, feed=courts).update(user_title="Courts desk")
        owners_read, martas_read = self.hashes(courts, "owners_read", "martas_read")
        self.r.sadd("RS:%s:%s" % (self.owner.pk, courts.pk), owners_read)
        self.r.sadd("RS:%s:%s" % (self.marta.pk, courts.pk), martas_read)
        for user, title, score in (
            (self.owner, "verdict", 1),
            (self.marta, "verdict", -1),
            (self.marta, "appeal", 1),
        ):
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=courts.pk, social_user_id=0, title=title, score=score
            )
        MUserFeedNotification.objects.create(user_id=self.owner.pk, feed_id=courts.pk, is_web=True)
        MUserFeedNotification.objects.create(user_id=self.marta.pk, feed_id=courts.pk, is_email=True)
        owners_row = UserSubscription.objects.get(user=self.owner, feed=courts).pk

        preview = self.preview(self.marta, folder_path=["Legal"], title="Courts")
        self.assertEqual(
            {key: preview["sites"][0][key] for key in ("action", "keeps", "also_leaves")},
            {"action": "moves", "keeps": "teams", "also_leaves": [["Weekend"]]},
        )

        self.assertEqual(self.move(self.marta, folder_path=["Legal"], title="Courts")["code"], 1)

        row = UserSubscription.objects.get(user=self.owner, feed=courts)
        self.assertEqual((row.pk, row.user_title), (owners_row, "Courts desk"))
        self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, courts.pk)), {owners_read})
        # apps/team/test_move_to_team.py: the rule marta's training gave the team names her as who set it, and the
        # owner's own, which the team kept, names nobody.
        self.assertEqual(
            {
                (rule.user_id, rule.title, rule.score, rule.trained_by)
                for rule in MClassifierTitle.objects(feed_id=courts.pk)
            },
            {(self.owner.pk, "verdict", 1, None), (self.owner.pk, "appeal", 1, self.marta.pk)},
        )
        self.assertEqual(
            sorted(
                (setting.user_id, bool(setting.is_web), bool(setting.is_email))
                for setting in MUserFeedNotification.objects(feed_id=courts.pk)
            ),
            sorted([(self.owner.pk, True, False), (self.marta.pk, False, True)]),
        )
        self.assertFalse(UserSubscription.objects.filter(user=self.marta, feed=courts).exists())
        self.assertEqual(self.own_folders_of(self.marta), [{"Weekend": []}])
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk, courts.pk]}])
        self.assertEqual(self.team_feed_ids(self.folder("Courts")), [courts.pk])
        self.assertEqual(Feed.objects.get(pk=courts.pk).num_subscribers, 1)


class Test_MoveToTeamRelevance(MoveToTeamMixin, TestCase):
    # apps/team/test_move_to_team.py: this class's own block of account and site ids.
    first_ids = (("auth_user", 915500), ("feeds", 991005500))

    def setUp(self):
        super().setUp()
        self.relevance = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(self.delete_relevance_accounts)

    def delete_relevance_accounts(self):
        members = [
            member
            for member in self.relevance.zrange(RELEVANCE_ACCOUNTS_KEY, 0, -1)
            if int(member) >= FIRST_USER_ID
        ]
        if members:
            self.relevance.zrem(RELEVANCE_ACCOUNTS_KEY, *members)

    def test_the_training_a_move_hands_to_the_team_forgets_the_relevance_scores_kept_from_training_there(
        self,
    ):
        courts, other = self.site("courts"), self.site("other")
        self.own_folders(self.marta, [{"Legal": [courts.pk]}, other.pk])
        MClassifierTitle.objects.create(
            user_id=self.marta.pk, feed_id=courts.pk, social_user_id=0, title="appeal", score=1
        )
        for account in (self.owner, self.marta):
            add_relevance_account(account.pk)
        story = self.hashes(courts, "verdict")[0]
        # apps/team/test_move_to_team.py: scores kept from training on the site by marta's own profile and by the
        # team's, and one of a site that stays hers.
        martas, teams = (
            scores_key(self.marta.pk, SCOPE_PERSONAL, courts.pk),
            scores_key(self.owner.pk, team_scope(self.team.pk), courts.pk),
        )
        stays = scores_key(self.marta.pk, SCOPE_PERSONAL, other.pk)
        for key, value in ((martas, "2|0.0000|T+title|0"), (teams, "0|0.0000|N|0"), (stays, "0|0.0000|N|0")):
            self.relevance.hset(key, story, value)

        self.assertEqual(self.move(self.marta, folder_path=["Legal"], title="Courts")["code"], 1)

        self.assertEqual(
            [bool(self.relevance.exists(key)) for key in (martas, teams, stays)], [False, False, True]
        )


class Test_MoveToTeamWhatStays(MoveToTeamMixin, TestCase):
    def test_newsletters_briefings_and_private_branches_stay_in_the_movers_folders_and_the_preview_says_why(
        self,
    ):
        nieman, poynter = self.site("nieman"), self.site("poynter")
        newsletter = Feed.objects.create(feed_address="newsletter:owner-letters", feed_title="Letters")
        briefing = Feed.objects.create(
            feed_address="daily-briefing:%s" % self.owner.pk, feed_title="Briefing"
        )
        private = Feed.objects.create(
            feed_address="https://nieman.example/feed.xml?token=owner",
            feed_title="Private",
            branch_from_feed=nieman,
        )
        self.own_folders(
            self.owner,
            [
                {"Desk": [self.weather.pk]},
                {
                    "Reading": [
                        nieman.pk,
                        newsletter.pk,
                        {"Mail": [briefing.pk]},
                        {"Branches": [private.pk, poynter.pk]},
                    ]
                },
            ],
        )

        preview = self.preview(self.owner, folder_path=["Reading"])

        self.assertIsNone(preview["problem"])
        self.assertEqual(
            {
                title: (site["action"], site["reason"])
                for title, site in self.previewed_sites(preview).items()
            },
            {
                "nieman": ("moves", None),
                "Letters": ("stays_private", "newsletter"),
                "Briefing": ("stays_private", "daily_briefing"),
                "Private": ("stays_private", "private_branch"),
                "poynter": ("moves", None),
            },
        )
        self.assertTrue(self.previewed_sites(preview)["Letters"]["message"])
        self.assertEqual(
            [(folder["path"], folder["team_path"], folder["stays"]) for folder in preview["folders"]],
            [
                (["Reading"], ["Reading"], True),
                (["Reading", "Mail"], None, True),
                (["Reading", "Branches"], ["Reading", "Branches"], True),
            ],
        )

        response = self.move(self.owner, folder_path=["Reading"])

        self.assertEqual(response["kept_feed_ids"], [newsletter.pk, briefing.pk, private.pk])
        self.assertEqual(
            self.own_folders_of(self.owner),
            [
                {"Desk": [self.weather.pk]},
                {"Reading": [newsletter.pk, {"Mail": [briefing.pk]}, {"Branches": [private.pk]}]},
            ],
        )
        self.assertEqual(
            self.team_paths(self.rosa),
            {
                ROOT: [self.harbor.pk],
                ROOT + " - City Hall": [self.city.pk],
                ROOT + " - Reading": [nieman.pk],
                ROOT + " - Reading - Branches": [poynter.pk],
            },
        )

        self.assertEqual(self.move(self.owner, folder_path=["Reading", "Mail"])["reason"], "nothing_to_move")
        preview = self.preview(self.owner, feed_id=newsletter.pk)
        self.assertEqual(preview["problem"]["reason"], "newsletter")
        self.assertEqual(self.move(self.owner, feed_id=newsletter.pk)["reason"], "newsletter")
        self.assertFalse(TeamFeed.objects.filter(feed__in=[newsletter, briefing, private]).exists())

    def test_moving_into_a_team_folder_that_holds_a_site_or_a_folder_of_its_title_adds_neither_twice(self):
        nieman, budget = self.site("nieman"), self.site("budget")
        budget_folder = self.team_folder("Budget", parent=self.city_hall)
        self.own_folders(self.owner, [{"Reading": [self.city.pk, nieman.pk, {"budget": [budget.pk]}]}])

        preview = self.preview(self.owner, folder_path=["Reading"], to_folder_id=self.city_hall.pk)

        self.assertEqual(
            {title: site["action"] for title, site in self.previewed_sites(preview).items()},
            {"city": "already_in_folder", "nieman": "moves", "budget": "moves"},
        )
        self.assertEqual(
            [(folder["team_path"], folder["joins"]) for folder in preview["folders"]],
            [(["City Hall"], True), (["City Hall", "Budget"], True)],
        )

        self.assertEqual(
            self.move(self.owner, folder_path=["Reading"], to_folder_id=self.city_hall.pk)["code"], 1
        )

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, nieman.pk])
        self.assertEqual(self.team_feed_ids(budget_folder), [budget.pk])
        self.assertEqual(TeamFolder.objects.filter(team=self.team).count(), 3)
        self.assertEqual(self.own_folders_of(self.owner), [])

    def test_a_new_team_folder_takes_no_title_a_folder_beside_it_has(self):
        nieman, ledger = self.site("nieman"), self.site("ledger")
        self.own_folders(
            self.owner,
            [{"city hall": [nieman.pk]}, {"Reading": [nieman.pk, {"A - B": [ledger.pk]}]}],
        )
        before = self.everything()

        preview = self.preview(self.owner, folder_path=["city hall"])
        self.assertEqual(preview["problem"]["reason"], "folder_title_taken")
        self.assertEqual(self.previewed_sites(preview)["nieman"]["action"], "moves")
        self.assertEqual(self.move(self.owner, folder_path=["city hall"])["reason"], "folder_title_taken")
        refusal = self.move(self.owner, folder_path=["Reading"])
        self.assertEqual(
            (refusal["reason"], refusal["folder_path"]), ("folder_title_dash", ["Reading", "A - B"])
        )
        self.assertEqual(self.everything(), before)

        self.assertEqual(self.move(self.owner, folder_path=["city hall"], title="Desk notes")["code"], 1)
        self.assertEqual(self.team_feed_ids(self.folder("Desk notes")), [nieman.pk])


class Test_MoveToTeamDestination(MoveToTeamMixin, TestCase):
    def test_a_manager_moves_nothing_into_a_team_folder_not_shared_with_them_and_the_owner_can(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        tips, courts = self.site("tips"), self.site("courts")
        self.own_folders(self.marta, [{"Tips": [tips.pk]}, {"Courts": [courts.pk]}])
        self.reloaded()
        before = self.everything()

        preview = self.preview(self.marta, feed_id=tips.pk, to_folder_id=legal.pk)

        self.assertEqual(preview["problem"]["reason"], "folder_not_shared")
        self.assertTrue(preview["problem"]["message"])
        for data in (
            dict(feed_id=tips.pk, to_folder_id=legal.pk),
            dict(feed_id=tips.pk, title="Tips", parent_id=legal.pk),
            dict(folder_path=["Courts"], to_folder_id=legal.pk),
            dict(folder_path=["Courts"], parent_id=legal.pk),
        ):
            with self.subTest(data=data):
                refusal = self.move(self.marta, **data)
                self.assertEqual((refusal["code"], refusal["reason"]), (-1, "folder_not_shared"))
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())

        # apps/team/test_move_to_team.py: the owner is in every folder's audience.
        self.assertEqual(self.move(self.owner, feed_id=self.weather.pk, to_folder_id=legal.pk)["code"], 1)
        self.assertEqual(self.team_feed_ids(legal), [self.weather.pk])

    def test_a_manager_moves_nothing_into_a_folder_they_see_whose_folder_of_the_same_title_they_do_not(self):
        reporting = self.team_folder("Reporting")
        courts_folder = self.team_folder("Courts", parent=reporting, audience=[self.rosa])
        tips, courts = self.site("tips"), self.site("courts")
        self.own_folders(self.marta, [{"Desk": [tips.pk, {"courts": [courts.pk]}]}])
        self.reloaded()
        before = self.everything()
        not_shared = self.preview(self.marta, feed_id=tips.pk, to_folder_id=courts_folder.pk)["problem"]

        preview = self.preview(self.marta, folder_path=["Desk"], to_folder_id=reporting.pk)

        self.assertEqual(
            (preview["problem"]["reason"], preview["problem"]["message"], preview["problem"]["folder_path"]),
            ("folder_not_shared", not_shared["message"], ["Desk", "courts"]),
        )
        refusal = self.move(self.marta, folder_path=["Desk"], to_folder_id=reporting.pk)
        self.assertEqual((refusal["code"], refusal["reason"]), (-1, "folder_not_shared"))
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())

        # apps/team/test_move_to_team.py: the owner is in every folder's audience.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, {"courts": [courts.pk]}]}])
        self.assertEqual(self.move(self.owner, folder_path=["Desk"], to_folder_id=reporting.pk)["code"], 1)
        self.assertEqual(self.team_feed_ids(courts_folder), [courts.pk])


class Test_MoveToTeamWhoIsTold(MoveToTeamMixin, TestCase):
    def test_the_mover_and_everyone_who_sees_the_folder_reload_and_nobody_else(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        desk = self.team_folder("Desk notes", audience=[self.marta, self.rosa])
        tips, courts = self.site("tips"), self.site("courts")
        self.own_folders(self.marta, [{"Tips": [tips.pk]}, {"Courts": [courts.pk]}])
        self.reloaded()

        # apps/team/test_move_to_team.py: Legal is shared with rosa and not with marta, so marta can't move into it.
        self.assertEqual(
            self.move(self.marta, feed_id=tips.pk, to_folder_id=legal.pk)["reason"], "folder_not_shared"
        )
        self.assertEqual(self.reloaded(), set())

        self.assertEqual(self.move(self.marta, feed_id=tips.pk, to_folder_id=desk.pk)["code"], 1)
        self.assertEqual(self.reloaded(), {"marta", "owner", "rosa"})

        self.assertEqual(self.move(self.marta, folder_path=["Courts"])["code"], 1)
        self.assertEqual(self.reloaded(), {"marta", "owner", "rosa", "tomas"})

    def test_the_preview_changes_nothing(self):
        TeamFolder.objects.filter(team=self.team).delete()
        tips, courts = self.site("tips"), self.site("courts")
        self.own_folders(self.marta, [{"Tips": [tips.pk, courts.pk]}])
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, courts.pk]}])
        self.r.sadd("RS:%s:%s" % (self.marta.pk, tips.pk), *self.hashes(tips, "read"))
        before = self.everything()

        folder_preview = self.preview(self.marta, folder_path=["Tips"])
        site_preview = self.preview(self.marta, feed_id=tips.pk, title="Tips")
        root_preview = self.preview(self.marta, feed_id=tips.pk)

        self.assertEqual(
            {site["feed_title"]: site["keeps"] for site in folder_preview["sites"]},
            {"tips": "yours", "courts": "teams"},
        )
        self.assertEqual(site_preview["destination"], {"folder_id": None, "path": ["Tips"], "new": True})
        self.assertEqual(root_preview["destination"], {"folder_id": None, "path": [], "new": False})
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, tips.pk)), set(self.hashes(tips, "read")))
        self.assertEqual(self.reloaded(), set())

    def test_the_preview_of_a_deeply_nested_folder_sent_as_a_post_is_the_preview_a_get_shows(self):
        # apps/team/test_move_to_team.py: the web sends the preview as a POST once a long folder path makes its
        # parameters run past 2,000 characters (media/js/newsblur/common/assetmodel.js make_request).
        tips = self.site("tips")
        path = ["Reporting", "Local", "Courts", "Appeals"]
        self.own_folders(self.marta, [{"Reporting": [{"Local": [{"Courts": [{"Appeals": [tips.pk]}]}]}]}])
        before = self.everything()

        posted = self.post(
            self.marta, "folders/move_to_team_preview", team_id=self.team.pk, folder_path=json.encode(path)
        )

        self.assertEqual(posted, self.preview(self.marta, folder_path=path))
        self.assertEqual([site["feed_title"] for site in posted["sites"]], ["tips"])
        self.assertEqual(self.everything(), before)


class Test_MoveToTeamFinishing(MoveToTeamMixin, TestCase):
    def test_many_sites_finish_in_a_task_and_one_a_crash_left_behind_is_finished_by_the_hourly_task(self):
        sites = [self.site("tip%s" % number) for number in range(move_to_team.INLINE_HANDOVER_SITES + 1)]
        self.own_folders(self.marta, [{"Tips": [site.pk for site in sites]}])
        for site in sites:
            self.r.sadd("RS:%s:%s" % (self.marta.pk, site.pk), *self.hashes(site, "read"))
        MClassifierTitle.objects.create(
            user_id=self.marta.pk, feed_id=sites[0].pk, social_user_id=0, title="port", score=1
        )
        # apps/team/test_move_to_team.py: the task queued after the commit never runs, as when the web worker dies
        # between the commit and the queue.
        lost = self.patch(FinishTeamMove, "delay")

        response = self.move(self.marta, folder_path=["Tips"])

        self.assertEqual((response["code"], response["finishing"]), (1, True))
        self.assertEqual(lost.call_count, 1)
        self.assertEqual(
            set(
                UserSubscription.objects.filter(user=self.owner, feed__in=sites).values_list(
                    "feed_id", flat=True
                )
            ),
            {site.pk for site in sites},
        )
        for site in sites:
            self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, site.pk)), set(self.hashes(site, "read")))
            self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, site.pk)), set())

        # apps/team/test_move_to_team.py: a finish that fails after the read state moved, before the training did.
        move = TeamMove.objects.get()
        with patch.object(move_to_team, "_hand_over_training", side_effect=RuntimeError("Mongo went away")):
            with self.assertRaises(RuntimeError):
                move_to_team.finish_team_move(move.pk)
        self.assertTrue(TeamMove.objects.filter(pk=move.pk).exists())

        self.patch(
            FinishTeamMove, "delay", side_effect=lambda **kwargs: FinishTeamMove.apply(kwargs=kwargs).get()
        )
        FinishTeamMoves()
        self.assertTrue(TeamMove.objects.filter(pk=move.pk).exists())
        TeamMove.objects.filter(pk=move.pk).update(
            created_date=datetime.datetime.now()
            - move_to_team.LEFT_BEHIND_AFTER
            - datetime.timedelta(minutes=1)
        )
        FinishTeamMoves()

        self.assertFalse(TeamMove.objects.exists())
        for site in sites:
            self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, site.pk)), set(self.hashes(site, "read")))
            self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, site.pk)), set())
        self.assertEqual(
            list(MClassifierTitle.objects(feed_id=sites[0].pk).scalar("user_id")), [self.owner.pk]
        )
        self.assertTrue(UserSubscription.objects.get(user=self.owner, feed=sites[0]).is_trained)

    def lose_the_finish(self):
        """The finish of the next Move to team never runs in the request or its task, so the test runs it late. Returns
        the kwargs of the task it queued."""
        self.patch(move_to_team, "INLINE_HANDOVER_SITES", new=0)
        lost = self.patch(FinishTeamMove, "delay")
        return lambda: lost.call_args.kwargs

    def move_tips_and_desk(self):
        """marta moves her Tips folder, tips and desk, to the team, each with a story she read and training of hers,
        and its finish is left to run late."""
        tips, desk = self.site("tips"), self.site("desk")
        self.own_folders(self.marta, [{"Tips": [tips.pk, desk.pk]}])
        for site in (tips, desk):
            self.r.sadd("RS:%s:%s" % (self.marta.pk, site.pk), *self.hashes(site, "read"))
            MClassifierTitle.objects.create(
                user_id=self.marta.pk, feed_id=site.pk, social_user_id=0, title="port", score=1
            )
        queued = self.lose_the_finish()
        self.assertEqual(self.move(self.marta, folder_path=["Tips"])["code"], 1)
        return tips, desk, queued

    def assert_still_martas(self, site):
        self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, site.pk)), set(self.hashes(site, "read")))
        self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, site.pk)), set())
        self.assertEqual(list(MClassifierTitle.objects(feed_id=site.pk).scalar("user_id")), [self.marta.pk])

    def test_a_late_finish_hands_nothing_over_for_a_site_the_team_took_out_of_its_folders(self):
        tips, desk, queued = self.move_tips_and_desk()
        # apps/team/test_move_to_team.py: the owner files tips in their own Desk, so once it leaves the team's folders
        # the owner keeps following it as their own site.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, tips.pk]}])
        removed = self.edit(self.marta, "remove_site", folder_id=self.folder("Tips").pk, feed_id=tips.pk)
        self.assertEqual(removed["code"], 1)

        FinishTeamMove.apply(kwargs=queued()).get()

        self.assert_still_martas(tips)
        self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, desk.pk)), set(self.hashes(desk, "read")))
        self.assertEqual(list(MClassifierTitle.objects(feed_id=desk.pk).scalar("user_id")), [self.owner.pk])
        self.assertFalse(TeamMove.objects.exists())

    def test_a_late_finish_hands_nothing_over_once_the_team_has_a_new_owner(self):
        tips, desk, queued = self.move_tips_and_desk()
        self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk)
        self.assertEqual(self.post(self.rosa, "accept_transfer", team_id=self.team.pk)["code"], 1)

        FinishTeamMove.apply(kwargs=queued()).get()

        for site in (tips, desk):
            with self.subTest(site=site.feed_title):
                self.assert_still_martas(site)
        self.assertFalse(TeamMove.objects.exists())

    def test_a_finish_that_failed_after_the_training_moved_marks_the_site_trained_on_its_retry(self):
        courts = self.site("courts")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, courts.pk]}])
        self.own_folders(self.marta, [{"Legal": [courts.pk]}])
        MClassifierTitle.objects.create(
            user_id=self.marta.pk, feed_id=courts.pk, social_user_id=0, title="appeal", score=1
        )
        self.assertFalse(UserSubscription.objects.get(user=self.owner, feed=courts).is_trained)
        lost = self.patch(FinishTeamMove, "delay")

        # apps/team/test_move_to_team.py: the finish in the request moves the training and fails on the next step.
        with patch.object(move_to_team, "_hand_over_icons", side_effect=RuntimeError("Mongo went away")):
            self.assertEqual(self.move(self.marta, folder_path=["Legal"], title="Courts")["code"], 1)
        self.assertEqual(list(MClassifierTitle.objects(feed_id=courts.pk).scalar("user_id")), [self.owner.pk])
        FinishTeamMove.apply(kwargs=lost.call_args.kwargs).get()

        self.assertTrue(UserSubscription.objects.get(user=self.owner, feed=courts).is_trained)
        self.assertFalse(TeamMove.objects.exists())

    def test_a_story_marta_reads_while_the_finish_hands_her_read_state_over_is_handed_over_too(self):
        tips = self.site("tips")
        self.own_folders(self.marta, [{"Tips": [tips.pk]}])
        read, read_meanwhile = (self.story(tips, title).story_hash for title in ("Ferry", "Ferry delays"))
        self.r.sadd("RS:%s:%s" % (self.marta.pk, tips.pk), read)
        queued = self.lose_the_finish()
        self.assertEqual(self.move(self.marta, folder_path=["Tips"])["code"], 1)
        self.addCleanup(self.delete_read_counts, tips)
        days_of_story_hashes = Feed.days_of_story_hashes_for_feed
        marked = {}

        def days_while_marta_reads(feed_id):
            # apps/team/test_move_to_team.py: asked once the finish has read both accounts' read state, before it
            # writes, when marta's client, not reloaded yet, marks a story read on her own account. The mark asks
            # again itself, and is answered as usual.
            if "response" not in marked:
                marked["response"] = None
                marked["response"] = self.reader_post(
                    self.marta, "mark_story_hashes_as_read", story_hash=[read_meanwhile]
                )
            return days_of_story_hashes(feed_id)

        self.patch(Feed, "days_of_story_hashes_for_feed", side_effect=days_while_marta_reads)

        FinishTeamMove.apply(kwargs=queued()).get()

        self.assertEqual(marked["response"]["code"], 1)
        self.assertEqual(self.read("RS:%s:%s" % (self.owner.pk, tips.pk)), {read, read_meanwhile})
        self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, tips.pk)), set())

    def test_a_site_read_on_every_try_of_its_handover_is_finished_later_and_reads_as_read_meanwhile(self):
        tips = self.site("tips")
        self.own_folders(self.marta, [{"Tips": [tips.pk]}])
        ferry, pier = self.story(tips, "Ferry"), self.story(tips, "Old pier", days_ago=40)
        self.r.sadd("RS:%s:%s" % (self.marta.pk, tips.pk), ferry.story_hash)
        RUserUnreadStory.mark_unread(self.marta.pk, pier.story_hash, pier.story_date)
        MClassifierTitle.objects.create(
            user_id=self.marta.pk, feed_id=tips.pk, social_user_id=0, title="port", score=1
        )
        busy = [self.story(tips, "Busy %s" % number).story_hash for number in range(10)]
        self.addCleanup(self.delete_read_counts, tips)
        queued = self.patch(FinishTeamMove, "delay")
        days_of_story_hashes = Feed.days_of_story_hashes_for_feed
        marking = []

        def days_while_rosa_reads(feed_id):
            # apps/team/test_move_to_team.py: asked by the handover once it has read both accounts' read state, before
            # it writes. Each time rosa, who reads tips as the team's site now, reads another of its stories, as on a
            # busy site. Her mark asks again itself, and is answered as usual.
            if feed_id == tips.pk and busy and not marking:
                marking.append(busy.pop(0))
                self.reader_post(self.rosa, "mark_story_hashes_as_read", story_hash=marking)
                marking.clear()
            return days_of_story_hashes(feed_id)

        self.patch(Feed, "days_of_story_hashes_for_feed", side_effect=days_while_rosa_reads)

        self.assertEqual(self.move(self.marta, folder_path=["Tips"])["code"], 1)

        # apps/team/test_move_to_team.py: the move stands, and the request left tips' read state for the task.
        self.assertTrue(UserSubscription.objects.filter(user=self.owner, feed=tips).exists())
        self.assertFalse(UserSubscription.objects.filter(user=self.marta, feed=tips).exists())
        self.assertEqual(self.team_feed_ids(self.folder("Tips")), [tips.pk])
        self.assertEqual(TeamMove.objects.get().taken_feed_ids, [tips.pk])
        self.assertEqual(queued.call_count, 1)
        self.assertTrue(busy)
        # apps/team/test_move_to_team.py: meanwhile the story marta read reads as read to the team, and her training
        # is the team's.
        stories = self.reader_get(self.rosa, "feed/%s" % tips.pk, read_filter="all", limit=20)["stories"]
        self.assertEqual({story["story_title"]: story["read_status"] for story in stories}["Ferry"], 1)
        self.assertEqual(list(MClassifierTitle.objects(feed_id=tips.pk).scalar("user_id")), [self.owner.pk])

        busy.clear()
        FinishTeamMove.apply(kwargs=queued.call_args.kwargs).get()

        self.assertFalse(TeamMove.objects.exists())
        self.assertIn(ferry.story_hash, self.read("RS:%s:%s" % (self.owner.pk, tips.pk)))
        self.assertEqual(self.read("RS:%s:%s" % (self.marta.pk, tips.pk)), set())
        self.assertEqual(self.manual_unreads("uU:%s:%s" % (self.owner.pk, tips.pk)), {pier.story_hash})
        self.assertEqual(self.manual_unreads("uU:%s:%s" % (self.marta.pk, tips.pk)), set())
        self.assertEqual(list(MClassifierTitle.objects(feed_id=tips.pk).scalar("user_id")), [self.owner.pk])

    def delete_read_counts(self, feed):
        """The weekly count of reads a mark read keeps for its site (apps/reader/models.py
        RUserStory.aggregate_mark_read), in a Redis the tests share with the dev server."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_READ_POOL)
        for key in r.scan_iter(match="fR:%s:*" % feed.pk):
            r.delete(key)
