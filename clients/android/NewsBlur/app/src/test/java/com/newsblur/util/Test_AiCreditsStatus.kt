package com.newsblur.util

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.newsblur.network.domain.AiCredits
import com.newsblur.network.domain.AiCreditsForecast
import com.newsblur.network.domain.CreditsEnvelope
import com.newsblur.network.domain.PlanCredits
import com.newsblur.network.domain.UsageCreditPrices
import com.newsblur.network.domain.XFeedsUsage
import com.newsblur.team.TeamPlanViewer
import com.newsblur.team.TeamStringsXml
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

// Test_AiCreditsStatus.kt: apps/analyzer/ai_credits.py's month maps onto one credit state, each
// pause or warning offers what media/js/newsblur/reader/reader_ai_credits.js describe() offers and
// nothing that leads to Stripe while UsageBillingFeature.kt holds usage billing, and every price
// or plan amount on screen comes from the payload.
class Test_AiCreditsStatus {
    private val plans = PlanCredits(premium = 10.0, archive = 100.0, pro = 1000.0)
    private val prices =
        UsageCreditPrices(
            creditUsd = 0.01,
            textStoriesPerCredit = 50.0,
            imageStoriesPerCredit = 10.0,
            xPostCredits = 1.0,
            xMediaPostCredits = 2.0,
            xQuotedPostCredits = 1.0,
        )
    private val forecast = AiCreditsForecast(credits = 121.0, creditsPerDay = 4.0, runsOutOn = "2026-11-27", overageUsd = 0.21)
    private val free = AiCredits(included = 0.0, isPaused = true, pauseReason = "plan", isBillingAvailable = true)
    private val running = AiCredits(included = 100.0, used = 24.68, isBillingAvailable = true, prices = prices, planCredits = plans)
    private val warning = running.copy(used = 84.0, isWarning = true, forecast = forecast)
    private val pausedCredits = running.copy(used = 100.0, isWarning = true, isPaused = true, pauseReason = "credits", forecast = forecast)
    private val billing = running.copy(used = 174.0, billedCredits = 74.0, isUsageBilling = true, forecast = forecast)
    private val pausedLimit = billing.copy(monthlyLimit = 0.74, isPaused = true, pauseReason = "limit")
    private val unlimited = AiCredits(isUnlimited = true)

    @Test
    fun test_each_server_state_is_one_credit_state() {
        assertEquals(AiCreditsStage.FREE, AiCreditsStatus.stage(free))
        assertEquals(AiCreditsStage.RUNNING, AiCreditsStatus.stage(running))
        assertEquals(AiCreditsStage.WARNING, AiCreditsStatus.stage(warning))
        assertEquals(AiCreditsStage.PAUSED_CREDITS, AiCreditsStatus.stage(pausedCredits))
        assertEquals(AiCreditsStage.USAGE_BILLING, AiCreditsStatus.stage(billing))
        assertEquals(AiCreditsStage.PAUSED_LIMIT, AiCreditsStatus.stage(pausedLimit))
        assertEquals(AiCreditsStage.HIDDEN, AiCreditsStatus.stage(unlimited))
        assertEquals("Nothing synced yet", AiCreditsStage.HIDDEN, AiCreditsStatus.stage(null))
        assertEquals(
            "A pause this build doesn't know still reads as paused",
            AiCreditsStage.PAUSED_CREDITS,
            AiCreditsStatus.stage(running.copy(isPaused = true, pauseReason = "abuse")),
        )
        // ai_credits.py sets is_warning near the monthly limit too, but the plan's credits are long gone.
        assertEquals(AiCreditsStage.USAGE_BILLING, AiCreditsStatus.stage(billing.copy(monthlyLimit = 1.0, isWarning = true)))
    }

