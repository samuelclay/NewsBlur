package com.newsblur.database

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Outline
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.TextUtils
import android.text.format.DateFormat
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.appcompat.widget.AppCompatImageView
import com.newsblur.R
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryRowFacts
import com.newsblur.util.StoryRowImage
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StoryRowSite
import com.newsblur.util.StoryRowTypography
import com.newsblur.view.StoryRowCanvas
import com.newsblur.view.StoryRowImageView
import java.util.Locale
import java.util.TimeZone
import kotlin.math.roundToInt

/**
 * What a row layout shows of a story beyond its title, preview and byline. StoryViewAdapter.kt keeps one and
 * fills it for each row it binds, so binding a row makes no new one.
 */
class StoryRowPieces {
    /** The site's own color, or [StoryRowLayoutPalette.SITE_FALLBACK]. */
    var siteColor: Int = StoryRowLayoutPalette.SITE_FALLBACK

    /** The site's name, or null in a single site's list, where rows do not name their site. */
    var siteTitle: String? = null

    /** The site's address, for Terminal. */
    var siteDomain: String? = null
    var tags: Array<String>? = null
    var timestamp: Long = 0L

    /** The story's place in the list, counted from one, for Index. */
    var number: Int = 0

    /** About how wide the row's column of text is, which the site's label is kept well inside so the byline has room. */
    var textWidth: Int = 0
}

/**
 * StoryRowLayoutStyle.kt draws the sixteen story row layouts of the Style screen (ReaderAppearance.kt st_row,
 * util/StoryRowLayout.kt), after the web's media/css/reader/story_titles_rows.css. StoryRowStyle.kt still sets
 * the row's text and orders its title, byline and preview; this adds what a layout has that the standard row does
 * not: the site in a label of its own, a section label, Timeline's avatar and Block's block, Dateline's clock
 * and rail, Index's numeral, an image drawn wide or behind the row, and rows drawn as blocks of their own.
 *
 * The views a layout needs are made the first time a row needs them and kept on the row (StoryRowViews), as are
 * its drawables, and every length is worked out once for a text size (Metrics). Binding a row sets every
 * property a layout may have changed, so a recycled row is right under any layout, and makes nothing new.
 */
