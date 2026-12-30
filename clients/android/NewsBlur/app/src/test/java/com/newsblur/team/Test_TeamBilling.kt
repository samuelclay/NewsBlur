package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.team.TeamPlanRules.Kind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

// Test_TeamBilling.kt: the team dialog's Billing tab and the premium screen's "For teams" row (TeamBilling.kt, the
// web's reader_team.js make_billing_tab and common/team_plans.js card), read from what the server sends
// (billing-p11 contract, apps/team/client_billing.py): every row from the owner's billing, nothing for anyone else, no
// price or size the server didn't send, months on the UTC calendar, and every team purchase on the web.
class Test_TeamBilling {
    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    // Test_TeamBilling.kt: the bill as English reads it, with days in UTC so the dates don't hang on the machine's zone.
    private val words =
        TeamBillingWords(
            strings = { id, args -> TeamStringsXml.string(id, *args) },
            plurals = { id, quantity, args -> TeamStringsXml.plural(id, quantity, *args) },
            locale = Locale.US,
            monthPattern = "MMMM yyyy",
            zone = TimeZone.getTimeZone("UTC"),
        )

    private val rates =
        """{"version": 1, "currency": "usd",
        "team": {"base_cents": 4900, "teammate_cents": 600, "message": "It's $49 a month, plus $6 for each other teammate who reads a story that month."},
        "team_enterprise": {"base_cents": 7900, "teammate_cents": 900, "message": "It's $79 a month, plus $9 for each other teammate who reads a story that month."}}"""

    // Test_TeamBilling.kt: the contract's example, GET /team/ for the owner at 12:00 UTC on October 15, 2027.
    private fun paid(
        lastMonth: String =
            """{"month": "2027-09", "status": "billed", "teammates": 1, "teammates_cents": 200, "billed_cents": 200,
            "billed_date": 1822349100, "message": "In September, 1 teammate read a story, and $2 was billed for them."}""",
        pendingPlan: String = "null",
        nextRates: String = "null",
    ) = """{"currency": "usd", "provider": "stripe", "comped": false, "month": "2027-10", "month_start": 1822348800,
        "month_end": 1825027200, "billed_since": 1821441600, "span_start": 1822348800, "paid_through": 1825027200,
        "last_payment": {"payment_id": 34627, "date": 1822352400, "cents": 5100}, "pending_plan": $pendingPlan,
        "rates": $rates, "offered_rates": $rates, "base_cents": 4900, "teammate_cents": 600, "most_a_month_cents": 7300,
        "most_a_month_message": "At its maximum size of 5 people, the team costs at most $73 a month.",
        "active_teammates": [{"user_id": 168, "username": "ana", "first_read_date": 1822694400, "cents": 600},
                             {"user_id": 169, "username": "ben", "first_read_date": 1823299200, "cents": 425}],
        "teammates_so_far_cents": 1025, "teammates_so_far_rounded_cents": 1000,
        "so_far_message": "So far this month, 2 teammates have read a story: $10 if they stay on the team until the month ends.",
        "last_month": $lastMonth,
        "agreed": {"username": "deskowner", "date": 1796302988, "plan": "team", "rate_version": 1, "seat_limit": 5},
        "next_rates": $nextRates}"""

    // Test_TeamBilling.kt: the demo team's own billing, which NewsBlur comps, with teammates who read this month.
    private val comp =
        """{"currency": "usd", "provider": "comp", "comped": true, "month": "2027-10", "paid_through": null, "last_payment": null,
        "pending_plan": null, "rates": $rates, "offered_rates": $rates, "base_cents": 0, "teammate_cents": 0,
        "most_a_month_cents": 0, "most_a_month_message": null,
        "active_teammates": [{"user_id": 24, "username": "devon", "first_read_date": 1822694400, "cents": 0}],
        "teammates_so_far_cents": 0, "teammates_so_far_rounded_cents": 0, "so_far_message": "So far this month, 1 teammate has read a story.",
        "last_month": {"month": "2027-09", "status": "billed", "teammates": 1, "teammates_cents": 0, "billed_cents": 0, "message": "Comped."},
        "agreed": null, "next_rates": null}"""

