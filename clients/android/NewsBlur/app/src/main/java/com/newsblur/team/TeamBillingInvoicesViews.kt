package com.newsblur.team

import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.text.InputType
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog
import androidx.core.net.toUri
import androidx.lifecycle.lifecycleScope
import com.google.android.material.chip.Chip
import com.google.android.material.chip.ChipGroup
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.newsblur.R
import com.newsblur.network.APIConstants
import com.newsblur.util.UIUtils
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.util.Locale

/**
 * TeamBillingInvoicesViews.kt: Step 24 (More billing — Pay by invoice / Purchase Orders & Tax IDs
 * on invoices, Section 18) Android UI rendered inside the Billing tab of TeamDialogActivity.kt.
 *
 * Uses only centralized NewsBlur theme palette tokens (AiClassifierPalette.Colors & TeamSheetViews)
 * for full Light, Sepia (Sapia), Dark, and Black coverage — zero raw hex color literals.
 *
 * Flat-team principle: every active teammate (Owner and Member) on Premium Team and Premium Team
 * Enterprise sees and can manage the team's billing profile, Tax IDs, purchase orders, and
 * printable receipts.
 */
class TeamBillingInvoicesViews(
    private val activity: TeamDialogActivity,
) {
    private val views get() = activity.views
    private val colors get() = views.colors
    private val service by lazy { TeamBillingInvoicesService { activity.send(it) } }

    private var loadJob: Job? = null
    private var loading = false
    private var loadError: String? = null

    var overview: TeamBillingInvoicesOverview? = null
        private set

    // Card 1: Billing profile draft state.
    private var profileDraft = TeamBillingProfileDraft()
    private var profileInitialized = false
    private var profileSaving = false
    private var profileError: String? = null

    // Card 2: Tax IDs state.
    private var taxBusy = false
    private var taxError: String? = null

    // Card 3: Purchase Orders state.
    private var poBusy = false
    private var poError: String? = null

    private fun dp(value: Int) = UIUtils.dp2px(activity, value)

    private fun locale(): Locale = activity.resources.configuration.locales[0]

    private fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = activity.getString(id, *args)

    private fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String = activity.resources.getQuantityString(id, quantity, *args)

    private fun money(
        cents: Long,
        currency: String?,
    ): String = TeamMoney.text(cents, currency, locale())

    private fun isEditable(): Boolean = TeamBillingInvoicesRules.canEdit(activity.team, overview?.profile)

    fun clearTeamState() {
        loadJob?.cancel()
        loadJob = null
        loading = false
        loadError = null
        overview = null
        profileDraft = TeamBillingProfileDraft()
        profileInitialized = false
        profileSaving = false
        profileError = null
        taxBusy = false
        taxError = null
        poBusy = false
        poError = null
    }

    /** Loads GET /team/billing/invoices?team_id=<id> when the Billing tab is shown or refreshed. */
    fun load() {
        val teamId = activity.team?.id ?: return
        loadJob?.cancel()
        loading = true
        loadError = null
        loadJob =
            activity.lifecycleScope.launch {
                val res = service.getOverview(teamId)
                loading = false
                if (activity.team?.id != teamId) return@launch
                if (res.ok && res.data != null) {
                    applyOverview(res.data, resetDraft = !profileInitialized)
                    loadError = null
                } else if (overview == null) {
                    loadError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_billing_inv_load_error)
                }
                activity.render()
            }
    }

    private fun applyOverview(
        data: TeamBillingInvoicesOverview,
        resetDraft: Boolean,
    ) {
        overview = data
        if (resetDraft) {
            profileDraft = data.profile.toDraft()
            profileInitialized = true
        }
    }

    fun render(content: LinearLayout) {
        renderProfileCard(content)
        renderTaxIdsCard(content)
        renderPurchaseOrdersCard(content)
        renderReceiptsCard(content)
    }

    // ===== 1. Invoice & PO Billing Profile =====

    private fun renderProfileCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_billing_inv_profile_group))
        val data = overview
        val editable = isEditable()

        val introRow = views.row(group, null, string(R.string.team_billing_inv_profile_hint))
        if (data == null && loading) {
            introRow.addView(views.secondary(string(R.string.team_loading)))
            return
        }
        if (data == null && loadError != null) {
            introRow.addView(views.error(loadError!!))
            views.buttons(
                introRow,
                views.button(string(R.string.team_try_again)) {
                    load()
                    activity.render()
                },
            )
            return
        }

        val profile = data?.profile ?: TeamBillingProfile()
        val enabled = editable && !profileSaving

        val methodRow = views.row(group, string(R.string.team_billing_inv_method_label))
        views.optionCard(
            methodRow,
            title = string(R.string.team_billing_inv_method_card_title),
            tip = string(R.string.team_billing_inv_method_card_tip),
            checked = profileDraft.billingMethod == TeamBillingInvoicesRules.METHOD_CARD,
            enabled = enabled,
        ) {
            profileDraft = profileDraft.copy(billingMethod = TeamBillingInvoicesRules.METHOD_CARD)
            profileError = null
            activity.render()
        }
        views.optionCard(
            methodRow,
            title = string(R.string.team_billing_inv_method_invoice_title),
            tip = string(R.string.team_billing_inv_method_invoice_tip),
            checked = profileDraft.billingMethod == TeamBillingInvoicesRules.METHOD_INVOICE,
            enabled = enabled,
        ) {
            profileDraft = profileDraft.copy(billingMethod = TeamBillingInvoicesRules.METHOD_INVOICE)
            profileError = null
            activity.render()
        }

        val termsRow = views.row(group, string(R.string.team_billing_inv_net_days_label))
        views.chips(
            termsRow,
            profile.netDaysChoices.map { days ->
                TeamSheetViews.ChipItem(
                    label = string(R.string.team_billing_inv_net_days_option, days),
                    checked = profileDraft.netDays == days,
                    enabled = enabled,
                ) { checked ->
                    if (checked) {
                        profileDraft = profileDraft.copy(netDays = days)
                        profileError = null
                        activity.render()
                    }
                }
            },
            dark = activity.dark,
            single = true,
        )

        val fieldsRow = views.row(group, null)
        fieldsRow.addView(fieldLabel(R.string.team_billing_inv_company_label))
        fieldsRow.addView(
            views.input(profileDraft.companyName, R.string.team_billing_inv_company_hint) {
                profileDraft = profileDraft.copy(companyName = it)
            }.apply {
                tag = TAG_COMPANY
                isEnabled = enabled
            },
        )

        fieldsRow.addView(fieldLabel(R.string.team_billing_inv_email_label))
        fieldsRow.addView(
            views.input(profileDraft.billingEmail, R.string.team_billing_inv_email_hint) {
                profileDraft = profileDraft.copy(billingEmail = it)
            }.apply {
                tag = TAG_EMAIL
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
                isEnabled = enabled
            },
        )

        fieldsRow.addView(fieldLabel(R.string.team_billing_inv_address_label))
        fieldsRow.addView(
            views.input(profileDraft.billingAddress, R.string.team_billing_inv_address_hint, lines = 3) {
                profileDraft = profileDraft.copy(billingAddress = it)
            }.apply {
                tag = TAG_ADDRESS
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                isEnabled = enabled
            },
        )

        fieldsRow.addView(fieldLabel(R.string.team_billing_inv_po_number_label))
        fieldsRow.addView(
            views.input(profileDraft.poNumber, R.string.team_billing_inv_po_number_hint) {
                profileDraft = profileDraft.copy(poNumber = it)
            }.apply {
                tag = TAG_PO_NUMBER
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                isEnabled = enabled
            },
        )

        fieldsRow.addView(fieldLabel(R.string.team_billing_inv_notes_label))
        fieldsRow.addView(
            views.input(profileDraft.notes, R.string.team_billing_inv_notes_hint, lines = 2) {
                profileDraft = profileDraft.copy(notes = it)
            }.apply {
                tag = TAG_NOTES
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
                isEnabled = enabled
            },
        )

        if (profile.hasStripeSubscription) {
            fieldsRow.addView(
                views.secondary(string(R.string.team_billing_inv_stripe_sync_note)).apply {
                    setPadding(0, dp(6), 0, 0)
                },
            )
        }

        if (editable) {
            views.buttons(
                fieldsRow,
                views.button(
                    string(if (profileSaving) R.string.team_saving else R.string.team_billing_inv_save_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !profileSaving,
                ) {
                    saveProfile()
                },
            )
        }
        profileError?.let { fieldsRow.addView(views.error(it)) }
    }

    private fun saveProfile() {
        val teamId = activity.team?.id ?: return
        val allowedNetDays = overview?.profile?.netDaysChoices ?: TeamBillingInvoicesRules.DEFAULT_NET_DAYS_CHOICES
        val check = TeamBillingInvoicesRules.validateBillingProfile(profileDraft, allowedNetDays)
        if (!check.ok && check.error != null) {
            profileError = string(check.error.messageRes)
            activity.render()
            return
        }
        profileSaving = true
        profileError = null
        activity.render()
        activity.lifecycleScope.launch {
            val res = service.saveProfile(teamId, profileDraft)
            profileSaving = false
            if (activity.team?.id != teamId) return@launch
            if (res.ok && res.data != null) {
                val current = overview ?: TeamBillingInvoicesOverview()
                overview = current.copy(profile = res.data.profile)
                profileDraft = res.data.profile.toDraft()
                profileInitialized = true
                profileError = null
                activity.showPill(
                    string(
                        if (res.data.stripeSynced) {
                            R.string.team_billing_inv_profile_saved_stripe
                        } else {
                            R.string.team_billing_inv_profile_saved
                        },
                    ),
                )
                activity.markActivityStale()
            } else {
                profileError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
            }
            activity.render()
        }
    }

    // ===== 2. Tax IDs on Invoices =====

    private fun renderTaxIdsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_billing_inv_tax_ids_group))
        val data = overview
        val editable = isEditable()
        val taxIds = data?.taxIds.orEmpty()

        val introRow = views.row(group, null, string(R.string.team_billing_inv_tax_ids_hint))
        if (editable) {
            val canAddMore = taxIds.size < TeamBillingInvoicesRules.MAX_TAX_IDS_PER_TEAM
            views.buttons(
                introRow,
                views.button(
                    string(R.string.team_billing_inv_tax_add_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !taxBusy && canAddMore,
                ) {
                    showAddTaxIdDialog()
                },
            )
            if (!canAddMore) {
                introRow.addView(
                    views.secondary(string(R.string.team_billing_inv_tax_limit_reached)).apply {
                        setPadding(0, dp(4), 0, 0)
                    },
                )
            }
        }
        taxError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            taxIds.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_billing_inv_tax_empty)))
            else -> {
                taxIds.forEach { item ->
                    val box = surfaceBox()
                    val statusBadge = taxStatusBadge(item.verificationStatus)
                    val headPieces = mutableListOf<View>(views.fill(item.label, 14f, bold = true), statusBadge)
                    if (item.stripeSynced) {
                        headPieces +=
                            badge(
                                string(R.string.team_billing_inv_tax_stripe_synced),
                                colors.billingBackground,
                                colors.billingBorder,
                                colors.textPrimary,
                            )
                    }
                    box.addView(views.line(*headPieces.toTypedArray()))
                    box.addView(selectableMonoValue(item.value))
                    if (editable) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_admin_remove), item.value, !taxBusy) {
                                    confirmDeleteTaxId(item)
                                },
                            ),
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showAddTaxIdDialog() {
        val teamId = activity.team?.id ?: return
        val types = overview?.taxIdTypes?.takeIf { it.isNotEmpty() } ?: TeamBillingInvoicesRules.DEFAULT_TAX_ID_TYPES
        var selectedType = types.first()
        var valueDraft = ""
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)
        lateinit var rebuild: () -> Unit
        rebuild = {
            body.removeAllViews()
            body.addView(fieldLabel(R.string.team_billing_inv_tax_type_label))
            body.addView(
                views.picker(selectedType.label, enabled = !saving) {
                    val labels =
                        types
                            .map { t ->
                                if (t.placeholder.isNotBlank()) "${t.label} (${t.placeholder})" else t.label
                            }.toTypedArray()
                    val currentIdx = types.indexOfFirst { it.type == selectedType.type }.coerceAtLeast(0)
                    MaterialAlertDialogBuilder(activity)
                        .setTitle(R.string.team_billing_inv_tax_type_picker_title)
                        .setSingleChoiceItems(labels, currentIdx) { pickerDialog, which ->
                            selectedType = types[which]
                            dialogError = null
                            pickerDialog.dismiss()
                            rebuild()
                        }.setNegativeButton(R.string.team_cancel, null)
                        .show()
                },
            )

            body.addView(fieldLabel(R.string.team_billing_inv_tax_value_label))
            val valueInput =
                views.input(valueDraft, R.string.team_billing_inv_tax_value_label) {
                    valueDraft = it
                }.apply {
                    hint =
                        if (selectedType.placeholder.isNotBlank()) {
                            string(R.string.team_billing_inv_tax_value_hint_example, selectedType.placeholder)
                        } else {
                            string(R.string.team_billing_inv_tax_value_label)
                        }
                    inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    isEnabled = !saving
                }
            body.addView(valueInput)
            dialogError?.let { body.addView(views.error(it)) }
        }
        rebuild()

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_billing_inv_tax_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_billing_inv_tax_add_button, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                if (saving) return@setOnClickListener
                val existing = overview?.taxIds.orEmpty()
                val check = TeamBillingInvoicesRules.validateTaxId(selectedType.type, valueDraft, types, existing)
                if (!check.ok && check.error != null) {
                    dialogError = string(check.error.messageRes)
                    rebuild()
                    return@setOnClickListener
                }
                saving = true
                taxBusy = true
                dialogError = null
                rebuild()
                activity.lifecycleScope.launch {
                    val res = service.addTaxId(teamId, selectedType.type, valueDraft)
                    saving = false
                    taxBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamBillingInvoicesOverview()
                        overview = current.copy(taxIds = res.data.taxIds)
                        taxError = null
                        activity.showPill(string(R.string.team_billing_inv_tax_added))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        dialogError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                        rebuild()
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmDeleteTaxId(item: TeamTaxId) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_billing_inv_tax_delete_title)
            .setMessage(string(R.string.team_billing_inv_tax_delete_confirm, item.label, item.value))
            .setPositiveButton(R.string.team_admin_remove) { _, _ ->
                taxBusy = true
                taxError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.deleteTaxId(teamId, item.id)
                    taxBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val current = overview ?: TeamBillingInvoicesOverview()
                        overview = current.copy(taxIds = res.data ?: current.taxIds.filterNot { it.id == item.id })
                        activity.showPill(string(R.string.team_billing_inv_tax_removed))
                        activity.markActivityStale()
                    } else {
                        taxError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 3. Purchase Orders =====

    private fun renderPurchaseOrdersCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_billing_inv_po_group))
        val data = overview
        val editable = isEditable()
        val orders = data?.purchaseOrders.orEmpty()

        val introRow = views.row(group, null, string(R.string.team_billing_inv_po_hint))
        if (editable) {
            views.buttons(
                introRow,
                views.button(
                    string(R.string.team_billing_inv_po_create_button),
                    TeamSheetViews.Kind.MAIN,
                    enabled = !poBusy,
                ) {
                    showCreatePoDialog()
                },
            )
        }
        poError?.let { introRow.addView(views.error(it)) }

        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            orders.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_billing_inv_po_empty)))
            else -> {
                orders.forEach { po ->
                    val box = surfaceBox()
                    val headPieces =
                        mutableListOf<View>(
                            views.fill(po.invoiceNumber, 14f, bold = true),
                            poStatusBadge(po.status),
                        )
                    if (po.poNumber.isNotBlank()) {
                        headPieces +=
                            badge(
                                string(R.string.team_billing_inv_po_number_badge, po.poNumber),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    }
                    box.addView(views.line(*headPieces.toTypedArray()))

                    val summaryText =
                        string(
                            R.string.team_billing_inv_po_summary_line,
                            money(po.amountCents, po.currency),
                            plural(R.plurals.team_billing_inv_seats_count, po.seatCount, po.seatCount),
                            plural(R.plurals.team_billing_inv_months_count, po.billingMonths, po.billingMonths),
                            po.netDays,
                        )
                    box.addView(views.text(summaryText, 13f, colors.textPrimary, bold = true).apply { setPadding(0, dp(4), 0, 0) })

                    val dueFormatted = TeamBillingInvoicesRules.formatIsoDate(po.dueDate, locale())
                    val periodStart = TeamBillingInvoicesRules.formatIsoDate(po.periodStart, locale())
                    val periodEnd = TeamBillingInvoicesRules.formatIsoDate(po.periodEnd, locale())
                    val dateParts =
                        listOfNotNull(
                            dueFormatted.takeIf { it.isNotBlank() }?.let { string(R.string.team_billing_inv_po_due, it) },
                            if (periodStart.isNotBlank() && periodEnd.isNotBlank()) {
                                string(R.string.team_billing_inv_po_period, periodStart, periodEnd)
                            } else {
                                null
                            },
                        )
                    if (dateParts.isNotEmpty()) {
                        box.addView(views.secondary(dateParts.joinToString("  ·  ")).apply { setPadding(0, dp(2), 0, 0) })
                    }

                    val billToParts =
                        listOfNotNull(
                            po.companyName.takeIf { it.isNotBlank() },
                            po.billingEmail.takeIf { it.isNotBlank() },
                        )
                    if (billToParts.isNotEmpty()) {
                        box.addView(
                            views.secondary(string(R.string.team_billing_inv_po_bill_to, billToParts.joinToString(" · "))).apply {
                                setPadding(0, dp(2), 0, 0)
                            },
                        )
                    }

                    if (po.taxIds.isNotEmpty()) {
                        renderReadOnlyChips(box, po.taxIds.map { "${it.label}: ${it.value}" })
                    }

                    po.createdBy?.takeIf { it.isNotBlank() }?.let { creator ->
                        box.addView(
                            views.secondary(string(R.string.team_billing_inv_po_created_by, creator)).apply {
                                setPadding(0, dp(2), 0, 0)
                            },
                        )
                    }

                    val actions = mutableListOf<View>()
                    if (po.printableUrl.isNotBlank()) {
                        actions +=
                            views.action(string(R.string.team_billing_inv_po_print_action), po.invoiceNumber, true) {
                                openExternalUrl(po.printableUrl)
                            }
                    }
                    if (po.stripeHostedUrl.isNotBlank() && po.status != TeamBillingInvoicesRules.PO_STATUS_VOID) {
                        actions +=
                            views.action(string(R.string.team_billing_inv_po_stripe_action), po.invoiceNumber, true) {
                                openExternalUrl(po.stripeHostedUrl)
                            }
                    }
                    if (editable && po.canVoid) {
                        actions +=
                            views.action(string(R.string.team_billing_inv_po_void_action), po.invoiceNumber, !poBusy) {
                                confirmVoidPo(po)
                            }
                    }
                    if (actions.isNotEmpty()) {
                        box.addView(views.line(*actions.toTypedArray()).apply { setPadding(0, dp(4), 0, 0) })
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    private fun showCreatePoDialog() {
        val teamId = activity.team?.id ?: return
        val profile = overview?.profile ?: TeamBillingProfile()
        val rates = overview?.rates
        val monthChoices = profile.billingMonthsChoices.ifEmpty { TeamBillingInvoicesRules.DEFAULT_BILLING_MONTHS_CHOICES }
        val netChoices = profile.netDaysChoices.ifEmpty { TeamBillingInvoicesRules.DEFAULT_NET_DAYS_CHOICES }
        val defaultMonths = if (12 in monthChoices) 12 else monthChoices.last()
        val defaultNetDays = if (profileDraft.netDays in netChoices) profileDraft.netDays else profile.netDays
        val initialSeats = rates?.defaultPoSeats ?: (activity.team?.seatLimit ?: activity.team?.seatsUsed ?: 1).coerceAtLeast(1)

        var draft =
            TeamPurchaseOrderDraft(
                poNumber = profileDraft.poNumber.ifBlank { profile.poNumber },
                seatCount = initialSeats,
                billingMonths = defaultMonths,
                netDays = defaultNetDays,
                notes = profileDraft.notes.ifBlank { profile.notes },
                companyName = profileDraft.companyName.ifBlank { profile.companyName },
                billingEmail = profileDraft.billingEmail.ifBlank { profile.billingEmail },
                billingAddress = profileDraft.billingAddress.ifBlank { profile.billingAddress },
            )
        var seatsText = draft.seatCount.toString()
        var saving = false
        var dialogError: String? = null

        val body = dialogBody()
        val scroll = dialogScroll(body)

        // TeamBillingInvoicesViews.kt: live estimate box updated in place so typing seats never resets EditText focus.
        val estimateTitleView = views.text("", 16f, colors.textPrimary, bold = true)
        val estimateDetailView = views.secondary("")
        val estimateBox =
            LinearLayout(activity).apply {
                orientation = LinearLayout.VERTICAL
                background = views.rounded(colors.billingBackground, colors.billingBorder, 8)
                setPadding(dp(12), dp(10), dp(12), dp(10))
                addView(views.secondary(string(R.string.team_billing_inv_po_dialog_estimate_label)))
                addView(estimateTitleView.apply { setPadding(0, dp(2), 0, 0) })
                addView(estimateDetailView.apply { setPadding(0, dp(2), 0, 0) })
            }

        fun updateEstimateDisplay() {
            val parsedSeats = seatsText.trim().toIntOrNull() ?: 0
            val est =
                if (parsedSeats >= 1) {
                    TeamBillingInvoicesRules.estimatePurchaseOrder(rates, parsedSeats, draft.billingMonths)
                } else {
                    null
                }
            if (est != null) {
                estimateTitleView.text = money(est.totalCents, est.currency)
                estimateDetailView.text =
                    string(
                        R.string.team_billing_inv_po_dialog_estimate_breakdown,
                        money(est.monthlyCents, est.currency),
                        plural(R.plurals.team_billing_inv_seats_count, est.seats, est.seats),
                        plural(R.plurals.team_billing_inv_months_count, est.billingMonths, est.billingMonths),
                    )
                estimateDetailView.visibility = View.VISIBLE
            } else {
                estimateTitleView.text = string(R.string.team_billing_inv_po_dialog_estimate_unavailable)
                estimateDetailView.text = ""
                estimateDetailView.visibility = View.GONE
            }
        }

        val errorView = views.error("").apply { visibility = View.GONE }

        fun showDialogError(message: String?) {
            dialogError = message
            if (message.isNullOrBlank()) {
                errorView.visibility = View.GONE
            } else {
                errorView.text = message
                errorView.visibility = View.VISIBLE
            }
        }

        body.addView(
            estimateBox,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                bottomMargin = dp(6)
            },
        )

        body.addView(fieldLabel(R.string.team_billing_inv_po_dialog_po_label))
        val poNumberInput =
            views.input(draft.poNumber, R.string.team_billing_inv_po_number_hint) {
                draft = draft.copy(poNumber = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
            }
        body.addView(poNumberInput)

        body.addView(fieldLabel(R.string.team_billing_inv_po_dialog_seats_label))
        val seatsInput =
            views.input(seatsText, R.string.team_billing_inv_po_dialog_seats_hint, numeric = true) { text ->
                seatsText = text
                val parsed = text.trim().toIntOrNull()
                if (parsed != null) draft = draft.copy(seatCount = parsed)
                updateEstimateDisplay()
            }
        body.addView(seatsInput)

        body.addView(fieldLabel(R.string.team_billing_inv_po_dialog_term_label))
        val termChips =
            views.chips(
                body,
                monthChoices.map { months ->
                    TeamSheetViews.ChipItem(
                        label = plural(R.plurals.team_billing_inv_months_short, months, months),
                        checked = draft.billingMonths == months,
                        enabled = true,
                    ) { checked ->
                        if (checked) {
                            draft = draft.copy(billingMonths = months)
                            updateEstimateDisplay()
                        }
                    }
                },
                dark = activity.dark,
                single = true,
            )

        body.addView(fieldLabel(R.string.team_billing_inv_net_days_label))
        val netChips =
            views.chips(
                body,
                netChoices.map { days ->
                    TeamSheetViews.ChipItem(
                        label = string(R.string.team_billing_inv_net_days_option, days),
                        checked = draft.netDays == days,
                        enabled = true,
                    ) { checked ->
                        if (checked) draft = draft.copy(netDays = days)
                    }
                },
                dark = activity.dark,
                single = true,
            )

        body.addView(fieldLabel(R.string.team_billing_inv_company_label))
        val companyInput =
            views.input(draft.companyName, R.string.team_billing_inv_company_hint) {
                draft = draft.copy(companyName = it)
            }
        body.addView(companyInput)

        body.addView(fieldLabel(R.string.team_billing_inv_email_label))
        val emailInput =
            views.input(draft.billingEmail, R.string.team_billing_inv_email_hint) {
                draft = draft.copy(billingEmail = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            }
        body.addView(emailInput)

        body.addView(fieldLabel(R.string.team_billing_inv_address_label))
        val addressInput =
            views.input(draft.billingAddress, R.string.team_billing_inv_address_hint, lines = 2) {
                draft = draft.copy(billingAddress = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            }
        body.addView(addressInput)

        body.addView(fieldLabel(R.string.team_billing_inv_notes_label))
        val notesInput =
            views.input(draft.notes, R.string.team_billing_inv_notes_hint, lines = 2) {
                draft = draft.copy(notes = it)
            }.apply {
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES
            }
        body.addView(notesInput)

        body.addView(errorView)
        updateEstimateDisplay()

        fun setControlsEnabled(enabled: Boolean) {
            listOf(poNumberInput, seatsInput, companyInput, emailInput, addressInput, notesInput).forEach {
                it.isEnabled = enabled
            }
            for (i in 0 until termChips.childCount) termChips.getChildAt(i).isEnabled = enabled
            for (i in 0 until netChips.childCount) netChips.getChildAt(i).isEnabled = enabled
        }

        val dialog =
            MaterialAlertDialogBuilder(activity)
                .setTitle(R.string.team_billing_inv_po_dialog_title)
                .setView(scroll)
                .setPositiveButton(R.string.team_billing_inv_po_dialog_create_action, null)
                .setNegativeButton(R.string.team_cancel, null)
                .create()
        dialog.setOnShowListener {
            val positive = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
            positive.setOnClickListener {
                if (saving) return@setOnClickListener
                val parsedSeats = seatsText.trim().toIntOrNull()
                if (parsedSeats == null || parsedSeats < 1) {
                    showDialogError(string(R.string.team_billing_inv_error_seats))
                    return@setOnClickListener
                }
                val submission = draft.copy(seatCount = parsedSeats)
                val check =
                    TeamBillingInvoicesRules.validatePurchaseOrder(
                        draft = submission,
                        profileFallback = profile,
                        allowedMonths = monthChoices,
                        allowedNetDays = netChoices,
                    )
                if (!check.ok && check.error != null) {
                    showDialogError(string(check.error.messageRes))
                    return@setOnClickListener
                }
                saving = true
                poBusy = true
                showDialogError(null)
                setControlsEnabled(false)
                positive.isEnabled = false
                activity.lifecycleScope.launch {
                    val res = service.createPurchaseOrder(teamId, submission)
                    saving = false
                    poBusy = false
                    if (activity.team?.id != teamId) {
                        dialog.dismiss()
                        return@launch
                    }
                    if (res.ok && res.data != null) {
                        val current = overview ?: TeamBillingInvoicesOverview()
                        val updatedProfile = res.data.profile ?: current.profile
                        overview =
                            current.copy(
                                purchaseOrders = res.data.purchaseOrders,
                                profile = updatedProfile,
                            )
                        // TeamBillingInvoicesViews.kt: if the server backfilled blank profile fields from the PO, sync them.
                        if (res.data.profile != null) {
                            profileDraft = updatedProfile.toDraft()
                            profileInitialized = true
                        }
                        poError = null
                        activity.showPill(string(R.string.team_billing_inv_po_created))
                        activity.markActivityStale()
                        dialog.dismiss()
                        activity.render()
                    } else {
                        setControlsEnabled(true)
                        positive.isEnabled = true
                        showDialogError(res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused))
                    }
                }
            }
        }
        dialog.show()
    }

    private fun confirmVoidPo(po: TeamPurchaseOrder) {
        val teamId = activity.team?.id ?: return
        MaterialAlertDialogBuilder(activity)
            .setTitle(R.string.team_billing_inv_po_void_title)
            .setMessage(string(R.string.team_billing_inv_po_void_confirm, po.invoiceNumber))
            .setPositiveButton(R.string.team_billing_inv_po_void_action) { _, _ ->
                poBusy = true
                poError = null
                activity.render()
                activity.lifecycleScope.launch {
                    val res = service.voidPurchaseOrder(teamId, po.id)
                    poBusy = false
                    if (activity.team?.id != teamId) return@launch
                    if (res.ok) {
                        val current = overview ?: TeamBillingInvoicesOverview()
                        overview =
                            current.copy(
                                purchaseOrders =
                                    res.data ?: current.purchaseOrders.map {
                                        if (it.id == po.id) it.copy(status = TeamBillingInvoicesRules.PO_STATUS_VOID) else it
                                    },
                            )
                        activity.showPill(string(R.string.team_billing_inv_po_voided))
                        activity.markActivityStale()
                    } else {
                        poError = res.message?.takeIf { it.isNotBlank() } ?: string(R.string.team_menu_refused)
                    }
                    activity.render()
                }
            }.setNegativeButton(R.string.team_cancel, null)
            .show()
    }

    // ===== 4. Past Receipts =====

    private fun renderReceiptsCard(content: LinearLayout) {
        val group = views.group(content, string(R.string.team_billing_inv_receipts_group))
        val data = overview
        val receipts = data?.receipts.orEmpty()
        val currency = data?.rates?.currency ?: activity.team?.billing?.currency ?: "usd"

        views.row(group, null, string(R.string.team_billing_inv_receipts_hint))
        val listRow = views.row(group, null)
        when {
            data == null && loading -> listRow.addView(views.secondary(string(R.string.team_loading)))
            receipts.isEmpty() -> listRow.addView(views.secondary(string(R.string.team_billing_inv_receipts_empty)))
            else -> {
                receipts.forEach { receipt ->
                    val box = surfaceBox()
                    val headPieces = mutableListOf<View>(views.fill(receipt.invoiceNumber, 14f, bold = true))
                    if (receipt.refunded) {
                        headPieces +=
                            badge(
                                string(R.string.team_billing_inv_receipt_refunded),
                                colors.neutralBackground,
                                colors.cardBorder,
                                colors.neutralText,
                            )
                    }
                    box.addView(views.line(*headPieces.toTypedArray()))

                    val dateText = TeamBillingInvoicesRules.formatUnixDate(receipt.date, locale())
                    val lineParts =
                        listOfNotNull(
                            money(receipt.chargedCents, currency),
                            dateText.takeIf { it.isNotBlank() },
                        )
                    box.addView(views.secondary(lineParts.joinToString("  ·  ")).apply { setPadding(0, dp(2), 0, 0) })

                    if (receipt.printableUrl.isNotBlank()) {
                        box.addView(
                            views.line(
                                views.action(string(R.string.team_billing_inv_receipt_print_action), receipt.invoiceNumber, true) {
                                    openExternalUrl(receipt.printableUrl)
                                },
                            ).apply { setPadding(0, dp(2), 0, 0) },
                        )
                    }
                    listRow.addView(box, surfaceBoxParams())
                }
            }
        }
    }

    // ===== Browser Opening =====

    /**
     * Resolves printable & Stripe invoice URLs (relative paths resolved via APIConstants.buildUrl)
     * and opens them cleanly in the user's browser via ACTION_VIEW.
     */
    private fun openExternalUrl(rawUrl: String) {
        val resolved =
            TeamBillingInvoicesRules.resolvePrintableUrl(rawUrl) { relativePath ->
                APIConstants.buildUrl(relativePath)
            } ?: return
        try {
            activity.startActivity(Intent(Intent.ACTION_VIEW, resolved.toUri()))
        } catch (_: ActivityNotFoundException) {
            activity.showPill(string(R.string.team_billing_inv_browser_unavailable))
            activity.render()
        }
    }

    // ===== Shared Themed UI Helpers (Zero Raw Hex Color Literals) =====

    private fun poStatusBadge(status: String): TextView {
        val label = string(TeamBillingInvoicesRules.poStatusLabelRes(status))
        return when (status) {
            TeamBillingInvoicesRules.PO_STATUS_PAID ->
                badge(label, colors.focusBackground, colors.matchBorder, colors.focusText)
            TeamBillingInvoicesRules.PO_STATUS_ISSUED ->
                badge(label, colors.billingBackground, colors.billingBorder, colors.textPrimary)
            TeamBillingInvoicesRules.PO_STATUS_VOID ->
                badge(label, colors.neutralBackground, colors.cardBorder, colors.neutralText)
            else ->
                badge(label, colors.warningBackground, colors.warningBorder, colors.warningText)
        }
    }

    private fun taxStatusBadge(status: String): TextView {
        val label = string(TeamBillingInvoicesRules.taxVerificationLabelRes(status))
        return when (status) {
            TeamBillingInvoicesRules.VERIFICATION_VERIFIED ->
                badge(label, colors.focusBackground, colors.matchBorder, colors.focusText)
            TeamBillingInvoicesRules.VERIFICATION_PENDING ->
                badge(label, colors.warningBackground, colors.warningBorder, colors.warningText)
            else ->
                badge(label, colors.neutralBackground, colors.cardBorder, colors.neutralText)
        }
    }

    private fun renderReadOnlyChips(
        parent: ViewGroup,
        labels: List<String>,
    ) {
        val chipGroup =
            ChipGroup(activity).apply {
                chipSpacingVertical = dp(2)
                chipSpacingHorizontal = dp(6)
            }
        labels.forEach { text ->
            chipGroup.addView(
                Chip(activity).apply {
                    this.text = text
                    isCheckable = false
                    isClickable = false
                    setTextColor(colors.neutralText)
                    chipBackgroundColor = ColorStateList.valueOf(colors.neutralBackground)
                    chipStrokeColor = ColorStateList.valueOf(colors.cardBorder)
                    chipStrokeWidth = dp(1).toFloat()
                    textSize = 12f
                },
            )
        }
        parent.addView(
            chipGroup,
            LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                topMargin = dp(4)
            },
        )
    }

    private fun dialogBody(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(colors.cardBackground)
            setPadding(dp(18), dp(12), dp(18), dp(12))
        }

    private fun dialogScroll(body: LinearLayout): ScrollView =
        ScrollView(activity).apply {
            setBackgroundColor(colors.cardBackground)
            addView(body)
        }

    private fun fieldLabel(
        @StringRes resId: Int,
    ): TextView =
        views.text(string(resId), 13f, colors.textSecondary, bold = true).apply {
            setPadding(0, dp(8), 0, dp(2))
        }

    private fun surfaceBox(): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = views.rounded(colors.inputBackground, colors.cardBorder, 8)
            setPadding(dp(10), dp(8), dp(10), dp(8))
        }

    private fun surfaceBoxParams(): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            topMargin = dp(8)
        }

    private fun selectableMonoValue(value: String): TextView =
        views.text(value, 13f, colors.accent).apply {
            typeface = Typeface.MONOSPACE
            setTextIsSelectable(true)
            textDirection = View.TEXT_DIRECTION_LTR
            background = views.rounded(colors.cardBackground, colors.cardBorder, 6)
            setPadding(dp(8), dp(6), dp(8), dp(6))
            layoutParams =
                LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    topMargin = dp(4)
                }
        }

    private fun badge(
        label: String,
        bgColor: Int,
        borderColor: Int,
        textColor: Int,
    ): TextView =
        views.word(label, 11f, textColor, bold = true).apply {
            background = views.rounded(bgColor, borderColor, 6)
            setPadding(dp(8), dp(2), dp(8), dp(2))
            gravity = Gravity.CENTER_VERTICAL
        }

    companion object {
        private const val TAG_COMPANY = "billing_inv_company"
        private const val TAG_EMAIL = "billing_inv_email"
        private const val TAG_ADDRESS = "billing_inv_address"
        private const val TAG_PO_NUMBER = "billing_inv_po_number"
        private const val TAG_NOTES = "billing_inv_notes"
    }
}
