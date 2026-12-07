"""Decision 40: a team site's own notification rule goes once the site is in none of the team's folders
(apps/team/sites.py remove_site_rules), whichever change takes it out, and only a reorganization's undo brings it back
(apps/team/reorganize.py), all through the endpoints the dialogs call.

Ways this can fail, listed before the code:
- a site that leaves its last team folder, through a site's removal, a folder's deletion, a run's unsubscribe or the
  undo of a run's add, keeps its rule, which starts sending again once the site comes back;
- a site moved between folders, or that another team folder still holds, loses its rule;
- a lapse, which keeps every site in its folders, removes a rule;
- the Activity entry of the change doesn't say a rule went with the site, or a folder's deletion doesn't count it;
- the undo of a run's unsubscribe doesn't make the site's rule again whole, with its chosen teammates and their choices,
  or keeps a rule a teammate made on the site since alongside it;
- the undo of a run's add leaves a rule a teammate made on the site since, or doesn't count the site replaced."""

from django.test import TestCase

from apps.reorganize.test_apply import add, dead_site
from apps.team import reorganize
from apps.team.grants import activate_team, deactivate_team
from apps.team.models import Team, TeamNotificationRule
from apps.team.test_team_notify_places import NotifyPlacesMixin

# apps/team/test_team_notify_sites.py: this file's block of account, site and team ids, which no other test file uses.
NOTIFY_SITES_IDS = (("auth_user", 952300), ("feeds", 994012300), ("team_team", 952300))
NOTIFY_SITES_RANGE = (952300, 952599)


class NotifySitesMixin(NotifyPlacesMixin):
    """apps/team/test_team_notify_sites.py: Harbor Dispatch as NotifyPlacesMixin has it, in this file's block."""

    first_ids = NOTIFY_SITES_IDS
    id_range = NOTIFY_SITES_RANGE

    def site_rule(self, user, feed, **fields):
        """A rule saved on a team site through the rule editor's endpoint, and its id."""
        saved = self.post(user, "notifications/rule", team_id=self.team.pk, feed_id=feed.pk, **fields)
        self.assertEqual(saved["code"], 1, saved)
        return saved["rule_id"]

    def site_rules(self):
        """The titles of the sites the team's rules sit on."""
        return sorted(
            TeamNotificationRule.objects.filter(team=self.team, feed__isnull=False).values_list(
                "feed__feed_title", flat=True
            )
        )

    def listed_places(self, user):
        """The places of the rules the person's Notifications tab lists."""
        return [rule["place"] for rule in self.get(user, "notifications", team_id=self.team.pk)["rules"]]

    def team_notifications(self, user, feed):
        """The rules the person's feed list says reach them on a site."""
        return self.feed_list(user)["feeds"].get(str(feed.pk), {}).get("team_notifications")


