//
//  TeamBillingInvoices.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamBillingInvoices.swift: Models, pure validation/parsing/formatting helpers, PO rate estimation,
/// invoice URL resolution, request builders, and observable network state for Step 24 ("More billing",
/// Section 18 — Pay by invoice / Purchase Orders & Tax IDs on invoices) on iOS and macOS, mirroring
/// apps/team/billing_invoices.py and apps/team/views.py.
///
/// Flat-team principle: every active teammate (Owner and Member) on both Premium Team and Premium Team
/// Enterprise sees and can manage the billing profile, Tax IDs, Purchase Orders, and printable receipts
/// inside the Billing tab. Prices are never hardcoded; PO estimates derive strictly from server `rates`.

// MARK: - Models: Billing Profile, Tax IDs, Purchase Orders, Receipts & Rates

/// Team invoice collection method (`apps/team/billing_invoices.py` BILLING_METHODS).
enum TeamBillingMethod: String, CaseIterable, Identifiable, Equatable {
    case card = "card"
    case invoice = "invoice"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .card: return NBLocalization.text("Card (automatic)")
        case .invoice: return NBLocalization.text("Pay by invoice / PO")
        }
    }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamBillingMethod(rawValue: normalized) ?? .card
    }
}

/// Supported structured Tax ID type metadata returned in `tax_id_types`.
struct TeamTaxIDType: Equatable, Identifiable {
    let type: String
    let label: String
    let placeholder: String

    var id: String { type }

