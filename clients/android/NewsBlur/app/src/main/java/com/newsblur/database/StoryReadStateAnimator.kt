package com.newsblur.database

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.TimeInterpolator
import android.animation.ValueAnimator
import android.view.animation.DecelerateInterpolator
import kotlin.math.abs

// StoryViewAdapter.kt changes read appearance without rebinding text, images, or row geometry.
internal class StoryReadStateAnimator(
    private val animationsEnabled: () -> Boolean = { ValueAnimator.areAnimatorsEnabled() },
    private val createAnimator: (Float, Float) -> ValueAnimator = { from, to -> ValueAnimator.ofFloat(from, to) },
    private val createInterpolator: () -> TimeInterpolator = { DecelerateInterpolator() },
) {
    private var animator: ValueAnimator? = null
    private var targetValue: Float? = null

    val isRunning: Boolean
        get() = animator != null

    fun isAnimatingTo(target: Float): Boolean =
        animator != null && targetValue?.let { abs(it - target) < EPSILON } == true

    fun remainingDurationMs(): Long {
        val active = animator ?: return DURATION_MS
        val elapsed = active.currentPlayTime.coerceAtLeast(0L)
        val total = active.duration.takeIf { it > 0L } ?: DURATION_MS
        return (total - elapsed).coerceIn(1L, DURATION_MS)
    }

    fun cancel() {
        val active = animator
        animator = null
        targetValue = null
        active?.removeAllUpdateListeners()
        active?.removeAllListeners()
        active?.cancel()
    }

    /** StoryReadStateAnimator.kt smoothly transitions a single whole-story read alpha value on read toggles. */
    fun animateFloat(
        from: Float,
        to: Float,
        animated: Boolean,
        durationMs: Long = DURATION_MS,
        apply: (Float) -> Unit,
    ) {
        cancel()
        if (!animated || !animationsEnabled() || abs(from - to) < EPSILON) {
            apply(to)
            return
        }
        targetValue = to
        val valueAnimator =
            createAnimator(from, to).apply {
                duration = durationMs.coerceAtLeast(1L)
                interpolator = createInterpolator()
                addUpdateListener { apply(it.animatedValue as Float) }
                addListener(
                    object : AnimatorListenerAdapter() {
                        override fun onAnimationEnd(animation: Animator) {
                            if (animator === animation) {
                                animator = null
                                targetValue = null
                            }
                        }

                        override fun onAnimationCancel(animation: Animator) {
                            if (animator === animation) {
                                animator = null
                                targetValue = null
                            }
                        }
                    },
                )
            }
        animator = valueAnimator
        apply(from)
        valueAnimator.start()
    }

    companion object {
        const val DURATION_MS = 280L
        private const val EPSILON = 0.0005f
    }
}

/** Read-alpha transition parameters for a full ViewHolder bind in StoryViewAdapter.kt. */
internal data class ReadTransitionPlan(
    val animated: Boolean,
    val fromAlpha: Float,
    val durationMs: Long = StoryReadStateAnimator.DURATION_MS,
)

/**
 * StoryReadStateAnimator.kt decides whether a full ViewHolder bind should smoothly fade or snap:
 * same story with flipped read state fades over 280ms ease-out; same story mid-fade continues smoothly;
 * first binds, recycled holders, and different stories snap immediately with zero stale flash.
 */
internal fun planFullBindReadTransition(
    previousStoryHash: String?,
    previousReadState: Boolean?,
    incomingStoryHash: String?,
    incomingReadState: Boolean,
    currentAlpha: Float,
    targetAlpha: Float,
    animator: StoryReadStateAnimator,
): ReadTransitionPlan {
    val sameStory =
        previousStoryHash != null &&
            previousReadState != null &&
            previousStoryHash == incomingStoryHash
    if (!sameStory) {
        return ReadTransitionPlan(animated = false, fromAlpha = targetAlpha)
    }
    if (previousReadState != incomingReadState) {
        return ReadTransitionPlan(
            animated = true,
            fromAlpha = currentAlpha,
            durationMs = StoryReadStateAnimator.DURATION_MS,
        )
    }
    if (animator.isAnimatingTo(targetAlpha)) {
        return ReadTransitionPlan(
            animated = true,
            fromAlpha = currentAlpha,
            durationMs = animator.remainingDurationMs(),
        )
    }
    return ReadTransitionPlan(animated = false, fromAlpha = targetAlpha)
}
