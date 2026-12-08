package com.newsblur.team

import com.google.gson.JsonObject
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.ViewModelStore
import com.google.gson.JsonParser
import com.newsblur.R
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

// Test_TeamChannels.kt: managing a team's channels from the Notifications tab (TeamChannelActions.kt,
// TeamChannelSlack.kt, TeamChannelsSource.kt), the web's common/team_channels.js and iOS's TeamChannelsTests.swift.
//
// The ways it can fail, listed before its code (the brief and the iOS piece's list): a teammate of any role lacks an
// action, or a lapsed team gets more than Remove; the secret is drawn twice, kept after its form closes or the tab is
// left, read from a list answer, or logged; a refusal leaves a field showing what was not saved, loses what was typed
// where iOS keeps it, or shows under the wrong field; the remove or disconnect question sends before "Remove", names
// nothing, or misses a rule that goes; a removal leaves the tab's rules, the feeds' settings or a banner stale; the test
// post's reading again never stops, stops before the outcome shows, or goes on after the tab is left; a list read sent
// before a change overwrites its answer; the verifier is reused for a second start, kept anywhere but memory, or sent at
// the start; the challenge is not the SHA-256 of the verifier in base64url without padding; a handoff that does not
// belong to the install this app opened last is finished; coming back with no result, or a refused finish, leaves the
// verifier or shows nothing; "Add to Slack" shows on a server without the app's flow after its first 404; the picker
// offers a channel Slack did not list, loses a channel in the search, or lets a picked one be picked again; "Which
// folders post here?" makes a rule with a way of sending nobody asked for, or lets an Off rule's folder be chosen; an
// account on no team asks for anything new. The alpha build's platform word is UsageBilling.platform's, which
// util/Test_UsageBilling.kt holds.
class Test_TeamChannels {
    private val la = TimeZone.getTimeZone("America/Los_Angeles")
    private val base = requireNotNull(TeamDialogRules.parseDate("2026-12-06T15:00:00Z"))

    private fun fmt() = TeamNotifyRules.Formats(la, Locale.US, base, "MMMM d", "MMMM d, yyyy", "h:mm a")

    private val words = TeamNotifyRules.PlaceWords("A site", "The team's folders")

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun say(question: TeamChannelActions.Question): String =
        (listOf(say(question.question)) + question.detail.map(::say) + say(question.button)).joinToString(" | ")

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun answerOf(text: String): TeamApi.Answer {
        val body = json(text)
        return TeamApi.Answer(body.get("code")?.asInt, body.get("reason")?.asString, body.get("message")?.asString, body)
    }

    // ===== The team's channels, its rules and its folders =====

    private fun place(
        folderId: Long,
        title: String,
    ) = """{"kind": "folder", "folder_id": $folderId, "folder_path": ["$title"]}"""

    private val bayport = """{"kind": "site", "feed_id": 4512, "feed_title": "Bayport Ledger", "folder_ids": [3]}"""

    private fun link(
        ruleId: Long,
        place: String,
        goes: Boolean = false,
    ) = """{"rule_id": $ruleId, "place": $place, "goes_with_channel": $goes}"""

    private fun channel(
        id: Long,
        kind: String,
        name: String,
        rules: String,
        status: String = "active",
        reason: String? = null,
        workspace: Long? = null,
        private: Boolean = false,
        last: String = """{"event": "story", "outcome": "accepted", "date": "2026-12-06T13:00:00Z"}""",
    ) = """{"channel_id": $id, "kind": "$kind", "name": "$name", "address_hint": "", "status": "$status",
        "paused_reason": ${reason?.let { "\"$it\"" }}, "failures": 0, "last_post": $last,
        "last_accepted_date": "2026-12-06T13:00:00Z", "connected_by": {"user_id": 9, "username": "priya"},
        "connected_date": "2026-11-28T10:00:00Z", "workspace_id": $workspace, "is_private": $private, "rules": [$rules]}"""

    private val newsroomTest = """{"event": "test", "outcome": "accepted", "date": "2026-12-06T13:00:00Z"}"""

    // Test_TeamChannels.kt: Newsroom wall (31, a webhook) with Courts, City Hall (whose rule only posts there) and a
    // place the reader doesn't get; #courts-alerts (32) and #transit-desk (33) in the Harbor Dispatch Slack, Transit's
    // rule posting to both and to no teammate; #legal-desk (34) of a Slack NewsBlur was removed from; Night desk (35),
    // paused, Bayport Ledger's rule going with it.
    private fun channels(
        newsroomLast: String = newsroomTest,
        canChange: Boolean = true,
        slack: Boolean = true,
    ) = """{"code": 1, "channels_limit": 20, "can_change": $canChange, "slack_available": $slack,
        "channels": [
          ${channel(31, "webhook", "Newsroom wall", link(12, place(3, "Courts")) + "," + link(19, place(8, "City Hall"), true) + "," +
        link(15, "null"), last = newsroomLast)},
          ${channel(32, "slack", "#courts-alerts", link(12, place(3, "Courts")) + "," + link(16, place(6, "Transit")), workspace = 4)},
          ${channel(33, "slack", "#transit-desk", link(16, place(6, "Transit")), workspace = 4)},
          ${channel(34, "slack", "#legal-desk", "", status = "paused", reason = "revoked", workspace = 5, private = true)},
          ${channel(35, "webhook", "Night desk", link(17, bayport, true), status = "paused", reason = "gone")}],
        "workspaces": [
          {"workspace_id": 4, "name": "Harbor Dispatch", "status": "working", "channel_ids": [32, 33]},
          {"workspace_id": 5, "name": "Old Desk", "status": "revoked", "revoked_date": "2026-12-05T10:00:00Z", "channel_ids": [34]}]}"""