    init(type: String, label: String, placeholder: String = "") {
        self.type = type
        self.label = label
        self.placeholder = placeholder
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let type = (dict["type"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !type.isEmpty else { return nil }
        self.type = type
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? type
        self.placeholder = (dict["placeholder"] as? String) ?? ""
    }
}

/// One saved team Tax ID row (`GET /team/billing/invoices` `tax_ids`, `POST /team/billing/tax_ids/add`).
struct TeamTaxID: Equatable, Identifiable {
    let id: Int
    let taxType: String
    let label: String
    let value: String
    let verificationStatus: String
    let stripeSynced: Bool
    let createdAt: Int?

    init(id: Int, taxType: String, label: String, value: String,
         verificationStatus: String = "unverified", stripeSynced: Bool = false, createdAt: Int? = nil) {
        self.id = id
        self.taxType = taxType
        self.label = label
        self.value = value
        self.verificationStatus = verificationStatus
        self.stripeSynced = stripeSynced
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let taxType = (dict["tax_type"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
              !taxType.isEmpty,
              let value = (dict["value"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !value.isEmpty else { return nil }
        self.id = id
        self.taxType = taxType
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamBillingInvoicesRules.taxIDLabel(for: taxType)
        self.value = value
        self.verificationStatus = (dict["verification_status"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "unverified"
        self.stripeSynced = (dict["stripe_synced"] as? NSNumber)?.boolValue == true
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Team billing & invoice profile (`GET /team/billing/invoices` `profile`, `POST /team/billing/profile`).
struct TeamBillingProfile: Equatable {
    let companyName: String
    let billingEmail: String
    let billingAddress: String
    let poNumber: String
    let billingMethod: TeamBillingMethod
    let netDays: Int
    let notes: String
    let canEdit: Bool
    let hasStripeSubscription: Bool
    let netDaysChoices: [Int]
    let billingMonthsChoices: [Int]

    init(companyName: String = "", billingEmail: String = "", billingAddress: String = "",
         poNumber: String = "", billingMethod: TeamBillingMethod = .card, netDays: Int = 30,
         notes: String = "", canEdit: Bool = true, hasStripeSubscription: Bool = false,
         netDaysChoices: [Int] = TeamBillingInvoicesRules.defaultNetDaysChoices,
         billingMonthsChoices: [Int] = TeamBillingInvoicesRules.defaultBillingMonthsChoices) {
        self.companyName = companyName
        self.billingEmail = billingEmail
        self.billingAddress = billingAddress
        self.poNumber = poNumber
        self.billingMethod = billingMethod
        self.netDays = netDays
        self.notes = notes
        self.canEdit = canEdit
        self.hasStripeSubscription = hasStripeSubscription
        self.netDaysChoices = netDaysChoices.isEmpty ? TeamBillingInvoicesRules.defaultNetDaysChoices : netDaysChoices
        self.billingMonthsChoices = billingMonthsChoices.isEmpty ? TeamBillingInvoicesRules.defaultBillingMonthsChoices : billingMonthsChoices
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let parsedNetChoices = (dict["net_days_choices"] as? [Any] ?? [])
            .compactMap(TeamReadStatus.intValue)
            .filter { $0 > 0 }
        let parsedMonthChoices = (dict["billing_months_choices"] as? [Any] ?? [])
            .compactMap(TeamReadStatus.intValue)
            .filter { $0 > 0 }
        let netChoices = parsedNetChoices.isEmpty ? TeamBillingInvoicesRules.defaultNetDaysChoices : parsedNetChoices
        let monthChoices = parsedMonthChoices.isEmpty ? TeamBillingInvoicesRules.defaultBillingMonthsChoices : parsedMonthChoices
        let rawNetDays = TeamReadStatus.intValue(dict["net_days"]) ?? 30

        self.companyName = (dict["company_name"] as? String) ?? ""
        self.billingEmail = (dict["billing_email"] as? String) ?? ""
        self.billingAddress = (dict["billing_address"] as? String) ?? ""
        self.poNumber = (dict["po_number"] as? String) ?? ""
        self.billingMethod = TeamBillingMethod(rawOrDefault: dict["billing_method"] as? String)
        self.netDays = netChoices.contains(rawNetDays) ? rawNetDays : (netChoices.first ?? 30)
        self.notes = (dict["notes"] as? String) ?? ""
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        self.hasStripeSubscription = (dict["has_stripe_subscription"] as? NSNumber)?.boolValue == true
        self.netDaysChoices = netChoices
        self.billingMonthsChoices = monthChoices
    }
}

/// Editable draft for saving the team billing profile (`POST /team/billing/profile`).
struct TeamBillingProfileDraft: Equatable {
    var companyName: String = ""
    var billingEmail: String = ""
    var billingAddress: String = ""
    var poNumber: String = ""
    var billingMethod: TeamBillingMethod = .card
    var netDays: Int = 30
    var notes: String = ""

    init(companyName: String = "", billingEmail: String = "", billingAddress: String = "",
         poNumber: String = "", billingMethod: TeamBillingMethod = .card, netDays: Int = 30,
         notes: String = "") {
        self.companyName = companyName
        self.billingEmail = billingEmail
        self.billingAddress = billingAddress
        self.poNumber = poNumber
        self.billingMethod = billingMethod
        self.netDays = netDays
        self.notes = notes
    }

    init(profile: TeamBillingProfile) {
        self.companyName = profile.companyName
        self.billingEmail = profile.billingEmail
        self.billingAddress = profile.billingAddress
        self.poNumber = profile.poNumber
        self.billingMethod = profile.billingMethod
        self.netDays = profile.netDays
        self.notes = profile.notes
    }
}

/// Frozen Tax ID entry stored on a TeamPurchaseOrder snapshot.
struct TeamPOTaxIDSnapshot: Equatable, Identifiable {
    let taxType: String
    let label: String
    let value: String

    var id: String { "\(taxType):\(value)" }

    init(taxType: String, label: String, value: String) {
        self.taxType = taxType
        self.label = label
        self.value = value
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let value = (dict["value"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !value.isEmpty else { return nil }
        let taxType = (dict["tax_type"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() ?? "other"
        self.taxType = taxType
        self.label = (dict["label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? TeamBillingInvoicesRules.taxIDLabel(for: taxType)
        self.value = value
    }
}

/// Status of a TeamPurchaseOrder (`apps/team/models.py` TeamPurchaseOrder.STATUS_CHOICES).
enum TeamPurchaseOrderStatus: String, CaseIterable, Identifiable, Equatable {
    case requested = "requested"
    case issued = "issued"
    case paid = "paid"
    case void = "void"

    var id: String { rawValue }

    var displayName: String {
        switch self {
        case .requested: return NBLocalization.text("Requested")
        case .issued: return NBLocalization.text("Issued")
        case .paid: return NBLocalization.text("Paid")
        case .void: return NBLocalization.text("Void")
        }
    }

    /// Only unpaid, non-void PO invoices can be voided (`apps/team/billing_invoices.py` void_purchase_order).
    var canVoid: Bool {
        self == .requested || self == .issued
    }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamPurchaseOrderStatus(rawValue: normalized) ?? .requested
    }
}

/// One Purchase Order / Pay-by-Invoice record (`GET /team/billing/invoices` `purchase_orders`).
struct TeamPurchaseOrder: Equatable, Identifiable {
    let id: Int
    let invoiceNumber: String
    let poNumber: String
    let status: TeamPurchaseOrderStatus
    let amountCents: Int
    let currency: String
    let seatCount: Int
    let billingMonths: Int
    let netDays: Int
    let dueDate: String?
    let periodStart: String?
    let periodEnd: String?
    let companyName: String
    let billingEmail: String
    let billingAddress: String
    let taxIds: [TeamPOTaxIDSnapshot]
    let notes: String
    let stripeInvoiceId: String
    let stripeHostedUrl: String
    let printableUrl: String
    let createdBy: String?
    let createdAt: Int?
    let paidAt: Int?

    init(id: Int, invoiceNumber: String, poNumber: String = "", status: TeamPurchaseOrderStatus = .requested,
         amountCents: Int = 0, currency: String = "usd", seatCount: Int = 1, billingMonths: Int = 12,
         netDays: Int = 30, dueDate: String? = nil, periodStart: String? = nil, periodEnd: String? = nil,
         companyName: String = "", billingEmail: String = "", billingAddress: String = "",
         taxIds: [TeamPOTaxIDSnapshot] = [], notes: String = "", stripeInvoiceId: String = "",
         stripeHostedUrl: String = "", printableUrl: String = "", createdBy: String? = nil,
         createdAt: Int? = nil, paidAt: Int? = nil) {
        self.id = id
        self.invoiceNumber = invoiceNumber
        self.poNumber = poNumber
        self.status = status
        self.amountCents = max(0, amountCents)
        self.currency = currency.isEmpty ? "usd" : currency
        self.seatCount = max(1, seatCount)
        self.billingMonths = max(1, billingMonths)
        self.netDays = max(1, netDays)
        self.dueDate = dueDate
        self.periodStart = periodStart
        self.periodEnd = periodEnd
        self.companyName = companyName
        self.billingEmail = billingEmail
        self.billingAddress = billingAddress
        self.taxIds = taxIds
        self.notes = notes
        self.stripeInvoiceId = stripeInvoiceId
        self.stripeHostedUrl = stripeHostedUrl
        self.printableUrl = printableUrl
        self.createdBy = createdBy
        self.createdAt = createdAt
        self.paidAt = paidAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let invoiceNumber = (dict["invoice_number"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !invoiceNumber.isEmpty else { return nil }
        self.id = id
        self.invoiceNumber = invoiceNumber
        self.poNumber = (dict["po_number"] as? String) ?? ""
        self.status = TeamPurchaseOrderStatus(rawOrDefault: dict["status"] as? String)
        self.amountCents = max(0, TeamReadStatus.intValue(dict["amount_cents"]) ?? 0)
        self.currency = (dict["currency"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "usd"
        self.seatCount = max(1, TeamReadStatus.intValue(dict["seat_count"]) ?? 1)
        self.billingMonths = max(1, TeamReadStatus.intValue(dict["billing_months"]) ?? 1)
        self.netDays = max(1, TeamReadStatus.intValue(dict["net_days"]) ?? 30)
        self.dueDate = (dict["due_date"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.periodStart = (dict["period_start"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.periodEnd = (dict["period_end"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.companyName = (dict["company_name"] as? String) ?? ""
        self.billingEmail = (dict["billing_email"] as? String) ?? ""
        self.billingAddress = (dict["billing_address"] as? String) ?? ""
        self.taxIds = (dict["tax_ids"] as? [Any] ?? []).compactMap(TeamPOTaxIDSnapshot.init(json:))
        self.notes = (dict["notes"] as? String) ?? ""
        self.stripeInvoiceId = (dict["stripe_invoice_id"] as? String) ?? ""
        self.stripeHostedUrl = (dict["stripe_hosted_url"] as? String) ?? ""
        self.printableUrl = (dict["printable_url"] as? String) ?? ""
        self.createdBy = (dict["created_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
        self.paidAt = TeamReadStatus.intValue(dict["paid_at"])
    }
}

/// Editable draft for creating a new Purchase Order invoice (`POST /team/billing/po/create`).
struct TeamPurchaseOrderDraft: Equatable {
    var poNumber: String = ""
    var seatCount: Int = 1
    var billingMonths: Int = 12
    var netDays: Int = 30
    var companyName: String = ""
    var billingEmail: String = ""
    var billingAddress: String = ""
    var notes: String = ""

    init(poNumber: String = "", seatCount: Int = 1, billingMonths: Int = 12, netDays: Int = 30,
         companyName: String = "", billingEmail: String = "", billingAddress: String = "", notes: String = "") {
        self.poNumber = poNumber
        self.seatCount = seatCount
        self.billingMonths = billingMonths
        self.netDays = netDays
        self.companyName = companyName
        self.billingEmail = billingEmail
        self.billingAddress = billingAddress
        self.notes = notes
    }

    init(profile: TeamBillingProfile?, rates: TeamBillingInvoiceRates?) {
        self.poNumber = profile?.poNumber ?? ""
        self.seatCount = max(1, rates?.seatLimit ?? rates?.activeSeats ?? 1)
        let choices = profile?.billingMonthsChoices ?? TeamBillingInvoicesRules.defaultBillingMonthsChoices
        self.billingMonths = choices.contains(12) ? 12 : (choices.last ?? 12)
        self.netDays = profile?.netDays ?? 30
        self.companyName = profile?.companyName ?? ""
        self.billingEmail = profile?.billingEmail ?? ""
        self.billingAddress = profile?.billingAddress ?? ""
        self.notes = profile?.notes ?? ""
    }
}

/// One past card payment receipt accessible to every active teammate (`GET /team/billing/invoices` `receipts`).
struct TeamBillingReceipt: Equatable, Identifiable {
    let paymentId: Int
    let invoiceNumber: String
    let date: Int?
    let chargedCents: Int
    let refunded: Bool
    let printableUrl: String

    var id: Int { paymentId }

    init(paymentId: Int, invoiceNumber: String, date: Int? = nil, chargedCents: Int = 0,
         refunded: Bool = false, printableUrl: String = "") {
        self.paymentId = paymentId
        self.invoiceNumber = invoiceNumber
        self.date = date
        self.chargedCents = max(0, chargedCents)
        self.refunded = refunded
        self.printableUrl = printableUrl
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let paymentId = TeamReadStatus.intValue(dict["payment_id"]) else { return nil }
        self.paymentId = paymentId
        self.invoiceNumber = (dict["invoice_number"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? String(format: "NB-%08d", paymentId)
        self.date = TeamReadStatus.intValue(dict["date"])
        self.chargedCents = max(0, TeamReadStatus.intValue(dict["charged_cents"]) ?? 0)
        self.refunded = (dict["refunded"] as? NSNumber)?.boolValue == true
        self.printableUrl = (dict["printable_url"] as? String) ?? ""
    }
}

/// Server-supplied active team rates for PO estimation (`GET /team/billing/invoices` `rates`).
/// Prices are never hardcoded in the app.
struct TeamBillingInvoiceRates: Equatable {
    let plan: String
    let baseCents: Int
    let teammateCents: Int
    let currency: String
    let activeSeats: Int
    let seatLimit: Int?

    init(plan: String = "team", baseCents: Int, teammateCents: Int, currency: String = "usd",
         activeSeats: Int = 1, seatLimit: Int? = nil) {
        self.plan = plan
        self.baseCents = max(0, baseCents)
        self.teammateCents = max(0, teammateCents)
        self.currency = currency.isEmpty ? "usd" : currency
        self.activeSeats = max(1, activeSeats)
        self.seatLimit = seatLimit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let baseCents = TeamReadStatus.intValue(dict["base_cents"]),
              let teammateCents = TeamReadStatus.intValue(dict["teammate_cents"]) else { return nil }
        self.plan = (dict["plan"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "team"
        self.baseCents = max(0, baseCents)
        self.teammateCents = max(0, teammateCents)
        self.currency = (dict["currency"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "usd"
        self.activeSeats = max(1, TeamReadStatus.intValue(dict["active_seats"]) ?? 1)
        self.seatLimit = TeamReadStatus.intValue(dict["seat_limit"])
    }
}

/// Computed Purchase Order estimate derived strictly from server-supplied `TeamBillingInvoiceRates`.
struct TeamPOEstimate: Equatable {
    let seatCount: Int
    let extraSeats: Int
    let billingMonths: Int
    let baseCents: Int
    let teammateCents: Int
    let monthlyCents: Int
    let totalCents: Int
    let currency: String
}

/// Complete overview returned by `GET /team/billing/invoices?team_id=<id>`.
struct TeamBillingInvoicesOverview: Equatable {
    let profile: TeamBillingProfile
    let taxIds: [TeamTaxID]
    let taxIdTypes: [TeamTaxIDType]
    let purchaseOrders: [TeamPurchaseOrder]
    let receipts: [TeamBillingReceipt]
    let rates: TeamBillingInvoiceRates?

    init(profile: TeamBillingProfile = TeamBillingProfile(),
         taxIds: [TeamTaxID] = [],
         taxIdTypes: [TeamTaxIDType] = TeamBillingInvoicesRules.defaultTaxIdTypes,
         purchaseOrders: [TeamPurchaseOrder] = [],
         receipts: [TeamBillingReceipt] = [],
         rates: TeamBillingInvoiceRates? = nil) {
        self.profile = profile
        self.taxIds = taxIds
        self.taxIdTypes = taxIdTypes.isEmpty ? TeamBillingInvoicesRules.defaultTaxIdTypes : taxIdTypes
        self.purchaseOrders = purchaseOrders
        self.receipts = receipts
        self.rates = rates
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let profile = TeamBillingProfile(json: dict["profile"]) else { return nil }
        self.profile = profile
        self.taxIds = (dict["tax_ids"] as? [Any] ?? []).compactMap(TeamTaxID.init(json:))
        let parsedTypes = (dict["tax_id_types"] as? [Any] ?? []).compactMap(TeamTaxIDType.init(json:))
        self.taxIdTypes = parsedTypes.isEmpty ? TeamBillingInvoicesRules.defaultTaxIdTypes : parsedTypes
        self.purchaseOrders = (dict["purchase_orders"] as? [Any] ?? []).compactMap(TeamPurchaseOrder.init(json:))
        self.receipts = (dict["receipts"] as? [Any] ?? []).compactMap(TeamBillingReceipt.init(json:))
        self.rates = TeamBillingInvoiceRates(json: dict["rates"])
    }
}

// MARK: - Pure Rules, Validation, Rate Estimation, URL Resolution & Request Builders

enum TeamBillingInvoicesRules {
    static let defaultNetDaysChoices = [15, 30, 45, 60]
    static let defaultBillingMonthsChoices = [1, 3, 6, 12]
    static let maxTaxIdsPerTeam = 10
    static let maxCompanyNameLength = 200
    static let maxEmailLength = 254
    static let maxAddressLength = 1000
    static let maxPONumberLength = 80
    static let maxNotesLength = 1000
    static let maxTaxValueLength = 100
    static let maxSeatCount = 2_147_483_647

    /// Fallback Tax ID type definitions mirroring `apps/team/billing_invoices.py` TAX_ID_TYPES.
    static let defaultTaxIdTypes: [TeamTaxIDType] = [
        TeamTaxIDType(type: "eu_vat", label: "EU VAT", placeholder: "DE123456789"),
        TeamTaxIDType(type: "gb_vat", label: "UK VAT", placeholder: "GB123456789"),
        TeamTaxIDType(type: "us_ein", label: "US EIN", placeholder: "12-3456789"),
        TeamTaxIDType(type: "ca_bn", label: "Canada BN", placeholder: "123456789"),
        TeamTaxIDType(type: "ca_gst_hst", label: "Canada GST/HST", placeholder: "123456789RT0001"),
        TeamTaxIDType(type: "au_abn", label: "Australia ABN", placeholder: "12345678912"),
        TeamTaxIDType(type: "jp_cn", label: "Japan Corporate Number", placeholder: "1234567891234"),
        TeamTaxIDType(type: "in_gst", label: "India GST", placeholder: "12ABCDE3456FGZH"),
        TeamTaxIDType(type: "sg_gst", label: "Singapore GST", placeholder: "M12345678X"),
        TeamTaxIDType(type: "ch_vat", label: "Switzerland VAT", placeholder: "CHE-123.456.789 MWST"),
        TeamTaxIDType(type: "br_cnpj", label: "Brazil CNPJ", placeholder: "01.234.456/5432-10"),
        TeamTaxIDType(type: "nz_gst", label: "New Zealand GST", placeholder: "123456789"),
        TeamTaxIDType(type: "no_vat", label: "Norway VAT", placeholder: "123456789MVA"),
        TeamTaxIDType(type: "za_vat", label: "South Africa VAT", placeholder: "4123456789"),
        TeamTaxIDType(type: "other", label: "Other Tax ID", placeholder: "Tax registration number"),
    ]

    private static let taxValueRegex = try? NSRegularExpression(
        pattern: "^[A-Za-z0-9][A-Za-z0-9\\-\\./ ]{1,98}[A-Za-z0-9]$"
    )
    private static let emailRegex = try? NSRegularExpression(
        pattern: "^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$"
    )

    // MARK: Normalization & Labels

    static func collapseWhitespace(_ raw: String) -> String {
        raw.components(separatedBy: .whitespacesAndNewlines)
            .filter { !$0.isEmpty }
            .joined(separator: " ")
    }

    static func normalizeTaxIDValue(_ raw: String) -> String {
        String(collapseWhitespace(raw).uppercased().prefix(maxTaxValueLength))
    }

    static func taxIDLabel(for type: String, in types: [TeamTaxIDType] = defaultTaxIdTypes) -> String {
        let clean = type.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return types.first { $0.type == clean }?.label
            ?? defaultTaxIdTypes.first { $0.type == clean }?.label
            ?? clean
    }

    static func verificationLabel(_ status: String) -> String {
        switch status.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "verified": return NBLocalization.text("Verified")
        case "pending": return NBLocalization.text("Pending")
        case "unavailable": return NBLocalization.text("Unavailable")
        default: return NBLocalization.text("Unverified")
        }
    }

    static func netTermsLabel(_ days: Int) -> String {
        String(format: NBLocalization.text("Net %d"), days)
    }

    static func billingTermLabel(_ months: Int) -> String {
        switch months {
        case 1: return NBLocalization.text("1 month")
        case 3: return NBLocalization.text("3 months (Quarterly)")
        case 6: return NBLocalization.text("6 months (Semi-annual)")
        case 12: return NBLocalization.text("12 months (Annual)")
        default: return String(format: NBLocalization.text("%d months"), months)
        }
    }

    static func billingTermShortLabel(_ months: Int) -> String {
        months == 1
            ? NBLocalization.text("1 mo")
            : String(format: NBLocalization.text("%d mo"), months)
    }

    /// Formats a server ISO date string ("YYYY-MM-DD") using the UTC calendar so west-of-UTC zones never shift a day.
    static func formatISODate(_ iso: String?) -> String? {
        guard let iso = iso?.trimmingCharacters(in: .whitespacesAndNewlines), iso.count >= 10 else { return nil }
        let parts = String(iso.prefix(10)).split(separator: "-", omittingEmptySubsequences: false)
        guard parts.count == 3,
              let year = Int(parts[0]), let month = Int(parts[1]), let day = Int(parts[2]),
              let utc = TimeZone(identifier: "UTC") else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = utc
        guard let date = calendar.date(from: DateComponents(year: year, month: month, day: day)) else { return nil }
        let formatter = DateFormatter()
        formatter.calendar = calendar
        formatter.timeZone = utc
        formatter.locale = Locale(identifier: TeamReadStatus.language + "@numbers=latn")
        formatter.dateStyle = .long
        formatter.timeStyle = .none
        return formatter.string(from: date)
    }

    /// Formats a Unix timestamp in seconds as a readable calendar date.
    static func formatUnixDate(_ timestamp: Int?) -> String? {
        guard let timestamp, timestamp > 0 else { return nil }
        let text = TeamDialogDates.day(Date(timeIntervalSince1970: TimeInterval(timestamp)))
        return text.isEmpty ? nil : text
    }

    // MARK: Validation

    static func isValidEmail(_ raw: String) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.count <= maxEmailLength else { return false }
        let range = NSRange(trimmed.startIndex..<trimmed.endIndex, in: trimmed)
        return emailRegex?.firstMatch(in: trimmed, range: range) != nil
    }

    static func validateProfile(_ draft: TeamBillingProfileDraft,
                                allowedNetDays: [Int] = defaultNetDaysChoices) -> String? {
        let company = collapseWhitespace(draft.companyName)
        if company.count > maxCompanyNameLength {
            return NBLocalization.text("Keep the legal company name under 200 characters.")
        }
        let email = draft.billingEmail.trimmingCharacters(in: .whitespacesAndNewlines)
        if !email.isEmpty && !isValidEmail(email) {
            return NBLocalization.text("Enter a valid billing email address.")
        }
        if draft.billingAddress.trimmingCharacters(in: .whitespacesAndNewlines).count > maxAddressLength {
            return NBLocalization.text("Keep the billing address under 1,000 characters.")
        }
        if collapseWhitespace(draft.poNumber).count > maxPONumberLength {
            return NBLocalization.text("Keep the PO number under 80 characters.")
        }
        if draft.notes.trimmingCharacters(in: .whitespacesAndNewlines).count > maxNotesLength {
            return NBLocalization.text("Keep invoice notes under 1,000 characters.")
        }
        let validNet = allowedNetDays.isEmpty ? defaultNetDaysChoices : allowedNetDays
        if !validNet.contains(draft.netDays) {
            return NBLocalization.text("Check the billing method and payment terms and try again.")
        }
        return nil
    }

    static func validateTaxID(taxType: String, value: String,
                              allowedTypes: [TeamTaxIDType] = defaultTaxIdTypes,
                              existing: [TeamTaxID] = []) -> String? {
        let cleanType = taxType.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let types = allowedTypes.isEmpty ? defaultTaxIdTypes : allowedTypes
        guard types.contains(where: { $0.type == cleanType }) else {
            return NBLocalization.text("Choose a valid Tax ID type and enter a valid tax registration number.")
        }
        let collapsed = collapseWhitespace(value).uppercased()
        guard !collapsed.isEmpty, collapsed.count <= maxTaxValueLength else {
            return NBLocalization.text("Choose a valid Tax ID type and enter a valid tax registration number.")
        }
        let range = NSRange(collapsed.startIndex..<collapsed.endIndex, in: collapsed)
        guard taxValueRegex?.firstMatch(in: collapsed, range: range) != nil else {
            return NBLocalization.text("Choose a valid Tax ID type and enter a valid tax registration number.")
        }
        if existing.count >= maxTaxIdsPerTeam {
            return NBLocalization.text("A team can store up to 10 Tax IDs. Remove one first.")
        }
        if existing.contains(where: { $0.taxType.lowercased() == cleanType && $0.value.caseInsensitiveCompare(collapsed) == .orderedSame }) {
            return NBLocalization.text("Your team already has that Tax ID saved.")
        }
        return nil
    }

    static func validatePurchaseOrder(_ draft: TeamPurchaseOrderDraft,
                                      allowedNetDays: [Int] = defaultNetDaysChoices,
                                      allowedMonths: [Int] = defaultBillingMonthsChoices) -> String? {
        let company = collapseWhitespace(draft.companyName)
        if company.isEmpty {
            return NBLocalization.text("Enter a legal company or organization name for the invoice.")
        }
        if company.count > maxCompanyNameLength {
            return NBLocalization.text("Keep the legal company name under 200 characters.")
        }
        let email = draft.billingEmail.trimmingCharacters(in: .whitespacesAndNewlines)
        if !isValidEmail(email) {
            return NBLocalization.text("Enter a valid billing email address for the invoice.")
        }
        if draft.seatCount < 1 || draft.seatCount > maxSeatCount {
            return NBLocalization.text("Check the seat count, billing term, and payment terms.")
        }
        let validMonths = allowedMonths.isEmpty ? defaultBillingMonthsChoices : allowedMonths
        let validNet = allowedNetDays.isEmpty ? defaultNetDaysChoices : allowedNetDays
        if !validMonths.contains(draft.billingMonths) || !validNet.contains(draft.netDays) {
            return NBLocalization.text("Check the seat count, billing term, and payment terms.")
        }
        if collapseWhitespace(draft.poNumber).count > maxPONumberLength {
            return NBLocalization.text("Keep the PO number under 80 characters.")
        }
        if draft.billingAddress.trimmingCharacters(in: .whitespacesAndNewlines).count > maxAddressLength {
            return NBLocalization.text("Keep the billing address under 1,000 characters.")
        }
        if draft.notes.trimmingCharacters(in: .whitespacesAndNewlines).count > maxNotesLength {
            return NBLocalization.text("Keep invoice notes under 1,000 characters.")
        }
        return nil
    }

    // MARK: PO Estimate Calculator (Strictly from Server-Supplied Rates)

    /// Calculates an estimated Purchase Order total strictly from server-supplied `rates.baseCents`
    /// and `rates.teammateCents`, matching `apps/team/billing_invoices.py estimate_po_amount_cents`.
    /// Returns `nil` when `rates` has not been supplied by the server — prices are never hardcoded.
    static func estimatePO(rates: TeamBillingInvoiceRates?, seatCount: Int, billingMonths: Int) -> TeamPOEstimate? {
        guard let rates else { return nil }
        let seats = max(1, seatCount)
        let months = max(1, billingMonths)
        let extraSeats = max(0, seats - 1)
        let (extraMonthly, extraOverflow) = extraSeats.multipliedReportingOverflow(by: rates.teammateCents)
        guard !extraOverflow else { return nil }
        let (monthly, addOverflow) = rates.baseCents.addingReportingOverflow(extraMonthly)
        guard !addOverflow else { return nil }
        let (total, totalOverflow) = monthly.multipliedReportingOverflow(by: months)
        guard !totalOverflow else { return nil }
        return TeamPOEstimate(
            seatCount: seats,
            extraSeats: extraSeats,
            billingMonths: months,
            baseCents: rates.baseCents,
            teammateCents: rates.teammateCents,
            monthlyCents: monthly,
            totalCents: total,
            currency: rates.currency
        )
    }

    // MARK: URL Resolution

    /// Resolves a relative server path (e.g. `/team/billing/po/7/invoice/?team_id=4` or `/profile/invoice/42/`)
    /// against `baseURL`, or passes through a valid absolute `https://` / `http://` URL (e.g. Stripe hosted URL).
    /// Rejects blank strings and non-HTTP(S) schemes such as `javascript:` or `file:`.
    static func resolveInvoiceURL(_ raw: String?, baseURL: String?) -> URL? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        let lower = trimmed.lowercased()
        if lower.hasPrefix("https://") || lower.hasPrefix("http://") {
            guard let url = URL(string: trimmed),
                  let scheme = url.scheme?.lowercased(),
                  scheme == "https" || scheme == "http",
                  let host = url.host, !host.isEmpty else { return nil }
            return url
        }
        // Reject explicit non-http(s) schemes like javascript:, data:, file:, tel:.
        if trimmed.contains("://") || (trimmed.first != "/" && trimmed.contains(":")) {
            return nil
        }
        guard let base = baseURL?.trimmingCharacters(in: .whitespacesAndNewlines), !base.isEmpty else {
            return nil
        }
        let cleanBase = base.hasSuffix("/") ? String(base.dropLast()) : base
        let cleanPath = trimmed.hasPrefix("/") ? trimmed : "/" + trimmed
        guard let url = URL(string: cleanBase + cleanPath),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              let host = url.host, !host.isEmpty else { return nil }
        return url
    }

    static func poPrintableURL(po: TeamPurchaseOrder, baseURL: String?) -> URL? {
        resolveInvoiceURL(po.printableUrl, baseURL: baseURL)
    }

    static func poStripeHostedURL(po: TeamPurchaseOrder) -> URL? {
        let trimmed = po.stripeHostedUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.lowercased().hasPrefix("https://") || trimmed.lowercased().hasPrefix("http://") else {
            return nil
        }
        return resolveInvoiceURL(trimmed, baseURL: nil)
    }

    static func receiptPrintableURL(receipt: TeamBillingReceipt, baseURL: String?) -> URL? {
        resolveInvoiceURL(receipt.printableUrl, baseURL: baseURL)
    }

    // MARK: Request Builders

    static func overviewRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/billing/invoices", parameters: ["team_id": String(teamId)])
    }

    static func saveProfileRequest(teamId: Int, draft: TeamBillingProfileDraft) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/billing/profile", parameters: [
            "team_id": String(teamId),
            "company_name": String(collapseWhitespace(draft.companyName).prefix(maxCompanyNameLength)),
            "billing_email": String(draft.billingEmail.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxEmailLength)),
            "billing_address": String(draft.billingAddress.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxAddressLength)),
            "po_number": String(collapseWhitespace(draft.poNumber).prefix(maxPONumberLength)),
            "billing_method": draft.billingMethod.rawValue,
            "net_days": String(draft.netDays),
            "notes": String(draft.notes.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxNotesLength)),
        ])
    }

    static func addTaxIDRequest(teamId: Int, taxType: String, value: String) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/billing/tax_ids/add", parameters: [
            "team_id": String(teamId),
            "tax_type": taxType.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
            "value": normalizeTaxIDValue(value),
        ])
    }

    static func deleteTaxIDRequest(teamId: Int, taxId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/billing/tax_ids/delete", parameters: [
            "team_id": String(teamId),
            "tax_id": String(taxId),
        ])
    }

    static func createPurchaseOrderRequest(teamId: Int, draft: TeamPurchaseOrderDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "po_number": String(collapseWhitespace(draft.poNumber).prefix(maxPONumberLength)),
            "seat_count": String(max(1, draft.seatCount)),
            "billing_months": String(draft.billingMonths),
            "net_days": String(draft.netDays),
            "notes": String(draft.notes.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxNotesLength)),
        ]
        let company = String(collapseWhitespace(draft.companyName).prefix(maxCompanyNameLength))
        if !company.isEmpty {
            params["company_name"] = company
        }
        let email = String(draft.billingEmail.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxEmailLength))
        if !email.isEmpty {
            params["billing_email"] = email
        }
        let address = String(draft.billingAddress.trimmingCharacters(in: .whitespacesAndNewlines).prefix(maxAddressLength))
        if !address.isEmpty {
            params["billing_address"] = address
        }
        return TeamMenuRequest(path: "/team/billing/po/create", parameters: params)
    }

    static func voidPurchaseOrderRequest(teamId: Int, poId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/billing/po/void", parameters: [
            "team_id": String(teamId),
            "po_id": String(poId),
        ])
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing all Step 24 Billing Invoices, Tax IDs, and Purchase Order endpoints for one team.
@MainActor final class TeamBillingInvoicesModel: ObservableObject {
    @Published private(set) var profile: TeamBillingProfile?
    @Published private(set) var taxIds: [TeamTaxID] = []
    @Published private(set) var taxIdTypes: [TeamTaxIDType] = TeamBillingInvoicesRules.defaultTaxIdTypes
    @Published private(set) var purchaseOrders: [TeamPurchaseOrder] = []
    @Published private(set) var receipts: [TeamBillingReceipt] = []
    @Published private(set) var rates: TeamBillingInvoiceRates?

    @Published private(set) var loading = false
    @Published private(set) var loaded = false
    @Published private(set) var loadError: String?

    @Published private(set) var profileSaving = false
    @Published private(set) var profileError: String?
    @Published private(set) var lastProfileStripeSynced: Bool?

    @Published private(set) var taxIdSaving = false
    @Published private(set) var taxIdBusyIds: Set<Int> = []
    @Published private(set) var taxIdError: String?

    @Published private(set) var poCreating = false
    @Published private(set) var poBusyIds: Set<Int> = []
    @Published private(set) var poError: String?
    @Published private(set) var lastCreatedPO: TeamPurchaseOrder?

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?
    private var loadGeneration = 0

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            reset(teamId: teamId)
        }
        loadGeneration += 1
        let generation = loadGeneration
        loading = true
        loadError = nil
        let req = TeamBillingInvoicesRules.overviewRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId, self.loadGeneration == generation else { return }
            self.loading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let overview = TeamBillingInvoicesOverview(json: dict) else {
                self.loadError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.profile = overview.profile
            self.taxIds = overview.taxIds
            self.taxIdTypes = overview.taxIdTypes
            self.purchaseOrders = overview.purchaseOrders
            self.receipts = overview.receipts
            self.rates = overview.rates
            self.loaded = true
        }
    }

    private func reset(teamId: Int) {
        self.teamId = teamId
        profile = nil
        taxIds = []
        taxIdTypes = TeamBillingInvoicesRules.defaultTaxIdTypes
        purchaseOrders = []
        receipts = []
        rates = nil
        loading = false
        loaded = false
        loadError = nil
        profileSaving = false
        profileError = nil
        lastProfileStripeSynced = nil
        taxIdSaving = false
        taxIdBusyIds = []
        taxIdError = nil
        poCreating = false
        poBusyIds = []
        poError = nil
        lastCreatedPO = nil
    }

    // MARK: Billing Profile

    func saveProfile(_ draft: TeamBillingProfileDraft,
                     completion: ((TeamBillingProfile?, Bool, String?) -> Void)? = nil) {
        guard let teamId else { return }
        let allowedNet = profile?.netDaysChoices ?? TeamBillingInvoicesRules.defaultNetDaysChoices
        if let err = TeamBillingInvoicesRules.validateProfile(draft, allowedNetDays: allowedNet) {
            profileError = err
            completion?(nil, false, err)
            return
        }
        profileSaving = true
        profileError = nil
        dialog?.showSaving()
        let req = TeamBillingInvoicesRules.saveProfileRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.profileSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let updated = TeamBillingProfile(json: dict["profile"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.profileError = err
                self.dialog?.clearStatus()
                completion?(nil, false, err)
                return
            }
            let synced = (dict["stripe_synced"] as? NSNumber)?.boolValue == true
            self.profile = updated
            self.lastProfileStripeSynced = synced
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Billing details saved"))
            completion?(updated, synced, nil)
        }
    }

    // MARK: Tax IDs

    func addTaxID(taxType: String, value: String,
                  completion: ((TeamTaxID?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamBillingInvoicesRules.validateTaxID(
            taxType: taxType, value: value, allowedTypes: taxIdTypes, existing: taxIds
        ) {
            taxIdError = err
            completion?(nil, err)
            return
        }
        taxIdSaving = true
        taxIdError = nil
        dialog?.showSaving()
        let req = TeamBillingInvoicesRules.addTaxIDRequest(teamId: teamId, taxType: taxType, value: value)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.taxIdSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.taxIdError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let saved = TeamTaxID(json: dict["tax_id"])
            if let list = dict["tax_ids"] as? [Any] {
                self.taxIds = list.compactMap(TeamTaxID.init(json:))
            } else if let saved {
                self.taxIds.append(saved)
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Tax ID added"))
            completion?(saved, nil)
        }
    }

    func deleteTaxID(taxId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        taxIdBusyIds.insert(taxId)
        taxIdError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamBillingInvoicesRules.deleteTaxIDRequest(teamId: teamId, taxId: taxId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.taxIdBusyIds.remove(taxId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.taxIdError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["tax_ids"] as? [Any] {
                self.taxIds = list.compactMap(TeamTaxID.init(json:))
            } else {
                self.taxIds.removeAll { $0.id == taxId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Tax ID removed"))
            completion?(nil)
        }
    }

    // MARK: Purchase Orders

    func createPurchaseOrder(_ draft: TeamPurchaseOrderDraft,
                             completion: ((TeamPurchaseOrder?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        let allowedNet = profile?.netDaysChoices ?? TeamBillingInvoicesRules.defaultNetDaysChoices
        let allowedMonths = profile?.billingMonthsChoices ?? TeamBillingInvoicesRules.defaultBillingMonthsChoices
        if let err = TeamBillingInvoicesRules.validatePurchaseOrder(
            draft, allowedNetDays: allowedNet, allowedMonths: allowedMonths
        ) {
            poError = err
            completion?(nil, err)
            return
        }
        poCreating = true
        poError = nil
        dialog?.showSaving(NBLocalization.text("Creating invoice..."))
        let req = TeamBillingInvoicesRules.createPurchaseOrderRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.poCreating = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.poError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let created = TeamPurchaseOrder(json: dict["purchase_order"])
            if let list = dict["purchase_orders"] as? [Any] {
                self.purchaseOrders = list.compactMap(TeamPurchaseOrder.init(json:))
            } else if let created {
                self.purchaseOrders.insert(created, at: 0)
            }
            if let updatedProfile = TeamBillingProfile(json: dict["profile"]) {
                self.profile = updatedProfile
            }
            self.lastCreatedPO = created
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Purchase order created"))
            completion?(created, nil)
        }
    }

    func voidPurchaseOrder(poId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        poBusyIds.insert(poId)
        poError = nil
        dialog?.showSaving(NBLocalization.text("Voiding..."))
        let req = TeamBillingInvoicesRules.voidPurchaseOrderRequest(teamId: teamId, poId: poId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.poBusyIds.remove(poId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.poError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["purchase_orders"] as? [Any] {
                self.purchaseOrders = list.compactMap(TeamPurchaseOrder.init(json:))
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Purchase order voided"))
            completion?(nil)
        }
    }
}
