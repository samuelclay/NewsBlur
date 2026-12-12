package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.team.TeamRuleEditor.Fields
import com.newsblur.team.TeamRuleEditor.Pick
import com.newsblur.team.TeamRuleEditor.Place
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

// Test_TeamRuleEditor.kt: the team's notification rule editor (TeamRuleEditor.kt, TeamRuleEditorSource.kt), its menus
// item (TeamMenus.notificationsPlace) and the banner's line and summary (TeamNotifySummary.kt), the web's
// common/team_notifications.js and node/tests/team_rule_editor.test.js, and iOS's TeamRuleEditorTests.swift.
//
// The ways it can fail, listed before its code (design 2 11g, the brief, the iOS list): a save sends fields the person
// didn't change, so a teammate's change to another field is undone; a new rule goes without its trigger; "Chosen
// teammates" saves with nobody, or its last one can be cleared; a refusal leaves the control showing what wasn't saved,
// or loses the server's words; "Same as" or Off removes a rule that had something to lose without asking, or asks for
// one that had nothing; the estimate is asked for Off or "Same as", or twice at once, or reads wrong for 1, for 0 or for
// an approximate answer; a teammate who turned the rule off, or dropped every channel, is counted in "Reaching"; the
// remove question counts them; a site's rule shows after its site left the team's folders; a member who can't edit the
// folders can't set notifications; the made optional line is lost, or stays after a later change; the menu item shows
// on a site that is no team's, or opens no folder for a team site kept in a person's own folder; the banner names the
// rule's folder in the Everyone sentence on a folder covered from above, asks the server on every folder opened, or
// never again after a rule change; a site the answer's notifications_by_feed leaves out keeps its notifications.
class Test_TeamRuleEditor {
    @After
    fun forgetSummary() = TeamNotifySummary.reset()

    private val la = TimeZone.getTimeZone("America/Los_Angeles")
    private val base = requireNotNull(TeamDialogRules.parseDate("2026-12-06T15:00:00Z"))

    private fun fmt(now: Long = base) = TeamNotifyRules.Formats(la, Locale.US, now, "MMMM d", "MMMM d, yyyy", "h:mm a")

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private val words = TeamNotifyRules.PlaceWords("A site", "The team's folders")

    // Test_TeamRuleEditor.kt: the demo team's folders: the top level folder (1), Courts (3) with Bayport (4512), City
    // Hall (2), and Labor (5) inside Port and Shipping (4).
    private val folders =
        requireNotNull(
            TeamFolderListing.from(
                json(
                    """{"team_id": 1, "can_edit": false,
                      "members": [{"user_id": 1, "username": "maya", "role": "owner"}, {"user_id": 2, "username": "devon", "role": "manager"},
                                  {"user_id": 3, "username": "priya", "role": "member"}],
                      "folders": [{"id": 1, "parent_id": null, "title": "Harbor Dispatch", "path": [], "sites": []},
                                  {"id": 2, "parent_id": 1, "title": "City Hall", "path": ["City Hall"], "sites": []},
                                  {"id": 3, "parent_id": 1, "title": "Courts", "path": ["Courts"],
                                   "sites": [{"feed_id": 4512, "feed_title": "Bayport", "also_in": []}]},
                                  {"id": 4, "parent_id": 1, "title": "Port and Shipping", "path": ["Port and Shipping"], "sites": []},
                                  {"id": 5, "parent_id": 4, "title": "Labor", "path": ["Port and Shipping", "Labor"], "sites": []}]}""",
                ),
            ),
        )

    private fun rule(
        id: Long,
        place: String,
        extra: String = "",
    ) = """{"rule_id": $id, "place": $place, "trigger": "every", "audience": "everyone", "user_ids": [], "phone": true,
            "browser": false, "email": false, "frequency": "immediately", "required": false,
            "set_by": {"user_id": 1, "username": "maya"}, "set_date": "2026-12-01T10:00:00Z" $extra}"""

    private val courts = rule(1, """{"kind": "folder", "folder_id": 3, "folder_path": ["Courts"]}""", """, "trigger": "focus" """)
    private val port = rule(3, """{"kind": "folder", "folder_id": 4, "folder_path": ["Port and Shipping"]}""", """, "frequency": "hour_6" """)
    private val bayport = rule(9, """{"kind": "site", "feed_id": 4512, "feed_title": "Bayport", "folder_ids": [3]}""")

