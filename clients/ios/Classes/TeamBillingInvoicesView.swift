//
//  TeamBillingInvoicesView.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import SwiftUI
import UIKit

/// TeamBillingInvoicesView.swift: Theme-aware SwiftUI views for Step 24 ("More billing", Section 18 —
/// Pay by invoice / Purchase Orders & Tax IDs on invoices) inside the Billing tab of TeamDialogView on
/// iOS and macOS Catalyst.
///
/// Flat-team principle: every active teammate (Owner and Member) on both Premium Team and Premium Team
/// Enterprise sees and can manage the Invoice & PO Profile, Tax IDs, Purchase Orders, and Printable
/// Receipts. All surfaces support Light, Sepia (Warm), Dark (Medium), and Black (Dark) NewsBlur themes
/// via `TeamSheetLook` and `ThemeManager`.

// MARK: - Theme-Aware Status Colors & Badges

private enum TeamBillingInvoiceColors {
    static var positive: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0x2B7A4B, sepiaRGB: 0x286A42, mediumRGB: 0x6AD196, darkRGB: 0x6AD196))
    }

    static var warning: Color {
        Color(ThemeManager.shared.color(fromLightRGB: 0xB87A14, sepiaRGB: 0x9F6912, mediumRGB: 0xF0BA5A, darkRGB: 0xF0BA5A))
    }

    static var neutral: Color {
        TeamSheetLook.detail
    }

    static func poStatusColor(_ status: TeamPurchaseOrderStatus) -> Color {
        switch status {
        case .paid: return positive
        case .issued: return TeamSheetLook.accent
        case .requested: return warning
        case .void: return neutral
        }
    }

    static func verificationColor(_ status: String) -> Color {
        switch status.lowercased() {
        case "verified": return positive
        case "pending": return warning
        default: return neutral
        }
    }
}

private struct TeamBillingBadge: View {
    let text: String
    let color: Color
    var symbol: String? = nil

    var body: some View {
        HStack(spacing: 4) {
            if let symbol {
                Image(systemName: symbol)
                    .font(.system(size: 10, weight: .semibold))
                    .accessibilityHidden(true)
            }
            Text(verbatim: text)
                .font(TeamSheetLook.font("WhitneySSm-Medium", 11, .caption2))
        }
        .foregroundColor(color)
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(Capsule().fill(color.opacity(0.14)))
    }
}

// MARK: - Main Embedded Billing Section (Wired into TeamDialogView Billing Tab)

struct TeamBillingInvoicesSectionView: View {
    @ObservedObject var model: TeamBillingInvoicesModel
    let team: TeamDialogTeam

    @Environment(\.openURL) private var openURL

    @State private var profileDraft = TeamBillingProfileDraft()
    @State private var lastSyncedProfile: TeamBillingProfile?

    @State private var selectedTaxType = "eu_vat"
    @State private var taxValueInput = ""
    @State private var deletingTaxID: TeamTaxID?

    @State private var showingCreatePOSheet = false
    @State private var voidingPO: TeamPurchaseOrder?

    @State private var toastMessage: String?

    private var canEdit: Bool {
        team.isActive && (model.profile?.canEdit ?? true)
    }

    private var serverBaseURL: String? {
        NewsBlurAppDelegate.shared?.url ?? "https://newsblur.com"
    }

    private var netDaysChoices: [Int] {
        model.profile?.netDaysChoices ?? TeamBillingInvoicesRules.defaultNetDaysChoices
    }

