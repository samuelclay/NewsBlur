package com.newsblur.util

import com.newsblur.network.domain.AiCredits
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_UsageBillingFeature.kt: with UsageBillingFeature.kt's switch off, the app names no way to pay
// outside Google Play: no Stripe button, session, invoice link or editable limit, while a reader
// who already has usage billing still sees it. With the switch on everything is back.
class Test_UsageBillingFeature {
    private val offered = AiCredits(included = 50.0, isBillingAvailable = true)
    private val billing = AiCredits(included = 50.0, isBillingAvailable = true, isUsageBilling = true, monthlyLimit = 5.0)
    private val selfHosted = AiCredits(isUnlimited = true, isBillingAvailable = true)

    @Test
    fun test_held_billing_has_no_stripe_path() {
        listOf(offered, billing, selfHosted, null).forEach {
            assertEquals("$it", UsageBillingAction.NONE, UsageBillingFeature.action(it, enabled = false))
            assertFalse("$it", UsageBillingFeature.editsLimit(it, enabled = false))
            assertFalse("$it", UsageBillingFeature.cancels(it, enabled = false))
        }
        assertFalse(UsageBillingFeature.startsStripe(enabled = false))
        assertFalse(UsageBillingFeature.linksInvoices(enabled = false))
    }

    @Test
    fun test_held_billing_still_shows_billing_that_is_on() {
        assertTrue("This month's charges and the limit show read-only", UsageBillingFeature.showsBillingSection(billing, enabled = false))
        assertFalse("Nothing offers it to anyone else", UsageBillingFeature.showsBillingSection(offered, enabled = false))
    }

    @Test
    fun test_billing_switched_on_offers_setup_then_management() {
        assertEquals(UsageBillingAction.SET_UP, UsageBillingFeature.action(offered, enabled = true))
        assertTrue(UsageBillingFeature.showsBillingSection(offered, enabled = true))
        assertTrue("A limit typed before setup caps the very first month", UsageBillingFeature.editsLimit(offered, enabled = true))
        assertFalse(UsageBillingFeature.cancels(offered, enabled = true))

        assertEquals(UsageBillingAction.MANAGE, UsageBillingFeature.action(billing, enabled = true))
        assertTrue(UsageBillingFeature.editsLimit(billing, enabled = true))
        assertTrue(UsageBillingFeature.cancels(billing, enabled = true))

        assertTrue(UsageBillingFeature.startsStripe(enabled = true))
        assertTrue(UsageBillingFeature.linksInvoices(enabled = true))
        assertFalse("A self-hosted server has no billing", UsageBillingFeature.showsBillingSection(selfHosted, enabled = true))
    }

    @Test
    fun test_a_teammate_reads_who_manages_usage_billing_in_place_of_every_control() {
        // Test_UsageBillingFeature.kt: devon's credits on maya's team, as /profile/usage_billing_history sends them.
        val teammate =
            AiCredits.fromUsageCredits(
                com.google.gson.Gson().fromJson(
                    """{"included": 100, "credit_usd": 0.01, "is_billing_available": true, "is_usage_billing": true,
                    "monthly_limit": 5.0, "is_managed_by_team_owner": true}""",
                    com.newsblur.network.domain.CreditsPayload::class.java,
                ),
            )!!
        for (enabled in listOf(true, false)) {
            assertEquals(UsageBillingAction.NONE, UsageBillingFeature.action(teammate, enabled))
            assertFalse(UsageBillingFeature.editsLimit(teammate, enabled))
            assertFalse(UsageBillingFeature.cancels(teammate, enabled))
            assertTrue("The section stays, as the owner's line", UsageBillingFeature.showsBillingSection(teammate, enabled))
        }
        assertTrue(UsageBillingFeature.managedByTeamOwner(teammate))
        assertFalse("A teammate's charges are the owner's own", UsageBillingFeature.showsInvoices(teammate))
        // Test_UsageBillingFeature.kt: with the owner's usage billing off, a teammate still reads who manages it.
        val teammateOff = teammate.copy(isUsageBilling = false, monthlyLimit = null)
        assertTrue(UsageBillingFeature.showsBillingSection(teammateOff, enabled = false))
        assertFalse(
            "The owner sees nothing offered while purchases are held",
            UsageBillingFeature.showsBillingSection(offered, enabled = false),
        )

        // Test_UsageBillingFeature.kt: the owner, with the same credits, keeps every control.
        assertEquals(UsageBillingAction.MANAGE, UsageBillingFeature.action(billing, enabled = true))
        assertFalse(UsageBillingFeature.managedByTeamOwner(billing))
        assertTrue(UsageBillingFeature.showsInvoices(billing))
    }

    @Test
    fun test_can_manage_usage_billing_grants_billing_controls_while_keeping_team_wording() {
        // Flat-team payload: is_managed_by_team_owner stays true for team wording, while
        // can_manage_usage_billing grants billing controls to active teammates.
        val flatTeammate =
            AiCredits.fromUsageCredits(
                com.google.gson.Gson().fromJson(
                    """{"included": 100, "credit_usd": 0.01, "is_billing_available": true, "is_usage_billing": true,
                    "monthly_limit": 5.0, "is_managed_by_team_owner": true, "can_manage_usage_billing": true}""",
                    com.newsblur.network.domain.CreditsPayload::class.java,
                ),
            )!!
        assertTrue("Team wording flag stays true", flatTeammate.isManagedByTeamOwner)
        assertTrue(flatTeammate.allowsBillingManagement)
        assertFalse(UsageBillingFeature.managedByTeamOwner(flatTeammate))
        assertEquals(UsageBillingAction.MANAGE, UsageBillingFeature.action(flatTeammate, enabled = true))
        assertTrue(UsageBillingFeature.editsLimit(flatTeammate, enabled = true))
        assertTrue(UsageBillingFeature.cancels(flatTeammate, enabled = true))
        assertTrue(UsageBillingFeature.showsInvoices(flatTeammate))

        // Explicit can_manage_usage_billing=false blocks billing controls even if team owner flag differs.
        val explicitlyBlocked = flatTeammate.copy(canManageUsageBilling = false)
        assertFalse(explicitlyBlocked.allowsBillingManagement)
        assertTrue(UsageBillingFeature.managedByTeamOwner(explicitlyBlocked))
        assertEquals(UsageBillingAction.NONE, UsageBillingFeature.action(explicitlyBlocked, enabled = true))
        assertFalse(UsageBillingFeature.showsInvoices(explicitlyBlocked))
    }
}
