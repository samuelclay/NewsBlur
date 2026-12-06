"""A team's relevance in read receipts and personal folders (apps/relevance/access.py reading_teaches,
signals.py note_reads, builder.py team_readers and _recent_reading, habits.py): reading in a personal folder teaches
the team nothing and names nobody, reading in a read receipts folder teaches it as a shared folder does, and the
lists and counters of a team site in either follow the person reading it.

Ways this can fail, listed before the code:
- a read, an open or a long read of a story on a site someone gets only in personal folders is noted for the team's
  profile, becomes a signal naming them, or counts in the site's habits;
- a read in a read receipts folder stops teaching, or teaches without who read it;
- a site in a personal folder and in a shared one is taken for personal and teaches nothing;
- a press in a personal folder stops teaching the team, or forgets who pressed;
- a folder turning personal takes back what the team learned there, reads noted before the switch and collected
  after it among them, or goes on learning from reading in it;
- a folder leaving personal still teaches nothing, or what was read while it was personal becomes a signal or
  counts in the site's habits afterwards;
- the team's habits read a teammate's read state of a site they get only in a personal folder, or measure that site
  as never read;
- a moment a read state's start takes from the team's is missing from a site map cached before the start, so the
  team's reading copied into it from a time the site was personal counts;
- between a folder edit that makes a site teach and the task that stamps each read state's moment, a reader still
  marked as read only in personal folders is measured as having taught all along;
- a relevance list of a read receipts or personal site holds the team's unread instead of the person's, a
  teammate's read takes a story off it, or its shown, opened and long read marks are kept anywhere but the person's
  own list;
- relevance_measure reads one site's unread on the team's subscription instead of the person's own read state."""

import datetime
import io
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from apps.relevance import builder
from apps.relevance.management.commands import relevance_measure
from apps.relevance.models import add_relevance_account, snapshot_info_key
from apps.relevance.test_learned_sites import SitesMixin
from apps.relevance.test_metrics import CountersMixin
from apps.team import read_rows
from apps.team.folders import team_site_map
from apps.team.models import Team, TeamFolder, TeamSiteTaught
from apps.team.read_rows import settle_read_rows
from apps.team.tasks import SettleTeamReadRows

PERSONAL, RECEIPTS = TeamFolder.MODE_PERSONAL, TeamFolder.MODE_RECEIPTS


class ReadModesRelevanceMixin(CountersMixin, SitesMixin):
    """apps/relevance/test_read_modes.py: Harbor Dispatch as RelevanceMixin has it (apps/relevance/test_access.py),
    with the folders of apps/team/test_read_modes.py: Receipts with port, and Personal with schools and dock, made
    shared as every team folder starts. dock is in City Hall too, which stays shared. The owner's account uses
    relevance."""

    first_ids = (("auth_user", 934300), ("feeds", 993004300), ("team_team", 934300))

    def setUp(self):
        super().setUp()
        self.port, self.schools, self.dock = (self.site(name) for name in ("port", "schools", "dock"))
        self.receipts = self.team_folder("Receipts", feeds=[self.port])
        self.personal = self.team_folder("Personal", feeds=[self.schools, self.dock])
        self.add_sites(self.city_hall, self.dock)
        self.team_key = self.key(self.owner, self.team_scope)

    def read(self, user, *read_times, **marked):
        """Reads sent as the clients send them, with the team's profile counted among those using relevance again
        first, as CountersMixin.read does for the reader's own."""
        add_relevance_account(self.owner.pk)
        return super().read(user, *read_times, **marked)

    def set_mode(self, folder, mode):
        answer = self.post(
            self.owner, "folders/read_mode", team_id=self.team.pk, folder_id=folder.pk, read_mode=mode
        )
        self.assertEqual(answer["code"], 1, answer)

    def waiting_titles(self):
        """{(who, story title)} of the reads waiting for the team's profile."""
        usernames = {user.pk: user.username for user in (self.owner, self.marta, self.rosa, self.tomas)}
        return {
            (usernames[int(note.split("|")[2])], self.story_titles[note.split("|")[0]])
            for note in self.waiting(self.owner, self.team_scope)
        }

    def rebuilt_sites(self, user):
        """The team's Sites tab as user sees it, once its profile is rebuilt."""
        self.start(self.owner, self.team_scope)
        self.assertIn(builder.refresh_profile(self.team_key), (builder.REBUILT, builder.UNCHANGED))
        return self.facts(self.sites(user, scope="team"))

    def taught_days_ago(self, days):
        """Every moment the team keeps of a read state beginning to teach (TeamSiteTaught) moved back to days ago, as
        if it had come then."""
        TeamSiteTaught.objects.filter(team=self.team, taught_since__isnull=False).update(
            taught_since=datetime.datetime.now() - datetime.timedelta(days=days)
        )
        Team.bump_folders_version(self.team.pk)


