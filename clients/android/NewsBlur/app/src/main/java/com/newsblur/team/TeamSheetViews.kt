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
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.StringRes
import androidx.core.widget.doAfterTextChanged
import com.google.android.material.button.MaterialButton
import com.newsblur.design.AiClassifierPalette
import com.newsblur.util.UIUtils
import java.text.DateFormat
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
                    backgroundTintList = ColorStateList.valueOf(0xFFC0392B.toInt())
                    setTextColor(0xFFFFFFFF.toInt())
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

    /** A sentence of the Activity log or the dialog, its names in bold (TeamActivityText.kt). */
    fun sentence(sentence: TeamActivityText.Sentence): CharSequence {
        val args = sentence.args
        val values =
            args.map { arg ->
                when (arg) {
                    is TeamActivityText.Arg.Text -> arg.value to arg.bold
                    is TeamActivityText.Arg.Res -> context.getString(arg.id) to arg.bold
                    is TeamActivityText.Arg.Plural -> context.resources.getQuantityString(arg.id, arg.quantity, arg.quantity) to false
                }
            }
        val markers = values.indices.map { "\u0001$it\u0002" }
        val template =
            if (sentence.plural != 0) {
                context.resources.getQuantityString(sentence.plural, sentence.quantity, *markers.toTypedArray())
            } else {
                context.getString(sentence.text, *markers.toTypedArray())
            }
        return bold(template, markers, values)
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
        markers.forEachIndexed { index, marker ->
            val start = out.indexOf(marker)
            if (start < 0) return@forEachIndexed
            val (value, isBold) = values[index]
            out.replace(start, start + marker.length, value)
            if (isBold) out.setSpan(StyleSpan(Typeface.BOLD), start, start + value.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        }
        return out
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
