package com.newsblur.team

import com.google.gson.JsonParser
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

// Test_TeamNotifications.kt: the team dialog's Notifications tab (TeamNotifyRules.kt, TeamNotifySource.kt), the web's
// common/team_notifications.js and its node tests.
//
// The ways it can fail, listed before its code (design 2 11f, the brief, and the iOS piece's list): a cell disagrees
// with the server's state; a teammate who turned a rule or a channel off is counted as a problem, painted red, or named
// in the callout; the callout names someone the rule doesn't reach by their own choice, or says a reason twice; a member
// is shown another teammate's devices, or the owner isn't shown them; an unknown state, reason, cell, outcome or
// platform crashes or shows a raw word; a count of 1 reads as a plural; the by channel choice is forgotten; a manager
// or member sends a limit; a channel limit gets a field; an out of range limit stays in its field; a read sent before a
// limit change draws the old limits; a test line reads "Not received" before 2 minutes, or ever for an email; the
// reading again never stops, stops before the last line settles, or goes on after the sheet is gone; a refusal loses
// when to try again; a date is read in the wrong zone; an account on no team sends a request; a rule's sentences name a
// deleted account as "null".
class Test_TeamNotifications {
    private val la = TimeZone.getTimeZone("America/Los_Angeles")

    // Test_TeamNotifications.kt: the moment the tests stand at, 15:00 UTC on December 6, 2026 (7:00 AM in Los Angeles).
    private val base = millis("2026-12-06T15:00:00Z")

    private fun millis(value: String): Long = requireNotNull(TeamDialogRules.parseDate(value))

