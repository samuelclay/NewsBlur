package com.newsblur.util

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class Test_StoryButtonLayout {
    private fun rows(
        vararg buttons: Int,
        behavior: MarkStoryReadBehavior = MarkStoryReadBehavior.IMMEDIATELY,
        feedSet: FeedSet = FeedSet.allFeeds(),
    ) = StoryButtonLayout.rows(buttons.toList(), 0, behavior, feedSet)

    @Test
    fun test_five_buttons_split_three_over_two() {
        assertEquals(
            listOf(listOf(1, 2, 3), listOf(4, 5)),
            rows(1, 2, 3, 4, 5),
        )
    }

    @Test
    fun test_four_or_fewer_share_one_row() {
        assertEquals(listOf(listOf(1, 2, 3, 4)), rows(1, 2, 3, 4))
        assertEquals(listOf(listOf(1)), rows(1))
        assertEquals(emptyList<List<Int>>(), rows())
    }

    @Test
    fun test_manual_read_action_stays_first_even_when_other_actions_are_hidden() {
        val manual = MarkStoryReadBehavior.MANUALLY
        assertEquals(listOf(listOf(0, 1, 2), listOf(3, 4, 5)), rows(1, 2, 3, 4, 5, behavior = manual))
        assertEquals(listOf(listOf(0, 2, 4)), rows(2, 4, behavior = manual))
        assertEquals(listOf(listOf(0)), rows(behavior = manual))
        assertEquals(listOf(listOf(2, 4)), rows(2, 4, behavior = MarkStoryReadBehavior.SECONDS_3))
        assertEquals(listOf(listOf(2, 4)), rows(2, 4, behavior = manual, feedSet = FeedSet.allSaved()))
    }

    @Test
    fun test_story_buttons_use_server_pref_names() {
        assertEquals(
            listOf(
                "show_sideoption_train",
                "show_sideoption_save",
                "show_sideoption_share",
                "show_sideoption_ask_ai",
                "show_sideoption_listen",
            ),
            StoryButton.entries.map { it.prefKey },
        )
        assertEquals(StoryButton.LISTEN, StoryButton.forPrefKey("show_sideoption_listen"))
        assertNull(StoryButton.forPrefKey("show_sideoption_email"))
    }
}
