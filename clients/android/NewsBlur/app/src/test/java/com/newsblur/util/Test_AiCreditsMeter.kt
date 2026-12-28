package com.newsblur.util

import com.newsblur.network.domain.AiCredits
import com.newsblur.network.domain.AiCreditsForecast
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_AiCreditsMeter.kt: the meter measures the month against the reader's own budget, as
// make_meter in media/js/newsblur/reader/reader_ai_credits.js does: the plan's credits alone
// without usage billing, the monthly limit with one, and an open stretch without a limit that a
// little spending never fills.
class Test_AiCreditsMeter {
    private val plan = AiCredits(included = 100.0, used = 40.0)

    private fun zone(
        layout: AiCreditsMeterLayout,
        kind: AiCreditsZoneKind,
    ) = layout.zones.single { it.kind == kind }

    @Test
    fun test_without_usage_billing_the_plan_s_credits_are_the_whole_bar() {
        val layout = AiCreditsMeter.layout(plan.copy(forecast = AiCreditsForecast(credits = 90.0)))!!
        assertEquals(AiCreditsMeterMode.QUOTA, layout.mode)
        val zone = layout.zones.single()
        assertEquals(1.0, zone.share, 0.0)
        assertEquals(0.4, zone.fill, 1e-9)
        assertEquals(0.9, zone.forecast, 1e-9)
        assertEquals(AiCreditsBudgetCaption.Left(60.0), layout.budgetCaption)
        assertNull(layout.planCaption)
        assertNull("A free account has nothing to measure", AiCreditsMeter.layout(AiCredits(included = 0.0, pauseReason = "plan")))
    }

    @Test
    fun test_a_paused_plan_is_a_red_bar_with_none_left() {
        val paused = AiCreditsMeter.layout(plan.copy(used = 100.0, isPaused = true, pauseReason = "credits"))!!
        assertEquals(AiCreditsTone.OUT, paused.tone)
        assertEquals(AiCreditsBudgetCaption.NoneLeft, paused.budgetCaption)
        assertEquals(AiCreditsTone.WARN, AiCreditsMeter.layout(plan.copy(isWarning = true))!!.tone)
    }

    @Test
    fun test_usage_billing_and_one_x_feed_never_fill_the_bar() {
        // A Free reader with usage billing and no limit who followed one X feed: a few posts so far.
        val oneFeed = AiCredits(included = 0.0, used = 3.0, billedCredits = 3.0, isUsageBilling = true)
        val layout = AiCreditsMeter.layout(oneFeed)!!
        assertEquals(AiCreditsMeterMode.OPEN, layout.mode)
        val billing = layout.zones.single()
        assertEquals(1.0, billing.share, 0.0)
        assertTrue("3 of an open span of at least 27 credits: ${billing.fill}", billing.fill < 0.2)
        assertTrue(layout.fadesOut)

        // Even a month far past the pace leaves headroom at the end.
        val heavyMonth = oneFeed.copy(used = 900.0, billedCredits = 900.0, forecast = AiCreditsForecast(credits = 900.0))
        val heavy = AiCreditsMeter.layout(heavyMonth)!!
        assertTrue(heavy.zones.single().fill < 1.0)
    }

    @Test
    fun test_using_up_the_plan_with_usage_billing_is_a_short_full_stretch_not_a_full_bar() {
        val past = plan.copy(used = 130.0, billedCredits = 30.0, isUsageBilling = true)
        val layout = AiCreditsMeter.layout(past)!!
        val planZone = zone(layout, AiCreditsZoneKind.PLAN)
        assertEquals(1.0, planZone.fill, 0.0)
        assertTrue("The plan's stretch is at most half the bar: ${planZone.share}", planZone.share <= 0.5)
        assertTrue(zone(layout, AiCreditsZoneKind.BILLING).fill < 1.0)
        assertEquals(AiCreditsPlanCaption.AllUsed(100.0), layout.planCaption)
    }

    @Test
    fun test_a_monthly_limit_is_the_end_of_the_billing_stretch() {
        // $20 is 2,000 credits; 444 of them are billed.
        val limited = plan.copy(used = 544.0, billedCredits = 444.0, isUsageBilling = true, monthlyLimit = 20.0, creditUsd = 0.01)
        val layout = AiCreditsMeter.layout(limited)!!
        assertEquals(AiCreditsMeterMode.BUDGET, layout.mode)
        assertEquals(0.222, zone(layout, AiCreditsZoneKind.BILLING).fill, 1e-9)
        assertEquals("100 of 2,100 credits keeps the plan's stretch visible", 0.08, zone(layout, AiCreditsZoneKind.PLAN).share, 1e-9)
        val caption = layout.budgetCaption as AiCreditsBudgetCaption.OfLimit
        assertEquals(4.44, caption.billedUsd, 1e-9)
        assertEquals(20.0, caption.limitUsd, 0.0)
    }

    @Test
    fun test_an_open_meter_says_where_the_pace_lands_only_past_what_is_billed() {
        val open = plan.copy(used = 130.0, billedCredits = 30.0, isUsageBilling = true, forecast = AiCreditsForecast(credits = 250.0))
        val pace = AiCreditsMeter.layout(open)!!.budgetCaption as AiCreditsBudgetCaption.BilledWithPace
        assertEquals(0.3, pace.billedUsd, 1e-9)
        assertEquals("250 at this pace is 150 past the plan", 1.5, pace.forecastUsd, 1e-9)
        val steady = open.copy(forecast = AiCreditsForecast(credits = 130.0))
        assertTrue(AiCreditsMeter.layout(steady)!!.budgetCaption is AiCreditsBudgetCaption.Billed)
        val steadyBilling = zone(AiCreditsMeter.layout(steady)!!, AiCreditsZoneKind.BILLING)
        assertEquals("No stripes without a pace past today", 0.0, steadyBilling.forecast, 0.0)
    }
}