    @Test
    fun test_held_billing_describes_every_pause_without_an_offer() {
        listOf(free, running, warning, pausedCredits, billing.copy(monthlyLimit = 1.0, isWarning = true), pausedLimit).forEach {
            assertNull("$it", AiCreditsStatus.describe(it, offersBilling = false).action)
        }
        val paused = AiCreditsStatus.describe(pausedCredits, offersBilling = false)
        assertEquals("The pause still says when classifiers run again", AiCreditsStage.PAUSED_CREDITS, paused.pause)
        assertEquals(AiCreditsStage.PAUSED_LIMIT, AiCreditsStatus.describe(pausedLimit, offersBilling = false).pause)
    }

    @Test
    fun test_billing_switched_on_gives_each_state_its_one_action() {
        val low = AiCreditsStatus.describe(warning, offersBilling = true)
        assertEquals(AiCreditsAction.SET_UP_BILLING, low.action)
        assertTrue("Running low offers to keep classifiers running", low.keepsRunning)
        assertEquals(AiCreditsForecastLine.RunsOut("2026-11-27"), low.forecast)

        val paused = AiCreditsStatus.describe(pausedCredits, offersBilling = true)
        assertEquals(AiCreditsAction.SET_UP_BILLING, paused.action)
        assertFalse(paused.keepsRunning)
        assertNull("Paused classifiers have no pace to forecast", paused.forecast)

        assertEquals(AiCreditsAction.CHANGE_LIMIT, AiCreditsStatus.describe(pausedLimit, offersBilling = true).action)
        val nearLimit = AiCreditsStatus.describe(billing.copy(monthlyLimit = 1.0, isWarning = true), offersBilling = true)
        assertTrue(nearLimit.closeToLimit)
        assertEquals(AiCreditsAction.CHANGE_LIMIT, nearLimit.action)
        assertTrue("Usage billing without a warning has nothing to say", AiCreditsStatus.describe(billing, offersBilling = true).isEmpty)
        assertNull(
            "A server that doesn't offer usage billing gets no offer",
            AiCreditsStatus.describe(pausedCredits.copy(isBillingAvailable = false), offersBilling = true).action,
        )
    }

    @Test
    fun test_the_pace_line_appears_only_when_the_month_will_end_past_today() {
        val ahead = running.copy(forecast = AiCreditsForecast(credits = 40.0))
        assertEquals(AiCreditsForecastLine.Pace(40.0), AiCreditsStatus.forecastLine(ahead))
        val roundsToUsed = running.copy(forecast = AiCreditsForecast(credits = 24.9))
        assertNull("A pace that rounds to what's used says nothing", AiCreditsStatus.forecastLine(roundsToUsed))
        assertNull(AiCreditsStatus.forecastLine(running))
    }

    @Test
    fun test_the_figure_counts_against_the_plan_only_within_it_and_without_usage_billing() {
        assertTrue(AiCreditsStatus.figureCountsPlan(running))
        val pastLine = running.copy(used = 101.0)
        assertFalse("A batch past the plan's line reads as the month, never 101 of 100", AiCreditsStatus.figureCountsPlan(pastLine))
        assertFalse(AiCreditsStatus.figureCountsPlan(billing.copy(used = 40.0, billedCredits = 0.0)))
        val freeBilling = free.copy(isUsageBilling = true)
        assertFalse("Usage billing on Free has no plan to count against", AiCreditsStatus.figureCountsPlan(freeBilling))
    }

    @Test
    fun test_who_pays_follows_what_is_billed() {
        assertNull(AiCreditsStatus.explain(running))
        assertEquals(AiCreditsExplain.PAST_PLAN, AiCreditsStatus.explain(billing))
        assertEquals(AiCreditsExplain.WITHIN_PLAN, AiCreditsStatus.explain(billing.copy(used = 66.0, billedCredits = 0.0)))
        val billedOnly = free.copy(isUsageBilling = true, used = 45.0, billedCredits = 45.0)
        assertEquals(AiCreditsExplain.BILLED_ONLY, AiCreditsStatus.explain(billedOnly))
    }

