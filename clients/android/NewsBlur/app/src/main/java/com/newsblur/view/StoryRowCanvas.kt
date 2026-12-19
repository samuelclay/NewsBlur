package com.newsblur.view

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import android.graphics.Typeface
import android.util.AttributeSet
import android.view.View
import android.widget.RelativeLayout
import android.widget.TextView
import com.newsblur.design.StoryRowLayoutPalette

/**
 * StoryRowCanvas.kt is the story row's own layout (view_story_row.xml) and draws what a row layout adds around
 * its views (database/StoryRowLayoutStyle.kt): Block's block of the site's color, Dateline's rail and bead,
 * Index's numeral, the fade over Cover's image, and the rule under the row where it is dashed (Terminal) or
 * doubled (Gazette). Everything is drawn from numbers the layout style sets while binding the row, with paints
 * made once, so drawing a row allocates nothing. With nothing set it draws nothing.
 */
class StoryRowCanvas
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : RelativeLayout(context, attrs) {
        enum class Rule { NONE, DASHED, DOUBLE }

        /** A block of color down the leading edge, this wide, or 0 for none. */
        var blockWidth: Int = 0
        var blockColor: Int = Color.TRANSPARENT

        /** A rail down the row this far from the leading edge with a bead on it beside the title, or a negative number for none. */
        var railX: Float = -1f
        var railColor: Int = Color.TRANSPARENT
        var isRailDashed: Boolean = false
        var beadColor: Int = Color.TRANSPARENT
        var beadRadius: Float = 0f

        /** A numeral whose right edge stands this far from the leading edge, on the title's first line, or null for none. */
        var numeral: String? = null
        var numeralEnd: Float = 0f
        var numeralColor: Int = Color.TRANSPARENT
        var numeralSize: Float = 0f
        var isNumeralMonoBold: Boolean = false

        /** The view the bead and the numeral line up with: the row's title. */
        var titleView: TextView? = null

        /** The rule under the row, and how thick one stroke of it is. */
        var rule: Rule = Rule.NONE
        var ruleColor: Int = Color.TRANSPARENT
        var ruleStroke: Float = 1f

        /**
         * A dark fade down the row, so white text can be read on it (Cover). It is drawn over [fadeOver], the
         * row's picture, and under everything else; a row whose picture is missing or hidden is faded all the same.
         */
        var hasFade: Boolean = false
        var fadeOver: View? = null
        var coverReadTint: Int = Color.TRANSPARENT
        var coverDuotoneTint: Int = Color.TRANSPARENT

        /** Snug pill drawn behind [chipIconView] when Chip renders icon-only (no site name text). */
        var chipIconView: View? = null
        var chipIconFill: Int = Color.TRANSPARENT
        var chipIconStroke: Int = Color.TRANSPARENT
        var chipIconStrokeWidth: Float = 0f
        var chipIconPadH: Float = 0f
        var chipIconPadV: Float = 0f

        private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val lightNumeralTypeface = Typeface.create("sans-serif-light", Typeface.NORMAL)
        private val monoBoldNumeralTypeface = Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
        private val textPaint =
            Paint(Paint.ANTI_ALIAS_FLAG).apply {
                typeface = lightNumeralTypeface
                textAlign = Paint.Align.RIGHT
            }
        private val fadePaint = Paint()
        private var fadeHeight = 0
        private var fadeTitleTop = -1

        init {
            setWillNotDraw(false)
        }

        /** Clears what a layout draws around the row, so a recycled row starts clean. The numeral is the story's, and is set with it. */
        fun clearDecor() {
            blockWidth = 0
            railX = -1f
            isRailDashed = false
            isNumeralMonoBold = false
            rule = Rule.NONE
            hasFade = false
            fadeOver = null
            coverReadTint = Color.TRANSPARENT
            coverDuotoneTint = Color.TRANSPARENT
            chipIconView = null
            chipIconFill = Color.TRANSPARENT
            chipIconStroke = Color.TRANSPARENT
            chipIconStrokeWidth = 0f
            chipIconPadH = 0f
            chipIconPadV = 0f
        }

        private val isRtl: Boolean get() = layoutDirection == View.LAYOUT_DIRECTION_RTL

        /** A distance from the leading edge as an x on this view. */
        private fun x(fromStart: Float): Float = if (isRtl) width - fromStart else fromStart

        private fun drawFade(canvas: Canvas) {
            if (height <= 0) return
            val titleTop = titleView?.let { it.top + it.totalPaddingTop } ?: 0
            if (fadeHeight != height || fadeTitleTop != titleTop) {
                fadeHeight = height
                fadeTitleTop = titleTop
                val stop = (titleTop.toFloat() / height).coerceIn(0.01f, 0.99f)
                fadePaint.shader =
                    LinearGradient(
                        0f,
                        0f,
                        0f,
                        height.toFloat(),
                        StoryRowLayoutPalette.COVER_FADES,
                        floatArrayOf(0f, stop, 1f),
                        Shader.TileMode.CLAMP,
                    )
            }
            if (coverDuotoneTint != Color.TRANSPARENT) {
                paint.style = Paint.Style.FILL
                paint.color = coverDuotoneTint
                canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), paint)
            }
            canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), fadePaint)
            if (coverReadTint != Color.TRANSPARENT) {
                paint.style = Paint.Style.FILL
                paint.color = coverReadTint
                canvas.drawRect(0f, 0f, width.toFloat(), height.toFloat(), paint)
            }
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            if (hasFade && fadeOver?.visibility != View.VISIBLE) drawFade(canvas)
            paint.style = Paint.Style.FILL
            if (blockWidth > 0) {
                paint.color = blockColor
                if (isRtl) {
                    canvas.drawRect((width - blockWidth).toFloat(), 0f, width.toFloat(), height.toFloat(), paint)
                } else {
                    canvas.drawRect(0f, 0f, blockWidth.toFloat(), height.toFloat(), paint)
                }
            }
            val chipIcon = chipIconView
            if (chipIcon != null && chipIcon.visibility == View.VISIBLE && chipIcon.width > 0 && chipIcon.height > 0) {
                val left = chipIcon.left - chipIconPadH
                val top = chipIcon.top - chipIconPadV
                val right = chipIcon.right + chipIconPadH
                val bottom = chipIcon.bottom + chipIconPadV
                val radius = (bottom - top) / 2f
                if (chipIconFill != Color.TRANSPARENT) {
                    paint.style = Paint.Style.FILL
                    paint.color = chipIconFill
                    canvas.drawRoundRect(left, top, right, bottom, radius, radius, paint)
                }
                if (chipIconStroke != Color.TRANSPARENT && chipIconStrokeWidth > 0f) {
                    paint.style = Paint.Style.STROKE
                    paint.strokeWidth = chipIconStrokeWidth
                    paint.color = chipIconStroke
                    val half = chipIconStrokeWidth / 2f
                    canvas.drawRoundRect(left + half, top + half, right - half, bottom - half, radius, radius, paint)
                    paint.style = Paint.Style.FILL
                }
            }
            val title = titleView
            val firstLine = if (title != null && title.baseline >= 0) title.top + title.baseline else -1
            if (railX >= 0f) {
                val center = x(railX)
                paint.color = railColor
                if (isRailDashed) {
                    val dash = ruleStroke * 3.5f
                    var y = 0f
                    while (y < height) {
                        canvas.drawRect(center - ruleStroke, y, center + ruleStroke, minOf(y + dash, height.toFloat()), paint)
                        y += dash * 2f
                    }
                } else {
                    canvas.drawRect(center - ruleStroke, 0f, center + ruleStroke, height.toFloat(), paint)
                }
                if (title != null && firstLine >= 0) {
                    paint.color = beadColor
                    canvas.drawCircle(center, firstLine - title.textSize * 0.34f, beadRadius, paint)
                }
            }
            val number = numeral
            if (number != null && firstLine >= 0) {
                textPaint.typeface = if (isNumeralMonoBold) monoBoldNumeralTypeface else lightNumeralTypeface
                textPaint.color = numeralColor
                textPaint.textSize = numeralSize
                // The numeral is right aligned in its column, whichever way the row reads.
                val right = if (isRtl) width - numeralEnd + textPaint.measureText(number) else numeralEnd
                canvas.drawText(number, right, firstLine.toFloat(), textPaint)
            }
        }

        override fun drawChild(
            canvas: Canvas,
            child: View,
            drawingTime: Long,
        ): Boolean {
            val more = super.drawChild(canvas, child, drawingTime)
            if (hasFade && child === fadeOver) drawFade(canvas)
            return more
        }

        override fun dispatchDraw(canvas: Canvas) {
            super.dispatchDraw(canvas)
            if (rule == Rule.NONE) return
            paint.style = Paint.Style.FILL
            paint.color = ruleColor
            val bottom = height.toFloat()
            when (rule) {
                Rule.DOUBLE -> {
                    canvas.drawRect(0f, bottom - ruleStroke * 3, width.toFloat(), bottom - ruleStroke * 2, paint)
                    canvas.drawRect(0f, bottom - ruleStroke, width.toFloat(), bottom, paint)
                }
                Rule.DASHED -> {
                    val dash = ruleStroke * 4
                    var left = 0f
                    while (left < width) {
                        canvas.drawRect(left, bottom - ruleStroke, left + dash, bottom, paint)
                        left += dash * 2
                    }
                }
                Rule.NONE -> Unit
            }
        }
    }
