package com.newsblur.fragment

import android.content.Context
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Rect
import android.graphics.Shader
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.ShapeDrawable
import android.icu.text.RelativeDateTimeFormatter
import android.text.format.DateFormat
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewOutlineProvider
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.core.view.AccessibilityDelegateCompat
import androidx.core.view.ViewCompat
import androidx.core.view.accessibility.AccessibilityNodeInfoCompat
import androidx.core.view.isVisible
import androidx.core.view.updateLayoutParams
import androidx.core.view.updatePadding
import com.google.android.material.imageview.ShapeableImageView
import com.google.android.material.shape.RelativeCornerSize
import com.newsblur.R
import com.newsblur.database.StoryCardChrome
import com.newsblur.databinding.FragmentReadingitemBinding
import com.newsblur.design.StoryCardPalette
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.util.BidiText
import com.newsblur.util.ImageLoader
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryHeaderDate
import com.newsblur.util.StoryHeaderFacts
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryHeaderLead
import com.newsblur.util.StoryHeaderSite
import com.newsblur.util.UIUtils
import com.newsblur.view.StoryHeaderGround
import com.newsblur.view.StoryLeadImageView
import com.newsblur.view.removeChildrenForReuse
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * ReadingStoryHeader.kt builds the top of a story page (fragment_readingitem.xml) in the Header layout chosen in
 * Style (ReaderAppearance.kt sd_header, util/StoryHeaderLayout.kt): Standard, or one of the nineteen layouts the
 * web draws in media/css/reader/story_detail/headers.css. A layout decides structure: where the site lives, what
 * the header sits on, how the byline is laid out, which form the date takes, and whether the reading time and
 * the lead image show. Size, weight, color, byline order and tag style stay with their own settings
 * (ReadingStoryStyle.kt), which each layout's preset sets to suit it.
 *
 * ReadingItemFragment.kt calls [apply] whenever it binds the header. Every call first puts each piece back the
 * way Standard has it, so moving from one layout to another never leaves something of the last one behind.
 * Colors that change with the theme come from design/StoryHeaderPalette.kt.
 */
