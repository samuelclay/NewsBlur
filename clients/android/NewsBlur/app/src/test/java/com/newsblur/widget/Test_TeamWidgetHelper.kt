package com.newsblur.widget

import android.content.Intent
import android.content.SharedPreferences
import com.newsblur.R
import com.newsblur.activity.AllStoriesItemsList
import com.newsblur.activity.FolderItemsList
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Folder
import com.newsblur.network.FolderPath
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamFixture
import com.newsblur.team.TeamState
import com.newsblur.team.TeamStringsXml
import com.newsblur.util.AppConstants
import com.newsblur.util.FeedSet
import com.newsblur.util.PrefConstants
import com.newsblur.viewModel.FeedFolderData
import io.mockk.every
import io.mockk.mockk
import io.mockk.verify
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamWidgetHelper.kt: unit tests for team folder widget option extraction, subtree feed
// aggregation, selection persistence and stale fallback, header formatting, and FeedSet routing.
class Test_TeamWidgetHelper {
    @Test
    fun test_non_team_user_has_no_team_folder_options_and_personal_folders_are_excluded() {
        val response = TeamFixture.response()
        val data = FeedFolderData(response.folders.toList(), response.feeds.toList())

        assertTrue(TeamWidgetHelper.buildTeamFolderOptions(null, data).isEmpty())

        val options = TeamWidgetHelper.buildTeamFolderOptions(response.teamState, data)
        assertEquals(
            listOf(
                "Harbor Dispatch",
                "Harbor Dispatch ▸ City Hall",
                "Harbor Dispatch ▸ Competitors",
                "Harbor Dispatch ▸ Schools",
            ),
            options.map { it.flatPath },
        )
        assertEquals(listOf("Harbor Dispatch", "City Hall", "Competitors", "Schools"), options.map { it.displayTitle })
        assertEquals(listOf(1L, 2L, 8L, 7L), options.map { it.folderId })
        assertEquals(
            listOf(TeamState.MODE_SHARED, TeamState.MODE_SHARED, TeamState.MODE_RECEIPTS, TeamState.MODE_PERSONAL),
            options.map { it.readMode },
        )
        assertTrue(options.none { it.flatPath.contains("Reading") || it.flatPath == AppConstants.ROOT_FOLDER })
    }

