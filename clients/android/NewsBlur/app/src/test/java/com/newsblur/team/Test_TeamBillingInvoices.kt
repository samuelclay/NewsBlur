package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

/**
 * Test_TeamBillingInvoices.kt: unit tests for Step 24 (More billing — Pay by invoice / Purchase
 * Orders & Tax IDs on invoices, Section 18) Android models, defensive Gson parsers, validation &
 * server-rate PO estimate math (TeamBillingInvoicesRules), printable URL resolution, request
 * builders (TeamBillingInvoicesRequests), typed API service (TeamBillingInvoicesService), flat-team
 * access, and all 5 Step 24 activity sentences verbatim against web reader_team.js.
 *
 * Ways it can fail:
 * - Overview parser drops frozen PO Tax IDs, overflows Int cents, or crashes when optional keys/rates are null
 * - PO estimate hardcodes dollar amounts when server rates are absent or miscomputes `(base + (seats - 1) * teammate) * months`
 * - Tax ID validator accepts invalid formats/duplicates/>10 entries or fails to normalize whitespace/case
 * - PO create request auto-retries (generating duplicate POs) or mishandles optional company/email/address overrides
 * - Printable URL resolver fails to resolve relative server paths or allows `javascript:` / protocol-relative URLs
 * - Flat-team access blocks non-owner members or non-Enterprise teams from viewing/editing billing invoices
 * - Any of the 5 Step 24 activity sentences diverges from web reader_team.js lines 1587-1616
 */
