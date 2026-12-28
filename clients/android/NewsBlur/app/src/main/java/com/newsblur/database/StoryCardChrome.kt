package com.newsblur.database

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.PorterDuff
import android.graphics.RectF
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.graphics.drawable.ShapeDrawable
import android.os.Build
import android.text.Layout
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewOutlineProvider
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.StoryCardPalette
import com.newsblur.domain.Story
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle
import com.newsblur.view.StoryBylineView
import kotlin.math.max
import kotlin.math.roundToInt

/**
 * StoryCardChrome.kt shares cached Whitney/Chronicle/Monospace typefaces, theme-aware drawables,
 * read-state fade math, and compact site/meta row widgets between StoryGridCardBinder.kt and
 * StoryMagazineCardBinder.kt so all 32 presets stay consistent and allocation-light while scrolling.
 */
class StoryCardTypefaces(
    context: Context,
) {
    val sansRegular: Typeface by lazy {
        ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) ?: Typeface.SANS_SERIF
    }
    val sansMedium: Typeface by lazy {
        ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) ?: Typeface.SANS_SERIF
    }
    val sansSemibold: Typeface by lazy {
        ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas) ?: Typeface.SANS_SERIF
    }
    val sansBold: Typeface by lazy {
        Typeface.create(sansSemibold, Typeface.BOLD)
    }
    val serifRegular: Typeface by lazy {
        ResourcesCompat.getFont(context, R.font.chronicle_ssm_book) ?: Typeface.SERIF
    }
    val serifBold: Typeface by lazy {
        Typeface.create(serifRegular, Typeface.BOLD)
    }
    val serifItalic: Typeface by lazy {
        Typeface.create(serifRegular, Typeface.ITALIC)
    }
    val serifBoldItalic: Typeface by lazy {
        Typeface.create(serifRegular, Typeface.BOLD_ITALIC)
    }
    val monoRegular: Typeface = Typeface.MONOSPACE
    val monoBold: Typeface by lazy { Typeface.create(Typeface.MONOSPACE, Typeface.BOLD) }

    fun sans(weight: String?): Typeface =
        when (weight) {
            "regular" -> sansRegular
            "medium" -> sansMedium
            "bold" -> sansBold
            else -> sansSemibold
        }

    fun serif(
        weight: String?,
        italic: Boolean = false,
    ): Typeface {
        val heavy = weight == "semibold" || weight == "bold"
        return when {
            italic && heavy -> serifBoldItalic
            italic -> serifItalic
            heavy -> serifBold
            else -> serifRegular
        }
    }
}

/** Bound story snapshot passed into Grid and Magazine card binders on each bind. */
data class StoryCardBindData(
    val story: Story,
    val storyIndex: Int,
    val indexLabel: String,
    val title: CharSequence,
    val preview: String,
    val siteTitle: String,
    val siteDomain: String,
    val author: String,
    val shortTime: String,
    val clockTime: String,
    val tag: String,
    val siteColor: Int,
    val siteColor2: Int,
    val thumbnailUrl: String?,
    val isRead: Boolean,
    val intelScore: Int,
    val ignoreIntel: Boolean,
    val isSaved: Boolean,
    val isShared: Boolean,
    val singleFeed: Boolean,
    val theme: ThemeValue,
    val palette: StoryCardPalette.Colors,
    val textScale: Float,
)

internal object StoryCardChrome {
    fun dp(
        context: Context,
        value: Float,
    ): Int = (value * context.resources.displayMetrics.density).roundToInt()

    fun dpF(
        context: Context,
        value: Float,
    ): Float = value * context.resources.displayMetrics.density

    fun hairlinePx(context: Context): Int = max(1, (context.resources.displayMetrics.density * 0.8f).roundToInt())

