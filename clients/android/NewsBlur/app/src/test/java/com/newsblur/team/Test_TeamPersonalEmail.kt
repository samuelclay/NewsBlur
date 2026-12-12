package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.team.TeamPersonalEmail.Saying
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNotSame
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamPersonalEmail.kt: the personal email line (TeamPersonalEmail.kt, TeamPersonalEmailSource.kt) that the team
// dialog's Members tab and Settings' Account section draw from one holder, iOS's TeamPersonalEmail.swift and the web's
// Account row (common/team_security.js personal_email_view).
//
// The ways it can fail, listed before its code (iOS's list and the brief): the line shows when asked is false and no
// address is held, or is missing when asked; an address not confirmed is shown as confirmed; Send again sends a
// different address than the one waiting; Add sends what was typed untrimmed, or sends an empty field; Remove sends
// without asking, or Cancel sends; an older answer is drawn over a newer one; a refusal's sentence is replaced by the
// app's own, or loses what was typed; a change in one place isn't what the other shows, or another account sees it; an
// account on no team sends the read, or anything reads before a place opens; a rotation loses the typed address, sends
// the read again, or drops the answer a change still waits for; a failed read draws something; the server's sentence
// about the waiting address is said twice. Either flavour differing is covered by running these in both.
class Test_TeamPersonalEmail {
    private val ask = "Add a personal email so you can get back into this account if you leave Harbor Dispatch."

    // Test_TeamPersonalEmail.kt: the personal_email object as the contract gives it.
    private fun personal(
        asked: Boolean,
        email: String? = null,
        confirmed: Boolean = email != null,
        pending: String? = null,
    ) = """{"asked": $asked, "message": ${quoted(ask.takeIf { asked })}, "email": ${quoted(email)}, "confirmed": $confirmed,
        "pending_email": ${quoted(pending)}}"""

    private fun quoted(value: String?) = value?.let { "\"$it\"" } ?: "null"

    private fun read(personal: String) = """{"code": 1, "personal_email": $personal}"""

    private fun sent(
        message: String,
        personal: String,
    ) = """{"code": 1, "message": "$message", "personal_email": $personal}"""

    // Test_TeamPersonalEmail.kt: Add's answer, the address now waiting for the link the server mailed.
    private fun linked(email: String) =
        sent("We sent a link to $email. Open it within 7 days to confirm the address.", personal(true, pending = email))

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun state(personal: String) = requireNotNull(TeamPersonalEmail.state(json(personal)))

    private inner class Harness(
        scope: TestScope,
    ) {
        val sent = mutableListOf<Pair<TeamRequests.Request, CompletableDeferred<TeamApi.Answer>>>()
        var redrawn = 0

        // Test_TeamPersonalEmail.kt: the holder runs in the test's background scope, and each request waits until the test
        // answers it, as the server would.
        val source =
            TeamPersonalEmailSource(scope.backgroundScope) { request ->
                CompletableDeferred<TeamApi.Answer>().also { sent += request to it }.await()
            }.also { it.watch { redrawn += 1 } }

        val posts get() = sent.filter { it.first.post }

        fun TestScope.answer(
            text: String?,
            index: Int = sent.lastIndex,
        ) {
            val body = text?.let(::json)
            sent[index].second.complete(
                body?.let { TeamApi.Answer(it.get("code")?.asInt, it.get("reason")?.asString, it.get("message")?.asString, it) }
                    ?: TeamApi.Answer(null, null, null, null),
            )
            runCurrent()
        }

        fun TestScope.opened(first: String) {
            source.shownIn(onTeam = true, opening = true)
            runCurrent()
            answer(first)
        }

        val shown get() = source.view(onTeam = true)?.shown
    }

