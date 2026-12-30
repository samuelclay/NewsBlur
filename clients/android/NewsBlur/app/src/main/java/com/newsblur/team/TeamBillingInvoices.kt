package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.net.URISyntaxException
import java.text.DateFormat
import java.text.ParseException
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * TeamBillingInvoices.kt: Step 24 (More billing — Pay by invoice / Purchase Orders & Tax IDs on
 * invoices, Section 18) Android models, defensive Gson parsers, pure validation & PO estimate
 * calculator (TeamBillingInvoicesRules), request builders (TeamBillingInvoicesRequests), and typed
 * API service (TeamBillingInvoicesService) matching apps/team/billing_invoices.py and
 * apps/team/views.py. Rendered inside the Billing tab by TeamBillingInvoicesViews.kt.
 *
 * Flat-team principle: every active teammate on Premium Team and Premium Team Enterprise can view
 * and manage billing details, Tax IDs, purchase orders, and printable receipts. Prices are never
 * hardcoded — PO estimates come strictly from server-supplied rates.
 */

// ===== 1. Models & Defensive Parsers =====

data class TeamBillingProfile(
    @SerializedName("company_name") val companyName: String = "",
    @SerializedName("billing_email") val billingEmail: String = "",
    @SerializedName("billing_address") val billingAddress: String = "",
    @SerializedName("po_number") val poNumber: String = "",
    @SerializedName("billing_method") val billingMethod: String = TeamBillingInvoicesRules.METHOD_CARD,
    @SerializedName("net_days") val netDays: Int = TeamBillingInvoicesRules.DEFAULT_NET_DAYS,
    @SerializedName("notes") val notes: String = "",
    @SerializedName("can_edit") val canEdit: Boolean = true,
    @SerializedName("has_stripe_subscription") val hasStripeSubscription: Boolean = false,
    @SerializedName("net_days_choices") val netDaysChoices: List<Int> = TeamBillingInvoicesRules.DEFAULT_NET_DAYS_CHOICES,
    @SerializedName("billing_months_choices") val billingMonthsChoices: List<Int> = TeamBillingInvoicesRules.DEFAULT_BILLING_MONTHS_CHOICES,
) {
    val isInvoiceMode: Boolean get() = billingMethod == TeamBillingInvoicesRules.METHOD_INVOICE

    fun toDraft(): TeamBillingProfileDraft =
        TeamBillingProfileDraft(
            companyName = companyName,
            billingEmail = billingEmail,
            billingAddress = billingAddress,
            poNumber = poNumber,
            billingMethod = billingMethod,
            netDays = netDays,
            notes = notes,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamBillingProfile? {
            if (obj == null) return null
            val netChoices =
                obj.invInts("net_days_choices").filter { it > 0 }.distinct().sorted().ifEmpty {
                    TeamBillingInvoicesRules.DEFAULT_NET_DAYS_CHOICES
                }
            val monthChoices =
                obj.invInts("billing_months_choices").filter { it > 0 }.distinct().sorted().ifEmpty {
                    TeamBillingInvoicesRules.DEFAULT_BILLING_MONTHS_CHOICES
                }
            val method =
                obj.invString("billing_method")?.trim()?.lowercase(Locale.US)?.takeIf {
                    it in TeamBillingInvoicesRules.BILLING_METHODS
                } ?: TeamBillingInvoicesRules.METHOD_CARD
            val rawNetDays = obj.invInt("net_days") ?: TeamBillingInvoicesRules.DEFAULT_NET_DAYS
            val netDays = if (rawNetDays in netChoices) rawNetDays else netChoices.firstOrNull() ?: TeamBillingInvoicesRules.DEFAULT_NET_DAYS
            return TeamBillingProfile(
                companyName = obj.invStringAllowEmpty("company_name").orEmpty(),
                billingEmail = obj.invStringAllowEmpty("billing_email").orEmpty(),
                billingAddress = obj.invStringAllowEmpty("billing_address").orEmpty(),
                poNumber = obj.invStringAllowEmpty("po_number").orEmpty(),
                billingMethod = method,
                netDays = netDays,
                notes = obj.invStringAllowEmpty("notes").orEmpty(),
                canEdit = obj.invBool("can_edit", true),
                hasStripeSubscription = obj.invBool("has_stripe_subscription", false),
                netDaysChoices = netChoices,
                billingMonthsChoices = monthChoices,
            )
        }

        fun fromBody(body: JsonObject?): TeamBillingProfile? = fromJson(body?.get("profile") as? JsonObject)
    }
}

data class TeamBillingProfileDraft(
    val companyName: String = "",
    val billingEmail: String = "",
    val billingAddress: String = "",
    val poNumber: String = "",
    val billingMethod: String = TeamBillingInvoicesRules.METHOD_CARD,
    val netDays: Int = TeamBillingInvoicesRules.DEFAULT_NET_DAYS,
    val notes: String = "",
)