    private var selectedTaxTypeMeta: TeamTaxIDType {
        model.taxIdTypes.first { $0.type == selectedTaxType }
            ?? model.taxIdTypes.first
            ?? TeamBillingInvoicesRules.defaultTaxIdTypes[0]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            if let toastMessage {
                TeamNotice(kind: .info, title: nil, text: toastMessage)
            }

            if model.loading && !model.loaded {
                TeamGroup(title: NBLocalization.text("Invoices, Tax IDs & Purchase Orders")) {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text(NBLocalization.text("Loading invoice settings..."))
                            .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(14)
                }
            } else if let loadError = model.loadError, !model.loaded {
                TeamGroup(title: NBLocalization.text("Invoices, Tax IDs & Purchase Orders")) {
                    TeamRow(title: NBLocalization.text("Couldn't load invoice settings")) {
                        TeamErrorText(text: loadError)
                        TeamButton(title: NBLocalization.text("Try again"), style: .secondary) {
                            model.load(teamId: team.id)
                        }
                    }
                }
            } else {
                if !canEdit {
                    TeamNotice(
                        kind: .warning,
                        title: nil,
                        text: NBLocalization.text("This team's plan has ended. Invoice settings, Tax IDs, and purchase orders are read-only until the team is active again.")
                    )
                }

                profileCard
                taxIdsCard
                purchaseOrdersCard
                receiptsCard
            }
        }
        .accessibilityIdentifier("team-billing-invoices-section")
        .task(id: team.id) {
            if model.teamId != team.id || (!model.loaded && !model.loading) {
                model.load(teamId: team.id)
            }
        }
        .onChange(of: model.profile) { _, fresh in
            syncProfileIfNeeded(fresh)
        }
        .onChange(of: model.taxIdTypes) { _, freshTypes in
            if !freshTypes.contains(where: { $0.type == selectedTaxType }), let first = freshTypes.first {
                selectedTaxType = first.type
            }
        }
        .onAppear {
            syncProfileIfNeeded(model.profile)
        }
        .sheet(isPresented: $showingCreatePOSheet) {
            TeamCreatePurchaseOrderSheet(model: model, team: team) { created in
                let label = created?.invoiceNumber ?? ""
                showToast(
                    label.isEmpty
                        ? NBLocalization.text("Purchase order invoice created.")
                        : String(format: NBLocalization.text("Purchase order invoice %@ created."), label)
                )
            }
        }
        .alert(
            Text(verbatim: deletingTaxID.map {
                String(format: NBLocalization.text("Remove %1$@ (%2$@)?"), $0.label, $0.value)
            } ?? ""),
            isPresented: Binding(get: { deletingTaxID != nil }, set: { if !$0 { deletingTaxID = nil } }),
            presenting: deletingTaxID
        ) { tax in
            Button(NBLocalization.text("Cancel"), role: .cancel) { deletingTaxID = nil }
            Button(NBLocalization.text("Remove"), role: .destructive) {
                model.deleteTaxID(taxId: tax.id) { err in
                    if err == nil { showToast(NBLocalization.text("Tax ID removed.")) }
                }
                deletingTaxID = nil
            }
        } message: { _ in
            Text(NBLocalization.text("This removes the Tax ID from future team invoices. Existing purchase orders keep their saved Tax ID snapshot."))
        }
        .alert(
            Text(verbatim: voidingPO.map {
                String(format: NBLocalization.text("Void invoice %@?"), $0.invoiceNumber)
            } ?? ""),
            isPresented: Binding(get: { voidingPO != nil }, set: { if !$0 { voidingPO = nil } }),
            presenting: voidingPO
        ) { po in
            Button(NBLocalization.text("Cancel"), role: .cancel) { voidingPO = nil }
            Button(NBLocalization.text("Void invoice"), role: .destructive) {
                model.voidPurchaseOrder(poId: po.id) { err in
                    if err == nil { showToast(NBLocalization.text("Purchase order invoice voided.")) }
                }
                voidingPO = nil
            }
        } message: { _ in
            Text(NBLocalization.text("Voiding cancels this unpaid purchase order invoice and voids any linked Stripe invoice."))
        }
    }

    // MARK: Card 1 — Invoice & PO Profile

    private var profileCard: some View {
        let hasStripe = model.profile?.hasStripeSubscription == true
        return TeamGroup(title: NBLocalization.text("Invoice & Purchase Order billing")) {
            TeamRow(
                title: NBLocalization.text("Billing method & company details"),
                text: NBLocalization.text("Shown on every printable team receipt and purchase order invoice. Every active teammate can update these details.")
            ) {
                VStack(alignment: .leading, spacing: 12) {
                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Payment method"))
                        TeamChoice(
                            options: TeamBillingMethod.allCases.map { ($0.rawValue, $0.displayName) },
                            selected: profileDraft.billingMethod.rawValue,
                            disabled: !canEdit || model.profileSaving
                        ) { picked in
                            profileDraft.billingMethod = TeamBillingMethod(rawOrDefault: picked)
                        }
                        .accessibilityIdentifier("team-billing-method-choice")

                        if hasStripe {
                            TeamBillingBadge(
                                text: profileDraft.billingMethod == .invoice
                                    ? NBLocalization.text("Syncs Stripe send_invoice terms")
                                    : NBLocalization.text("Linked to Stripe subscription"),
                                color: TeamSheetLook.accent,
                                symbol: "checkmark.seal.fill"
                            )
                        }
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Default payment terms"))
                        TeamFlowLayout(spacing: 6) {
                            ForEach(netDaysChoices, id: \.self) { days in
                                let selected = profileDraft.netDays == days
                                Button {
                                    profileDraft.netDays = days
                                } label: {
                                    Text(verbatim: TeamBillingInvoicesRules.netTermsLabel(days))
                                        .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                        .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 6)
                                        .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .disabled(!canEdit || model.profileSaving)
                                .opacity(!canEdit || model.profileSaving ? 0.6 : 1)
                                .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                                .accessibilityIdentifier("team-billing-net-days-\(days)")
                            }
                        }
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Legal company / organization name"))
                        TextField(NBLocalization.text("Acme Media, Inc."), text: $profileDraft.companyName)
                            .teamField()
                            .disabled(!canEdit || model.profileSaving)
                            .accessibilityIdentifier("team-billing-company-name")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Billing / Accounts Payable email"))
                        TextField(NBLocalization.text("ap@company.com"), text: $profileDraft.billingEmail)
                            .keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .teamField()
                            .disabled(!canEdit || model.profileSaving)
                            .accessibilityIdentifier("team-billing-email")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Billing address"))
                        TeamTextEditor(
                            text: $profileDraft.billingAddress,
                            placeholder: NBLocalization.text("123 Market St, Suite 400\nSan Francisco, CA 94105"),
                            height: 76
                        )
                        .disabled(!canEdit || model.profileSaving)
                        .opacity(canEdit ? 1 : 0.6)
                        .accessibilityIdentifier("team-billing-address")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Standing PO number (optional)"))
                        TextField(NBLocalization.text("PO-2026-001"), text: $profileDraft.poNumber)
                            .textInputAutocapitalization(.characters)
                            .autocorrectionDisabled()
                            .teamField()
                            .disabled(!canEdit || model.profileSaving)
                            .accessibilityIdentifier("team-billing-po-number")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Invoice notes (optional)"))
                        TeamTextEditor(
                            text: $profileDraft.notes,
                            placeholder: NBLocalization.text("Vendor ID, cost center, or remittance instructions"),
                            height: 68
                        )
                        .disabled(!canEdit || model.profileSaving)
                        .opacity(canEdit ? 1 : 0.6)
                        .accessibilityIdentifier("team-billing-notes")
                    }

                    if canEdit {
                        HStack(spacing: 10) {
                            TeamButton(
                                title: model.profileSaving ? NBLocalization.text("Saving...") : NBLocalization.text("Save billing profile"),
                                style: .primary,
                                disabled: model.profileSaving
                            ) {
                                model.saveProfile(profileDraft) { updated, synced, err in
                                    if let updated, err == nil {
                                        lastSyncedProfile = updated
                                        profileDraft = TeamBillingProfileDraft(profile: updated)
                                        showToast(
                                            synced
                                                ? NBLocalization.text("Billing profile saved and synced to Stripe.")
                                                : NBLocalization.text("Billing profile saved.")
                                        )
                                    }
                                }
                            }
                            .accessibilityIdentifier("team-billing-profile-save")
                        }
                    }

                    TeamErrorText(text: model.profileError)
                }
            }
        }
        .accessibilityIdentifier("team-billing-profile-card")
    }

    // MARK: Card 2 — Tax IDs

    private var taxIdsCard: some View {
        let atLimit = model.taxIds.count >= TeamBillingInvoicesRules.maxTaxIdsPerTeam
        return TeamGroup(title: NBLocalization.text("Tax IDs on invoices")) {
            TeamRow(
                title: NBLocalization.text("VAT, GST, EIN & business Tax IDs"),
                text: NBLocalization.text("Saved Tax IDs appear on every team receipt and purchase order invoice and sync to Stripe Customer Tax IDs when available.")
            ) {
                if canEdit {
                    if atLimit {
                        TeamDetailLine(text: NBLocalization.text("Maximum of 10 Tax IDs reached. Remove one to add another."))
                    } else {
                        VStack(alignment: .leading, spacing: 10) {
                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Tax ID type"))
                                Menu {
                                    ForEach(model.taxIdTypes) { option in
                                        Button {
                                            selectedTaxType = option.type
                                        } label: {
                                            if option.type == selectedTaxType {
                                                Label(option.label, systemImage: "checkmark")
                                            } else {
                                                Text(verbatim: option.label)
                                            }
                                        }
                                    }
                                } label: {
                                    TeamMenuLabel(text: selectedTaxTypeMeta.label)
                                }
                                .accessibilityIdentifier("team-tax-id-type-picker")
                            }

                            VStack(alignment: .leading, spacing: 4) {
                                TeamFieldLabel(text: NBLocalization.text("Tax registration number"))
                                HStack(spacing: 8) {
                                    TextField(
                                        selectedTaxTypeMeta.placeholder.isEmpty
                                            ? NBLocalization.text("Tax registration number")
                                            : selectedTaxTypeMeta.placeholder,
                                        text: $taxValueInput
                                    )
                                    .textInputAutocapitalization(.characters)
                                    .autocorrectionDisabled()
                                    .teamField()
                                    .disabled(model.taxIdSaving)
                                    .accessibilityIdentifier("team-tax-id-value-field")

                                    TeamButton(
                                        title: model.taxIdSaving ? NBLocalization.text("Adding...") : NBLocalization.text("Add"),
                                        style: .secondary,
                                        disabled: model.taxIdSaving
                                    ) {
                                        model.addTaxID(taxType: selectedTaxTypeMeta.type, value: taxValueInput) { _, err in
                                            if err == nil {
                                                taxValueInput = ""
                                                showToast(NBLocalization.text("Tax ID added."))
                                            }
                                        }
                                    }
                                    .accessibilityIdentifier("team-tax-id-add-button")
                                }
                            }
                        }
                    }
                }

                TeamErrorText(text: model.taxIdError)
            }

            if model.taxIds.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No Tax IDs saved yet."))
                    .padding(14)
            } else {
                ForEach(model.taxIds) { tax in
                    TeamRowDivider()
                    taxIdRow(tax)
                }
            }
        }
        .accessibilityIdentifier("team-billing-tax-ids-card")
    }

    private func taxIdRow(_ tax: TeamTaxID) -> some View {
        let busy = model.taxIdBusyIds.contains(tax.id)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(verbatim: tax.label)
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                        .foregroundColor(TeamSheetLook.text)
                    Text(verbatim: tax.value)
                        .font(.system(size: 14, design: .monospaced))
                        .foregroundColor(TeamSheetLook.text)
                        .textSelection(.enabled)
                }
                Spacer(minLength: 8)
                if canEdit {
                    TeamButton(
                        title: busy ? NBLocalization.text("Removing...") : NBLocalization.text("Remove"),
                        style: .plain,
                        disabled: busy
                    ) {
                        deletingTaxID = tax
                    }
                    .accessibilityIdentifier("team-tax-id-remove-\(tax.id)")
                }
            }

            TeamFlowLayout(spacing: 6) {
                TeamBillingBadge(
                    text: TeamBillingInvoicesRules.verificationLabel(tax.verificationStatus),
                    color: TeamBillingInvoiceColors.verificationColor(tax.verificationStatus)
                )
                if tax.stripeSynced {
                    TeamBillingBadge(
                        text: NBLocalization.text("Stripe synced"),
                        color: TeamSheetLook.accent,
                        symbol: "checkmark.circle.fill"
                    )
                }
            }
        }
        .padding(14)
    }

    // MARK: Card 3A — Purchase Orders

    private var purchaseOrdersCard: some View {
        TeamGroup(title: NBLocalization.text("Purchase Orders & Invoices")) {
            TeamRow(
                title: NBLocalization.text("Pay by Purchase Order / Invoice"),
                text: NBLocalization.text("Create an invoice with Net payment terms, a frozen copy of your company details and Tax IDs, and an instant printable invoice link.")
            ) {
                if canEdit {
                    TeamButton(title: NBLocalization.text("Create Purchase Order"), style: .primary) {
                        showingCreatePOSheet = true
                    }
                    .accessibilityIdentifier("team-po-create-open")
                }

                TeamErrorText(text: model.poError)
            }

            if model.purchaseOrders.isEmpty {
                TeamRowDivider()
                TeamDetailLine(text: NBLocalization.text("No purchase orders yet."))
                    .padding(14)
            } else {
                ForEach(model.purchaseOrders) { po in
                    TeamRowDivider()
                    purchaseOrderRow(po)
                }
            }
        }
        .accessibilityIdentifier("team-billing-pos-card")
    }

    private func purchaseOrderRow(_ po: TeamPurchaseOrder) -> some View {
        let busy = model.poBusyIds.contains(po.id)
        let printableURL = TeamBillingInvoicesRules.poPrintableURL(po: po, baseURL: serverBaseURL)
        let stripeURL = (po.status != .void && po.status != .paid)
            ? TeamBillingInvoicesRules.poStripeHostedURL(po: po)
            : nil
        let seatLabel = po.seatCount == 1
            ? NBLocalization.text("1 seat")
            : String(format: NBLocalization.text("%d seats"), po.seatCount)
        let monthLabel = po.billingMonths == 1
            ? NBLocalization.text("1 month")
            : String(format: NBLocalization.text("%d months"), po.billingMonths)
        let summaryLine = "\(seatLabel) · \(monthLabel) · \(TeamBillingInvoicesRules.netTermsLabel(po.netDays))"

        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(verbatim: po.invoiceNumber)
                    .font(.system(size: 15, weight: .semibold, design: .monospaced))
                    .foregroundColor(TeamSheetLook.text)
                TeamBillingBadge(
                    text: po.status.displayName,
                    color: TeamBillingInvoiceColors.poStatusColor(po.status)
                )
                Spacer(minLength: 4)
                Text(verbatim: TeamMoney.text(po.amountCents, currency: po.currency))
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                    .foregroundColor(TeamSheetLook.text)
            }

            VStack(alignment: .leading, spacing: 3) {
                Text(verbatim: summaryLine)
                    .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                    .foregroundColor(TeamSheetLook.text)

                if !po.poNumber.isEmpty {
                    TeamDetailLine(text: String(format: NBLocalization.text("PO: %@"), po.poNumber))
                }
                if !po.companyName.isEmpty {
                    let companyLine = po.billingEmail.isEmpty
                        ? po.companyName
                        : "\(po.companyName) · \(po.billingEmail)"
                    TeamDetailLine(text: companyLine)
                }
                if let dueText = TeamBillingInvoicesRules.formatISODate(po.dueDate) {
                    TeamDetailLine(text: String(format: NBLocalization.text("Due %@"), dueText))
                }
                if let startText = TeamBillingInvoicesRules.formatISODate(po.periodStart),
                   let endText = TeamBillingInvoicesRules.formatISODate(po.periodEnd) {
                    TeamDetailLine(text: String(format: NBLocalization.text("Period: %1$@ – %2$@"), startText, endText))
                }
                if let paidText = TeamBillingInvoicesRules.formatUnixDate(po.paidAt) {
                    TeamDetailLine(text: String(format: NBLocalization.text("Paid on %@"), paidText))
                }
                if let creator = po.createdBy {
                    TeamDetailLine(text: String(format: NBLocalization.text("Requested by %@"), creator))
                }
            }

            if !po.taxIds.isEmpty {
                TeamFlowLayout(spacing: 6) {
                    ForEach(po.taxIds) { tax in
                        TeamBillingBadge(text: "\(tax.label): \(tax.value)", color: TeamSheetLook.detail)
                    }
                }
            }

            TeamFlowLayout(spacing: 8) {
                if let printableURL {
                    TeamButton(title: NBLocalization.text("Printable Invoice"), style: .secondary) {
                        openURL(printableURL)
                    }
                    .accessibilityIdentifier("team-po-printable-\(po.id)")
                }
                if let stripeURL {
                    TeamButton(title: NBLocalization.text("Pay via Stripe"), style: .primary) {
                        openURL(stripeURL)
                    }
                    .accessibilityIdentifier("team-po-stripe-\(po.id)")
                }
                if canEdit && po.status.canVoid {
                    TeamButton(
                        title: busy ? NBLocalization.text("Voiding...") : NBLocalization.text("Void"),
                        style: .destructive,
                        disabled: busy
                    ) {
                        voidingPO = po
                    }
                    .accessibilityIdentifier("team-po-void-\(po.id)")
                }
            }
        }
        .padding(14)
    }

    // MARK: Card 3B — Printable Receipts

    private var receiptsCard: some View {
        let currency = model.rates?.currency ?? "usd"
        return TeamGroup(title: NBLocalization.text("Printable Receipts")) {
            if model.receipts.isEmpty {
                TeamRow(
                    title: NBLocalization.text("Card payment receipts"),
                    text: NBLocalization.text("No past card payment receipts yet. Past team payments appear here with your company billing details and Tax IDs.")
                )
            } else {
                ForEach(Array(model.receipts.enumerated()), id: \.element.id) { index, receipt in
                    if index > 0 { TeamRowDivider() }
                    receiptRow(receipt, currency: currency)
                }
            }
        }
        .accessibilityIdentifier("team-billing-receipts-card")
    }

    private func receiptRow(_ receipt: TeamBillingReceipt, currency: String) -> some View {
        let printableURL = TeamBillingInvoicesRules.receiptPrintableURL(receipt: receipt, baseURL: serverBaseURL)
        return HStack(alignment: .center, spacing: 10) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 6) {
                    Text(verbatim: receipt.invoiceNumber)
                        .font(.system(size: 14, weight: .medium, design: .monospaced))
                        .foregroundColor(TeamSheetLook.text)
                    if receipt.refunded {
                        TeamBillingBadge(text: NBLocalization.text("Refunded"), color: TeamBillingInvoiceColors.warning)
                    }
                }
                HStack(spacing: 8) {
                    Text(verbatim: TeamMoney.text(receipt.chargedCents, currency: currency))
                        .font(TeamSheetLook.font("WhitneySSm-Medium", 14, .subheadline))
                        .foregroundColor(TeamSheetLook.text)
                    if let dateText = TeamBillingInvoicesRules.formatUnixDate(receipt.date) {
                        Text(verbatim: dateText)
                            .font(TeamSheetLook.font("WhitneySSm-Book", 13, .caption))
                            .foregroundColor(TeamSheetLook.detail)
                    }
                }
            }
            Spacer(minLength: 8)
            if let printableURL {
                TeamButton(title: NBLocalization.text("View Invoice"), style: .secondary) {
                    openURL(printableURL)
                }
                .accessibilityIdentifier("team-receipt-open-\(receipt.paymentId)")
            }
        }
        .padding(14)
    }

    // MARK: Helpers

    private func syncProfileIfNeeded(_ fresh: TeamBillingProfile?) {
        guard let fresh, fresh != lastSyncedProfile else { return }
        lastSyncedProfile = fresh
        profileDraft = TeamBillingProfileDraft(profile: fresh)
    }

    private func showToast(_ text: String) {
        toastMessage = text
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.8) {
            if toastMessage == text { toastMessage = nil }
        }
    }
}

