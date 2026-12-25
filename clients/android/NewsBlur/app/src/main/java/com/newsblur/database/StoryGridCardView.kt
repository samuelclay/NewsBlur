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
import androidx.appcompat.widget.AppCompatTextView
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.view.AspectFrameLayout
import com.newsblur.view.StoryCardImageView

/**
 * StoryGridCardView.kt is the recycling-safe native View container for all 16 Grid card presets
 * (`sg_card`). It wraps an inner `surface` inside a transparent FrameLayout so
 * ReturnedStoryHighlight.kt can temporarily tint the outer itemView without disturbing the card's
 * rounded background or hairline stroke. Views are rebuilt only when `(layout, isPhone)` changes.
 */
class StoryGridCardView(
    context: Context,
) : FrameLayout(context) {
    internal var builtLayout: StoryGridCardLayout? = null
    internal var builtVariant: String = "default"
    internal var builtIsPhone: Boolean = false

    // Shared mutable slots populated by StoryGridCardBinder.kt for the active preset tree.
    internal var surface: View? = null
    internal var sidecarBar: View? = null
    internal var colorHeadBand: LinearLayout? = null
    internal var aspectHost: AspectFrameLayout? = null
    internal var topRail: View? = null
    internal var doubleTopRule: View? = null
    internal var noImgStripe: View? = null
    internal var imageView: StoryCardImageView? = null
    internal var imageTopDivider: View? = null
    internal var noImgPlate: AspectFrameLayout? = null
    internal var noImgPlateTag: TextView? = null
    internal var noImgPlateQuote: QuoteView? = null
    internal var insetBar: View? = null
    internal var spineBar: View? = null
    internal var siteRow: LinearLayout? = null
    internal var siteRowSpacer: View? = null
    internal var siteChip: LinearLayout? = null
    internal var dotView: ImageView? = null
    internal var faviconView: ImageView? = null
    internal var siteNameView: TextView? = null
    internal var savedIcon: ImageView? = null
    internal var sharedIcon: ImageView? = null
    internal var topTimeView: TextView? = null
    internal var kickerContainer: LinearLayout? = null
    internal var kickerStatusView: LinearLayout? = null
    internal var kickerLeftView: TextView? = null
    internal var kickerTagView: TextView? = null
    internal var indexView: TextView? = null
    internal var titleView: TextView? = null
    internal var previewView: TextView? = null
    internal var bodyTagView: TextView? = null
    internal var footerDivider: View? = null
    internal var footerRow: LinearLayout? = null
    internal var footerLeftView: TextView? = null
    internal var footerAuthorView: TextView? = null
    internal var footerRightView: TextView? = null
    internal var footerTagView: TextView? = null
    internal var mastheadBar: LinearLayout? = null
    internal var coverOutlineView: View? = null
    internal var glassOverlay: LinearLayout? = null
    internal var glassDrawer: LinearLayout? = null
    internal var glassSpacer: View? = null
    internal var glassQuoteWrap: FrameLayout? = null
    internal var glassQuoteView: TextView? = null
    internal var folioTopRow: LinearLayout? = null
    internal var ledgerTopBand: LinearLayout? = null

    internal var lastBindData: StoryCardBindData? = null
    internal var lastReadChoice: String = "dim"
    internal var lastHasImage: Boolean = false
    internal var lastImageFailedHash: String? = null

    /** Base card elevation before whole-card read-alpha scaling. */
    internal var baseSurfaceElevation: Float = 0f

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
        }

    /** Shared grid/editorial divider hairlines drawn at 100% opacity outside the faded card surface. */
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
        edgeRightColor = Color.TRANSPARENT
        edgeBottomColor = Color.TRANSPARENT
        edgeStrokePx = 1
        selectionColor = Color.TRANSPARENT
        selectionStrokeWidth = 0f
        selectionCornerRadius = 0f
        surface = null
        sidecarBar = null
        colorHeadBand = null
        aspectHost = null
        topRail = null
        doubleTopRule = null
        noImgStripe = null
        imageView = null
        imageTopDivider = null
        noImgPlate = null
        noImgPlateTag = null
        noImgPlateQuote = null
        insetBar = null
        spineBar = null
        siteRow = null
        siteRowSpacer = null
        siteChip = null
        dotView = null
        faviconView = null
        siteNameView = null
        savedIcon = null
        sharedIcon = null
        topTimeView = null
        kickerContainer = null
        kickerStatusView = null
        kickerLeftView = null
        kickerTagView = null
        indexView = null
        titleView = null
        previewView = null
        bodyTagView = null
        footerDivider = null
        footerRow = null
        footerLeftView = null
        footerAuthorView = null
        footerRightView = null
        footerTagView = null
        mastheadBar = null
        coverOutlineView = null
        glassOverlay = null
        glassDrawer = null
        glassSpacer = null
        glassQuoteWrap = null
        glassQuoteView = null
        folioTopRow = null
        ledgerTopBand = null
    }

    /** End the preview in StoryGridCardBinder.kt on a whole line within the selected image ratio. */
    internal class QuoteView(
        context: Context,
    ) : AppCompatTextView(context) {
        var previewLines = 1
            set(value) {
                if (field == value) return
                field = value
                requestLayout()
            }

        override fun onMeasure(
            widthMeasureSpec: Int,
            heightMeasureSpec: Int,
        ) {
            var limit = previewLines
            if (MeasureSpec.getMode(heightMeasureSpec) != MeasureSpec.UNSPECIFIED) {
                val height = MeasureSpec.getSize(heightMeasureSpec) - compoundPaddingTop - compoundPaddingBottom
                val metrics = paint.fontMetricsInt
                val firstLine = metrics.descent - metrics.ascent
                limit = minOf(limit, 1 + (height - firstLine).coerceAtLeast(0) / lineHeight.coerceAtLeast(1))
            }
            if (maxLines != limit) maxLines = limit
            super.onMeasure(widthMeasureSpec, heightMeasureSpec)
        }
    }
}
