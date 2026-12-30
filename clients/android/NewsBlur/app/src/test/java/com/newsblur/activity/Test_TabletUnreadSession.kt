package com.newsblur.activity

import android.content.Intent
import android.text.TextUtils
import android.util.Log
import android.widget.EditText
import android.widget.TextView
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.databinding.ActivityItemslistBinding
import com.newsblur.fragment.ItemSetFragment
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.DefaultSyncServiceState
import com.newsblur.util.FeedSet
import com.newsblur.util.FeedUtils
import com.newsblur.util.LastStoryList
import com.newsblur.util.NBScope
import com.newsblur.util.ReadFilter
import com.newsblur.util.StateFilter
import com.newsblur.util.StoryOrder
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkObject
import io.mockk.mockkStatic
import io.mockk.unmockkObject
import io.mockk.unmockkStatic
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.job
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import org.junit.Assert.assertEquals
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class Test_TabletUnreadSession {
    @Test
    fun test_picking_all_site_stories_again_drops_stories_read_in_the_previous_session() {
        val all = FeedSet.allFeeds()
        val prefs = mockk<PrefsRepo>()
        every { prefs.getStateFilter() } returns StateFilter.SOME
        every { prefs.getReadFilter(all) } returns ReadFilter.UNREAD
        every { prefs.getStoryOrder(all) } returns StoryOrder.NEWEST
        val db = mockk<BlurDatabaseHelper>(relaxed = true)
        var current: FeedSet? = FeedSet.singleFeed("1")
        every { db.sessionFeedSet } answers { current }
        every { db.sessionFeedSet = any() } answers { current = firstArg() }
        every { db.sessionFeedSet = null } answers { current = null }
        // BlurDatabaseHelper.java retains session members when a story is read, until a new list opens.
        val rows = mutableSetOf("1:previous")
        val unread = mutableSetOf("1:first", "2:second")
        every { db.clearStorySession() } answers { rows.clear() }
        every { db.prepareReadingSession(all, StateFilter.SOME, ReadFilter.UNREAD) } answers {
            rows.addAll(unread)
            Unit
        }
        val state = DefaultSyncServiceState()
        val titles = mockk<ItemsList>(relaxed = true)
        titles.fs = current
        titles.feedUtils = FeedUtils(db, mockk(), prefs, state, mockk(), mockk())
        titles.viewModel = mockk(relaxed = true)
        titles.binding = mockk(relaxed = true)
        ActivityItemslistBinding::class.java.getField("itemlistFeedLoginNotice").apply {
            isAccessible = true
            set(titles.binding, mockk<TextView>(relaxed = true))
        }
        ActivityItemslistBinding::class.java.getField("itemlistSearchQuery").apply {
            isAccessible = true
            set(titles.binding, mockk<EditText>(relaxed = true))
        }
        val fragment = object : ItemSetFragment() {
            override fun resetEmptyState() = Unit
            override fun updateListStyle() = Unit
            override fun scrollToTop() = Unit
            override fun hasUpdated() = Unit
        }
        ItemsList::class.java.getDeclaredField("itemSetFragment").apply {
            isAccessible = true
            set(titles, fragment)
        }
        every { titles.switchStoryList(any()) } answers { callOriginal() }
        every { titles["loadAfterFeedListSlide"](any<Runnable>()) } answers { firstArg<Runnable>().run() }
        val pick = mockk<Intent>()
        every { pick.getSerializableExtra(ItemsList.EXTRA_FEED_SET) } returns FeedSet.allFeeds()
        every { pick.getSerializableExtra(FeedItemsList.EXTRA_FEED) } returns null
        every { pick.getStringExtra(any()) } returns null
        mockkStatic(LastStoryList::class, TextUtils::class, Log::class)
        mockkObject(StoryListKind.Companion)
        Dispatchers.setMain(Dispatchers.Unconfined)
        try {
            every { TextUtils.isEmpty(any()) } returns true
            every { TextUtils.isEmpty(null) } returns true
            every { Log.d(any(), any()) } returns 0
            every { LastStoryList.remember(any(), any(), any(), null) } returns Unit
            every { StoryListKind.fromIntent(any(), any()) } returns mockk<StoryListKind.Titled>(relaxed = true)
            fun openAllStories() {
                titles.switchStoryList(pick)
                runBlocking { NBScope.coroutineContext.job.children.forEach { it.join() } }
            }
            openAllStories()
            assertEquals(setOf("1:first", "2:second"), rows)
            unread.remove("1:first")
            openAllStories()
            assertEquals(setOf("2:second"), rows)
        } finally {
            Dispatchers.resetMain()
            unmockkObject(StoryListKind.Companion)
            unmockkStatic(LastStoryList::class, TextUtils::class, Log::class)
        }
    }
}
