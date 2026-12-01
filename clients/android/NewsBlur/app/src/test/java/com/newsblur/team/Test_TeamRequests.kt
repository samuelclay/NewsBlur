package com.newsblur.team

import com.google.gson.JsonParser
import com.newsblur.team.TeamRequests.Destination
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamRequests.kt: what the team menus send (TeamRequests.kt, as the web's reader.js team_menu_action and
// reader_move_to_team.js send it), what they do with the answer, and what Move to team's preview says and allows
// (MoveToTeamPreview.kt).
class Test_TeamRequests {
    private val team = TeamFixture.team()
    private val root = requireNotNull(team.root)
    private val cityHall = requireNotNull(team.folderAtPath(listOf("Harbor Dispatch", "City Hall")))
    private val competitors = requireNotNull(team.folderAtPath(listOf("Harbor Dispatch", "Competitors")))

    private fun TeamRequests.Request.param(name: String): String? = params.firstOrNull { it.first == name }?.second

    private fun TeamRequests.Request.names(): List<String> = params.map { it.first }

    @Test
    fun test_the_top_level_folder_is_never_sent_by_id_so_the_server_takes_its_own() {
        assertEquals(listOf("team_id", "url"), TeamRequests.addSite(team, root, " https://example.com/feed ").names())
        assertEquals("https://example.com/feed", TeamRequests.addSite(team, root, " https://example.com/feed ").param("url"))
        assertEquals(listOf("team_id", "title"), TeamRequests.createFolder(team, root, "Zz Android check").names())
        assertEquals(listOf("team_id", "folder_id"), TeamRequests.moveFolder(team, cityHall, root).names())
        assertEquals(listOf("team_id", "feed_id", "from_folder_id"), TeamRequests.moveSite(team, "84", cityHall, root).names())

        val inside = TeamRequests.createFolder(team, cityHall, "Zoning")
        assertEquals("1", inside.param("team_id"))
        assertEquals("2", inside.param("parent_id"))
        val between = TeamRequests.moveSite(team, "84", cityHall, competitors)
        assertEquals("2", between.param("from_folder_id"))
        assertEquals("8", between.param("to_folder_id"))
        assertEquals("2", TeamRequests.removeSite(team, cityHall, "84").param("folder_id"))
        assertEquals("2", TeamRequests.deleteFolder(team, cityHall).param("folder_id"))
    }

    @Test
    fun test_move_to_team_names_what_moves_and_sends_an_existing_destination_by_id_the_top_level_folder_included() {
        val folder = TeamRequests.moveToTeam(team, listOf("Reading", "Local"), null, Destination.Existing(root))
        assertEquals(listOf("Reading", "Local"), JsonParser.parseString(folder.param("folder_path")).asJsonArray.map { it.asString })
        assertNull(folder.param("feed_id"))
        // Test_TeamRequests.kt: without to_folder_id the server would make a new folder of the moved folder's title.
        assertEquals("1", folder.param("to_folder_id"))
        assertTrue(folder.post)

        val site = TeamRequests.moveToTeamPreview(team, null, "373", Destination.New("  Zz Android check "))
        assertEquals("373", site.param("feed_id"))
        assertEquals("Zz Android check", site.param("title"))
        assertNull(site.param("to_folder_id"))
        assertFalse(site.post)
    }

    @Test
    fun test_a_refusal_shows_the_servers_words_and_one_for_something_gone_reads_the_feed_list_again() {
        val done = TeamRequests.outcome(TeamApi.Answer(1, null, null, null))
        assertEquals(TeamRequests.Outcome(ok = true, message = null, reload = true), done)

        val taken = TeamRequests.outcome(TeamApi.Answer(-1, "folder_title_taken", "There's already a team folder named Courts.", null))
        assertEquals(TeamRequests.Outcome(ok = false, message = "There's already a team folder named Courts.", reload = false), taken)

        val gone = TeamRequests.outcome(TeamApi.Answer(-1, "not_found", "That team folder or site wasn't found.", null))
        assertTrue(gone.reload)
        assertFalse(gone.ok)

        assertEquals(
            TeamRequests.Outcome(ok = false, message = null, reload = false),
            TeamRequests.outcome(TeamApi.Answer(-1, "not_allowed", " ", null)),
        )
        assertEquals(
            TeamRequests.Outcome(ok = false, message = null, reload = false),
            TeamRequests.outcome(TeamApi.Answer(null, null, null, null)),
        )
    }

    private fun preview(json: String): MoveToTeamPreview? = MoveToTeamPreview.parse(JsonParser.parseString(json).asJsonObject)

    @Test
    fun test_the_preview_says_what_each_site_does_and_names_folders_by_their_last_title() {
        val preview =
            requireNotNull(
                preview(
                    """{"code": 1,
                    "sites": [
                      {"feed_id": 373, "feed_title": "Own", "action": "moves", "also_leaves": [["Reading", "Local"]]},
                      {"feed_id": 84, "feed_title": "MakeUseOf", "action": "already_in_folder",
                        "in_team_folders": [["Harbor Dispatch", "City Hall"], ["Harbor Dispatch", "Schools"]]},
                      {"feed_id": 5, "feed_title": "Briefing", "action": "stays_private", "message": "Briefing feeds stay yours."}
                    ],
                    "folders": [{"path": ["Reading"], "team_path": ["Harbor Dispatch", "Reading"]}, {"path": ["Reading", "Old"], "team_path": null}]}""",
                ),
            )
        assertEquals(
            listOf(
                MoveToTeamPreview.Site("373", "Own", MoveToTeamPreview.Status.Moves, listOf("Local")),
                MoveToTeamPreview.Site("84", "MakeUseOf", MoveToTeamPreview.Status.AlreadyIn("City Hall"), emptyList()),
                MoveToTeamPreview.Site("5", "Briefing", MoveToTeamPreview.Status.StaysPrivate("Briefing feeds stay yours."), emptyList()),
            ),
            preview.sites,
        )
        assertEquals(1, preview.foldersJoining)
        assertNull(preview.problem)
        assertNull(preview("""{"code": -1, "reason": "not_allowed", "message": "Only editors move folders."}"""))
    }

    @Test
    fun test_the_button_moves_only_what_the_preview_on_screen_answered_and_only_when_something_goes_to_the_team() {
        val moves = requireNotNull(preview("""{"code": 1, "sites": [{"feed_id": 373, "feed_title": "Own", "action": "moves"}]}"""))
        assertTrue(MoveToTeamPreview.canMove(moves, previewMatchesChoice = true, busy = false, newTitle = null, isFolder = false))
        assertFalse(MoveToTeamPreview.canMove(moves, previewMatchesChoice = false, busy = false, newTitle = null, isFolder = false))
        assertFalse(MoveToTeamPreview.canMove(moves, previewMatchesChoice = true, busy = true, newTitle = null, isFolder = false))
        assertFalse(MoveToTeamPreview.canMove(moves, previewMatchesChoice = true, busy = false, newTitle = " ", isFolder = false))

        val problem =
            requireNotNull(
                preview("""{"code": 1, "sites": [{"feed_id": 373, "action": "moves"}], "problem": {"message": "That name is taken."}}"""),
            )
        assertEquals("That name is taken.", problem.problem)
        assertFalse(MoveToTeamPreview.canMove(problem, previewMatchesChoice = true, busy = false, newTitle = "Courts", isFolder = true))

        val nothing = requireNotNull(preview("""{"code": 1, "sites": [{"feed_id": 84, "action": "already_in_folder"}]}"""))
        assertFalse(MoveToTeamPreview.canMove(nothing, previewMatchesChoice = true, busy = false, newTitle = null, isFolder = false))
        val emptyFolder =
            requireNotNull(
                preview("""{"code": 1, "sites": [], "folders": [{"path": ["Empty"], "team_path": ["Harbor Dispatch", "Empty"]}]}"""),
            )
        assertTrue(MoveToTeamPreview.canMove(emptyFolder, previewMatchesChoice = true, busy = false, newTitle = "Empty", isFolder = true))
    }
}
