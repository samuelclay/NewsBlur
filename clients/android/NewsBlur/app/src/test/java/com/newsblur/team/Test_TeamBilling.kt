package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.team.TeamBillingRules.Action
import com.newsblur.team.TeamPlanRules.Kind
import com.newsblur.team.TeamPurchases.Verdict
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamBilling.kt: the team dialog's Billing tab and the premium screen's "For teams" row (TeamBilling.kt, the
// web's reader_team.js billing_state and common/team_plans.js card), and buying a team plan (TeamPurchases.kt) against
// a stand-in Google Play and a stand-in server: what is sent, what each answer does, and that a purchase is never lost
// and never bought twice.
class Test_TeamBilling {
    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    // Test_TeamBilling.kt: the demo team as GET /team/ answers it, with the viewer's role and the owner's billing.
    private fun team(
        role: String,
        billing: String = "null",
        status: String = "active",
    ): TeamPayload =
        requireNotNull(
            TeamPayload.from(
                json(
                    """{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch", "plan": "team", "status": "$status",
                    "seat_limit": 10, "seats_used": 5, "role": "$role", "billing": $billing,
                    "members": [{"user_id": 23, "username": "maya", "role": "owner"},
                                {"user_id": 24, "username": "devon", "role": "manager"}]}}""",
                ),
            ),
        )

    private fun billing(
        provider: String,
        pendingPlan: String? = null,
        price: String = "79",
    ) = """{"provider": "$provider", "comped": ${provider == "comp"}, "paid_through": "2026-12-31 08:00:00",
        "pending_plan": ${pendingPlan?.let { "\"$it\"" } ?: "null"}, "monthly_price": $price}"""

    @Test
    fun test_the_owners_billing_tab_offers_a_change_only_where_the_plan_is_managed() {
        val play = TeamBillingRules.tab(team("owner", billing("play", price = "\"79.99\"")))
        assertEquals(listOf(Action.MANAGE_PLAY, Action.CHANGE_PLAN), play.actions)
        assertEquals("79.99", play.price)
        assertEquals(listOf(Action.OPEN_WEB), TeamBillingRules.tab(team("owner", billing("stripe"))).actions)
        assertEquals(listOf(Action.OPEN_WEB), TeamBillingRules.tab(team("owner", billing("paypal"))).actions)
        // Test_TeamBilling.kt: a plan the App Store bills is changed there; this app has nothing to offer for it.
        assertEquals(emptyList<TeamBillingRules.Action>(), TeamBillingRules.tab(team("owner", billing("app_store"))).actions)
        val comped = TeamBillingRules.tab(team("owner", """{"provider": "stripe", "comped": true, "monthly_price": 0}"""))
        assertEquals(TeamPlans.PROVIDER_COMP, comped.provider)
        assertTrue(comped.actions.isEmpty())
        assertNull(comped.paidThrough)
        // Test_TeamBilling.kt: an ended team is brought back by paying again, whoever billed it.
        val ended = TeamBillingRules.tab(team("owner", billing("play", pendingPlan = "pro"), status = "inactive"))
        assertEquals(listOf(Action.RENEW), ended.actions)
        assertNull(ended.pending)
        // Test_TeamBilling.kt: a switch down to a plan of the owner's own ends the team; to the other team plan, it doesn't.
        assertEquals(
            TeamBillingRules.Pending("pro", endsTeam = true),
            TeamBillingRules.tab(team("owner", billing("stripe", "pro"))).pending,
        )
        assertEquals(
            TeamBillingRules.Pending("team", endsTeam = false),
            TeamBillingRules.tab(team("owner", billing("play", "team"))).pending,
        )
        // Test_TeamBilling.kt: more than 10 seats are priced with NewsBlur, which the tab says instead of a price.
        assertNull(TeamBillingRules.tab(team("owner", billing("stripe", price = "null"))).price)
    }

    @Test
    fun test_a_teammates_billing_tab_names_the_owner_and_the_plan_with_nothing_to_change() {
        for (role in listOf("manager", "member")) {
            val tab = TeamBillingRules.tab(team(role))
            assertFalse(tab.owner)
            assertEquals("maya", tab.ownerName)
            assertTrue(tab.actions.isEmpty())
        }
        assertTrue(TeamBillingRules.tab(team("member", status = "inactive")).ended)
        // Test_TeamBilling.kt: only the owner's own role draws the owner's tab, whatever the payload carries.
        assertFalse(TeamBillingRules.tab(team("manager", billing("play"))).owner)
    }

    // Test_TeamBilling.kt: the profile's team fields as the feed list sends them (apps/team/models.py
    // team_plan_fields).
    private fun viewer(
        plan: String? = null,
        role: String? = null,
        provider: String? = null,
        pendingPlan: String? = null,
        pendingOwner: Boolean = false,
        transferPrice: String = "null",
        ownedInactive: String? = null,
    ): TeamPlanViewer {
        fun quoted(value: String?) = value?.let { "\"$it\"" } ?: "null"
        return TeamPlanViewer.from(
            json(
                """{"is_pro": true, "team_plan": ${quoted(plan)}, "team_role": ${quoted(role)},
                "team_billing_provider": ${quoted(provider)}, "team_paid_through": 1798700000,
                "team_pending_plan": ${quoted(pendingPlan)}, "team_is_pending_owner": $pendingOwner,
                "team_transfer_monthly_price": $transferPrice, "team_owned_inactive_plan": ${quoted(ownedInactive)}}""",
            ),
        )
    }

    private fun kinds(
        viewer: TeamPlanViewer,
        playTeamHere: Boolean = false,
    ) = TeamPlans.PLANS.map { TeamPlanRules.card(it, viewer, playTeamHere).kind }

    @Test
    fun test_each_account_sees_the_team_cards_it_can_use() {
        assertEquals(listOf(Kind.START, Kind.START), kinds(viewer()))
        assertTrue(TeamPlanRules.card(TeamPlans.TEAM, viewer(), ownPlayPlan = true).prorated)
        assertEquals(listOf(Kind.RENEW, Kind.RENEW_ON), kinds(viewer(ownedInactive = "team")))
        // Test_TeamBilling.kt: maya, the demo team's owner, whose team is comped.
        assertEquals(listOf(Kind.CURRENT, Kind.COMPED), kinds(viewer("team", "owner", "comp")))
        assertEquals(listOf(Kind.CURRENT, Kind.SWITCH_UP), kinds(viewer("team", "owner", "play"), playTeamHere = true))
        assertEquals(listOf(Kind.SWITCH_DOWN, Kind.CURRENT), kinds(viewer("team_enterprise", "owner", "play"), playTeamHere = true))
        // Test_TeamBilling.kt: a Play team whose subscription another Google account holds is changed there.
        assertEquals(listOf(Kind.CURRENT, Kind.STORE), kinds(viewer("team", "owner", "play")))
        assertEquals(listOf(Kind.CURRENT, Kind.STORE), kinds(viewer("team", "owner", "app_store")))
        assertEquals(listOf(Kind.CURRENT, Kind.WEB), kinds(viewer("team", "owner", "stripe")))
        val scheduled =
            TeamPlans.PLANS.map {
                TeamPlanRules.card(
                    it,
                    viewer("team_enterprise", "owner", "play", pendingPlan = "team"),
                    true,
                )
            }
        assertEquals(listOf(Kind.SWITCH_SCHEDULED, Kind.CURRENT), scheduled.map { it.kind })
        assertEquals("team", scheduled[1].pendingPlan)
        // Test_TeamBilling.kt: devon and priya read their team's plan and are offered nothing to buy.
        assertEquals(listOf(Kind.TEAMMATE, Kind.TEAMMATE_OTHER), kinds(viewer("team", "manager")))
        assertEquals(listOf(Kind.TEAMMATE, Kind.TEAMMATE_OTHER), kinds(viewer("team", "member")))
        // Test_TeamBilling.kt: a server without team plans sends none of the keys, which reads as no team.
        assertEquals(listOf(Kind.START, Kind.START), kinds(TeamPlanViewer.from(json("""{"is_pro": false}"""))))
    }

    @Test
    fun test_taking_over_a_team_that_is_paid_for_is_buying_its_plan_and_a_comp_is_accepted_in_the_dialog() {
        assertEquals(
            listOf(Kind.TAKE_OVER, Kind.TEAMMATE_OTHER),
            kinds(viewer("team", "member", pendingOwner = true, transferPrice = "\"79.99\"")),
        )
        assertTrue(TeamPlanRules.card(TeamPlans.TEAM, viewer("team", "member", pendingOwner = true, transferPrice = "79")).buys)
        assertEquals(
            listOf(Kind.TAKE_OVER_COMPED, Kind.TEAMMATE_OTHER),
            kinds(viewer("team", "manager", pendingOwner = true, transferPrice = "0")),
        )
        assertFalse(TeamPlanRules.card(TeamPlans.TEAM, viewer("team", "manager", pendingOwner = true, transferPrice = "0")).buys)
    }

    // ===== Buying =====

    private class StandInStore : TeamStore {
        var sells: TeamStoreProducts = TeamStoreProducts.Found(mapOf("team" to "$79.99", "team_enterprise" to "$129.99"))
        var answersProducts = true
        var result: TeamStoreResult = TeamStoreResult.Cancelled
        val bought = mutableListOf<Triple<String, String, TeamStoreReplacement?>>()
        val held = mutableListOf<TeamStorePurchase>()
        val acknowledged = mutableListOf<String>()
        var own: TeamStoreOwnPlan? = null

        override suspend fun products(): TeamStoreProducts {
            if (!answersProducts) awaitCancellation()
            return sells
        }

        override suspend fun buy(
            plan: String,
            accountId: String,
            replacing: TeamStoreReplacement?,
        ): TeamStoreResult {
            bought += Triple(plan, accountId, replacing)
            (result as? TeamStoreResult.Purchased)?.let { held += it.purchase }
            return result
        }

        override suspend fun purchases(): List<TeamStorePurchase> = held.toList()

        override suspend fun acknowledge(purchase: TeamStorePurchase): Boolean {
            acknowledged += purchase.token
            held.replaceAll { if (it.token == purchase.token) it.copy(acknowledged = true) else it }
            return true
        }

        override suspend fun ownPlan(): TeamStoreOwnPlan? = own
    }

    private class StandInServer : TeamPurchaseServer {
        var check: TeamApi.Answer =
            TeamApi.Answer(
                1,
                null,
                null,
                JsonParser.parseString("""{"code": 1, "obfuscated_account_id": "a1b2"}""").asJsonObject,
            )
        var gate: CompletableDeferred<Unit>? = null
        val answers = ArrayDeque<TeamApi.Answer>()
        var checks = 0
        val sent = mutableListOf<String>()

        override suspend fun check(): TeamApi.Answer {
            checks++
            gate?.await()
            return check
        }

        override suspend fun send(purchase: TeamStorePurchase): TeamApi.Answer {
            sent += purchase.token
            return answers.removeFirst()
        }
    }

    // Test_TeamBilling.kt: the refused tokens as the app's preferences keep them, which a restart leaves in place.
    private class Kept : TeamRefusals {
        var tokens = emptySet<String>()

        override fun refused(): Set<String> = tokens

        override fun remember(tokens: Set<String>) {
            this.tokens = tokens
        }
    }

    private class Heard : TeamPurchases.Listener {
        val applied = mutableListOf<Boolean>()

        override fun changed() = Unit

        override fun applied(
            profile: JsonObject,
            pressedHere: Boolean,
        ) {
            applied += pressedHere
        }
    }

    private val profile = """{"code": 1, "is_pro": true, "team_plan": "team", "team_role": "owner", "team_billing_provider": "play"}"""

    private fun applied() = TeamApi.Answer(1, null, null, json(profile))

    private fun refused(reason: String) = TeamApi.Answer(-1, reason, "The server's words for $reason.", json("""{"code": -1}"""))

    private val noAnswer = TeamApi.Answer(null, null, null, null)

    private fun bought(token: String = "token-1") = TeamStorePurchase(token, "nb.premium.team.79", "GPA.1", acknowledged = false)

    @Test
    fun test_the_server_is_asked_before_the_store_and_a_refusal_buys_nothing() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val heard = Heard()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), heard)
            server.check = refused("on_team")
            purchases.buy("team")
            runCurrent()
            assertTrue(store.bought.isEmpty())
            assertEquals(TeamPurchases.Note.Refused("team", "The server's words for on_team."), purchases.note)
            server.check = noAnswer
            purchases.buy("team")
            runCurrent()
            assertEquals(TeamPurchases.Note.Refused("team", null), purchases.note)
            assertTrue(store.bought.isEmpty())
            // Test_TeamBilling.kt: allowed, the store sells it with the account id the server gave, one press at a time.
            server.check = TeamApi.Answer(1, null, null, json("""{"code": 1, "obfuscated_account_id": "a1b2"}"""))
            server.gate = CompletableDeferred()
            val own = TeamStoreReplacement("own-token", atOnce = true)
            purchases.buy("team_enterprise", own)
            purchases.buy("team")
            runCurrent()
            assertEquals(3, server.checks)
            server.gate?.complete(Unit)
            runCurrent()
            assertEquals(listOf(Triple("team_enterprise", "a1b2", own)), store.bought)
            assertTrue(purchases.canBuy)
        }

    @Test
    fun test_a_cancelled_pending_or_failed_purchase_sends_nothing() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), Heard())
            store.result = TeamStoreResult.Cancelled
            purchases.buy("team")
            runCurrent()
            assertNull(purchases.note)
            store.result = TeamStoreResult.Pending
            purchases.buy("team")
            runCurrent()
            assertEquals(TeamPurchases.Note.Pending("team"), purchases.note)
            store.result = TeamStoreResult.Failed
            purchases.buy("team_enterprise")
            runCurrent()
            assertEquals(TeamPurchases.Note.Failed("team_enterprise"), purchases.note)
            assertTrue(server.sent.isEmpty())
            assertTrue(store.acknowledged.isEmpty())
            assertTrue(purchases.canBuy)
        }

    @Test
    fun test_without_the_products_the_row_says_so_and_a_store_that_doesnt_answer_never_leaves_it_loading() =
        runTest {
            val store = StandInStore()
            val purchases = TeamPurchases(store, StandInServer(), this, { "25" }, Kept(), Heard())
            store.sells = TeamStoreProducts.NotForSale
            purchases.load()
            runCurrent()
            assertEquals(TeamStoreProducts.NotForSale, purchases.products)
            store.answersProducts = false
            purchases.load()
            runCurrent()
            assertNull(purchases.products)
            advanceTimeBy(TeamPurchases.STORE_TIMEOUT_MILLIS + 1)
            runCurrent()
            assertEquals(TeamStoreProducts.Unreachable, purchases.products)
            // Test_TeamBilling.kt: the store saying at the press that it sells no such product buys nothing.
            store.answersProducts = true
            store.sells = TeamStoreProducts.Found(mapOf("team" to "$79.99"))
            purchases.load()
            store.result = TeamStoreResult.NotForSale
            purchases.buy("team")
            runCurrent()
            assertEquals(TeamStoreProducts.NotForSale, purchases.products)
            assertTrue(purchases.canBuy)
        }

    @Test
    fun test_a_purchase_is_finished_only_once_the_server_has_answered_for_good_and_waits_for_it_until_then() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val heard = Heard()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), heard)
            store.result = TeamStoreResult.Purchased(bought())
            server.answers += noAnswer
            purchases.buy("team")
            runCurrent()
            assertTrue(store.acknowledged.isEmpty())
            assertEquals(TeamPurchases.Note.Waiting, purchases.note)
            assertEquals("token-1", purchases.waiting?.token)
            // Test_TeamBilling.kt: while it waits, nothing can be bought again, and a press asks nothing.
            assertFalse(purchases.canBuy)
            purchases.buy("team")
            runCurrent()
            assertEquals(1, server.checks)
            assertEquals(1, store.bought.size)
            server.answers += refused("verify_later")
            purchases.tryAgain()
            runCurrent()
            assertTrue(store.acknowledged.isEmpty())
            assertFalse(purchases.canBuy)
            // Test_TeamBilling.kt: the same purchase, sent again, is applied: finished once, and it opens nothing.
            server.answers += applied()
            purchases.tryAgain()
            runCurrent()
            assertEquals(listOf("token-1", "token-1", "token-1"), server.sent)
            assertEquals(listOf("token-1"), store.acknowledged)
            assertEquals(listOf(false), heard.applied)
            assertTrue(purchases.canBuy)
            assertNull(purchases.waiting)
        }

    @Test
    fun test_an_applied_purchase_is_finished_and_one_refused_for_good_is_left_for_google_play_to_refund() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val heard = Heard()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), heard)
            store.result = TeamStoreResult.Purchased(bought("started"))
            server.answers += applied()
            purchases.buy("team")
            runCurrent()
            assertEquals(listOf("started"), store.acknowledged)
            assertEquals(listOf(true), heard.applied)
            // Test_TeamBilling.kt: refused for good, it started nothing: never finished, so Google Play refunds it, which
            // the row says with the server's words, and the buttons come back.
            store.result = TeamStoreResult.Purchased(bought("comped"))
            server.answers += refused("comped")
            purchases.buy("team_enterprise")
            runCurrent()
            assertEquals(listOf("started"), store.acknowledged)
            assertEquals(TeamPurchases.Note.Refused("team_enterprise", "The server's words for comped.", refunds = true), purchases.note)
            assertEquals(listOf(true), heard.applied)
            assertTrue(purchases.canBuy)
        }

    @Test
    fun test_a_purchase_refused_for_good_is_never_sent_again_even_after_a_restart() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val kept = Kept()
            val first = TeamPurchases(store, server, this, { "25" }, kept, Heard())
            store.result = TeamStoreResult.Purchased(bought("on another team"))
            server.answers += refused("on_team")
            first.buy("team")
            runCurrent()
            first.resume()
            runCurrent()
            assertEquals(listOf("on another team"), server.sent)
            // Test_TeamBilling.kt: the app starts again while Play still lists the purchase, unrefunded.
            val restarted = TeamPurchases(store, server, this, { "25" }, kept, Heard())
            restarted.resume()
            restarted.restore(viewer())
            runCurrent()
            assertEquals(listOf("on another team"), server.sent)
            assertTrue(store.acknowledged.isEmpty())
            // Test_TeamBilling.kt: once Play refunds it and lists it no more, its token goes too.
            store.held.clear()
            restarted.resume()
            runCurrent()
            assertTrue(kept.tokens.isEmpty())
            // Test_TeamBilling.kt: one the server reads as ended has nothing left to refund, so the row doesn't say so.
            store.result = TeamStoreResult.Purchased(bought("ended"))
            server.answers += refused("ended")
            restarted.buy("team")
            runCurrent()
            assertEquals(TeamPurchases.Note.Refused("team", "The server's words for ended."), restarted.note)
        }

    @Test
    fun test_buying_again_while_google_play_still_holds_a_purchase_says_why_nothing_was_sold() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val kept = Kept()
            val purchases = TeamPurchases(store, server, this, { "25" }, kept, Heard())
            store.held += bought("being refunded")
            kept.tokens = setOf("being refunded")
            store.result = TeamStoreResult.AlreadyOwned
            purchases.buy("team")
            runCurrent()
            assertEquals(TeamPurchases.Note.Refunding("team"), purchases.note)
            assertTrue(server.sent.isEmpty())
            assertTrue(purchases.canBuy)
            // Test_TeamBilling.kt: a plan this Google account holds that wasn't refused is sent to the server again.
            store.held.clear()
            store.held += bought("held elsewhere")
            server.answers += applied()
            purchases.buy("team")
            runCurrent()
            assertEquals(TeamPurchases.Note.AlreadyOwned("team"), purchases.note)
            assertEquals(listOf("held elsewhere"), server.sent)
        }

    @Test
    fun test_a_purchase_for_another_account_stays_unfinished_for_that_account_to_send() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            var account = "25"
            val purchases = TeamPurchases(store, server, this, { account }, Kept(), Heard())
            store.result = TeamStoreResult.Purchased(bought("theirs"))
            server.answers += refused("other_account")
            purchases.buy("team")
            runCurrent()
            assertTrue(store.acknowledged.isEmpty())
            assertTrue(purchases.canBuy)
            purchases.resume()
            runCurrent()
            assertEquals(listOf("theirs"), server.sent)
            // Test_TeamBilling.kt: the account it was bought for signs in here, and it is sent for them.
            account = "31"
            server.answers += applied()
            purchases.resume()
            runCurrent()
            assertEquals(listOf("theirs", "theirs"), server.sent)
            assertEquals(listOf("theirs"), store.acknowledged)
        }

    @Test
    fun test_purchases_the_server_hasnt_confirmed_are_sent_at_the_next_feed_list_load_once_and_open_nothing() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val heard = Heard()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), heard)
            store.held += bought("unconfirmed")
            store.held += bought("confirmed").copy(acknowledged = true)
            store.held += bought("held for payment").copy(pending = true)
            store.held += TeamStorePurchase("own plan", "nb.premium.pro.299", "GPA.2", acknowledged = false)
            server.answers += applied()
            purchases.resume()
            purchases.resume()
            runCurrent()
            assertEquals(listOf("unconfirmed"), server.sent)
            assertEquals(listOf("unconfirmed"), store.acknowledged)
            assertEquals(listOf(false), heard.applied)
            purchases.resume()
            runCurrent()
            assertEquals(listOf("unconfirmed"), server.sent)
        }

    @Test
    fun test_restore_finds_a_team_plan_this_google_account_holds_for_an_account_on_no_team() =
        runTest {
            val store = StandInStore()
            val server = StandInServer()
            val purchases = TeamPurchases(store, server, this, { "25" }, Kept(), Heard())
            store.held += bought("from another device").copy(acknowledged = true)
            purchases.restore(viewer("team", "owner", "play"))
            runCurrent()
            assertTrue(server.sent.isEmpty())
            server.answers += applied()
            purchases.restore(viewer())
            runCurrent()
            assertEquals(listOf("from another device"), server.sent)
        }

    @Test
    fun test_each_answer_of_the_purchase_endpoint_is_read_as_the_server_means_it() {
        assertEquals(Verdict.APPLIED, TeamPurchases.verdict(applied()))
        assertEquals(Verdict.LATER, TeamPurchases.verdict(noAnswer))
        assertEquals(Verdict.LATER, TeamPurchases.verdict(refused("verify_later")))
        assertEquals(Verdict.OTHER_ACCOUNT, TeamPurchases.verdict(refused("other_account")))
        for (reason in listOf("ended", "on_team", "comped", "not_verified", "unknown_product")) {
            assertEquals(reason, Verdict.REFUSED, TeamPurchases.verdict(refused(reason)))
        }
        assertEquals(
            listOf("order_id" to "GPA.1", "product_id" to "nb.premium.team.79", "purchase_token" to "token-1"),
            TeamRequests.savePlayPurchase(bought()).params,
        )
    }
}
