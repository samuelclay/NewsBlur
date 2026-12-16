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

        fun readFilterAvailable(feeds: FeedSet): Boolean {
            val menu = mockk<Menu>(relaxed = true)
            val filter = mockk<MenuItem>()
            var visible = true
            every { menu.findItem(R.id.menu_read_filter) } returns filter
            every { filter.setVisible(any()) } answers {
                visible = firstArg()
                filter
            }
            delegate.onCreateMenuOptions(menu, mockk(relaxed = true), feeds)
            return visible
        }

        assertTrue(readFilterAvailable(FeedSet.infrequentFeeds()))
        assertFalse(readFilterAvailable(FeedSet.allSaved()))
    }
}
