package com.newsblur.subscription

import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.PurchasesResponseListener
import com.newsblur.subscription.PlayTeamStore.PlayOffer
import com.newsblur.subscription.PlayTeamStore.PlayPhase
import io.mockk.every
import io.mockk.mockk
import io.mockk.slot
import io.mockk.verify
import kotlinx.coroutines.async
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

// Test_PlayTeamStore.kt: Google Play as PlayTeamStore.kt reaches it: one connection for every call that needs one, and
// the price a team card shows and sells.
class Test_PlayTeamStore {
    private fun result(code: Int): BillingResult = BillingResult.newBuilder().setResponseCode(code).build()

    @Test
    fun test_calls_made_while_play_is_still_connecting_wait_for_that_one_connection() =
        runTest {
            val client = mockk<BillingClient>(relaxed = true)
            var ready = false
            every { client.isReady } answers { ready }
            val listeners = mutableListOf<BillingClientStateListener>()
            // Test_PlayTeamStore.kt: as Play does, a second start while the first is still setting up is refused at once.
            every { client.startConnection(any()) } answers {
                val listener = firstArg<BillingClientStateListener>()
                if (listeners.isNotEmpty()) {
                    listener.onBillingSetupFinished(result(BillingClient.BillingResponseCode.DEVELOPER_ERROR))
                } else {
                    listeners += listener
                }
            }
            val asked = slot<PurchasesResponseListener>()
            every { client.queryPurchasesAsync(any<com.android.billingclient.api.QueryPurchasesParams>(), capture(asked)) } answers {
                asked.captured.onQueryPurchasesResponse(result(BillingClient.BillingResponseCode.OK), emptyList())
            }
            val store = PlayTeamStore({}) { client }
            // Test_PlayTeamStore.kt: the premium screen opening reads the products' holder and restores at once.
            val load = async { store.purchases() }
            val restore = async { store.purchases() }
            runCurrent()
            ready = true
            listeners.single().onBillingSetupFinished(result(BillingClient.BillingResponseCode.OK))
            runCurrent()
            assertNotNull(load.await())
            assertNotNull(restore.await())
            verify(exactly = 1) { client.startConnection(any()) }
        }

    @Test
    fun test_a_card_shows_and_sells_the_monthly_base_plan_at_the_price_it_renews_at() {
        val base = PlayOffer(null, "base-token", listOf(PlayPhase("$79.99", "P1M", recurring = true)))
        val trial =
            PlayOffer(
                "first-month-free",
                "trial-token",
                listOf(PlayPhase("Free", "P1M", recurring = false), PlayPhase("$79.99", "P1M", recurring = true)),
            )
        val intro = PlayOffer("intro", "intro-token", listOf(PlayPhase("$39.99", "P1M", recurring = false)))
        // Test_PlayTeamStore.kt: Play lists an offer before the base plan when the reader may take it.
        assertEquals(PlayTeamStore.PlayBasePlan("base-token", "$79.99"), PlayTeamStore.monthlyBasePlan(listOf(trial, intro, base)))
        // Test_PlayTeamStore.kt: a base plan whose first phase is a lower price shows the price it renews at.
        val stepped =
            PlayOffer(null, "stepped", listOf(PlayPhase("$59.99", "P1M", recurring = false), PlayPhase("$79.99", "P1M", recurring = true)))
        assertEquals("$79.99", PlayTeamStore.monthlyBasePlan(listOf(stepped))?.price)
        assertNull(PlayTeamStore.monthlyBasePlan(listOf(trial, intro)))
        assertNull(PlayTeamStore.monthlyBasePlan(listOf(PlayOffer(null, "yearly", listOf(PlayPhase("$799", "P1Y", recurring = true))))))
    }
}
