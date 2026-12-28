package com.newsblur.view

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.drawable.Drawable
import android.view.View
import android.view.ViewTreeObserver
import android.view.animation.LinearInterpolator
import androidx.recyclerview.widget.RecyclerView
import com.newsblur.database.StoryViewAdapter

/**
 * NewStoriesEntrance.kt's timing and push model, kept apart from views so the cascade can be checked on the JVM.
 * The web (common/motion.js arrive) and iOS (NewStoriesPill.swift) pills use the same numbers.
 */
internal object NewStoriesTimeline {
    const val DURATION_MS = 320f
    const val STAGGER_MS = 70f
    const val MAX_CASCADE_MS = 400f
    const val COLLAPSE_FADE_RATIO = 0.75f

    // NewStoriesTimeline caps the whole cascade, so a dozen new stories don't take seconds to arrive.
    fun stagger(rows: Int): Float = if (rows > 1) minOf(STAGGER_MS, MAX_CASCADE_MS / (rows - 1)) else 0f

    fun totalMs(rows: Int): Float = DURATION_MS + stagger(rows) * maxOf(rows - 1, 0)

    fun progress(
        elapsedMs: Float,
        delayMs: Float,
    ): Float = ease(((elapsedMs - delayMs) / DURATION_MS).coerceIn(0f, 1f))

    /**
     * How far along each new row is at [elapsedMs], rows listed top to bottom. The bottom-most row drops in first
     * and each row above it follows one stagger later.
     */
    fun rowProgress(
        rows: Int,
        elapsedMs: Float,
    ): FloatArray {
        val step = stagger(rows)
        return FloatArray(rows) { row -> progress(elapsedMs, (rows - 1 - row) * step) }
    }

    /**
     * How far each row is drawn above its final place: the part of every new row at or above it that has yet to
     * drop in. Rows that were already listed pass a progress of 1.
     */
    fun pushOffsets(
        heights: FloatArray,
        progress: FloatArray,
    ): FloatArray {
        var hidden = 0f
        return FloatArray(heights.size) { row ->
            hidden += heights[row] * (1f - progress[row])
            hidden
        }
    }

    /**
     * Remaining visual height of a tapped top inline "N new stories" row as it collapses from [collapsingHeight]
     * to 0 over [DURATION_MS] on the same ease curve as the arriving stories.
     */
    fun remainingCollapsingHeight(
        collapsingHeight: Float,
        elapsedMs: Float,
    ): Float = collapsingHeight * (1f - ease((elapsedMs / DURATION_MS).coerceIn(0f, 1f)))

    /**
     * Upward push offset for each row while a tapped inline row of [collapsingHeight] collapses at the top edge:
     * `pushOffsets[row] - remainingCollapsingHeight`. Negating this for translationY (`remaining - pushOffsets[row]`)
     * keeps existing rows anchored at the inline row's bottom (`H_row`) at t = 0 and glides them smoothly to `H_new`.
     */
    fun pushOffsetsWithCollapsingRow(
        heights: FloatArray,
        progress: FloatArray,
        collapsingHeight: Float,
        elapsedMs: Float,
    ): FloatArray {
        val raw = pushOffsets(heights, progress)
        if (collapsingHeight <= 0f) return raw
        val remaining = remainingCollapsingHeight(collapsingHeight, elapsedMs)
        return FloatArray(raw.size) { row -> raw[row] - remaining }
    }

    /** cubic-bezier(0.22, 1, 0.36, 1): the curve the web and iOS pills slide with. */
    fun ease(x: Float): Float {
        if (x <= 0f) return 0f
        if (x >= 1f) return 1f
        var low = 0f
        var high = 1f
        var t = x
        repeat(24) {
            val current = bezier(t, 0.22f, 0.36f)
            if (kotlin.math.abs(current - x) < 1e-5f) return bezier(t, 1f, 1f)
            if (current < x) low = t else high = t
            t = (low + high) / 2f
        }
        return bezier(t, 1f, 1f)
    }

    private fun bezier(
        t: Float,
        first: Float,
        second: Float,
    ): Float {
        val inverse = 1f - t
        return 3f * inverse * inverse * t * first + 3f * inverse * t * t * second + t * t * t
    }
}

