package com.newsblur.delegate

import android.content.Context
import android.view.ViewGroup
import android.widget.TextView
import androidx.appcompat.widget.PopupMenu
import androidx.core.view.children
import androidx.test.core.app.ActivityScenario
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.newsblur.R
import com.newsblur.activity.ReaderPositionTestActivity
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.DefaultSyncServiceState
import com.newsblur.util.FeedSet
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class Test_ReaderStoryMenuRows {
    @Test
    fun test_article_menu_offers_the_opposite_read_action_only_where_it_applies() {
        ActivityScenario.launch(ReaderPositionTestActivity::class.java).use { scenario ->
            scenario.onActivity { activity ->
                val anchor = activity.window.decorView
                val prefs = PrefsRepo(activity.getSharedPreferences("reader-menu-test", Context.MODE_PRIVATE), DefaultSyncServiceState())
                val markRead = activity.getString(R.string.menu_mark_story_as_read)
                val markUnread = activity.getString(R.string.menu_mark_unread)
                var selectedAction: Int? = null
                val controller = object : ReadingStoryMenuPopup.Controller {
                    override fun buildMenuModel() = PopupMenu(activity, anchor).apply { inflate(R.menu.story_context) }.menu

                    override fun onMenuItemSelected(itemId: Int): Boolean {
                        selectedAction = itemId
                        return true
                    }
                }
                val menu = ReadingStoryMenuPopup(activity, prefs, controller)

                fun checkMenu(feedSet: FeedSet, isRead: Boolean, expectedLabel: String? = null, expectedId: Int? = null) {
                    val popup = menu.show(anchor, feedSet, isRead)
                    try {
                        val rows = popup.contentView.findViewById<ViewGroup>(R.id.container_actions).children
                            .mapNotNull { row -> row.findViewById<TextView>(R.id.text_menu_title)?.let { it.text.toString() to row } }
                            .filter { (label, _) -> label == markRead || label == markUnread }
                            .toList()
                        assertEquals("$feedSet, read=$isRead", listOfNotNull(expectedLabel), rows.map { it.first })
                        if (expectedId != null) {
                            selectedAction = null
                            rows.single().second.performClick()
                            assertEquals(expectedId, selectedAction)
                        }
                    } finally {
                        popup.dismiss()
                    }
                }

                checkMenu(FeedSet.allFeeds(), false, markRead, R.id.menu_mark_story_as_read)
                checkMenu(FeedSet.allFeeds(), true, markUnread, R.id.menu_reading_markunread)
                val savedFilter = FeedSet.singleFeed("1").apply { isFilterSaved = true }
                for (restricted in listOf(savedFilter, FeedSet.allSaved(), FeedSet.singleSavedTag("recipes"), FeedSet.globalShared())) {
                    checkMenu(restricted, false)
                    checkMenu(restricted, true)
                }
            }
        }
    }
}
