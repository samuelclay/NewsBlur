"""Any teammate undoing a bulk mark of team sites, whoever made it (apps/team/views.py undo_mark_read), and the
Activity tab every active teammate reads (apps/team/views.py activity): full team activity under the flat-team
principle, while pubsub refreshes only touch the sites each teammate sees in their feed list."""

from unittest.mock import patch

from django.test import TestCase

from apps.team.models import TeamActivity
from apps.team.test_marking import MarkingMixin

# apps/team/test_member_undo.py: the first ids these tests give accounts and sites, a block no other test uses. The
# read state they write goes to the Redis the dev server and other test runs share.
OWN_FIRST_IDS = (("auth_user", 920000), ("feeds", 992000000))


class MemberUndoMixin(MarkingMixin):
    """apps/team/test_member_undo.py: Harbor Dispatch as MarkingMixin has it: city and harbor in folders everyone
    sees, rival in Competitors, which only marta, a manager, and the owner see. rosa and tomas are members."""

    first_ids = OWN_FIRST_IDS

    def setUp(self):
        super().setUp()
        self.stories = 0
        for feed in (self.city, self.harbor, self.rival):
            self.news(feed)

    def news(self, feed):
        """A story newer than every story before it, so the next mark as read of its site changes something."""
        self.stories += 1
        self.story(feed, "%s story %s" % (feed.feed_title, self.stories), days_ago=2 - self.stories / 100)

    def mark(self, user, *feeds):
        marked = self.reader_post(user, "mark_feed_as_read", feed_id=[feed.pk for feed in feeds])
        self.assertIn("team_undo_id", marked)
        return marked["team_undo_id"]

    def activity(self, user):
        response = self.get(user, "activity", team_id=self.team.pk)
        self.assertEqual(response["code"], 1)
        return response["activities"]

    def shown(self, entries):
        """Each entry as (action, who, what it names and counts, whether it can be undone)."""
        return [
            (
                entry["action"],
                entry["actor"],
                {key: entry["details"].get(key) for key in ("feed_title", "sites", "left")},
                entry.get("undoable"),
            )
            for entry in entries
        ]


class Test_MemberUndo(MemberUndoMixin, TestCase):
    def test_a_member_undoes_a_managers_mark_and_the_owners(self):
        city_before, harbor_before = self.owner_dates(self.city), self.owner_dates(self.harbor)
        martas = self.mark(self.marta, self.harbor)
        owners = self.mark(self.owner, self.city)

        undone = self.undo(self.tomas, martas)
        self.assertEqual((undone["restored_feed_ids"], undone["unchanged_feed_ids"]), ([self.harbor.pk], []))
        self.assertEqual(self.undo(self.rosa, owners)["restored_feed_ids"], [self.city.pk])

        self.assertEqual(
            (self.owner_dates(self.city), self.owner_dates(self.harbor)), (city_before, harbor_before)
        )
        undone_by = TeamActivity.objects.filter(team=self.team, action="sites_read_undone")
        self.assertEqual(sorted(undone_by.values_list("actor__username", flat=True)), ["rosa", "tomas"])
        # Each is undone once, by whoever presses first.
        self.assertEqual(self.undo(self.marta, martas)["reason"], "already_undone")

    def test_an_undo_by_someone_whose_seat_ended_or_who_is_on_another_team_is_refused(self):
        harbor_marked = self.mark(self.rosa, self.harbor)
        marked_dates = self.owner_dates(self.harbor)
        self.leave(self.tomas)
        outsider = self.reader("outsider")
        own_team = self.create_team(outsider, "Lantern Works")

        self.assertEqual(self.undo(self.tomas, harbor_marked)["reason"], "not_found")
        self.assertEqual(self.undo(outsider, harbor_marked)["reason"], "not_found")
        response = self.post(outsider, "undo_mark_read", team_id=own_team.pk, undo_id=harbor_marked)
        self.assertEqual(response["reason"], "undo_not_found")
        self.assertEqual(self.owner_dates(self.harbor), marked_dates)

    def test_any_active_teammate_who_undoes_a_mark_is_told_of_every_site_and_only_refreshes_sites_they_see(
        self,
    ):
        mixed = self.mark(self.marta, self.harbor, self.rival)
        rival_marked = self.owner_dates(self.rival)
        self.news(self.rival)
        rival_only = self.mark(self.marta, self.rival)
        self.messages.clear()

        # rival was marked again since, so the mixed mark restores harbor and leaves rival unchanged.
        undone = self.undo(self.tomas, mixed)
        self.assertEqual(
            (undone["restored_feed_ids"], undone["unchanged_feed_ids"]), ([self.harbor.pk], [self.rival.pk])
        )
        # A mark of rival is put back and reported to any active teammate, while tomas's feed list pubsub only
        # refreshes sites he sees.
        undone = self.undo(self.tomas, rival_only)
        self.assertEqual(
            (undone["code"], undone["restored_feed_ids"], undone["unchanged_feed_ids"]),
            (1, [self.rival.pk], []),
        )
        self.assertEqual(self.owner_dates(self.rival), rival_marked)
        tomas_told = [message for channel, message in self.messages if channel == "tomas"]
        self.assertEqual(tomas_told, ["feed:%s" % self.harbor.pk])

        for feed in (self.harbor, self.rival):
            self.news(feed)
        undone = self.undo(self.marta, self.mark(self.marta, self.harbor, self.rival))
        self.assertEqual(sorted(undone["restored_feed_ids"]), sorted([self.harbor.pk, self.rival.pk]))


