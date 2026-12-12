package com.newsblur.network

import com.google.gson.Gson
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.domain.FeedFolderResponse
import com.newsblur.network.domain.PlanCredits
import com.newsblur.util.AiCreditsStatus
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_AiClassifierApis.kt: ClassifierApiImpl.kt and UsageBillingApiImpl.kt send what
// apps/analyzer/views.py and apps/profile/views.py expect and read their mocked responses,
// including the usage credits in /reader/feeds, and an older server's ai_credits in their place.
// No request here reaches a server.
class Test_AiClassifierApis {
    private val networkClient = mockk<NetworkClient>()
    private val classifierApi = ClassifierApiImpl(Gson(), networkClient)
    private val billingApi = UsageBillingApiImpl(Gson(), networkClient)
    private val urls = mutableListOf<String>()
    private val bodies = mutableListOf<ValueMultimap>()

    private fun respond(body: String?) {
        val response = mockk<APIResponse>()
        every { response.isError } returns (body == null)
        every { response.responseBody } returns body
        coEvery { networkClient.post(capture(urls), capture(bodies)) } returns response
        coEvery { networkClient.postWithoutRetry(capture(urls), capture(bodies), any()) } returns response
        coEvery { networkClient.get(capture(urls), capture(bodies)) } returns response
    }

    @Test
    fun test_text_prompt_test_posts_prompt_and_reads_match() =
        runTest {
            respond("""{"code": 0, "classification": 1, "description": "Apple news"}""")

            val result =
                classifierApi.testPrompt(
                    PromptTestRequest("Non-apple related news", "5719953:1b4552", "5719953", includeImages = false, hidden = false),
                )

            assertEquals(APIConstants.buildUrl(APIConstants.PATH_CLASSIFIER_TEST_PROMPT), urls.single())
            val body = form(bodies.single())
            assertTrue(body, "prompt=Non-apple+related+news" in body)
            assertTrue(body, "story_hash=5719953%3A1b4552" in body)
            assertTrue(body, "include_images=false" in body)
            assertTrue(body, "classifier_type=focus" in body)
            assertTrue(body, "feed_id=5719953" in body)
            assertTrue(result.isSuccess)
            assertTrue(result.matched)
        }

    @Test
    fun test_image_prompt_test_reads_per_image_results() =
        runTest {
            respond("""{"code": 0, "classification": 1, "image_results": [0, 1, 1]}""")

            val result = classifierApi.testPrompt(PromptTestRequest("Charts", "1:a", "1", includeImages = true, hidden = true))

            val body = form(bodies.single())
            assertTrue(body, "include_images=true" in body)
            assertTrue(body, "classifier_type=hidden" in body)
            assertFalse(result.imageMatched(0))
            assertTrue(result.imageMatched(1))
            assertFalse("A missing index never counts as a match", result.imageMatched(5))
            assertEquals(2, result.imageMatchCount)
        }

    @Test
    fun test_prompt_test_errors_keep_the_server_message_or_fall_back() =
        runTest {
            respond("""{"code": -1, "message": "Story not found"}""")
            val refused = classifierApi.testPrompt(PromptTestRequest("x", "1:a", null, includeImages = false, hidden = false))
            assertFalse(refused.isSuccess)
            assertEquals("Story not found", refused.message)
            assertTrue("A missing feed id is sent as 0", "feed_id=0" in form(bodies.last()))

            respond(null)
            val offline = classifierApi.testPrompt(PromptTestRequest("x", "1:a", null, includeImages = false, hidden = false))
            assertFalse(offline.isSuccess)
            assertNull(offline.message)

            respond("<html>502</html>")
            assertFalse(classifierApi.testPrompt(PromptTestRequest("x", "1:a", null, includeImages = false, hidden = false)).isSuccess)
        }