    @Test
    fun test_the_line_shows_only_when_asked_or_holding_an_address_and_an_address_counts_only_once_confirmed() {
        assertNull("A read not yet come draws nothing", TeamPersonalEmail.shown(null, editing = false, notice = null))
        assertNull("Not asked, nothing held: nothing", TeamPersonalEmail.shown(state(personal(false)), editing = false, notice = null))
        val asked = TeamPersonalEmail.shown(state(personal(true)), editing = false, notice = null)
        assertEquals("Asked with none: the server's ask over the field", TeamPersonalEmail.Shown(hint = ask, field = true), asked)
        val unconfirmed = state(personal(true, email = "priya@home.example", confirmed = false))
        assertNull("An address the server doesn't say is confirmed isn't one", unconfirmed.email)
        assertEquals(asked, TeamPersonalEmail.shown(unconfirmed, editing = false, notice = null))
        assertEquals(
            "The confirmed address with Change and Remove",
            TeamPersonalEmail.Shown(address = "priya@home.example", change = true, remove = true),
            TeamPersonalEmail.shown(state(personal(true, email = "priya@home.example")), editing = false, notice = null),
        )
        assertEquals(
            "The waiting address, Send again with it, and a way to use another",
            TeamPersonalEmail.Shown(
                lines = listOf(Saying.Waiting("priya@home.example")),
                sendAgain = "priya@home.example",
                otherAddress = true,
            ),
            TeamPersonalEmail.shown(state(personal(true, pending = "priya@home.example")), editing = false, notice = null),
        )
        assertEquals(
            "Someone not asked who holds an address can only remove it",
            TeamPersonalEmail.Shown(address = "priya@home.example", remove = true),
            TeamPersonalEmail.shown(state(personal(false, email = "priya@home.example")), editing = false, notice = null),
        )
        assertEquals(
            "Changing a confirmed address: it stays until the new one is confirmed, with Cancel",
            TeamPersonalEmail.Shown(lines = listOf(Saying.Stays("priya@home.example")), field = true, cancel = true),
            TeamPersonalEmail.shown(state(personal(true, email = "priya@home.example")), editing = true, notice = null),
        )
        listOf("""{"asked": "yes"}""", """{"asked": null, "email": "priya@home.example", "confirmed": "true"}""", "{}").forEach {
            assertNull("$it reads as not asked and holding nothing", TeamPersonalEmail.shown(state(it), editing = false, notice = null))
        }
    }

    @Test
    fun test_send_again_sends_the_waiting_address_as_sent_and_add_sends_what_was_typed_trimmed() =
        runTest {
            val h = Harness(this)
            with(h) { opened(read(personal(true, pending = "Priya@Home.example"))) }
            h.source.draft = "someone.else@home.example"
            h.source.sendAgain()
            runCurrent()
            val again = h.posts.single().first
            assertEquals(TeamPersonalEmail.ADD_PATH, again.path)
            assertEquals("Send again sends the waiting address exactly", listOf("email" to "Priya@Home.example"), again.params)
            assertFalse("Sent once: each send mails a link", again.retry)
            with(h) { answer(linked("Priya@Home.example")) }
            h.source.edit(true)
            h.source.draft = "  priya.new@home.example \n"
            h.source.add()
            runCurrent()
            assertEquals("Add sends what was typed, trimmed", listOf("email" to "priya.new@home.example"), h.posts.last().first.params)
            with(h) { answer(linked("priya.new@home.example")) }
            assertEquals("The address sent leaves the field", "", h.source.draft)
            h.source.edit(true)
            h.source.draft = "   "
            h.source.add()
            runCurrent()
            assertEquals("An empty field sends nothing", 2, h.posts.size)
        }