    /**
     * StoryGridCardBinder.kt and StoryMagazineCardBinder.kt build some layouts with a bar inside the copy.
     * For a layout without that slot, reserve space beside the surface so an added bar never covers its text.
     * Restore the margins on every bind, including when a recycled card no longer needs a bar.
     */
    fun siteBar(
        card: FrameLayout,
        surface: View,
        style: String,
        slot: View?,
    ): View? {
        val outside = style != "none" && (slot == null || slot.parent === card)
        val horizontal = style == "rail" || style == "rule"
        val context = card.context
        val params = surface.layoutParams as FrameLayout.LayoutParams
        val start = if (outside && !horizontal) dp(context, 8f) else 0
        val top = if (outside && horizontal) dp(context, 6f) else 0
        if (params.marginStart != start || params.topMargin != top) {
            params.marginStart = start
            params.topMargin = top
            surface.layoutParams = params
        }
        if (!outside || slot != null) return slot
        val match = FrameLayout.LayoutParams.MATCH_PARENT
        val size =
            when (style) {
                "inset" -> FrameLayout.LayoutParams(dp(context, 3f), dp(context, 32f), Gravity.START or Gravity.CENTER_VERTICAL)
                "spine" -> FrameLayout.LayoutParams(dp(context, 4f), match, Gravity.START)
                else -> FrameLayout.LayoutParams(match, dp(context, 3f), Gravity.TOP)
            }
        return View(context).also { card.addView(it, size) }
    }

    /** Whole-card read opacity from the single five-step linear scale in ReaderTextStyle.kt (1.0f unread). */
    fun readCardAlpha(
        readChoice: String?,
        isRead: Boolean,
    ): Float = ReaderTextStyle.readOpacity(readChoice, isRead)

    /** Scales elevated card drop shadows down smoothly as a read card fades toward Ghost (0.12f). */
    fun elevationForReadAlpha(
        baseElevation: Float,
        readAlpha: Float,
    ): Float {
        if (baseElevation <= 0f) return 0f
        val clamped = readAlpha.coerceIn(0f, 1f)
        return baseElevation * clamped * clamped
    }

    /**
     * StoryCardChrome.kt draws shared grid/editorial divider hairlines and any outer selection ring on the
     * card host view AFTER children so dividers and selection chrome stay crisp at 100% over faded read cards.
     */
    fun drawCardOverlay(
        canvas: Canvas,
        width: Int,
        height: Int,
        edgeRightColor: Int,
        edgeBottomColor: Int,
        edgeStrokePx: Int,
        selectionColor: Int,
        selectionStrokeWidth: Float,
        selectionCornerRadius: Float,
        paint: Paint,
        rect: RectF,
    ) {
        if (width <= 0 || height <= 0) return
        if (edgeStrokePx > 0) {
            paint.style = Paint.Style.FILL
            if (edgeRightColor != Color.TRANSPARENT) {
                paint.color = edgeRightColor
                canvas.drawRect((width - edgeStrokePx).toFloat(), 0f, width.toFloat(), height.toFloat(), paint)
            }
            if (edgeBottomColor != Color.TRANSPARENT) {
                paint.color = edgeBottomColor
                canvas.drawRect(0f, (height - edgeStrokePx).toFloat(), width.toFloat(), height.toFloat(), paint)
            }
        }
        if (selectionColor != Color.TRANSPARENT && selectionStrokeWidth > 0f) {
            val inset = selectionStrokeWidth * 0.5f
            rect.set(inset, inset, width - inset, height - inset)
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = selectionStrokeWidth
            paint.color = selectionColor
            if (selectionCornerRadius > 0f) {
                val radius = (selectionCornerRadius - inset).coerceAtLeast(0f)
                canvas.drawRoundRect(rect, radius, radius, paint)
            } else {
                canvas.drawRect(rect, paint)
            }
            paint.style = Paint.Style.FILL
        }
    }

    /** True when the title typeface should drop to regular weight for a read story. */
    @Suppress("UNUSED_PARAMETER")
    fun shouldLightenReadWeight(
        readChoice: String?,
        isRead: Boolean,
    ): Boolean = false

    /** Resolves effective title typeface honoring read-weight softening and serif presets. */
    @Suppress("UNUSED_PARAMETER")
    fun resolveTitleTypeface(
        typefaces: StoryCardTypefaces,
        weight: String?,
        readChoice: String?,
        isRead: Boolean,
        serif: Boolean = false,
        italic: Boolean = false,
        forceLightRead: Boolean = false,
    ): Typeface {
        val dropWeight = isRead && forceLightRead
        val effectiveWeight = if (dropWeight) "regular" else weight
        return if (serif) typefaces.serif(effectiveWeight, italic) else typefaces.sans(effectiveWeight)
    }

    /** Scales a preset's base sp value by an appearance choice (`xs`..`xl`) and global list text scale. */
    fun scaledSp(
        baseSp: Float,
        sizeChoice: String?,
        globalScale: Float = 1f,
    ): Float = baseSp * ReaderTextStyle.scale(sizeChoice ?: "m") * globalScale.coerceIn(0.85f, 1.35f)