    // apps/analyzer/ai_credits.py usage_state() for a Premium Archive reader running low, in credits worth a cent.
    private val usageCreditsJson =
        """{"included": 100.0, "used": 84.2, "ai_used": 9.2, "x_used": 75.0, "remaining": 15.8, "overage_credits": 0.0,
           "unbilled_credits": 0.0, "month": "2026-11", "resets_on": "2026-12-01", "is_unlimited": false,
           "is_billing_available": true, "is_usage_billing": false, "monthly_limit": null, "overage_usd": 0.0,
           "unbilled_usd": 0.0, "minimum_charge_usd": 5.0, "immediate_charge_usd": 5.0, "first_immediate_charge_usd": 5.0,
           "subsequent_immediate_charge_usd": 10.0, "has_completed_charge": false, "is_paused": false,
           "pause_reason": null, "is_warning": true, "credit_usd": 0.01, "upgrade_credits": null,
           "plan_credits": {"free": 0, "premium": 10, "archive": 100, "pro": 1000},
           "prices": {"credit_usd": 0.01, "text_classifier_stories_per_credit": 50, "image_classifier_stories_per_credit": 10,
             "x_post_credits": 1, "x_media_post_credits": 2, "x_quoted_post_credits": 1},
           "x_feeds": {"enabled": true, "can_use": true, "pause_reason": null, "used": 75.0, "used_usd": 0.75, "posts": 60,
             "media_posts": 10, "quoted_posts": 5,
             "feeds": [{"feed_id": 704, "feed_title": "@NewsBlur on X", "posts": 60, "credits": 75.0, "usd": 0.75}]},
           "forecast": {"credits": 121.0, "credits_per_day": 4.2, "runs_out_on": "2026-11-25", "overage_usd": 0.21}}"""

    // The same month as an older server sends it alone: ai_credits, in credits worth a thousandth of a cent.
    private val legacyCreditsJson =
        """{"included": 10000, "used": 8420, "remaining": 1580, "month": "2026-11", "resets_on": "2026-12-01",
           "is_unlimited": false, "is_billing_available": true, "is_usage_billing": false, "monthly_limit": null,
           "overage_credits": 0, "overage_usd": 0.0, "unbilled_usd": 0.0, "minimum_charge_usd": 5.0,
           "immediate_charge_usd": 5.0, "first_immediate_charge_usd": 5.0, "subsequent_immediate_charge_usd": 10.0,
           "has_completed_charge": false, "ai_used": 920, "x_used": 7500,
           "x_feeds": {"enabled": true, "can_use": true, "used": 7500, "used_usd": 0.075, "posts": 8, "lookups": 1,
             "post_credits": 750, "post_usd": 0.0075, "lookup_credits": 1500, "lookup_usd": 0.015, "markup": 1.5,
             "feeds": [{"feed_id": 704, "feed_title": "@NewsBlur on X", "posts": 8, "credits": 7500, "usd": 0.075}]},
           "is_paused": false, "pause_reason": null, "is_warning": true, "credit_usd": 0.00001,
           "forecast": {"credits": 12100, "credits_per_day": 420, "runs_out_on": "2026-11-25", "overage_usd": 0.12}}"""

    // usageCreditsJson with upgrade_credits, which ai_credits.py sends as 100 on Premium alone and null otherwise.
    private fun usageCreditsWithUpgrade(value: String) =
        usageCreditsJson.replace("\"upgrade_credits\": null", "\"upgrade_credits\": $value")

    @Test
    fun test_ai_usage_reads_usage_credits_over_the_older_payload() =
        runTest {
            respond(
                """{"code": 0, "can_use_ai": true, "usage_credits": $usageCreditsJson, "ai_credits": $legacyCreditsJson,
                   "stories_per_month": 300, "text_usage_credits_per_month": 6.0, "image_usage_credits_per_month": 30.0,
                   "text_credits_per_month": 6000, "image_credits_per_month": 30000}""",
            )

            val usage = classifierApi.getAiClassifierUsage("42")

            assertEquals(APIConstants.buildUrl(APIConstants.PATH_AI_CLASSIFIER_USAGE), urls.single())
            assertEquals("feed_id=42", form(bodies.single()))
            assertTrue(usage.isSuccess)
            val credits = usage.credits!!
            assertEquals(100.0, credits.included, 0.0)
            assertEquals(84.2, credits.used, 0.0)
            assertEquals(PlanCredits(premium = 10.0, archive = 100.0, pro = 1000.0), credits.planCredits)
            assertEquals(2.0, credits.prices!!.xMediaPostCredits!!, 0.0)
            val feed = credits.xFeeds.feeds.single()
            assertEquals(75.0, feed.credits, 0.0)
            assertEquals("2026-11-25", credits.forecast!!.runsOutOn)
            assertEquals(5.0, credits.immediateChargeUsd!!, 0.0)
            assertEquals(6.0, usage.creditsPerMonth(image = false)!!, 0.0)
            assertEquals(30.0, usage.creditsPerMonth(image = true)!!, 0.0)

            respond(null)
            assertFalse("A failed request never reads as zero usage", classifierApi.getAiClassifierUsage(null).isSuccess)
            assertEquals("The account-wide check sends no site", "feed_id=0", form(bodies.last()))
        }

