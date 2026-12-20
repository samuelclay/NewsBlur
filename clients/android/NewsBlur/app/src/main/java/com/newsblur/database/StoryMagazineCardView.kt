package com.newsblur.database

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.view.View
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryMagazineSlotRole
import com.newsblur.view.AspectFrameLayout
import com.newsblur.view.StoryCardImageView

/**
 * StoryMagazineCardView.kt is the recycling-safe native View container for all 16 Magazine
 * presets (`sm_layout`). It wraps an inner `surface` inside a transparent FrameLayout so
 * ReturnedStoryHighlight.kt can tint the outer view without corrupting rounded cards or borders.
 * Its child hierarchy is cached by [builtKey] (`layout|role|isWide|placement`).
 */
class StoryMagazineCardView(
    context: Context,
) : FrameLayout(context) {
    internal var builtKey: String? = null
    internal var builtLayout: StoryMagazineLayout? = null
    internal var builtRole: StoryMagazineSlotRole = StoryMagazineSlotRole.SINGLE

    internal var surface: View? = null
    internal var aspectHost: AspectFrameLayout? = null
    internal var topRuleView: View? = null
    internal var accentTickView: View? = null
    internal var ornamentView: View? = null
    internal var insetBar: View? = null
    internal var spineBar: View? = null
    internal var imageView: StoryCardImageView? = null
    internal var quotePanel: LinearLayout? = null
    internal var quoteMarkView: TextView? = null
    internal var quoteTextView: TextView? = null
    internal var headerBand: LinearLayout? = null
    internal var siteRow: LinearLayout? = null
    internal var siteRowSpacer: View? = null
    internal var siteChip: LinearLayout? = null
    internal var domainPill: TextView? = null
    internal var seamPill: TextView? = null
    internal var overlapSheet: FrameLayout? = null
    internal var overlapSheetInner: LinearLayout? = null
    internal var dotView: ImageView? = null
    internal var faviconView: ImageView? = null
    internal var siteNameView: TextView? = null
    internal var savedIcon: ImageView? = null
    internal var sharedIcon: ImageView? = null
    internal var topTimeView: TextView? = null
    internal var topTagView: TextView? = null
    internal var kickerView: TextView? = null
    internal var indexView: TextView? = null
    internal var titleView: TextView? = null
    internal var previewView: TextView? = null
    internal var footerRow: LinearLayout? = null
    internal var footerLeftView: TextView? = null
    internal var footerTagView: TextView? = null
    internal var coverOutlineView: View? = null

    internal var lastBindData: StoryCardBindData? = null
    internal var lastReadChoice: String = "dim"
    internal var lastImageFailedHash: String? = null

    /** Base card elevations before whole-card read-alpha scaling. */
    internal var baseSurfaceElevation: Float = 0f
    internal var baseOverlapSheetElevation: Float = 0f
    internal var baseOverlapPillElevation: Float = 0f

    /** Whole-card read opacity in [0f, 1f]; fades card content while keeping host highlight, dividers, and selection ring crisp. */
    var readAlpha: Float = 1f
        set(value) {
            val clamped = value.coerceIn(0f, 1f)
            field = clamped
            for (i in 0 until childCount) {
                val child = getChildAt(i)
                if (child.alpha != clamped) child.alpha = clamped
            }
            surface?.let {
                val targetElevation = StoryCardChrome.elevationForReadAlpha(baseSurfaceElevation, clamped)
                if (it.elevation != targetElevation) it.elevation = targetElevation
            }
            overlapSheetInner?.let {
                val targetElevation = StoryCardChrome.elevationForReadAlpha(baseOverlapSheetElevation, clamped)
                if (it.elevation != targetElevation) it.elevation = targetElevation
            }
            seamPill?.let {
                val targetElevation = StoryCardChrome.elevationForReadAlpha(baseOverlapPillElevation, clamped)
                if (it.elevation != targetElevation) it.elevation = targetElevation
            }
        }

    /** Editorial divider hairlines drawn at 100% opacity outside the faded card surface. */
    var edgeRightColor: Int = Color.TRANSPARENT
    var edgeBottomColor: Int = Color.TRANSPARENT
    var edgeStrokePx: Int = 1

    /** Optional outer selection ring drawn at 100% opacity outside the faded card surface. */
    var selectionColor: Int = Color.TRANSPARENT
    var selectionStrokeWidth: Float = 0f
    var selectionCornerRadius: Float = 0f

    private val overlayPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val selectionRect = RectF()

    init {
        clipChildren = false
        clipToPadding = false
        layoutParams =
            LayoutParams(
                LayoutParams.MATCH_PARENT,
                LayoutParams.WRAP_CONTENT,
            )
    }

    internal fun setEdgeRules(
        rightColor: Int = Color.TRANSPARENT,
        bottomColor: Int = Color.TRANSPARENT,
        strokePx: Int = 1,
    ) {
        if (edgeRightColor == rightColor && edgeBottomColor == bottomColor && edgeStrokePx == strokePx) return
        edgeRightColor = rightColor
        edgeBottomColor = bottomColor
        edgeStrokePx = strokePx
        invalidate()
    }

    override fun dispatchDraw(canvas: Canvas) {
        super.dispatchDraw(canvas)
        StoryCardChrome.drawCardOverlay(
            canvas = canvas,
            width = width,
            height = height,
            edgeRightColor = edgeRightColor,
            edgeBottomColor = edgeBottomColor,
            edgeStrokePx = edgeStrokePx,
            selectionColor = selectionColor,
            selectionStrokeWidth = selectionStrokeWidth,
            selectionCornerRadius = selectionCornerRadius,
            paint = overlayPaint,
            rect = selectionRect,
        )
    }

    internal fun resetSlots() {
        removeAllViews()
        readAlpha = 1f
        baseSurfaceElevation = 0f
        baseOverlapSheetElevation = 0f
        baseOverlapPillElevation = 0f
        edgeRightColor = Color.TRANSPARENT
        edgeBottomColor = Color.TRANSPARENT
        edgeStrokePx = 1
        selectionColor = Color.TRANSPARENT
        selectionStrokeWidth = 0f
        selectionCornerRadius = 0f
        surface = null
        aspectHost = null
        topRuleView = null
        accentTickView = null
        ornamentView = null
        insetBar = null
        spineBar = null
        imageView = null
        quotePanel = null
        quoteMarkView = null
        quoteTextView = null
        headerBand = null
        siteRow = null
        siteRowSpacer = null
        siteChip = null
        domainPill = null
        seamPill = null
        overlapSheet = null
        overlapSheetInner = null
        dotView = null
        faviconView = null
        siteNameView = null
        savedIcon = null
        sharedIcon = null
        topTimeView = null
        topTagView = null
        kickerView = null
        indexView = null
        titleView = null
        previewView = null
        footerRow = null
        footerLeftView = null
        footerTagView = null
        coverOutlineView = null
    }
}