    private fun rule(
        id: Long,
        place: String,
        trigger: String,
        channelIds: String,
        phone: Boolean = false,
    ) = """{"rule_id": $id, "place": $place, "trigger": "$trigger", "audience": "everyone", "phone": $phone,
        "browser": false, "email": false, "frequency": "immediately", "required": false, "channel_ids": [$channelIds]}"""

    private val listing =
        """{"code": 1, "rules": [${rule(12, place(3, "Courts"), "focus", "31, 32", phone = true)},
            ${rule(16, place(6, "Transit"), "every", "32, 33")}, ${rule(17, bayport, "every", "35")},
            ${rule(18, place(7, "Schools"), "off", "")}, ${rule(19, place(8, "City Hall"), "every", "31")}],
            "limits": {}, "can_set_limits": false}"""

    private val folders =
        requireNotNull(
            TeamFolderListing.from(
                json(
                    """{"team_id": 1, "can_edit": false, "members": [],
                      "folders": [{"id": 1, "parent_id": null, "title": "Harbor Dispatch", "path": [], "sites": []},
                                  {"id": 3, "parent_id": 1, "title": "Courts", "path": ["Courts"], "sites": []},
                                  {"id": 6, "parent_id": 1, "title": "Transit", "path": ["Transit"], "sites": []},
                                  {"id": 7, "parent_id": 1, "title": "Schools", "path": ["Schools"], "sites": []},
                                  {"id": 8, "parent_id": 1, "title": "City Hall", "path": ["City Hall"], "sites": []}]}""",
                ),
            ),
        )

    private fun list(text: String = channels()): TeamChannelList = requireNotNull(TeamChannelList.from(answerOf(text)))

    private fun rules(): List<NotifyRule> = requireNotNull(NotifyListing.from(json(listing))).rules.orEmpty()

    // ===== The dialog, with every request answered from the paths below or held until a test answers it =====

    private class Stage(
        val answers: MutableMap<String, String>,
    ) : TeamNotifySource.Host,
        TeamRuleEditorSource.Host,
        TeamChannelsSource.Host {
        var team: Long? = 1
        val sent = mutableListOf<TeamRequests.Request>()
        val held = mutableListOf<Pair<TeamRequests.Request, CompletableDeferred<TeamApi.Answer>>>()
        val holding = mutableSetOf<String>()
        val statuses = mutableMapOf<String, Int>()
        var folderListing: TeamFolderListing? = null
        var showing = true
        var opens = true
        val opened = mutableListOf<String>()
        val copied = mutableListOf<String>()
        val laid = mutableListOf<JsonObject>()
        var bannersForgotten = 0
        var foldersRead = 0
        private var randoms = 0
        lateinit var notify: TeamNotifySource

        override fun teamId(): Long? = team

        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            sent += request
            statuses[request.path]?.let { return TeamApi.Answer(null, null, null, null, status = it) }
            if (request.path in holding) return CompletableDeferred<TeamApi.Answer>().also { held += request to it }.await()
            val text = answers[request.path] ?: return TeamApi.Answer(null, null, null, null)
            val body = JsonParser.parseString(text).asJsonObject
            return TeamApi.Answer(body.get("code")?.asInt, body.get("reason")?.asString, body.get("message")?.asString, body)
        }

        fun paths(): List<String> = sent.map { it.path }

        fun params(path: String): List<Pair<String, String>> = sent.last { it.path == path }.params

        override fun refusal(answer: TeamApi.Answer): String = answer.message ?: "refused"

        override fun changed() = Unit

        override fun showStatus(text: Int?) = Unit

        override fun now(): Long = 0

        override fun testSent() = Unit

        override fun savedLayout(): String? = null

        override fun saveLayout(value: String) = Unit

        override fun listing(): NotifyListing? = notify.listing

        override fun checkup(): NotifyCheckup? = notify.checkup

        override fun folders(): TeamFolderListing? = folderListing

        override fun channels(): TeamChannelList? = notify.channels

        override fun ruleChangeSent() = notify.ruleChangeSent()

        override fun ruleChangeAnswered(listing: NotifyListing?) = notify.ruleChangeAnswered(listing)

        override fun readRules() = notify.load()

        override fun takeFeedNotifications(map: JsonObject) {
            laid += map
        }

        override fun rulesChanged() {
            bannersForgotten += 1
        }

        override fun tabShowing(): Boolean = showing

        override fun readFolders() {
            foldersRead += 1
        }

        override fun copySecret(secret: String) {
            copied += secret
        }

        override fun platform(): String = "android"

        // Test_TeamChannels.kt: a stand in for the system's secure random, different bytes on every call.
        override fun randomBytes(count: Int): ByteArray {
            randoms += 1
            return ByteArray(count) { (it * 7 + randoms).toByte() }
        }

