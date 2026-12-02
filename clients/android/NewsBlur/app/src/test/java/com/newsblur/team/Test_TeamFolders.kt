package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import com.newsblur.team.TeamFolderRules.FolderAnswer
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamFolders.kt: the team dialog's Folders tab and a folder's settings (TeamFolderRules.kt, the web's
// reader_team.js rules): what a viewer may change from the listing's flag, who a change of audience takes a folder
// from, the question before each read mode switch and the switch under way, what deleting takes with it, the sites read
// in a more shared mode elsewhere, what each control sends (TeamRequests.kt) and what a refusal does.
class Test_TeamFolders {
    private val maya = 23L
    private val devon = 24L
    private val priya = 25L
    private val jordan = 26L
    private val noor = 27L

    // Test_TeamFolders.kt: the demo team's listing as GET /team/folders answers it (apps/team/folders.py
    // team_folder_listing), with City Hall holding a subfolder, Competitors shared with three teammates, Courts in
    // read receipts, MetaFilter in both Courts and Labor, and MakeUseOf in both City Hall and Budget inside it.
    private fun listing(canEdit: Boolean = true): TeamFolderListing =
        requireNotNull(
            TeamFolderListing.from(
                json(
                    """{"code": 1, "team_id": 1, "can_edit": $canEdit,
                    "members": [{"user_id": 23, "username": "maya", "role": "owner"},
                                {"user_id": 24, "username": "devon", "role": "manager"},
                                {"user_id": 25, "username": "priya", "role": "member"},
                                {"user_id": 26, "username": "jordan", "role": "member"},
                                {"user_id": 27, "username": "noor", "role": "member"}],
                    "folders": [
                      {"id": 1, "parent_id": null, "title": "Harbor Dispatch", "path": [], "icon": null, "read_mode": "shared",
                       "audience": "everyone", "effective_audience": "everyone", "assignees": [], "sites": []},
                      {"id": 2, "parent_id": 1, "title": "City Hall", "path": ["City Hall"], "read_mode": "shared",
                       "audience": "everyone", "effective_audience": "everyone", "assignees": [23, 24],
                       "sites": [{"feed_id": 84, "feed_title": "MakeUseOf", "stories_per_month": 135, "also_in": [9]}]},
                      {"id": 9, "parent_id": 2, "title": "Budget", "path": ["City Hall", "Budget"], "read_mode": "shared",
                       "audience": "everyone", "effective_audience": "everyone", "assignees": [25],
                       "sites": [{"feed_id": 12, "feed_title": "Ledger", "stories_per_month": 3, "also_in": []},
                                 {"feed_id": 84, "feed_title": "MakeUseOf", "stories_per_month": 135, "also_in": [2]}]},
                      {"id": 8, "parent_id": 1, "title": "Competitors", "path": ["Competitors"], "read_mode": "shared",
                       "audience": [23, 24, 26], "effective_audience": [23, 24, 26], "assignees": [24], "sites": []},
                      {"id": 3, "parent_id": 1, "title": "Courts", "path": ["Courts"], "read_mode": "receipts",
                       "audience": "everyone", "effective_audience": "everyone", "assignees": [25],
                       "sites": [{"feed_id": 74, "feed_title": "MetaFilter", "stories_per_month": 159, "also_in": [5]}]},
                      {"id": 5, "parent_id": 1, "title": "Labor", "path": ["Labor"], "read_mode": "personal",
                       "audience": [23, 25, 27], "effective_audience": [23, 25, 27], "assignees": [27],
                       "sites": [{"feed_id": 74, "feed_title": "MetaFilter", "stories_per_month": 159, "also_in": [3]},
                                 {"feed_id": 381, "feed_title": "Tar Heel Times", "stories_per_month": 98, "also_in": [],
                                  "muted": true, "muted_by": {"user_id": 24, "username": "devon"}}]}
                    ]}""",
                ),
            ),
        )

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun TeamFolderListing.folder(title: String) = folders.first { it.title == title }

    private fun said(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    @Test
    fun test_what_a_viewer_may_change_comes_from_the_listings_flag_never_the_role() {
        // Test_TeamFolders.kt: a member whose team lets members edit gets every control a manager does.
        val editing = listing(canEdit = true)
        val cityHall = TeamFolderRules.controls(editing, editing.folder("City Hall"), "active")
        assertEquals(TeamFolderRules.Controls(true, false, true, true, true, true, true, true, true), cityHall)
        // Test_TeamFolders.kt: the top level folder takes an icon, assignees and sites, but keeps its name, place and
        // audience.
        val root = TeamFolderRules.controls(editing, editing.folder("Harbor Dispatch"), "active")
        assertTrue(root.editable && root.root && root.icon && root.assignees && root.sites)
        assertFalse(root.rename || root.move || root.delete || root.audience)
        // Test_TeamFolders.kt: with the setting off the listing says can_edit false, whatever the role, and nothing
        // that would be refused is offered; an ended team's folders can't be changed by anyone.
        val reading = listing(canEdit = false)
        assertEquals(
            TeamFolderRules.Controls(false, false, false, false, false, false, false, false, false),
            TeamFolderRules.controls(reading, reading.folder("City Hall"), "active"),
        )
        assertFalse(TeamFolderRules.controls(editing, editing.folder("City Hall"), "inactive").editable)
        // Test_TeamFolders.kt: who edits is chosen by those the team payload says may change it; a member reads it;
        // a save still out shows the choice being sent; an older server without the setting shows none of it.
        val owner = TeamPayload(id = 1, role = "owner", membersEditFolders = true, canChangeMembersEditFolders = true)
        assertEquals(TeamFolderRules.MembersEdit(allowed = true, canChange = true), TeamFolderRules.membersEdit(owner, null))
        assertEquals(TeamFolderRules.MembersEdit(allowed = false, canChange = true), TeamFolderRules.membersEdit(owner, false))
        val member = TeamPayload(id = 1, role = "member", membersEditFolders = false)
        assertEquals(TeamFolderRules.MembersEdit(allowed = false, canChange = false), TeamFolderRules.membersEdit(member, null))
        assertNull(TeamFolderRules.membersEdit(TeamPayload(id = 1, role = "owner"), null))
    }

    @Test
    fun test_narrowing_who_gets_a_folder_says_which_assignments_end_inside_it_too_and_warns_a_member_leaving_themselves_out() {
        val listing = listing()
        val cityHall = listing.folder("City Hall")
        // Test_TeamFolders.kt: City Hall to maya and devon ends priya's assignment to Budget, inside it.
        val lost = TeamFolderRules.assignmentsLost(listing, cityHall.id, listOf(maya, devon))
        assertEquals(listOf(TeamFolderRules.LostAssignment(priya, 9)), lost)
        assertEquals(
            "priya is assigned to Budget, inside this folder, and wouldn't get it any more, so that assignment ends.",
            TeamFolderRules.audienceQuestion(listing, cityHall, listOf(maya, devon), maya, "owner").joinToString(" ") { said(it) },
        )
        // Test_TeamFolders.kt: Budget's own audience can't reach further than City Hall's.
        val narrowed = TeamFolderRules.effectiveAudience(listing, 9, TeamFolderRules.AudienceChange(2, listOf(maya, priya)))
        assertEquals(listOf(maya, priya), narrowed)
        // Test_TeamFolders.kt: a member clearing themselves loses the folder at once, and is asked first; the owner,
        // who sees every folder, isn't.
        val labor = listing.folder("Labor")
        assertTrue(TeamFolderRules.leavesViewerOut(listing, labor.id, listOf(maya, noor), priya, "member"))
        assertFalse(TeamFolderRules.leavesViewerOut(listing, labor.id, listOf(priya, noor), maya, "owner"))
        assertEquals(
            "You won't get Labor any more, and only the owner or a manager can give it back to you.",
            TeamFolderRules.audienceQuestion(listing, labor, listOf(maya, noor), priya, "member").joinToString(" ") { said(it) },
        )
        // Test_TeamFolders.kt: a change that ends nothing asks nothing, and goes at once.
        assertTrue(TeamFolderRules.audienceQuestion(listing, labor, listOf(maya, priya, noor, devon), maya, "owner").isEmpty())
        // Test_TeamFolders.kt: picking chosen teammates starts from everyone who can get the folder now.
        assertEquals(listOf(maya, devon, priya, jordan, noor), TeamFolderRules.chosenStart(listing, cityHall))
    }

    @Test
    fun test_the_question_before_each_of_the_six_switches_says_what_happens_to_everyones_reading() {
        fun ask(
            from: String,
            to: String,
            people: Int = 5,
        ) = said(TeamFolderRules.readModeQuestion(from, to, "Courts", people))
        assertEquals(
            "Switch Courts back to shared read status? Any story one of the 5 teammates who get it has read becomes read for all of them.",
            ask("receipts", "shared"),
        )
        assertEquals(
            "Switch Courts back to shared read status? Any story one of the 5 teammates who get it has read becomes read " +
                "for all of them, with nobody named as its reader.",
            ask("personal", "shared"),
        )
        assertTrue(
            ask(
                "shared",
                "receipts",
            ).startsWith("Switch Courts to read receipts? The 5 teammates who get it each start from the team's read status"),
        )
        assertTrue(ask("shared", "personal").endsWith("and nobody sees what anyone reads."))
        assertTrue(ask("receipts", "personal").endsWith("Only what is shown changes: nobody sees who has read each story any more."))
        assertTrue(ask("personal", "receipts").endsWith("Only what is shown changes: from now on everyone sees who has read each story."))
        assertEquals(
            "Switch Courts back to shared read status? What the one person who gets it has read becomes the team's read status, " +
                "with nobody named as its reader.",
            ask("personal", "shared", people = 1),
        )
    }

    @Test
    fun test_a_card_picked_asks_first_only_for_an_editor_and_offers_no_second_switch_while_one_is_out() {
        val listing = listing()
        val editor = TeamFolderRules.controls(listing, listing.folder("Courts"), "active")
        assertTrue(TeamFolderRules.readModePickAsks(editor, "receipts", "shared", switching = false))
        assertFalse(TeamFolderRules.readModePickAsks(editor, "receipts", "receipts", switching = false))
        assertFalse(TeamFolderRules.readModePickAsks(editor, "shared", "personal", switching = true))
        val reader = TeamFolderRules.controls(listing(canEdit = false), listing.folder("Courts"), "active")
        assertFalse(TeamFolderRules.readModePickAsks(reader, "receipts", "shared", switching = false))
        // Test_TeamFolders.kt: who the question counts is everyone who gets the folder, the owner among them.
        assertEquals(5, TeamFolderRules.folderPeople(listing, listing.folder("Courts")))
        assertEquals(3, TeamFolderRules.folderPeople(listing, listing.folder("Labor")))
    }

    @Test
    fun test_a_site_some_people_read_in_a_more_shared_folder_is_named_with_how_many_get_both() {
        val listing = listing()
        val notes = TeamFolderRules.moreSharedSites(listing, listing.folder("Labor"))
        assertEquals(1, notes.size)
        assertEquals(
            "MetaFilter is also in Courts, so everyone who gets this folder reads it with read receipts.",
            said(TeamFolderRules.moreSharedSentence(notes[0])),
        )
        // Test_TeamFolders.kt: from the more shared side nothing is said.
        assertTrue(TeamFolderRules.moreSharedSites(listing, listing.folder("Courts")).isEmpty())
    }

    @Test
    fun test_deleting_says_how_many_folders_and_sites_go_and_which_sites_stay_in_another_team_folder() {
        val listing = listing()
        assertEquals(
            "It leaves everyone's feed list, and so does the folder inside it. 2 sites go with it. " +
                "Anyone who also follows one of these sites in their own folders keeps it there.",
            TeamFolderRules.deleteSentences(TeamFolderRules.deleteEffects(listing, 2)).joinToString(" ") { said(it) },
        )
        assertEquals(
            "It leaves everyone's feed list. 1 site goes with it. MetaFilter stays in Courts, where it is too. " +
                "Anyone who also follows one of these sites in their own folders keeps it there.",
            TeamFolderRules.deleteSentences(TeamFolderRules.deleteEffects(listing, 5)).joinToString(" ") { said(it) },
        )
    }

    @Test
    fun test_each_control_sends_what_its_endpoint_takes_and_the_top_level_folder_by_no_id() {
        val root = listing().folder("Harbor Dispatch")
        assertEquals(
            listOf("team_id" to "1", "folder_id" to "8", "audience" to "chosen", "user_ids" to "23", "user_ids" to "26"),
            TeamRequests.folderAudience(1, 8, listOf(maya, jordan)).params,
        )
        assertEquals(listOf("team_id" to "1", "folder_id" to "8", "audience" to "everyone"), TeamRequests.folderAudience(1, 8, null).params)
        // Test_TeamFolders.kt: the whole list of assignees, and none leaves the folder unassigned.
        assertEquals(
            listOf("team_id" to "1", "folder_id" to "2", "user_ids" to "24"),
            TeamRequests.folderAssignees(1, 2, listOf(devon)).params,
        )
        assertEquals(listOf("team_id" to "1"), TeamRequests.folderAssignees(1, root.requestId, emptyList()).params)
        assertEquals(listOf("team_id" to "1", "read_mode" to "receipts"), TeamRequests.folderReadMode(1, root.requestId, "receipts").params)
        assertEquals(listOf("team_id" to "1", "title" to "Zz"), TeamRequests.createFolder(1, root.requestId, "  Zz ").params)
        assertEquals(listOf("team_id" to "1", "parent_id" to "2", "title" to "Zz"), TeamRequests.createFolder(1, 2, "Zz").params)
        assertEquals(
            listOf("team_id" to "1", "feed_id" to "74", "from_folder_id" to "3"),
            TeamRequests.moveSite(1, "74", 3, root.requestId).params,
        )
        assertEquals(listOf("team_id" to "1", "allowed" to "false"), TeamRequests.membersEditFolders(1, false).params)
        assertEquals(listOf("team_id" to "1", "days" to "14"), TeamRequests.staleDays(1, 14).params)
        assertEquals(TeamRequests.Request("/team/coverage", listOf("team_id" to "1"), post = false), TeamRequests.coverage(1))
        // Test_TeamFolders.kt: the menus' forms of a request send exactly what the settings' forms do.
        val feedTeam = TeamFixture.team()
        val feedFolder = requireNotNull(feedTeam.folders.values.firstOrNull { !it.root && it.id != null })
        assertEquals(
            TeamRequests.renameFolder(feedTeam.teamId, feedFolder.id, "New"),
            TeamRequests.renameFolder(feedTeam, feedFolder, "New"),
        )
        assertEquals(
            TeamRequests.addSite(feedTeam.teamId, null, "x.com"),
            TeamRequests.addSite(feedTeam, requireNotNull(feedTeam.root), "x.com"),
        )
    }

    @Test
    fun test_a_refusal_keeps_the_servers_words_and_one_for_something_gone_reads_the_folders_again() {
        val changed = TeamFolderRules.folderAnswer(TeamApi.Answer(1, null, null, json("""{"code": 1, "folders": [], "team_id": 1}""")))
        assertTrue(changed is FolderAnswer.Changed)
        assertEquals(
            FolderAnswer.Refused("There's already a folder with that name in the same place.", reread = false),
            TeamFolderRules.folderAnswer(
                TeamApi.Answer(-1, "duplicate", "There's already a folder with that name in the same place.", json("""{"code": -1}""")),
            ),
        )
        assertEquals(
            FolderAnswer.Refused("That folder isn't there any more.", reread = true),
            TeamFolderRules.folderAnswer(TeamApi.Answer(-1, "not_found", "That folder isn't there any more.", json("""{"code": -1}"""))),
        )
        // Test_TeamFolders.kt: an answer without the folders says the app's own words.
        assertEquals(
            FolderAnswer.Refused(null, reread = false),
            TeamFolderRules.folderAnswer(TeamApi.Answer(1, null, null, json("""{"code": 1}"""))),
        )
    }

    @Test
    fun test_a_folder_asked_for_from_the_feed_list_opens_its_own_settings_by_its_id_where_titles_repeat() {
        // Test_TeamFolders.kt: the banner, "Team folder settings" and "Managed by your team" name a folder by the id the
        // feed list gives it (TeamDialogActivity.openFolder); two folders may share a title in different places.
        val listing =
            requireNotNull(
                TeamFolderListing.from(
                    json(
                        """{"folders": [{"id": 1, "parent_id": null, "title": "Harbor Dispatch"},
                        {"id": 2, "parent_id": 1, "title": "City Hall", "path": ["City Hall"]},
                        {"id": 9, "parent_id": 2, "title": "Budget", "path": ["City Hall", "Budget"]},
                        {"id": 3, "parent_id": 1, "title": "Courts", "path": ["Courts"]},
                        {"id": 10, "parent_id": 3, "title": "Budget", "path": ["Courts", "Budget"]}]}""",
                    ),
                ),
            )
        assertEquals(listOf("Courts", "Budget"), TeamFolderRules.listedFolder(listing, 10)?.path)
        assertEquals(listOf("City Hall", "Budget"), TeamFolderRules.listedFolder(listing, 9)?.path)
        val feedTeam = TeamFixture.team()
        assertEquals(feedTeam.root?.title, TeamFolderRules.listedFolder(listing, feedTeam.root?.id)?.title)
        // Test_TeamFolders.kt: a team without folders yet lists its top level folder without an id, opened by none.
        val bare =
            requireNotNull(
                TeamFolderListing.from(json("""{"folders": [{"id": null, "parent_id": null, "title": "Harbor Dispatch"}]}""")),
            )
        assertTrue(TeamFolderRules.listedFolder(bare, null)?.root == true)
    }

    @Test
    fun test_a_listing_reads_with_keys_missing_or_of_another_type_and_names_who_gets_each_folder() {
        val sparse =
            requireNotNull(
                TeamFolderListing.from(
                    json(
                        """{"folders": [{"id": 1, "parent_id": null, "title": "T"}, {"id": "x"},
                        {"id": 4, "parent_id": 1, "title": "A", "audience": [25, "y"], "sites": [{"feed_title": "no id"}]}]}""",
                    ),
                ),
            )
        assertEquals(listOf("T", "", "A"), sparse.folders.map { it.title })
        assertNull(sparse.folders[0].audience)
        assertEquals(listOf(priya), sparse.folders[2].audience)
        assertEquals(listOf(priya), sparse.folders[2].effectiveAudience)
        assertTrue(sparse.folders[2].sites.isEmpty())
        assertFalse(sparse.canEdit)
        assertNull(TeamFolderListing.from(json("""{"code": -1, "reason": "not_found"}""")))
        val listing = listing()
        assertEquals("devon", listing.folder("Labor").sites[1].mutedBy)
        assertEquals(listOf(maya, devon, jordan), listing.folder("Competitors").effectiveAudience)
    }

    @Test
    fun test_a_new_folder_or_site_goes_out_once_and_no_answer_reads_the_folders_again() =
        runBlocking {
            val network = mockk<NetworkClient>()
            val lost = mockk<APIResponse>()
            every { lost.isError } returns true
            coEvery { network.post(any(), any<ValueMultimap>()) } returns lost
            coEvery { network.postWithoutRetry(any(), any(), any()) } returns lost
            val api = TeamApi(network)
            val made = api.send(TeamRequests.createFolder(1, null, "Zz piece 4 Android"))
            val added = api.send(TeamRequests.addSite(1, 2, "example.com"))
            // Test_TeamFolders.kt: sent again after the server saved them, both would be refused as already there.
            coVerify(exactly = 0) { network.post(any(), any<ValueMultimap>()) }
            coVerify(exactly = 2) { network.postWithoutRetry(any(), any(), any()) }
            assertEquals(FolderAnswer.Unanswered, TeamFolderRules.folderAnswer(made))
            assertEquals(TeamRequests.Outcome(ok = false, message = null, reload = true, unanswered = true), TeamRequests.outcome(added))
        }
}
