package com.newsblur.database

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextPaint
import android.text.style.MetricAffectingSpan
import android.view.Gravity
import android.view.View
import android.widget.ImageView
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import com.newsblur.R
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryRowFacts
import com.newsblur.util.StoryRowImage
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StoryRowSite
import com.newsblur.util.StoryRowTypography
import com.newsblur.util.UIUtils
import com.newsblur.view.StoryBylineView
import com.newsblur.view.StoryRowCanvas
import com.newsblur.view.StoryRowImageView
import com.newsblur.view.StoryThumbnailView
import kotlin.math.roundToInt

/**
 * The views of one story row (view_story_row.xml) that StoryRowStyle.kt arranges, and what
 * StoryRowLayoutStyle.kt adds to the row for the layouts that need more: views made the first time a layout asks
 * for them, and the drawables it colors on every bind instead of making new ones.
 */
class StoryRowViews(
    val row: View,
    val canvas: StoryRowCanvas,
    val barOne: View,
    val barTwo: View,
    val dot: ImageView,
    val bylineIcon: ImageView,
    val byline: StoryBylineView,
    val bylineTime: TextView,
    val title: TextView,
    val preview: TextView,
    val oldMetadata: View,
    val saved: View,
    val shared: View,
    val borderTop: View,
    val borderBottom: View,
    val thumbLeft: StoryThumbnailView?,
    val thumbRight: StoryThumbnailView?,
) {
    val dotContainer: View = dot.parent as View
    val bylineIconWidth: Int = bylineIcon.layoutParams.width
    val bylineIconHeight: Int = bylineIcon.layoutParams.height
    val bylineMinHeight: Int = byline.minHeight

    // The title's own tracking and leading, which Front Page tightens.
    val titleLetterSpacing: Float = title.letterSpacing
    val titleLineSpacing: Float = title.lineSpacingMultiplier

    /** The layout and the site color the row was last bound with, for when only its read state changes. */
    var layout: StoryRowLayout = StoryRowLayout.STANDARD
    var siteColor: Int = Color.GRAY
    var isChipIconOnly: Boolean = false

    var label: TextView? = null
    var labelGround: GradientDrawable? = null
    var kicker: TextView? = null
    var kickerMark: GradientDrawable? = null
    var clockLead: TextView? = null
    var clockRest: TextView? = null
    var emblem: ImageView? = null
    var emblemGround: GradientDrawable? = null
    var image: StoryRowImageView? = null
    var imageMode: StoryRowImage? = null
    var blockGround: GradientDrawable? = null
    var blockRipple: RippleDrawable? = null
    var blockPressed: Int = Color.TRANSPARENT
    val coverColors: IntArray = IntArray(2)
    var insetBar: GradientDrawable? = null
}

/** What a row's byline can say. A null part is left out. */
class StoryRowByline(
    val site: String?,
    val author: String?,
    val time: String?,
)

/**
 * StoryRowStyle.kt draws a story row from the Story titles style choices in ReaderAppearance.kt, the same ones
 * the web and iOS (FeedDetailTableCell.m) offer: one byline of site, author and time that sits below the preview,
 * under the title or above it, the size, color and weight of the title, byline and preview, the site color mark, the unread mark and how
 * read stories fade. StoryViewAdapter.kt calls it at the end of binding a row, so every call sets every property
 * it owns and recycled rows stay right. The row's Layout choice (StoryRowLayoutStyle.kt) builds on it: a layout
 * may take the site out of the byline, decide where the byline goes, and add pieces of its own to the row.
 */