        override fun openBrowser(url: String): Boolean {
            opened += url
            return opens
        }
    }

    private class Bench(
        scope: TestScope,
        stage: Stage,
        memory: TeamChannelsMemory = TeamChannelsMemory(),
    ) {
        val notify = TeamNotifySource(scope, stage)
        val editor = TeamRuleEditorSource(scope, stage)
        val channels = TeamChannelsSource(scope, stage, notify, editor, memory)

        init {
            stage.notify = notify
        }
    }

    private fun stage(list: String = channels()) =
        Stage(
            mutableMapOf(
                "/team/notifications" to listing,
                "/team/notifications/checkup" to """{"code": 1, "rules": [], "people": []}""",
                TeamChannelRules.PATH to list,
                "/notifications/" to """{"4512": {"notification_types": ["ios"], "notification_filter": "focus"}}""",
            ),
        )

    // Test_TeamChannels.kt: the tab shown and read, as the dialog does when it opens on Notifications.
    private fun TestScope.open(
        stage: Stage,
        memory: TeamChannelsMemory = TeamChannelsMemory(),
    ): Bench {
        val bench = Bench(this, stage, memory)
        bench.notify.load()
        runCurrent()
        return bench
    }

    // ===== Part A: webhooks, and every channel's actions =====

    @Test
    fun test_each_row_offers_its_kinds_actions_to_every_teammate_and_a_lapsed_team_only_remove() {
        val list = list()
        val newsroom = TeamChannelActions.actions(requireNotNull(list.channel(31)), list)
        assertEquals(TeamChannelActions.ActionSet(test = true, rename = true, reconnect = true, roll = true, chooseFolders = true), newsroom)
        val courts = TeamChannelActions.actions(requireNotNull(list.channel(32)), list)
        assertEquals(TeamChannelActions.ActionSet(test = true, rename = true, chooseFolders = true), courts)
        val night = TeamChannelActions.actions(requireNotNull(list.channel(35)), list)
        assertEquals(TeamChannelActions.ActionSet(tryAgain = true, rename = true, reconnect = true, roll = true, chooseFolders = true), night)
        val legal = requireNotNull(list.channel(34))
        assertTrue(TeamChannelActions.actions(legal, list).blocked)
        assertEquals(TeamChannelActions.Mend.RECONNECT_SLACK, TeamChannelActions.mends(legal, list.workspace(legal)))
        assertEquals(TeamChannelActions.Mend.TRY_AGAIN, TeamChannelActions.mends(requireNotNull(list.channel(35)), null))
        // Test_TeamChannels.kt: the team's plan ended: every row offers Remove alone.
        val lapsed = list(channels(canChange = false))
        for (each in lapsed.shown) assertEquals(each.title, TeamChannelActions.ActionSet(), TeamChannelActions.actions(each, lapsed))
    }

    @Test
    fun test_a_webhooks_secret_is_held_only_by_its_open_form_and_each_refusal_shows_under_its_field_with_what_was_typed_kept() =
        runTest {
            val stage = stage()
            val bench = open(stage)
            val source = bench.channels
            source.openAdd()
            assertEquals(TeamChannelsSource.Sheet.Add, source.sheet)
            source.openWebhook()
            source.nameDraft = "Ops desk"
            source.addressDraft = "https://hooks.newsblur.com/in"
            val webhook = "/team/channels/webhook"
            stage.answers[webhook] = """{"code": -1, "reason": "address_newsblur", "message": "That is one of NewsBlur's own addresses."}"""
            source.createWebhook()
            runCurrent()
            assertEquals("That is one of NewsBlur's own addresses.", source.error(TeamChannelsSource.ADDRESS_FIELD)?.message)
            assertNull(source.error(TeamChannelsSource.NAME_FIELD))
            assertEquals("https://hooks.newsblur.com/in", source.addressDraft)
            assertEquals("Ops desk", source.nameDraft)
            stage.answers[webhook] = """{"code": -1, "reason": "invalid_channel_name", "message": "Give it a name."}"""
            source.createWebhook()
            runCurrent()
            assertEquals("Give it a name.", source.error(TeamChannelsSource.NAME_FIELD)?.message)
            assertNull(source.error(TeamChannelsSource.ADDRESS_FIELD))
            stage.answers[webhook] = """{"code": -1, "reason": "too_many_channels", "message": "A team holds at most 20 channels."}"""
            source.createWebhook()
            runCurrent()
            assertEquals("A team holds at most 20 channels.", source.error(TeamChannelsSource.WEBHOOK)?.message)
            assertEquals(listOf("team_id" to "1", "name" to "Ops desk", "address" to "https://hooks.newsblur.com/in"), stage.params(webhook))
            // Test_TeamChannels.kt: connected: the secret shows once, in the form alone, never in the list drawn.
            val connected = channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"channel_id\": 35, \"secret\": \"example-signing-secret-one\",")
            stage.answers[webhook] = connected
            source.createWebhook()
            runCurrent()
            val shown = source.sheet as TeamChannelsSource.Sheet.Secret
            assertEquals("example-signing-secret-one", shown.secret.secret)
            assertEquals("Night desk", shown.secret.name)
            assertFalse(shown.secret.toString().contains("example-signing-secret-one"))
            assertFalse(bench.notify.channels.toString().contains("example-signing-secret-one"))
            assertEquals("", source.nameDraft)
            source.copySecret(shown.secret)
            assertEquals(listOf("example-signing-secret-one"), stage.copied)
            // Test_TeamChannels.kt: leaving the tab takes it, and nothing brings it back.
            source.tabLeft()
            assertNull(source.sheet)
            // Test_TeamChannels.kt: a rolled secret is asked for first, shown once, and gone with Done.
            source.roll(31)
            runCurrent()
            assertFalse(stage.paths().contains("/team/channels/roll_secret"))
            stage.answers["/team/channels/roll_secret"] = channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"secret\": \"example-signing-secret-two\",")
            source.askRoll(31)
            source.roll(31)
            runCurrent()
            val rolled = source.sheet as TeamChannelsSource.Sheet.Secret
            assertTrue(rolled.secret.rolled)
            assertEquals("example-signing-secret-two", rolled.secret.secret)
            source.closeSheet()
            assertNull(source.sheet)
            // Test_TeamChannels.kt: a secret whose answer comes after the tab was left is never shown.
            stage.showing = false
            source.askRoll(31)
            source.roll(31)
            runCurrent()
            assertNull(source.sheet)
        }

    @Test
    fun test_a_refused_rename_puts_the_saved_name_back_and_a_refused_address_keeps_what_was_typed() =
        runTest {
            val stage = stage()
            val source = open(stage).channels
            stage.answers["/team/channels/rename"] = """{"code": -1, "reason": "invalid_channel_name", "message": "Give it a name."}"""
            source.startRename(31)
            assertEquals("Newsroom wall", source.editDraft)
            source.editDraft = ""
            source.saveEdit()
            runCurrent()
            assertEquals("Newsroom wall", source.editDraft)
            assertEquals("Give it a name.", source.error(TeamChannelsSource.key(31))?.message)
            stage.answers["/team/channels/reconnect"] = """{"code": -1, "reason": "address_not_public", "message": "That address isn't public."}"""
            source.startReconnect(31)
            source.editDraft = "https://10.0.0.5/hook"
            source.saveEdit()
            runCurrent()
            assertEquals("https://10.0.0.5/hook", source.editDraft)
            assertEquals("That address isn't public.", source.error(TeamChannelsSource.key(31))?.message)
            // Test_TeamChannels.kt: a Slack channel has no address to give.
            source.startReconnect(32)
            assertEquals(TeamChannelsSource.Editing.Reconnect(31), source.editing)
        }

    @Test
    fun test_the_remove_question_names_what_stops_and_what_goes_and_the_answer_reads_the_rules_and_the_feeds_settings_again() =
        runTest {
            val list = list()
            assertEquals(
                "Remove Newsroom wall? | Courts, City Hall, and 1 place you don't get post their stories there, and stop. | City Hall's " +
                    "rule only posted to Newsroom wall, so it goes too. | Anyone on the team can add the channel again. | Remove Newsroom wall",
                say(TeamChannelActions.removeQuestion(requireNotNull(list.channel(31)), list, rules(), words)),
            )
            assertEquals(
                "Remove #legal-desk? | No folder posts there. | Anyone on the team can add the channel again. | Remove #legal-desk",
                say(TeamChannelActions.removeQuestion(requireNotNull(list.channel(34)), list, rules(), words)),
            )
            val stage = stage()
            val bench = open(stage)
            val source = bench.channels
            stage.answers["/team/channels/remove"] = channels()
            source.remove(35)
            runCurrent()
            assertFalse(stage.paths().contains("/team/channels/remove"))
            source.askRemove(35)
            source.remove(31)
            runCurrent()
            assertFalse(stage.paths().contains("/team/channels/remove"))
            val before = stage.sent.size
            source.remove(35)
            runCurrent()
            val after = stage.paths().drop(before)
            assertEquals(listOf("team_id" to "1", "channel_id" to "35"), stage.params("/team/channels/remove"))
            assertTrue(after.toString(), after.containsAll(listOf("/team/notifications", TeamChannelRules.PATH, "/notifications/")))
            assertEquals(1, stage.laid.size)
            assertEquals(1, stage.bannersForgotten)
            assertNull(source.asking)
        }

    @Test
    fun test_a_test_post_is_read_again_every_2_seconds_until_it_shows_at_most_15_times_and_never_once_the_tab_is_left() =
        runTest {
            val stage = stage()
            val bench = open(stage)
            val source = bench.channels
            stage.answers["/team/channels/test"] = channels()
            fun reads() = stage.paths().count { it == TeamChannelRules.PATH }
            val first = reads()
            source.sendTest(31)
            runCurrent()
            assertEquals(TeamChannelsSource.TestState.SENDING, source.tests[31]?.state)
            advanceTimeBy(1_999)
            runCurrent()
            assertEquals(first, reads())
            advanceTimeBy(2)
            runCurrent()
            assertEquals(first + 1, reads())
            // Test_TeamChannels.kt: the third read sees a new test, the server's own date telling it from the one before.
            advanceTimeBy(2_000)
            runCurrent()
            stage.answers[TeamChannelRules.PATH] = channels(newsroomLast = """{"event": "test", "outcome": "http_404", "date": "2026-12-06T15:00:04Z"}""")
            advanceTimeBy(2_000)
            runCurrent()
            assertEquals(TeamChannelsSource.TestState.LANDED, source.tests[31]?.state)
            val channel = requireNotNull(bench.notify.channels?.channel(31))
            assertEquals(
                listOf("Test post sent today at 7:00 AM.", "The address refused it with status 404."),
                TeamChannelActions.testSentences(channel, null, base, fmt()).map(::say),
            )
            assertEquals(first + 3, reads())
            advanceTimeBy(60_000)
            runCurrent()
            assertEquals(first + 3, reads())
            // Test_TeamChannels.kt: one that never shows is read 15 times, then says so.
            stage.answers[TeamChannelRules.PATH] = channels()
            stage.answers["/team/channels/test"] = channels()
            val waiting = reads()
            source.sendTest(32)
            runCurrent()
            advanceTimeBy(60_000)
            runCurrent()
            assertEquals(waiting + 15, reads())
            assertEquals(TeamChannelsSource.TestState.WAITED, source.tests[32]?.state)
            // Test_TeamChannels.kt: leaving the tab stops the reading at once.
            stage.answers["/team/channels/test"] = channels()
            source.sendTest(33)
            runCurrent()
            advanceTimeBy(2_001)
            runCurrent()
            val left = reads()
            source.tabLeft()
            advanceTimeBy(60_000)
            runCurrent()
            assertEquals(left, reads())
            // Test_TeamChannels.kt: too soon says when to try again.
            stage.answers["/team/channels/test"] =
                """{"code": -1, "reason": "channel_test_too_soon", "message": "Wait a minute.", "retry_date": "2026-12-06T15:01:00Z"}"""
            source.sendTest(31)
            runCurrent()
            assertEquals(TeamChannelsSource.Refusal("Wait a minute.", "2026-12-06T15:01:00Z"), source.error(TeamChannelsSource.key(31)))
        }

    @Test
    fun test_a_list_read_sent_before_a_change_never_overwrites_the_changes_answer() =
        runTest {
            val stage = stage()
            val bench = open(stage)
            stage.holding += TeamChannelRules.PATH
            bench.notify.load()
            runCurrent()
            val renamed = channels().replace("\"Newsroom wall\"", "\"Wall\"")
            stage.answers["/team/channels/rename"] = renamed
            bench.channels.startRename(31)
            bench.channels.editDraft = "Wall"
            bench.channels.saveEdit()
            runCurrent()
            assertEquals("Wall", bench.notify.channels?.channel(31)?.title)
            stage.held.last().second.complete(answerOf(channels()))
            runCurrent()
            assertEquals("Wall", bench.notify.channels?.channel(31)?.title)
        }

    @Test
    fun test_choosing_a_folder_makes_a_rule_that_only_posts_there_and_clearing_one_that_posts_nowhere_else_removes_it() =
        runTest {
            val stage = stage()
            stage.folderListing = folders
            val bench = open(stage)
            val source = bench.channels
            val chips = requireNotNull(source.folderChips(31, "The team's folders"))
            assertEquals(listOf("The team's folders", "Courts", "Transit", "Schools", "City Hall"), chips.map { it.title })
            assertEquals(listOf(false, true, false, false, true), chips.map { it.on })
            assertEquals(listOf(false, false, false, true, false), chips.map { it.offRule })
            val rule = "/team/notifications/rule"
            stage.answers[rule] = listing
            stage.answers["/team/notifications/rule/delete"] = listing
            // Test_TeamChannels.kt: a folder with no rule gets one that sends to nobody and only posts here.
            source.toggleFolder(chips[0], 31)
            runCurrent()
            assertEquals(
                listOf(
                    "team_id" to "1",
                    "folder_id" to "1",
                    "trigger" to "every",
                    "phone" to "false",
                    "browser" to "false",
                    "email" to "false",
                    "channel_ids" to "31",
                ),
                stage.params(rule),
            )
            // Test_TeamChannels.kt: a rule gains the channel in the list's order, and one that sends gives it up.
            source.toggleFolder(chips[2], 31)
            runCurrent()
            assertEquals(listOf("31", "32", "33"), stage.params(rule).filter { it.first == "channel_ids" }.map { it.second })
            source.toggleFolder(chips[1], 31)
            runCurrent()
            assertEquals(listOf("channel_ids" to "32"), stage.params(rule).drop(2))
            // Test_TeamChannels.kt: City Hall's rule only posted here, so clearing it removes the rule.
            source.toggleFolder(chips[4], 31)
            runCurrent()
            assertEquals(listOf("team_id" to "1", "rule_id" to "19"), stage.params("/team/notifications/rule/delete"))
            // Test_TeamChannels.kt: an Off rule's folder posts nowhere and can't be chosen.
            val before = stage.sent.size
            source.toggleFolder(chips[3], 31)
            runCurrent()
            assertEquals(before, stage.sent.size)
            assertEquals(TeamChannelActions.FolderChange.None, TeamChannelActions.folderPostChange(rules()[3], 31, true, null))
        }

    // ===== Part B: Slack =====

    private fun slackStage(): Stage =
        stage().apply {
            answers[TeamSlackRules.START_PATH] = """{"code": 1, "url": "https://slack.example.com/oauth/v2/authorize?state=example-state"}"""
            answers[TeamSlackRules.PICKER_PATH] =
                """{"code": 1, "workspace_id": 4, "more": true, "channels": [
                    {"slack_channel_id": "C0COURTS", "name": "#courts-alerts", "is_private": false, "members": 12, "channel_id": 32},
                    {"slack_channel_id": "G0LEGAL", "name": "#legal-desk", "is_private": true, "members": 3, "channel_id": null},
                    {"slack_channel_id": "C0NIGHT", "name": "#night-editors", "is_private": false, "members": null, "channel_id": null}]}"""
        }

    @Test
    fun test_each_start_makes_a_new_verifier_sends_only_its_challenge_and_the_challenge_is_its_sha256_in_base64url() =
        runTest {
            // Test_TeamChannels.kt: RFC 7636's own example, appendix B.
            assertEquals("E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", TeamSlackRules.challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"))
            val stage = slackStage()
            val source = open(stage).channels
            source.addToSlack()
            runCurrent()
            val first = stage.params(TeamSlackRules.START_PATH)
            assertEquals(listOf("team_id", "platform", "challenge"), first.map { it.first })
            assertTrue(Regex("^[A-Za-z0-9_-]{43}$").matches(first.last().second))
            assertEquals(listOf("https://slack.example.com/oauth/v2/authorize?state=example-state"), stage.opened)
            source.slackReturned(TeamSlackRules.Return.Reason("cancelled"))
            source.addToSlack()
            runCurrent()
            val second = stage.params(TeamSlackRules.START_PATH)
            assertFalse(first.last().second == second.last().second)
            source.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            val verifier = stage.params(TeamSlackRules.FINISH_PATH).first { it.first == "verifier" }.second
            assertEquals(second.last().second, TeamSlackRules.challenge(verifier))
            assertFalse(stage.sent.filter { it.path == TeamSlackRules.START_PATH }.any { request -> request.params.any { it.second == verifier } })
        }

    @Test
    fun test_only_the_install_whose_tab_is_out_finishes_at_once_with_its_verifier_and_the_workspace_connected_opens_its_picker() =
        runTest {
            val stage = slackStage()
            val bench = open(stage)
            val source = bench.channels
            // Test_TeamChannels.kt: a return no install of this dialog waits for (another person's link opened here).
            source.slackReturned(TeamSlackRules.Return.Handoff("someone-elses-handoff"))
            runCurrent()
            assertFalse(stage.paths().contains(TeamSlackRules.FINISH_PATH))
            // Test_TeamChannels.kt: nor one that comes while the start is still out, before any tab opened.
            stage.holding += TeamSlackRules.START_PATH
            source.addToSlack()
            runCurrent()
            source.slackReturned(TeamSlackRules.Return.Handoff("early-handoff"))
            stage.holding -= TeamSlackRules.START_PATH
            stage.held.single().second.complete(answerOf(requireNotNull(stage.answers[TeamSlackRules.START_PATH])))
            runCurrent()
            assertFalse(stage.paths().contains(TeamSlackRules.FINISH_PATH))
            stage.answers[TeamSlackRules.FINISH_PATH] = channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"workspace_id\": 4,")
            source.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            assertEquals("example-handoff", stage.params(TeamSlackRules.FINISH_PATH).first { it.first == "handoff" }.second)
            assertFalse(source.holdsVerifier)
            assertEquals(TeamChannelsSource.Sheet.Picker(4), source.sheet)
            assertEquals(listOf("team_id" to "1", "workspace_id" to "4"), stage.params(TeamSlackRules.PICKER_PATH))
            // Test_TeamChannels.kt: the same return again finishes nothing more.
            source.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            assertEquals(1, stage.paths().count { it == TeamSlackRules.FINISH_PATH })
        }

    @Test
    fun test_a_cancel_a_reason_a_closed_tab_or_a_refused_finish_says_why_and_forgets_the_verifier() =
        runTest {
            val stage = slackStage()
            val source = open(stage).channels
            fun landing() = source.slackLanding?.let { it.message ?: TeamStringsXml.string(it.text) }
            source.addToSlack()
            runCurrent()
            source.slackReturned(TeamSlackRules.Return.Reason("cancelled"))
            assertEquals("Slack wasn't connected. You pressed Cancel in Slack.", landing())
            assertFalse(source.holdsVerifier)
            source.addToSlack()
            runCurrent()
            source.resumed()
            assertEquals("Slack wasn't connected.", landing())
            assertFalse(source.holdsVerifier)
            assertFalse(source.slackInstalling)
            source.addToSlack()
            runCurrent()
            stage.answers[TeamSlackRules.FINISH_PATH] =
                """{"code": -1, "reason": "invalid_verifier", "message": "This Add to Slack wasn't started in this app. Start it again."}"""
            source.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            assertEquals("This Add to Slack wasn't started in this app. Start it again.", landing())
            assertFalse(source.holdsVerifier)
            assertFalse(source.slackInstalling)
            assertEquals("Slack didn't connect: Slack didn't answer. Try again.", TeamStringsXml.string(TeamSlackRules.reasonSentence("slack_error")))
            assertEquals("Slack didn't connect. Try again.", TeamStringsXml.string(TeamSlackRules.reasonSentence("a_reason_from_later")))
        }

    @Test
    fun test_add_to_slack_shows_only_while_the_server_offers_it_and_goes_once_the_start_answers_404() =
        runTest {
            assertFalse(TeamChannelsSource(this, stage(), TeamNotifySource(this, stage()), TeamRuleEditorSource(this, stage())).slackOffered)
            val off = open(stage(channels(slack = false))).channels
            assertFalse(off.slackOffered)
            off.openAdd()
            assertEquals(TeamChannelsSource.Sheet.Webhook, off.sheet)
            assertFalse(open(stage(channels(canChange = false))).channels.slackOffered)
            val stage = slackStage()
            stage.statuses[TeamSlackRules.START_PATH] = 404
            val source = open(stage).channels
            assertTrue(source.slackOffered)
            source.openAdd()
            assertEquals(TeamChannelsSource.Sheet.Add, source.sheet)
            source.addToSlack()
            runCurrent()
            assertFalse(source.slackOffered)
            assertEquals(TeamChannelsSource.Sheet.Webhook, source.sheet)
            assertNull(source.slackLanding)
            source.addToSlack()
            runCurrent()
            assertEquals(1, stage.paths().count { it == TeamSlackRules.START_PATH })
            // Test_TeamChannels.kt: an account on no team sends nothing from here.
            val none = stage()
            none.team = null
            val nobody = Bench(this, none).channels
            nobody.openAdd()
            nobody.createWebhook()
            nobody.addToSlack()
            nobody.sendTest(31)
            runCurrent()
            assertTrue(none.sent.isEmpty())
        }

    @Test
    fun test_the_picker_lists_exactly_what_slack_listed_search_keeps_every_match_and_a_picked_channel_is_never_picked_again() =
        runTest {
            val stage = slackStage()
            val source = open(stage).channels
            source.openPicker(4)
            runCurrent()
            val picker = requireNotNull(source.picker)
            assertTrue(picker.more)
            assertEquals(listOf("#courts-alerts", "#legal-desk", "#night-editors"), picker.channels.map { it.name })
            assertEquals(listOf(true, false, false), picker.channels.map { it.picked })
            assertEquals(listOf(false, true, false), picker.channels.map { it.isPrivate })
            source.pickerQuery = "#COURT"
            assertEquals(listOf("#courts-alerts"), source.pickerRows.map { it.name })
            source.pickerQuery = " desk "
            assertEquals(listOf("#legal-desk"), source.pickerRows.map { it.name })
            source.pickerQuery = ""
            source.pick(picker.channels[0])
            runCurrent()
            assertFalse(stage.paths().contains("/team/channels/slack/pick"))
            stage.answers["/team/channels/slack/pick"] = channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"channel_id\": 33,")
            source.pick(picker.channels[2])
            runCurrent()
            assertEquals(
                listOf("team_id" to "1", "workspace_id" to "4", "slack_channel_id" to "C0NIGHT"),
                stage.params("/team/channels/slack/pick"),
            )
            assertEquals(TeamChannelsSource.Sheet.Picked(33), source.sheet)
            source.openPicker(4)
            source.loadPicker(4, refresh = true)
            runCurrent()
            assertEquals("true", stage.params(TeamSlackRules.PICKER_PATH).last().second)
        }

    @Test
    fun test_the_disconnect_question_names_each_channel_and_its_places_and_a_rule_only_posting_to_the_workspace_goes() =
        runTest {
            val list = list()
            val harbor = list.shownWorkspaces.first()
            assertEquals(
                "Disconnect the Harbor Dispatch Slack? | Its 2 channels stop getting posts: #courts-alerts (Courts and Transit) and " +
                    "#transit-desk (Transit). | Transit's rule only posted to Slack, so it goes too. | Anyone on the team can add it again. | Disconnect",
                say(TeamSlackRules.disconnectQuestion(harbor, list, rules(), words)),
            )
            val stage = stage()
            val source = open(stage).channels
            stage.answers["/team/channels/slack/disconnect"] = channels()
            source.disconnect(4)
            runCurrent()
            assertFalse(stage.paths().contains("/team/channels/slack/disconnect"))
            source.askDisconnect(4)
            source.disconnect(4)
            runCurrent()
            assertEquals(listOf("team_id" to "1", "workspace_id" to "4"), stage.params("/team/channels/slack/disconnect"))
            assertTrue(stage.paths().contains("/notifications/"))
        }

    @Test
    fun test_a_post_preview_says_why_a_story_is_in_focus_only_for_a_focus_rule() {
        val list = list()
        assertEquals(TeamSlackRules.Post(folder = "Courts", focus = true), TeamSlackRules.post(requireNotNull(list.channel(32)), rules(), words))
        assertEquals(TeamSlackRules.Post(folder = "Transit", focus = false), TeamSlackRules.post(requireNotNull(list.channel(33)), rules(), words))
        assertEquals(TeamSlackRules.Post(folder = null, focus = false), TeamSlackRules.post(requireNotNull(list.channel(34)), rules(), words))
    }

    // ===== Through the screen being made again (a turn of the device) =====

    @Test
    fun test_the_shown_secret_outlives_the_screen_being_made_again_and_goes_when_its_form_closes_the_tab_is_left_or_the_dialog_finishes() =
        runTest {
            val stage = stage()
            stage.answers["/team/channels/roll_secret"] =
                channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"secret\": \"example-signing-secret-two\",")
            val store = ViewModelStore()
            val memory = ViewModelProvider(store, ViewModelProvider.NewInstanceFactory())[TeamChannelsKept::class.java].memory

            fun shown(source: TeamChannelsSource) = (source.sheet as? TeamChannelsSource.Sheet.Secret)?.secret

            fun rolled(): TeamChannelsSource {
                val source = open(stage, memory).channels
                source.askRoll(31)
                source.roll(31)
                runCurrent()
                return source
            }
            rolled()
            val again = open(stage, memory).channels
            assertEquals("example-signing-secret-two", shown(again)?.secret)
            assertEquals(true, shown(again)?.rolled)
            assertTrue(again.takeSheetScroll())
            // Test_TeamChannels.kt: Done (closing the form) drops it.
            again.closeSheet()
            assertNull(shown(open(stage, memory).channels))
            // Test_TeamChannels.kt: so does leaving the tab, and the dialog finishing for good.
            rolled().tabLeft()
            assertNull(shown(open(stage, memory).channels))
            rolled()
            store.clear()
            assertNull(shown(open(stage, memory).channels))
            // Test_TeamChannels.kt: memory alone: nothing a saved state could hold.
            assertFalse(memory is java.io.Serializable || memory is android.os.Parcelable)
        }

    @Test
    fun test_an_add_to_slack_under_way_outlives_the_screen_being_made_again_and_is_dropped_where_it_ends() =
        runTest {
            val stage = slackStage()
            stage.answers[TeamSlackRules.FINISH_PATH] = channels().replaceFirst("\"code\": 1,", "\"code\": 1, \"workspace_id\": 4,")
            val memory = TeamChannelsMemory()
            open(stage, memory).channels.addToSlack()
            runCurrent()
            val challenge = stage.params(TeamSlackRules.START_PATH).last().second
            // Test_TeamChannels.kt: made again before the team is read, the return finishes for the install's own team
            // with the kept verifier, which then goes.
            stage.team = null
            val again = Bench(this, stage, memory).channels
            again.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            assertTrue(stage.paths().contains(TeamSlackRules.FINISH_PATH))
            val finish = stage.params(TeamSlackRules.FINISH_PATH)
            assertEquals("1", finish.first { it.first == "team_id" }.second)
            assertEquals(challenge, TeamSlackRules.challenge(finish.first { it.first == "verifier" }.second))
            assertNull(memory.slackVerifier)
            assertNull(memory.slackInstall)
            // Test_TeamChannels.kt: closed with no return after the screen was made again: said, and dropped.
            stage.team = 1
            open(stage, memory).channels.addToSlack()
            runCurrent()
            val closed = open(stage, memory).channels
            closed.resumed()
            assertEquals(R.string.team_channels_slack_closed, closed.slackLanding?.text)
            assertNull(memory.slackVerifier)
            // Test_TeamChannels.kt: a start whose tab never opened is lost with the screen it began on.
            stage.holding += TeamSlackRules.START_PATH
            open(stage, memory).channels.addToSlack()
            runCurrent()
            assertNotNull(memory.slackVerifier)
            open(stage, memory)
            assertNull(memory.slackVerifier)
            stage.held.single().second.complete(answerOf(requireNotNull(stage.answers[TeamSlackRules.START_PATH])))
            runCurrent()
            assertEquals(2, stage.opened.size)
            // Test_TeamChannels.kt: the process ended while Slack's page was open: nothing was kept, so the return
            // connects nothing and says so, and Add to Slack is offered again.
            val ended = open(stage, TeamChannelsMemory()).channels
            val finishes = stage.paths().count { it == TeamSlackRules.FINISH_PATH }
            ended.slackReturned(TeamSlackRules.Return.Handoff("example-handoff"))
            runCurrent()
            assertEquals(finishes, stage.paths().count { it == TeamSlackRules.FINISH_PATH })
            assertEquals(R.string.team_channels_slack_closed, ended.slackLanding?.text)
            assertTrue(ended.slackOffered)
        }

    @Test
    fun test_the_return_is_read_only_on_the_builds_own_scheme_and_host_with_exactly_one_handoff_or_reason() {
        val own = "newsblur-auth-android-alpha"
        assertEquals(TeamSlackRules.Return.Handoff("h1"), TeamSlackRules.slackReturn(own, "team-slack", listOf("handoff" to "h1"), own))
        assertEquals(TeamSlackRules.Return.Reason("cancelled"), TeamSlackRules.slackReturn(own, "team-slack", listOf("reason" to "cancelled"), own))
        assertNull(TeamSlackRules.slackReturn("newsblur-auth-android", "team-slack", listOf("handoff" to "h1"), own))
        assertNull(TeamSlackRules.slackReturn(own, "usage-billing", listOf("handoff" to "h1"), own))
        assertNull(TeamSlackRules.slackReturn(own, "team-slack", listOf("handoff" to "h1", "reason" to "cancelled"), own))
        assertNull(TeamSlackRules.slackReturn(own, "team-slack", listOf("handoff" to "h1", "handoff" to "h2"), own))
        assertNull(TeamSlackRules.slackReturn(own, "team-slack", emptyList(), own))
    }
}
