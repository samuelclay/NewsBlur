package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.text.InputType
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.format.DateUtils
import android.text.style.StyleSpan
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.EditText
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.RadioButton
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import androidx.core.widget.doAfterTextChanged
import com.google.android.material.button.MaterialButton
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.newsblur.design.AiClassifierPalette
import com.newsblur.domain.CustomIcon
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.UIUtils
import java.text.DateFormat
import java.text.NumberFormat
import java.util.Date

/**
 * TeamSheetViews.kt: the pieces the team dialog (TeamDialogActivity.kt) and the join screen (TeamJoinActivity.kt) are
 * drawn from, the web's settings dialog pieces (common/settings_dialog.js): titled groups of rows, notices, buttons,
 * questions asked in place and errors, in the theme's colors (design/AiClassifierPalette.kt, as the AI credits screen
 * draws its cards), and the sentences and dates they say.
 */
class TeamSheetViews(
    private val context: Context,
    val colors: AiClassifierPalette.Colors,
) {
    private fun dp(value: Int) = UIUtils.dp2px(context, value)

    fun rounded(
        fill: Int,
        stroke: Int,
        radiusDp: Int = 10,
    ): GradientDrawable =
        GradientDrawable().apply {
            setColor(fill)
            setStroke(dp(1), stroke)
            cornerRadius = dp(radiusDp).toFloat()
        }

    fun text(
        value: CharSequence?,
        sizeSp: Float = 14f,
        color: Int = colors.textPrimary,
        bold: Boolean = false,
    ): TextView =
        TextView(context).apply {
            text = value
            textSize = sizeSp
            setTextColor(color)
            if (bold) setTypeface(typeface, Typeface.BOLD)
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
        }

    fun secondary(value: CharSequence?): TextView = text(value, 13f, colors.textSecondary)

    /** A titled group of rows on a card. Returns the card's body, where rows go. */
    fun group(
        parent: ViewGroup,
        title: CharSequence?,
    ): LinearLayout {
        title?.let { parent.addView(text(it, 13f, colors.textSecondary, bold = true).apply { setPadding(dp(4), dp(16), 0, dp(6)) }) }
        val card =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                background = rounded(colors.cardBackground, colors.cardBorder)
                setPadding(dp(14), dp(6), dp(14), dp(10))
            }
        parent.addView(card, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        return card
    }

    /** One row of a group: its title, a line under it, then its controls. Returns the row, where controls go. */
    fun row(
        group: LinearLayout,
        title: CharSequence?,
        hint: CharSequence? = null,
    ): LinearLayout {
        if (group.childCount > 0) {
            group.addView(
                View(context).apply { setBackgroundColor(colors.cardBorder) },
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(1)).apply { topMargin = dp(8) },
            )
        }
        val row = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        row.setPadding(0, dp(8), 0, 0)
        title?.let { row.addView(text(it, 15f, bold = true)) }
        hint?.let { row.addView(secondary(it).apply { setPadding(0, dp(2), 0, dp(4)) }) }
        group.addView(row)
        return row
    }

    /** A notice above the groups: a warning, the join screen's invitation, a request waiting on the viewer. */
    fun notice(
        parent: ViewGroup,
        title: CharSequence?,
        body: CharSequence?,
        warning: Boolean = false,
    ): LinearLayout {
        val box =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                background =
                    if (warning) {
                        rounded(
                            colors.warningBackground,
                            colors.warningBorder,
                            8,
                        )
                    } else {
                        rounded(colors.billingBackground, colors.billingBorder, 8)
                    }
                setPadding(dp(14), dp(12), dp(14), dp(12))
            }
        title?.let { box.addView(text(it, 15f, if (warning) colors.warningText else colors.textPrimary, bold = true)) }
        body?.let { box.addView(text(it, 14f, colors.textPrimary).apply { setPadding(0, dp(4), 0, 0) }) }
        parent.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(8)
            },
        )
        return box
    }

    /** A button: the main action filled in the accent, a destructive one in red, any other outlined. */
    fun button(
        label: CharSequence,
        kind: Kind = Kind.PLAIN,
        enabled: Boolean = true,
        onClick: () -> Unit,
    ): MaterialButton =
        MaterialButton(context, null, com.google.android.material.R.attr.materialButtonOutlinedStyle).apply {
            text = label
            isAllCaps = false
            isEnabled = enabled
            when (kind) {
                Kind.MAIN -> {
                    backgroundTintList = ColorStateList.valueOf(colors.accent)
                    setTextColor(colors.accentText)
                    strokeWidth = 0
                }
                Kind.DESTRUCTIVE -> {
                    backgroundTintList = ColorStateList.valueOf(colors.destructiveBackground)
                    setTextColor(colors.destructiveText)
                    strokeWidth = 0
                }
                Kind.PLAIN -> {
                    setTextColor(colors.textPrimary)
                    strokeColor = ColorStateList.valueOf(colors.cardBorder)
                }
            }
            alpha = if (enabled) 1f else 0.6f
            setOnClickListener { onClick() }
        }

    enum class Kind { MAIN, DESTRUCTIVE, PLAIN }

    /** Buttons side by side, wrapping onto a new line where a phone has no room. */
    fun buttons(
        parent: ViewGroup,
        vararg buttons: View,
    ): LinearLayout {
        val bar = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        buttons.forEachIndexed { index, button ->
            bar.addView(
                button,
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    if (index > 0) marginStart = dp(8)
                },
            )
        }
        parent.addView(
            bar,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(6)
            },
        )
        return bar
    }

    /** A text that acts as a link, in the accent, with a line under it in the secondary color. */
    fun link(
        label: CharSequence,
        note: CharSequence? = null,
        onClick: () -> Unit,
    ): LinearLayout {
        val box = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        box.addView(
            text(label, 14f, colors.accent, bold = true).apply {
                setPadding(0, dp(6), 0, 0)
                isClickable = true
                isFocusable = true
                setOnClickListener { onClick() }
            },
        )
        note?.let { box.addView(secondary(it)) }
        return box
    }

    /** What would be a confirmation dialog is asked in place, under the control that asked it (reader_team.js make_confirm). */
    fun confirm(
        parent: ViewGroup,
        question: CharSequence,
        action: CharSequence,
        busy: Boolean,
        error: String?,
        destructive: Boolean = true,
        onAction: () -> Unit,
        onCancel: () -> Unit,
    ) {
        val box =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                background = rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        box.addView(text(question))
        buttons(
            box,
            button(action, if (destructive) Kind.DESTRUCTIVE else Kind.MAIN, enabled = !busy, onClick = onAction),
            button(context.getString(com.newsblur.R.string.team_cancel), enabled = !busy, onClick = onCancel),
        )
        error?.let { box.addView(error(it)) }
        parent.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin =
                    dp(6)
            },
        )
    }

    /**
     * One option card of a choice made in place, the web's option cards (reader_team.js make_field_cards): its name, a
     * line saying what it means, a check on the chosen one and the accent around it. busy is what the card says while
     * its change is out ("Switching..."), with a spinner; enabled false leaves every card of the choice unpressable.
     * TalkBack reads it as a radio button.
     */
    fun optionCard(
        parent: ViewGroup,
        title: CharSequence,
        tip: CharSequence?,
        checked: Boolean,
        enabled: Boolean,
        busy: CharSequence? = null,
        onClick: () -> Unit,
    ): LinearLayout {
        val card =
            LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                background =
                    if (checked) {
                        rounded(colors.focusBackground, colors.accent, 8).apply { setStroke(dp(2), this@TeamSheetViews.colors.accent) }
                    } else {
                        rounded(colors.inputBackground, colors.cardBorder, 8)
                    }
                setPadding(dp(12), dp(10), dp(12), dp(10))
                isClickable = enabled
                isFocusable = enabled
                alpha = if (enabled || checked) 1f else 0.6f
                if (enabled) setOnClickListener { onClick() }
            }
        val head = LinearLayout(context).apply { orientation = LinearLayout.HORIZONTAL }
        head.gravity = Gravity.CENTER_VERTICAL
        head.addView(
            text(title, 15f, bold = true),
            LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f),
        )
        if (busy != null) {
            head.addView(
                ProgressBar(context).apply { isIndeterminate = true },
                LinearLayout.LayoutParams(dp(16), dp(16)),
            )
        } else if (checked) {
            head.addView(glyph(com.newsblur.R.drawable.ic_check, colors.accent, 18))
        }
        card.addView(head)
        (busy ?: tip)?.let { card.addView(secondary(it).apply { setPadding(0, dp(2), 0, 0) }) }
        val radioTitle = title.toString()
        card.accessibilityDelegate =
            object : View.AccessibilityDelegate() {
                override fun onInitializeAccessibilityNodeInfo(
                    host: View,
                    info: AccessibilityNodeInfo,
                ) {
                    super.onInitializeAccessibilityNodeInfo(host, info)
                    info.className = RadioButton::class.java.name
                    info.isCheckable = true
                    info.isChecked = checked
                    info.contentDescription = listOfNotNull(radioTitle, (busy ?: tip)?.toString()).joinToString(". ")
                }
            }
        parent.addView(
            card,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) },
        )
        return card
    }

    /** One chip of a set to pick from: a teammate (with their face) or a folder. note is why a locked chip can't change. */
    data class ChipItem(
        val label: String,
        val checked: Boolean,
        val enabled: Boolean,
        val face: String? = null,
        val note: String? = null,
        val onToggle: (Boolean) -> Unit,
    )

    /**
     * Chips that wrap onto as many lines as they need (the web's NB-pref-chips), each checked or not. single makes them
     * one choice that always has an answer; it is set before any chip is added, since setting it afterwards unchecks
     * the chips and would report that as a pick.
     */
    fun chips(
        parent: ViewGroup,
        items: List<ChipItem>,
        dark: Boolean,
        single: Boolean = false,
    ): ChipGroup {
        val group =
            ChipGroup(context).apply {
                chipSpacingVertical = dp(2)
                isSingleSelection = single
                isSelectionRequired = single
            }
        val states = arrayOf(intArrayOf(android.R.attr.state_checked), intArrayOf())
        for (item in items) {
            group.addView(
                Chip(context).apply {
                    text = listOfNotNull(item.label, item.note).joinToString("  ·  ")
                    isCheckable = true
                    isChecked = item.checked
                    isEnabled = item.enabled
                    alpha = if (item.enabled) 1f else 0.7f
                    setTextColor(colors.textPrimary)
                    chipBackgroundColor = ColorStateList(states, intArrayOf(colors.focusBackground, colors.inputBackground))
                    chipStrokeColor = ColorStateList(states, intArrayOf(colors.accent, colors.cardBorder))
                    chipStrokeWidth = dp(1).toFloat()
                    checkedIconTint = ColorStateList.valueOf(colors.accent)
                    item.face?.let {
                        chipIcon = TeamFaces.drawable(it, dark, dp(20))
                        isChipIconVisible = !item.checked
                    }
                    setOnCheckedChangeListener { _, checked ->
                        if (checked != item.checked) item.onToggle(checked)
                    }
                },
            )
        }
        parent.addView(
            group,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(4) },
        )
        return group
    }

    /** A small action in words, in the accent, for a row that buttons would make too tall (a site's Move and Remove). */
    fun action(
        label: CharSequence,
        description: CharSequence?,
        enabled: Boolean,
        onClick: () -> Unit,
    ): TextView =
        word(label, 14f, colors.accent, bold = true).apply {
            setPadding(0, dp(6), dp(16), dp(6))
            isEnabled = enabled
            alpha = if (enabled) 1f else 0.5f
            isClickable = enabled
            isFocusable = true
            contentDescription = description
            if (enabled) setOnClickListener { onClick() }
        }

    /** A button that shows a choice and opens the choices, such as the folder a folder sits in. */
    fun picker(
        label: CharSequence,
        enabled: Boolean,
        onClick: () -> Unit,
    ): MaterialButton =
        button(label, enabled = enabled, onClick = onClick).apply {
            letterSpacing = 0f
            setIconResource(com.newsblur.R.drawable.ic_arrow_down)
            iconSize = dp(18)
            iconGravity = MaterialButton.ICON_GRAVITY_TEXT_END
            iconTint = ColorStateList.valueOf(colors.textSecondary)
        }

    /** A small drawable glyph in one color, such as the check of a chosen card. Decorative for TalkBack. */
    fun glyph(
        @DrawableRes icon: Int,
        tint: Int,
        sizeDp: Int,
    ): ImageView =
        ImageView(context).apply {
            setImageResource(icon)
            imageTintList = ColorStateList.valueOf(tint)
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
        }

    /**
     * A team folder's icon: the team's own when it has one (drawn as the feed list draws folder icons,
     * CustomIconRenderer.java), the team glyph on the top level folder, or the plain folder glyph. A preset with no
     * color of its own is drawn in the text color, as the web's team dialog draws it (reader_team.js make_folder_icon).
     */
    fun folderIcon(
        icon: CustomIcon?,
        root: Boolean,
        sizeDp: Int,
    ): ImageView {
        val chosen = TeamFolderIcon.from(icon)
        val own =
            when {
                chosen == null -> null
                chosen.takesTextColor ->
                    CustomIconRenderer.renderPreset(
                        context,
                        chosen.data,
                        chosen.set ?: TeamFolderIconRules.OUTLINE,
                        dp(sizeDp),
                        colors.textPrimary,
                    )
                else -> CustomIconRenderer.renderIcon(context, chosen.toCustomIcon(), dp(sizeDp))
            }
        if (own != null) {
            return ImageView(context).apply {
                setImageBitmap(own)
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                layoutParams = LinearLayout.LayoutParams(dp(sizeDp), dp(sizeDp))
            }
        }
        return if (root) {
            glyph(com.newsblur.R.drawable.ic_team_people, colors.accent, sizeDp)
        } else {
            glyph(com.newsblur.R.drawable.ic_folder_closed, colors.textSecondary, sizeDp)
        }
    }

    /** A view laid out across a row, start to end, centered on the line, the way a list row lines up its pieces. */
    fun line(vararg pieces: View): LinearLayout =
        LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            pieces.forEachIndexed { index, piece ->
                addView(
                    piece,
                    (
                        piece.layoutParams as? LinearLayout.LayoutParams
                            ?: LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
                    ).apply { if (index > 0) marginStart = dp(8) },
                )
            }
        }

    /** A text sized to its words, for a line of pieces (line). */
    fun word(
        value: CharSequence?,
        sizeSp: Float = 14f,
        color: Int = colors.textPrimary,
        bold: Boolean = false,
    ): TextView =
        text(value, sizeSp, color, bold).apply {
            layoutParams = LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        }

    /** A text that fills what a line of pieces leaves (line). */
    fun fill(
        value: CharSequence?,
        sizeSp: Float = 14f,
        color: Int = colors.textPrimary,
        bold: Boolean = false,
    ): TextView =
        text(value, sizeSp, color, bold).apply {
            layoutParams =
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f)
        }

    fun error(message: String): TextView =
        text(message, 13f, colors.pausedText, bold = true).apply {
            setPadding(0, dp(4), 0, 0)
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }

    /** A field whose text outlives a redraw: draft is what was typed, kept by the caller. */
    fun input(
        value: String,
        @StringRes hint: Int,
        lines: Int = 1,
        numeric: Boolean = false,
        onChange: (String) -> Unit,
    ): EditText =
        EditText(context).apply {
            setText(value)
            setHint(hint)
            setTextColor(colors.textPrimary)
            setHintTextColor(colors.textSecondary)
            background = rounded(colors.inputBackground, colors.cardBorder, 6)
            setPadding(dp(10), dp(8), dp(10), dp(8))
            textSize = 15f
            inputType =
                when {
                    numeric -> InputType.TYPE_CLASS_NUMBER
                    lines > 1 ->
                        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
                            InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
                    else -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS
                }
            if (lines > 1) {
                minLines = lines
                gravity = Gravity.TOP or Gravity.START
            } else {
                isSingleLine = true
            }
            doAfterTextChanged { onChange(it?.toString().orEmpty()) }
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin =
                        dp(4)
                }
        }

    // ===== Words =====

    /**
     * A sentence of the Activity log or the dialog, its names in bold (TeamActivityText.kt), and the sentences that
     * follow it, each after a space, as the web joins them.
     */
    fun sentence(sentence: TeamActivityText.Sentence): CharSequence {
        val args = sentence.args
        val values =
            args.map { arg ->
                when (arg) {
                    is TeamActivityText.Arg.Text -> arg.value to arg.bold
                    is TeamActivityText.Arg.Res -> context.getString(arg.id) to arg.bold
                    is TeamActivityText.Arg.Plural -> plural(arg) to false
                    is TeamActivityText.Arg.Number -> NumberFormat.getIntegerInstance().format(arg.value) to arg.bold
                    is TeamActivityText.Arg.Names -> names(arg.names) to arg.bold
                    is TeamActivityText.Arg.Units -> TeamText(context).units(arg.counts.map(::plural)) to false
                    is TeamActivityText.Arg.Day -> monthDay(arg.millis) to arg.bold
                    is TeamActivityText.Arg.Joined -> names(arg.items.map(::plain)) to arg.bold
                    is TeamActivityText.Arg.Said -> sentence(arg.sentence).toString() to arg.bold
                }
            }
        val markers = values.indices.map { "\u0001$it\u0002" }
        val own =
            if (sentence.plural != 0) {
                context.resources.getQuantityString(sentence.plural, sentence.quantity, *markers.toTypedArray())
            } else {
                context.getString(sentence.text, *markers.toTypedArray())
            }
        val template = if (sentence.ended) context.getString(com.newsblur.R.string.team_activity_sentence_ended, own) else own
        val said = SpannableStringBuilder(bold(template, markers, values))
        for (next in sentence.following) said.append(' ').append(sentence(next))
        return said
    }

    private fun plural(arg: TeamActivityText.Arg.Plural): String = context.resources.getQuantityString(arg.id, arg.quantity, arg.quantity)

    // TeamSheetViews.kt: one value of a joined list (TeamActivityText.Arg.Joined) as plain words.
    private fun plain(arg: TeamActivityText.Arg): String =
        when (arg) {
            is TeamActivityText.Arg.Text -> arg.value
            is TeamActivityText.Arg.Res -> context.getString(arg.id)
            is TeamActivityText.Arg.Plural -> plural(arg)
            is TeamActivityText.Arg.Number -> NumberFormat.getIntegerInstance().format(arg.value)
            is TeamActivityText.Arg.Names -> names(arg.names)
            is TeamActivityText.Arg.Units -> TeamText(context).units(arg.counts.map(::plural))
            is TeamActivityText.Arg.Day -> monthDay(arg.millis)
            is TeamActivityText.Arg.Joined -> names(arg.items.map(::plain))
            is TeamActivityText.Arg.Said -> sentence(arg.sentence).toString()
        }

    /** A string resource with its arguments, each set in bold where named so. */
    fun bolded(
        @StringRes id: Int,
        vararg args: Pair<String, Boolean>,
    ): CharSequence {
        val markers = args.indices.map { "\u0001$it\u0002" }
        return bold(context.getString(id, *markers.toTypedArray()), markers, args.toList())
    }

    private fun bold(
        template: String,
        markers: List<String>,
        values: List<Pair<String, Boolean>>,
    ): CharSequence {
        val out = SpannableStringBuilder(template)
        // TeamSheetViews.kt: a sentence may name the same value twice ("only teammates who get X can get it").
        markers.forEachIndexed { index, marker ->
            val (value, isBold) = values[index]
            var start = out.indexOf(marker)
            while (start >= 0) {
                out.replace(start, start + marker.length, value)
                if (isBold) out.setSpan(StyleSpan(Typeface.BOLD), start, start + value.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                start = out.indexOf(marker, start + value.length)
            }
        }
        return out
    }

    /** Usernames joined the way the reader's language joins a list (TeamText.kt). */
    fun names(names: List<String>): String = TeamText(context).names(names)

    /** A month and its day in the reader's zone and language, such as November 28 (reader_team.js notification_day). */
    fun monthDay(millis: Long): String {
        val locale = context.resources.configuration.locales[0]
        val pattern = android.text.format.DateFormat.getBestDateTimePattern(locale, "MMMMd")
        return java.text.SimpleDateFormat(pattern, locale).format(Date(millis))
    }

    /** A day, such as December 11, 2026 (reader_team.js format_day). */
    fun day(millis: Long?): String = millis?.let { DateFormat.getDateInstance(DateFormat.LONG).format(Date(it)) }.orEmpty()

    /** A moment of the Activity log, such as Dec 1, 12:06 AM, with the year when it isn't this year. */
    fun moment(millis: Long?): String =
        millis
            ?.let {
                DateUtils.formatDateTime(
                    context,
                    it,
                    DateUtils.FORMAT_SHOW_DATE or DateUtils.FORMAT_SHOW_TIME or DateUtils.FORMAT_ABBREV_MONTH,
                )
            }.orEmpty()
}