    @Test
    fun test_the_plan_named_is_the_one_whose_credits_the_month_includes() {
        // A reader who moved down to Premium Archive mid-month keeps that month's 100 credits.
        assertEquals(AiCreditsPlan.ARCHIVE, AiCreditsStatus.planName(billing, isPro = true, isArchive = true))
        assertEquals(AiCreditsPlan.PRO, AiCreditsStatus.planName(billing.copy(included = 1000.0), isPro = false, isArchive = true))
        assertEquals(
            "Without plan credits in the payload the account's plan decides",
            AiCreditsPlan.ARCHIVE,
            AiCreditsStatus.planName(billing.copy(planCredits = null), isPro = false, isArchive = true),
        )
        assertNull(AiCreditsStatus.planName(free, isPro = false, isArchive = false))
    }

    @Test
    fun test_plan_amounts_come_only_from_the_payload() {
        assertEquals(10.0, AiCreditsStatus.planCredits(running, AiCreditsPlan.PREMIUM)!!, 0.0)
        assertEquals(1000.0, AiCreditsStatus.planCredits(running, AiCreditsPlan.PRO)!!, 0.0)
        val older = running.copy(planCredits = null)
        assertNull("An older server sends no plan amounts", AiCreditsStatus.planCredits(older, AiCreditsPlan.ARCHIVE))
        assertNull("Nothing synced yet", AiCreditsStatus.planCredits(null, AiCreditsPlan.PREMIUM))
    }

    @Test
    fun test_the_rate_card_has_a_row_for_each_price_sent_and_no_other() {
        val xFeeds = running.copy(xFeeds = XFeedsUsage(enabled = true))
        assertEquals(
            listOf(
                AiCreditsRate(AiCreditsRateKind.X_POST, 1.0),
                AiCreditsRate(AiCreditsRateKind.X_MEDIA_POST, 2.0),
                AiCreditsRate(AiCreditsRateKind.X_QUOTED_POST, 1.0),
                AiCreditsRate(AiCreditsRateKind.TEXT_CLASSIFIER, 50.0),
                AiCreditsRate(AiCreditsRateKind.IMAGE_CLASSIFIER, 10.0),
            ),
            AiCreditsStatus.rates(xFeeds),
        )
        assertEquals("A server without X feeds prices none", 2, AiCreditsStatus.rates(running).size)
        // An older server's ai_credits only price an X post (AiCredits.fromLegacy).
        val legacy = xFeeds.copy(prices = UsageCreditPrices(creditUsd = 0.01, xPostCredits = 0.75))
        assertEquals(listOf(AiCreditsRate(AiCreditsRateKind.X_POST, 0.75)), AiCreditsStatus.rates(legacy))
        assertTrue(AiCreditsStatus.rates(running.copy(prices = null)).isEmpty())
        assertEquals(100, AiCreditsStatus.creditsPerDollar(running))
        assertNull(AiCreditsStatus.creditsPerDollar(running.copy(prices = null)))
    }

    @Test
    fun test_only_premium_alone_gets_the_upgrade_line() {
        val premium = AiCredits(included = 10.0, used = 2.0, upgradeCredits = 100.0)
        assertEquals(100.0, AiCreditsStatus.upgradeCredits(premium)!!, 0.0)
        assertNull("Free, Archive and Pro send null", AiCreditsStatus.upgradeCredits(running))
        assertNull("Nothing synced yet", AiCreditsStatus.upgradeCredits(null))
        // ai_credits.py still sends upgrade_credits for Premium on a server that counts no credits.
        assertNull(AiCreditsStatus.upgradeCredits(premium.copy(isUnlimited = true)))
    }

    @Test
    fun test_with_a_limit_the_pace_is_capped_at_it_and_said_only_past_what_is_billed() {
        val limited = billing.copy(used = 110.0, billedCredits = 10.0, monthlyLimit = 0.5)
        val pace = AiCreditsStatus.paceWithLimitCredits(limited)!!
        assertEquals("121 at this pace is 21 past the plan, under the 50 credit limit", 21.0, pace, 1e-9)
        val capped = billing.copy(billedCredits = 5.0, monthlyLimit = 0.1, forecast = forecast.copy(credits = 400.0))
        assertEquals(10.0, AiCreditsStatus.paceWithLimitCredits(capped)!!, 1e-9)
        assertNull("Already billed as much as the pace", AiCreditsStatus.paceWithLimitCredits(capped.copy(billedCredits = 10.0)))
        assertNull("Without a limit the meter shows the pace", AiCreditsStatus.paceWithLimitCredits(billing))
    }