    private fun team(
        role: String,
        billing: String? = null,
        status: String = "active",
        size: String = """"seat_limit": 5, """,
    ): TeamPayload =
        requireNotNull(
            TeamPayload.from(
                json(
                    """{"code": 1, "team": {"id": 69651, "name": "deskowner's team", "plan": "team", "status": "$status",
                    $size"seats_used": 4, "can_change_seat_limit": ${role == "owner"}, "role": "$role",
                    ${billing?.let { "\"billing\": $it," } ?: ""}
                    "members": [{"user_id": 167, "username": "deskowner", "role": "owner"},
                                {"user_id": 168, "username": "ana", "role": "manager"},
                                {"user_id": 169, "username": "ben", "role": "member"}]}}""",
                ),
            ),
        )

    private fun bill(team: TeamPayload) = requireNotNull(TeamBillingRules.bill(team, words))

    @Test
    fun test_the_owners_billing_tab_shows_the_servers_billing_row_by_row() {
        val bill = bill(team("owner", paid()))
        assertEquals(
            TeamBillLine("Premium Team", "It's $49 a month, plus $6 for each other teammate who reads a story that month."),
            bill.planLine,
        )
        assertEquals(TeamBillLine("$51 on October 1, 2027"), bill.lastPayment)
        assertEquals("/profile/invoice/34627/", bill.invoicePath)
        // Test_TeamBilling.kt: paid_through is Unix seconds: 00:00 UTC on November 1.
        assertEquals("November 1, 2027", bill.paidThrough)
        assertNull(bill.comingUp)
        assertNull(bill.newRates)
        assertEquals(TeamBillLine("deskowner agreed on December 3, 2026", "For Premium Team, at a maximum size of 5 people"), bill.agreed)
        val month = requireNotNull(bill.month)
        assertEquals("October 2027", month.title)
        assertEquals("So far this month, 2 teammates have read a story: $10 if they stay on the team until the month ends.", month.sentence)
        assertEquals(
            listOf(TeamBillReader("ana", "First read on Oct 5, 2027", "$6"), TeamBillReader("ben", "First read on Oct 12, 2027", "$4.25")),
            month.readers,
        )
        assertEquals(TeamBillLine("$10", "$10.25 before rounding down to whole dollars"), month.total)
        assertEquals("September 2027", bill.lastMonthTitle)
        assertEquals(
            TeamBillLine("$2, billed on October 1, 2027", "In September, 1 teammate read a story, and $2 was billed for them."),
            bill.lastMonth,
        )
        assertEquals(TeamBillLine("5 people", "4 people are on the team now."), bill.maximumSize)
        assertEquals("At its maximum size of 5 people, the team costs at most $73 a month.", bill.mostAMonth)
    }

    @Test
    fun test_amounts_the_server_sends_past_int_cents_are_read_and_written_whole() {
        // Test_TeamBilling.kt: a team of millions of readers bills more cents than an Int holds; the payload must still
        // read, and each amount come out whole.
        val big =
            paid(
                """{"month": "2027-09", "status": "billed", "teammates": 3000000, "teammates_cents": 2200000000,
                "billed_cents": 2200000000, "billed_date": 1822349100, "message": "The server's words."}""",
            ).replace(""""cents": 5100}""", """"cents": 2500002900}""")
                .replace(""""teammates_so_far_cents": 1025""", """"teammates_so_far_cents": 3000000025""")
                .replace(""""teammates_so_far_rounded_cents": 1000""", """"teammates_so_far_rounded_cents": 3000000000""")
        val bill = bill(team("owner", big))
        assertEquals("$25,000,029 on October 1, 2027", bill.lastPayment?.title)
        assertEquals(TeamBillLine("$30,000,000", "$30,000,000.25 before rounding down to whole dollars"), bill.month?.total)
        assertEquals("$22,000,000, billed on October 1, 2027", bill.lastMonth?.title)
    }

