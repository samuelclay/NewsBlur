package com.newsblur.fragment

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Color
import android.graphics.Typeface
import android.util.TypedValue
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.newsblur.R
import com.newsblur.design.StoryHeaderPalette
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.UIUtils

/**
 * ReadingStoryStyle.kt draws the top of a story page from the Story style choices in ReaderAppearance.kt, the
 * same ones the web and iOS (storyDetailView.css) offer: the size, color and weight of the title, the byline and
 * the tags (ReaderTextStyle.kt), how tags are drawn, and the shape, size and resting look of the action buttons.
 * ReadingStoryHeader.kt lays the header out and sets its byline.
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
     * The title's size and weight. ReadingStoryHeader.kt sets its color against the layout's background.
     * Its own look from fragment_readingitem.xml is the medium size, the
     * black color and the regular weight, which is drawn bold while the story is unread.
     */
    fun styleTitle(
        title: TextView,
        isRead: Boolean,
    ) {
        val size = appearance.value("sd_tsize")
        title.typeface = titleTypeface(title, isRead)
        // The web sets the title in ems of the story text; here the same steps are taken from the title's own 17sp.
        // Longform's extra large title is the largest of any header layout (ReadingStoryHeader.kt).
        val effectiveHeader = StoryHeaderLayout.effective(appearance.value("sd_header"), appearance.value("sd_variant"))
        val isLongformXl = size == "xl" && effectiveHeader == StoryHeaderLayout.LONGFORM
        title.textSize = 17f * (if (isLongformXl) LONGFORM_XL_TITLE else TITLE_SIZES[size] ?: 1.45f) / 1.45f
        title.letterSpacing = TITLE_TRACKING[size] ?: 0f
    }

    /** The title's typeface for a read or an unread story (ReadingItemFragment.kt updateStoryReadTitleState). */
    fun titleTypeface(
        title: TextView,
        isRead: Boolean,
    ): Typeface? {
        val original = title.getTag(R.id.story_row_style_original) as? Typeface ?: title.typeface.also { title.setTag(R.id.story_row_style_original, it) }
        val weight = appearance.value("sd_tweight")
        val header = StoryHeaderLayout.effective(appearance.value("sd_header"), appearance.value("sd_variant"))
        // Print & editorial styles set their headline in a serif whatever the story font (ReadingStoryHeader.kt).
        if (header == StoryHeaderLayout.GAZETTE ||
            header == StoryHeaderLayout.QUIET ||
            header == StoryHeaderLayout.SPLITHERO ||
            header == StoryHeaderLayout.OVERLAP
        ) {
            val isHeavy = ReaderTextStyle.isHeavy(weight)
            return Typeface.create(Typeface.SERIF, if (isHeavy) Typeface.BOLD else Typeface.NORMAL)
        }
        return if (weight == "regular") {
            Typeface.create(original, if (isRead) Typeface.NORMAL else Typeface.BOLD)
        } else {
            ReaderTextStyle.typeface(context, weight)
        }
    }

    val showsTags: Boolean get() = appearance.isOn("sd_showtags")

    /** The chip theme paints a surface under a chip's fill, so tags drawn without a fill use a layout without one. */
    val tagLayout: Int
        get() = if (appearance.value("sd_tags") == "pill") R.layout.chip_view else R.layout.chip_view_bare

    /**
     * A story tag: a filled or outlined pill, or bare text as a hash tag, in capitals or as a link, in the tags'
     * size, color and weight. [ground] is the surface behind bare text and outlined tags.
     * [tint] replaces those colors on a header layout that sits on an image, a dark ground or the site's color.
     */
    fun styleTag(
        chip: Chip,
        tag: String,
        isTrained: Boolean,
        title: TextView,
        ground: Int,
        tint: StoryHeaderPalette.TagTint? = null,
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
        val color = appearance.value("sd_gcolor")
        if (isTrained || (tint == null && style == "pill")) {
            val fill = StoryHeaderPalette.tagFill(chip.chipBackgroundColor?.defaultColor ?: ground)
            chip.chipBackgroundColor = ColorStateList.valueOf(fill)
            // A trained tag keeps its green or red fill and thumb, even in styles with no color setting.
            if (isTrained) {
                val header = StoryHeaderLayout.effective(appearance.value("sd_header"), appearance.value("sd_variant"))
                val ink = StoryHeaderPalette.tone(if (header.hasTagColor(style)) color else "black", fill)
                chip.setTextColor(ink)
                chip.chipIconTint = ColorStateList.valueOf(ink)
            } else {
                chip.setTextColor(StoryHeaderPalette.tone(color, fill, ReaderTextStyle.originalColor(title)))
            }
            return
        }
        if (tint != null) {
            chip.setTextColor(tint.ink)
            chip.chipBackgroundColor = ColorStateList.valueOf(tint.fill)
        } else if (style == "link") {
            val link = UIUtils.getThemedColor(context, R.attr.linkText, android.R.attr.textColor)
            chip.setTextColor(StoryHeaderPalette.readable(link, ground))
        } else {
            chip.setTextColor(StoryHeaderPalette.tone(color, ground, ReaderTextStyle.originalColor(title)))
        }
        val ink = chip.currentTextColor
        when {
            style == "outline" -> {
                chip.chipBackgroundColor = ColorStateList.valueOf(Color.TRANSPARENT)
                chip.chipStrokeWidth = dp(1).toFloat()
                chip.chipStrokeColor = ColorStateList.valueOf(tint?.line ?: ColorUtils.setAlphaComponent(ink, 90))
            }
            isBare -> {
                chip.chipBackgroundColor = ColorStateList.valueOf(Color.TRANSPARENT)
                chip.chipStrokeWidth = 0f
                chip.chipStartPadding = 0f
                chip.chipEndPadding = dp(4).toFloat()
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
        button.cornerRadius =
            when (shape) {
                "ios" -> original.radius
                "soft" -> dp(9)
                else -> dp(999)
            }
        button.strokeWidth =
            when {
                rest == "ghost" -> 0
                shape == "ios" -> original.strokeWidth
                shape == "pill" -> dp(1)
                else -> 0
            }
        button.backgroundTintList =
            if (shape == "pill" || rest == "ghost") {
                ColorStateList.valueOf(Color.TRANSPARENT)
            } else {
                original.background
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
        private const val LONGFORM_XL_TITLE = 2.4f
    }
}
