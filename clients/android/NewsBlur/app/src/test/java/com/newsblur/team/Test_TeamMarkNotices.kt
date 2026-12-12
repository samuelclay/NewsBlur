package com.newsblur.team

import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadingAction
import io.mockk.every
import io.mockk.mockk
import io.mockk.verify
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread

// Test_TeamMarkNotices.kt: the notice with Undo after a mark that reached teammates (TeamMarkNotices.kt) keeps to the
// team and the account that marked and survives a restart before the queued mark reaches the server; and signing out
// while a sync saves the team never stalls (TeamStateStore.kt).
class Test_TeamMarkNotices {
    @Before
    fun setUp() {
        TeamStateStore.clear()
        TeamMarkNotices.clear()
    }

    @After
    fun tearDown() {
        TeamStateStore.clear()
        TeamMarkNotices.clear()
    }

    // Test_TeamMarkNotices.kt: maya (23) marked City Hall read for the team, as FeedUtils.kt askTeamFirst queues it.
    private fun cityHallMark() =
        ReadingAction.MarkFeedRead(
            FeedSet.folder("City Hall", setOf("84", "113")),
            teamTitle = "City Hall",
            teamScope = TeamReadStatus.Scope.ALL.name,
            teamId = 1L,
            teamUserId = TeamFixture.MAYA.toString(),
        )

    private fun reachedFourTeammates() =
        NewsBlurResponse().apply {
            code = 1
            teamUndoId = 34L
            teammates = 4
        }

    @Test
    fun test_a_mark_that_reaches_the_server_in_a_new_run_before_any_screen_loads_the_team_still_gets_its_notice() {
        // Test_TeamMarkNotices.kt: TeamStateStore.kt is empty, as in a new run whose background sync replays the mark.
        TeamMarkNotices.offer(ReadingAction.fromJson(ReadingAction.toJson(cityHallMark())), reachedFourTeammates())

        val pending = requireNotNull(TeamMarkNotices.notices.value)
        assertEquals(1L, pending.teamId)
        assertEquals(TeamReadStatus.Notice(34L, 4, TeamReadStatus.Scope.ALL, "City Hall"), pending.notice)
    }

    @Test
    fun test_a_mark_that_records_no_account_shows_no_notice() {
        // Test_TeamMarkNotices.kt: a mark queued by an older build of the app carries neither its team nor its account,
        // and one queued while the account's user id wasn't known yet (PrefsRepo.kt getUserId) carries no account.
        for (unowned in listOf(cityHallMark().copy(teamId = null, teamUserId = null), cityHallMark().copy(teamUserId = null))) {
            TeamMarkNotices.offer(ReadingAction.fromJson(ReadingAction.toJson(unowned)), reachedFourTeammates())
            assertNull(TeamMarkNotices.notices.value)
        }
    }

    @Test
    fun test_another_account_neither_sees_nor_undoes_a_notice() {
        TeamMarkNotices.offer(cityHallMark(), reachedFourTeammates())
        val pending = requireNotNull(TeamMarkNotices.notices.value)
        assertTrue(TeamMarkNotices.isFor(pending, TeamFixture.MAYA.toString()))
        assertFalse(TeamMarkNotices.isFor(pending, TeamFixture.DEVON.toString()))

        // Test_TeamMarkNotices.kt: the sign-out itself (BlurDatabaseHelper.java dropAndRecreateTables) is
        // Test_TeamAccountReset.kt's.
    }

    @Test
    fun test_signing_out_while_a_sync_saves_the_team_never_stalls_and_the_sync_keeps_no_team() {
        val saving = CountDownLatch(1)
        val db = mockk<BlurDatabaseHelper>(relaxed = true)
        // Test_TeamMarkNotices.kt: the real save takes the database lock (BlurDatabaseHelper.java setTeamStateJson).
        every { db.setTeamStateJson(any()) } answers {
            saving.countDown()
            synchronized(BlurDatabaseHelper.RW_MUTEX) {}
        }
        val team = TeamFixture.team()
        // Test_TeamMarkNotices.kt: SyncService.kt reads the generation before it asks for the feed list.
        val askedAt = TeamStateStore.generation()
        val cleared = CountDownLatch(1)
        lateinit var sync: Thread
        // Test_TeamMarkNotices.kt: the sign-out's database reset holds the lock while it clears the store
        // (BlurDatabaseHelper.java dropAndRecreateTables); the sync saves the team meanwhile.
        synchronized(BlurDatabaseHelper.RW_MUTEX) {
            sync = thread { TeamStateStore.replace(team, askedAt, db, mockk<PrefsRepo>(relaxed = true)) }
            val deadline = System.currentTimeMillis() + 5_000
            while (saving.count > 0 && sync.state != Thread.State.BLOCKED && System.currentTimeMillis() < deadline) Thread.sleep(5)
            thread {
                TeamStateStore.clear()
                cleared.countDown()
            }
            assertTrue("the reset's clear must not wait on the sync", cleared.await(2, TimeUnit.SECONDS))
        }
        sync.join(5_000)
        assertFalse(sync.isAlive)
        // Test_TeamMarkNotices.kt: the team the sync read belongs to the account that signed out.
        assertNull(TeamStateStore.peek())
        verify(exactly = 0) { db.setTeamStateJson(any()) }
    }
}