    @Test
    fun test_a_comp_shows_that_it_is_free_and_none_of_the_money() {
        val bill = bill(team("owner", comp))
        assertTrue(bill.comped)
        assertEquals("NewsBlur comps this team, so there's nothing to pay.", bill.planLine.detail)
        assertNull(bill.lastPayment)
        assertNull(bill.invoicePath)
        assertNull(bill.paidThrough)
        assertNull(bill.agreed)
        // Test_TeamBilling.kt: who read is listed without what they cost, with no total and no bill for last month.
        val month = requireNotNull(bill.month)
        assertEquals(listOf(TeamBillReader("devon", "First read on Oct 5, 2027", null)), month.readers)
        assertNull(month.total)
        assertNull(bill.lastMonth)
        assertNull(bill.mostAMonth)
        assertEquals(TeamBillLine("5 people", "4 people are on the team now."), bill.maximumSize)
    }

    @Test
    fun test_last_months_bill_reads_as_billed_being_billed_nothing_billed_or_not_charged() {
        fun status(
            status: String,
            billedDate: String = "null",
        ) = bill(
            team(
                "owner",
                paid(
                    """{"month": "2027-09", "status": "$status", "teammates": 2, "teammates_cents": 1000, "billed_cents": 0,
                    "billed_date": $billedDate, "message": "The server's words."}""",
                ),
            ),
        ).lastMonth?.title
        assertEquals("$10, being billed now", status("open"))
        assertEquals("Nothing billed", status("billed_nothing"))
        // Test_TeamBilling.kt: Stripe never billed a failed month, and a waived one's payment was taken back.
        assertEquals("Not charged", status("failed"))
        assertEquals("Not charged", status("waived"))
    }

    @Test
    fun test_a_month_is_named_on_the_utc_calendar_wherever_the_reader_is() {
        val zone = TimeZone.getDefault()
        try {
            // Test_TeamBilling.kt: 00:00 UTC on November 1 is still October in California and already the 1st in Tokyo.
            for (reader in listOf("America/Los_Angeles", "Asia/Tokyo")) {
                TimeZone.setDefault(TimeZone.getTimeZone(reader))
                assertEquals(reader, "November 2027", TeamMonth.name("2027-11", Locale.US, "MMMM yyyy"))
                assertEquals(reader, "January 2027", TeamMonth.name("2027-01", Locale.US, "MMMM yyyy"))
                assertEquals(reader, "October 2027", bill(team("owner", paid())).month?.title)
            }
        } finally {
            TimeZone.setDefault(zone)
        }
        assertEquals("", TeamMonth.name("2027-13", Locale.US, "MMMM yyyy"))
        assertEquals("", TeamMonth.name(null, Locale.US, "MMMM yyyy"))
    }

    @Test
    fun test_every_teammate_gets_the_billing_tab_when_the_server_sends_billing() {
        assertTrue(TeamBillingRules.isShown(team("owner", comp)))
        for (role in listOf("manager", "member")) {
            assertFalse(role, TeamBillingRules.isShown(team(role)))
            assertNull(role, TeamBillingRules.bill(team(role), words))
            // Test_TeamBilling.kt: flat-team principle — any active teammate sees Billing when billing is present.
            assertTrue(role, TeamBillingRules.isShown(team(role, paid())))
            assertNotNull(role, TeamBillingRules.bill(team(role, paid()), words))
        }
    }

    @Test
    fun test_the_team_size_is_the_maximum_the_owner_set_and_never_one_made_up() {
        assertNull(team("member", size = "").seatLimit)
        assertNull(bill(team("owner", comp, size = "")).maximumSize)
        assertEquals(5, team("member").seatLimit)
    }

