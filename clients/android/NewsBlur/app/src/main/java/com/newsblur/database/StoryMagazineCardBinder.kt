package com.newsblur.database

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.text.Layout
import android.text.TextUtils
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.StoryCardPalette
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryMagazineSlotRole
import com.newsblur.view.AspectFrameLayout
import com.newsblur.view.StoryBylineView
import com.newsblur.view.StoryCardImageView

/**
 * StoryMagazineCardBinder.kt builds and binds all 16 Magazine presets (`M1`..`M16`) for
 * StoryViewAdapter.kt, including adaptive wide-screen spread slot roles (`Lead + Stream`,
 * `Broadsheet`, `Sunday Supplement`, `Tinted Spread`, `Cover Story`, `Flipboard Mosaic`),
 * every `sm_*` fine-grained preference, no-image fallbacks, and live read-state updates.
 */
class StoryMagazineCardBinder(
    private val context: Context,
    private val appearance: ReaderAppearance,
    private val typefaces: StoryCardTypefaces,
) {
    fun currentLayout(): StoryMagazineLayout = StoryMagazineLayout.of(appearance.value("sm_layout"))

    private fun dp(v: Float): Int = StoryCardChrome.dp(context, v)

    private fun dpF(v: Float): Float = StoryCardChrome.dpF(context, v)

    private fun hairline(): Int = StoryCardChrome.hairlinePx(context)

    internal fun bind(
        cardView: StoryMagazineCardView,
        data: StoryCardBindData,
        isWide: Boolean,
        imageFailed: Boolean,
        bindThumbnail: (StoryCardImageView, String?) -> Unit,
        clearThumbnail: (StoryCardImageView?) -> Unit,
        bindFavicon: (ImageView) -> Unit,
        onThumbnailFailed: (String) -> Unit,
        clearFavicon: (ImageView) -> Unit = {},
        animator: StoryReadStateAnimator? = null,
        animated: Boolean = false,
        fromReadAlpha: Float = cardView.readAlpha,
        durationMs: Long = StoryReadStateAnimator.DURATION_MS,
    ) {
        val rawLayout = currentLayout()
        val variant = appearance.value("sm_variant")
        val layout =
            when {
                rawLayout == StoryMagazineLayout.STANDARD && variant == "top-hero" -> StoryMagazineLayout.SHOWCASE
                rawLayout == StoryMagazineLayout.BROADSHEET && variant == "sunday" -> StoryMagazineLayout.SUNDAY
                else -> rawLayout
            }
        val role = StoryMagazineLayout.slotRole(rawLayout, data.storyIndex, isWide, variant)
        val smImage = appearance.magazineImagePosition(layout, isWide)
        val smPreview = appearance.value("sm_preview")
        val smBar = appearance.value("sm_bar")
        val smSize = appearance.value("sm_size")
        val smTitle = appearance.value("sm_title")
        val smSiteIcon = appearance.isOn("sm_siteicon")
        val smSite = appearance.isOn("sm_site")
        val smAuthor = appearance.isOn("sm_author")
        val smTime = appearance.isOn("sm_time")
        val smTag = appearance.isOn("sm_tag")
        val smMsize = appearance.value("sm_msize")
        val smPsize = appearance.value("sm_psize")
        val smRead = appearance.value("sm_read")
        val smSpacing = appearance.value("sm_spacing")

        val allowImage = smImage != "none"
        val hasImage = allowImage && !data.thumbnailUrl.isNullOrBlank() && !imageFailed
        val placement = resolveImageSide(layout, role, smImage, data.storyIndex, isWide, variant)
        val isCompact = SpacingStyle.fromStored(smSpacing).isCompactOrTighter
        val padScale = SpacingStyle.densityScaleFor(smSpacing)
        val key = "${layout.value}|$variant|${role.name}|$isWide|$placement|$smSpacing"

        if (cardView.builtKey != key) {
            buildTree(cardView, layout, role, isWide, placement, isCompact, variant)
            cardView.builtKey = key
            cardView.builtLayout = layout
            cardView.builtRole = role
        }

        cardView.lastBindData = data
        cardView.lastReadChoice = smRead

        val p = data.palette
        val s1 = data.siteColor
        val s2 = data.siteColor2
        val sitePres = StoryCardChrome.resolveCardSitePresentation(smSiteIcon, smSite, data.singleFeed, data.siteTitle)
        val showAuthor = smAuthor && data.author.isNotBlank()
        val showTime = smTime && data.shortTime.isNotBlank()
        val showClock = smTime && data.clockTime.isNotBlank()
        val showTag = smTag && data.tag.isNotBlank()

        val isSerif = layout.hasSerifTitle
        val isItalicTitle = layout == StoryMagazineLayout.REVIEW && variant != "upright"

        // Surface, border rules, and elevation.
        styleSurface(cardView, layout, role, data, p, s1, s2, hasImage, isWide, padScale, smBar, variant)

        val surface = cardView.surface ?: return
        when {
            smBar == "inset" -> cardView.insetBar = StoryCardChrome.siteBar(cardView, surface, smBar, cardView.insetBar)
            smBar == "spine" -> cardView.spineBar = StoryCardChrome.siteBar(cardView, surface, smBar, cardView.spineBar)
            smBar == "rule" && layout != StoryMagazineLayout.MASTHEAD ->
                cardView.accentTickView = StoryCardChrome.siteBar(cardView, surface, smBar, cardView.accentTickView)
            else -> StoryCardChrome.siteBar(cardView, surface, "none", null)
        }

        // Site color bar overrides (`inset`, `rule`, `spine`, `none`).
        cardView.insetBar?.let { bar ->
            if (smBar == "inset") {
                bar.visibility = View.VISIBLE
                bar.background = StoryCardChrome.roundedBox(p.visibleBarColor(s1), dpF(99f))
            } else {
                bar.visibility = View.GONE
            }
        }
        cardView.spineBar?.let { bar ->
            if (smBar == "spine") {
                bar.visibility = View.VISIBLE
                bar.background = StoryCardChrome.gradientBox(intArrayOf(p.visibleBarColor(s1), p.visibleBarColor(s2)), GradientDrawable.Orientation.TOP_BOTTOM, dpF(99f))
            } else {
                bar.visibility = View.GONE
            }
        }
        cardView.accentTickView?.let { tick ->
            if (smBar == "rule") {
                tick.visibility = View.VISIBLE
                val r = if (layout == StoryMagazineLayout.ALTERNATING) dpF(99f) else 0f
                tick.background = StoryCardChrome.roundedBox(p.visibleBarColor(s1), r)
            } else {
                tick.visibility = View.GONE
            }
        }
        cardView.ornamentView?.setBackgroundColor(p.ruleStrong)

        // Bind image / failure callback.
        val img = cardView.imageView
        if (img != null) {
            if (hasImage) {
                img.visibility = View.VISIBLE
                img.setBackgroundColor(p.imagePlaceholder(s1))
                val isCover = layout == StoryMagazineLayout.COVER
                img.outlineColor = if (isCover) 0 else p.imgOutline
                val boundUrl = data.thumbnailUrl
                val boundHash = data.story.storyHash
                img.onImageFailed = {
                    if (cardView.lastBindData?.story?.storyHash == boundHash && cardView.lastImageFailedHash != boundHash) {
                        cardView.lastImageFailedHash = boundHash
                        onThumbnailFailed(boundUrl)
                    }
                }
                bindThumbnail(img, boundUrl)
            } else {
                img.onImageFailed = null
                clearThumbnail(img)
                img.visibility = View.GONE
            }
        }

        // StoryMagazineCardBinder.kt uses a quote instead of a second copy of the preview when a photo is missing.
        val showQuote = cardView.quotePanel != null && allowImage && !hasImage && smPreview != "title" && data.preview.isNotBlank()
        cardView.quotePanel?.let { panel ->
            cardView.surface?.minimumHeight = if (isWide && (hasImage || showQuote)) dp(184f) else 0
            if (showQuote) {
                panel.visibility = View.VISIBLE
                panel.background = StoryCardChrome.gradientBox(p.posterGradient(s1, s2), GradientDrawable.Orientation.TL_BR)
                val fg = StoryCardPalette.foregroundOn(s1)
                cardView.quoteMarkView?.setTextColor(ColorUtils.setAlphaComponent(fg, 108))
                cardView.quoteTextView?.apply {
                    text = data.preview
                    setTextColor(ReaderTextStyle.overlayTone(appearance.value("sm_pcolor"), fg))
                    textSize = StoryCardChrome.scaledSp(if (isWide) 15f else 13f, smPsize, data.textScale)
                    maxLines = StoryCardChrome.previewMaxLines(smPreview, if (isWide) 4 else 3, 0, true)
                }
            } else {
                panel.visibility = View.GONE
            }
        }

        // Overlapping Card (M16) seam margin & floating pill vs flush no-image 3dp colored top rule.
        if (layout == StoryMagazineLayout.OVERLAP) {
            val sheet = cardView.overlapSheet
            val sheetInner = cardView.overlapSheetInner
            val pill = cardView.seamPill
            val r = dpF(if (isWide) 14f else 12f)
            if (sheet != null && sheetInner != null) {
                val lp = sheet.layoutParams as LinearLayout.LayoutParams
                if (hasImage) {
                    val side = dp(if (isWide) 18f else 10f)
                    lp.setMargins(side, dp(if (isWide) -34f else -24f), side, 0)
                    sheetInner.background = StoryCardChrome.roundedBox(p.surface, r, p.border, hairline())
                    sheetInner.setPadding(
                        dp(if (isWide) 20f else 14f),
                        dp(if (isWide) 18f else 15f),
                        dp(if (isWide) 20f else 14f),
                        dp(if (isWide) 16f else 13f),
                    )
                } else {
                    lp.setMargins(0, 0, 0, 0)
                    sheetInner.background = StoryCardChrome.topAccentCardDrawable(context, p.surface, p.border, s1, r)
                    sheetInner.setPadding(
                        dp(if (isWide) 20f else 14f),
                        dp(if (isWide) 15f else 13f),
                        dp(if (isWide) 20f else 14f),
                        dp(if (isWide) 15f else 13f),
                    )
                }
                sheet.layoutParams = lp
                val sheetElevation = dpF(p.floatElevationDp)
                sheetInner.elevation = sheetElevation
                cardView.baseOverlapSheetElevation = sheetElevation
                StoryCardChrome.applyCardOutline(sheetInner, r)
            } else {
                cardView.baseOverlapSheetElevation = 0f
            }
            if (pill != null) {
                if (showTag) {
                    val fg = StoryCardPalette.foregroundOn(s1)
                    val background = ReaderTextStyle.overlayBackground(s1, fg)
                    StoryCardChrome.styleTagPill(pill, data.tag, background, fg, radiusDp = 99f, textSizeSp = 9.2f)
                    pill.setPadding(dp(9f), dp(3f), dp(9f), dp(3f))
                    // StoryMagazineCardBinder.kt raises the sheet on Light and Warm even without a photo.
                    val pillElevation = dpF(if (hasImage) p.floatElevationDp + 1f else p.floatElevationDp)
                    pill.elevation = pillElevation
                    cardView.baseOverlapPillElevation = pillElevation
                    val plp = pill.layoutParams as FrameLayout.LayoutParams
                    plp.topMargin = if (hasImage) 0 else dp(12f)
                    plp.marginStart = dp(if (isWide) 18f else 14f)
                    pill.layoutParams = plp
                    // Give sheetInner enough top padding when seam pill sits inline inside no-image sheet.
                    val innerLp = cardView.overlapSheetInner?.layoutParams as? FrameLayout.LayoutParams
                    innerLp?.topMargin = if (hasImage) dp(10f) else 0
                    cardView.overlapSheetInner?.layoutParams = innerLp
                    if (!hasImage) {
                        cardView.overlapSheetInner?.setPadding(
                            dp(if (isWide) 20f else 14f),
                            dp(34f),
                            dp(if (isWide) 20f else 14f),
                            dp(if (isWide) 15f else 13f),
                        )
                    }
                } else {
                    pill.visibility = View.GONE
                    cardView.baseOverlapPillElevation = 0f
                    val innerLp = cardView.overlapSheetInner?.layoutParams as? FrameLayout.LayoutParams
                    innerLp?.topMargin = 0
                    cardView.overlapSheetInner?.layoutParams = innerLp
                }
            } else {
                cardView.baseOverlapPillElevation = 0f
            }
        } else {
            cardView.baseOverlapSheetElevation = 0f
            cardView.baseOverlapPillElevation = 0f
        }

        // Bind header / kicker / site row / index numeral.
        bindHeader(
            cardView = cardView,
            layout = layout,
            role = role,
            data = data,
            p = p,
            s1 = s1,
            isWide = isWide,
            sitePres = sitePres,
            showAuthor = showAuthor,
            showTime = showTime,
            showClock = showClock,
            showTag = showTag,
            smMsize = smMsize,
            bindFavicon = bindFavicon,
            clearFavicon = clearFavicon,
        )

        // Bind Title.
        cardView.titleView?.let { tv ->
            tv.text = data.title
            tv.textSize = StoryCardChrome.scaledSp(baseTitleSp(layout, role, isWide), smSize, data.textScale)
            tv.typeface =
                StoryCardChrome.resolveTitleTypeface(
                    typefaces = typefaces,
                    weight = smTitle,
                    readChoice = smRead,
                    isRead = data.isRead,
                    serif = isSerif,
                    italic = isItalicTitle,
                    forceLightRead = layout == StoryMagazineLayout.QUIET,
                )
            tv.letterSpacing = if (layout == StoryMagazineLayout.INDEX || layout == StoryMagazineLayout.SHOWCASE) -0.018f else -0.012f
            tv.setLineSpacing(0f, if (isSerif) 1.18f else 1.15f)
            tv.maxLines =
                when {
                    role == StoryMagazineSlotRole.MOSAIC_PAIR && !isWide -> 3
                    role == StoryMagazineSlotRole.MOSAIC_PHONE_ROW -> 2
                    layout == StoryMagazineLayout.COVER -> if (role == StoryMagazineSlotRole.COVER_HERO) 3 else 3
                    layout == StoryMagazineLayout.BROADSHEET && role == StoryMagazineSlotRole.BROADSHEET_LEAD -> 4
                    else -> 3
                }
            if (layout == StoryMagazineLayout.COVER) {
                tv.setShadowLayer(dpF(6f), 0f, dpF(1.5f), 0x66000000)
            } else {
                tv.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            }
        }

        // Bind Preview excerpt.
        cardView.previewView?.let { tv ->
            val lines =
                if (showQuote || data.preview.isBlank()) {
                    0
                } else {
                    val baseImg =
                        when {
                            layout == StoryMagazineLayout.QUIET -> if (isWide) 4 else 3
                            layout == StoryMagazineLayout.COVER -> 2
                            role == StoryMagazineSlotRole.LEAD_STREAM -> 2
                            role == StoryMagazineSlotRole.MOSAIC_PAIR || role == StoryMagazineSlotRole.MOSAIC_TRIPLE || role == StoryMagazineSlotRole.MOSAIC_PHONE_ROW -> 2
                            role == StoryMagazineSlotRole.MOSAIC_HERO || role == StoryMagazineSlotRole.TINTED_HERO || role == StoryMagazineSlotRole.SUNDAY_SINGLE -> if (isWide) 4 else 2
                            role == StoryMagazineSlotRole.SUNDAY_PAIR -> 2
                            role == StoryMagazineSlotRole.BROADSHEET_PAIR -> 2
                            layout == StoryMagazineLayout.INDEX -> 2
                            else -> if (isWide) 3 else 2
                        }
                    val baseNoImg =
                        when {
                            role == StoryMagazineSlotRole.TINTED_PAIR || role == StoryMagazineSlotRole.BROADSHEET_LOWER -> 6
                            role == StoryMagazineSlotRole.MOSAIC_TRIPLE -> 5
                            layout == StoryMagazineLayout.PULLCARD -> 3
                            else -> if (isWide) 5 else 4
                        }
                    StoryCardChrome.previewMaxLines(smPreview, baseImg, baseNoImg, hasImage)
                }
            if (lines <= 0) {
                tv.visibility = View.GONE
            } else {
                tv.visibility = View.VISIBLE
                tv.text = data.preview
                tv.maxLines = lines
                tv.textSize = StoryCardChrome.scaledSp(basePreviewSp(layout, role, isWide), smPsize, data.textScale)
                tv.typeface = if (isSerif && role != StoryMagazineSlotRole.SUNDAY_PAIR) typefaces.serifRegular else typefaces.sansRegular
                tv.setLineSpacing(0f, if (layout == StoryMagazineLayout.QUIET || layout == StoryMagazineLayout.REVIEW) 1.38f else 1.30f)
            }
        }

        // Bind Footer row.
        bindFooter(
            cardView = cardView,
            layout = layout,
            role = role,
            data = data,
            p = p,
            isWide = isWide,
            showSite = sitePres.showSiteName,
            showAuthor = showAuthor,
            showTime = showTime,
            showTag = showTag,
            smMsize = smMsize,
        )

        applyReadState(
            cardView = cardView,
            data = data,
            readChoice = smRead,
            layout = layout,
            animator = animator,
            animated = animated,
            fromReadAlpha = fromReadAlpha,
            durationMs = durationMs,
        )
    }

    internal fun applyReadState(
        cardView: StoryMagazineCardView,
        data: StoryCardBindData,
        readChoice: String = cardView.lastReadChoice,
        layout: StoryMagazineLayout = cardView.builtLayout ?: currentLayout(),
        animator: StoryReadStateAnimator? = null,
        animated: Boolean = false,
        fromReadAlpha: Float = cardView.readAlpha,
        durationMs: Long = StoryReadStateAnimator.DURATION_MS,
    ) {
        val p = data.palette
        val isRead = data.isRead
        val smTitle = appearance.value("sm_title")
        val isSerif = layout.hasSerifTitle
        val variant = appearance.value("sm_variant")
        cardView.titleView?.typeface =
            StoryCardChrome.resolveTitleTypeface(
                typefaces = typefaces,
                weight = smTitle,
                readChoice = readChoice,
                isRead = isRead,
                serif = isSerif,
                italic = layout == StoryMagazineLayout.REVIEW && variant != "upright",
                forceLightRead = layout == StoryMagazineLayout.QUIET,
            )
        // StoryMagazineCardBinder.kt renders all card interiors at full unread contrast/opacity;
        // read dimming is applied once to the whole card surface via cardView.readAlpha.
        bindTextColors(cardView, data, layout, variant)
        cardView.imageView?.alpha = 1f
        cardView.imageView?.tone = StoryCardImageView.Tone.NORMAL
        cardView.faviconView?.alpha = 1f
        cardView.quotePanel?.background?.colorFilter = null

        cardView.dotView?.let { dot ->
            val neutralTint =
                when {
                    layout == StoryMagazineLayout.COVER -> StoryCardChrome.DARK_SURFACE_UNREAD_TINT
                    layout == StoryMagazineLayout.MASTHEAD && variant == "solid-band" ->
                        StoryCardChrome.surfaceNeutralUnreadTint(StoryCardPalette.foregroundOn(p.visibleBarColor(data.siteColor)))
                    else -> null
                }
            StoryCardChrome.bindDot(dot, data, appearance.isOn("sm_dot"), neutralTint)
        }
        if (layout != StoryMagazineLayout.COVER) {
            StoryCardChrome.updateMetadataRows(cardView.siteRow, cardView.footerRow, cardView.dotView)
        }
        if (layout == StoryMagazineLayout.MASTHEAD) {
            cardView.headerBand?.let { band ->
                val hasBandContent = cardView.siteRow?.visibility == View.VISIBLE || cardView.topTimeView?.visibility == View.VISIBLE
                band.visibility = if (hasBandContent) View.VISIBLE else View.GONE
            }
        }
        cardView.topTimeView?.let { time ->
            if (time.visibility == View.VISIBLE && time.parent === cardView.siteRow) {
                val row = cardView.siteRow!!
                val index = row.indexOfChild(time)
                val hasBefore = (0 until index).any { row.getChildAt(it).visibility == View.VISIBLE }
                val lp = time.layoutParams as? LinearLayout.LayoutParams
                val targetStart = if (hasBefore) dp(6f) else 0
                if (lp != null && lp.marginStart != targetStart) {
                    lp.marginStart = targetStart
                    time.layoutParams = lp
                }
            }
        }

        val targetAlpha = readCardAlpha(readChoice, isRead)
        if (animator != null) {
            animator.animateFloat(fromReadAlpha, targetAlpha, animated, durationMs) { alpha ->
                cardView.readAlpha = alpha
            }
        } else {
            cardView.readAlpha = targetAlpha
        }
    }

    /** StoryViewAdapter.kt renders every card's ink at full unread contrast; read dimming fades the whole card. */
    private fun bindTextColors(
        card: StoryMagazineCardView,
        data: StoryCardBindData,
        layout: StoryMagazineLayout,
        variant: String = appearance.value("sm_variant"),
    ) {
        val p = data.palette
        val cover = layout == StoryMagazineLayout.COVER
        val darkMat = layout == StoryMagazineLayout.LOOKBOOK && variant == "dark-mat"
        val mastheadSolid = layout == StoryMagazineLayout.MASTHEAD && variant == "solid-band"
        val tintedSite = layout == StoryMagazineLayout.MASTHEAD || layout == StoryMagazineLayout.TINTED

        fun tone(key: String): Int {
            val color = appearance.value(key)
            return if (cover || darkMat) ReaderTextStyle.overlayTone(color) else p.ink.tone(color)
        }

        fun siteInk(): Int = p.ink.site(p.siteInk(data.siteColor))
        val meta = tone("sm_mcolor")
        val mastBandInk =
            if (mastheadSolid) {
                val fg = StoryCardPalette.foregroundOn(p.visibleBarColor(data.siteColor))
                ReaderTextStyle.overlayTone(appearance.value("sm_mcolor"), fg)
            } else {
                0
            }
        card.titleView?.setTextColor(tone("sm_color"))
        card.previewView?.setTextColor(tone("sm_pcolor"))
        card.siteNameView?.setTextColor(
            when {
                mastheadSolid -> mastBandInk
                tintedSite -> siteInk()
                else -> meta
            },
        )
        card.kickerView?.setTextColor(if (layout == StoryMagazineLayout.QUIET) meta else siteInk())
        card.topTimeView?.setTextColor(if (mastheadSolid) mastBandInk else meta)
        card.indexView?.setTextColor(
            if (layout == StoryMagazineLayout.INDEX && variant == "tinted-idx") siteInk() else p.ink.tone("lighter"),
        )
        card.footerLeftView?.setTextColor(meta)
        card.footerTagView?.setTextColor(
            when {
                layout == StoryMagazineLayout.SWISS && variant == "accent-tag" -> siteInk()
                darkMat -> ReaderTextStyle.overlayTone("gray")
                else -> p.ink.tone("gray")
            },
        )
        if (!cover) {
            card.topTagView?.setTextColor(if (mastheadSolid) mastBandInk else siteInk())
        }
    }

    fun renumber(
        cardView: StoryMagazineCardView,
        indexLabel: String,
    ) {
        cardView.indexView?.text = indexLabel
    }

    private fun resolveImageSide(
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        smImage: String,
        storyIndex: Int,
        isWide: Boolean,
        variant: String = "default",
    ): String {
        if (smImage == "none") return "none"
        return when (layout) {
            StoryMagazineLayout.COVER, StoryMagazineLayout.OVERLAP,
            StoryMagazineLayout.SHOWCASE, StoryMagazineLayout.REVIEW, StoryMagazineLayout.SWISS -> "top"
            StoryMagazineLayout.LOOKBOOK -> if (isWide) "left" else "top"
            StoryMagazineLayout.LEAD ->
                if (role == StoryMagazineSlotRole.LEAD_HERO) {
                    "top"
                } else if (smImage == "top") {
                    "top"
                } else if (smImage == "right") {
                    "right"
                } else if (smImage == "alt") {
                    if (storyIndex % 2 == 0) "left" else "right"
                } else {
                    "left"
                }
            StoryMagazineLayout.ALTERNATING ->
                if (!isWide) {
                    "top"
                } else {
                    when (smImage) {
                        "left" -> "left"
                        "right" -> "right"
                        "top" -> "top"
                        else -> if (storyIndex % 2 == 1) "right" else "left"
                    }
                }
            StoryMagazineLayout.SUNDAY ->
                if (!isWide || role == StoryMagazineSlotRole.SUNDAY_PAIR) {
                    "top"
                } else {
                    val cycle = storyIndex / 3
                    when (smImage) {
                        "left" -> "left"
                        "right" -> "right"
                        "top" -> "top"
                        else -> if (cycle % 2 == 1) "right" else "left"
                    }
                }
            StoryMagazineLayout.BROADSHEET -> "top"
            StoryMagazineLayout.TINTED ->
                if (role == StoryMagazineSlotRole.TINTED_HERO && isWide) "left" else "top"
            StoryMagazineLayout.MOSAIC ->
                when (role) {
                    StoryMagazineSlotRole.MOSAIC_HERO -> if (isWide) "left" else "top"
                    StoryMagazineSlotRole.MOSAIC_PHONE_ROW -> "left"
                    else -> "top"
                }
            StoryMagazineLayout.PULLCARD -> if (isWide) (if (variant == "left-photo") "left" else "right") else "top"
            StoryMagazineLayout.QUIET ->
                if (!isWide) {
                    if (smImage == "top") "top" else "bottom"
                } else {
                    when (smImage) {
                        "left" -> "left"
                        "top" -> "top"
                        "alt" -> if (storyIndex % 2 == 1) "left" else "right"
                        else -> "right"
                    }
                }
            StoryMagazineLayout.INDEX -> if (isWide && smImage != "top") "right" else "bottom"
            else ->
                when (smImage) {
                    "left" -> "left"
                    "top" -> "top"
                    "alt" -> if (storyIndex % 2 == 1) "left" else "right"
                    else -> "right"
                }
        }
    }

    private fun baseTitleSp(
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
    ): Float =
        when (layout) {
            StoryMagazineLayout.STANDARD -> if (isWide) 20f else 17f
            StoryMagazineLayout.LEAD ->
                if (role == StoryMagazineSlotRole.LEAD_HERO) (if (isWide) 24.5f else 18.5f) else (if (isWide) 17.5f else 14.5f)
            StoryMagazineLayout.ALTERNATING -> if (isWide) 20f else 16.5f
            StoryMagazineLayout.SHOWCASE -> if (isWide) 21.5f else 17.5f
            StoryMagazineLayout.QUIET -> if (isWide) 20f else 17f
            StoryMagazineLayout.DIGEST -> if (isWide) 18.5f else 15.5f
            StoryMagazineLayout.BROADSHEET ->
                when (role) {
                    StoryMagazineSlotRole.BROADSHEET_LEAD -> if (isWide) 26f else 20f
                    StoryMagazineSlotRole.BROADSHEET_PAIR -> if (isWide) 17f else 16f
                    else -> if (isWide) 15f else 15.5f
                }
            StoryMagazineLayout.REVIEW -> if (isWide) 23.5f else 18.5f
            StoryMagazineLayout.SUNDAY ->
                if (role == StoryMagazineSlotRole.SUNDAY_SINGLE) (if (isWide) 23.5f else 18.5f) else (if (isWide) 18f else 16f)
            StoryMagazineLayout.INDEX -> if (isWide) 19f else 15.5f
            StoryMagazineLayout.SWISS -> if (role == StoryMagazineSlotRole.LEAD_HERO) (if (isWide) 24f else 18.5f) else (if (isWide) 17.5f else 16f)
            StoryMagazineLayout.MASTHEAD -> if (isWide) 20.5f else 16.5f
            StoryMagazineLayout.TINTED ->
                if (role == StoryMagazineSlotRole.TINTED_HERO) (if (isWide) 22.5f else 18f) else (if (isWide) 17f else 15.5f)
            StoryMagazineLayout.PULLCARD -> if (isWide) 19f else 16f
            StoryMagazineLayout.COVER ->
                if (role == StoryMagazineSlotRole.COVER_HERO) (if (isWide) 26f else 19f) else (if (isWide) 18f else 16f)
            StoryMagazineLayout.MOSAIC ->
                when (role) {
                    StoryMagazineSlotRole.MOSAIC_HERO -> if (isWide) 22.5f else 18f
                    StoryMagazineSlotRole.MOSAIC_PAIR -> if (isWide) 17f else 12.8f
                    StoryMagazineSlotRole.MOSAIC_TRIPLE -> 14.5f
                    else -> 13.5f
                }
            StoryMagazineLayout.OVERLAP -> if (isWide) 20.5f else 16.5f
            StoryMagazineLayout.LOOKBOOK -> if (isWide) 22f else 18f
        }

    private fun basePreviewSp(
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
    ): Float =
        when (layout) {
            StoryMagazineLayout.LEAD -> if (role == StoryMagazineSlotRole.LEAD_HERO) (if (isWide) 14.2f else 12.5f) else (if (isWide) 13f else 11.8f)
            StoryMagazineLayout.SHOWCASE -> if (isWide) 14f else 12.6f
            StoryMagazineLayout.BROADSHEET -> if (role == StoryMagazineSlotRole.BROADSHEET_LEAD && isWide) 13.8f else 12f
            StoryMagazineLayout.COVER -> if (role == StoryMagazineSlotRole.COVER_HERO) (if (isWide) 13.8f else 12f) else 12f
            StoryMagazineLayout.MOSAIC ->
                when (role) {
                    StoryMagazineSlotRole.MOSAIC_HERO -> if (isWide) 13.4f else 12.2f
                    StoryMagazineSlotRole.MOSAIC_TRIPLE, StoryMagazineSlotRole.MOSAIC_PHONE_ROW -> 11.6f
                    else -> 12.4f
                }
            else -> if (isWide) 13.5f else 12.4f
        }

    private fun styleSurface(
        cardView: StoryMagazineCardView,
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        data: StoryCardBindData,
        p: StoryCardPalette.Colors,
        s1: Int,
        s2: Int,
        hasImage: Boolean,
        isWide: Boolean,
        vPadScale: Float,
        smBar: String,
        variant: String = "default",
    ) {
        val surface = cardView.surface ?: return
        val h = hairline()
        val elevCard = dpF(p.cardElevationDp)
        val elevFloat = dpF(p.floatElevationDp)
        val isCompact = vPadScale < 0.85f
        cardView.setEdgeRules()

        when (layout) {
            StoryMagazineLayout.STANDARD -> {
                val pv = dp((if (isWide) 20f else 14f) * vPadScale)
                val ph = dp(if (isWide) 0f else 2f)
                surface.setPadding(ph, if (data.storyIndex == 0) dp(6f) else pv, ph, pv)
                surface.background = null
                cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                surface.elevation = 0f
            }
            StoryMagazineLayout.LEAD -> {
                if (role == StoryMagazineSlotRole.LEAD_HERO) {
                    val r = dpF(16f)
                    surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                    StoryCardChrome.applyCardOutline(surface, r)
                    surface.elevation = elevCard
                } else {
                    val pv = dp((if (isWide) 16f else 12f) * vPadScale)
                    surface.setPadding(0, pv, 0, pv)
                    surface.background = null
                    cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                    surface.elevation = 0f
                }
            }
            StoryMagazineLayout.ALTERNATING -> {
                if (!hasImage) {
                    val r = dpF(12f)
                    val ph = dp(if (isWide) 22f else 14f)
                    val pv = dp(if (isWide) 18f else 14f)
                    surface.setPadding(ph, pv, ph, pv)
                    surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                    StoryCardChrome.applyCardOutline(surface, r)
                    val lp = surface.layoutParams as FrameLayout.LayoutParams
                    lp.topMargin = dp(8f)
                    lp.bottomMargin = dp(12f)
                    surface.layoutParams = lp
                } else {
                    val pv = dp((if (isWide) 20f else 14f) * vPadScale)
                    surface.setPadding(0, pv, 0, pv)
                    surface.background = null
                    cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                    StoryCardChrome.applyCardOutline(surface, 0f)
                    val lp = surface.layoutParams as FrameLayout.LayoutParams
                    lp.topMargin = 0
                    lp.bottomMargin = 0
                    surface.layoutParams = lp
                }
                surface.elevation = 0f
            }
            StoryMagazineLayout.SHOWCASE -> {
                val pv = dp((if (isWide) 22f else 16f) * vPadScale)
                surface.setPadding(0, if (data.storyIndex == 0) dp(6f) else pv, 0, pv)
                surface.background = null
                cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                surface.elevation = 0f
            }
            StoryMagazineLayout.QUIET -> {
                val pv = dp((if (isWide) 26f else 18f) * vPadScale)
                surface.setPadding(dp(8f), pv, dp(8f), pv)
                surface.background = null
                cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                surface.elevation = 0f
            }
            StoryMagazineLayout.DIGEST -> {
                val r = dpF(if (isWide) 16f else 14f)
                val ph = dp(if (isWide) 16f else 12f)
                val pv = dp((if (isWide) 14f else 11f) * vPadScale)
                surface.setPadding(ph, pv, ph, pv)
                if (variant == "flat") {
                    surface.background = StoryCardChrome.roundedBox(p.surfaceSoft, r, p.ruleStrong, h)
                    surface.elevation = 0f
                } else {
                    surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                    surface.elevation = elevCard
                }
                StoryCardChrome.applyCardOutline(surface, r)
                cardView.headerBand?.background =
                    StoryCardChrome.edgeRulesDrawable(Color.TRANSPARENT, bottomColor = p.border, strokePx = h)
            }
            StoryMagazineLayout.BROADSHEET -> {
                val slot = data.storyIndex % 6
                val pv = dp((if (isWide) 16f else 12f) * vPadScale)
                val showDoubleTop = slot == 0
                cardView.topRuleView?.apply {
                    visibility = if (showDoubleTop) View.VISIBLE else View.GONE
                    background =
                        if (data.storyIndex == 0) {
                            StoryCardChrome.doubleRuleDrawable(p.text, dp(2f), dp(1f))
                        } else {
                            StoryCardChrome.doubleRuleDrawable(p.ruleStrong, dp(1.5f), dp(1f))
                        }
                }
                if (isWide) {
                    val rightCol =
                        when (slot) {
                            1 -> p.ruleStrong
                            3, 4 -> p.rule
                            else -> Color.TRANSPARENT
                        }
                    val padL =
                        when (slot) {
                            2 -> dp(18f)
                            4, 5 -> dp(14f)
                            else -> 0
                        }
                    val padR =
                        when (slot) {
                            1 -> dp(18f)
                            3, 4 -> dp(14f)
                            else -> 0
                        }
                    val bottomCol = if (slot == 0 || slot == 1 || slot == 2) p.ruleStrong else p.rule
                    surface.setPadding(padL, if (slot == 0) dp(4f) else pv, padR, pv)
                    surface.background = null
                    cardView.setEdgeRules(rightColor = rightCol, bottomColor = bottomCol, strokePx = h)
                } else {
                    val bottomCol = if (slot == 0) p.ruleStrong else p.rule
                    surface.setPadding(0, if (slot == 0) dp(4f) else pv, 0, pv)
                    surface.background = null
                    cardView.setEdgeRules(bottomColor = bottomCol, strokePx = h)
                }
                surface.elevation = 0f
            }
            StoryMagazineLayout.REVIEW -> {
                val pv = dp((if (isWide) 26f else 18f) * vPadScale)
                surface.setPadding(0, if (data.storyIndex == 0) dp(8f) else pv, 0, pv)
                surface.background = null
                cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                surface.elevation = 0f
            }
            StoryMagazineLayout.SUNDAY -> {
                if (role == StoryMagazineSlotRole.SUNDAY_SINGLE && !hasImage) {
                    val ph = dp(if (isWide) 24f else 16f)
                    val pv = dp(if (isWide) 18f else 14f)
                    surface.setPadding(ph, pv, ph, pv)
                    surface.background =
                        object : android.graphics.drawable.Drawable() {
                            private val paint = android.graphics.Paint()

                            override fun draw(canvas: android.graphics.Canvas) {
                                val b = bounds
                                paint.color = p.surfaceSoft
                                canvas.drawRect(b, paint)
                                paint.color = s1
                                canvas.drawRect(b.left.toFloat(), b.top.toFloat(), (b.left + dp(4f)).toFloat(), b.bottom.toFloat(), paint)
                            }

                            override fun setAlpha(alpha: Int) {
                                paint.alpha = alpha
                            }

                            override fun setColorFilter(cf: android.graphics.ColorFilter?) {
                                paint.colorFilter = cf
                            }

                            @Suppress("OVERRIDE_DEPRECATION")
                            override fun getOpacity(): Int = android.graphics.PixelFormat.OPAQUE
                        }
                } else {
                    val pv = dp((if (isWide) 18f else 14f) * vPadScale)
                    surface.setPadding(0, 0, 0, pv)
                    surface.background = null
                    cardView.setEdgeRules(bottomColor = p.ruleStrong, strokePx = h)
                }
                surface.elevation = 0f
            }
            StoryMagazineLayout.INDEX -> {
                val pv = dp((if (isWide) 18f else 13f) * vPadScale)
                surface.setPadding(0, pv, 0, pv)
                surface.background = null
                cardView.setEdgeRules(bottomColor = p.ruleStrong, strokePx = h)
                surface.elevation = 0f
                if (variant == "tinted-idx") {
                    cardView.indexView?.setTextColor(p.siteInk(s1))
                }
            }
            StoryMagazineLayout.SWISS -> {
                val borderW = dp(1.5f).coerceAtLeast(2)
                val pad = dp((if (isWide) 14f else 10f) * vPadScale)
                surface.setPadding(pad, pad, pad, pad)
                surface.background = StoryCardChrome.roundedBox(p.surface, 0f, p.text, borderW)
                StoryCardChrome.applyCardOutline(surface, 0f)
                surface.elevation = 0f
            }
            StoryMagazineLayout.MASTHEAD -> {
                val r = dpF(10f)
                surface.setPadding(0, 0, 0, dp(10f * vPadScale))
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
                cardView.headerBand?.let { band ->
                    val bandFill = if (variant != "solid-band") p.siteTint(s1) else p.visibleBarColor(s1)
                    band.setBackgroundColor(bandFill)
                    val bandInk = if (variant != "solid-band") p.siteInk(s1) else StoryCardPalette.foregroundOn(bandFill)
                    cardView.siteNameView?.setTextColor(bandInk)
                    cardView.topTimeView?.setTextColor(bandInk)
                }
            }
            StoryMagazineLayout.TINTED -> {
                val r = dpF(16f)
                val pad = dp(if (isCompact) 8f else 10f)
                surface.setPadding(pad, pad, pad, pad)
                surface.background = StoryCardChrome.roundedBox(p.siteTint(s1), r, p.siteTintBorder(s1), h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = 0f
            }
            StoryMagazineLayout.PULLCARD -> {
                val r = dpF(14f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryMagazineLayout.COVER -> {
                val isHero = role == StoryMagazineSlotRole.COVER_HERO
                val r = dpF(if (isHero && isWide) 18f else 15f)
                val host = cardView.aspectHost
                host?.cornerRadiusPx = r
                host?.aspectRatio =
                    when {
                        isHero && isWide -> 16f / 7.5f
                        isHero -> 4f / 3.5f
                        isWide -> 4f / 3.1f
                        else -> 16f / 10f
                    }
                surface.background = StoryCardChrome.gradientBox(p.coverGradient(s1), GradientDrawable.Orientation.TL_BR, r)
                surface.elevation = elevFloat
                cardView.coverOutlineView?.background =
                    StoryCardChrome.roundedBox(Color.TRANSPARENT, r, StoryCardPalette.COVER_OUTLINE, h)
            }
            StoryMagazineLayout.MOSAIC -> {
                val r = dpF(if (!isWide && role == StoryMagazineSlotRole.MOSAIC_PAIR) 12f else 14f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryMagazineLayout.OVERLAP -> {
                surface.background = null
                surface.elevation = 0f
            }
            StoryMagazineLayout.LOOKBOOK -> {
                val r = dpF(14f)
                val pad = dp((if (isWide) 14f else 10f) * vPadScale)
                surface.setPadding(pad, pad, pad, pad)
                val fill = if (variant == "dark-mat") 0xFF17171A.toInt() else p.surface
                val stroke = if (variant == "dark-mat") 0x26FFFFFF else p.border
                surface.background = StoryCardChrome.roundedBox(fill, r, stroke, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
        }
        cardView.baseSurfaceElevation = surface.elevation
    }

    private fun bindHeader(
        cardView: StoryMagazineCardView,
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        data: StoryCardBindData,
        p: StoryCardPalette.Colors,
        s1: Int,
        isWide: Boolean,
        sitePres: StoryCardChrome.CardSitePresentation,
        showAuthor: Boolean,
        showTime: Boolean,
        showClock: Boolean,
        showTag: Boolean,
        smMsize: String,
        bindFavicon: (ImageView) -> Unit,
        clearFavicon: (ImageView) -> Unit,
    ) {
        val isCover = layout == StoryMagazineLayout.COVER
        val showSiteIcon = sitePres.showSiteIcon
        val showSiteName = sitePres.showSiteName
        cardView.savedIcon?.apply {
            visibility = if (data.isSaved) View.VISIBLE else View.GONE
            setColorFilter(if (isCover) StoryCardPalette.COVER_SAVED_TINT else p.savedTint)
        }
        cardView.sharedIcon?.apply {
            visibility = if (data.isShared) View.VISIBLE else View.GONE
            setColorFilter(if (isCover) StoryCardPalette.COVER_META_TEXT else p.sharedTint)
        }

        cardView.faviconView?.let { fav ->
            if (showSiteIcon) {
                fav.visibility = View.VISIBLE
                fav.setBackgroundColor(s1)
                bindFavicon(fav)
            } else {
                clearFavicon(fav)
                fav.visibility = View.GONE
            }
        }

        val siteSp = StoryCardChrome.scaledSp(if (isWide) 11.5f else 10.5f, smMsize, data.textScale)
        val timeSp = StoryCardChrome.scaledSp(if (isWide) 11f else 10f, smMsize, data.textScale)

        var siteNameVisible = false
        cardView.siteNameView?.let { tv ->
            val mastheadLabel =
                if (layout == StoryMagazineLayout.DIGEST) {
                    StoryCardChrome.joinMeta(if (showSiteName) data.siteTitle else null, if (showAuthor) data.author else null)
                } else {
                    if (showSiteName) data.siteTitle else ""
                }
            if (mastheadLabel.isNotBlank()) {
                siteNameVisible = true
                tv.visibility = View.VISIBLE
                val hasSiteAndAuthor = layout == StoryMagazineLayout.DIGEST && showSiteName && showAuthor
                tv.ellipsize = if (hasSiteAndAuthor) TextUtils.TruncateAt.MIDDLE else TextUtils.TruncateAt.END
                tv.text = mastheadLabel
                tv.isAllCaps = layout == StoryMagazineLayout.SHOWCASE || layout == StoryMagazineLayout.MASTHEAD
                tv.letterSpacing =
                    when (layout) {
                        StoryMagazineLayout.SHOWCASE -> 0.06f
                        StoryMagazineLayout.MASTHEAD -> 0.04f
                        else -> 0f
                    }
                tv.textSize =
                    when (layout) {
                        StoryMagazineLayout.MASTHEAD -> StoryCardChrome.scaledSp(if (isWide) 12.5f else 11.2f, smMsize, data.textScale)
                        StoryMagazineLayout.SHOWCASE -> StoryCardChrome.scaledSp(10.5f, smMsize, data.textScale)
                        else -> siteSp
                    }
                tv.typeface =
                    when (layout) {
                        StoryMagazineLayout.MASTHEAD, StoryMagazineLayout.TINTED -> typefaces.sansBold
                        else -> typefaces.sansSemibold
                    }
            } else {
                tv.visibility = View.GONE
            }
        }

        if (cardView.siteNameView != null && cardView.siteChip == null) {
            val phonePair = !isWide && layout == StoryMagazineLayout.MOSAIC && role == StoryMagazineSlotRole.MOSAIC_PAIR
            cardView.faviconView?.let { fav ->
                val lp = fav.layoutParams as LinearLayout.LayoutParams
                val targetEnd = if (siteNameVisible) dp(if (phonePair) 3f else 5.5f) else 0
                if (lp.marginEnd != targetEnd) {
                    lp.marginEnd = targetEnd
                    fav.layoutParams = lp
                }
            }
            cardView.siteRowSpacer?.visibility = if (!siteNameVisible && showSiteIcon) View.INVISIBLE else View.GONE
        }

        // Cover frosted site pill (M14).
        if (layout == StoryMagazineLayout.COVER) {
            cardView.siteChip?.let { chip ->
                if (sitePres.showSiteChip) {
                    chip.visibility = View.VISIBLE
                    chip.background =
                        StoryCardChrome.roundedBox(
                            StoryCardPalette.COVER_PILL_BG,
                            dpF(99f),
                            StoryCardPalette.COVER_PILL_BORDER,
                            hairline(),
                        )
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (showSiteName) dp(5.5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    when {
                        sitePres.isChipIconOnly -> chip.setPadding(dp(4f), dp(4f), dp(4f), dp(4f))
                        sitePres.isChipNameOnly -> chip.setPadding(dp(9f), dp(3.5f), dp(9f), dp(3.5f))
                        else -> chip.setPadding(dp(5f), dp(3.5f), dp(10f), dp(3.5f))
                    }
                } else {
                    chip.visibility = View.GONE
                }
            }
        }

        // Color Pull-Card (M13) solid site/tag domain badge (supports icon-only, name-only, both, or neither).
        if (layout == StoryMagazineLayout.PULLCARD) {
            val label = StoryCardChrome.joinMeta(if (showSiteName) data.siteTitle else null, if (showTag) data.tag else null)
            val hasLabel = label.isNotBlank()
            val showChip = showSiteIcon || hasLabel
            cardView.siteChip?.let { chip ->
                if (showChip) {
                    val ink = StoryCardPalette.foregroundOn(s1)
                    chip.visibility = View.VISIBLE
                    chip.background = StoryCardChrome.roundedBox(ReaderTextStyle.overlayBackground(s1, ink), dpF(4f))
                    when {
                        showSiteIcon && !hasLabel -> chip.setPadding(dp(3f), dp(3f), dp(3f), dp(3f))
                        !showSiteIcon && hasLabel -> chip.setPadding(dp(6f), dp(2f), dp(6f), dp(2f))
                        else -> chip.setPadding(dp(4f), dp(2f), dp(6f), dp(2f))
                    }
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasLabel) dp(4.5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    cardView.domainPill?.let { pill ->
                        if (hasLabel) {
                            pill.visibility = View.VISIBLE
                            pill.text = label
                            pill.textSize = StoryCardChrome.scaledSp(9.6f, smMsize, data.textScale)
                            pill.setTextColor(ink)
                            pill.background = null
                            pill.setPadding(0, 0, 0, 0)
                            pill.isAllCaps = false
                            pill.letterSpacing = 0.02f
                            pill.ellipsize = if (showSiteName && showTag) TextUtils.TruncateAt.MIDDLE else TextUtils.TruncateAt.END
                        } else {
                            pill.visibility = View.GONE
                        }
                    }
                } else {
                    chip.visibility = View.GONE
                    cardView.domainPill?.visibility = View.GONE
                }
            }
        }

        // Top right tag pill (Cover M14 frosted pill, Masthead M11 site-tinted pill).
        cardView.topTagView?.let { pill ->
            if (showTag) {
                if (layout == StoryMagazineLayout.COVER) {
                    StoryCardChrome.styleTagPill(
                        pill,
                        data.tag,
                        0x850F0F12.toInt(),
                        Color.WHITE,
                        strokeColor = StoryCardPalette.COVER_PILL_BORDER,
                        radiusDp = 4f,
                        textSizeSp = 9.2f,
                    )
                } else {
                    StoryCardChrome.styleTagPill(
                        pill,
                        data.tag,
                        p.siteTint(s1),
                        p.siteInk(s1),
                        strokeColor = p.siteTintBorder(s1),
                        radiusDp = 4f,
                        textSizeSp = 9.2f,
                    )
                }
            } else {
                pill.visibility = View.GONE
            }
        }

        // Time / clock on right.
        cardView.topTimeView?.let { tv ->
            val t = if (layout == StoryMagazineLayout.INDEX) (if (showClock) data.clockTime else "") else (if (showTime) data.shortTime else "")
            if (t.isNotBlank()) {
                tv.visibility = View.VISIBLE
                tv.text = t
                tv.textSize = timeSp
                tv.typeface = if (layout == StoryMagazineLayout.INDEX) typefaces.monoRegular else typefaces.sansRegular
            } else {
                tv.visibility = View.GONE
            }
        }

        // Editorial Index (M10) gutter numeral.
        cardView.indexView?.apply {
            text = data.indexLabel
            textSize = StoryCardChrome.scaledSp(if (isWide) 25f else 16f, smMsize, data.textScale)
        }

        // Kickers for Broadsheet (M7), Literary Review (M8), Editorial Index (M10), Quiet Essay (M5).
        cardView.kickerView?.let { tv ->
            if (layout != StoryMagazineLayout.QUIET) {
                tv.ellipsize = if (showSiteName && showTag) TextUtils.TruncateAt.MIDDLE else TextUtils.TruncateAt.END
            }
            when (layout) {
                StoryMagazineLayout.BROADSHEET -> {
                    val label = StoryCardChrome.joinMeta(if (showSiteName) data.siteTitle else null, if (showTag) data.tag else null)
                    val hasKicker = label.isNotBlank()
                    tv.text = label
                    tv.visibility = if (hasKicker) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(9.6f, smMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasKicker) dp(4.5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    cardView.siteRowSpacer?.visibility = if (!hasKicker && showSiteIcon) View.INVISIBLE else View.GONE
                }
                StoryMagazineLayout.REVIEW -> {
                    val label = StoryCardChrome.joinMeta(if (showSiteName) data.siteTitle else null, if (showTag) data.tag else null)
                    val hasKicker = label.isNotBlank()
                    tv.text = label
                    tv.visibility = if (hasKicker) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(9.8f, smMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasKicker) dp(4.5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                }
                StoryMagazineLayout.INDEX -> {
                    val label =
                        buildString {
                            if (showSiteName) append(data.siteTitle)
                            if (showTag) {
                                if (isNotEmpty()) append(" / ")
                                append(data.tag)
                            }
                        }
                    val hasKicker = label.isNotBlank()
                    tv.text = label
                    tv.visibility = if (hasKicker) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(9.6f, smMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasKicker) dp(4.5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    cardView.siteRowSpacer?.visibility = if (!hasKicker && showSiteIcon) View.INVISIBLE else View.GONE
                }
                StoryMagazineLayout.QUIET -> {
                    (tv.layoutParams as LinearLayout.LayoutParams).weight = if (data.isSaved) 1f else 0f
                    (tv as StoryBylineView).bindQuiet(
                        if (showSiteName) data.siteTitle else null,
                        if (showAuthor) data.author else null,
                        if (showTime) data.shortTime else null,
                        if (showTag) data.tag else null,
                        isWide,
                    )
                    val hasKicker = tv.text.isNotBlank()
                    tv.visibility = if (hasKicker) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(11.2f, smMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasKicker) dp(5f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                }
                else -> Unit
            }
        }
    }

    private fun bindFooter(
        cardView: StoryMagazineCardView,
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        data: StoryCardBindData,
        p: StoryCardPalette.Colors,
        isWide: Boolean,
        showSite: Boolean,
        showAuthor: Boolean,
        showTime: Boolean,
        showTag: Boolean,
        smMsize: String,
    ) {
        val row = cardView.footerRow ?: return
        val metaSp = StoryCardChrome.scaledSp(if (isWide) 11f else 10.2f, smMsize, data.textScale)
        val byAuthor = if (showAuthor) context.getString(R.string.reader_style_by_author, data.author) else ""

        when (layout) {
            StoryMagazineLayout.REVIEW, StoryMagazineLayout.COVER, StoryMagazineLayout.PULLCARD -> {
                val review = layout == StoryMagazineLayout.REVIEW
                val author = if (review) byAuthor.trim() else data.author.trim().takeIf { showAuthor }
                val line = StoryCardChrome.joinMeta(author, data.shortTime.takeIf { showTime })
                val byline = cardView.footerLeftView as StoryBylineView
                byline.textSize = if (review) StoryCardChrome.scaledSp(10.2f, smMsize, data.textScale) else metaSp
                byline.bind(line, if (showTime && !author.isNullOrBlank()) author.length else -1, hasSiteLabel = false, caps = review)
                byline.visibility = if (line.isNotEmpty()) View.VISIBLE else View.GONE
                if (layout == StoryMagazineLayout.COVER) row.visibility = byline.visibility
            }
            StoryMagazineLayout.DIGEST -> {
                cardView.footerTagView?.let { tv ->
                    if (showTag) {
                        StoryCardChrome.styleTagPill(tv, data.tag, p.pillBg, p.textSec, textSizeSp = 9.2f)
                    } else {
                        tv.visibility = View.GONE
                    }
                }
                row.visibility = if (showTag) View.VISIBLE else View.GONE
            }
            StoryMagazineLayout.BROADSHEET -> {
                val showBy = byAuthor.isNotBlank()
                cardView.footerLeftView?.apply {
                    text = if (showBy) byAuthor else ""
                    visibility = if (showBy) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
            }
            StoryMagazineLayout.MASTHEAD, StoryMagazineLayout.OVERLAP -> {
                val showBy = byAuthor.isNotBlank()
                cardView.footerLeftView?.apply {
                    text = if (showBy) byAuthor else ""
                    visibility = if (showBy) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
                row.visibility = if (showBy || (layout == StoryMagazineLayout.MASTHEAD && (data.isSaved || data.isShared))) View.VISIBLE else View.GONE
            }
            StoryMagazineLayout.INDEX -> {
                cardView.footerLeftView?.apply {
                    text = if (showAuthor) data.author else ""
                    visibility = if (showAuthor) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
                row.visibility = if (showAuthor || data.isSaved || data.isShared) View.VISIBLE else View.GONE
            }
            StoryMagazineLayout.TINTED -> {
                val byline = cardView.footerLeftView as StoryBylineView
                byline.bindFields(if (showAuthor) data.author else null, if (showTag) data.tag else null)
                byline.textSize = metaSp
                byline.visibility = if (byline.text.isNotBlank()) View.VISIBLE else View.GONE
                row.visibility = byline.visibility
            }
            else -> {
                val useByPrefix =
                    role == StoryMagazineSlotRole.LEAD_HERO ||
                        role == StoryMagazineSlotRole.MOSAIC_HERO ||
                        layout == StoryMagazineLayout.ALTERNATING ||
                        layout == StoryMagazineLayout.SUNDAY
                val leftText =
                    when {
                        useByPrefix && byAuthor.isNotBlank() -> byAuthor
                        showAuthor -> data.author
                        else -> ""
                    }
                val tagAsPill =
                    layout == StoryMagazineLayout.STANDARD ||
                        layout == StoryMagazineLayout.SWISS ||
                        layout == StoryMagazineLayout.LOOKBOOK ||
                        role == StoryMagazineSlotRole.LEAD_HERO ||
                        role == StoryMagazineSlotRole.MOSAIC_HERO
                val byline = cardView.footerLeftView as StoryBylineView
                byline.bindFields(leftText, if (!tagAsPill && showTag) data.tag else null)
                byline.visibility = if (byline.text.isNotBlank()) View.VISIBLE else View.GONE
                byline.textSize = metaSp
                val smVariant = appearance.value("sm_variant")
                cardView.footerTagView?.let { tv ->
                    if (tagAsPill && showTag) {
                        val accentTag = layout == StoryMagazineLayout.SWISS && smVariant == "accent-tag"
                        val darkMat = layout == StoryMagazineLayout.LOOKBOOK && smVariant == "dark-mat"
                        val bg =
                            when {
                                accentTag -> p.siteTint(data.siteColor)
                                darkMat -> 0x22FFFFFF
                                else -> p.pillBg
                            }
                        val fg =
                            when {
                                accentTag -> p.siteInk(data.siteColor)
                                darkMat -> Color.WHITE
                                else -> p.textSec
                            }
                        StoryCardChrome.styleTagPill(tv, data.tag, bg, fg, textSizeSp = 9.2f)
                    } else {
                        tv.visibility = View.GONE
                    }
                }
                row.visibility = if (byline.text.isNotBlank() || (tagAsPill && showTag)) View.VISIBLE else View.GONE
            }
        }
    }

    // ---- View tree builders per Magazine preset family ----

    private fun buildTree(
        cardView: StoryMagazineCardView,
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
        variant: String = "default",
    ) {
        cardView.resetSlots()
        when (layout) {
            StoryMagazineLayout.COVER -> buildCoverTree(cardView, role, isWide)
            StoryMagazineLayout.OVERLAP -> buildOverlapTree(cardView, isWide)
            StoryMagazineLayout.REVIEW -> buildReviewTree(cardView, isWide, isCompact)
            StoryMagazineLayout.DIGEST -> buildDigestTree(cardView, isWide, placement, isCompact)
            StoryMagazineLayout.BROADSHEET -> buildBroadsheetTree(cardView, role, isWide, isCompact)
            StoryMagazineLayout.INDEX -> buildIndexTree(cardView, isWide, placement, isCompact)
            StoryMagazineLayout.SWISS -> buildSwissTree(cardView, role, isWide, isCompact)
            StoryMagazineLayout.MASTHEAD -> buildMastheadTree(cardView, isWide, placement, isCompact)
            StoryMagazineLayout.PULLCARD -> buildPullCardTree(cardView, isWide, placement)
            StoryMagazineLayout.QUIET -> buildQuietTree(cardView, isWide, placement, isCompact)
            StoryMagazineLayout.MOSAIC -> buildMosaicTree(cardView, role, isWide, isCompact)
            StoryMagazineLayout.TINTED -> buildTintedTree(cardView, role, isWide, isCompact)
            StoryMagazineLayout.LOOKBOOK -> buildLookbookTree(cardView, isWide, isCompact)
            StoryMagazineLayout.LEAD ->
                if (role == StoryMagazineSlotRole.LEAD_HERO) {
                    buildLeadHeroTree(cardView, isWide, isCompact)
                } else {
                    buildEditorialRowTree(cardView, layout, role, isWide, placement, isCompact)
                }
            else -> buildEditorialRowTree(cardView, layout, role, isWide, placement, isCompact)
        }
    }

    private fun makeTitleView(centered: Boolean = false): TextView =
        TextView(context).apply {
            id = R.id.story_item_title
            includeFontPadding = false
            StoryCardChrome.applyBalancedHeadline(this)
            if (centered) {
                gravity = Gravity.CENTER_HORIZONTAL
                textAlignment = View.TEXT_ALIGNMENT_CENTER
            }
        }

    private fun makePreviewView(centered: Boolean = false): TextView =
        TextView(context).apply {
            includeFontPadding = false
            ellipsize = TextUtils.TruncateAt.END
            if (centered) {
                gravity = Gravity.CENTER_HORIZONTAL
                textAlignment = View.TEXT_ALIGNMENT_CENTER
            } else {
                textDirection = View.TEXT_DIRECTION_FIRST_STRONG
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            }
        }

    private fun makeMetaText(
        tabular: Boolean = false,
        mono: Boolean = false,
        italicSerif: Boolean = false,
    ): StoryBylineView =
        StoryBylineView(context, null).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
            typeface =
                when {
                    italicSerif -> typefaces.serifItalic
                    mono -> typefaces.monoRegular
                    else -> typefaces.sansRegular
                }
            if (tabular) StoryCardChrome.applyTabularNumbers(this)
        }

    private fun makeDotView(): ImageView = StoryCardChrome.makeDotView(context)

    private fun makeSiteRow(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        favSizeDp: Float = if (isWide) 14f else 13f,
        includeTime: Boolean = true,
        includeStatus: Boolean = true,
        gapDp: Float = 5.5f,
    ): LinearLayout {
        val gap = dp(gapDp)
        return LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = gap }
            val fav = StoryCardChrome.makeFaviconView(context, favSizeDp, if (favSizeDp > 15f) 4.5f else 3.5f).apply {
                (layoutParams as LinearLayout.LayoutParams).marginEnd = gap
            }
            val site =
                StoryBylineView(context, null).apply {
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    includeFontPadding = false
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
            addView(dot)
            addView(fav)
            addView(site)
            val spacer =
                View(context).apply {
                    layoutParams = LinearLayout.LayoutParams(0, 0, 1f)
                    visibility = View.GONE
                }
            addView(spacer)
            cardView.dotView = dot
            cardView.faviconView = fav
            cardView.siteNameView = site
            cardView.siteRowSpacer = spacer
            if (includeStatus) {
                val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 11.5f).apply {
                    (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f)
                }
                val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11.5f).apply {
                    (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f)
                }
                addView(shared)
                addView(saved)
                cardView.sharedIcon = shared
                cardView.savedIcon = saved
            }
            if (includeTime) {
                val time = makeMetaText(tabular = true).apply {
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        marginStart = dp(6f)
                    }
                }
                addView(time)
                cardView.topTimeView = time
            }
            cardView.siteRow = this
        }
    }

    /**
     * In StoryMagazineCardBinder.kt the Masthead tag shares the width left after the date.
     * In a narrow Mosaic pair, leave room for a few letters of the site before the ellipsis.
     */
    private fun siteWithTime(
        cardView: StoryMagazineCardView,
        row: LinearLayout,
        gap: Int,
    ): LinearLayout {
        val site = requireNotNull(cardView.siteNameView)
        val time = makeMetaText(tabular = true)
        val size = ViewGroup.LayoutParams.WRAP_CONTENT
        val timeParams = LinearLayout.LayoutParams(size, size)
        cardView.topTimeView = time
        return object : LinearLayout(context) {
            override fun onMeasure(
                widthMeasureSpec: Int,
                heightMeasureSpec: Int,
            ) {
                val bothVisible = site.visibility == VISIBLE && time.visibility == VISIBLE
                if (bothVisible) {
                    measureChild(time, widthMeasureSpec, heightMeasureSpec)
                    val room = (MeasureSpec.getSize(widthMeasureSpec) - time.measuredWidth - gap).coerceAtLeast(0)
                    // A cached row size can leave the site in StoryMagazineCardBinder.kt measured at the previous width.
                    row.forceLayout()
                    row.measure(MeasureSpec.makeMeasureSpec(room, MeasureSpec.EXACTLY), heightMeasureSpec)
                }
                val wrap =
                    bothVisible &&
                        site.measuredWidth < 2.5f * site.textSize &&
                        site.measuredWidth < Layout.getDesiredWidth(site.text, site.paint)
                orientation = if (wrap) VERTICAL else HORIZONTAL
                timeParams.marginStart = if (wrap || row.visibility != VISIBLE) 0 else gap
                timeParams.resolveLayoutDirection(layoutDirection)
                super.onMeasure(widthMeasureSpec, heightMeasureSpec)
            }
        }.apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(row, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
            addView(time, timeParams)
        }
    }

    private fun makeFooterWithOptionalTag(
        cardView: StoryMagazineCardView,
        topMarginDp: Float = 7f,
        italicSerif: Boolean = false,
    ): LinearLayout =
        LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(topMarginDp)
                }
            val left =
                makeMetaText(italicSerif = italicSerif).apply {
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    maxWidth = dp(260f)
                }
            val tag =
                StoryCardChrome.makeTagPill(context, typefaces, beside = left).apply {
                    val size = ViewGroup.LayoutParams.WRAP_CONTENT
                    layoutParams = LinearLayout.LayoutParams(size, size).apply { marginStart = dp(8f) }
                    visibility = View.GONE
                }
            addView(left)
            addView(tag)
            cardView.footerRow = this
            cardView.footerLeftView = left
            cardView.footerTagView = tag
        }

    /** M1 Standard, M2 Lead Stream, M3 Alternating, M4 Showcase, M9 Sunday Supplement. */
    private fun buildEditorialRowTree(
        cardView: StoryMagazineCardView,
        layout: StoryMagazineLayout,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
    ) {
        val horizontal = placement == "left" || placement == "right"
        // StoryMagazineCardBinder.kt splits the width with weights only for side photos. Top photos need the full width.
        val isSplit50 = horizontal && isWide && (layout == StoryMagazineLayout.ALTERNATING || role == StoryMagazineSlotRole.SUNDAY_SINGLE)
        val root =
            LinearLayout(context).apply {
                orientation = if (horizontal) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                gravity = if (horizontal && (role == StoryMagazineSlotRole.LEAD_STREAM || isSplit50)) Gravity.CENTER_VERTICAL else Gravity.TOP
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = root
        cardView.addView(root)

        val gapDp =
            when {
                isSplit50 -> 24f
                horizontal && !isWide -> 11f
                horizontal -> 20f
                else -> if (isCompact) 8f else 10f
            }

        val imgCorner =
            when (layout) {
                StoryMagazineLayout.SHOWCASE -> 13f
                StoryMagazineLayout.ALTERNATING -> 12f
                StoryMagazineLayout.SUNDAY -> 4f
                StoryMagazineLayout.LEAD -> 9f
                else -> 10f
            }
        val imgRatio =
            when {
                role == StoryMagazineSlotRole.LEAD_STREAM && !isWide && horizontal -> 4f / 3f
                layout == StoryMagazineLayout.ALTERNATING -> 16f / 10.5f
                layout == StoryMagazineLayout.SHOWCASE -> 16f / 9f
                layout == StoryMagazineLayout.SUNDAY && role == StoryMagazineSlotRole.SUNDAY_SINGLE -> 16f / 10.5f
                layout == StoryMagazineLayout.SUNDAY -> 16f / 9.5f
                !horizontal && !isWide -> 16f / 9f
                else -> 16f / 10f
            }
        val img =
            StoryCardImageView(context).apply {
                aspectRatio = imgRatio
                cornerRadiusPx = dpF(imgCorner)
                layoutParams =
                    when {
                        isSplit50 && layout == StoryMagazineLayout.SUNDAY ->
                            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.22f)
                        isSplit50 ->
                            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        horizontal && role == StoryMagazineSlotRole.LEAD_STREAM ->
                            LinearLayout.LayoutParams(dp(if (isWide) 204f else 108f), ViewGroup.LayoutParams.WRAP_CONTENT)
                        horizontal ->
                            LinearLayout.LayoutParams(dp(if (isWide) 244f else 112f), ViewGroup.LayoutParams.WRAP_CONTENT)
                        else ->
                            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        cardView.imageView = img

        val copyWrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams =
                    when {
                        horizontal -> LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        else -> LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val inset = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(3f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                marginEnd = dp(10f)
            }
            visibility = View.GONE
        }
        val spine = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(4.5f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                marginEnd = dp(10f)
            }
            visibility = View.GONE
        }
        copyWrap.addView(inset)
        copyWrap.addView(spine)
        cardView.insetBar = inset
        cardView.spineBar = spine

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        if (layout == StoryMagazineLayout.ALTERNATING || role == StoryMagazineSlotRole.SUNDAY_SINGLE) {
            val tick = View(context).apply {
                layoutParams =
                    LinearLayout.LayoutParams(dp(if (layout == StoryMagazineLayout.SUNDAY) 32f else 28f), dp(if (layout == StoryMagazineLayout.SUNDAY) 2.5f else 3f)).apply {
                        bottomMargin = dp(8f)
                    }
            }
            copy.addView(tick)
            cardView.accentTickView = tick
        }
        copy.addView(makeSiteRow(cardView, isWide))
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 4f else 6.5f)
            }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 4f else 6.5f)
            }
        }
        copy.addView(title)
        copy.addView(preview)
        copy.addView(makeFooterWithOptionalTag(cardView, topMarginDp = if (isCompact) 5f else 7f))
        copyWrap.addView(copy)
        cardView.titleView = title
        cardView.previewView = preview

        val imgLp = img.layoutParams as LinearLayout.LayoutParams
        when (placement) {
            "left" -> {
                imgLp.marginEnd = dp(gapDp)
                root.addView(img)
                root.addView(copyWrap)
            }
            "right" -> {
                imgLp.marginStart = dp(gapDp)
                root.addView(copyWrap)
                root.addView(img)
            }
            "top" -> {
                imgLp.bottomMargin = dp(gapDp)
                root.addView(img)
                root.addView(copyWrap)
            }
            else -> {
                root.addView(copyWrap)
            }
        }
    }

    /** M2 Lead + Stream hero card (storyIndex == 0). */
    private fun buildLeadHeroTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = dp(if (isCompact) 6f else 10f)
                    }
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isWide) 16f / 7.6f else 16f / 10f
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val bodyWrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(
                    dp(if (isWide) 22f else 13f),
                    dp(if (isWide) 18f else 12f),
                    dp(if (isWide) 22f else 13f),
                    dp(if (isWide) 20f else 14f),
                )
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val inset = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(3f), ViewGroup.LayoutParams.MATCH_PARENT).apply { marginEnd = dp(12f) }
        }
        bodyWrap.addView(inset)
        cardView.insetBar = inset

        val inner =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        inner.addView(makeSiteRow(cardView, isWide))
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(7f) }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(7f) }
        }
        inner.addView(title)
        inner.addView(preview)
        inner.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 8f))
        bodyWrap.addView(inner)
        surface.addView(bodyWrap)
        cardView.titleView = title
        cardView.previewView = preview
    }

    /** M5 Quiet Essay — calm medium headline, faint inline meta tucked between title & excerpt. */
    private fun buildQuietTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
    ) {
        val horizontal = placement == "left" || placement == "right"
        val root =
            LinearLayout(context).apply {
                orientation = if (horizontal) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = root
        cardView.addView(root)

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = if (horizontal) Gravity.START else Gravity.CENTER_HORIZONTAL
                layoutParams =
                    if (horizontal) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val title = makeTitleView(centered = !horizontal).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val metaRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isCompact) 4f else 6f)
                    }
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f) }
        val fav = StoryCardChrome.makeFaviconView(context, 12f, 3f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f)
        }
        val kicker =
            makeMetaText(tabular = true).apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginStart = dp(6f)
        }
        metaRow.addView(dot)
        metaRow.addView(fav)
        metaRow.addView(kicker)
        metaRow.addView(saved)
        val preview = makePreviewView(centered = !horizontal).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 5f else 8f)
            }
        }
        copy.addView(title)
        copy.addView(metaRow)
        copy.addView(preview)
        cardView.titleView = title
        cardView.siteRow = metaRow
        cardView.dotView = dot
        cardView.faviconView = fav
        cardView.kickerView = kicker
        cardView.savedIcon = saved
        cardView.previewView = preview

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (horizontal) 4f / 3f else 16f / 9.5f
            cornerRadiusPx = dpF(10f)
            layoutParams =
                if (horizontal) {
                    LinearLayout.LayoutParams(dp(172f), ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(4f) }
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
        }
        cardView.imageView = img
        val lp = img.layoutParams as LinearLayout.LayoutParams
        when (placement) {
            "left" -> {
                lp.marginEnd = dp(24f)
                root.addView(img)
                root.addView(copy)
            }
            "right" -> {
                lp.marginStart = dp(24f)
                root.addView(copy)
                root.addView(img)
            }
            "top" -> {
                lp.bottomMargin = dp(10f)
                root.addView(img)
                root.addView(copy)
            }
            "bottom" -> {
                lp.topMargin = dp(10f)
                root.addView(copy)
                root.addView(img)
            }
            else -> root.addView(copy)
        }
    }

    /** M6 Digest Stack — concentric elevated dossier card with ruled header band & tag chip. */
    private fun buildDigestTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val head = makeSiteRow(cardView, isWide).apply {
            setPadding(0, 0, 0, dp(if (isCompact) 6f else 8f))
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(head)
        cardView.headerBand = head

        val horizontal = placement == "left" || placement == "right"
        val main =
            LinearLayout(context).apply {
                orientation = if (horizontal) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isCompact) 8f else 11f)
                }
            }
        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    if (horizontal) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6f) }
        }
        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(7f) }
            }
        val tag = StoryCardChrome.makeTagPill(context, typefaces)
        foot.addView(tag)
        copy.addView(title)
        copy.addView(preview)
        copy.addView(foot)
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerRow = foot
        cardView.footerTagView = tag

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (horizontal) 16f / 10.5f else 16f / 9f
            cornerRadiusPx = dpF(if (isWide) 10f else 8f)
            layoutParams =
                if (horizontal) {
                    LinearLayout.LayoutParams(dp(200f), ViewGroup.LayoutParams.WRAP_CONTENT)
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
        }
        cardView.imageView = img
        val lp = img.layoutParams as LinearLayout.LayoutParams
        when {
            placement == "none" -> main.addView(copy)
            horizontal && placement == "left" -> {
                lp.marginEnd = dp(18f)
                main.addView(img)
                main.addView(copy)
            }
            horizontal -> {
                lp.marginStart = dp(18f)
                main.addView(copy)
                main.addView(img)
            }
            else -> {
                lp.bottomMargin = dp(9f)
                main.addView(img)
                main.addView(copy)
            }
        }
        surface.addView(main)
    }

    /** M7 Broadsheet — double masthead rule, dominant Chronicle serif lead, ruled paired/3-up columns. */
    private fun buildBroadsheetTree(
        cardView: StoryMagazineCardView,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val topRule = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(5f)).apply {
                bottomMargin = dp(12f)
            }
            visibility = View.GONE
        }
        surface.addView(topRule)
        cardView.topRuleView = topRule

        val kickerRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val fav = StoryCardChrome.makeFaviconView(context, 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val kicker =
            StoryBylineView(context, null).apply {
                typeface = typefaces.sansBold
                isAllCaps = true
                letterSpacing = 0.09f
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val spacer =
            View(context).apply {
                layoutParams = LinearLayout.LayoutParams(0, 0, 1f)
                visibility = View.GONE
            }
        val time = makeMetaText(tabular = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(6f) }
        }
        kickerRow.addView(fav)
        kickerRow.addView(kicker)
        kickerRow.addView(spacer)
        kickerRow.addView(time)
        surface.addView(kickerRow)
        cardView.siteRow = kickerRow
        cardView.faviconView = fav
        cardView.siteRowSpacer = spacer
        cardView.kickerView = kicker
        cardView.topTimeView = time

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 4f else 6f)
            }
        }
        surface.addView(title)
        cardView.titleView = title

        val img = StoryCardImageView(context).apply {
            aspectRatio =
                when (role) {
                    StoryMagazineSlotRole.BROADSHEET_LEAD -> if (isWide) 16f / 7.8f else 16f / 9.2f
                    StoryMagazineSlotRole.BROADSHEET_PAIR -> 16f / 8.5f
                    else -> 16f / 9.5f
                }
            cornerRadiusPx = dpF(2f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 6f else 8f)
            }
        }
        surface.addView(img)
        cardView.imageView = img

        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 5f else 8f)
            }
        }
        surface.addView(preview)
        cardView.previewView = preview

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isCompact) 5f else 7f)
                }
            }
        val by = makeMetaText(italicSerif = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(6f) }
        foot.addView(by)
        foot.addView(dot)
        surface.addView(foot)
        cardView.footerRow = foot
        cardView.footerLeftView = by
        cardView.dotView = dot
    }

    /** M8 Literary Review — centered small-caps kicker, italic Chronicle headline, slender ornament. */
    private fun buildReviewTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val kickerWrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val fav = StoryCardChrome.makeFaviconView(context, 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val kicker =
            StoryBylineView(context, null).apply {
                typeface = typefaces.sansBold
                isAllCaps = true
                letterSpacing = 0.16f
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                gravity = Gravity.CENTER_HORIZONTAL
                includeFontPadding = false
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        kickerWrap.addView(fav)
        kickerWrap.addView(kicker)
        surface.addView(kickerWrap)
        cardView.siteRow = kickerWrap
        cardView.faviconView = fav
        cardView.kickerView = kicker

        val textPad = dp(if (isWide) 40f else 8f)
        val title = makeTitleView(centered = true).apply {
            setPadding(textPad, 0, textPad, 0)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (isCompact) 6f else 10f)
            }
        }
        surface.addView(title)
        cardView.titleView = title

        val orn = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(34f), hairline()).apply {
                topMargin = dp(if (isCompact) 8f else 11f)
                bottomMargin = dp(if (isCompact) 8f else 11f)
            }
        }
        surface.addView(orn)
        cardView.ornamentView = orn

        val imgPad = dp(if (isWide) 36f else 0f)
        val img = StoryCardImageView(context).apply {
            aspectRatio = 3f / 1.85f
            cornerRadiusPx = dpF(2f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                marginStart = imgPad
                marginEnd = imgPad
                bottomMargin = dp(if (isCompact) 7f else 10f)
            }
        }
        surface.addView(img)
        cardView.imageView = img

        val preview = makePreviewView(centered = true).apply {
            setPadding(textPad, 0, textPad, 0)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(preview)
        cardView.previewView = preview

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isCompact) 6f else 10f)
                }
            }
        val by =
            makeMetaText(tabular = true).apply {
                letterSpacing = 0.08f
                gravity = Gravity.CENTER
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(6f) }
        foot.addView(dot)
        cardView.dotView = dot
        foot.addView(by)
        surface.addView(foot)
        cardView.footerRow = foot
        cardView.footerLeftView = by
    }

    /** M10 Editorial Index — dedicated left margin numeral gutter + mono kicker. */
    private fun buildIndexTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.TOP
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val num =
            TextView(context).apply {
                typeface = typefaces.monoBold
                includeFontPadding = false
                StoryCardChrome.applyTabularNumbers(this)
                layoutParams = LinearLayout.LayoutParams(dp(if (isWide) 56f else 34f), ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    marginEnd = dp(if (isWide) 14f else 8f)
                    topMargin = dp(1f)
                }
            }
        surface.addView(num)
        cardView.indexView = num

        val rightCol =
            LinearLayout(context).apply {
                orientation = if (isWide && placement == "right") LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    if (isWide && placement == "right") {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val kickerRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f) }
        val fav = StoryCardChrome.makeFaviconView(context, 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val kicker =
            StoryBylineView(context, null).apply {
                typeface = typefaces.monoRegular
                isAllCaps = true
                letterSpacing = 0.06f
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val spacer =
            View(context).apply {
                layoutParams = LinearLayout.LayoutParams(0, 0, 1f)
                visibility = View.GONE
            }
        val clock = makeMetaText(tabular = true, mono = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(6f) }
        }
        kickerRow.addView(dot)
        kickerRow.addView(fav)
        kickerRow.addView(kicker)
        kickerRow.addView(spacer)
        kickerRow.addView(clock)
        copy.addView(kickerRow)
        cardView.siteRow = kickerRow
        cardView.dotView = dot
        cardView.faviconView = fav
        cardView.siteRowSpacer = spacer
        cardView.kickerView = kicker
        cardView.topTimeView = clock

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(if (isCompact) 3f else 5f) }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(if (isCompact) 3f else 5f) }
        }
        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(5f) }
            }
        val author = makeMetaText().apply { layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(6f) }
        foot.addView(author)
        foot.addView(saved)
        copy.addView(title)
        copy.addView(preview)
        copy.addView(foot)
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerRow = foot
        cardView.footerLeftView = author
        cardView.savedIcon = saved

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isWide && placement == "right") 16f / 10f else 16f / 9f
            cornerRadiusPx = dpF(4f)
            layoutParams =
                if (isWide && placement == "right") {
                    LinearLayout.LayoutParams(dp(210f), ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(18f) }
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8f) }
                }
        }
        cardView.imageView = img
        rightCol.addView(copy)
        if (placement != "none") rightCol.addView(img)
        surface.addView(rightCol)
    }

    /** M11 Masthead — 3dp solid site top rule + uppercase wordmark header + tinted topic tag. */
    private fun buildMastheadTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        placement: String,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val mastRow = makeSiteRow(cardView, isWide, favSizeDp = if (isWide) 18f else 15f, includeTime = false, includeStatus = false).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val tag =
            StoryCardChrome.makeTagPill(context, typefaces, beside = cardView.siteNameView).apply {
                val size = ViewGroup.LayoutParams.WRAP_CONTENT
                layoutParams = LinearLayout.LayoutParams(size, size).apply { marginStart = dp(6f) }
            }
        mastRow.addView(tag)
        val band =
            siteWithTime(cardView, mastRow, dp(7f)).apply {
                setPadding(dp(12f), dp(8f), dp(12f), dp(8f))
            }
        surface.addView(band)
        cardView.headerBand = band
        cardView.topTagView = tag

        val horizontal = placement == "left" || placement == "right"
        val body =
            LinearLayout(context).apply {
                orientation = if (horizontal) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                setPadding(dp(12f), dp(if (isCompact) 8f else 11f), dp(12f), 0)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    if (horizontal) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6f) }
        }
        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(7f) }
            }
        val by = makeMetaText().apply { layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(6f) }
        val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        foot.addView(by)
        foot.addView(saved)
        foot.addView(shared)
        copy.addView(title)
        copy.addView(preview)
        copy.addView(foot)
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerRow = foot
        cardView.footerLeftView = by
        cardView.savedIcon = saved
        cardView.sharedIcon = shared

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (horizontal) 4f / 2.8f else 16f / 9f
            cornerRadiusPx = dpF(6f)
            layoutParams =
                if (horizontal) {
                    LinearLayout.LayoutParams(dp(224f), ViewGroup.LayoutParams.WRAP_CONTENT)
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
        }
        cardView.imageView = img
        val lp = img.layoutParams as LinearLayout.LayoutParams
        when {
            placement == "none" -> body.addView(copy)
            horizontal && placement == "left" -> {
                lp.marginEnd = dp(20f)
                body.addView(img)
                body.addView(copy)
            }
            horizontal -> {
                lp.marginStart = dp(20f)
                body.addView(copy)
                body.addView(img)
            }
            else -> {
                lp.bottomMargin = dp(9f)
                body.addView(img)
                body.addView(copy)
            }
        }
        surface.addView(body)
    }

    /** NEW Swiss Issue — architectural 1.5dp bordered grid cells with uppercase meta & sharp imagery. */
    private fun buildSwissTree(
        cardView: StoryMagazineCardView,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val topRow = makeSiteRow(cardView, isWide, includeTime = true)
        surface.addView(topRow)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (role == StoryMagazineSlotRole.LEAD_HERO) 16f / 8.5f else 16f / 10f
            cornerRadiusPx = 0f
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(8f)
                    bottomMargin = dp(8f)
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isCompact) 4f else 6f)
                }
        }
        surface.addView(preview)
        cardView.previewView = preview

        surface.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 8f))
    }

    /** NEW Lookbook — gallery mat 60/40 horizontal photo + editorial copy spread (stacks on phone). */
    private fun buildLookbookTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = if (isWide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                gravity = if (isWide) Gravity.CENTER_VERTICAL else Gravity.TOP
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isWide) 4f / 3f else 16f / 10f
            cornerRadiusPx = dpF(8f)
            layoutParams =
                if (isWide) {
                    LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.58f).apply { marginEnd = dp(18f) }
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = dp(10f)
                    }
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    if (isWide) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.42f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        copy.addView(makeSiteRow(cardView, isWide, includeTime = true))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(6f)
                }
        }
        copy.addView(title)
        cardView.titleView = title
        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isCompact) 4f else 7f)
                }
        }
        copy.addView(preview)
        cardView.previewView = preview
        copy.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 8f))
        surface.addView(copy)
    }

    /** M12 Tinted Spread — concentric hue-washed adaptive hero split + 2-up pairs. */
    private fun buildTintedTree(
        cardView: StoryMagazineCardView,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val isSplitHero = isWide && role == StoryMagazineSlotRole.TINTED_HERO
        val surface =
            LinearLayout(context).apply {
                orientation = if (isSplitHero) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                gravity = if (isSplitHero) Gravity.CENTER_VERTICAL else Gravity.TOP
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isSplitHero) 16f / 10f else 16f / 9.2f
            cornerRadiusPx = dpF(9f)
            layoutParams =
                if (isSplitHero) {
                    LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.25f).apply { marginEnd = dp(18f) }
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { bottomMargin = dp(if (isCompact) 7f else 10f) }
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                if (isSplitHero) {
                    setPadding(0, dp(6f), dp(8f), dp(6f))
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                } else {
                    setPadding(dp(5f), dp(1f), dp(5f), dp(5f))
                    layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
            }
        copy.addView(makeSiteRow(cardView, isWide))
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6f) }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(5.5f) }
        }
        copy.addView(title)
        copy.addView(preview)
        copy.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 7f))
        surface.addView(copy)
        cardView.titleView = title
        cardView.previewView = preview
    }

    /** M13 Color Pull-Card — sculptural spine + domain pill beside flush photo or colored pull-quote block. */
    private fun buildPullCardTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
        placement: String = "right",
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = if (isWide) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                if (isWide) minimumHeight = dp(184f)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isWide) 4f / 3f else 16f / 9f
            layoutParams =
                if (isWide) {
                    LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 0.95f)
                } else {
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
            if (isWide) minimumHeight = dp(184f)
        }
        cardView.imageView = img

        val leftPanel =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(
                    dp(if (isWide) 14f else 10f),
                    dp(if (isWide) 18f else 12f),
                    dp(if (isWide) 18f else 12f),
                    dp(if (isWide) 16f else 12f),
                )
                layoutParams =
                    if (isWide) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.15f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val spine = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(5f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                marginEnd = dp(if (isWide) 14f else 10f)
            }
        }
        leftPanel.addView(spine)
        cardView.spineBar = spine

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val chip =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = dp(7f)
                }
            }
        val fav = StoryCardChrome.makeFaviconView(context, 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val pill = StoryCardChrome.makeTagPill(context, typefaces).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        chip.addView(fav)
        chip.addView(pill)
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(6f)
            }
        }
        copy.addView(chip)
        copy.addView(title)
        copy.addView(preview)
        copy.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, 0, 1f) })

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(8f)
                }
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f) }
        val meta =
            makeMetaText(tabular = true).apply {
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        foot.addView(dot)
        foot.addView(meta)
        foot.addView(shared)
        foot.addView(saved)
        copy.addView(foot)
        leftPanel.addView(copy)
        cardView.siteChip = chip
        cardView.faviconView = fav
        cardView.domainPill = pill
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerRow = foot
        cardView.dotView = dot
        cardView.footerLeftView = meta
        cardView.sharedIcon = shared
        cardView.savedIcon = saved

        val quotePanel =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(
                    dp(if (isWide) 22f else 16f),
                    dp(if (isWide) 20f else 14f),
                    dp(if (isWide) 22f else 16f),
                    dp(if (isWide) 20f else 14f),
                )
                layoutParams =
                    if (isWide) {
                        LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 0.95f)
                    } else {
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
                visibility = View.GONE
            }
        val qMark =
            TextView(context).apply {
                text = "“"
                typeface = typefaces.serifRegular
                textSize = if (isWide) 36f else 28f
                includeFontPadding = false
                setPadding(0, 0, 0, dp(-4f).coerceAtLeast(0))
            }
        val qText =
            TextView(context).apply {
                typeface = typefaces.serifItalic
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                setLineSpacing(0f, 1.32f)
            }
        quotePanel.addView(qMark)
        quotePanel.addView(qText)
        cardView.quotePanel = quotePanel
        cardView.quoteMarkView = qMark
        cardView.quoteTextView = qText

        if (isWide && placement == "left") {
            surface.addView(img)
            surface.addView(quotePanel)
            surface.addView(leftPanel)
        } else if (isWide) {
            surface.addView(leftPanel)
            surface.addView(img)
            surface.addView(quotePanel)
        } else {
            surface.addView(img)
            surface.addView(leftPanel)
            surface.addView(quotePanel)
        }
    }

    /** M14 Cover Story — full-bleed cinema hero & paired 4:3 covers with frosted pills & scrim. */
    private fun buildCoverTree(
        cardView: StoryMagazineCardView,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
    ) {
        val isHero = role == StoryMagazineSlotRole.COVER_HERO
        val host =
            AspectFrameLayout(context).apply {
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = host
        cardView.aspectHost = host
        cardView.addView(host)

        val photo = StoryCardImageView(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        val scrim = View(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        host.addView(photo)
        host.addView(scrim)
        cardView.imageView = photo

        val padH = dp(if (isHero && isWide) 20f else if (isWide) 15f else 13f)
        val padV = dp(if (isHero && isWide) 16f else if (isWide) 12f else 11f)
        val overlay =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(padH, padV, padH, padV)
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        host.addCoverOverlay(overlay)

        // StoryMagazineCardBinder.kt places coverOutlineView above overlay so the theme-background read veil
        // washes photo, scrim, pills, favicon, title, and byline smoothly together inside the rounded card.
        val outline = View(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        host.addView(outline)
        cardView.coverOutlineView = outline

        val topRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val pill =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(5f), dp(3.5f), dp(10f), dp(3.5f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val fav = StoryCardChrome.makeFaviconView(context, 14f, 3.5f).apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5.5f) }
        val site = TextView(context).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
        }
        pill.addView(fav)
        pill.addView(site)
        topRow.addView(StoryCardChrome.coverSiteSlot(pill))
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(6f) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 12f).apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(6f) }
        val topTag = StoryCardChrome.makeTagPill(context, typefaces).apply { maxWidth = dp(if (isHero && isWide) 260f else 130f) }
        topRow.addView(dot)
        topRow.addView(saved)
        topRow.addView(topTag)
        overlay.addView(topRow)
        cardView.siteRow = topRow
        cardView.siteChip = pill
        cardView.faviconView = fav
        cardView.siteNameView = site
        cardView.dotView = dot
        cardView.savedIcon = saved
        cardView.topTagView = topTag

        overlay.addView(View(context).apply { layoutParams = LinearLayout.LayoutParams(0, 0, 1f) })

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(5.5f) }
        }
        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(5.5f) }
            }
        val meta = makeMetaText(tabular = true)
        foot.addView(meta)
        overlay.addView(title)
        overlay.addView(preview)
        overlay.addView(foot)
        StoryCardChrome.bindCoverScrim(scrim, title)
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerRow = foot
        cardView.footerLeftView = meta
    }

    /** M15 Flipboard Mosaic — 1-2-3 adaptive editorial bento (phone: hero -> 2-up pair -> horizontal rows). */
    private fun buildMosaicTree(
        cardView: StoryMagazineCardView,
        role: StoryMagazineSlotRole,
        isWide: Boolean,
        isCompact: Boolean,
    ) {
        val isSplitHero = role == StoryMagazineSlotRole.MOSAIC_HERO && isWide
        val isPhoneRow = role == StoryMagazineSlotRole.MOSAIC_PHONE_ROW
        val surface =
            LinearLayout(context).apply {
                orientation = if (isSplitHero || isPhoneRow) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio =
                when {
                    isSplitHero -> 16f / 10f
                    isPhoneRow -> 1f
                    role == StoryMagazineSlotRole.MOSAIC_PAIR -> 16f / 9f
                    else -> 16f / 10f
                }
            layoutParams =
                when {
                    isSplitHero -> LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.4f)
                    isPhoneRow -> LinearLayout.LayoutParams(dp(96f), dp(96f))
                    else -> LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val padH =
            when {
                isSplitHero -> dp(22f)
                role == StoryMagazineSlotRole.MOSAIC_HERO -> dp(14f)
                role == StoryMagazineSlotRole.MOSAIC_PAIR && !isWide -> dp(9f)
                role == StoryMagazineSlotRole.MOSAIC_PAIR -> dp(15f)
                isPhoneRow -> dp(11f)
                else -> dp(13f)
            }
        val padV =
            when {
                isSplitHero -> dp(20f)
                role == StoryMagazineSlotRole.MOSAIC_HERO -> dp(12f)
                role == StoryMagazineSlotRole.MOSAIC_PAIR && !isWide -> dp(8f)
                isPhoneRow -> dp(9f)
                else -> dp(if (isCompact) 9f else 12f)
            }
        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = if (isSplitHero || isPhoneRow) Gravity.CENTER_VERTICAL else Gravity.TOP
                setPadding(padH, padV, padH, padV)
                layoutParams =
                    when {
                        isSplitHero -> LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        isPhoneRow -> LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                        else -> LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    }
            }
        val phonePair = !isWide && role == StoryMagazineSlotRole.MOSAIC_PAIR
        val row =
            makeSiteRow(
                cardView,
                isWide,
                favSizeDp = if (phonePair) 11.5f else 13f,
                includeTime = !phonePair,
                gapDp = if (phonePair) 3f else 5.5f,
            )
        copy.addView(if (phonePair) siteWithTime(cardView, row, dp(6f)) else row)
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(if (!isWide && role == StoryMagazineSlotRole.MOSAIC_PAIR) 4f else 6f)
            }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(5f) }
        }
        copy.addView(title)
        copy.addView(preview)
        copy.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 7f))
        surface.addView(copy)
        cardView.titleView = title
        cardView.previewView = preview
    }

    /** M16 Overlapping Card — wide photography overlapped by lifted Chronicle-serif sheet + seam pill. */
    private fun buildOverlapTree(
        cardView: StoryMagazineCardView,
        isWide: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                clipChildren = false
                clipToPadding = false
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            aspectRatio = if (isWide) 16f / 8.2f else 16f / 9.5f
            cornerRadiusPx = dpF(if (isWide) 16f else 13f)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val sheetHolder =
            FrameLayout(context).apply {
                clipChildren = false
                clipToPadding = false
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val sheetInner =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(10f)
                }
            }
        sheetInner.addView(makeSiteRow(cardView, isWide))
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6f) }
        }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6f) }
        }
        sheetInner.addView(title)
        sheetInner.addView(preview)
        sheetInner.addView(makeFooterWithOptionalTag(cardView, topMarginDp = 7f))
        sheetHolder.addView(sheetInner)

        val seamPill = StoryCardChrome.makeTagPill(context, typefaces).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP or Gravity.START)
        }
        sheetHolder.addView(seamPill)

        surface.addView(sheetHolder)
        cardView.overlapSheet = sheetHolder
        cardView.overlapSheetInner = sheetInner
        cardView.seamPill = seamPill
        cardView.titleView = title
        cardView.previewView = preview
    }

    companion object {
        /**
         * StoryMagazineCardBinder.kt dims the entire card surface as one unified alpha layer using the
         * single five-step linear scale in ReaderTextStyle.kt (1.0f unread; 0.88 / 0.68 / 0.48 / 0.30 / 0.12 read).
         */
        internal fun readCardAlpha(
            readChoice: String?,
            isRead: Boolean,
        ): Float = StoryCardChrome.readCardAlpha(readChoice, isRead)
    }
}
