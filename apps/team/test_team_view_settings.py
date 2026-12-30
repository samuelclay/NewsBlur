"""View settings of team sites and team folders are kept for the team (apps/team/view_settings.py): any teammate who
sees the place changes them for everyone who sees it, the others' open clients are told, each person's own setting
for the place lies under the team's kind by kind, and a person's settings for their own sites, folders and rivers stay
theirs."""

from django.contrib.auth.models import User
from django.test import TestCase, TransactionTestCase

from apps.profile.models import Profile
from apps.team.models import TeamFolder, TeamViewSetting
from apps.team.test_team_saves import TeamSavesMixin
from utils import json_functions as json


class TeamViewSettingsMixin(TeamSavesMixin):
    """apps/team/test_team_view_settings.py: Harbor Dispatch as TeamSavesMixin has it."""

    def set_view(self, user, key, **settings):
        response = self.client_for(user).post(
            "/profile/set_view_setting",
            dict({"feed_id": key}, **{"feed_%s_setting" % kind: value for kind, value in settings.items()}),
        )
        self.assertEqual(response.status_code, 200)
        answer = json.decode(response.content)
        self.assertEqual(answer["code"], 1)
        return answer["view_settings"]

    def get_view(self, user, key):
        response = self.client_for(user).post("/profile/get_view_setting", {"feed_id": key})
        return json.decode(response.content)["payload"]

    def own_views(self, user):
        return json.decode(Profile.objects.get(user=user).view_settings)

    def team_rows(self):
        return {
            key: json.decode(setting)
            for key, setting in TeamViewSetting.objects.filter(team=self.team).values_list("key", "setting")
        }

    def team_views(self, user):
        return self.feed_list(user).get("team_view_settings")


