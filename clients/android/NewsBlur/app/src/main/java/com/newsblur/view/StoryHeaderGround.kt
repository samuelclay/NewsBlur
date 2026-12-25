package com.newsblur.view

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.DashPathEffect
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.drawable.Drawable

/**
 * StoryHeaderGround.kt is what a story header layout draws behind and around a part of the header
 * (fragment/ReadingStoryHeader.kt): a fill, square or rounded, and rules along its edges. The top rule can be
 * doubled (Gazette), the bottom one dashed (Terminal) or cut short at the start (Emblem), and a bar of the site's
 * color can stand along the start edge (Spine). Rules are drawn inside the bounds, so the view's padding has to
 * leave them room. With nothing set it draws nothing.
 */
class StoryHeaderGround : Drawable() {
    var fill: Int = Color.TRANSPARENT
    /** Optional diagonal (TL -> BR) or vertical (top -> bottom when [isFillVertical]) gradient fill. */
    var fillGradient: IntArray? = null
    var isFillVertical: Boolean = false
    var cornerRadius: Float = 0f

    var borderWidth: Float = 0f
    var borderColor: Int = Color.TRANSPARENT
    var isBorderDashed: Boolean = false

    var topWidth: Float = 0f
    var topColor: Int = Color.TRANSPARENT
    var isTopDouble: Boolean = false

    var bottomWidth: Float = 0f
    var bottomColor: Int = Color.TRANSPARENT
    var isBottomDashed: Boolean = false
    var isBottomDouble: Boolean = false

    /** How long the bottom rule is, from the start edge, or 0 for the whole width. */
    var bottomLength: Float = 0f

    /** How far the top and bottom rules stand in from the start and the end edges. */
    var ruleInsetStart: Float = 0f
    var ruleInsetEnd: Float = 0f

    var startWidth: Float = 0f
    var startColor: Int = Color.TRANSPARENT
    var startInsetX: Float = 0f
    var startInsetY: Float = 0f
    var startCornerRadius: Float = 0f

    var endWidth: Float = 0f
    var endColor: Int = Color.TRANSPARENT

    var isRtl: Boolean = false

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rect = RectF()
    private val barRect = RectF()

    override fun draw(canvas: Canvas) {
        val bounds = bounds
        paint.pathEffect = null
        paint.shader = null
        paint.style = Paint.Style.FILL
        val grad = fillGradient
        if (grad != null && grad.size >= 2 && bounds.width() > 0 && bounds.height() > 0) {
            paint.shader =
                LinearGradient(
                    bounds.left.toFloat(),
                    bounds.top.toFloat(),
                    if (isFillVertical) bounds.left.toFloat() else bounds.right.toFloat(),
                    bounds.bottom.toFloat(),
                    grad,
                    null,
                    Shader.TileMode.CLAMP,
                )
            rect.set(bounds)
            canvas.drawRoundRect(rect, cornerRadius, cornerRadius, paint)
            paint.shader = null
        } else if (Color.alpha(fill) != 0) {
            paint.color = fill
            rect.set(bounds)
            canvas.drawRoundRect(rect, cornerRadius, cornerRadius, paint)
        }
        val left = bounds.left + if (isRtl) ruleInsetEnd else ruleInsetStart
        val right = bounds.right - if (isRtl) ruleInsetStart else ruleInsetEnd
        if (topWidth > 0f) {
            paint.color = topColor
            if (isTopDouble) {
                // A double rule is two lines a third of its width each, as a browser draws `border: double`.
                val line = topWidth / 3f
                canvas.drawRect(left, bounds.top.toFloat(), right, bounds.top + line, paint)
                canvas.drawRect(left, bounds.top + topWidth - line, right, bounds.top + topWidth, paint)
            } else {
                canvas.drawRect(left, bounds.top.toFloat(), right, bounds.top + topWidth, paint)
            }
        }
        if (bottomWidth > 0f) {
            paint.color = bottomColor
            val length = if (bottomLength > 0f) bottomLength else right - left
            val from = if (isRtl) right - length else left
            if (isBottomDashed) {
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = bottomWidth
                paint.pathEffect = DashPathEffect(floatArrayOf(bottomWidth * 4f, bottomWidth * 3f), 0f)
                val y = bounds.bottom - bottomWidth / 2f
                canvas.drawLine(from, y, from + length, y, paint)
                paint.pathEffect = null
                paint.style = Paint.Style.FILL
            } else if (isBottomDouble) {
                val line = bottomWidth / 3f
                canvas.drawRect(from, bounds.bottom - bottomWidth, from + length, bounds.bottom - bottomWidth + line, paint)
                canvas.drawRect(from, bounds.bottom - line, from + length, bounds.bottom.toFloat(), paint)
            } else {
                canvas.drawRect(from, bounds.bottom - bottomWidth, from + length, bounds.bottom.toFloat(), paint)
            }
        }
        if (startWidth > 0f) {
            paint.color = startColor
            val x =
                if (isRtl) {
                    bounds.right - startInsetX - startWidth
                } else {
                    bounds.left + startInsetX
                }
            barRect.set(x, bounds.top + startInsetY, x + startWidth, bounds.bottom - startInsetY)
            if (startCornerRadius > 0f) {
                canvas.drawRoundRect(barRect, startCornerRadius, startCornerRadius, paint)
            } else {
                canvas.drawRect(barRect, paint)
            }
        }
        if (endWidth > 0f) {
            paint.color = endColor
            val x = if (isRtl) bounds.left.toFloat() else bounds.right - endWidth
            canvas.drawRect(x, bounds.top.toFloat(), x + endWidth, bounds.bottom.toFloat(), paint)
        }
        if (borderWidth > 0f && Color.alpha(borderColor) != 0) {
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = borderWidth
            paint.color = borderColor
            if (isBorderDashed) {
                paint.pathEffect = DashPathEffect(floatArrayOf(borderWidth * 5f, borderWidth * 3f), 0f)
            }
            val half = borderWidth / 2f
            rect.set(bounds.left + half, bounds.top + half, bounds.right - half, bounds.bottom - half)
            canvas.drawRoundRect(rect, cornerRadius, cornerRadius, paint)
            paint.pathEffect = null
            paint.style = Paint.Style.FILL
        }
    }

    override fun setAlpha(alpha: Int) {
        paint.alpha = alpha
    }

    override fun setColorFilter(colorFilter: ColorFilter?) {
        paint.colorFilter = colorFilter
    }

    @Deprecated("Deprecated in Java")
    override fun getOpacity(): Int = PixelFormat.TRANSLUCENT
}
