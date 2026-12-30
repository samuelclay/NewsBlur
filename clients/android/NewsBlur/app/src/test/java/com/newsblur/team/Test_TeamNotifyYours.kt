package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Feed
import com.newsblur.team.TeamNotifyYours.Control
import com.newsblur.team.TeamNotifyYours.DeviceAction
import com.newsblur.team.TeamNotifyYours.OwnCheckup
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

// Test_TeamNotifyYours.kt: a teammate's own team notifications on Android (TeamNotifyYours.kt, TeamNotifyYoursSource.kt),
// the web's common/team_notifications.js and node/tests/team_notify_yours.test.js, and iOS's TeamNotifyYoursTests.swift.
//
// The ways it can fail, listed before its code (design 2 11h, the brief, the iOS list): a required rule's control sends a
// choice; the last chip off loses the chips; a refusal leaves the control showing what was not saved; two quick changes
// on one rule cross and the older answer wins; a choice on a folder's rule shows on one site only; the own row shows a
// channel only a rule sends, or saves the effective list back as the person's own; a save on a site that is no team's
// goes without own=1 or changes in any other way (Test_NotificationFrequency.kt); the result line names a channel the
// person dropped that nothing else sends, or misses one their own setting still asks for; "From your team" lists a
// folder's rule once per site; a team site with no own setting is listed among the person's own sites; a rule's
// sentence glues "from" or "in" from parts, or reads a frequency the server did not send; a deleted account reads
// "null"; the checkup shows another teammate's row, or draws a section or asks the server for an account on no team; the
// device line offers to ask when Android no longer lets the app ask; an unknown channel, trigger, frequency or
// permission crashes or shows a raw word; a feed list without the new keys (an older server) changes anything; an own
// save's answer is lost, or a refused one says nothing; a filter chosen with no channel on sends a setting.
class Test_TeamNotifyYours {
    @After
    fun forgetSummary() = TeamNotifySummary.reset()

    private val words = TeamNotifyRules.PlaceWords("A site", "The team's folders")

    private val fmt =
        TeamNotifyRules.Formats(
            TimeZone.getTimeZone("America/Los_Angeles"),
            Locale.US,
            requireNotNull(TeamDialogRules.parseDate("2026-12-06T15:00:00Z")),
            "MMMM d",
            "MMMM d, yyyy",
            "h:mm a",
        )

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private val courts = """{"kind": "folder", "folder_id": 31, "folder_path": ["Courts"]}"""
    private val cityHall = """{"kind": "folder", "folder_id": 30, "folder_path": ["City Hall"]}"""
    private val topFolder = """{"kind": "folder", "folder_id": 1, "folder_path": []}"""

    private fun sitePlace(feedId: Long) = """{"kind": "site", "feed_id": $feedId}"""

    private fun entry(
        ruleId: Long,
        place: String,
        trigger: String = "focus",
        frequency: String = "immediately",
        channels: String = """["phone", "email"]""",
        dropped: String = "[]",
        off: Boolean = false,
        required: Boolean = false,
        setBy: String = """{"user_id": 7, "username": "devon"}""",
        requiredBy: String = "null",
    ) = """{"rule_id": $ruleId, "place": $place, "trigger": "$trigger", "frequency": "$frequency", "channels": $channels,
            "dropped": $dropped, "off": $off, "required": $required, "set_by": $setBy, "changed_by": null, "required_by": $requiredBy}"""

