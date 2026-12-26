package com.newsblur.widget

import android.content.Context
import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.StyleSpan
import android.util.TypedValue
import android.view.View
import android.widget.RemoteViews
import androidx.core.content.ContextCompat
import com.newsblur.R
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.UIUtils
import java.util.Locale

/**
 * WidgetStoryRow.kt draws a widget story (view_widget_story_item.xml) from the Story titles style choices in
 * ReaderAppearance.kt, the same ones StoryRowStyle.kt applies to the story list: the title's weight and size,
 * one byline of site, author and time in the chosen place and style, the preview, and the site color mark.
 * A widget is drawn through RemoteViews, which cannot move views or set a typeface, so the byline is a small
 * layout of its own (view_widget_story_byline.xml) added to one of three slots, and weight is a text span.
 */
internal class WidgetStoryRow(
    private val context: Context,
    private val appearance: ReaderAppearance,
) {
    /** What a story shows in its byline, before the reader's choices hide any of it. */
    class Byline(
        val site: String?,
        val author: String?,
        val time: String?,
    )

    /**
     * Fills the title, preview, byline and site color of [row]. Returns the byline's views, for the
     * caller to load the site icon into, or null when the byline shows no site.
     */
    fun bind(
        row: WidgetRemoteViews,
        title: String?,
        preview: String?,
        parts: Byline,
        feedColor: Int,
        feedFade: Int,
    ): RemoteViews? {
        bindTitle(row, title.orEmpty())
        val showsPreview = appearance.value(ReaderAppearance.PREVIEW_TEXT) != "title" && !preview.isNullOrBlank()
        row.setTextViewText(R.id.story_item_content, weighted(preview.orEmpty(), appearance.value("st_pweight")))
        row.setViewVisibility(R.id.story_item_content, if (showsPreview) View.VISIBLE else View.GONE)
        // A widget row is half the story list's, so each preview length gets half the list's two, four or six lines.
        val previewLines =
            when (appearance.value(ReaderAppearance.PREVIEW_TEXT)) {
                "short" -> 1
                "long" -> 3
                else -> 2
            }
        row.setInt(R.id.story_item_content, "setMaxLines", previewLines)
        row.setTextViewTextSize(
            R.id.story_item_content,
            TypedValue.COMPLEX_UNIT_SP,
            13f * ReaderTextStyle.scale(appearance.value("st_psize")),
        )
        row.setTextColor(R.id.story_item_content, tone("st_pcolor"))
        bindBars(row, feedColor, feedFade)
        return bindByline(row, parts)
    }

    private fun bindTitle(
        row: WidgetRemoteViews,
        title: String,
    ) {
        row.setTextViewText(R.id.story_item_title, weighted(title, appearance.value("st_title")))
        row.setTextColor(R.id.story_item_title, tone("st_color"))
        row.setTextViewTextSize(R.id.story_item_title, TypedValue.COMPLEX_UNIT_SP, 15f * appearance.titleScale())
    }

    /** A widget has two weights to draw with, so semibold and bold are bold and the lighter two are regular. */
    private fun weighted(
        text: String,
        weight: String,
    ): CharSequence {
        if (!ReaderTextStyle.isHeavy(weight)) return text
        return SpannableStringBuilder(text).apply { setSpan(StyleSpan(Typeface.BOLD), 0, length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE) }
    }

    /**
     * One of the five colors for the title ("st_color"), byline ("st_mcolor") or preview ("st_pcolor"). A
     * widget is always light text on its own dark panel, whatever the app's theme, and its preview is dimmer
     * than its byline, so each text is stepped from the color it has always had: lighter choices let less of
     * it through and darker ones move it toward the title's, the strongest (ReaderTextStyle.kt steppedTone).
     * Every choice of one text is then a different color, and the default is the color drawn before.
     */
    private fun tone(key: String): Int {
        val title = ContextCompat.getColor(context, R.color.widget_story_title)
        val (usual, own) =
            when (key) {
                "st_color" -> "black" to title
                "st_mcolor" -> "light" to ContextCompat.getColor(context, R.color.widget_story_date_time)
                else -> "gray" to ContextCompat.getColor(context, R.color.widget_story_content)
            }
        return ReaderTextStyle.steppedTone(appearance.value(key), usual, own, title)
    }

    /** The site color is a wide pair of bars, the same pair held off the row's edges, a thin pair, or nothing. */
    private fun bindBars(
        row: WidgetRemoteViews,
        feedColor: Int,
        feedFade: Int,
    ) {
        val choice = appearance.value("st_bar")
        val wide = if (choice == "bar" || choice == "inset") View.VISIBLE else View.GONE
        val thin = if (choice == "hair") View.VISIBLE else View.GONE
        row.setViewVisibility(R.id.story_item_favicon_borderbar_1, wide)
        row.setViewVisibility(R.id.story_item_favicon_borderbar_2, wide)
        row.setViewVisibility(R.id.story_item_hairline_1, thin)
        row.setViewVisibility(R.id.story_item_hairline_2, thin)
        listOf(R.id.story_item_favicon_borderbar_1, R.id.story_item_hairline_1).forEach { row.setViewBackgroundColor(it, feedColor) }
        listOf(R.id.story_item_favicon_borderbar_2, R.id.story_item_hairline_2).forEach { row.setViewBackgroundColor(it, feedFade) }
        val inset = if (choice == "inset") UIUtils.dp2px(context, 6) else 0
        row.setViewPadding(R.id.story_item_bars, 0, inset, 0, inset)
    }

    private fun bindByline(
        row: WidgetRemoteViews,
        parts: Byline,
    ): RemoteViews? {
        // A recycled row may hold the byline of the story it showed before, in any slot.
        SLOTS.values.forEach { row.removeAllViews(it) }

        val style = appearance.value("st_meta")
        val order = appearance.value("st_order")
        val place = appearance.value("st_place")
        val isCaps = style == "caps"
        val isHeavy = ReaderTextStyle.isHeavy(appearance.value("st_mweight"))
        val showSiteIcon = appearance.isOn("st_siteicon")
        val site = parts.site?.takeIf { appearance.isOn("st_site") && it.isNotBlank() }
        val author = parts.author?.takeIf { appearance.isOn("st_author") && it.isNotBlank() }
        val time = parts.time?.takeIf { appearance.isOn("st_time") && it.isNotBlank() }
        val size = (if (isCaps) 10.5f else 12f) * ReaderTextStyle.scale(appearance.value("st_msize"))
        val color = tone("st_mcolor")

        fun buildBylineView(
            text: CharSequence,
            dateText: String?,
            showsIcon: Boolean,
        ): RemoteViews =
            RemoteViews(context.packageName, R.layout.view_widget_story_byline).apply {
                setTextColor(R.id.story_item_byline, color)
                setTextColor(R.id.story_item_date, color)
                setTextViewText(R.id.story_item_byline, text)
                setTextViewTextSize(R.id.story_item_byline, TypedValue.COMPLEX_UNIT_SP, size)
                setTextViewText(R.id.story_item_date, dateText.orEmpty())
                setTextViewTextSize(R.id.story_item_date, TypedValue.COMPLEX_UNIT_SP, size)
                setViewVisibility(R.id.story_item_date, if (!dateText.isNullOrEmpty()) View.VISIBLE else View.GONE)
                setViewVisibility(R.id.story_item_feedicon, if (showsIcon) View.VISIBLE else View.GONE)
            }

        fun appendStyledSite(
            target: SpannableStringBuilder,
            siteName: String,
        ) {
            target.append(if (isCaps) siteName.uppercase(Locale.getDefault()) else siteName)
            if (style == "site" || style == "time") {
                target.setSpan(StyleSpan(Typeface.BOLD), 0, target.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                // The site name stands out in the title's color while the byline keeps the color it has always had.
                if (appearance.value("st_mcolor") == "light") {
                    target.setSpan(
                        ForegroundColorSpan(ContextCompat.getColor(context, R.color.widget_story_title)),
                        0,
                        target.length,
                        Spanned.SPAN_EXCLUSIVE_EXCLUSIVE,
                    )
                }
            }
        }

        // Split mode puts the favicon and site name above the title, and author/date below when present.
        if (place == "split" && appearance.value("st_row") != "wire" && site != null) {
            val topText = SpannableStringBuilder()
            appendStyledSite(topText, site)
            if (isHeavy) {
                topText.setSpan(StyleSpan(Typeface.BOLD), 0, topText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            val topByline = buildBylineView(topText, dateText = null, showsIcon = showSiteIcon)
            row.addView(R.id.story_item_byline_above, topByline)

            val bottomTimeOnRight = style == "time" && time != null && author != null
            val bottomParts = orderedMetaParts(order, author, time.takeIf { !bottomTimeOnRight })
            val bottomText = SpannableStringBuilder()
            bottomParts.forEach { part ->
                if (bottomText.isNotEmpty()) bottomText.append(SEPARATOR)
                bottomText.append(if (isCaps) part.uppercase(Locale.getDefault()) else part)
            }
            if (bottomText.isNotEmpty() || bottomTimeOnRight) {
                if (isHeavy) {
                    bottomText.setSpan(StyleSpan(Typeface.BOLD), 0, bottomText.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                }
                val bottomByline =
                    buildBylineView(
                        text = bottomText,
                        dateText = if (bottomTimeOnRight) time else null,
                        showsIcon = false,
                    )
                row.addView(R.id.story_item_byline_below, bottomByline)
            }
            return topByline.takeIf { showSiteIcon }
        }

        val timeOnRight = style == "time" && time != null && (site != null || author != null || showSiteIcon)
        val text = SpannableStringBuilder()
        if (site != null) {
            appendStyledSite(text, site)
        }
        orderedMetaParts(order, author, time.takeIf { !timeOnRight }).forEach { part ->
            if (text.isNotEmpty()) text.append(SEPARATOR)
            text.append(if (isCaps) part.uppercase(Locale.getDefault()) else part)
        }
        if (text.isEmpty() && !showSiteIcon && !timeOnRight) return null
        if (isHeavy) {
            text.setSpan(StyleSpan(Typeface.BOLD), 0, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }

        val byline = buildBylineView(text, dateText = if (timeOnRight) time else null, showsIcon = showSiteIcon)
        row.addView(SLOTS[place] ?: R.id.story_item_byline_below, byline)
        return byline.takeIf { showSiteIcon }
    }

    companion object {
        val STYLE_KEYS =
            setOf(
                "st_title", "st_size", "st_color", "st_place", "st_order", "st_meta", "st_siteicon", "st_site", "st_author", "st_time", "st_bar",
                "st_msize", "st_mcolor", "st_mweight", "st_psize", "st_pcolor", "st_pweight",
                ReaderAppearance.PREVIEW_TEXT, ReaderAppearance.PREVIEW_IMAGE,
            )

        /** Orders author and inline time according to `st_order` for WidgetStoryRow.kt. */
        internal fun orderedMetaParts(
            order: String,
            author: String?,
            inlineTime: String?,
        ): List<String> = if (order == "date-author") listOfNotNull(inlineTime, author) else listOfNotNull(author, inlineTime)

        /** Every choice a widget row is drawn from, to tell whether a widget needs redrawing. */
        fun styleSnapshot(appearance: ReaderAppearance): String = STYLE_KEYS.joinToString("|") { appearance.value(it) }

        private const val SEPARATOR = " \u00B7 "

        private val SLOTS =
            mapOf(
                "above" to R.id.story_item_byline_above,
                "between" to R.id.story_item_byline_between,
                "below" to R.id.story_item_byline_below,
            )
    }
}
