package com.newsblur.team

import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import java.math.BigDecimal
import java.text.DateFormat
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Currency
import java.util.Date
import java.util.GregorianCalendar
import java.util.IllformedLocaleException
import java.util.Locale
import java.util.TimeZone

/**
 * TeamBilling.kt: the rules of a team's plan in the app. A team plan is billed by use, a base a month and an amount for
 * each other teammate who reads a story that month, and is bought and managed on the web only (PREMIUM_TEAM.md,
 * decided on 2026-12-02). So the app reads what the server says and links to the web: the team dialog's Billing tab
 * from the owner's billing in GET /team/ (apps/team/client_billing.py owner_billing, the web's reader_team.js
 * make_billing_tab), and the premium screen's "For teams" row from the profile's team fields, team_rates and
 * team_plans_url (apps/team/models.py team_plan_fields, the web's common/team_plans.js card). The app holds no price,
 * rate, limit or sentence of the server's. The drawing is TeamBillingTab.kt's and TeamPlansSection.kt's.
 */
object TeamPlans {
    const val TEAM = "team"
    const val TEAM_ENTERPRISE = "team_enterprise"

    // TeamBilling.kt: lowest first, as TEAM_PLANS in apps/team/stripe_billing.py.
    val PLANS = listOf(TEAM, TEAM_ENTERPRISE)

    const val PROVIDER_COMP = "comp"
    const val PROVIDER_STRIPE = "stripe"
    const val PROVIDER_PAYPAL = "paypal"

    // TeamBilling.kt: the providers whose team plan is changed on the web.
    val WEB_PROVIDERS = listOf(PROVIDER_STRIPE, PROVIDER_PAYPAL)

    fun isTeamPlan(plan: String?): Boolean = plan in PLANS
}

/** TeamBilling.kt: the reader's language with Latin digits, as the web and iOS write money and months. */
private fun latinDigits(locale: Locale): Locale =
    try {
        Locale
            .Builder()
            .setLocale(locale)
            .setUnicodeLocaleKeyword("nu", "latn")
            .build()
    } catch (_: IllformedLocaleException) {
        locale
    }

/**
 * TeamBilling.kt: the server's money is a whole number of cents with its currency beside it, written with the
 * platform's currency formatter in the reader's language, without cents when there are none, as the web writes it
 * (common/team_plans.js format_money): "$49", "$10.25".
 */
object TeamMoney {
    fun text(
        cents: Long,
        currency: String?,
        locale: Locale,
    ): String {
        val format = NumberFormat.getCurrencyInstance(latinDigits(locale))
        format.currency =
            try {
                Currency.getInstance((currency ?: "usd").uppercase(Locale.ROOT))
            } catch (_: IllegalArgumentException) {
                Currency.getInstance("USD")
            }
        val digits = if (cents % 100 == 0L) 0 else 2
        format.minimumFractionDigits = digits
        format.maximumFractionDigits = digits
        return format.format(BigDecimal.valueOf(cents, 2))
    }
}

/**
 * TeamBilling.kt: a team billing month, "2027-10", named "October 2027". Team months are calendar months in UTC, so the
 * name comes from the month's own numbers on the UTC calendar, never from a time in the reader's zone, where 00:00 UTC
 * on the 1st is still the month before west of UTC (common/team_plans.js format_month).
 */
object TeamMonth {
    private val FORMAT = Regex("""^(\d{4})-(\d{2})$""")

    /** pattern: the reader's language's month and year, DateFormat.getBestDateTimePattern(locale, "yMMMM") on a device. */
    fun name(
        month: String?,
        locale: Locale,
        pattern: String,
    ): String {
        val match = FORMAT.matchEntire(month.orEmpty()) ?: return ""
        val year = match.groupValues[1].toInt()
        val number = match.groupValues[2].toInt()
        if (number !in 1..12) return ""
        val utc = TimeZone.getTimeZone("UTC")
        val first =
            GregorianCalendar(utc).apply {
                clear()
                set(year, number - 1, 1)
            }
        val format = SimpleDateFormat(pattern, latinDigits(locale))
        format.timeZone = utc
        return format.format(first.time)
    }
}

