package com.newsblur.team

import com.newsblur.team.TeamFixture.DEVON
import com.newsblur.team.TeamFixture.JORDAN
import com.newsblur.team.TeamFixture.MAYA
import com.newsblur.team.TeamFixture.NOOR
import com.newsblur.team.TeamFixture.PRIYA
import com.newsblur.team.TeamReadStatus.Name
import com.newsblur.team.TeamReadStatus.Pill
import com.newsblur.team.TeamReadStatus.Sentence
import com.newsblur.team.TeamReadStatus.UndoResult
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

// Test_TeamReadStatus.kt: the rules of what the app says about reading on a team (TeamReadStatus.kt), the web's
// common/team_read_status.js, which node/tests/team_read_status.test.js protects there.
class Test_TeamReadStatus {
    private val team = TeamFixture.team()
    private val members = team.members

    @Test
    fun test_a_shared_storys_pill_names_its_first_reader_counts_the_rest_and_says_nothing_until_someone_reads_it() {
        // Test_TeamReadStatus.kt: team_reads come in any order; the first reader is the earliest.
        val reads = listOf(listOf(PRIYA, 300L), listOf(DEVON, 100L), listOf(77L, 200L))
        val pill = TeamReadStatus.pill(reads, members, MAYA, "shared", null) as Pill.ReadBy

        assertEquals(Name.Username("devon"), pill.first)
        assertEquals(2, pill.others)
        assertEquals(listOf(DEVON, 77L, PRIYA), pill.readers.map { it.userId })
        assertEquals("Someone who left and isn't named", Name.FormerTeammate, pill.readers[1].name)
        assertEquals(
            "The story list's team_former_readers name them",
            Name.Username("sam"),
            TeamReadStatus.readers(reads, members, MAYA, mapOf("77" to "sam"))[1].name,
        )
        assertEquals(Name.You, (TeamReadStatus.pill(listOf(listOf(MAYA, 5L)), members, MAYA, "shared", null) as Pill.ReadBy).first)

        assertNull("Not a team story for this reader", TeamReadStatus.pill(null, members, MAYA, "shared", null))
        assertNull("Nobody has read it", TeamReadStatus.pill(emptyList(), members, MAYA, "shared", null))
    }

    @Test
    fun test_a_read_receipts_pill_counts_only_people_who_get_the_site_and_a_personal_site_says_nothing() {
        val receivers = team.siteReceivers.getValue("295")
        val reads = listOf(listOf(DEVON, 1L), listOf(PRIYA, 2L), listOf(MAYA, 3L))
        val pill = TeamReadStatus.pill(reads, members, MAYA, "receipts", receivers) as Pill.Receipts

        assertEquals("priya no longer gets Competitors, so she is neither counted nor named", 2, pill.count)
        assertEquals(3, pill.total)
        assertEquals(listOf(DEVON, MAYA), pill.readers.map { it.userId })
        assertEquals(listOf(DEVON, MAYA), TeamReadStatus.readByLine(reads, members, MAYA, "receipts", receivers).map { it.userId })
        assertNull(TeamReadStatus.pill(listOf(listOf(PRIYA, 2L)), members, MAYA, "receipts", receivers))

        assertNull(TeamReadStatus.pill(reads, members, MAYA, "personal", null))
        assertEquals(emptyList<TeamReadStatus.Reader>(), TeamReadStatus.readByLine(reads, members, MAYA, "personal", null))
    }

    @Test
    fun test_how_long_ago_a_read_was_moves_from_just_now_to_minutes_hours_and_days() {
        assertEquals(TeamReadStatus.Ago.JustNow, TeamReadStatus.ago(59))
        assertEquals(TeamReadStatus.Ago.Minutes(1), TeamReadStatus.ago(60))
        assertEquals(TeamReadStatus.Ago.Hours(2), TeamReadStatus.ago(2 * 60 * 60 + 5))
        assertEquals(TeamReadStatus.Ago.Days(3), TeamReadStatus.ago(3 * 24 * 60 * 60))
        assertEquals("A clock running behind the server says just now", TeamReadStatus.Ago.JustNow, TeamReadStatus.ago(-30))
    }

    @Test
    fun test_a_banner_never_promises_more_privacy_than_the_least_private_site_in_its_river() {
        val schools = team.folders.getValue("Harbor Dispatch - Schools")
        val banner = TeamBanners.forFolder(team, listOf("Harbor Dispatch", "Schools"), MAYA)!!
        assertEquals("MakeUseOf is also in City Hall, so Schools is read with the team there", Sentence.Mixed(1), banner.sentence)
        assertEquals(TeamReadStatus.Title.Folder("Harbor Dispatch"), banner.title)
        assertEquals("An assignee who left the team is not named", listOf(Name.Username("noor")), banner.assigned)

        val onlyPersonal = TeamReadStatus.riverReading(schools, team.folders.values, listOf("103"), team.sites, team.siteReaders)
        assertEquals("personal", onlyPersonal.mode)
        assertEquals(
            "own",
            TeamReadStatus.riverReading(schools, team.folders.values, listOf("103", "295"), team.sites, team.siteReaders).mode,
        )
        assertEquals("A folder with no sites goes by its folders", "mixed", TeamReadStatus.riverReading(team.root!!, team.folders.values, emptyList(), team.sites, team.siteReaders).mode)
    }

