package com.newsblur.util

import org.junit.Assert.assertEquals
import org.junit.Test

/**
 * Test_FeedListLayoutStyle.kt protects the Large feed list caption rules in FeedListLayoutStyle.kt so
 * saved-filter and fetch-pending rows never display bogus "0 unread" or "All read" lines.
 */
class Test_FeedListLayoutStyle {
    @Test
    fun test_large_layout_hides_caption_for_saved_and_pending_rows() {
        // Saved filter: active feed with saved stories sets hasUnread=true, isCounted=false, unreadCount=0.
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.HIDDEN,
            FeedListLayoutStyle.unreadCaption(
                isLarge = true,
                isActive = true,
                isCounted = false,
                hasUnread = true,
                unreadCount = 0,
            ),
        )
        // Pending fetch: active feed with isCounted=false and no unread count yet.
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.HIDDEN,
            FeedListLayoutStyle.unreadCaption(
                isLarge = true,
                isActive = true,
                isCounted = false,
                hasUnread = false,
                unreadCount = 0,
            ),
        )
    }

    @Test
    fun test_large_layout_shows_muted_unread_and_all_read_only_when_applicable() {
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.MUTED,
            FeedListLayoutStyle.unreadCaption(isLarge = true, isActive = false, isCounted = false, hasUnread = false, unreadCount = 5),
        )
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.UNREAD,
            FeedListLayoutStyle.unreadCaption(isLarge = true, isActive = true, isCounted = true, hasUnread = true, unreadCount = 3),
        )
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.ALL_READ,
            FeedListLayoutStyle.unreadCaption(isLarge = true, isActive = true, isCounted = true, hasUnread = false, unreadCount = 0),
        )
        assertEquals(
            FeedListLayoutStyle.UnreadCaption.HIDDEN,
            FeedListLayoutStyle.unreadCaption(isLarge = false, isActive = true, isCounted = true, hasUnread = true, unreadCount = 3),
        )
    }
}
