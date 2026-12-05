package com.newsblur.database

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextPaint
import android.text.style.MetricAffectingSpan
import android.view.View
import android.widget.ImageView
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryRowTypography
import com.newsblur.util.UIUtils
import com.newsblur.view.StoryThumbnailView
import kotlin.math.roundToInt

/** The views of one story row (view_story_row.xml) that StoryRowStyle.kt arranges. */
class StoryRowViews(
    val barOne: View,
    val barTwo: View,
    val dot: ImageView,
    val bylineIcon: ImageView,
    val byline: TextView,
    val bylineTime: TextView,
    val title: TextView,
    val preview: TextView,
    val oldMetadata: View,
    val saved: View,
    val shared: View,
)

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
 * it owns and recycled rows stay right.
 */
class StoryRowStyle(
    private val context: Context,
    private val appearance: ReaderAppearance,
) {
    private val book by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) }
    private val medium by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) }
    private val semibold by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas) }
    private val bold by lazy { Typeface.create(semibold, Typeface.BOLD) }

    /** The title's typeface. Only the "regular weight" read style changes it for a read story. */
    fun titleTypeface(isRead: Boolean): Typeface? {
        if (isRead && appearance.value("st_read") == "weight") return book
        return when (appearance.value("st_title")) {
            "regular" -> book
            "medium" -> medium
            "bold" -> bold
            else -> semibold
        }
    }

    private fun titleScale(): Float = appearance.titleScale()

    /** How far a read story moves toward the read colors: 1 is fully faded. */
    fun readBlend(): Float =
        when (appearance.value("st_read")) {
            "soft" -> 0.5f
            "weight" -> 0.15f
            else -> 1f
        }

    fun readColor(
        unread: Int,
        read: Int,
        isRead: Boolean,
    ): Int = if (isRead) ColorUtils.blendARGB(unread, read, readBlend()) else unread

    /** Opacity (0 to 255) for a read story's image, site icon and marks, given the opacity they have when fully faded. */
    fun readAlpha(
        faded: Int,
        isRead: Boolean,
    ): Int = if (isRead) (255 - (255 - faded) * readBlend()).roundToInt() else 255

    /** The three colors a row draws with before any color is chosen: the byline's, the preview's and the title's. */
    class RowColors(
        val byline: Int,
        val preview: Int,
        val title: Int,
    )

    /**
     * The color of the row's title ("st_color"), byline ("st_mcolor") or preview ("st_pcolor"). The five colors
     * are stepped from the row's own three (ReaderTextStyle.kt), once for an unread story and once for a read
     * one, so a read story keeps its read colors and fades as far as the Read stories choice says.
     */
    fun textColor(
        key: String,
        unread: RowColors,
        read: RowColors,
        isRead: Boolean,
    ): Int {
        val choice = appearance.value(key)
        return readColor(
            ReaderTextStyle.rowTone(choice, unread.byline, unread.preview, unread.title),
            ReaderTextStyle.rowTone(choice, read.byline, read.preview, read.title),
            isRead,
        )
    }

    fun apply(
        views: StoryRowViews,
        parts: StoryRowByline,
        typography: StoryRowTypography,
        spacing: SpacingStyle,
        isRead: Boolean,
        feedColor: Int,
    ) {
        views.title.typeface = titleTypeface(isRead)
        views.title.textSize = typography.titleSp * titleScale()
        views.preview.textSize = typography.previewSp * ReaderTextStyle.scale(appearance.value("st_psize"))
        views.preview.typeface = ReaderTextStyle.typeface(context, appearance.value("st_pweight"))
        views.dot.visibility = if (appearance.isOn("st_dot")) View.VISIBLE else View.GONE
        // The row's date and author line gives way to the one byline.
        views.oldMetadata.visibility = View.GONE

        val hasByline = bindByline(views, parts, typography)
        arrange(views, if (hasByline) appearance.value("st_place") else "", spacing)
        styleBars(views, feedColor)
    }

    /** Fills the byline. Returns false when every part is turned off or empty. */
    private fun bindByline(
        views: StoryRowViews,
        parts: StoryRowByline,
        typography: StoryRowTypography,
    ): Boolean {
        val style = appearance.value("st_meta")
        val weight = appearance.value("st_mweight")
        val site = parts.site?.takeIf { appearance.isOn("st_site") && it.isNotBlank() }
        val author = parts.author?.takeIf { appearance.isOn("st_author") && it.isNotBlank() }
        val time = parts.time?.takeIf { appearance.isOn("st_time") && it.isNotBlank() }
        val timeOnRight = style == "time" && time != null && (site != null || author != null)

        val text = SpannableStringBuilder()
        if (site != null) {
            text.append(site)
            // Plain sets the site name like the rest of the byline. The other styles keep it a weight heavier.
            if (style == "site" || style == "time") {
                text.setSpan(TypefaceSpan(siteTypeface(weight)), 0, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
        }
        listOfNotNull(author, time.takeIf { !timeOnRight }).forEach { part ->
            if (text.isNotEmpty()) text.append(SEPARATOR)
            text.append(part)
        }

        val isCaps = style == "caps"
        val size = (typography.metadataSp + 1f) * (if (isCaps) 0.9f else 1f) * ReaderTextStyle.scale(appearance.value("st_msize"))
        listOf(views.byline, views.bylineTime).forEach { view ->
            view.typeface = ReaderTextStyle.typeface(context, weight)
            view.textSize = size
            view.isAllCaps = isCaps
            view.letterSpacing = if (isCaps) 0.08f else 0f
        }

        val visible = text.isNotEmpty()
        views.byline.text = text
        views.byline.visibility = if (visible) View.VISIBLE else View.GONE
        views.bylineIcon.visibility = if (visible && site != null) View.VISIBLE else View.GONE
        (views.byline.layoutParams as RelativeLayout.LayoutParams).marginStart = if (site != null) UIUtils.dp2px(context, 6) else 0

        if (visible && timeOnRight) {
            views.bylineTime.text = time
            views.bylineTime.visibility = View.VISIBLE
            val reserved = views.bylineTime.paint.measureText(time).roundToInt() + UIUtils.dp2px(context, 14)
            views.byline.setPaddingRelative(0, 0, reserved, 0)
        } else {
            views.bylineTime.visibility = View.GONE
            views.byline.setPaddingRelative(0, 0, UIUtils.dp2px(context, 8), 0)
        }
        return visible
    }

    private fun siteTypeface(bylineWeight: String): Typeface? =
        when (bylineWeight) {
            "regular" -> medium
            "medium" -> semibold
            else -> bold
        }

    /** Orders title, byline and preview down the row by re-pointing their RelativeLayout rules. */
    private fun arrange(
        views: StoryRowViews,
        place: String,
        spacing: SpacingStyle,
    ) {
        val edge = spacing.getStoryContainerMargin(context)
        val gap = UIUtils.dp2px(context, 3)
        val hasPreview = views.preview.visibility == View.VISIBLE
        val titleId = views.title.id
        val bylineId = views.byline.id
        val previewId = views.preview.id

        // Each entry: the view above it (0 for the top of the row) and its top margin.
        val bylineAbove: Int
        val titleAbove: Int
        val previewAbove: Int
        when (place) {
            "above" -> {
                bylineAbove = 0
                titleAbove = bylineId
                previewAbove = titleId
            }
            "between" -> {
                titleAbove = 0
                bylineAbove = titleId
                previewAbove = bylineId
            }
            "below" -> {
                titleAbove = 0
                previewAbove = titleId
                bylineAbove = if (hasPreview) previewId else titleId
            }
            else -> {
                titleAbove = 0
                previewAbove = titleId
                bylineAbove = 0
            }
        }
        val last =
            when {
                place == "below" -> bylineId
                hasPreview -> previewId
                place == "between" -> bylineId
                else -> titleId
            }

        fun position(
            view: View,
            above: Int,
            top: Int,
            bottom: Int,
        ) {
            val params = view.layoutParams as RelativeLayout.LayoutParams
            params.removeRule(RelativeLayout.BELOW)
            params.removeRule(RelativeLayout.ALIGN_PARENT_TOP)
            if (above == 0) params.addRule(RelativeLayout.ALIGN_PARENT_TOP) else params.addRule(RelativeLayout.BELOW, above)
            params.topMargin = top
            params.bottomMargin = bottom
            view.layoutParams = params
        }

        // The title carries its own padding above and below, and the preview its own below.
        val titlePad = views.title.paddingTop
        val bylineTop =
            when (place) {
                "above" -> edge
                "between" -> 0
                else -> if (hasPreview) 0 else gap
            }
        val bylineBottom = if (last == bylineId) edge else if (place == "between" && hasPreview) gap else 0
        position(views.bylineIcon, bylineAbove, bylineTop, bylineBottom)
        position(views.byline, bylineAbove, bylineTop, bylineBottom)
        position(views.title, titleAbove, if (titleAbove == 0) (edge - titlePad).coerceAtLeast(0) else 0, if (last == titleId) (edge - titlePad).coerceAtLeast(0) else 0)
        position(views.preview, previewAbove, 0, if (last == previewId) (edge - views.preview.paddingBottom).coerceAtLeast(0) else 0)

        // Saved and shared marks sit beside the top of the title wherever the byline goes.
        listOf(views.saved, views.shared).forEach { mark ->
            val params = mark.layoutParams as RelativeLayout.LayoutParams
            params.removeRule(RelativeLayout.BELOW)
            params.addRule(RelativeLayout.ALIGN_TOP, titleId)
            params.topMargin = titlePad
            mark.layoutParams = params
        }
    }

    /** The site color at the row's leading edge: an inset mark, the full double bar, a hairline or nothing. */
    private fun styleBars(
        views: StoryRowViews,
        feedColor: Int,
    ) {
        val style = appearance.value("st_bar")
        val one = views.barOne.layoutParams as RelativeLayout.LayoutParams
        when (style) {
            "bar" -> {
                one.width = UIUtils.dp2px(context, 5)
                one.marginStart = 0
                one.topMargin = 0
                one.bottomMargin = 0
                views.barOne.visibility = View.VISIBLE
                views.barTwo.visibility = View.VISIBLE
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
                views.barOne.background =
                    GradientDrawable().apply {
                        shape = GradientDrawable.RECTANGLE
                        cornerRadius = UIUtils.dp2px(context, 2f)
                        setColor(feedColor)
                    }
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

    companion object {
        private const val SEPARATOR = "  ·  "
    }
}