class Test_TeamRelevanceReading(ReadModesRelevanceMixin, TestCase):
    def test_a_read_in_a_personal_folder_teaches_the_team_nothing_and_one_in_read_receipts_teaches_with_who(
        self,
    ):
        opens, board, dock_vote = (
            self.story(self.port, "Port opens"),
            self.story(self.schools, "School board"),
            self.story(self.dock, "Dock vote"),
        )
        lunch = self.story(self.schools, "School lunch")
        self.set_mode(self.receipts, RECEIPTS)
        self.set_mode(self.personal, PERSONAL)

        self.read(self.rosa, (opens, 45), (board, 45), (dock_vote, 12), story_hash=(opens, board, dock_vote))
        self.read(self.owner, (lunch, 45), story_hash=(lunch,))

        # apps/relevance/test_read_modes.py: port is read in read receipts, and dock is in City Hall, shared, as
        # well as in Personal. schools is in Personal alone, so neither rosa's read of it nor the owner's is noted.
        self.assertEqual(self.waiting_titles(), {("rosa", "Port opens"), ("rosa", "Dock vote")})
        self.collect()
        self.assertEqual(
            self.learned(self.owner, self.team_scope),
            {("rosa", "Port opens", "read"): (45, False), ("rosa", "Dock vote", "open"): (12, False)},
        )
        self.assertEqual(self.learned(self.rosa, "personal"), {})

        # apps/relevance/test_read_modes.py: a press in the personal folder is a deliberate act for the team, and
        # teaches it with who pressed.
        self.pressed(self.tomas, lunch, 1)
        self.assertEqual(self.presses(lunch), {(self.owner.pk, self.team_scope): (1, self.tomas.pk)})

    def test_a_folder_turning_personal_keeps_what_the_team_learned_there_and_learns_nothing_more(self):
        board, lunch, bus = (
            self.story(self.schools, title) for title in ("School board", "School lunch", "School bus")
        )
        self.read(self.rosa, (board, 45), story_hash=(board,))
        self.collect()
        # apps/relevance/test_read_modes.py: tomas's read is noted while the folder is shared and collected only
        # after it turns personal: it was the team's when he read it.
        self.read(self.tomas, (lunch, 45), story_hash=(lunch,))

        self.set_mode(self.personal, PERSONAL)
        self.read(self.rosa, (bus, 45), story_hash=(bus,))
        self.collect()

        self.assertEqual(
            self.learned(self.owner, self.team_scope),
            {("rosa", "School board", "read"): (45, False), ("tomas", "School lunch", "read"): (45, False)},
        )

    def test_a_folder_leaving_personal_teaches_from_then_on_and_nothing_read_while_personal_ever_counts(self):
        old = [self.story(self.schools, "Old %s" % number, days_ago=4 + number) for number in range(6)]
        new = [self.story(self.schools, "New %s" % number, days_ago=1 + number * 0.3) for number in range(6)]
        self.train_site(self.owner, self.schools, 1)
        self.set_mode(self.personal, PERSONAL)
        self.read(self.rosa, *((story, 45) for story in old[:4]), story_hash=old[:4])

        self.set_mode(self.personal, RECEIPTS)

        # apps/relevance/test_read_modes.py: every story was published while the folder was personal, so the
        # habits have nothing of schools to measure yet.
        schools = self.rebuilt_sites(self.marta)["schools"]
        self.assertEqual((schools["stories"], schools["read"], schools["measured"]), (0, 0, False))

        # apps/relevance/test_read_modes.py: as if the folder stopped being personal three days ago, after the old
        # stories and before the new ones were published.
        self.taught_days_ago(3)
        self.read(self.rosa, *((story, 45) for story in new[:2]), story_hash=new[:2])
        self.collect()

        self.assertEqual(
            self.learned(self.owner, self.team_scope),
            {("rosa", "New 0", "read"): (45, False), ("rosa", "New 1", "read"): (45, False)},
        )
        # apps/relevance/test_read_modes.py: the habits measure how much of schools gets read on the six stories
        # published since, never on what rosa read while the folder was personal.
        schools = self.rebuilt_sites(self.marta)["schools"]
        self.assertEqual(
            (schools["stories"], schools["read"], schools["measured"], schools["long_reads"]), (6, 2, True, 2)
        )


