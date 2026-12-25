package com.newsblur.util

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.FeedListLayoutPalette
import com.newsblur.domain.Feed
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.view.FeedRowDecor
import kotlin.math.roundToInt

/**
 * FeedListLayoutStyle.kt draws the twelve feed list layouts of the Style screen (ReaderAppearance.kt fl_list,
 * FeedListLayout.kt), after the web's media/css/reader/feed_list_layouts.css. FeedListStyle.kt still sets how
 * large, dark and heavy the list's text is and what shape a count has; this changes where things sit and what a
 * site's own color does. FolderListAdapter.java calls it at the end of binding each row, after FeedListStyle.kt,
 * so every call sets every property a layout may have changed and recycled rows stay right.
 *
 * What a layout draws on a row (a card's edge, a guide line, a spine, a dot, a tile) is drawn by one
 * view/FeedRowDecor.kt kept on the row, and every other drawable a layout colors is kept on its view too, so
 * binding a row under a layout makes nothing new once the row has been through it.
 */
class FeedListLayoutStyle(
    private val context: Context,
    private val appearance: ReaderAppearance,
) {
    private val density = context.resources.displayMetrics.density
    private var layoutName: String? = null
    private var layout = FeedListLayout.STANDARD
    private var colorsTheme: ThemeValue? = null
    private lateinit var colors: FeedListLayoutPalette.Colors
    private val monoBold by lazy { Typeface.create(Typeface.MONOSPACE, Typeface.BOLD) }
    private val serifRegular by lazy { Typeface.SERIF }
    private val serifItalic by lazy { Typeface.create(Typeface.SERIF, Typeface.ITALIC) }
    private val serifBold by lazy { Typeface.create(Typeface.SERIF, Typeface.BOLD) }

    private fun dp(value: Float): Int = (value * density).roundToInt()

    /** The reader's Layout choice. Read from the preference each time, so a row is never bound under a stale one. */
    fun current(): FeedListLayout {
        val name = appearance.value("fl_list")
        if (name != layoutName) {
            layoutName = name
            layout = FeedListLayout.of(name)
        }
        return layout
    }

    fun colors(theme: ThemeValue): FeedListLayoutPalette.Colors {
        if (theme != colorsTheme) {
            colorsTheme = theme
            colors = FeedListLayoutPalette.colors(context, theme)
        }
        return colors
    }

    private fun mono(weight: String): Typeface = if (ReaderTextStyle.isHeavy(weight)) monoBold else Typeface.MONOSPACE

    private fun isRtl(view: View): Boolean = view.layoutDirection == View.LAYOUT_DIRECTION_RTL

    // The row's background

    /** The row's drawing layer, made once and cleared for this bind. The row's own background is kept inside it. */
    private fun decorFor(
        row: View,
        name: TextView,
    ): FeedRowDecor {
        (name.getTag(R.id.feed_list_layout_label_colors) as? ColorStateList)?.let {
            name.setTextColor(it)
            name.setTag(R.id.feed_list_layout_label_colors, null)
        }
        val decor =
            row.getTag(R.id.feed_list_layout_decor) as? FeedRowDecor ?: FeedRowDecor(row.background).also {
                row.setTag(R.id.feed_list_layout_background, row.background ?: NO_BACKGROUND)
                row.setTag(R.id.feed_list_layout_decor, it)
            }
        decor.clear()
        decor.isRtl = isRtl(row)
        decor.hairline = dp(1f).toFloat().coerceAtLeast(1f)
        return decor
    }

    /** Puts the layer on the row when the layout drew on it, and the row's own background back when it did not. */
    private fun show(
        row: View,
        decor: FeedRowDecor,
        isDrawn: Boolean,
    ) {
        if (isDrawn) {
            if (row.background !== decor) row.background = decor
            decor.invalidateSelf()
        } else {
            val own = row.getTag(R.id.feed_list_layout_background)
            if (row.background === decor) row.background = own as? Drawable
        }
    }

    private fun card(
        decor: FeedRowDecor,
        part: Int,
        palette: FeedListLayoutPalette.Colors,
        ink: Int,
    ) {
        decor.cardPart = part
        decor.isOnCardGround = part == FeedListLayout.CARD_NONE
        decor.cardInset = dp(8f).toFloat()
        decor.cardGap = dp(8f).toFloat()
        decor.cardRadius = dp(11f).toFloat()
        decor.cardPaper = palette.paper
        decor.cardGround = palette.ground
        decor.cardRule = palette.rule(ink)
        decor.pressedWash = palette.pressed
    }

    private fun guides(
        decor: FeedRowDecor,
        count: Int,
        palette: FeedListLayoutPalette.Colors,
        ink: Int,
    ) {
        decor.guideCount = count
        // The first line drops from the middle of a top folder's arrow, and each deeper one a level further in.
        decor.guideStart = dp(21.5f).toFloat()
        decor.guideStep = dp(INDENT).toFloat()
        decor.guideTick = dp(13f).toFloat()
        decor.guideColor = palette.rule(ink)
    }

    private fun highlight(
        row: View,
        name: TextView,
        decor: FeedRowDecor,
        palette: FeedListLayoutPalette.Colors,
        tinted: Boolean = true,
    ) {
        decor.highlight =
            if (tinted) {
                ReaderTextStyle.fade(palette.accent, if (palette.isDark) 0.24f else 0.16f)
            } else {
                palette.accent
            }
        decor.highlightInset = dp(8f).toFloat()
        decor.highlightRadius = dp(7f).toFloat()

        name.setTag(R.id.feed_list_layout_label_colors, name.textColors)
        decor.highlightText(name, if (tinted) palette.accent else Color.WHITE)
        if (appearance.value("fl_counts") != "plain") return
        val strength = FeedListStyle.countStrength(appearance)

        fun count(
            id: Int,
            tint: Int,
        ) {
            val view = row.findViewById<TextView>(id) ?: return
            decor.highlightText(view, if (tinted) tint else palette.highlightedCount(tint, strength))
        }
        val folder = name.id == R.id.row_foldername
        count(if (folder) R.id.row_foldersumneu else R.id.row_feedneutral, if (tinted) palette.accent else Color.WHITE)
        count(if (folder) R.id.row_foldersumpos else R.id.row_feedpositive, FeedListLayoutPalette.HIGHLIGHT_FOCUS)
        if (!folder) count(R.id.row_feedsaved, FeedListLayoutPalette.HIGHLIGHT_SAVED)
    }

    // Folders

    /**
     * A folder's own row. [depth] is how many folders it is inside, [cardPart] which part of a card it is under
     * Cards (FeedListLayout.CARD_*), and [folderName] the name the adapter has just written on it.
     */
    fun styleFolderRow(
        row: View,
        folderName: String,
        depth: Int,
        isExpanded: Boolean,
        cardPart: Int,
        theme: ThemeValue,
    ) {
        val layout = current()
        val palette = colors(theme)
        val name = row.findViewById<TextView>(R.id.row_foldername)
        val icon = row.findViewById<ImageView>(R.id.row_folder_icon)
        val ink = ReaderTextStyle.originalColor(name)
        val decor = decorFor(row, name)

        // Folder icon: controlled by fl_foldericons (on for every preset except Terminal).
        // When off, only Terminal draws its disclosure triangle; every other layout hides the icon.
        val showFolderIcon = appearance.isOn("fl_foldericons")
        val folderIconLayout = folderIconPresentation(layout, showFolderIcon)
        when (folderIconLayout.mode) {
            FolderIconMode.REAL_ICON -> {
                icon.visibility = View.VISIBLE
                icon.clearColorFilter()
                if (icon.rotation != 0f) icon.rotation = 0f
            }
            FolderIconMode.DISCLOSURE -> {
                icon.visibility = View.VISIBLE
                icon.setImageResource(R.drawable.ic_feed_list_disclosure)
                icon.setColorFilter(ReaderTextStyle.fade(ink, 0.6f))
                icon.rotation = if (isExpanded) 0f else if (isRtl(row)) 90f else -90f
            }
            FolderIconMode.HIDDEN -> {
                icon.visibility = View.GONE
                icon.clearColorFilter()
                if (icon.rotation != 0f) icon.rotation = 0f
            }
        }

        val iconParams = icon.layoutParams as RelativeLayout.LayoutParams
        val iconStart = dp(folderIconLayout.iconStartDp)
        val iconEnd = dp(folderIconLayout.iconEndDp)
        if (iconParams.marginStart != iconStart || iconParams.marginEnd != iconEnd) {
            iconParams.marginStart = iconStart
            iconParams.marginEnd = iconEnd
            icon.layoutParams = iconParams
        }

        val isLedger = layout == FeedListLayout.LEDGER
        val nameParams = name.layoutParams as RelativeLayout.LayoutParams
        val nameStart = dp(folderIconLayout.nameStartDp)
        if (nameParams.marginStart != nameStart) {
            nameParams.marginStart = nameStart
            name.layoutParams = nameParams
        }
        ledgerFolder(row, name, isLedger)

        if (layout == FeedListLayout.TERMINAL) {
            // A folder is a path.
            name.text = TextUtils.concat(folderName, "/")
            name.typeface = mono(appearance.value("fl_fweight"))
        } else if (layout == FeedListLayout.INDEX) {
            name.typeface = serifItalic
        }

        val variant = appearance.value("fl_variant")
        var start = dp(INDENT) * depth
        var top = 0
        var end = 0
        var isDrawn = false
        when (layout) {
            FeedListLayout.CARDS -> {
                card(decor, cardPart, palette, ink)
                if (variant == "outlined") {
                    decor.cardRule = ReaderTextStyle.fade(ink, 0.34f)
                }
                decor.hasCardDivider = cardPart == FeedListLayout.CARD_TOP && isExpanded
                start += dp(8f)
                end = dp(8f)
                if (cardPart == FeedListLayout.CARD_TOP || cardPart == FeedListLayout.CARD_ONLY) top = dp(8f)
                isDrawn = true
            }
            FeedListLayout.TREE ->
                if (depth > 0) {
                    guides(decor, depth, palette, ink)
                    decor.isGuideDotted = variant == "dotted"
                    isDrawn = true
                }
            FeedListLayout.INDEX -> {
                decor.hasIndexDoubleRule = true
                decor.indexRuleColor = ReaderTextStyle.fade(ink, 0.30f)
                top = dp(4f)
                isDrawn = true
            }
            FeedListLayout.SIDEBAR -> {
                highlight(row, name, decor, palette, tinted = variant == "tinted-pill")
                isDrawn = true
            }
            else -> Unit
        }
        if (row.paddingStart != start || row.paddingTop != top || row.paddingEnd != end) row.setPaddingRelative(start, top, end, 0)
        show(row, decor, isDrawn)
        adjustCounts(row, layout, palette, ink, R.id.row_foldersumneu, R.id.row_foldersumpos)
    }

    /** Ledger lines a closed folder's count up in the column before the names. */
    private fun ledgerFolder(
        row: View,
        name: TextView,
        isLedger: Boolean,
    ) {
        if ((row.getTag(R.id.feed_list_layout_applied) == true) == isLedger) return
        row.setTag(R.id.feed_list_layout_applied, isLedger)
        val sums = row.findViewById<LinearLayout>(R.id.row_foldersums)
        val sumsParams = sums.layoutParams as RelativeLayout.LayoutParams
        val nameParams = name.layoutParams as RelativeLayout.LayoutParams
        if (isLedger) {
            sumsParams.removeRule(RelativeLayout.START_OF)
            sumsParams.addRule(RelativeLayout.ALIGN_PARENT_START)
            sumsParams.width = dp(LEDGER_COLUMN)
            sumsParams.marginStart = dp(6f)
            nameParams.addRule(RelativeLayout.START_OF, R.id.row_folder_indicator)
            sums.gravity = Gravity.END
        } else {
            sumsParams.removeRule(RelativeLayout.ALIGN_PARENT_START)
            sumsParams.addRule(RelativeLayout.START_OF, R.id.row_folder_indicator)
            sumsParams.width = ViewGroup.LayoutParams.WRAP_CONTENT
            sumsParams.marginStart = 0
            nameParams.addRule(RelativeLayout.START_OF, R.id.row_foldersums)
            sums.gravity = Gravity.START
        }
        sums.layoutParams = sumsParams
        name.layoutParams = nameParams
    }

    // Sites

    /**
     * A site's row. [folderDepth] is how deep its folder is, or negative for a site outside any folder.
     * [hasUnread] says it has stories to read under the list's filter and [unreadCount] how many; [isCounted]
     * is false for a muted site, one being fetched, and the saved stories filter, whose rows show no unread
     * counts. [titlePadding] is the padding the Spacing choice gave the name above and below.
     */
    fun styleFeedRow(
        row: View,
        feed: Feed,
        folderDepth: Int,
        hasUnread: Boolean,
        unreadCount: Int,
        isCounted: Boolean,
        cardPart: Int,
        titlePadding: Int,
        theme: ThemeValue,
    ) {
        val layout = current()
        val palette = colors(theme)
        val name = row.findViewById<TextView>(R.id.row_feedname)
        val icon = row.findViewById<ImageView>(R.id.row_feedfavicon)
        val title = row.findViewById<View>(R.id.row_title)
        val ink = ReaderTextStyle.originalColor(name)
        val site = UIUtils.decodeColourValue(feed.faviconColor, palette.neutral)
        val showsIcon = appearance.isOn("fl_favicons")
        val decor = decorFor(row, name)
        val variant = appearance.value("fl_variant")
        var isDrawn = false

        // Where the row starts: under its folder's name, or a step in from it.
        var indent = if (folderDepth < 0) 0 else dp(INDENT) * (folderDepth + if (layout.hasFlushSites) 0 else 1)
        if (layout == FeedListLayout.SPINE) indent += dp(if (variant == "inset") 9f else 5f)
        if (layout == FeedListLayout.MAIL && variant != "unread-only") indent += dp(8f)
        // A site in a card stands inside the card's edge, and one outside any folder in line with the cards' sites.
        val inset =
            when (layout) {
                FeedListLayout.CARDS -> dp(if (folderDepth < 0) 6f else 8f)
                FeedListLayout.SHELF -> dp(8f)
                else -> 0
            }
        if (row.paddingStart != inset || row.paddingEnd != inset) row.setPaddingRelative(inset, 0, inset, 0)
        ledgerFeed(row, title, layout == FeedListLayout.LEDGER, indent)

        // The name.
        if (layout.graysReadSites && !hasUnread) {
            name.alpha = GRAY_SITE * ReaderTextStyle.strength(appearance.value("fl_scolor"), "dark")
        }
        if (layout == FeedListLayout.MAIL) {
            name.typeface =
                if (!hasUnread) {
                    ReaderTextStyle.originalTypeface(name)
                } else if (!ReaderTextStyle.isHeavy(appearance.value("fl_sweight"))) {
                    ReaderTextStyle.typeface(context, "bold")
                } else {
                    name.typeface
                }
        }
        if (layout == FeedListLayout.TERMINAL) name.typeface = mono(appearance.value("fl_sweight"))
        if (layout == FeedListLayout.INDEX) {
            name.typeface = if (ReaderTextStyle.isHeavy(appearance.value("fl_sweight"))) serifBold else serifRegular
        }
        if (layout == FeedListLayout.SHELF) {
            val extraY = dp(if (variant == "compact-3") 3f else 6f)
            name.setPaddingRelative(name.paddingStart, titlePadding + extraY, name.paddingEnd, titlePadding + extraY)
        }

        // The icon: on a tile of the site's color, or a dot/ring of it in the icon's place.
        val isLarge = layout == FeedListLayout.LARGE
        val iconParams = icon.layoutParams as FrameLayout.LayoutParams
        val iconStart = dp(if (isLarge) 14f else 12f)
        if (iconParams.marginStart != iconStart) {
            iconParams.marginStart = iconStart
            icon.layoutParams = iconParams
        }
        val nameParams = name.layoutParams as FrameLayout.LayoutParams
        if (isLarge && showsIcon && nameParams.marginStart != dp(LARGE_NAME_START)) {
            nameParams.marginStart = dp(LARGE_NAME_START)
            name.layoutParams = nameParams
        }
        val rowStart = inset + indent
        if (isLarge && showsIcon) {
            decor.tileSize = dp(31f).toFloat()
            decor.tileRadius = dp(7f).toFloat()
            decor.tileCenter = rowStart + iconStart + dp(9.5f).toFloat()
            decor.tileColor =
                if (variant == "solid-icons") {
                    palette.siteMark(site)
                } else {
                    ReaderTextStyle.fade(palette.siteMark(site), FeedListLayoutPalette.TILE_WASH)
                }
            isDrawn = true
        }
        if (layout == FeedListLayout.COLORDOTS && showsIcon) {
            icon.visibility = View.INVISIBLE
            decor.dotRadius = dp(4.5f).toFloat()
            decor.dotCenter = rowStart + iconStart + dp(9.5f).toFloat()
            decor.dotColor = if (feed.fetchPending) ReaderTextStyle.fade(palette.siteMark(site), 0.5f) else palette.siteMark(site)
            decor.isDotRing = variant == "rings"
            isDrawn = true
        }
        unreadLine(row, name, isLarge, feed, isCounted, hasUnread, unreadCount, titlePadding, palette, site, ink)

        when (layout) {
            FeedListLayout.MAIL -> {
                if (hasUnread && variant != "unread-only") {
                    decor.mailDotColor = palette.accent
                    decor.mailDotCenter = (rowStart - dp(1f)).coerceAtLeast(dp(8f)).toFloat()
                    decor.mailDotRadius = dp(3.5f).toFloat()
                }
                decor.mailRuleColor = palette.rule(ink)
                isDrawn = true
            }
            FeedListLayout.INDEX -> {
                decor.hasIndexLeader = true
                decor.indexLeaderStart = (rowStart + dp(if (showsIcon) 140f else 118f)).toFloat()
                decor.indexLeaderEnd = (row.width.takeIf { it > 0 } ?: dp(280f)) - dp(44f).toFloat()
                decor.indexRuleColor = ReaderTextStyle.fade(ink, 0.25f)
                isDrawn = true
            }
            FeedListLayout.CARDS -> {
                card(decor, if (folderDepth < 0) FeedListLayout.CARD_NONE else cardPart, palette, ink)
                if (variant == "outlined") {
                    decor.cardRule = ReaderTextStyle.fade(ink, 0.34f)
                }
                isDrawn = true
            }
            FeedListLayout.SHELF -> {
                decor.isShelfTile = true
                decor.shelfFill = palette.paper
                decor.shelfBorder = palette.rule(ink)
                decor.shelfRadius = dp(10f).toFloat()
                decor.shelfInsetX = dp(8f).toFloat()
                decor.shelfInsetY = dp(if (variant == "compact-3") 2f else 3.5f).toFloat()
                decor.pressedWash = palette.pressed
                isDrawn = true
            }
            FeedListLayout.TREE ->
                if (folderDepth >= 0) {
                    guides(decor, folderDepth + 1, palette, ink)
                    decor.isGuideDotted = variant == "dotted"
                    isDrawn = true
                }
            FeedListLayout.SPINE -> {
                decor.spineWidth = dp(if (variant == "inset") 3.5f else 3f).toFloat()
                decor.spineInset = dp(if (variant == "inset") 6f else 3f).toFloat()
                decor.spineStartOffset = dp(if (variant == "inset") 4f else 0f).toFloat()
                val mark = palette.siteMark(site)
                decor.spineColor = if (hasUnread) mark else ReaderTextStyle.fade(mark, FeedListLayoutPalette.SPINE_READ_ALPHA)
                isDrawn = true
            }
            FeedListLayout.METER -> {
                val fraction =
                    if (isCounted && unreadCount > 0) {
                        (kotlin.math.ln(1.0 + unreadCount.toDouble()) / kotlin.math.ln(60.0)).toFloat().coerceIn(0.08f, 1f)
                    } else {
                        0f
                    }
                if (fraction > 0f) {
                    val mark = palette.siteMark(site)
                    decor.meterFraction = fraction
                    decor.isMeterUnderline = variant == "underline"
                    decor.meterColor =
                        if (variant == "underline") {
                            ReaderTextStyle.fade(mark, 0.72f)
                        } else {
                            ReaderTextStyle.fade(mark, if (palette.isDark) 0.18f else 0.13f)
                        }
                    isDrawn = true
                }
            }
            FeedListLayout.SIDEBAR -> {
                highlight(row, name, decor, palette, tinted = variant == "tinted-pill")
                isDrawn = true
            }
            else -> Unit
        }
        show(row, decor, isDrawn)

        val neutral = row.findViewById<TextView>(R.id.row_feedneutral)
        val positive = row.findViewById<TextView>(R.id.row_feedpositive)
        adjustCounts(row, layout, palette, ink, R.id.row_feedneutral, R.id.row_feedpositive)
        adjustCount(row.findViewById(R.id.row_feedsaved), layout, palette, ink, isFocus = false, isSaved = true)
        if (layout == FeedListLayout.LEDGER && isCounted) ledgerCounts(neutral, positive, ink)
        if (layout == FeedListLayout.TINTCOUNTS) tintCounts(neutral, positive, palette, site, ink)
    }

    /** Ledger puts a site's count in a column before its name, lined up on the column's end. */
    private fun ledgerFeed(
        row: View,
        title: View,
        isLedger: Boolean,
        indent: Int,
    ) {
        val counters = row.findViewById<View>(R.id.row_feedcounters)
        val countersParams = counters.layoutParams as RelativeLayout.LayoutParams
        val titleParams = title.layoutParams as RelativeLayout.LayoutParams
        if ((row.getTag(R.id.feed_list_layout_applied) == true) != isLedger) {
            row.setTag(R.id.feed_list_layout_applied, isLedger)
            if (isLedger) {
                countersParams.removeRule(RelativeLayout.ALIGN_PARENT_END)
                countersParams.addRule(RelativeLayout.ALIGN_PARENT_START)
                countersParams.width = dp(LEDGER_COLUMN)
                countersParams.marginEnd = 0
                titleParams.removeRule(RelativeLayout.ALIGN_PARENT_START)
                titleParams.removeRule(RelativeLayout.START_OF)
                titleParams.addRule(RelativeLayout.END_OF, R.id.row_feedcounters)
                titleParams.addRule(RelativeLayout.ALIGN_PARENT_END)
            } else {
                countersParams.removeRule(RelativeLayout.ALIGN_PARENT_START)
                countersParams.addRule(RelativeLayout.ALIGN_PARENT_END)
                countersParams.width = ViewGroup.LayoutParams.WRAP_CONTENT
                countersParams.marginStart = 0
                countersParams.marginEnd = dp(9f)
                titleParams.removeRule(RelativeLayout.END_OF)
                titleParams.removeRule(RelativeLayout.ALIGN_PARENT_END)
                titleParams.addRule(RelativeLayout.ALIGN_PARENT_START)
                titleParams.addRule(RelativeLayout.START_OF, R.id.row_feedcounters)
            }
        }
        if (isLedger) {
            countersParams.marginStart = indent + dp(2f)
            titleParams.marginStart = 0
        } else {
            titleParams.marginStart = indent
        }
        counters.layoutParams = countersParams
        title.layoutParams = titleParams
    }

    /** One number a site: its unread count, or its focus count when that is all it has, or a dot that holds its place. */
    private fun ledgerCounts(
        neutral: TextView,
        positive: TextView,
        ink: Int,
    ) {
        if (appearance.value("fl_counts") == "hidden") return
        if (neutral.visibility == View.VISIBLE) {
            positive.visibility = View.GONE
        } else if (positive.visibility != View.VISIBLE) {
            neutral.visibility = View.VISIBLE
            neutral.text = PLACEHOLDER
            neutral.background = null
            neutral.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            neutral.setTextColor(ReaderTextStyle.fade(ink, 0.4f))
        }
    }

    /** The unread badge filled with the site's color, and focus stories as a starred number in that color. */
    private fun tintCounts(
        neutral: TextView,
        positive: TextView,
        palette: FeedListLayoutPalette.Colors,
        site: Int,
        ink: Int,
    ) {
        val shape = appearance.value("fl_counts")
        val strength = FeedListStyle.countStrength(appearance)
        val siteInk = palette.plainCount(palette.siteInk(site, ink), strength)
        if (neutral.visibility == View.VISIBLE) {
            neutral.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            if (shape == "plain") {
                neutral.setTextColor(siteInk)
            } else {
                val fill = neutral.getTag(R.id.feed_list_layout_background) as? GradientDrawable ?: GradientDrawable().also { neutral.setTag(R.id.feed_list_layout_background, it) }
                // A deep color would vanish into a dark list, so there it is lifted toward white.
                val mark = if (palette.isDark && !FeedListLayoutPalette.isLight(site)) palette.siteMark(site) else site
                val color = palette.countFill(mark, strength)
                fill.cornerRadius = dp(if (shape == "round") 20f else 3f).toFloat()
                fill.setColor(color)
                neutral.background = fill
                neutral.setTextColor(FeedListLayoutPalette.countText(color))
            }
        }
        if (positive.visibility == View.VISIBLE) {
            positive.background = null
            positive.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            positive.setTextColor(siteInk)
            positive.text = TextUtils.concat(positive.text, STAR)
        }
    }

    /**
     * Large writes a site's unread count out under its name. The line is a view of its own inside the name's
     * frame, made the first time a row is Large, and the name is padded underneath to leave it room.
     */
    private fun unreadLine(
        row: View,
        name: TextView,
        isLarge: Boolean,
        feed: Feed,
        isCounted: Boolean,
        hasUnread: Boolean,
        unreadCount: Int,
        titlePadding: Int,
        palette: FeedListLayoutPalette.Colors,
        site: Int,
        ink: Int,
    ) {
        var line = row.findViewById<TextView>(R.id.feed_list_unread_line)
        val caption = unreadCaption(isLarge && appearance.value("fl_counts") == "hidden", feed.active, isCounted, hasUnread, unreadCount)
        if (caption == UnreadCaption.HIDDEN) {
            line?.visibility = View.GONE
            return
        }
        if (line == null) {
            line =
                TextView(context).apply {
                    id = R.id.feed_list_unread_line
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                }
            val params = FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM or Gravity.START)
            (name.parent as FrameLayout).addView(line, params)
        }
        val nameParams = name.layoutParams as FrameLayout.LayoutParams
        val params = line.layoutParams as FrameLayout.LayoutParams
        val bottom = (titlePadding - dp(2f)).coerceAtLeast(dp(3f))
        if (params.marginStart != nameParams.marginStart || params.bottomMargin != bottom) {
            params.marginStart = nameParams.marginStart
            params.marginEnd = nameParams.marginEnd
            params.bottomMargin = bottom
            line.layoutParams = params
        }
        line.setTextSize(android.util.TypedValue.COMPLEX_UNIT_PX, name.textSize * 0.86f)
        line.visibility = View.VISIBLE
        when (caption) {
            UnreadCaption.MUTED -> {
                line.text = context.getString(R.string.feed_list_muted)
                line.setTextColor(ReaderTextStyle.fade(ink, 0.52f))
                line.typeface = ReaderTextStyle.typeface(context, "regular")
            }
            UnreadCaption.UNREAD -> {
                line.text = context.resources.getQuantityString(R.plurals.feed_list_unread_line, unreadCount, unreadCount)
                line.setTextColor(palette.siteInk(site, ink))
                line.typeface = ReaderTextStyle.typeface(context, "medium")
            }
            UnreadCaption.ALL_READ -> {
                line.text = context.getString(R.string.feed_list_all_read)
                line.setTextColor(ReaderTextStyle.fade(ink, 0.52f))
                line.typeface = ReaderTextStyle.typeface(context, "regular")
            }
            UnreadCaption.HIDDEN -> Unit
        }
        name.setPaddingRelative(name.paddingStart, (titlePadding - dp(1f)).coerceAtLeast(dp(3f)), name.paddingEnd, bottom + line.lineHeight)
    }

    // Every other row

    /**
     * A row that is neither a folder nor a site: the rows at the top of the list, saved stories and searches,
     * and the people and tags under them. They keep their own shape under every layout and take only its type
     * and what it does to counts. [nameId] is the row's name.
     */
    fun styleOtherRow(
        row: View,
        nameId: Int,
        theme: ThemeValue,
    ) {
        val layout = current()
        val name = row.findViewById<TextView>(nameId) ?: return
        val own = ReaderTextStyle.originalTypeface(name)
        val ink = ReaderTextStyle.originalColor(name)
        name.typeface = if (layout == FeedListLayout.TERMINAL) monoBold else own
        val palette = colors(theme)
        adjustCounts(row, layout, palette, ink, R.id.row_foldersumneu, R.id.row_foldersumpos)
        adjustCounts(row, layout, palette, ink, R.id.row_socialsumneu, R.id.row_socialsumpos)
        adjustCount(row.findViewById(R.id.row_foldersum), layout, palette, ink, isFocus = false, isSaved = true)
        adjustCount(row.findViewById(R.id.row_saved_tag_sum), layout, palette, ink, isFocus = false, isSaved = true)
    }

    // Counts

    private fun adjustCounts(
        row: View,
        layout: FeedListLayout,
        palette: FeedListLayoutPalette.Colors,
        ink: Int,
        neutralId: Int,
        positiveId: Int,
    ) {
        val neutral = row.findViewById<TextView>(neutralId)
        val positive = row.findViewById<TextView>(positiveId)
        // Dots shows one dot, for the strongest kind of story a row has.
        if (usesDots(layout) && neutral != null && positive?.visibility == View.VISIBLE) neutral.visibility = View.GONE
        adjustCount(neutral, layout, palette, ink, isFocus = false, isSaved = false)
        adjustCount(positive, layout, palette, ink, isFocus = true, isSaved = false)
    }

    private fun usesDots(layout: FeedListLayout): Boolean = layout == FeedListLayout.DOTS && appearance.value("fl_counts") == "square"

    /**
     * What a layout does to one count, after FeedListStyle.kt has given it its shape: Dots draws a dot in place
     * of the number, Terminal puts the number in brackets, and Mail's plain numbers are as dark as the names.
     * Saved stories keep their numbers under Dots, since those count stories and not unread ones.
     */
    private fun adjustCount(
        view: TextView?,
        layout: FeedListLayout,
        palette: FeedListLayoutPalette.Colors,
        ink: Int,
        isFocus: Boolean,
        isSaved: Boolean,
    ) {
        view ?: return
        val isDot = usesDots(layout) && !isSaved
        val params = view.layoutParams as ViewGroup.MarginLayoutParams
        val size = if (isDot) dp(8f * ReaderTextStyle.scale(appearance.value("fl_csize"))) else ViewGroup.LayoutParams.WRAP_CONTENT
        if (params.width != size || params.height != size) {
            params.width = size
            params.height = size
            params.marginEnd = dp(if (isDot) 5f else 3f)
            view.layoutParams = params
        }
        if (view.visibility != View.VISIBLE) return
        val variant = appearance.value("fl_variant")
        when {
            isDot -> {
                view.alpha = FeedListStyle.countStrength(appearance)
                val dot = view.getTag(R.id.feed_list_layout_decor) as? GradientDrawable ?: GradientDrawable().apply { shape = GradientDrawable.OVAL }.also { view.setTag(R.id.feed_list_layout_decor, it) }
                val dotColor = if (isFocus) FeedListLayoutPalette.DOT_FOCUS else palette.neutral
                if (variant == "ring") {
                    dot.setColor(Color.TRANSPARENT)
                    dot.setStroke(dp(1.8f).coerceAtLeast(2), dotColor)
                } else {
                    dot.setStroke(0, Color.TRANSPARENT)
                    dot.setColor(dotColor)
                }
                view.background = dot
                view.text = ""
                view.setPadding(0, 0, 0, 0)
            }
            layout == FeedListLayout.TERMINAL -> {
                view.typeface = mono(appearance.value("fl_cweight"))
                if (variant != "plain") {
                    view.text = TextUtils.concat("[", view.text, "]")
                }
            }
            layout == FeedListLayout.INDEX -> {
                view.typeface = serifRegular
            }
            layout == FeedListLayout.MAIL && !isFocus && !isSaved && appearance.value("fl_counts") == "plain" ->
                view.setTextColor(palette.plainCount(ColorUtils.blendARGB(palette.ground, ink, 0.72f), FeedListStyle.countStrength(appearance)))
        }
    }

    /** What the Large layout writes beneath a site's name (FeedListLayoutStyle.kt). */
    internal enum class UnreadCaption { HIDDEN, MUTED, UNREAD, ALL_READ }

    /** How a folder row draws its leading icon slot (FeedListLayoutStyle.kt). */
    internal enum class FolderIconMode { REAL_ICON, DISCLOSURE, HIDDEN }

    /** Pure folder-icon presentation metrics applied by [styleFolderRow] (FeedListLayoutStyle.kt). */
    internal data class FolderIconPresentation(
        val mode: FolderIconMode,
        val iconStartDp: Float,
        val iconEndDp: Float,
        val nameStartDp: Float,
    )

    companion object {
        /**
         * FeedListLayoutStyle.kt resolves folder icon visibility and Ledger/non-Ledger start margins so
         * folder icons always show when `fl_foldericons` is on (including Ledger and Terminal), and fall back
         * to Terminal's disclosure triangle or a flush name margin only when turned off.
         */
        internal fun folderIconPresentation(
            layout: FeedListLayout,
            showFolderIcon: Boolean,
        ): FolderIconPresentation {
            val mode =
                when {
                    showFolderIcon -> FolderIconMode.REAL_ICON
                    layout == FeedListLayout.TERMINAL -> FolderIconMode.DISCLOSURE
                    else -> FolderIconMode.HIDDEN
                }
            val isLedger = layout == FeedListLayout.LEDGER
            return FolderIconPresentation(
                mode = mode,
                iconStartDp = if (isLedger) 54f else 12f,
                iconEndDp = if (isLedger) 8f else 12f,
                nameStartDp =
                    when {
                        isLedger -> if (showFolderIcon) 0f else 54f
                        !showFolderIcon && layout != FeedListLayout.TERMINAL -> 14f
                        else -> 0f
                    },
            )
        }
        /**
         * FeedListLayoutStyle.kt chooses the Large layout's secondary caption, hiding it for saved-filter
         * and fetch-pending rows where [isCounted] is false even though the site is active.
         */
        internal fun unreadCaption(
            isLarge: Boolean,
            isActive: Boolean,
            isCounted: Boolean,
            hasUnread: Boolean,
            unreadCount: Int,
        ): UnreadCaption =
            when {
                !isLarge -> UnreadCaption.HIDDEN
                !isActive -> UnreadCaption.MUTED
                !isCounted -> UnreadCaption.HIDDEN
                hasUnread && unreadCount > 0 -> UnreadCaption.UNREAD
                else -> UnreadCaption.ALL_READ
            }

        /** How far a level of folders is indented, in dp, as FolderListAdapter.java indents them. */
        private const val INDENT = 28f
        private const val LEDGER_COLUMN = 40f
        private const val LARGE_NAME_START = 53f

        /** How strongly the name of a site with nothing to read shows where a layout grays it. */
        private const val GRAY_SITE = 0.55f
        private const val PLACEHOLDER = "·"
        private const val STAR = "★"
        private val NO_BACKGROUND = Any()
    }
}
