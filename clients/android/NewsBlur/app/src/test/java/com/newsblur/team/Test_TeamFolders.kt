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
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okio.Buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.util.Base64
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.concurrent.thread
import kotlin.coroutines.CoroutineContext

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

    // Test_TeamFolders.kt: the cache folder choosers' photos are copied into (TeamIconPhotoCopies), its file work done
    // at once in the test's thread, or held until the test lets it run (HeldWork), and its held copies in a set of the
    // test's own that every dialog of the test shares, as the process's one is (inCache), so none outlasts the test;
    // the folder's files by name; a team dialog's chooser returns over it; and a chooser's photos over the folder's own
    // icon, each photo a test name read as the PNG pngs gives it, or as unreadable when pngs has none, its copies let
    // go through release (a dialog's TeamIconChooserReturns.release, or forgotten at once when the test has no dialog).
    private val copiesDir: File get() = File(temporaryFolder.root, "team_icon_photos")

    private val held = mutableSetOf<String>()

    private val ownIcon = TeamFolderIcon("preset", "landmark", "#1e88e5", "lucide")

    private fun copies(queue: CoroutineDispatcher = Dispatchers.Unconfined) = TeamIconPhotoCopies(copiesDir, queue, held)

    private fun files(): List<String> = copiesDir.list()?.sorted().orEmpty()

    private fun returns(copies: TeamIconPhotoCopies = copies()) = TeamIconChooserReturns<String>(copies)

    private fun photos(
        pngs: Map<String, ByteArray> = emptyMap(),
        copies: TeamIconPhotoCopies = copies(),
        picked: TeamFolderIcon? = null,
        kept: String? = null,
        release: (String) -> Unit = copies::forget,
    ) = TeamIconChooserPhotos(TeamFolderIconDraft(ownIcon, picked, kept), copies, release) { photo: String -> pngs[photo] }

    // Test_TeamFolders.kt: a team dialog made (TeamFoldersPane.restoreIconChooser) from its saved state, which sweeps
    // the folder, then, once its folders are read, the chooser that comes back with the copy it names read back.
    private fun made(state: TeamIconChooserReturn<String>?): TeamIconChooserPhotos<String>? {
        val copies = copies()
        val returns = returns(copies)
        returns.restore(state)
        copies.sweep()
        val reopen = returns.foldersRead(1, "active", listing()) ?: return null
        return photos(copies = copies, picked = reopen.icon, kept = reopen.keptPhoto).also { runBlocking { it.keptBack() } }
    }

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
        val laborExample = said(TeamFolderRules.oneForTheTeam(labor, "personal").example)
        assertEquals("devon muted Tar Heel Times, so it is muted for all of you.", laborExample)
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
            val photoPart = form.parts.last()
            assertEquals("image/png", photoPart.body.contentType().toString())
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
    fun test_a_chooser_made_again_starts_from_the_icon_picked_and_a_photo_from_its_copy() {
        // Test_TeamFolders.kt: an emoji picked after a color comes back as it was, so a preset picked next takes the
        // color, as it would have before.
        val draft = TeamFolderIconDraft(ownIcon)
        draft.pickColor("#e53935")
        draft.pickEmoji("📰")
        val again = TeamFolderIconDraft(ownIcon, draft.picked())
        assertEquals(draft.icon, again.icon)
        assertTrue(again.changed)
        again.pickPreset("anchor", "lucide")
        assertEquals(TeamFolderIcon("preset", "anchor", "#e53935", "lucide"), again.icon)
        // Test_TeamFolders.kt: a photo applied is no icon to bring back; the copy it was kept as names it.
        draft.finishPhoto(byteArrayOf(4, 5, 6), draft.startPhoto(), "icon-copy.png")
        assertNull(draft.picked())
        assertEquals("icon-copy.png", draft.copy)
        // Test_TeamFolders.kt: with nothing picked nothing is kept, so the folder's icon as it is by then shows.
        assertNull(TeamFolderIconDraft(ownIcon).picked())
    }

    @Test
    fun test_a_photo_picked_while_the_dialog_was_made_again_reaches_its_chooser_once_the_folders_are_read() {
        val out =
            TeamIconChooserReturn<String>(
                teamId = 1,
                folderId = 2,
                from = "READER",
                icon = TeamFolderIcon("emoji", "📰"),
                keptPhoto = null,
                photo = null,
                photoOut = true,
            )
        val returns = returns()
        // Test_TeamFolders.kt: the picker answers before the folders are read, so the photo is held, and the chooser
        // comes back once, over City Hall's settings as opened from the feed list, with its icon and the photo.
        returns.restore(out)
        assertTrue(returns.photoReturned("photo"))
        val reopen = requireNotNull(returns.foldersRead(1, "active", listing()))
        assertEquals("City Hall", reopen.folder.title)
        assertEquals("READER", reopen.from)
        assertEquals(out.icon, reopen.icon)
        assertEquals("photo", reopen.photo)
        assertFalse(reopen.photoStillOut)
        assertNull(returns.foldersRead(1, "active", listing()))
        // Test_TeamFolders.kt: folders read before the answer bring the chooser back with the picker still out for it.
        returns.restore(out)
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
            returns.restore(saved)
            assertTrue(returns.photoReturned("photo"))
            assertNull(returns.foldersRead(team.first, team.second, read))
        }
        // Test_TeamFolders.kt: a dialog made again once more before its folders are read, as a phone turned there and
        // back does, keeps the chooser still to come back, before the picker answers and after.
        returns.restore(out)
        val turnedBack = returns()
        turnedBack.restore(returns.save(null))
        assertTrue(turnedBack.photoReturned("photo"))
        val turnedAgain = returns()
        turnedAgain.restore(turnedBack.save(null))
        val twice = requireNotNull(turnedAgain.foldersRead(1, "active", listing()))
        assertEquals("photo", twice.photo)
        assertEquals(out.icon, twice.icon)
        // Test_TeamFolders.kt: an answer with no chooser coming back, or for none whose picker was out, is dropped.
        returns.restore(null)
        assertFalse(returns.photoReturned("photo"))
        returns.restore(out.copy(photoOut = false))
        assertFalse(returns.photoReturned("photo"))
        assertNull(requireNotNull(returns.foldersRead(1, "active", listing())).photo)
    }

    @Test
    fun test_a_photo_of_any_size_is_copied_once_as_it_is_read_and_comes_back_from_that_copy_with_save_on() {
        // Test_TeamFolders.kt: a detailed photo's PNG, far bigger than a saved state should hold, is written as a copy
        // before the chooser shows it.
        val png = ByteArray(300 * 1024) { (it * 31).toByte() }
        val chooser = photos(mapOf("big" to png))
        assertEquals(TeamFolderIconDraft.PhotoOutcome.APPLIED, runBlocking { chooser.read("big") })
        val copy = requireNotNull(chooser.kept)
        assertEquals(listOf(copy), files())
        assertNull(chooser.reading)
        // Test_TeamFolders.kt: the saved state names that copy and nothing else, and the dialog made again twice
        // before its folders are read goes on naming it.
        val open = TeamIconChooserReturn(1, 2, "LIST", chooser.draft.picked(), chooser.kept, chooser.reading, photoOut = false)
        assertNull(open.icon)
        assertNull(open.photo)
        // Test_TeamFolders.kt: the dialog destroyed to be made again keeps the copy its saved state names.
        val leaving = returns()
        leaving.save(open)
        leaving.goingAway(chooser.kept)
        assertEquals(listOf(copy), files())
        val again = returns()
        again.restore(open)
        val turned = returns()
        turned.restore(again.save(null))
        val reopen = requireNotNull(turned.foldersRead(1, "active", listing()))
        assertEquals(copy, reopen.keptPhoto)
        // Test_TeamFolders.kt: the chooser that comes back shows the folder's icon, Save off, until it has read the
        // copy back, then the photo, Save on, to send the same image; nothing is written again.
        val back = photos(kept = reopen.keptPhoto)
        assertFalse(back.draft.changed)
        assertTrue(runBlocking { back.keptBack() })
        assertTrue(back.draft.changed)
        assertArrayEquals(png, (back.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        assertEquals(copy, back.kept)
        assertEquals(listOf(copy), files())
    }

    @Test
    fun test_a_photo_whose_copy_is_not_whole_comes_back_as_itself_and_is_read_once() {
        val emoji = TeamFolderIcon("emoji", "📰")
        // Test_TeamFolders.kt: read, its copy still being written when the dialog goes: the saved state carries the
        // photo and names no copy, and the write given up leaves nothing.
        val io = HeldWork()
        val chooser = photos(mapOf("photo" to byteArrayOf(1, 2)), copies(io), picked = emoji)
        val load = CoroutineScope(Dispatchers.Unconfined).launch { chooser.read("photo") }
        assertEquals("photo", chooser.reading)
        assertNull(chooser.kept)
        load.cancel()
        io.runAll()
        assertEquals(listOf<String>(), files())
        val open = TeamIconChooserReturn(1, 2, "READER", chooser.draft.picked(), chooser.kept, chooser.reading, photoOut = false)
        // Test_TeamFolders.kt: one whose write finishes after the state was saved, the dialog then destroyed to be made
        // again: that state carries the photo, so the copy is named by nothing and goes.
        val late = photos(mapOf("photo" to byteArrayOf(1, 2)), copies(io))
        CoroutineScope(Dispatchers.Unconfined).launch { late.read("photo") }
        val leaving = returns()
        val lateOpen = TeamIconChooserReturn(1, 2, "LIST", late.draft.picked(), late.kept, late.reading, photoOut = false)
        val state = requireNotNull(leaving.save(lateOpen))
        assertNull(state.keptPhoto)
        assertEquals("photo", state.photo)
        io.runAll()
        assertEquals(1, files().size)
        leaving.goingAway(late.kept)
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: the chooser that comes back gets it to read, once, over the icon picked before it.
        val again = returns()
        again.restore(open)
        val reopen = requireNotNull(again.foldersRead(1, "active", listing()))
        assertEquals("photo", reopen.photo)
        assertEquals(emoji, reopen.icon)
        assertNull(reopen.keptPhoto)
        assertNull(again.foldersRead(1, "active", listing()))
        // Test_TeamFolders.kt: one that can no longer be read, its grant gone with the app, leaves the icon picked
        // before it, Save as it was.
        val back = photos(picked = reopen.icon)
        assertEquals(TeamFolderIconDraft.PhotoOutcome.UNREADABLE, runBlocking { back.read("photo") })
        assertEquals(emoji, back.draft.picked())
        assertTrue(back.draft.changed)
        assertNull(back.reading)
        // Test_TeamFolders.kt: a copy that can't be written still lets the photo be saved, and the saved state carries
        // the photo itself to be read again.
        val notAFolder = TeamIconPhotoCopies(temporaryFolder.newFile("not_a_folder"), Dispatchers.Unconfined, held)
        val unwritable = photos(mapOf("photo" to byteArrayOf(1, 2)), notAFolder)
        assertEquals(TeamFolderIconDraft.PhotoOutcome.APPLIED, runBlocking { unwritable.read("photo") })
        assertTrue(unwritable.draft.changed)
        assertNull(unwritable.kept)
        assertEquals("photo", unwritable.reading)
        // Test_TeamFolders.kt: with the picker out again for it, a pick given up leaves it to be read, and a new pick
        // takes its place, as they do in the chooser itself; made again twice, it still comes back.
        val out = open.copy(photoOut = true)
        val givenUp = returns()
        givenUp.restore(out)
        assertTrue(givenUp.photoReturned(null))
        assertEquals("photo", requireNotNull(givenUp.foldersRead(1, "active", listing())).photo)
        val newer = returns()
        newer.restore(out)
        assertTrue(newer.photoReturned("newer"))
        assertEquals("newer", requireNotNull(newer.foldersRead(1, "active", listing())).photo)
        val turned = returns()
        turned.restore(open)
        val turnedAgain = returns()
        turnedAgain.restore(turned.save(null))
        assertEquals("photo", requireNotNull(turnedAgain.foldersRead(1, "active", listing())).photo)
    }

    @Test
    fun test_a_copy_goes_when_its_photo_stops_being_the_pick_and_when_the_chooser_closes_for_good() {
        val pngs = mapOf("a" to byteArrayOf(1), "b" to byteArrayOf(2))

        fun applied() = photos(pngs).also { runBlocking { it.read("a") } }
        // Test_TeamFolders.kt: another photo applied takes its place, and its copy is the only one left.
        val replaced = applied()
        runBlocking { replaced.read("b") }
        assertEquals(listOf(requireNotNull(replaced.kept)), files())
        replaced.closed()
        // Test_TeamFolders.kt: a color, preset or emoji picked over it.
        for (pick in listOf<(TeamIconChooserPhotos<String>) -> Unit>(
            { it.pickColor("#e53935") },
            { it.pickPreset("anchor", "lucide") },
            { it.pickEmoji("📰") },
        )) {
            val chooser = applied()
            assertEquals(1, files().size)
            pick(chooser)
            assertNull(chooser.kept)
            assertEquals(listOf<String>(), files())
        }
        // Test_TeamFolders.kt: Cancel, Save, back, the folder gone or no longer the person's, and the dialog
        // finishing all close the chooser for good (TeamFolderIconChooser.dismiss).
        applied().closed()
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: a chooser still to come back that won't, for each reason, and one whose dialog
        // finishes before its folders are read.
        val out = TeamIconChooserReturn<String>(1, 2, "LIST", null, null, null, photoOut = false)
        for ((saved, team, read) in listOf(
            Triple(out.copy(folderId = 99), 1L to "active", listing()),
            Triple(out, 1L to "active", listing(canEdit = false)),
            Triple(out, 1L to "inactive", listing()),
            Triple(out, 2L to "active", listing()),
        )) {
            val returns = returns()
            returns.restore(saved.copy(keptPhoto = applied().kept))
            assertNull(returns.foldersRead(team.first, team.second, read))
            assertEquals(listOf<String>(), files())
        }
        val finishing = returns()
        finishing.restore(out.copy(keptPhoto = applied().kept))
        finishing.finishing()
        assertEquals(listOf<String>(), files())
        assertNull(finishing.foldersRead(1, "active", listing()))
    }

    @Test
    fun test_two_dialogs_each_get_their_own_photo_back_whichever_is_made_again_first_with_a_new_dialog_between() {
        for (firstMadeAgain in listOf("a", "b")) {
            val a = photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }
            val b = photos(mapOf("b" to byteArrayOf(2))).also { runBlocking { it.read("b") } }
            val states =
                mapOf(
                    "a" to TeamIconChooserReturn<String>(1, 2, "LIST", null, a.kept, null, photoOut = false),
                    "b" to TeamIconChooserReturn<String>(1, 2, "LIST", null, b.kept, null, photoOut = false),
                )
            // Test_TeamFolders.kt: a third team dialog, opened new over them, sweeps the folder and leaves both.
            assertNull(made(null))
            assertEquals(2, files().size)
            val order = if (firstMadeAgain == "a") listOf("a" to 1, "b" to 2) else listOf("b" to 2, "a" to 1)
            for ((dialog, byte) in order) {
                val back = requireNotNull(made(states.getValue(dialog)))
                assertArrayEquals(byteArrayOf(byte.toByte()), (back.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
                back.closed()
            }
            assertEquals(listOf<String>(), files())
        }
    }

    @Test
    fun test_a_copy_no_dialog_names_is_swept_once_it_is_a_day_old_and_not_before() {
        val now = System.currentTimeMillis()
        val hour = 60 * 60 * 1000L
        copiesDir.mkdirs()
        for ((name, age) in listOf("icon-abandoned.png" to 25 * hour, "icon-other-dialog.png" to hour, "icon-named.png" to 25 * hour)) {
            File(copiesDir, name).apply {
                writeBytes(byteArrayOf(1))
                setLastModified(now - age)
            }
        }
        // Test_TeamFolders.kt: the app was killed with a chooser open and that dialog never came back a day later:
        // its copy goes. Another dialog's, an hour old, stays, and so does the one the dialog being made from its saved
        // state names, however old (TeamFoldersPane.restoreIconChooser).
        val copies = copies()
        returns(copies).restore(TeamIconChooserReturn(1, 2, "LIST", null, "icon-named.png", null, photoOut = false))
        copies.sweep(now)
        assertEquals(listOf("icon-named.png", "icon-other-dialog.png"), files())
    }

    @Test
    fun test_the_copies_do_no_file_work_in_the_thread_that_asks_only_on_the_dispatcher_they_are_given() {
        val io = HeldWork()
        val copies = copies(io)
        val asking = CoroutineScope(Dispatchers.Unconfined)
        var name: String? = null
        asking.launch { name = copies.keep(byteArrayOf(1, 2)) }
        assertNull(name)
        assertEquals(listOf<String>(), files())
        io.runAll()
        val copy = requireNotNull(name)
        assertEquals(listOf(copy), files())
        var read: ByteArray? = null
        asking.launch { read = copies.read(copy) }
        assertNull(read)
        io.runAll()
        assertArrayEquals(byteArrayOf(1, 2), read)
        File(copiesDir, copy).setLastModified(0)
        copies.touch(copy)
        assertEquals(0L, File(copiesDir, copy).lastModified())
        io.runAll()
        assertTrue(File(copiesDir, copy).lastModified() > 0)
        copies.forget(copy)
        assertEquals(listOf(copy), files())
        io.runAll()
        assertEquals(listOf<String>(), files())
        File(copiesDir, "icon-old.png").apply {
            writeBytes(byteArrayOf(1))
            setLastModified(0)
        }
        copies.sweep()
        assertEquals(listOf("icon-old.png"), files())
        io.runAll()
        assertEquals(listOf<String>(), files())
    }

    @Test
    fun test_a_kept_copy_gone_brings_the_chooser_back_on_its_earlier_picks_and_a_pick_made_meanwhile_wins() {
        // Test_TeamFolders.kt: a copy gone by the time the chooser comes back: no photo, Save off, nothing to send,
        // and the chooser says the image couldn't be read (keptBack false).
        val gone = photos(kept = "icon-00000000-0000-0000-0000-000000000000.png")
        assertFalse(runBlocking { gone.keptBack() })
        assertNull(gone.kept)
        assertNull(gone.draft.picked())
        assertFalse(gone.draft.changed)
        // Test_TeamFolders.kt: gone while a newer photo is still being read, it says nothing, and the newer photo shows.
        val readingIo = HeldWork()
        val newer = photos(mapOf("b" to byteArrayOf(2)), copies(readingIo), kept = "icon-00000000-0000-0000-0000-000000000000.png")
        var nothingToSay: Boolean? = null
        CoroutineScope(Dispatchers.Unconfined).launch { nothingToSay = newer.keptBack() }
        CoroutineScope(Dispatchers.Unconfined).launch { newer.read("b") }
        readingIo.runAll()
        assertEquals(true, nothingToSay)
        assertArrayEquals(byteArrayOf(2), (newer.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        newer.closed()
        readingIo.runAll()
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: an emoji picked while the copy is being read back is the pick, and the copy goes.
        val copy = requireNotNull(photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }.kept)
        val io = HeldWork()
        val back = photos(copies = copies(io), kept = copy)
        CoroutineScope(Dispatchers.Unconfined).launch { back.keptBack() }
        back.pickEmoji("📰")
        io.runAll()
        assertEquals("📰", back.draft.picked()?.data)
        assertTrue(back.draft.choiceToSave() is TeamFolderIconChoice.Icon)
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: read back, then a newer photo that can't be read leaves the photo read back.
        val kept = requireNotNull(photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }.kept)
        val reread = photos(kept = kept)
        assertTrue(runBlocking { reread.keptBack() })
        assertEquals(TeamFolderIconDraft.PhotoOutcome.UNREADABLE, runBlocking { reread.read("gone") })
        assertArrayEquals(byteArrayOf(1), (reread.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        assertEquals(listOf(kept), files())
    }

    @Test
    fun test_the_copy_the_last_saved_state_names_is_there_when_the_dialog_is_made_again_from_it_whatever_came_after() {
        // Test_TeamFolders.kt: the chooser shows photo A, its copy kept; photo B is picked and still being written when
        // the state is saved, so the state names A's copy and carries B; B then finishes before the dialog is destroyed
        // to be made again.
        val io = HeldWork()
        val copies = copies(io)
        val leaving = returns(copies)
        val chooser = photos(mapOf("a" to byteArrayOf(1), "b" to byteArrayOf(2)), copies, release = leaving::release)
        CoroutineScope(Dispatchers.Unconfined).launch { chooser.read("a") }
        io.runAll()
        val a = requireNotNull(chooser.kept)
        CoroutineScope(Dispatchers.Unconfined).launch { chooser.read("b") }
        val open = TeamIconChooserReturn(1, 2, "LIST", chooser.draft.picked(), chooser.kept, chooser.reading, photoOut = false)
        val state = requireNotNull(leaving.save(open))
        assertEquals(a, state.keptPhoto)
        assertEquals("b", state.photo)
        io.runAll()
        assertArrayEquals(byteArrayOf(2), (chooser.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        leaving.goingAway(chooser.kept)
        io.runAll()
        // Test_TeamFolders.kt: A's copy, which the state names, is still there; B's, which nothing reads, is not.
        assertEquals(listOf(a), files())
        // Test_TeamFolders.kt: made again from that state with B no longer readable, its grant gone with the app: the
        // chooser comes back with photo A, Save on.
        val again = returns()
        again.restore(state)
        copies().sweep()
        val reopen = requireNotNull(again.foldersRead(1, "active", listing()))
        val back = photos(kept = reopen.keptPhoto, release = again::release)
        assertTrue(runBlocking { back.keptBack() })
        assertEquals(TeamFolderIconDraft.PhotoOutcome.UNREADABLE, runBlocking { back.read(requireNotNull(reopen.photo)) })
        assertTrue(back.draft.changed)
        assertArrayEquals(byteArrayOf(1), (back.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        assertEquals(listOf(a), files())
    }

    @Test
    fun test_a_copy_kept_only_for_a_saved_state_goes_once_no_dialog_can_be_made_from_that_state() {
        val pngs = mapOf("a" to byteArrayOf(1), "b" to byteArrayOf(2))

        fun state(chooser: TeamIconChooserPhotos<String>) =
            TeamIconChooserReturn(1, 2, "LIST", chooser.draft.picked(), chooser.kept, chooser.reading, photoOut = false)
        // Test_TeamFolders.kt: the state names the photo's copy, then a color is picked over it: the copy stays while
        // that state can still make the dialog again, and goes once it can't: the dialog resumes, a newer state is
        // saved that names no copy, or the dialog finishes.
        for ((how, stateEnds) in listOf<Pair<String, (TeamIconChooserReturns<String>, TeamIconChooserPhotos<String>) -> Unit>>(
            "resumed" to { returns, _ -> returns.resumed() },
            "saved again" to { returns, chooser -> returns.save(state(chooser)) },
            "finishing" to { returns, _ -> returns.finishing() },
        )) {
            val returns = returns()
            val chooser = photos(pngs, release = returns::release).also { runBlocking { it.read("a") } }
            returns.save(state(chooser))
            chooser.pickColor("#e53935")
            assertEquals(how, 1, files().size)
            stateEnds(returns, chooser)
            assertEquals(how, listOf<String>(), files())
        }
        // Test_TeamFolders.kt: a dialog finishing closes its open chooser after it finishes (the dismiss listener runs
        // later), and the copy the last state named goes then.
        val finishing = returns()
        val open = photos(pngs, release = finishing::release).also { runBlocking { it.read("a") } }
        finishing.save(state(open))
        finishing.finishing()
        open.closed()
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: once the dialog has resumed, a photo replaced lets its copy go at once.
        val resumed = returns()
        val shown = photos(pngs, release = resumed::release).also { runBlocking { it.read("a") } }
        resumed.save(state(shown))
        resumed.resumed()
        runBlocking { shown.read("b") }
        assertEquals(listOf(requireNotNull(shown.kept)), files())
    }

    @Test
    fun test_the_sweeps_day_counts_from_when_a_saved_state_last_named_a_copy_not_from_the_pick() {
        val hour = 60 * 60 * 1000L
        val twoDaysAgo = System.currentTimeMillis() - 48 * hour
        val named = "icon-0000000a.png"
        val notNamed = "icon-0000000b.png"
        copiesDir.mkdirs()
        for (name in listOf(named, notNamed)) {
            File(copiesDir, name).apply {
                writeBytes(byteArrayOf(1))
                setLastModified(twoDaysAgo)
            }
        }
        // Test_TeamFolders.kt: a dialog in the background, its photo picked two days ago, saved its state an hour before
        // another team dialog is made: that dialog's sweep leaves the copy the state named, and removes the one no state
        // has named since it was written two days ago.
        returns().save(TeamIconChooserReturn(1, 2, "LIST", null, named, null, photoOut = false))
        copies().sweep(System.currentTimeMillis() + hour)
        assertEquals(listOf(named), files())
        // Test_TeamFolders.kt: a state that names a copy gone by then does not bring it back.
        returns().save(TeamIconChooserReturn(1, 2, "LIST", null, notNamed, null, photoOut = false))
        assertEquals(listOf(named), files())
    }

    @Test
    fun test_a_pick_made_while_the_kept_photo_is_read_back_does_what_it_does_once_the_photo_shows() {
        for ((what, pick) in listOf<Pair<String, (TeamIconChooserPhotos<String>) -> Unit>>(
            "color" to { it.pickColor("#e53935") },
            "preset" to { it.pickPreset("anchor", "lucide") },
            "emoji" to { it.pickEmoji("📰") },
        )) {
            // Test_TeamFolders.kt: the tap once the photo shows, over the folder's own icon, a blue landmark.
            val shown = photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }
            pick(shown)
            // Test_TeamFolders.kt: the same tap before the copy of the photo has been read back, the folder's own icon
            // showing meanwhile.
            val copy = requireNotNull(photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }.kept)
            val io = HeldWork()
            val back = photos(copies = copies(io), kept = copy)
            var said: Boolean? = null
            CoroutineScope(Dispatchers.Unconfined).launch { said = back.keptBack() }
            pick(back)
            assertEquals(what, shown.draft.icon, back.draft.icon)
            // Test_TeamFolders.kt: the read back still under way finds the pick changed, so the pick wins, as any pick
            // does: it applies nothing and says nothing, and the copy goes.
            io.runAll()
            assertEquals(what, true, said)
            assertEquals(what, shown.draft.icon, back.draft.icon)
            assertEquals(what, listOf<String>(), files())
        }
    }

    @Test
    fun test_a_sweep_asked_while_another_dialogs_touch_is_pending_runs_after_it_on_the_queue_every_dialog_shares() {
        val name = "icon-0000000d.png"
        copiesDir.mkdirs()
        val copy =
            File(copiesDir, name).apply {
                writeBytes(byteArrayOf(1))
                setLastModified(System.currentTimeMillis() - 48 * 60 * 60 * 1000L)
            }
        val twoDaysOld = copy.lastModified()
        // Test_TeamFolders.kt: two dialogs' copies, made as the app makes them, share the process's one queue.
        val saving = TeamIconPhotoCopies.inCache(temporaryFolder.root)
        val made = TeamIconPhotoCopies.inCache(temporaryFolder.root)
        assertSame(TeamIconPhotoCopies.processQueue, saving.queue)
        assertSame(saving.queue, made.queue)
        // Test_TeamFolders.kt: with the queue still busy, one dialog's saved state names the copy, two days old, and
        // another dialog made just after asks for its sweep while that touch is still pending.
        val busy = CountDownLatch(1)
        try {
            CoroutineScope(TeamIconPhotoCopies.processQueue).launch { busy.await() }
            saving.touch(name)
            made.sweep()
            assertEquals(twoDaysOld, copy.lastModified())
        } finally {
            busy.countDown()
        }
        // Test_TeamFolders.kt: once both have run, in the order they were asked, the copy is still there.
        runBlocking { withContext(TeamIconPhotoCopies.processQueue) {} }
        assertEquals(listOf(name), files())
    }

    @Test
    fun test_the_processs_queue_runs_what_it_is_given_one_at_a_time_in_the_order_given() {
        val askers = 4
        val each = 500
        val ran = ConcurrentLinkedQueue<Pair<Int, Int>>()
        val running = AtomicInteger()
        val overlaps = AtomicInteger()
        val done = CountDownLatch(askers * each)
        val go = CountDownLatch(1)
        // Test_TeamFolders.kt: four threads, as four dialogs would, hand the queue 500 pieces of work each, all at once.
        val threads =
            (0 until askers).map { asker ->
                thread {
                    go.await()
                    val scope = CoroutineScope(TeamIconPhotoCopies.processQueue)
                    repeat(each) { piece ->
                        scope.launch {
                            if (running.incrementAndGet() != 1) overlaps.incrementAndGet()
                            ran += asker to piece
                            Thread.yield()
                            running.decrementAndGet()
                            done.countDown()
                        }
                    }
                }
            }
        go.countDown()
        threads.forEach { it.join() }
        assertTrue(done.await(30, TimeUnit.SECONDS))
        // Test_TeamFolders.kt: never two at once, and each thread's work in the order it gave it.
        assertEquals(0, overlaps.get())
        for (asker in 0 until askers) {
            assertEquals((0 until each).toList(), ran.filter { it.first == asker }.map { it.second })
        }
    }

    @Test
    fun test_a_copy_this_app_still_has_a_use_for_is_never_swept_whatever_order_its_dialogs_were_made_in() {
        val twoDaysAgo = System.currentTimeMillis() - 48 * 60 * 60 * 1000L
        // Test_TeamFolders.kt: a dialog shows a photo it copied two days ago and has been on screen since, its state
        // not saved again. Another team dialog made over it sweeps before the first is stopped and saves its state
        // (Android creates the new dialog first), so that touch comes after the sweep: the copy stays.
        val shown = photos(mapOf("a" to byteArrayOf(1))).also { runBlocking { it.read("a") } }
        val copy = requireNotNull(shown.kept)
        File(copiesDir, copy).setLastModified(twoDaysAgo)
        val overCopies = copies()
        val over = returns(overCopies)
        over.restore(null)
        overCopies.sweep()
        returns().save(TeamIconChooserReturn(1, 2, "LIST", null, copy, null, photoOut = false))
        assertEquals(listOf(copy), files())
        // Test_TeamFolders.kt: the dialog over it finishes and is destroyed, which ends its own holds and no other
        // dialog's. The first, back on screen after two days stopped, still holds its copy, so a third dialog made over
        // it, sweeping before the first saves again, leaves it.
        over.finishing()
        over.destroyed()
        File(copiesDir, copy).setLastModified(twoDaysAgo)
        copies().sweep()
        assertEquals(listOf(copy), files())
        // Test_TeamFolders.kt: the app started again, a dialog made from a state that names a copy written before it
        // was closed, two days old, and another dialog made over it before it saves: that copy stays too.
        val restored = "icon-0000000c.png"
        File(copiesDir, restored).apply {
            writeBytes(byteArrayOf(2))
            setLastModified(twoDaysAgo)
        }
        returns().restore(TeamIconChooserReturn(1, 2, "LIST", null, restored, null, photoOut = false))
        copies().sweep()
        assertEquals(listOf(copy, restored).sorted(), files())
    }

    @Test
    fun test_a_dialog_destroyed_to_be_made_again_holds_nothing_so_its_copy_waits_a_day_for_it_and_goes_if_it_never_comes() {
        val hour = 60 * 60 * 1000L
        val twoDaysAgo = System.currentTimeMillis() - 48 * hour

        // Test_TeamFolders.kt: a dialog whose chooser shows a photo, its copy kept or read back, saves its state and is
        // destroyed to be made again (TeamDialogActivity.onDestroy, not finishing); stoppedSince is when it saved, when
        // it was stopped long before its destruction.
        fun destroyedToBeMadeAgain(
            returns: TeamIconChooserReturns<String>,
            chooser: TeamIconChooserPhotos<String>,
            stoppedSince: Long? = null,
        ): TeamIconChooserReturn<String> {
            val open = TeamIconChooserReturn(1, 2, "LIST", chooser.draft.picked(), chooser.kept, chooser.reading, photoOut = false)
            val state = requireNotNull(returns.save(open))
            stoppedSince?.let { File(copiesDir, requireNotNull(state.keptPhoto)).setLastModified(it) }
            returns.goingAway(chooser.kept)
            returns.destroyed()
            return state
        }

        fun namedAt(state: TeamIconChooserReturn<String>) = File(copiesDir, requireNotNull(state.keptPhoto)).lastModified()

        // Test_TeamFolders.kt: a dialog's chooser showing a photo it has just kept a copy of.
        fun showing(
            png: Byte,
            copies: TeamIconPhotoCopies,
            returns: TeamIconChooserReturns<String>,
        ) = photos(mapOf("photo" to byteArrayOf(png)), copies, release = returns::release).also { runBlocking { it.read("photo") } }
        // Test_TeamFolders.kt: a chooser with a photo kept two days ago, its dialog saving and destroyed to be made
        // again, and the system dropping that state without ever making it again (its task discarded while the app
        // lives): another dialog's sweep within the day of the save leaves the copy, one a day and more after removes it.
        val leavingCopies = copies()
        val leaving = returns(leavingCopies)
        val kept = showing(1, leavingCopies, leaving)
        File(copiesDir, requireNotNull(kept.kept)).setLastModified(twoDaysAgo)
        val dropped = destroyedToBeMadeAgain(leaving, kept)
        copies().sweep(namedAt(dropped) + 23 * hour)
        assertEquals(listOf(kept.kept), files())
        copies().sweep(namedAt(dropped) + 25 * hour)
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: a dialog made again within the day gets its photo back and holds it again, so another
        // dialog's sweep a day and more after the save leaves it while it lives.
        val turningCopies = copies()
        val turning = returns(turningCopies)
        val shown = showing(2, turningCopies, turning)
        val state = destroyedToBeMadeAgain(turning, shown)
        val againCopies = copies()
        val again = returns(againCopies)
        again.restore(state)
        againCopies.sweep()
        val reopen = requireNotNull(again.foldersRead(1, "active", listing()))
        val back = photos(copies = againCopies, kept = reopen.keptPhoto, release = again::release)
        assertTrue(runBlocking { back.keptBack() })
        assertArrayEquals(byteArrayOf(2), (back.draft.choiceToSave() as TeamFolderIconChoice.Image).png)
        copies().sweep(namedAt(state) + 25 * hour)
        assertEquals(listOf(state.keptPhoto), files())
        // Test_TeamFolders.kt: that dialog too saves and is destroyed to be made again, never to be: the hold its
        // restore began ends with it, and the copy goes a day and more after that save, not within it.
        val droppedAgain = destroyedToBeMadeAgain(again, back)
        copies().sweep(namedAt(droppedAgain) + 23 * hour)
        assertEquals(listOf(state.keptPhoto), files())
        copies().sweep(namedAt(droppedAgain) + 25 * hour)
        assertEquals(listOf<String>(), files())
        // Test_TeamFolders.kt: a dialog stopped two days ago keeps the state it saved then, and the system destroys it
        // to be made again only now: the copy's day counts from its destruction, so a dialog made now leaves it.
        val stoppedCopies = copies()
        val stopped = returns(stoppedCopies)
        val stoppedShown = showing(3, stoppedCopies, stopped)
        val stoppedState = destroyedToBeMadeAgain(stopped, stoppedShown, stoppedSince = twoDaysAgo)
        copies().sweep()
        assertEquals(listOf(stoppedState.keptPhoto), files())
    }

    @Test
    fun test_every_dialogs_copies_as_the_app_makes_them_share_the_processs_holds_and_copies_given_a_set_of_their_own_share_none() {
        val twoDaysAgo = System.currentTimeMillis() - 48 * 60 * 60 * 1000L

        fun twoDaysOld(name: String) {
            copiesDir.mkdirs()
            File(copiesDir, name).apply {
                writeBytes(byteArrayOf(1))
                setLastModified(twoDaysAgo)
            }
        }

        fun queueDone() = runBlocking { withContext(TeamIconPhotoCopies.processQueue) {} }
        // Test_TeamFolders.kt: two dialogs' copies, made as the app makes them. The first, made again from a state that
        // names a copy two days old, holds it, and the second's sweep leaves it; once the first is destroyed, the
        // second's next sweep removes it.
        val holding = TeamIconPhotoCopies.inCache(temporaryFolder.root)
        val other = TeamIconPhotoCopies.inCache(temporaryFolder.root)
        try {
            twoDaysOld("icon-0000000e.png")
            holding.hold("icon-0000000e.png")
            other.sweep()
            queueDone()
            assertEquals(listOf("icon-0000000e.png"), files())
            holding.endHolds()
            other.sweep()
            queueDone()
            assertEquals(listOf<String>(), files())
            // Test_TeamFolders.kt: copies given a set of their own, as this test's are, see none of the process's
            // holds: their sweep removes a copy only a dialog of the app holds.
            twoDaysOld("icon-0000000f.png")
            holding.hold("icon-0000000f.png")
            queueDone()
            copies().sweep()
            assertEquals(listOf<String>(), files())
        } finally {
            // Test_TeamFolders.kt: the first dialog destroyed, so no name this test held stays in the process's set.
            holding.endHolds()
            queueDone()
        }
    }
}

// Test_TeamFolders.kt: a stand in for the copies' queue (TeamIconPhotoCopies.processQueue), which holds what it is
// given in order and runs nothing until the test lets it, so a test sees which file work waits for it and that none
// is done in the thread that asks.
private class HeldWork : CoroutineDispatcher() {
    private val held = ArrayDeque<Runnable>()

    override fun dispatch(
        context: CoroutineContext,
        block: Runnable,
    ) {
        held.addLast(block)
    }

    fun runAll() {
        while (held.isNotEmpty()) held.removeFirst().run()
    }
}
