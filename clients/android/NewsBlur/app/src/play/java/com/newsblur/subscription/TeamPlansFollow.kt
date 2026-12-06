package com.newsblur.subscription

import android.view.KeyEvent
import android.view.MotionEvent
import kotlin.math.abs

/**
 * TeamPlansFollow.kt: whether the premium screen (SubscriptionActivity.kt) keeps its "For teams" row at the top, as it
 * does when a callout opened it (TeamCallouts.kt), while the cards above change height as Google Play answers. It holds
 * no view: the screen tells it what happens and asks it where to scroll.
 *
 * Only the reader stops it, by what they do: a drag that scrolls the screen, a mouse wheel, or a key that scrolls. A
 * change of the scroll position alone never stops it, since the scroll view moves itself too: it clamps its position
 * when a layout shortens what is above the row, a fling runs on after the finger lifts, and the screen's own
 * corrections and the Pro card line's scroll move it. A press is no drag, so pressing the line under the Pro card leaves
 * it following: that line asks for the very row the screen keeps in view.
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

    /** A key, as KeyEvent.getAction and getKeyCode give it: the keys the scroll view scrolls by are the reader's. */
    fun key(
        action: Int,
        keyCode: Int,
    ) {
        if (action == KeyEvent.ACTION_DOWN && keyCode in SCROLLING_KEYS) following = false
    }

    /** After a layout moved the row, where the screen scrolls: to the row's top while following, nowhere after. */
    fun correction(rowTop: Int): Int? = rowTop.takeIf { following }

    private companion object {
        // TeamPlansFollow.kt: the keys NestedScrollView scrolls by (its executeKeyEvent).
        val SCROLLING_KEYS =
            setOf(
                KeyEvent.KEYCODE_DPAD_UP,
                KeyEvent.KEYCODE_DPAD_DOWN,
                KeyEvent.KEYCODE_PAGE_UP,
                KeyEvent.KEYCODE_PAGE_DOWN,
                KeyEvent.KEYCODE_MOVE_HOME,
                KeyEvent.KEYCODE_MOVE_END,
                KeyEvent.KEYCODE_SPACE,
            )
    }
}