    @Test
    fun test_remove_asks_first_and_only_the_answered_question_sends() =
        runTest {
            val h = Harness(this)
            with(h) { opened(read(personal(true, email = "priya@home.example"))) }
            h.source.askRemove()
            runCurrent()
            assertTrue("Remove asks first", h.source.view(true)?.askingRemove == true)
            assertTrue("Asking sends nothing", h.posts.isEmpty())
            h.source.cancelRemove()
            h.source.confirmRemove()
            runCurrent()
            assertTrue("Cancel sends nothing, and nothing is left to confirm", h.posts.isEmpty())
            h.source.askRemove()
            h.source.confirmRemove()
            runCurrent()
            assertEquals(TeamPersonalEmail.REMOVE_PATH, h.posts.single().first.path)
            with(h) { answer(sent("Your personal email is removed.", personal(true))) }
            assertEquals(
                "The server's sentence, then the ask and the field",
                TeamPersonalEmail.Shown(hint = ask, lines = listOf(Saying.Server("Your personal email is removed.")), field = true),
                h.shown,
            )
        }

    @Test
    fun test_an_older_answer_is_never_drawn_over_a_newer_one() =
        runTest {
            val h = Harness(this)
            with(h) { opened(read(personal(true))) }
            h.source.draft = "priya@home.example"
            h.source.add()
            runCurrent()
            // Test_TeamPersonalEmail.kt: the other place opens while the address is out, and reads again.
            h.source.shownIn(onTeam = true, opening = true)
            runCurrent()
            with(h) { answer(linked("priya@home.example"), 1) }
            assertNull("The change's answer, older than the read, isn't drawn", h.shown)
            with(h) { answer(read(personal(true, email = "noor@home.example")), 2) }
            assertEquals("noor@home.example", h.shown?.address)
            // Test_TeamPersonalEmail.kt: two openings whose reads cross: only the second's answer is drawn.
            h.source.shownIn(onTeam = true, opening = true)
            h.source.shownIn(onTeam = true, opening = true)
            runCurrent()
            with(h) { answer(read(personal(true, email = "second@home.example")), 4) }
            with(h) { answer(read(personal(true, email = "first@home.example")), 3) }
            assertEquals("second@home.example", h.shown?.address)
        }

    @Test
    fun test_a_refusal_shows_the_servers_sentence_as_sent_keeps_what_was_typed_and_no_answer_reads_the_apps_own() =
        runTest {
            val h = Harness(this)
            with(h) { opened(read(personal(true))) }
            h.source.draft = "priya@harbor.example"
            h.source.add()
            runCurrent()
            val own = "Ce courriel est celui de ce compte. Ajoutez-en un que vous garderez."
            with(h) { answer("""{"code": -1, "reason": "own_email", "message": "$own"}""") }
            val view = requireNotNull(h.source.view(true))
            assertEquals("The server's sentence, as sent", TeamPersonalEmailSource.Refusal(own), view.refusal)
            assertEquals("What was typed stays", "priya@harbor.example", view.draft)
            assertNull("Nothing is sent while nothing is out", view.sending)
            h.source.add()
            runCurrent()
            with(h) { answer(null) }
            assertEquals("No answer: the app's own words", TeamPersonalEmailSource.Refusal(null), h.source.view(true)?.refusal)
            assertEquals("priya@harbor.example", h.source.draft)
        }

    @Test
    fun test_a_change_in_one_place_is_what_the_other_shows_and_another_account_has_its_own() =
        runTest {
            val made = mutableListOf<Harness>()

            fun holder(account: String) = TeamPersonalEmailSource.shared(account) { Harness(this).also { made += it }.source }
            val members = holder("account-25")
            val settings = holder("account-25")
            assertSame("Both places draw one holder", members, settings)
            val h = made.single()
            with(h) { opened(read(personal(true, email = "priya@home.example"))) }
            members.askRemove()
            members.confirmRemove()
            runCurrent()
            with(h) { answer(sent("Your personal email is removed.", personal(true))) }
            assertNull("Settings shows the removal made in Members", settings.view(true)?.shown?.address)
            assertTrue(h.redrawn > 0)
            settings.shownIn(onTeam = true, opening = true)
            runCurrent()
            with(h) { answer(read(personal(true, pending = "priya@home.example"))) }
            assertEquals("Members draws what Settings read", "priya@home.example", members.view(true)?.shown?.sendAgain)
            val other = holder("account-26")
            assertNotSame("Another account has its own", members, other)
            assertNull("and has read nothing", other.view(true))
        }