    @Test
    fun test_an_older_server_s_ai_credits_read_as_the_same_dollars_in_credits() =
        runTest {
            respond(
                """{"code": 0, "can_use_ai": true, "ai_credits": $legacyCreditsJson, "stories_per_month": 300,
                   "text_credits_per_month": 1400, "image_credits_per_month": 9800}""",
            )

            val usage = classifierApi.getAiClassifierUsage("42")
            val credits = usage.credits!!

            // 8,420 credits worth $0.00001 each are $0.0842, 8.42 credits worth a cent.
            assertEquals(8.42, credits.used, 0.0)
            assertEquals(8420 * 0.00001, credits.usd(credits.used), 1e-9)
            assertEquals("The plan's 10,000 were $0.10", 10.0, credits.included, 0.0)
            assertEquals(12.1, credits.forecast!!.credits, 0.0)
            val feed = credits.xFeeds.feeds.single()
            assertEquals(7.5, feed.credits, 0.0)
            assertEquals(1.4, usage.creditsPerMonth(image = false)!!, 0.0)
            assertEquals(9.8, usage.creditsPerMonth(image = true)!!, 0.0)
            // Only the X post price has a counterpart in ai_credits; the rest of the rate card and the plans stay unknown.
            assertEquals(0.75, credits.prices!!.xPostCredits!!, 0.0)
            assertNull(credits.prices!!.textStoriesPerCredit)
            assertNull(credits.prices!!.xMediaPostCredits)
            assertNull(credits.planCredits)
        }

    @Test
    fun test_reader_feeds_brings_the_credits_with_the_profile() {
        fun profile(extra: String) =
            FeedFolderResponse(
                """{"authenticated": true, "folders": [], "feeds": [],
                   "user_profile": {"is_premium": true, "premium_expire": 0, "is_archive": true $extra}}""",
                Gson(),
            )

        val credits = profile(""", "usage_credits": $usageCreditsJson, "ai_credits": $legacyCreditsJson""").credits!!.resolve()!!
        assertEquals("2026-12-01", credits.resetsOn)
        assertEquals(84.2, credits.used, 0.0)
        assertEquals(8.42, profile(""", "ai_credits": $legacyCreditsJson""").credits!!.resolve()!!.used, 0.0)
        assertNull("A server from before credits sends none", profile("").credits)
    }

    @Test
    fun test_upgrade_credits_bring_the_upgrade_line_only_while_set() =
        runTest {
            respond("""{"code": 0, "can_use_ai": true, "usage_credits": ${usageCreditsWithUpgrade("100.0")}}""")
            assertEquals(100.0, AiCreditsStatus.upgradeCredits(classifierApi.getAiClassifierUsage("42").credits)!!, 0.0)

            respond("""{"code": 0, "can_use_ai": true, "usage_credits": $usageCreditsJson}""")
            assertNull(
                "Free, Archive and Pro send null",
                AiCreditsStatus.upgradeCredits(classifierApi.getAiClassifierUsage("42").credits),
            )
        }

    @Test
    fun test_billing_setup_posts_platform_and_reads_stripe_url() =
        runTest {
            respond("""{"code": 0, "url": "https://checkout.stripe.com/c/pay/cs_test"}""")

            val session = billingApi.startSetup("android-alpha")

            assertEquals(APIConstants.buildUrl(APIConstants.PATH_SETUP_USAGE_BILLING), urls.single())
            assertEquals("platform=android-alpha", form(bodies.single()))
            assertEquals("https://checkout.stripe.com/c/pay/cs_test", session.stripeUrl)
        }