/**
 * TeamBilling.kt: how the Billing tab is worded: the app's resources in the reader's language and zone on a device
 * (TeamBillingTab.kt), strings.xml in a unit test. Billing's times are Unix seconds (apps/team/client_billing.py),
 * shown in the reader's own zone.
 */
class TeamBillingWords(
    private val strings: (Int, Array<out Any>) -> String,
    private val plurals: (Int, Int, Array<out Any>) -> String,
    private val locale: Locale,
    private val monthPattern: String,
    private val zone: TimeZone = TimeZone.getDefault(),
) {
    fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String = strings(id, args)

    fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String = plurals(id, quantity, args)

    fun money(
        cents: Long,
        currency: String?,
    ): String = TeamMoney.text(cents, currency, locale)

    fun month(month: String?): String = TeamMonth.name(month, locale, monthPattern)

    /** A day, such as October 1, 2027. */
    fun day(unixSeconds: Long?): String = date(unixSeconds, DateFormat.LONG)

    /** A day in short, such as Oct 5, 2027, for a list of teammates. */
    fun shortDay(unixSeconds: Long?): String = date(unixSeconds, DateFormat.MEDIUM)

    private fun date(
        unixSeconds: Long?,
        style: Int,
    ): String =
        unixSeconds
            ?.let { DateFormat.getDateInstance(style, latinDigits(locale)).apply { timeZone = zone }.format(Date(it * 1000)) }
            .orEmpty()

    fun planName(plan: String?): String = string(TeamDialogRules.planName(plan))
}

// ===== The owner's billing =====

/** One row's value in the Billing tab: what it says, and the line under it. */
data class TeamBillLine(
    val title: String,
    val detail: String? = null,
)

/** A teammate who read this month, as the Billing tab lists them. amount is null for a comp, which lists who read. */
data class TeamBillReader(
    val name: String,
    val detail: String,
    val amount: String?,
)

/** This month's teammates who read: the month's name, the server's sentence, each reader, and the total so far. */
data class TeamBillMonth(
    val title: String,
    val sentence: String?,
    val readers: List<TeamBillReader>,
    // TeamBilling.kt: what the 1st's bill charges if nobody leaves, rounded down to whole dollars, and the sum before
    // rounding when it differs. Null for a comp, or with nobody to add up.
    val total: TeamBillLine?,
)

/**
 * The Billing tab as the owner reads it (reader_team.js make_billing_tab), every row already worded. Every row is read
 * only: the plan, its size and its card are changed on the web.
 */
data class TeamBill(
    val plan: String,
    val ended: Boolean,
    val comped: Boolean,
    // TeamBilling.kt: the plan and its rates this month, that NewsBlur comps it, or when it ended.
    val planLine: TeamBillLine,
    val lastPayment: TeamBillLine? = null,
    // TeamBilling.kt: the invoice of the last payment on the web.
    val invoicePath: String? = null,
    val paidThrough: String? = null,
    val comingUp: TeamBillLine? = null,
    val newRates: TeamBillLine? = null,
    val agreed: TeamBillLine? = null,
    val month: TeamBillMonth? = null,
    val lastMonthTitle: String? = null,
    val lastMonth: TeamBillLine? = null,
    // TeamBilling.kt: the team's maximum size and how many people are on it now; null when the answer has no size.
    val maximumSize: TeamBillLine? = null,
    // TeamBilling.kt: the most a month can cost at that size, in the server's words; null for a comp.
    val mostAMonth: String? = null,
)

object TeamBillingRules {
    /**
     * Whether the viewer gets the Billing tab: the owner, whose answers alone carry billing (reader_team.js tabs). It
     * reads the role and the payload and formats nothing, so the tab row can ask on every redraw.
     */
    fun isShown(team: TeamPayload?): Boolean = team != null && team.role == TeamDialogRules.ROLE_OWNER && team.billing != null