    @Test
    fun test_an_account_on_no_team_sends_nothing_and_draws_nothing_and_nothing_reads_before_a_place_opens() =
        runTest {
            val h = Harness(this)
            runCurrent()
            assertTrue("Made, the holder sends nothing: nothing reads at launch", h.sent.isEmpty())
            h.source.shownIn(onTeam = false, opening = true)
            h.source.shownIn(onTeam = false, opening = false)
            runCurrent()
            assertTrue("On no team, Settings sends nothing", h.sent.isEmpty())
            assertNull(h.source.view(onTeam = false))
            with(h) { opened(read(personal(true, email = "priya@home.example"))) }
            assertNotNull(h.source.view(onTeam = true))
            assertNull("A line drawn while on a team is gone once on none", h.source.view(onTeam = false))
            // Test_TeamPersonalEmail.kt: a read that failed, or was refused, draws nothing.
            h.source.shownIn(onTeam = true, opening = true)
            runCurrent()
            with(h) { answer(null) }
            assertNull(h.source.view(onTeam = true))
            h.source.shownIn(onTeam = true, opening = true)
            runCurrent()
            with(h) { answer("""{"code": -1, "reason": "not_found", "message": "That team or teammate wasn't found."}""") }
            assertNull(h.source.view(onTeam = true))
        }

    @Test
    fun test_a_place_made_again_keeps_what_was_typed_and_read_and_draws_the_answer_still_out() =
        runTest {
            val h = Harness(this)
            with(h) { opened(read(personal(true))) }
            h.source.draft = "priya@home.example"
            h.source.add()
            runCurrent()
            h.source.draft = "priya.typing@home"
            // Test_TeamPersonalEmail.kt: the screen is made again (a rotation) while Add is out.
            h.source.shownIn(onTeam = true, opening = false)
            runCurrent()
            assertEquals("A place made again sends no read", 2, h.sent.size)
            assertEquals("What was typed stays", "priya.typing@home", h.source.view(true)?.draft)
            with(h) { answer(linked("priya@home.example")) }
            assertEquals("The answer still out is drawn", "priya@home.example", h.shown?.sendAgain)
            assertEquals("priya.typing@home", h.source.draft)
            // Test_TeamPersonalEmail.kt: the process ended: a new holder reads once, with what the screen saved typed in.
            val again = Harness(this)
            again.source.restoreDraft("priya.typing@home")
            again.source.shownIn(onTeam = true, opening = false)
            again.source.shownIn(onTeam = true, opening = false)
            runCurrent()
            assertEquals(1, again.sent.size)
            with(again) { answer(read(personal(true))) }
            assertEquals("priya.typing@home", again.source.view(true)?.draft)
        }

    @Test
    fun test_the_servers_sentence_about_the_waiting_address_takes_the_waiting_lines_place_and_any_other_comes_first() {
        val waiting = state(personal(true, email = "priya@home.example", pending = "priya.new@home.example"))
        val link = "We sent a link to priya.new@home.example. Open it within 7 days to confirm the address."
        val removed = "Your personal email is removed."
        assertEquals(
            listOf(Saying.Server(link), Saying.Stays("priya@home.example")),
            TeamPersonalEmail.shown(waiting, editing = false, notice = TeamPersonalEmail.Notice(link, "priya.new@home.example"))?.lines,
        )
        assertEquals(
            listOf(Saying.Server(removed), Saying.Waiting("priya.new@home.example"), Saying.Stays("priya@home.example")),
            TeamPersonalEmail.shown(waiting, editing = false, notice = TeamPersonalEmail.Notice(removed, null))?.lines,
        )
    }
}
