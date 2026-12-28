package com.newsblur.view

import android.content.Context
import androidx.recyclerview.widget.GridLayoutManager
import androidx.recyclerview.widget.RecyclerView
import java.util.function.IntSupplier

/**
 * StoryGridLayoutManager.kt lays out the story list (ItemSetFragment.java). While NewStoriesEntrance.kt pushes
 * the list down to make room for new stories, the rows that were on screen sit below the screen's bottom edge in
 * the final layout, so it asks for that much extra layout space to keep them drawn.
 */
class StoryGridLayoutManager(
    context: Context,
    spanCount: Int,
    private val firstMarkablePosition: IntSupplier,
) : GridLayoutManager(context, spanCount) {
    var extraEndSpacePx: Int = 0

    var firstMarkableBeforeScroll: Int = RecyclerView.NO_POSITION
        private set

    override fun scrollVerticallyBy(
        dy: Int,
        recycler: RecyclerView.Recycler,
        state: RecyclerView.State,
    ): Int {
        // RecyclerView has applied pending adapter updates before this scroll step. A restore or
        // insertion above the viewport therefore cannot count as distance the reader scrolled.
        firstMarkableBeforeScroll =
            if (dy > 0 && !state.isPreLayout) firstMarkablePosition.asInt else RecyclerView.NO_POSITION
        return super.scrollVerticallyBy(dy, recycler, state)
    }

    override fun calculateExtraLayoutSpace(
        state: RecyclerView.State,
        extraLayoutSpace: IntArray,
    ) {
        super.calculateExtraLayoutSpace(state, extraLayoutSpace)
        if (extraEndSpacePx > 0) extraLayoutSpace[1] = maxOf(extraLayoutSpace[1], extraEndSpacePx)
    }
}
