package com.newsblur.team

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.RadioButton
import android.widget.RadioGroup
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.team.TeamSecurityRules.Copy
import com.newsblur.team.TeamSecurityRules.Line
import com.newsblur.team.TeamSecurityRules.Mode
import com.newsblur.team.TeamSecurityRules.Provider
import com.newsblur.team.TeamSecurityRules.Read
import com.newsblur.team.TeamSecurityRules.Tone
import com.newsblur.util.UIUtils
import java.util.Locale
import java.util.TimeZone

/**
 * TeamSecurityViews.kt: the client secret's field, made once for the team dialog and put back into each redraw, so what is
 * typed in it lives in this one EditText alone (TeamSecuritySource.kt TeamSecretInput). It is a password field the
 * autofill services are told to leave alone, it saves no state of its own (isSaveEnabled false, no view id), and it goes
 * with the dialog, so a turn of the device or a process death brings back an empty field.
 */
class TeamSecretView(
    context: Context,
    views: TeamSheetViews,
) : TeamSecretText {
    val edit =
        EditText(context).apply {
            id = View.NO_ID
            isSaveEnabled = false
            importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO_EXCLUDE_DESCENDANTS
            tag = TAG
            setTextColor(views.colors.textPrimary)
            background = views.rounded(views.colors.inputBackground, views.colors.cardBorder, 6)
            val pad = UIUtils.dp2px(context, 10)
            setPadding(pad, UIUtils.dp2px(context, 8), pad, UIUtils.dp2px(context, 8))
            textSize = 15f
            contentDescription = context.getString(R.string.team_security_client_secret)
            // TeamSecurityViews.kt: a password's input type is set last, since it is what masks the text and keeps one line.
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        }

    override var text: String
        get() = edit.text?.toString().orEmpty()
        set(value) {
            edit.setText(value)
        }

    /** Puts the field into this redraw's form, out of the last one's. */
    fun place(
        parent: ViewGroup,
        enabled: Boolean,
    ) {
        (edit.parent as? ViewGroup)?.removeView(edit)
        edit.isEnabled = enabled
        parent.addView(
            edit,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = UIUtils.dp2px(edit.context, 4)
            },
        )
    }

    companion object {
        const val TAG = "security:secret"
    }
}

/**
 * TeamSecurityViews.kt: draws the team dialog's Security tab (TeamSecuritySource.kt) with the dialog's pieces
 * (TeamSheetViews.kt), in iOS's order (clients/ios/Classes/TeamSecurityView.swift): a failed read's notice with Try again;
 * the Premium Team card or an ended plan's sentence; the manager's line; then Domains, Identity provider and Test sign in,
 * and the second half's groups (TeamSecurityPolicyViews.kt).
 * On Premium Team the groups are drawn faded with nothing in them to press or type in. A question is asked in place under
 * the control that asked it, and the setup help for each SAML provider opens under its link. Colours are the theme's
 * (design/AiClassifierPalette.kt).
 */