    private fun iso(value: Long): String = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date(value))

    private fun fmt(
        now: Long = base,
        zone: TimeZone = la,
    ) = TeamNotifyRules.Formats(zone, Locale.US, now, "MMMM d", "MMMM d, yyyy", "h:mm a")

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun say(id: Int): String = TeamStringsXml.string(id)

    private val words = TeamNotifyRules.PlaceWords("A site", "The team's folders")

    // Test_TeamNotifications.kt: the contract's rules: Courts (12, Focus, phone and email) and its site Bayport County
    // Superior Court (15, every story, browser, required, for chosen teammates).
    private val rulesJson =
        """[{"rule_id": 12, "place": {"kind": "folder", "folder_id": 31, "folder_path": ["Courts"]}, "trigger": "focus",
            "audience": "everyone", "user_ids": [], "phone": true, "browser": false, "email": true, "frequency": "immediately",
            "required": false, "required_by": null, "required_date": null, "set_by": {"user_id": 7, "username": "devon"},
            "set_date": "2026-11-28T15:02:11Z", "changed_by": null, "changed_date": null},
           {"rule_id": 15, "place": {"kind": "site", "feed_id": 4512, "feed_title": "Bayport County Superior Court", "folder_ids": [31]},
            "trigger": "every", "audience": "chosen", "user_ids": [7, 9], "phone": false, "browser": true, "email": false,
            "frequency": "hour_1", "required": true, "required_by": {"user_id": 7, "username": "devon"},
            "required_date": "2026-12-02T10:00:00Z", "set_by": {"user_id": 7, "username": "devon"}, "set_date": "2026-12-01T09:40:00Z",
            "changed_by": null, "changed_date": "2026-12-06T14:00:00Z"}]"""

    private fun checkup(people: String) =
        requireNotNull(NotifyCheckup.from(JsonParser.parseString("""{"code": 1, "rules": $rulesJson, "people": [$people]}""").asJsonObject))

    private fun person(
        userId: Long,
        username: String,
        cells: String,
        channels: String = OK_CHANNELS,
        devices: String? = null,
    ) = """{"user_id": $userId, "username": "$username", "role": "member", "channels": $channels, "cells": $cells
        ${devices?.let { """, "devices": $it""" } ?: ""}}"""

    private val ok = """{"state": "ok", "reason": null, "as_of": "2026-12-05T10:00:00Z"}"""
    private val noBrowser = """{"state": "problem", "reason": "no_device", "as_of": null}"""
    private val blocked = """{"state": "problem", "reason": "permission_denied", "as_of": "2026-12-01T08:00:00Z"}"""

    private companion object {
        const val OK_CHANNELS =
            """{"phone": {"state": "ok", "reason": null, "as_of": null}, "browser": {"state": "ok", "reason": null, "as_of": null},
            "email": {"state": "ok", "reason": null, "as_of": null}}"""
    }

    private fun listing(
        limits: String = defaultLimits,
        canSet: Boolean = true,
    ) = """{"code": 1, "rules": $rulesJson, "limits": $limits, "limits_changed_by": null, "limits_changed_date": null,
        "can_set_limits": $canSet}"""

    private val defaultLimits =
        """{"notify_hourly_limit": {"value": 20, "default": 20, "least": 5, "most": 40},
           "notify_fetch_limit": {"value": 3, "default": 3, "least": 1, "most": 6},
           "channel_hourly_limit": {"value": 60, "default": 60, "least": 10, "most": 120},
           "channel_fetch_limit": {"value": 10, "default": 10, "least": 1, "most": 20},
           "source_hourly_limit": {"value": 12, "default": 12, "least": 3, "most": 24}}"""

    private fun hourly(value: Int) = defaultLimits.replace(""""value": 20,""", """"value": $value,""")

    // ===== The checkup =====

    @Test
    fun test_a_cell_takes_its_colour_from_the_servers_state_and_a_teammates_own_choice_is_grey_and_never_a_problem() {
        val data =
            checkup(
                listOf(
                    // Test_TeamNotifications.kt: devon is reached on phone (working) while email won't arrive, so the
                    // server calls the cell ok: one working channel is enough.
                    person(
                        7,
                        "devon",
                        """{"12": {"cell": "reached", "state": "ok", "channels": {"phone": $ok, "email": {"state": "problem", "reason": "no_email_address", "as_of": null}}, "dropped": []},
                            "15": {"cell": "reached", "state": "problem", "channels": {"browser": $noBrowser}, "dropped": []}}""",
                    ),
                    // Test_TeamNotifications.kt: priya turned Courts off and was left out of the site's rule.
                    person(9, "priya", """{"12": {"cell": "turned_off"}, "15": {"cell": "not_included"}}"""),
                    // Test_TeamNotifications.kt: jordan dropped both of Courts' channels, which sends them nothing.
                    person(11, "jordan", """{"12": {"cell": "reached", "state": null, "channels": {}, "dropped": ["phone", "email"]}, "15": {"cell": "not_seeing"}}"""),
                ).joinToString(","),
            )
        val (courts, site) = TeamNotifyRules.columns(data.rules)
        val (devon, priya, jordan) = data.people!!
        assertEquals(TeamNotifyRules.Tone.GOOD, TeamNotifyRules.cellView(TeamNotifyRules.cellOf(devon, courts)).tone)
        assertEquals(TeamNotifyRules.Tone.BAD, TeamNotifyRules.cellView(TeamNotifyRules.cellOf(devon, site)).tone)
        assertEquals(TeamNotifyRules.Tone.OFF, TeamNotifyRules.cellView(TeamNotifyRules.cellOf(priya, courts)).tone)
        assertEquals(TeamNotifyRules.Tone.OFF, TeamNotifyRules.cellView(TeamNotifyRules.cellOf(jordan, courts)).tone)
        assertEquals(TeamNotifyRules.Tone.BLANK, TeamNotifyRules.cellView(TeamNotifyRules.cellOf(priya, site)).tone)
        // Test_TeamNotifications.kt: by channel, a channel every rule has turned off for them is grey, not red.
        val priyaPhone = TeamNotifyRules.channelCell(priya, TeamNotifyRules.PHONE, listOf(courts, site))
        assertEquals(TeamNotifyRules.Tone.OFF, priyaPhone.tone)
        assertEquals("Turned off by them", say(priyaPhone.word))
        // Test_TeamNotifications.kt: the callout names devon alone, for the site, with its reason said once.
        val problems = TeamNotifyRules.callout(data, listOf(courts, site), fmt())
        assertEquals(listOf(7L), problems.map { it.person.userId })
        assertEquals(listOf(15L), problems.single().rules.map { it.ruleId })
        assertEquals(
            listOf("No browser has notifications from NewsBlur turned on."),
            problems.single().reasons.map(::say),
        )
        assertEquals("devon won't get Bayport County Superior Court.", say(TeamNotifyRules.calloutLine(problems.single(), 9, words)))
        assertEquals("You won't get Bayport County Superior Court.", say(TeamNotifyRules.calloutLine(problems.single(), 7, words)))
        assertEquals(
            "jordan turned off every way the notifications for Courts are sent. It's their choice.",
            say(TeamNotifyRules.cellSentence(TeamNotifyRules.cellOf(jordan, courts), "jordan", "Courts")),
        )
    }

    @Test
    fun test_every_reason_state_cell_and_outcome_reads_as_a_sentence_and_one_this_doesnt_know_reads_not_working() {
        val reasons =
            listOf(
                "no_device", "permission_denied", "app_off", "push_unregistered", "push_unavailable", "permission_not_asked",
                "nothing_delivered_yet", "not_reported_since", "not_seen_90_days", "no_email_address", "email_limit_reached",
            )
        val notWorking = "Not working."
        for (channel in TeamNotifyRules.CHANNELS) {
            for (reason in reasons) {
                val health = NotifyHealth("problem", reason, "2026-12-01T08:00:00Z")
                val sentence = say(TeamNotifyRules.reasonSentence(channel, health, fmt()))
                assertFalse("$channel $reason", sentence == notWorking || sentence.contains("%") || sentence.contains("null"))
                assertFalse("$channel $reason", say(TeamNotifyRules.shortReason(channel, health)) == "Not working")
            }
        }
        assertEquals(
            "Notifications are turned off in the NewsBlur app's own settings.",
            say(TeamNotifyRules.reasonSentence(TeamNotifyRules.PHONE, NotifyHealth("problem", "app_off", null), fmt())),
        )
        // Test_TeamNotifications.kt: a reason, a state, a cell, an outcome or a platform the app doesn't know.
        assertEquals(notWorking, say(TeamNotifyRules.reasonSentence(TeamNotifyRules.PHONE, NotifyHealth("problem", "solar_flare", null), fmt())))
        assertEquals("Not working", say(TeamNotifyRules.shortReason(TeamNotifyRules.PHONE, NotifyHealth("problem", "solar_flare", null))))
        assertEquals(TeamNotifyRules.Tone.BAD, TeamNotifyRules.stateTone("sideways"))
        assertEquals(notWorking, say(TeamNotifyRules.reasonSentence(TeamNotifyRules.EMAIL, null, fmt())))
        assertEquals(
            "There is nothing to show for priya and Courts.",
            say(TeamNotifyRules.cellSentence(NotifyCell(cell = "sideways"), "priya", "Courts")),
        )
        assertEquals("Device", say(TeamNotifyRules.platformName("fridge")))
        val unknown = TeamNotifyRules.testLine(TeamNotifyRules.PHONE, NotifyDelivery(outcome = "teleported"), true, iso(base), base, fmt())
        assertEquals(notWorking, say(unknown.sentence))
        assertEquals(
            "This device no longer takes notifications.",
            say(TeamNotifyRules.testLine(TeamNotifyRules.PHONE, NotifyDelivery(outcome = "refused:unregistered"), true, iso(base), base, fmt()).sentence),
        )
    }

    @Test
    fun test_devices_show_only_where_the_server_sent_them_a_member_only_their_own() {
        val pixel = """[{"platform": "android", "name": "Pixel 8", "state": "warning", "reason": "nothing_delivered_yet",
            "reported_date": "2026-12-01T08:00:00Z", "reached_date": null}]"""
        // Test_TeamNotifications.kt: priya, a member, reads her own row with its devices and devon's without any.
        val asMember = checkup(listOf(person(7, "devon", "{}"), person(9, "priya", "{}", devices = pixel)).joinToString(","))
        val (devon, priya) = asMember.people!!
        assertNull(TeamNotifyRules.devicesShown(devon, null))
        assertNull(TeamNotifyRules.devicesShown(devon, TeamNotifyRules.PHONE))
        assertEquals(listOf("Pixel 8"), TeamNotifyRules.devicesShown(priya, null)?.map { it.name })
        assertEquals(emptyList<NotifyDevice>(), TeamNotifyRules.devicesShown(priya, TeamNotifyRules.BROWSER))
        assertNull(TeamNotifyRules.devicesShown(priya, TeamNotifyRules.EMAIL))
        // Test_TeamNotifications.kt: the owner reads every row's, an empty list for someone with none.
        val asOwner = checkup(listOf(person(7, "devon", "{}", devices = "[]"), person(9, "priya", "{}", devices = pixel)).joinToString(","))
        assertEquals(emptyList<NotifyDevice>(), TeamNotifyRules.devicesShown(asOwner.people!![0], null))
        val view = TeamNotifyRules.deviceView(asOwner.people!![1].devices!!.single(), fmt())
        assertEquals("Set up, but nothing was sent or confirmed in the last 7 days.", say(view.reason))
        assertEquals(listOf("Last checked in on December 1.", "Nothing has reached it yet."), view.dates.map(::say))
    }

    // ===== The tab's data, with each request held until the test answers it =====

    private class Server(
        var team: Long? = 1,
        private val clock: () -> Long,
    ) : TeamNotifySource.Host {
        val sent = mutableListOf<TeamRequests.Request>()
        private val answers = mutableListOf<CompletableDeferred<TeamApi.Answer>>()
        val stored = mutableMapOf<String, String>()
        var tests = 0

        // Test_TeamNotifications.kt: answers every request at once when set.
        var responder: ((TeamRequests.Request) -> String)? = null

        override fun teamId(): Long? = team

        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            sent += request
            responder?.let { return answerOf(it(request)) }
            return CompletableDeferred<TeamApi.Answer>().also { answers += it }.await()
        }

        override fun refusal(answer: TeamApi.Answer): String = answer.message ?: "refused"

        override fun changed() = Unit

        override fun testSent() {
            tests += 1
        }

        override fun now(): Long = clock()

        override fun savedLayout(): String? = stored[TeamNotifyRules.LAYOUT_KEY]

        override fun saveLayout(value: String) {
            stored[TeamNotifyRules.LAYOUT_KEY] = value
        }

        fun answerOf(json: String): TeamApi.Answer {
            val body = JsonParser.parseString(json).asJsonObject
            return TeamApi.Answer(body.get("code")?.asInt, body.get("reason")?.asString, body.get("message")?.asString, body)
        }

        fun answer(
            index: Int,
            json: String,
        ) {
            answers[index].complete(answerOf(json))
        }

        fun param(
            index: Int,
            name: String,
        ): List<String> = sent[index].params.filter { it.first == name }.map { it.second }
    }

    private val checkupAnswer = """{"code": 1, "rules": $rulesJson, "people": []}"""

    @Test
    fun test_the_checkup_opens_by_folder_until_by_channel_is_chosen_and_opens_that_way_again_on_this_device() =
        runTest {
            val server = Server { 0 }
            val first = TeamNotifySource(this, server)
            assertEquals(TeamNotifyRules.Layout.FOLDERS, first.layout)
            first.chooseLayout(TeamNotifyRules.Layout.CHANNELS)
            // Test_TeamNotifications.kt: the dialog opened again, with the same device.
            assertEquals(TeamNotifyRules.Layout.CHANNELS, TeamNotifySource(this, server).layout)
        }

    @Test
    fun test_only_the_three_limits_that_act_now_are_drawn_never_the_channel_limits() {
        val rows = TeamNotifyRules.limitRows(NotifyListing.from(JsonParser.parseString(listing()).asJsonObject))
        assertEquals(listOf("notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit"), rows.map { it.name })
        assertEquals(
            "The rest of that hour come in a summary for each site. From 3 to 24. NewsBlur's default is 12.",
            say(TeamNotifyRules.limitHint(rows[2])),
        )
    }

    @Test
    fun test_only_the_owner_sends_a_limit_and_an_out_of_range_value_is_refused_under_its_field_and_put_back() =
        runTest {
            val server = Server { base }
            val source = TeamNotifySource(this, server)
            source.teamRead(1, "manager")
            source.load()
            runCurrent()
            server.answer(0, listing(canSet = false))
            server.answer(1, checkupAnswer)
            runCurrent()
            // Test_TeamNotifications.kt: a manager's typing sends nothing.
            source.typeLimit("notify_hourly_limit", "30")
            assertFalse(source.commitLimit("notify_hourly_limit"))
            assertEquals(2, server.sent.size)
            // Test_TeamNotifications.kt: the owner's 99 goes out, is refused with the server's words, and the field
            // goes back to 20.
            source.load()
            runCurrent()
            server.answer(2, listing())
            server.answer(3, checkupAnswer)
            runCurrent()
            source.typeLimit("notify_hourly_limit", "99")
            assertTrue(source.commitLimit("notify_hourly_limit"))
            runCurrent()
            assertEquals(listOf("99"), server.param(4, "notify_hourly_limit"))
            server.answer(
                4,
                """{"code": -1, "reason": "invalid_limit", "limit": "notify_hourly_limit", "least": 5, "most": 40,
                "message": "Choose a number from 5 to 40."}""",
            )
            runCurrent()
            assertEquals("Choose a number from 5 to 40.", source.limitErrors["notify_hourly_limit"])
            assertNull(source.drafts["notify_hourly_limit"])
            assertEquals(20, TeamNotifyRules.limitRows(source.listing).first().value)
            // Test_TeamNotifications.kt: 25 saves, and the listing it answers with is drawn.
            source.typeLimit("notify_hourly_limit", "25")
            assertNull(source.limitErrors["notify_hourly_limit"])
            assertTrue(source.commitLimit("notify_hourly_limit"))
            runCurrent()
            server.answer(5, listing(hourly(25)))
            runCurrent()
            assertEquals(25, TeamNotifyRules.limitRows(source.listing).first().value)
            assertNull(source.drafts["notify_hourly_limit"])
        }

    @Test
    fun test_a_read_of_the_tab_sent_before_a_limit_change_never_draws_the_limits_from_before_it() =
        runTest {
            val server = Server { base }
            val source = TeamNotifySource(this, server)
            source.teamRead(1, "owner")
            source.load()
            runCurrent()
            server.answer(0, listing())
            server.answer(1, checkupAnswer)
            runCurrent()
            // Test_TeamNotifications.kt: a refresh goes out, then the owner saves 25 before it answers.
            source.load()
            runCurrent()
            source.typeLimit("notify_hourly_limit", "25")
            assertTrue(source.commitLimit("notify_hourly_limit"))
            runCurrent()
            server.answer(4, listing(hourly(25)))
            runCurrent()
            server.answer(2, listing())
            server.answer(3, checkupAnswer)
            runCurrent()
            assertEquals(25, TeamNotifyRules.limitRows(source.listing).first().value)
        }

    @Test
    fun test_an_account_on_no_team_sends_nothing() =
        runTest {
            val server = Server(team = null) { base }
            val source = TeamNotifySource(this, server)
            source.load()
            source.openTest(null, 23)
            source.sendTest(23)
            runCurrent()
            assertTrue(server.sent.isEmpty())
        }

    // ===== Test notifications =====

    @Test
    fun test_not_received_only_once_a_push_went_two_minutes_unanswered_and_never_for_an_email() {
        val created = iso(base)
        val phone = NotifyDelivery(outcome = "accepted", sentDate = iso(base + 30_000))
        fun line(
            channel: String,
            delivery: NotifyDelivery?,
            at: Long,
            started: Boolean? = true,
        ) = say(TeamNotifyRules.testLine(channel, delivery, started, created, at, fmt()).sentence)
        // Test_TeamNotifications.kt: the push went 30 seconds after the test was made, so its 2 minutes end at 2:30.
        assertEquals("Sent. Waiting for the phone to confirm it.", line(TeamNotifyRules.PHONE, phone, base + 149_000))
        assertEquals("Not received.", line(TeamNotifyRules.PHONE, phone, base + 150_000))
        assertEquals(
            "Shown at 7:00 AM.",
            line(TeamNotifyRules.PHONE, phone.copy(ackedDate = iso(base + 40_000), shown = true), base + 600_000),
        )
        assertEquals("Email sent.", line(TeamNotifyRules.EMAIL, NotifyDelivery(outcome = "accepted", sentDate = created), base + 3_600_000))
        assertEquals("Sending...", line(TeamNotifyRules.EMAIL, null, base + 119_000, started = false))
        assertEquals("Not received.", line(TeamNotifyRules.EMAIL, null, base + 120_000, started = false))
        assertEquals("No browser to send to.", line(TeamNotifyRules.BROWSER, NotifyDelivery(), base))
    }

    private fun sentAnswer(vararg people: Pair<Long, String>) =
        """{"code": 1, "test_id": 42, "everyone": false, "sent": [${people.joinToString(",") { """{"user_id": ${it.first}, "username": "${it.second}"}""" }}],
        "skipped": []}"""

    private fun results(
        phone: String,
        email: String = """{"outcome": "accepted", "sent_date": "${iso(base + 2_000)}", "acked_date": null, "shown": null}""",
    ) = """{"code": 1, "test": {"test_id": 42, "sender": {"user_id": 23, "username": "maya"}, "everyone": false,
        "created_date": "${iso(base)}", "recipients": [{"user_id": 23, "username": "maya", "started": true,
        "channels": {"phone": $phone, "browser": {"outcome": null, "sent_date": null, "acked_date": null, "shown": null}, "email": $email}}]}}"""

    private val waitingPhone = """{"outcome": "accepted", "sent_date": "${iso(base + 1_000)}", "acked_date": null, "shown": null}"""
    private val shownPhone = """{"outcome": "accepted", "sent_date": "${iso(base + 1_000)}", "acked_date": "${iso(base + 3_000)}", "shown": true}"""

    private fun reads(server: Server) = server.sent.count { !it.post && it.path == "/team/notifications/test" }

    @Test
    fun test_a_sent_tests_results_are_read_every_5_seconds_while_they_can_change_and_no_more_once_settled() =
        runTest {
            val server = Server { base + testScheduler.currentTime }
            val source = TeamNotifySource(this, server)
            source.teamRead(1, "owner")
            source.openTest(null, 23)
            assertTrue(source.sendTest(23))
            runCurrent()
            assertEquals(listOf("23"), server.param(0, "user_ids"))
            server.answer(0, sentAnswer(23L to "maya"))
            runCurrent()
            assertEquals(1, server.tests)
            assertEquals(1, reads(server))
            server.answer(1, results(waitingPhone))
            runCurrent()
            assertEquals("Sent to you. Answers come in as each of your phones and browsers confirms it.", say(TeamNotifyRules.testSummary(source.sheet?.results, source.serverNow(), 23, fmt())))
            advanceTimeBy(5_001)
            assertEquals(2, reads(server))
            server.answer(2, results(shownPhone))
            runCurrent()
            assertEquals("Confirmed on your phone or browser.", say(TeamNotifyRules.testSummary(source.sheet?.results, source.serverNow(), 23, fmt())))
            // Test_TeamNotifications.kt: settled, nothing is read again.
            advanceTimeBy(300_000)
            assertEquals(2, reads(server))
            assertFalse(source.polling)
        }

    @Test
    fun test_results_that_never_settle_are_read_for_2_minutes_then_no_more_and_a_closed_sheet_reads_nothing() =
        runTest {
            val server = Server { base + testScheduler.currentTime }
            server.responder = { request -> if (request.post) sentAnswer(23L to "maya") else results(waitingPhone) }
            val source = TeamNotifySource(this, server)
            source.teamRead(1, "owner")
            source.openTest(null, 23)
            source.sendTest(23)
            advanceTimeBy(119_000)
            val within = reads(server)
            assertTrue("read every 5 seconds: $within", within >= 23)
            advanceTimeBy(600_000)
            // Test_TeamNotifications.kt: the read at 2 minutes is the last; the push it shows turned Not received.
            assertTrue(reads(server) <= within + 2)
            assertFalse(source.polling)
            val sheet = requireNotNull(source.sheet)
            val phone = TeamNotifyRules.recipientLines(sheet.results!!.recipients!!.single(), sheet.results.createdDate, source.serverNow(), fmt())
            assertEquals("Not received.", say(phone.first().second.sentence))
            // Test_TeamNotifications.kt: another test, and the sheet closed after its first read.
            val before = reads(server)
            source.openTest(null, 23)
            source.sendTest(23)
            runCurrent()
            assertEquals(before + 1, reads(server))
            source.closeTest()
            advanceTimeBy(600_000)
            assertEquals(before + 1, reads(server))
        }

    @Test
    fun test_a_refused_test_stays_on_the_sheet_saying_why_and_when_to_try_again_in_the_readers_time() =
        runTest {
            val server = Server { base }
            val source = TeamNotifySource(this, server)
            source.teamRead(1, "member")
            source.openTest(9, 23)
            assertEquals(TeamNotifySource.To.CHOSEN, source.sheet?.to)
            source.sendTest(23)
            runCurrent()
            assertEquals(listOf("9"), server.param(0, "user_ids"))
            server.answer(
                0,
                """{"code": -1, "reason": "test_too_soon", "message": "You sent a test notification less than 5 minutes ago.",
                "retry_date": "2026-12-06T15:05:00Z"}""",
            )
            runCurrent()
            val sheet = requireNotNull(source.sheet)
            assertEquals("You sent a test notification less than 5 minutes ago.", sheet.refusal)
            assertEquals("Try again at 7:05 AM.", say(requireNotNull(TeamNotifyRules.retrySentence(sheet.retryDate, base, fmt()))))
            assertEquals(
                "Try again on December 7 at 7:05 AM.",
                say(requireNotNull(TeamNotifyRules.retrySentence("2026-12-07T15:05:00Z", base, fmt()))),
            )
            assertTrue(source.canSend())
            assertFalse(source.polling)
        }

    // ===== Sentences =====

    @Test
    fun test_a_count_of_one_reads_singular() {
        assertEquals("1 teammate won't get some team notifications", say(TeamNotifyRules.calloutTitle(1)))
        assertEquals("2 teammates won't get some team notifications", say(TeamNotifyRules.calloutTitle(2)))
        val one = NotifyTest(createdDate = iso(base), recipients = listOf(NotifyRecipient(9, "priya", true, emptyMap())))
        assertEquals(
            "Confirmed on a phone or browser by 0 of 1 teammate.",
            say(TeamNotifyRules.testSummary(one, base + 1_000, 23, fmt())),
        )
    }

    @Test
    fun test_a_date_is_read_as_utc_and_said_in_the_readers_own_zone() {
        // Test_TeamNotifications.kt: 03:00 UTC on December 5 is still December 4 in Los Angeles.
        val health = NotifyHealth("ok", null, "2026-12-05T03:00:00Z")
        assertEquals(
            "The last notification went out, or a test was confirmed, on December 4.",
            say(TeamNotifyRules.reasonSentence(TeamNotifyRules.PHONE, health, fmt())),
        )
        assertEquals(
            "The last notification went out, or a test was confirmed, on December 5.",
            say(TeamNotifyRules.reasonSentence(TeamNotifyRules.PHONE, health, fmt(zone = TimeZone.getTimeZone("UTC")))),
        )
        assertEquals("Try again at 7:05 AM.", say(requireNotNull(TeamNotifyRules.retrySentence("2026-12-06T15:05:00Z", base, fmt()))))
    }

    @Test
    fun test_a_rule_says_what_it_sends_how_often_to_whom_and_who_set_changed_or_required_it_never_naming_a_deleted_account() {
        val listing = requireNotNull(NotifyListing.from(JsonParser.parseString(listing()).asJsonObject))
        val (courts, site) = TeamNotifyRules.columns(listing.rules)
        val names = { ids: List<Long> -> ids.mapNotNull { mapOf(7L to "devon", 9L to "priya")[it] } }
        assertEquals(
            "Only Focus stories. Sent to phones and by email. Each story arrives as it comes. For everyone who gets this folder.",
            TeamNotifyRules.ruleSentences(courts, names).joinToString(" ", transform = ::say),
        )
        assertEquals(
            "Every new story. Sent to browsers. The first story arrives at once, then one summary an hour. For devon and priya.",
            TeamNotifyRules.ruleSentences(site, names).joinToString(" ", transform = ::say),
        )
        assertEquals("For chosen teammates, none of whom get it now.", say(TeamNotifyRules.ruleSentences(site) { emptyList() }.last()))
        assertEquals("Set by devon on November 28.", TeamNotifyRules.provenance(courts, base, fmt()).joinToString(" ", transform = ::say))
        // Test_TeamNotifications.kt: the site's rule was changed today by an account deleted since.
        assertEquals(
            "Set by devon on December 1. Changed by a former teammate today at 6:00 AM. Required by devon on December 2.",
            TeamNotifyRules.provenance(site, base, fmt()).joinToString(" ", transform = ::say),
        )
        assertEquals("A site in Courts", say(requireNotNull(TeamNotifyRules.ruleWhere(site) { if (it == 31L) "Courts" else null })))
    }
}
