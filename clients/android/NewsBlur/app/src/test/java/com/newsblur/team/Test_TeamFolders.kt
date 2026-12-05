package com.newsblur.team

import android.media.ExifInterface
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import com.newsblur.team.TeamFolderRules.FolderAnswer
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.runBlocking
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okio.Buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.Base64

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

    @get:Rule
    val temporaryFolder = TemporaryFolder()

    // Test_TeamFolders.kt: the cache folder an icon chooser's photo is kept in while the team dialog is gone, and a
    // dialog's chooser returns over it, each with a copy name of its own as each dialog has.
    private val copiesDir: File get() = File(temporaryFolder.root, "team_icon_photos")

    private fun returns() = TeamIconChooserReturns<String>(TeamIconPhotoCopies(copiesDir))

    private fun copies(): List<String> = copiesDir.list()?.toList().orEmpty()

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

    @Test
    fun test_one_for_the_team_lists_reads_only_in_a_shared_folder_and_names_a_teammates_mute() {
        val listing = listing()
        val cityHall = TeamFolderRules.oneForTheTeam(listing.folder("City Hall"), "shared")
        assertEquals(
            listOf("Reads", "Saved stories", "Training", "Mutes", "Notifications", "Site names", "View settings"),
            cityHall.items.map { TeamStringsXml.string(it) },
        )
        assertEquals(
            "A story anyone reads here is read for all of you, and a site anyone renames is renamed for all of you.",
            said(cityHall.example),
        )
        // Test_TeamFolders.kt: in read receipts each person keeps their own reads; a switch to shared still out
        // lists them again, since the row follows the mode shown.
        val courts = TeamFolderRules.oneForTheTeam(listing.folder("Courts"), "receipts")
        assertFalse(R.string.team_folder_one_reads in courts.items)
        assertEquals(6, courts.items.size)
        assertEquals(
            "A story anyone saves here is saved for all of you, and a site anyone renames is renamed for all of you.",
            said(courts.example),
        )
        assertTrue(R.string.team_folder_one_reads in TeamFolderRules.oneForTheTeam(listing.folder("Courts"), "shared").items)
        // Test_TeamFolders.kt: Labor's Tar Heel Times, which devon muted for the team.
        val labor = listing.folder("Labor")
        assertEquals("devon muted Tar Heel Times, so it is muted for all of you.", said(TeamFolderRules.oneForTheTeam(labor, "personal").example))
        // Test_TeamFolders.kt: a mute the server names nobody for (an older server) says the general example.
        val unnamed = labor.copy(sites = labor.sites.map { it.copy(mutedBy = null) })
        assertEquals(said(courts.example), said(TeamFolderRules.oneForTheTeam(unnamed, "personal").example))
    }

    @Test
    fun test_a_folder_icon_goes_to_the_teams_own_endpoint_as_the_web_sends_it_and_the_top_level_folder_by_no_id() {
        val root = listing().folder("Harbor Dispatch")
        val chosen = TeamRequests.folderIcon(1, 2, TeamFolderIconChoice.Icon(TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide")))
        assertEquals("/team/folders/icon", chosen.path)
        assertEquals(
            listOf(
                "team_id" to "1",
                "folder_id" to "2",
                "icon_type" to "preset",
                "icon_data" to "landmark",
                "icon_color" to "#1e88e5",
                "icon_set" to "lucide",
            ),
            chosen.params,
        )
        assertNull(chosen.upload)
        // Test_TeamFolders.kt: the plain icon, as save_folder_icon sends a null icon.
        val plain = TeamRequests.folderIcon(1, root.requestId, TeamFolderIconChoice.Icon(null))
        assertEquals("/team/folders/icon", plain.path)
        assertEquals(
            listOf("team_id" to "1", "icon_type" to "none", "icon_data" to "", "icon_color" to "", "icon_set" to "lucide"),
            plain.params,
        )
        // Test_TeamFolders.kt: an image goes as photo, beside only the team and the folder.
        val png = byteArrayOf(1, 2, 3)
        val image = TeamRequests.folderIcon(1, root.requestId, TeamFolderIconChoice.Image(png))
        assertEquals("/team/folders/icon", image.path)
        assertEquals(listOf("team_id" to "1"), image.params)
        assertEquals("photo", image.upload?.field)
        assertTrue(png.contentEquals(image.upload?.bytes))
    }

    @Test
    fun test_an_icons_image_goes_out_as_a_form_with_the_photo_beside_the_team_and_folder() =
        runBlocking {
            val network = mockk<NetworkClient>()
            val answered = mockk<APIResponse>()
            every { answered.isError } returns false
            every { answered.responseBody } returns """{"code": 1, "team_id": 1, "folders": []}"""
            var sent: RequestBody? = null
            coEvery { network.post(any(), any<RequestBody>()) } answers {
                sent = secondArg()
                answered
            }
            coEvery { network.post(any(), any<ValueMultimap>()) } returns answered
            val answer = TeamApi(network).send(TeamRequests.folderIcon(1, 2, TeamFolderIconChoice.Image(byteArrayOf(9, 8, 7))))
            assertTrue(answer.ok)
            // Test_TeamFolders.kt: form encoded values would leave the image behind.
            coVerify(exactly = 0) { network.post(any(), any<ValueMultimap>()) }
            val form = sent as MultipartBody
            val parts =
                form.parts.associate { part ->
                    val disposition = part.headers?.get("Content-Disposition").orEmpty()
                    Regex("name=\"([^\"]+)\"").find(disposition)!!.groupValues[1] to Buffer().also { part.body.writeTo(it) }.readByteArray()
                }
            assertEquals(listOf("team_id", "folder_id", "photo"), parts.keys.toList())
            assertEquals("2", String(parts.getValue("folder_id")))
            assertTrue(byteArrayOf(9, 8, 7).contentEquals(parts.getValue("photo")))
            assertEquals("image/png", form.parts.last().body.contentType().toString())
            // Test_TeamFolders.kt: reading the folders the answer names still goes as a GET, which the server answers.
            coEvery { network.get(any(), any<ValueMultimap>()) } returns answered
            TeamApi(network).send(TeamRequests.folders(1))
            coVerify(exactly = 1) { network.get(any(), any<ValueMultimap>()) }
            coVerify(exactly = 0) { network.post(any(), any<ValueMultimap>()) }
        }

    @Test
    fun test_the_icon_choosers_picks_build_on_each_other_as_the_webs_do_and_save_only_what_the_server_keeps() {
        // Test_TeamFolders.kt: a color picked before any icon gives the open folder in it.
        val draft = TeamFolderIconDraft(null)
        assertFalse(draft.changed)
        draft.pickColor("#1e88e5")
        assertEquals(TeamFolderIcon("preset", "folder-open", "#1e88e5", "lucide"), draft.icon)
        // Test_TeamFolders.kt: an icon picked next keeps that color, in its own set.
        draft.pickPreset("building-library", "heroicons-solid")
        assertEquals(TeamFolderIcon("preset", "building-library", "#1e88e5", "heroicons-solid"), draft.icon)
        // Test_TeamFolders.kt: an emoji keeps it for the next pick, but the server keeps no color for an emoji.
        draft.pickEmoji("📰")
        assertEquals(TeamFolderIconChoice.Icon(TeamFolderIcon("emoji", "📰")), draft.choiceToSave())
        draft.pickPreset("newspaper", "lucide")
        assertEquals(TeamFolderIcon("preset", "newspaper", "#1e88e5", "lucide"), draft.icon)
        // Test_TeamFolders.kt: a color tapped over the folder's own emoji changes nothing it keeps, so Save stays off.
        val emoji = TeamFolderIconDraft(TeamFolderIcon("emoji", "📰"))
        emoji.pickColor("#e53935")
        assertFalse(emoji.changed)
        // Test_TeamFolders.kt: the folder's own icon picked again is no change either.
        val own = TeamFolderIconDraft(TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide"))
        own.pickColor("#e53935")
        assertTrue(own.changed)
        own.pickColor("#1e88e5")
        assertFalse(own.changed)
    }

    @Test
    fun test_a_photo_read_after_a_newer_pick_is_dropped_and_one_that_cant_be_read_changes_nothing() {
        val draft = TeamFolderIconDraft(TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide"))
        val first = draft.startPhoto()
        draft.pickPreset("anchor", "lucide")
        assertEquals(TeamFolderIconDraft.PhotoOutcome.STALE, draft.finishPhoto(byteArrayOf(1), first))
        assertEquals("anchor", draft.icon?.data)
        // Test_TeamFolders.kt: of two photos picked, only the newer one's load counts.
        val older = draft.startPhoto()
        val newer = draft.startPhoto()
        assertEquals(TeamFolderIconDraft.PhotoOutcome.STALE, draft.finishPhoto(byteArrayOf(1), older))
        assertEquals(TeamFolderIconDraft.PhotoOutcome.UNREADABLE, draft.finishPhoto(null, newer))
        assertEquals("anchor", draft.icon?.data)
        val png = byteArrayOf(4, 5, 6)
        assertEquals(TeamFolderIconDraft.PhotoOutcome.APPLIED, draft.finishPhoto(png, draft.startPhoto()))
        val saved = draft.choiceToSave()
        assertTrue(png.contentEquals((saved as TeamFolderIconChoice.Image).png))
        // Test_TeamFolders.kt: while it goes out the folder shows the image as the upload it becomes.
        assertEquals(TeamFolderIcon("upload", Base64.getEncoder().encodeToString(png)), TeamFolderIconRules.shown(saved))
        // Test_TeamFolders.kt: a photo has no color or name to keep, so a color picked after it starts the open folder.
        draft.pickColor("#43a047")
        assertEquals(TeamFolderIcon("preset", "folder-open", "#43a047", "lucide"), draft.icon)
        assertTrue(draft.choiceToSave() is TeamFolderIconChoice.Icon)
    }

    @Test
    fun test_a_photo_is_decoded_no_bigger_than_it_needs_and_sent_at_most_256_on_its_longest_side() {
        assertEquals(256 to 128, TeamFolderIconRules.fitted(3000, 1500))
        assertEquals(96 to 256, TeamFolderIconRules.fitted(1200, 3200))
        assertEquals(100 to 40, TeamFolderIconRules.fitted(100, 40))
        // Test_TeamFolders.kt: a 12 megapixel photo is decoded at an eighth, still 500 across, never whole.
        assertEquals(8, TeamFolderIconRules.sampleSize(4000, 3000))
        assertEquals(1, TeamFolderIconRules.sampleSize(300, 200))
    }

    @Test
    fun test_every_icon_the_chooser_offers_is_bundled_so_the_dialog_and_feed_list_can_draw_it() {
        val assets = listOf("src/main/assets/icons", "app/src/main/assets/icons").map(::File).first { it.exists() }
        val offered =
            TeamFolderIconPalette.outline.flatMap { it.items }.map { "lucide/$it" } +
                TeamFolderIconPalette.filled.flatMap { it.items }.map { "heroicons-solid/$it" } +
                "lucide/folder-open"
        assertEquals(emptyList<String>(), offered.filter { !File(assets, "$it.webp").exists() })
    }

    @Test
    fun test_the_filter_keeps_only_icons_whose_name_or_category_holds_every_word_typed() {
        fun keeps(
            query: String,
            name: String,
            category: String,
        ) = TeamFolderIconPalette.matches(TeamFolderIconPalette.words(query), name, category)
        assertTrue(keeps("shopping cart", "shopping-cart", "Finance"))
        assertTrue(keeps("folder-open", "folder-open", "Files"))
        assertTrue(keeps("FOOD piz", "pizza", "Food"))
        assertTrue(keeps("  ", "anchor", "Misc"))
        assertFalse(keeps("cart blue", "shopping-cart", "Finance"))
    }

    @Test
    fun test_a_photo_stored_turned_or_mirrored_comes_out_as_it_was_taken_for_every_exif_orientation() {
        // Test_TeamFolders.kt: a photo 3 across and 2 down as it was taken, and how a camera stores it under each
        // orientation, the turn and mirror that bring it back (EXIF tag 274); the last four store it on its side.
        val taken = Triple(3, 2, listOf(1, 2, 3, 4, 5, 6))
        val stored =
            mapOf(
                ExifInterface.ORIENTATION_NORMAL to Triple(3, 2, listOf(1, 2, 3, 4, 5, 6)),
                ExifInterface.ORIENTATION_FLIP_HORIZONTAL to Triple(3, 2, listOf(3, 2, 1, 6, 5, 4)),
                ExifInterface.ORIENTATION_ROTATE_180 to Triple(3, 2, listOf(6, 5, 4, 3, 2, 1)),
                ExifInterface.ORIENTATION_FLIP_VERTICAL to Triple(3, 2, listOf(4, 5, 6, 1, 2, 3)),
                ExifInterface.ORIENTATION_TRANSPOSE to Triple(2, 3, listOf(1, 4, 2, 5, 3, 6)),
                ExifInterface.ORIENTATION_ROTATE_90 to Triple(2, 3, listOf(3, 6, 2, 5, 1, 4)),
                ExifInterface.ORIENTATION_TRANSVERSE to Triple(2, 3, listOf(6, 3, 5, 2, 4, 1)),
                ExifInterface.ORIENTATION_ROTATE_270 to Triple(2, 3, listOf(4, 1, 5, 2, 6, 3)),
            )
        for ((orientation, photo) in stored) {
            val (width, height, pixels) = photo
            val shown = TeamFolderIconRules.upright(TeamIconPixels(width, height, pixels.toIntArray()), orientation)
            assertEquals("orientation $orientation", taken, Triple(shown.width, shown.height, shown.pixels.toList()))
        }
        // Test_TeamFolders.kt: a photo whose orientation isn't one of the eight is taken as stored.
        val unknown = TeamFolderIconRules.upright(TeamIconPixels(2, 3, intArrayOf(1, 2, 3, 4, 5, 6)), ExifInterface.ORIENTATION_UNDEFINED)
        assertEquals(Triple(2, 3, listOf(1, 2, 3, 4, 5, 6)), Triple(unknown.width, unknown.height, unknown.pixels.toList()))
    }

    @Test
    fun test_a_chooser_made_again_starts_from_the_picks_made() {
        val landmark = TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide")
        // Test_TeamFolders.kt: an emoji picked after a color comes back as it was, so a preset picked next takes the
        // color, as it would have before.
        val draft = TeamFolderIconDraft(landmark)
        draft.pickColor("#e53935")
        draft.pickEmoji("📰")
        val again = TeamFolderIconDraft(landmark, draft.picked())
        assertEquals(draft.icon, again.icon)
        assertTrue(again.changed)
        again.pickPreset("anchor", "lucide")
        assertEquals(TeamFolderIcon("preset", "anchor", "#e53935", "lucide"), again.icon)
        // Test_TeamFolders.kt: a photo applied comes back to be saved as the same image.
        val png = byteArrayOf(4, 5, 6)
        draft.finishPhoto(png, draft.startPhoto())
        val photo = TeamFolderIconDraft(landmark, draft.picked()).choiceToSave()
        assertTrue(png.contentEquals((photo as TeamFolderIconChoice.Image).png))
        // Test_TeamFolders.kt: with nothing picked nothing is kept, so the folder's icon as it is by then shows.
        assertNull(TeamFolderIconDraft(landmark).picked())
    }

    @Test
    fun test_a_photo_picked_while_the_dialog_was_made_again_reaches_its_chooser_once_the_folders_are_read() {
        val out =
            TeamIconChooserReturn(
                teamId = 1,
                folderId = 2,
                from = "READER",
                picked = TeamFolderIconDraft.Picked.Icon(TeamFolderIcon("emoji", "📰")),
                photoOut = true,
            )
        val returns = returns()
        // Test_TeamFolders.kt: the picker answers before the folders are read, so the photo is held, and the chooser
        // comes back once, over City Hall's settings as opened from the feed list, with its picks and the photo.
        returns.restore(returns().save(out))
        assertTrue(returns.photoReturned("photo"))
        val reopen = requireNotNull(returns.foldersRead(1, "active", listing()))
        assertEquals("City Hall", reopen.folder.title)
        assertEquals("READER", reopen.from)
        assertEquals(out.picked, reopen.picked)
        assertEquals("photo", reopen.photo)
        assertFalse(reopen.photoStillOut)
        assertNull(returns.foldersRead(1, "active", listing()))
        // Test_TeamFolders.kt: folders read before the answer bring the chooser back with the picker still out for it.
        returns.restore(returns().save(out))
        val early = requireNotNull(returns.foldersRead(1, "active", listing()))
        assertNull(early.photo)
        assertTrue(early.photoStillOut)
        // Test_TeamFolders.kt: the folder gone, its icon no longer the person's to change, the team ended, or another
        // team: nothing opens, and the photo held goes.
        for ((saved, team, read) in listOf(
            Triple(out.copy(folderId = 99), 1L to "active", listing()),
            Triple(out, 1L to "active", listing(canEdit = false)),
            Triple(out, 1L to "inactive", listing()),
            Triple(out, 2L to "active", listing()),
        )) {
            returns.restore(returns().save(saved))
            assertTrue(returns.photoReturned("photo"))
            assertNull(returns.foldersRead(team.first, team.second, read))
        }
        // Test_TeamFolders.kt: a dialog made again once more before its folders are read, as a phone turned there and
        // back does, keeps the chooser still to come back, before the picker answers and after.
        returns.restore(returns().save(out))
        val turnedBack = returns()
        turnedBack.restore(returns.save(null))
        assertTrue(turnedBack.photoReturned("photo"))
        val turnedAgain = returns()
        turnedAgain.restore(turnedBack.save(null))
        val twice = requireNotNull(turnedAgain.foldersRead(1, "active", listing()))
        assertEquals("photo", twice.photo)
        assertEquals(out.picked, twice.picked)
        // Test_TeamFolders.kt: an answer with no chooser coming back, or for none whose picker was out, is dropped.
        returns.restore(null)
        assertFalse(returns.photoReturned("photo"))
        returns.restore(returns().save(out.copy(photoOut = false)))
        assertFalse(returns.photoReturned("photo"))
        assertNull(requireNotNull(returns.foldersRead(1, "active", listing())).photo)
    }

    @Test
    fun test_a_photo_of_any_size_on_the_chooser_comes_back_from_a_copy_the_saved_state_only_names() {
        val landmark = TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide")
        val draft = TeamFolderIconDraft(landmark)
        // Test_TeamFolders.kt: a detailed photo's PNG, far bigger than a saved state should hold.
        val png = ByteArray(300 * 1024) { (it * 31).toByte() }
        draft.finishPhoto(png, draft.startPhoto())
        val saved = requireNotNull(returns().save(TeamIconChooserReturn(1, 2, "LIST", draft.picked(), photoOut = false)))
        assertNotNull(saved.keptPhoto)
        assertNull(saved.icon)
        // Test_TeamFolders.kt: the dialog made again takes the copy, and made again once more before its folders are
        // read, keeps the photo still.
        val again = returns()
        again.restore(saved)
        assertEquals(listOf<String>(), copies())
        val turned = returns()
        turned.restore(again.save(null))
        val reopen = requireNotNull(turned.foldersRead(1, "active", listing()))
        assertFalse(reopen.photoLost)
        // Test_TeamFolders.kt: the chooser comes back on the photo with Save on, to send the same image.
        val back = TeamFolderIconDraft(landmark, reopen.picked)
        assertTrue(back.changed)
        assertArrayEquals(png, (back.choiceToSave() as TeamFolderIconChoice.Image).png)
        assertEquals(listOf<String>(), copies())
    }

    @Test
    fun test_a_photo_still_being_read_when_the_dialog_is_made_again_is_read_once_by_the_chooser_that_comes_back() {
        val emoji = TeamFolderIconDraft.Picked.Icon(TeamFolderIcon("emoji", "📰"))
        val open = TeamIconChooserReturn(1, 2, "READER", emoji, photoOut = false)
        val again = returns()
        again.restore(returns().save(open, reading = "photo"))
        val reopen = requireNotNull(again.foldersRead(1, "active", listing()))
        assertEquals("photo", reopen.photo)
        assertEquals(emoji, reopen.picked)
        assertNull(again.foldersRead(1, "active", listing()))
        // Test_TeamFolders.kt: one that can no longer be read, its grant gone with the app, leaves the picks made
        // before it, Save as it was.
        val draft = TeamFolderIconDraft(TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide"), reopen.picked)
        assertEquals(TeamFolderIconDraft.PhotoOutcome.UNREADABLE, draft.finishPhoto(null, draft.startPhoto()))
        assertEquals(emoji, draft.picked())
        assertTrue(draft.changed)
        // Test_TeamFolders.kt: with the picker out again for it, a pick given up leaves it to be read, and a new pick
        // takes its place, as they do in the chooser itself.
        val out = open.copy(photoOut = true)
        val givenUp = returns()
        givenUp.restore(returns().save(out, reading = "photo"))
        assertTrue(givenUp.photoReturned(null))
        assertEquals("photo", requireNotNull(givenUp.foldersRead(1, "active", listing())).photo)
        val newer = returns()
        newer.restore(returns().save(out, reading = "photo"))
        assertTrue(newer.photoReturned("newer"))
        assertEquals("newer", requireNotNull(newer.foldersRead(1, "active", listing())).photo)
        // Test_TeamFolders.kt: made again twice before the folders are read, it still comes back to be read.
        val turned = returns()
        turned.restore(returns().save(open, reading = "photo"))
        val turnedAgain = returns()
        turnedAgain.restore(turned.save(null))
        assertEquals("photo", requireNotNull(turnedAgain.foldersRead(1, "active", listing())).photo)
    }

    @Test
    fun test_a_kept_photo_copy_lasts_only_as_long_as_the_saved_state_that_names_it() {
        val open = TeamIconChooserReturn(1, 2, "LIST", TeamFolderIconDraft.Picked.Photo(byteArrayOf(1, 2, 3)), photoOut = false)
        // Test_TeamFolders.kt: the dialog left and came back: the system dropped the saved state naming the copy when
        // the dialog resumed, and the copy went with it, before the person could Cancel or Save. A dialog finishing
        // drops it the same way.
        val dialog = returns()
        dialog.save(open)
        assertEquals(1, copies().size)
        dialog.dropCopy()
        assertEquals(listOf<String>(), copies())
        // Test_TeamFolders.kt: left again once the photo gave way to an icon, or with the chooser closed, the copy
        // written before goes.
        dialog.save(open)
        dialog.save(open.copy(picked = TeamFolderIconDraft.Picked.Icon(TeamFolderIcon("emoji", "📰"))))
        assertEquals(listOf<String>(), copies())
        dialog.save(open)
        assertNull(dialog.save(null))
        assertEquals(listOf<String>(), copies())
        // Test_TeamFolders.kt: made again over a folder gone by then, the copy is taken and nothing opens.
        val again = returns()
        again.restore(dialog.save(open.copy(folderId = 99)))
        assertEquals(listOf<String>(), copies())
        assertNull(again.foldersRead(1, "active", listing()))
    }

    @Test
    fun test_a_copy_an_earlier_run_left_is_cleared_and_a_copy_reaches_only_the_dialog_that_wrote_it() {
        // Test_TeamFolders.kt: the app was killed with a chooser open and that dialog never came back: the next team
        // dialog made clears its copy.
        copiesDir.mkdirs()
        File(copiesDir, "icon-earlier.png").writeBytes(byteArrayOf(9))
        returns().restore(null)
        assertEquals(listOf<String>(), copies())
        // Test_TeamFolders.kt: two dialogs each keep their own photo, and the one made again gets its own.
        val first = TeamIconChooserReturn(1, 2, "LIST", TeamFolderIconDraft.Picked.Photo(byteArrayOf(1)), photoOut = false)
        val firstSaved = returns().save(first)
        returns().save(first.copy(picked = TeamFolderIconDraft.Picked.Photo(byteArrayOf(2))))
        val again = returns()
        again.restore(firstSaved)
        val picked = requireNotNull(again.foldersRead(1, "active", listing())).picked
        assertArrayEquals(byteArrayOf(1), (picked as TeamFolderIconDraft.Picked.Photo).png)
    }

    @Test
    fun test_a_kept_photo_found_gone_brings_the_chooser_back_without_it_says_so_and_sends_nothing() {
        val landmark = TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide")
        val open = TeamIconChooserReturn(1, 2, "LIST", TeamFolderIconDraft.Picked.Photo(byteArrayOf(1, 2, 3)), photoOut = false)
        // Test_TeamFolders.kt: the cache was cleared while the dialog was gone, and the dialog was made again twice
        // before its folders were read.
        val saved = returns().save(open)
        copiesDir.listFiles()?.forEach { it.delete() }
        val again = returns()
        again.restore(saved)
        val turned = returns()
        turned.restore(again.save(null))
        val reopen = requireNotNull(turned.foldersRead(1, "active", listing()))
        assertNull(reopen.picked)
        assertTrue(reopen.photoLost)
        assertFalse(TeamFolderIconDraft(landmark, reopen.picked).changed)
        // Test_TeamFolders.kt: a copy that couldn't be written, its folder unusable, comes back the same way.
        val unwritable = TeamIconChooserReturns<String>(TeamIconPhotoCopies(temporaryFolder.newFile("not_a_folder")))
        unwritable.restore(unwritable.save(open))
        val unwritten = requireNotNull(unwritable.foldersRead(1, "active", listing()))
        assertNull(unwritten.picked)
        assertTrue(unwritten.photoLost)
    }
}
