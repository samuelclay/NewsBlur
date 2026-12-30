package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.team.TeamCoverageRules.Arrangement
import com.newsblur.team.TeamCoverageRules.CellState
import com.newsblur.team.TeamCoverageRules.UnreadView
import com.newsblur.util.StateFilter
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamCoverage.kt: the team dialog's Coverage tab (TeamCoverageRules.kt, the web's common/team_coverage.js): what
// each folder shows by read mode (the team's count, each assignee's own, or for a personal folder only who is
// assigned), when a folder is called out and what the callout says, the arrangements and their order, who can press a
// cell, and Coverage after one of the viewer's own assignments.
class Test_TeamCoverage {
    private val day = 24 * 60 * 60L
    private val asOf = 1_796_180_260L
    private val maya = 23L
    private val devon = 24L
    private val priya = 25L
    private val noor = 27L

    // Test_TeamCoverage.kt: Coverage as GET /team/coverage answers it (apps/team/coverage.py team_coverage) for maya.
    // Labor is personal and carries counts it must never show; Budget sits inside City Hall.
    private fun coverage(canEdit: Boolean = true): TeamCoverage = requireNotNull(TeamCoverage.from(coverageJson(canEdit)))

    private fun coverageJson(
        canEdit: Boolean = true,
        staleDays: Int = 7,
    ): JsonObject =
        JsonParser
            .parseString(
                """{"code": 1, "team_id": 1, "as_of": $asOf, "can_edit": $canEdit, "stale_days": $staleDays,
                        "stale_days_editors": [23, 24],
                        "folders": [
                          {"id": 1, "parent_id": null, "title": "Harbor Dispatch", "path": [], "read_mode": "shared",
                           "audience": "everyone",
                           "own_sites": 0, "shows_reading": true, "assignees": [], "unread": {"ps": 0, "nt": 50, "ng": 0},
                            "unassigned": false, "stale": false},
                          {"id": 2, "parent_id": 1, "title": "City Hall", "path": ["City Hall"], "read_mode": "shared",
                           "audience": "everyone",
                           "own_sites": 4, "shows_reading": true, "assignees": [23, 24], "unread": {"ps": 2, "nt": 10, "ng": 3},
                           "last_read": {"user_id": 24, "date": ${asOf - 3600}, "username": "devon"}, "unassigned": false,
                            "stale": false},
                          {"id": 9, "parent_id": 2, "title": "Budget", "path": ["City Hall", "Budget"], "read_mode": "shared",
                           "audience": "everyone",
                           "own_sites": 1, "shows_reading": true, "assignees": [23], "unread": {"ps": 0, "nt": 5, "ng": 0},
                            "unassigned": false, "stale": false},
                          {"id": 3, "parent_id": 1, "title": "Courts", "path": ["Courts"], "read_mode": "receipts",
                           "audience": "everyone",
                           "own_sites": 3, "shows_reading": false, "assignees": [23, 25], "unread": null, "unassigned": false,
                            "stale": false,
                           "backlogs": [{"user_id": 23, "unread": {"ps": 0, "nt": 0, "ng": 2}, "recount_pending": false,
                            "last_read": ${asOf - 60}, "caught_up": true, "stale": false},
                                        {"user_id": 25, "unread": {"ps": 1, "nt": 3, "ng": 1}, "recount_pending": true,
                                         "last_read": ${asOf - 9 * day - 5}, "caught_up": false, "stale": true}],
                           "caught_up": 1, "stale_assignees": [25]},
                          {"id": 5, "parent_id": 1, "title": "Labor", "path": ["Labor"], "read_mode": "personal", "audience": [23, 25,
                           27],
                           "own_sites": 2, "shows_reading": false, "assignees": [27], "unread": {"ps": 0, "nt": 9, "ng": 0},
                            "unassigned": false, "stale": false},
                          {"id": 6, "parent_id": 1, "title": "Transit", "path": ["Transit"], "read_mode": "shared",
                           "audience": "everyone",
                           "own_sites": 3, "shows_reading": true, "assignees": [27], "unread": {"ps": 0, "nt": 40, "ng": 0},
                           "last_read": {"user_id": 26, "date": ${asOf - 7 * day}, "username": "jordan"}, "unassigned": false,
                            "stale": true},
                          {"id": 7, "parent_id": 1, "title": "Schools", "path": ["Schools"], "read_mode": "shared", "audience": [23, 24],
                           "own_sites": 2, "shows_reading": true, "assignees": [], "unread": {"ps": 0, "nt": 8, "ng": 0},
                            "unassigned": true, "stale": false}
                        ],
                        "people": [
                          {"user_id": 23, "username": "maya", "role": "owner", "assigned": [2, 9, 3], "last_read": ${asOf - 7200}},
                          {"user_id": 24, "username": "devon", "role": "manager", "assigned": [2], "last_read": ${asOf - 3600}},
                          {"user_id": 25, "username": "priya", "role": "member", "assigned": [3], "last_read": null},
                          {"user_id": 27, "username": "noor", "role": "member", "assigned": [5, 6], "last_read": null}
                        ]}""",
            ).asJsonObject