// MARK: - Create Purchase Order Modal Sheet

struct TeamCreatePurchaseOrderSheet: View {
    @ObservedObject var model: TeamBillingInvoicesModel
    let team: TeamDialogTeam
    let onCreated: (TeamPurchaseOrder?) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var draft: TeamPurchaseOrderDraft
    @State private var seatCountText: String
    @State private var validationError: String?

    init(model: TeamBillingInvoicesModel, team: TeamDialogTeam, onCreated: @escaping (TeamPurchaseOrder?) -> Void) {
        self.model = model
        self.team = team
        self.onCreated = onCreated
        let initial = TeamPurchaseOrderDraft(profile: model.profile, rates: model.rates)
        self._draft = State(initialValue: initial)
        self._seatCountText = State(initialValue: String(initial.seatCount))
    }

    private var netDaysChoices: [Int] {
        model.profile?.netDaysChoices ?? TeamBillingInvoicesRules.defaultNetDaysChoices
    }

    private var monthsChoices: [Int] {
        model.profile?.billingMonthsChoices ?? TeamBillingInvoicesRules.defaultBillingMonthsChoices
    }

    private var parsedSeats: Int {
        Int(seatCountText.trimmingCharacters(in: .whitespacesAndNewlines)) ?? draft.seatCount
    }