class StoryRowStyle internal constructor(
    private val context: Context,
    private val appearance: ReaderAppearance,
    val layouts: StoryRowLayoutStyle,
) {
    constructor(
        context: Context,
        appearance: ReaderAppearance,
    ) : this(context, appearance, StoryRowLayoutStyle(context, appearance))

    private val book by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) }
    private val medium by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) }
    private val bold by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas) }

    /**
     * The title's typeface. Wire and Quiet drop read titles to regular weight, and Gazette sets them in a serif.
     */
    fun titleTypeface(
        isRead: Boolean,
        layout: StoryRowLayout = StoryRowLayout.STANDARD,
    ): Typeface? {
        val weight = appearance.value("st_title")
        val isLight = isRead && (layout == StoryRowLayout.WIRE || layout == StoryRowLayout.QUIET)
        layouts.titleTypeface(layout, isHeavy = !isLight && ReaderTextStyle.isHeavy(weight))?.let { return it }
        if (isLight) return book
        return when (weight) {
            "regular" -> book
            "medium" -> medium
            else -> bold
        }
    }

    /** The byline's size in sp, which a layout's own labels are sized from. */
    private fun bylineSp(typography: StoryRowTypography): Float =
        (typography.metadataSp + 1f) * (if (appearance.value("st_meta") == "caps") 0.9f else 1f) * ReaderTextStyle.scale(appearance.value("st_msize"))

    /** A label in StoryRowLayoutStyle.kt follows the chosen weight when the site is the whole byline. */
    fun siteTypeface(): Typeface? {
        val weight = appearance.value("st_mweight")
        return if (appearance.isOn("st_author") || appearance.isOn("st_time")) {
            siteTypeface(weight)
        } else {
            ReaderTextStyle.typeface(context, weight)
        }
    }

    private fun titleScale(): Float = appearance.titleScale()

    /** Opacity (0 to 255) for a read story's image, site icon and marks, given the opacity they have when fully faded. */
    fun readAlpha(
        faded: Int,
        isRead: Boolean,
    ): Int = readAlpha(faded, isRead, appearance.value("st_read"))

    fun textColor(
        key: String,
        theme: ThemeValue,
        isRead: Boolean,
        isCover: Boolean = false,
        tint: Int? = null,
    ): Int {
        val choice = appearance.value(key)
        val read = if (isRead) appearance.value("st_read") else null
        if (isCover) return ReaderTextStyle.overlayReadTone(choice, read)
        val palette = layouts.colors(theme)
        return if (tint == null) palette.ink.tone(choice, read) else palette.textOnTint(tint, read, choice)
    }

    fun apply(
        views: StoryRowViews,
        parts: StoryRowByline,
        typography: StoryRowTypography,
        spacing: SpacingStyle,
        isRead: Boolean,
        feedColor: Int,
        layout: StoryRowLayout,
        pieces: StoryRowPieces,
        theme: ThemeValue,
    ) {
        views.title.typeface = titleTypeface(isRead, layout)
        views.title.textSize = typography.titleSp * titleScale()
        views.preview.textSize = typography.previewSp * ReaderTextStyle.scale(appearance.value("st_psize"))
        val previewWeight = appearance.value("st_pweight")
        views.preview.typeface =
            layouts.previewTypeface(layout, ReaderTextStyle.isHeavy(previewWeight)) ?: ReaderTextStyle.typeface(context, previewWeight)
        // A Cover is its picture and its title, so its preview is left out.
        if (layout == StoryRowLayout.COVER) views.preview.visibility = View.GONE
        views.dot.visibility = if (appearance.isOn("st_dot")) View.VISIBLE else View.GONE
        // The row's date and author line gives way to the one byline.
        views.oldMetadata.visibility = View.GONE

        val hasLabel = layouts.bindPieces(views, layout, pieces, typography, bylineSp(typography), siteTypeface(), System.currentTimeMillis())
        val sitePres =
            resolveSitePresentation(
                layout = layout,
                variant = layouts.variant(),
                stSiteIcon = appearance.isOn("st_siteicon"),
                stSiteName = appearance.isOn("st_site"),
                singleFeed = pieces.singleFeed,
                siteTitle = parts.site,
                tags = pieces.tags,
            )
        val iconOnKicker = sitePres.iconOnKicker && views.kicker?.visibility == View.VISIBLE && !hasLabel
        val effectiveSitePres = if (iconOnKicker == sitePres.iconOnKicker) sitePres else sitePres.copy(iconOnKicker = false, showBylineIcon = sitePres.showSiteIcon && layout.effectiveShowsSiteIcon(layouts.variant()))
        val hasByline = bindByline(views, parts, typography, layout, hasLabel, effectiveSitePres, pieces.textWidth)
        val edge = (spacing.getStoryContainerMargin(context) + layouts.extraEdge(layout, spacing)).coerceAtLeast(UIUtils.dp2px(context, 2))
        // A layout that places the row's pieces itself decides where the byline goes.
        val place = if (hasByline) layout.effectivePlace(layouts.variant()) ?: appearance.value("st_place") else ""
        arrange(views, place, edge, layout, iconOnKicker)
        views.image?.onImageCollapsed = { arrange(views, place, edge, layout, iconOnKicker) }
        layouts.placeClock(views)
        styleBars(views, feedColor, layout)
        layouts.decorate(views, layout, typography, theme, edge)
    }

    /**
     * Fills the byline. Returns false when every part (including site icon) is turned off or empty.
     * [hasLabel] says the site's name already stands in a label before the byline.
     */
    private fun bindByline(
        views: StoryRowViews,
        parts: StoryRowByline,
        typography: StoryRowTypography,
        layout: StoryRowLayout,
        hasLabel: Boolean,
        sitePres: SitePresentation,
        textWidth: Int,
    ): Boolean {
        val style = appearance.value("st_meta")
        val weight = appearance.value("st_mweight")
        val site = parts.site?.takeIf { sitePres.showSiteInByline && it.isNotBlank() }
        val author = parts.author?.takeIf { appearance.isOn("st_author") && it.isNotBlank() }
        val time = parts.time?.takeIf { appearance.isOn("st_time") && it.isNotBlank() }
        val showsBylineIcon = sitePres.showBylineIcon
        val iconOnKicker = sitePres.iconOnKicker
        val isChipIconOnly = sitePres.isChipIconOnly && !hasLabel
        views.isChipIconOnly = isChipIconOnly
        val timeOnRight = style == "time" && time != null && (site != null || author != null || hasLabel || showsBylineIcon)
        // Terminal leaves a gap where the other rows have a dot.
        val separator = if (layout == StoryRowLayout.TERMINAL) TERMINAL_SEPARATOR else SEPARATOR

        val text = SpannableStringBuilder()
        if (site != null) {
            text.append(site)
            // Plain sets the site name like the rest of the byline. The other styles keep it a weight heavier.
            if ((style == "site" || style == "time") && (author != null || time != null)) {
                text.setSpan(TypefaceSpan(siteTypeface(weight)), 0, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }
        if (author != null) {
            if (text.isNotEmpty() || hasLabel) text.append(separator)
            // Terminal writes the author in lower case, like the address before it.
            text.append(if (layout == StoryRowLayout.TERMINAL) author.lowercase() else author)
        }
        val dateStart = if (hasLabel || text.isNotEmpty()) text.length else -1
        if (time != null && !timeOnRight) {
            if (text.isNotEmpty() || hasLabel) text.append(separator)
            text.append(time)
        }

        val isCaps = style == "caps"
        val size = bylineSp(typography)
        val typeface = layouts.bylineTypeface(layout) ?: ReaderTextStyle.typeface(context, weight)
        views.byline.typeface = typeface
        views.byline.textSize = size
        views.byline.letterSpacing = if (isCaps) 0.08f else 0f
        views.byline.gravity = Gravity.CENTER_VERTICAL
        views.byline.minHeight = if (isChipIconOnly) UIUtils.dp2px(context, 18) else views.bylineMinHeight
        views.bylineTime.typeface = typeface
        views.bylineTime.textSize = size
        views.bylineTime.isAllCaps = isCaps
        views.bylineTime.letterSpacing = if (isCaps) 0.08f else 0f

        // With the site in a label or a time-on-right icon-only row, the byline stays visible to host the right-edge time.
        val bylineVisible = text.isNotEmpty() || hasLabel || (showsBylineIcon && timeOnRight)
        val hasBylineLine = bylineVisible || showsBylineIcon
        val showsIcon = showsBylineIcon || iconOnKicker
        val authorSeparator = if (site != null && author != null) site.length until site.length + separator.length else null
        views.byline.bind(text, dateStart, hasLabel, isCaps, authorSeparator)
        views.byline.visibility = if (bylineVisible) View.VISIBLE else View.GONE
        views.bylineIcon.visibility = if (showsIcon) View.VISIBLE else View.GONE
        // An icon still on its way shows itself when it arrives (ImageLoader.java), so a hidden one is given no width either.
        val chipPadH = if (isChipIconOnly) UIUtils.dp2px(context, 4) else 0
        val iconParams = views.bylineIcon.layoutParams as RelativeLayout.LayoutParams
        val iconWidth =
            when {
                !showsIcon -> 0
                isChipIconOnly -> UIUtils.dp2px(context, 14)
                else -> views.bylineIconWidth
            }
        val iconHeight = if (isChipIconOnly) UIUtils.dp2px(context, 14) else views.bylineIconHeight
        if (iconParams.width != iconWidth || iconParams.height != iconHeight || iconParams.marginStart != chipPadH) {
            iconParams.width = iconWidth
            iconParams.height = iconHeight
            iconParams.marginStart = chipPadH
            views.bylineIcon.layoutParams = iconParams
        }
        val iconGap = if (showsBylineIcon) chipPadH + UIUtils.dp2px(context, 6) else 0
        views.kicker?.let { kicker ->
            val kickerParams = kicker.layoutParams as RelativeLayout.LayoutParams
            kickerParams.addRule(RelativeLayout.END_OF, if (iconOnKicker) views.bylineIcon.id else views.dotContainer.id)
            kickerParams.marginStart = if (iconOnKicker) UIUtils.dp2px(context, 6) else 0
            kicker.layoutParams = kickerParams
        }
        val bylineParams = views.byline.layoutParams as RelativeLayout.LayoutParams
        val label = views.label
        val timeWidth =
            if (time != null && (timeOnRight || hasLabel)) {
                val stamp = if (isCaps) time.uppercase() else time
                val width = views.bylineTime.paint.measureText(stamp)
                width.roundToInt() + UIUtils.dp2px(context, 14)
            } else {
                0
            }
        if (hasLabel && label != null) {
            // Leave room for a date and an author fragment beside StoryRowLayoutStyle.kt's separate site label.
            val authorWidth = if (author != null) (views.byline.textSize * 3f).roundToInt() else 0
            val minimum = (label.textSize * 2f).roundToInt() + label.paddingLeft + label.paddingRight
            val remaining = textWidth - timeWidth - authorWidth - (if (showsBylineIcon) iconWidth + iconGap else 0)
            label.maxWidth = minOf(label.maxWidth, remaining.coerceAtLeast(minimum))
            val labelParams = label.layoutParams as RelativeLayout.LayoutParams
            labelParams.addRule(RelativeLayout.END_OF, if (showsBylineIcon) views.bylineIcon.id else views.dotContainer.id)
            labelParams.marginStart = iconGap
            label.layoutParams = labelParams
            bylineParams.addRule(RelativeLayout.END_OF, label.id)
            bylineParams.marginStart = 0
        } else {
            bylineParams.addRule(RelativeLayout.END_OF, if (showsBylineIcon) views.bylineIcon.id else views.dotContainer.id)
            bylineParams.marginStart = if (bylineVisible) iconGap else 0
        }
        views.byline.layoutParams = bylineParams

        if (bylineVisible && timeOnRight) {
            views.bylineTime.text = time
            views.bylineTime.visibility = View.VISIBLE
            views.byline.setPaddingRelative(0, 0, timeWidth, 0)
        } else {
            views.bylineTime.visibility = View.GONE
            views.byline.setPaddingRelative(0, 0, UIUtils.dp2px(context, 8), 0)
        }
        return hasBylineLine
    }

    private fun siteTypeface(bylineWeight: String): Typeface? =
        when (bylineWeight) {
            "regular" -> medium
            else -> bold
        }

    // The pieces a row is ordered from, top to bottom, kept between binds so ordering a row makes no list.
    private val chain = arrayOfNulls<View>(6)
    private val kinds = IntArray(6)
    private var chainSize = 0

    private fun link(
        view: View?,
        kind: Int,
    ) {
        if (view == null || view.visibility == View.GONE) return
        chain[chainSize] = view
        kinds[chainSize] = kind
        chainSize++
    }

    /** Points [view] at the view it sits under ([above], or 0 for the top of the row) with its margins. */
    private fun position(
        view: View,
        above: Int,
        top: Int,
        bottom: Int,
    ) {
        val params = view.layoutParams as RelativeLayout.LayoutParams
        params.removeRule(RelativeLayout.BELOW)
        params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
        params.removeRule(RelativeLayout.ALIGN_BASELINE)
        if (above == 0) params.addRule(RelativeLayout.ALIGN_PARENT_TOP) else params.addRule(RelativeLayout.BELOW, above)
        params.topMargin = top
        params.bottomMargin = bottom
        view.layoutParams = params
    }

    /**
     * Orders the row's pieces down the row by re-pointing their RelativeLayout rules: the title, byline and
     * preview in the order [place] gives, a layout's label over the title, and its image when it is drawn wide.
     * A piece that is not shown is pointed back at the top of the row, so no rule is left pointing at it.
     */
    private fun arrange(
        views: StoryRowViews,
        place: String,
        edge: Int,
        layout: StoryRowLayout,
        iconOnKicker: Boolean,
    ) {
        val gap = UIUtils.dp2px(context, 3)
        val hasPreview = views.preview.visibility == View.VISIBLE
        // The title carries its own padding above and below, and the preview its own below.
        val titlePad = views.title.paddingTop
        val label = views.label?.takeIf { it.visibility == View.VISIBLE }
        // The byline's line is anchored by the site's label, the byline text, or a standalone site icon.
        val line: View? =
            if (place.isEmpty()) {
                null
            } else {
                label
                    ?: views.byline.takeIf { it.visibility == View.VISIBLE }
                    ?: views.bylineIcon.takeIf { it.visibility == View.VISIBLE && !iconOnKicker }
            }
        val activeImage = layout.effectiveImage(layouts.variant())
        val image = views.image?.takeIf { it.visibility != View.GONE && activeImage != StoryRowImage.BEHIND }

        chainSize = 0
        if (activeImage == StoryRowImage.TOP) link(image, IMAGE_TOP)
        if (place == "above") link(line, LINE)
        link(views.kicker, KICKER)
        link(views.title, TITLE)
        if (place == "between") link(line, LINE)
        link(views.preview, PREVIEW)
        if (activeImage == StoryRowImage.BELOW) link(image, IMAGE)
        if (place == "below") link(line, LINE)

        var lineAbove = 0
        var lineTop = 0
        var lineBottom = 0
        var kickerAbove = 0
        var kickerTop = 0
        var kickerBottom = 0
        for (index in 0 until chainSize) {
            val view = chain[index]!!
            val kind = kinds[index]
            val before = if (index == 0) NONE else kinds[index - 1]
            val top =
                when (kind) {
                    LINE ->
                        when (before) {
                            NONE -> edge
                            IMAGE_TOP -> UIUtils.dp2px(context, 12)
                            IMAGE -> UIUtils.dp2px(context, 8)
                            TITLE -> if (place == "below") gap else 0
                            else -> 0
                        }
                    KICKER -> if (before == NONE) edge else if (before == IMAGE_TOP) UIUtils.dp2px(context, 12) else gap
                    TITLE ->
                        when (before) {
                            NONE -> (edge - titlePad).coerceAtLeast(0)
                            // The label sits close over the title, inside the title's own padding.
                            KICKER -> -(titlePad - UIUtils.dp2px(context, 2)).coerceAtLeast(0)
                            IMAGE_TOP -> UIUtils.dp2px(context, 4)
                            else -> 0
                        }
                    PREVIEW -> if (before == LINE) gap else 0
                    IMAGE ->
                        when (before) {
                            LINE -> UIUtils.dp2px(context, 8)
                            PREVIEW -> UIUtils.dp2px(context, 2)
                            else -> 0
                        }
                    else -> 0
                }
            val bottom =
                if (index < chainSize - 1) {
                    0
                } else {
                    when (kind) {
                        TITLE -> (edge - titlePad).coerceAtLeast(0)
                        PREVIEW -> (edge - views.preview.paddingBottom).coerceAtLeast(0)
                        else -> edge
                    }
                }
            val above = if (index == 0) 0 else chain[index - 1]!!.id
            if (kind == LINE) {
                lineAbove = above
                lineTop = top
                lineBottom = bottom
            } else {
                if (kind == KICKER) {
                    kickerAbove = above
                    kickerTop = top
                    kickerBottom = bottom
                }
                position(view, above, top, bottom)
            }
        }
        // The row's views are not kept past the bind.
        chain.fill(null)

        // The byline's line: the site's icon, its label and the byline share one place in the order,
        // or the icon leads the site kicker when Gazette: Front Page or tagless Section promotes it there.
        val chipPadV = if (views.isChipIconOnly) UIUtils.dp2px(context, 2) else 0
        if (iconOnKicker) {
            position(views.bylineIcon, kickerAbove, kickerTop, kickerBottom)
        } else if (line === views.bylineIcon) {
            position(views.bylineIcon, lineAbove, lineTop + chipPadV, lineBottom + chipPadV)
        } else {
            position(views.bylineIcon, lineAbove, lineTop + chipPadV, lineBottom)
        }
        if (label != null && line != null) {
            position(label, lineAbove, lineTop, lineBottom)
            // The byline sits on the label's baseline, whatever size the label is set in.
            val params = views.byline.layoutParams as RelativeLayout.LayoutParams
            params.removeRule(RelativeLayout.BELOW)
            params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
            params.addRule(RelativeLayout.ALIGN_BASELINE, label.id)
            params.topMargin = 0
            params.bottomMargin = 0
            views.byline.layoutParams = params
        } else if (views.byline.visibility == View.VISIBLE) {
            position(views.byline, lineAbove, lineTop, lineBottom)
            views.label?.let { position(it, 0, 0, 0) }
        } else {
            position(views.byline, 0, 0, 0)
            views.label?.let { position(it, 0, 0, 0) }
        }
        views.kicker?.takeIf { it.visibility == View.GONE }?.let { position(it, 0, 0, 0) }
        if (!hasPreview) position(views.preview, 0, 0, 0)
        views.image?.takeIf { it.visibility == View.GONE || activeImage == StoryRowImage.BEHIND }?.let { hidden ->
            val params = hidden.layoutParams as RelativeLayout.LayoutParams
            if (params.getRule(RelativeLayout.BELOW) != 0) {
                params.removeRule(RelativeLayout.BELOW)
                hidden.layoutParams = params
            }
        }

        // Saved and shared marks sit beside the top of the title wherever the byline goes.
        val titleId = views.title.id
        positionMark(views.saved, titleId, titlePad)
        positionMark(views.shared, titleId, titlePad)
    }

    private fun positionMark(
        mark: View,
        titleId: Int,
        titlePad: Int,
    ) {
        val params = mark.layoutParams as RelativeLayout.LayoutParams
        params.removeRule(RelativeLayout.BELOW)
        params.addRule(RelativeLayout.ALIGN_TOP, titleId)
        params.topMargin = titlePad
        mark.layoutParams = params
    }

    /** The site color at the row's leading edge: an inset mark, the full double bar, a hairline or nothing. */
    private fun styleBars(
        views: StoryRowViews,
        feedColor: Int,
        layout: StoryRowLayout,
    ) {
        // Block, Dateline, Pullquote, Duplex, and Wire own or omit the standard left site bar.
        val style =
            if (layout == StoryRowLayout.BLOCK || layout == StoryRowLayout.DATELINE ||
                layout == StoryRowLayout.PULLQUOTE || layout == StoryRowLayout.DUPLEX || layout == StoryRowLayout.WIRE
            ) {
                "none"
            } else {
                appearance.value("st_bar")
            }
        val one = views.barOne.layoutParams as RelativeLayout.LayoutParams
        when (style) {
            "two-tone" -> {
                one.width = UIUtils.dp2px(context, 4)
                one.marginStart = 0
                one.topMargin = 0
                one.bottomMargin = 0
                val two = views.barTwo.layoutParams as RelativeLayout.LayoutParams
                two.width = UIUtils.dp2px(context, 4)
                views.barTwo.layoutParams = two
                views.barOne.visibility = View.VISIBLE
                views.barTwo.visibility = View.VISIBLE
            }
            "bar" -> {
                one.width = UIUtils.dp2px(context, 5)
                one.marginStart = 0
                one.topMargin = 0
                one.bottomMargin = 0
                views.barOne.visibility = View.VISIBLE
                views.barTwo.visibility = View.GONE
            }
            "hair" -> {
                one.width = UIUtils.dp2px(context, 2)
                one.marginStart = 0
                one.topMargin = 0
                one.bottomMargin = 0
                views.barOne.visibility = View.VISIBLE
                views.barTwo.visibility = View.GONE
            }
            "none" -> {
                views.barOne.visibility = View.GONE
                views.barTwo.visibility = View.GONE
            }
            else -> {
                one.width = UIUtils.dp2px(context, 3)
                one.marginStart = UIUtils.dp2px(context, 5)
                one.topMargin = UIUtils.dp2px(context, 9)
                one.bottomMargin = UIUtils.dp2px(context, 9)
                views.barOne.visibility = View.VISIBLE
                views.barTwo.visibility = View.GONE
                // The row keeps its inset mark's drawable and colors it again for each story.
                val inset =
                    views.insetBar ?: GradientDrawable().apply {
                        shape = GradientDrawable.RECTANGLE
                        cornerRadius = UIUtils.dp2px(context, 2f)
                    }.also { views.insetBar = it }
                inset.setColor(feedColor)
                inset.alpha = 255
                views.barOne.background = inset
            }
        }
        views.barOne.layoutParams = one
    }

    /**
     * Gives the story image a set shape when the reader chose square or landscape. Returns false for the
     * "story height" shape, which StoryViewAdapter.kt lays out itself.
     */
    fun applyImageShape(
        thumb: StoryThumbnailView,
        params: RelativeLayout.LayoutParams,
        isSmall: Boolean,
        widthPx: Int,
    ): Boolean {
        val shape = appearance.value("st_image")
        if (shape != "square" && shape != "wide") return false
        val width = if (shape == "square") UIUtils.dp2px(context, if (isSmall) 64 else 88) else widthPx
        val height = if (shape == "square") width else (width * 0.66f).roundToInt()
        val margin = UIUtils.dp2px(context, 8)
        params.addRule(RelativeLayout.CENTER_VERTICAL)
        thumb.setExpandedLayout(width, height, margin, margin, margin, margin)
        return true
    }

    /** A span that sets one stretch of the byline in another weight of the same family. */
    private class TypefaceSpan(
        private val typeface: Typeface?,
    ) : MetricAffectingSpan() {
        override fun updateDrawState(paint: TextPaint) {
            paint.typeface = typeface
        }

        override fun updateMeasureState(paint: TextPaint) {
            paint.typeface = typeface
        }
    }

    /** Resolved site icon, emblem, label, kicker, and byline visibility for one List row (StoryRowStyle.kt). */
    internal data class SitePresentation(
        val showSiteIcon: Boolean,
        val showSiteName: Boolean,
        val showEmblem: Boolean,
        val showLabel: Boolean,
        val showKickerSite: Boolean,
        val iconOnKicker: Boolean,
        val showBylineIcon: Boolean,
        val showSiteInByline: Boolean,
        val isChipIconOnly: Boolean,
    )

    companion object {
        private const val SEPARATOR = "  ·  "
        private const val TERMINAL_SEPARATOR = "   "
        private const val MIN_READ_OPACITY = 13f / 255f

        /**
         * Resolves the 4-state Site icon (`st_siteicon`) x Site name (`st_site`) presentation for a List row
         * across both single-feed and river views (StoryRowStyle.kt).
         */
        internal fun resolveSitePresentation(
            layout: StoryRowLayout,
            variant: String,
            stSiteIcon: Boolean,
            stSiteName: Boolean,
            singleFeed: Boolean,
            siteTitle: String?,
            tags: Array<String>? = null,
        ): SitePresentation {
            val showSiteIcon = stSiteIcon
            val showSiteName = !singleFeed && stSiteName && !siteTitle.isNullOrBlank()
            val showEmblem = layout.showsEmblem && showSiteIcon && !(layout == StoryRowLayout.BLOCK && variant == "slim-stripe")
            val effectiveSite = layout.effectiveSite(variant)
            val showLabel = showSiteName && effectiveSite == StoryRowSite.LABEL
            val isFrontPage = layout == StoryRowLayout.FRONT || (layout == StoryRowLayout.GAZETTE && variant == "front-page")
            val isTaglessSection = layout == StoryRowLayout.SECTION && StoryRowFacts.isKickerSite(tags)
            val showKickerSite = showSiteName && (isFrontPage || isTaglessSection)
            val siteInByline = effectiveSite == StoryRowSite.BYLINE && !isTaglessSection
            val showSiteInByline = showSiteName && siteInByline
            val canShowInlineIcon = showSiteIcon && layout.effectiveShowsSiteIcon(variant)
            val iconOnKicker = canShowInlineIcon && showKickerSite && !showLabel
            val showBylineIcon = canShowInlineIcon && !iconOnKicker
            val isChipIconOnly = layout == StoryRowLayout.CHIP && showBylineIcon && !showLabel
            return SitePresentation(
                showSiteIcon = showSiteIcon,
                showSiteName = showSiteName,
                showEmblem = showEmblem,
                showLabel = showLabel,
                showKickerSite = showKickerSite,
                iconOnKicker = iconOnKicker,
                showBylineIcon = showBylineIcon,
                showSiteInByline = showSiteInByline,
                isChipIconOnly = isChipIconOnly,
            )
        }

        /** StoryRowStyle.kt maps the 5 Read stories choices strictly linearly onto [minAlpha, maxAlpha] for images/marks. */
        internal fun readAlpha(
            faded: Int,
            isRead: Boolean,
            choice: String?,
        ): Int {
            if (!isRead) return 255
            val stepT =
                when (choice) {
                    "weight" -> 0f
                    "soft" -> 0.25f
                    "fade" -> 0.5f
                    "dim" -> 0.75f
                    "ghost" -> 1f
                    else -> 0.75f
                }
            val maxAlpha = 255f - (255f - faded) * 0.22f
            val minAlpha = maxOf(13f, faded * 0.32f)
            return (maxAlpha + (minAlpha - maxAlpha) * stepT).roundToInt()
        }

        /** StoryRowStyle.kt maps the stored st_read choice onto its linear fade multiplier (1f is Faded). */
        internal fun readBlendFor(choice: String?): Float =
            when (choice) {
                "weight" -> 0.28f
                "soft" -> 0.64f
                "fade" -> 1.00f
                "dim" -> 1.36f
                "ghost" -> 1.72f
                else -> 1.36f
            }

        /** StoryRowStyle.kt scales read opacity by [blend], keeping [faded] for Faded and 1f when unread. */
        internal fun readOpacity(
            faded: Float,
            isRead: Boolean,
            blend: Float,
        ): Float {
            if (!isRead) return 1f
            if (blend <= 1f) return 1f - (1f - faded) * blend
            return (faded * (2f - blend)).coerceAtLeast(MIN_READ_OPACITY)
        }

        // What a piece of the row is, for the room StoryRowStyle.kt leaves between one piece and the next.
        private const val NONE = 0
        private const val LINE = 1
        private const val KICKER = 2
        private const val TITLE = 3
        private const val PREVIEW = 4
        private const val IMAGE = 5
        private const val IMAGE_TOP = 6
    }
}