    private fun TeamCoverage.folder(title: String) = folders.first { it.title == title }

    private fun said(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    @Test
    fun test_a_shared_folder_shows_the_teams_count_a_read_receipts_one_each_assignees_own_and_a_personal_one_only_who_is_assigned() {
        val data = coverage()
        val cityHall = data.folder("City Hall")
        // Test_TeamCoverage.kt: still to read follows the reader's own story filter.
        assertEquals(2, TeamCoverageRules.stillToRead(cityHall, TeamCoverageRules.unreadView(StateFilter.BEST)))
        assertEquals(12, TeamCoverageRules.stillToRead(cityHall, TeamCoverageRules.unreadView(StateFilter.SOME)))
        assertEquals(15, TeamCoverageRules.stillToRead(cityHall, TeamCoverageRules.unreadView(StateFilter.ALL)))
        assertEquals(TeamCoverageRules.Reader.Named("devon"), TeamCoverageRules.lastReader(cityHall, maya))
        assertEquals(TeamCoverageRules.Reader.You, TeamCoverageRules.lastReader(cityHall, devon))
        // Test_TeamCoverage.kt: in read receipts each assignee's own backlog; a count waiting for their next visit is
        // shown as such and never as caught up; a caught up assignee's hidden stories still count where hidden ones do.
        val courts = data.folder("Courts")
        assertNull(TeamCoverageRules.stillToRead(courts, UnreadView.UNREAD))
        val priyas = TeamCoverageRules.backlogView(requireNotNull(TeamCoverageRules.backlog(courts, priya)), UnreadView.UNREAD)
        assertEquals(
            TeamCoverageRules.BacklogView(priya, 4, caughtUp = false, pending = true, lastRead = asOf - 9 * day - 5, stale = true),
            priyas,
        )
        val mayas = TeamCoverageRules.backlogView(requireNotNull(TeamCoverageRules.backlog(courts, maya)), UnreadView.ALL)
        assertTrue(mayas.caughtUp)
        assertEquals(2, mayas.count)
        assertEquals(TeamCoverageRules.CaughtUp(1, 2), TeamCoverageRules.caughtUpLine(courts))
        // Test_TeamCoverage.kt: a personal folder shows nothing of anyone's reading, even if an answer carried counts.
        val labor = data.folder("Labor")
        assertNull(TeamCoverageRules.stillToRead(labor, UnreadView.ALL))
        assertNull(TeamCoverageRules.backlog(labor, noor))
        assertNull(TeamCoverageRules.caughtUpLine(labor))
        assertEquals(
            listOf(
                TeamCoverageRules.LegendLine("shared", TeamCoverageRules.Shows.TEAM),
                TeamCoverageRules.LegendLine("receipts", TeamCoverageRules.Shows.EACH),
                TeamCoverageRules.LegendLine("personal", TeamCoverageRules.Shows.ASSIGNED),
            ),
            TeamCoverageRules.legend(TeamCoverageRules.columns(data)),
        )
        assertTrue(TeamCoverageRules.hasPending(TeamCoverageRules.columns(data)))
        // Test_TeamCoverage.kt: by person, noor's personal folder adds nothing to what she has still to read.
        val noors = TeamCoverageRules.personRows(data, UnreadView.UNREAD).first { it.person.userId == noor }
        assertEquals(40, noors.stillToRead)
    }

    @Test
    fun test_a_folder_is_called_out_by_whole_days_from_the_answers_own_time_and_the_callout_says_why() {
        assertEquals(7, TeamCoverageRules.daysBetween(asOf, asOf - 7 * day))
        assertEquals(6, TeamCoverageRules.daysBetween(asOf, asOf - 7 * day + 1))
        assertEquals(0, TeamCoverageRules.daysBetween(asOf, asOf + 30))
        val data = coverage()
        val needs = TeamCoverageRules.needs(data)
        assertEquals(listOf("Courts", "Transit", "Schools"), needs.map { it.folder.title })
        assertEquals(listOf("priya hasn't read Courts in 9 days."), TeamCoverageRules.needSentences(data, needs[0]).map { said(it) })
        assertEquals(
            listOf(
                "Nobody has read Transit in 7 days.",
                "noor is assigned.",
            ),
            TeamCoverageRules.needSentences(data, needs[1]).map {
                said(it)
            },
        )
        assertEquals(listOf("Schools has no one assigned."), TeamCoverageRules.needSentences(data, needs[2]).map { said(it) })
        assertTrue(needs[2].assign)
        assertFalse(needs[1].assign)
        assertEquals("3 folders need someone", said(TeamCoverageRules.calloutTitle(needs.size)))
        // Test_TeamCoverage.kt: by person, the folders called out for someone are theirs to see in amber.
        val rows = TeamCoverageRules.personRows(data, UnreadView.UNREAD)
        assertEquals(listOf<Long?>(3), rows.first { it.person.userId == priya }.stale)
        assertEquals(listOf<Long?>(6), rows.first { it.person.userId == noor }.stale)
        // Test_TeamCoverage.kt: a teammate who can't change the days reads them and who can.
        val (value, detail) = TeamCoverageRules.staleDaysText(coverage(canEdit = false))
        assertEquals("After 7 days", said(value))
        assertEquals("Set by maya and devon", said(detail))
        assertEquals(listOf(3, 5, 7, 14, 30), TeamCoverageRules.staleChoices(5))
    }

    @Test
    fun test_the_arrangements_keep_the_servers_order_and_the_grid_is_offered_only_where_it_fits() {
        assertEquals(listOf(Arrangement.GRID, Arrangement.FOLDER, Arrangement.PERSON), TeamCoverageRules.arrangements(wide = true))
        assertEquals(listOf(Arrangement.FOLDER, Arrangement.PERSON), TeamCoverageRules.arrangements(wide = false))
        assertEquals(Arrangement.GRID, TeamCoverageRules.arrangement(null, wide = true))
        assertEquals(Arrangement.FOLDER, TeamCoverageRules.arrangement(null, wide = false))
        // Test_TeamCoverage.kt: the grid picked on a tablet turned upright as a phone lists by folder.
        assertEquals(Arrangement.FOLDER, TeamCoverageRules.arrangement(Arrangement.GRID, wide = false))
        assertEquals(Arrangement.PERSON, TeamCoverageRules.arrangement(Arrangement.PERSON, wide = true))
        // Test_TeamCoverage.kt: folders in the server's order, the top level folder only when sites sit directly in it.
        val data = coverage()
        assertEquals(
            listOf("City Hall", "Budget", "Courts", "Labor", "Transit", "Schools"),
            TeamCoverageRules.columns(data).map { it.title },
        )
        val rows = TeamCoverageRules.personRows(data, UnreadView.UNREAD)
        assertEquals(listOf("maya", "devon", "priya", "noor"), rows.map { it.person.username })
        assertEquals(listOf("City Hall", "Budget", "Courts"), rows[0].folders.map { it.title })
    }

    @Test
    fun test_a_teammates_row_sums_their_folders_without_counting_a_folder_inside_another_twice() {
        val rows = TeamCoverageRules.personRows(coverage(), UnreadView.UNREAD)
        // Test_TeamCoverage.kt: maya: City Hall's 12 already hold Budget's 5; Courts adds her own 0; her last read is
        // her latest, here her own read receipts read a minute ago.
        val mayas = rows.first { it.person.userId == maya }
        assertEquals(12, mayas.stillToRead)
        assertEquals(asOf - 60, mayas.lastRead)
        val priyas = rows.first { it.person.userId == priya }
        assertEquals(4, priyas.stillToRead)
        assertTrue(priyas.pending)
    }

    @Test
    fun test_each_cell_says_assigned_gets_it_or_doesnt_and_only_someone_who_may_edit_presses_one() {
        val data = coverage()
        val labor = data.folder("Labor")
        val people = data.people.associateBy { it.userId }
        assertEquals(
            TeamCoverageRules.Cell(CellState.ASSIGNED, true),
            TeamCoverageRules.cell(data, people.getValue(noor), labor, labor.assignees),
        )
        assertEquals(
            TeamCoverageRules.Cell(CellState.OPEN, true),
            TeamCoverageRules.cell(data, people.getValue(priya), labor, labor.assignees),
        )
        assertEquals(
            TeamCoverageRules.Cell(CellState.NONE, false),
            TeamCoverageRules.cell(data, people.getValue(devon), labor, labor.assignees),
        )
        val reading = coverage(canEdit = false)
        assertEquals(
            TeamCoverageRules.Cell(CellState.OPEN, false),
            TeamCoverageRules.cell(reading, people.getValue(priya), labor, labor.assignees),
        )
        // Test_TeamCoverage.kt: while an assignment is out the cell shows the list being sent.
        assertEquals(CellState.ASSIGNED, TeamCoverageRules.cell(data, people.getValue(priya), labor, listOf(noor, priya)).state)
    }

    @Test
    fun test_an_assignment_draws_coverage_from_the_answer_by_folder_id_and_keeps_only_the_backlogs_of_who_stays() {
        val data = coverage()
        // Test_TeamCoverage.kt: the folder listing an assignment of Courts to maya alone answers with; its other
        // folders carry assignees from a moment before, which must not be taken.
        val listing =
            requireNotNull(
                TeamFolderListing.from(
                    JsonParser
                        .parseString(
                            """{"folders": [{"id": 3, "parent_id": 1, "title": "Courts", "assignees": [23], "sites": [{"feed_id": 74}]},
                                            {"id": 2, "parent_id": 1, "title": "City Hall", "assignees": [], "sites": []}]}""",
                        ).asJsonObject,
                ),
            )
        val after = TeamCoverageRules.afterAssign(data, listing, 3)
        val courts = after.folder("Courts")
        assertEquals(listOf(maya), courts.assignees)
        assertEquals(listOf(maya), courts.backlogs?.map { it.userId })
        assertTrue(courts.staleAssignees.isEmpty())
        assertEquals(listOf(maya, devon), after.folder("City Hall").assignees)
        assertEquals(listOf<Long>(2, 9, 3), after.people.first { it.userId == maya }.assigned)
        assertEquals(emptyList<Long>(), after.people.first { it.userId == priya }.assigned)
        // Test_TeamCoverage.kt: a folder holding sites with nobody left on it is unassigned at once.
        val nobody =
            requireNotNull(
                TeamFolderListing.from(
                    JsonParser
                        .parseString(
                            """{"folders": [{"id": 6, "parent_id": 1, "title": "Transit", "assignees": []}]}""",
                        ).asJsonObject,
                ),
            )
        assertTrue(TeamCoverageRules.afterAssign(data, nobody, 6).folder("Transit").unassigned)
    }

    // Test_TeamCoverage.kt: the dialog's side of Coverage, with each request held until the test answers it.
    private class HeldServer : TeamCoverageSource.Host {
        val sent = mutableListOf<TeamRequests.Request>()
        private val answers = mutableListOf<CompletableDeferred<TeamApi.Answer>>()

        override fun teamId(): Long = 1

        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            sent += request
            return CompletableDeferred<TeamApi.Answer>().also { answers += it }.await()
        }

        override fun refusal(answer: TeamApi.Answer): String = answer.message ?: "refused"

        override fun changed(saved: Boolean?) = Unit

        override fun settle() = Unit

        fun answer(
            index: Int,
            body: JsonObject,
        ) {
            answers[index].complete(TeamApi.Answer(1, null, null, body))
        }
    }