    @Test
    fun test_parent_team_folder_aggregates_all_active_descendant_feeds_and_excludes_muted_feeds() {
        val nestedTeamFolders =
            """{
              "Harbor Dispatch": {"id": 1, "path": ["Harbor Dispatch"], "read_mode": "shared", "audience": "everyone", "assignees": [],
                "can_edit": true, "root": true, "team_id": 1, "team_name": "Harbor Dispatch", "role": "owner", "members": ${TeamFixture.MEMBERS}},
              "Harbor Dispatch - City": {"id": 10, "path": ["Harbor Dispatch", "City"], "read_mode": "shared",
                "audience": "everyone", "assignees": [], "can_edit": true},
              "Harbor Dispatch - City Hall": {"id": 2, "path": ["Harbor Dispatch", "City Hall"], "read_mode": "shared",
                "audience": "everyone", "assignees": [23, 24], "can_edit": true},
              "Harbor Dispatch - City Hall - Budget": {"id": 11, "path": ["Harbor Dispatch", "City Hall", "Budget"], "read_mode": "receipts",
                "audience": "everyone", "assignees": [23], "can_edit": true},
              "Harbor Dispatch - Competitors": {"id": 8, "path": ["Harbor Dispatch", "Competitors"], "read_mode": "receipts",
                "audience": [23, 24, 26], "assignees": [24], "can_edit": true}
            }"""
        val json =
            """
            {
              "authenticated": true,
              "folders": [
                {"Reading": [373]},
                {"Harbor Dispatch": [
                  {"City": [600]},
                  {"City Hall": [84, 113, {"Budget": [500, 9]}]},
                  {"Competitors": [295, 9]}
                ]}
              ],
              "feeds": {
                "9": {"id": 9, "feed_title": "Slate", "active": false},
                "84": {"id": 84, "feed_title": "MakeUseOf", "active": true},
                "113": {"id": 113, "feed_title": "Civic", "active": true},
                "295": {"id": 295, "feed_title": "Rival", "active": true},
                "373": {"id": 373, "feed_title": "Own", "active": true},
                "500": {"id": 500, "feed_title": "Ledger", "active": true},
                "600": {"id": 600, "feed_title": "Metro", "active": true}
              },
              "team_folders": $nestedTeamFolders,
              "team_sites": {"84": "shared", "113": "shared", "295": "receipts", "9": "receipts", "500": "receipts", "600": "shared"}
            }
            """.trimIndent()
        val response = TeamFixture.response(json)
        // Test_TeamWidgetHelper.kt: also verify descendant feeds aggregate even if Folder.children is empty.
        val foldersWithoutChildren =
            response.folders.map { original ->
                Folder().apply {
                    name = original.name
                    parents = ArrayList(original.parents)
                    feedIds = ArrayList(original.feedIds)
                }
            }
        val options = TeamWidgetHelper.buildTeamFolderOptions(response.teamState, FeedFolderData(foldersWithoutChildren, response.feeds.toList()))
        val byPath = options.associateBy { it.flatPath }

        assertEquals(setOf("600", "84", "113", "500", "295"), byPath.getValue("Harbor Dispatch").feedIds)
        assertEquals(setOf("600"), byPath.getValue("Harbor Dispatch ▸ City").feedIds)
        assertEquals(setOf("84", "113", "500"), byPath.getValue("Harbor Dispatch ▸ City Hall").feedIds)
        assertEquals(setOf("500"), byPath.getValue("Harbor Dispatch ▸ City Hall ▸ Budget").feedIds)
        assertEquals("City Hall ▸ Budget", byPath.getValue("Harbor Dispatch ▸ City Hall ▸ Budget").displayTitle)
        assertEquals(setOf("295"), byPath.getValue("Harbor Dispatch ▸ Competitors").feedIds)
        assertFalse("Muted feed 9 must not be included", byPath.getValue("Harbor Dispatch").feedIds.contains("9"))
    }

    @Test
    fun test_renamed_root_team_folder_preserves_team_name_and_flat_paths() {
        val response = TeamFixture.response(TeamFixture.feedList(rootTitle = "Harbor Dispatch (Team)"))
        val options = TeamWidgetHelper.buildTeamFolderOptions(response.teamState, FeedFolderData(response.folders.toList(), response.feeds.toList()))

        val root = options.first()
        assertEquals("Harbor Dispatch (Team)", root.flatPath)
        assertEquals("Harbor Dispatch (Team)", root.displayTitle)
        assertEquals("Harbor Dispatch", root.teamName)

        val cityHall = options.first { it.displayTitle == "City Hall" }
        assertEquals("Harbor Dispatch (Team) ▸ City Hall", cityHall.flatPath)
        assertEquals("Harbor Dispatch", cityHall.teamName)
    }

    @Test
    fun test_resolve_team_selection_refreshes_metadata_and_falls_back_when_removed_or_team_left() {
        val response = TeamFixture.response()
        val team = requireNotNull(response.teamState)
        val options = TeamWidgetHelper.buildTeamFolderOptions(team, FeedFolderData(response.folders.toList(), response.feeds.toList()))

        val staleMetadata =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ Competitors",
                displayTitle = "Old Title",
                teamName = "Old Team",
                readMode = TeamState.MODE_SHARED,
            )
        val resolvedOption = TeamWidgetHelper.resolveTeamSelection(staleMetadata, options)
        assertNotNull(resolvedOption)
        assertEquals("Competitors", resolvedOption?.displayTitle)
        assertEquals("Harbor Dispatch", resolvedOption?.teamName)
        assertEquals(TeamState.MODE_RECEIPTS, resolvedOption?.readMode)

