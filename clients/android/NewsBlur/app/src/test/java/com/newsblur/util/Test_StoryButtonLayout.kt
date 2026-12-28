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
                "show_sideoption_email",
                "show_sideoption_train",
                "show_sideoption_save",
                "show_sideoption_share",
                "show_sideoption_ask_ai",
                "show_sideoption_listen",
            ),
            StoryButton.entries.map { it.prefKey },
        )
        assertEquals(StoryButton.LISTEN, StoryButton.forPrefKey("show_sideoption_listen"))
        assertNull(StoryButton.forPrefKey("show_sideoption_related"))
    }

    @Test
    fun test_buttons_without_names_fill_each_row_and_keep_the_read_action_first() {
        assertEquals(listOf(listOf(1, 2, 3, 4, 5, 6), listOf(7)), StoryButtonLayout.rows(listOf(1, 2, 3, 4, 5, 6, 7), 0, MarkStoryReadBehavior.IMMEDIATELY, FeedSet.allFeeds(), perRow = 6))
        assertEquals(listOf(listOf(0, 1), listOf(2)), StoryButtonLayout.rows(listOf(1, 2), 0, MarkStoryReadBehavior.MANUALLY, FeedSet.allFeeds(), perRow = 2))
    }

    @Test
    fun test_share_links_escape_the_story_the_way_the_web_does() {
        val title = "Tea & toast: 50% off"
        val link = "https://example.com/a b?x=1&y=2"
        assertEquals(
            "https://bsky.app/intent/compose?text=Tea%20%26%20toast%3A%2050%25%20off%20https%3A%2F%2Fexample.com%2Fa%20b%3Fx%3D1%26y%3D2",
            StorySharingService.BLUESKY.shareUrl(title, link, emptyList()),
        )
        assertEquals(
            "https://pinboard.in/add?url=https%3A%2F%2Fexample.com%2Fa%20b%3Fx%3D1%26y%3D2&title=Tea%20%26%20toast%3A%2050%25%20off&tags=tea%2C%20bread",
            StorySharingService.PINBOARD.shareUrl(title, link, listOf("tea", "bread")),
        )
        assertNull(StorySharingService.COPY_URL.shareUrl(title, link, emptyList()))
    }
}
