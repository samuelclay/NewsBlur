package com.newsblur.onboarding

import android.util.Log
import androidx.lifecycle.SavedStateHandle
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.network.AuthApi
import com.newsblur.network.domain.LoginResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SubscriptionSyncService
import com.newsblur.util.UsageBilling
import io.mockk.Runs
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkObject
import io.mockk.mockkStatic
import io.mockk.unmockkAll
import io.mockk.verify
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * Test_SingleSignOn.kt checks "Sign in with single sign-on" on the login screen (SingleSignOn.kt, AccountViewModel.kt,
 * SingleSignOnReturnActivity.kt's rule): the verifier made for each Continue, held in memory alone and sent only to
 * complete; the challenge; start's refusals; every landing, taken only while the sign in this app started waits with
 * its tab open; complete's answers; a closed account's "Email me my sites"; and the password sign in's sentences. The
 * answers have the shapes apps/api/sso.py and apps/api/views.py send (the single sign-on client contract). No request
 * leaves the test: OnboardingApi and AuthApi are stand ins, and every value in it is plainly made up.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class Test_SingleSignOn {
    private val dispatcher = StandardTestDispatcher()
    private val api = mockk<OnboardingApi>()
    private val auth = mockk<AuthApi>()
    private val prefs = mockk<PrefsRepo>(relaxed = true)
    private val posts = mutableListOf<Pair<String, Map<String, String>>>()
    private val answers = mutableMapOf<String, SetupResponse?>()
    private var now = 5_000_000L
    private var draws = 0
    private val scheme = UsageBilling.callbackScheme()
    private val opened = mutableListOf<AccountViewModel>()

    @Before fun setUp() {
        Dispatchers.setMain(dispatcher)
        every { prefs.lastAuthProvider() } returns null
        every { api.account() } returns SetupAccount("https://newsblur.example", null, "generation")
        coEvery { api.answer(any(), any()) } answers {
            posts.add(firstArg<String>() to secondArg<Map<String, String>>().toMap())
            answers[firstArg()]
        }
        mockkObject(SubscriptionSyncService.Companion)
        every { SubscriptionSyncService.schedule(any()) } just Runs
        // Test_SingleSignOn.kt: LoginResponse.isError logs through android.util.Log, which the JVM only stubs.
        mockkStatic(Log::class)
        every { Log.d(any(), any()) } returns 0
    }

    @After fun tearDown() {
        // Test_SingleSignOn.kt: a sign in left waiting must not be the one the next test's landing finds.
        opened.forEach { it.leaveSso() }
        unmockkAll()
        Dispatchers.resetMain()
    }

    private fun json(text: String) = JsonParser.parseString(text).asJsonObject

    private fun reply(
        text: String,
        cookie: String? = null,
    ) = SetupResponse(json(text), cookie)

    /** A refusal in the contract's shape, with more keys when they are given. */
    private fun refusal(
        reason: String,
        message: String,
        vararg more: Pair<String, String>,
    ) = SetupResponse(Gson().toJsonTree(mapOf("code" to -1, "reason" to reason, "message" to message) + more).asJsonObject, null)

    private val closedSentence =
        "This account was made by Harbor Dispatch's single sign-on and closed when you left the team. Your sites and folders are kept."

    private fun model(saved: SavedStateHandle = SavedStateHandle()) =
        AccountViewModel(mockk(), api, auth, mockk(relaxed = true), prefs, saved).also { model ->
            model.clock = { now }
            model.random = { count ->
                draws += 1
                ByteArray(count) { draws.toByte() }
            }
            opened.add(model)
        }

    private val started = """{"code": 1, "url": "https://newsblur.example/sso/start/made-up-team?app=made-up-app-token"}"""

    /** The work email step, Continue, start's answer, and the screen opening the tab. */
    private fun AccountViewModel.toTab(email: String = "priya@harbor.example") {
        openSso()
        updateWorkEmail(email)
        continueSso()
        dispatcher.scheduler.runCurrent()
        assertEquals("https://newsblur.example/sso/start/made-up-team?app=made-up-app-token", state.value.ssoTabUrl)
        assertTrue(ssoTabOpening())
    }

    private fun AccountViewModel.land(vararg params: Pair<String, String>) = ssoLanded(scheme, "sso", params.toList())

    private fun startChallenges() = posts.filter { it.first == SingleSignOnRules.START_PATH }.map { it.second.getValue("challenge") }

    private fun completes() = posts.filter { it.first == SingleSignOnRules.COMPLETE_PATH }.map { it.second }

    // ===== The verifier and the challenge =====

    @Test fun test_each_continue_sends_only_the_email_platform_and_a_new_challenge() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            model.toTab("  priya@harbor.example  ")
            model.land("reason" to "cancelled")
            model.toTab()
            val starts = posts.filter { it.first == SingleSignOnRules.START_PATH }.map { it.second }
            assertEquals(2, starts.size)
            for (fields in starts) {
                assertEquals(setOf("email", "platform", "challenge"), fields.keys)
                assertEquals("priya@harbor.example", fields["email"])
                assertEquals("android", fields["platform"])
                assertTrue(Regex("[0-9a-f]{64}").matches(fields.getValue("challenge")))
            }
            assertNotEquals("each Continue makes a new verifier", starts[0]["challenge"], starts[1]["challenge"])
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            val verifier = completes().single().getValue("verifier")
            assertEquals(startChallenges().last(), SingleSignOnRules.challenge(verifier))
            assertTrue(starts.none { fields -> verifier in fields.values })
        }

    @Test fun test_the_challenge_is_the_lowercase_hex_sha256_of_the_verifier() {
        // Test_SingleSignOn.kt: SHA-256("abc"), the standard's own example (FIPS 180-2).
        assertEquals("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", SingleSignOnRules.challenge("abc"))
        val verifier = SingleSignOnRules.makeVerifier { ByteArray(it) }
        assertEquals("A".repeat(43), verifier)
        assertNull(SingleSignOnRules.makeVerifier { ByteArray(16) })
    }

    @Test fun test_the_verifier_stays_in_memory_so_a_screen_restored_after_the_process_went_ignores_the_landing() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val saved = SavedStateHandle()
            val model = model(saved)
            model.toTab()
            val challenge = startChallenges().single()
            val kept = saved.keys().map { saved.get<Any?>(it) }
            assertTrue(kept.filterIsInstance<String>().none { SingleSignOnRules.challenge(it) == challenge })

            // Test_SingleSignOn.kt: the process went while the tab was open; the screen comes back from its saved state.
            val restored = model(SavedStateHandle(saved.keys().associateWith { saved.get<Any?>(it) }))
            assertTrue(restored.state.value.sso)
            assertEquals("priya@harbor.example", restored.state.value.workEmail)
            restored.land("handoff" to "made-up-handoff")
            runCurrent()
            assertTrue(completes().isEmpty())
            assertNull(restored.state.value.ssoNotice)
            assertFalse(restored.state.value.busy)
        }

    // ===== start =====

    @Test fun test_a_start_refusal_shows_the_servers_sentence_keeps_the_email_and_drops_the_verifier() =
        runTest(dispatcher) {
            val sentence =
                "No team signs in with single sign-on at harbor.example. Sign in with your password, or with Apple or Google, instead."
            answers[SingleSignOnRules.START_PATH] = refusal("no_team", sentence)
            val model = model()
            model.openSso()
            model.updateWorkEmail("priya@harbor.example")
            model.continueSso()
            runCurrent()
            assertEquals(SingleSignOnNotice.Sent(sentence), model.state.value.ssoNotice)
            assertEquals("priya@harbor.example", model.state.value.workEmail)
            assertNull(model.state.value.ssoTabUrl)
            assertFalse(model.ssoTabOpening())
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            assertTrue(completes().isEmpty())

            answers[SingleSignOnRules.START_PATH] = null
            model.continueSso()
            runCurrent()
            assertEquals(SingleSignOnNotice.Own(R.string.onboarding_sso_no_answer), model.state.value.ssoNotice)
            model.updateWorkEmail("   ")
            model.continueSso()
            runCurrent()
            assertEquals("an empty field sends nothing", 2, posts.size)
        }

    // ===== Landings =====

    @Test fun test_a_landing_is_taken_only_from_the_apps_own_scheme_and_host_with_one_of_handoff_or_reason() {
        val release = "com.newsblur"
        val alpha = "com.newsblur.alpha"
        fun landing(
            scheme: String,
            host: String,
            vararg params: Pair<String, String>,
            applicationId: String = release,
        ) = SingleSignOnRules.landing(scheme, host, params.toList(), applicationId)

        assertEquals(SingleSignOnLanding.Handoff("made-up"), landing("newsblur-auth-android", "sso", "handoff" to "made-up"))
        assertEquals(SingleSignOnLanding.Handoff("made-up"), landing("NewsBlur-Auth-Android", "SSO", "handoff" to "made-up"))
        assertEquals(SingleSignOnLanding.Reason("expired"), landing("newsblur-auth-android", "sso", "reason" to "expired"))
        assertEquals(
            SingleSignOnLanding.Handoff("made-up"),
            landing("newsblur-auth-android-alpha", "sso", "handoff" to "made-up", applicationId = alpha),
        )
        assertNull(landing("newsblur-auth-android-alpha", "sso", "handoff" to "made-up"))
        assertNull(landing("newsblur-auth-android", "sso", "handoff" to "made-up", applicationId = alpha))
        assertNull(landing("newsblur-auth", "sso", "handoff" to "made-up"))
        assertNull(landing("newsblur-auth-android", "complete", "handoff" to "made-up"))
        assertNull(landing("newsblur-auth-android", "team-slack", "handoff" to "made-up"))
        assertNull(landing("newsblur-auth-android", "sso", "handoff" to "made-up", "reason" to "refused"))
        assertNull(landing("newsblur-auth-android", "sso"))
        assertNull(landing("newsblur-auth-android", "sso", "handoff" to ""))
        assertNull(landing("newsblur-auth-android", "sso", "reason" to ""))
        assertNull(landing("newsblur-auth-android", "sso", "handoff" to "made-up", "handoff" to "other"))
    }

    @Test fun test_the_alpha_build_starts_as_android_alpha() {
        val challenge = "c".repeat(64)
        assertEquals("android-alpha", SingleSignOnRules.startFields("priya@harbor.example", challenge, "com.newsblur.alpha")["platform"])
        assertEquals("android", SingleSignOnRules.startFields("priya@harbor.example", challenge, "com.newsblur")["platform"])
    }

    @Test fun test_a_landing_nobody_waits_on_opens_nothing_and_sends_nothing() =
        runTest(dispatcher) {
            val handoff = listOf("handoff" to "made-up-handoff")
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "sso", handoff))
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            model.openSso()
            model.updateWorkEmail("priya@harbor.example")
            model.continueSso()
            runCurrent()
            // Test_SingleSignOn.kt: start has answered, but the screen hasn't opened the tab yet.
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "sso", handoff))
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            assertTrue(completes().isEmpty())
            assertTrue(model.ssoTabOpening())
            assertTrue(SingleSignOnSignIn.takesLanding(scheme, "sso", handoff))
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "sso", emptyList()))
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "complete", handoff))
            model.land("reason" to "refused")
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "sso", handoff))
        }

    @Test fun test_a_handoff_is_finished_once_with_the_verifier_even_when_it_lands_twice() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            answers[SingleSignOnRules.COMPLETE_PATH] = reply("""{"code": -1, "reason": "expired", "message": "made up"}""")
            val model = model()
            model.toTab()
            model.land("handoff" to "made-up-handoff")
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            val complete = completes().single()
            assertEquals(setOf("handoff", "verifier"), complete.keys)
            assertEquals("made-up-handoff", complete["handoff"])
            assertEquals(startChallenges().single(), SingleSignOnRules.challenge(complete.getValue("verifier")))
        }

    @Test fun test_reasons_end_the_sign_in_and_only_expired_says_so() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            for ((reason, notice) in listOf(
                "refused" to null,
                "cancelled" to null,
                "made-up-word" to null,
                "expired" to SingleSignOnNotice.Own(R.string.onboarding_sso_expired),
            )) {
                model.toTab()
                model.land("reason" to reason)
                assertEquals(reason, notice, model.state.value.ssoNotice)
                assertEquals(reason, "priya@harbor.example", model.state.value.workEmail)
                assertTrue(model.state.value.sso)
                model.land("handoff" to "made-up-handoff")
                runCurrent()
                assertTrue(reason, completes().isEmpty())
            }
        }

    @Test fun test_closing_the_tab_shows_nothing_and_a_later_landing_is_ignored() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            model.resumed()
            model.toTab()
            model.resumed()
            assertNull(model.state.value.ssoNotice)
            assertEquals("priya@harbor.example", model.state.value.workEmail)
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            assertTrue(completes().isEmpty())
        }

    @Test fun test_a_sign_in_ends_after_ten_minutes() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            model.toTab()
            now += SingleSignOnRules.LIFETIME_MILLIS
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            assertTrue(completes().isEmpty())
            assertEquals(SingleSignOnNotice.Own(R.string.onboarding_sso_expired), model.state.value.ssoNotice)
            assertEquals("priya@harbor.example", model.state.value.workEmail)

            // Test_SingleSignOn.kt: the ten minutes also end a sign in nothing touches.
            model.toTab()
            advanceTimeBy(SingleSignOnRules.LIFETIME_MILLIS + 1)
            assertEquals(SingleSignOnNotice.Own(R.string.onboarding_sso_expired), model.state.value.ssoNotice)
            assertFalse(SingleSignOnSignIn.takesLanding(scheme, "sso", listOf("handoff" to "made-up-handoff")))
        }

    // ===== complete =====

    @Test fun test_complete_signs_in_as_apple_and_google_do() =
        runTest(dispatcher) {
            answers[SingleSignOnRules.START_PATH] = reply(started)
            answers[SingleSignOnRules.COMPLETE_PATH] =
                reply("""{"code": 1, "username": "maya", "created": true}""", "newsblur_sessionid=made-up")
            val model = model()
            model.toTab()
            model.land("handoff" to "made-up-handoff")
            val finished = model.state.first { it.authenticated || it.ssoNotice != null }
            assertNull(finished.ssoNotice)
            assertTrue(finished.authenticated)
            assertTrue("a new account goes to setup, as after Apple or Google", finished.setup)
            verify { prefs.saveLogin("maya", "newsblur_sessionid=made-up") }
            verify { prefs.saveLastAuthProvider("sso") }

            answers[SingleSignOnRules.COMPLETE_PATH] = reply("""{"code": 1, "username": "maya"}""", "newsblur_sessionid=made-up")
            every { prefs.hasCompletedOnboarding() } returns true
            val older = model()
            older.toTab()
            older.land("handoff" to "made-up-handoff")
            val again = older.state.first { it.authenticated || it.ssoNotice != null }
            assertTrue(again.authenticated)
            assertFalse("an answer without created is an account that existed", again.setup)
        }

    @Test fun test_complete_refusals_show_as_sent_and_a_closed_account_keeps_its_key() =
        runTest(dispatcher) {
            val closed = closedSentence
            val verifierSentence = "This sign in couldn't be finished in this app. Try signing in again."
            val notAllowed = "Single sign-on can't sign you in to this account now. Ask your team's owner."
            val cases =
                listOf(
                    refusal("bad_verifier", verifierSentence) to SingleSignOnNotice.Sent(verifierSentence),
                    refusal("not_allowed", notAllowed) to SingleSignOnNotice.Sent(notAllowed),
                    refusal("account_closed", closed) to SingleSignOnNotice.Sent(closed),
                    null to SingleSignOnNotice.Own(R.string.onboarding_sso_no_answer),
                )
            answers[SingleSignOnRules.START_PATH] = reply(started)
            val model = model()
            for ((answer, notice) in cases) {
                answers[SingleSignOnRules.COMPLETE_PATH] = answer
                model.toTab()
                model.land("handoff" to "made-up-handoff")
                runCurrent()
                assertEquals(notice, model.state.value.ssoNotice)
                assertNull(model.state.value.closed)
                assertFalse(model.state.value.authenticated)
            }
            answers[SingleSignOnRules.COMPLETE_PATH] = refusal("account_closed", closed, "closed_sites_key" to "made-up-key")
            model.toTab()
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            assertEquals(ClosedAccountNotice(closed, "made-up-key"), model.state.value.closed)
            assertNull(model.state.value.ssoNotice)
        }

    @Test fun test_email_me_my_sites_sends_the_key_alone_once_and_shows_the_answer() =
        runTest(dispatcher) {
            val closed =
                "This account was made by a team's single sign-on and closed when you left the team. Your sites and folders are kept."
            val today = "We sent your sites to the personal email you added in the last day. You can ask again tomorrow."
            answers[SingleSignOnRules.START_PATH] = reply(started)
            answers[SingleSignOnRules.COMPLETE_PATH] = refusal("account_closed", closed, "closed_sites_key" to "made-up-key")
            answers[SingleSignOnRules.CLOSED_SITES_PATH] = refusal("sites_sent_today", today)
            val model = model()
            model.toTab()
            model.land("handoff" to "made-up-handoff")
            runCurrent()
            model.emailMySites()
            assertNull("the key is cleared before it is sent", model.state.value.closed?.sitesKey)
            model.emailMySites()
            runCurrent()
            model.emailMySites()
            runCurrent()
            val asked = posts.filter { it.first == SingleSignOnRules.CLOSED_SITES_PATH }.map { it.second }
            assertEquals(listOf(mapOf("key" to "made-up-key")), asked)
            assertEquals(SingleSignOnNotice.Sent(today), model.state.value.closed?.answer)
            assertEquals(closed, model.state.value.closed?.message)
        }

    // ===== The password sign in =====

    @Test fun test_a_password_sign_in_shows_the_servers_sentence_as_sent_and_a_closed_account_keeps_its_key() =
        runTest(dispatcher) {
            val covered =
                "Harbor Dispatch signs in with single sign-on. Use \"Sign in with single sign-on\" and your work email. " +
                    "You'll find \"Sign in with single sign-on\" on the login screen. If it isn't there, update the NewsBlur app."
            val closed = closedSentence
            val gson = Gson()
            fun login(text: String) = gson.fromJson(text, LoginResponse::class.java)
            fun sentences(text: String) = """{"code": -1, "errors": {"__all__": [${gson.toJson(text)}]}}"""

            for ((answer, expected) in listOf(
                sentences(covered) to covered,
                sentences(closed) to closed,
                sentences("Whoopsy-daisy, wrong password. Try again.") to "Whoopsy-daisy, wrong password. Try again.",
            )) {
                coEvery { auth.login("priya", "made-up") } returns login(answer)
                val model = model()
                model.submit("priya", "made-up", "")
                val ended = model.state.first { !it.busy && (it.error != null || it.closed != null) }
                assertEquals(expected, ended.error)
                assertNull("an answer without closed_sites_key shows as before", ended.closed)
            }

            coEvery { auth.login("priya", "made-up") } returns
                login("""{"code": -1, "errors": {"__all__": [${gson.toJson(closed)}]}, "closed_sites_key": "made-up-key"}""")
            val model = model()
            model.submit("priya", "made-up", "")
            val ended = model.state.first { !it.busy && (it.error != null || it.closed != null) }
            assertNull(ended.error)
            assertEquals(ClosedAccountNotice(closed, "made-up-key"), ended.closed)

            coEvery { auth.login("priya", "made-up") } returns login("""{"code": 1}""")
            val fine = model()
            fine.submit("priya", "made-up", "")
            assertTrue(fine.state.first { it.authenticated || it.error != null }.authenticated)
            verify { prefs.saveLastAuthProvider("email") }
            coVerify(exactly = 0) { api.answer(any(), any()) }
        }
}
