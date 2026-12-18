package com.newsblur.view

import android.graphics.Canvas
import android.graphics.Color
import android.graphics.ColorFilter
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.drawable.Drawable
import android.widget.TextView
import com.newsblur.util.FeedListLayout

/**
 * FeedRowDecor.kt is the background of a feed list row under a layout that draws on the row
 * (util/FeedListLayoutStyle.kt): the part of a folder's card the row is (Cards), the guide lines and tick of a
 * Tree, Spine's bar, a Color dot, the tile behind a Large icon, and the inset highlight of a pressed Sidebar row.
 * It wraps the row's own background ([base]) and draws it first, pressed state and all, unless the layout
 * replaces it. One is kept on each row and set again on every bind.
 */
class FeedRowDecor(
    private val base: Drawable?,
) : Drawable() {
    /** Which part of a card the row is (FeedListLayout.CARD_*), and the card's look. */
    var cardPart: Int = FeedListLayout.CARD_NONE
    var isOnCardGround: Boolean = false
    var cardInset: Float = 0f
    var cardGap: Float = 0f
    var cardRadius: Float = 0f
    var cardPaper: Int = Color.TRANSPARENT
    var cardGround: Int = Color.TRANSPARENT
    var cardRule: Int = Color.TRANSPARENT
    var hasCardDivider: Boolean = false
    var pressedWash: Int = Color.TRANSPARENT

    /** Guide lines down the row, the first this far from the leading edge and the rest a step apart, with a tick from the last. */
    var guideCount: Int = 0
    var guideStart: Float = 0f
    var guideStep: Float = 0f
    var guideTick: Float = 0f
    var guideColor: Int = Color.TRANSPARENT
    var isGuideDotted: Boolean = false

    /** A bar down the leading edge, or 0 wide for none. */
    var spineWidth: Float = 0f
    var spineInset: Float = 0f
    var spineStartOffset: Float = 0f
    var spineColor: Int = Color.TRANSPARENT

    /** A dot (or hollow ring) centered this far from the leading edge, or 0 across for none. */
    var dotRadius: Float = 0f
    var dotCenter: Float = 0f
    var dotColor: Int = Color.TRANSPARENT
    var isDotRing: Boolean = false

    /** Mail style blue unread dot + subtle hairline separator. */
    var mailDotColor: Int = Color.TRANSPARENT
    var mailDotCenter: Float = 0f
    var mailDotRadius: Float = 0f
    var mailRuleColor: Int = Color.TRANSPARENT

    /** Index style double top folder rule + dotted leader line between name and count. */
    var hasIndexDoubleRule: Boolean = false
    var indexRuleColor: Int = Color.TRANSPARENT
    var hasIndexLeader: Boolean = false
    var indexLeaderStart: Float = 0f
    var indexLeaderEnd: Float = 0f

    /** Shelf individual tile surface per site row. */
    var isShelfTile: Boolean = false
    var shelfFill: Int = Color.TRANSPARENT
    var shelfBorder: Int = Color.TRANSPARENT
    var shelfRadius: Float = 0f
    var shelfInsetX: Float = 0f
    var shelfInsetY: Float = 0f

    /** Meter logarithmic heat wash (or bottom underline variant). */
    var meterFraction: Float = 0f
    var meterColor: Int = Color.TRANSPARENT
    var isMeterUnderline: Boolean = false

    /** A rounded tile centered this far from the leading edge, or 0 across for none. */
    var tileSize: Float = 0f
    var tileCenter: Float = 0f
    var tileRadius: Float = 0f
    var tileColor: Int = Color.TRANSPARENT

    /** An inset, rounded highlight in place of the row's own pressed look, or a clear color for none. */
    var highlight: Int = Color.TRANSPARENT
    var highlightInset: Float = 0f
    var highlightRadius: Float = 0f

    var isRtl: Boolean = false
    var hairline: Float = 1f

    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rect = RectF()
    private val path = Path()
    private val radii = FloatArray(8)
    private var isPressed = false
    private val highlightedText = mutableListOf<(Boolean) -> Unit>()

    /** A press on the disclosure in row_folder.xml also highlights the row, even when the labels are not pressed. */
    fun highlightText(
        label: TextView,
        color: Int,
    ) {
        val colors = label.textColors
        val alpha = label.alpha
        val update: (Boolean) -> Unit = { pressed ->
            if (pressed) label.setTextColor(color) else label.setTextColor(colors)
            label.alpha = if (pressed) 1f else alpha
        }
        highlightedText.add(update)
        if (isPressed) update(true)
    }

    /** Clears everything a layout may have set, so a recycled row starts clean. */
    fun clear() {
        cardPart = FeedListLayout.CARD_NONE
        isOnCardGround = false
        hasCardDivider = false
        guideCount = 0
        isGuideDotted = false
        spineWidth = 0f
        spineStartOffset = 0f
        dotRadius = 0f
        isDotRing = false
        mailDotColor = Color.TRANSPARENT
        mailDotRadius = 0f
        mailRuleColor = Color.TRANSPARENT
        hasIndexDoubleRule = false
        hasIndexLeader = false
        isShelfTile = false
        meterFraction = 0f
        isMeterUnderline = false
        tileSize = 0f
        highlight = Color.TRANSPARENT
        highlightedText.clear()
    }

    /** A distance from the leading edge as an x within the bounds. */
    private fun x(fromStart: Float): Float = if (isRtl) bounds.right - fromStart else bounds.left + fromStart

    override fun draw(canvas: Canvas) {
        val bounds = bounds
        val top = bounds.top.toFloat()
        val bottom = bounds.bottom.toFloat()
        val middle = (top + bottom) / 2f
        paint.style = Paint.Style.FILL

        if (isShelfTile) {
            base?.draw(canvas)
            rect.set(bounds.left + shelfInsetX, top + shelfInsetY, bounds.right - shelfInsetX, bottom - shelfInsetY)
            paint.style = Paint.Style.FILL
            paint.color = shelfFill
            canvas.drawRoundRect(rect, shelfRadius, shelfRadius, paint)
            if (isPressed) {
                paint.color = pressedWash
                canvas.drawRoundRect(rect, shelfRadius, shelfRadius, paint)
            }
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = hairline
            paint.color = shelfBorder
            canvas.drawRoundRect(rect, shelfRadius, shelfRadius, paint)
            paint.style = Paint.Style.FILL
        } else if (cardPart != FeedListLayout.CARD_NONE) {
            drawCard(canvas)
        } else if (isOnCardGround) {
            paint.color = cardGround
            canvas.drawRect(bounds, paint)
            if (isPressed) {
                paint.color = pressedWash
                canvas.drawRect(bounds, paint)
            }
        } else {
            base?.draw(canvas)
        }

        if (meterFraction > 0f && Color.alpha(meterColor) != 0) {
            paint.style = Paint.Style.FILL
            paint.color = meterColor
            val barWidth = (bounds.width() * meterFraction.coerceIn(0f, 1f))
            if (isMeterUnderline) {
                val h = hairline * 2.5f
                if (isRtl) {
                    canvas.drawRect(bounds.right - barWidth, bottom - h, bounds.right.toFloat(), bottom, paint)
                } else {
                    canvas.drawRect(bounds.left.toFloat(), bottom - h, bounds.left + barWidth, bottom, paint)
                }
            } else {
                if (isRtl) {
                    canvas.drawRect(bounds.right - barWidth, top, bounds.right.toFloat(), bottom, paint)
                } else {
                    canvas.drawRect(bounds.left.toFloat(), top, bounds.left + barWidth, bottom, paint)
                }
            }
        }

        if (hasIndexDoubleRule) {
            paint.style = Paint.Style.FILL
            paint.color = indexRuleColor
            val inset = hairline * 12f
            canvas.drawRect(bounds.left + inset, top + hairline * 2f, bounds.right - inset, top + hairline * 3.5f, paint)
            canvas.drawRect(bounds.left + inset, top + hairline * 5f, bounds.right - inset, top + hairline * 6f, paint)
        }

        if (hasIndexLeader && indexLeaderEnd > indexLeaderStart) {
            paint.style = Paint.Style.FILL
            paint.color = indexRuleColor
            val dotStep = hairline * 5f
            val dotR = hairline * 0.85f
            var cur = if (isRtl) bounds.right - indexLeaderEnd else bounds.left + indexLeaderStart
            val limit = if (isRtl) bounds.right - indexLeaderStart else bounds.left + indexLeaderEnd
            while (cur < limit) {
                canvas.drawCircle(cur, middle + hairline * 3f, dotR, paint)
                cur += dotStep
            }
        }

        if (Color.alpha(mailRuleColor) != 0) {
            paint.style = Paint.Style.FILL
            paint.color = mailRuleColor
            canvas.drawRect(bounds.left + hairline * 14f, bottom - hairline, bounds.right.toFloat(), bottom, paint)
        }
        if (mailDotRadius > 0f && Color.alpha(mailDotColor) != 0) {
            paint.style = Paint.Style.FILL
            paint.color = mailDotColor
            canvas.drawCircle(x(mailDotCenter), middle, mailDotRadius, paint)
        }

        if (Color.alpha(highlight) != 0 && isPressed) {
            paint.color = highlight
            rect.set(bounds.left + highlightInset, top + hairline, bounds.right - highlightInset, bottom - hairline)
            canvas.drawRoundRect(rect, highlightRadius, highlightRadius, paint)
        }
        if (guideCount > 0) {
            paint.color = guideColor
            if (isGuideDotted) {
                val step = hairline * 4f
                for (index in 0 until guideCount) {
                    val at = x(guideStart + guideStep * index)
                    var y = top + hairline
                    while (y < bottom) {
                        canvas.drawCircle(at, y, hairline * 0.8f, paint)
                        y += step
                    }
                }
                if (guideTick > 0f) {
                    val from = minOf(x(guideStart + guideStep * (guideCount - 1)), x(guideStart + guideStep * (guideCount - 1) + guideTick))
                    val to = maxOf(x(guideStart + guideStep * (guideCount - 1)), x(guideStart + guideStep * (guideCount - 1) + guideTick))
                    var cur = from
                    while (cur <= to) {
                        canvas.drawCircle(cur, middle, hairline * 0.8f, paint)
                        cur += step
                    }
                }
            } else {
                for (index in 0 until guideCount) {
                    val at = x(guideStart + guideStep * index)
                    canvas.drawRect(at - hairline / 2f, top, at + hairline / 2f, bottom, paint)
                }
                if (guideTick > 0f) {
                    val from = x(guideStart + guideStep * (guideCount - 1))
                    val to = x(guideStart + guideStep * (guideCount - 1) + guideTick)
                    canvas.drawRect(minOf(from, to), middle - hairline / 2f, maxOf(from, to), middle + hairline / 2f, paint)
                }
            }
        }
        if (spineWidth > 0f) {
            paint.color = spineColor
            val near = x(spineStartOffset)
            val far = x(spineStartOffset + spineWidth)
            rect.set(minOf(near, far), top + spineInset, maxOf(near, far), bottom - spineInset)
            canvas.drawRoundRect(rect, spineWidth / 2f, spineWidth / 2f, paint)
        }
        if (tileSize > 0f) {
            paint.color = tileColor
            val center = x(tileCenter)
            rect.set(center - tileSize / 2f, middle - tileSize / 2f, center + tileSize / 2f, middle + tileSize / 2f)
            canvas.drawRoundRect(rect, tileRadius, tileRadius, paint)
        }
        if (dotRadius > 0f) {
            paint.color = dotColor
            if (isDotRing) {
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = hairline * 1.8f
                canvas.drawCircle(x(dotCenter), middle, dotRadius - hairline * 0.6f, paint)
                paint.style = Paint.Style.FILL
            } else {
                canvas.drawCircle(x(dotCenter), middle, dotRadius, paint)
            }
        }
    }

    /** The ground, then the row's part of the card: its paper, its edge, and the hairline under an open folder's name. */
    private fun drawCard(canvas: Canvas) {
        val bounds = bounds
        paint.color = cardGround
        canvas.drawRect(bounds, paint)

        val startsCard = cardPart == FeedListLayout.CARD_TOP || cardPart == FeedListLayout.CARD_ONLY
        val endsCard = cardPart == FeedListLayout.CARD_BOTTOM || cardPart == FeedListLayout.CARD_ONLY
        val topRadius = if (startsCard) cardRadius else 0f
        val bottomRadius = if (endsCard) cardRadius else 0f
        radii[0] = topRadius
        radii[1] = topRadius
        radii[2] = topRadius
        radii[3] = topRadius
        radii[4] = bottomRadius
        radii[5] = bottomRadius
        radii[6] = bottomRadius
        radii[7] = bottomRadius
        // An edge the row does not have is drawn past the row, where it is cut off.
        val overdraw = hairline * 4f
        rect.set(
            bounds.left + cardInset,
            if (startsCard) bounds.top + cardGap else bounds.top - overdraw,
            bounds.right - cardInset,
            if (endsCard) bounds.bottom - hairline else bounds.bottom + overdraw,
        )
        path.rewind()
        path.addRoundRect(rect, radii, Path.Direction.CW)
        paint.color = cardPaper
        canvas.drawPath(path, paint)
        if (isPressed) {
            paint.color = pressedWash
            canvas.drawPath(path, paint)
        }
        paint.style = Paint.Style.STROKE
        paint.strokeWidth = hairline
        paint.color = cardRule
        canvas.drawPath(path, paint)
        paint.style = Paint.Style.FILL
        if (hasCardDivider) {
            canvas.drawRect(rect.left, bounds.bottom - hairline, rect.right, bounds.bottom.toFloat(), paint)
        }
    }

    override fun onBoundsChange(bounds: android.graphics.Rect) {
        base?.bounds = bounds
    }

    override fun isStateful(): Boolean = true

    override fun onStateChange(state: IntArray): Boolean {
        val pressed = state.contains(android.R.attr.state_pressed)
        // A layout with a highlight of its own keeps the row's background at rest.
        base?.state = if (Color.alpha(highlight) != 0) EMPTY_STATE else state
        val changed = pressed != isPressed
        isPressed = pressed
        if (changed) highlightedText.forEach { it(pressed) }
        return changed || base?.isStateful == true
    }

    override fun jumpToCurrentState() {
        base?.jumpToCurrentState()
    }

    override fun setAlpha(alpha: Int) = Unit

    override fun setColorFilter(colorFilter: ColorFilter?) = Unit

    @Deprecated("Deprecated in Java", ReplaceWith("PixelFormat.TRANSLUCENT", "android.graphics.PixelFormat"))
    override fun getOpacity(): Int = PixelFormat.TRANSLUCENT

    companion object {
        private val EMPTY_STATE = IntArray(0)
    }
}
