package com.newsblur.team

import android.widget.LinearLayout
import android.widget.Toast
import androidx.annotation.StringRes
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.util.UIUtils
import kotlinx.coroutines.launch

/**
 * TeamContactForm.kt: "More than 10 teammates? Get in touch", which asks NewsBlur by email (apps/team/views.py contact)
 * in a form of the web's three fields, from the team dialog (TeamDialogActivity.kt) and the premium screen's "For
 * teams" row. The server checks what was typed and says why it can't send it; its message says it was sent.
 */
object TeamContactForm {
    fun show(
        activity: AppCompatActivity,
        views: TeamSheetViews,
        teamApi: TeamApi,
        teamName: String,
        @StringRes title: Int,
    ) {
        val form = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        val padding = UIUtils.dp2px(activity, 20)
        form.setPadding(padding, UIUtils.dp2px(activity, 8), padding, 0)
        var name = teamName
        var seats = ""
        var note = ""
        form.addView(views.input(name, R.string.team_contact_team_name) { name = it })
        form.addView(views.input("", R.string.team_contact_seats, numeric = true) { seats = it })
        form.addView(views.input("", R.string.team_contact_note, lines = 3) { note = it })
        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(title)
                .setView(form)
                .setPositiveButton(R.string.team_contact_send, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        val error = views.error("").apply { isVisible = false }
        form.addView(error)
        // TeamContactForm.kt: each request emails NewsBlur, so Send sends once at a time and goes grey meanwhile.
        val sending = TeamDialogRules.OneAtATime()
        dialog.setOnShowListener {
            val send = dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE)
            // TeamContactForm.kt: the buttons wear the team sheet's colors, which the premium screen's theme lacks.
            send.setTextColor(views.colors.accent)
            dialog.getButton(android.app.AlertDialog.BUTTON_NEGATIVE).setTextColor(views.colors.textSecondary)
            send.setOnClickListener {
                if (!sending.start()) return@setOnClickListener
                send.isEnabled = false
                activity.lifecycleScope.launch {
                    val answer = teamApi.send(TeamDialogRequests.askForSeats(name, seats, note))
                    sending.finished(answer.ok)
                    if (answer.ok) {
                        dialog.dismiss()
                        Toast.makeText(activity, answer.message ?: activity.getString(R.string.team_saved), Toast.LENGTH_LONG).show()
                    } else {
                        send.isEnabled = true
                        error.text = answer.message ?: activity.getString(R.string.team_menu_refused)
                        error.isVisible = true
                    }
                }
            }
        }
        dialog.show()
    }
}
