package com.newsblur.team

import android.content.Context
import android.text.InputType
import android.view.inputmethod.EditorInfo
import android.widget.LinearLayout
import com.google.android.material.button.MaterialButton
import com.newsblur.R
import com.newsblur.team.TeamPersonalEmailSource.Sending
import com.newsblur.util.UIUtils

/**
 * TeamPersonalEmailViews.kt: the personal email line (TeamPersonalEmail.kt) at the top of the team dialog's Members tab,
 * for the viewer alone, where the web's card is, in a "Personal email" group of its own drawn with the dialog's pieces
 * (TeamSheetViews.kt) in the theme's colors. It draws nothing until the read says the account is asked or holds an
 * address. Settings' Account section draws the same holder's view (compose/SettingsScreen.kt PersonalEmailSection).
 */
class TeamPersonalEmailViews(
    private val context: Context,
    private val views: TeamSheetViews,
    private val source: TeamPersonalEmailSource,
) {
    fun render(
        content: LinearLayout,
        view: TeamPersonalEmailSource.View,
    ) {
        val shown = view.shown
        val busy = view.sending != null
        val group = views.group(content, context.getString(R.string.team_personal_email))
        val row = views.row(group, null, shown.hint)
        shown.address?.let { row.addView(views.text(it, 16f, bold = true).apply { setTextIsSelectable(true) }) }
        for (line in shown.lines) row.addView(views.text(saying(line)).apply { setPadding(0, UIUtils.dp2px(context, 4), 0, 0) })
        if (shown.field) field(row, view, shown.cancel)
        val again = if (view.sending == Sending.AGAIN) R.string.team_sending else R.string.team_personal_email_send_again
        val remove = if (view.sending == Sending.REMOVE) R.string.team_channels_removing else R.string.team_remove
        val buttons =
            listOfNotNull(
                views.button(context.getString(again), enabled = !busy) { source.sendAgain() }.takeIf { shown.sendAgain != null },
                views
                    .button(context.getString(R.string.team_security_change), enabled = !busy) { source.edit(true) }
                    .takeIf { shown.change },
                views
                    .button(context.getString(remove), enabled = !busy && !view.askingRemove) { source.askRemove() }
                    .takeIf { shown.remove },
            )
        if (buttons.isNotEmpty()) views.buttons(row, *buttons.toTypedArray())
        if (shown.otherAddress) {
            row.addView(views.link(context.getString(R.string.team_personal_email_other)) { if (!busy) source.edit(true) })
        }
        if (view.askingRemove) {
            views.confirm(
                row,
                context.getString(R.string.team_personal_email_remove_question),
                context.getString(R.string.team_remove),
                busy = busy,
                error = null,
                onAction = { source.confirmRemove() },
                onCancel = { source.cancelRemove() },
            )
        }
        view.refusal?.let { row.addView(views.error(it.message ?: context.getString(R.string.team_menu_refused))) }
    }

    // TeamPersonalEmailViews.kt: the email field and Add, with Cancel while changing an address: an email keyboard, no
    // capitals or corrections; what is typed goes to the holder (so a rotation keeps it) and is sent trimmed, and the
    // server checks it. The tag keeps its focus and cursor through the dialog's redraws.
    private fun field(
        row: LinearLayout,
        view: TeamPersonalEmailSource.View,
        cancel: Boolean,
    ) {
        val busy = view.sending != null
        var add: MaterialButton? = null
        val input =
            views.input(view.draft, R.string.team_personal_email) { typed ->
                source.draft = typed
                add?.let { button ->
                    button.isEnabled = !busy && TeamPersonalEmail.add(typed) != null
                    button.alpha = if (button.isEnabled) 1f else 0.6f
                }
            }
        input.tag = FIELD_TAG
        input.inputType =
            InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
        input.imeOptions = EditorInfo.IME_ACTION_SEND
        input.isEnabled = !busy
        input.setOnEditorActionListener { _, action, _ ->
            if (action == EditorInfo.IME_ACTION_SEND) source.add()
            action == EditorInfo.IME_ACTION_SEND
        }
        row.addView(input)
        val adding = if (view.sending == Sending.ADD) R.string.team_sending else R.string.team_security_add
        val typed = TeamPersonalEmail.add(view.draft) != null
        add = views.button(context.getString(adding), TeamSheetViews.Kind.MAIN, enabled = !busy && typed) { source.add() }
        val cancelButton =
            views.button(context.getString(R.string.team_cancel), enabled = !busy) { source.edit(false) }.takeIf { cancel }
        views.buttons(row, *listOfNotNull(add, cancelButton).toTypedArray())
    }

    private fun saying(line: TeamPersonalEmail.Saying): CharSequence =
        when (line) {
            is TeamPersonalEmail.Saying.Server -> line.message
            is TeamPersonalEmail.Saying.Waiting -> views.bolded(R.string.team_personal_email_waiting, line.email to true)
            is TeamPersonalEmail.Saying.Stays -> views.bolded(R.string.team_personal_email_stays, line.email to true)
        }

    companion object {
        const val FIELD_TAG = "personal_email"
    }
}