class Test_SiteRulesOfSitesThatLeaveTheTeam(NotifySitesMixin, TestCase):
    def test_a_site_removed_from_its_last_team_folder_loses_its_rule_and_comes_back_without_it(self):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        rule_id = self.site_rule(
            self.marta, alpha, trigger="every", phone="true", audience="chosen", user_ids=[self.rosa.pk]
        )
        self.choose_on_rule(self.rosa, rule_id, phone_off="true")
        self.assertEqual(len(self.team_notifications(self.rosa, alpha)), 1)
        self.assertEqual(self.markers(), ["alpha"])

        removed = self.edit(self.marta, "remove_site", folder_id=metro.pk, feed_id=alpha.pk)

        self.assertEqual(removed["code"], 1, removed)
        self.assertIsNone(self.rule_state(rule_id))
        self.assertEqual(self.entry_details("site_removed")["rules"], 1)
        self.assertEqual((self.reach(), self.markers()), ({}, []))
        # apps/team/test_team_notify_sites.py: once marta, who follows it on her own, puts the site back, nothing of
        # its old rule is.
        self.follow(self.marta, alpha)
        self.assertEqual(self.edit(self.marta, "add_site", folder_id=metro.pk, feed_id=alpha.pk)["code"], 1)
        self.assertEqual(self.site_rules(), [])
        self.assertEqual(self.listed_places(self.rosa), [])
        self.assertIsNone(self.team_notifications(self.rosa, alpha))
        self.assertEqual((self.reach(), self.markers()), ({}, []))

    def test_a_site_moved_between_folders_or_still_in_another_team_folder_keeps_its_rule(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        metro = self.team_folder("Metro", feeds=[alpha, beta])
        self.add_sites(self.city_hall, alpha)
        rules = {
            feed.pk: self.site_rule(self.marta, feed, trigger="every", email="true") for feed in (alpha, beta)
        }
        before = {rule_id: self.rule_state(rule_id) for rule_id in rules.values()}

        removed = self.edit(self.marta, "remove_site", folder_id=metro.pk, feed_id=alpha.pk)
        moved = self.edit(
            self.marta, "move_site", from_folder_id=metro.pk, to_folder_id=self.city_hall.pk, feed_id=beta.pk
        )

        self.assertEqual((removed["code"], moved["code"]), (1, 1), (removed, moved))
        self.assertEqual({rule_id: self.rule_state(rule_id) for rule_id in rules.values()}, before)
        self.assertNotIn("rules", self.entry_details("site_removed"))
        self.assertEqual(self.markers(), ["alpha", "beta"])

    def test_a_lapse_and_the_teams_revival_keep_every_rule(self):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        rule_ids = [
            self.rule_on(self.marta, metro, trigger="every", phone="true"),
            self.site_rule(self.rosa, alpha, trigger="focus", email="true"),
        ]
        before = [self.rule_state(rule_id) for rule_id in rule_ids]

        self.committed(deactivate_team, Team.objects.get(pk=self.team.pk))
        lapsed = [self.rule_state(rule_id) for rule_id in rule_ids]
        self.committed(activate_team, Team.objects.get(pk=self.team.pk))

        self.assertEqual(([self.rule_state(rule_id) for rule_id in rule_ids], lapsed), (before, before))
        self.assertEqual(self.markers(), ["alpha"])

    def test_deleting_a_folder_takes_the_rule_of_a_site_no_other_team_folder_holds_and_counts_it(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        metro = self.team_folder("Metro", feeds=[alpha, beta])
        self.add_sites(self.city_hall, beta)
        self.rule_on(self.marta, metro, trigger="every", phone="true")
        alpha_rule = self.site_rule(self.marta, alpha, trigger="every", email="true")
        beta_rule = self.site_rule(self.marta, beta, trigger="focus", email="true")
        beta_before = self.rule_state(beta_rule)

        deleted = self.edit(self.marta, "delete", folder_id=metro.pk)

        self.assertEqual(deleted["code"], 1, deleted)
        self.assertEqual((self.rule_state(alpha_rule), self.rule_state(beta_rule)), (None, beta_before))
        self.assertEqual(self.entry_details("folder_deleted")["rules"], 2)
        self.assertEqual(self.markers(), ["beta"])


class Test_SiteRulesThroughAReorganization(NotifySitesMixin, TestCase):
    def test_a_site_the_run_unsubscribes_loses_its_rule_and_the_undo_makes_it_again_whole(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        rule_id = self.site_rule(
            self.marta,
            quiet,
            trigger="every",
            browser="true",
            audience="chosen",
            user_ids=[self.rosa.pk, self.tomas.pk],
        )
        self.choose_on_rule(self.tomas, rule_id, browser_off="true")
        before = self.rule_state(rule_id)

        _, record = self.applied(dead=[dead_site("d1", quiet.pk, "unsubscribe")])

        self.assertIsNone(self.rule_state(rule_id))
        self.assertEqual(self.entry_details(reorganize.ACTION).get("rules_removed"), 1)
        self.assertEqual((self.reach(), self.markers()), ({}, []))

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 0))
        self.assertEqual(self.rule_state(rule_id), before)
        self.assertEqual(self.reach(), {"quiet": [("site", ["rosa", "tomas"])]})
        self.assertEqual(self.markers(), ["quiet"])

    def test_the_undo_makes_an_unsubscribed_sites_rule_again_over_one_a_teammate_made_since(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        rule_id = self.site_rule(self.marta, quiet, trigger="every", phone="true")
        before = self.rule_state(rule_id)
        _, record = self.applied(dead=[dead_site("d1", quiet.pk, "unsubscribe")])
        # apps/team/test_team_notify_sites.py: since, rosa, who follows quiet on her own, adds it to the team again and
        # makes a rule of her own on it.
        self.follow(self.rosa, quiet)
        self.assertEqual(self.edit(self.rosa, "add_site", feed_id=quiet.pk)["code"], 1)
        rosa_rule = self.site_rule(self.rosa, quiet, trigger="focus", email="true")

        undone = self.undo(self.owner, record)

        self.assertEqual(undone["code"], 1, undone)
        self.assertEqual((self.rule_state(rule_id), self.rule_state(rosa_rule)), (before, None))
        self.assertEqual(self.left_items(undone), {})
        self.assertEqual(undone["replaced"], 1)

    def test_the_undo_of_an_added_site_takes_a_rule_a_teammate_made_on_it_since_and_counts_it(self):
        owned = self.site("owned")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, owned.pk]}])
        _, record = self.applied(adds=[add("a1", owned.pk, ["City Hall"])])
        rule_id = self.site_rule(self.tomas, owned, trigger="every", phone="true")
        self.assertEqual(self.markers(), ["owned"])

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 1, 0))
        self.assertIsNone(self.rule_state(rule_id))
        self.assertEqual(self.entry_details(reorganize.UNDO_ACTION).get("rules_removed"), 1)
        self.assertEqual((self.reach(), self.markers()), ({}, []))