class Test_TeamRelevanceHabits(ReadModesRelevanceMixin, TestCase):
    first_ids = (("auth_user", 934400), ("feeds", 993004400), ("team_team", 934400))

    def test_a_site_moved_out_of_a_personal_folder_counts_its_reading_only_from_the_move(self):
        old = [self.story(self.schools, "Old %s" % number, days_ago=4 + number) for number in range(6)]
        new = [self.story(self.schools, "New %s" % number, days_ago=1 + number * 0.3) for number in range(6)]
        self.train_site(self.owner, self.schools, 1)
        self.set_mode(self.receipts, RECEIPTS)
        self.set_mode(self.personal, PERSONAL)
        self.mark_read(self.rosa, *old[:4])

        # apps/relevance/test_read_modes.py: schools moves into Receipts, neither folder's mode changing, as if three
        # days ago, after the old stories and before the new ones were published.
        moved = self.post(
            self.owner,
            "folders/move_site",
            team_id=self.team.pk,
            feed_id=self.schools.pk,
            from_folder_id=self.personal.pk,
            to_folder_id=self.receipts.pk,
        )
        self.assertEqual(moved["code"], 1, moved)
        self.taught_days_ago(3)
        self.mark_read(self.rosa, *new[:2])

        schools = self.rebuilt_sites(self.marta)["schools"]

        self.assertEqual((schools["stories"], schools["read"], schools["measured"]), (6, 2, True))

    def test_each_read_state_of_a_site_counts_from_the_moment_its_own_reading_began_to_teach(self):
        old = [self.story(self.rival, "Old %s" % number, days_ago=4 + number) for number in range(6)]
        new = [self.story(self.rival, "New %s" % number, days_ago=1 + number * 0.3) for number in range(6)]
        self.train_site(self.owner, self.rival, 1)
        # apps/relevance/test_read_modes.py: rival is in Competitors, shared, for marta and the owner, and in
        # Personal for everyone, so rosa reads it on her own.
        self.add_sites(self.personal, self.rival)
        self.set_mode(self.personal, PERSONAL)
        self.mark_read(self.marta, old[0])
        self.mark_read(self.rosa, *old[1:5])

        self.set_mode(self.personal, RECEIPTS)
        self.taught_days_ago(3)
        self.mark_read(self.rosa, *new[:2])

        # apps/relevance/test_read_modes.py: the team's read state has taught all along, so every story is measured
        # and marta's read counts, while rosa's counts only since her reading began to teach.
        rival = self.rebuilt_sites(self.marta)["rival"]
        self.assertEqual((rival["stories"], rival["read"], rival["measured"]), (12, 3, True))

    def test_a_site_a_shared_folder_has_held_all_along_keeps_its_reading_when_another_folder_leaves_personal(
        self,
    ):
        dock = [self.story(self.dock, "Dock %s" % number, days_ago=1 + number) for number in range(6)]
        self.train_site(self.owner, self.dock, 1)
        self.set_mode(self.personal, PERSONAL)
        # apps/relevance/test_read_modes.py: dock is in City Hall too, shared, so rosa's reads are the team's.
        self.mark_read(self.rosa, *dock[:3])

        self.set_mode(self.personal, RECEIPTS)

        dock_facts = self.rebuilt_sites(self.marta)["dock"]
        self.assertEqual((dock_facts["stories"], dock_facts["read"], dock_facts["measured"]), (6, 3, True))

    def share_personal(self, *users):
        """Personal shared with these teammates and the owner, or with everyone when none are named."""
        audience = TeamFolder.AUDIENCE_CHOSEN if users else TeamFolder.AUDIENCE_EVERYONE
        answer = self.post(
            self.owner,
            "folders/audience",
            team_id=self.team.pk,
            folder_id=self.personal.pk,
            audience=audience,
            user_ids=[user.pk for user in users],
        )
        self.assertEqual(answer["code"], 1, answer)

    def test_a_moment_a_start_takes_from_the_team_reaches_a_site_map_built_before_the_start(self):
        old = [self.story(self.schools, "Old %s" % number, days_ago=4 + number) for number in range(6)]
        new = [self.story(self.schools, "New %s" % number, days_ago=1 + number * 0.3) for number in range(6)]
        self.train_site(self.owner, self.schools, 1)
        # apps/relevance/test_read_modes.py: Personal is marta's alone while it is personal, and the owner reads old
        # stories of schools on the team's read state there.
        self.share_personal(self.marta)
        self.set_mode(self.personal, PERSONAL)
        self.mark_read(self.owner, *old[:4])
        self.set_mode(self.personal, RECEIPTS)
        self.taught_days_ago(3)
        start_read_rows = read_rows.start_read_rows

        def with_the_site_map_read_first(team, holder_id, pairs):
            # apps/relevance/test_read_modes.py: a rebuild reads the team's site map once Personal is shared with
            # everyone and before rosa's and tomas's read states of schools start as copies of the team's.
            team_site_map(Team.objects.get(pk=team.pk))
            return start_read_rows(team, holder_id, pairs)

        with patch.object(read_rows, "start_read_rows", side_effect=with_the_site_map_read_first):
            self.share_personal()
        self.mark_read(self.rosa, *new[:2])

        schools = self.rebuilt_sites(self.marta)["schools"]

        # apps/relevance/test_read_modes.py: the six stories published since the team's moment, two of them read by
        # rosa, and none of the team's old reads her copy holds.
        self.assertEqual((schools["stories"], schools["read"], schools["measured"]), (6, 2, True))

    def test_the_sites_tab_measures_no_reading_of_a_reader_whose_moment_the_task_has_not_stamped_yet(self):
        old = [self.story(self.schools, "Old %s" % number, days_ago=4 + number) for number in range(6)]
        new = [self.story(self.schools, "New %s" % number, days_ago=1 + number * 0.3) for number in range(6)]
        self.train_site(self.owner, self.schools, 1)
        self.set_mode(self.personal, PERSONAL)
        self.mark_read(self.rosa, *old[:4])
        # apps/relevance/test_read_modes.py: the task that stamps when each read state began to teach is held back.
        self.patch(SettleTeamReadRows, "delay")

        self.set_mode(self.personal, RECEIPTS)

        schools = self.rebuilt_sites(self.marta)["schools"]
        self.assertEqual((schools["stories"], schools["read"], schools["measured"]), (0, 0, False))

        settle_read_rows(self.team.pk)
        self.taught_days_ago(3)
        self.mark_read(self.rosa, *new[:2])
        schools = self.rebuilt_sites(self.marta)["schools"]
        self.assertEqual((schools["stories"], schools["read"], schools["measured"]), (6, 2, True))

    def test_the_teams_habits_read_nobodys_reading_of_a_site_held_only_in_personal_folders(self):
        schools = [self.story(self.schools, "School %s" % number, days_ago=1 + number) for number in range(6)]
        port = [self.story(self.port, "Port %s" % number, days_ago=1 + number) for number in range(6)]
        for site in (self.schools, self.port):
            self.train_site(self.owner, site, 1)
        self.set_mode(self.receipts, RECEIPTS)
        self.set_mode(self.personal, PERSONAL)

        self.mark_read(self.rosa, *schools[:4], port[0])
        self.mark_read(self.tomas, *port[:3])

        facts = self.rebuilt_sites(self.rosa)

        # apps/relevance/test_read_modes.py: port's reading is everyone's own read state in read receipts, a story
        # read by anyone counting once. schools has no reading measured, so its affinity is its training's nudge
        # alone, never lowered for going unread.
        self.assertEqual(
            {title: (site["stories"], site["read"], site["measured"]) for title, site in facts.items()},
            {"port": (6, 3, True), "schools": (0, 0, False)},
        )
        self.assertEqual(facts["schools"]["affinity"], builder.AFFINITY_CAP * builder.SITE_TRAINING_NUDGE)