    @Test
    fun test_a_team_whose_plan_ended_shows_when_and_no_month_in_progress() {
        val bill = bill(team("owner", paid(pendingPlan = "\"pro\""), status = "inactive"))
        assertTrue(bill.ended)
        assertEquals("Ended on November 1, 2027", bill.planLine.detail)
        assertNull(bill.month)
        assertNull(bill.comingUp)
        assertNull(bill.lastPayment)
    }

    @Test
    fun test_a_waiting_switch_and_newer_rates_say_when() {
        val own = bill(team("owner", paid(pendingPlan = "\"pro\"")))
        assertEquals(
            TeamBillLine(
                "Moves to Premium Pro on November 1, 2027",
                "The team ends that day, and everyone on it goes back to their own plan.",
            ),
            own.comingUp,
        )
        val other = bill(team("owner", paid(pendingPlan = "\"team_enterprise\"")))
        assertEquals("The team keeps its current plan until then.", other.comingUp?.detail)
        val next =
            bill(
                team(
                    "owner",
                    paid(
                        nextRates =
                            """{"version": 2, "from_month": 1830297600, "month": "2028-01",
                            "message": "From January 1, 2028, it costs more."}""",
                    ),
                ),
            )
        assertEquals(TeamBillLine("From January 2028", "From January 1, 2028, it costs more."), next.newRates)
    }

    @Test
    fun test_the_bill_is_built_once_for_each_payload() {
        var built = 0
        val once = TeamBillingRules.OncePerPayload { team -> built++.also { TeamBillingRules.bill(team, words) } }
        val first = team("owner", paid())
        once.get(first)
        once.get(first)
        assertEquals(1, built)
        // Test_TeamBilling.kt: every read of the team is a new payload, which is worded again.
        once.get(team("owner", paid()))
        assertEquals(2, built)
    }

    // Test_TeamBilling.kt: the profile's team fields as the feed list sends them (apps/team/models.py
    // team_plan_fields), read back as the app keeps them between loads (PrefsRepo.kt).
    private fun viewer(
        plan: String? = null,
        role: String? = null,
        provider: String? = null,
        pendingOwner: Boolean = false,
        transfer: String = """"team_transfer_base_cents": null, "team_transfer_teammate_cents": null""",
        ownedInactive: String? = null,
        teamRates: String = rates,
    ): TeamPlanViewer {
        fun quoted(value: String?) = value?.let { "\"$it\"" } ?: "null"
        return TeamPlanViewer.parse(
            TeamPlanViewer
                .from(
                    json(
                        """{"is_pro": true, "team_plan": ${quoted(plan)}, "team_role": ${quoted(role)},
                        "team_billing_provider": ${quoted(provider)}, "team_paid_through": 1825027200,
                        "team_pending_plan": null, "team_is_pending_owner": $pendingOwner, $transfer,
                        "team_owned_inactive_plan": ${quoted(ownedInactive)}, "team_rates": $teamRates,
                        "team_plans_url": "https://newsblur.example/?next=premium&plan=teams"}""",
                    ),
                ).toJson(),
        )
    }

    private fun kinds(viewer: TeamPlanViewer) = TeamPlans.PLANS.map { TeamPlanRules.card(it, viewer).kind }