    /** Resolves preview line count for `sg_preview` / `sm_preview`. Returns 0 to hide. */
    fun previewMaxLines(
        choice: String?,
        baseWithImage: Int,
        baseNoImage: Int,
        hasImage: Boolean,
    ): Int =
        when (choice) {
            "title" -> 0
            "small" ->
                when {
                    hasImage -> 1
                    baseNoImage <= 4 -> baseNoImage - 1
                    else -> baseNoImage - 2
                }
            "large" -> if (hasImage) (baseWithImage + 2).coerceAtMost(5) else (baseNoImage + 2).coerceAtMost(8)
            else -> if (hasImage) baseWithImage.coerceAtLeast(2) else baseNoImage
        }

    /** Formats a short, balanced pull quote from a story's excerpt for quote-plate fallbacks. */
    fun pullQuote(preview: String): String {
        val cleaned = preview.trim().replace(Regex("\\s+"), " ")
        if (cleaned.isEmpty()) return ""
        val clipped = if (cleaned.length > 180) cleaned.substring(0, 177).substringBeforeLast(' ') + "…" else cleaned
        return "“$clipped”"
    }

    /** Applies tabular numerals and balanced line breaks where supported. */
    fun applyTabularNumbers(view: TextView) {
        view.fontFeatureSettings = "tnum"
    }