class StoryRowLayoutStyle(
    private val context: Context,
    private val appearance: ReaderAppearance,
) {
    // The app's own language may differ from the device's, so the row's dates follow the app's.
    val facts = StoryRowFacts(context.resources.configuration.locales[0] ?: Locale.getDefault(), TimeZone.getDefault(), DateFormat.is24HourFormat(context))

    private val density = context.resources.displayMetrics.density
    private var layoutName: String? = null
    private var layout = StoryRowLayout.STANDARD
    private var colorsTheme: ThemeValue? = null
    private lateinit var colors: StoryRowLayoutPalette.Colors
    private var metrics = Metrics(1f, 0f)

    private val serif = Typeface.SERIF
    private val serifBold by lazy { Typeface.create(Typeface.SERIF, Typeface.BOLD) }
    private val monoBold by lazy { Typeface.create(Typeface.MONOSPACE, Typeface.BOLD) }

    private val blockOutline10 = roundOutline(dp(10f).toFloat())
    private val blockOutline12 = roundOutline(dp(12f).toFloat())

    private fun dp(value: Float): Int = (value * density).roundToInt()

    private fun roundOutline(radius: Float) =
        object : ViewOutlineProvider() {
            override fun getOutline(
                view: View,
                outline: Outline,
            ) {
                outline.setRoundRect(0, 0, view.width, view.height, radius)
            }
        }

    /**
     * Every length a layout draws with, for one size of text. An em is the row's base text size, as on the web,
     * so a layout's columns grow with the reader's Size choice.
     */
    private inner class Metrics(
        val feedSp: Float,
        val em: Float,
    ) {
        val avatar = (em * 2.4f).roundToInt()
        val avatarPad = ((em * 2.4f - em * 1.2f) / 2f).roundToInt()
        val blockWidth = (em * 3f).roundToInt()
        val blockTile = (em * 1.15f).roundToInt() + dp(6f)
        val clockColumn = (em * 3.7f).roundToInt()
        val railGap = (em * 1.6f).roundToInt()
        val numeralColumn = (em * 2.5f).roundToInt()
        val numeralSize = em * 1.6f
        val coverHeight = (em * 10.6f).roundToInt()
        val bannerMaxHeight = (em * 13f).roundToInt()
        val belowMaxWidth = (em * 36f).roundToInt()
        val beadRadius = em * 0.33f
        val kickerMark = (em * 0.58f).roundToInt()
    }

    private fun metricsFor(typography: StoryRowTypography): Metrics {
        if (metrics.feedSp != typography.feedSp || metrics.em == 0f) {
            val em = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, typography.feedSp, context.resources.displayMetrics)
            metrics = Metrics(typography.feedSp, em)
        }
        return metrics
    }

    /** The reader's Layout choice. Read from the preference each time, so a row is never bound under a stale one. */
    fun current(): StoryRowLayout {
        val name = appearance.value("st_row")
        if (name != layoutName) {
            layoutName = name
            layout = StoryRowLayout.of(name)
        }
        return layout
    }

    fun colors(theme: ThemeValue): StoryRowLayoutPalette.Colors {
        if (theme != colorsTheme) {
            colorsTheme = theme
            colors = StoryRowLayoutPalette.colors(context, theme)
        }
        return colors
    }

    /** The color the list is given behind a layout's rows (Card's darker ground), or null for the list's own. */
    fun listGround(
        layout: StoryRowLayout,
        theme: ThemeValue,
    ): Int? = if (layout == StoryRowLayout.CARD) colors(theme).cardGround else null

    /** How much taller a layout makes the row above and below its text. Quiet gives its titles air unless the list is compact. */
    fun extraEdge(
        layout: StoryRowLayout,
        spacing: SpacingStyle,
    ): Int = if (layout == StoryRowLayout.QUIET && spacing != SpacingStyle.COMPACT) dp(8f) else 0

    // Type

    /** The title's typeface where the layout decides it, or null to leave it to the Title choices. */
    fun titleTypeface(
        layout: StoryRowLayout,
        isHeavy: Boolean,
    ): Typeface? = if (layout == StoryRowLayout.GAZETTE) (if (isHeavy) serifBold else serif) else null

    fun previewTypeface(
        layout: StoryRowLayout,
        isHeavy: Boolean,
    ): Typeface? = titleTypeface(layout, isHeavy)

    /** The byline's typeface where the layout decides it: Terminal's fixed width. */
    fun bylineTypeface(layout: StoryRowLayout): Typeface? = if (layout == StoryRowLayout.TERMINAL) Typeface.MONOSPACE else null

    /**
     * A grid card keeps its own shape under every layout and takes only a layout's type: Gazette's serif title
     * and Terminal's fixed width site and date. StoryViewAdapter.kt has just set the card's usual typefaces.
     */
    fun styleTile(
        layout: StoryRowLayout,
        title: TextView,
        site: TextView,
        date: TextView,
    ) {
        if (layout == StoryRowLayout.GAZETTE) {
            title.typeface = serifBold
        } else if (layout == StoryRowLayout.TERMINAL) {
            site.typeface = Typeface.MONOSPACE
            date.typeface = Typeface.MONOSPACE
        }
    }

    /** Gives an Index row its numeral again when the stories before it have changed. */
    fun renumber(
        views: StoryRowViews,
        number: Int,
    ) {
        if (views.layout != StoryRowLayout.INDEX) return
        views.canvas.numeral = StoryRowFacts.number(number)
        views.canvas.invalidate()
    }

    // The story's pieces

    /** True when the site's name is written in the byline itself, and not in a label, a wordmark or Section's label. */
    fun isSiteInByline(
        layout: StoryRowLayout,
        pieces: StoryRowPieces,
    ): Boolean =
        when {
            layout.site != StoryRowSite.BYLINE -> false
            layout == StoryRowLayout.SECTION -> !StoryRowFacts.isKickerSite(pieces.tags)
            else -> true
        }

    /**
     * Fills the pieces a layout adds to the row from the story, and hides the ones it does not use. Returns true
     * when the site's name stands in its own label at the start of the byline.
     */
    fun bindPieces(
        views: StoryRowViews,
        layout: StoryRowLayout,
        pieces: StoryRowPieces,
        typography: StoryRowTypography,
        bylineSp: Float,
        siteTypeface: Typeface?,
        nowMillis: Long,
    ): Boolean {
        val m = metricsFor(typography)
        views.layout = layout
        views.siteColor = pieces.siteColor
        val site = pieces.siteTitle?.takeIf { appearance.isOn("st_site") && it.isNotBlank() }

        // The site in a label of its own.
        val labelText =
            when {
                site == null || layout.site != StoryRowSite.LABEL -> null
                layout == StoryRowLayout.TERMINAL -> pieces.siteDomain?.takeIf { it.isNotEmpty() } ?: site
                else -> site
            }
        if (labelText != null) {
            val label = views.label ?: makeLabel(views)
            label.text = labelText
            label.visibility = View.VISIBLE
            label.isAllCaps = layout != StoryRowLayout.TERMINAL && appearance.value("st_meta") == "caps"
            label.maxWidth = (pieces.textWidth * 0.6f).roundToInt().coerceAtLeast(dp(80f))
            when (layout) {
                StoryRowLayout.CHIP -> {
                    label.textSize = bylineSp * 0.92f
                    label.typeface = ReaderTextStyle.typeface(context, "bold")
                    label.setPaddingRelative((m.em * 0.7f).roundToInt(), dp(1f), (m.em * 0.7f).roundToInt(), dp(1f))
                    label.background = views.labelGround ?: GradientDrawable().apply { cornerRadius = dp(100f).toFloat() }.also { views.labelGround = it }
                    label.textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                }
                StoryRowLayout.TERMINAL -> {
                    label.textSize = bylineSp
                    label.typeface = monoBold
                    label.setPaddingRelative(0, 0, 0, 0)
                    label.background = null
                    // An address reads left to right in every language.
                    label.textDirection = View.TEXT_DIRECTION_LTR
                }
                else -> {
                    label.textSize = if (layout == StoryRowLayout.INBOX) bylineSp * 1.14f else bylineSp
                    label.typeface = siteTypeface
                    label.setPaddingRelative(0, 0, 0, 0)
                    label.background = null
                    label.textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                }
            }
        } else {
            views.label?.visibility = View.GONE
        }

        // The label over the title: Section's first tag, or Front Page's wordmark.
        val kickerText =
            when (layout) {
                StoryRowLayout.SECTION -> StoryRowFacts.kicker(pieces.tags, site)
                StoryRowLayout.FRONT -> site
                else -> null
            }
        if (kickerText != null) {
            val kicker = views.kicker ?: makeKicker(views)
            kicker.text = kickerText
            kicker.visibility = View.VISIBLE
            if (layout == StoryRowLayout.SECTION) {
                kicker.isAllCaps = true
                kicker.letterSpacing = 0.09f
                kicker.textSize = typography.feedSp * 0.74f
                kicker.typeface = ReaderTextStyle.typeface(context, "bold")
                val mark = views.kickerMark ?: GradientDrawable().also { views.kickerMark = it }
                mark.setBounds(0, 0, m.kickerMark, m.kickerMark)
                kicker.compoundDrawablePadding = (m.em * 0.5f).roundToInt()
                kicker.setCompoundDrawablesRelative(mark, null, null, null)
            } else {
                kicker.isAllCaps = false
                kicker.letterSpacing = 0f
                kicker.textSize = bylineSp * 1.05f
                kicker.typeface = ReaderTextStyle.typeface(context, "bold")
                kicker.setCompoundDrawablesRelative(null, null, null, null)
            }
        } else {
            views.kicker?.visibility = View.GONE
        }

        // Dateline's time in a column of its own.
        if (layout == StoryRowLayout.DATELINE && appearance.isOn("st_time")) {
            val lead = views.clockLead ?: makeClock(views)
            val rest = views.clockRest!!
            lead.text = facts.clockLead(pieces.timestamp, nowMillis)
            rest.text = facts.clockRest(pieces.timestamp, nowMillis)
            lead.textSize = bylineSp * 1.05f
            rest.textSize = bylineSp * 0.88f
            setWidth(lead, m.clockColumn)
            setWidth(rest, m.clockColumn)
            lead.visibility = View.VISIBLE
            rest.visibility = if (rest.text.isNullOrEmpty()) View.GONE else View.VISIBLE
        } else {
            views.clockLead?.visibility = View.GONE
            views.clockRest?.visibility = View.GONE
        }

        // Index's numeral is drawn by the row itself (StoryRowCanvas.kt).
        views.canvas.numeral = if (layout == StoryRowLayout.INDEX) StoryRowFacts.number(pieces.number) else null
        return labelText != null
    }

    /**
     * The site's icon on its own at the row's leading edge, for the adapter to load the icon into, or null when
     * the layout has none.
     */
    fun emblem(
        views: StoryRowViews,
        layout: StoryRowLayout,
        typography: StoryRowTypography,
        topMargin: Int,
    ): ImageView? {
        if (!layout.showsEmblem || !appearance.isOn("st_site")) {
            views.emblem?.visibility = View.GONE
            return null
        }
        val m = metricsFor(typography)
        val emblem = views.emblem ?: makeEmblem(views)
        val ground = views.emblemGround ?: GradientDrawable().also { views.emblemGround = it }
        val params = emblem.layoutParams as RelativeLayout.LayoutParams
        if (layout == StoryRowLayout.TIMELINE) {
            ground.shape = GradientDrawable.OVAL
            params.width = m.avatar
            params.height = m.avatar
            params.removeRule(RelativeLayout.CENTER_VERTICAL)
            params.addRule(RelativeLayout.ALIGN_PARENT_TOP)
            params.topMargin = topMargin
            params.marginStart = dp(10f)
            emblem.setPadding(m.avatarPad, m.avatarPad, m.avatarPad, m.avatarPad)
        } else {
            // Block: the icon on a white tile, in the middle of the block of the site's color.
            ground.shape = GradientDrawable.RECTANGLE
            ground.cornerRadius = dp(6f).toFloat()
            ground.setColor(StoryRowLayoutPalette.BLOCK_TILE)
            params.width = m.blockTile
            params.height = m.blockTile
            params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
            params.addRule(RelativeLayout.CENTER_VERTICAL)
            params.topMargin = 0
            params.marginStart = (m.blockWidth - m.blockTile) / 2
            emblem.setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
        }
        emblem.layoutParams = params
        emblem.background = ground
        emblem.visibility = View.VISIBLE
        return emblem
    }

    /**
     * The view a layout draws the story's image in when it is not at the side, shaped for the layout, or null
     * when the layout leaves the image at the side. The adapter loads the image into it and shows or hides it.
     */
    fun wideImage(
        views: StoryRowViews,
        layout: StoryRowLayout,
        typography: StoryRowTypography,
    ): StoryRowImageView? {
        if (layout.image == StoryRowImage.SIDE) {
            views.image?.visibility = View.GONE
            return null
        }
        val m = metricsFor(typography)
        val image = views.image ?: makeImage(views)
        val params = image.layoutParams as RelativeLayout.LayoutParams
        if (views.imageMode != layout.image) {
            views.imageMode = layout.image
            listOf(
                RelativeLayout.END_OF, RelativeLayout.START_OF, RelativeLayout.ALIGN_PARENT_START, RelativeLayout.ALIGN_PARENT_END,
                RelativeLayout.ALIGN_PARENT_TOP, RelativeLayout.ALIGN_PARENT_BOTTOM, RelativeLayout.BELOW,
            ).forEach(params::removeRule)
            when (layout.image) {
                StoryRowImage.BELOW -> {
                    params.addRule(RelativeLayout.END_OF, views.dotContainer.id)
                    params.addRule(RelativeLayout.START_OF, R.id.story_item_thumbnail_right)
                    params.marginEnd = dp(16f)
                }
                StoryRowImage.BEHIND -> {
                    params.addRule(RelativeLayout.ALIGN_PARENT_START)
                    params.addRule(RelativeLayout.ALIGN_PARENT_END)
                    params.addRule(RelativeLayout.ALIGN_PARENT_TOP)
                    params.addRule(RelativeLayout.ALIGN_PARENT_BOTTOM)
                    params.marginEnd = 0
                    params.topMargin = 0
                    params.bottomMargin = 0
                }
                else -> {
                    params.addRule(RelativeLayout.ALIGN_PARENT_START)
                    params.addRule(RelativeLayout.ALIGN_PARENT_END)
                    params.marginEnd = 0
                }
            }
            image.layoutParams = params
        }
        when (layout) {
            StoryRowLayout.TIMELINE -> shape(image, ratio = 2f, radius = 12f, maxWidth = m.belowMaxWidth)
            StoryRowLayout.FRONT -> shape(image, ratio = 16f / 7f, radius = 4f, maxWidth = m.belowMaxWidth)
            StoryRowLayout.BANNER -> shape(image, ratio = 16f / 6f, radius = 0f, maxHeight = m.bannerMaxHeight)
            else -> shape(image, ratio = 0f, radius = 0f)
        }
        // A Cover with no picture shows its site's color, so its image only steps out of sight.
        image.missingVisibility = if (layout.image == StoryRowImage.BEHIND) View.INVISIBLE else View.GONE
        return image
    }

    private fun shape(
        image: StoryRowImageView,
        ratio: Float,
        radius: Float,
        maxWidth: Int = Int.MAX_VALUE,
        maxHeight: Int = Int.MAX_VALUE,
    ) {
        image.aspectRatio = ratio
        image.cornerRadius = radius * density
        image.widthLimit = maxWidth
        image.heightLimit = maxHeight
    }

    // The row itself

    /**
     * Sets everything about the row that the layout decides and the story does not: its margins and corners,
     * what is drawn around its views, the room at its leading edge and the shape of its side image. Colors that
     * change when a story is read are [applyReadState]'s.
     */
    fun decorate(
        views: StoryRowViews,
        layout: StoryRowLayout,
        typography: StoryRowTypography,
        theme: ThemeValue,
        edge: Int,
    ) {
        val m = metricsFor(typography)
        val palette = colors(theme)
        val canvas = views.canvas
        val title = views.title
        canvas.clearDecor()
        canvas.titleView = title
        canvas.ruleStroke = dp(1f).toFloat()
        canvas.ruleColor = palette.ruleStrong

        // Room at the leading edge for what stands there, before the unread mark and the text.
        var start = dp(8f)
        when (layout) {
            StoryRowLayout.TIMELINE -> if (views.emblem?.visibility == View.VISIBLE) start = dp(10f) + m.avatar + dp(2f)
            StoryRowLayout.DATELINE -> {
                val clockWidth = if (views.clockLead?.visibility == View.VISIBLE) m.clockColumn else 0
                start = clockWidth + m.railGap
                canvas.railX = dp(8f) + clockWidth + m.railGap / 2f
                canvas.railColor = palette.ruleStrong
                canvas.beadRadius = m.beadRadius
            }
            StoryRowLayout.BLOCK -> {
                canvas.blockWidth = if (views.emblem?.visibility == View.VISIBLE) m.blockWidth else dp(5f)
                start = canvas.blockWidth + dp(4f)
            }
            StoryRowLayout.INDEX -> {
                start = dp(4f) + m.numeralColumn
                canvas.numeralEnd = (dp(4f) + m.numeralColumn).toFloat()
                canvas.numeralSize = m.numeralSize
            }
            StoryRowLayout.TERMINAL -> canvas.rule = StoryRowCanvas.Rule.DASHED
            StoryRowLayout.GAZETTE -> canvas.rule = StoryRowCanvas.Rule.DOUBLE
            StoryRowLayout.COVER -> {
                canvas.hasFade = true
                canvas.fadeOver = views.image
            }
            else -> Unit
        }
        val dotParams = views.dotContainer.layoutParams as RelativeLayout.LayoutParams
        if (dotParams.marginStart != start) {
            dotParams.marginStart = start
            views.dotContainer.layoutParams = dotParams
        }

        // Rows that rule themselves, or are blocks, drop the hairlines between rows.
        val hasHairlines =
            !layout.isBlock && layout != StoryRowLayout.QUIET && layout != StoryRowLayout.DATELINE &&
                layout != StoryRowLayout.TERMINAL && layout != StoryRowLayout.GAZETTE
        views.borderTop.visibility = if (hasHairlines) View.VISIBLE else View.GONE
        views.borderBottom.visibility = if (hasHairlines) View.VISIBLE else View.GONE

        // A block has room around it, round corners and a ground of its own.
        val row = views.row
        val rowParams = row.layoutParams as? ViewGroup.MarginLayoutParams
        val side = if (!layout.isBlock) 0 else if (layout == StoryRowLayout.CARD) dp(12f) else dp(10f)
        val gap = if (!layout.isBlock) 0 else if (layout == StoryRowLayout.TINTED || layout == StoryRowLayout.COVER) dp(4f) else dp(5f)
        if (rowParams != null && (rowParams.marginStart != side || rowParams.topMargin != gap)) {
            rowParams.marginStart = side
            rowParams.marginEnd = side
            rowParams.topMargin = gap
            rowParams.bottomMargin = gap
            row.layoutParams = rowParams
        }
        if (layout.isBlock) {
            val ground = views.blockGround ?: makeBlockGround(views)
            ground.cornerRadius = dp(if (layout == StoryRowLayout.TINTED) 10f else 12f).toFloat()
            when (layout) {
                StoryRowLayout.BANNER -> ground.setStroke(dp(1f), palette.ruleStrong)
                StoryRowLayout.CARD -> ground.setStroke(dp(1f), palette.cardEdge)
                else -> ground.setStroke(0, Color.TRANSPARENT)
            }
            if (views.blockPressed != palette.pressed) {
                views.blockPressed = palette.pressed
                views.blockRipple!!.setColor(ColorStateList.valueOf(palette.pressed))
            }
            if (row.background !== views.blockRipple) row.background = views.blockRipple
            row.outlineProvider = if (layout == StoryRowLayout.TINTED) blockOutline10 else blockOutline12
            row.clipToOutline = true
            // A shadow cannot be seen on a dark list, where the card's edge stands in for it.
            val isLight = theme != ThemeValue.DARK && theme != ThemeValue.BLACK
            row.elevation = if (layout == StoryRowLayout.CARD && isLight) dp(1.5f).toFloat() else 0f
        } else {
            if (row.clipToOutline) {
                row.outlineProvider = ViewOutlineProvider.BACKGROUND
                row.clipToOutline = false
            }
            if (row.elevation != 0f) row.elevation = 0f
        }

        // Cover's title stands at the foot of its picture.
        val coverHeight = if (layout == StoryRowLayout.COVER) m.coverHeight else 0
        if (canvas.minimumHeight != coverHeight) canvas.minimumHeight = coverHeight
        val titleFloor =
            if (layout == StoryRowLayout.COVER) {
                (coverHeight - edge * 2 - if (views.byline.visibility == View.VISIBLE) views.byline.lineHeight else 0).coerceAtLeast(0)
            } else {
                0
            }
        if (title.minHeight != titleFloor) title.minHeight = titleFloor
        val titleGravity = (if (layout == StoryRowLayout.COVER) Gravity.BOTTOM else Gravity.TOP) or Gravity.START
        if (title.gravity != titleGravity) title.gravity = titleGravity
        val dotParamsInner = views.dot.layoutParams as FrameLayout.LayoutParams
        val dotGravity = (if (layout == StoryRowLayout.COVER) Gravity.BOTTOM else Gravity.CENTER_VERTICAL) or Gravity.START
        if (dotParamsInner.gravity != dotGravity) {
            dotParamsInner.gravity = dotGravity
            dotParamsInner.bottomMargin = if (layout == StoryRowLayout.COVER) title.paddingBottom + title.lineHeight / 2 - dp(4.5f) else 0
            views.dot.layoutParams = dotParamsInner
        }
        if (layout == StoryRowLayout.COVER) {
            title.setShadowLayer(dp(8f).toFloat(), 0f, dp(1f).toFloat(), 0x66000000)
        } else if (title.shadowRadius != 0f) {
            title.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
        }

        // Front Page sets its headline tight.
        val tracking = if (layout == StoryRowLayout.FRONT) -0.02f else views.titleLetterSpacing
        if (title.letterSpacing != tracking) title.letterSpacing = tracking
        val leading = if (layout == StoryRowLayout.FRONT) views.titleLineSpacing * 0.94f else views.titleLineSpacing
        if (title.lineSpacingMultiplier != leading) title.setLineSpacing(title.lineSpacingExtra, leading)

        // The side image's corners.
        val radius =
            when (layout) {
                StoryRowLayout.READER -> dp(8f).toFloat()
                StoryRowLayout.SECTION -> dp(4f).toFloat()
                StoryRowLayout.CARD -> dp(9f).toFloat()
                else -> -1f
            }
        views.thumbLeft?.cornerRadius = radius
        views.thumbRight?.cornerRadius = radius
        canvas.invalidate()
    }

    /**
     * Colors everything a layout draws with the site's color or fades when a story is read. StoryViewAdapter.kt
     * calls it with the row's own title and byline colors each time it binds the row or its read state.
     */
    fun applyReadState(
        views: StoryRowViews,
        theme: ThemeValue,
        isRead: Boolean,
        titleColor: Int,
        bylineColor: Int,
        siteTypeface: Typeface?,
    ) {
        val layout = views.layout
        val palette = colors(theme)
        val site = views.siteColor
        val ink = if (isRead) bylineColor else palette.siteInk(site)
        val canvas = views.canvas

        views.label?.takeIf { it.visibility == View.VISIBLE }?.let { label ->
            when (layout) {
                StoryRowLayout.CHIP -> {
                    views.labelGround?.setColor(if (isRead) palette.chipRead(site) else StoryRowLayoutPalette.chip(site))
                    label.setTextColor(if (isRead) palette.siteInk(site) else StoryRowLayoutPalette.chipText(site))
                }
                StoryRowLayout.INBOX -> {
                    // Who it is from is as dark as the subject until the story is read, when it steps back.
                    label.setTextColor(if (isRead) bylineColor else titleColor)
                    label.typeface = if (isRead) ReaderTextStyle.typeface(context, "medium") else siteTypeface
                }
                else -> label.setTextColor(ink)
            }
        }
        views.kicker?.takeIf { it.visibility == View.VISIBLE }?.let { kicker ->
            kicker.setTextColor(ink)
            views.kickerMark?.let { mark ->
                mark.setColor(site)
                mark.alpha = if (isRead) 102 else 255
            }
        }
        views.clockLead?.takeIf { it.visibility == View.VISIBLE }?.setTextColor(titleColor)
        views.clockRest?.takeIf { it.visibility == View.VISIBLE }?.setTextColor(bylineColor)
        views.emblem?.takeIf { it.visibility == View.VISIBLE }?.let { emblem ->
            if (layout == StoryRowLayout.TIMELINE) {
                views.emblemGround?.setColor(palette.wash(site, StoryRowLayoutPalette.AVATAR_WASH))
                emblem.alpha = if (isRead) 0.6f else 1f
            } else {
                emblem.alpha = 1f
            }
        }

        canvas.blockColor = if (isRead) ReaderTextStyle.fade(site, 0.3f) else site
        canvas.beadColor = if (isRead) bylineColor else site
        canvas.numeralColor = ink

        if (layout.isBlock) {
            val ground = views.blockGround
            if (ground != null) {
                when (layout) {
                    StoryRowLayout.TINTED ->
                        ground.setColor(palette.wash(site, if (isRead) StoryRowLayoutPalette.TINT_READ else StoryRowLayoutPalette.TINT_UNREAD))
                    StoryRowLayout.COVER -> {
                        val ends = views.coverColors
                        ends[0] = StoryRowLayoutPalette.coverFallbackStart(site)
                        ends[1] = StoryRowLayoutPalette.coverFallbackEnd(site)
                        ground.orientation = GradientDrawable.Orientation.TL_BR
                        ground.colors = ends
                    }
                    StoryRowLayout.CARD -> ground.setColor(palette.cardPaper)
                    else -> ground.setColor(palette.paper)
                }
                // StoryRowLayoutStyle.kt fades a read Cover as a whole according to the selected st_read strength.
                val strength =
                    if (layout == StoryRowLayout.COVER) {
                        StoryRowStyle.readOpacity(
                            StoryRowLayoutPalette.COVER_READ_ALPHA,
                            isRead,
                            StoryRowStyle.readBlendFor(appearance.value("st_read")),
                        )
                    } else {
                        1f
                    }
                ground.alpha = (255 * strength).roundToInt()
                if (canvas.alpha != strength) canvas.alpha = strength
            }
        } else if (canvas.alpha != 1f) {
            canvas.alpha = 1f
        }
        canvas.invalidate()
    }

    // Making a layout's views, once for each row that needs them.

    private fun text(views: StoryRowViews): TextView =
        TextView(context).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = views.byline.includeFontPadding
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        }

    private fun makeLabel(views: StoryRowViews): TextView {
        val label = text(views)
        label.id = R.id.story_item_site_label
        label.minHeight = views.byline.minHeight
        label.gravity = Gravity.CENTER_VERTICAL
        views.canvas.addView(label, RelativeLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        views.label = label
        return label
    }

    private fun makeKicker(views: StoryRowViews): TextView {
        val kicker = text(views)
        kicker.id = R.id.story_item_kicker
        val params = RelativeLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        params.addRule(RelativeLayout.END_OF, views.dotContainer.id)
        params.addRule(RelativeLayout.START_OF, R.id.story_item_thumbnail_right)
        params.marginEnd = dp(8f)
        views.canvas.addView(kicker, params)
        views.kicker = kicker
        return kicker
    }

    private fun makeClock(views: StoryRowViews): TextView {
        val lead = text(views)
        lead.id = R.id.story_item_clock_lead
        lead.gravity = Gravity.END
        lead.typeface = ReaderTextStyle.typeface(context, "bold")
        val leadParams = RelativeLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        leadParams.addRule(RelativeLayout.ALIGN_PARENT_START)
        leadParams.addRule(RelativeLayout.ALIGN_TOP, views.title.id)
        leadParams.marginStart = dp(8f)
        views.canvas.addView(lead, leadParams)

        val rest = text(views)
        rest.id = R.id.story_item_clock_rest
        rest.gravity = Gravity.END
        rest.typeface = ReaderTextStyle.typeface(context, "regular")
        val restParams = RelativeLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        restParams.addRule(RelativeLayout.ALIGN_START, lead.id)
        restParams.addRule(RelativeLayout.BELOW, lead.id)
        views.canvas.addView(rest, restParams)
        views.clockLead = lead
        views.clockRest = rest
        return lead
    }

    /** The clock stands level with the title's first line, whose own padding the Spacing choice sets. */
    fun placeClock(views: StoryRowViews) {
        val lead = views.clockLead ?: return
        if (lead.visibility != View.VISIBLE) return
        val params = lead.layoutParams as RelativeLayout.LayoutParams
        val top = (views.title.paddingTop - dp(1f)).coerceAtLeast(0)
        if (params.topMargin != top) {
            params.topMargin = top
            lead.layoutParams = params
        }
    }

    private fun setWidth(
        view: View,
        width: Int,
    ) {
        val params = view.layoutParams
        if (params.width != width) {
            params.width = width
            view.layoutParams = params
        }
    }

    private fun makeEmblem(views: StoryRowViews): ImageView {
        val emblem = AppCompatImageView(context)
        emblem.id = R.id.story_item_emblem
        emblem.scaleType = ImageView.ScaleType.FIT_CENTER
        val params = RelativeLayout.LayoutParams(0, 0)
        params.addRule(RelativeLayout.ALIGN_PARENT_START)
        views.canvas.addView(emblem, params)
        views.emblem = emblem
        return emblem
    }

    private fun makeImage(views: StoryRowViews): StoryRowImageView {
        val image = StoryRowImageView(context)
        image.id = R.id.story_item_wide_image
        // First in the row, so Cover's picture is drawn behind the title and byline.
        views.canvas.addView(image, 0, RelativeLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT))
        views.image = image
        return image
    }

    private fun makeBlockGround(views: StoryRowViews): GradientDrawable {
        val ground = GradientDrawable()
        views.blockGround = ground
        views.blockRipple = RippleDrawable(ColorStateList.valueOf(Color.TRANSPARENT), ground, null)
        views.blockPressed = Color.TRANSPARENT
        return ground
    }
}