    /**
     * The Billing tab, the owner's alone: null for anyone else, whose answers carry no billing (reader_team.js tabs,
     * billing_state). A comp shows that it is free and none of the money; a team whose plan ended shows when. It
     * formats every amount and date, so the dialog builds it only to draw the tab, once for each payload
     * (TeamDialogActivity.kt billFor).
     */
    fun bill(
        team: TeamPayload,
        words: TeamBillingWords,
    ): TeamBill? {
        if (!isShown(team)) return null
        val billing = team.billing ?: return null
        val ended = !team.isActive
        val comped = billing.isComp

        fun money(cents: Long) = words.money(cents, billing.currency)

        var bill =
            TeamBill(
                plan = team.plan,
                ended = ended,
                comped = comped,
                planLine = TeamBillLine(words.planName(team.plan)),
                maximumSize = maximumSize(team, words),
                mostAMonth = billing.mostAMonthMessage.takeUnless { comped },
            )
        when {
            ended ->
                bill =
                    bill.copy(
                        planLine =
                            bill.planLine.copy(
                                detail =
                                    billing.paidThrough?.let { words.string(R.string.team_billing_ended_on, words.day(it)) }
                                        ?: words.string(R.string.team_billing_ended),
                            ),
                    )
            comped -> bill = bill.copy(planLine = bill.planLine.copy(detail = words.string(R.string.team_billing_comped)))
            else -> bill = paidRows(bill, team, billing, words)
        }
        if (!ended && (billing.soFarMessage != null || billing.activeTeammates.isNotEmpty())) {
            val readers =
                billing.activeTeammates.map {
                    TeamBillReader(
                        name = it.username,
                        detail = words.string(R.string.team_billing_first_read, words.shortDay(it.firstReadDate)),
                        amount = if (comped) null else money(it.cents),
                    )
                }
            val total =
                if (comped || readers.isEmpty()) {
                    null
                } else {
                    TeamBillLine(
                        money(billing.teammatesSoFarRoundedCents),
                        if (billing.teammatesSoFarRoundedCents == billing.teammatesSoFarCents) {
                            null
                        } else {
                            words.string(R.string.team_billing_before_rounding, money(billing.teammatesSoFarCents))
                        },
                    )
                }
            bill = bill.copy(month = TeamBillMonth(words.month(billing.month), billing.soFarMessage, readers, total))
        }
        val last = billing.lastMonth
        if (!comped && last != null) {
            val status =
                when (last.status) {
                    "billed" -> words.string(R.string.team_billing_billed_on, money(last.billedCents), words.day(last.billedDate))
                    "open" -> words.string(R.string.team_billing_being_billed, money(last.teammatesCents))
                    "billed_nothing" -> words.string(R.string.team_billing_nothing_billed)
                    // TeamBilling.kt: "failed" (Stripe never billed it) and "waived" (its payment was taken back) were
                    // not charged, and nor is any state this app doesn't know.
                    else -> words.string(R.string.team_billing_not_charged)
                }
            bill = bill.copy(lastMonthTitle = words.month(last.month), lastMonth = TeamBillLine(status, last.message))
        }
        return bill
    }