    @Test
    fun test_a_shared_banner_counts_the_people_who_read_with_the_team_only_when_every_site_has_the_same() {
        val cityHall = TeamBanners.forFolder(team, listOf("Harbor Dispatch", "City Hall"), DEVON)!!
        assertEquals(Sentence.Shared(5), cityHall.sentence)
        assertEquals(listOf(Name.Username("maya"), Name.You), cityHall.assigned)

        val readers = team.siteReaders + ("113" to listOf(MAYA, DEVON))
        val folder = team.folders.getValue("Harbor Dispatch - City Hall")
        assertEquals("shared_by_site", TeamReadStatus.riverReading(folder, team.folders.values, listOf("84", "113"), team.sites, readers).mode)
        assertEquals(
            Sentence.Shared(2),
            TeamReadStatus.banner(false, folder, "shared", 2, 0, team, MAYA)!!.sentence,
        )
        assertNull("A list of the person's own gets no banner", TeamBanners.forFolder(team, listOf("Reading"), MAYA))
    }

    @Test
    fun test_a_sites_banner_names_the_team_folder_read_in_its_own_mode_and_counts_by_that_mode() {
        val makeUseOf = TeamBanners.forSite(team, "84", MAYA)!!
        assertEquals(TeamReadStatus.Title.SiteIn("Harbor Dispatch", "City Hall"), makeUseOf.title)
        assertEquals(Sentence.Shared(5), makeUseOf.sentence)

        assertEquals(Sentence.Receipts(3), TeamBanners.forSite(team, "295", MAYA)!!.sentence)
        assertEquals("Schools goes to all five", Sentence.Personal(5), TeamBanners.forSite(team, "103", MAYA)!!.sentence)
        assertNull(TeamBanners.forSite(team, "373", MAYA))
    }

    @Test
    fun test_a_read_receipts_or_personal_folders_mark_counts_its_own_sites_read_more_shared() {
        val schools = team.folders.getValue("Harbor Dispatch - Schools")
        assertEquals(TeamReadStatus.ModeMark("personal", 1), TeamFeedList.modeMark(team, schools))
        assertEquals(
            TeamReadStatus.ModeMark("receipts", 0),
            TeamFeedList.modeMark(team, team.folders.getValue("Harbor Dispatch - Competitors")),
        )
        assertNull(TeamFeedList.modeMark(team, team.folders.getValue("Harbor Dispatch - City Hall")))
    }

    @Test
    fun test_a_mark_asks_only_when_it_reaches_another_teammate_counting_each_once_and_says_when_it_is_mixed() {
        val cityHall = TeamReadStatus.markQuestion(listOf("84", "113"), team.siteReaders, MAYA, "City Hall")!!
        assertEquals(4, cityHall.teammates)
        assertEquals(false, cityHall.mixed)

        val everything = TeamReadStatus.markQuestion(listOf("84", "373"), team.siteReaders, MAYA, "All Site Stories")!!
        assertEquals(true, everything.mixed)

        assertNull("Read receipts and personal sites are each person's own", TeamReadStatus.markQuestion(listOf("295", "103"), team.siteReaders, MAYA, "Competitors"))
        assertNull(TeamReadStatus.markQuestion(listOf("373"), team.siteReaders, MAYA, "Reading"))
        assertNull("The reader alone reads it", TeamReadStatus.markQuestion(listOf("84"), mapOf("84" to listOf(MAYA)), MAYA, "MakeUseOf"))
    }

    @Test
    fun test_the_notice_after_a_mark_needs_an_undo_record_and_a_teammate_and_undo_says_what_it_put_back() {
        assertEquals(
            TeamReadStatus.Notice(12, 4, TeamReadStatus.Scope.ALL, "City Hall"),
            TeamReadStatus.markNotice(1, 12, 4, TeamReadStatus.Scope.ALL, "City Hall"),
        )
        assertNull(TeamReadStatus.markNotice(1, 12, 0, TeamReadStatus.Scope.ALL, "City Hall"))
        assertNull(TeamReadStatus.markNotice(1, null, 4, TeamReadStatus.Scope.ALL, "City Hall"))
        assertNull(TeamReadStatus.markNotice(-1, 12, 4, TeamReadStatus.Scope.ALL, "City Hall"))

        assertEquals(UndoResult.Undone, TeamReadStatus.undoResult(1, null, 4, 0))
        assertEquals(UndoResult.UndoneExcept(1), TeamReadStatus.undoResult(1, null, 3, 1))
        assertEquals(UndoResult.NothingUndone, TeamReadStatus.undoResult(1, null, 0, 2))
        assertEquals(
            UndoResult.Refused("That change was already undone."),
            TeamReadStatus.undoResult(-1, "That change was already undone.", 0, 0),
        )
        assertEquals(UndoResult.NoAnswer, TeamReadStatus.undoResult(null, null, 0, 0))
    }

    @Test
    fun test_a_teammates_read_heard_live_adds_them_once_and_leaves_stories_that_are_not_team_stories() {
        val reads = listOf(listOf(DEVON, 100L))
        assertEquals(listOf(listOf(DEVON, 100L), listOf(JORDAN, 200L)), TeamReadStatus.withReader(reads, JORDAN, 200L))
        assertNull("Each person keeps their first read", TeamReadStatus.withReader(reads, DEVON, 300L))
        assertNull(TeamReadStatus.withReader(null, NOOR, 1L))
    }
}
