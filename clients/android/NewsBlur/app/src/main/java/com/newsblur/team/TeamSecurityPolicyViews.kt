package com.newsblur.team

import android.content.Context
import android.graphics.Typeface
import android.os.Build
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.team.TeamSecurityRules.Change
import com.newsblur.team.TeamSecurityRules.Copy
import com.newsblur.team.TeamSecurityRules.Line
import com.newsblur.team.TeamSecurityRules.Mode
import com.newsblur.team.TeamSecurityRules.Read
import com.newsblur.team.TeamSecurityRules.Tone
import com.newsblur.team.TeamSecuritySource.Question
import com.newsblur.util.UIUtils

/**
 * TeamSecurityPolicyViews.kt: the SCIM token's one view, made once for the team dialog and put back into each redraw's
 * sheet, so the token lives in this one TextView alone (TeamSecuritySource.kt TeamTokenField). It has no view id and saves
 * no state of its own (isSaveEnabled false, freezesText false), so a turn of the device or a process death brings back an
 * empty view and no sheet. It can't be selected, so the system's own Copy never puts the token on the clipboard without
 * its sensitive mark, and autofill and content capture are told to leave it alone.
 */
class TeamScimTokenView(
    context: Context,
    views: TeamSheetViews,
) : TeamTokenField {
    val text =
        TextView(context).apply {
            id = View.NO_ID
            isSaveEnabled = false
            freezesText = false
            setTextIsSelectable(false)
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) importantForContentCapture = View.IMPORTANT_FOR_CONTENT_CAPTURE_NO
            typeface = Typeface.MONOSPACE
            textSize = 14f
            setTextColor(views.colors.textPrimary)
            // TeamSecurityPolicyViews.kt: the token reads left to right in every language.
            textDirection = View.TEXT_DIRECTION_LTR
            textAlignment = View.TEXT_ALIGNMENT_VIEW_START
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            background = views.rounded(views.colors.cardBackground, views.colors.cardBorder, 6)
            val pad = UIUtils.dp2px(context, 8)
            setPadding(pad, pad, pad, pad)
        }

    override fun show(token: String) {
        text.text = token
    }

    override fun value(): String? = text.text?.toString()?.takeIf { it.isNotEmpty() }

    override fun clear() {
        text.text = ""
    }

    /** Puts the view into this redraw's sheet, out of the last one's, filling what the line leaves. */
    fun place(line: LinearLayout) {
        (text.parent as? ViewGroup)?.removeView(text)
        line.addView(text, 0, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
    }
}

/**
 * TeamSecurityPolicyViews.kt: draws the Security tab's second half (TeamSecurityPolicy.kt) after its first three groups
 * (TeamSecurityViews.kt), in iOS's order (clients/ios/Classes/TeamSecurityPolicyView.swift): Joining, Require single
 * sign-on, Sessions and, for the owner alone, Provisioning (SCIM). Each switch is two option cards, On and Off, as the
 * dialog draws every on and off choice; a question is asked in place under its row and keeps a refusal under it; the SCIM
 * token's sheet takes the token row's buttons' place, as the web's does. A manager, and an Enterprise plan that ended,
 * read values with nothing to press. Colours are the theme's (design/AiClassifierPalette.kt).
 */