    // TeamBilling.kt: the rows of a plan that is paid for: this month's rates, the last payment with its invoice, the
    // period paid for, a switch waiting for it to end, newer rates told of, and who agreed to the rates.
    private fun paidRows(
        bill: TeamBill,
        team: TeamPayload,
        billing: TeamBilling,
        words: TeamBillingWords,
    ): TeamBill {
        val payment = billing.lastPayment?.takeIf { it.cents != null }
        val pending = billing.pendingPlan
        val agreed = billing.agreed
        val next = billing.nextRates
        return bill.copy(
            planLine = bill.planLine.copy(detail = billing.rates?.get(team.plan)?.message),
            lastPayment =
                payment?.let {
                    TeamBillLine(
                        words.string(R.string.team_billing_payment_on, words.money(it.cents ?: 0L, billing.currency), words.day(it.date)),
                    )
                },
            invoicePath = payment?.paymentId?.let { "/profile/invoice/$it/" },
            paidThrough = billing.paidThrough?.let { words.day(it) },
            comingUp =
                pending?.let {
                    TeamBillLine(
                        billing.paidThrough?.let { date -> words.string(R.string.team_billing_moves, words.planName(it), words.day(date)) }
                            ?: words.string(R.string.team_plans_moves_month_end, words.planName(it)),
                        words.string(
                            if (TeamPlans.isTeamPlan(it)) R.string.team_billing_moves_keeps else R.string.team_billing_moves_ends_team,
                        ),
                    )
                },
            newRates =
                next?.let { rates ->
                    rates.month?.let { TeamBillLine(words.string(R.string.team_billing_from_month, words.month(it)), rates.message) }
                },
            agreed =
                agreed?.let { terms ->
                    terms.username?.let { username ->
                        TeamBillLine(
                            words.string(R.string.team_billing_agreed_on, username, words.day(terms.date)),
                            terms.seatLimit?.let {
                                words.plural(R.plurals.team_billing_agreed_size, it, it, words.planName(terms.plan ?: team.plan))
                            },
                        )
                    }
                },
        )
    }

    /** The team's maximum size, the owner included, and how many people are on it now; null without a size. */
    fun maximumSize(
        team: TeamPayload,
        words: TeamBillingWords,
    ): TeamBillLine? =
        team.seatLimit?.let {
            TeamBillLine(
                words.plural(R.plurals.team_size_people, it, it),
                words.plural(R.plurals.team_size_on_team_now, team.seatsUsed, team.seatsUsed),
            )
        }

    /**
     * The dialog's bill for the payload on screen, built the first time the Billing tab is drawn for that payload and
     * kept until another payload comes, so a redraw of the tab, or of any other tab, formats nothing again.
     */
    class OncePerPayload<T>(
        private val build: (TeamPayload) -> T,
    ) {
        private var payload: TeamPayload? = null
        private var built: T? = null

        fun get(team: TeamPayload): T? {
            if (payload !== team) {
                built = build(team)
                payload = team
            }
            return built
        }
    }
}

// ===== The profile's team fields and the premium screen's "For teams" row =====

/**
 * The account as the premium screen's team row and the team dialog's links to the web read it: the team fields of the
 * profile the feed list loads (apps/team/models.py team_plan_fields), the rates sold now (team_rates) and where team
 * plans are bought and managed on the web (team_plans_url). Keys that are missing, from a server without team plans,
 * read as no team. ownedInactivePlan is the plan of a team this account owns whose plan has ended.
 */
