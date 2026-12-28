package com.newsblur.view

import androidx.recyclerview.widget.DefaultItemAnimator
import androidx.recyclerview.widget.RecyclerView

/**
 * StoryEntranceItemAnimator.kt leaves first-visible entrances to ReaderMotion and in-place read
 * transitions to StoryReadStateAnimator while retaining list rearrangements.
 */
class StoryEntranceItemAnimator : DefaultItemAnimator() {
    init {
        // StoryEntranceItemAnimator.kt reuses updated ViewHolders in place so non-payload rebinds
        // never crossfade two overlapping holders or interrupt StoryReadStateAnimator fades.
        supportsChangeAnimations = false
    }

    override fun animateAdd(holder: RecyclerView.ViewHolder): Boolean {
        // StoryEntranceItemAnimator.kt must not hide titles while DefaultItemAnimator waits for the loading footer to move.
        endAnimation(holder)
        holder.itemView.alpha = 1f
        dispatchAddFinished(holder)
        return false
    }
}
