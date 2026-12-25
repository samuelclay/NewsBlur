package com.newsblur.view

import android.content.Context
import android.os.Bundle
import android.util.AttributeSet
import androidx.core.widget.NestedScrollView

/**
 * AccessibilityActionScrollView.kt: a NestedScrollView that says which accessibility actions it was asked for, such as
 * TalkBack's scroll forward, and whether it took them, for a screen that has to tell the reader's scrolls from its own
 * (SubscriptionActivity.kt, TeamPlansFollow.kt). Everything else stays NestedScrollView's own: its accessibility
 * delegate still takes every action and describes the view and its actions, and the action, its arguments and the
 * answer pass through unchanged. The constructors are NestedScrollView's, its default style included.
 */
class AccessibilityActionScrollView : NestedScrollView {
    constructor(context: Context) : super(context)
    constructor(context: Context, attrs: AttributeSet?) : super(context, attrs)
    constructor(context: Context, attrs: AttributeSet?, defStyleAttr: Int) : super(context, attrs, defStyleAttr)

    /** Told each accessibility action performed on this view, and whether the view took it. */
    var onAccessibilityAction: ((action: Int, accepted: Boolean) -> Unit)? = null

    override fun performAccessibilityAction(
        action: Int,
        arguments: Bundle?,
    ): Boolean {
        val accepted = super.performAccessibilityAction(action, arguments)
        onAccessibilityAction?.invoke(action, accepted)
        return accepted
    }
}
