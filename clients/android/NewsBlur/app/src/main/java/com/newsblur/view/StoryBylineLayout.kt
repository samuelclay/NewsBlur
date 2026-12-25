package com.newsblur.view

import android.content.Context
import android.graphics.Canvas
import android.graphics.Paint
import android.util.AttributeSet
import android.view.View
import android.view.ViewGroup
import kotlin.math.max

/**
 * StoryBylineLayout.kt lays out a story's byline (fragment_readingitem.xml): the site, the date, the author and
 * the reading time, in whatever order ReadingStoryStyle.kt puts them. They sit on one line with a dot between
 * them and wrap onto further lines when the header is too narrow, so nothing is cut off on a phone. A header
 * layout can also stack them one to a line ([isStacked]), set them against the end edge ([isEndAligned]), break
 * the line after one of them ([breakAfter]), keep one beside the next ([attached]) or stand one of them, the
 * site's icon, beside all the lines ([leading]). It mirrors itself in right-to-left languages.
 */
class StoryBylineLayout
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : ViewGroup(context, attrs) {
        /** Room between two pieces on a line. A [separator] is drawn [separatorInset] into it. */
        var gap: Int = 0

        /** Room between two lines. */
        var lineGap: Int = 0

        /** The dot drawn between two pieces on a line, or null for none. */
        var separator: String? = null
        var separatorInset: Int = 0
        val separatorPaint = Paint(Paint.ANTI_ALIAS_FLAG)

        var isStacked: Boolean = false
        var isEndAligned: Boolean = false
        var isCentered: Boolean = false
        var breakAfter: View? = null

        /** A piece that is never parted from the one after it, with [attachedGap] and no dot between them: an icon and its name. */
        var attached: View? = null
        var attachedGap: Int = 0

        /** A piece that stands at the start, beside every line of the others, with [leadingGap] after it. */
        var leading: View? = null
        var leadingGap: Int = 0

        /** The Band date in ReadingStoryHeader.kt aligns to the end only when it shares a line with the site. */
        var trailing: View? = null

        private class Placed(
            val view: View,
            val x: Int,
            val line: Int,
        )

        private val placed = mutableListOf<Placed>()
        private val lineTops = mutableListOf<Int>()
        private val lineHeights = mutableListOf<Int>()
        private val lineWidths = mutableListOf<Int>()
        private val separators = mutableListOf<Pair<Int, Int>>()
        private var linesLeft = 0

        init {
            setWillNotDraw(false)
        }

        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            val widthMode = MeasureSpec.getMode(widthMeasureSpec)
            val limit =
                if (widthMode == MeasureSpec.UNSPECIFIED) Int.MAX_VALUE else MeasureSpec.getSize(widthMeasureSpec) - paddingLeft - paddingRight
            placed.clear()
            lineTops.clear()
            lineHeights.clear()
            lineWidths.clear()
            separators.clear()

            var leadingWidth = 0
            var leadingHeight = 0
            leading?.takeIf { it.visibility != GONE && it.parent === this }?.let { view ->
                measureChild(view, widthMeasureSpec, heightMeasureSpec)
                leadingWidth = view.measuredWidth + leadingGap
                leadingHeight = view.measuredHeight
            }
            linesLeft = leadingWidth
            val lineLimit = if (limit == Int.MAX_VALUE) limit else max(0, limit - leadingWidth)
            val childWidthSpec =
                if (limit == Int.MAX_VALUE) MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED) else MeasureSpec.makeMeasureSpec(lineLimit, MeasureSpec.AT_MOST)
            val childHeightSpec = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED)

            var x = 0
            var line = 0
            var lineHeight = 0
            var previous: View? = null
            for (index in 0 until childCount) {
                val child = getChildAt(index)
                if (child.visibility == GONE || child === leading) continue
                // A piece with a size of its own, such as the site's icon, keeps it.
                val params = child.layoutParams
                child.measure(getChildMeasureSpec(childWidthSpec, 0, params.width), getChildMeasureSpec(childHeightSpec, 0, params.height))
                val startsLine = previous == null
                val joins = !startsLine && previous === attached
                val breaks = !startsLine && !joins && (isStacked || previous === breakAfter || x + gap + child.measuredWidth > lineLimit)
                if (joins) {
                    x += attachedGap
                } else if (breaks) {
                    lineWidths.add(x)
                    lineHeights.add(lineHeight)
                    line++
                    x = 0
                    lineHeight = 0
                } else if (!startsLine) {
                    if (separator != null) separators.add(x to line)
                    x += gap
                }
                placed.add(Placed(child, x, line))
                x += child.measuredWidth
                lineHeight = max(lineHeight, child.measuredHeight)
                previous = child
            }
            if (previous != null) {
                lineWidths.add(x)
                lineHeights.add(lineHeight)
            }
            // In fragment_readingitem.xml the site opens the trainer. Expand its tap area only after
            // the date has either claimed its space at the end or moved to its own line.
            if (trailing != null && widthMode == MeasureSpec.EXACTLY && placed.isNotEmpty()) {
                val site = placed.first().view
                val spare = lineLimit - lineWidths.first()
                if (site.layoutParams.width == LayoutParams.MATCH_PARENT && spare > 0) {
                    site.measure(
                        MeasureSpec.makeMeasureSpec(site.measuredWidth + spare, MeasureSpec.EXACTLY),
                        MeasureSpec.makeMeasureSpec(site.measuredHeight, MeasureSpec.EXACTLY),
                    )
                    lineWidths[0] = lineLimit
                }
            }
            var y = 0
            lineHeights.forEachIndexed { index, height ->
                lineTops.add(y)
                y += height + if (index < lineHeights.lastIndex) lineGap else 0
            }
            val contentWidth = leadingWidth + (lineWidths.maxOrNull() ?: 0)
            val contentHeight = max(y, leadingHeight)
            setMeasuredDimension(
                resolveSize(contentWidth + paddingLeft + paddingRight, widthMeasureSpec),
                resolveSize(contentHeight + paddingTop + paddingBottom, heightMeasureSpec),
            )
        }

        /** Where a piece that starts [x] into its line starts in the layout, counted from the start edge. */
        private fun lineStart(line: Int): Int {
            val room = measuredWidth - paddingLeft - paddingRight - linesLeft
            return linesLeft +
                when {
                    isCentered -> max(0, (room - lineWidths[line]) / 2)
                    isEndAligned -> max(0, room - lineWidths[line])
                    else -> 0
                }
        }

        private val isRtl: Boolean get() = layoutDirection == LAYOUT_DIRECTION_RTL

        /** The left edge of something [width] wide that starts [start] from the start edge. */
        private fun leftFor(
            start: Int,
            width: Int,
        ): Int = if (isRtl) measuredWidth - paddingRight - start - width else paddingLeft + start

        override fun onLayout(
            changed: Boolean,
            left: Int,
            top: Int,
            right: Int,
            bottom: Int,
        ) {
            leading?.takeIf { it.visibility != GONE && it.parent === this }?.let { view ->
                val x = leftFor(0, view.measuredWidth)
                view.layout(x, paddingTop, x + view.measuredWidth, paddingTop + view.measuredHeight)
            }
            placed.forEach { piece ->
                val view = piece.view
                val start =
                    if (view === trailing && piece.x > 0) {
                        measuredWidth - paddingLeft - paddingRight - view.measuredWidth
                    } else {
                        lineStart(piece.line) + piece.x
                    }
                val x = leftFor(start, view.measuredWidth)
                // Pieces of different heights share their line's center.
                val y = paddingTop + lineTops[piece.line] + (lineHeights[piece.line] - view.measuredHeight) / 2
                view.layout(x, y, x + view.measuredWidth, y + view.measuredHeight)
            }
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val dot = separator ?: return
            val dotWidth = separatorPaint.measureText(dot).toInt()
            val metrics = separatorPaint.fontMetrics
            separators.forEach { (x, line) ->
                val left = leftFor(lineStart(line) + x + separatorInset, dotWidth)
                val center = paddingTop + lineTops[line] + lineHeights[line] / 2f
                canvas.drawText(dot, left.toFloat(), center - (metrics.ascent + metrics.descent) / 2f, separatorPaint)
            }
        }

        // StoryBylineLayout.kt: its pieces carry margin params like any other view's, so code that sizes an icon
        // need not know which parent it sits in. The margins themselves are not used; [gap] spaces the pieces.
        override fun generateDefaultLayoutParams(): LayoutParams = MarginLayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT)

        override fun generateLayoutParams(attrs: AttributeSet?): LayoutParams = MarginLayoutParams(context, attrs)

        override fun generateLayoutParams(p: LayoutParams?): LayoutParams = MarginLayoutParams(p)

        override fun checkLayoutParams(p: LayoutParams?): Boolean = p is MarginLayoutParams
    }