class TeamSecurityViews(
    private val activity: TeamDialogActivity,
    private val source: TeamSecuritySource,
    private val secret: TeamSecretView,
    private val token: TeamScimTokenView,
) {
    private val views get() = activity.views
    private val colors get() = views.colors

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private val formats by lazy { formats(activity) }

    companion object {
        fun formats(context: Context): TeamSecurityRules.Formats {
            val locale = context.resources.configuration.locales[0] ?: Locale.getDefault()
            return TeamSecurityRules.Formats(
                TimeZone.getDefault(),
                locale,
                System.currentTimeMillis(),
                android.text.format.DateFormat.getBestDateTimePattern(locale, "MMMd"),
                android.text.format.DateFormat.getBestDateTimePattern(locale, "yMMMd"),
            )
        }
    }

    fun render(content: LinearLayout) {
        val read = source.read
        source.readError?.let { message ->
            views.notice(content, null, message, warning = true)
            views.buttons(content, views.button(string(R.string.team_try_again), TeamSheetViews.Kind.MAIN) { source.retryRead() })
        }
        if (read == null) {
            if (source.readError == null) quiet(content, string(R.string.team_loading), 12)
            return
        }
        val mode = source.mode
        if (mode.card) card(content, mode)
        val ended = mode.notice?.takeIf { mode.kind == TeamSecurityRules.Kind.ENDED && it.isNotEmpty() }
        if (ended != null) views.notice(content, null, ended, warning = true)
        if (mode.readOnlyLine) views.notice(content, null, string(R.string.team_security_read_only))
        val groups = LinearLayout(activity).apply { orientation = LinearLayout.VERTICAL }
        content.addView(groups, LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT))
        domains(groups, read, mode)
        provider(groups, read, mode)
        test(groups, read, mode)
        // TeamSecurityViews.kt: the second half's groups, Joining, Require single sign-on, Sessions and Provisioning.
        TeamSecurityPolicyViews(activity, source, token, formats).render(groups, read, mode)
        // TeamSecurityViews.kt: on Premium Team the groups are a preview, drawn as they would be with nothing to press.
        if (mode.disabled) {
            groups.alpha = 0.5f
            switchOff(groups)
        }
    }

    private fun switchOff(view: View) {
        view.isEnabled = false
        view.isClickable = false
        if (view is EditText) view.isFocusable = false
        if (view is ViewGroup) (0 until view.childCount).forEach { switchOff(view.getChildAt(it)) }
    }

    /** On Premium Team, what Premium Team Enterprise adds, and for the owner the way to Billing, where the plan changes. */
    private fun card(
        content: LinearLayout,
        mode: Mode,
    ) {
        val box = views.notice(content, string(R.string.team_security_card_title), string(R.string.team_security_card_text))
        if (mode.switchPlan && activity.billingShown()) {
            views.buttons(box, views.button(string(R.string.team_security_switch), TeamSheetViews.Kind.MAIN) { activity.openBillingTab() })
        }
    }

    // ===== Lines =====

    private fun toneColor(tone: Tone): Int =
        when (tone) {
            Tone.GOOD -> colors.matchText
            Tone.WAIT -> colors.warningText
            Tone.BAD -> colors.pausedText
            Tone.NONE -> colors.textSecondary
        }

    private fun said(line: Line): CharSequence = line.server ?: line.ours?.let { views.sentence(it) } ?: ""

    private fun line(
        parent: ViewGroup,
        line: Line,
        sizeSp: Float = 14f,
    ) {
        val color = if (line.tone == Tone.NONE) colors.textPrimary else toneColor(line.tone)
        parent.addView(views.text(said(line), sizeSp, color).apply { setPadding(0, dp(2), 0, 0) })
    }

    /** A quiet line, topDp below what is over it. */
    private fun quiet(
        parent: ViewGroup,
        text: CharSequence,
        topDp: Int = 6,
        color: Int = colors.textSecondary,
    ) {
        parent.addView(views.text(text, 13f, color).apply { setPadding(0, dp(topDp), 0, 0) })
    }

    private fun label(
        parent: ViewGroup,
        @StringRes text: Int,
    ) {
        parent.addView(views.text(string(text), 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
    }

    /** A field whose text outlives a redraw, kept by the source as it is typed, and found again by its tag. */
    private fun field(
        parent: ViewGroup,
        value: String,
        tag: String,
        hint: String?,
        lines: Int = 1,
        uri: Boolean = false,
        onChange: (String) -> Unit,
    ): EditText {
        val edit =
            views.input(value, R.string.team_security_url_placeholder, lines = lines, onChange = onChange).apply {
                this.hint = hint
                this.tag = tag
                importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
                inputType =
                    when {
                        lines > 1 ->
                            InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                        uri -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_URI
                        else -> InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    }
                if (lines > 1) typeface = Typeface.MONOSPACE
            }
        parent.addView(edit)
        return edit
    }

    /** A value to paste elsewhere, exactly as sent, with Copy. */
    private fun copyRow(
        parent: ViewGroup,
        label: String,
        value: String,
        copy: Copy,
    ) {
        parent.addView(views.text(label, 13f, colors.textSecondary, bold = true).apply { setPadding(0, dp(8), 0, 0) })
        val text =
            views.fill(value, 13f).apply {
                typeface = Typeface.MONOSPACE
                setTextIsSelectable(true)
            }
        val button = views.button(string(R.string.team_join_link_copy)) { source.copy(copy) }
        parent.addView(views.line(text, button))
    }

    private fun error(
        parent: ViewGroup,
        message: String?,
    ) {
        message?.let { parent.addView(views.error(it)) }
    }

    // ===== Domains =====

    private fun domains(
        parent: ViewGroup,
        read: Read,
        mode: Mode,
    ) {
        val group = views.group(parent, string(R.string.team_security_domains))
        val intro = views.row(group, null, string(R.string.team_security_domains_intro))
        if (read.domains.isEmpty()) intro.addView(views.secondary(string(R.string.team_security_no_domains)))
        read.domains.forEach { domain(views.row(group, null), it, mode) }
        if (mode.controls) addRow(views.row(group, null), read)
    }

    private fun domain(
        row: LinearLayout,
        domain: TeamSecurityRules.Domain,
        mode: Mode,
    ) {
        val shown = TeamSecurityRules.domainRow(domain, mode.changes, formats)
        val mark =
            when (shown.tone) {
                Tone.GOOD -> R.drawable.ic_check
                Tone.BAD -> R.drawable.ic_clear
                else -> R.drawable.ic_history
            }
        row.addView(views.line(views.glyph(mark, toneColor(shown.tone), 16), views.fill(shown.name, 15f, bold = true)))
        shown.lines.forEach { line(row, it, 13f) }
        val verifying = TeamSecurityRules.Change.Verify(domain.id).key in source.busy
        val buttons = mutableListOf<View>()
        if (shown.verify) {
            val words = if (verifying) R.string.team_security_checking else R.string.team_security_verify
            buttons += views.button(string(words), TeamSheetViews.Kind.MAIN, source.verifyOpen(domain.id)) { source.verify(domain.id) }
        }
        val open = domain.id in source.openRecords
        if (shown.record) {
            val words = if (open) R.string.team_security_hide_record else R.string.team_security_show_record
            buttons += views.button(string(words)) { source.toggleRecord(domain.id) }
        }
        if (shown.remove) buttons += views.button(string(R.string.team_remove)) { source.askRemoveDomain(domain.id) }
        if (buttons.isNotEmpty()) views.buttons(row, *buttons.toTypedArray()).also { wrap(it) }
        val removeKey = TeamSecurityRules.Change.RemoveDomain(domain.id).key
        error(row, source.errors[TeamSecurityRules.Change.Verify(domain.id).key] ?: source.errors[removeKey])
        if (source.question == TeamSecuritySource.Question.RemoveDomain(domain.id)) {
            views.confirm(
                row,
                views.sentence(TeamSecurityRules.removeDomainQuestion(domain)),
                string(R.string.team_remove),
                busy = TeamSecurityRules.Change.RemoveDomain(domain.id).key in source.busy,
                error = null,
                onAction = { source.confirmQuestion() },
                onCancel = { source.cancelQuestion() },
            )
        }
        if (shown.record && open) record(row, domain)
    }

    // TeamSecurityViews.kt: a row of buttons too wide for a phone goes onto a second line, as TeamSheetViews.buttons says.
    private fun wrap(bar: LinearLayout) {
        bar.orientation = LinearLayout.VERTICAL
        bar.gravity = Gravity.START
        (0 until bar.childCount).forEach { index ->
            (bar.getChildAt(index).layoutParams as? LinearLayout.LayoutParams)?.marginStart = 0
        }
    }

    /** The TXT record to add, its name and value each with Copy, copied exactly as sent. */
    private fun record(
        row: LinearLayout,
        domain: TeamSecurityRules.Domain,
    ) {
        val box =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        box.addView(views.text(string(R.string.team_security_record_text)))
        copyRow(box, string(R.string.team_name_label), domain.recordName.orEmpty(), Copy.RecordName(domain.id))
        copyRow(box, string(R.string.team_security_record_value), domain.recordValue.orEmpty(), Copy.RecordValue(domain.id))
        box.addView(views.secondary(string(R.string.team_security_record_note)).apply { setPadding(0, dp(8), 0, 0) })
        row.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) },
        )
    }

    private fun addRow(
        row: LinearLayout,
        read: Read,
    ) {
        if (TeamSecurityRules.domainsFull(read)) {
            row.addView(views.secondary(views.sentence(TeamSecurityRules.limitLine(read))))
            return
        }
        row.addView(views.text(string(R.string.team_security_add_domain), 15f, bold = true))
        val busy = "add" in source.busy
        val input =
            field(row, source.domainDraft, "security:domain", string(R.string.team_security_domain_placeholder), uri = true) {
                source.domainDraft = it
            }
        input.setOnEditorActionListener { _, _, _ ->
            source.addDomain()
            true
        }
        val words = if (busy) R.string.team_security_adding else R.string.team_security_add
        views.buttons(row, views.button(string(words), TeamSheetViews.Kind.MAIN, !busy) { source.addDomain() })
        error(row, source.errors["add"])
    }

    // ===== The identity provider =====

    private fun provider(
        parent: ViewGroup,
        read: Read,
        mode: Mode,
    ) {
        val group = views.group(parent, string(R.string.team_security_provider))
        views.row(group, null, string(R.string.team_security_provider_intro))
        val provider = read.provider
        if (mode.controls) protocolRow(views.row(group, string(R.string.team_security_protocol)), provider)
        if (provider == null) {
            if (!mode.controls) views.row(group, null, string(R.string.team_security_no_provider))
            return
        }
        if (TeamSecurityRules.detailRows(provider).isNotEmpty()) {
            details(views.row(group, string(R.string.team_security_details)), read, provider, mode)
        }
        val form = TeamSecurityRules.formShown(provider, mode, source.editing)
        when {
            form && provider.kind == "oidc" -> oidcForm(views.row(group, string(R.string.team_security_settings)), read, provider)
            form && provider.kind == "saml" -> samlForm(views.row(group, string(R.string.team_security_settings)), provider)
            provider.saved -> savedRow(views.row(group, string(R.string.team_security_your_provider)), read, provider, mode)
            !form -> views.row(group, null, string(R.string.team_security_not_saved))
        }
    }

    private fun protocolRow(
        row: LinearLayout,
        provider: Provider?,
    ) {
        val busy = "protocol" in source.busy
        listOf(
            Triple("saml", R.string.team_security_saml_name, R.string.team_security_saml_line),
            Triple("oidc", R.string.team_security_oidc_name, R.string.team_security_oidc_line),
        ).forEach { (kind, name, tip) ->
            val chosen = provider?.kind == kind
            // TeamSecurityViews.kt: the chosen card stays pressable so it isn't drawn faded; choosing it sends nothing.
            val open = (TeamSecurityRules.protocolChoosable(provider, kind) || chosen) && !busy
            views.optionCard(row, string(name), string(tip), chosen, open) { source.choose(kind) }
        }
        if (provider?.saved == true) quiet(row, string(R.string.team_security_other_kind))
        error(row, source.errors["protocol"])
    }

    private fun details(
        row: LinearLayout,
        read: Read,
        provider: Provider,
        mode: Mode,
    ) {
        TeamSecurityRules.detailRows(provider).forEach { (key, label) ->
            copyRow(row, string(label), provider.details[key].orEmpty(), Copy.Detail(key))
        }
        if (!TeamSecurityRules.helpOpen(read, mode)) return
        TeamSecurityRules.HELP_PROVIDERS.forEach { name ->
            val help = TeamSecurityRules.help(name) ?: return@forEach
            // TeamSecurityViews.kt: a link opens its help, and closes it when it is the one open.
            val words = string(R.string.team_security_help_link, help.name)
            row.addView(views.link(words) { source.openHelp(name.takeIf { source.help != it }) })
            if (source.help == name) help(row, provider, help)
        }
    }

    /** One provider's setup help, under its link: where to go, each field with the value to paste, what else, the metadata. */
    private fun help(
        row: LinearLayout,
        provider: Provider,
        help: TeamSecurityRules.Help,
    ) {
        val box =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
            }
        box.addView(views.text(string(R.string.team_security_help_title, help.name), 15f, bold = true))
        help.where.forEach { line(box, it) }
        help.fields.forEach { (field, key) ->
            provider.details[key]?.let { copyRow(box, string(R.string.team_security_paste_into, field), it, Copy.Detail(key)) }
        }
        (help.settings + help.metadata).forEach { line(box, it) }
        box.addView(views.link(string(R.string.team_notify_close)) { source.openHelp(null) })
        row.addView(
            box,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(6) },
        )
    }

    private fun oidcForm(
        row: LinearLayout,
        read: Read,
        provider: Provider,
    ) {
        val busy = "oidc" in source.busy
        val secrets = read.clientSecretsAvailable
        label(row, R.string.team_security_issuer)
        field(row, source.issuer, "security:issuer", string(R.string.team_security_issuer_placeholder), uri = true) { source.issuer = it }
        label(row, R.string.team_security_client_id)
        field(row, source.clientId, "security:client_id", null) { source.clientId = it }
        label(row, R.string.team_security_client_secret)
        if (!provider.clientSecretSaved || source.replaceSecret) {
            secret.place(row, enabled = secrets && !busy)
        } else {
            val saved = views.fill(views.sentence(TeamSecurityRules.secretSaved(provider)))
            row.addView(views.line(saved, views.button(string(R.string.team_security_replace)) { source.startReplacingSecret() }))
        }
        if (!secrets) quiet(row, string(R.string.team_security_no_secrets), 4, colors.warningText)
        formButtons(row, provider, busy, saveOn = !busy && secrets) { source.saveOidc() }
        error(row, source.errors["oidc"])
    }

    private fun samlForm(
        row: LinearLayout,
        provider: Provider,
    ) {
        val busy = "saml" in source.busy
        val form = source.saml
        val ways =
            listOf(
                "url" to R.string.team_security_metadata_url,
                "file" to R.string.team_security_metadata_file,
                "hand" to R.string.team_security_by_hand,
            ).map { (way, name) ->
                TeamSheetViews.ChipItem(string(name), form.way == way, true) { checked ->
                    if (checked) {
                        source.saml = source.saml.copy(way = way)
                        activity.render()
                    }
                }
            }
        views.chips(row, ways, activity.dark, single = true).contentDescription = string(R.string.team_security_ways)
        when (form.way) {
            "file" -> {
                val file = source.file
                val choose = views.button(string(R.string.team_security_choose_file)) { source.pickFile() }
                if (file == null) {
                    row.addView(views.line(choose, views.fill(string(R.string.team_security_no_file), 14f, colors.textSecondary)))
                } else {
                    val clear = views.button(string(R.string.team_security_clear)) { source.clearFile() }
                    row.addView(views.line(choose, views.fill(file.name, 14f), clear))
                }
                label(row, R.string.team_security_paste_xml)
                field(row, form.xml, "security:xml", null, lines = 5) { source.saml = source.saml.copy(xml = it) }
            }
            "hand" -> {
                label(row, R.string.team_security_entity)
                field(row, form.entityId, "security:entity_id", null) { source.saml = source.saml.copy(entityId = it) }
                label(row, R.string.team_security_sign_in_url)
                field(row, form.signInUrl, "security:sign_in_url", string(R.string.team_security_url_placeholder), uri = true) {
                    source.saml = source.saml.copy(signInUrl = it)
                }
                label(row, R.string.team_security_certificate)
                field(row, form.certificate, "security:certificate", null, lines = 6) { source.saml = source.saml.copy(certificate = it) }
            }
            else -> {
                label(row, R.string.team_security_metadata_url)
                field(row, form.url, "security:url", string(R.string.team_security_url_placeholder), uri = true) {
                    source.saml = source.saml.copy(url = it)
                }
            }
        }
        label(row, R.string.team_security_who)
        val radios = RadioGroup(activity).apply { orientation = RadioGroup.VERTICAL }
        listOf("nameid" to R.string.team_security_nameid, "attribute" to R.string.team_security_attribute).forEach { (subject, words) ->
            radios.addView(
                RadioButton(activity).apply {
                    text = string(words)
                    setTextColor(colors.textPrimary)
                    buttonTintList = ColorStateList.valueOf(colors.accent)
                    isChecked = (form.subject == "attribute") == (subject == "attribute")
                    setOnClickListener {
                        if ((source.saml.subject == "attribute") != (subject == "attribute")) {
                            source.saml = source.saml.copy(subject = subject)
                            activity.render()
                        }
                    }
                },
            )
        }
        row.addView(radios)
        if (form.subject == "attribute") {
            label(row, R.string.team_security_attribute_name)
            field(row, form.attribute, "security:attribute", null) { source.saml = source.saml.copy(attribute = it) }
        }
        row.addView(views.secondary(string(R.string.team_security_attribute_hint)).apply { setPadding(0, dp(4), 0, 0) })
        formButtons(row, provider, busy, saveOn = !busy) { source.saveSaml() }
        error(row, source.errors["saml"] ?: source.samlRefusal?.let { string(it) })
    }

    private fun formButtons(
        row: LinearLayout,
        provider: Provider,
        busy: Boolean,
        saveOn: Boolean,
        save: () -> Unit,
    ) {
        val words = if (busy) R.string.team_saving else R.string.team_menu_save
        val buttons = mutableListOf<View>(views.button(string(words), TeamSheetViews.Kind.MAIN, saveOn) { save() })
        if (provider.saved) buttons += views.button(string(R.string.team_cancel), enabled = !busy) { source.cancelChange() }
        views.buttons(row, *buttons.toTypedArray())
    }

    private fun savedRow(
        row: LinearLayout,
        read: Read,
        provider: Provider,
        mode: Mode,
    ) {
        TeamSecurityRules.providerLines(provider, formats).forEach { line(row, it) }
        if (mode.changes) {
            views.buttons(
                row,
                views.button(string(R.string.team_security_change)) { source.startChange() },
                views.button(string(R.string.team_security_remove_provider)) { source.askRemoveProvider() },
            ).also { wrap(it) }
        }
        if (source.question == TeamSecuritySource.Question.RemoveProvider) {
            views.confirm(
                row,
                TeamSecurityRules.removeProviderQuestion(read).joinToString(" ") { string(it) },
                string(R.string.team_security_remove_it),
                busy = TeamSecurityRules.Change.RemoveProvider.key in source.busy,
                error = null,
                onAction = { source.confirmQuestion() },
                onCancel = { source.cancelQuestion() },
            )
        }
        error(row, source.errors[TeamSecurityRules.Change.RemoveProvider.key])
    }

    // ===== The test sign in =====

    private fun test(
        parent: ViewGroup,
        read: Read,
        mode: Mode,
    ) {
        val group = views.group(parent, string(R.string.team_security_test))
        val row = views.row(group, string(R.string.team_security_try_title), string(R.string.team_security_try_hint))
        TeamSecurityRules.testLines(read.provider, formats).forEach { line(row, it) }
        if (TeamSecurityRules.testAddress(read.provider, mode) != null) {
            views.buttons(row, views.button(string(R.string.team_security_try)) { source.tryTest() })
        }
        if (source.noBrowser) error(row, string(R.string.onboarding_sso_no_browser))
    }
}