    @Test
    fun test_a_translation_that_reorders_the_amounts_keeps_each_span_on_its_own_amount() {
        // "%2$s limit, %1$s billed": a translation may put the limit first, and the bold billed
        // amount must still land on $4.44 after the longer limit is placed ahead of it.
        val markers = AiCreditsFormat.markers(2)
        val placed = AiCreditsFormat.place("${markers[1]} limit, ${markers[0]} billed", listOf("$4.44", "$10.00"))
        assertEquals("$10.00 limit, $4.44 billed", placed.text)
        val billed = placed.ranges[0]!!
        assertEquals("$4.44", placed.text.substring(billed.start, billed.end))
        val limit = placed.ranges[1]!!
        assertEquals("$10.00", placed.text.substring(limit.start, limit.end))
    }

    @Test
    fun test_a_translation_that_leaves_an_amount_out_still_places_the_rest() {
        val markers = AiCreditsFormat.markers(3)
        val placed = AiCreditsFormat.place("${markers[0]} billed by ${markers[2]}", listOf("$4.44", "$9.60", "Jan 1"))
        assertEquals("$4.44 billed by Jan 1", placed.text)
        assertNull(placed.ranges[1])
        val day = placed.ranges[2]!!
        assertEquals("Jan 1", placed.text.substring(day.start, day.end))
    }

    @Test
    fun test_a_fraction_of_a_credit_never_reads_as_zero() {
        assertEquals("Less than 1", AiCreditsFormat.credits(0.02, Locale.US, "Less than 1"))
        assertEquals("and picks the singular", 1, AiCreditsFormat.pluralCount(0.02))
        assertEquals("0", AiCreditsFormat.credits(0.0, Locale.US, "Less than 1"))
        assertEquals("Fractions round to the nearest credit, not down", "88", AiCreditsFormat.credits(87.5, Locale.US, "Less than 1"))
        assertEquals("12.340", AiCreditsFormat.credits(12_340.0, Locale.GERMANY, "Less than 1"))
        assertEquals("1", AiCreditsFormat.cents(1.0, 0.01, Locale.US))
        assertEquals("A price change reaches the wording without an app update", "1,5", AiCreditsFormat.cents(1.0, 0.015, Locale.GERMANY))
    }

    @Test
    fun test_a_teammate_s_trainer_says_who_manages_usage_billing_instead_of_its_button() {
        val teammatePaused = pausedLimit.copy(isManagedByTeamOwner = true)
        assertNull(AiCreditsStatus.describe(teammatePaused, offersBilling = true).action)
        assertTrue(AiCreditsStatus.describe(teammatePaused, offersBilling = true).teamOwnerManages)
        assertEquals(AiCreditsAction.CHANGE_LIMIT, AiCreditsStatus.describe(pausedLimit, offersBilling = true).action)
        assertFalse(AiCreditsStatus.describe(pausedLimit, offersBilling = true).teamOwnerManages)
        // Test_AiCreditsStatus.kt: with usage billing held there is no button, so there is nothing to say instead.
        assertFalse(AiCreditsStatus.describe(teammatePaused, offersBilling = false).teamOwnerManages)
    }

    // ===== Sort by relevance =====

    // Test_AiCreditsStatus.kt: apps/analyzer/ai_credits.py _usage_credits for a month whose natural language classifiers
    // took 18 credits, Sort by relevance's AI matching 12 and X feeds 90, read through Gson as the app reads it. A figure
    // passed as null is left out of the payload, as a server without it leaves it out.
    private val relevancePrices = "\"relevance_stories_per_credit\": 20, \"relevance_included_percent\": 80"