data class TeamBillingProfileSaveResult(
    val profile: TeamBillingProfile,
    val stripeSynced: Boolean = false,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamBillingProfileSaveResult? {
            val profile = TeamBillingProfile.fromBody(body) ?: return null
            return TeamBillingProfileSaveResult(
                profile = profile,
                stripeSynced = body?.invBool("stripe_synced", false) == true,
            )
        }
    }
}

data class TeamTaxIdType(
    @SerializedName("type") val type: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("placeholder") val placeholder: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTaxIdType? {
            if (obj == null) return null
            val t = obj.invString("type")?.trim()?.lowercase(Locale.US) ?: return null
            val label = obj.invString("label") ?: TeamBillingInvoicesRules.taxTypeFallbackLabel(t)
            return TeamTaxIdType(
                type = t,
                label = label,
                placeholder = obj.invStringAllowEmpty("placeholder").orEmpty(),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamTaxIdType> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamTaxId(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("tax_type") val taxType: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("value") val value: String = "",
    @SerializedName("verification_status") val verificationStatus: String = TeamBillingInvoicesRules.VERIFICATION_UNVERIFIED,
    @SerializedName("stripe_synced") val stripeSynced: Boolean = false,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTaxId? {
            if (obj == null) return null
            val id = obj.invLong("id") ?: return null
            val taxType = obj.invString("tax_type")?.trim()?.lowercase(Locale.US) ?: return null
            val value = obj.invString("value") ?: return null
            return TeamTaxId(
                id = id,
                taxType = taxType,
                label = obj.invString("label") ?: TeamBillingInvoicesRules.taxTypeFallbackLabel(taxType),
                value = value,
                verificationStatus =
                    obj.invString("verification_status")?.trim()?.lowercase(Locale.US)
                        ?: TeamBillingInvoicesRules.VERIFICATION_UNVERIFIED,
                stripeSynced = obj.invBool("stripe_synced", false),
                createdAt = obj.invLong("created_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamTaxId> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamTaxId> =
            listFrom(body?.get("tax_ids") as? JsonArray)
    }
}

data class TeamTaxIdAddResult(
    val taxId: TeamTaxId? = null,
    val taxIds: List<TeamTaxId> = emptyList(),
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamTaxIdAddResult? {
            if (body == null) return null
            if (!body.has("tax_id") && !body.has("tax_ids")) return null
            return TeamTaxIdAddResult(
                taxId = TeamTaxId.fromJson(body.get("tax_id") as? JsonObject),
                taxIds = TeamTaxId.listFromBody(body),
            )
        }
    }
}

data class TeamTaxIdSnapshot(
    @SerializedName("tax_type") val taxType: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("value") val value: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTaxIdSnapshot? {
            if (obj == null) return null
            val value = obj.invString("value") ?: return null
            val taxType = obj.invString("tax_type")?.trim()?.lowercase(Locale.US).orEmpty()
            return TeamTaxIdSnapshot(
                taxType = taxType,
                label = obj.invString("label") ?: TeamBillingInvoicesRules.taxTypeFallbackLabel(taxType),
                value = value,
            )
        }

        fun listFrom(array: JsonArray?): List<TeamTaxIdSnapshot> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamPurchaseOrder(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("invoice_number") val invoiceNumber: String = "",
    @SerializedName("po_number") val poNumber: String = "",
    @SerializedName("status") val status: String = TeamBillingInvoicesRules.PO_STATUS_REQUESTED,
    @SerializedName("amount_cents") val amountCents: Long = 0L,
    @SerializedName("currency") val currency: String = "usd",
    @SerializedName("seat_count") val seatCount: Int = 1,
    @SerializedName("billing_months") val billingMonths: Int = 1,
    @SerializedName("net_days") val netDays: Int = TeamBillingInvoicesRules.DEFAULT_NET_DAYS,
    @SerializedName("due_date") val dueDate: String? = null,
    @SerializedName("period_start") val periodStart: String? = null,
    @SerializedName("period_end") val periodEnd: String? = null,
    @SerializedName("company_name") val companyName: String = "",
    @SerializedName("billing_email") val billingEmail: String = "",
    @SerializedName("billing_address") val billingAddress: String = "",
    @SerializedName("tax_ids") val taxIds: List<TeamTaxIdSnapshot> = emptyList(),
    @SerializedName("notes") val notes: String = "",
    @SerializedName("stripe_invoice_id") val stripeInvoiceId: String = "",
    @SerializedName("stripe_hosted_url") val stripeHostedUrl: String = "",
    @SerializedName("printable_url") val printableUrl: String = "",
    @SerializedName("created_by") val createdBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
    @SerializedName("paid_at") val paidAt: Long? = null,
) {
    val canVoid: Boolean
        get() = status == TeamBillingInvoicesRules.PO_STATUS_REQUESTED || status == TeamBillingInvoicesRules.PO_STATUS_ISSUED

    companion object {
        fun fromJson(obj: JsonObject?): TeamPurchaseOrder? {
            if (obj == null) return null
            val id = obj.invLong("id") ?: return null
            val invoiceNumber = obj.invString("invoice_number") ?: return null
            val status =
                obj.invString("status")?.trim()?.lowercase(Locale.US)?.takeIf {
                    it in TeamBillingInvoicesRules.PO_STATUSES
                } ?: TeamBillingInvoicesRules.PO_STATUS_REQUESTED
            return TeamPurchaseOrder(
                id = id,
                invoiceNumber = invoiceNumber,
                poNumber = obj.invStringAllowEmpty("po_number").orEmpty(),
                status = status,
                amountCents = (obj.invLong("amount_cents") ?: 0L).coerceAtLeast(0L),
                currency = obj.invString("currency")?.trim()?.lowercase(Locale.US) ?: "usd",
                seatCount = (obj.invInt("seat_count") ?: 1).coerceAtLeast(1),
                billingMonths = (obj.invInt("billing_months") ?: 1).coerceAtLeast(1),
                netDays = (obj.invInt("net_days") ?: TeamBillingInvoicesRules.DEFAULT_NET_DAYS).coerceAtLeast(1),
                dueDate = obj.invString("due_date"),
                periodStart = obj.invString("period_start"),
                periodEnd = obj.invString("period_end"),
                companyName = obj.invStringAllowEmpty("company_name").orEmpty(),
                billingEmail = obj.invStringAllowEmpty("billing_email").orEmpty(),
                billingAddress = obj.invStringAllowEmpty("billing_address").orEmpty(),
                taxIds = TeamTaxIdSnapshot.listFrom(obj.get("tax_ids") as? JsonArray),
                notes = obj.invStringAllowEmpty("notes").orEmpty(),
                stripeInvoiceId = obj.invStringAllowEmpty("stripe_invoice_id").orEmpty(),
                stripeHostedUrl = obj.invStringAllowEmpty("stripe_hosted_url").orEmpty(),
                printableUrl = obj.invStringAllowEmpty("printable_url").orEmpty(),
                createdBy = obj.invString("created_by"),
                createdAt = obj.invLong("created_at"),
                paidAt = obj.invLong("paid_at"),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamPurchaseOrder> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()

        fun listFromBody(body: JsonObject?): List<TeamPurchaseOrder> =
            listFrom(body?.get("purchase_orders") as? JsonArray)
    }
}

data class TeamPurchaseOrderDraft(
    val poNumber: String = "",
    val seatCount: Int = 1,
    val billingMonths: Int = TeamBillingInvoicesRules.DEFAULT_PO_MONTHS,
    val netDays: Int = TeamBillingInvoicesRules.DEFAULT_NET_DAYS,
    val notes: String = "",
    val companyName: String = "",
    val billingEmail: String = "",
    val billingAddress: String = "",
)

data class TeamPurchaseOrderCreateResult(
    val purchaseOrder: TeamPurchaseOrder? = null,
    val purchaseOrders: List<TeamPurchaseOrder> = emptyList(),
    val profile: TeamBillingProfile? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamPurchaseOrderCreateResult? {
            if (body == null) return null
            if (!body.has("purchase_order") && !body.has("purchase_orders")) return null
            return TeamPurchaseOrderCreateResult(
                purchaseOrder = TeamPurchaseOrder.fromJson(body.get("purchase_order") as? JsonObject),
                purchaseOrders = TeamPurchaseOrder.listFromBody(body),
                profile = TeamBillingProfile.fromBody(body),
            )
        }
    }
}

data class TeamBillingReceipt(
    @SerializedName("payment_id") val paymentId: Long = 0L,
    @SerializedName("invoice_number") val invoiceNumber: String = "",
    @SerializedName("date") val date: Long? = null,
    @SerializedName("charged_cents") val chargedCents: Long = 0L,
    @SerializedName("refunded") val refunded: Boolean = false,
    @SerializedName("printable_url") val printableUrl: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamBillingReceipt? {
            if (obj == null) return null
            val paymentId = obj.invLong("payment_id") ?: return null
            val invoiceNumber = obj.invString("invoice_number") ?: "NB-${paymentId.toString().padStart(8, '0')}"
            return TeamBillingReceipt(
                paymentId = paymentId,
                invoiceNumber = invoiceNumber,
                date = obj.invLong("date"),
                chargedCents = (obj.invLong("charged_cents") ?: 0L).coerceAtLeast(0L),
                refunded = obj.invBool("refunded", false),
                printableUrl = obj.invStringAllowEmpty("printable_url").orEmpty(),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamBillingReceipt> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamBillingInvoiceRates(
    @SerializedName("plan") val plan: String = TeamPlans.TEAM,
    @SerializedName("base_cents") val baseCents: Long = 0L,
    @SerializedName("teammate_cents") val teammateCents: Long = 0L,
    @SerializedName("currency") val currency: String = "usd",
    @SerializedName("active_seats") val activeSeats: Int = 1,
    @SerializedName("seat_limit") val seatLimit: Int? = null,
) {
    val defaultPoSeats: Int get() = (seatLimit ?: activeSeats).coerceAtLeast(1)

    companion object {
        fun fromJson(obj: JsonObject?): TeamBillingInvoiceRates? {
            if (obj == null) return null
            val baseCents = obj.invLong("base_cents") ?: return null
            val teammateCents = obj.invLong("teammate_cents") ?: return null
            return TeamBillingInvoiceRates(
                plan = obj.invString("plan") ?: TeamPlans.TEAM,
                baseCents = baseCents.coerceAtLeast(0L),
                teammateCents = teammateCents.coerceAtLeast(0L),
                currency = obj.invString("currency")?.trim()?.lowercase(Locale.US) ?: "usd",
                activeSeats = (obj.invInt("active_seats") ?: 1).coerceAtLeast(1),
                seatLimit = obj.invInt("seat_limit")?.takeIf { it > 0 },
            )
        }
    }
}

data class TeamBillingInvoicesOverview(
    @SerializedName("profile") val profile: TeamBillingProfile = TeamBillingProfile(),
    @SerializedName("tax_ids") val taxIds: List<TeamTaxId> = emptyList(),
    @SerializedName("tax_id_types") val taxIdTypes: List<TeamTaxIdType> = TeamBillingInvoicesRules.DEFAULT_TAX_ID_TYPES,
    @SerializedName("purchase_orders") val purchaseOrders: List<TeamPurchaseOrder> = emptyList(),
    @SerializedName("receipts") val receipts: List<TeamBillingReceipt> = emptyList(),
    @SerializedName("rates") val rates: TeamBillingInvoiceRates? = null,
) {
    companion object {
        fun from(body: JsonObject?): TeamBillingInvoicesOverview? {
            if (body == null) return null
            if (!body.has("profile") && !body.has("tax_ids") && !body.has("purchase_orders") && !body.has("receipts")) {
                return null
            }
            val parsedTypes = TeamTaxIdType.listFrom(body.get("tax_id_types") as? JsonArray)
            return TeamBillingInvoicesOverview(
                profile = TeamBillingProfile.fromJson(body.get("profile") as? JsonObject) ?: TeamBillingProfile(),
                taxIds = TeamTaxId.listFrom(body.get("tax_ids") as? JsonArray),
                taxIdTypes = parsedTypes.ifEmpty { TeamBillingInvoicesRules.DEFAULT_TAX_ID_TYPES },
                purchaseOrders = TeamPurchaseOrder.listFrom(body.get("purchase_orders") as? JsonArray),
                receipts = TeamBillingReceipt.listFrom(body.get("receipts") as? JsonArray),
                rates = TeamBillingInvoiceRates.fromJson(body.get("rates") as? JsonObject),
            )
        }
    }
}

// ===== 2. Pure Validation, PO Estimate Math & URL Resolution Rules =====

object TeamBillingInvoicesRules {
    const val METHOD_CARD = "card"
    const val METHOD_INVOICE = "invoice"
    val BILLING_METHODS = setOf(METHOD_CARD, METHOD_INVOICE)

    const val DEFAULT_NET_DAYS = 30
    const val DEFAULT_PO_MONTHS = 12
    val DEFAULT_NET_DAYS_CHOICES = listOf(15, 30, 45, 60)
    val DEFAULT_BILLING_MONTHS_CHOICES = listOf(1, 3, 6, 12)

    const val MAX_TAX_IDS_PER_TEAM = 10
    const val MAX_COMPANY_NAME = 200
    const val MAX_BILLING_EMAIL = 254
    const val MAX_BILLING_ADDRESS = 1000
    const val MAX_PO_NUMBER = 80
    const val MAX_NOTES = 1000
    const val MAX_TAX_VALUE = 100

    const val PO_STATUS_REQUESTED = "requested"
    const val PO_STATUS_ISSUED = "issued"
    const val PO_STATUS_PAID = "paid"
    const val PO_STATUS_VOID = "void"
    val PO_STATUSES = setOf(PO_STATUS_REQUESTED, PO_STATUS_ISSUED, PO_STATUS_PAID, PO_STATUS_VOID)

    const val VERIFICATION_VERIFIED = "verified"
    const val VERIFICATION_PENDING = "pending"
    const val VERIFICATION_UNAVAILABLE = "unavailable"
    const val VERIFICATION_UNVERIFIED = "unverified"

    /** Fallback Tax ID catalog matching apps/team/billing_invoices.py TAX_ID_TYPES. */
    val DEFAULT_TAX_ID_TYPES =
        listOf(
            TeamTaxIdType("eu_vat", "EU VAT", "DE123456789"),
            TeamTaxIdType("gb_vat", "UK VAT", "GB123456789"),
            TeamTaxIdType("us_ein", "US EIN", "12-3456789"),
            TeamTaxIdType("ca_bn", "Canada BN", "123456789"),
            TeamTaxIdType("ca_gst_hst", "Canada GST/HST", "123456789RT0001"),
            TeamTaxIdType("au_abn", "Australia ABN", "12345678912"),
            TeamTaxIdType("jp_cn", "Japan Corporate Number", "1234567891234"),
            TeamTaxIdType("in_gst", "India GST", "12ABCDE3456FGZH"),
            TeamTaxIdType("sg_gst", "Singapore GST", "M12345678X"),
            TeamTaxIdType("ch_vat", "Switzerland VAT", "CHE-123.456.789 MWST"),
            TeamTaxIdType("br_cnpj", "Brazil CNPJ", "01.234.456/5432-10"),
            TeamTaxIdType("nz_gst", "New Zealand GST", "123456789"),
            TeamTaxIdType("no_vat", "Norway VAT", "123456789MVA"),
            TeamTaxIdType("za_vat", "South Africa VAT", "4123456789"),
            TeamTaxIdType("other", "Other Tax ID", "Tax registration number"),
        )

    private val WHITESPACE_RE = Regex("\\s+")

    /** Exact regex from apps/team/billing_invoices.py TAX_VALUE_RE. */
    private val TAX_VALUE_RE = Regex("^[A-Za-z0-9][A-Za-z0-9\\-./ ]{1,98}[A-Za-z0-9]$")

    /** Basic email check matching server validate_email intent on pure JVM without android.util.Patterns. */
    private val EMAIL_RE = Regex("^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$")

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        INVALID_EMAIL(R.string.team_billing_inv_error_email),
        INVALID_METHOD(R.string.team_billing_inv_error_method),
        INVALID_NET_DAYS(R.string.team_billing_inv_error_net_days),
        INVALID_TAX_TYPE(R.string.team_billing_inv_error_tax_type),
        INVALID_TAX_VALUE(R.string.team_billing_inv_error_tax_value),
        DUPLICATE_TAX_ID(R.string.team_billing_inv_error_tax_duplicate),
        TOO_MANY_TAX_IDS(R.string.team_billing_inv_error_tax_limit),
        COMPANY_NAME_REQUIRED(R.string.team_billing_inv_error_company_required),
        BILLING_EMAIL_REQUIRED(R.string.team_billing_inv_error_email_required),
        INVALID_SEAT_COUNT(R.string.team_billing_inv_error_seats),
        INVALID_BILLING_MONTHS(R.string.team_billing_inv_error_months),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    /**
     * Computed Purchase Order estimate in Long cents strictly from server-supplied rates
     * (apps/team/billing_invoices.py estimate_po_amount_cents).
     */
    data class PoEstimate(
        val seats: Int,
        val extraSeats: Int,
        val billingMonths: Int,
        val monthlyCents: Long,
        val totalCents: Long,
        val currency: String,
    )

    /**
     * Computes PO total strictly from server-supplied `rates.base_cents` & `rates.teammate_cents`:
     * `(base_cents + max(0, seats - 1) * teammate_cents) * billing_months`.
     * Returns null if server rates were not supplied — prices are never hardcoded.
     */
    fun estimatePurchaseOrder(
        rates: TeamBillingInvoiceRates?,
        seatCount: Int,
        billingMonths: Int,
    ): PoEstimate? {
        if (rates == null) return null
        val seats = seatCount.coerceAtLeast(1)
        val extraSeats = (seats - 1).coerceAtLeast(0)
        val months = billingMonths.coerceAtLeast(1)
        val monthlyCents = rates.baseCents + extraSeats.toLong() * rates.teammateCents
        val totalCents = monthlyCents * months.toLong()
        return PoEstimate(
            seats = seats,
            extraSeats = extraSeats,
            billingMonths = months,
            monthlyCents = monthlyCents,
            totalCents = totalCents,
            currency = rates.currency,
        )
    }

    fun collapseWhitespace(raw: String?): String = raw?.trim()?.replace(WHITESPACE_RE, " ").orEmpty()

    /** Matches apps/team/billing_invoices.py add_tax_id normalization. */
    fun normalizeTaxValue(raw: String?): String =
        collapseWhitespace(raw).uppercase(Locale.US).take(MAX_TAX_VALUE)

    fun isValidEmail(raw: String?): Boolean {
        val trimmed = raw?.trim().orEmpty()
        return trimmed.isNotEmpty() && trimmed.length <= MAX_BILLING_EMAIL && EMAIL_RE.matches(trimmed)
    }

    /** Flat-team principle: every active teammate on Premium Team and Enterprise can manage invoices/POs. */
    fun canEdit(
        team: TeamPayload?,
        profile: TeamBillingProfile?,
    ): Boolean = team?.isActive == true && (profile?.canEdit != false)

    // ---- Validators ----

    /** Matches apps/team/billing_invoices.py save_billing_profile. */
    fun validateBillingProfile(
        draft: TeamBillingProfileDraft,
        allowedNetDays: List<Int> = DEFAULT_NET_DAYS_CHOICES,
    ): ValidationResult {
        val method = draft.billingMethod.trim().lowercase(Locale.US)
        if (method !in BILLING_METHODS) return ValidationResult.fail(ValidationError.INVALID_METHOD)
        val netChoices = allowedNetDays.ifEmpty { DEFAULT_NET_DAYS_CHOICES }
        if (draft.netDays !in netChoices) return ValidationResult.fail(ValidationError.INVALID_NET_DAYS)
        val email = draft.billingEmail.trim()
        if (email.isNotEmpty() && !isValidEmail(email)) {
            return ValidationResult.fail(ValidationError.INVALID_EMAIL)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/billing_invoices.py add_tax_id. */
    fun validateTaxId(
        taxType: String?,
        rawValue: String?,
        allowedTypes: List<TeamTaxIdType> = DEFAULT_TAX_ID_TYPES,
        existing: List<TeamTaxId> = emptyList(),
    ): ValidationResult {
        if (existing.size >= MAX_TAX_IDS_PER_TEAM) {
            return ValidationResult.fail(ValidationError.TOO_MANY_TAX_IDS)
        }
        val tType = taxType?.trim()?.lowercase(Locale.US).orEmpty()
        val validTypes = allowedTypes.ifEmpty { DEFAULT_TAX_ID_TYPES }.map { it.type }.toSet()
        if (tType !in validTypes) {
            return ValidationResult.fail(ValidationError.INVALID_TAX_TYPE)
        }
        val normalized = normalizeTaxValue(rawValue)
        if (normalized.isEmpty() || !TAX_VALUE_RE.matches(normalized)) {
            return ValidationResult.fail(ValidationError.INVALID_TAX_VALUE)
        }
        if (existing.any { it.taxType.equals(tType, ignoreCase = true) && it.value.equals(normalized, ignoreCase = true) }) {
            return ValidationResult.fail(ValidationError.DUPLICATE_TAX_ID)
        }
        return ValidationResult.VALID
    }

    /** Matches apps/team/billing_invoices.py create_purchase_order. */
    fun validatePurchaseOrder(
        draft: TeamPurchaseOrderDraft,
        profileFallback: TeamBillingProfile? = null,
        allowedMonths: List<Int> = DEFAULT_BILLING_MONTHS_CHOICES,
        allowedNetDays: List<Int> = DEFAULT_NET_DAYS_CHOICES,
    ): ValidationResult {
        val companyName =
            collapseWhitespace(draft.companyName).ifEmpty {
                collapseWhitespace(profileFallback?.companyName)
            }
        if (companyName.isEmpty()) {
            return ValidationResult.fail(ValidationError.COMPANY_NAME_REQUIRED)
        }
        val email = draft.billingEmail.trim().ifEmpty { profileFallback?.billingEmail?.trim().orEmpty() }
        if (email.isEmpty()) {
            return ValidationResult.fail(ValidationError.BILLING_EMAIL_REQUIRED)
        }
        if (!isValidEmail(email)) {
            return ValidationResult.fail(ValidationError.INVALID_EMAIL)
        }
        if (draft.seatCount < 1) {
            return ValidationResult.fail(ValidationError.INVALID_SEAT_COUNT)
        }
        val monthChoices = allowedMonths.ifEmpty { DEFAULT_BILLING_MONTHS_CHOICES }
        if (draft.billingMonths !in monthChoices) {
            return ValidationResult.fail(ValidationError.INVALID_BILLING_MONTHS)
        }
        val netChoices = allowedNetDays.ifEmpty { DEFAULT_NET_DAYS_CHOICES }
        if (draft.netDays !in netChoices) {
            return ValidationResult.fail(ValidationError.INVALID_NET_DAYS)
        }
        return ValidationResult.VALID
    }

    // ---- URL Resolution & Display Formatting ----

    /**
     * Resolves a printable invoice URL or Stripe hosted invoice URL for browser opening:
     * - Relative paths starting with `/` (and not `//`) are resolved via [buildServerUrl] (`APIConstants.buildUrl`).
     * - Absolute `https://` or `http://` URLs with a valid host are returned as-is.
     * - Blank, protocol-relative (`//`), or non-http(s) URLs (`javascript:`, `file:`, etc.) return null.
     */
    fun resolvePrintableUrl(
        rawUrl: String?,
        buildServerUrl: (String) -> String,
    ): String? {
        val trimmed = rawUrl?.trim().orEmpty()
        if (trimmed.isEmpty() || trimmed.startsWith("//")) return null
        if (trimmed.startsWith("/")) {
            return buildServerUrl(trimmed)
        }
        val lower = trimmed.lowercase(Locale.US)
        if (!lower.startsWith("https://") && !lower.startsWith("http://")) return null
        return try {
            val uri = URI(trimmed)
            if (uri.host.isNullOrBlank()) null else trimmed
        } catch (_: URISyntaxException) {
            null
        }
    }

    fun taxTypeFallbackLabel(taxType: String?): String {
        val clean = taxType?.trim()?.lowercase(Locale.US).orEmpty()
        return DEFAULT_TAX_ID_TYPES.firstOrNull { it.type == clean }?.label ?: clean
    }

    @StringRes
    fun poStatusLabelRes(status: String?): Int =
        when (status?.trim()?.lowercase(Locale.US)) {
            PO_STATUS_ISSUED -> R.string.team_billing_inv_po_status_issued
            PO_STATUS_PAID -> R.string.team_billing_inv_po_status_paid
            PO_STATUS_VOID -> R.string.team_billing_inv_po_status_void
            else -> R.string.team_billing_inv_po_status_requested
        }

    @StringRes
    fun taxVerificationLabelRes(status: String?): Int =
        when (status?.trim()?.lowercase(Locale.US)) {
            VERIFICATION_VERIFIED -> R.string.team_billing_inv_tax_status_verified
            VERIFICATION_PENDING -> R.string.team_billing_inv_tax_status_pending
            VERIFICATION_UNAVAILABLE -> R.string.team_billing_inv_tax_status_unavailable
            else -> R.string.team_billing_inv_tax_status_unverified
        }

    /** Formats server ISO date strings (`yyyy-MM-dd`) on the UTC calendar without day-shift across time zones. */
    fun formatIsoDate(
        iso: String?,
        locale: Locale = Locale.getDefault(),
    ): String {
        val text = iso?.trim()?.takeIf { it.length >= 10 } ?: return ""
        val utc = TimeZone.getTimeZone("UTC")
        val parser =
            SimpleDateFormat("yyyy-MM-dd", Locale.US).apply {
                isLenient = false
                timeZone = utc
            }
        val parsed =
            try {
                parser.parse(text.substring(0, 10))
            } catch (_: ParseException) {
                null
            } ?: return text
        return DateFormat.getDateInstance(DateFormat.MEDIUM, locale).apply { timeZone = utc }.format(parsed)
    }

    /** Formats Unix seconds (e.g. receipt dates) cleanly in the given locale and time zone. */
    fun formatUnixDate(
        unixSeconds: Long?,
        locale: Locale = Locale.getDefault(),
        zone: TimeZone = TimeZone.getDefault(),
    ): String =
        unixSeconds
            ?.let {
                DateFormat.getDateInstance(DateFormat.MEDIUM, locale).apply { timeZone = zone }.format(Date(it * 1000L))
            }.orEmpty()
}

// ===== 3. Request Builders =====

object TeamBillingInvoicesRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    fun getOverview(teamId: Long) = Request("/team/billing/invoices", base(teamId), post = false)

    fun saveProfile(
        teamId: Long,
        draft: TeamBillingProfileDraft,
    ): Request {
        val params =
            base(teamId) +
                listOf(
                    "company_name" to TeamBillingInvoicesRules.collapseWhitespace(draft.companyName).take(TeamBillingInvoicesRules.MAX_COMPANY_NAME),
                    "billing_email" to draft.billingEmail.trim().take(TeamBillingInvoicesRules.MAX_BILLING_EMAIL),
                    "billing_address" to draft.billingAddress.trim().take(TeamBillingInvoicesRules.MAX_BILLING_ADDRESS),
                    "po_number" to TeamBillingInvoicesRules.collapseWhitespace(draft.poNumber).take(TeamBillingInvoicesRules.MAX_PO_NUMBER),
                    "billing_method" to draft.billingMethod.trim().lowercase(Locale.US),
                    "net_days" to draft.netDays.toString(),
                    "notes" to draft.notes.trim().take(TeamBillingInvoicesRules.MAX_NOTES),
                )
        return Request("/team/billing/profile", params, post = true, retry = true)
    }

    fun addTaxId(
        teamId: Long,
        taxType: String,
        value: String,
    ) = Request(
        "/team/billing/tax_ids/add",
        base(teamId) +
            listOf(
                "tax_type" to taxType.trim().lowercase(Locale.US),
                "value" to TeamBillingInvoicesRules.normalizeTaxValue(value),
            ),
        post = true,
        retry = false,
    )

    fun deleteTaxId(
        teamId: Long,
        taxId: Long,
    ) = Request(
        "/team/billing/tax_ids/delete",
        base(teamId) + ("tax_id" to taxId.toString()),
        post = true,
        retry = false,
    )

    /** Creating a PO must never auto-retry so duplicate PO invoices are never generated. */
    fun createPurchaseOrder(
        teamId: Long,
        draft: TeamPurchaseOrderDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "po_number" to TeamBillingInvoicesRules.collapseWhitespace(draft.poNumber).take(TeamBillingInvoicesRules.MAX_PO_NUMBER)
        params += "seat_count" to draft.seatCount.coerceAtLeast(1).toString()
        params += "billing_months" to draft.billingMonths.toString()
        params += "net_days" to draft.netDays.toString()
        params += "notes" to draft.notes.trim().take(TeamBillingInvoicesRules.MAX_NOTES)
        TeamBillingInvoicesRules
            .collapseWhitespace(draft.companyName)
            .take(TeamBillingInvoicesRules.MAX_COMPANY_NAME)
            .takeIf { it.isNotEmpty() }
            ?.let { params += "company_name" to it }
        draft.billingEmail
            .trim()
            .take(TeamBillingInvoicesRules.MAX_BILLING_EMAIL)
            .takeIf { it.isNotEmpty() }
            ?.let { params += "billing_email" to it }
        draft.billingAddress
            .trim()
            .take(TeamBillingInvoicesRules.MAX_BILLING_ADDRESS)
            .takeIf { it.isNotEmpty() }
            ?.let { params += "billing_address" to it }
        return Request("/team/billing/po/create", params, post = true, retry = false)
    }

    fun voidPurchaseOrder(
        teamId: Long,
        poId: Long,
    ) = Request(
        "/team/billing/po/void",
        base(teamId) + ("po_id" to poId.toString()),
        post = true,
        retry = false,
    )
}

// ===== 4. Typed API Service =====

class TeamBillingInvoicesService(
    private val send: suspend (Request) -> TeamApi.Answer,
) {
    data class Outcome<T>(
        val ok: Boolean,
        val data: T? = null,
        val reason: String? = null,
        val message: String? = null,
    )

    private inline fun <T> mapAnswer(
        answer: TeamApi.Answer,
        parse: (JsonObject?) -> T?,
    ): Outcome<T> =
        if (answer.ok) {
            Outcome(ok = true, data = parse(answer.body), reason = answer.reason, message = answer.message)
        } else {
            Outcome(ok = false, data = null, reason = answer.reason, message = answer.message)
        }

    suspend fun getOverview(teamId: Long): Outcome<TeamBillingInvoicesOverview> =
        mapAnswer(send(TeamBillingInvoicesRequests.getOverview(teamId)), TeamBillingInvoicesOverview::from)

    suspend fun saveProfile(
        teamId: Long,
        draft: TeamBillingProfileDraft,
    ): Outcome<TeamBillingProfileSaveResult> =
        mapAnswer(send(TeamBillingInvoicesRequests.saveProfile(teamId, draft)), TeamBillingProfileSaveResult::fromBody)

    suspend fun addTaxId(
        teamId: Long,
        taxType: String,
        value: String,
    ): Outcome<TeamTaxIdAddResult> =
        mapAnswer(send(TeamBillingInvoicesRequests.addTaxId(teamId, taxType, value)), TeamTaxIdAddResult::fromBody)

    suspend fun deleteTaxId(
        teamId: Long,
        taxId: Long,
    ): Outcome<List<TeamTaxId>> =
        mapAnswer(send(TeamBillingInvoicesRequests.deleteTaxId(teamId, taxId)), TeamTaxId::listFromBody)

    suspend fun createPurchaseOrder(
        teamId: Long,
        draft: TeamPurchaseOrderDraft,
    ): Outcome<TeamPurchaseOrderCreateResult> =
        mapAnswer(send(TeamBillingInvoicesRequests.createPurchaseOrder(teamId, draft)), TeamPurchaseOrderCreateResult::fromBody)

    suspend fun voidPurchaseOrder(
        teamId: Long,
        poId: Long,
    ): Outcome<List<TeamPurchaseOrder>> =
        mapAnswer(send(TeamBillingInvoicesRequests.voidPurchaseOrder(teamId, poId)), TeamPurchaseOrder::listFromBody)
}

// ===== Private JSON Helpers =====

private fun JsonObject.invString(key: String): String? =
    get(key)
        ?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }
        ?.asString
        ?.takeIf { it.isNotEmpty() }

private fun JsonObject.invStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

private fun JsonObject.invLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

private fun JsonObject.invInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

private fun JsonObject.invBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

private fun JsonObject.invInts(key: String): List<Int> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt }
        .orEmpty()