/**
 * NewStoriesEntrance.kt brings the stories NewStoriesPill.kt added into the story list (ItemSetFragment.java).
 * A newest-first list gains them in date order, mostly at its top: each new row drops in from under the row above
 * it (or the list's top edge) and pushes every row below it down with it, the bottom-most new row first, so the
 * rows that were on screen glide down from where they were. An oldest-first list gains them at its end, where each new row rises from its own height below its
 * place while the list scrolls to it, the topmost first.
 */
class NewStoriesEntrance private constructor(
    private val list: RecyclerView,
    private val layoutManager: StoryGridLayoutManager,
    private val adapter: StoryViewAdapter,
    private val newStoryHashes: Set<String>,
    private val atTop: Boolean,
    private val includeInlineRow: Boolean = false,
    private val collapsingRow: CollapsingInlineRow? = null,
) {
    /**
     * Captured snapshot and geometry of a tapped top inline "N new stories" row so NewStoriesEntrance.kt can
     * collapse it smoothly into the top edge in the exact same motion pass that expands the arriving stories.
     */
    data class CollapsingInlineRow(
        val bitmap: Bitmap,
        val left: Int,
        val top: Int,
        val width: Int,
        val height: Int,
        val decoratedHeight: Int,
        val backgroundColor: Int,
    )

    private class CollapsingOverlayDrawable(
        private val row: CollapsingInlineRow,
    ) : Drawable() {
        private val bitmapPaint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
        private val backgroundPaint =
            if (row.backgroundColor != Color.TRANSPARENT) {
                Paint().apply { color = row.backgroundColor }
            } else {
                null
            }
        private var remainingHeight = row.decoratedHeight.toFloat()
        private var currentAlpha = 255

        fun update(
            remaining: Float,
            alphaFraction: Float,
        ) {
            remainingHeight = remaining.coerceIn(0f, row.decoratedHeight.toFloat())
            currentAlpha = (alphaFraction.coerceIn(0f, 1f) * 255f).toInt()
            bitmapPaint.alpha = currentAlpha
        }

        override fun draw(canvas: Canvas) {
            if (remainingHeight <= 0.5f || row.bitmap.isRecycled) return
            val saveCount = canvas.save()
            val right = (row.left + row.width).toFloat()
            val clipBottom = row.top + remainingHeight
            canvas.clipRect(row.left.toFloat(), row.top.toFloat(), right, clipBottom)
            backgroundPaint?.let { paint ->
                canvas.drawRect(row.left.toFloat(), row.top.toFloat(), right, clipBottom, paint)
            }
            if (currentAlpha > 0) {
                // Slide the snapshot upward behind its top edge as its visible height collapses to 0.
                val translateY = -(row.decoratedHeight - remainingHeight)
                canvas.drawBitmap(row.bitmap, row.left.toFloat(), row.top + translateY, bitmapPaint)
            }
            canvas.restoreToCount(saveCount)
        }

        override fun setAlpha(alpha: Int) {
            currentAlpha = alpha.coerceIn(0, 255)
            bitmapPaint.alpha = currentAlpha
        }

        override fun setColorFilter(colorFilter: ColorFilter?) {
            bitmapPaint.colorFilter = colorFilter
        }

        @Deprecated("Deprecated in Java")
        override fun getOpacity(): Int = PixelFormat.TRANSLUCENT
    }

    private class Moving(
        val view: View,
        val position: Int,
        val row: Int,
        val isNew: Boolean,
        val topInset: Int,
        val correctionX: Float,
        val correctionY: Float,
        val originalClip: Rect?,
    )

    private val animator = ValueAnimator()
    private val observer: ViewTreeObserver = list.viewTreeObserver
    private var finished = false
    private var waitingSince = 0L
    private var relayouts = 0
    private var prepared = false
    private var elapsedMs = 0f

    // A newest-first list's rows (grid rows, in a grid) top to bottom, and which of them hold new stories.
    private val moving = mutableListOf<Moving>()
    private var rowHeights = FloatArray(0)
    private var newRows = IntArray(0)
    private var collapsingOverlay: CollapsingOverlayDrawable? = null

    // An oldest-first list's new rows (or a newest-first list's inline row): their display positions, and when each
    // started rising once it was laid out.
    private val newPositions =
        if (includeInlineRow) {
            listOfNotNull(adapter.newStoriesRowPosition.takeIf { it >= 0 })
        } else {
            adapter.displayPositionsOfStories(newStoryHashes)
        }
    private val risingStarts = HashMap<Int, Float>()
    private val risingViews = HashMap<View, Rect?>()

    private val preDrawListener =
        ViewTreeObserver.OnPreDrawListener {
            if (finished) return@OnPreDrawListener true
            if (atTop) {
                if (prepared) true else prepareTop()
            } else {
                applyRising(elapsedMs)
                true
            }
        }

    private val scrollListener =
        object : RecyclerView.OnScrollListener() {
            override fun onScrollStateChanged(
                recyclerView: RecyclerView,
                newState: Int,
            ) {
                // NewStoriesEntrance.kt hands the list back the moment the reader starts dragging it.
                if (newState == RecyclerView.SCROLL_STATE_DRAGGING) finish()
            }
        }

    private val detachListener =
        object : View.OnAttachStateChangeListener {
            override fun onViewAttachedToWindow(view: View) = Unit

            override fun onViewDetachedFromWindow(view: View) = finish()
        }

    private fun begin() {
        if (atTop) {
            // NewStoriesEntrance.kt lays out a screen below the end up front; prepareTop asks for more when the new
            // stories are taller than that.
            layoutManager.extraEndSpacePx = list.height
        }
        observer.addOnPreDrawListener(preDrawListener)
        list.addOnScrollListener(scrollListener)
        list.addOnAttachStateChangeListener(detachListener)
        if (!atTop) {
            val total = SCROLL_WINDOW_MS + NewStoriesTimeline.totalMs(newPositions.size)
            startAnimator(total) { applyRising(it) }
        }
        list.postInvalidateOnAnimation()
    }

    /** Runs before the first frame that shows the new stories; returns whether that frame may draw. */
    private fun prepareTop(): Boolean {
        val now = android.os.SystemClock.uptimeMillis()
        if (waitingSince == 0L) waitingSince = now
        // ItemSetFragment.java scrolled in the same frame as the commit; wait for the layout that places the rows.
        if (list.isLayoutRequested || list.hasPendingAdapterUpdates()) return waitForLayout(now)
        val children =
            (0 until list.childCount)
                .map { list.getChildAt(it) }
                .mapNotNull { view ->
                    val position = list.getChildAdapterPosition(view)
                    if (position == RecyclerView.NO_POSITION) null else view to position
                }.sortedBy { it.second }
        val inlineRowPosition = if (includeInlineRow) adapter.newStoriesRowPosition else -1
        if (includeInlineRow && inlineRowPosition < 0) {
            finish()
            return true
        }
        val isNew =
            children.map { (_, position) ->
                if (includeInlineRow) {
                    position == inlineRowPosition
                } else {
                    adapter.storyHashAtDisplayPosition(position) in newStoryHashes
                }
            }
        if (isNew.none { it }) return waitForLayout(now)
        // NewStoriesEntrance.kt replaces the item animator's moves for this update; otherwise the old rows slide
        // down first and the new ones appear in the gap.
        list.itemAnimator?.endAnimations()

        // A grid row holds several tiles; a list row holds one story or cluster row.
        val rowTops = mutableListOf<Int>()
        val rowBottoms = mutableListOf<Int>()
        val rowHasNew = mutableListOf<Boolean>()
        val rowOf = IntArray(children.size)
        children.forEachIndexed { index, (view, _) ->
            val top = layoutManager.getDecoratedTop(view)
            if (rowTops.isEmpty() || top != rowTops.last()) {
                rowTops.add(top)
                rowBottoms.add(layoutManager.getDecoratedBottom(view))
                rowHasNew.add(false)
            } else {
                rowBottoms[rowBottoms.size - 1] = maxOf(rowBottoms.last(), layoutManager.getDecoratedBottom(view))
            }
            if (isNew[index]) rowHasNew[rowHasNew.size - 1] = true
            rowOf[index] = rowTops.size - 1
        }
        val heights = FloatArray(rowTops.size) { row -> ((rowTops.getOrNull(row + 1) ?: rowBottoms[row]) - rowTops[row]).toFloat() }

        // The rows that were on screen start higher by every new row above them (minus any collapsing inline row),
        // so the layout must reach that far below the screen to keep drawing them.
        val collapsingHeight = collapsingRow?.decoratedHeight?.toFloat() ?: 0f
        var hiddenAbove = 0f
        var neededBottom = -1f
        for (row in rowTops.indices) {
            val shiftUp = (hiddenAbove - collapsingHeight).coerceAtLeast(0f)
            if (rowTops[row] - shiftUp >= list.height) {
                neededBottom = list.height + shiftUp
                break
            }
            if (rowHasNew[row]) hiddenAbove += heights[row]
        }
        val itemCount = list.adapter?.itemCount ?: 0
        val reachesEnd = children.last().second >= itemCount - 1
        if (neededBottom < 0 && !reachesEnd) {
            val shiftUp = (hiddenAbove - collapsingHeight).coerceAtLeast(0f)
            neededBottom = list.height + shiftUp + heights.last()
        }
        if (neededBottom > rowBottoms.last() && !reachesEnd && relayouts < MAX_RELAYOUTS) {
            relayouts += 1
            layoutManager.extraEndSpacePx = maxOf(layoutManager.extraEndSpacePx, neededBottom.toInt() + list.height / 4)
            list.requestLayout()
            // NewStoriesEntrance.kt skips this frame rather than show the old rows with nothing below them.
            return false
        }

        newRows = rowHasNew.indices.filter { rowHasNew[it] }.toIntArray()
        rowHeights = heights
        val startOffsets = NewStoriesTimeline.pushOffsets(heights, FloatArray(heights.size) { if (rowHasNew[it]) 0f else 1f })

        // A grid that gains a number of stories that isn't a whole number of rows moves its old tiles across too:
        // each starts at the cell it held before, approximated by the cell now holding the story that many places
        // earlier.
        val columns = layoutManager.spanCount
        val decoratedLeft = HashMap<Int, Int>()
        val decoratedTop = HashMap<Int, Int>()
        children.forEach { (view, position) ->
            decoratedLeft[position] = layoutManager.getDecoratedLeft(view)
            decoratedTop[position] = layoutManager.getDecoratedTop(view)
        }
        val newPositionsSorted = newPositions.sorted()
        children.forEachIndexed { index, (view, position) ->
            var correctionX = 0f
            var correctionY = 0f
            val shift = newPositionsSorted.count { it < position }
            val earlier = position - shift
            // NewStoriesEntrance.kt: full-width inline rows push every grid row straight down without column shifts.
            if (!includeInlineRow && !isNew[index] && columns > 1 && shift % columns != 0 && decoratedLeft.containsKey(earlier)) {
                correctionX = (decoratedLeft.getValue(earlier) - decoratedLeft.getValue(position)).toFloat()
                correctionY = decoratedTop.getValue(earlier) - decoratedTop.getValue(position) + startOffsets[rowOf[index]]
            }
            moving.add(
                Moving(
                    view = view,
                    position = position,
                    row = rowOf[index],
                    isNew = isNew[index],
                    topInset = view.top - layoutManager.getDecoratedTop(view),
                    correctionX = correctionX,
                    correctionY = correctionY,
                    originalClip = view.clipBounds,
                ),
            )
        }
        prepared = true
        collapsingRow?.let { row ->
            val overlay = CollapsingOverlayDrawable(row)
            collapsingOverlay = overlay
            list.overlay.add(overlay)
        }
        applyPush(0f)
        startAnimator(NewStoriesTimeline.totalMs(newRows.size)) { applyPush(it) }
        return true
    }

    private fun waitForLayout(now: Long): Boolean {
        if (now - waitingSince > MAX_LAYOUT_WAIT_MS) finish() else list.postInvalidateOnAnimation()
        return true
    }

    private fun applyPush(elapsedMs: Float) {
        if (includeInlineRow && adapter.newStoriesRowPosition < 0) {
            finish()
            return
        }
        val newRowProgress = NewStoriesTimeline.rowProgress(newRows.size, elapsedMs)
        val progress = FloatArray(rowHeights.size) { 1f }
        newRows.forEachIndexed { rank, row -> progress[row] = newRowProgress[rank] }
        val collapsingHeight = collapsingRow?.decoratedHeight?.toFloat() ?: 0f
        val offsets = NewStoriesTimeline.pushOffsetsWithCollapsingRow(rowHeights, progress, collapsingHeight, elapsedMs)
        collapsingOverlay?.let { overlay ->
            val remaining = NewStoriesTimeline.remainingCollapsingHeight(collapsingHeight, elapsedMs)
            val fadeDuration = NewStoriesTimeline.DURATION_MS * NewStoriesTimeline.COLLAPSE_FADE_RATIO
            val alphaFraction = 1f - (elapsedMs / fadeDuration).coerceIn(0f, 1f)
            overlay.update(remaining, alphaFraction)
            list.invalidate()
        }
        val total = NewStoriesTimeline.totalMs(newRows.size)
        val settling = 1f - NewStoriesTimeline.ease((elapsedMs / total).coerceIn(0f, 1f))
        for (row in moving) {
            val view = row.view
            if (!view.isAttachedToWindow || list.getChildAdapterPosition(view) != row.position) {
                reset(view, row.originalClip)
                continue
            }
            view.translationX = row.correctionX * settling
            view.translationY = -offsets[row.row] + row.correctionY * settling
            if (!row.isNew) continue
            // The part of a new row still hidden is clipped away, so it emerges from under the row above it (or
            // the list's top edge) instead of drawing over it.
            val hidden = rowHeights[row.row] * (1f - progress[row.row])
            val clipTop = (hidden - row.topInset).toInt().coerceIn(0, view.height)
            view.clipBounds =
                if (clipTop > 0) {
                    Rect().apply {
                        left = 0
                        top = clipTop
                        right = view.width
                        bottom = view.height
                    }
                } else {
                    row.originalClip
                }
            view.alpha = progress[row.row]
        }
    }

    private fun applyRising(elapsedMs: Float) {
        val step = NewStoriesTimeline.stagger(newPositions.size)
        var allDone = risingStarts.size == newPositions.size
        val seen = HashSet<View>()
        for (index in 0 until list.childCount) {
            val view = list.getChildAt(index)
            val rank = newPositions.indexOf(list.getChildAdapterPosition(view))
            if (rank < 0) continue
            seen.add(view)
            if (!risingViews.containsKey(view)) risingViews[view] = view.clipBounds
            // A row first laid out after its turn (the list was still scrolling to it) rises from that moment.
            val start = risingStarts.getOrPut(rank) { maxOf(elapsedMs, rank * step) }
            val progress = NewStoriesTimeline.progress(elapsedMs, start)
            view.translationY = view.height * (1f - progress)
            view.alpha = progress
            if (progress < 1f) allDone = false
        }
        // A rising row the list recycled for another story goes back to normal.
        risingViews.keys.filter { it !in seen }.forEach { view -> reset(view, risingViews.remove(view)) }
        if (allDone && risingStarts.isNotEmpty()) list.post { finish() }
    }

    private fun startAnimator(
        totalMs: Float,
        apply: (Float) -> Unit,
    ) {
        animator.setFloatValues(0f, totalMs)
        animator.duration = totalMs.toLong()
        animator.interpolator = LinearInterpolator()
        animator.addUpdateListener {
            if (finished) return@addUpdateListener
            elapsedMs = it.animatedValue as Float
            apply(elapsedMs)
        }
        animator.addListener(
            object : AnimatorListenerAdapter() {
                override fun onAnimationEnd(animation: Animator) = finish()
            },
        )
        animator.start()
    }

    /** Puts every row at its final place at once. */
    fun finish() {
        if (finished) return
        finished = true
        animator.removeAllUpdateListeners()
        animator.removeAllListeners()
        animator.cancel()
        if (observer.isAlive) observer.removeOnPreDrawListener(preDrawListener)
        list.viewTreeObserver.removeOnPreDrawListener(preDrawListener)
        list.removeOnScrollListener(scrollListener)
        list.removeOnAttachStateChangeListener(detachListener)
        moving.forEach { reset(it.view, it.originalClip) }
        moving.clear()
        risingViews.forEach { (view, clip) -> reset(view, clip) }
        risingViews.clear()
        collapsingOverlay?.let { overlay ->
            list.overlay.remove(overlay)
            collapsingOverlay = null
            list.invalidate()
        }
        layoutManager.extraEndSpacePx = 0
    }

    private fun reset(
        view: View,
        clip: Rect?,
    ) {
        view.translationX = 0f
        view.translationY = 0f
        view.alpha = 1f
        view.clipBounds = clip
    }

    companion object {
        // An oldest-first list scrolls to its new stories while they rise; rows that scroll in late still rise.
        private const val SCROLL_WINDOW_MS = 1500f
        private const val MAX_LAYOUT_WAIT_MS = 500L
        private const val MAX_RELAYOUTS = 2

        /** The rows just appear when the system or NewsBlur's own setting turns motion off. */
        @JvmStatic
        fun isEnabled(context: Context): Boolean = ReaderMotion.canSlide(context)

        /**
         * Whether ItemSetFragment.java should scroll to position 0 and grow the inline "N new stories" row down
         * from the top edge: only on its initial appearance at the top while the reader is already at the top.
         */
        @JvmStatic
        fun shouldGrowInlineRowAtTop(
            wasAbsent: Boolean,
            count: Int,
            atTop: Boolean,
            canScrollUp: Boolean,
            firstVisiblePosition: Int,
        ): Boolean = wasAbsent && count > 0 && atTop && !canScrollUp && firstVisiblePosition <= 0

        /**
         * Starts the top-clipped push-down entrance for the inline "N new stories" row that ItemSetFragment.java
         * just inserted at the top of the list.
         */
        @JvmStatic
        fun startForInlineRow(
            list: RecyclerView,
            adapter: StoryViewAdapter,
        ): NewStoriesEntrance? {
            val layoutManager = list.layoutManager as? StoryGridLayoutManager ?: return null
            if (!isEnabled(list.context) || !list.isAttachedToWindow) return null
            val entrance =
                NewStoriesEntrance(
                    list = list,
                    layoutManager = layoutManager,
                    adapter = adapter,
                    newStoryHashes = emptySet(),
                    atTop = true,
                    includeInlineRow = true,
                )
            if (entrance.newPositions.isEmpty()) return null
            entrance.begin()
            return entrance
        }

        /**
         * Starts the entrance for stories the adapter has just committed. ItemSetFragment.java calls this from the
         * commit, before the frame that first lays them out.
         */
        @JvmStatic
        fun start(
            list: RecyclerView,
            adapter: StoryViewAdapter,
            newStoryHashes: Set<String>,
            atTop: Boolean,
        ): NewStoriesEntrance? = start(list, adapter, newStoryHashes, atTop, collapsingRow = null)

        @JvmStatic
        fun start(
            list: RecyclerView,
            adapter: StoryViewAdapter,
            newStoryHashes: Set<String>,
            atTop: Boolean,
            collapsingRow: CollapsingInlineRow?,
        ): NewStoriesEntrance? {
            val layoutManager = list.layoutManager as? StoryGridLayoutManager ?: return null
            if (!isEnabled(list.context) || !list.isAttachedToWindow || newStoryHashes.isEmpty()) return null
            val activeCollapsingRow = collapsingRow?.takeIf { atTop && it.decoratedHeight > 0 }
            val entrance =
                NewStoriesEntrance(
                    list = list,
                    layoutManager = layoutManager,
                    adapter = adapter,
                    newStoryHashes = newStoryHashes,
                    atTop = atTop,
                    collapsingRow = activeCollapsingRow,
                )
            if (entrance.newPositions.isEmpty()) return null
            entrance.begin()
            return entrance
        }
    }
}
