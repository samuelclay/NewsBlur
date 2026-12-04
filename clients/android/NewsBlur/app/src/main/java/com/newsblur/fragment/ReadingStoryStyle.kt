package com.newsblur.fragment

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.util.TypedValue
import android.view.View
import android.widget.RelativeLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.newsblur.R
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.UIUtils

/**
 * ReadingStoryStyle.kt draws the top of a story page from the Story style choices in ReaderAppearance.kt, the
 * same ones the web and iOS (storyDetailView.css) offer: the size, color and weight of the title, the byline and
 * the tags (ReaderTextStyle.kt), the order and case of the date and author, how tags are drawn, and the shape, size and resting look of the action buttons.
 * ReadingItemFragment.kt calls it whenever it binds those views, so every call sets every property it owns.
 */
class ReadingStoryStyle(
    private val context: Context,
    private val appearance: ReaderAppearance,
) {
    private val book by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas) }
    private val medium by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) }
    private val semibold by lazy { ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas) }

    private fun dp(value: Int): Int = UIUtils.dp2px(context, value)

    /**
     * The title's size, color and weight. Its own look from fragment_readingitem.xml is the medium size, the
     * black color and the regular weight, which is drawn bold while the story is unread.
     */
    fun styleTitle(
        title: TextView,
        date: TextView,
        isRead: Boolean,
    ) {
        val ink = ReaderTextStyle.originalColor(title)
        val meta = ReaderTextStyle.originalColor(date)
        val size = appearance.value("sd_tsize")
        val color = appearance.value("sd_tcolor")
        title.typeface = titleTypeface(title, isRead)
        // The web sets the title in ems of the story text; here the same steps are taken from the title's own 17sp.
        title.textSize = 17f * (TITLE_SIZES[size] ?: 1.45f) / 1.45f
        title.letterSpacing = TITLE_TRACKING[size] ?: 0f
        title.setTextColor(if (color == "black") ink else ReaderTextStyle.headerTone(color, meta, ink))
    }

    /** The title's typeface for a read or an unread story (ReadingItemFragment.kt updateStoryReadTitleState). */
    fun titleTypeface(
        title: TextView,
        isRead: Boolean,
    ): Typeface? {
        val original = title.getTag(R.id.story_row_style_original) as? Typeface ?: title.typeface.also { title.setTag(R.id.story_row_style_original, it) }
        val weight = appearance.value("sd_tweight")
        return if (weight == "regular") {
            Typeface.create(original, if (isRead) Typeface.NORMAL else Typeface.BOLD)
        } else {
            ReaderTextStyle.typeface(context, weight)
        }
    }

    /**
     * Sets the date and author under the title: date then author, author then date, one above the other, or in
     * small capitals, in the byline's size, color and weight. Either can be turned off. [author] is null when the
     * story names none.
     */
    fun styleByline(
        title: TextView,
        date: TextView,
        authors: TextView,
        dateText: CharSequence,
        author: CharSequence?,
        isAuthorTrained: Boolean,
    ) {
        val style = appearance.value("sd_meta")
        val showDate = appearance.isOn("sd_date")
        val showAuthor = appearance.isOn("sd_author") && !author.isNullOrEmpty()
        val authorFirst = showAuthor && (style == "author" || style == "stacked" || !showDate)
        val both = showDate && showAuthor
        val isCaps = style == "caps"
        val scale = ReaderTextStyle.scale(appearance.value("sd_msize"))
        val weight = appearance.value("sd_mweight")

        date.visibility = if (showDate) View.VISIBLE else View.GONE
        authors.visibility = if (showAuthor) View.VISIBLE else View.GONE
        listOf(date, authors).forEach { view ->
            view.isAllCaps = isCaps
            view.letterSpacing = if (isCaps) 0.08f else 0f
            view.textSize = (if (isCaps) 11f else 12f) * scale
            val ownTypeface = ReaderTextStyle.originalTypeface(view)
            view.typeface = if (weight == "regular") ownTypeface else ReaderTextStyle.typeface(context, weight)
        }
        // An author trained up or down keeps the green or red ReadingItemFragment.kt gave it.
        val tone = ReaderTextStyle.headerTone(appearance.value("sd_mcolor"), ReaderTextStyle.originalColor(date), ReaderTextStyle.originalColor(title))
        date.setTextColor(tone)
        if (!isAuthorTrained) authors.setTextColor(tone)
        val sideBySide = both && style != "stacked"
        date.text = if (sideBySide && authorFirst) BULLET + dateText else dateText
        authors.text = if (sideBySide && !authorFirst) BULLET + author else author ?: ""
        authors.minWidth = if (authorFirst) 0 else dp(80)

        val dateParams = date.layoutParams as RelativeLayout.LayoutParams
        val authorParams = authors.layoutParams as RelativeLayout.LayoutParams
        listOf(dateParams, authorParams).forEach { params ->
            listOf(RelativeLayout.BELOW, RelativeLayout.ALIGN_START, RelativeLayout.ALIGN_TOP, RelativeLayout.END_OF).forEach(params::removeRule)
        }
        if (authorFirst) {
            authorParams.addRule(RelativeLayout.BELOW, title.id)
            authorParams.addRule(RelativeLayout.ALIGN_START, title.id)
            authorParams.topMargin = dp(8)
            authorParams.marginEnd = dp(12)
            if (sideBySide) {
                dateParams.addRule(RelativeLayout.ALIGN_TOP, authors.id)
                dateParams.addRule(RelativeLayout.END_OF, authors.id)
                dateParams.topMargin = 0
            } else {
                // Also the anchor for what follows when the date is off, so the tags stay below the author.
                dateParams.addRule(RelativeLayout.BELOW, authors.id)
                dateParams.addRule(RelativeLayout.ALIGN_START, title.id)
                dateParams.topMargin = dp(3)
            }
        } else {
            dateParams.addRule(RelativeLayout.BELOW, title.id)
            dateParams.addRule(RelativeLayout.ALIGN_START, title.id)
            dateParams.topMargin = dp(8)
            authorParams.addRule(RelativeLayout.ALIGN_TOP, date.id)
            authorParams.addRule(RelativeLayout.END_OF, date.id)
            authorParams.topMargin = 0
            authorParams.marginEnd = dp(16)
        }
        date.layoutParams = dateParams
        authors.layoutParams = authorParams
    }

    val showsTags: Boolean get() = appearance.isOn("sd_showtags")

    /** The chip theme paints a surface under a chip's fill, so tags drawn without a fill use a layout without one. */
    val tagLayout: Int
        get() = if (appearance.value("sd_tags") == "pill") R.layout.chip_view else R.layout.chip_view_bare

    /**
     * A story tag: a filled or outlined pill, or bare text as a hash tag, in capitals or as a link, in the tags'
     * size, color and weight. [title] and [date] are the story's own, for the colors a tag's color is mixed from.
     */
    fun styleTag(
        chip: Chip,
        tag: String,
        isTrained: Boolean,
        title: TextView,
        date: TextView,
    ) {
        val style = appearance.value("sd_tags")
        val isBare = style == "hash" || style == "caps" || style == "link"
        chip.text = if (style == "hash") "#$tag" else tag
        chip.isAllCaps = style == "caps"
        chip.letterSpacing = if (style == "caps") 0.08f else 0f
        chip.chipCornerRadius = dp(if (isBare) 4 else 999).toFloat()
        // A tag's size scales the whole tag: its text, its height and the room around the text.
        val scale = ReaderTextStyle.scale(appearance.value("sd_gsize"))
        chip.setTextSize(TypedValue.COMPLEX_UNIT_PX, chip.textSize * scale)
        chip.chipMinHeight = chip.chipMinHeight * scale
        chip.chipStartPadding = chip.chipStartPadding * scale
        chip.chipEndPadding = chip.chipEndPadding * scale
        chip.chipIconSize = chip.chipIconSize * scale
        val weight = appearance.value("sd_gweight")
        if (weight != "regular") chip.typeface = ReaderTextStyle.typeface(context, weight)
        // A tag trained up or down keeps its green or red fill in every style, so it still stands out.
        if (isTrained) return
        val color = appearance.value("sd_gcolor")
        if (color != "gray") {
            chip.setTextColor(ReaderTextStyle.headerTone(color, ReaderTextStyle.originalColor(date), ReaderTextStyle.originalColor(title)))
        }
        val ink = chip.currentTextColor
        when {
            style == "outline" -> {
                chip.chipBackgroundColor = ColorStateList.valueOf(Color.TRANSPARENT)
                chip.chipStrokeWidth = dp(1).toFloat()
                chip.chipStrokeColor = ColorStateList.valueOf(ColorUtils.setAlphaComponent(ink, 90))
            }
            isBare -> {
                chip.chipBackgroundColor = ColorStateList.valueOf(Color.TRANSPARENT)
                chip.chipStrokeWidth = 0f
                chip.chipStartPadding = 0f
                chip.chipEndPadding = dp(4).toFloat()
                if (style == "link") chip.setTextColor(ContextCompat.getColor(context, R.color.linkblue))
            }
        }
    }

    val actionHeight: Int get() = dp(if (appearance.value("sd_actionsize") == "regular") 44 else 38)

    private class ButtonLook(
        val radius: Int,
        val strokeWidth: Int,
        val background: ColorStateList?,
    )

    /**
     * An action button's shape, size and resting look. "Bordered" is the button as reading_item_actions.xml
     * draws it. Labels are handled by [styleActionLabel], since the fragment changes them as state changes.
     */
    fun styleAction(button: MaterialButton) {
        val original =
            button.getTag(R.id.story_row_style_original) as? ButtonLook
                ?: ButtonLook(button.cornerRadius, button.strokeWidth, button.backgroundTintList).also {
                    button.setTag(R.id.story_row_style_original, it)
                }
        val shape = appearance.value("sd_actions")
        val rest = appearance.value("sd_actionrest")
        val clear = ColorStateList.valueOf(Color.TRANSPARENT)
        if (shape == "ios") {
            button.cornerRadius = original.radius
            button.strokeWidth = original.strokeWidth
            button.backgroundTintList = original.background
        } else {
            button.cornerRadius = if (shape == "soft") dp(9) else dp(999)
            val isGhost = rest == "ghost"
            button.strokeWidth = if (shape == "pill" && !isGhost) dp(1) else 0
            button.backgroundTintList = if (shape == "pill" || isGhost) clear else original.background
        }
        button.alpha = if (rest == "faded") 0.6f else 1f
        button.textSize = if (appearance.value("sd_actionsize") == "regular") 14f else 13f
    }

    /** With names off a button shows its icon alone; its name stays as the spoken description. */
    fun styleActionLabel(button: MaterialButton) {
        if (button.text.isNotEmpty()) button.contentDescription = button.text
        if (!appearance.isOn("sd_labels")) {
            button.text = ""
            button.iconPadding = 0
        }
    }

    val showsActionLabels: Boolean get() = appearance.isOn("sd_labels")

    companion object {
        /** The title's size in ems of the story text, as story_detail/header.css has it. */
        private val TITLE_SIZES = mapOf("xs" to 1.15f, "s" to 1.3f, "m" to 1.45f, "l" to 1.72f, "xl" to 2.1f)
        private val TITLE_TRACKING = mapOf("l" to -0.012f, "xl" to -0.022f)

        private const val BULLET = "•   "
    }
}