    private fun listing(vararg rules: String) = """{"code": 1, "rules": [${rules.joinToString(",")}], "limits": {}, "can_set_limits": false}"""

    private fun rules(vararg rules: String): List<NotifyRule> = requireNotNull(NotifyListing.from(json(listing(*rules)))).rules.orEmpty()

    // Test_TeamRuleEditor.kt: Courts' checkup: maya gets it, devon's only channel won't arrive, priya dropped phone,
    // noor turned it off, jordan dropped every channel it names.
    private val checkup =
        requireNotNull(
            NotifyCheckup.from(
                json(
                    """{"code": 1, "rules": [], "people": [
                      {"user_id": 1, "username": "maya", "cells": {"1": {"cell": "reached", "state": "ok",
                        "channels": {"phone": {"state": "ok"}}, "dropped": []}}},
                      {"user_id": 2, "username": "devon", "cells": {"1": {"cell": "reached", "state": "problem",
                        "channels": {"phone": {"state": "problem", "reason": "no_device"}}, "dropped": []}}},
                      {"user_id": 3, "username": "priya", "cells": {"1": {"cell": "reached", "state": "ok",
                        "channels": {"browser": {"state": "ok"}}, "dropped": ["phone"]}}},
                      {"user_id": 4, "username": "noor", "cells": {"1": {"cell": "turned_off"}}},
                      {"user_id": 5, "username": "jordan", "cells": {"1": {"cell": "reached", "state": null, "channels": {},
                        "dropped": ["phone", "browser"]}}}]}""",
                ),
            ),
        )

    // ===== The editor's state, with the server answering every request at once =====

    private class Server(
        var listing: NotifyListing?,
        var folders: TeamFolderListing?,
        var checkup: NotifyCheckup? = null,
    ) : TeamRuleEditorSource.Host {
        val sent = mutableListOf<TeamRequests.Request>()
        val laid = mutableListOf<JsonObject>()
        var answer: (TeamRequests.Request) -> String = { """{"code": 1}""" }
        var forgotten = 0

        override fun teamId(): Long? = 1

        // Test_TeamRuleEditor.kt: with hold on, each request waits until the test lets it through.
        var hold = false
        val held = mutableListOf<CompletableDeferred<Unit>>()

        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            sent += request
            if (hold) CompletableDeferred<Unit>().also { held += it }.await()
            val body = JsonParser.parseString(answer(request)).asJsonObject
            return TeamApi.Answer(body.get("code")?.asInt, body.get("reason")?.asString, body.get("message")?.asString, body)
        }

        override fun refusal(answer: TeamApi.Answer): String = answer.message ?: "refused"

        override fun changed() = Unit

        override fun listing(): NotifyListing? = listing

        override fun checkup(): NotifyCheckup? = checkup

        override fun folders(): TeamFolderListing? = folders

        // Test_TeamRuleEditor.kt: the team's channels as the Notifications tab read them, null while the server gave none.
        var channelList: TeamChannelList? = null

        override fun channels(): TeamChannelList? = channelList

        override fun ruleChangeSent() = Unit

        override fun ruleChangeAnswered(listing: NotifyListing?) {
            if (listing != null) this.listing = listing
        }

        override fun readRules() = Unit

        override fun showStatus(text: Int?) = Unit

        override fun takeFeedNotifications(map: JsonObject) {
            laid += map
        }

        override fun rulesChanged() {
            forgotten += 1
        }