    /** A site as the feed list gives it: entries null for a site that is no team's. */
    private fun site(
        id: Long,
        title: String,
        entries: List<String>?,
        types: String? = null,
        filter: String? = null,
        own: String? = null,
    ): Feed {
        val fields =
            listOfNotNull(
                """"id": $id, "feed_title": "$title", "active": true""",
                types?.let { """"notification_types": $it""" },
                filter?.let { """"notification_filter": "$it"""" },
                entries?.let { """"team_notifications": [${it.joinToString(", ")}]""" },
                own?.let { """"notification_own": $it""" },
            )
        return Gson().fromJson("{${fields.joinToString(", ")}}", Feed::class.java)
    }

    private fun one(feed: Feed): NotifyEntry = TeamNotifyYours.entries(feed).single()

    private fun answer(
        body: String?,
        status: Int = 0,
    ): TeamApi.Answer {
        val parsed = body?.let(::json) ?: return TeamApi.Answer(null, null, null, null, status)
        fun text(key: String) = parsed.get(key)?.takeIf { it.isJsonPrimitive }?.asString
        return TeamApi.Answer(parsed.get("code")?.takeIf { it.isJsonPrimitive }?.asInt, text("reason"), text("message"), parsed)
    }

    /** The screen as the source sees it: every request waits until the test answers it. */
    private class Host(
        var team: Long? = 1L,
        val viewer: Long? = 9L,
    ) : TeamNotifyYoursSource.Host {
        val sent = mutableListOf<TeamRequests.Request>()
        val waiting = ArrayDeque<CompletableDeferred<TeamApi.Answer>>()
        val laid = mutableListOf<JsonObject>()

        override fun teamId(): Long? = team

        override fun viewerId(): Long? = viewer

        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            sent += request
            return CompletableDeferred<TeamApi.Answer>().also { waiting.addLast(it) }.await()
        }

        override suspend fun lay(map: JsonObject) {
            laid += map
        }

        override fun changed() = Unit

        fun answer(answer: TeamApi.Answer) = waiting.removeFirst().complete(answer)

        /** Every request still out gets no answer, so the test ends with nothing left running. */
        fun finish() {
            while (waiting.isNotEmpty()) answer(TeamApi.Answer(null, null, null, null))
        }
    }

    private fun params(request: TeamRequests.Request): Set<Pair<String, String>> = request.params.toSet()

    @Test
    fun test_a_required_rules_controls_send_nothing() =
        runTest {
            val required = one(site(4512, "LessWrong", listOf(entry(15, cityHall, required = true, dropped = """["phone"]""", off = true))))
            val block = TeamNotifyYours.block(required)
            assertTrue("A required rule's chips are all on and locked, whatever was chosen before", block.chips.all { it.on && it.locked })
            assertTrue(block.switchOn)

            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            assertFalse(source.press(required, Control.Switch))
            assertFalse(source.press(required, Control.ChipOf("phone")))
            runCurrent()
            assertTrue("Nothing reaches the server from a required rule's controls", host.sent.isEmpty())
        }

    @Test
    fun test_the_last_chip_off_turns_the_rule_off_and_keeps_its_chips_for_turning_it_on_again() {
        val priya = one(site(4512, "Bayport", listOf(entry(12, courts, dropped = """["phone"]"""))))
        val change = TeamNotifyYours.choiceChange(priya, Control.ChipOf("email"))
        assertEquals(mapOf("off" to true), change)
        val turnedOff = TeamNotifyYours.choiceApplied(priya, requireNotNull(change))
        assertEquals(listOf("phone"), turnedOff.dropped)
        assertFalse(TeamNotifyYours.block(turnedOff).switchOn)

        // Test_TeamNotifyYours.kt: on again, the chips come back as they were: email on, phone still dropped.
        val back = TeamNotifyYours.choiceApplied(turnedOff, requireNotNull(TeamNotifyYours.choiceChange(turnedOff, Control.Switch)))
        assertEquals(listOf(TeamNotifyYours.Chip("phone", false, false), TeamNotifyYours.Chip("email", true, false)), TeamNotifyYours.block(back).chips)

        // Test_TeamNotifyYours.kt: a rule whose every channel was dropped takes them all back when turned on.
        val allDropped = one(site(4512, "Bayport", listOf(entry(12, courts, dropped = """["phone", "email"]"""))))
        assertEquals(mapOf("off" to false, "phone_off" to false, "email_off" to false), TeamNotifyYours.choiceChange(allDropped, Control.Switch))
        val request = TeamNotifyYours.choiceRequest(1, 12, mapOf("phone_off" to true))
        assertEquals(setOf("team_id" to "1", "rule_id" to "12", "phone_off" to "true"), params(request))
    }

