package com.newsblur.subscription

import android.view.KeyEvent
import android.view.MotionEvent
import android.view.accessibility.AccessibilityNodeInfo
import kotlin.math.abs

/**
 * TeamPlansFollow.kt: whether the premium screen (SubscriptionActivity.kt) keeps its "For teams" row at the top, as it
 * does when a callout opened it (TeamCallouts.kt), while the cards above change height as Google Play answers. It holds
 * no view: the screen tells it what happens and asks it where to scroll.
 *
 * Only the reader stops it, by what they do: a drag that scrolls the screen, a mouse wheel, a key that scrolls or moves
 * focus, an accessibility scroll the scroll view took (TalkBack's scroll forward or backward), or accessibility focus
 * moved to something outside the row. A change of the scroll position alone never stops it, since the scroll view
 * moves itself too: it clamps its position when a layout shortens what is above the row, a fling runs on after the
 * finger lifts, and the screen's own corrections and the Pro card line's scroll move it. A press is no drag, so
 * pressing the line under the Pro card leaves it following: that line asks for the very row the screen keeps in view.
 *
 * Focus is not a scroll by hand, but the scroll view brings the focused view into sight, and a correction after that
 * would take it away again from someone reading by it. So accessibility focus moved outside the row stops the
 * following, while focus inside the row, which the screen keeps in sight anyway, leaves it; and Tab, which moves
 * keyboard focus, stops it like the keys that scroll.
 *
 * askedForRow: the screen was opened at the row. recreated: the screen is being made again (a rotation, or coming back
 * after Android let it go), where the scroll view puts back the reader's own position and nothing follows.
 * touchSlop: how far a finger moves before it is a drag (ViewConfiguration.getScaledTouchSlop).
 */
class TeamPlansFollow(
    askedForRow: Boolean,
    recreated: Boolean,
    private val touchSlop: Float,
) {
    var following: Boolean = askedForRow && !recreated
        private set

    // TeamPlansFollow.kt: where the finger came down, while it is down, and whether it has moved far enough to drag.
    private var downY: Float? = null
    private var dragging = false

    /** A touch on the screen, as MotionEvent.getActionMasked and getRawY give it. */
    fun touch(
        action: Int,
        y: Float,
    ) {
        when (action) {
            MotionEvent.ACTION_DOWN -> {
                downY = y
                dragging = false
            }
            MotionEvent.ACTION_MOVE -> {
                val start = downY ?: return
                if (abs(y - start) > touchSlop) dragging = true
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                downY = null
                dragging = false
            }
        }
    }

    /** The scroll position changed, whoever moved it. It stops the following only when the reader's drag moved it. */
    fun scrolled() {
        if (dragging) following = false
    }

    /** A mouse or trackpad event, as MotionEvent.getActionMasked gives it: a wheel's scroll is the reader's. */
    fun genericMotion(action: Int) {
        if (action == MotionEvent.ACTION_SCROLL) following = false
    }

    /**
     * A key, as KeyEvent.getAction and getKeyCode give it: the keys the scroll view scrolls by, and Tab, which moves
     * keyboard focus and the scroll view with it, are the reader's.
     */
    fun key(
        action: Int,
        keyCode: Int,
    ) {
        if (action == KeyEvent.ACTION_DOWN && keyCode in READER_KEYS) following = false
    }

    /**
     * An accessibility action performed on the scroll view (AccessibilityActionScrollView.kt), and whether it took it.
     * A scroll it took is the reader's; one it refused, at either end of the screen, moved nothing, and an action that
     * is no scroll (a click, accessibility focus on the scroll view itself) is no scroll either.
     */
    fun accessibilityAction(
        action: Int,
        accepted: Boolean,
    ) {
        if (accepted && action in ACCESSIBILITY_SCROLLS) following = false
    }

    /** Accessibility focus moved to a view on the screen: inRow, a view in the "For teams" row. */
    fun accessibilityFocused(inRow: Boolean) {
        if (!inRow) following = false
    }

    /** After a layout moved the row, where the screen scrolls: to the row's top while following, nowhere after. */
    fun correction(rowTop: Int): Int? = rowTop.takeIf { following }

    private companion object {
        // TeamPlansFollow.kt: the keys NestedScrollView scrolls by (its executeKeyEvent), and Tab.
        val READER_KEYS =
            setOf(
                KeyEvent.KEYCODE_DPAD_UP,
                KeyEvent.KEYCODE_DPAD_DOWN,
                KeyEvent.KEYCODE_PAGE_UP,
                KeyEvent.KEYCODE_PAGE_DOWN,
                KeyEvent.KEYCODE_MOVE_HOME,
                KeyEvent.KEYCODE_MOVE_END,
                KeyEvent.KEYCODE_SPACE,
                KeyEvent.KEYCODE_TAB,
            )

        // TeamPlansFollow.kt: the accessibility actions NestedScrollView scrolls by (its AccessibilityDelegate's
        // performAccessibilityAction in androidx.core 1.17.0): forward and down, backward and up.
        val ACCESSIBILITY_SCROLLS =
            setOf(
                AccessibilityNodeInfo.ACTION_SCROLL_FORWARD,
                AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD,
                android.R.id.accessibilityActionScrollDown,
                android.R.id.accessibilityActionScrollUp,
            )
    }
}
