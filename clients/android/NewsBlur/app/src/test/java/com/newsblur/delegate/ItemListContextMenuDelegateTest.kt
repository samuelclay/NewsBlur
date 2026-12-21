package com.newsblur.delegate

import android.view.Menu
import android.view.MenuItem
import com.newsblur.R
import com.newsblur.util.FeedSet
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ItemListContextMenuDelegateTest {
    @Test
    fun infrequentStoriesAllowFilteringByReadStatusButSavedStoriesDoNot() {
        val delegate = ItemListContextMenuDelegateImpl(mockk(relaxed = true), mockk(), mockk(), mockk())

        fun menuItemAvailable(
            feeds: FeedSet,
            itemId: Int,
        ): Boolean {
            val menu = mockk<Menu>(relaxed = true)
            val item = mockk<MenuItem>()
            var visible = true
            every { menu.findItem(itemId) } returns item
            every { item.setVisible(any()) } answers {
                visible = firstArg()
                item
            }
            delegate.onCreateMenuOptions(menu, mockk(relaxed = true), feeds)
            return visible
        }

        assertTrue(menuItemAvailable(FeedSet.infrequentFeeds(), R.id.menu_read_filter))
        assertFalse(menuItemAvailable(FeedSet.allSaved(), R.id.menu_read_filter))
        assertFalse(menuItemAvailable(FeedSet.allHighlights(), R.id.menu_read_filter))
        assertFalse(menuItemAvailable(FeedSet.allHighlights(), R.id.menu_mark_all_as_read))
    }
}
