package com.newsblur.database

import android.content.Context
import android.graphics.Color
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.drawable.ColorDrawable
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
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.view.AspectFrameLayout
import com.newsblur.view.StoryBylineView
import com.newsblur.view.StoryCardImageView
import kotlin.math.roundToInt

/**
 * StoryGridCardBinder.kt builds and binds all 16 Grid presets (`G1`..`G16`) for StoryViewAdapter.kt,
 * honoring every `sg_*` fine-grained preference, four-theme StoryCardPalette.kt tokens, concentric
 * corner radii, no-image fallbacks, and live read-state updates.
 */
class StoryGridCardBinder(
    private val context: Context,
    private val appearance: ReaderAppearance,
    private val typefaces: StoryCardTypefaces,
) {
    fun currentLayout(): StoryGridCardLayout = StoryGridCardLayout.of(appearance.value("sg_card"))

    private fun dp(v: Float): Int = StoryCardChrome.dp(context, v)

    private fun dpF(v: Float): Float = StoryCardChrome.dpF(context, v)

    private fun hairline(): Int = StoryCardChrome.hairlinePx(context)

    internal fun bind(
        cardView: StoryGridCardView,
        data: StoryCardBindData,
        isPhone: Boolean,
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
        val variant = appearance.value("sg_variant")
        val layout =
            when {
                rawLayout == StoryGridCardLayout.STANDARD && variant == "top-rail" -> StoryGridCardLayout.TOP_RAIL
                rawLayout == StoryGridCardLayout.FRAMED && variant == "gallery-mat" -> StoryGridCardLayout.GALLERY
                else -> rawLayout
            }
        val aspect = StoryGridCardLayout.imageAspectRatio(appearance.value("sg_aspect"))
        val sgPreview = appearance.value("sg_preview")
        val sgBar = appearance.value("sg_bar")
        val sgSize = appearance.value("sg_size")
        val sgTitle = appearance.value("sg_title")
        val sgSiteIcon = appearance.isOn("sg_siteicon")
        val sgSite = appearance.isOn("sg_site")
        val sgAuthor = appearance.isOn("sg_author")
        val sgTime = appearance.isOn("sg_time")
        val sgTag = appearance.isOn("sg_tag")
        val sgMsize = appearance.value("sg_msize")
        val sgPsize = appearance.value("sg_psize")
        val sgRead = appearance.value("sg_read")
        val sgHeight = appearance.value("sg_height")
        val sgSpacing = appearance.value("sg_spacing")

        if (cardView.builtLayout != layout || cardView.builtVariant != variant || cardView.builtIsPhone != isPhone) {
            buildTree(cardView, layout, isPhone, variant)
            cardView.builtLayout = layout
            cardView.builtVariant = variant
            cardView.builtIsPhone = isPhone
        }

        val allowImage = aspect > 0f
        val hasImage = allowImage && !data.thumbnailUrl.isNullOrBlank() && !imageFailed
        cardView.lastBindData = data
        cardView.lastReadChoice = sgRead
        cardView.lastHasImage = hasImage

        val p = data.palette
        val s1 = data.siteColor
        val s2 = data.siteColor2
        val padScale = SpacingStyle.densityScaleFor(sgSpacing).coerceIn(0.62f, 1.45f)
        val minHeightPx = dp(StoryGridCardLayout.cardMinHeightDp(sgHeight, isPhone).toFloat())

        val sitePres = StoryCardChrome.resolveCardSitePresentation(sgSiteIcon, sgSite, data.singleFeed, data.siteTitle)
        val showAuthor = sgAuthor && data.author.isNotBlank()
        val showTime = sgTime && data.shortTime.isNotBlank()
        val showClock = sgTime && data.clockTime.isNotBlank()
        val showTag = sgTag && data.tag.isNotBlank()

        val isSerif = layout == StoryGridCardLayout.GAZETTE || layout == StoryGridCardLayout.POLAROID
        val isMono = layout == StoryGridCardLayout.TERMINAL || layout == StoryGridCardLayout.FOLIO
        val isFullPoster = layout == StoryGridCardLayout.POSTER && (!hasImage || variant == "full-poster")

        val surface = cardView.surface ?: return
        val cardMin =
            when {
                minHeightPx > 0 -> minHeightPx
                layout == StoryGridCardLayout.BENTO -> dp(if (isPhone) 144f else 178f)
                layout == StoryGridCardLayout.SIDECAR -> dp(if (isPhone) 96f else 112f)
                else -> 0
            }
        surface.minimumHeight = cardMin
        surface.rotation =
            if (layout == StoryGridCardLayout.POLAROID && variant == "tilted") {
                if (data.storyIndex % 2 == 0) -1.2f else 1.2f
            } else {
                0f
            }

        // Configure card outer surface, corners, stroke, and elevation.
        styleSurface(cardView, surface, layout, p, s1, s2, hasImage, isPhone, padScale, cardMin, variant)

        cardView.sidecarBar?.let { bar ->
            if (layout == StoryGridCardLayout.SIDECAR && !hasImage) {
                bar.visibility = View.VISIBLE
                bar.setBackgroundColor(p.visibleBarColor(s1))
            } else {
                bar.visibility = View.GONE
            }
        }

        when (sgBar) {
            "inset" -> cardView.insetBar = StoryCardChrome.siteBar(cardView, surface, sgBar, cardView.insetBar)
            "rail" -> cardView.topRail = StoryCardChrome.siteBar(cardView, surface, sgBar, cardView.topRail)
            "spine" -> cardView.spineBar = StoryCardChrome.siteBar(cardView, surface, sgBar, cardView.spineBar)
            else -> StoryCardChrome.siteBar(cardView, surface, "none", null)
        }

        // Configure top rail & no-image stripe.
        cardView.topRail?.let { rail ->
            if (sgBar == "rail") {
                rail.visibility = View.VISIBLE
                rail.background = StoryCardChrome.dualToneRail(p.visibleBarColor(s1), p.visibleBarColor(s2))
            } else {
                rail.visibility = View.GONE
            }
        }
        cardView.noImgStripe?.let { stripe ->
            if (layout == StoryGridCardLayout.STANDARD && !hasImage && sgBar != "none" && sgBar != "rail") {
                stripe.visibility = View.VISIBLE
                stripe.background = StoryCardChrome.gradientBox(intArrayOf(p.visibleBarColor(s1), p.visibleBarColor(s2)), GradientDrawable.Orientation.LEFT_RIGHT)
                stripe.alpha = 0.85f
            } else {
                stripe.visibility = View.GONE
            }
        }
        cardView.doubleTopRule?.background = StoryCardChrome.doubleRuleDrawable(p.ruleStrong, hairline(), hairline())

        // Configure vertical inset or spine site color bars (honoring sg_bar override across card presets).
        cardView.insetBar?.let { bar ->
            if (sgBar == "inset") {
                bar.visibility = View.VISIBLE
                bar.background = StoryCardChrome.roundedBox(p.visibleBarColor(s1), dpF(99f))
            } else {
                bar.visibility = View.GONE
            }
        }
        cardView.spineBar?.let { bar ->
            if (sgBar == "spine") {
                bar.visibility = View.VISIBLE
                bar.background = StoryCardChrome.gradientBox(intArrayOf(p.visibleBarColor(s1), p.visibleBarColor(s2)), GradientDrawable.Orientation.TOP_BOTTOM, dpF(99f))
            } else {
                bar.visibility = View.GONE
            }
        }

        // Bind photo or no-image fallback.
        val img = cardView.imageView
        if (img != null) {
            if (hasImage) {
                img.visibility = View.VISIBLE
                img.setBackgroundColor(p.imagePlaceholder(s1))
                val isFullBleed = layout == StoryGridCardLayout.COVER || layout == StoryGridCardLayout.GLASS
                if (!isFullBleed && layout != StoryGridCardLayout.BENTO && layout != StoryGridCardLayout.SIDECAR) {
                    img.aspectRatio = aspect
                } else if (layout == StoryGridCardLayout.BENTO) {
                    val side = dp(if (isPhone) 46f else 68f)
                    val targetH = (side / aspect).roundToInt().coerceAtLeast(1)
                    val lp = img.layoutParams
                    if (lp.width != side || lp.height != targetH) {
                        lp.width = side
                        lp.height = targetH
                        img.layoutParams = lp
                    }
                }
                img.outlineColor = if (isFullBleed || layout == StoryGridCardLayout.SIDECAR) 0 else p.imgOutline
                img.tone = if (layout == StoryGridCardLayout.TERMINAL) StoryCardImageView.Tone.TERMINAL else StoryCardImageView.Tone.NORMAL
                if (layout == StoryGridCardLayout.COVER && variant == "duotone") {
                    img.colorFilter = PorterDuffColorFilter(ColorUtils.setAlphaComponent(s1, 95), PorterDuff.Mode.SRC_ATOP)
                } else if (layout != StoryGridCardLayout.TERMINAL) {
                    img.colorFilter = null
                }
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
                img.colorFilter = null
                img.onImageFailed = null
                clearThumbnail(img)
                img.visibility = View.GONE
            }
        }
        cardView.imageTopDivider?.apply {
            visibility = if (hasImage) View.VISIBLE else View.GONE
            setBackgroundColor(p.border)
        }

        // StoryGridCardBinder.kt uses the preview once, either as a quote in a missing image's place or below the title.
        val useQuote = !hasImage && allowImage && sgPreview != "title" && data.preview.isNotBlank()
        val showPlate = useQuote && cardView.noImgPlate != null
        val showGlassQuote = useQuote && layout == StoryGridCardLayout.GLASS
        cardView.noImgPlate?.let { plate ->
            if (showPlate) {
                plate.visibility = View.VISIBLE
                plate.aspectRatio = aspect
                val isGallery = layout == StoryGridCardLayout.GALLERY
                val plateRadius = dpF(if (isGallery) 8f else 10f)
                plate.cornerRadiusPx = plateRadius
                plate.background =
                    if (isGallery) {
                        StoryCardChrome.roundedBox(p.siteTint(s1), plateRadius, p.siteTintBorder(s1), hairline())
                    } else {
                        StoryCardChrome.roundedBox(p.surfaceSoft, plateRadius, p.border, hairline())
                    }
                cardView.noImgPlateTag?.let { tv ->
                    StoryCardChrome.styleTagPill(
                        tv,
                        if (showTag) data.tag else "",
                        p.pillBg,
                        if (isGallery) p.siteInk(s1) else p.textSec,
                        radiusDp = 4f,
                        textSizeSp = if (isPhone) 8.5f else 9.5f,
                    )
                }
                cardView.noImgPlateQuote?.apply {
                    text = if (isGallery) data.preview else StoryCardChrome.pullQuote(data.preview)
                    typeface = if (isGallery) typefaces.serifRegular else typefaces.serifItalic
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 10f else 12.2f, sgPsize, data.textScale)
                    previewLines = StoryCardChrome.previewMaxLines(sgPreview, if (isPhone) 3 else 4, 0, true)
                }
            } else {
                plate.visibility = View.GONE
            }
        }

        // Bind preset-specific top/site/kicker/index lines.
        bindHeaderAndMeta(
            cardView = cardView,
            layout = layout,
            data = data,
            p = p,
            s1 = s1,
            hasImage = hasImage,
            isPhone = isPhone,
            sitePres = sitePres,
            showTime = showTime,
            showClock = showClock,
            showTag = showTag,
            sgMsize = sgMsize,
            bindFavicon = bindFavicon,
            clearFavicon = clearFavicon,
        )

        // StoryGridCardBinder.kt keeps the Poster tag above the title on both kinds of card.
        cardView.bodyTagView?.let { tv ->
            if (showTag) {
                val fg = if (!isFullPoster) p.textSec else StoryCardPalette.foregroundOn(s1)
                val pillBg = if (!isFullPoster) p.pillBg else ColorUtils.setAlphaComponent(fg, 46)
                StoryCardChrome.styleTagPill(tv, data.tag, pillBg, fg, radiusDp = 4f, textSizeSp = if (isPhone) 8.5f else 9.5f)
            } else {
                tv.visibility = View.GONE
            }
        }

        // Bind Title.
        cardView.titleView?.let { tv ->
            tv.text = data.title
            val baseTitleSp =
                when (layout) {
                    StoryGridCardLayout.COMPACT -> if (isPhone) 12f else 13.5f
                    StoryGridCardLayout.FRAMED -> if (isPhone) 12.8f else 15.2f
                    StoryGridCardLayout.BENTO -> if (isPhone) 12.5f else 14.8f
                    StoryGridCardLayout.GAZETTE -> if (isPhone) 13f else 15.8f
                    StoryGridCardLayout.TERMINAL -> if (isPhone) 12.2f else 13.8f
                    StoryGridCardLayout.TOP_RAIL, StoryGridCardLayout.SPINE ->
                        if (!hasImage) (if (isPhone) 13.5f else 16.5f) else (if (isPhone) 12.8f else 14.8f)
                    StoryGridCardLayout.POSTER ->
                        if (!hasImage) (if (isPhone) 14f else 17.5f) else (if (isPhone) 12.8f else 14.8f)
                    StoryGridCardLayout.COVER -> if (isPhone) 12.6f else 15.2f
                    StoryGridCardLayout.GLASS -> if (isPhone) 11.8f else 13.8f
                    StoryGridCardLayout.GALLERY, StoryGridCardLayout.POLAROID -> if (isPhone) 11.8f else 13.6f
                    StoryGridCardLayout.SIDECAR -> if (isPhone) 12.6f else 14.4f
                    StoryGridCardLayout.COLORHEAD -> if (isPhone) 13f else 15f
                    else -> if (isPhone) 12.8f else 14.8f
                }
            tv.textSize = StoryCardChrome.scaledSp(baseTitleSp, sgSize, data.textScale)
            tv.typeface =
                StoryCardChrome.resolveTitleTypeface(
                    typefaces = typefaces,
                    weight = sgTitle,
                    readChoice = sgRead,
                    isRead = data.isRead,
                    serif = isSerif,
                )
            tv.letterSpacing = if (layout == StoryGridCardLayout.FOLIO) -0.02f else -0.01f
            tv.maxLines =
                when (layout) {
                    StoryGridCardLayout.COMPACT, StoryGridCardLayout.BORDERLESS,
                    StoryGridCardLayout.GLASS, StoryGridCardLayout.GALLERY -> if (!hasImage && layout == StoryGridCardLayout.COMPACT) 3 else 2
                    StoryGridCardLayout.TOP_RAIL, StoryGridCardLayout.POSTER -> if (!hasImage) 4 else 3
                    else -> 3
                }
            if (layout == StoryGridCardLayout.COVER) {
                tv.setShadowLayer(dpF(5f), 0f, dpF(1f), 0x60000000)
            } else {
                tv.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
            }
        }

        // Bind Preview excerpt (expanding smoothly on text-only cards so there are never hollow voids).
        cardView.previewView?.let { tv ->
            val baseWithImg =
                when (layout) {
                    StoryGridCardLayout.COMPACT, StoryGridCardLayout.GLASS -> 1
                    StoryGridCardLayout.BENTO -> 3
                    else -> 2
                }
            val baseNoImg =
                when (layout) {
                    StoryGridCardLayout.COMPACT, StoryGridCardLayout.POSTER -> 4
                    StoryGridCardLayout.GAZETTE, StoryGridCardLayout.LEDGER -> if (isPhone) 5 else 7
                    StoryGridCardLayout.COVER -> 3
                    else -> if (isPhone) 5 else 6
                }
            val computedLines =
                when {
                    showPlate || showGlassQuote -> 0
                    else -> StoryCardChrome.previewMaxLines(sgPreview, baseWithImg, baseNoImg, hasImage)
                }
            if (computedLines <= 0 || data.preview.isBlank()) {
                tv.visibility = View.GONE
            } else {
                tv.visibility = View.VISIBLE
                tv.text = data.preview
                tv.maxLines = computedLines
                val basePrevSp =
                    when (layout) {
                        StoryGridCardLayout.COMPACT -> if (isPhone) 10.5f else 11.4f
                        StoryGridCardLayout.GLASS -> if (isPhone) 10f else 11f
                        StoryGridCardLayout.GAZETTE -> if (isPhone) 10.8f else 12.2f
                        StoryGridCardLayout.FOLIO, StoryGridCardLayout.TERMINAL -> if (isPhone) 10.6f else 11.8f
                        StoryGridCardLayout.STANDARD -> if (!hasImage && !isPhone) 13f else if (isPhone) 11f else 12.4f
                        else -> if (isPhone) 11f else 12.4f
                    }
                tv.textSize = StoryCardChrome.scaledSp(basePrevSp, sgPsize, data.textScale)
                tv.typeface = if (isSerif) typefaces.serifRegular else typefaces.sansRegular
                tv.setLineSpacing(0f, if (isSerif) 1.32f else if (!hasImage) 1.30f else 1.24f)
            }
        }

        // Bind Split Glass (G15) no-image upper quote.
        if (layout == StoryGridCardLayout.GLASS) {
            cardView.glassSpacer?.visibility = if (showGlassQuote) View.GONE else View.VISIBLE
            cardView.glassQuoteWrap?.visibility = if (showGlassQuote) View.VISIBLE else View.GONE
            if (showGlassQuote) {
                cardView.glassQuoteView?.apply {
                    text = StoryCardChrome.pullQuote(data.preview)
                    typeface = typefaces.serifItalic
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 10f else 13f, sgPsize, data.textScale)
                    maxLines = StoryCardChrome.previewMaxLines(sgPreview, if (isPhone) 3 else 4, 0, true)
                }
            }
            val darkGlass = variant == "dark-glass"
            cardView.glassDrawer?.background =
                StoryCardChrome.roundedBox(
                    if (darkGlass) 0xDB1C1C20.toInt() else p.glassBg,
                    dpF(10f),
                    if (darkGlass) 0x28FFFFFF else p.glassBorder,
                    hairline(),
                )
        }

        // Bind Footer / Masthead row.
        bindFooter(
            cardView = cardView,
            layout = layout,
            data = data,
            p = p,
            s1 = s1,
            hasImage = hasImage,
            isPhone = isPhone,
            sitePres = sitePres,
            showAuthor = showAuthor,
            showTime = showTime,
            showClock = showClock,
            showTag = showTag && !showPlate,
            sgMsize = sgMsize,
            isMono = isMono,
        )

        applyReadState(
            cardView = cardView,
            data = data,
            readChoice = sgRead,
            layout = layout,
            hasImage = hasImage,
            animator = animator,
            animated = animated,
            fromReadAlpha = fromReadAlpha,
            durationMs = durationMs,
        )
    }

    internal fun applyReadState(
        cardView: StoryGridCardView,
        data: StoryCardBindData,
        readChoice: String = cardView.lastReadChoice,
        layout: StoryGridCardLayout = cardView.builtLayout ?: currentLayout(),
        hasImage: Boolean = cardView.lastHasImage,
        animator: StoryReadStateAnimator? = null,
        animated: Boolean = false,
        fromReadAlpha: Float = cardView.readAlpha,
        durationMs: Long = StoryReadStateAnimator.DURATION_MS,
    ) {
        val p = data.palette
        val isRead = data.isRead
        val isSerif = layout == StoryGridCardLayout.GAZETTE || layout == StoryGridCardLayout.POLAROID
        val sgTitle = appearance.value("sg_title")
        val variant = cardView.builtVariant
        val isFullPoster = layout == StoryGridCardLayout.POSTER && (!hasImage || variant == "full-poster")
        cardView.titleView?.typeface =
            StoryCardChrome.resolveTitleTypeface(
                typefaces = typefaces,
                weight = sgTitle,
                readChoice = readChoice,
                isRead = isRead,
                serif = isSerif,
            )

        // StoryGridCardBinder.kt renders all card interiors at full unread contrast/opacity;
        // read dimming is applied once to the whole card surface via cardView.readAlpha.
        bindTextColors(cardView, data, layout, hasImage, variant)
        cardView.imageView?.alpha = 1f
        cardView.faviconView?.alpha = 1f
        cardView.imageView?.tone =
            if (layout == StoryGridCardLayout.TERMINAL) StoryCardImageView.Tone.TERMINAL else StoryCardImageView.Tone.NORMAL
        cardView.glassOverlay?.background = null
        cardView.mastheadBar?.background?.colorFilter = null
        cardView.surface?.background?.colorFilter = null

        val enabled = appearance.isOn("sg_dot")
        if (layout == StoryGridCardLayout.POSTER) {
            val ink = p.posterInk(data.siteColor, !isFullPoster)
            cardView.dotView?.let {
                StoryCardChrome.bindDot(it, data, enabled, StoryCardChrome.surfaceNeutralUnreadTint(ink))
            }
        } else {
            val neutralTint =
                when {
                    layout == StoryGridCardLayout.COVER -> StoryCardChrome.DARK_SURFACE_UNREAD_TINT
                    layout == StoryGridCardLayout.COLORHEAD && variant == "solid-top" ->
                        StoryCardChrome.surfaceNeutralUnreadTint(StoryCardPalette.foregroundOn(p.visibleBarColor(data.siteColor)))
                    else -> null
                }
            cardView.dotView?.let { StoryCardChrome.bindDot(it, data, enabled, neutralTint) }
        }
        if (layout == StoryGridCardLayout.GAZETTE) {
            cardView.kickerStatusView?.visibility =
                if (cardView.dotView?.visibility == View.VISIBLE || cardView.topTimeView?.visibility == View.VISIBLE) {
                    View.VISIBLE
                } else {
                    View.GONE
                }
        }
        if (layout != StoryGridCardLayout.COVER) {
            StoryCardChrome.updateMetadataRows(cardView.siteRow, cardView.footerRow, cardView.dotView)
        }
        if (layout == StoryGridCardLayout.GAZETTE) {
            cardView.kickerContainer?.visibility =
                if (cardView.siteRow?.visibility == View.VISIBLE || cardView.kickerTagView?.visibility == View.VISIBLE) {
                    View.VISIBLE
                } else {
                    View.GONE
                }
        }
        if (layout == StoryGridCardLayout.LEDGER) {
            cardView.ledgerTopBand?.visibility = cardView.siteRow?.visibility ?: View.GONE
        }
        if (layout == StoryGridCardLayout.POSTER) {
            cardView.mastheadBar?.let { mast ->
                val hasMast =
                    cardView.dotView?.visibility == View.VISIBLE ||
                        cardView.faviconView?.visibility == View.VISIBLE ||
                        cardView.footerLeftView?.visibility == View.VISIBLE ||
                        cardView.footerAuthorView?.visibility == View.VISIBLE ||
                        cardView.savedIcon?.visibility == View.VISIBLE ||
                        cardView.footerRightView?.visibility == View.VISIBLE
                mast.visibility = if (hasMast) View.VISIBLE else View.GONE
            }
        }
        cardView.topTimeView?.let { time ->
            if (time.visibility == View.VISIBLE && time.parent === cardView.siteRow) {
                val row = cardView.siteRow!!
                val index = row.indexOfChild(time)
                val hasBefore = (0 until index).any { row.getChildAt(it).visibility == View.VISIBLE }
                val lp = time.layoutParams as? LinearLayout.LayoutParams
                val targetStart = if (hasBefore) dp(if (layout == StoryGridCardLayout.TERMINAL) 4f else 5f) else 0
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
        card: StoryGridCardView,
        data: StoryCardBindData,
        layout: StoryGridCardLayout,
        hasImage: Boolean,
        variant: String = card.builtVariant,
    ) {
        val p = data.palette
        val poster = layout == StoryGridCardLayout.POSTER
        val isFullPoster = poster && (!hasImage || variant == "full-poster")
        val terminal = layout == StoryGridCardLayout.TERMINAL
        val tinted = layout == StoryGridCardLayout.TINTED
        val darkGlass = layout == StoryGridCardLayout.GLASS && variant == "dark-glass"
        val solidColorHead = layout == StoryGridCardLayout.COLORHEAD && variant == "solid-top"
        val colorHeadInk =
            if (solidColorHead) StoryCardPalette.foregroundOn(p.visibleBarColor(data.siteColor)) else 0

        fun tone(color: String): Int =
            when {
                layout == StoryGridCardLayout.COVER || darkGlass -> ReaderTextStyle.overlayTone(color)
                layout == StoryGridCardLayout.GLASS -> p.glassTone(color)
                isFullPoster -> ReaderTextStyle.overlayTone(color, p.posterInk(data.siteColor, false))
                else -> p.ink.tone(color)
            }

        val preview = appearance.value("sg_pcolor")
        card.titleView?.setTextColor(
            if (solidColorHead) {
                ReaderTextStyle.overlayTone(appearance.value("sg_color"), colorHeadInk)
            } else {
                tone(appearance.value("sg_color"))
            },
        )
        card.previewView?.setTextColor(tone(preview))
        card.noImgPlateQuote?.setTextColor(tone(preview))
        card.glassQuoteView?.setTextColor(ReaderTextStyle.overlayTone(preview))
        // Poster’s masthead has its own site-colored background in StoryGridCardBinder.kt.
        if (poster) {
            if (!isFullPoster) card.bodyTagView?.setTextColor(p.ink.tone("gray"))
            return
        }

        fun siteInk(): Int = p.ink.site(p.siteInk(data.siteColor))
        val meta = tone(appearance.value("sg_mcolor"))
        val footer = if (terminal) p.ink.tone("lighter") else meta
        card.siteNameView?.setTextColor(
            when {
                solidColorHead -> ReaderTextStyle.overlayTone(appearance.value("sg_mcolor"), colorHeadInk)
                tinted || layout == StoryGridCardLayout.SPINE || (layout == StoryGridCardLayout.COLORHEAD && variant != "solid-top") -> siteInk()
                else -> meta
            },
        )
        card.topTimeView?.setTextColor(
            if (solidColorHead) ReaderTextStyle.overlayTone(appearance.value("sg_mcolor"), colorHeadInk) else meta,
        )
        card.kickerLeftView?.setTextColor(if (layout == StoryGridCardLayout.GAZETTE) meta else siteInk())
        card.kickerTagView?.setTextColor(meta)
        card.indexView?.setTextColor(
            if (layout == StoryGridCardLayout.FOLIO && variant == "tinted-num") siteInk() else p.ink.tone("lighter"),
        )
        card.footerLeftView?.setTextColor(footer)
        card.footerRightView?.setTextColor(footer)
        if (layout != StoryGridCardLayout.GLASS) {
            card.footerTagView?.setTextColor(if (tinted) siteInk() else p.ink.tone("gray"))
        }
        card.noImgPlateTag?.setTextColor(if (layout == StoryGridCardLayout.GALLERY) siteInk() else p.ink.tone("gray"))
    }

    fun renumber(
        cardView: StoryGridCardView,
        indexLabel: String,
    ) {
        cardView.indexView?.text = indexLabel
    }

    private fun styleSurface(
        cardView: StoryGridCardView,
        surface: View,
        layout: StoryGridCardLayout,
        p: StoryCardPalette.Colors,
        s1: Int,
        s2: Int,
        hasImage: Boolean,
        isPhone: Boolean,
        padScale: Float,
        cardMinHeightPx: Int,
        variant: String = "default",
    ) {
        val h = hairline()
        val elevCard = dpF(p.cardElevationDp)
        val elevFloat = dpF(p.floatElevationDp)
        cardView.setEdgeRules()

        when (layout) {
            StoryGridCardLayout.STANDARD, StoryGridCardLayout.SPINE -> {
                val r = dpF(12f)
                surface.background =
                    if (layout == StoryGridCardLayout.SPINE && !hasImage) {
                        StoryCardChrome.gradientBox(p.spineNoImgGradient(s1), GradientDrawable.Orientation.TL_BR, r, p.border, h)
                    } else {
                        StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                    }
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryGridCardLayout.SIDECAR -> {
                val r = dpF(12f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryGridCardLayout.TOP_RAIL -> {
                val r = dpF(11f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryGridCardLayout.COMPACT -> {
                val r = dpF(9f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = 0f
            }
            StoryGridCardLayout.FRAMED -> {
                val outerR = dpF(if (isPhone) 14f else 16f)
                val pad = dp((if (isPhone) 6f else 8f) * padScale)
                surface.setPadding(pad, pad, pad, pad)
                surface.background = StoryCardChrome.roundedBox(p.surface, outerR, p.border, h)
                StoryCardChrome.applyCardOutline(surface, outerR)
                surface.elevation = elevFloat
                cardView.imageView?.cornerRadiusPx = dpF(8f)
            }
            StoryGridCardLayout.BORDERLESS -> {
                surface.background = null
                StoryCardChrome.applyCardOutline(surface, 0f)
                surface.elevation = 0f
                cardView.imageView?.cornerRadiusPx = dpF(10f)
            }
            StoryGridCardLayout.BENTO -> {
                val r = dpF(if (isPhone) 12f else 14f)
                val pad = dp((if (isPhone) 10f else 14f) * padScale)
                surface.setPadding(pad, pad, pad, pad)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard * 0.6f
                cardView.imageView?.cornerRadiusPx = dpF(if (isPhone) 7f else 9f)
            }
            StoryGridCardLayout.GAZETTE -> {
                if (variant == "boxed") {
                    val r = dpF(2f)
                    val pad = dp((if (isPhone) 8f else 11f) * padScale)
                    surface.setPadding(pad, pad, pad, pad)
                    surface.background = StoryCardChrome.roundedBox(p.surface, r, p.ruleStrong, h)
                    StoryCardChrome.applyCardOutline(surface, r)
                } else {
                    surface.setPadding(0, 0, 0, dp((if (isPhone) 9f else 12f) * padScale))
                    surface.background = null
                    cardView.setEdgeRules(bottomColor = p.rule, strokePx = h)
                    StoryCardChrome.applyCardOutline(surface, 0f)
                }
                surface.elevation = 0f
                cardView.imageView?.cornerRadiusPx = dpF(2f)
            }
            StoryGridCardLayout.FOLIO -> {
                val ph = dp((if (isPhone) 9f else 15f) * padScale)
                val pv = dp((if (isPhone) 9f else 14f) * padScale)
                surface.setPadding(ph, pv, ph, pv)
                surface.background = ColorDrawable(p.surface)
                cardView.setEdgeRules(rightColor = p.ruleStrong, bottomColor = p.ruleStrong, strokePx = h)
                StoryCardChrome.applyCardOutline(surface, 0f)
                surface.elevation = 0f
                cardView.imageView?.cornerRadiusPx = 0f
            }
            StoryGridCardLayout.LEDGER -> {
                val r = dpF(10f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.borderStrong, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = 0f
                val bandFill = if (variant == "tinted-band") p.siteTint(s1) else p.surfaceSoft
                val bandRule = if (variant == "tinted-band") p.siteTintBorder(s1) else p.border
                cardView.ledgerTopBand?.background =
                    StoryCardChrome.edgeRulesDrawable(fillColor = bandFill, bottomColor = bandRule, strokePx = h)
            }
            StoryGridCardLayout.TERMINAL -> {
                val r = dpF(4f)
                val pad = dp((if (isPhone) 8f else 11f) * padScale)
                surface.setPadding(pad, pad, pad, pad)
                surface.background =
                    if (variant == "solid") {
                        StoryCardChrome.roundedBox(p.surfaceSoft, r, p.ruleStrong, h)
                    } else {
                        StoryCardChrome.dashedBox(p.surfaceSoft, r, p.ruleStrong, h, dpF(4f), dpF(3f))
                    }
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = 0f
                cardView.imageView?.cornerRadiusPx = dpF(2f)
            }
            StoryGridCardLayout.TINTED -> {
                val outerR = dpF(if (isPhone) 12f else 14f)
                val pad = dp((if (isPhone) 6f else 8f) * padScale)
                surface.setPadding(pad, pad, pad, pad)
                val borderCol = if (variant == "accent-border") p.visibleBarColor(s1) else p.siteTintBorder(s1)
                val borderW = if (variant == "accent-border") dp(2f) else h
                surface.background = StoryCardChrome.roundedBox(p.siteTint(s1), outerR, borderCol, borderW)
                StoryCardChrome.applyCardOutline(surface, outerR)
                surface.elevation = 0f
                cardView.imageView?.cornerRadiusPx = dpF(if (isPhone) 6f else 7f)
            }
            StoryGridCardLayout.POSTER -> {
                val r = dpF(12f)
                val fullPoster = !hasImage || variant == "full-poster"
                surface.background =
                    if (fullPoster) {
                        StoryCardChrome.gradientBox(p.posterGradient(s1, s2), GradientDrawable.Orientation.TL_BR, r, p.border, h)
                    } else {
                        StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                    }
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
            }
            StoryGridCardLayout.COLORHEAD -> {
                val r = dpF(12f)
                surface.background = StoryCardChrome.roundedBox(p.surface, r, p.border, h)
                StoryCardChrome.applyCardOutline(surface, r)
                surface.elevation = elevCard
                cardView.colorHeadBand?.background =
                    if (variant != "solid-top") {
                        StoryCardChrome.edgeRulesDrawable(fillColor = p.siteTint(s1), bottomColor = p.siteTintBorder(s1), strokePx = h)
                    } else {
                        GradientDrawable().apply { setColor(p.visibleBarColor(s1)) }
                    }
            }
            StoryGridCardLayout.COVER -> {
                val r = dpF(15f)
                val host = cardView.aspectHost
                host?.cornerRadiusPx = r
                host?.aspectRatio = if (cardMinHeightPx > 0) 0f else 4f / 4.6f
                host?.minimumHeight = cardMinHeightPx
                surface.background = StoryCardChrome.gradientBox(p.coverGradient(s1), GradientDrawable.Orientation.TL_BR, r)
                surface.elevation = elevFloat
                cardView.coverOutlineView?.background =
                    StoryCardChrome.roundedBox(Color.TRANSPARENT, r, StoryCardPalette.COVER_OUTLINE, h)
            }
            StoryGridCardLayout.GLASS -> {
                val r = dpF(16f)
                val host = cardView.aspectHost
                host?.cornerRadiusPx = r
                host?.aspectRatio = if (cardMinHeightPx > 0) 0f else 4f / 4.7f
                host?.minimumHeight = cardMinHeightPx
                // With the photo gone, FrameLayout.java skips remeasuring the lone overlay at the card height.
                cardView.glassOverlay?.minimumHeight = cardMinHeightPx
                val gradient = p.glassGradient(s1, s2, hasImage)
                surface.background = StoryCardChrome.gradientBox(gradient, GradientDrawable.Orientation.TL_BR, r, p.border, h)
                surface.elevation = elevFloat
            }
            StoryGridCardLayout.GALLERY -> {
                val outerR = dpF(if (isPhone) 12f else 14f)
                val side = dp((if (isPhone) 5f else 7f) * padScale)
                val bot = dp((if (isPhone) 8f else 11f) * padScale)
                surface.setPadding(side, side, side, bot)
                surface.background = StoryCardChrome.roundedBox(p.surface, outerR, p.border, h)
                StoryCardChrome.applyCardOutline(surface, outerR)
                surface.elevation = elevCard
                cardView.imageView?.cornerRadiusPx = dpF(8f)
            }
            StoryGridCardLayout.POLAROID -> {
                val outerR = dpF(4f)
                val side = dp((if (isPhone) 7f else 10f) * padScale)
                val bot = dp((if (isPhone) 14f else 20f) * padScale)
                surface.setPadding(side, side, side, bot)
                surface.background = StoryCardChrome.roundedBox(p.surface, outerR, p.borderStrong, h)
                StoryCardChrome.applyCardOutline(surface, outerR)
                surface.elevation = elevFloat
                cardView.imageView?.cornerRadiusPx = dpF(2f)
            }
        }
        cardView.baseSurfaceElevation = surface.elevation
    }

    private fun bindHeaderAndMeta(
        cardView: StoryGridCardView,
        layout: StoryGridCardLayout,
        data: StoryCardBindData,
        p: StoryCardPalette.Colors,
        s1: Int,
        hasImage: Boolean,
        isPhone: Boolean,
        sitePres: StoryCardChrome.CardSitePresentation,
        showTime: Boolean,
        showClock: Boolean,
        showTag: Boolean,
        sgMsize: String,
        bindFavicon: (ImageView) -> Unit,
        clearFavicon: (ImageView) -> Unit,
    ) {
        val metaSp = StoryCardChrome.scaledSp(if (isPhone) 9.8f else 11f, sgMsize, data.textScale)
        val siteSp = StoryCardChrome.scaledSp(if (isPhone) 10f else 11.4f, sgMsize, data.textScale)
        val showSiteIcon = sitePres.showSiteIcon
        val showSiteName = sitePres.showSiteName

        val iconTint =
            when {
                layout == StoryGridCardLayout.COVER -> StoryCardPalette.COVER_SAVED_TINT
                layout == StoryGridCardLayout.POSTER && (!hasImage || cardView.builtVariant == "full-poster") -> StoryCardPalette.foregroundOn(s1)
                layout == StoryGridCardLayout.COLORHEAD && cardView.builtVariant == "solid-top" -> StoryCardPalette.foregroundOn(p.visibleBarColor(s1))
                else -> p.savedTint
            }
        cardView.savedIcon?.apply {
            visibility = if (data.isSaved) View.VISIBLE else View.GONE
            setColorFilter(iconTint)
        }
        cardView.sharedIcon?.apply {
            visibility = if (data.isShared) View.VISIBLE else View.GONE
            setColorFilter(if (layout == StoryGridCardLayout.COVER) StoryCardPalette.COVER_META_TEXT else p.sharedTint)
        }

        // Bind favicon (active in both river and single-feed whenever sg_siteicon is on).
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

        // Bind site name or chip.
        cardView.siteNameView?.let { tv ->
            if (showSiteName) {
                tv.visibility = View.VISIBLE
                tv.text = data.siteTitle
                tv.textSize =
                    when (layout) {
                        StoryGridCardLayout.COMPACT -> StoryCardChrome.scaledSp(if (isPhone) 9f else 10f, sgMsize, data.textScale)
                        StoryGridCardLayout.COVER -> StoryCardChrome.scaledSp(if (isPhone) 9.4f else 10.5f, sgMsize, data.textScale)
                        StoryGridCardLayout.GLASS -> StoryCardChrome.scaledSp(if (isPhone) 9.6f else 10.5f, sgMsize, data.textScale)
                        StoryGridCardLayout.SPINE -> StoryCardChrome.scaledSp(if (isPhone) 9.5f else 10.4f, sgMsize, data.textScale)
                        else -> siteSp
                    }
                tv.isAllCaps = layout == StoryGridCardLayout.COMPACT
                tv.letterSpacing = if (layout == StoryGridCardLayout.COMPACT) 0.04f else 0f
                tv.typeface =
                    if (layout == StoryGridCardLayout.TINTED) typefaces.sansBold else typefaces.sansSemibold
            } else {
                tv.visibility = View.GONE
            }
        }

        // Standard site-row spacing when site name is hidden: keep favicon snug and right-side meta flush end.
        if (cardView.siteNameView != null && cardView.siteChip == null) {
            cardView.faviconView?.let { fav ->
                val lp = fav.layoutParams as LinearLayout.LayoutParams
                val targetEnd = if (showSiteName) dp(if (isPhone) 4.5f else 5.5f) else 0
                if (lp.marginEnd != targetEnd) {
                    lp.marginEnd = targetEnd
                    fav.layoutParams = lp
                }
            }
            cardView.siteRowSpacer?.visibility = if (!showSiteName && showSiteIcon) View.INVISIBLE else View.GONE
        }

        cardView.siteChip?.let { chip ->
            if (sitePres.showSiteChip) {
                chip.visibility = View.VISIBLE
                chip.background =
                    if (layout == StoryGridCardLayout.COVER) {
                        StoryCardChrome.roundedBox(
                            StoryCardPalette.COVER_PILL_BG,
                            dpF(99f),
                            StoryCardPalette.COVER_PILL_BORDER,
                            hairline(),
                        )
                    } else {
                        StoryCardChrome.roundedBox(p.siteTint(s1), dpF(99f), p.siteTintBorder(s1), hairline())
                    }
                cardView.faviconView?.let { fav ->
                    val lp = fav.layoutParams as LinearLayout.LayoutParams
                    val targetEnd = if (showSiteName) dp(4.5f) else 0
                    if (lp.marginEnd != targetEnd) {
                        lp.marginEnd = targetEnd
                        fav.layoutParams = lp
                    }
                }
                if (layout == StoryGridCardLayout.COVER) {
                    when {
                        sitePres.isChipIconOnly -> {
                            val pad = dp(if (isPhone) 3f else 4f)
                            chip.setPadding(pad, pad, pad, pad)
                        }
                        sitePres.isChipNameOnly -> {
                            val h = dp(if (isPhone) 6f else 8f)
                            val v = dp(if (isPhone) 2f else 3f)
                            chip.setPadding(h, v, h, v)
                        }
                        else ->
                            chip.setPadding(
                                dp(if (isPhone) 3f else 4f),
                                dp(if (isPhone) 2f else 3f),
                                dp(if (isPhone) 6f else 8f),
                                dp(if (isPhone) 2f else 3f),
                            )
                    }
                } else {
                    when {
                        sitePres.isChipIconOnly -> {
                            val pad = dp(3f)
                            chip.setPadding(pad, pad, pad, pad)
                        }
                        sitePres.isChipNameOnly -> chip.setPadding(dp(7f), dp(2f), dp(7f), dp(2f))
                        else -> chip.setPadding(dp(4f), dp(2f), dp(7f), dp(2f))
                    }
                }
            } else {
                chip.visibility = View.GONE
            }
        }

        cardView.topTimeView?.let { tv ->
            val timeText =
                when (layout) {
                    StoryGridCardLayout.TERMINAL -> if (showClock) data.clockTime else ""
                    else -> if (showTime) data.shortTime else ""
                }
            if (timeText.isNotBlank()) {
                tv.visibility = View.VISIBLE
                tv.text = timeText
                tv.textSize = StoryCardChrome.scaledSp(if (isPhone) 9.2f else 10.5f, sgMsize, data.textScale)
                tv.typeface = if (layout == StoryGridCardLayout.TERMINAL) typefaces.monoRegular else typefaces.sansRegular
            } else {
                tv.visibility = View.GONE
            }
        }

        // Gazette (G7), Folio (G8), Terminal (G10) kickers and index numbers.
        cardView.indexView?.apply {
            text = data.indexLabel
            textSize = StoryCardChrome.scaledSp(if (isPhone) 14f else 18f, sgMsize, data.textScale)
        }
        cardView.folioTopRow?.background =
            StoryCardChrome.edgeRulesDrawable(Color.TRANSPARENT, bottomColor = p.rule, strokePx = hairline())

        cardView.kickerLeftView?.let { tv ->
            when (layout) {
                StoryGridCardLayout.GAZETTE -> {
                    val size = StoryCardChrome.scaledSp(if (isPhone) 8.5f else 9.8f, sgMsize, data.textScale)
                    val kickerText = StoryCardChrome.joinMeta(if (showSiteName) data.siteTitle else null, if (showTag) data.tag else null)
                    val hasKickerText = kickerText.isNotBlank()
                    tv.text = kickerText
                    tv.visibility = if (hasKickerText) View.VISIBLE else View.GONE
                    tv.textSize = size
                    cardView.kickerTagView?.apply {
                        text = if (showSiteName && showTag) data.tag.trim() else ""
                        visibility = View.GONE
                        textSize = size
                    }
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasKickerText) dp(4f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    cardView.siteRowSpacer?.visibility = if (!hasKickerText && showSiteIcon) View.INVISIBLE else View.GONE
                }
                StoryGridCardLayout.FOLIO -> {
                    val label = if (showSiteName) data.siteTitle else ""
                    tv.text = label
                    tv.visibility = if (label.isNotBlank()) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(if (isPhone) 8.5f else 9.5f, sgMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (label.isNotBlank()) dp(4f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                }
                StoryGridCardLayout.TERMINAL -> {
                    val label =
                        when {
                            showTag -> "[${data.tag.uppercase()}]"
                            showSiteName -> "[${data.siteTitle.uppercase()}]"
                            else -> ""
                        }
                    val hasLabel = label.isNotBlank()
                    tv.text = label
                    tv.visibility = if (hasLabel) View.VISIBLE else View.GONE
                    tv.textSize = StoryCardChrome.scaledSp(if (isPhone) 9f else 10f, sgMsize, data.textScale)
                    cardView.faviconView?.let { fav ->
                        val lp = fav.layoutParams as LinearLayout.LayoutParams
                        val targetEnd = if (hasLabel) dp(4f) else 0
                        if (lp.marginEnd != targetEnd) {
                            lp.marginEnd = targetEnd
                            fav.layoutParams = lp
                        }
                    }
                    cardView.siteRowSpacer?.visibility = if (!hasLabel && showSiteIcon) View.INVISIBLE else View.GONE
                }
                else -> Unit
            }
        }
    }

    private fun bindFooter(
        cardView: StoryGridCardView,
        layout: StoryGridCardLayout,
        data: StoryCardBindData,
        p: StoryCardPalette.Colors,
        s1: Int,
        hasImage: Boolean,
        isPhone: Boolean,
        sitePres: StoryCardChrome.CardSitePresentation,
        showAuthor: Boolean,
        showTime: Boolean,
        showClock: Boolean,
        showTag: Boolean,
        sgMsize: String,
        isMono: Boolean,
    ) {
        val metaSp = StoryCardChrome.scaledSp(if (isPhone) 9.4f else 10.6f, sgMsize, data.textScale)
        val showSiteName = sitePres.showSiteName

        when (layout) {
            StoryGridCardLayout.POSTER -> {
                val bar = cardView.mastheadBar ?: return
                val fullPoster = !hasImage || cardView.builtVariant == "full-poster"
                val ink = p.posterInk(s1, !fullPoster)
                val fg = ReaderTextStyle.overlayTone(appearance.value("sg_mcolor"), ink)
                bar.setBackgroundColor(p.posterMasthead(s1, !fullPoster))
                val nameSize = StoryCardChrome.scaledSp(if (isPhone) 9.4f else 10.5f, sgMsize, data.textScale)
                cardView.faviconView?.let { fav ->
                    val lp = fav.layoutParams as LinearLayout.LayoutParams
                    val targetEnd = if (showSiteName || showAuthor) dp(5f) else 0
                    if (lp.marginEnd != targetEnd) {
                        lp.marginEnd = targetEnd
                        fav.layoutParams = lp
                    }
                }
                cardView.footerLeftView?.apply {
                    text = data.siteTitle
                    visibility = if (showSiteName) View.VISIBLE else View.GONE
                    textSize = nameSize
                    setTextColor(fg)
                }
                cardView.footerAuthorView?.apply {
                    text = data.author
                    visibility = if (showAuthor) View.VISIBLE else View.GONE
                    textSize = nameSize
                    setTextColor(fg)
                }
                cardView.footerRightView?.apply {
                    text = if (showTime) data.shortTime else ""
                    visibility = if (showTime) View.VISIBLE else View.GONE
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 9.2f else 10.2f, sgMsize, data.textScale)
                    setTextColor(fg)
                }
            }
            StoryGridCardLayout.COVER -> {
                (cardView.footerLeftView as StoryBylineView).apply {
                    bindFields(
                        if (showAuthor) data.author else null,
                        if (showTime) data.shortTime else null,
                        if (showTag) data.tag else null,
                    )
                    visibility = if (text.isNotBlank()) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
            }
            StoryGridCardLayout.GAZETTE -> {
                val byText = if (showAuthor) context.getString(R.string.reader_style_by_author, data.author) else ""
                cardView.footerLeftView?.apply {
                    text = byText
                    visibility = if (byText.isNotBlank()) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
                val visible = byText.isNotBlank() || data.isSaved || data.isShared
                cardView.footerRow?.visibility = if (visible) View.VISIBLE else View.GONE
            }
            StoryGridCardLayout.FOLIO -> {
                (cardView.footerLeftView as StoryBylineView).apply {
                    bindFields(if (showTag) data.tag.uppercase() else null, if (showAuthor) data.author else null)
                    visibility = if (text.isNotBlank()) View.VISIBLE else View.INVISIBLE
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 8.8f else 9.8f, sgMsize, data.textScale)
                }
                cardView.footerRightView?.apply {
                    text = if (showClock) data.clockTime else ""
                    visibility = if (showClock) View.VISIBLE else View.GONE
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 8.8f else 9.8f, sgMsize, data.textScale)
                }
            }
            StoryGridCardLayout.TERMINAL -> {
                val domain = if (showSiteName) data.siteDomain.ifBlank { data.siteTitle } else ""
                val author = if (showAuthor) data.author else ""
                cardView.footerDivider?.background =
                    StoryCardChrome.dashedLineDrawable(p.rule, hairline(), dpF(3f), dpF(2.5f))
                cardView.footerLeftView?.apply {
                    text = domain
                    visibility = if (domain.isNotBlank()) View.VISIBLE else View.GONE
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 8.8f else 9.6f, sgMsize, data.textScale)
                }
                cardView.footerRightView?.apply {
                    text = author
                    visibility = if (author.isNotBlank()) View.VISIBLE else View.GONE
                    textSize = StoryCardChrome.scaledSp(if (isPhone) 8.8f else 9.6f, sgMsize, data.textScale)
                    val lp = layoutParams as? LinearLayout.LayoutParams
                    val targetStart = if (domain.isNotBlank()) dp(6f) else 0
                    if (lp != null && lp.marginStart != targetStart) {
                        lp.marginStart = targetStart
                        layoutParams = lp
                    }
                }
                val visible = domain.isNotBlank() || author.isNotBlank()
                cardView.footerDivider?.visibility = if (visible) View.VISIBLE else View.GONE
                cardView.footerRow?.visibility = if (visible) View.VISIBLE else View.GONE
            }
            StoryGridCardLayout.TOP_RAIL -> {
                cardView.footerLeftView?.apply {
                    text = if (showAuthor) data.author else ""
                    visibility = if (showAuthor) View.VISIBLE else View.INVISIBLE
                    textSize = metaSp
                }
                cardView.footerTagView?.let { tv ->
                    if (showTag) {
                        StoryCardChrome.styleTagPill(tv, data.tag, p.pillBg, p.textSec, textSizeSp = if (isPhone) 8.2f else 9.2f)
                    } else {
                        tv.visibility = View.GONE
                    }
                }
                cardView.footerRow?.visibility = if (showAuthor || showTag) View.VISIBLE else View.GONE
            }
            StoryGridCardLayout.TINTED -> {
                cardView.footerLeftView?.apply {
                    text = if (showAuthor) data.author else ""
                    visibility = if (showAuthor) View.VISIBLE else View.INVISIBLE
                    textSize = metaSp
                }
                cardView.footerTagView?.apply {
                    text = if (showTag) data.tag else ""
                    visibility = if (showTag) View.VISIBLE else View.GONE
                    textSize = metaSp
                }
                cardView.footerRow?.visibility = if (showAuthor || showTag) View.VISIBLE else View.GONE
            }
            StoryGridCardLayout.COMPACT, StoryGridCardLayout.BORDERLESS,
            StoryGridCardLayout.LEDGER, StoryGridCardLayout.GLASS, StoryGridCardLayout.GALLERY,
            StoryGridCardLayout.SIDECAR, StoryGridCardLayout.COLORHEAD, StoryGridCardLayout.POLAROID -> {
                // Optional tag/author footer when explicitly toggled on by the reader.
                cardView.footerRow?.let { row ->
                    val left = if (showAuthor) data.author else ""
                    cardView.footerLeftView?.apply {
                        text = left
                        visibility = if (left.isNotBlank()) View.VISIBLE else View.GONE
                        textSize = metaSp
                    }
                    cardView.footerTagView?.let { tv ->
                        if (showTag) {
                            StoryCardChrome.styleTagPill(tv, data.tag, p.pillBg, p.textSec, textSizeSp = if (isPhone) 8f else 9f)
                        } else {
                            tv.visibility = View.GONE
                        }
                    }
                    row.visibility = if (left.isNotBlank() || showTag) View.VISIBLE else View.GONE
                }
            }
            else -> {
                // STANDARD, FRAMED, BENTO, SPINE
                cardView.footerDivider?.setBackgroundColor(p.border)
                cardView.footerLeftView?.apply {
                    text = if (showAuthor) data.author else ""
                    // Keep weight=1f slot occupied as INVISIBLE so right-side time/tag stays flush end when author is empty.
                    visibility = if (showAuthor) View.VISIBLE else View.INVISIBLE
                    textSize = metaSp
                    typeface = if (isMono) typefaces.monoRegular else typefaces.sansRegular
                }
                cardView.footerRightView?.apply {
                    text = if (showTime) data.shortTime else ""
                    visibility = if (showTime) View.VISIBLE else View.GONE
                    textSize = metaSp
                    typeface = if (isMono) typefaces.monoRegular else typefaces.sansRegular
                }
                cardView.footerTagView?.let { tv ->
                    if (showTag) {
                        StoryCardChrome.styleTagPill(tv, data.tag, p.pillBg, p.textSec, textSizeSp = if (isPhone) 8.2f else 9.2f)
                    } else {
                        tv.visibility = View.GONE
                    }
                }
                if (layout != StoryGridCardLayout.SPINE) {
                    val visible = showAuthor || showTime || showTag
                    cardView.footerDivider?.visibility = if (visible && layout == StoryGridCardLayout.STANDARD) View.VISIBLE else View.GONE
                    cardView.footerRow?.visibility = if (visible) View.VISIBLE else View.GONE
                }
            }
        }
    }

    // ---- View tree builders per preset family (reused across binds of the same preset) ----

    private fun buildTree(
        cardView: StoryGridCardView,
        layout: StoryGridCardLayout,
        isPhone: Boolean,
        variant: String = "default",
    ) {
        cardView.resetSlots()
        when (layout) {
            StoryGridCardLayout.COVER -> buildCoverTree(cardView, isPhone)
            StoryGridCardLayout.GLASS -> buildGlassTree(cardView, isPhone)
            StoryGridCardLayout.BENTO -> buildBentoTree(cardView, isPhone, variant)
            StoryGridCardLayout.LEDGER -> buildLedgerTree(cardView, isPhone)
            StoryGridCardLayout.GAZETTE -> buildGazetteTree(cardView, isPhone)
            StoryGridCardLayout.FOLIO -> buildFolioTree(cardView, isPhone)
            StoryGridCardLayout.TERMINAL -> buildTerminalTree(cardView, isPhone)
            StoryGridCardLayout.SPINE -> buildSpineTree(cardView, isPhone)
            StoryGridCardLayout.POSTER -> buildPosterTree(cardView, isPhone)
            StoryGridCardLayout.GALLERY -> buildGalleryTree(cardView, isPhone)
            StoryGridCardLayout.BORDERLESS -> buildBorderlessTree(cardView, isPhone)
            StoryGridCardLayout.SIDECAR -> buildSidecarTree(cardView, isPhone)
            StoryGridCardLayout.COLORHEAD -> buildColorHeadTree(cardView, isPhone)
            StoryGridCardLayout.POLAROID -> buildPolaroidTree(cardView, isPhone)
            else -> buildVerticalCardTree(cardView, layout, isPhone)
        }
    }

    private fun makeTitleView(): TextView =
        TextView(context).apply {
            id = R.id.story_item_title
            includeFontPadding = false
            setLineSpacing(0f, 1.18f)
            StoryCardChrome.applyBalancedHeadline(this)
        }

    private fun makePreviewView(): TextView =
        TextView(context).apply {
            includeFontPadding = false
            ellipsize = TextUtils.TruncateAt.END
            textDirection = View.TEXT_DIRECTION_FIRST_STRONG
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            setLineSpacing(0f, 1.24f)
        }

    private fun makeMetaText(
        tabular: Boolean = false,
        mono: Boolean = false,
        byline: Boolean = false,
    ): TextView =
        (if (byline) StoryBylineView(context, null) else TextView(context)).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
            typeface = if (mono) typefaces.monoRegular else typefaces.sansRegular
            if (tabular) StoryCardChrome.applyTabularNumbers(this)
        }

    /** In StoryGridCardBinder.kt the time and status icons take their space first. Wrap the tag before they squeeze out the author. */
    private fun makeAuthorAndTag(
        cardView: StoryGridCardView,
        gap: Int = dp(4f),
        plainTag: Boolean = false,
    ): LinearLayout {
        val author = makeMetaText()
        val tag = if (plainTag) makeMetaText(tabular = true) else StoryCardChrome.makeTagPill(context, typefaces)
        tag.visibility = View.GONE
        val tagInset = tag.paddingStart
        cardView.footerLeftView = author
        cardView.footerTagView = tag
        return object : LinearLayout(context) {
            init {
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
                addView(author, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
                addView(tag, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginStart = gap })
            }

            override fun onMeasure(
                widthMeasureSpec: Int,
                heightMeasureSpec: Int,
            ) {
                if (MeasureSpec.getMode(widthMeasureSpec) == MeasureSpec.EXACTLY) {
                    val width = MeasureSpec.getSize(widthMeasureSpec)
                    val tagText = tag.paint.measureText(if (plainTag) tag.text.toString() else tag.text.toString().uppercase())
                    val stack =
                        author.visibility == VISIBLE &&
                            tag.visibility == VISIBLE &&
                            author.paint.measureText(author.text.toString()) + gap + 2 * tagInset + tagText > width
                    val inset = if (stack && !plainTag) ((width - tagText) / 2).toInt().coerceIn(dp(2f), tagInset) else tagInset
                    if (tag.paddingStart != inset) tag.setPaddingRelative(inset, tag.paddingTop, inset, tag.paddingBottom)
                    if (stack != (orientation == VERTICAL)) {
                        orientation = if (stack) VERTICAL else HORIZONTAL
                        (author.layoutParams as LayoutParams).apply {
                            this.width = if (stack) LayoutParams.MATCH_PARENT else 0
                            weight = if (stack) 0f else 1f
                        }
                        (tag.layoutParams as LayoutParams).apply {
                            marginStart = if (stack) 0 else gap
                            resolveLayoutDirection(tag.layoutDirection)
                            topMargin = if (stack) dp(2f) else 0
                        }
                    }
                }
                super.onMeasure(widthMeasureSpec, heightMeasureSpec)
            }
        }
    }

    private fun makeDotView(): ImageView = StoryCardChrome.makeDotView(context)

    private fun makeSiteRow(
        cardView: StoryGridCardView,
        isPhone: Boolean,
        includeFavicon: Boolean = true,
        includeDot: Boolean = true,
        includeTimeOnRight: Boolean = false,
        includeStatus: Boolean = true,
    ): LinearLayout {
        val gap = dp(if (isPhone) 4.5f else 5.5f)
        return LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            if (includeDot) {
                val dot = makeDotView()
                (dot.layoutParams as LinearLayout.LayoutParams).marginEnd = gap
                addView(dot)
                cardView.dotView = dot
            }
            if (includeFavicon) {
                val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 12f else 14f, if (isPhone) 3f else 3.5f)
                (fav.layoutParams as LinearLayout.LayoutParams).marginEnd = gap
                addView(fav)
                cardView.faviconView = fav
            }
            val site =
                TextView(context).apply {
                    maxLines = 1
                    ellipsize = TextUtils.TruncateAt.END
                    includeFontPadding = false
                    layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                }
            addView(site)
            cardView.siteNameView = site
            val spacer =
                View(context).apply {
                    layoutParams = LinearLayout.LayoutParams(0, 0, 1f)
                    visibility = View.GONE
                }
            addView(spacer)
            cardView.siteRowSpacer = spacer
            if (includeStatus) {
                val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, if (isPhone) 10.5f else 11.5f)
                (shared.layoutParams as LinearLayout.LayoutParams).marginStart = dp(3f)
                addView(shared)
                cardView.sharedIcon = shared
                val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, if (isPhone) 10.5f else 11.5f)
                (saved.layoutParams as LinearLayout.LayoutParams).marginStart = dp(3f)
                addView(saved)
                cardView.savedIcon = saved
            }
            if (includeTimeOnRight) {
                val time = makeMetaText(tabular = true).apply {
                    layoutParams =
                        LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                            marginStart = dp(5f)
                        }
                }
                addView(time)
                cardView.topTimeView = time
            }
            cardView.siteRow = this
        }
    }

    private fun makeSpacer(weight: Float = 1f): View =
        View(context).apply {
            layoutParams = LinearLayout.LayoutParams(0, 0, weight)
        }

    /** G1 Standard, G2 Top Rail, G3 Compact, G4 Framed, G11 Tinted. */
    private fun buildVerticalCardTree(
        cardView: StoryGridCardView,
        layout: StoryGridCardLayout,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val rail = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(3.5f))
            visibility = View.GONE
        }
        surface.addView(rail)
        cardView.topRail = rail

        val stripe = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(4f))
            visibility = View.GONE
        }
        surface.addView(stripe)
        cardView.noImgStripe = stripe

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val isInsetCard = layout == StoryGridCardLayout.FRAMED || layout == StoryGridCardLayout.TINTED
        val bodyPadH =
            when {
                isInsetCard -> dp(if (isPhone) 4f else 6f)
                layout == StoryGridCardLayout.COMPACT -> dp(if (isPhone) 8f else 10f)
                else -> dp(if (isPhone) 10f else 14f)
            }
        val bodyPadTop =
            when {
                isInsetCard -> dp(if (isPhone) 7f else 10f)
                layout == StoryGridCardLayout.COMPACT -> dp(if (isPhone) 7f else 8f)
                else -> dp(if (isPhone) 9f else 12f)
            }
        val bodyPadBot =
            when {
                isInsetCard -> dp(if (isPhone) 4f else 6f)
                layout == StoryGridCardLayout.COMPACT -> dp(if (isPhone) 8f else 9f)
                else -> dp(if (isPhone) 9f else 12f)
            }
        val gap = dp(if (layout == StoryGridCardLayout.COMPACT) 4f else if (isPhone) 5f else 6.5f)

        val bodyWrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
                setPadding(bodyPadH, bodyPadTop, bodyPadH, bodyPadBot)
            }
        val spine = View(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(dp(4.5f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                    marginEnd = dp(if (isPhone) 7f else 9f)
                }
            visibility = View.GONE
        }
        bodyWrap.addView(spine)
        cardView.spineBar = spine

        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        bodyWrap.addView(body)
        surface.addView(bodyWrap)

        val headWithBar =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val insetBar = View(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(dp(3f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                    marginEnd = dp(if (isPhone) 6f else 8f)
                }
            visibility = View.GONE
        }
        headWithBar.addView(insetBar)
        cardView.insetBar = insetBar

        val headStack =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val timeInTop = layout == StoryGridCardLayout.TOP_RAIL || layout == StoryGridCardLayout.COMPACT || layout == StoryGridCardLayout.TINTED
        val siteRow = makeSiteRow(cardView, isPhone, includeFavicon = true, includeTimeOnRight = timeInTop)
        headStack.addView(siteRow)

        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 3.5f else 4.5f)
                }
        }
        headStack.addView(title)
        cardView.titleView = title
        headWithBar.addView(headStack)
        body.addView(headWithBar)

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = gap
                }
        }
        body.addView(preview)
        cardView.previewView = preview

        body.addView(makeSpacer(1f))

        val divider = View(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, hairline()).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
            visibility = View.GONE
        }
        body.addView(divider)
        cardView.footerDivider = divider

        val footer =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 5f else 7f)
                    }
            }
        val tinted = layout == StoryGridCardLayout.TINTED
        footer.addView(makeAuthorAndTag(cardView, gap = dp(if (tinted) 6f else 5f), plainTag = tinted))
        if (!tinted) {
            val footRight = makeMetaText(tabular = true)
            val size = ViewGroup.LayoutParams.WRAP_CONTENT
            footer.addView(footRight, LinearLayout.LayoutParams(size, size).apply { marginStart = dp(6f) })
            cardView.footerRightView = footRight
        }
        body.addView(footer)
        cardView.footerRow = footer
    }

    /** G5 Borderless — floating canvas photo or subtle italic quote plate. */
    private fun buildBorderlessTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val plate = buildQuotePlate(cardView, isPhone, centered = false)
        surface.addView(plate)

        val copy =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 6f else 8f)
                    }
                setPadding(dp(1f), 0, dp(1f), 0)
            }
        copy.addView(makeSiteRow(cardView, isPhone, includeTimeOnRight = true))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(3.5f)
                }
        }
        copy.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(3.5f)
                }
        }
        copy.addView(preview)
        cardView.previewView = preview

        val footer = makeOptionalMetaFooter(cardView)
        copy.addView(footer)
        surface.addView(copy)
    }

    /** G6 Bento Tile — corner square thumbnail beside site + title for uniform mixed grids. */
    private fun buildBentoTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
        variant: String = "default",
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val content =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        surface.addView(content)

        val topRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.TOP
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val topLeft =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        topLeft.addView(makeSiteRow(cardView, isPhone))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4f else 5.5f)
                }
        }
        topLeft.addView(title)
        cardView.titleView = title

        val thumbSide = dp(if (isPhone) 46f else 68f)
        val thumbGap = dp(if (isPhone) 7f else 10f)
        val leftThumb = variant == "left-thumb"
        val img = StoryCardImageView(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(thumbSide, thumbSide).apply {
                    if (leftThumb) marginEnd = thumbGap else marginStart = thumbGap
                }
        }
        if (leftThumb) {
            topRow.addView(img)
            topRow.addView(topLeft)
        } else {
            topRow.addView(topLeft)
            topRow.addView(img)
        }
        cardView.imageView = img
        content.addView(topRow)

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 9f)
                }
        }
        content.addView(preview)
        cardView.previewView = preview
        content.addView(makeSpacer(1f))

        val footer =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 5f else 8f)
                    }
            }
        val right = makeMetaText(tabular = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(6f) }
        }
        footer.addView(makeAuthorAndTag(cardView))
        footer.addView(right)
        content.addView(footer)
        cardView.footerRow = footer
        cardView.footerRightView = right
    }

    /** G7 Gazette — double top rule, Chronicle serif, italic author credit. */
    private fun buildGazetteTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                setPadding(0, 0, 0, dp(if (isPhone) 9f else 12f))
            }
        cardView.surface = surface
        cardView.addView(surface)

        val dRule = View(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(3.5f)).apply {
                    bottomMargin = dp(if (isPhone) 7f else 9f)
                }
        }
        surface.addView(dRule)
        cardView.doubleTopRule = dRule

        val kickerRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }

        fun kickerLabel() =
            makeMetaText().apply {
                typeface = typefaces.sansBold
                isAllCaps = true
                textAlignment = View.TEXT_ALIGNMENT_VIEW_START
                letterSpacing = if (isPhone) 0.04f else 0.09f
            }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 10.5f else 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4f)
        }
        val site = kickerLabel()
        val spacer =
            View(context).apply {
                layoutParams = LinearLayout.LayoutParams(0, 0, 1f)
                visibility = View.GONE
            }
        val tag = kickerLabel()
        val dot = makeDotView().apply {
            (layoutParams as LinearLayout.LayoutParams).marginStart = dp(5f)
        }
        val time = makeMetaText(tabular = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(4f) }
        }
        val status =
            LinearLayout(context).apply {
                gravity = Gravity.CENTER_VERTICAL
                addView(dot)
                addView(time)
            }
        kickerRow.addView(fav)
        kickerRow.addView(site, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        kickerRow.addView(spacer)
        kickerRow.addView(status, LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        val kicker =
            object : LinearLayout(context) {
                init {
                    orientation = VERTICAL
                    addView(kickerRow)
                    addView(tag, LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT))
                }

                override fun onMeasure(
                    widthMeasureSpec: Int,
                    heightMeasureSpec: Int,
                ) {
                    if (tag.text.isNotEmpty()) {
                        // StoryGridCardBinder.kt gives the date priority. The second line can use the full card width.
                        measureChild(status, widthMeasureSpec, heightMeasureSpec)
                        val favReserved =
                            if (fav.visibility == VISIBLE) {
                                val flp = fav.layoutParams as MarginLayoutParams
                                flp.width + flp.marginEnd
                            } else {
                                0
                            }
                        val available = (MeasureSpec.getSize(widthMeasureSpec) - status.measuredWidth - favReserved).coerceAtLeast(0)
                        val name = cardView.lastBindData?.siteTitle ?: ""
                        val inline = StoryCardChrome.joinMeta(name, tag.text.toString())
                        val caps = site.transformationMethod.getTransformation(inline, site)
                        val wrap = Layout.getDesiredWidth(caps, site.paint) > available
                        val firstLine = if (wrap) name.trim() else inline
                        if (site.text != firstLine) site.text = firstLine
                        tag.visibility = if (wrap) VISIBLE else GONE
                    }
                    super.onMeasure(widthMeasureSpec, heightMeasureSpec)
                }
            }
        surface.addView(kicker)
        cardView.kickerContainer = kicker
        cardView.siteRow = kickerRow
        cardView.faviconView = fav
        cardView.siteRowSpacer = spacer
        cardView.kickerStatusView = status
        cardView.kickerLeftView = site
        cardView.kickerTagView = tag
        cardView.dotView = dot
        cardView.topTimeView = time

        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 5f else 7f)
                }
        }
        surface.addView(title)
        cardView.titleView = title

        val img = StoryCardImageView(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
        }
        surface.addView(preview)
        cardView.previewView = preview
        surface.addView(makeSpacer(1f))

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 5f else 8f)
                    }
            }
        val by =
            TextView(context).apply {
                typeface = typefaces.serifItalic
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 11f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f)
        }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f)
        }
        foot.addView(by)
        foot.addView(shared)
        foot.addView(saved)
        surface.addView(foot)
        cardView.footerRow = foot
        cardView.footerLeftView = by
        cardView.sharedIcon = shared
        cardView.savedIcon = saved
    }

    /** G8 Folio — Swiss zero-gap hairline grid with tabular monospace issue index. */
    private fun buildFolioTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val top =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.BOTTOM
                setPadding(0, 0, 0, dp(if (isPhone) 4.5f else 6f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val idx =
            TextView(context).apply {
                typeface = typefaces.monoBold
                includeFontPadding = false
                StoryCardChrome.applyTabularNumbers(this)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val rightWrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.END or Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f).apply {
                        marginStart = dp(6f)
                    }
            }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 11f else 12.5f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4f)
        }
        val kicker =
            TextView(context).apply {
                typeface = typefaces.sansBold
                isAllCaps = true
                letterSpacing = 0.08f
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                gravity = Gravity.END
                includeFontPadding = false
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        rightWrap.addView(fav)
        rightWrap.addView(kicker)
        top.addView(idx)
        top.addView(rightWrap)
        surface.addView(top)
        cardView.folioTopRow = top
        cardView.indexView = idx
        cardView.faviconView = fav
        cardView.kickerLeftView = kicker

        val img = StoryCardImageView(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 9f)
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 9f)
                }
        }
        surface.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4.5f else 7f)
                }
        }
        surface.addView(preview)
        cardView.previewView = preview
        surface.addView(makeSpacer(1f))

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 6f else 9f)
                    }
            }
        val tag =
            makeMetaText(mono = true, byline = true).apply {
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(5f) }
        val clock = makeMetaText(tabular = true, mono = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(4f) }
        }
        foot.addView(tag)
        foot.addView(dot)
        foot.addView(clock)
        surface.addView(foot)
        cardView.footerRow = foot
        cardView.footerLeftView = tag
        cardView.dotView = dot
        cardView.footerRightView = clock
    }

    /** G9 Ledger — ruled header band + headlines above bottom-anchored photo so titles align! */
    private fun buildLedgerTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val topBand =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(if (isPhone) 8f else 12f), dp(if (isPhone) 6f else 8f), dp(if (isPhone) 8f else 12f), dp(if (isPhone) 6f else 8f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        topBand.addView(
            makeSiteRow(cardView, isPhone, includeTimeOnRight = true).apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            },
        )
        surface.addView(topBand)
        cardView.ledgerTopBand = topBand

        val mid =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(if (isPhone) 8f else 12f), dp(if (isPhone) 8f else 11f), dp(if (isPhone) 8f else 12f), dp(if (isPhone) 8f else 12f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4f else 6f)
                }
        }
        mid.addView(title)
        mid.addView(preview)
        mid.addView(makeOptionalMetaFooter(cardView))
        surface.addView(mid)
        cardView.titleView = title
        cardView.previewView = preview

        val imgDiv = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, hairline())
        }
        surface.addView(imgDiv)
        cardView.imageTopDivider = imgDiv

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img
    }

    /** G10 Terminal — dashed border wire-service card with mono tags, 24h clock, and domain footer. */
    private fun buildTerminalTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val head =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 11f else 12f, 2.5f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4f)
        }
        val tag =
            TextView(context).apply {
                typeface = typefaces.monoBold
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
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        val clock = makeMetaText(tabular = true, mono = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(4f) }
        }
        head.addView(fav)
        head.addView(tag)
        head.addView(spacer)
        head.addView(dot)
        head.addView(clock)
        surface.addView(head)
        cardView.siteRow = head
        cardView.faviconView = fav
        cardView.siteRowSpacer = spacer
        cardView.kickerLeftView = tag
        cardView.dotView = dot
        cardView.topTimeView = clock

        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 5f else 7f)
                }
        }
        surface.addView(title)
        cardView.titleView = title

        val img = StoryCardImageView(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
        }
        surface.addView(img)
        cardView.imageView = img

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 5.5f else 7.5f)
                }
        }
        surface.addView(preview)
        cardView.previewView = preview
        surface.addView(makeSpacer(1f))

        val dash = View(context).apply {
            setLayerType(View.LAYER_TYPE_SOFTWARE, null)
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(2f)).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
        }
        surface.addView(dash)
        cardView.footerDivider = dash

        val domain = makeMetaText(mono = true)
        val author = makeMetaText(mono = true)
        val gap = dp(6f)
        val foot =
            object : LinearLayout(context) {
                init {
                    gravity = Gravity.CENTER_VERTICAL
                    layoutParams = LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.WRAP_CONTENT).apply { topMargin = dp(4f) }
                    addView(domain, LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f))
                    addView(author, LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.WRAP_CONTENT).apply { marginStart = gap })
                }

                override fun onMeasure(
                    widthMeasureSpec: Int,
                    heightMeasureSpec: Int,
                ) {
                    val limit =
                        if (domain.visibility == VISIBLE && MeasureSpec.getMode(widthMeasureSpec) == MeasureSpec.EXACTLY) {
                            val width = MeasureSpec.getSize(widthMeasureSpec) - gap
                            val domainWidth = domain.paint.measureText(domain.text.toString()).roundToInt()
                            maxOf(0, width / 2, width - domainWidth)
                        } else {
                            Int.MAX_VALUE
                        }
                    if (author.maxWidth != limit) author.maxWidth = limit
                    super.onMeasure(widthMeasureSpec, heightMeasureSpec)
                }
            }
        surface.addView(foot)
        cardView.footerRow = foot
        cardView.footerLeftView = domain
        cardView.footerRightView = author
    }

    /** G12 Spine — book-spine gradient vertical bar + tinted site pill chip. */
    private fun buildSpineTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val wrap =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                setPadding(dp(if (isPhone) 7f else 10f), dp(if (isPhone) 9f else 12f), dp(if (isPhone) 9f else 14f), dp(if (isPhone) 9f else 12f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val spine = View(context).apply {
            layoutParams =
                LinearLayout.LayoutParams(dp(4.5f), ViewGroup.LayoutParams.MATCH_PARENT).apply {
                    marginEnd = dp(if (isPhone) 7f else 10f)
                }
        }
        wrap.addView(spine)
        cardView.spineBar = spine

        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val chip =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(4f), dp(2f), dp(7f), dp(2f))
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        bottomMargin = dp(if (isPhone) 4.5f else 6f)
                    }
            }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 11.5f else 13f, 3f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val site = TextView(context).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
        }
        chip.addView(fav)
        chip.addView(site)
        body.addView(chip)
        cardView.siteChip = chip
        cardView.faviconView = fav
        cardView.siteNameView = site

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        body.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4.5f else 6f)
                }
        }
        body.addView(preview)
        cardView.previewView = preview
        body.addView(makeSpacer(1f))

        val foot =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 5f else 7f)
                    }
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f) }
        val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 10.5f).apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(3f) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 10.5f).apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4f) }
        val right = makeMetaText(tabular = true).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(5f) }
        }
        foot.addView(dot)
        foot.addView(shared)
        foot.addView(saved)
        foot.addView(makeAuthorAndTag(cardView))
        foot.addView(right)
        body.addView(foot)
        cardView.dotView = dot
        cardView.sharedIcon = shared
        cardView.savedIcon = saved
        cardView.footerRow = foot
        cardView.footerRightView = right

        wrap.addView(body)
        surface.addView(wrap)
    }

    /** G13 Poster Block — solid colored bottom masthead; flips to full-color card when text-only. */
    private fun buildPosterTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(if (isPhone) 10f else 14f), dp(if (isPhone) 9f else 12f), dp(if (isPhone) 10f else 14f), dp(if (isPhone) 9f else 12f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val bodyTag = StoryCardChrome.makeTagPill(context, typefaces).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    bottomMargin = dp(6f)
                }
            visibility = View.GONE
        }
        body.addView(bodyTag)
        cardView.bodyTagView = bodyTag

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        body.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4.5f else 6f)
                }
        }
        body.addView(preview)
        cardView.previewView = preview
        surface.addView(body)

        val mast =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(if (isPhone) 9f else 14f), dp(if (isPhone) 5.5f else 7f), dp(if (isPhone) 9f else 14f), dp(if (isPhone) 5.5f else 7f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val dot = makeDotView().apply { (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f) }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 11.5f else 13f, 3f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(5f)
        }
        val site = makeMetaText().apply { typeface = typefaces.sansSemibold }
        val author = makeMetaText().apply { typeface = typefaces.sansSemibold }
        val names =
            object : LinearLayout(context) {
                init {
                    layoutParams = LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f)
                    addView(site)
                    addView(author)
                }

                override fun onMeasure(
                    widthMeasureSpec: Int,
                    heightMeasureSpec: Int,
                ) {
                    // In StoryGridCardBinder.kt Poster can give each name its own line beside the time.
                    if (MeasureSpec.getMode(widthMeasureSpec) == MeasureSpec.EXACTLY) {
                        val credit = cardView.lastBindData?.author.orEmpty()
                        val inline =
                            site.visibility == VISIBLE &&
                                author.visibility == VISIBLE &&
                                site.paint.measureText("${site.text} · $credit") <= MeasureSpec.getSize(widthMeasureSpec)
                        orientation = if (inline) HORIZONTAL else VERTICAL
                        val label = if (inline) " · $credit" else credit
                        if (author.text != label) author.text = label
                    }
                    super.onMeasure(widthMeasureSpec, heightMeasureSpec)
                }
            }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 10.5f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        val right = makeMetaText(tabular = true).apply {
            typeface = typefaces.sansSemibold
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { marginStart = dp(6f) }
        }
        mast.addView(dot)
        mast.addView(fav)
        mast.addView(names)
        mast.addView(saved)
        mast.addView(right)
        surface.addView(mast)
        cardView.mastheadBar = mast
        cardView.dotView = dot
        cardView.faviconView = fav
        cardView.footerLeftView = site
        cardView.footerAuthorView = author
        cardView.savedIcon = saved
        cardView.footerRightView = right
    }

    /** G14 Cover — full-bleed 4:4.6 photography with eased dark scrim & frosted site pill. */
    private fun buildCoverTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val host =
            AspectFrameLayout(context).apply {
                aspectRatio = 4f / 4.6f
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = host
        cardView.aspectHost = host
        cardView.addView(host)

        val photo = StoryCardImageView(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        host.addView(photo)
        cardView.imageView = photo

        val scrim = View(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        host.addView(scrim)

        val padH = dp(if (isPhone) 9f else 13f)
        val padV = dp(if (isPhone) 8f else 12f)
        val overlay =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(padH, padV, padH, padV)
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        host.addCoverOverlay(overlay)

        // StoryGridCardBinder.kt places coverOutlineView above overlay so the theme-background read veil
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
                setPadding(dp(if (isPhone) 3f else 4f), dp(if (isPhone) 2f else 3f), dp(if (isPhone) 6f else 8f), dp(if (isPhone) 2f else 3f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        val fav = StoryCardChrome.makeFaviconView(context, if (isPhone) 11.5f else 13.5f, 3f).apply {
            (layoutParams as LinearLayout.LayoutParams).marginEnd = dp(4.5f)
        }
        val site = TextView(context).apply {
            maxLines = 1
            ellipsize = TextUtils.TruncateAt.END
            includeFontPadding = false
        }
        pill.addView(fav)
        pill.addView(site)
        topRow.addView(StoryCardChrome.coverSiteSlot(pill))
        val dot = makeDotView()
        val shared = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_share, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        val saved = StoryCardChrome.makeStatusIcon(context, R.drawable.ic_saved, 11f).apply { (layoutParams as LinearLayout.LayoutParams).marginStart = dp(4f) }
        topRow.addView(dot)
        topRow.addView(shared)
        topRow.addView(saved)
        overlay.addView(topRow)
        cardView.siteRow = topRow
        cardView.siteChip = pill
        cardView.faviconView = fav
        cardView.siteNameView = site
        cardView.dotView = dot
        cardView.sharedIcon = shared
        cardView.savedIcon = saved

        overlay.addView(makeSpacer(1f))

        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4f)
                }
        }
        val meta =
            makeMetaText(tabular = true, byline = true).apply {
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(4.5f)
                    }
            }
        overlay.addView(title)
        overlay.addView(preview)
        overlay.addView(meta)
        StoryCardChrome.bindCoverScrim(scrim, title)
        cardView.titleView = title
        cardView.previewView = preview
        cardView.footerLeftView = meta
    }

    /** G15 Split Glass — full-bleed photo with concentric frosted translucent caption drawer. */
    private fun buildGlassTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val host =
            AspectFrameLayout(context).apply {
                aspectRatio = 4f / 4.7f
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = host
        cardView.aspectHost = host
        cardView.addView(host)

        val photo = StoryCardImageView(context).apply {
            layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        host.addView(photo)
        cardView.imageView = photo

        val overlay =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        host.addView(overlay)
        cardView.glassOverlay = overlay

        val spacer = makeSpacer(1f)
        overlay.addView(spacer)
        cardView.glassSpacer = spacer

        val quoteWrap =
            FrameLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f)
                setPadding(
                    dp(if (isPhone) 9f else 15f),
                    dp(if (isPhone) 9f else 15f),
                    dp(if (isPhone) 9f else 15f),
                    dp(if (isPhone) 4f else 6f),
                )
                visibility = View.GONE
            }
        val quote =
            TextView(context).apply {
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                setLineSpacing(0f, 1.24f)
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.TOP)
            }
        quoteWrap.addView(quote)
        overlay.addView(quoteWrap)
        cardView.glassQuoteWrap = quoteWrap
        cardView.glassQuoteView = quote

        val drawerMargin = dp(if (isPhone) 5f else 7f)
        val drawer =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(
                    dp(if (isPhone) 8f else 11f),
                    dp(if (isPhone) 7f else 9.5f),
                    dp(if (isPhone) 8f else 11f),
                    dp(if (isPhone) 7f else 9.5f),
                )
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        setMargins(drawerMargin, 0, drawerMargin, drawerMargin)
                    }
            }
        drawer.addView(makeSiteRow(cardView, isPhone, includeTimeOnRight = true))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 3f else 4.5f)
                }
        }
        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(2.5f)
                }
        }
        drawer.addView(title)
        drawer.addView(preview)
        drawer.addView(makeOptionalMetaFooter(cardView))
        overlay.addView(drawer)
        cardView.glassDrawer = drawer
        cardView.titleView = title
        cardView.previewView = preview
    }

    /** G16 Gallery Mat — photo-first exhibition frame with tight 2-line caption beneath. */
    private fun buildGalleryTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        surface.addView(buildQuotePlate(cardView, isPhone, centered = true))

        val caption =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(dp(if (isPhone) 3f else 5f), dp(if (isPhone) 6f else 8.5f), dp(if (isPhone) 3f else 5f), 0)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val title = makeTitleView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        caption.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(3f)
                }
            visibility = View.GONE
        }
        caption.addView(preview)
        cardView.previewView = preview
        caption.addView(makeSpacer(1f))

        val siteRow = makeSiteRow(cardView, isPhone, includeTimeOnRight = true).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 4f else 5f)
                }
        }
        caption.addView(siteRow)
        caption.addView(makeOptionalMetaFooter(cardView))
        surface.addView(caption)
    }

    private fun buildQuotePlate(
        cardView: StoryGridCardView,
        isPhone: Boolean,
        centered: Boolean,
    ): AspectFrameLayout {
        val plate =
            AspectFrameLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                visibility = View.GONE
            }
        val pad = dp(if (isPhone) 8f else 13f)
        val inner =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = if (centered) Gravity.CENTER_VERTICAL else Gravity.TOP
                setPadding(pad, pad, pad, pad)
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            }
        val tag = StoryCardChrome.makeTagPill(context, typefaces).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        inner.addView(tag)
        if (!centered) inner.addView(makeSpacer(1f))
        val quote =
            StoryGridCardView.QuoteView(context).apply {
                ellipsize = TextUtils.TruncateAt.END
                includeFontPadding = false
                setLineSpacing(0f, 1.28f)
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(if (isPhone) 4f else 6f)
                    }
            }
        inner.addView(quote)
        plate.addView(inner)
        cardView.noImgPlate = plate
        cardView.noImgPlateTag = tag
        cardView.noImgPlateQuote = quote
        return plate
    }

    /**
     * NEW Sidecar — horizontal split card with flush left thumbnail or a dead-straight 5dp vertical
     * site bar clipped cleanly only on outer card corners (zero inner curve).
     */
    private fun buildSidecarTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        // Straight rectangular bar clipped only on outer corners by surface's clipToOutline.
        val bar = View(context).apply {
            layoutParams = LinearLayout.LayoutParams(dp(5f), ViewGroup.LayoutParams.MATCH_PARENT)
            visibility = View.GONE
        }
        surface.addView(bar)
        cardView.sidecarBar = bar

        val thumbW = dp(if (isPhone) 96f else 118f)
        val img = StoryCardImageView(context).apply {
            aspectRatio = 0f
            cornerRadiusPx = 0f
            scaleType = ImageView.ScaleType.CENTER_CROP
            layoutParams = LinearLayout.LayoutParams(thumbW, ViewGroup.LayoutParams.MATCH_PARENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val padH = dp(if (isPhone) 10f else 13f)
        val padV = dp(if (isPhone) 9f else 11f)
        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(padH, padV, padH, padV)
                layoutParams = LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        body.addView(makeSiteRow(cardView, isPhone, includeTimeOnRight = true))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4f)
                }
        }
        body.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4f)
                }
        }
        body.addView(preview)
        cardView.previewView = preview
        body.addView(makeSpacer(1f))
        body.addView(makeOptionalMetaFooter(cardView))
        surface.addView(body)
    }

    /** NEW Colorhead — full-width saturated site-color header band holding site + title above photo & excerpt. */
    private fun buildColorHeadTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val bandPadH = dp(if (isPhone) 10f else 13f)
        val bandPadV = dp(if (isPhone) 9f else 11f)
        val band =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(bandPadH, bandPadV, bandPadH, bandPadV)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        band.addView(makeSiteRow(cardView, isPhone, includeTimeOnRight = true))
        val title = makeTitleView().apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4.5f)
                }
        }
        band.addView(title)
        cardView.titleView = title
        surface.addView(band)
        cardView.colorHeadBand = band

        val img = StoryCardImageView(context).apply {
            cornerRadiusPx = 0f
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        val body =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(bandPadH, dp(if (isPhone) 8f else 10f), bandPadH, dp(if (isPhone) 9f else 11f))
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val preview = makePreviewView().apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        body.addView(preview)
        cardView.previewView = preview
        body.addView(makeSpacer(1f))
        body.addView(makeOptionalMetaFooter(cardView))
        surface.addView(body)
    }

    /** NEW Polaroid — thick instant-photo frame with generous lower chin and centered serif caption. */
    private fun buildPolaroidTree(
        cardView: StoryGridCardView,
        isPhone: Boolean,
    ) {
        val surface =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            }
        cardView.surface = surface
        cardView.addView(surface)

        val img = StoryCardImageView(context).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        surface.addView(img)
        cardView.imageView = img

        surface.addView(buildQuotePlate(cardView, isPhone, centered = true))

        val chin =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER_HORIZONTAL
                setPadding(dp(if (isPhone) 4f else 6f), dp(if (isPhone) 9f else 12f), dp(if (isPhone) 4f else 6f), 0)
                layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
            }
        val title = makeTitleView().apply {
            gravity = Gravity.CENTER_HORIZONTAL
            textAlignment = View.TEXT_ALIGNMENT_CENTER
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }
        chin.addView(title)
        cardView.titleView = title

        val preview = makePreviewView().apply {
            gravity = Gravity.CENTER_HORIZONTAL
            textAlignment = View.TEXT_ALIGNMENT_CENTER
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4f)
                }
            visibility = View.GONE
        }
        chin.addView(preview)
        cardView.previewView = preview
        chin.addView(makeSpacer(1f))

        val siteRow = makeSiteRow(cardView, isPhone, includeTimeOnRight = true).apply {
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(if (isPhone) 6f else 8f)
                }
        }
        chin.addView(siteRow)
        chin.addView(makeOptionalMetaFooter(cardView))
        surface.addView(chin)
    }

    private fun makeOptionalMetaFooter(cardView: StoryGridCardView): LinearLayout {
        val row =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                layoutParams =
                    LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                        topMargin = dp(4f)
                    }
                visibility = View.GONE
            }
        row.addView(makeAuthorAndTag(cardView))
        cardView.footerRow = row
        return row
    }

    companion object {
        /**
         * StoryGridCardBinder.kt dims the entire card surface as one unified alpha layer using the
         * single five-step linear scale in ReaderTextStyle.kt (1.0f unread; 0.88 / 0.68 / 0.48 / 0.30 / 0.12 read).
         */
        internal fun readCardAlpha(
            readChoice: String?,
            isRead: Boolean,
        ): Float = StoryCardChrome.readCardAlpha(readChoice, isRead)
    }
}