class ReadingStoryHeader(
    private val binding: FragmentReadingitemBinding,
    private val appearance: ReaderAppearance,
    theme: ThemeValue,
    private val leadLoader: ImageLoader,
) {
    /** What one story gives its header. */
    class Story(
        /** The site's name, or null for a story that belongs to no site this reader follows. */
        val siteTitle: String?,
        /** The site's own color, or null when it has none. */
        val siteColor: Int?,
        val siteDomain: String,
        /** Draws the site's icon into a view, as the site bar's own icon is drawn. */
        val loadSiteIcon: (ImageView) -> Unit,
        /** The site bar above the story names the site, which it does in a list of many sites' stories. */
        val isSiteBarNamed: Boolean,
        /** The site bar's own two colors, bottom (site) and top (fade), optional border, and text preference. */
        val barColors: IntArray,
        val barText: Int,
        val barBorder: Int? = null,
        val prefersBlackBarText: Boolean = false,
        val storyTitle: String = "",
        val timestamp: Long,
        val longDate: String,
        val author: String?,
        val isAuthorTrained: Boolean,
        val firstTag: String?,
        /** Minutes to read, or null until the story's text has arrived. */
        val readingMinutes: Int?,
        val leadImages: List<String> = emptyList(),
    ) {
        val leadImage: String? get() = leadImages.firstOrNull()
    }

    private val context: Context = binding.root.context
    private val palette = StoryHeaderPalette.colors(context, theme)
    private val ownGround: Drawable? = binding.readingItemHeader.background
    private val coverShade = ShapeDrawable()

    private var applied: Story? = null
    private var appliedWide = false
    private var dossierGrid: LinearLayout? = null
    private var activeFeedBarSpec: StoryHeaderPalette.FeedBarSpec? = null
    private var lastScrollY: Int = 0
    private var isHeaderScrolled: Boolean = false
    private val curtainClipRect = Rect()

    /** Lead images that could not be had, so the story keeps its own copy of them. */
    private val failedLeads = mutableSetOf<String>()

    /** Pending ImageLoader requests per lead view, cancelled when a layout hides the view. */
    private val leadRequests = mutableMapOf<StoryLeadImageView, ImageLoader.PhotoToLoad>()

    /** Told when a lead image arrives or fails, so the story's page can leave its copy out or bring it back. */
    var onLeadChanged: (() -> Unit)? = null

    /** A tap on the lead image the header draws, with the image's address (ReadingItemFragment.kt opens it). */
    var onLeadTapped: ((View, String) -> Unit)? = null

    /** A long-press on the lead image the header draws, opening the viewer with actions and any enclosing link. */
    var onLeadLongPressed: ((View, String) -> Unit)? = null

    init {
        listOf(binding.readingItemLeadBehind, binding.readingItemLeadInside, binding.readingItemLeadBelow).forEach { view ->
            view.onLoaded = { loaded, sourceWidth, sourceHeight -> onLeadLoaded(view, loaded, sourceWidth, sourceHeight) }
        }
        // In fragment_readingitem.xml a longer title or failed image can leave the header's bounds unchanged.
        binding.readingItemHeader.addOnLayoutChangeListener { header, _, _, _, _, _, _, _, _ ->
            if (header.background === coverShade && header.height > 0) updateCoverShade(header.height)
        }
        // Keep On scroll curtain-reveal locked to real bounds after header or bar layout changes.
        binding.rowItemFeedHeader.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            if (applied != null && appearance.feedBarMode == "scroll") {
                updateFeedBarScroll(lastScrollY)
            }
        }
        // A header that becomes wide enough for Margin's column, or too narrow for it, is laid out again.
        binding.readingItemHeaderFrame.addOnLayoutChangeListener { _, left, _, right, _, oldLeft, _, oldRight, _ ->
            val story = applied
            if (story != null && right - left != oldRight - oldLeft && isWide() != appliedWide) {
                binding.readingItemHeaderFrame.post { if (applied === story) apply(story) }
            }
            if (story != null && appearance.feedBarMode == "scroll") {
                updateFeedBarScroll(lastScrollY)
            }
        }
    }

    val layout: StoryHeaderLayout
        get() = StoryHeaderLayout.effective(appearance.value("sd_header"), appearance.value("sd_variant"))

    val variant: String get() = appearance.value("sd_variant")

    val tint: String get() = appearance.value("sd_tint")

    private fun isOnDarkHeader(layout: StoryHeaderLayout): Boolean = palette.isDarkGround(layout, tint)

    /** The active hero candidate URL from [leadImages], skipping any that failed or were below 250x120. */
    fun activeLeadImage(leadImages: List<String>): String? =
        if (layout.lead == StoryHeaderLead.NONE) null else leadImages.firstOrNull { it !in failedLeads }

    /** Whether the header draws a lead image from [leadImages] itself, so the story should not show it a second time. */
    fun drawsLead(leadImages: List<String>): Boolean = activeLeadImage(leadImages) != null

    /** Whether the header draws [leadImage] itself, so the story should not show it a second time. */
    fun drawsLead(leadImage: String?): Boolean = layout.lead != StoryHeaderLead.NONE && leadImage != null && leadImage !in failedLeads

    fun textGround(siteColor: Int?): Int = palette.textGround(layout, siteColor ?: StoryHeaderPalette.SITE_FALLBACK, tint)

    /** The ink, fill and edge of a tag on this layout's ground, or null where a tag keeps its own (ReadingStoryStyle.kt). */
    fun tagTint(siteColor: Int?): StoryHeaderPalette.TagTint? {
        val site = siteColor ?: StoryHeaderPalette.SITE_FALLBACK
        return when {
            isOnDarkHeader(layout) ->
                StoryHeaderPalette.TagTint(
                    ReaderTextStyle.overlayTone(appearance.value("sd_gcolor")),
                    StoryHeaderPalette.overlayTagFill(textGround(site)),
                    StoryHeaderPalette.ON_DARK_TAG_LINE,
                )
            palette.usesLightTint(layout, tint) -> palette.tintedTag(site, appearance.value("sd_tags"))
            else -> null
        }
    }

    private fun dp(value: Int): Int = UIUtils.dp2px(context, value)

    private fun dpf(value: Float): Float = UIUtils.dp2px(context, value)

    private fun isWide(): Boolean {
        val width = binding.readingItemHeaderFrame.width.takeIf { it > 0 } ?: context.resources.displayMetrics.widthPixels
        return width >= dp(StoryHeaderLayout.WIDE_HEADER_DP)
    }

    fun apply(story: Story) {
        val layout = layout
        val isWide = isWide()
        applied = story
        appliedWide = isWide
        val site = story.siteColor ?: StoryHeaderPalette.SITE_FALLBACK
        val ink = ReaderTextStyle.originalColor(binding.readingItemTitle)
        val ground = textGround(site)
        val meta = StoryHeaderPalette.readable(ReaderTextStyle.originalColor(binding.readingItemDate), ground)
        val siteInk = palette.siteInk(site, ground)
        val hasSite = !story.siteTitle.isNullOrEmpty()
        val spacing = SpacingStyle.fromStored(appearance.value("sd_spacing"))
        val hasLead = drawsLead(story.leadImages)
        val isNarrowCard = binding.readingItemHeaderFrame.width in 1 until dp(NARROW_CARD_DP)
        val metrics = densityMetrics(layout, variant, spacing, isWide, hasLead, isNarrowCard)

        resetToStandard(story)
        val isDark = isOnDarkHeader(layout)
        val headerInk = if (isDark) StoryHeaderPalette.ON_DARK_TITLE else ink
        binding.readingItemTitle.setTextColor(textTone("sd_tcolor", layout, ground, ink))
        listOf(binding.readingStoryChanges, binding.readingHiddenText, binding.readingItemSavedTimestamp).forEach {
            val original = ReaderTextStyle.originalColor(it)
            it.setTextColor(if (isDark) StoryHeaderPalette.ON_DARK_META else StoryHeaderPalette.readable(original, ground))
        }
        styleSiteBar(layout, story, site)
        stylePreface(layout, story, hasSite, site, siteInk, headerInk, if (isDark) StoryHeaderPalette.ON_DARK_META else meta, isDark, metrics)
        styleByline(layout, story, hasSite, isWide, siteInk, ink, ground, isDark, metrics)
        styleGround(layout, story, isWide, site, headerInk, if (isDark) StoryHeaderPalette.ON_DARK_META else meta, isDark, metrics)
        styleLead(layout, story, isWide, metrics)
    }

    private fun textTone(
        key: String,
        layout: StoryHeaderLayout,
        ground: Int,
        ink: Int,
    ): Int {
        val choice = appearance.value(key)
        return if (isOnDarkHeader(layout)) ReaderTextStyle.overlayTone(choice) else StoryHeaderPalette.tone(choice, ground, ink)
    }

    // ---- Standard ----

    /** Every piece as fragment_readingitem.xml writes it, which is the Standard header. */
    private fun resetToStandard(story: Story) {
        val b = binding
        b.rowItemFeedHeader.visibility = View.VISIBLE
        b.rowItemFeedHeader.clipBounds = null
        b.rowItemFeedHeader.minimumHeight = dp(6)
        b.rowItemFeedHeader.gravity = Gravity.CENTER_VERTICAL
        b.rowItemFeedHeader.setPaddingRelative(dp(16), dp(4), dp(16), dp(4))
        b.rowItemFeedHeader.background = GradientDrawable(GradientDrawable.Orientation.BOTTOM_TOP, story.barColors)
        b.readingFeedTitle.textSize = 12f
        b.readingFeedTitle.isAllCaps = false
        b.readingFeedTitle.letterSpacing = 0f
        b.readingFeedTitle.background = null
        b.readingFeedTitle.setPadding(0, 0, 0, 0)
        b.readingFeedTitle.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
        b.readingFeedStoryTitle.visibility = View.GONE
        b.readingFeedDate.visibility = View.GONE
        b.readingFeedDate.background = null
        b.readingFeedDate.setPadding(0, 0, 0, 0)
        b.readingFeedDate.isAllCaps = false

        b.readingItemHeaderFrame.setPadding(0, 0, 0, 0)
        b.readingItemHeaderFrame.background = null
        b.readingItemHeaderFrame.elevation = 0f
        b.readingItemHeaderFrame.translationZ = 0f
        b.readingItemHeaderFrame.updateLayoutParams<LinearLayout.LayoutParams> {
            topMargin = 0
            bottomMargin = 0
        }
        // Restore normal header-above-lead order after Overlap / Split Hero photo-left.
        place(b.readingItemHeaderFrame, b.readingScrollContent, before = b.readingItemLeadBelow)
        place(b.readingItemLeadInside, b.readingItemHeader)
        b.readingItemLeadInside.updateLayoutParams<LinearLayout.LayoutParams> { marginStart = 0 }
        b.readingItemHeader.background = ownGround
        b.readingItemHeader.elevation = 0f
        b.readingItemHeader.clipToOutline = false
        b.readingItemHeader.outlineProvider = ViewOutlineProvider.BACKGROUND
        b.readingItemHeader.setPaddingRelative(dp(6), 0, 0, dp(8))
        b.readingItemHeader.minimumHeight = 0
        b.readingItemHeader.gravity = Gravity.TOP
        dossierGrid?.visibility = View.GONE

        // Margin's column borrows the site and the byline; they go back above and below the title.
        place(b.readingItemPreface, b.readingItemMain, before = b.readingItemTitleRow)
        place(b.readingItemByline, b.readingItemMain, before = b.readingStoryHeaderLinks)
        b.readingItemSide.visibility = View.GONE
        b.readingItemSide.background = null
        b.readingItemSide.setPadding(0, 0, 0, 0)
        b.readingItemSide.updateLayoutParams<LinearLayout.LayoutParams> {
            width = ViewGroup.LayoutParams.WRAP_CONTENT
            marginEnd = 0
            topMargin = 0
        }
        b.readingItemLeaf.visibility = View.GONE

        b.readingItemPreface.visibility = View.GONE
        b.readingItemPreface.background = null
        b.readingItemPreface.setPadding(0, 0, 0, 0)
        b.readingItemPreface.updateLayoutParams<LinearLayout.LayoutParams> {
            marginStart = dp(16)
            marginEnd = dp(16)
            bottomMargin = 0
        }
        b.readingItemSite.visibility = View.VISIBLE
        b.readingItemSite.gravity = Gravity.CENTER_VERTICAL
        b.readingItemSiteIcon.visibility = View.VISIBLE
        b.readingItemSiteIcon.background = null
        b.readingItemSiteIcon.setPadding(0, 0, 0, 0)
        b.readingItemBylineIcon.background = null
        b.readingItemBylineIcon.setPadding(0, 0, 0, 0)
        sizeIcon(b.readingItemSiteIcon, 16, isRound = false, gapAfter = 7)
        b.readingItemSiteName.gravity = Gravity.START
        b.readingItemSiteName.textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        b.readingItemSiteName.updateLayoutParams<LinearLayout.LayoutParams> {
            width = 0
            weight = 1f
        }
        b.readingItemSiteAgo.visibility = View.GONE
        b.readingItemKicker.visibility = View.GONE
        b.readingItemKicker.background = null
        b.readingItemKicker.setPadding(0, 0, 0, 0)
        b.readingItemKicker.updateLayoutParams<LinearLayout.LayoutParams> {
            width = ViewGroup.LayoutParams.MATCH_PARENT
        }

        b.readingItemTitle.gravity = Gravity.START
        b.readingItemTitle.textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        b.readingItemTitle.updateLayoutParams<ViewGroup.MarginLayoutParams> { topMargin = dp(10) }
        b.readingItemTitle.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
        b.readingItemTitleRow.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = 0 }
        b.readingItemTitleRule.visibility = View.GONE

        b.readingItemByline.visibility = View.VISIBLE
        b.readingItemByline.isCentered = false
        b.readingItemByline.background = null
        b.readingItemByline.setPadding(0, 0, 0, 0)
        b.readingItemByline.updateLayoutParams<LinearLayout.LayoutParams> {
            marginStart = dp(16)
            marginEnd = dp(16)
            topMargin = dp(8)
        }

        b.readingItemTags.background = null
        b.readingItemTags.setPadding(0, 0, 0, 0)
        b.readingItemTags.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(8) }
    }

    /** Puts [view] into [parent] just before [before], or at its end. A view already there is left alone. */
    private fun place(
        view: View,
        parent: ViewGroup,
        before: View? = null,
    ) {
        val index = parent.indexOfChild(view)
        val isPlaced = if (before == null) index == parent.childCount - 1 else index == parent.indexOfChild(before) - 1
        if (index >= 0 && isPlaced) return
        (view.parent as? ViewGroup)?.removeView(view)
        parent.addView(view, if (before == null) parent.childCount else parent.indexOfChild(before))
    }

    private fun sizeIcon(
        icon: ShapeableImageView,
        sizeDp: Int,
        isRound: Boolean,
        gapAfter: Int,
    ) {
        icon.updateLayoutParams<ViewGroup.MarginLayoutParams> {
            width = dp(sizeDp)
            height = dp(sizeDp)
            marginEnd = dp(gapAfter)
        }
        icon.shapeAppearanceModel = icon.shapeAppearanceModel.withCornerSize(RelativeCornerSize(if (isRound) 0.5f else 0.2f))
    }

    // ---- The site bar ----

    /** True when the Top river bar already names the site above a non-Standard header so the header deduplicates it. */
    private fun suppressesInlineSiteForTopBar(
        layout: StoryHeaderLayout,
        story: Story,
    ): Boolean =
        layout.site != StoryHeaderSite.BAR &&
            appearance.feedBarMode == "top" &&
            appearance.feedBarShowsSite &&
            story.isSiteBarNamed

    private fun barShowsDetails(
        story: Story,
        barMode: String,
    ): Boolean {
        if (barMode == "scroll") {
            return appearance.feedBarShowsSite || appearance.feedBarShowsIcon || appearance.feedBarShowsTitle || appearance.feedBarShowsDate
        }
        if (story.isSiteBarNamed) {
            return !story.siteTitle.isNullOrEmpty() || appearance.feedBarShowsTitle || appearance.feedBarShowsDate
        }
        return isHeaderScrolled && barMode == "top" && (appearance.feedBarShowsTitle || appearance.feedBarShowsDate)
    }

    private fun formattedBarDate(
        layout: StoryHeaderLayout,
        story: Story,
    ): String {
        val forms = dates(story)
        return when (layout) {
            StoryHeaderLayout.TERMINAL -> forms.sortable
            StoryHeaderLayout.READER, StoryHeaderLayout.LEDGER, StoryHeaderLayout.GAZETTE,
            StoryHeaderLayout.MARGIN, StoryHeaderLayout.DATELINE, StoryHeaderLayout.DOSSIER,
            StoryHeaderLayout.SPLITHERO,
            -> forms.short
            else -> story.longDate
        }
    }

    /**
     * Unified style-matched Feed bar across all 17 Story Detail presets and all 4 Android themes
     * (LIGHT, SEPIA, DARK, BLACK). Supports Top, On scroll (1:1 physical curtain-reveal), and Off.
     */
    private fun styleSiteBar(
        layout: StoryHeaderLayout,
        story: Story,
        site: Int,
    ) {
        val b = binding
        val barMode = appearance.feedBarMode
        val isStandard = layout.site == StoryHeaderSite.BAR
        val showBar = barMode != "off" || isStandard
        if (!showBar) {
            activeFeedBarSpec = null
            placeSiteBar(mode = "off")
            b.rowItemFeedHeader.visibility = View.GONE
            return
        }

        val fade = story.barColors.getOrNull(1)
        val spec =
            palette.feedBarSpec(
                layout = layout,
                variant = variant,
                colorIntensity = appearance.feedBarColor,
                barSize = appearance.feedBarSize,
                site = site,
                fade = fade,
                border = story.barBorder,
                prefersBlackRichText = story.prefersBlackBarText,
            )
        activeFeedBarSpec = spec
        placeSiteBar(mode = barMode)
        applyFeedBarContent(layout, story, spec, barMode)
        updateFeedBarScroll(binding.readingScrollview.scrollY)
    }

    private fun applyFeedBarContent(
        layout: StoryHeaderLayout,
        story: Story,
        spec: StoryHeaderPalette.FeedBarSpec,
        barMode: String,
    ) {
        val b = binding
        val bar = b.rowItemFeedHeader
        val details = barShowsDetails(story, barMode)

        if (!details) {
            bar.minimumHeight = dp(6)
            bar.setPaddingRelative(0, 0, 0, 0)
            bar.background = ColorDrawable(spec.slimStripColor)
            b.readingFeedIcon.visibility = View.GONE
            b.readingFeedTitle.visibility = View.GONE
            b.readingFeedStoryTitle.visibility = View.GONE
            b.readingFeedDate.visibility = View.GONE
            return
        }

        val leadingExtraDp =
            when (spec.leadingAccent) {
                StoryHeaderPalette.FeedBarLeadingAccent.BAR_3DP -> 6
                StoryHeaderPalette.FeedBarLeadingAccent.BAR_6DP -> 10
                StoryHeaderPalette.FeedBarLeadingAccent.INSET_PILL -> 20
                StoryHeaderPalette.FeedBarLeadingAccent.NONE -> 0
            }
        val topPadDp = spec.verticalPadDp + spec.topAccentDp.roundToInt()
        bar.minimumHeight = dp(spec.minHeightDp)
        bar.setPaddingRelative(dp(16 + leadingExtraDp), dp(topPadDp), dp(16), dp(spec.verticalPadDp))

        bar.background =
            ground {
                val grad = spec.gradientColors
                if (grad != null && grad.size >= 2) {
                    fillGradient = grad
                    isFillVertical = spec.isVerticalGradient
                } else {
                    fill = spec.backgroundColor
                }
                if (spec.topAccentDp > 0f) {
                    topWidth = dpf(spec.topAccentDp)
                    topColor = spec.siteAccentColor
                }
                when (spec.leadingAccent) {
                    StoryHeaderPalette.FeedBarLeadingAccent.BAR_3DP -> {
                        startWidth = dpf(3f)
                        startColor = spec.siteAccentColor
                    }
                    StoryHeaderPalette.FeedBarLeadingAccent.BAR_6DP -> {
                        startWidth = dpf(6f)
                        startColor = spec.siteAccentColor
                    }
                    StoryHeaderPalette.FeedBarLeadingAccent.INSET_PILL -> {
                        startWidth = dpf(5f)
                        startColor = spec.siteAccentColor
                        startInsetX = dpf(10f)
                        startInsetY = dpf(5f)
                        startCornerRadius = dpf(999f)
                    }
                    StoryHeaderPalette.FeedBarLeadingAccent.NONE -> Unit
                }
                when (spec.bottomRule) {
                    StoryHeaderPalette.FeedBarBottomRule.HAIRLINE -> {
                        bottomWidth = dpf(1f)
                        bottomColor = spec.ruleColor
                    }
                    StoryHeaderPalette.FeedBarBottomRule.THICK -> {
                        bottomWidth = dpf(1.5f)
                        bottomColor = spec.ruleColor
                    }
                    StoryHeaderPalette.FeedBarBottomRule.DOUBLE -> {
                        bottomWidth = dpf(3.5f)
                        bottomColor = androidx.core.graphics.ColorUtils.setAlphaComponent(spec.siteInk, 0x8C)
                        isBottomDouble = true
                    }
                    StoryHeaderPalette.FeedBarBottomRule.DASHED -> {
                        bottomWidth = dpf(1f)
                        bottomColor = spec.ruleColor
                        isBottomDashed = true
                    }
                    StoryHeaderPalette.FeedBarBottomRule.NONE -> Unit
                }
                isRtl = bar.layoutDirection == View.LAYOUT_DIRECTION_RTL
            }

        val showIcon = appearance.feedBarShowsIcon && !story.siteTitle.isNullOrEmpty()
        val showSite = appearance.feedBarShowsSite && !story.siteTitle.isNullOrEmpty() && (story.isSiteBarNamed || barMode == "scroll")
        val showStoryTitle =
            appearance.feedBarShowsTitle &&
                story.storyTitle.isNotBlank() &&
                (barMode == "scroll" || (barMode == "top" && isHeaderScrolled))
        val dateText = formattedBarDate(layout, story)
        val showDate = appearance.feedBarShowsDate && dateText.isNotBlank()

        bar.gravity = if (spec.centered && !showDate && !showStoryTitle) Gravity.CENTER else Gravity.CENTER_VERTICAL

        b.readingFeedIcon.isVisible = showIcon
        if (showIcon) {
            story.loadSiteIcon(b.readingFeedIcon)
            b.readingFeedIcon.updateLayoutParams<LinearLayout.LayoutParams> {
                width = dp(spec.iconSizeDp)
                height = dp(spec.iconSizeDp)
                marginEnd = if (showSite || showStoryTitle) dp(7) else 0
            }
            b.readingFeedIcon.shapeAppearanceModel =
                b.readingFeedIcon.shapeAppearanceModel.withCornerSize(RelativeCornerSize(spec.iconCornerFraction))
        }

        b.readingFeedTitle.isVisible = showSite
        if (showSite) {
            b.readingFeedTitle.text = story.siteTitle
            b.readingFeedTitle.textSize = spec.siteSizeSp
            b.readingFeedTitle.isAllCaps = spec.uppercaseSite
            b.readingFeedTitle.letterSpacing = if (spec.uppercaseSite) 0.06f else 0f
            b.readingFeedTitle.setTextColor(spec.siteInk)
            b.readingFeedTitle.typeface =
                when {
                    spec.isMonospace -> Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
                    spec.isSerifSite -> Typeface.create(Typeface.SERIF, Typeface.BOLD)
                    else -> ReaderTextStyle.typeface(context, "bold")
                }
            if (spec.textShadowColor != null) {
                b.readingFeedTitle.setShadowLayer(1f, 0f, 1f, spec.textShadowColor)
            } else {
                b.readingFeedTitle.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            }
            val pillBg = spec.pillSiteBackground
            if (pillBg != null) {
                b.readingFeedTitle.background = StoryCardChrome.roundedBox(pillBg, dpf(999f))
                b.readingFeedTitle.setPadding(dp(8), dp(2), dp(8), dp(2))
            } else {
                b.readingFeedTitle.background = null
                b.readingFeedTitle.setPadding(0, 0, 0, 0)
            }
            val containerW = (bar.width.takeIf { it > 0 } ?: context.resources.displayMetrics.widthPixels)
            b.readingFeedTitle.maxWidth = if (showStoryTitle) (containerW * 0.45f).roundToInt() else Int.MAX_VALUE
            b.readingFeedTitle.updateLayoutParams<LinearLayout.LayoutParams> {
                if (showStoryTitle || spec.centered) {
                    width = ViewGroup.LayoutParams.WRAP_CONTENT
                    weight = 0f
                } else {
                    width = 0
                    weight = 1f
                }
            }
        }

        b.readingFeedStoryTitle.isVisible = showStoryTitle
        if (showStoryTitle) {
            val prefix = if (showSite) "${spec.titleSeparator}  " else ""
            b.readingFeedStoryTitle.text = prefix + story.storyTitle
            b.readingFeedStoryTitle.textSize = spec.titleSizeSp
            b.readingFeedStoryTitle.setTextColor(spec.titleInk)
            b.readingFeedStoryTitle.typeface =
                when {
                    spec.isMonospace -> Typeface.MONOSPACE
                    spec.isSerifTitle && spec.isItalicTitle -> Typeface.create(Typeface.SERIF, Typeface.ITALIC)
                    spec.isSerifTitle -> Typeface.SERIF
                    else -> Typeface.DEFAULT
                }
            b.readingFeedStoryTitle.updateLayoutParams<LinearLayout.LayoutParams> {
                marginStart = if (showSite) dp(8) else 0
                width = 0
                weight = 1f
            }
        }

        b.readingFeedDate.isVisible = showDate
        if (showDate) {
            b.readingFeedDate.text = dateText
            b.readingFeedDate.textSize = spec.dateSizeSp
            b.readingFeedDate.isAllCaps = spec.dateStyle == StoryHeaderPalette.FeedBarDateStyle.UPPERCASE
            b.readingFeedDate.typeface = if (spec.isMonospace) Typeface.MONOSPACE else Typeface.DEFAULT
            StoryCardChrome.applyTabularNumbers(b.readingFeedDate)
            when (spec.dateStyle) {
                StoryHeaderPalette.FeedBarDateStyle.FILLED_PILL -> {
                    b.readingFeedDate.setTextColor(Color.WHITE)
                    b.readingFeedDate.background = StoryCardChrome.roundedBox(spec.siteAccentColor, dpf(4f))
                    b.readingFeedDate.setPadding(dp(7), dp(2), dp(7), dp(2))
                }
                StoryHeaderPalette.FeedBarDateStyle.OUTLINED_PILL -> {
                    b.readingFeedDate.setTextColor(spec.titleInk)
                    b.readingFeedDate.background = StoryCardChrome.roundedBox(Color.TRANSPARENT, dpf(4f), spec.ruleColor, dp(1))
                    b.readingFeedDate.setPadding(dp(7), dp(2), dp(7), dp(2))
                }
                else -> {
                    b.readingFeedDate.setTextColor(spec.titleInk)
                    b.readingFeedDate.background = null
                    b.readingFeedDate.setPadding(0, 0, 0, 0)
                }
            }
        }
    }

    /**
     * Syncs the Feed bar to [binding.readingScrollview]'s vertical scroll position:
     * - `On scroll`: 1:1 physical curtain-reveal via [View.setClipBounds] directly beneath the rising story header.
     * - `Top`: reveals optional Story title or expands single-feed strip once scrolled past the story header.
     */
    fun updateFeedBarScroll(scrollY: Int) {
        lastScrollY = scrollY
        val story = applied ?: return
        val spec = activeFeedBarSpec ?: return
        val barMode = appearance.feedBarMode
        val bar = binding.rowItemFeedHeader
        val headerBottomAtRest = binding.readingItemHeaderFrame.bottom.takeIf { it > 0 } ?: dp(140)

        if (barMode == "scroll") {
            val barH = bar.height.takeIf { it > 0 } ?: dp(spec.minHeightDp)
            val headerBottom = headerBottomAtRest - scrollY
            val coverY = headerBottom.coerceIn(0, barH)
            when {
                coverY >= barH -> {
                    bar.visibility = View.INVISIBLE
                    bar.clipBounds = null
                    bar.isClickable = false
                }
                coverY <= 0 -> {
                    bar.visibility = View.VISIBLE
                    bar.clipBounds = null
                    bar.isClickable = true
                }
                else -> {
                    bar.visibility = View.VISIBLE
                    curtainClipRect.set(0, coverY, bar.width.coerceAtLeast(1), barH)
                    bar.clipBounds = curtainClipRect
                    bar.isClickable = false
                }
            }
            return
        }

        bar.clipBounds = null
        if (barMode == "top") {
            val nowScrolled = scrollY >= (headerBottomAtRest - dp(2)).coerceAtLeast(1)
            if (nowScrolled != isHeaderScrolled) {
                isHeaderScrolled = nowScrolled
                applyFeedBarContent(layout, story, spec, barMode)
            }
        }
    }

    /**
     * Places [binding.rowItemFeedHeader] according to [mode]:
     * - `"top"`: pinned above [binding.readingScrollview] (scroll view sits `BELOW` it).
     * - `"scroll"`: overlaid at the top of [binding.readingContainer] (`bringToFront()`) while [binding.readingScrollview]
     *   spans full height so the bar uncovers 1:1 underneath the story header with zero layout jump.
     * - `"off"`: placed inside [binding.readingScrollContent] above [binding.readingItemHeaderFrame] so Standard scrolls away.
     */
    private fun placeSiteBar(mode: String) {
        val b = binding
        val bar = b.rowItemFeedHeader
        val inContainer = mode == "top" || mode == "scroll"
        val targetParent: ViewGroup = if (inContainer) b.readingContainer else b.readingScrollContent
        if (bar.parent !== targetParent) {
            (bar.parent as? ViewGroup)?.removeView(bar)
            val layoutParams =
                if (inContainer) {
                    RelativeLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                    ).apply {
                        addRule(RelativeLayout.ALIGN_PARENT_TOP)
                    }
                } else {
                    LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT,
                        ViewGroup.LayoutParams.WRAP_CONTENT,
                    )
                }
            val insertIndex =
                when (mode) {
                    "scroll" -> b.readingContainer.childCount
                    "top" -> b.readingContainer.indexOfChild(b.readingScrollview).coerceAtLeast(0)
                    else -> b.readingScrollContent.indexOfChild(b.readingItemHeaderFrame).coerceAtLeast(0)
                }
            targetParent.addView(bar, insertIndex, layoutParams)
        } else if (mode == "scroll") {
            bar.bringToFront()
        }
        b.readingScrollview.updateLayoutParams<RelativeLayout.LayoutParams> {
            if (mode == "top") {
                addRule(RelativeLayout.BELOW, R.id.row_item_feed_header)
            } else {
                removeRule(RelativeLayout.BELOW)
            }
        }
    }

    // ---- Above the title ----

    /** The site, or a section label, above the title. */
    private fun stylePreface(
        layout: StoryHeaderLayout,
        story: Story,
        hasSite: Boolean,
        site: Int,
        siteInk: Int,
        ink: Int,
        meta: Int,
        isDark: Boolean,
        metrics: HeaderDensityMetrics,
    ) {
        val b = binding
        val name = b.readingItemSiteName
        if (layout == StoryHeaderLayout.SECTION) {
            if (!appearance.isOn("sd_showtags")) return
            // The first tag is the section, or the site's name for a story with no tags.
            val label = story.firstTag ?: story.siteTitle ?: return
            b.readingItemPreface.visibility = View.VISIBLE
            b.readingItemSite.visibility = View.GONE
            b.readingItemKicker.visibility = View.VISIBLE
            b.readingItemKicker.text = label
            b.readingItemKicker.setTextColor(siteInk)
            val isPill = variant == "pill"
            if (isPill) {
                b.readingItemKicker.setCompoundDrawablesRelative(null, null, null, null)
                b.readingItemKicker.updateLayoutParams<LinearLayout.LayoutParams> {
                    width = ViewGroup.LayoutParams.WRAP_CONTENT
                }
                b.readingItemKicker.setPadding(dp(10), dp(4), dp(10), dp(4))
                val pillFill = if (isDark) StoryHeaderPalette.ON_DARK_TAG_FILL else palette.siteWash(site)
                val pillStroke = if (isDark) StoryHeaderPalette.ON_DARK_TAG_LINE else palette.siteRule(layout, site, tint)
                b.readingItemKicker.background = StoryCardChrome.roundedBox(pillFill, dpf(999f), pillStroke, dp(1))
            } else {
                val squareColor = if (isDark) siteInk else site
                val square = ColorDrawable(squareColor).apply { setBounds(0, 0, dp(9), dp(9)) }
                b.readingItemKicker.setCompoundDrawablesRelative(square, null, null, null)
            }
            b.readingItemPreface.updateLayoutParams<LinearLayout.LayoutParams> { bottomMargin = dp(metrics.prefaceBottomDp) }
            return
        }
        if (layout.site != StoryHeaderSite.ABOVE || !hasSite) return
        if (suppressesInlineSiteForTopBar(layout, story)) {
            if (layout == StoryHeaderLayout.GAZETTE) {
                // Keep Gazette's signature double/single top rule even when Top bar carries the site name.
                b.readingItemPreface.visibility = View.VISIBLE
                b.readingItemSite.visibility = View.GONE
                val singleRule = variant == "single-rule"
                b.readingItemPreface.background =
                    ground {
                        topWidth = dpf(if (singleRule) 2f else 4f)
                        topColor = ink
                        isTopDouble = !singleRule
                    }
                b.readingItemPreface.updatePadding(top = dp(4))
                b.readingItemPreface.updateLayoutParams<LinearLayout.LayoutParams> { bottomMargin = dp(8) }
            }
            return
        }
        b.readingItemPreface.visibility = View.VISIBLE
        name.text = story.siteTitle
        b.readingItemSiteIcon.isVisible = layout.showsSiteIcon
        if (layout.showsSiteIcon) {
            story.loadSiteIcon(b.readingItemSiteIcon)
            if (isDark && layout != StoryHeaderLayout.COVER) {
                // Keep a crisp white edge behind favicons on Dark tint so dark logos stay readable.
                b.readingItemSiteIcon.setBackgroundColor(Color.WHITE)
                b.readingItemSiteIcon.setPadding(dp(1), dp(1), dp(1), dp(1))
            }
        }

        // The site's name: in small capitals, or as the layout's own wordmark.
        var size = 12f
        var weight = "regular"
        var color = meta
        var tracking = 0f
        if (layout.isSiteCaps) {
            size = 11f
            weight = "bold"
            tracking = 0.1f
        }
        when (layout) {
            StoryHeaderLayout.EMBLEM -> {
                size = 13.5f
                weight = "bold"
                color = ink
                sizeIcon(b.readingItemSiteIcon, 30, isRound = true, gapAfter = 10)
            }
            StoryHeaderLayout.FRONT -> {
                size = 15f
                weight = "bold"
                color = siteInk
                tracking = -0.01f
                // The wordmark stands over a rule, with the story's age at the other end of it.
                b.readingItemSiteAgo.isVisible = appearance.isOn("sd_date")
                b.readingItemSiteAgo.text = dates(story).ago
                b.readingItemSiteAgo.setTextColor(meta)
                b.readingItemPreface.background =
                    ground {
                        bottomWidth = dpf(1f)
                        bottomColor = if (isDark) StoryHeaderPalette.ON_DARK_RULE else palette.rule
                    }
                b.readingItemPreface.updatePadding(bottom = dp(metrics.prefacePadBottomDp))
            }
            StoryHeaderLayout.COVER -> color = StoryHeaderPalette.ON_DARK_SITE
            StoryHeaderLayout.TINTED -> {
                size = 13f
                weight = "bold"
                color = siteInk
            }
            StoryHeaderLayout.POSTER -> {
                size = 13f
                weight = "bold"
                color = if (isDark) StoryHeaderPalette.ON_DARK_SITE else siteInk
            }
            StoryHeaderLayout.GAZETTE -> {
                size = 10.5f
                tracking = 0.2f
                color = ink
                val singleRule = variant == "single-rule"
                b.readingItemPreface.background =
                    ground {
                        topWidth = dpf(if (singleRule) 2f else 4f)
                        topColor = ink
                        isTopDouble = !singleRule
                    }
                b.readingItemPreface.updatePadding(top = dp(metrics.prefacePadTopDp))
            }
            StoryHeaderLayout.MARGIN -> {
                size = 12.5f
                weight = "bold"
                color = siteInk
            }
            StoryHeaderLayout.CARD -> {
                size = 12.5f
                weight = "bold"
            }
            StoryHeaderLayout.SPINE -> {
                color = siteInk
            }
            StoryHeaderLayout.LONGFORM -> {
                color = siteInk
                tracking = 0.16f
            }
            StoryHeaderLayout.NIGHT -> color = if (isDark) StoryHeaderPalette.readable(StoryHeaderPalette.nightSite(site), palette.night) else siteInk
            StoryHeaderLayout.DOSSIER -> {
                size = 10.5f
                weight = "bold"
                color = siteInk
                tracking = 0.14f
            }
            StoryHeaderLayout.SPLITHERO -> {
                size = 12f
                weight = "bold"
                color = siteInk
                tracking = 0.08f
            }
            StoryHeaderLayout.OVERLAP -> {
                size = 11.5f
                weight = "bold"
                color = siteInk
                tracking = 0.06f
            }
            else -> Unit
        }
        name.textSize = size
        name.typeface = ReaderTextStyle.typeface(context, weight)
        name.setTextColor(color)
        name.isAllCaps = layout.isSiteCaps
        name.letterSpacing = tracking
        b.readingItemPreface.updateLayoutParams<LinearLayout.LayoutParams> { bottomMargin = dp(metrics.prefaceBottomDp) }
    }

    // ---- The byline ----

    /**
     * The line under the title: the site when the layout puts it there, the date in the layout's form, the
     * author and the reading time, in the Byline order chosen in Style (date then author, author then date,
     * one above the other, or in small capitals) and in the byline's size, color and weight.
     */
    private fun styleByline(
        layout: StoryHeaderLayout,
        story: Story,
        hasSite: Boolean,
        isWide: Boolean,
        siteInk: Int,
        ink: Int,
        ground: Int,
        isDark: Boolean,
        metrics: HeaderDensityMetrics,
    ) {
        val b = binding
        val line = b.readingItemByline
        val date = b.readingItemDate
        val authors = b.readingItemAuthors
        val style = appearance.value("sd_meta")
        val isCaps = style == "caps"
        val isColumn = layout == StoryHeaderLayout.MARGIN && isWide
        val isAuthorLed = layout == StoryHeaderLayout.BYLINE

        val showDate = appearance.isOn("sd_date") && layout.dateInByline(story.isSiteBarNamed && appearance.feedBarShowsDate && appearance.feedBarMode != "scroll")
        val showAuthor = appearance.isOn("sd_author") && !story.author.isNullOrEmpty()
        val dedupSiteInTopBar = suppressesInlineSiteForTopBar(layout, story)
        val showSite = layout.site == StoryHeaderSite.BYLINE && hasSite && (!dedupSiteInTopBar || (isAuthorLed && !showAuthor))
        val showBylineIcon = layout.site == StoryHeaderSite.BYLINE && hasSite && layout.showsSiteIcon && (!dedupSiteInTopBar || isAuthorLed)
        val showReadTime = layout.showsReadTime && story.readingMinutes != null
        val authorFirst = showAuthor && (style == "author" || style == "stacked" || !showDate || isAuthorLed)

        val forms = dates(story)
        date.text =
            when (layout.date) {
                StoryHeaderDate.LONG -> story.longDate
                StoryHeaderDate.SHORT -> forms.short
                StoryHeaderDate.AGO -> forms.ago
                StoryHeaderDate.SORTABLE -> forms.sortable
                StoryHeaderDate.TIME -> forms.time
            }
        b.readingItemTime.text = forms.time
        authors.text = story.author?.let { BidiText.isolate(it) }.orEmpty()
        // Terminal names the site by its address; every other layout by its name.
        b.readingItemBylineSite.text =
            if (layout == StoryHeaderLayout.TERMINAL) BidiText.isolateLeftToRight(story.siteDomain.ifEmpty { story.siteTitle.orEmpty() }) else story.siteTitle
        story.readingMinutes?.let { minutes ->
            b.readingItemReadtime.text = context.resources.getQuantityString(R.plurals.story_header_min_read, minutes, minutes)
        }

        date.isVisible = showDate
        authors.isVisible = showAuthor
        b.readingItemBylineSite.isVisible = showSite
        b.readingItemBylineIcon.isVisible = showBylineIcon
        b.readingItemReadtime.isVisible = showReadTime
        // Margin's column has room to write the time on a line of its own under the date.
        b.readingItemTime.isVisible = isColumn && showDate
        if (b.readingItemBylineIcon.isVisible) {
            story.loadSiteIcon(b.readingItemBylineIcon)
            if (isDark && layout != StoryHeaderLayout.COVER) {
                b.readingItemBylineIcon.setBackgroundColor(Color.WHITE)
                b.readingItemBylineIcon.setPadding(dp(1), dp(1), dp(1), dp(1))
            }
        }

        // The order the pieces are written in. The site's icon leads its name.
        val sitePieces = listOf(b.readingItemBylineIcon, b.readingItemBylineSite)
        val datePieces = listOf(date, b.readingItemTime)
        val order =
            when {
                isAuthorLed -> listOf(b.readingItemBylineIcon, authors, b.readingItemBylineSite) + datePieces
                authorFirst -> listOf<View>(authors) + sitePieces + datePieces
                else -> sitePieces + datePieces + authors
            } + b.readingItemReadtime
        if ((0 until line.childCount).map(line::getChildAt) != order) {
            line.removeChildrenForReuse()
            order.forEach(line::addView)
        }

        // Size, case, weight and color, the same for every piece unless the layout sets one apart.
        val scale = ReaderTextStyle.scale(appearance.value("sd_msize"))
        val weight = appearance.value("sd_mweight")
        val base = (if (isCaps) 11f else if (isAuthorLed) 12.5f else 12f) * scale
        val tone = textTone("sd_mcolor", layout, ground, ink)
        val isMono = layout == StoryHeaderLayout.TERMINAL
        val texts = listOf(date, b.readingItemTime, authors, b.readingItemBylineSite, b.readingItemReadtime)
        texts.forEach { view ->
            view.isAllCaps = isCaps
            view.letterSpacing = if (isCaps) 0.08f else 0f
            view.textSize = base
            // The site and the reading time are written as the date is; the author keeps a typeface of its own.
            val own = ReaderTextStyle.originalTypeface(if (view === authors) authors else date)
            view.typeface =
                when {
                    isMono -> Typeface.MONOSPACE
                    weight == "regular" -> own
                    else -> ReaderTextStyle.typeface(context, weight)
                }
            // An author trained up or down keeps the green or red ReadingItemFragment.kt gave it.
            val trained = view === authors && story.isAuthorTrained
            view.setTextColor(if (trained) StoryHeaderPalette.readable(view.currentTextColor, ground) else tone)
        }
        // The pieces a layout sets apart: who wrote it, or where it is from, in the title's own ink.
        val strong = if (isMono) Typeface.create(Typeface.MONOSPACE, Typeface.BOLD) else ReaderTextStyle.typeface(context, "bold")
        val strongInk = if (isDark) StoryHeaderPalette.ON_DARK_TITLE else ink
        if (layout in AUTHOR_IN_INK && !story.isAuthorTrained) {
            authors.typeface = strong
            authors.setTextColor(strongInk)
        }
        when (layout) {
            StoryHeaderLayout.LEDGER, StoryHeaderLayout.SECTION, StoryHeaderLayout.DATELINE -> {
                b.readingItemBylineSite.typeface = strong
                b.readingItemBylineSite.setTextColor(strongInk)
            }
            StoryHeaderLayout.TERMINAL -> {
                b.readingItemBylineSite.typeface = strong
                b.readingItemBylineSite.setTextColor(siteInk)
            }
            else -> Unit
        }
        // Who wrote it comes first and largest. With no author the site's name takes that line.
        if (isAuthorLed) {
            val first = if (showAuthor) authors else b.readingItemBylineSite
            first.textSize = 14.5f * scale
            if (first !== authors || !story.isAuthorTrained) {
                first.typeface = strong
                first.setTextColor(strongInk)
            }
        }

        // How the pieces sit: on one line with a dot between them, or the layout's own arrangement.
        val plainGaps = layout in NO_DOTS || isColumn
        line.separator = if (plainGaps || style == "stacked") null else BULLET
        line.separatorPaint.set(date.paint)
        line.separatorPaint.color = tone
        line.separatorInset = dp(12)
        line.gap =
            when {
                isAuthorLed -> dp(12)
                layout == StoryHeaderLayout.TERMINAL -> dp(16)
                layout == StoryHeaderLayout.FRONT -> dp(14)
                else -> dp(12) + date.paint.measureText("$BULLET   ").toInt()
            }
        line.lineGap = dp(metrics.bylineLineGapDp)
        line.isStacked = style == "stacked" || isColumn
        line.isEndAligned = isColumn
        line.isCentered = layout == StoryHeaderLayout.QUIET && variant != "left-aligned"
        line.leading = null
        line.breakAfter = null
        // The icon stands close to its name, not a whole gap away from it.
        sizeIcon(b.readingItemBylineIcon, 14, isRound = false, gapAfter = 0)
        line.attached = if (b.readingItemBylineIcon.isVisible && !isAuthorLed) b.readingItemBylineIcon else null
        line.attachedGap = dp(6)
        if (isAuthorLed) {
            line.isStacked = false
            line.breakAfter = if (showAuthor) authors else b.readingItemBylineSite
            if (b.readingItemBylineIcon.isVisible) {
                sizeIcon(b.readingItemBylineIcon, 36, isRound = true, gapAfter = 0)
                line.leading = b.readingItemBylineIcon
                line.leadingGap = dp(12)
            }
        }
        line.requestLayout()
        line.invalidate()
    }

    // ---- What the header sits on ----

    /** In fragment_readingitem.xml the first line can start well above the middle of a Cover photo. */
    private fun updateCoverShade(height: Int) {
        val photo = binding.readingItemLeadBehind.isVisible
        val start = (binding.readingItemMain.top.toFloat() / height).coerceIn(0.01f, 0.5f)
        val site = applied?.siteColor ?: StoryHeaderPalette.SITE_FALLBACK
        val fades =
            when (tint) {
                "dark" -> {
                    val grad = StoryHeaderPalette.darkTintGradient(site)
                    intArrayOf(
                        androidx.core.graphics.ColorUtils.setAlphaComponent(grad[0], if (photo) 0x8C else 0x00),
                        androidx.core.graphics.ColorUtils.setAlphaComponent(grad[1], if (photo) 0xCC else 0x80),
                        androidx.core.graphics.ColorUtils.setAlphaComponent(grad[1], 0xEB),
                    )
                }
                "light" -> {
                    val grad = StoryHeaderPalette.darkTintGradient(site)
                    intArrayOf(
                        androidx.core.graphics.ColorUtils.setAlphaComponent(grad[0], if (photo) 0x38 else 0x00),
                        androidx.core.graphics.ColorUtils.blendARGB(if (photo) 0xAA000000.toInt() else 0x8C000000.toInt(), grad[1], 0.42f),
                        androidx.core.graphics.ColorUtils.blendARGB(0xD9000000.toInt(), grad[1], 0.42f),
                    )
                }
                else -> if (photo) StoryHeaderPalette.COVER_PHOTO_FADES else StoryHeaderPalette.COVER_FADES
            }
        coverShade.paint.shader =
            LinearGradient(
                0f,
                0f,
                0f,
                height.toFloat(),
                fades,
                if (photo) floatArrayOf(0f, start, 1f) else null,
                Shader.TileMode.CLAMP,
            )
        coverShade.invalidateSelf()
    }

    /** The header's ground, its rules, the room around it and where the title stands in it. */
    private fun styleGround(
        layout: StoryHeaderLayout,
        story: Story,
        isWide: Boolean,
        site: Int,
        ink: Int,
        meta: Int,
        isDark: Boolean,
        metrics: HeaderDensityMetrics,
    ) {
        val tintMode = tint
        val usesLightWash = palette.usesLightTint(layout, tintMode)
        val usesDarkGrad = layout != StoryHeaderLayout.COVER && tintMode == "dark"
        val headerRule = if (isDark) StoryHeaderPalette.ON_DARK_RULE else palette.rule
        val headerRuleStrong = if (isDark) StoryHeaderPalette.ON_DARK_RULE_STRONG else palette.ruleStrong
        val b = binding
        val header = b.readingItemHeader
        if (layout == StoryHeaderLayout.STANDARD) {
            when {
                usesDarkGrad -> {
                    header.background =
                        ground {
                            fillGradient = StoryHeaderPalette.darkTintGradient(site)
                            bottomWidth = dpf(1f)
                            bottomColor = headerRule
                        }
                }
                usesLightWash -> {
                    header.background =
                        ground {
                            fill = palette.siteWash(site)
                            bottomWidth = dpf(1f)
                            bottomColor = palette.rule
                        }
                }
            }
            b.readingItemTitle.updateLayoutParams<ViewGroup.MarginLayoutParams> { topMargin = dp(metrics.titleTopMarginDp) }
            b.readingItemByline.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.bylineTopDp) }
            b.readingItemTags.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.tagsTopDp) }
            header.setPaddingRelative(dp(6), dp(metrics.topDp), 0, dp(metrics.bottomDp))
            return
        }
        if (layout == StoryHeaderLayout.SECTION && story.firstTag != null && appearance.isOn("sd_showtags")) {
            // The first tag is written above the title as the section, so the row of tags leaves it out.
            val tags = b.readingItemTags
            tags.getChildAt(0)?.visibility = View.GONE
            tags.isVisible = (0 until tags.childCount).any { tags.getChildAt(it).isVisible }
        }
        val hasTags = b.readingItemTags.isVisible
        val hairline = dpf(1f)
        // The room above the title is the header's own, so the title gives up its Standard margin.
        var startPad = 6
        var groundBelow: StoryHeaderGround? = ground { bottomWidth = hairline; bottomColor = headerRule }
        b.readingItemTitle.updateLayoutParams<ViewGroup.MarginLayoutParams> { topMargin = dp(metrics.titleTopMarginDp) }
        b.readingItemTitleRow.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.titleRowTopMarginDp) }
        b.readingItemByline.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.bylineTopDp) }
        b.readingItemTags.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.tagsTopDp) }

        when (layout) {
            StoryHeaderLayout.EMBLEM -> {
                // A short rule closes the header, with air between it and the byline.
                groundBelow =
                    ground {
                        bottomWidth = dpf(2f)
                        bottomColor = headerRuleStrong
                        bottomLength = dpf(44f)
                        ruleInsetStart = dpf(22f)
                    }
            }
            StoryHeaderLayout.FRONT -> groundBelow = null
            StoryHeaderLayout.COVER -> {
                if (drawsLead(story.leadImages)) {
                    header.minimumHeight = dp(metrics.coverMinHeightDp)
                }
                header.gravity = Gravity.BOTTOM
                b.readingItemTitle.setShadowLayer(dpf(12f), 0f, dpf(1f), 0x59000000)
                // The title stands at the foot of the image under a dark fade (tinted on Light/Dark tint).
                val fallback =
                    if (tintMode == "dark") StoryHeaderPalette.darkTintGradient(site) else StoryHeaderPalette.coverFallback(site)
                b.readingItemHeaderFrame.background = GradientDrawable(GradientDrawable.Orientation.TL_BR, fallback)
                header.background = coverShade
                if (header.height > 0) updateCoverShade(header.height)
                groundBelow = null
            }
            StoryHeaderLayout.TINTED -> {
                val barOwnsTopRule = appearance.feedBarMode == "top"
                header.background =
                    ground {
                        if (usesDarkGrad) {
                            fillGradient = StoryHeaderPalette.darkTintGradient(site)
                        } else if (usesLightWash) {
                            fill = palette.siteWash(site)
                        }
                        if (!barOwnsTopRule) {
                            topWidth = dpf(if (variant == "strong-bar") 6f else 3f)
                            topColor = palette.siteRule(layout, site, tintMode)
                        }
                    }
                groundBelow = null
            }
            StoryHeaderLayout.POSTER -> {
                header.background =
                    when {
                        usesDarkGrad -> ground { fillGradient = StoryHeaderPalette.darkTintGradient(site) }
                        usesLightWash -> ground { fill = palette.siteWash(site) }
                        else -> ground { bottomWidth = hairline; bottomColor = palette.rule }
                    }
                groundBelow = null
            }
            StoryHeaderLayout.GAZETTE -> {
                groundBelow = null
                // The dateline sits between hairlines, and so do the tags under it.
                b.readingItemByline.background =
                    ground {
                        topWidth = hairline
                        topColor = ink
                        if (!hasTags) {
                            bottomWidth = hairline
                            bottomColor = ink
                        }
                    }
                b.readingItemByline.setPadding(0, dp(metrics.bylinePadTopDp), 0, if (hasTags) 0 else dp(metrics.bylinePadBottomDp))
                b.readingItemTags.background =
                    ground {
                        topWidth = hairline
                        topColor = ink
                        ruleInsetEnd = dpf(16f)
                    }
                b.readingItemTags.updatePadding(top = dp(metrics.tagsPadTopDp))
            }
            StoryHeaderLayout.MARGIN -> if (isWide) styleMarginColumn(showRule = variant != "no-rule", ruleColor = headerRuleStrong, metrics = metrics)
            StoryHeaderLayout.SECTION -> {
                groundBelow = null
                // A ruled footer: a hairline over the site, author and date, and a heavy rule under the tags.
                val closes = if (hasTags) b.readingItemTags else b.readingItemByline
                b.readingItemByline.background =
                    ground {
                        topWidth = hairline
                        topColor = headerRule
                        if (!hasTags) {
                            bottomWidth = dpf(2f)
                            bottomColor = ink
                        }
                    }
                b.readingItemByline.setPadding(0, dp(metrics.bylinePadTopDp), 0, if (hasTags) 0 else dp(metrics.bylinePadBottomDp))
                if (closes === b.readingItemTags) {
                    b.readingItemTags.background =
                        ground {
                            bottomWidth = dpf(2f)
                            bottomColor = ink
                            ruleInsetEnd = dpf(16f)
                        }
                    b.readingItemTags.updatePadding(bottom = dp(metrics.tagsPadBottomDp))
                }
            }
            StoryHeaderLayout.CARD -> {
                // A rounded card set in from the edges, respecting Customize -> Tint (No tint / Light / Dark gradient).
                b.readingItemHeaderFrame.setPadding(dp(16), dp(metrics.frameTopPadDp), dp(16), dp(metrics.frameBottomPadDp))
                header.background =
                    when {
                        usesDarkGrad ->
                            ground {
                                fillGradient = StoryHeaderPalette.darkTintGradient(site)
                                cornerRadius = dpf(14f)
                                borderWidth = dpf(1f)
                                borderColor = headerRule
                            }
                        usesLightWash -> StoryCardChrome.roundedBox(palette.siteWash(site), dpf(14f), palette.rule, dp(1))
                        else -> cardGround()
                    }
                groundBelow = null
            }
            StoryHeaderLayout.TERMINAL -> {
                if (variant == "boxed") {
                    b.readingItemHeaderFrame.setPadding(dp(14), dp(metrics.frameTopPadDp), dp(14), dp(metrics.frameBottomPadDp))
                    header.background =
                        ground {
                            if (usesDarkGrad) {
                                fillGradient = StoryHeaderPalette.darkTintGradient(site)
                            } else {
                                fill = if (usesLightWash) palette.siteWash(site) else palette.paper
                            }
                            cornerRadius = dpf(6f)
                            borderWidth = dpf(1f)
                            borderColor = headerRuleStrong
                            isBorderDashed = true
                        }
                    groundBelow = null
                } else {
                    groundBelow =
                        ground {
                            bottomWidth = hairline
                            bottomColor = headerRuleStrong
                            isBottomDashed = true
                        }
                }
            }
            StoryHeaderLayout.SPINE -> {
                val insetBar = variant == "inset"
                if (insetBar) startPad = 20
                // Full edge bar or rounded inset pill standing beside the header.
                groundBelow =
                    ground {
                        bottomWidth = hairline
                        bottomColor = headerRule
                        startWidth = dpf(if (insetBar) 5f else 6f)
                        startColor = palette.siteRule(layout, site, tintMode)
                        if (insetBar) {
                            startInsetX = dpf(10f)
                            startInsetY = dpf((12f * metrics.gapScale).coerceAtLeast(6f))
                            startCornerRadius = dpf(999f)
                        }
                    }
            }
            StoryHeaderLayout.BYLINE -> {
                // Who wrote it comes before the title.
                place(b.readingItemByline, b.readingItemMain, before = b.readingItemTitleRow)
            }
            StoryHeaderLayout.DATELINE -> {
                // The day as a small calendar leaf beside the title.
                val forms = dates(story)
                b.readingItemSide.isVisible = appearance.isOn("sd_date")
                b.readingItemSide.updateLayoutParams<LinearLayout.LayoutParams> { marginEnd = dp(10) }
                b.readingItemLeaf.visibility = View.VISIBLE
                val filledLeaf = variant == "filled-leaf"
                if (filledLeaf && !isDark) {
                    val fill = palette.siteRule(layout, site, tintMode)
                    val leafInk = StoryCardPalette.foregroundOn(fill)
                    b.readingItemLeaf.background = StoryCardChrome.roundedBox(fill, dpf(9f))
                    b.readingItemLeafMonth.setTextColor(leafInk)
                    b.readingItemLeafDay.setTextColor(leafInk)
                    b.readingItemLeafWeekday.setTextColor(leafInk)
                } else {
                    b.readingItemLeaf.background =
                        GradientDrawable().apply {
                            cornerRadius = dpf(9f)
                            if (isDark) {
                                setColor(if (filledLeaf) 0x38FFFFFF else 0x1EFFFFFF)
                                setStroke(dp(1), if (filledLeaf) 0x6BFFFFFF else StoryHeaderPalette.ON_DARK_RULE_STRONG)
                            } else {
                                setStroke(dp(1), headerRuleStrong)
                            }
                        }
                    b.readingItemLeafMonth.setTextColor(palette.siteInk(site, textGround(site)))
                    b.readingItemLeafDay.setTextColor(ink)
                    b.readingItemLeafWeekday.setTextColor(meta)
                }
                b.readingItemLeafMonth.text = forms.month
                b.readingItemLeafDay.text = forms.day
                b.readingItemLeafWeekday.text = forms.weekday
            }
            StoryHeaderLayout.QUIET -> {
                groundBelow = null
                if (variant != "left-aligned") {
                    b.readingItemTitle.gravity = Gravity.CENTER_HORIZONTAL
                    b.readingItemTitle.textAlignment = View.TEXT_ALIGNMENT_CENTER
                }
            }
            StoryHeaderLayout.LONGFORM -> {
                groundBelow = null
            }
            StoryHeaderLayout.NIGHT -> {
                header.background =
                    when {
                        usesDarkGrad -> ground { fillGradient = StoryHeaderPalette.nightAmbientGradient(palette.night, site) }
                        usesLightWash -> ground { fill = palette.siteWash(site) }
                        else -> ground { bottomWidth = hairline; bottomColor = palette.rule }
                    }
                groundBelow = null
                // A short rule of the site's color under the title.
                b.readingItemTitleRule.visibility = View.VISIBLE
                b.readingItemTitleRule.setBackgroundColor(palette.siteRule(layout, site, tintMode))
                b.readingItemTitleRule.updateLayoutParams<LinearLayout.LayoutParams> { topMargin = dp(metrics.titleRuleTopMarginDp) }
            }
            StoryHeaderLayout.DOSSIER -> {
                groundBelow = null
                b.readingItemByline.visibility = View.GONE
                bindDossierSpecBar(story, isWide, ink, meta, site, usesLightWash, isDark, metrics)
            }
            StoryHeaderLayout.SPLITHERO -> {
                groundBelow =
                    ground {
                        bottomWidth = hairline
                        bottomColor = if (usesLightWash) palette.siteRule(layout, site, tintMode) else headerRule
                    }
            }
            StoryHeaderLayout.OVERLAP -> {
                val hasLead = drawsLead(story.leadImages)
                val r = dpf(14f)
                b.readingItemHeaderFrame.setPadding(dp(14), dp(metrics.frameTopPadDp), dp(14), dp(metrics.frameBottomPadDp))
                if (hasLead) {
                    place(b.readingItemLeadBelow, b.readingScrollContent, before = b.readingItemHeaderFrame)
                    b.readingItemHeaderFrame.updateLayoutParams<LinearLayout.LayoutParams> {
                        topMargin = -dp(26)
                    }
                    b.readingItemHeaderFrame.translationZ = dpf(4f)
                    header.background =
                        when {
                            usesDarkGrad ->
                                ground {
                                    fillGradient = StoryHeaderPalette.darkTintGradient(site)
                                    cornerRadius = r
                                    borderWidth = dpf(1f)
                                    borderColor = StoryHeaderPalette.ON_DARK_RULE
                                }
                            usesLightWash -> StoryCardChrome.roundedBox(palette.siteWash(site), r, palette.rule, dp(1))
                            else -> StoryCardChrome.roundedBox(palette.panel, r, palette.rule, dp(1))
                        }
                } else {
                    header.background =
                        if (usesDarkGrad) {
                            ground {
                                fillGradient = StoryHeaderPalette.darkTintGradient(site)
                                cornerRadius = r
                                topWidth = dpf(3f)
                                topColor = palette.siteRule(layout, site, tintMode)
                                borderWidth = dpf(1f)
                                borderColor = StoryHeaderPalette.ON_DARK_RULE
                            }
                        } else {
                            val cardFill = if (usesLightWash) palette.siteWash(site) else palette.panel
                            StoryCardChrome.topAccentCardDrawable(context, cardFill, palette.rule, site, r)
                        }
                }
                StoryCardChrome.applyCardOutline(header, r)
                header.elevation = dpf(3f)
                groundBelow = null
            }
            else -> Unit
        }
        // Apply Customize -> Tint (Light wash or Dark gradient) to all paper-ground layouts cleanly.
        if (!layout.hasGround && !(layout == StoryHeaderLayout.TERMINAL && variant == "boxed")) {
            header.background =
                when {
                    usesDarkGrad -> (groundBelow ?: ground {}).apply { fillGradient = StoryHeaderPalette.darkTintGradient(site) }
                    usesLightWash -> (groundBelow ?: ground {}).apply { fill = palette.siteWash(site) }
                    else -> groundBelow
                }
        }
        (header.background as? StoryHeaderGround)?.isRtl = header.layoutDirection == View.LAYOUT_DIRECTION_RTL
        header.setPaddingRelative(dp(startPad), dp(metrics.topDp), 0, dp(metrics.bottomDp))
    }

    /**
     * Dossier: bordered 4-cell editorial metadata table (`SOURCE`, `AUTHOR`, `PUBLISHED`, `READ TIME`)
     * laid out in a single row on wide viewports or a crisp 2x2 grid (`grid-2x2` variant or narrow phones).
     */
    private fun bindDossierSpecBar(
        story: Story,
        isWide: Boolean,
        ink: Int,
        meta: Int,
        site: Int,
        usesWash: Boolean,
        isDark: Boolean,
        metrics: HeaderDensityMetrics,
    ) {
        val dedupSource = suppressesInlineSiteForTopBar(StoryHeaderLayout.DOSSIER, story)
        val cells = buildList {
            if (!dedupSource) {
                story.siteTitle?.takeIf { it.isNotBlank() }?.let { add("SOURCE" to it) }
            }
            if (appearance.isOn("sd_author")) {
                story.author?.takeIf { it.isNotBlank() }?.let { add("AUTHOR" to it) }
            }
            if (appearance.isOn("sd_date")) {
                add("PUBLISHED" to dates(story).short)
            }
            story.readingMinutes?.let { mins ->
                add("READ TIME" to context.resources.getQuantityString(R.plurals.story_header_min_read, mins, mins))
            }
        }
        if (cells.isEmpty()) {
            dossierGrid?.visibility = View.GONE
            return
        }
        val grid =
            dossierGrid ?: LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(16)
                        marginEnd = dp(16)
                        topMargin = dp(metrics.dossierGridTopDp)
                    }
                dossierGrid = this
            }
        grid.updateLayoutParams<LinearLayout.LayoutParams> {
            topMargin = dp(metrics.dossierGridTopDp)
        }
        place(grid, binding.readingItemMain, before = binding.readingStoryHeaderLinks)
        grid.visibility = View.VISIBLE
        grid.removeAllViews()
        val ruleColor = if (isDark) StoryHeaderPalette.ON_DARK_RULE_STRONG else palette.ruleStrong
        val gridBg =
            when {
                isDark -> 0x38000000
                usesWash ->
                    androidx.core.graphics.ColorUtils.blendARGB(
                        palette.paper,
                        androidx.core.graphics.ColorUtils.compositeColors(site, palette.paper),
                        0.16f,
                    )
                else -> palette.paper
            }
        grid.background = StoryCardChrome.roundedBox(gridBg, dpf(4f), ruleColor, dp(1))
        val use2x2 = variant == "grid-2x2" || (!isWide && cells.size > 2)
        val rows = if (use2x2) cells.chunked(2) else listOf(cells)
        val siteInk = palette.siteInk(site, textGround(site))
        rows.forEachIndexed { rowIndex, rowCells ->
            if (rowIndex > 0) {
                grid.addView(
                    View(context).apply {
                        layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1))
                        setBackgroundColor(ruleColor)
                    },
                )
            }
            val rowView =
                LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
            rowCells.forEachIndexed { colIndex, (label, value) ->
                if (colIndex > 0) {
                    rowView.addView(
                        View(context).apply {
                            layoutParams = LinearLayout.LayoutParams(dp(1), ViewGroup.LayoutParams.MATCH_PARENT)
                            setBackgroundColor(ruleColor)
                        },
                    )
                }
                val cell =
                    LinearLayout(context).apply {
                        orientation = LinearLayout.VERTICAL
                        setPadding(dp(10), dp(metrics.dossierCellPadTopDp), dp(10), dp(metrics.dossierCellPadBottomDp))
                        layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    }
                val labelView =
                    TextView(context).apply {
                        text = label
                        textSize = 9f
                        letterSpacing = 0.1f
                        typeface = ReaderTextStyle.typeface(context, "bold")
                        setTextColor(if (label == "SOURCE") siteInk else meta)
                        maxLines = 1
                        includeFontPadding = false
                    }
                val valueView =
                    TextView(context).apply {
                        text = value
                        textSize = 11.5f
                        typeface = ReaderTextStyle.typeface(context, "bold")
                        setTextColor(if (label == "SOURCE") siteInk else ink)
                        maxLines = 1
                        ellipsize = android.text.TextUtils.TruncateAt.END
                        includeFontPadding = false
                        StoryCardChrome.applyTabularNumbers(this)
                        layoutParams =
                            if (label == "SOURCE") {
                                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                            } else {
                                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                    topMargin = dp(2)
                                }
                            }
                    }
                cell.addView(labelView)
                if (label == "SOURCE") {
                    val sourceRow =
                        LinearLayout(context).apply {
                            orientation = LinearLayout.HORIZONTAL
                            gravity = Gravity.CENTER_VERTICAL
                            layoutParams =
                                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                                    topMargin = dp(2)
                                }
                        }
                    val iconView =
                        ShapeableImageView(context).apply {
                            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                            layoutParams =
                                LinearLayout.LayoutParams(dp(14), dp(14)).apply {
                                    marginEnd = dp(5)
                                }
                            shapeAppearanceModel = shapeAppearanceModel.withCornerSize(RelativeCornerSize(0.2f))
                            if (isDark) {
                                setBackgroundColor(Color.WHITE)
                                setPadding(dp(1), dp(1), dp(1), dp(1))
                            }
                        }
                    story.loadSiteIcon(iconView)
                    sourceRow.addView(iconView)
                    sourceRow.addView(valueView)
                    cell.addView(sourceRow)
                } else {
                    cell.addView(valueView)
                }
                rowView.addView(cell)
            }
            grid.addView(rowView)
        }
    }

    /**
     * The header's own panel with rounded corners, for Card. A hairline edges it, so the card still reads as one
     * on a theme whose panel is the color of the page.
     */
    private fun cardGround(): Drawable? {
        val panel = ownGround?.constantState?.newDrawable(context.resources)?.mutate()
        (panel as? GradientDrawable)?.apply {
            cornerRadius = dpf(14f)
            setStroke(dp(1), palette.rule)
        }
        return panel
    }

    /**
     * Margin on a wide header: the site, date, author and reading time stacked in a narrow column beside the
     * title, set against a rule. The tags stay under the title, where a row of them has room to wrap.
     */
    private fun styleMarginColumn(
        showRule: Boolean = true,
        ruleColor: Int = palette.ruleStrong,
        metrics: HeaderDensityMetrics,
    ) {
        val b = binding
        b.readingItemSide.visibility = View.VISIBLE
        b.readingItemSide.updateLayoutParams<LinearLayout.LayoutParams> {
            width = dp(MARGIN_COLUMN_DP)
            marginEnd = dp(14)
            topMargin = dp(2)
        }
        b.readingItemSide.background =
            if (showRule) {
                ground {
                    endWidth = dpf(1f)
                    endColor = ruleColor
                    isRtl = b.readingItemSide.layoutDirection == View.LAYOUT_DIRECTION_RTL
                }
            } else {
                null
            }
        b.readingItemSide.setPaddingRelative(0, 0, dp(20), 0)
        place(b.readingItemPreface, b.readingItemSide)
        place(b.readingItemByline, b.readingItemSide)
        b.readingItemPreface.updateLayoutParams<LinearLayout.LayoutParams> {
            marginStart = 0
            marginEnd = 0
            bottomMargin = 0
        }
        // The site's name ends against the rule, right-justified like the byline lines under it.
        b.readingItemSite.gravity = Gravity.CENTER_VERTICAL or Gravity.END
        b.readingItemSiteName.gravity = Gravity.END
        b.readingItemSiteName.textAlignment = View.TEXT_ALIGNMENT_VIEW_END
        b.readingItemSiteName.updateLayoutParams<LinearLayout.LayoutParams> {
            width = ViewGroup.LayoutParams.WRAP_CONTENT
            weight = 0f
        }
        b.readingItemByline.updateLayoutParams<LinearLayout.LayoutParams> {
            marginStart = 0
            marginEnd = 0
            topMargin = dp(metrics.bylineTopDp)
        }
    }

    private inline fun ground(build: StoryHeaderGround.() -> Unit): StoryHeaderGround = StoryHeaderGround().apply(build)

    // ---- The lead image ----

    /** The story's lead image where the layout draws it: behind the title, beside it, or under the header. */
    private fun styleLead(
        layout: StoryHeaderLayout,
        story: Story,
        isWide: Boolean,
        metrics: HeaderDensityMetrics,
    ) {
        val b = binding
        val views =
            mapOf(
                StoryHeaderLead.BEHIND to b.readingItemLeadBehind,
                StoryHeaderLead.INSIDE to b.readingItemLeadInside,
                StoryHeaderLead.BELOW to b.readingItemLeadBelow,
            )
        val url = activeLeadImage(story.leadImages)
        val activeLeadPlace =
            if (layout == StoryHeaderLayout.SPLITHERO && isWide) StoryHeaderLead.INSIDE else layout.lead
        views.forEach { (place, view) ->
            if (place != activeLeadPlace || url == null) {
                hideLeadView(view)
                return@forEach
            }
            when (layout) {
                StoryHeaderLayout.FRONT -> shapeLead(view, ratio = metrics.leadAspectRatio, radius = 0f, sideMargin = 0, bottomMargin = metrics.leadBottomMarginDp)
                StoryHeaderLayout.LONGFORM -> shapeLead(view, ratio = metrics.leadAspectRatio, radius = 12f, sideMargin = if (isWide) 28 else 16, bottomMargin = metrics.leadBottomMarginDp)
                StoryHeaderLayout.OVERLAP -> shapeLead(view, ratio = metrics.leadAspectRatio, radius = 0f, sideMargin = 0, bottomMargin = metrics.leadBottomMarginDp)
                StoryHeaderLayout.SPLITHERO ->
                    if (isWide) {
                        val photoLeft = variant == "photo-left"
                        if (photoLeft) {
                            place(view, b.readingItemHeader, before = b.readingItemMain)
                        } else {
                            place(view, b.readingItemHeader)
                        }
                        view.aspectRatio = 0f
                        view.cornerRadius = dpf(12f)
                        view.updateLayoutParams<LinearLayout.LayoutParams> {
                            width = dp(220)
                            height = dp(metrics.splitHeroWideHeightDp)
                            topMargin = 0
                            marginStart = dp(if (photoLeft) 16 else 0)
                            marginEnd = dp(if (photoLeft) 4 else 18)
                        }
                    } else {
                        if (variant == "photo-left") {
                            place(b.readingItemLeadBelow, b.readingScrollContent, before = b.readingItemHeaderFrame)
                        }
                        shapeLead(view, ratio = metrics.leadAspectRatio, radius = 12f, sideMargin = 16, bottomMargin = metrics.leadBottomMarginDp)
                    }
                StoryHeaderLayout.CARD -> {
                    view.aspectRatio = 0f
                    view.cornerRadius = dpf(10f)
                    view.updateLayoutParams<LinearLayout.LayoutParams> {
                        width = dp(metrics.cardThumbWidthDp)
                        height = dp(metrics.cardThumbHeightDp)
                        topMargin = 0
                        marginEnd = dp(18)
                    }
                }
                else -> Unit
            }
            view.visibility = View.VISIBLE
            bindLeadAccessibilityAndActions(view, url)
            if (view.getTag(R.id.story_header_lead_url) != url) {
                leadRequests.remove(view)?.cancel = true
                view.setTag(R.id.story_header_lead_url, url)
                view.setImageDrawable(null)
                leadLoader.displayImage(url, view, LEAD_MAX_PX, false)?.let { leadRequests[view] = it }
            }
        }
    }

    /** ReadingStoryHeader.kt cancels any pending lead image load so a view teardown or layout change cannot reveal it. */
    fun cancelLeads() {
        listOf(binding.readingItemLeadBehind, binding.readingItemLeadInside, binding.readingItemLeadBelow).forEach(::hideLeadView)
    }

    private fun hideLeadView(view: StoryLeadImageView) {
        leadRequests.remove(view)?.cancel = true
        leadLoader.cancel(view)
        view.setTag(R.id.story_header_lead_url, null)
        view.setImageDrawable(null)
        view.setOnClickListener(null)
        view.setOnLongClickListener(null)
        view.isClickable = false
        view.isLongClickable = false
        view.isFocusable = false
        view.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        view.contentDescription = null
        ViewCompat.setAccessibilityDelegate(view, null)
        view.visibility = View.GONE
    }

    // ReadingStoryHeader.kt exposes the visible header lead view to tap, long-press, and TalkBack because
    // reading.css hides the story's inline copy. In Cover the image lies behind title and byline siblings, so
    // taps they do not claim reach it while TalkBack traverses each node separately.
    private fun bindLeadAccessibilityAndActions(
        view: StoryLeadImageView,
        url: String,
    ) {
        val tap = onLeadTapped
        val longPress = onLeadLongPressed
        if (tap != null) {
            view.setOnClickListener { tap.invoke(view, url) }
        } else {
            view.setOnClickListener(null)
            view.isClickable = false
        }
        if (longPress != null) {
            view.setOnLongClickListener {
                longPress.invoke(view, url)
                true
            }
        } else {
            view.setOnLongClickListener(null)
            view.isLongClickable = false
        }
        val interactive = tap != null || longPress != null
        view.isFocusable = interactive
        view.importantForAccessibility =
            if (interactive) View.IMPORTANT_FOR_ACCESSIBILITY_YES else View.IMPORTANT_FOR_ACCESSIBILITY_NO
        view.contentDescription = if (interactive) context.getString(R.string.story_header_lead_image) else null
        if (!interactive) {
            ViewCompat.setAccessibilityDelegate(view, null)
            return
        }
        ViewCompat.setAccessibilityDelegate(
            view,
            object : AccessibilityDelegateCompat() {
                override fun onInitializeAccessibilityNodeInfo(
                    host: View,
                    info: AccessibilityNodeInfoCompat,
                ) {
                    super.onInitializeAccessibilityNodeInfo(host, info)
                    if (tap != null) {
                        info.addAction(
                            AccessibilityNodeInfoCompat.AccessibilityActionCompat(
                                AccessibilityNodeInfoCompat.ACTION_CLICK,
                                host.context.getString(R.string.story_header_open_lead_image),
                            ),
                        )
                    }
                    if (longPress != null) {
                        info.addAction(
                            AccessibilityNodeInfoCompat.AccessibilityActionCompat(
                                AccessibilityNodeInfoCompat.ACTION_LONG_CLICK,
                                host.context.getString(R.string.image_viewer_show_actions),
                            ),
                        )
                    }
                }
            },
        )
    }

    private fun shapeLead(
        view: StoryLeadImageView,
        ratio: Float,
        radius: Float,
        sideMargin: Int,
        bottomMargin: Int,
    ) {
        view.aspectRatio = ratio
        view.cornerRadius = dpf(radius)
        view.updateLayoutParams<ViewGroup.MarginLayoutParams> {
            marginStart = dp(sideMargin)
            marginEnd = dp(sideMargin)
            this.bottomMargin = dp(bottomMargin)
        }
    }

    private fun onLeadLoaded(
        view: StoryLeadImageView,
        loaded: Boolean,
        sourceWidth: Int,
        sourceHeight: Int,
    ) {
        val url = view.getTag(R.id.story_header_lead_url) as? String ?: return
        leadRequests.remove(view)
        if (loaded && StoryHeaderFacts.isQualifyingLeadSize(sourceWidth, sourceHeight)) return
        // The story keeps its own copy of an image the header could not draw or that is below 250x120.
        if (failedLeads.add(url)) {
            hideLeadView(view)
            val story = applied
            if (story != null) {
                apply(story)
            }
            onLeadChanged?.invoke()
        }
    }

    // ---- Dates ----

    /** The other ways a header writes a story's date, as the web's stories.js header_dates writes them. */
    private class Dates(
        val short: String,
        val ago: String,
        val sortable: String,
        val time: String,
        val month: String,
        val day: String,
        val weekday: String,
    )

    private var datesFor = 0L
    private var dates: Dates? = null

    private fun dates(story: Story): Dates {
        dates?.takeIf { datesFor == story.timestamp }?.let { return it }
        val locale = context.resources.configuration.locales[0]
        val date = Date(story.timestamp)

        // The language's own pattern for these fields, such as "Dec 5, 2026" in English and "5 déc. 2026" in French.
        fun written(skeleton: String): String = SimpleDateFormat(DateFormat.getBestDateTimePattern(locale, skeleton), locale).format(date)
        return Dates(
            short = written("yMMMd"),
            ago = ago(story.timestamp, locale),
            // A sortable date is the same digits in every language.
            sortable = SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(date),
            time = written(if (DateFormat.is24HourFormat(context)) "Hm" else "hm"),
            month = written("MMM"),
            day = written("d"),
            weekday = written("EEE"),
        ).also {
            dates = it
            datesFor = story.timestamp
        }
    }

    /** "3 hours ago", in the reader's language. A day ago is "yesterday" and no time at all is "now". */
    private fun ago(
        timestamp: Long,
        locale: Locale,
    ): String {
        val age = StoryHeaderFacts.age(timestamp, System.currentTimeMillis())
        val formatter = RelativeDateTimeFormatter.getInstance(locale)
        val isPast = age.count >= 0
        if (age.count == 0L) return formatter.format(RelativeDateTimeFormatter.Direction.PLAIN, RelativeDateTimeFormatter.AbsoluteUnit.NOW)
        if (age.unit == StoryHeaderFacts.Age.Unit.DAY && abs(age.count) == 1L) {
            val direction = if (isPast) RelativeDateTimeFormatter.Direction.LAST else RelativeDateTimeFormatter.Direction.NEXT
            return formatter.format(direction, RelativeDateTimeFormatter.AbsoluteUnit.DAY)
        }
        val unit =
            when (age.unit) {
                StoryHeaderFacts.Age.Unit.YEAR -> RelativeDateTimeFormatter.RelativeUnit.YEARS
                StoryHeaderFacts.Age.Unit.MONTH -> RelativeDateTimeFormatter.RelativeUnit.MONTHS
                StoryHeaderFacts.Age.Unit.DAY -> RelativeDateTimeFormatter.RelativeUnit.DAYS
                StoryHeaderFacts.Age.Unit.HOUR -> RelativeDateTimeFormatter.RelativeUnit.HOURS
                StoryHeaderFacts.Age.Unit.MINUTE -> RelativeDateTimeFormatter.RelativeUnit.MINUTES
            }
        val direction = if (isPast) RelativeDateTimeFormatter.Direction.LAST else RelativeDateTimeFormatter.Direction.NEXT
        return formatter.format(abs(age.count).toDouble(), direction, unit)
    }

    /** Pure dp/ratio density metrics applied by [apply] across all 23 header layouts (ReadingStoryHeader.kt). */
    internal data class HeaderDensityMetrics(
        val densityScale: Float,
        val gapScale: Float,
        val heroScale: Float,
        val topDp: Int,
        val bottomDp: Int,
        val titleTopMarginDp: Int,
        val frameTopPadDp: Int,
        val frameBottomPadDp: Int,
        val prefaceBottomDp: Int,
        val prefacePadTopDp: Int,
        val prefacePadBottomDp: Int,
        val titleRowTopMarginDp: Int,
        val titleRuleTopMarginDp: Int,
        val bylineTopDp: Int,
        val bylinePadTopDp: Int,
        val bylinePadBottomDp: Int,
        val bylineLineGapDp: Int,
        val tagsTopDp: Int,
        val tagsPadTopDp: Int,
        val tagsPadBottomDp: Int,
        val dossierGridTopDp: Int,
        val dossierCellPadTopDp: Int,
        val dossierCellPadBottomDp: Int,
        val coverMinHeightDp: Int,
        val leadAspectRatio: Float,
        val leadBottomMarginDp: Int,
        val splitHeroWideHeightDp: Int,
        val cardThumbWidthDp: Int,
        val cardThumbHeightDp: Int,
    )

    companion object {
        private const val DEFAULT_TOP_DP = 18

        /**
         * Computes strictly monotonic outer padding, inter-element gaps, and hero/photo sizing for any
         * [StoryHeaderLayout], [variant], and 5-step [SpacingStyle] (ReadingStoryHeader.kt).
         */
        internal fun densityMetrics(
            layout: StoryHeaderLayout,
            variant: String,
            spacing: SpacingStyle,
            isWide: Boolean,
            hasLead: Boolean,
            isNarrowCard: Boolean = !isWide,
        ): HeaderDensityMetrics {
            val densityScale = spacing.densityScale()
            val gapScale = spacing.headerGapScale()
            val heroScale = spacing.headerHeroScale()

            fun scaleGap(baseDp: Int): Int = if (baseDp == 0) 0 else (baseDp * gapScale).roundToInt().coerceAtLeast(1)

            val topDp: Int
            val bottomDp: Int
            val titleTopMarginDp: Int
            if (layout == StoryHeaderLayout.STANDARD) {
                topDp = 0
                titleTopMarginDp = (10f * densityScale).roundToInt().coerceAtLeast(4)
                bottomDp = (8f * densityScale).roundToInt().coerceAtLeast(3)
            } else {
                titleTopMarginDp = 0
                val baseTop =
                    when (layout) {
                        StoryHeaderLayout.READER, StoryHeaderLayout.EMBLEM -> 30
                        StoryHeaderLayout.COVER ->
                            if (hasLead) {
                                val isTall = variant == "tall"
                                if (isTall) (if (isWide) 110 else 80) else (if (isWide) 70 else 48)
                            } else {
                                DEFAULT_TOP_DP
                            }
                        StoryHeaderLayout.TINTED, StoryHeaderLayout.LEDGER, StoryHeaderLayout.BAND -> 16
                        StoryHeaderLayout.POSTER, StoryHeaderLayout.SPLITHERO -> 24
                        StoryHeaderLayout.TERMINAL -> 20
                        StoryHeaderLayout.QUIET -> 44
                        StoryHeaderLayout.LONGFORM -> 38
                        StoryHeaderLayout.NIGHT -> 26
                        StoryHeaderLayout.DOSSIER -> 22
                        else -> DEFAULT_TOP_DP
                    }
                val baseBottom =
                    when (layout) {
                        StoryHeaderLayout.EMBLEM, StoryHeaderLayout.POSTER, StoryHeaderLayout.LONGFORM, StoryHeaderLayout.NIGHT -> 24
                        StoryHeaderLayout.COVER, StoryHeaderLayout.CARD, StoryHeaderLayout.SPLITHERO, StoryHeaderLayout.OVERLAP -> 18
                        StoryHeaderLayout.GAZETTE, StoryHeaderLayout.SECTION, StoryHeaderLayout.QUIET -> 12
                        StoryHeaderLayout.TERMINAL, StoryHeaderLayout.DOSSIER -> 16
                        else -> 14
                    }
                val minTop =
                    when {
                        layout == StoryHeaderLayout.COVER && hasLead -> 24
                        layout == StoryHeaderLayout.OVERLAP -> 12
                        else -> 8
                    }
                topDp = (baseTop * densityScale).roundToInt().coerceAtLeast(minTop)
                bottomDp = (baseBottom * densityScale).roundToInt().coerceAtLeast(6)
            }

            val frameTopPadDp =
                when {
                    layout == StoryHeaderLayout.CARD -> scaleGap(16)
                    layout == StoryHeaderLayout.TERMINAL && variant == "boxed" -> scaleGap(14)
                    layout == StoryHeaderLayout.OVERLAP && !hasLead -> scaleGap(14)
                    else -> 0
                }
            val frameBottomPadDp =
                when {
                    layout == StoryHeaderLayout.TERMINAL && variant == "boxed" -> scaleGap(4)
                    layout == StoryHeaderLayout.OVERLAP -> scaleGap(4)
                    else -> 0
                }

            val basePrefaceBottom =
                when {
                    layout == StoryHeaderLayout.SECTION -> 10
                    layout == StoryHeaderLayout.MARGIN && isWide -> 0
                    layout.site != StoryHeaderSite.ABOVE -> 0
                    layout == StoryHeaderLayout.READER || layout == StoryHeaderLayout.POSTER -> 12
                    layout == StoryHeaderLayout.EMBLEM || layout == StoryHeaderLayout.FRONT -> 16
                    layout == StoryHeaderLayout.GAZETTE || layout == StoryHeaderLayout.LONGFORM -> 14
                    layout == StoryHeaderLayout.MARGIN || layout == StoryHeaderLayout.CARD ||
                        layout == StoryHeaderLayout.SPINE || layout == StoryHeaderLayout.OVERLAP -> 8
                    else -> 10
                }
            val prefaceBottomDp = scaleGap(basePrefaceBottom)
            val prefacePadTopDp = if (layout == StoryHeaderLayout.GAZETTE) scaleGap(14) else 0
            val prefacePadBottomDp = if (layout == StoryHeaderLayout.FRONT) scaleGap(12) else 0

            val titleRowTopMarginDp = if (layout == StoryHeaderLayout.BYLINE) scaleGap(18) else 0
            val titleRuleTopMarginDp = if (layout == StoryHeaderLayout.NIGHT) scaleGap(16) else 0

            val baseBylineTop =
                when (layout) {
                    StoryHeaderLayout.STANDARD -> 8
                    StoryHeaderLayout.GAZETTE, StoryHeaderLayout.SECTION, StoryHeaderLayout.LONGFORM -> 16
                    StoryHeaderLayout.LEDGER -> 7
                    StoryHeaderLayout.MARGIN -> if (isWide) 4 else 8
                    StoryHeaderLayout.TERMINAL -> 10
                    StoryHeaderLayout.BYLINE, StoryHeaderLayout.DOSSIER -> 0
                    StoryHeaderLayout.DATELINE -> 9
                    StoryHeaderLayout.QUIET -> 14
                    StoryHeaderLayout.SPLITHERO -> 12
                    else -> 8
                }
            val bylineTopDp = scaleGap(baseBylineTop)
            val bylinePadTopDp =
                when (layout) {
                    StoryHeaderLayout.GAZETTE -> scaleGap(7)
                    StoryHeaderLayout.SECTION -> scaleGap(10)
                    else -> 0
                }
            val bylinePadBottomDp = bylinePadTopDp
            val bylineLineGapDp = scaleGap(3)

            val tagsTopDp = scaleGap(if (layout == StoryHeaderLayout.GAZETTE) 7 else 8)
            val tagsPadTopDp = if (layout == StoryHeaderLayout.GAZETTE) scaleGap(8) else 0
            val tagsPadBottomDp = if (layout == StoryHeaderLayout.SECTION) scaleGap(10) else 0

            val dossierGridTopDp = if (layout == StoryHeaderLayout.DOSSIER) scaleGap(14) else 0
            val dossierCellPadTopDp = if (layout == StoryHeaderLayout.DOSSIER) scaleGap(7) else 0
            val dossierCellPadBottomDp = if (layout == StoryHeaderLayout.DOSSIER) scaleGap(8) else 0

            val coverMinHeightDp =
                if (layout == StoryHeaderLayout.COVER && hasLead) {
                    val isTall = variant == "tall"
                    val baseMinHeight = if (isTall) (if (isWide) 380 else 310) else (if (isWide) 300 else 240)
                    (baseMinHeight * heroScale).roundToInt()
                } else {
                    0
                }

            val leadAspectRatio =
                when {
                    !hasLead -> 0f
                    layout == StoryHeaderLayout.FRONT -> (16f / 7f) / heroScale
                    layout == StoryHeaderLayout.LONGFORM -> 2f / heroScale
                    layout == StoryHeaderLayout.OVERLAP -> (16f / 9f) / heroScale
                    layout == StoryHeaderLayout.SPLITHERO && !isWide -> (16f / 9.5f) / heroScale
                    else -> 0f
                }
            val leadBottomMarginDp =
                when {
                    !hasLead -> 0
                    layout == StoryHeaderLayout.LONGFORM -> scaleGap(8)
                    layout == StoryHeaderLayout.SPLITHERO && !isWide -> scaleGap(10)
                    else -> 0
                }
            val splitHeroWideHeightDp =
                if (layout == StoryHeaderLayout.SPLITHERO && isWide && hasLead) {
                    (164f * heroScale).roundToInt()
                } else {
                    0
                }
            val cardThumbWidthDp: Int
            val cardThumbHeightDp: Int
            if (layout == StoryHeaderLayout.CARD && hasLead) {
                val wideThumb = variant == "wide-thumb"
                val baseW = if (wideThumb) (if (isNarrowCard) 112 else 156) else (if (isNarrowCard) 84 else 112)
                val baseH = if (wideThumb) (if (isNarrowCard) 70 else 98) else (if (isNarrowCard) 84 else 112)
                cardThumbWidthDp = (baseW * heroScale).roundToInt()
                cardThumbHeightDp = (baseH * heroScale).roundToInt()
            } else {
                cardThumbWidthDp = 0
                cardThumbHeightDp = 0
            }

            return HeaderDensityMetrics(
                densityScale = densityScale,
                gapScale = gapScale,
                heroScale = heroScale,
                topDp = topDp,
                bottomDp = bottomDp,
                titleTopMarginDp = titleTopMarginDp,
                frameTopPadDp = frameTopPadDp,
                frameBottomPadDp = frameBottomPadDp,
                prefaceBottomDp = prefaceBottomDp,
                prefacePadTopDp = prefacePadTopDp,
                prefacePadBottomDp = prefacePadBottomDp,
                titleRowTopMarginDp = titleRowTopMarginDp,
                titleRuleTopMarginDp = titleRuleTopMarginDp,
                bylineTopDp = bylineTopDp,
                bylinePadTopDp = bylinePadTopDp,
                bylinePadBottomDp = bylinePadBottomDp,
                bylineLineGapDp = bylineLineGapDp,
                tagsTopDp = tagsTopDp,
                tagsPadTopDp = tagsPadTopDp,
                tagsPadBottomDp = tagsPadBottomDp,
                dossierGridTopDp = dossierGridTopDp,
                dossierCellPadTopDp = dossierCellPadTopDp,
                dossierCellPadBottomDp = dossierCellPadBottomDp,
                coverMinHeightDp = coverMinHeightDp,
                leadAspectRatio = leadAspectRatio,
                leadBottomMarginDp = leadBottomMarginDp,
                splitHeroWideHeightDp = splitHeroWideHeightDp,
                cardThumbWidthDp = cardThumbWidthDp,
                cardThumbHeightDp = cardThumbHeightDp,
            )
        }

        private const val MARGIN_COLUMN_DP = 150

        /** A header narrower than this gives Card a smaller square. */
        private const val NARROW_CARD_DP = 400

        /** The longest side a lead image is decoded at. */
        private const val LEAD_MAX_PX = 1600

        private const val BULLET = "•"

        /** Layouts that set the author's name in the title's ink and a heavier weight. */
        private val AUTHOR_IN_INK = setOf(StoryHeaderLayout.MARGIN, StoryHeaderLayout.BAND, StoryHeaderLayout.BYLINE)

        /** Layouts whose byline pieces stand apart by space alone, with no dot between them. */
        private val NO_DOTS = setOf(StoryHeaderLayout.FRONT, StoryHeaderLayout.TERMINAL, StoryHeaderLayout.BYLINE)
    }
}