    @Test
    fun test_a_refusal_shows_its_words_and_puts_the_control_back() =
        runTest {
            val stored = one(site(4512, "Bayport", listOf(entry(12, courts))))
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)

            assertTrue(source.press(stored, Control.ChipOf("phone")))
            assertEquals("Shown at once while it is out", listOf("phone"), source.shown(stored).dropped)
            runCurrent()
            host.answer(answer("""{"code": -1, "reason": "rule_required", "message": "devon made these notifications required."}"""))
            runCurrent()
            assertEquals(stored, source.shown(stored))
            assertEquals("devon made these notifications required.", source.errors[12L]?.message)

            assertTrue(source.press(stored, Control.ChipOf("phone")))
            runCurrent()
            host.answer(answer(null))
            runCurrent()
            assertEquals(stored, source.shown(stored))
            assertEquals("A lost answer says the change was not saved", TeamNotifyYoursSource.ChoiceError(null), source.errors[12L])
            assertTrue(host.laid.isEmpty())
        }

    @Test
    fun test_one_choice_at_a_time_so_a_later_answer_always_holds_the_earlier_choice() =
        runTest {
            val stored = one(site(4512, "Bayport", listOf(entry(12, courts))))
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)

            assertTrue(source.press(stored, Control.ChipOf("phone")))
            assertFalse("A second press while the first is out is refused", source.press(source.shown(stored), Control.ChipOf("email")))
            runCurrent()
            assertEquals(1, host.sent.size)
            host.answer(answer("""{"code": 1, "rule_id": 12, "choice": {"phone_off": true}, "notifications_by_feed": {}}"""))
            runCurrent()
            assertEquals(12L, source.saved)
            assertTrue(source.press(stored, Control.ChipOf("email")))
            runCurrent()
            host.finish()
        }

    @Test
    fun test_a_choice_on_a_folders_rule_shows_on_every_site_it_reaches() =
        runTest {
            val first = site(4512, "Bayport", listOf(entry(12, courts)), types = """["email", "ios", "android"]""", filter = "focus")
            val second = site(4513, "Harbor Court", listOf(entry(12, courts)), types = """["email", "ios", "android"]""", filter = "focus")
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            source.press(one(first), Control.ChipOf("phone"))
            runCurrent()
            val dropped = entry(12, courts, dropped = """["phone"]""")
            host.answer(
                answer(
                    """{"code": 1, "rule_id": 12, "choice": {"off": false, "phone_off": true, "browser_off": false, "email_off": false},
                        "notifications_by_feed": {
                          "4512": {"notification_types": ["email"], "notification_filter": "focus", "notification_frequency": "immediately",
                                   "team_notifications": [$dropped], "notification_own": null},
                          "4513": {"notification_types": ["email"], "notification_filter": "focus", "notification_frequency": "immediately",
                                   "team_notifications": [$dropped], "notification_own": null}}}""",
                ),
            )
            runCurrent()

            // Test_TeamNotifyYours.kt: the answer is laid on the app's feeds, every site the rule reaches included,
            // with no feed list load.
            val feeds = mutableMapOf("4512" to first, "4513" to second)
            val db = mockk<BlurDatabaseHelper>(relaxed = true)
            every { db.getAllFeeds() } returns feeds.keys
            every { db.getFeed(any()) } answers { feeds[firstArg()] }
            assertEquals(2, TeamNotifyYours.layOnFeeds(db, host.laid.single()))
            for (feed in feeds.values) {
                assertEquals(listOf("phone"), one(feed).dropped)
                assertEquals(listOf("email"), feed.notificationTypes)
                assertTrue("Still a team site, with no own setting", TeamNotifyYours.isTeamSite(feed) && feed.notificationOwn == null)
            }
            assertEquals(listOf("4512", "4513"), TeamNotifyYours.reachingMe(feeds.values).single().feedIds)
        }

    @Test
    fun test_the_own_row_shows_and_saves_the_own_setting_never_what_the_rules_send() =
        runTest {
            val bayport =
                site(
                    4512,
                    "Bayport",
                    listOf(entry(12, courts)),
                    types = """["email", "web", "ios", "android"]""",
                    filter = "unread",
                    own = """{"notification_types": ["email"], "notification_filter": "focus", "notification_frequency": "hour_6"}""",
                )
            val row = TeamNotifyYours.ownFeed(bayport)
            assertEquals(listOf("email"), row.notificationTypes)
            assertEquals("focus", row.notificationFilter)
            assertEquals("hour_6", row.notificationFrequency)

            val none = TeamNotifyYours.ownFeed(site(4513, "Harbor Court", listOf(entry(12, courts)), types = """["ios", "android"]""", filter = "focus"))
            assertEquals("No own setting: no channel, and Unread", emptyList<String>(), none.notificationTypes)
            assertEquals(Feed.NOTIFY_FILTER_UNREAD, none.notificationFilter)

            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            row.notificationTypes.add("android")
            assertTrue(source.ownChanged(row, null, filterOnly = false))
            runCurrent()
            assertEquals(
                "The own setting alone, with own=1 and no frequency it wasn't asked to change",
                setOf("feed_id" to "4512", "notification_types" to "email", "notification_types" to "android", "notification_filter" to "focus", "own" to "1"),
                params(host.sent.single()),
            )
            assertEquals("/notifications/feed/", host.sent.single().path)

            // Test_TeamNotifyYours.kt: a site that is no team's saves as before, through FeedUtils, and nothing here.
            val plain = site(77, "Ledger", null, types = """["ios"]""", filter = "unread")
            assertSame(plain, TeamNotifyYours.ownFeed(plain))
            assertFalse(source.ownChanged(plain, null, filterOnly = false))
            assertEquals(1, host.sent.size)
            host.finish()
        }

    @Test
    fun test_only_the_last_own_save_out_is_laid_and_a_refused_one_says_why() =
        runTest {
            val bayport = site(4512, "Bayport", listOf(entry(12, courts)), types = """["email"]""", filter = "focus")
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            val row = source.ownRow(bayport).apply { notificationTypes.add("web") }
            source.ownChanged(row, null, filterOnly = false)
            runCurrent()
            val again = source.ownRow(bayport)
            assertSame("The row keeps showing what is out", row, again)
            again.notificationTypes.add("android")
            source.ownChanged(again, null, filterOnly = false)
            runCurrent()

            host.answer(answer("""{"result": "ok", "notifications_by_feed": {"4512": {"notification_types": ["email", "web"]}}}"""))
            runCurrent()
            assertTrue("An earlier save answered after a later one went out is not laid", host.laid.isEmpty())
            host.answer(answer("""{"code": -1, "reason": "invalid_frequency", "message": "Choose how often again."}"""))
            runCurrent()
            assertEquals(TeamNotifyYoursSource.Notice("Choose how often again."), source.takeNotice())
            assertNull(source.takeNotice())
            assertEquals("The row goes back to what was saved", emptyList<String>(), source.ownRow(bayport).notificationTypes)

            source.ownChanged(source.ownRow(bayport).apply { notificationTypes.add("web") }, "hour_1", filterOnly = false)
            runCurrent()
            assertTrue(("notification_frequency" to "hour_1") in params(host.sent.last()))
            host.answer(answer("""{"result": "ok", "notifications_by_feed": {"4512": {"notification_types": ["email", "web"]}}}"""))
            runCurrent()
            assertEquals(1, host.laid.size)

            source.ownChanged(source.ownRow(bayport).apply { notificationTypes.add("ios") }, null, filterOnly = false)
            runCurrent()
            host.answer(answer(null))
            runCurrent()
            assertEquals("No answer reads as the connection line", TeamNotifyYoursSource.Notice(null), source.takeNotice())
        }

    @Test
    fun test_unread_or_focus_saves_at_once_while_a_channel_is_on_and_waits_with_none() =
        runTest {
            val bayport = site(4512, "Bayport", listOf(entry(12, courts)), types = """["email"]""", filter = "focus")
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            val row = source.ownRow(bayport).apply { notificationFilter = Feed.NOTIFY_FILTER_FOCUS }
            assertTrue(source.ownChanged(row, null, filterOnly = true))
            runCurrent()
            assertTrue("No channel on: nothing to save", host.sent.isEmpty())
            assertEquals(Feed.NOTIFY_FILTER_FOCUS, source.ownRow(bayport).notificationFilter)

            row.notificationTypes.add("android")
            source.ownChanged(row, null, filterOnly = false)
            runCurrent()
            assertTrue(("notification_filter" to "focus") in params(host.sent.single()))
            host.answer(answer("""{"notifications_by_feed": {}}"""))
            runCurrent()
            source.ownChanged(source.ownRow(bayport).apply { notificationTypes.add("web") }, null, filterOnly = true)
            runCurrent()
            assertEquals("A channel on: the filter saves at once", 2, host.sent.size)
            host.finish()
        }

    @Test
    fun test_the_result_line_says_every_source_together_as_the_server_joined_them() {
        // Test_TeamNotifyYours.kt: priya on Bayport, the contract's example: her own email, Courts' phone dropped, and
        // the site's required browser. The phone she dropped is not named; her own email still is.
        val priya = site(4512, "Bayport", listOf(entry(12, courts, dropped = """["phone"]""")), types = """["email", "web"]""", filter = "unread")
        assertEquals("You get Bayport in your browser and by email.", say(TeamNotifyYours.resultSentence(priya.notificationTypes, "Bayport")))
        assertEquals("You get Bayport on your phone.", say(TeamNotifyYours.resultSentence(listOf("android"), "Bayport")))
        assertEquals("You get Bayport on your phone.", say(TeamNotifyYours.resultSentence(listOf("ios", "fax"), "Bayport")))
        assertEquals(
            "You get Bayport on your phone, in your browser and by email.",
            say(TeamNotifyYours.resultSentence(listOf("email", "web", "ios", "android"), "Bayport")),
        )
        assertEquals("No notifications from Bayport reach you.", say(TeamNotifyYours.resultSentence(null, "Bayport")))
    }

    @Test
    fun test_a_rules_sentence_is_whole_for_a_site_or_a_folder_and_says_no_frequency_it_wasnt_sent() {
        fun sentence(raw: String): String {
            val entry = one(site(4512, "Bayport", listOf(raw)))
            return say(TeamNotifyYours.entrySentence(entry, TeamNotifyYours.placeName(entry.place, { "Bayport" }, words)))
        }
        assertEquals("Only Focus stories from Bayport, every hour.", sentence(entry(15, sitePlace(4512), frequency = "hour_1")))
        assertEquals("Every new story in Courts, as it comes.", sentence(entry(12, courts, trigger = "every")))
        assertEquals("Every new story in City Hall, once a day.", sentence(entry(11, cityHall, trigger = "every", frequency = "hour_24")))
        assertEquals("Only Focus stories in The team's folders, every 6 hours.", sentence(entry(1, topFolder, frequency = "hour_6")))
        assertEquals("Every new story in Courts.", sentence(entry(12, courts, trigger = "every", frequency = "hour_3")))
        assertEquals("Team notifications in Courts.", sentence(entry(12, courts, trigger = "liked")))
        assertEquals("Team notifications from Bayport.", sentence(entry(15, sitePlace(4512), trigger = "liked", frequency = "hour_3")))
        val missing = one(site(4512, "Bayport", listOf(entry(15, sitePlace(9999)))))
        assertEquals("A site", TeamNotifyYours.placeName(missing.place, { null }, words))
    }

    @Test
    fun test_a_deleted_account_is_never_named() {
        fun by(raw: String): List<String> {
            val entry = one(site(4512, "Bayport", listOf(raw)))
            return TeamNotifyYours.entryBy(entry, "City Hall").map(::say)
        }
        assertEquals(listOf("Set by devon."), by(entry(12, courts)))
        assertEquals(emptyList<String>(), by(entry(12, courts, setBy = "null")))
        assertEquals(emptyList<String>(), by(entry(12, courts, setBy = """{"user_id": 7, "username": null}""")))
        assertEquals(
            listOf("Required by maya for City Hall.", "You can change the rule in the settings of City Hall. Everyone sees who changed it."),
            by(entry(15, cityHall, required = true, requiredBy = """{"user_id": 1, "username": "maya"}""")),
        )
        assertEquals(
            listOf("Required for City Hall.", "You can change the rule in the settings of City Hall. Everyone sees who changed it."),
            by(entry(15, cityHall, required = true, requiredBy = "null")),
        )
    }

    @Test
    fun test_a_channel_trigger_or_value_this_app_doesnt_know_is_left_out_and_never_crashes() {
        val pager = one(site(4512, "Bayport", listOf(entry(12, courts, channels = """["pager", "email", "phone"]"""))))
        assertEquals("Known channels only, in the checkup's order", listOf("phone", "email"), TeamNotifyYours.block(pager).chips.map { it.channel })
        assertNull(TeamNotifyYours.choiceChange(pager, Control.ChipOf("pager")))

        // Test_TeamNotifyYours.kt: an entry that can't be read is left out and the others stay.
        val odd = site(4512, "Bayport", listOf(entry(12, courts), """{"rule_id": "thirteen", "place": $courts}""", """{"rule_id": 14}""", "15"))
        assertEquals(listOf(12L), TeamNotifyYours.entries(odd).map { it.ruleId })

        val line = TeamNotifyYours.deviceLine("provisional", appOn = true, tablet = false)
        assertEquals(TeamNotifyYours.DeviceLine(R.string.team_yours_this_phone, TeamNotifyRules.Tone.BLANK, R.string.team_yours_device_unknown, DeviceAction.NONE), line)
        assertEquals(DeviceAction.NONE, TeamNotifyYours.deviceLine(null, appOn = true, tablet = true).action)
    }

    @Test
    fun test_a_feed_list_without_the_new_keys_changes_nothing() {
        val older = Gson().fromJson("""{"id": 77, "feed_title": "Ledger", "active": true, "notification_types": ["android"], "notification_filter": "unread"}""", Feed::class.java)
        assertNull(older.teamNotifications)
        assertFalse(TeamNotifyYours.isTeamSite(older))
        assertSame(older, TeamNotifyYours.ownFeed(older))
        assertTrue(TeamNotifyYours.listedAmongOwn(older))
        assertTrue(TeamNotifyYours.reachingMe(listOf(older)).isEmpty())

        // Test_TeamNotifyYours.kt: a value of a shape the app doesn't expect reads as no team rules, and loads.
        val odd = Gson().fromJson("""{"id": 78, "feed_title": "Odd", "active": true, "team_notifications": "soon", "notification_own": 3}""", Feed::class.java)
        assertFalse(TeamNotifyYours.isTeamSite(odd))
        assertNull(TeamNotifyYours.ownSetting(odd.notificationOwn))

        // Test_TeamNotifyYours.kt: an answer's map from an older server, with no team keys, leaves a site no team's.
        val laid = TeamRuleEditor.laidNotifications(TeamRuleEditor.FeedNotify(listOf("android"), "unread", null), json("""{"notification_types": ["android"], "notification_filter": "unread"}"""))
        assertNull(laid)
    }

    @Test
    fun test_from_your_team_lists_each_rule_once_folders_in_the_teams_order() {
        val feeds =
            listOf(
                site(4513, "Harbor Court", listOf(entry(12, courts))),
                site(4512, "Bayport", listOf(entry(12, courts))),
                site(4600, "LessWrong", listOf(entry(15, sitePlace(4600)))),
                site(4700, "Council", listOf(entry(11, cityHall))),
                site(77, "Ledger", null, types = """["ios"]""", filter = "unread"),
            )
        val reaching = TeamNotifyYours.reachingMe(feeds)
        assertEquals(listOf(11L, 12L, 15L), reaching.map { it.entry.ruleId })
        assertEquals(listOf("4512", "4513"), reaching[1].feedIds)
    }

    @Test
    fun test_a_team_site_is_listed_among_the_own_sites_only_for_an_own_setting() {
        val rulesOnly = site(4512, "Bayport", listOf(entry(12, courts)), types = """["ios", "android", "email"]""", filter = "focus")
        assertFalse(TeamNotifyYours.listedAmongOwn(rulesOnly))
        val withOwn = site(4512, "Bayport", listOf(entry(12, courts)), types = """["email"]""", filter = "focus", own = """{"notification_types": ["email"], "notification_filter": "focus"}""")
        assertTrue(TeamNotifyYours.listedAmongOwn(withOwn))
        val noRulesLeft = site(4513, "Harbor Court", emptyList(), own = "null")
        assertFalse(TeamNotifyYours.listedAmongOwn(noRulesLeft))
        assertTrue("A site with no rules reaching the person is still a team site", TeamNotifyYours.isTeamSite(noRulesLeft))
    }

    private val checkup =
        """{"code": 1,
            "rules": [
              {"rule_id": 12, "place": $courts, "trigger": "focus", "audience": "everyone", "phone": true, "browser": false, "email": true, "required": false},
              {"rule_id": 15, "place": $cityHall, "trigger": "every", "audience": "everyone", "phone": true, "browser": false, "email": false, "required": true}],
            "people": [
              {"user_id": 7, "username": "devon", "role": "manager",
               "channels": {"phone": {"state": "problem", "reason": "no_device", "as_of": null}},
               "cells": {"12": {"cell": "reached", "state": "problem", "channels": {}, "dropped": []}}},
              {"user_id": 9, "username": "priya", "role": "member",
               "channels": {"phone": {"state": "ok", "reason": null, "as_of": "2026-12-05T10:00:00Z"},
                            "browser": {"state": "problem", "reason": "no_device", "as_of": null},
                            "email": {"state": "ok", "reason": null, "as_of": null}},
               "cells": {"12": {"cell": "turned_off"},
                         "15": {"cell": "reached", "state": "ok", "channels": {"phone": {"state": "ok", "reason": null, "as_of": "2026-12-05T10:00:00Z"}}, "dropped": []}},
               "devices": [{"platform": "android", "name": "Pixel 8", "state": "ok", "reason": null,
                            "reported_date": "2026-12-05T09:58:00Z", "reached_date": "2026-12-05T10:00:00Z"}]}]}"""

    @Test
    fun test_your_checkup_is_asked_once_with_own_and_draws_the_readers_row_alone() =
        runTest {
            val host = Host()
            val source = TeamNotifyYoursSource(this, host)
            source.screenOpened()
            assertEquals(OwnCheckup.Loading, source.checkup)
            runCurrent()
            val request = host.sent.single()
            assertEquals(TeamNotifyYours.CHECKUP_PATH, request.path)
            assertFalse(request.post)
            assertEquals(setOf("team_id" to "1", "own" to "1"), params(request))
            host.answer(answer(checkup))
            runCurrent()
            val shown = source.checkup as OwnCheckup.Shown
            assertEquals("priya", shown.person.username)
            assertEquals(listOf(15L, 12L), shown.columns.map { it.ruleId })

            // Test_TeamNotifyYours.kt: an account on no team asks nothing and draws no section.
            val alone = Host(team = null)
            val none = TeamNotifyYoursSource(this, alone)
            none.screenOpened()
            runCurrent()
            assertTrue(alone.sent.isEmpty())
            assertEquals(OwnCheckup.Hidden, none.checkup)
        }

    @Test
    fun test_your_checkup_shows_a_refusal_alone_the_connection_line_or_nothing_for_an_older_server() {
        assertEquals(OwnCheckup.Hidden, TeamNotifyYours.ownCheckup(answer(null, status = 404), 9L))
        assertEquals(OwnCheckup.Hidden, TeamNotifyYours.ownCheckup(answer("""{"code": -1, "reason": "not_found", "message": "No team."}"""), 9L))
        assertEquals(
            OwnCheckup.Quiet("This team's plan has ended, so its notifications aren't sent right now."),
            TeamNotifyYours.ownCheckup(
                answer("""{"code": -1, "reason": "notifications_paused", "message": "This team's plan has ended, so its notifications aren't sent right now."}"""),
                9L,
            ),
        )
        assertEquals(OwnCheckup.Quiet(null), TeamNotifyYours.ownCheckup(answer(null), 9L))
        assertEquals(OwnCheckup.Quiet(null), TeamNotifyYours.ownCheckup(answer(null, status = 500), 9L))
        assertEquals("Not in the answer: nothing to draw", OwnCheckup.Hidden, TeamNotifyYours.ownCheckup(answer(checkup), 42L))
    }

    @Test
    fun test_a_rule_or_channel_the_person_turned_off_is_their_grey_choice_never_a_problem() {
        val shown = TeamNotifyYours.ownCheckup(answer(checkup), 9L) as OwnCheckup.Shown
        fun cell(channel: String) = TeamNotifyYours.ownCell(shown.person, channel, shown.columns, words, fmt)

        val email = cell("email")
        assertEquals(TeamNotifyRules.Tone.OFF, email.tone)
        assertEquals(R.string.team_yours_turned_off_by_you, email.word)
        assertNull("Their choice has no reason to explain", email.reason)
        assertEquals(listOf("Courts"), email.droppedPlaces)

        val phone = cell("phone")
        assertEquals(TeamNotifyRules.Tone.GOOD, phone.tone)
        assertEquals("Phone still comes from City Hall; Courts' phone is off by choice", listOf("Courts"), phone.droppedPlaces)
        assertEquals("The last notification went out, or a test was confirmed, on December 5.", phone.reason?.let(::say))

        val browser = cell("browser")
        assertFalse("No rule sends to the browser", browser.used)
    }

    @Test
    fun test_the_device_line_offers_to_ask_only_while_android_was_never_asked() {
        fun action(
            permission: String,
            appOn: Boolean = true,
        ) = TeamNotifyYours.deviceLine(permission, appOn, tablet = false).action
        assertEquals(DeviceAction.ASK, action("not_asked"))
        assertEquals("Refused once, Android may no longer ask: the system's page instead", DeviceAction.SYSTEM_SETTINGS, action("denied"))
        assertEquals(DeviceAction.SYSTEM_SETTINGS, action("denied", appOn = false))
        assertEquals(DeviceAction.APP_SETTINGS, action("allowed", appOn = false))
        assertEquals(DeviceAction.NONE, action("allowed"))
        assertEquals(R.string.team_yours_device_allowed, TeamNotifyYours.deviceLine("allowed", true, tablet = false).sentence)
        assertEquals(R.string.team_yours_this_tablet, TeamNotifyYours.deviceLine("allowed", true, tablet = true).title)
    }
}