class Test_TeamRelevanceLists(ReadModesRelevanceMixin, TestCase):
    first_ids = (("auth_user", 934500), ("feeds", 993004500), ("team_team", 934500))

    def test_a_list_of_a_read_receipts_or_personal_site_holds_the_persons_own_unread_and_counts_in_their_list(
        self,
    ):
        opens, closes = self.story(self.port, "Port opens", 1), self.story(self.port, "Port closes", 2)
        board = self.story(self.schools, "School board", 1.5)
        lunch = self.story(self.schools, "School lunch", 2.5)
        self.set_mode(self.receipts, RECEIPTS)
        self.set_mode(self.personal, PERSONAL)
        self.unread(self.owner, self.rosa, self.tomas)
        everything = {"Port opens", "Port closes", "School board", "School lunch"}

        first = self.open_list(self.rosa, self.port, self.schools)
        self.assertEqual(set(self.tiers_of([first])), everything)
        # apps/relevance/test_read_modes.py: the stories it served are marked served in rosa's own list.
        info = snapshot_info_key(self.rosa.pk, first["relevance_snapshot"])
        self.assertEqual(
            [
                self.relevance_redis.hexists(info, "s" + story.story_hash)
                for story in (opens, closes, board, lunch)
            ],
            [True, True, True, True],
        )

        before = self.counted()
        self.read(self.tomas, (opens, 45), (board, 45), story_hash=(opens, board))
        # apps/relevance/test_read_modes.py: tomas opened no list, so his reads count nothing, and they take nothing
        # off rosa's.
        self.assertEqual(self.risen(before), {})
        self.assertEqual(set(self.tiers_of([self.open_list(self.rosa, self.port, self.schools)])), everything)
        self.assertEqual(
            set(self.tiers_of([self.open_list(self.tomas, self.port, self.schools)])),
            {"Port closes", "School lunch"},
        )

        before = self.counted()
        self.read(self.rosa, (opens, 45), (board, 45), story_hash=(opens, board))
        # apps/relevance/test_read_modes.py: both reads count in rosa's list, the personal folder's too, while only
        # the read receipts one teaches the team.
        self.assertEqual(
            self.risen(before), {**self.stories("opened", plain=2), **self.stories("read_long", plain=2)}
        )
        self.assertEqual(self.waiting_titles(), {("tomas", "Port opens"), ("rosa", "Port opens")})

    def test_the_measure_reads_a_sites_unread_on_the_persons_own_read_state(self):
        self.story(self.port, "Port opens", 1), self.story(self.port, "Port closes", 2)
        self.set_mode(self.receipts, RECEIPTS)
        self.assertEqual(self.reader_post(self.tomas, "mark_feed_as_read", feed_id=[self.port.pk])["code"], 1)

        class Index:
            def mget(self, body, index, _source):
                return {"docs": [{"_id": story_hash, "found": False} for story_hash in body["ids"]]}

        def measured(user):
            output = io.StringIO()
            with patch.object(relevance_measure, "discover_client", return_value=Index()):
                call_command("relevance_measure", user.username, "--score", str(self.port.pk), stdout=output)
            return output.getvalue()

        # apps/relevance/test_read_modes.py: tomas marked port read on his own read state, which nobody else's
        # shares.
        self.assertIn("unread: 0,", measured(self.tomas))
        self.assertIn("unread: 2,", measured(self.rosa))
