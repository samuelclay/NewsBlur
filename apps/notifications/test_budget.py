"""The team's notification budget (apps/notifications/budget.py) never touches a person's own setting on a site outside
any team. What needs a team is tested in apps/team/test_team_notifications.py.

Ways this can fail, listed before the code:
- a person's own setting outside a team is limited in any way: its stories held past an hour's budget, or its pushes
  counted or cut as a team's."""

from django.test import TestCase

from apps.notifications import budget
from apps.team.test_team_notifications import FrequencyMixin


class Test_NotificationBudgetOutsideTeams(FrequencyMixin, TestCase):
    """solo, on no team, with a site of their own, weather."""

    def setUp(self):
        super().setUp()
        self.own_folders(self.solo, [{"Desk": [self.weather.pk]}])
        self.clock = budget.hour_start(self.clock) + 60

    def test_a_persons_own_setting_outside_a_team_is_never_counted_held_or_cut(self):
        self.set_frequency(self.solo, self.weather, "immediately", "web", "ios")

        for fetch in range(5):
            titles = ["Weather %s" % (fetch * 3 + number) for number in (1, 2, 3)]
            self.assertEqual(
                self.arrive(self.weather, *titles),
                {
                    "solo": sorted(
                        ["browser: %s" % title for title in titles]
                        + ["iphone: %s" % title for title in titles]
                    )
                },
            )

        solos_iphone = budget.destination_pushes_key(
            budget.destination_digest("iphone-solo", apple=True), budget.today()
        )
        self.assertEqual(self.r.exists(solos_iphone), 0)