        val legacySeparatorSelection =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch - City Hall",
                displayTitle = "City Hall",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )
        val resolvedLegacy = TeamWidgetHelper.resolveTeamSelection(legacySeparatorSelection, team)
        assertEquals("Harbor Dispatch ▸ City Hall", resolvedLegacy?.folderPath)

        val removedFolder =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ Deleted Desk",
                displayTitle = "Deleted Desk",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )
        assertNull(TeamWidgetHelper.resolveTeamSelection(removedFolder, options))
        assertNull(TeamWidgetHelper.resolveTeamSelection(removedFolder, team))

        assertNull("Leaving the team must clear the selection", TeamWidgetHelper.resolveTeamSelection(staleMetadata, null as TeamState?))
        assertNull("Empty team folders must clear the selection", TeamWidgetHelper.resolveTeamSelection(staleMetadata, emptyList()))
    }

    @Test
    fun test_prefs_repo_persists_clears_and_removes_widget_team_selection() {
        val prefs = InMemorySharedPreferences()
        val repo = PrefsRepo(prefs, mockk(relaxed = true))

        assertNull(repo.getWidgetTeamSelection())

        val selection =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ City Hall",
                displayTitle = "City Hall",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )
        repo.setWidgetTeamSelection(selection)
        repo.setWidgetFeedIds(setOf("84", "113"))

        assertEquals(selection, repo.getWidgetTeamSelection())
        assertEquals("Harbor Dispatch ▸ City Hall", prefs.getString(PrefConstants.WIDGET_TEAM_FOLDER_PATH, null))
        assertEquals("City Hall", prefs.getString(PrefConstants.WIDGET_TEAM_FOLDER_TITLE, null))
        assertEquals("Harbor Dispatch", prefs.getString(PrefConstants.WIDGET_TEAM_NAME, null))
        assertEquals(TeamState.MODE_SHARED, prefs.getString(PrefConstants.WIDGET_TEAM_READ_MODE, null))

        repo.clearWidgetTeamSelection()
        assertNull(repo.getWidgetTeamSelection())
        assertEquals("Clearing team selection keeps custom feed IDs intact", setOf("84", "113"), repo.getWidgetFeedIds())

        repo.setWidgetTeamSelection(selection)
        repo.removeWidgetData()
        assertNull(repo.getWidgetTeamSelection())
        assertNull(repo.getWidgetFeedIds())

        repo.setWidgetTeamSelection(selection)
        repo.setWidgetTeamSelection(TeamWidgetSelection("", "", "", ""))
        assertNull("Blank folder path clears stored selection", repo.getWidgetTeamSelection())
    }

    @Test
    fun test_build_widget_feed_set_routes_team_folder_and_falls_back_to_all_feeds() {
        val team = TeamFixture.team()
        val selection =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ City Hall",
                displayTitle = "City Hall",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )

        val folderFeedSet = TeamWidgetHelper.buildWidgetFeedSet(selection, setOf("84", "113"))
        assertTrue(folderFeedSet.isFolder)
        assertFalse(folderFeedSet.isAllNormal)
        assertEquals("Harbor Dispatch ▸ City Hall", folderFeedSet.folderName)
        assertEquals(setOf("84", "113"), folderFeedSet.allFeeds)
        assertEquals(
            "FolderPath.parts(fs.folderName) must match TeamState so StoryViewAdapter renders the team banner",
            "City Hall",
            team.folderAtPath(FolderPath.parts(folderFeedSet.folderName))?.title,
        )

        val fallbackNull = TeamWidgetHelper.buildWidgetFeedSet(null, setOf("84", "113"))
        assertFalse(fallbackNull.isFolder)
        assertTrue(fallbackNull.isAllNormal)

        val fallbackEmpty = TeamWidgetHelper.buildWidgetFeedSet(selection, emptySet())
        assertFalse(fallbackEmpty.isFolder)
        assertTrue(fallbackEmpty.isAllNormal)

        val fallbackBlank = TeamWidgetHelper.buildWidgetFeedSet(selection.copy(folderPath = "  "), setOf("84"))
        assertFalse(fallbackBlank.isFolder)
        assertTrue(fallbackBlank.isAllNormal)
    }

    @Test
    fun test_header_subtitle_formats_all_read_modes_and_matches_string_resources() {
        val shared = TeamWidgetSelection("Harbor Dispatch ▸ City Hall", "City Hall", "Harbor Dispatch", TeamState.MODE_SHARED)
        val receipts = TeamWidgetSelection("Harbor Dispatch ▸ Competitors", "Competitors", "Harbor Dispatch", TeamState.MODE_RECEIPTS)
        val personal = TeamWidgetSelection("Harbor Dispatch ▸ Schools", "Schools", "Harbor Dispatch", TeamState.MODE_PERSONAL)
        val noTeamName = TeamWidgetSelection("City Hall", "City Hall", "", TeamState.MODE_SHARED)

        assertEquals("Harbor Dispatch · Shared", TeamWidgetHelper.headerSubtitle(shared))
        assertEquals("Harbor Dispatch · Read receipts", TeamWidgetHelper.headerSubtitle(receipts))
        assertEquals("Harbor Dispatch · Personal", TeamWidgetHelper.headerSubtitle(personal))
        assertEquals("Shared", TeamWidgetHelper.headerSubtitle(noTeamName))

        for (selection in listOf(shared, receipts, personal)) {
            val localizedMode = TeamStringsXml.string(TeamWidgetHelper.readModeLabelRes(selection.readMode))
            val expected = TeamStringsXml.string(R.string.team_widget_header_subtitle, selection.teamName, localizedMode)
            assertEquals(expected, TeamWidgetHelper.headerSubtitle(selection))
        }
    }

    @Test
    fun test_widget_provider_filters_folder_feeds_in_sqlite_without_loading_all_active_feeds() {
        val prefs = InMemorySharedPreferences()
        val repo = PrefsRepo(prefs, mockk(relaxed = true))
        val db = mockk<BlurDatabaseHelper>()
        every { db.getActiveFeedIdsForFolder("Harbor Dispatch ▸ City Hall") } returns setOf("84", "113")

        val provider =
            WidgetProvider().apply {
                prefsRepo = repo
                dbHelper = db
            }
        val selection =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ City Hall",
                displayTitle = "City Hall",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )

        assertEquals(setOf("84", "113"), provider.resolveWidgetFeedIds(selection))
        provider.syncTeamFolderWidgetFeeds(selection)
        assertEquals(setOf("84", "113"), repo.getWidgetFeedIds())

        verify(exactly = 2) { db.getActiveFeedIdsForFolder("Harbor Dispatch ▸ City Hall") }
        verify(exactly = 0) { db.allActiveFeeds }
        verify(exactly = 0) { db.getFolder(any()) }
    }

    @Test
    fun test_widget_folder_route_uses_clear_top_and_single_top_flags() {
        val selection =
            TeamWidgetSelection(
                folderPath = "Harbor Dispatch ▸ City Hall",
                displayTitle = "City Hall",
                teamName = "Harbor Dispatch",
                readMode = TeamState.MODE_SHARED,
            )
        val folderFeedSet = FeedSet.folder(selection.folderPath, setOf("84", "113"))
        val folderStorySpec = WidgetProvider.launchSpec(selection, folderFeedSet, storyHash = "84:abc")
        assertEquals(FolderItemsList::class.java, folderStorySpec.targetActivity)
        assertEquals("Harbor Dispatch ▸ City Hall", folderStorySpec.folderName)
        assertEquals("84:abc", folderStorySpec.storyHash)
        assertEquals(
            Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP,
            folderStorySpec.flags,
        )

        val folderHeaderSpec = WidgetProvider.launchSpec(selection, folderFeedSet, storyHash = null)
        assertEquals(FolderItemsList::class.java, folderHeaderSpec.targetActivity)
        assertNull(folderHeaderSpec.storyHash)
        assertEquals(
            Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP,
            folderHeaderSpec.flags,
        )

        val allStoriesSpec = WidgetProvider.launchSpec(null, FeedSet.allFeeds(), storyHash = "84:abc")
        assertEquals(AllStoriesItemsList::class.java, allStoriesSpec.targetActivity)
        assertNull(allStoriesSpec.folderName)
        assertEquals(Intent.FLAG_ACTIVITY_NEW_TASK, allStoriesSpec.flags)
    }

    private class InMemorySharedPreferences : SharedPreferences {
        private val values = LinkedHashMap<String, Any?>()

        override fun getAll(): MutableMap<String, *> = HashMap(values)

        override fun getString(
            key: String?,
            defValue: String?,
        ): String? = values[key] as? String ?: defValue

        @Suppress("UNCHECKED_CAST")
        override fun getStringSet(
            key: String?,
            defValues: MutableSet<String>?,
        ): MutableSet<String>? = (values[key] as? Set<String>)?.toMutableSet() ?: defValues

        override fun getInt(
            key: String?,
            defValue: Int,
        ): Int = values[key] as? Int ?: defValue

        override fun getLong(
            key: String?,
            defValue: Long,
        ): Long = values[key] as? Long ?: defValue

        override fun getFloat(
            key: String?,
            defValue: Float,
        ): Float = values[key] as? Float ?: defValue

        override fun getBoolean(
            key: String?,
            defValue: Boolean,
        ): Boolean = values[key] as? Boolean ?: defValue

        override fun contains(key: String?): Boolean = values.containsKey(key)

        override fun edit(): SharedPreferences.Editor =
            object : SharedPreferences.Editor {
                private val pending = LinkedHashMap<String, Any?>()
                private val removed = HashSet<String>()
                private var cleared = false

                override fun putString(
                    key: String?,
                    value: String?,
                ): SharedPreferences.Editor = apply {
                    if (key != null) {
                        if (value == null) removed.add(key) else pending[key] = value
                    }
                }

                override fun putStringSet(
                    key: String?,
                    values: MutableSet<String>?,
                ): SharedPreferences.Editor = apply {
                    if (key != null) {
                        if (values == null) removed.add(key) else pending[key] = HashSet(values)
                    }
                }

                override fun putInt(
                    key: String?,
                    value: Int,
                ): SharedPreferences.Editor = apply { if (key != null) pending[key] = value }

                override fun putLong(
                    key: String?,
                    value: Long,
                ): SharedPreferences.Editor = apply { if (key != null) pending[key] = value }

                override fun putFloat(
                    key: String?,
                    value: Float,
                ): SharedPreferences.Editor = apply { if (key != null) pending[key] = value }

                override fun putBoolean(
                    key: String?,
                    value: Boolean,
                ): SharedPreferences.Editor = apply { if (key != null) pending[key] = value }

                override fun remove(key: String?): SharedPreferences.Editor = apply { if (key != null) removed.add(key) }

                override fun clear(): SharedPreferences.Editor = apply { cleared = true }

                override fun commit(): Boolean {
                    apply()
                    return true
                }

                override fun apply() {
                    if (cleared) values.clear()
                    removed.forEach { values.remove(it) }
                    values.putAll(pending)
                }
            }

        override fun registerOnSharedPreferenceChangeListener(listener: SharedPreferences.OnSharedPreferenceChangeListener?) = Unit

        override fun unregisterOnSharedPreferenceChangeListener(listener: SharedPreferences.OnSharedPreferenceChangeListener?) = Unit
    }
}