data class TeamPlanViewer(
    val teamPlan: String? = null,
    val teamRole: String? = null,
    // TeamBilling.kt: the owner's only: "stripe", or "comp" for a team NewsBlur comps.
    val billingProvider: String? = null,
    val paidThrough: Long? = null,
    val pendingPlan: String? = null,
    val isPendingOwner: Boolean = false,
    // TeamBilling.kt: what the teammate asked to take the team over pays from the day they pay, in cents, or null when
    // the profile doesn't say.
    val transferBaseCents: Long? = null,
    val transferTeammateCents: Long? = null,
    val ownedInactivePlan: String? = null,
    val rates: TeamRates? = null,
    // TeamBilling.kt: the web page where this account buys or manages a team plan: the team dialog's Billing tab for the
    // owner of an active team, the upgrade dialog's "For teams" row for everyone else.
    val plansUrl: String? = null,
) {
    val onTeam: Boolean get() = teamPlan != null

    val owner: Boolean get() = teamRole == TeamDialogRules.ROLE_OWNER

    /**
     * Taking the team over costs nothing only when the server says both its prices are 0 (common/team_plans.js
     * take_over_is_free). A price missing from the profile is not a comp: the card then sends the teammate to the
     * web, where the server answers.
     */
    val takeOverIsFree: Boolean get() = transferBaseCents == 0L && transferTeammateCents == 0L

    fun toJson(): String =
        JsonObject()
            .apply {
                addProperty("team_plan", teamPlan)
                addProperty("team_role", teamRole)
                addProperty("team_billing_provider", billingProvider)
                paidThrough?.let { addProperty("team_paid_through", it) }
                addProperty("team_pending_plan", pendingPlan)
                addProperty("team_is_pending_owner", isPendingOwner)
                transferBaseCents?.let { addProperty("team_transfer_base_cents", it) }
                transferTeammateCents?.let { addProperty("team_transfer_teammate_cents", it) }
                addProperty("team_owned_inactive_plan", ownedInactivePlan)
                rates?.let { add("team_rates", Gson().toJsonTree(it)) }
                addProperty("team_plans_url", plansUrl)
            }.toString()

    companion object {
        @JvmStatic
        fun from(profile: JsonObject?): TeamPlanViewer {
            if (profile == null) return TeamPlanViewer()

            fun text(key: String): String? =
                profile
                    .get(key)
                    ?.takeIf { it.isJsonPrimitive }
                    ?.asString
                    ?.takeIf { it.isNotBlank() }

            fun number(key: String) = profile.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asNumber

            return TeamPlanViewer(
                teamPlan = text("team_plan"),
                teamRole = text("team_role"),
                billingProvider = text("team_billing_provider"),
                paidThrough = number("team_paid_through")?.toLong(),
                pendingPlan = text("team_pending_plan"),
                isPendingOwner = profile.get("team_is_pending_owner")?.takeIf { it.isJsonPrimitive }?.asBoolean == true,
                transferBaseCents = number("team_transfer_base_cents")?.toLong(),
                transferTeammateCents = number("team_transfer_teammate_cents")?.toLong(),
                ownedInactivePlan = text("team_owned_inactive_plan"),
                rates = TeamRates.from(profile.get("team_rates")),
                // TeamBilling.kt: only a web page is opened from it.
                plansUrl = text("team_plans_url")?.takeIf { it.startsWith("https://") || it.startsWith("http://") },
            )
        }

        /** The viewer kept with the feed list (PrefsRepo.kt), or no team when nothing was kept. */
        fun parse(stored: String?): TeamPlanViewer =
            try {
                from(stored?.let { JsonParser.parseString(it) as? JsonObject })
            } catch (_: com.google.gson.JsonParseException) {
                TeamPlanViewer()
            }
    }
}

/**
 * What one team card says and does for this account (common/team_plans.js card). Nothing is bought in the app: a card
 * that would buy says what buying on the web does, and the row's button opens the web.
 */
object TeamPlanRules {
    enum class Kind {
        // TeamBilling.kt: on no team: starting one on the web makes this account its owner.
        START,

        // TeamBilling.kt: the owner of a team whose plan ended pays for it again on the web, on its plan or the other.
        RENEW,
        RENEW_ON,

        // TeamBilling.kt: the teammate the owner asked to take the team over pays for its plan on the web; a comp is
        // accepted in the team dialog.
        TAKE_OVER,
        TAKE_OVER_COMPED,

        // TeamBilling.kt: the owner's team plan, with a way to the Billing tab.
        CURRENT,

        // TeamBilling.kt: the owner's other team plan: a team Stripe bills switches on the web, and a comp is changed
        // by NewsBlur.
        OTHER_ON_WEB,
        COMPED,

        // TeamBilling.kt: a manager's or member's team plan, which the owner manages, and the plan they aren't on.
        TEAMMATE,
        TEAMMATE_OTHER,
    }