    private var estimate: TeamPOEstimate? {
        TeamBillingInvoicesRules.estimatePO(
            rates: model.rates,
            seatCount: max(1, parsedSeats),
            billingMonths: draft.billingMonths
        )
    }

    var body: some View {
        NavigationStack {
            ZStack {
                TeamSheetLook.background.ignoresSafeArea()
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        estimateGroup
                        detailsGroup
                        termsGroup

                        if let err = validationError ?? model.poError {
                            TeamErrorText(text: err)
                        }
                    }
                    .padding(20)
                    .frame(maxWidth: 640, alignment: .leading)
                    .frame(maxWidth: .infinity)
                }
                .scrollDismissesKeyboard(.immediately)
            }
            .navigationTitle(NBLocalization.text("Create Purchase Order"))
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(NBLocalization.text("Cancel")) { dismiss() }
                        .foregroundColor(TeamSheetLook.accent)
                }
                ToolbarItem(placement: .primaryAction) {
                    Button(model.poCreating ? NBLocalization.text("Creating...") : NBLocalization.text("Create")) {
                        submit()
                    }
                    .font(TeamSheetLook.font("WhitneySSm-Medium", 16, .body))
                    .foregroundColor(TeamSheetLook.accent)
                    .disabled(model.poCreating)
                    .accessibilityIdentifier("team-po-sheet-submit")
                }
            }
        }
    }

    private var estimateGroup: some View {
        TeamGroup(title: NBLocalization.text("Estimated invoice total")) {
            if let est = estimate, let rates = model.rates {
                TeamRow(
                    title: TeamDialogText.planName(rates.plan),
                    text: String(
                        format: NBLocalization.text("Calculated from your team's current rates (%1$@/mo base + %2$@/mo per additional seat)."),
                        TeamMoney.text(est.baseCents, currency: est.currency),
                        TeamMoney.text(est.teammateCents, currency: est.currency)
                    )
                ) {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(NBLocalization.text("Monthly maximum"))
                                .font(TeamSheetLook.font("WhitneySSm-Book", 14, .callout))
                                .foregroundColor(TeamSheetLook.detail)
                            Spacer()
                            Text(verbatim: TeamMoney.text(est.monthlyCents, currency: est.currency))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                        }
                        HStack {
                            Text(verbatim: TeamBillingInvoicesRules.billingTermLabel(est.billingMonths))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 15, .body))
                                .foregroundColor(TeamSheetLook.text)
                            Spacer()
                            Text(verbatim: TeamMoney.text(est.totalCents, currency: est.currency))
                                .font(TeamSheetLook.font("WhitneySSm-Medium", 18, .headline))
                                .foregroundColor(TeamSheetLook.accent)
                        }
                    }
                }
            } else {
                TeamRow(
                    title: NBLocalization.text("Rate estimate unavailable"),
                    text: NBLocalization.text("Server billing rates haven't loaded yet. The final invoice amount will be computed by NewsBlur from your team's active rates.")
                )
            }
        }
        .accessibilityIdentifier("team-po-estimate-card")
    }

    private var termsGroup: some View {
        TeamGroup(title: NBLocalization.text("Seats & Terms")) {
            TeamRow(title: NBLocalization.text("Seats & billing duration")) {
                VStack(alignment: .leading, spacing: 12) {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Seats covered"))
                        HStack(spacing: 10) {
                            TextField("10", text: $seatCountText)
                                .keyboardType(.numberPad)
                                .teamField()
                                .frame(width: 96)
                                .onChange(of: seatCountText) { _, val in
                                    if let n = Int(val.trimmingCharacters(in: .whitespacesAndNewlines)), n >= 1 {
                                        draft.seatCount = n
                                    }
                                }
                                .accessibilityIdentifier("team-po-seat-count")
                            Stepper("", value: Binding(
                                get: { max(1, parsedSeats) },
                                set: { newValue in
                                    draft.seatCount = max(1, newValue)
                                    seatCountText = String(draft.seatCount)
                                }
                            ), in: 1...TeamBillingInvoicesRules.maxSeatCount)
                            .labelsHidden()
                            Spacer()
                        }
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Billing period"))
                        TeamFlowLayout(spacing: 6) {
                            ForEach(monthsChoices, id: \.self) { months in
                                let selected = draft.billingMonths == months
                                Button {
                                    draft.billingMonths = months
                                } label: {
                                    Text(verbatim: TeamBillingInvoicesRules.billingTermShortLabel(months))
                                        .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                        .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 6)
                                        .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                                .accessibilityIdentifier("team-po-months-\(months)")
                            }
                        }
                    }

                    VStack(alignment: .leading, spacing: 6) {
                        TeamFieldLabel(text: NBLocalization.text("Payment terms"))
                        TeamFlowLayout(spacing: 6) {
                            ForEach(netDaysChoices, id: \.self) { days in
                                let selected = draft.netDays == days
                                Button {
                                    draft.netDays = days
                                } label: {
                                    Text(verbatim: TeamBillingInvoicesRules.netTermsLabel(days))
                                        .font(TeamSheetLook.font(selected ? "WhitneySSm-Medium" : "WhitneySSm-Book", 14, .subheadline))
                                        .foregroundColor(selected ? TeamSheetLook.onAccent : TeamSheetLook.text)
                                        .padding(.horizontal, 12)
                                        .padding(.vertical, 6)
                                        .background(Capsule().fill(selected ? TeamSheetLook.accent : TeamSheetLook.background))
                                        .overlay(Capsule().stroke(selected ? TeamSheetLook.accent : TeamSheetLook.separator, lineWidth: 1))
                                }
                                .buttonStyle(.plain)
                                .accessibilityAddTraits(selected ? [.isSelected, .isButton] : .isButton)
                                .accessibilityIdentifier("team-po-net-days-\(days)")
                            }
                        }
                    }
                }
            }
        }
    }

    private var detailsGroup: some View {
        TeamGroup(title: NBLocalization.text("Invoice recipient & PO")) {
            TeamRow(title: NBLocalization.text("Company & PO reference")) {
                VStack(alignment: .leading, spacing: 10) {
                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Legal company / organization name (required)"))
                        TextField(NBLocalization.text("Acme Media, Inc."), text: $draft.companyName)
                            .teamField()
                            .accessibilityIdentifier("team-po-company-name")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Billing / AP email (required)"))
                        TextField(NBLocalization.text("ap@company.com"), text: $draft.billingEmail)
                            .keyboardType(.emailAddress)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .teamField()
                            .accessibilityIdentifier("team-po-billing-email")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Purchase Order number (optional)"))
                        TextField(NBLocalization.text("PO-2026-001"), text: $draft.poNumber)
                            .textInputAutocapitalization(.characters)
                            .autocorrectionDisabled()
                            .teamField()
                            .accessibilityIdentifier("team-po-number")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Billing address (optional)"))
                        TeamTextEditor(
                            text: $draft.billingAddress,
                            placeholder: NBLocalization.text("123 Market St, Suite 400\nSan Francisco, CA 94105"),
                            height: 68
                        )
                        .accessibilityIdentifier("team-po-billing-address")
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        TeamFieldLabel(text: NBLocalization.text("Invoice notes (optional)"))
                        TeamTextEditor(
                            text: $draft.notes,
                            placeholder: NBLocalization.text("Vendor ID, cost center, or remittance instructions"),
                            height: 62
                        )
                        .accessibilityIdentifier("team-po-notes")
                    }
                }
            }
        }
    }

    private func submit() {
        var prepared = draft
        if let explicitSeats = Int(seatCountText.trimmingCharacters(in: .whitespacesAndNewlines)) {
            prepared.seatCount = explicitSeats
        } else {
            prepared.seatCount = 0
        }
        if let err = TeamBillingInvoicesRules.validatePurchaseOrder(
            prepared, allowedNetDays: netDaysChoices, allowedMonths: monthsChoices
        ) {
            validationError = err
            return
        }
        validationError = nil
        model.createPurchaseOrder(prepared) { created, err in
            if err == nil {
                onCreated(created)
                dismiss()
            } else {
                validationError = err
            }
        }
    }
}
