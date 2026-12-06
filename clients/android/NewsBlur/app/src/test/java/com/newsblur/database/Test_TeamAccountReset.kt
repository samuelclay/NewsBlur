package com.newsblur.database

import android.content.ContentValues
import android.database.sqlite.SQLiteDatabase
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.team.TeamMarkNotices
import com.newsblur.team.TeamReadStatus
import com.newsblur.team.TeamStateStore
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadingAction
import io.mockk.Runs
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import org.junit.After
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

// Test_TeamAccountReset.kt: signing out (BlurDatabaseHelper.java dropAndRecreateTables) leaves nothing of the previous
// account's team behind, so the next account never sees its mark notice (TeamMarkNotices.kt).
class Test_TeamAccountReset {
    @After
    fun tearDown() {
        TeamStateStore.clear()
        TeamMarkNotices.clear()
    }

    @Test
    fun test_signing_out_drops_a_waiting_mark_notice() {
        val mark =
            ReadingAction.MarkFeedRead(
                FeedSet.folder("City Hall", setOf("84", "113")),
                teamTitle = "City Hall",
                teamScope = TeamReadStatus.Scope.ALL.name,
                teamId = 1L,
                teamUserId = "23",
            )
        TeamMarkNotices.offer(
            mark,
            NewsBlurResponse().apply {
                code = 1
                teamUndoId = 34L
                teammates = 4
            },
        )
        assertNotNull(TeamMarkNotices.notices.value)

        withResettableDatabase { helper -> helper.dropAndRecreateTables() }

        assertNull(TeamMarkNotices.notices.value)
    }

    // Test_TeamAccountReset.kt: a real BlurDatabaseHelper.java over a stand-in SQLite, so the reset runs as the app runs it.
    private fun withResettableDatabase(block: (BlurDatabaseHelper) -> Unit) {
        val sqlite = mockk<SQLiteDatabase>(relaxed = true)
        mockkConstructor(BlurDatabase::class, ContentValues::class)
        mockkStatic(android.util.Log::class, CustomIconRenderer::class)
        try {
            every { anyConstructed<BlurDatabase>().ro } returns sqlite
            every { anyConstructed<BlurDatabase>().rw } returns sqlite
            every { anyConstructed<BlurDatabase>().dropAndRecreateTables() } just Runs
            every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } just Runs
            every { android.util.Log.i(any(), any()) } returns 0
            every { CustomIconRenderer.clearCache() } just Runs
            block(BlurDatabaseHelper(mockk(relaxed = true)))
        } finally {
            unmockkConstructor(BlurDatabase::class, ContentValues::class)
            unmockkStatic(android.util.Log::class, CustomIconRenderer::class)
        }
    }
}
