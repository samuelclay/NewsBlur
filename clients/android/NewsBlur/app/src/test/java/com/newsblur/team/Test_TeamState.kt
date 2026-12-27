package com.newsblur.team

import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamFixture.DEVON
import com.newsblur.team.TeamFixture.MAYA
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamState.kt: what the app keeps of the feed list's team keys (TeamState.kt), read through the same parser the
// sync uses (FeedFolderResponse.java), and what it keeps offline.
class Test_TeamState {
    @Test
    fun test_an_account_on_no_team_or_an_older_server_has_no_team_and_its_feed_list_reads_as_before() {
        val casey =
            TeamFixture.response(
                """{"authenticated": true, "folders": [373, {"Reading": [310]}], "feeds": {"373": {"id": 373}, "310": {"id": 310}}}""",
            )
        assertNull(casey.teamState)
        assertEquals(setOf("373", "310"), casey.feeds.map { it.feedId }.toSet())

        // Test_TeamState.kt: team folders with no top level entry, as from a server that changed its keys, are no team.
        val noRoot = TeamFixture.response(TeamFixture.feedList(teamFolders = """{"Harbor Dispatch - City Hall": {"id": 2}}"""))
        assertNull(noRoot.teamState)
        assertEquals(6, noRoot.folders.size)
    }

    @Test
    fun test_the_team_comes_from_the_top_level_entry_even_when_its_folder_is_titled_apart_from_the_team() {
        // Test_TeamState.kt: a teammate with a folder of their own named like the team sees "<team> (Team)".
        val team = TeamFixture.team(TeamFixture.feedList(rootTitle = "Harbor Dispatch (Team)"))

        assertEquals("Harbor Dispatch (Team)", team.rootTitle)
        assertEquals("Harbor Dispatch", team.teamName)
        assertEquals(1L, team.teamId)
        assertTrue(team.canEdit)
        assertEquals(listOf("maya", "devon", "priya", "jordan", "noor"), team.members.map { it.username })
        assertEquals("City Hall", team.folderAtPath(listOf("Harbor Dispatch (Team)", "City Hall"))?.title)
        assertNull(team.folderAtPath(listOf("Reading")))
    }

    @Test
    fun test_only_the_team_folders_sites_are_kept_by_folder_and_a_site_placed_twice_is_listed_in_both() {
        val team = TeamFixture.team()

        assertEquals(listOf("84", "113"), team.folderFeeds["Harbor Dispatch - City Hall"])
        assertEquals(listOf("103", "84"), team.folderFeeds["Harbor Dispatch - Schools"])
        assertFalse("The person's own Reading folder is never the team's", team.folderFeeds.keys.any { it.contains("Reading") })
        assertEquals(listOf("City Hall", "Schools"), team.foldersHolding("84").map { it.title })
        assertEquals(listOf("84", "113", "295", "9", "103"), team.subtreeFeeds(team.root!!))
    }

    @Test
    fun test_a_site_is_the_teams_in_every_read_mode_and_an_older_server_without_site_modes_answers_from_team_sites() {
        val team = TeamFixture.team()
        assertEquals("personal", team.siteMode("103"))
        assertTrue(team.isTeamSite("103"))
        assertFalse(team.isTeamSite("373"))

        val older = TeamFixture.team(TeamFixture.feedList(siteModes = null))
        assertNull(older.siteModes)
        assertEquals("receipts", older.siteMode("295"))
        assertFalse("Without team_site_modes a personal site is in none of the keys", older.isTeamSite("103"))
    }

    @Test
    fun test_folders_audiences_assignees_and_who_muted_a_site_are_read_and_unexpected_values_skipped() {
        val team = TeamFixture.team()
        val competitors = team.folders.getValue("Harbor Dispatch - Competitors")

        assertEquals("receipts", competitors.readMode)
        assertEquals(listOf(MAYA, DEVON, TeamFixture.JORDAN), competitors.audience)
        assertNull(team.folders.getValue("Harbor Dispatch - City Hall").audience)
        assertEquals("devon", team.mutedBy["9"])
        assertNull(team.mutedBy["373"])

        val odd =
            TeamFixture.team(
                TeamFixture.feedList(
                    teamFolders =
                        TeamFixture.TEAM_FOLDERS
                            .replace(
                                "\"assignees\": [23, 24]",
                                "\"assignees\": [23, \"devon\", null]",
                            ).replace("\"read_mode\": \"personal\",", ""),
                ),
            )
        assertEquals(listOf(MAYA), odd.folders.getValue("Harbor Dispatch - City Hall").assignees)
        assertEquals("A folder without a read mode reads as shared", "shared", odd.folders.getValue("Harbor Dispatch - Schools").readMode)
    }

    @Test
    fun test_the_team_kept_offline_reads_back_as_the_feed_list_gave_it() {
        val team = TeamFixture.team()
        val restored = requireNotNull(TeamState.fromStoredJson(team.toStoredJson()))

        assertEquals(team.rootTitle, restored.rootTitle)
        assertEquals(team.folders, restored.folders)
        assertEquals(team.members, restored.members)
        assertEquals(team.sites, restored.sites)
        assertEquals(team.siteModes, restored.siteModes)
        assertEquals(team.siteReaders, restored.siteReaders)
        assertEquals(team.siteReceivers, restored.siteReceivers)
        assertEquals(team.mutedBy, restored.mutedBy)
        assertEquals(team.folderFeeds, restored.folderFeeds)
        assertNull(TeamState.fromStoredJson("not json"))
        assertNull(TeamState.fromStoredJson(null))
    }

    @Test
    fun test_a_dialog_opened_for_one_team_finds_no_team_once_a_sync_brings_in_another() {
        val db = mockk<BlurDatabaseHelper>(relaxed = true)
        val prefs = mockk<PrefsRepo>(relaxed = true)
        try {
            TeamStateStore.replace(TeamFixture.team(), TeamStateStore.generation(), db, prefs)
            assertEquals(1L, TeamStateStore.peek(1L)?.teamId)

            // Test_TeamState.kt: the person's feed list now roots another team (id 2) under the same title.
            val other = TeamFixture.feedList().replace("\"team_id\": 1", "\"team_id\": 2")
            TeamStateStore.replace(TeamFixture.team(other), TeamStateStore.generation(), db, prefs)
            assertNull(TeamStateStore.peek(1L))
            assertEquals(2L, TeamStateStore.peek(2L)?.teamId)
        } finally {
            TeamStateStore.clear()
        }
    }

    @Test
    fun test_removingLastLivePresenceEntryDoesNotFallBackToStaleFeedListPresence() {
        val db = mockk<BlurDatabaseHelper>(relaxed = true)
        val prefs = mockk<PrefsRepo>(relaxed = true)
        try {
            val jsonWithPresence =
                TeamFixture.feedList().replace(
                    "\"team_site_receivers\":",
                    "\"team_presence\": {\"24\": {\"place\": \"folder:2\", \"since\": 1700000000}}, \"team_site_receivers\":",
                )
            val teamWithPresence = TeamFixture.team(jsonWithPresence)
            TeamStateStore.replace(teamWithPresence, TeamStateStore.generation(), db, prefs)
            assertEquals(setOf(DEVON), TeamStateStore.presence().keys)

            // When devon leaves (place = "none"), livePresence becomes empty and must NOT fall back to state.teamPresence.
            TeamStateStore.updatePresence(DEVON, "none", 1_700_000_060L)
            assertTrue("Presence must stay empty after last live entry is removed", TeamStateStore.presence().isEmpty())
        } finally {
            TeamStateStore.clear()
        }
    }
}