    @Test
    fun test_the_team_cards_show_the_servers_rates_and_send_every_purchase_to_the_web() {
        val none = viewer()
        assertEquals("$49" to "$6", TeamPlanRules.rates(TeamPlans.TEAM, none, Locale.US))
        assertEquals("$79" to "$9", TeamPlanRules.rates(TeamPlans.TEAM_ENTERPRISE, none, Locale.US))
        assertEquals("https://newsblur.example/?next=premium&plan=teams", none.plansUrl)
        // Test_TeamBilling.kt: a profile without rates shows no price at all.
        assertNull(TeamPlanRules.rates(TeamPlans.TEAM, viewer(teamRates = "null"), Locale.US))

        assertEquals(listOf(Kind.START, Kind.START), kinds(none))
        assertEquals(listOf(Kind.RENEW, Kind.RENEW_ON), kinds(viewer(ownedInactive = "team")))
        assertEquals(listOf(Kind.CURRENT, Kind.OTHER_ON_WEB), kinds(viewer("team", "owner", "stripe")))
        // Test_TeamBilling.kt: maya, the demo team's owner, whose team is comped.
        assertEquals(listOf(Kind.CURRENT, Kind.COMPED), kinds(viewer("team", "owner", "comp")))
        // Test_TeamBilling.kt: flat-team principle — any teammate can manage billing on the web when Stripe bills it.
        assertEquals(listOf(Kind.CURRENT, Kind.OTHER_ON_WEB), kinds(viewer("team", "member", "stripe")))
        assertEquals(listOf(Kind.CURRENT, Kind.COMPED), kinds(viewer("team", "member", "comp")))

        // Test_TeamBilling.kt: whoever has something to buy or change goes to the web; a comp doesn't.
        assertTrue(TeamPlanRules.offersWeb(none))
        assertTrue(TeamPlanRules.offersWeb(viewer(ownedInactive = "team")))
        assertTrue(TeamPlanRules.offersWeb(viewer("team", "owner", "stripe")))
        assertTrue(TeamPlanRules.offersWeb(viewer("team", "member", "stripe")))
        assertFalse(TeamPlanRules.offersWeb(viewer("team", "owner", "comp")))
        assertFalse(TeamPlanRules.offersWeb(viewer("team", "member", "comp")))
    }

    @Test
    fun test_a_teammate_is_told_to_cancel_only_an_own_google_play_plan_that_still_renews() {
        for (role in listOf("manager", "member")) {
            assertTrue(role, TeamPlanRules.tellsToCancelOwnPlan(viewer("team", role), ownPlanRenews = true))
            // Test_TeamBilling.kt: a plan that already ends at the period paid for needs nothing, and nor does one
            // Google Play doesn't answer for.
            assertFalse(role, TeamPlanRules.tellsToCancelOwnPlan(viewer("team", role), ownPlanRenews = false))
            assertFalse(role, TeamPlanRules.tellsToCancelOwnPlan(viewer("team", role), ownPlanRenews = null))
        }
        // Test_TeamBilling.kt: the owner pays for the team, and an account on no team has no team covering its plan.
        assertFalse(TeamPlanRules.tellsToCancelOwnPlan(viewer("team", "owner", "stripe"), ownPlanRenews = true))
        assertFalse(TeamPlanRules.tellsToCancelOwnPlan(viewer(), ownPlanRenews = true))
    }

    @Test
    fun test_taking_over_is_free_only_when_the_profile_says_both_prices_are_0() {
        val paid =
            viewer(
                "team",
                "member",
                pendingOwner = true,
                transfer = """"team_transfer_base_cents": 5500, "team_transfer_teammate_cents": 700""",
            )
        assertEquals(listOf(Kind.TAKE_OVER, Kind.COMPED), kinds(paid))
        assertEquals("$55" to "$7", TeamPlanRules.takeOverPrices(paid, Locale.US))
        assertTrue(TeamPlanRules.offersWeb(paid))
        val comp =
            viewer(
                "team",
                "member",
                pendingOwner = true,
                transfer = """"team_transfer_base_cents": 0, "team_transfer_teammate_cents": 0""",
            )
        assertEquals(listOf(Kind.TAKE_OVER_COMPED, Kind.COMPED), kinds(comp))
        assertFalse(TeamPlanRules.offersWeb(comp))
        // Test_TeamBilling.kt: a profile that doesn't say what the take over costs is not a comp: it goes to the web.
        val unpriced = viewer("team", "member", pendingOwner = true)
        assertEquals(Kind.TAKE_OVER, TeamPlanRules.card(TeamPlans.TEAM, unpriced).kind)
        assertTrue(TeamPlanRules.offersWeb(unpriced))
        assertNull(TeamPlanRules.takeOverPrices(unpriced, Locale.US))
    }
}