    /** One team card for this account. date is the team's paid through date, as a Unix time, and pendingPlan a switch waiting. */
    data class Card(
        val plan: String,
        val kind: Kind,
        val provider: String? = null,
        val date: Long? = null,
        val pendingPlan: String? = null,
    )

    fun card(
        plan: String,
        viewer: TeamPlanViewer,
    ): Card {
        val teamPlan = viewer.teamPlan
        if (teamPlan == null) {
            val kind =
                when (viewer.ownedInactivePlan) {
                    null -> Kind.START
                    plan -> Kind.RENEW
                    else -> Kind.RENEW_ON
                }
            return Card(plan, kind)
        }
        if (!viewer.owner) {
            if (viewer.isPendingOwner && plan == teamPlan) {
                return Card(plan, if (viewer.takeOverIsFree) Kind.TAKE_OVER_COMPED else Kind.TAKE_OVER)
            }
            return Card(plan, if (plan == teamPlan) Kind.TEAMMATE else Kind.TEAMMATE_OTHER)
        }
        val provider = viewer.billingProvider
        if (plan == teamPlan) {
            return Card(plan, Kind.CURRENT, provider, viewer.paidThrough, viewer.pendingPlan?.takeIf { it != plan })
        }
        // TeamBilling.kt: a comp, or a team staff set up with nothing billing it, has nothing the web can switch.
        return Card(plan, if (provider in TeamPlans.WEB_PROVIDERS) Kind.OTHER_ON_WEB else Kind.COMPED, provider, viewer.paidThrough)
    }

    /**
     * Whether the row ends in the line that team plans are managed on the web, with its button: for whoever has
     * something to do there (start a team, bring one back, take over one that is paid for, or change a plan Stripe
     * bills), and not for a teammate, who has nothing to change, or a comp's owner, whose plan NewsBlur changes.
     */
    fun offersWeb(viewer: TeamPlanViewer): Boolean {
        if (!viewer.onTeam) return true
        if (viewer.owner) return viewer.billingProvider in TeamPlans.WEB_PROVIDERS
        return viewer.isPendingOwner && !viewer.takeOverIsFree
    }

    /**
     * Whether the row tells a manager or member they can cancel the plan of their own they pay for in Google Play:
     * their team covers Premium Pro, and only the subscriber can cancel a store subscription, so NewsBlur can't.
     * ownPlanRenews is what Google Play says of this Google account's own NewsBlur subscription: null when it holds
     * none or doesn't answer, false when it already ends at the period paid for, which needs nothing.
     */
    fun tellsToCancelOwnPlan(
        viewer: TeamPlanViewer,
        ownPlanRenews: Boolean?,
    ): Boolean = viewer.onTeam && !viewer.owner && ownPlanRenews == true

    /**
     * A card's prices from the rates sold now: the base a month, and the amount for each other teammate who reads a
     * story that month. Null when the profile has no rates for the plan, so no card shows a price the server didn't send.
     */
    fun rates(
        plan: String,
        viewer: TeamPlanViewer,
        locale: Locale,
    ): Pair<String, String>? {
        val rates = viewer.rates ?: return null
        val rate = rates[plan] ?: return null
        val base = rate.baseCents ?: return null
        val teammate = rate.teammateCents ?: return null
        return TeamMoney.text(base, rates.currency, locale) to TeamMoney.text(teammate, rates.currency, locale)
    }

    /**
     * What the teammate asked to take the team over pays from the day they pay, the base and the amount for each other
     * teammate, in the currency the rates are sold in; null when the profile doesn't say.
     */
    fun takeOverPrices(
        viewer: TeamPlanViewer,
        locale: Locale,
    ): Pair<String, String>? {
        val base = viewer.transferBaseCents ?: return null
        val teammate = viewer.transferTeammateCents ?: return null
        val currency = viewer.rates?.currency
        return TeamMoney.text(base, currency, locale) to TeamMoney.text(teammate, currency, locale)
    }
}
