package com.newsblur.util

import com.newsblur.activity.NbActivity
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.network.FolderApi
import com.newsblur.network.StoryApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import io.mockk.every
import io.mockk.mockk
import io.mockk.spyk
import io.mockk.verify
import org.junit.Test

// Test_TeamMarkInSearch.kt: a mark as read made inside a search covers the whole site or folder (FeedUtils.kt markRead),
// so when it reaches teammates it asks the team's question first, as every other mark does.
class Test_TeamMarkInSearch {
    private val dbHelper = mockk<BlurDatabaseHelper>(relaxed = true)
    private val prefsRepo = mockk<PrefsRepo>(relaxed = true)

    private val feedUtils =
        spyk(
            FeedUtils(
                dbHelper = dbHelper,
                folderApi = mockk<FolderApi>(relaxed = true),
                prefsRepo = prefsRepo,
                syncServiceState = mockk<SyncServiceState>(relaxed = true),
                tryFeedStore = mockk<TryFeedStore>(relaxed = true),
                storyApi = mockk<StoryApi>(relaxed = true),
            ),
        )

    @Test
    fun test_a_mark_inside_a_search_of_a_team_folder_asks_the_team_first() {
        val activity = mockk<NbActivity>(relaxed = true)
        val cityHall = FeedSet.folder("Harbor Dispatch - City Hall", setOf("84", "113")).apply { setSearchQuery("zoning") }
        every { dbHelper.allActiveFeeds } returns setOf("84", "113")
        // Test_TeamMarkInSearch.kt: the team's question goes up (TeamMarkReadDialogFragment.kt), so nothing else does.
        every { feedUtils.askTeamFirst(any(), any(), any(), any(), any()) } returns true

        feedUtils.markRead(activity, cityHall, null, null, 0, null)

        verify { feedUtils.askTeamFirst(activity, any(), cityHall, false, null) }
    }
}
