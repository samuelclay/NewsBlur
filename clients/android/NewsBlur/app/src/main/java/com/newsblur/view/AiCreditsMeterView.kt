package com.newsblur.view

import android.content.Context
import android.graphics.Canvas
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PorterDuff
import android.graphics.PorterDuffXfermode
import android.graphics.RectF
import android.graphics.Shader
import android.util.AttributeSet
import android.view.View
import com.newsblur.design.AiClassifierPalette
import com.newsblur.util.AiCreditsMeterLayout
import com.newsblur.util.AiCreditsMeterMode
import com.newsblur.util.AiCreditsZoneKind
import kotlin.math.max

/**
 * AiCreditsMeterView.kt draws util/AiCreditsMeter.kt's zones as the web's .NB-ai-credits-meter
 * (media/css/reader/ai_credits.css) does: a quiet stretch for the plan's credits, then the
 * billing stretch, 3dp apart, each with its fill and, striped and lighter, where the reader's
 * pace ends the month. An open meter's billing stretch fades out instead of ending. The captions
 * in view/AiCreditsMonthView.kt say the same in words, so screen readers skip the bar.
 */
class AiCreditsMeterView
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : View(context, attrs) {
        private val density = resources.displayMetrics.density
        private val gap = 3 * density
        private val minZone = 10 * density
        private val outerRadius = 6 * density
        private val innerRadius = 3 * density
        private val stripeWidth = 2 * density
        private val stripePeriod = 5 * density

        private val trackPaint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val fillPaint = Paint(Paint.ANTI_ALIAS_FLAG)
        private val stripePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeWidth = stripeWidth }
        private val fadePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply { xfermode = PorterDuffXfermode(PorterDuff.Mode.DST_IN) }
        private val zonePath = Path()
        private val rect = RectF()
        private val radii = FloatArray(8)

        // AiCreditsMeterView.kt: the open meter's fade, kept until its stretch moves, so drawing allocates nothing.
        private var fadeShader: Shader? = null
        private var fadeFrom = Float.NaN
        private var fadeTo = Float.NaN

        private var layout: AiCreditsMeterLayout? = null
        private var colors: AiClassifierPalette.Colors? = null

        init {
            importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        }

        fun bind(
            layout: AiCreditsMeterLayout?,
            colors: AiClassifierPalette.Colors,
        ) {
            this.layout = layout
            this.colors = colors
            invalidate()
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val layout = layout ?: return
            val colors = colors ?: return
            if (layout.zones.isEmpty() || width == 0 || height == 0) return
            val widths = zoneWidths(layout)
            val tone = colors.toneColor(layout.tone)
            val rtl = layoutDirection == LAYOUT_DIRECTION_RTL

            canvas.save()
            // AiCreditsMeterView.kt: the meter reads from the start edge, so right-to-left mirrors it.
            if (rtl) canvas.scale(-1f, 1f, width / 2f, height / 2f)
            var left = 0f
            layout.zones.forEachIndexed { index, zone ->
                val zoneWidth = widths[index]
                val first = index == 0
                val last = index == layout.zones.lastIndex
                val fades = last && layout.fadesOut
                // The plan's credits are a quiet slate beside usage billing, and the tone alone without it.
                val fill = if (zone.kind == AiCreditsZoneKind.PLAN && layout.mode != AiCreditsMeterMode.QUOTA) colors.meterPlan else tone
                val layer = if (fades) canvas.saveLayer(left, 0f, left + zoneWidth, height.toFloat(), null) else -1

                rect.set(left, 0f, left + zoneWidth, height.toFloat())
                zonePath.reset()
                val start = if (first) outerRadius else innerRadius
                val end = if (last && !fades) outerRadius else innerRadius
                radii.fill(start, 0, 2)
                radii.fill(end, 2, 6)
                radii.fill(start, 6, 8)
                zonePath.addRoundRect(rect, radii, Path.Direction.CW)
                canvas.save()
                canvas.clipPath(zonePath)
                trackPaint.color = colors.meterTrack
                canvas.drawRect(rect, trackPaint)
                if (zone.forecast > 0) drawStripes(canvas, left, left + zoneWidth * zone.forecast.toFloat(), fill)
                if (zone.fill > 0) {
                    fillPaint.color = fill
                    canvas.drawRect(left, 0f, left + zoneWidth * zone.fill.toFloat(), height.toFloat(), fillPaint)
                }
                canvas.restore()

                if (fades) {
                    fadePaint.shader = fadeShader(left, left + zoneWidth)
                    canvas.drawRect(left, 0f, left + zoneWidth, height.toFloat(), fadePaint)
                    canvas.restoreToCount(layer)
                }
                left += zoneWidth + gap
            }
            canvas.restore()
        }

        /** ai_credits.css's fade: opaque to 62% of the stretch from [from] to [to], then transparent at its end. */
        private fun fadeShader(
            from: Float,
            to: Float,
        ): Shader {
            val cached = fadeShader
            if (cached != null && from == fadeFrom && to == fadeTo) return cached
            val shader =
                LinearGradient(
                    from,
                    0f,
                    to,
                    0f,
                    intArrayOf(OPAQUE, OPAQUE, TRANSPARENT),
                    floatArrayOf(0f, FADE_START, 1f),
                    Shader.TileMode.CLAMP,
                )
            fadeShader = shader
            fadeFrom = from
            fadeTo = to
            return shader
        }

        /** Diagonal stripes in [color] at 40% from [from] to [to], the web's repeating -45° gradient. */
        private fun drawStripes(
            canvas: Canvas,
            from: Float,
            to: Float,
            color: Int,
        ) {
            if (to <= from) return
            stripePaint.color = color
            stripePaint.alpha = STRIPE_ALPHA
            canvas.save()
            canvas.clipRect(from, 0f, to, height.toFloat())
            val h = height.toFloat()
            var x = from - h
            while (x < to + h) {
                canvas.drawLine(x, h, x + h, 0f, stripePaint)
                x += stripePeriod
            }
            canvas.restore()
        }

        /** Each zone's width from its share, never under the web's 10px minimum. */
        private fun zoneWidths(layout: AiCreditsMeterLayout): FloatArray {
            val zones = layout.zones
            val available = max(0f, width - gap * (zones.size - 1))
            val widths = FloatArray(zones.size) { (available * zones[it].share).toFloat() }
            if (zones.size == 2) {
                val short = if (widths[0] < widths[1]) 0 else 1
                if (widths[short] < minZone) {
                    widths[short] = minOf(minZone, available / 2)
                    widths[1 - short] = available - widths[short]
                }
            }
            return widths
        }

        private companion object {
            const val STRIPE_ALPHA = 102
            const val FADE_START = 0.62f
            const val OPAQUE = 0xFF000000.toInt()
            const val TRANSPARENT = 0x00000000
        }
    }