class Test_MemberActivity(MemberUndoMixin, TestCase):
    def test_every_active_teammates_activity_lists_the_whole_team_log_with_all_sites(self):
        self.mark(self.marta, self.rival)
        self.news(self.rival)
        mixed = self.mark(self.marta, self.harbor, self.rival)
        self.mark(self.owner, self.city)
        # tomas marks harbor read again, so undoing the mixed mark puts back only rival.
        self.news(self.harbor)
        self.mark(self.tomas, self.harbor)
        self.undo(self.marta, mixed)

        everything = TeamActivity.objects.filter(team=self.team).count()
        # Every active teammate reads the full team log, naming every site.
        for user in (self.owner, self.marta, self.tomas):
            with self.subTest(user=user.username):
                listed = self.activity(user)
                self.assertEqual(len(listed), everything)
                self.assertEqual(
                    self.shown(listed[:5]),
                    [
                        ("sites_read_undone", "marta", {"feed_title": "rival", "sites": 1, "left": 1}, None),
                        (
                            "sites_marked_read",
                            "tomas",
                            {"feed_title": "harbor", "sites": 1, "left": None},
                            True,
                        ),
                        (
                            "sites_marked_read",
                            "owner",
                            {"feed_title": "city", "sites": 1, "left": None},
                            True,
                        ),
                        ("sites_marked_read", "marta", {"feed_title": None, "sites": 2, "left": None}, False),
                        (
                            "sites_marked_read",
                            "marta",
                            {"feed_title": "rival", "sites": 1, "left": None},
                            True,
                        ),
                    ],
                )
                self.assertIn("member_joined", [entry["action"] for entry in listed])

        outsider = self.reader("outsider")
        self.assertEqual(self.get(outsider, "activity", team_id=self.team.pk)["reason"], "not_found")

    def test_a_member_pages_through_the_teams_activity(self):
        for _ in range(3):
            self.news(self.harbor)
            self.mark(self.rosa, self.harbor)
            self.news(self.rival)
            self.mark(self.marta, self.rival)

        with patch.object(TeamActivity, "PAGE_SIZE", 2):
            first = self.get(self.tomas, "activity", team_id=self.team.pk)
            second = self.get(self.tomas, "activity", team_id=self.team.pk, page=2)
            third = self.get(self.tomas, "activity", team_id=self.team.pk, page=3)
            pages = [first, second, third]
            page_num = 3
            while pages[-1]["has_more"]:
                page_num += 1
                pages.append(self.get(self.tomas, "activity", team_id=self.team.pk, page=page_num))

        self.assertEqual(
            [
                [entry["details"]["feed_title"] for entry in page["activities"]]
                for page in (first, second, third)
            ],
            [["rival", "harbor"], ["rival", "harbor"], ["rival", "harbor"]],
        )
        self.assertEqual((first["has_more"], second["has_more"], third["has_more"]), (True, True, True))
        self.assertFalse(pages[-1]["has_more"])
        all_ids = [entry["id"] for page in pages for entry in page["activities"]]
        self.assertEqual(len(all_ids), len(set(all_ids)))
        self.assertEqual(len(all_ids), TeamActivity.objects.filter(team=self.team).count())