    @Test
    fun test_a_coverage_read_never_draws_over_a_newer_stale_days_setting_and_a_change_of_role_drops_whatever_is_out() =
        runTest {
            val server = HeldServer()
            val order = TeamChangeOrder()
            val source = TeamCoverageSource(order, this, server)
            source.teamRead(1, "owner")
            source.load()
            runCurrent()
            server.answer(0, coverageJson(staleDays = 7))
            runCurrent()
            // Test_TeamCoverage.kt: a read goes out, then the owner picks 14 days before it answers.
            source.load()
            runCurrent()
            assertTrue(source.saveStaleDays(14))
            runCurrent()
            assertEquals("/team/coverage/stale_days", server.sent[2].path)
            server.answer(2, coverageJson(staleDays = 14))
            runCurrent()
            server.answer(1, coverageJson(staleDays = 7))
            runCurrent()
            assertEquals(14, source.coverage?.staleDays)
            // Test_TeamCoverage.kt: the read that answered late is asked again, now that the setting is in.
            assertEquals(4, server.sent.size)
            server.answer(3, coverageJson(staleDays = 14))
            runCurrent()
            // Test_TeamCoverage.kt: asked while a change is out, Coverage is read once it is in, not before.
            assertTrue(source.saveStaleDays(30))
            source.load()
            runCurrent()
            assertEquals(5, server.sent.size)
            server.answer(4, coverageJson(staleDays = 30))
            runCurrent()
            assertEquals(30, source.coverage?.staleDays)
            assertEquals(6, server.sent.size)
            server.answer(5, coverageJson(staleDays = 30))
            runCurrent()
            // Test_TeamCoverage.kt: an assignment goes out after a new setting (TeamFoldersPane.coverageAssign), so the
            // setting's answer is the older one: Coverage waits for the assignment and is read again once it is in.
            assertTrue(source.saveStaleDays(21))
            val assignment = order.change()
            runCurrent()
            server.answer(6, coverageJson(staleDays = 21))
            runCurrent()
            assertEquals(30, source.coverage?.staleDays)
            assertFalse(order.coverageDue())
            assertEquals(TeamChangeOrder.Answer.NEWEST, order.answered(assignment))
            assertTrue(order.coverageDue())
            source.load()
            runCurrent()
            server.answer(7, coverageJson(staleDays = 21))
            runCurrent()
            assertEquals(21, source.coverage?.staleDays)

            // Test_TeamCoverage.kt: the owner hands the team over and is a manager now, with a read and a save out.
            source.load()
            assertTrue(source.saveStaleDays(7))
            runCurrent()
            assertTrue(source.teamRead(1, "manager"))
            assertNull(source.coverage)
            server.answer(9, coverageJson(staleDays = 7))
            server.answer(8, coverageJson(staleDays = 21))
            runCurrent()
            assertNull(source.coverage)
            // Test_TeamCoverage.kt: Coverage is read again for the role the viewer has now, and only that read is drawn.
            assertEquals(11, server.sent.size)
            server.answer(10, coverageJson(canEdit = false, staleDays = 7))
            runCurrent()
            assertFalse(requireNotNull(source.coverage).canEdit)
            assertFalse(source.teamRead(1, "manager"))
        }
}