        fun params(index: Int = sent.size - 1): List<Pair<String, String>> = sent[index].params
    }

    private fun editor(
        scope: CoroutineScope,
        server: Server,
    ) = TeamRuleEditorSource(scope, server)

    private val courtsPlace = Place(3, title = "Courts")
    private val transit = Place(2, title = "City Hall")

    // ===== What a change sends =====

    @Test
    fun test_a_change_sends_the_place_and_only_the_field_changed_and_a_new_rule_is_made_by_its_trigger() {
        val saved = rules(courts).single()
        val often = TeamRuleEditor.ruleRequest(1, courtsPlace, saved, Fields(frequency = "hour_1"))
        assertEquals(listOf("team_id" to "1", "folder_id" to "3", "frequency" to "hour_1"), often?.params)
        val site = TeamRuleEditor.ruleRequest(1, Place(3, 4512, "Bayport"), null, Fields(trigger = "every"))
        assertEquals(listOf("team_id" to "1", "feed_id" to "4512", "trigger" to "every"), site?.params)
        // Test_TeamRuleEditor.kt: a place with no rule is made by its trigger, so a channel alone sends nothing.
        assertNull(TeamRuleEditor.ruleRequest(1, transit, null, Fields(phone = true)))
        // Test_TeamRuleEditor.kt: chosen teammates go only with the chosen audience, and never none.
        assertNull(TeamRuleEditor.ruleRequest(1, courtsPlace, saved, Fields(audience = "chosen", userIds = emptyList())))
        val chosen = TeamRuleEditor.ruleRequest(1, courtsPlace, saved, Fields(audience = "chosen", userIds = listOf(2, 3)))
        assertEquals(listOf("audience" to "chosen", "user_ids" to "2", "user_ids" to "3"), chosen?.params?.drop(2))
    }

    @Test
    fun test_chosen_teammates_saves_once_someone_is_chosen_and_the_last_one_chosen_is_never_cleared() =
        runTest {
            val server = Server(NotifyListing.from(json(listing(courts))), folders)
            val editor = editor(this, server)
            editor.pickAudience(courtsPlace, "chosen")
            runCurrent()
            assertTrue(server.sent.isEmpty())
            assertEquals("chosen", editor.shown(courtsPlace)?.audience)
            editor.togglePerson(courtsPlace, 2)
            runCurrent()
            assertEquals(listOf("audience" to "chosen", "user_ids" to "2"), server.params().drop(2))

            val onlyDevon = courts.replace(""""audience": "everyone", "user_ids": []""", """"audience": "chosen", "user_ids": [2]""")
            server.listing = NotifyListing.from(json(listing(onlyDevon)))
            editor.togglePerson(courtsPlace, 2)
            runCurrent()
            assertEquals(1, server.sent.size)
            assertEquals(R.string.team_rule_keep_one, editor.refusal(courtsPlace, "audience")?.text)
        }

    @Test
    fun test_a_refused_change_puts_back_what_was_saved_with_the_servers_words_and_an_answer_is_laid_on_the_feeds() =
        runTest {
            val server = Server(NotifyListing.from(json(listing(courts))), folders)
            val editor = editor(this, server)
            server.answer = { """{"code": -1, "reason": "rule_people", "message": "Choose one or more teammates."}""" }
            editor.pickFrequency(courtsPlace, "hour_1")
            assertEquals("hour_1", editor.shown(courtsPlace)?.frequency)
            runCurrent()
            assertEquals("immediately", editor.shown(courtsPlace)?.frequency)
            assertEquals("Choose one or more teammates.", editor.refusal(courtsPlace, "frequency")?.message)
            assertNull(editor.refusal(courtsPlace, "trigger"))

            val changed = courts.replace(""""frequency": "immediately"""", """"frequency": "hour_1"""")
            server.answer = { listing(changed).dropLast(1) + """, "rule_id": 1, "notifications_by_feed": {"4512": {}}}""" }
            editor.pickFrequency(courtsPlace, "hour_1")
            runCurrent()
            assertEquals("hour_1", editor.shown(courtsPlace)?.frequency)
            assertNull(editor.refusal(courtsPlace, "frequency"))
            assertEquals(1, server.laid.size)
            assertEquals(1, server.forgotten)
        }

    // ===== Same as and Off =====

    @Test
    fun test_same_as_and_off_remove_at_once_when_nothing_is_lost_and_ask_first_when_it_is_required_or_teammates_chose() {
        val plain = rules(courts).single()
        assertEquals(Pick.Remove, TeamRuleEditor.triggerPick(plain, "off", site = false, above = false, checkup = null))
        assertEquals(Pick.Save(Fields(trigger = "off")), TeamRuleEditor.triggerPick(plain, "off", site = false, above = true, checkup = null))
        assertEquals(Pick.Confirm, TeamRuleEditor.triggerPick(plain, "same", site = false, above = true, checkup = checkup))
        val required = rules(courts.replace(""""required": false""", """"required": true""")).single()
        assertEquals(Pick.Confirm, TeamRuleEditor.triggerPick(required, "same", site = true, above = true, checkup = null))
        val chose = rules(courts.dropLast(1) + """, "choice": {"off": true}}""").single()
        assertEquals(Pick.Confirm, TeamRuleEditor.triggerPick(chose, "off", site = false, above = false, checkup = null))
        assertEquals(Pick.None, TeamRuleEditor.triggerPick(null, "same", site = true, above = true, checkup = null))
        assertEquals(Pick.None, TeamRuleEditor.triggerPick(plain, "focus", site = false, above = false, checkup = null))
    }

    // ===== The estimate =====

    @Test
    fun test_the_estimate_is_asked_once_for_what_shows_one_request_at_a_time_and_never_for_off_or_same_as() =
        runTest {
            val server = Server(NotifyListing.from(json(listing(courts, port))), folders)
            val editor = editor(this, server)
            server.answer = { """{"code": 1, "per_day": 2.0, "days": 30, "site_count": 3}""" }
            server.hold = true
            editor.wantEstimate(courtsPlace)
            editor.wantEstimate(courtsPlace)
            // Test_TeamRuleEditor.kt: "how often" changes while the first estimate is out: one request at a time.
            server.listing = NotifyListing.from(json(listing(courts.replace(""""frequency": "immediately"""", """"frequency": "hour_1""""), port)))
            editor.wantEstimate(courtsPlace)
            runCurrent()
            assertEquals(1, server.sent.size)
            server.hold = false
            server.held.single().complete(Unit)
            runCurrent()
            assertEquals(2, server.sent.size)
            assertEquals("hour_1", server.params().toMap()["frequency"])
            editor.wantEstimate(courtsPlace)
            runCurrent()
            assertEquals(2, server.sent.size)
            // Test_TeamRuleEditor.kt: Labor follows Port and Shipping ("Same as") and Transit has no rule: no estimate.
            editor.wantEstimate(Place(5, title = "Labor"))
            editor.wantEstimate(transit)
            runCurrent()
            assertEquals(2, server.sent.size)
        }

    @Test
    fun test_the_estimate_says_one_none_and_about_in_whole_sentences_and_what_keeps_it_down() {
        fun estimate(body: String) = requireNotNull(NotifyEstimate.from(json(body)))

        fun said(body: String) = TeamRuleEditor.estimateSentences(estimate(body), "focus", Locale.US).map(::say)
        assertEquals(
            listOf("1 notification a day for each teammate, going by the stories of the last 30 days."),
            said("""{"per_day": 1.0, "days": 30, "site_count": 2}"""),
        )
        assertEquals(
            listOf("None of the stories of the last 30 days would have sent a notification."),
            said("""{"per_day": 0.0, "days": 30, "site_count": 2}"""),
        )
        assertEquals(
            listOf(
                "About 7.4 notifications a day for each teammate, going by the stories of the last 30 days.",
                "Most come from Bayport and Courthouse Wire.",
                "Every story from Bayport is in Focus, since the team likes the whole site.",
                "The team's limit of 3 stories from a site each time it's checked keeps it down.",
                "Sending a summary every hour keeps it down.",
            ),
            said(
                """{"per_day": 7.43, "days": 30, "approximate": true, "site_count": 14,
                    "sites": [{"feed_title": "Bayport"}, {"feed_title": "Courthouse Wire"}],
                    "liked_sites": [{"feed_title": "Bayport"}], "liked_site_count": 1,
                    "limited_by": [{"limit": "notify_fetch_limit", "value": 3}, {"limit": "frequency", "value": "hour_1"}]}""",
            ),
        )
        assertEquals(listOf("No site here would send these notifications now."), said("""{"per_day": 0.0, "site_count": 0}"""))
    }

    // ===== Who it reaches =====

    @Test
    fun test_reach_leaves_out_a_teammate_who_turned_it_off_or_dropped_every_channel_and_counts_one_who_dropped_one() {
        val reach = requireNotNull(TeamRuleEditor.ruleReach(checkup, rules(courts).single(), fmt()))
        assertEquals("Reaching 2 of 3 teammates.", say(TeamRuleEditor.reachSentence(reach)))
        assertEquals(listOf("devon"), reach.failing.map { it.person.username })
        assertEquals(
            listOf("No phone or tablet with the NewsBlur app is set up for notifications."),
            reach.failing.single().reasons.map(::say),
        )
        val choices = reach.choices.map { choice -> say(TeamRuleEditor.choiceSentence(choice) { TeamStringsXml.string(TeamNotifyRules.channelName(it)) }) }
        assertEquals(listOf("priya turned off Phone.", "noor turned it off.", "jordan turned off Phone and Browser."), choices)
    }

    @Test
    fun test_removing_says_how_many_stop_getting_them_never_counting_one_who_turned_it_off_and_when_the_rule_above_covers_it() {
        val rule = rules(courts).single()
        val reach = TeamRuleEditor.ruleReach(checkup, rule, fmt())
        assertEquals(
            listOf("3 teammates stop getting them. Everyone's own notifications stay as they are."),
            TeamRuleEditor.removeSentences(rule, reach, null).map(::say),
        )
        val nobody = TeamRuleEditor.Reach()
        assertEquals(listOf("No teammate gets them now, so nothing changes for anyone."), TeamRuleEditor.removeSentences(rule, nobody, null).map(::say))
        assertEquals(listOf("The rule of Port and Shipping covers it again."), TeamRuleEditor.removeSentences(rule, nobody, "Port and Shipping").map(::say))
    }

    // ===== Places =====

    @Test
    fun test_a_sites_rule_leaves_the_editor_once_this_dialog_took_its_site_out_of_the_last_team_folder_holding_it() =
        runTest {
            val server = Server(NotifyListing.from(json(listing(courts, bayport))), folders)
            val editor = editor(this, server)
            val site = Place(3, 4512, "Bayport")
            assertEquals(9L, editor.savedRule(site)?.ruleId)
            server.folders = folders.copy(folders = folders.folders.map { it.copy(sites = emptyList()) })
            assertNull(editor.savedRule(site))
            // Test_TeamRuleEditor.kt: Courts' rule covers it again from above.
            assertEquals(1L, editor.ruleAbove(site)?.ruleId)
        }

    @Test
    fun test_a_member_who_can_not_change_the_folders_still_changes_their_notifications() =
        runTest {
            // Test_TeamRuleEditor.kt: the folders listing says can_edit false, as it does for a member while the team
            // lets only its managers edit folders.
            val server = Server(NotifyListing.from(json(listing(courts))), folders)
            val editor = editor(this, server)
            editor.toggleChannel(courtsPlace, TeamNotifyRules.EMAIL)
            editor.pickTrigger(transit, "every")
            runCurrent()
            assertEquals(listOf("email" to "true", "trigger" to "every"), server.sent.map { it.params.last() })
        }

    @Test
    fun test_who_made_a_rule_required_is_said_by_the_dialog_that_made_it_optional_until_a_later_change() =
        runTest {
            val required =
                courts.dropLast(1) +
                    """, "required": true, "required_by": {"user_id": 2, "username": "devon"}, "required_date": "2026-12-06T14:00:00Z"}"""
            val server = Server(NotifyListing.from(json(listing(required))), folders)
            val editor = editor(this, server)
            val optional =
                courts.dropLast(1) + """, "changed_by": {"user_id": 3, "username": "priya"}, "changed_date": "2026-12-06T14:30:00Z"}"""
            server.answer = { listing(optional).dropLast(1) + """, "rule_id": 1}""" }
            editor.pickRequired(courtsPlace, false)
            runCurrent()
            val rule = requireNotNull(editor.savedRule(courtsPlace))
            assertEquals(
                "Set by maya on December 1. Made optional by you just now. devon had made it required today at 6:00 AM.",
                TeamRuleEditor.provenance(rule, editor.notes[1], base, fmt()).joinToString(" ", transform = ::say),
            )
            // Test_TeamRuleEditor.kt: a teammate changes it later: the note ends and who changed it shows again.
            val later = rules(courts.dropLast(1) + """, "changed_by": {"user_id": 1, "username": "maya"}, "changed_date": "2026-12-06T14:50:00Z"}""").single()
            assertNull(TeamRuleEditor.madeOptionalNote(later, editor.notes[1]))
            assertEquals(
                "Set by maya on December 1. Changed by maya today at 6:50 AM.",
                TeamRuleEditor.provenance(later, editor.notes[1], base, fmt()).joinToString(" ", transform = ::say),
            )
        }

    // ===== The ways in =====

    @Test
    fun test_notifications_for_the_team_opens_a_team_place_and_a_team_site_in_a_team_folder_holding_it_and_nothing_elsewhere() {
        val team = TeamFixture.team()
        val cityHall = requireNotNull(team.folderAtPath(listOf("Harbor Dispatch", "City Hall")))
        assertEquals(2L to null, TeamMenus.notificationsPlace(team, cityHall, null))
        // Test_TeamRuleEditor.kt: MakeUseOf (84), which maya also keeps in her own Reading folder, opens in City Hall,
        // the first team folder holding it; Own (373) is no team's.
        assertEquals(2L to 84L, TeamMenus.notificationsPlace(team, null, "84"))
        assertNull(TeamMenus.notificationsPlace(team, null, "373"))
        assertNull(TeamMenus.notificationsPlace(null, cityHall, null))
        val place = TeamMenus.Place(team, cityHall, teamSite = true)
        val entries = TeamMenus.entries(listOf(TeamMenus.Key.NOTIFICATIONS), TeamMenus.Kind.SITE, place, false, true, null)
        assertEquals(R.string.team_menu_your_notifications, entries.single().title)
        assertNull(TeamMenus.menu(TeamMenus.Kind.SITE, TeamMenus.Place(null, null)))
    }

    @Test
    fun test_the_banner_says_what_the_rule_sends_and_to_whom_naming_the_folder_being_read_for_everyone_and_whose_rule_it_is_from_above() {
        val listing = requireNotNull(NotifyListing.from(json(listing(courts, port))))
        val labor = TeamRuleEditor.bannerLine(listing, null, listOf(5, 4, 1), "Labor", words, { emptyList() }, fmt())
        assertEquals(
            listOf(
                "Team notifications: every new story, in a summary every 6 hours.",
                "For everyone who gets Labor.",
                "It is the rule of Port and Shipping.",
            ),
            labor.sentences.map(::say),
        )
        assertTrue(labor.sends)
        val assigned = requireNotNull(NotifyListing.from(json(listing(port.replace(""""audience": "everyone"""", """"audience": "assigned"""")))))
        assertEquals(
            "For the teammates assigned to Port and Shipping.",
            say(TeamRuleEditor.bannerLine(assigned, null, listOf(5, 4, 1), "Labor", words, { emptyList() }, fmt()).sentences[1]),
        )
        val none = TeamRuleEditor.bannerLine(listing, null, listOf(2, 1), "City Hall", words, { emptyList() }, fmt())
        assertEquals(listOf("No team notifications."), none.sentences.map(::say))
        assertFalse(none.sends)
    }

    @Test
    fun test_the_banners_ask_for_the_rules_once_for_a_team_and_keep_them_ten_minutes_and_again_after_the_dialog_changed_a_rule() =
        runTest {
            var now = base
            TeamNotifySummary.clock = { now }
            val sent = mutableListOf<TeamRequests.Request>()
            val send: suspend (TeamRequests.Request) -> TeamApi.Answer = { request ->
                sent += request
                val body = json(if (request.path == "/team/notifications") listing(courts) else """{"code": 1, "people": []}""")
                TeamApi.Answer(1, null, null, body)
            }
            var heard = 0
            TeamNotifySummary.listen { heard += 1 }
            assertNull(TeamNotifySummary.summary(1, "maya", this, send))
            assertNull(TeamNotifySummary.summary(1, "maya", this, send))
            runCurrent()
            assertEquals(2, sent.size)
            assertEquals(1, heard)
            // Test_TeamRuleEditor.kt: the next team folder opened draws from what is kept.
            assertNotNull(TeamNotifySummary.summary(1, "maya", this, send)?.listing)
            runCurrent()
            assertEquals(2, sent.size)
            // Test_TeamRuleEditor.kt: a rule changed in the dialog: the banner on screen hears it, keeps its line, asks again.
            TeamNotifySummary.forget()
            assertEquals(2, heard)
            assertNotNull(TeamNotifySummary.summary(1, "maya", this, send))
            runCurrent()
            assertEquals(4, sent.size)
            now += TeamNotifySummary.KEEP_MILLIS + 1
            TeamNotifySummary.summary(1, "maya", this, send)
            runCurrent()
            assertEquals(6, sent.size)
        }

    @Test
    fun test_a_rule_changes_notifications_by_feed_is_laid_on_the_feeds_and_a_site_it_leaves_out_loses_its_notification_fields() {
        val current = TeamRuleEditor.FeedNotify(listOf("ios", "android"), "focus", "hour_1")
        assertEquals(
            TeamRuleEditor.FeedNotify(null, null, null),
            TeamRuleEditor.laidNotifications(current, null),
        )
        val entry = json("""{"notification_types": ["email"], "notification_filter": "unread", "team_notifications": []}""")
        // Test_TeamRuleEditor.kt: a team site's rules reaching the person are kept on the feed too (TeamNotifyYours.kt).
        assertEquals(TeamRuleEditor.FeedNotify(listOf("email"), "unread", null, team = "[]"), TeamRuleEditor.laidNotifications(current, entry))
        // Test_TeamRuleEditor.kt: a site the map leaves as it was is not written again.
        val same = json("""{"notification_types": ["ios", "android"], "notification_filter": "focus", "notification_frequency": "hour_1"}""")
        assertNull(TeamRuleEditor.laidNotifications(current, same))
        assertNull(TeamRuleEditor.laidNotifications(TeamRuleEditor.FeedNotify(emptyList(), null, null), null))
    }

    // ===== Also post to (TeamChannels.kt) =====

    // Test_TeamRuleEditor.kt: the team's channels, oldest first: Newsroom wall (31, a webhook), #courts-alerts (32,
    // Slack, paused) and Wire (33, a webhook); and Courts posting to Newsroom wall.
    private val channelList =
        requireNotNull(
            TeamChannelList.from(
                json(
                    """{"code": 1, "can_change": true, "channels": [
                      {"channel_id": 31, "kind": "webhook", "name": "Newsroom wall", "status": "active", "rules": []},
                      {"channel_id": 32, "kind": "slack", "name": "#courts-alerts", "status": "paused", "rules": []},
                      {"channel_id": 33, "kind": "webhook", "name": "Wire", "status": "active", "rules": []}], "workspaces": []}""",
                ).let { TeamApi.Answer(1, null, null, it) },
            ),
        )

    private val postsToNewsroom =
        """, "channel_ids": [31], "channels": [{"channel_id": 31, "name": "Newsroom wall", "kind": "webhook", "status": "active"}]"""
    private val courtsPosting = courts.dropLast(1) + postsToNewsroom + "}"

    @Test
    fun test_also_post_to_sends_the_rules_whole_channel_list_none_as_one_empty_value_and_another_fields_save_sends_no_channels() =
        runTest {
            val saved = rules(courtsPosting).single()
            assertEquals(
                listOf("channel_ids" to "31", "channel_ids" to "33"),
                TeamRuleEditor.ruleRequest(1, courtsPlace, saved, Fields(channelIds = listOf(31, 33)))?.params?.drop(2),
            )
            assertEquals(listOf("channel_ids" to ""), TeamRuleEditor.ruleRequest(1, courtsPlace, saved, Fields(channelIds = emptyList()))?.params?.drop(2))

            val server = Server(NotifyListing.from(json(listing(courtsPosting))), folders)
            server.channelList = channelList
            server.answer = { listing(courtsPosting) }
            val editor = editor(this, server)
            // Test_TeamRuleEditor.kt: turning on Wire sends Newsroom wall too, in the list's order; a paused channel can be chosen.
            editor.toggleChannelPost(courtsPlace, 33)
            runCurrent()
            assertEquals(listOf("channel_ids" to "31", "channel_ids" to "33"), server.params().drop(2))
            editor.toggleChannelPost(courtsPlace, 32)
            runCurrent()
            assertEquals(listOf("channel_ids" to "31", "channel_ids" to "32"), server.params().drop(2))
            // Test_TeamRuleEditor.kt: turning off the last one sends one empty value, never nothing, which keeps them.
            editor.toggleChannelPost(courtsPlace, 31)
            runCurrent()
            assertEquals(listOf("channel_ids" to ""), server.params().drop(2))
            // Test_TeamRuleEditor.kt: a save of another field leaves the rule's channels out.
            editor.pickFrequency(courtsPlace, "hour_1")
            runCurrent()
            assertEquals(listOf("frequency" to "hour_1"), server.params().drop(2))
        }

    @Test
    fun test_a_refused_channel_change_puts_the_chips_back_with_the_servers_words_under_also_post_to() =
        runTest {
            val server = Server(NotifyListing.from(json(listing(courtsPosting))), folders)
            server.channelList = channelList
            server.answer = { """{"code": -1, "reason": "channel_not_found", "message": "That channel wasn't found."}""" }
            val editor = editor(this, server)
            editor.toggleChannelPost(courtsPlace, 33)
            assertEquals(listOf(31L, 33L), editor.postChips(courtsPlace)?.filter { it.on }?.map { it.channelId })
            runCurrent()
            assertEquals("That channel wasn't found.", editor.refusal(courtsPlace, "post")?.message)
            assertNull(editor.refusal(courtsPlace, "channels"))
            assertEquals(listOf(31L), editor.postChips(courtsPlace)?.filter { it.on }?.map { it.channelId })
        }

    @Test
    fun test_with_no_channel_list_also_post_to_shows_only_the_rules_own_channels_so_they_can_be_taken_off() {
        val server = Server(NotifyListing.from(json(listing(courtsPosting, port))), folders)
        val editor = editor(CoroutineScope(kotlinx.coroutines.Dispatchers.Unconfined), server)
        val portPlace = Place(4, title = "Port and Shipping")
        assertEquals(listOf(TeamChannelChip(31, "Newsroom wall", false, false, true)), editor.postChips(courtsPlace))
        assertNull(editor.postChips(portPlace))
        // Test_TeamRuleEditor.kt: with the list read, every channel shows, "Paused" on a paused one; none is the line.
        server.channelList = channelList
        assertEquals(listOf(31L to true, 32L to false, 33L to false), editor.postChips(courtsPlace)?.map { it.channelId to it.on })
        assertTrue(editor.postChips(portPlace).orEmpty().single { it.channelId == 32L }.paused)
        server.channelList = channelList.copy(channels = emptyList())
        assertEquals(emptyList<TeamChannelChip>(), editor.postChips(portPlace))
    }

    @Test
    fun test_a_rule_for_channels_alone_says_where_it_posts_never_sent_nowhere_and_one_that_also_posts_says_so() {
        val alone = courtsPosting.replace(""""phone": true""", """"phone": false""")
        val two =
            courts.dropLast(1) +
                """, "channel_ids": [31, 33], "channels": [{"channel_id": 31, "name": "Newsroom wall", "kind": "webhook", "status": "active"},
                {"channel_id": 33, "name": "Wire", "kind": "webhook", "status": "active"}]}"""
        fun said(rule: String) = TeamNotifyRules.ruleSentences(rules(rule).single()) { emptyList() }.map(::say)
        assertEquals(
            listOf("Only Focus stories.", "Posted only to the channel Newsroom wall, and sent to no teammate.", "Each story arrives as it comes."),
            said(alone),
        )
        assertEquals(
            listOf(
                "Only Focus stories.",
                "Sent to phones.",
                "Also posted to the channels Newsroom wall and Wire.",
                "Each story arrives as it comes.",
                "For everyone who gets this folder.",
            ),
            said(two),
        )
        // Test_TeamRuleEditor.kt: with no way to a teammate and no channel, or from a server older than channels, as before.
        assertEquals("Sent nowhere until a way to send it is chosen.", said(courts.replace(""""phone": true""", """"phone": false"""))[1])
        val banner = TeamRuleEditor.bannerLine(requireNotNull(NotifyListing.from(json(listing(alone)))), null, listOf(3, 1), "Courts", words, { emptyList() }, fmt())
        assertEquals("Posted only to the channel Newsroom wall, and sent to no teammate.", say(banner.sentences[1]))
        assertEquals(2, banner.sentences.size)
        val also = TeamRuleEditor.bannerLine(requireNotNull(NotifyListing.from(json(listing(two)))), null, listOf(3, 1), "Courts", words, { emptyList() }, fmt())
        assertEquals(
            listOf("For everyone who gets Courts.", "Also posted to the channels Newsroom wall and Wire."),
            also.sentences.drop(1).map(::say),
        )
    }
}