class Test_TeamBillingInvoices {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 500L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-17 18:45:00",
        )

    @Test
    fun test_overviewParsingAndDefensiveFallbacks() {
        val overview =
            TeamBillingInvoicesOverview.from(
                json(
                    """{"code":1,
                      "profile":{
                        "company_name":"Harbor News LLC",
                        "billing_email":"ap@harbor.news",
                        "billing_address":"100 Harbor Way\nSeattle, WA 98101",
                        "po_number":"PO-2026-009",
                        "billing_method":"invoice",
                        "net_days":45,
                        "notes":"Send PDF copy to finance",
                        "can_edit":true,
                        "has_stripe_subscription":true,
                        "net_days_choices":[15,30,45,60],
                        "billing_months_choices":[1,3,6,12]
                      },
                      "tax_ids":[
                        {"id":1,"tax_type":"eu_vat","label":"EU VAT","value":"DE123456789",
                         "verification_status":"verified","stripe_synced":true,"created_at":1790000000},
                        {"id":2,"tax_type":"us_ein","label":"US EIN","value":"12-3456789",
                         "verification_status":"pending","stripe_synced":false,"created_at":1790000100}
                      ],
                      "tax_id_types":[
                        {"type":"eu_vat","label":"EU VAT","placeholder":"DE123456789"},
                        {"type":"us_ein","label":"US EIN","placeholder":"12-3456789"}
                      ],
                      "purchase_orders":[
                        {"id":12,"invoice_number":"NB-PO-4-0001","po_number":"PO-2026-009","status":"issued",
                         "amount_cents":3000000000,"currency":"usd","seat_count":10,"billing_months":12,"net_days":45,
                         "due_date":"2027-01-31","period_start":"2026-12-17","period_end":"2027-12-12",
                         "company_name":"Harbor News LLC","billing_email":"ap@harbor.news",
                         "billing_address":"100 Harbor Way","notes":"Annual renewal",
                         "tax_ids":[{"tax_type":"eu_vat","label":"EU VAT","value":"DE123456789"}],
                         "stripe_invoice_id":"in_123","stripe_hosted_url":"https://invoice.stripe.com/i/acct_1/inv_123",
                         "printable_url":"/team/billing/po/12/invoice?team_id=4",
                         "created_by":"maya","created_at":1790000200,"paid_at":null},
                        {"id":13,"invoice_number":"NB-PO-4-0002","po_number":"","status":"paid",
                         "amount_cents":58800,"currency":"usd","seat_count":1,"billing_months":12,"net_days":30,
                         "printable_url":"/team/billing/po/13/invoice?team_id=4","paid_at":1790000900}
                      ],
                      "receipts":[
                        {"payment_id":34627,"invoice_number":"NB-00034627","date":1789000000,
                         "charged_cents":7300,"refunded":false,"printable_url":"/profile/invoice/34627/"},
                        {"payment_id":34628,"invoice_number":"NB-00034628","date":1789500000,
                         "charged_cents":4900,"refunded":true,"printable_url":"/profile/invoice/34628/"}
                      ],
                      "rates":{"plan":"team_enterprise","base_cents":7900,"teammate_cents":900,
                               "currency":"usd","active_seats":4,"seat_limit":10}
                    }""",
                ),
            )
        assertNotNull(overview)
        val data = overview!!
        assertEquals("Harbor News LLC", data.profile.companyName)
        assertEquals("ap@harbor.news", data.profile.billingEmail)
        assertEquals("PO-2026-009", data.profile.poNumber)
        assertTrue(data.profile.isInvoiceMode)
        assertEquals(45, data.profile.netDays)
        assertTrue(data.profile.canEdit)
        assertTrue(data.profile.hasStripeSubscription)

        assertEquals(2, data.taxIds.size)
        assertEquals("DE123456789", data.taxIds[0].value)
        assertTrue(data.taxIds[0].stripeSynced)
        assertEquals("verified", data.taxIds[0].verificationStatus)
        assertEquals(2, data.taxIdTypes.size)

        assertEquals(2, data.purchaseOrders.size)
        val po1 = data.purchaseOrders[0]
        assertEquals("NB-PO-4-0001", po1.invoiceNumber)
        assertEquals(3000000000L, po1.amountCents)
        assertTrue("Issued PO can be voided", po1.canVoid)
        assertEquals(1, po1.taxIds.size)
        assertEquals("DE123456789", po1.taxIds.single().value)
        assertEquals("https://invoice.stripe.com/i/acct_1/inv_123", po1.stripeHostedUrl)
        assertEquals("/team/billing/po/12/invoice?team_id=4", po1.printableUrl)

        val po2 = data.purchaseOrders[1]
        assertFalse("Paid PO must not be voidable", po2.canVoid)
        assertFalse("Void PO must not be voidable", po2.copy(status = TeamBillingInvoicesRules.PO_STATUS_VOID).canVoid)
        assertTrue("Requested PO can be voided", po2.copy(status = TeamBillingInvoicesRules.PO_STATUS_REQUESTED).canVoid)

        assertEquals(2, data.receipts.size)
        assertEquals("NB-00034627", data.receipts[0].invoiceNumber)
        assertFalse(data.receipts[0].refunded)
        assertTrue(data.receipts[1].refunded)

        assertNotNull(data.rates)
        assertEquals(7900L, data.rates!!.baseCents)
        assertEquals(900L, data.rates!!.teammateCents)
        assertEquals(10, data.rates!!.defaultPoSeats)

        // Defensive fallbacks: missing rates -> null, unknown method -> card, missing tax_id_types -> defaults.
        val sparse =
            TeamBillingInvoicesOverview.from(
                json("""{"code":1,"profile":{"billing_method":"wire","net_days":999},"tax_ids":[],"purchase_orders":[],"receipts":[]}"""),
            )
        assertNotNull(sparse)
        assertEquals(TeamBillingInvoicesRules.METHOD_CARD, sparse!!.profile.billingMethod)
        assertEquals(15, sparse.profile.netDays)
        assertNull("Missing rates must stay null (never invent prices)", sparse.rates)
        assertEquals(TeamBillingInvoicesRules.DEFAULT_TAX_ID_TYPES.size, sparse.taxIdTypes.size)
        assertNull(TeamBillingInvoicesOverview.from(json("""{"code":1}""")))
    }

    @Test
    fun test_poEstimateUsesServerRatesOnlyAndHandlesLargeCounts() {
        // Null rates must return null — never hardcode prices.
        assertNull(TeamBillingInvoicesRules.estimatePurchaseOrder(null, seatCount = 5, billingMonths = 12))

        val teamRates =
            TeamBillingInvoiceRates(
                plan = "team",
                baseCents = 4900L,
                teammateCents = 600L,
                currency = "usd",
                activeSeats = 3,
                seatLimit = 5,
            )
        // 1 seat: base only, 0 extra seats.
        val singleSeat = TeamBillingInvoicesRules.estimatePurchaseOrder(teamRates, seatCount = 1, billingMonths = 6)
        assertNotNull(singleSeat)
        assertEquals(1, singleSeat!!.seats)
        assertEquals(0, singleSeat.extraSeats)
        assertEquals(4900L, singleSeat.monthlyCents)
        assertEquals(29400L, singleSeat.totalCents)

        // 5 seats x 12 months: (4900 + 4 * 600) * 12 = 7300 * 12 = 87600 ($876).
        val fiveSeats = TeamBillingInvoicesRules.estimatePurchaseOrder(teamRates, seatCount = 5, billingMonths = 12)
        assertNotNull(fiveSeats)
        assertEquals(7300L, fiveSeats!!.monthlyCents)
        assertEquals(87600L, fiveSeats.totalCents)
        assertEquals("$876", TeamMoney.text(fiveSeats.totalCents, fiveSeats.currency, Locale.US))

        // Enterprise rates + huge seat count does not overflow Int.
        val enterpriseRates =
            TeamBillingInvoiceRates(
                plan = "team_enterprise",
                baseCents = 7900L,
                teammateCents = 900L,
                currency = "usd",
                activeSeats = 2,
                seatLimit = null,
            )
        assertEquals(2, enterpriseRates.defaultPoSeats)
        val huge = TeamBillingInvoicesRules.estimatePurchaseOrder(enterpriseRates, seatCount = 500_000, billingMonths = 12)
        assertNotNull(huge)
        val expectedMonthly = 7900L + 499_999L * 900L
        assertEquals(expectedMonthly, huge!!.monthlyCents)
        assertEquals(expectedMonthly * 12L, huge.totalCents)
    }

    @Test
    fun test_validationRulesForProfileTaxIdsAndPurchaseOrders() {
        // Profile validation.
        assertTrue(
            TeamBillingInvoicesRules.validateBillingProfile(
                TeamBillingProfileDraft(
                    companyName = "Harbor News",
                    billingEmail = "",
                    billingMethod = "card",
                    netDays = 30,
                ),
            ).ok,
        )
        assertTrue(
            TeamBillingInvoicesRules.validateBillingProfile(
                TeamBillingProfileDraft(
                    billingEmail = "ap@harbor.news",
                    billingMethod = "invoice",
                    netDays = 60,
                ),
            ).ok,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_EMAIL,
            TeamBillingInvoicesRules.validateBillingProfile(TeamBillingProfileDraft(billingEmail = "not-an-email")).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_METHOD,
            TeamBillingInvoicesRules.validateBillingProfile(TeamBillingProfileDraft(billingMethod = "crypto")).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_NET_DAYS,
            TeamBillingInvoicesRules.validateBillingProfile(TeamBillingProfileDraft(netDays = 90)).error,
        )

        // Tax ID validation & normalization.
        assertEquals("CHE-123.456.789 MWST", TeamBillingInvoicesRules.normalizeTaxValue("  che-123.456.789   mwst "))
        assertTrue(TeamBillingInvoicesRules.validateTaxId("eu_vat", "de123456789").ok)
        assertTrue(TeamBillingInvoicesRules.validateTaxId("br_cnpj", "01.234.456/5432-10").ok)
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_TAX_TYPE,
            TeamBillingInvoicesRules.validateTaxId("unknown_type", "123456").error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_TAX_VALUE,
            TeamBillingInvoicesRules.validateTaxId("eu_vat", "AB").error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_TAX_VALUE,
            TeamBillingInvoicesRules.validateTaxId("eu_vat", "-DE123456").error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_TAX_VALUE,
            TeamBillingInvoicesRules.validateTaxId("eu_vat", "DE123$567").error,
        )
        val existingOne = listOf(TeamTaxId(id = 1L, taxType = "eu_vat", label = "EU VAT", value = "DE123456789"))
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.DUPLICATE_TAX_ID,
            TeamBillingInvoicesRules.validateTaxId("eu_vat", " de123456789 ", existing = existingOne).error,
        )
        val existingTen = (1..10).map { i -> TeamTaxId(id = i.toLong(), taxType = "us_ein", value = "12-34567$i") }
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.TOO_MANY_TAX_IDS,
            TeamBillingInvoicesRules.validateTaxId("eu_vat", "DE999999999", existing = existingTen).error,
        )

        // Purchase Order validation (including fallback to saved profile).
        val savedProfile = TeamBillingProfile(companyName = "Harbor News", billingEmail = "ap@harbor.news")
        assertTrue(
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 30),
                profileFallback = savedProfile,
            ).ok,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.COMPANY_NAME_REQUIRED,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 30, billingEmail = "ap@harbor.news"),
                profileFallback = TeamBillingProfile(),
            ).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.BILLING_EMAIL_REQUIRED,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 30, companyName = "Harbor News"),
                profileFallback = TeamBillingProfile(),
            ).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_EMAIL,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 30, companyName = "Harbor", billingEmail = "bad@"),
            ).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_SEAT_COUNT,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 0, billingMonths = 12, netDays = 30),
                profileFallback = savedProfile,
            ).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_BILLING_MONTHS,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 2, netDays = 30),
                profileFallback = savedProfile,
            ).error,
        )
        assertEquals(
            TeamBillingInvoicesRules.ValidationError.INVALID_NET_DAYS,
            TeamBillingInvoicesRules.validatePurchaseOrder(
                TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 90),
                profileFallback = savedProfile,
            ).error,
        )
    }

    @Test
    fun test_flatTeamAccessAndUrlResolutionAndIsoDates() {
        // Flat-team principle: Owner and Member on BOTH Premium Team and Premium Team Enterprise can manage billing.
        for (plan in listOf("team", "team_enterprise")) {
            for (role in listOf("owner", "member")) {
                val activeTeam = TeamPayload(id = 4L, plan = plan, status = "active", role = role, billing = TeamBilling())
                assertTrue("$plan / $role must see Billing tab", TeamDialogRules.tabShown("BILLING", activeTeam))
                assertTrue("$plan / $role must be able to edit active billing", TeamBillingInvoicesRules.canEdit(activeTeam, TeamBillingProfile(canEdit = true)))
            }
        }
        val inactiveTeam = TeamPayload(id = 4L, plan = "team_enterprise", status = "inactive", role = "owner", billing = TeamBilling())
        assertFalse(TeamBillingInvoicesRules.canEdit(inactiveTeam, TeamBillingProfile(canEdit = true)))
        assertFalse(TeamBillingInvoicesRules.canEdit(TeamPayload(id = 4L, status = "active", role = "owner"), TeamBillingProfile(canEdit = false)))

        // Printable URL resolution.
        val resolver: (String) -> String = { path -> "https://newsblur.com$path" }
        assertEquals(
            "https://newsblur.com/team/billing/po/12/invoice?team_id=4",
            TeamBillingInvoicesRules.resolvePrintableUrl("/team/billing/po/12/invoice?team_id=4", resolver),
        )
        assertEquals(
            "https://newsblur.com/profile/invoice/34627/",
            TeamBillingInvoicesRules.resolvePrintableUrl("  /profile/invoice/34627/  ", resolver),
        )
        assertEquals(
            "https://invoice.stripe.com/i/acct_1/inv_123",
            TeamBillingInvoicesRules.resolvePrintableUrl("https://invoice.stripe.com/i/acct_1/inv_123", resolver),
        )
        assertNull(TeamBillingInvoicesRules.resolvePrintableUrl("", resolver))
        assertNull(TeamBillingInvoicesRules.resolvePrintableUrl("//evil.example/phish", resolver))
        assertNull(TeamBillingInvoicesRules.resolvePrintableUrl("javascript:alert(1)", resolver))
        assertNull(TeamBillingInvoicesRules.resolvePrintableUrl("file:///etc/passwd", resolver))

        // ISO date formatting stays on UTC day regardless of local timezone.
        val prevTz = TimeZone.getDefault()
        try {
            for (tz in listOf("America/Los_Angeles", "Asia/Tokyo")) {
                TimeZone.setDefault(TimeZone.getTimeZone(tz))
                assertEquals(tz, "Jan 31, 2027", TeamBillingInvoicesRules.formatIsoDate("2027-01-31", Locale.US))
            }
        } finally {
            TimeZone.setDefault(prevTz)
        }
    }

    @Test
    fun test_requestBuildersMatchFrozenContract() {
        val overviewReq = TeamBillingInvoicesRequests.getOverview(4L)
        assertEquals("/team/billing/invoices", overviewReq.path)
        assertFalse(overviewReq.post)
        assertEquals("4", overviewReq.params.toMap()["team_id"])

        val profileReq =
            TeamBillingInvoicesRequests.saveProfile(
                4L,
                TeamBillingProfileDraft(
                    companyName = "  Harbor   News  ",
                    billingEmail = " ap@harbor.news ",
                    billingAddress = " 100 Harbor Way ",
                    poNumber = " PO-2026-009 ",
                    billingMethod = "INVOICE",
                    netDays = 45,
                    notes = " Net 45 ACH ",
                ),
            )
        assertEquals("/team/billing/profile", profileReq.path)
        assertTrue(profileReq.post)
        assertTrue(profileReq.retry)
        val pMap = profileReq.params.toMap()
        assertEquals("4", pMap["team_id"])
        assertEquals("Harbor News", pMap["company_name"])
        assertEquals("ap@harbor.news", pMap["billing_email"])
        assertEquals("100 Harbor Way", pMap["billing_address"])
        assertEquals("PO-2026-009", pMap["po_number"])
        assertEquals("invoice", pMap["billing_method"])
        assertEquals("45", pMap["net_days"])
        assertEquals("Net 45 ACH", pMap["notes"])

        val addTaxReq = TeamBillingInvoicesRequests.addTaxId(4L, " EU_VAT ", " de123456789 ")
        assertEquals("/team/billing/tax_ids/add", addTaxReq.path)
        assertTrue(addTaxReq.post)
        assertFalse(addTaxReq.retry)
        assertEquals("eu_vat", addTaxReq.params.toMap()["tax_type"])
        assertEquals("DE123456789", addTaxReq.params.toMap()["value"])

        val delTaxReq = TeamBillingInvoicesRequests.deleteTaxId(4L, 99L)
        assertEquals("/team/billing/tax_ids/delete", delTaxReq.path)
        assertTrue(delTaxReq.post)
        assertFalse(delTaxReq.retry)
        assertEquals("99", delTaxReq.params.toMap()["tax_id"])

        // Create PO never auto-retries; optional company/email/address omitted when blank, included when present.
        val minimalPoReq =
            TeamBillingInvoicesRequests.createPurchaseOrder(
                4L,
                TeamPurchaseOrderDraft(poNumber = " PO-1 ", seatCount = 8, billingMonths = 12, netDays = 30, notes = "Note"),
            )
        assertEquals("/team/billing/po/create", minimalPoReq.path)
        assertTrue(minimalPoReq.post)
        assertFalse("Creating a PO must never auto-retry", minimalPoReq.retry)
        val minMap = minimalPoReq.params.toMap()
        assertEquals("PO-1", minMap["po_number"])
        assertEquals("8", minMap["seat_count"])
        assertEquals("12", minMap["billing_months"])
        assertEquals("30", minMap["net_days"])
        assertEquals("Note", minMap["notes"])
        assertFalse(minMap.containsKey("company_name"))
        assertFalse(minMap.containsKey("billing_email"))
        assertFalse(minMap.containsKey("billing_address"))

        val overridePoReq =
            TeamBillingInvoicesRequests.createPurchaseOrder(
                4L,
                TeamPurchaseOrderDraft(
                    poNumber = "PO-2",
                    seatCount = 5,
                    billingMonths = 6,
                    netDays = 60,
                    companyName = "Override Corp",
                    billingEmail = "finance@override.example",
                    billingAddress = "1 Main St",
                ),
            )
        val ovMap = overridePoReq.params.toMap()
        assertEquals("Override Corp", ovMap["company_name"])
        assertEquals("finance@override.example", ovMap["billing_email"])
        assertEquals("1 Main St", ovMap["billing_address"])

        val voidReq = TeamBillingInvoicesRequests.voidPurchaseOrder(4L, 12L)
        assertEquals("/team/billing/po/void", voidReq.path)
        assertTrue(voidReq.post)
        assertFalse(voidReq.retry)
        assertEquals("12", voidReq.params.toMap()["po_id"])
    }

    @Test
    fun test_apiServiceMapsSuccessAndRefusals() =
        runBlocking {
            val paths = mutableListOf<String>()
            val service =
                TeamBillingInvoicesService { req ->
                    paths += req.path
                    when (req.path) {
                        "/team/billing/invoices" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"profile":{"company_name":"Harbor","billing_method":"card","net_days":30},"tax_ids":[],"purchase_orders":[],"receipts":[],"rates":{"plan":"team","base_cents":4900,"teammate_cents":600,"currency":"usd","active_seats":2,"seat_limit":5}}"""),
                            )
                        "/team/billing/profile" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"stripe_synced":true,"profile":{"company_name":"Harbor LLC","billing_method":"invoice","net_days":45}}"""),
                            )
                        "/team/billing/tax_ids/add" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"tax_id":{"id":7,"tax_type":"eu_vat","label":"EU VAT","value":"DE123456789","verification_status":"pending","stripe_synced":true},"tax_ids":[{"id":7,"tax_type":"eu_vat","label":"EU VAT","value":"DE123456789","verification_status":"pending","stripe_synced":true}]}"""),
                            )
                        "/team/billing/tax_ids/delete" ->
                            TeamApi.Answer(1, null, null, json("""{"code":1,"tax_ids":[]}"""))
                        "/team/billing/po/create" ->
                            TeamApi.Answer(
                                1,
                                null,
                                null,
                                json("""{"code":1,"purchase_order":{"id":21,"invoice_number":"NB-PO-4-0001","status":"requested","amount_cents":87600,"seat_count":5,"billing_months":12,"net_days":30},"purchase_orders":[{"id":21,"invoice_number":"NB-PO-4-0001","status":"requested","amount_cents":87600,"seat_count":5,"billing_months":12,"net_days":30}],"profile":{"company_name":"Harbor LLC","billing_email":"ap@harbor.news"}}"""),
                            )
                        "/team/billing/po/void" ->
                            TeamApi.Answer(-1, "purchase_order_paid", "Paid purchase order invoices can't be voided.", null)
                        else -> TeamApi.Answer(-1, "not_found", "Not found", null)
                    }
                }

            val overviewRes = service.getOverview(4L)
            assertTrue(overviewRes.ok)
            assertEquals(4900L, overviewRes.data?.rates?.baseCents)

            val profileRes = service.saveProfile(4L, TeamBillingProfileDraft(companyName = "Harbor LLC", billingMethod = "invoice", netDays = 45))
            assertTrue(profileRes.ok)
            assertTrue(profileRes.data!!.stripeSynced)
            assertEquals("Harbor LLC", profileRes.data!!.profile.companyName)

            val taxAddRes = service.addTaxId(4L, "eu_vat", "DE123456789")
            assertTrue(taxAddRes.ok)
            assertEquals(1, taxAddRes.data?.taxIds?.size)
            assertEquals("DE123456789", taxAddRes.data?.taxId?.value)

            val taxDelRes = service.deleteTaxId(4L, 7L)
            assertTrue(taxDelRes.ok)
            assertTrue(taxDelRes.data!!.isEmpty())

            val poCreateRes = service.createPurchaseOrder(4L, TeamPurchaseOrderDraft(seatCount = 5, billingMonths = 12, netDays = 30))
            assertTrue(poCreateRes.ok)
            assertEquals("NB-PO-4-0001", poCreateRes.data?.purchaseOrder?.invoiceNumber)
            assertEquals("Harbor LLC", poCreateRes.data?.profile?.companyName)

            val poVoidRes = service.voidPurchaseOrder(4L, 21L)
            assertFalse(poVoidRes.ok)
            assertEquals("purchase_order_paid", poVoidRes.reason)
            assertEquals("Paid purchase order invoices can't be voided.", poVoidRes.message)

            assertEquals(
                listOf(
                    "/team/billing/invoices",
                    "/team/billing/profile",
                    "/team/billing/tax_ids/add",
                    "/team/billing/tax_ids/delete",
                    "/team/billing/po/create",
                    "/team/billing/po/void",
                ),
                paths,
            )
        }

    @Test
    fun test_allFiveStep24ActivitySentencesMatchWebVerbatim() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        // 1. billing_profile_changed (invoice vs card/default)
        assertEquals(
            "maya updated team invoice & PO billing settings",
            say(TeamActivityText.sentence(activityEntry("billing_profile_changed", """{"method":"invoice"}"""), members, "member")),
        )
        assertEquals(
            "maya updated team billing & invoice details",
            say(TeamActivityText.sentence(activityEntry("billing_profile_changed", """{"method":"card"}"""), members, "member")),
        )
        assertEquals(
            "maya updated team billing & invoice details",
            say(TeamActivityText.sentence(activityEntry("billing_profile_changed", """{}"""), members, "member")),
        )

        // 2. tax_id_added (with label & without label)
        assertEquals(
            "maya added a EU VAT Tax ID for team invoices",
            say(TeamActivityText.sentence(activityEntry("tax_id_added", """{"label":"EU VAT","value":"DE123456789"}"""), members, "member")),
        )
        assertEquals(
            "maya added a Tax ID for team invoices",
            say(TeamActivityText.sentence(activityEntry("tax_id_added", """{}"""), members, "member")),
        )

        // 3. tax_id_removed (with label & without label)
        assertEquals(
            "maya removed a US EIN Tax ID",
            say(TeamActivityText.sentence(activityEntry("tax_id_removed", """{"label":"US EIN"}"""), members, "member")),
        )
        assertEquals(
            "maya removed a Tax ID",
            say(TeamActivityText.sentence(activityEntry("tax_id_removed", """{}"""), members, "member")),
        )

        // 4. purchase_order_created (with invoice_number & without)
        assertEquals(
            "maya created purchase order invoice NB-PO-4-0001",
            say(TeamActivityText.sentence(activityEntry("purchase_order_created", """{"invoice_number":"NB-PO-4-0001"}"""), members, "member")),
        )
        assertEquals(
            "maya created a purchase order invoice",
            say(TeamActivityText.sentence(activityEntry("purchase_order_created", """{}"""), members, "member")),
        )

        // 5. purchase_order_voided (with invoice_number & without)
        assertEquals(
            "maya voided purchase order invoice NB-PO-4-0001",
            say(TeamActivityText.sentence(activityEntry("purchase_order_voided", """{"invoice_number":"NB-PO-4-0001"}"""), members, "member")),
        )
        assertEquals(
            "maya voided a purchase order invoice",
            say(TeamActivityText.sentence(activityEntry("purchase_order_voided", """{}"""), members, "member")),
        )
    }
}
