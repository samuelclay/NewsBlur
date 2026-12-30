//
//  TeamBillingInvoicesTests.swift
//  NewsBlurTests
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import XCTest
@testable import NewsBlur

/// TeamBillingInvoicesTests.swift verifies Step 24 ("More billing", Section 18 — Pay by invoice /
/// Purchase Orders & Tax IDs on invoices) on iOS and macOS: overview JSON parsing, billing profile
/// validation and save requests, Tax ID normalization/validation/CRUD, PO rate estimation strictly
/// from server-supplied rates, Purchase Order create/void workflows, invoice/Stripe URL resolution,
/// and all 5 Step 24 Activity Log sentences verbatim against media/js/newsblur/reader/reader_team.js.
@MainActor final class TeamBillingInvoicesTests: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: String]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, done: done))
        }

        func last(_ path: String) -> Sent? { sent.last { $0.path == path } }
    }

    private func sampleOverviewJSON() -> [String: Any] {
        [
            "code": 1,
            "profile": [
                "company_name": "Harbor Dispatch LLC",
                "billing_email": "ap@harbor.example",
                "billing_address": "123 Market St\nSan Francisco, CA 94105",
                "po_number": "PO-2026-42",
                "billing_method": "invoice",
                "net_days": 45,
                "notes": "Vendor #8812",
                "can_edit": true,
                "has_stripe_subscription": true,
                "net_days_choices": [15, 30, 45, 60],
                "billing_months_choices": [1, 3, 6, 12],
            ],
            "tax_ids": [[
                "id": 11,
                "tax_type": "eu_vat",
                "label": "EU VAT",
                "value": "DE123456789",
                "verification_status": "verified",
                "stripe_synced": true,
                "created_at": 1765001000,
            ]],
            "tax_id_types": [
                ["type": "eu_vat", "label": "EU VAT", "placeholder": "DE123456789"],
                ["type": "us_ein", "label": "US EIN", "placeholder": "12-3456789"],
                ["type": "other", "label": "Other Tax ID", "placeholder": "Tax registration number"],
            ],
            "purchase_orders": [[
                "id": 7,
                "invoice_number": "NB-PO-4-0001",
                "po_number": "PO-2026-42",
                "status": "issued",
                "amount_cents": 123600,
                "currency": "usd",
                "seat_count": 10,
                "billing_months": 12,
                "net_days": 45,
                "due_date": "2027-01-31",
                "period_start": "2026-12-17",
                "period_end": "2027-12-12",
                "company_name": "Harbor Dispatch LLC",
                "billing_email": "ap@harbor.example",
                "billing_address": "123 Market St",
                "tax_ids": [
                    ["tax_type": "eu_vat", "label": "EU VAT", "value": "DE123456789"],
                ],
                "notes": "Annual enterprise PO",
                "stripe_invoice_id": "in_123456",
                "stripe_hosted_url": "https://invoice.stripe.com/i/acct_1/live_abc",
                "printable_url": "/team/billing/po/7/invoice/?team_id=4",
                "created_by": "maya",
                "created_at": 1765001500,
                "paid_at": NSNull(),
            ]],
            "receipts": [[
                "payment_id": 34627,
                "invoice_number": "NB-00034627",
                "date": 1764000000,
                "charged_cents": 5500,
                "refunded": false,
                "printable_url": "/profile/invoice/34627/",
            ]],
            "rates": [
                "plan": "team",
                "base_cents": 4900,
                "teammate_cents": 600,
                "currency": "usd",
                "active_seats": 4,
                "seat_limit": 10,
            ],
        ]
    }

    // MARK: - Overview JSON Parsing & Team Switch Safety

    func test_overviewParsingAndStaleTeamResponseIsolation() throws {
        let requests = Requests()
        let model = TeamBillingInvoicesModel(requests: requests)

        model.load(teamId: 4)
        let firstReq = try XCTUnwrap(requests.last("/team/billing/invoices"))
        XCTAssertEqual(firstReq.method, "GET")
        XCTAssertEqual(firstReq.parameters, ["team_id": "4"])
        XCTAssertTrue(model.loading)

        firstReq.done(sampleOverviewJSON())
        XCTAssertFalse(model.loading)
        XCTAssertTrue(model.loaded)
        XCTAssertNil(model.loadError)

        let profile = try XCTUnwrap(model.profile)
        XCTAssertEqual(profile.companyName, "Harbor Dispatch LLC")
        XCTAssertEqual(profile.billingEmail, "ap@harbor.example")
        XCTAssertEqual(profile.billingAddress, "123 Market St\nSan Francisco, CA 94105")
        XCTAssertEqual(profile.poNumber, "PO-2026-42")
        XCTAssertEqual(profile.billingMethod, .invoice)
        XCTAssertEqual(profile.netDays, 45)
        XCTAssertEqual(profile.notes, "Vendor #8812")
        XCTAssertTrue(profile.canEdit)
        XCTAssertTrue(profile.hasStripeSubscription)
        XCTAssertEqual(profile.netDaysChoices, [15, 30, 45, 60])
        XCTAssertEqual(profile.billingMonthsChoices, [1, 3, 6, 12])

        XCTAssertEqual(model.taxIds.count, 1)
        XCTAssertEqual(model.taxIds[0].taxType, "eu_vat")
        XCTAssertEqual(model.taxIds[0].value, "DE123456789")
        XCTAssertEqual(model.taxIds[0].verificationStatus, "verified")
        XCTAssertTrue(model.taxIds[0].stripeSynced)

        XCTAssertEqual(model.taxIdTypes.map(\.type), ["eu_vat", "us_ein", "other"])

        XCTAssertEqual(model.purchaseOrders.count, 1)
        let po = model.purchaseOrders[0]
        XCTAssertEqual(po.invoiceNumber, "NB-PO-4-0001")
        XCTAssertEqual(po.status, .issued)
        XCTAssertEqual(po.amountCents, 123600)
        XCTAssertEqual(po.seatCount, 10)
        XCTAssertEqual(po.billingMonths, 12)
        XCTAssertEqual(po.netDays, 45)
        XCTAssertEqual(po.dueDate, "2027-01-31")
        XCTAssertEqual(po.taxIds.first?.value, "DE123456789")
        XCTAssertEqual(po.createdBy, "maya")
        XCTAssertNil(po.paidAt)

        XCTAssertEqual(model.receipts.count, 1)
        XCTAssertEqual(model.receipts[0].paymentId, 34627)
        XCTAssertEqual(model.receipts[0].invoiceNumber, "NB-00034627")
        XCTAssertEqual(model.receipts[0].chargedCents, 5500)
        XCTAssertFalse(model.receipts[0].refunded)
        XCTAssertEqual(model.receipts[0].printableUrl, "/profile/invoice/34627/")

        let rates = try XCTUnwrap(model.rates)
        XCTAssertEqual(rates.plan, "team")
        XCTAssertEqual(rates.baseCents, 4900)
        XCTAssertEqual(rates.teammateCents, 600)
        XCTAssertEqual(rates.currency, "usd")
        XCTAssertEqual(rates.activeSeats, 4)
        XCTAssertEqual(rates.seatLimit, 10)

        // Switching to another team resets state and ignores late responses from the previous team.
        model.load(teamId: 99)
        XCTAssertNil(model.profile)
        XCTAssertTrue(model.taxIds.isEmpty)
        XCTAssertTrue(model.purchaseOrders.isEmpty)
        XCTAssertFalse(model.loaded)
        firstReq.done(sampleOverviewJSON())
        XCTAssertNil(model.profile, "Stale response from previous team must be ignored")
    }

    // MARK: - Billing Profile Validation & Save

    func test_profileValidationRequestEncodingAndSave() throws {
        // Blank billing email is allowed (clears email), invalid email is rejected, invalid net_days rejected.
        XCTAssertNil(TeamBillingInvoicesRules.validateProfile(
            TeamBillingProfileDraft(companyName: "Acme Corp", billingEmail: "", billingMethod: .card, netDays: 30)
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateProfile(
            TeamBillingProfileDraft(billingEmail: "not-an-email", netDays: 30)
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateProfile(
            TeamBillingProfileDraft(billingEmail: "ap@acme.example", netDays: 99)
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateProfile(
            TeamBillingProfileDraft(companyName: String(repeating: "a", count: 201), netDays: 30)
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateProfile(
            TeamBillingProfileDraft(poNumber: String(repeating: "p", count: 81), netDays: 30)
        ))

        let draft = TeamBillingProfileDraft(
            companyName: "  Acme   Media, Inc. ",
            billingEmail: "  ap@acme.example ",
            billingAddress: " 123 Main St\nNYC ",
            poNumber: "  PO   2026-99 ",
            billingMethod: .invoice,
            netDays: 60,
            notes: " Send PDF "
        )
        let req = TeamBillingInvoicesRules.saveProfileRequest(teamId: 4, draft: draft)
        XCTAssertEqual(req.path, "/team/billing/profile")
        XCTAssertEqual(req.parameters, [
            "team_id": "4",
            "company_name": "Acme Media, Inc.",
            "billing_email": "ap@acme.example",
            "billing_address": "123 Main St\nNYC",
            "po_number": "PO 2026-99",
            "billing_method": "invoice",
            "net_days": "60",
            "notes": "Send PDF",
        ])

        let requests = Requests()
        let model = TeamBillingInvoicesModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/billing/invoices")).done(sampleOverviewJSON())

        var saveResult: (TeamBillingProfile?, Bool, String?) = (nil, false, nil)
        model.saveProfile(draft) { profile, synced, err in
            saveResult = (profile, synced, err)
        }
        let postReq = try XCTUnwrap(requests.last("/team/billing/profile"))
        XCTAssertEqual(postReq.method, "POST")
        XCTAssertEqual(postReq.parameters["billing_method"], "invoice")
        XCTAssertEqual(postReq.parameters["net_days"], "60")

        postReq.done([
            "code": 1,
            "stripe_synced": true,
            "profile": [
                "company_name": "Acme Media, Inc.",
                "billing_email": "ap@acme.example",
                "billing_address": "123 Main St\nNYC",
                "po_number": "PO 2026-99",
                "billing_method": "invoice",
                "net_days": 60,
                "notes": "Send PDF",
                "can_edit": true,
                "has_stripe_subscription": true,
                "net_days_choices": [15, 30, 45, 60],
                "billing_months_choices": [1, 3, 6, 12],
            ],
        ])
        XCTAssertEqual(saveResult.0?.companyName, "Acme Media, Inc.")
        XCTAssertTrue(saveResult.1)
        XCTAssertNil(saveResult.2)
        XCTAssertEqual(model.profile?.netDays, 60)
        XCTAssertEqual(model.lastProfileStripeSynced, true)

        // Server refusal surfaces message and keeps previous profile intact.
        model.saveProfile(draft)
        try XCTUnwrap(requests.last("/team/billing/profile")).done([
            "code": -1,
            "reason": "team_inactive",
            "message": "This team's plan has ended.",
        ])
        XCTAssertEqual(model.profileError, "This team's plan has ended.")
        XCTAssertEqual(model.profile?.companyName, "Acme Media, Inc.")
    }

    // MARK: - Tax IDs Validation, Normalization & CRUD

    func test_taxIDValidationNormalizationAndCRUD() throws {
        // Normalization collapses whitespace and uppercases to match apps/team/billing_invoices.py.
        XCTAssertEqual(TeamBillingInvoicesRules.normalizeTaxIDValue("  che-123.456.789   mwst "), "CHE-123.456.789 MWST")

        // Valid international Tax ID formats.
        XCTAssertNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "de123456789"))
        XCTAssertNil(TeamBillingInvoicesRules.validateTaxID(taxType: "us_ein", value: "12-3456789"))
        XCTAssertNil(TeamBillingInvoicesRules.validateTaxID(taxType: "ch_vat", value: "CHE-123.456.789 MWST"))
        XCTAssertNil(TeamBillingInvoicesRules.validateTaxID(taxType: "br_cnpj", value: "01.234.456/5432-10"))

        // Rejected invalid types, values, duplicates, and >10 limit.
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "mars_vat", value: "MR12345"))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "  "))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "DE"))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "-DE12345"))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "DE12345-"))
        XCTAssertNotNil(TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "DE123$456"))

        let existing = [TeamTaxID(id: 11, taxType: "eu_vat", label: "EU VAT", value: "DE123456789")]
        XCTAssertNotNil(
            TeamBillingInvoicesRules.validateTaxID(taxType: "eu_vat", value: "de123456789", existing: existing),
            "Duplicate Tax ID (case-insensitive) should be rejected"
        )
        let tenTaxIds = (1...10).map { TeamTaxID(id: $0, taxType: "other", label: "Other Tax ID", value: "TAX-\($0)00") }
        XCTAssertNotNil(
            TeamBillingInvoicesRules.validateTaxID(taxType: "us_ein", value: "12-3456789", existing: tenTaxIds),
            "11th Tax ID should be rejected"
        )

        // End-to-end add & delete through TeamBillingInvoicesModel.
        let requests = Requests()
        let model = TeamBillingInvoicesModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/billing/invoices")).done(sampleOverviewJSON())

        model.addTaxID(taxType: "us_ein", value: " 12-3456789 ")
        let addReq = try XCTUnwrap(requests.last("/team/billing/tax_ids/add"))
        XCTAssertEqual(addReq.method, "POST")
        XCTAssertEqual(addReq.parameters, ["team_id": "4", "tax_type": "us_ein", "value": "12-3456789"])

        let addedJSON: [String: Any] = [
            "id": 12,
            "tax_type": "us_ein",
            "label": "US EIN",
            "value": "12-3456789",
            "verification_status": "pending",
            "stripe_synced": true,
            "created_at": 1765002000,
        ]
        addReq.done([
            "code": 1,
            "tax_id": addedJSON,
            "tax_ids": [
                ["id": 11, "tax_type": "eu_vat", "label": "EU VAT", "value": "DE123456789", "verification_status": "verified", "stripe_synced": true],
                addedJSON,
            ],
        ])
        XCTAssertEqual(model.taxIds.count, 2)
        XCTAssertEqual(model.taxIds[1].id, 12)
        XCTAssertEqual(model.taxIds[1].label, "US EIN")

        model.deleteTaxID(taxId: 12)
        let delReq = try XCTUnwrap(requests.last("/team/billing/tax_ids/delete"))
        XCTAssertEqual(delReq.method, "POST")
        XCTAssertEqual(delReq.parameters, ["team_id": "4", "tax_id": "12"])
        delReq.done([
            "code": 1,
            "tax_ids": [
                ["id": 11, "tax_type": "eu_vat", "label": "EU VAT", "value": "DE123456789", "verification_status": "verified", "stripe_synced": true],
            ],
        ])
        XCTAssertEqual(model.taxIds.map(\.id), [11])
    }

    // MARK: - PO Rate Estimation (Strictly Server-Supplied Rates)

    func test_poEstimateDerivesStrictlyFromServerRates() throws {
        // Without server-supplied rates, never fabricate a hardcoded price.
        XCTAssertNil(TeamBillingInvoicesRules.estimatePO(rates: nil, seatCount: 10, billingMonths: 12))

        // Standard team rate: base 4900 + (10 - 1) * 600 = 10300/mo * 12 = 123600 cents.
        let teamRates = TeamBillingInvoiceRates(plan: "team", baseCents: 4900, teammateCents: 600, currency: "usd", activeSeats: 4, seatLimit: 10)
        let est10 = try XCTUnwrap(TeamBillingInvoicesRules.estimatePO(rates: teamRates, seatCount: 10, billingMonths: 12))
        XCTAssertEqual(est10.seatCount, 10)
        XCTAssertEqual(est10.extraSeats, 9)
        XCTAssertEqual(est10.monthlyCents, 10300)
        XCTAssertEqual(est10.totalCents, 123600)
        XCTAssertEqual(TeamMoney.text(est10.totalCents, currency: est10.currency), "$1,236")

        // Single seat pays base only (extraSeats == 0).
        let est1 = try XCTUnwrap(TeamBillingInvoicesRules.estimatePO(rates: teamRates, seatCount: 1, billingMonths: 3))
        XCTAssertEqual(est1.extraSeats, 0)
        XCTAssertEqual(est1.monthlyCents, 4900)
        XCTAssertEqual(est1.totalCents, 14700)

        // Custom / arbitrary server rates (proving no hardcoded $49/$6 or $79/$9 constants exist).
        let customRates = TeamBillingInvoiceRates(plan: "team_enterprise", baseCents: 11250, teammateCents: 1375, currency: "eur", activeSeats: 3, seatLimit: 5)
        let customEst = try XCTUnwrap(TeamBillingInvoicesRules.estimatePO(rates: customRates, seatCount: 5, billingMonths: 6))
        XCTAssertEqual(customEst.monthlyCents, 11250 + 4 * 1375)
        XCTAssertEqual(customEst.totalCents, (11250 + 4 * 1375) * 6)
        XCTAssertEqual(customEst.currency, "eur")

        // Comped ($0) team calculates cleanly to 0 cents.
        let compRates = TeamBillingInvoiceRates(plan: "team", baseCents: 0, teammateCents: 0, currency: "usd")
        let compEst = try XCTUnwrap(TeamBillingInvoicesRules.estimatePO(rates: compRates, seatCount: 25, billingMonths: 12))
        XCTAssertEqual(compEst.totalCents, 0)

        // Zero or negative seatCount / billingMonths clamp safely to 1.
        let clamped = try XCTUnwrap(TeamBillingInvoicesRules.estimatePO(rates: teamRates, seatCount: 0, billingMonths: -3))
        XCTAssertEqual(clamped.seatCount, 1)
        XCTAssertEqual(clamped.billingMonths, 1)
        XCTAssertEqual(clamped.totalCents, 4900)
    }

    // MARK: - Purchase Order Validation, Create & Void

    func test_purchaseOrderValidationCreateVoidAndStatusRules() throws {
        // Validation checks.
        XCTAssertNotNil(TeamBillingInvoicesRules.validatePurchaseOrder(
            TeamPurchaseOrderDraft(seatCount: 10, billingMonths: 12, netDays: 30, companyName: "  ", billingEmail: "ap@acme.example")
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validatePurchaseOrder(
            TeamPurchaseOrderDraft(seatCount: 10, billingMonths: 12, netDays: 30, companyName: "Acme Corp", billingEmail: "bad-email")
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validatePurchaseOrder(
            TeamPurchaseOrderDraft(seatCount: 0, billingMonths: 12, netDays: 30, companyName: "Acme Corp", billingEmail: "ap@acme.example")
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validatePurchaseOrder(
            TeamPurchaseOrderDraft(seatCount: 5, billingMonths: 2, netDays: 30, companyName: "Acme Corp", billingEmail: "ap@acme.example")
        ))
        XCTAssertNotNil(TeamBillingInvoicesRules.validatePurchaseOrder(
            TeamPurchaseOrderDraft(seatCount: 5, billingMonths: 12, netDays: 90, companyName: "Acme Corp", billingEmail: "ap@acme.example")
        ))

        // Voidability rules by status.
        XCTAssertTrue(TeamPurchaseOrderStatus.requested.canVoid)
        XCTAssertTrue(TeamPurchaseOrderStatus.issued.canVoid)
        XCTAssertFalse(TeamPurchaseOrderStatus.paid.canVoid)
        XCTAssertFalse(TeamPurchaseOrderStatus.void.canVoid)

        // Request encoding & model flow.
        let draft = TeamPurchaseOrderDraft(
            poNumber: "PO-2027-01",
            seatCount: 15,
            billingMonths: 12,
            netDays: 30,
            companyName: "Harbor Dispatch LLC",
            billingEmail: "ap@harbor.example",
            billingAddress: "123 Market St",
            notes: "Annual renewal"
        )
        let createReqDef = TeamBillingInvoicesRules.createPurchaseOrderRequest(teamId: 4, draft: draft)
        XCTAssertEqual(createReqDef.path, "/team/billing/po/create")
        XCTAssertEqual(createReqDef.parameters, [
            "team_id": "4",
            "po_number": "PO-2027-01",
            "seat_count": "15",
            "billing_months": "12",
            "net_days": "30",
            "notes": "Annual renewal",
            "company_name": "Harbor Dispatch LLC",
            "billing_email": "ap@harbor.example",
            "billing_address": "123 Market St",
        ])

        let requests = Requests()
        let model = TeamBillingInvoicesModel(requests: requests)
        model.load(teamId: 4)
        try XCTUnwrap(requests.last("/team/billing/invoices")).done(sampleOverviewJSON())

        model.createPurchaseOrder(draft)
        let postCreate = try XCTUnwrap(requests.last("/team/billing/po/create"))
        XCTAssertEqual(postCreate.method, "POST")
        XCTAssertEqual(postCreate.parameters["seat_count"], "15")
        XCTAssertEqual(postCreate.parameters["billing_months"], "12")

        let newPOJSON: [String: Any] = [
            "id": 8,
            "invoice_number": "NB-PO-4-0002",
            "po_number": "PO-2027-01",
            "status": "requested",
            "amount_cents": 159600,
            "currency": "usd",
            "seat_count": 15,
            "billing_months": 12,
            "net_days": 30,
            "due_date": "2027-01-16",
            "company_name": "Harbor Dispatch LLC",
            "billing_email": "ap@harbor.example",
            "printable_url": "/team/billing/po/8/invoice/?team_id=4",
        ]
        postCreate.done([
            "code": 1,
            "purchase_order": newPOJSON,
            "purchase_orders": [newPOJSON],
            "profile": [
                "company_name": "Harbor Dispatch LLC",
                "billing_email": "ap@harbor.example",
                "billing_address": "123 Market St",
                "po_number": "PO-2027-01",
                "billing_method": "invoice",
                "net_days": 30,
                "notes": "Annual renewal",
                "can_edit": true,
                "has_stripe_subscription": false,
                "net_days_choices": [15, 30, 45, 60],
                "billing_months_choices": [1, 3, 6, 12],
            ],
        ])
        XCTAssertEqual(model.lastCreatedPO?.invoiceNumber, "NB-PO-4-0002")
        XCTAssertEqual(model.purchaseOrders.count, 1)
        XCTAssertEqual(model.profile?.poNumber, "PO-2027-01")

        // Void purchase order.
        model.voidPurchaseOrder(poId: 8)
        let voidReq = try XCTUnwrap(requests.last("/team/billing/po/void"))
        XCTAssertEqual(voidReq.method, "POST")
        XCTAssertEqual(voidReq.parameters, ["team_id": "4", "po_id": "8"])
        var voidedPO = newPOJSON
        voidedPO["status"] = "void"
        voidReq.done(["code": 1, "purchase_orders": [voidedPO]])
        XCTAssertEqual(model.purchaseOrders.first?.status, .void)
        XCTAssertFalse(model.purchaseOrders.first?.status.canVoid ?? true)
    }

    // MARK: - Invoice & Stripe URL Resolution

    func test_invoiceAndStripeURLResolution() {
        // Relative printable URLs resolve cleanly with or without trailing slash on base URL.
        XCTAssertEqual(
            TeamBillingInvoicesRules.resolveInvoiceURL("/team/billing/po/7/invoice/?team_id=4", baseURL: "https://newsblur.com/")?.absoluteString,
            "https://newsblur.com/team/billing/po/7/invoice/?team_id=4"
        )
        XCTAssertEqual(
            TeamBillingInvoicesRules.resolveInvoiceURL("/profile/invoice/34627/", baseURL: "https://newsblur.com")?.absoluteString,
            "https://newsblur.com/profile/invoice/34627/"
        )
        // Absolute Stripe hosted invoice URL passes through untouched even without baseURL.
        XCTAssertEqual(
            TeamBillingInvoicesRules.resolveInvoiceURL("https://invoice.stripe.com/i/acct_1/live_abc", baseURL: nil)?.absoluteString,
            "https://invoice.stripe.com/i/acct_1/live_abc"
        )

        // Helper wrappers for PO and Receipt.
        let po = TeamPurchaseOrder(
            id: 7,
            invoiceNumber: "NB-PO-4-0001",
            stripeHostedUrl: "https://invoice.stripe.com/i/acct_1/live_abc",
            printableUrl: "/team/billing/po/7/invoice/?team_id=4"
        )
        XCTAssertEqual(
            TeamBillingInvoicesRules.poPrintableURL(po: po, baseURL: "https://newsblur.com")?.absoluteString,
            "https://newsblur.com/team/billing/po/7/invoice/?team_id=4"
        )
        XCTAssertEqual(
            TeamBillingInvoicesRules.poStripeHostedURL(po: po)?.absoluteString,
            "https://invoice.stripe.com/i/acct_1/live_abc"
        )
        let receipt = TeamBillingReceipt(paymentId: 34627, invoiceNumber: "NB-00034627", printableUrl: "/profile/invoice/34627/")
        XCTAssertEqual(
            TeamBillingInvoicesRules.receiptPrintableURL(receipt: receipt, baseURL: "https://newsblur.com/")?.absoluteString,
            "https://newsblur.com/profile/invoice/34627/"
        )

        // Dangerous schemes, blank URLs, and missing baseURL for relative paths return nil.
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("   ", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("javascript:alert(1)", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("file:///etc/passwd", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("data:text/html,hi", baseURL: "https://newsblur.com"))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("/profile/invoice/34627/", baseURL: nil))
        XCTAssertNil(TeamBillingInvoicesRules.resolveInvoiceURL("/profile/invoice/34627/", baseURL: ""))

        // ISO date formatting uses UTC calendar cleanly without day shift.
        XCTAssertEqual(TeamBillingInvoicesRules.formatISODate("2027-01-31"), "January 31, 2027")
        XCTAssertNil(TeamBillingInvoicesRules.formatISODate(nil))
        XCTAssertNil(TeamBillingInvoicesRules.formatISODate("bad-date"))
    }

    // MARK: - Activity Log Sentences (All 5 Step 24 Actions, Verbatim Match with Web)

    func test_allFiveStep24ActivityLogActionsReadAsExpectedSentences() {
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
            let entry = TeamActivityEntry(json: [
                "id": 1,
                "action": action,
                "actor": actor as Any,
                "actor_id": 23,
                "details": details,
                "date": "2026-12-17 12:00:00.000000",
            ])!
            return TeamActivityLog.sentence(entry, members: [], viewerRole: "member").text
        }

        let fallback = say("unknown_action_xyz", [:])

        let cases: [(String, [String: Any], String)] = [
            ("billing_profile_changed", ["method": "invoice"], "maya updated team invoice & PO billing settings"),
            ("billing_profile_changed", ["method": "card"], "maya updated team billing & invoice details"),
            ("billing_profile_changed", [:], "maya updated team billing & invoice details"),
            ("tax_id_added", ["label": "EU VAT"], "maya added a EU VAT Tax ID for team invoices"),
            ("tax_id_added", [:], "maya added a Tax ID for team invoices"),
            ("tax_id_removed", ["label": "US EIN"], "maya removed a US EIN Tax ID"),
            ("tax_id_removed", [:], "maya removed a Tax ID"),
            ("purchase_order_created", ["invoice_number": "NB-PO-4-0001"], "maya created purchase order invoice NB-PO-4-0001"),
            ("purchase_order_created", [:], "maya created a purchase order invoice"),
            ("purchase_order_voided", ["invoice_number": "NB-PO-4-0001"], "maya voided purchase order invoice NB-PO-4-0001"),
            ("purchase_order_voided", [:], "maya voided a purchase order invoice"),
        ]

        for (action, details, expected) in cases {
            let sentence = say(action, details)
            XCTAssertNotEqual(sentence, fallback, "\(action) fell back to generic sentence")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
            XCTAssertEqual(sentence, expected, action)
        }
    }
}