class TeamSecurityPolicyViews(
    private val activity: TeamDialogActivity,
    private val source: TeamSecuritySource,
    private val token: TeamScimTokenView,
    private val formats: TeamSecurityRules.Formats,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private val owner get() = source.role == TeamDialogRules.ROLE_OWNER

    fun render(
        groups: LinearLayout,
        read: Read,
        mode: Mode,
    ) {
        read.joining?.let { joining(groups, it, mode) }
        read.requireSso?.let { require(groups, it, mode) }
        read.sessions?.let { sessions(groups, it, mode) }
        val scim = read.scim
        if (scim != null && TeamSecurityPolicy.scimShown(read, source.role)) scim(groups, read, scim, mode)
    }

    // ===== Pieces =====

    private fun said(line: Line): CharSequence = line.server ?: line.ours?.let { views.sentence(it) } ?: ""

    private fun lines(
        parent: ViewGroup,
        lines: List<Line>,
        sizeSp: Float = 14f,
    ) {
        lines.forEach { line ->
            val color =
                when (line.tone) {
                    Tone.GOOD -> colors.matchText
                    Tone.WAIT -> colors.warningText
                    Tone.BAD -> colors.pausedText
                    Tone.NONE -> colors.textPrimary
                }
            parent.addView(views.text(said(line), sizeSp, color).apply { setPadding(0, dp(4), 0, 0) })
        }
    }

    private fun quiet(
        parent: ViewGroup,
        text: CharSequence,
    ) {
        parent.addView(views.text(text, 13f, colors.textSecondary).apply { setPadding(0, dp(6), 0, 0) })
    }

    private fun error(
        parent: ViewGroup,
        message: String?,
    ) {
        message?.let { parent.addView(views.error(it)) }
    }

    /** The two option cards of an on and off choice; a reader who can't change it reads "On" or "Off" instead. */
    private fun switch(
        row: LinearLayout,
        on: Boolean,
        onOpen: Boolean,
        offOpen: Boolean,
        choose: (Boolean) -> Unit,
    ) {
        views.optionCard(row, string(R.string.team_security_on), null, on, onOpen) { choose(true) }
        views.optionCard(row, string(R.string.team_security_off), null, !on, offOpen) { choose(false) }
    }

    private fun value(
        row: LinearLayout,
        on: Boolean,
    ) {
        val words = string(if (on) R.string.team_security_on else R.string.team_security_off)
        row.addView(views.text(words, 15f).apply { setPadding(0, dp(4), 0, 0) })
    }

    /** A question asked in place; it stays open with the server's refusal under it while its change is refused. */
    private fun ask(
        row: LinearLayout,
        question: CharSequence,
        @StringRes action: Int,
        key: String,
        destructive: Boolean,
    ) {
        val busy = key in source.busy
        views.confirm(
            row,
            question,
            string(if (busy) R.string.team_working else action),
            busy = busy,
            error = source.errors[key],
            destructive = destructive,
            onAction = { source.confirmQuestion() },
            onCancel = { source.cancelQuestion() },
        )
    }

    // ===== Joining =====

    private fun joining(
        parent: ViewGroup,
        joining: TeamSecurityPolicy.Joining,
        mode: Mode,
    ) {
        val name = activity.team?.name.orEmpty()
        val shown = TeamSecurityPolicy.joiningView(joining, owner, source.pendingJoining, name)
        val group = views.group(parent, string(R.string.team_security_joining))
        val row = views.row(group, string(R.string.team_security_join_row), views.sentence(shown.hint))
        if (!mode.controls) {
            value(row, shown.on)
            lines(row, shown.lines)
            return
        }
        val key = Change.Joining(true).key
        val busy = key in source.busy
        switch(
            row,
            shown.on,
            TeamSecurityPolicy.joiningOpen(joining, true, mode, busy),
            TeamSecurityPolicy.joiningOpen(joining, false, mode, busy),
        ) { source.switchJoining(it) }
        lines(row, shown.lines)
        if (shown.changeSize && activity.billingShown()) {
            row.addView(views.link(string(R.string.team_security_change_size)) { activity.openBillingTab() })
        }
        val question = joining.confirmMessage
        if (mode.changes && source.question == Question.JoiningOn && question != null) {
            ask(row, question, R.string.team_security_let_join, key, destructive = false)
        } else {
            error(row, source.errors[key])
        }
    }

    // ===== Require single sign-on =====

    private fun require(
        parent: ViewGroup,
        require: TeamSecurityPolicy.Require,
        mode: Mode,
    ) {
        val shown = TeamSecurityPolicy.requireView(require, owner, source.pendingRequire, formats)
        val group = views.group(parent, string(R.string.team_security_require))
        val row = views.row(group, string(R.string.team_security_require), string(R.string.team_security_require_hint))
        if (!mode.controls) {
            value(row, shown.on)
            lines(row, shown.lines)
            return
        }
        val key = Change.RequireSso(true).key
        val busy = key in source.busy
        // TeamSecurityPolicyViews.kt: while the server says it can't turn on, On can't be pressed, and its reasons are the
        // things to do first.
        switch(
            row,
            shown.on,
            TeamSecurityPolicy.requireOpen(require, shown, true, mode, busy),
            TeamSecurityPolicy.requireOpen(require, shown, false, mode, busy),
        ) { source.switchRequire(it) }
        lines(row, shown.reasons, 13f)
        lines(row, shown.lines)
        val on = require.confirmMessage
        val off = require.offConfirmMessage
        when {
            mode.changes && source.question == Question.RequireOn && on != null ->
                ask(row, on, R.string.team_security_require_it, key, destructive = false)
            mode.changes && source.question == Question.RequireOff && off != null ->
                ask(row, off, R.string.team_security_stop_requiring, key, destructive = true)
            else -> error(row, source.errors[key])
        }
    }

    // ===== Sessions =====

    private fun sessions(
        parent: ViewGroup,
        sessions: TeamSecurityPolicy.Sessions,
        mode: Mode,
    ) {
        val group = views.group(parent, string(R.string.team_security_sessions))
        val row = views.row(group, string(R.string.team_security_sign_out_after))
        if (!mode.controls) {
            lines(row, listOf(TeamSecurityPolicy.sessionLine(sessions.days)))
            return
        }
        val key = Change.SessionDays("").key
        val busy = key in source.busy
        val open = TeamSecurityPolicy.daysOpen(sessions, mode, busy)
        // TeamSecurityPolicyViews.kt: "[30] days" as one sentence in the reader's language and direction, split where the
        // field goes and worded for the number in it as it is typed; the number itself stays left to right.
        val before = views.word(null, 15f)
        val after = views.word(null, 15f)

        fun words(typed: String) {
            val (start, end) =
                TeamSecurityPolicy.daysWords(typed) { count ->
                    activity.resources.getQuantityString(R.plurals.team_security_days, count, TeamSecurityPolicy.DAYS_MARKER)
                }
            before.text = start.trim()
            before.visibility = if (start.isBlank()) View.GONE else View.VISIBLE
            after.text = end.trim()
            after.visibility = if (end.isBlank()) View.GONE else View.VISIBLE
        }
        val field =
            views
                .input(source.daysShown, R.string.team_security_no_limit, numeric = true) {
                    source.daysDraft = it
                    words(it)
                }.apply {
                    tag = "security:days"
                    importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
                    imeOptions = EditorInfo.IME_ACTION_DONE
                    textDirection = View.TEXT_DIRECTION_LTR
                    isEnabled = open
                    alpha = if (open || busy) 1f else 0.5f
                    setOnEditorActionListener { _, _, _ ->
                        source.saveDays()
                        true
                    }
                    layoutParams = LinearLayout.LayoutParams(dp(96), ViewGroup.LayoutParams.WRAP_CONTENT)
                }
        words(source.daysShown)
        row.addView(views.line(before, field, after).apply { setPadding(0, dp(4), 0, 0) })
        if (mode.changes) {
            val words = if (busy) R.string.team_saving else R.string.team_menu_save
            views.buttons(row, views.button(string(words), TeamSheetViews.Kind.MAIN, open) { source.saveDays() })
        }
        sessions.hint?.let { quiet(row, it) }
        sessions.refusal?.let { lines(row, listOf(Line(server = it, tone = Tone.WAIT)), 13f) }
        error(row, source.errors[key] ?: source.daysRefusal?.let { views.sentence(it).toString() })
    }

    // ===== Provisioning (SCIM) =====

    private fun scim(
        parent: ViewGroup,
        read: Read,
        scim: TeamSecurityPolicy.Scim,
        mode: Mode,
    ) {
        val group = views.group(parent, string(R.string.team_security_scim))
        views.row(group, null, string(R.string.team_security_scim_hint))
        scim.baseUrl?.let { base -> baseRow(views.row(group, null), read, base, mode) }
        tokenRow(views.row(group, string(R.string.team_security_token)), scim, mode)
        TeamSecurityPolicy.scimPeople(scim)?.let { people -> quiet(views.row(group, null), views.sentence(requireNotNull(people.ours))) }
    }

    /** The base URL to give the provider, with Copy, and the help to set it up at Okta and Microsoft Entra ID under it. */
    private fun baseRow(
        row: LinearLayout,
        read: Read,
        base: String,
        mode: Mode,
    ) {
        copyRow(row, string(R.string.team_security_scim_base_url), base)
        TeamSecurityPolicy.SCIM_HELP.forEach { name ->
            val help = TeamSecurityPolicy.scimHelp(name) ?: return@forEach
            // TeamSecurityPolicyViews.kt: a link opens its help, and closes it when it is the one open.
            val words = string(R.string.team_security_help_link, help.name)
            row.addView(views.link(words) { source.openHelp(name.takeIf { source.help != it }) })
            if (source.help == name && TeamSecurityPolicy.helpOpen(name, read, mode, source.role)) help(row, read, help)
        }
    }

    private fun copyRow(
        parent: ViewGroup,
        label: String,
        value: String,
    ) {
        parent.addView(views.text(label, 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        val text =
            views.fill(value, 13f).apply {
                typeface = Typeface.MONOSPACE
                setTextIsSelectable(true)
                textDirection = View.TEXT_DIRECTION_LTR
            }
        parent.addView(views.line(text, views.button(string(R.string.team_join_link_copy)) { source.copy(Copy.ScimBaseUrl) }))
    }

    /** One provider's SCIM setup help, under its link: where to go, the base URL to paste, what else, the work email. */
    private fun help(
        row: LinearLayout,
        read: Read,
        help: TeamSecurityRules.Help,
    ) {
        val box = box()
        box.addView(views.text(string(R.string.team_security_help_title, help.name), 15f, bold = true))
        lines(box, help.where)
        help.fields.forEach { (field, key) ->
            TeamSecurityPolicy.scimHelpValue(read, key)?.let { copyRow(box, string(R.string.team_security_paste_into, field), it) }
        }
        lines(box, help.settings + help.metadata)
        box.addView(views.link(string(R.string.team_notify_close)) { source.openHelp(null) })
        row.addView(box, boxParams(6))
    }

    private fun box() =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
            setPadding(dp(12), dp(10), dp(12), dp(10))
        }

    private fun boxParams(topDp: Int) =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(topDp) }

    /** The token's state and, for the owner, its buttons, its two questions, or the token's sheet in their place. */
    private fun tokenRow(
        row: LinearLayout,
        scim: TeamSecurityPolicy.Scim,
        mode: Mode,
    ) {
        lines(row, TeamSecurityPolicy.scimLines(scim, System.currentTimeMillis(), formats))
        if (!mode.controls) return
        if (mode.changes && source.tokenShown) {
            sheet(row)
            return
        }
        scim.refusal?.let { lines(row, listOf(Line(server = it, tone = Tone.WAIT)), 13f) }
        val making = Change.ScimToken.key in source.busy
        val stopping = Change.ScimOff.key in source.busy
        val tokenOpen = TeamSecurityPolicy.scimTokenOpen(scim, mode, source.busy)
        val stopOpen = mode.changes && !making && !stopping
        val question = source.question.takeIf { mode.changes }
        when (question) {
            Question.ScimNew -> {
                val words = string(R.string.team_security_new_token_question)
                ask(row, words, R.string.team_security_make_new_token, Change.ScimToken.key, destructive = false)
            }
            Question.ScimOff -> {
                val words = string(R.string.team_security_scim_off_question)
                ask(row, words, R.string.team_security_turn_off, Change.ScimOff.key, destructive = true)
            }
            else -> {
                fun busyOr(
                    busy: Boolean,
                    @StringRes words: Int,
                ) = string(if (busy) R.string.team_working else words)
                val buttons =
                    if (scim.on) {
                        listOf(
                            views.button(busyOr(making, R.string.team_security_make_new_token), enabled = tokenOpen) { source.makeToken() },
                            views.button(busyOr(stopping, R.string.team_security_turn_off), enabled = stopOpen) { source.askScimOff() },
                        )
                    } else {
                        val words = busyOr(making, R.string.team_security_make_token)
                        listOf(views.button(words, TeamSheetViews.Kind.MAIN, tokenOpen) { source.makeToken() })
                    }
                views.buttons(row, *buttons.toTypedArray())
                error(row, source.errors[Change.ScimToken.key] ?: source.errors[Change.ScimOff.key])
            }
        }
    }

    /** "Your SCIM token": the token in its monospaced box with Copy, the sentence that it won't be shown again, and Done. */
    private fun sheet(row: LinearLayout) {
        val box = box()
        box.addView(views.text(string(R.string.team_security_your_token), 15f, bold = true))
        val copy = views.button(string(R.string.team_join_link_copy)) { source.copyToken() }
        val line = views.line(copy).apply { setPadding(0, dp(6), 0, 0) }
        token.place(line)
        (line.getChildAt(1)?.layoutParams as? LinearLayout.LayoutParams)?.marginStart = dp(8)
        box.addView(line)
        quiet(box, string(R.string.team_security_token_once))
        views.buttons(box, views.button(string(R.string.team_security_token_done), TeamSheetViews.Kind.MAIN) { source.doneToken() })
        row.addView(box, boxParams(8))
    }
}
