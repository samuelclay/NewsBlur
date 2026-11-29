package com.newsblur.fragment

import android.view.MenuItem
import com.newsblur.R
import com.newsblur.activity.Reading
import com.newsblur.domain.Story
import com.newsblur.util.FeedUtils
import io.mockk.every
import io.mockk.mockk
import io.mockk.spyk
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class Test_ReaderStoryMenu {
    @Test
    fun test_menu_applies_the_action_shown_even_if_the_read_timer_fires_before_the_tap() {
        val article = Story().apply { storyHash = "1:article" }
        val reading = mockk<Reading>(relaxed = true)
        val feeds = mockk<FeedUtils>()
        val fragment = spyk(ReadingItemFragment()).apply {
            story = article
            feedUtils = feeds
        }
        every { fragment.activity } returns reading
        every { fragment.requireContext() } returns reading
        every { reading.markStoryAsRead(any()) } answers { firstArg<Story>().read = true }
        every { feeds.markStoryUnread(any(), any()) } answers { firstArg<Story>().read = false }

        val markRead = mockk<MenuItem> { every { itemId } returns R.id.menu_mark_story_as_read }
        val markUnread = mockk<MenuItem> { every { itemId } returns R.id.menu_reading_markunread }
        // Reading.kt's dwell timer fires after the menu opens but before the user taps Mark as read.
        article.read = true
        assertTrue(fragment.onMenuItemClick(markRead))
        assertTrue(article.read)

        assertTrue(fragment.onMenuItemClick(markUnread))
        assertFalse(article.read)
        assertTrue(fragment.onMenuItemClick(markRead))
        assertTrue(article.read)
    }
}