    private fun usageCredits(
        relevanceUsed: String? = "12.0",
        classifierUsed: String? = "18.0",
        aiUsed: String? = "30.0",
        prices: String? = relevancePrices,
        managedByTeamOwner: Boolean = false,
    ): AiCredits {
        val figures =
            listOfNotNull(
                relevanceUsed?.let { "\"relevance_used\": $it, " },
                classifierUsed?.let { "\"classifier_used\": $it, " },
                aiUsed?.let { "\"ai_used\": $it, " },
            ).joinToString("")
        val allPrices =
            listOfNotNull(
                "\"credit_usd\": 0.01, \"text_classifier_stories_per_credit\": 50, \"image_classifier_stories_per_credit\": 10",
                prices,
            ).joinToString(", ")
        return envelope(
            """{"usage_credits": {"included": 1000.0, "used": 120.0, "x_used": 90.0, $figures"month": "2026-12",
               "resets_on": "2027-01-01", "is_unlimited": false, "credit_usd": 0.01,
               "is_managed_by_team_owner": $managedByTeamOwner, "prices": {$allPrices}}}""",
        )
    }

    private fun envelope(json: String): AiCredits = Gson().fromJson(json, CreditsEnvelope::class.java).resolve()!!

    // The profile's team fields (apps/team/models.py team_plan_fields): the payload names a teammate, never the owner.
    private fun viewer(json: String) = TeamPlanViewer.from(JsonParser.parseString(json).asJsonObject)

    private val owner = viewer("""{"team_plan": "team", "team_role": "owner"}""")
    private val member = viewer("""{"team_plan": "team", "team_role": "member"}""")

    private val planPays = "Sort by relevance uses only the credits your plan includes and is never billed."
    private val teamPlanPays = "Sort by relevance uses only the credits your team's plan includes and is never billed."

    private fun pausesAt(percent: String) = " It pauses for the month once $percent of them are used."

    private val todaysSubtitle = "Natural language classifiers and X feeds spend the same credits."
    private val relevanceSubtitle = "Natural language classifiers, X feeds and Sort by relevance spend the same credits."

    // The help line as English reads it, its percent written as AiCreditsText.relevanceHelp writes it.
    private fun help(
        credits: AiCredits,
        viewer: TeamPlanViewer = TeamPlanViewer(),
    ): String? =
        AiCreditsStatus.relevanceHelp(credits, viewer)?.let { help ->
            val percent = listOfNotNull(help.pausePercent?.let { AiCreditsFormat.percent(it, Locale.US) })
            TeamStringsXml.string(help.text, *percent.toTypedArray())
        }

    private fun breakdown(credits: AiCredits) = AiCreditsStatus.breakdown(credits).map { TeamStringsXml.string(it.label) to it.credits }

    private fun subtitle(credits: AiCredits?) = TeamStringsXml.string(AiCreditsStatus.monthSubtitle(credits))

    @Test
    fun test_an_account_with_sort_by_relevance_reads_its_price_and_its_month_at_zero_as_well_as_with_some() {
        for ((used, classifiers) in listOf(0.0 to 30.0, 2.35 to 27.65, 0.15 to 29.85)) {
            val credits = usageCredits(relevanceUsed = "$used", classifierUsed = "$classifiers")
            val rates = AiCreditsStatus.rates(credits)
            assertEquals("$used", AiCreditsRate(AiCreditsRateKind.SORT_BY_RELEVANCE, 20.0), rates.last())
            assertEquals("$used: right after the image classifier", AiCreditsRateKind.IMAGE_CLASSIFIER, rates[rates.size - 2].kind)
            assertEquals("$used", planPays + pausesAt("80%"), help(credits))
            assertEquals("$used", listOf("Natural language classifiers" to classifiers, "Sort by relevance" to used), breakdown(credits))
            assertEquals("$used", relevanceSubtitle, subtitle(credits))
        }
    }