    fun applyBalancedHeadline(view: TextView) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            view.breakStrategy = Layout.BREAK_STRATEGY_BALANCED
            view.hyphenationFrequency = Layout.HYPHENATION_FREQUENCY_NONE
        }
        view.ellipsize = TextUtils.TruncateAt.END
        view.textDirection = View.TEXT_DIRECTION_FIRST_STRONG
        view.textAlignment = View.TEXT_ALIGNMENT_VIEW_START
    }

    fun roundedBox(
        fillColor: Int,
        radiusPx: Float,
        strokeColor: Int = Color.TRANSPARENT,
        strokeWidthPx: Int = 0,
    ): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            setColor(fillColor)
            if (strokeWidthPx > 0 && strokeColor != Color.TRANSPARENT) {
                setStroke(strokeWidthPx, strokeColor)
            }
        }

    fun dashedBox(
        fillColor: Int,
        radiusPx: Float,
        strokeColor: Int,
        strokeWidthPx: Int,
        dashWidthPx: Float,
        dashGapPx: Float,
    ): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            setColor(fillColor)
            setStroke(strokeWidthPx, strokeColor, dashWidthPx, dashGapPx)
        }

    fun gradientBox(
        colors: IntArray,
        orientation: GradientDrawable.Orientation,
        radiusPx: Float = 0f,
        strokeColor: Int = Color.TRANSPARENT,
        strokeWidthPx: Int = 0,
    ): GradientDrawable =
        GradientDrawable(orientation, colors).apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radiusPx
            if (strokeWidthPx > 0 && strokeColor != Color.TRANSPARENT) {
                setStroke(strokeWidthPx, strokeColor)
            }
        }

    /** Crisp dual-tone horizontal rail (`site1` left ~58%, `site2` right ~42%) for Top Rail (`G2`). */
    fun dualToneRail(
        site1: Int,
        site2: Int,
    ): Drawable =
        object : android.graphics.drawable.Drawable() {
            private val paint = android.graphics.Paint()

            override fun draw(canvas: android.graphics.Canvas) {
                val b = bounds
                val split = b.left + (b.width() * 0.58f).roundToInt()
                paint.color = site1
                canvas.drawRect(b.left.toFloat(), b.top.toFloat(), split.toFloat(), b.bottom.toFloat(), paint)
                paint.color = site2
                canvas.drawRect(split.toFloat(), b.top.toFloat(), b.right.toFloat(), b.bottom.toFloat(), paint)
            }

            override fun setAlpha(alpha: Int) {
                paint.alpha = alpha
            }

            override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) {
                paint.colorFilter = colorFilter
            }

            @Suppress("OVERRIDE_DEPRECATION")
            override fun getOpacity(): Int = android.graphics.PixelFormat.OPAQUE
        }

    /** Newspaper double top rule (`topPx` + gap + `bottomPx`) used by Gazette (`G7`) and Broadsheet (`M7`). */
    fun doubleRuleDrawable(
        color: Int,
        topPx: Int,
        bottomPx: Int,
    ): Drawable =
        object : android.graphics.drawable.Drawable() {
            private val paint =
                android.graphics.Paint().apply {
                    this.color = color
                }

            override fun draw(canvas: android.graphics.Canvas) {
                val b = bounds
                canvas.drawRect(b.left.toFloat(), b.top.toFloat(), b.right.toFloat(), (b.top + topPx).toFloat(), paint)
                canvas.drawRect(b.left.toFloat(), (b.bottom - bottomPx).toFloat(), b.right.toFloat(), b.bottom.toFloat(), paint)
            }

            override fun setAlpha(alpha: Int) {
                paint.alpha = alpha
            }

            override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) {
                paint.colorFilter = colorFilter
            }

            @Suppress("OVERRIDE_DEPRECATION")
            override fun getOpacity(): Int = android.graphics.PixelFormat.TRANSLUCENT
        }

    /** Horizontal dashed hairline rule used inside Terminal (`G10`) footers. */
    fun dashedLineDrawable(
        color: Int,
        strokePx: Int,
        dashPx: Float,
        gapPx: Float,
    ): GradientDrawable =
        GradientDrawable().apply {
            shape = GradientDrawable.LINE
            setStroke(strokePx, color, dashPx, gapPx)
        }

    /** Bottom-border / right-border Swiss hairline cell for Folio (`G8`) and Broadsheet (`M7`). */
    fun edgeRulesDrawable(
        fillColor: Int,
        rightColor: Int = Color.TRANSPARENT,
        bottomColor: Int = Color.TRANSPARENT,
        topColor: Int = Color.TRANSPARENT,
        topWidthPx: Int = 0,
        strokePx: Int = 1,
    ): Drawable =
        object : android.graphics.drawable.Drawable() {
            private val paint = android.graphics.Paint()

            override fun draw(canvas: android.graphics.Canvas) {
                val b = bounds
                if (fillColor != Color.TRANSPARENT) {
                    paint.color = fillColor
                    canvas.drawRect(b, paint)
                }
                if (topColor != Color.TRANSPARENT && topWidthPx > 0) {
                    paint.color = topColor
                    canvas.drawRect(b.left.toFloat(), b.top.toFloat(), b.right.toFloat(), (b.top + topWidthPx).toFloat(), paint)
                }
                if (rightColor != Color.TRANSPARENT) {
                    paint.color = rightColor
                    canvas.drawRect((b.right - strokePx).toFloat(), b.top.toFloat(), b.right.toFloat(), b.bottom.toFloat(), paint)
                }
                if (bottomColor != Color.TRANSPARENT) {
                    paint.color = bottomColor
                    canvas.drawRect(b.left.toFloat(), (b.bottom - strokePx).toFloat(), b.right.toFloat(), b.bottom.toFloat(), paint)
                }
            }

            override fun setAlpha(alpha: Int) {
                paint.alpha = alpha
            }

            override fun setColorFilter(colorFilter: android.graphics.ColorFilter?) {
                paint.colorFilter = colorFilter
            }

            @Suppress("OVERRIDE_DEPRECATION")
            override fun getOpacity(): Int = android.graphics.PixelFormat.TRANSLUCENT
        }

    /** The first title line can move up to the site badge when a Cover has a long preview. */
    fun bindCoverScrim(
        scrim: View,
        title: View,
    ) {
        val shade = ShapeDrawable()
        scrim.background = shade
        val update =
            View.OnLayoutChangeListener { _, _, top, _, bottom, _, oldTop, _, oldBottom ->
                if (top == oldTop && bottom == oldBottom) return@OnLayoutChangeListener
                if (scrim.height == 0 || title.top == 0) return@OnLayoutChangeListener
                val start = (title.top.toFloat() / scrim.height).coerceAtMost(1f)
                shade.paint.shader =
                    LinearGradient(
                        0f,
                        0f,
                        0f,
                        scrim.height.toFloat(),
                        StoryCardPalette.COVER_SCRIM_COLORS,
                        floatArrayOf(0f, start / 2f, start, 1f),
                        Shader.TileMode.CLAMP,
                    )
                shade.invalidateSelf()
            }
        scrim.addOnLayoutChangeListener(update)
        title.addOnLayoutChangeListener(update)
    }

    /** StoryViewAdapter.kt can rebind just the read state. Let the last visible child decide whether a row needs space. */
    fun updateMetadataRows(
        site: LinearLayout?,
        footer: LinearLayout?,
        dot: View?,
    ) {
        fun update(row: LinearLayout) {
            val hasContent = (0 until row.childCount).any { row.getChildAt(it).visibility == View.VISIBLE }
            row.visibility = if (hasContent) View.VISIBLE else View.GONE
        }

        if (site != null) update(site)
        if (footer != null && dot?.parent === footer) update(footer)
    }

    /** Crisp translucent white tint for neutral unread rings on dark or colored card surfaces. */
    const val DARK_SURFACE_UNREAD_TINT: Int = 0xE0FFFFFF.toInt()

    /** Creates an ImageView sized for NewsBlur's unread/focus/hidden indicator icons. */
    fun makeDotView(
        context: Context,
        sizeDp: Float = 11f,
    ): ImageView {
        val px = dp(context, sizeDp)
        return ImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(px, px)
            scaleType = ImageView.ScaleType.FIT_CENTER
        }
    }

    /** Maps a story's intelligence score to NewsBlur's standard indicator vector drawable. */
    fun indicatorDrawableRes(intelScore: Int): Int =
        when {
            intelScore > 0 -> R.drawable.ic_indicator_focus
            intelScore < 0 -> R.drawable.ic_indicator_hidden
            else -> R.drawable.ic_indicator_unread
        }

    /**
     * StoryCardChrome.kt tints only the neutral unread ring on dark/colored card surfaces; focus and
     * hidden indicators keep their authentic NewsBlur green bullseye and red double-ring colors.
     */
    fun indicatorTint(
        intelScore: Int,
        neutralTint: Int?,
    ): Int? = if (intelScore == 0) neutralTint else null

    /** Picks crisp white or dark ink for a neutral unread ring over a colored card surface. */
    fun surfaceNeutralUnreadTint(foregroundInk: Int): Int =
        if (foregroundInk == Color.WHITE) DARK_SURFACE_UNREAD_TINT else foregroundInk

    /** Binds NewsBlur's standard unread/focus/hidden indicator vector drawable onto a card dot ImageView. */
    fun bindDot(
        dot: ImageView,
        data: StoryCardBindData,
        showDot: Boolean,
        neutralTint: Int? = null,
    ) {
        if (!showDot || data.isRead || data.ignoreIntel) {
            dot.visibility = View.GONE
            dot.clearColorFilter()
            return
        }
        dot.visibility = View.VISIBLE
        dot.setImageResource(indicatorDrawableRes(data.intelScore))
        val tint = indicatorTint(data.intelScore, neutralTint)
        if (tint != null) {
            dot.setColorFilter(tint, PorterDuff.Mode.SRC_IN)
        } else {
            dot.clearColorFilter()
        }
    }

    /** Clips a favicon ImageView to a crisp rounded square matching `nb-fav`. */
    fun makeFaviconView(
        context: Context,
        sizeDp: Float,
        radiusDp: Float = 3.5f,
    ): ImageView {
        val sizePx = dp(context, sizeDp)
        val radiusPx = dpF(context, radiusDp)
        return ImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(sizePx, sizePx)
            scaleType = ImageView.ScaleType.CENTER_CROP
            clipToOutline = true
            outlineProvider =
                object : ViewOutlineProvider() {
                    override fun getOutline(
                        view: View,
                        outline: android.graphics.Outline,
                    ) {
                        outline.setRoundRect(0, 0, view.width, view.height, radiusPx)
                    }
                }
        }
    }

    fun makeStatusIcon(
        context: Context,
        drawableRes: Int,
        sizeDp: Float = 12f,
    ): ImageView {
        val px = dp(context, sizeDp)
        return ImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(px, px)
            scaleType = ImageView.ScaleType.FIT_CENTER
            setImageResource(drawableRes)
            visibility = View.GONE
        }
    }

    /** StoryGridCardBinder.kt and StoryMagazineCardBinder.kt reserve room for Cover's trailing icons before measuring the site. */
    fun coverSiteSlot(chip: LinearLayout): FrameLayout =
        FrameLayout(chip.context).apply {
            layoutParams =
                LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f).apply {
                    marginEnd = dp(chip.context, 5f)
                }
            addView(chip)
        }

    fun makeTagPill(
        context: Context,
        typefaces: StoryCardTypefaces,
        beside: TextView? = null,
    ): TextView =
        object : StoryBylineView(context, null) {
            override fun onMeasure(
                widthMeasureSpec: Int,
                heightMeasureSpec: Int,
            ) {
                // A long pill in StoryMagazineCardBinder.kt must leave room for the author or site.
                val shared = beside?.visibility == VISIBLE && MeasureSpec.getMode(widthMeasureSpec) == MeasureSpec.AT_MOST
                val half = MeasureSpec.getSize(widthMeasureSpec) / 2
                super.onMeasure(if (shared) MeasureSpec.makeMeasureSpec(half, MeasureSpec.AT_MOST) else widthMeasureSpec, heightMeasureSpec)
            }
        }.apply {
            typeface = typefaces.sansBold
            isAllCaps = true
            letterSpacing = 0.06f
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
            gravity = Gravity.CENTER
            setPadding(dp(context, 6f), dp(context, 2f), dp(context, 6f), dp(context, 2f))
        }

    fun styleTagPill(
        view: TextView,
        text: String,
        bgColor: Int,
        fgColor: Int,
        strokeColor: Int = Color.TRANSPARENT,
        radiusDp: Float = 4f,
        textSizeSp: Float = 9.5f,
    ) {
        if (text.isBlank()) {
            view.visibility = View.GONE
            return
        }
        view.visibility = View.VISIBLE
        view.text = text
        view.textSize = textSizeSp
        view.setTextColor(fgColor)
        val strokePx = if (strokeColor != Color.TRANSPARENT) hairlinePx(view.context) else 0
        view.background = roundedBox(bgColor, dpF(view.context, radiusDp), strokeColor, strokePx)
    }

    fun applyCardOutline(
        view: View,
        radiusPx: Float,
    ) {
        view.clipToOutline = radiusPx > 0f
        view.outlineProvider =
            object : ViewOutlineProvider() {
                override fun getOutline(
                    v: View,
                    outline: android.graphics.Outline,
                ) {
                    if (v.width <= 0 || v.height <= 0) return
                    if (radiusPx > 0f) {
                        outline.setRoundRect(0, 0, v.width, v.height, radiusPx)
                    } else {
                        outline.setRect(0, 0, v.width, v.height)
                    }
                }
            }
        view.invalidateOutline()
    }

    /** Creates an elevated card background with crisp top border for no-image Overlap cards (`M16`). */
    fun topAccentCardDrawable(
        context: Context,
        fillColor: Int,
        borderColor: Int,
        accentColor: Int,
        radiusPx: Float,
    ): Drawable {
        val borderPx = hairlinePx(context)
        val accentPx = dp(context, 3f)
        val base = roundedBox(fillColor, radiusPx, borderColor, borderPx)
        val topStrip =
            GradientDrawable().apply {
                shape = GradientDrawable.RECTANGLE
                setColor(accentColor)
                cornerRadii = floatArrayOf(radiusPx, radiusPx, radiusPx, radiusPx, 0f, 0f, 0f, 0f)
            }
        return LayerDrawable(arrayOf(base, topStrip)).apply {
            setLayerHeight(1, accentPx)
            setLayerGravity(1, Gravity.TOP or Gravity.FILL_HORIZONTAL)
        }
    }

    /** Resolved site icon, site name, and chip visibility for Grid and Magazine cards (StoryCardChrome.kt). */
    internal data class CardSitePresentation(
        val showSiteIcon: Boolean,
        val showSiteName: Boolean,
        val showSiteChip: Boolean,
        val isChipIconOnly: Boolean,
        val isChipNameOnly: Boolean,
    )

    internal fun resolveCardSitePresentation(
        siteIconOn: Boolean,
        siteNameOn: Boolean,
        singleFeed: Boolean,
        siteTitle: String?,
    ): CardSitePresentation {
        val showSiteIcon = siteIconOn
        val showSiteName = !singleFeed && siteNameOn && !siteTitle.isNullOrBlank()
        val showSiteChip = showSiteIcon || showSiteName
        return CardSitePresentation(
            showSiteIcon = showSiteIcon,
            showSiteName = showSiteName,
            showSiteChip = showSiteChip,
            isChipIconOnly = showSiteIcon && !showSiteName,
            isChipNameOnly = !showSiteIcon && showSiteName,
        )
    }

    /** Computes a tinted foreground ripple-safe separator dot text helper. */
    fun joinMeta(vararg parts: String?): String =
        parts.mapNotNull { it?.trim()?.takeIf { s -> s.isNotEmpty() } }.joinToString(" · ")

    fun safeSecondary(siteColor: Int): Int = ColorUtils.blendARGB(siteColor, Color.BLACK, 0.28f)
}