class Test_TeamViewSettings(TeamViewSettingsMixin, TestCase):
    def test_a_members_view_settings_for_a_team_site_and_folder_are_what_everyone_who_sees_them_opens_with(
        self,
    ):
        harbor = str(self.harbor.pk)
        self.messages.clear()

        self.set_view(self.rosa, harbor, order="oldest")
        answer = self.set_view(self.rosa, "river:City Hall", layout="split", read_filter="all")

        self.assertEqual(
            self.team_rows(),
            {
                "feed:%s" % harbor: {"o": "oldest"},
                "folder:%s" % self.city_hall.pk: {"l": "split", "r": "all"},
            },
        )
        self.assertEqual(self.own_views(self.rosa), {})
        team_views = {harbor: {"o": "oldest"}, "river:City Hall": {"l": "split", "r": "all"}}
        self.assertEqual({key: answer[key] for key in team_views}, team_views)
        self.assertEqual(self.told("reload:feeds"), {"owner", "marta", "tomas"})
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.team_views(user), team_views)
                self.assertEqual(self.get_view(user, "river:City Hall"), {"l": "split", "r": "all"})

    def test_a_hidden_folders_view_settings_reach_nobody_who_cannot_see_it(self):
        self.messages.clear()
        self.set_view(self.marta, "river:Competitors", layout="grid")
        self.set_view(self.marta, str(self.rival.pk), order="oldest")

        competitors = TeamFolder.objects.get(team=self.team, title="Competitors")
        self.assertEqual(
            self.team_rows(),
            {"folder:%s" % competitors.pk: {"l": "grid"}, "feed:%s" % self.rival.pk: {"o": "oldest"}},
        )
        self.assertEqual(self.told("reload:feeds"), {"owner"})
        self.assertEqual(
            self.team_views(self.owner),
            {"river:Competitors": {"l": "grid"}, str(self.rival.pk): {"o": "oldest"}},
        )
        for user in (self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.team_views(user), {})
                self.assertIsNone(self.get_view(user, "river:Competitors"))

        # apps/team/test_team_view_settings.py: a folder rosa cannot see names none of the team's for her.
        self.set_view(self.rosa, "river:Competitors", layout="list")
        self.assertEqual(self.own_views(self.rosa), {"river:Competitors": {"l": "list"}})
        self.assertEqual(self.team_rows()["folder:%s" % competitors.pk], {"l": "grid"})

    def test_a_persons_own_view_settings_stay_theirs_and_lie_under_the_teams(self):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Notes": [own.pk]}])
        harbor = str(self.harbor.pk)
        Profile.objects.filter(user=self.rosa).update(
            view_settings=json.encode({harbor: {"l": "split", "o": "newest"}})
        )

        self.set_view(self.rosa, "river:", view="feed")
        self.set_view(self.rosa, "river:Notes", order="oldest")
        self.set_view(self.rosa, str(own.pk), layout="grid")
        self.set_view(self.tomas, harbor, order="oldest")

        self.assertEqual(self.team_rows(), {"feed:%s" % harbor: {"o": "oldest"}})
        self.assertEqual(
            self.own_views(self.rosa),
            {
                harbor: {"l": "split", "o": "newest"},
                "river:": {"v": "feed"},
                "river:Notes": {"o": "oldest"},
                str(own.pk): {"l": "grid"},
            },
        )
        self.assertEqual(self.team_views(self.rosa), {harbor: {"l": "split", "o": "oldest"}})
        self.assertEqual(self.team_views(self.tomas), {harbor: {"o": "oldest"}})

        cleared = self.client_for(self.rosa).post(
            "/profile/clear_view_setting", {"view_setting_type": "layout"}
        )
        self.assertEqual(json.decode(cleared.content)["view_settings"][harbor], {"o": "oldest"})
        self.assertEqual(self.team_rows(), {"feed:%s" % harbor: {"o": "oldest"}})

        # apps/team/test_team_view_settings.py: rosa's change sets only what she changed for the team, never her own
        # layout under it.
        self.set_view(self.rosa, harbor, read_filter="all")
        self.assertEqual(self.team_rows(), {"feed:%s" % harbor: {"o": "oldest", "r": "all"}})
        self.assertEqual(self.team_views(self.tomas), {harbor: {"o": "oldest", "r": "all"}})

    def test_which_relevance_groups_a_person_keeps_collapsed_is_theirs_on_their_own_places_and_the_teams(
        self,
    ):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Notes": [own.pk]}])
        harbor = str(self.harbor.pk)

        self.set_view(self.rosa, str(own.pk), relevance_collapsed="-2,2")
        self.set_view(self.rosa, "river:Notes", order="oldest", relevance_collapsed="none")
        self.messages.clear()
        answer = self.set_view(self.rosa, "river:City Hall", relevance_collapsed="-2")
        # apps/team/test_team_view_settings.py: collapsing a group of a team folder tells nobody.
        self.assertEqual(self.told("reload:feeds"), set())
        self.set_view(self.rosa, harbor, order="oldest", relevance_collapsed="0,-1")

        self.assertEqual(
            self.own_views(self.rosa),
            {
                str(own.pk): {"t": "2,-2"},
                "river:Notes": {"o": "oldest", "t": "none"},
                "river:City Hall": {"t": "-2"},
                harbor: {"t": "0,-1"},
            },
        )
        self.assertEqual(answer["river:City Hall"], {"t": "-2"})
        # apps/team/test_team_view_settings.py: collapsing sets nothing of the team's; the order set beside it on
        # harbor is the team's.
        self.assertEqual(self.team_rows(), {"feed:%s" % harbor: {"o": "oldest"}})
        self.assertEqual(self.team_views(self.rosa), {harbor: {"o": "oldest", "t": "0,-1"}})
        self.assertEqual(self.team_views(self.tomas), {harbor: {"o": "oldest"}})
        self.assertIsNone(self.get_view(self.tomas, "river:City Hall"))

        # apps/team/test_team_view_settings.py: the owner orders City Hall for the team, and rosa keeps Not at all
        # relevant collapsed there while tomas has every group open.
        self.set_view(self.owner, "river:City Hall", order="oldest")

        self.assertEqual(self.own_views(self.rosa)["river:City Hall"], {"t": "-2"})
        self.assertEqual(self.get_view(self.rosa, "river:City Hall"), {"o": "oldest", "t": "-2"})
        self.assertEqual(self.get_view(self.tomas, "river:City Hall"), {"o": "oldest"})
        self.assertEqual(self.team_views(self.rosa)["river:City Hall"], {"o": "oldest", "t": "-2"})
        self.assertEqual(self.team_views(self.tomas)["river:City Hall"], {"o": "oldest"})
        self.assertEqual(self.team_rows()["folder:%s" % self.city_hall.pk], {"o": "oldest"})

        self.set_view(self.rosa, "river:City Hall", relevance_collapsed="none")
        self.assertEqual(self.team_views(self.rosa)["river:City Hall"], {"o": "oldest", "t": "none"})

    def test_collapsed_relevance_groups_that_name_no_group_rightly_are_refused_and_change_nothing(self):
        self.set_view(self.rosa, "river:City Hall", relevance_collapsed="-2")
        own_before, team_before = self.own_views(self.rosa), self.team_rows()

        for value in ("3", "2,2", "1,,0", "2, -2", "none,1", "-0", "+1", ",", "groups"):
            with self.subTest(value=value):
                response = self.client_for(self.rosa).post(
                    "/profile/set_view_setting",
                    {
                        "feed_id": "river:City Hall",
                        "feed_order_setting": "oldest",
                        "feed_relevance_collapsed_setting": value,
                    },
                )
                answer = json.decode(response.content)
                self.assertEqual((answer["code"], bool(answer["message"])), (-1, True))
                self.assertEqual((self.own_views(self.rosa), self.team_rows()), (own_before, team_before))

    def test_each_teammate_names_the_teams_top_level_folder_by_their_own_title_for_it(self):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Harbor Dispatch": [own.pk]}])

        self.set_view(self.rosa, "river:Harbor Dispatch (Team)", order="oldest")
        self.set_view(self.rosa, "river:Harbor Dispatch", layout="grid")

        self.assertEqual(self.team_rows(), {"folder:%s" % self.root.pk: {"o": "oldest"}})
        self.assertEqual(self.own_views(self.rosa), {"river:Harbor Dispatch": {"l": "grid"}})
        self.assertEqual(self.team_views(self.rosa), {"river:Harbor Dispatch (Team)": {"o": "oldest"}})
        self.assertEqual(self.team_views(self.owner), {"river:Harbor Dispatch": {"o": "oldest"}})


class Test_TeamViewSettingsAtOnce(TeamViewSettingsMixin, TransactionTestCase):
    def test_two_teammates_changing_one_team_folder_at_once_both_keep_what_they_set(self):
        key = "folder:%s" % self.city_hall.pk
        TeamViewSetting.objects.create(team=self.team, key=key)

        def tomas_sets_the_order():
            self.set_view(User.objects.get(pk=self.tomas.pk), "river:City Hall", order="oldest")

        def rosa_sets_the_layout():
            self.set_view(self.rosa, "river:City Hall", layout="split")

        # apps/team/test_team_view_settings.py: rosa's change holds the folder's row while tomas makes his.
        self.while_held(
            lambda: TeamViewSetting.objects.select_for_update().get(team=self.team, key=key),
            tomas_sets_the_order,
            during=rosa_sets_the_layout,
        )

        self.assertEqual(self.team_rows(), {key: {"l": "split", "o": "oldest"}})