    @Test
    fun test_without_a_figure_the_screen_reads_as_before_and_a_figure_without_its_price_draws_no_rate() {
        // An older server's ai_credits, in its own credits worth a hundredth of a cent, carrying the new keys anyway: only
        // usage_credits says what Sort by relevance took.
        val legacy =
            envelope(
                """{"ai_credits": {"included": 100000, "used": 12000, "ai_used": 3000, "x_used": 9000, "classifier_used": 1800,
                   "relevance_used": 0, "month": "2026-12", "is_unlimited": false, "credit_usd": 0.0001,
                   "prices": {"credit_usd": 0.0001, "text_classifier_stories_per_credit": 50, $relevancePrices}}}""",
            )
        val withoutRelevance = usageCredits(relevanceUsed = "null", classifierUsed = "30.0")
        val olderServer = usageCredits(relevanceUsed = null, classifierUsed = null, prices = null)
        for ((name, credits) in listOf("null" to withoutRelevance, "no key" to olderServer, "ai_credits" to legacy)) {
            assertTrue(name, AiCreditsStatus.rates(credits).none { it.kind == AiCreditsRateKind.SORT_BY_RELEVANCE })
            assertNull(name, help(credits, owner))
            assertEquals(name, listOf("Natural language classifiers" to 30.0), breakdown(credits))
            assertEquals(name, todaysSubtitle, subtitle(credits))
        }
        assertEquals("The card before the month has loaded", todaysSubtitle, subtitle(null))

        val unpriced = usageCredits(relevanceUsed = "1.5", classifierUsed = "28.5", prices = null)
        assertEquals(AiCreditsRateKind.IMAGE_CLASSIFIER, AiCreditsStatus.rates(unpriced).last().kind)
        assertNull("No rate row, so no line under it", help(unpriced))
        assertEquals(listOf("Natural language classifiers" to 28.5, "Sort by relevance" to 1.5), breakdown(unpriced))
        assertEquals(relevanceSubtitle, subtitle(unpriced))
    }

    @Test
    fun test_the_classifiers_row_leaves_out_what_matching_took() {
        assertEquals(listOf("Natural language classifiers" to 18.0, "Sort by relevance" to 12.0), breakdown(usageCredits()))
    }

    @Test
    fun test_the_classifiers_row_reads_what_an_older_server_sends() {
        val older = usageCredits(relevanceUsed = null, classifierUsed = null)
        // Without ai_used either, the month less X feeds.
        val oldest = usageCredits(relevanceUsed = null, classifierUsed = null, aiUsed = null)
        for (credits in listOf(older, oldest)) {
            assertEquals(listOf("Natural language classifiers" to 30.0), breakdown(credits))
        }
    }

    @Test
    fun test_the_help_line_says_the_team_s_plan_for_a_teammate_and_a_team_s_owner() {
        val month = usageCredits(relevanceUsed = "0")
        assertEquals("On no team", planPays + pausesAt("80%"), help(month))
        assertEquals("A teammate, from the payload", teamPlanPays + pausesAt("80%"), help(month.copy(isManagedByTeamOwner = true), member))
        assertEquals("The team's owner, from the profile", teamPlanPays + pausesAt("80%"), help(month, owner))
        val endedTeam = TeamPlanViewer(teamRole = "owner")
        assertEquals("An owner's role without a team plan is no team", planPays + pausesAt("80%"), help(month, endedTeam))
    }

    @Test
    fun test_the_help_line_names_the_percent_the_server_sends_and_leaves_the_pause_out_without_one() {
        val at75 = usageCredits(prices = "\"relevance_stories_per_credit\": 20, \"relevance_included_percent\": 75")
        assertEquals(planPays + pausesAt("75%"), help(at75))
        for (percent in listOf("", ", \"relevance_included_percent\": null")) {
            val unsent = "\"relevance_stories_per_credit\": 20$percent"
            assertEquals("'$percent'", planPays, help(usageCredits(prices = unsent)))
            assertEquals("'$percent'", teamPlanPays, help(usageCredits(prices = unsent, managedByTeamOwner = true), member))
        }
    }
}
