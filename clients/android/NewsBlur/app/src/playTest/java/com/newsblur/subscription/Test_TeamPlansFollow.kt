package com.newsblur.subscription

import android.view.KeyEvent
import android.view.MotionEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamPlansFollow.kt: whether the premium screen keeps its "For teams" row at the top after a callout opened it
// (TeamPlansFollow.kt, which SubscriptionActivity.kt asks), while Google Play's answers change the cards above.
//
// The ways it can fail, listed before its code: a change of the scroll position that no drag made (the scroll view
// clamping itself in a layout that shortened the cards, a fling running on, the screen's own correction, the Pro card
// line's scroll) stops the following, so the correction for that same layout is dropped and the screen is left off the
// row with nobody having touched it; a reader's drag that scrolls the screen leaves it following, so the next layout
// pulls them back to the row; a finger resting on the screen while a layout moves the row counts as a drag; a correction
// still goes after the reader took over; a recreated screen follows again and throws away the reader's own position, or
// a screen opened without a callout follows; and a mouse wheel or a scrolling key leaves it following, while a mouse
// moving over the screen or a key that scrolls nothing stops it. Then, for a screen reader: a scroll by an accessibility
// action (TalkBack's scroll forward or backward), which comes with no touch, wheel or key, leaves it following, so the
// next layout pulls the reader back to the row; a scroll action the view refused, at the end of the screen, stops it;
// an accessibility action that is no scroll (a click, accessibility focus) stops it; and accessibility focus moved to
// something outside the row leaves it following, so a correction takes the focused view out of sight, or focus inside
// the row stops it.
class Test_TeamPlansFollow {
    private val slop = 24f
    private val rowTop = 1840

    private fun opened() = TeamPlansFollow(askedForRow = true, recreated = false, touchSlop = slop)

    @Test fun test_a_position_change_no_drag_made_leaves_the_screen_following_and_its_correction_goes() {
        val follow = opened()
        // Test_TeamPlansFollow.kt: Google Play's answer shortened the cards, and the scroll view clamped itself.
        follow.scrolled()
        assertEquals(rowTop, follow.correction(rowTop))
        // Test_TeamPlansFollow.kt: a press on the line under the Pro card, and the smooth scroll it starts.
        follow.touch(MotionEvent.ACTION_DOWN, 600f)
        follow.touch(MotionEvent.ACTION_UP, 600f)
        follow.scrolled()
        assertTrue(follow.following)
        assertEquals(rowTop, follow.correction(rowTop))
    }

    @Test fun test_a_readers_drag_that_scrolls_the_screen_stops_the_following_at_once() {
        val follow = opened()
        follow.touch(MotionEvent.ACTION_DOWN, 900f)
        follow.touch(MotionEvent.ACTION_MOVE, 850f)
        follow.scrolled()
        assertFalse(follow.following)
    }

    @Test fun test_a_finger_resting_on_the_screen_while_a_layout_moves_the_row_is_no_drag() {
        val follow = opened()
        follow.touch(MotionEvent.ACTION_DOWN, 900f)
        follow.touch(MotionEvent.ACTION_MOVE, 905f)
        follow.scrolled()
        assertTrue(follow.following)
        assertEquals(rowTop, follow.correction(rowTop))
    }

    @Test fun test_no_correction_goes_after_the_reader_took_over() {
        val follow = opened()
        follow.touch(MotionEvent.ACTION_DOWN, 900f)
        follow.touch(MotionEvent.ACTION_MOVE, 700f)
        follow.scrolled()
        follow.touch(MotionEvent.ACTION_UP, 700f)
        // Test_TeamPlansFollow.kt: the fling runs on, then Google Play answers and the row moves.
        follow.scrolled()
        assertNull(follow.correction(rowTop))
    }

    @Test fun test_a_recreated_screen_keeps_the_readers_position_and_only_a_callout_follows() {
        assertTrue(opened().following)
        val recreated = TeamPlansFollow(askedForRow = true, recreated = true, touchSlop = slop)
        assertFalse(recreated.following)
        assertNull(recreated.correction(rowTop))
        assertFalse(TeamPlansFollow(askedForRow = false, recreated = false, touchSlop = slop).following)
    }

    @Test fun test_a_mouse_wheel_or_a_scrolling_key_stops_it_and_nothing_else_from_a_mouse_or_keyboard_does() {
        val follow = opened()
        follow.genericMotion(MotionEvent.ACTION_HOVER_MOVE)
        follow.key(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_VOLUME_UP)
        follow.key(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_PAGE_DOWN)
        assertTrue(follow.following)
        follow.key(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_PAGE_DOWN)
        assertFalse(follow.following)

        val wheeled = opened()
        wheeled.genericMotion(MotionEvent.ACTION_SCROLL)
        assertFalse(wheeled.following)
    }

    @Test fun test_an_accessibility_scroll_the_view_took_stops_the_following_so_no_correction_goes() {
        val follow = opened()
        // Test_TeamPlansFollow.kt: TalkBack's scroll forward, which the scroll view took, and its smooth scroll.
        follow.accessibilityAction(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD, accepted = true)
        follow.scrolled()
        // Test_TeamPlansFollow.kt: then Google Play answers and the row moves.
        assertNull(follow.correction(rowTop))

        val up = opened()
        up.accessibilityAction(android.R.id.accessibilityActionScrollUp, accepted = true)
        assertFalse(up.following)
    }

    @Test fun test_an_accessibility_scroll_the_view_refused_leaves_the_screen_following() {
        val follow = opened()
        // Test_TeamPlansFollow.kt: scroll backward at the top of the screen, which moved nothing.
        follow.accessibilityAction(AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD, accepted = false)
        assertTrue(follow.following)
        assertEquals(rowTop, follow.correction(rowTop))
    }

    @Test fun test_an_accessibility_action_that_is_no_scroll_leaves_the_screen_following() {
        val follow = opened()
        follow.accessibilityAction(AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS, accepted = true)
        follow.accessibilityAction(AccessibilityNodeInfo.ACTION_CLICK, accepted = true)
        assertTrue(follow.following)
        assertEquals(rowTop, follow.correction(rowTop))
    }

    @Test fun test_accessibility_focus_outside_the_row_stops_the_following_and_inside_it_does_not() {
        val follow = opened()
        // Test_TeamPlansFollow.kt: TalkBack reads on through the row's cards, which the screen keeps in sight.
        follow.accessibilityFocused(inRow = true)
        assertTrue(follow.following)
        // Test_TeamPlansFollow.kt: then back up to the Premium Pro card, which the scroll view brings into sight.
        follow.accessibilityFocused(inRow = false)
        assertNull(follow.correction(rowTop))
    }
}