    @Test
    fun test_billing_setup_reports_already_active_and_errors() =
        runTest {
            respond("""{"code": 0, "already_active": true}""")
            val active = billingApi.startSetup("android")
            assertTrue(active.alreadyActive)
            assertNull(active.stripeUrl)

            respond("""{"code": -1, "message": "Couldn't reach Stripe. Please try again."}""")
            val failed = billingApi.openPortal("android")
            assertEquals(APIConstants.buildUrl(APIConstants.PATH_MANAGE_USAGE_BILLING), urls.last())
            assertNull(failed.stripeUrl)
            assertEquals("Couldn't reach Stripe. Please try again.", failed.message)

            respond("""{"code": 0, "url": "javascript:alert(1)"}""")
            assertNull("Only https Stripe links open", billingApi.openPortal("android").stripeUrl)

            respond(null)
            assertNull(billingApi.openPortal("android").stripeUrl)
        }

    @Test
    fun test_billing_limit_save_sends_trimmed_limit_and_reads_the_new_credits() =
        runTest {
            respond("""{"code": 1, "limit": 25.0, "usage_credits": $usageCreditsJson, "ai_credits": $legacyCreditsJson}""")
            val saved = billingApi.saveLimit(" 25 ")
            assertEquals(APIConstants.buildUrl(APIConstants.PATH_SAVE_USAGE_BILLING_LIMIT), urls.single())
            assertEquals("limit=25", form(bodies.single()))
            assertTrue(saved.isSaved)
            assertEquals(25.0, saved.limit!!, 0.0)
            assertEquals(100.0, saved.credits!!.included, 0.0)

            respond("""{"code": 1, "limit": null}""")
            val cleared = billingApi.saveLimit("")
            assertEquals("limit=", form(bodies.last()))
            assertTrue(cleared.isSaved)
            assertNull(cleared.limit)

            respond("""{"code": -1, "message": "Limit cannot exceed $10,000"}""")
            val refused = billingApi.saveLimit("20000")
            assertFalse(refused.isSaved)
            assertEquals("Limit cannot exceed $10,000", refused.message)
        }

    @Test
    fun test_turning_billing_off_reads_the_credits_it_leaves() =
        runTest {
            respond("""{"code": 0, "usage_credits": $usageCreditsJson}""")

            val cancelled = billingApi.cancel()

            assertEquals(APIConstants.buildUrl(APIConstants.PATH_CANCEL_USAGE_BILLING), urls.single())
            assertTrue(cancelled.isSuccess)
            assertFalse(cancelled.credits!!.isUsageBilling)

            respond(null)
            assertFalse("A failed request leaves billing on screen as it was", billingApi.cancel().isSuccess)
        }

    @Test
    fun test_billing_history_reads_the_credits_and_invoices() =
        runTest {
            respond(
                """
                {"code": 0, "usage_credits": ${usageCreditsJson.replace("\"unbilled_usd\": 0.0", "\"unbilled_usd\": 0.37")},
                 "invoices": [{"date": "2026-12-04", "amount": 5.0, "amount_paid": 5.0, "status": "paid",
                  "hosted_invoice_url": "https://invoice.stripe.com/i/2", "invoice_number": "NB-2", "usage_credits": 500.0,
                  "line_items": [{"description": "Usage credits", "quantity": 500, "amount": 5.0}]},
                  {"date": "2026-10-01", "amount": 3.1, "amount_paid": 3.1, "status": "paid",
                  "hosted_invoice_url": "https://invoice.stripe.com/i/1", "invoice_number": "NB-1", "usage_credits": null,
                  "line_items": [{"description": "Credits", "quantity": 310000, "amount": 3.1}]}],
                 "upcoming_invoice": null}
                """.trimIndent(),
            )

            val history = billingApi.getHistory()!!

            assertEquals(APIConstants.buildUrl(APIConstants.PATH_USAGE_BILLING_HISTORY), urls.single())
            assertEquals(0.37, history.credits!!.unbilledUsd, 0.0)
            val (recent, older) = history.invoices!!
            assertEquals(500.0, recent.usageCredits!!, 0.0)
            assertNull("A charge from before credits were cents shows its line items instead", older.usageCredits)
            assertEquals("Credits", older.lineItems!!.single().description)
            assertEquals("https://invoice.stripe.com/i/1", older.hostedInvoiceUrl)
            assertNull(history.upcomingInvoice)

            respond(null)
            assertNull(billingApi.getHistory())
            respond("""{"code": -1}""")
            assertNull("A refused request is a failure, not an empty history", billingApi.getHistory())
        }

    private fun form(values: ValueMultimap): String = Buffer().also { values.asFormEncodedRequestBody().writeTo(it) }.readUtf8()
}
