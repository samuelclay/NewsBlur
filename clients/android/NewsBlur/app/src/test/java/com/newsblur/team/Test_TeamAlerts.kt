package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.team.TeamNotifyRules.Tone
import com.newsblur.team.TeamRuleEditor.Fields
import com.newsblur.team.TeamRuleEditor.Place
import com.newsblur.util.NotificationFrequency
import kotlinx.coroutines.ExperimentalCoroutinesApi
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

/**
 * Test_TeamAlerts.kt: unit tests for Step 19 (Alerts and delivery) Android models, pure rules,
 * validation, request builders, 15-minute batching (min_15), rule active-hours schedules,
 * provider channels (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list),
 * delivery log status & replay parsing, and alert notice copy.
 *
 * Ways it can fail:
 * - JSON deserializers drop nested details on broken feeds or lose defaults when older servers omit verified/is_critical
 * - Time parsing accepts 24:00 or rejects overnight quiet windows where end < start
 * - Regex or spike threshold bounds fail to catch invalid expressions or out-of-range counts/minutes
 * - Clearing broken_feed_channel_ids or quiet hours or active_schedule omits the key so the server keeps old values
 * - Provider credentials accept wrong hosts/tokens or miss PagerDuty/Opsgenie quiet-hours bypass flags
 * - min_15 leaks into personal feed NotificationFrequency or falls back to "immediately" in team sentences
 */
class Test_TeamAlerts {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    @Test
    fun test_jsonParsingForQuietHoursSettingsBrokenFeedsKeywordAlertsAndDeliveries() {
        val qh =
            TeamQuietHoursPayload.from(
                json(
                    """{"code":1,"team":{"start_minute":1320,"end_minute":420,"timezone":"America/New_York"},
                        "personal":{"start_minute":1380,"end_minute":450,"timezone":"Europe/London"},"can_edit_team":true}""",
                ),
            )
        assertNotNull(qh)
        assertEquals(1320, qh!!.team?.startMinute)
        assertEquals(420, qh.team?.endMinute)
        assertEquals("America/New_York", qh.team?.timezone)
        assertEquals(1380, qh.personal?.startMinute)
        assertEquals("Europe/London", qh.personal?.timezone)
        assertTrue(qh.canEditTeam)

        val settings =
            TeamAlertSettings.from(
                json(
                    """{"code":1,"dedup_alerts":false,"broken_feed_alerts":true,"broken_feed_channel_ids":[11,22],"can_edit":true,
                        "broken_feeds":[
                          {"id":5,"feed_id":404,"feed_title":"City Wire","reason":"exception","alerted_at":1780000100,
                           "details":{"hours_failing":36,"folders":["Courts","Metro"]}},
                          {"id":6,"feed_id":405,"feed_title":"Quiet Daily","reason":"silent","alerted_at":1780000200,
                           "details":{"silent_days":12,"folders":["Transit"]}}
                        ]}""",
                ),
            )
        assertNotNull(settings)
        assertFalse(settings!!.dedupAlerts)
        assertTrue(settings.brokenFeedAlerts)
        assertEquals(listOf(11L, 22L), settings.brokenFeedChannelIds)
        assertEquals(2, settings.brokenFeeds.size)
        assertEquals(36, settings.brokenFeeds[0].hoursFailing)
        assertEquals(listOf("Courts", "Metro"), settings.brokenFeeds[0].folders)
        assertEquals("Failing to fetch for 36h · Courts, Metro", TeamAlertRules.brokenFeedSummary(settings.brokenFeeds[0]))
        assertEquals(12, settings.brokenFeeds[1].silentDays)
        assertEquals("No new stories for 12 days · Transit", TeamAlertRules.brokenFeedSummary(settings.brokenFeeds[1]))

        val alerts =
            TeamKeywordAlert.listFrom(
                json(
                    """{"code":1,"alerts":[
                      {"id":9,"name":"Outage watch","query":"outage|downtime","is_regex":true,"match_fields":["title","text","tags"],
                       "folder_id":7,"folder_title":"Infra","enabled":true,"spike_count":5,"spike_window_minutes":30,
                       "spike_cooldown_minutes":45,"audience":"on_duty","user_ids":[],"phone":true,"browser":true,"email":false,
                       "channel_ids":[101],"active_schedule":{"days":31,"start_minute":540,"end_minute":1020,"timezone":"UTC"},
                       "last_triggered_at":1780000300}
                    ]}""",
                ),
            )
        assertEquals(1, alerts.size)
        val alert = alerts.single()
        assertTrue(alert.isRegex)
        assertTrue(alert.isSpike)
        assertEquals(5, alert.spikeCount)
        assertEquals(30, alert.spikeWindowMinutes)
        assertEquals(45, alert.spikeCooldownMinutes)
        assertEquals("on_duty", alert.audience)
        assertEquals(31, alert.activeSchedule?.days)
        val summary = TeamAlertRules.keywordAlertSummary(alert)
        assertTrue(summary.contains("/outage|downtime/"))
        assertTrue(summary.contains("in Infra"))
        assertTrue(summary.contains("spike: 5 in 30m"))
        assertTrue(summary.contains("Weekdays, 09:00–17:00 (UTC)"))

        val deliveries =
            TeamChannelDelivery.listFrom(
                json(
                    """{"code":1,"deliveries":[
                      {"id":50,"delivery_id":"msg_abc","event":"story","outcome":"accepted","http_status":200,"attempt":1,
                       "duration_ms":142,"story_hash":"42:abc","rule_id":12,"summary":"Breaking update","can_replay":true,"at":1780000400},
                      {"id":49,"delivery_id":"msg_def","event":"keyword","outcome":"http_502","http_status":502,"attempt":2,
                       "duration_ms":910,"summary":"Server down","can_replay":false,"at":1780000350}
                    ]}""",
                ),
            )
        assertEquals(2, deliveries.size)
        assertTrue(deliveries[0].canReplay)
        assertEquals(200, deliveries[0].httpStatus)
        assertFalse(deliveries[1].canReplay)
        assertEquals(502, deliveries[1].httpStatus)
    }

    @Test
    fun test_timeAndBitmaskHelpersAndSummaries() {
        assertEquals("00:00", TeamAlertRules.formatMinute(0))
        assertEquals("09:00", TeamAlertRules.formatMinute(540))
        assertEquals("22:00", TeamAlertRules.formatMinute(1320))
        assertEquals("23:59", TeamAlertRules.formatMinute(1439))

        assertEquals(0, TeamAlertRules.parseTime("00:00"))
        assertEquals(425, TeamAlertRules.parseTime("7:05"))
        assertEquals(1439, TeamAlertRules.parseTime("23:59"))
        assertNull(TeamAlertRules.parseTime("24:00"))
        assertNull(TeamAlertRules.parseTime("12:60"))
        assertNull(TeamAlertRules.parseTime("nope"))
        assertNull(TeamAlertRules.parseTime(""))

        assertEquals("Weekdays", TeamAlertRules.daysSummary(31))
        assertEquals("Every day", TeamAlertRules.daysSummary(127))
        assertEquals("Weekends", TeamAlertRules.daysSummary(96))
        assertEquals("Mon, Wed, Fri", TeamAlertRules.daysSummary(1 or 4 or 16))
        assertEquals("", TeamAlertRules.daysSummary(0))

        val overnight = TeamQuietHoursWindow(startMinute = 1320, endMinute = 420, timezone = "America/Los_Angeles")
        assertEquals("22:00–07:00 (America/Los_Angeles)", TeamAlertRules.quietHoursSummary(overnight))
        assertNull(TeamAlertRules.quietHoursSummary(null))

        val sched = TeamActiveSchedule(days = 31, startMinute = 540, endMinute = 1020, timezone = "America/New_York")
        assertEquals("Weekdays, 09:00–17:00 (America/New_York)", TeamAlertRules.activeScheduleSummary(sched))
        assertNull(TeamAlertRules.activeScheduleSummary(null))
    }

    @Test
    fun test_quietAndActiveWindowValidationRejectsBadTimesZonesAndDays() {
        // Overnight window is valid.
        assertTrue(TeamAlertRules.validateWindow(1320, 420, "America/New_York").ok)
        // Daytime window is valid.
        assertTrue(TeamAlertRules.validateWindow(540, 1020, "UTC").ok)
        // Equal start and end rejected.
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_TIME,
            TeamAlertRules.validateWindow(540, 540, "UTC").error,
        )
        // Out of range rejected.
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_TIME,
            TeamAlertRules.validateWindow(-1, 540, "UTC").error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_TIME,
            TeamAlertRules.validateWindow(540, 1440, "UTC").error,
        )
        // Invalid timezone rejected.
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_TIMEZONE,
            TeamAlertRules.validateWindow(540, 1020, "Mars/Olympus_Mons").error,
        )
        // Active schedule day bitmask bounds.
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_DAYS,
            TeamAlertRules.validateActiveSchedule(TeamActiveSchedule(days = 0, startMinute = 540, endMinute = 1020, timezone = "UTC")).error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_DAYS,
            TeamAlertRules.validateActiveSchedule(TeamActiveSchedule(days = 128, startMinute = 540, endMinute = 1020, timezone = "UTC")).error,
        )
        assertTrue(TeamAlertRules.validateActiveSchedule(TeamActiveSchedule(days = 31, startMinute = 540, endMinute = 1020, timezone = "UTC")).ok)
    }

    @Test
    fun test_keywordRegexAndSpikeValidation() {
        val base = TeamKeywordAlertDraft(name = "Security", query = "CVE-\\d{4}", isRegex = true)
        assertTrue(TeamAlertRules.validateKeywordAlert(base).ok)

        // Blank name & query
        assertEquals(TeamAlertRules.ValidationError.NAME_REQUIRED, TeamAlertRules.validateKeywordAlert(base.copy(name = "   ")).error)
        assertEquals(TeamAlertRules.ValidationError.QUERY_REQUIRED, TeamAlertRules.validateKeywordAlert(base.copy(query = "")).error)

        // Invalid regex caught when isRegex = true, allowed as literal phrase when isRegex = false
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_REGEX,
            TeamAlertRules.validateKeywordAlert(base.copy(query = "[unclosed", isRegex = true)).error,
        )
        assertTrue(TeamAlertRules.validateKeywordAlert(base.copy(query = "[unclosed", isRegex = false)).ok)

        // Empty match fields rejected
        assertEquals(
            TeamAlertRules.ValidationError.FIELDS_REQUIRED,
            TeamAlertRules.validateKeywordAlert(base.copy(matchFields = emptyList())).error,
        )

        // Spike bounds: count 2..500, window 5..1440, cooldown 5..1440
        assertTrue(TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 2, spikeWindowMinutes = 5, spikeCooldownMinutes = 5)).ok)
        assertTrue(TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 500, spikeWindowMinutes = 1440, spikeCooldownMinutes = 1440)).ok)
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_SPIKE,
            TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 1, spikeWindowMinutes = 60, spikeCooldownMinutes = 60)).error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_SPIKE,
            TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 501, spikeWindowMinutes = 60, spikeCooldownMinutes = 60)).error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_SPIKE,
            TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 5, spikeWindowMinutes = 4, spikeCooldownMinutes = 60)).error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_SPIKE,
            TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 5, spikeWindowMinutes = 1441, spikeCooldownMinutes = 60)).error,
        )
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_SPIKE,
            TeamAlertRules.validateKeywordAlert(base.copy(spikeCount = 5, spikeWindowMinutes = 60, spikeCooldownMinutes = 4)).error,
        )

        // Nested active schedule validated too
        assertEquals(
            TeamAlertRules.ValidationError.INVALID_TIME,
            TeamAlertRules.validateKeywordAlert(
                base.copy(activeSchedule = TeamActiveSchedule(days = 31, startMinute = 600, endMinute = 600, timezone = "UTC")),
            ).error,
        )
    }

    @Test
    fun test_providerMetadataCredentialValidationAndChannelParsingForAll8Kinds() {
        val pdMeta = TeamAlertRules.providerMetadata(TeamAlertProviderKind.PAGERDUTY)
        assertTrue(pdMeta.isCritical)
        assertTrue(pdMeta.bypassesQuietHours)
        assertFalse(pdMeta.requiresVerification)

        val ogMeta = TeamAlertRules.providerMetadata(TeamAlertProviderKind.OPSGENIE)
        assertTrue(ogMeta.isCritical)
        assertTrue(ogMeta.bypassesQuietHours)

        val emailMeta = TeamAlertRules.providerMetadata(TeamAlertProviderKind.EMAIL_LIST)
        assertFalse(emailMeta.isCritical)
        assertTrue(emailMeta.requiresVerification)
        assertNotNull(emailMeta.verificationNote)

        assertFalse(TeamAlertRules.providerMetadata(TeamAlertProviderKind.DISCORD).isCritical)
        assertFalse(TeamAlertRules.providerMetadata(TeamAlertProviderKind.TELEGRAM).isCritical)
        assertFalse(TeamAlertRules.providerMetadata(TeamAlertProviderKind.GOOGLE_CHAT).isCritical)

        // Credential validation
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "Newsroom Discord",
                TeamProviderCredentials.Discord("https://discord.com/api/webhooks/12345/abcdef"),
            ).ok,
        )
        assertFalse(
            TeamAlertRules.validateProviderCredentials(
                "Bad Discord",
                TeamProviderCredentials.Discord("https://example.com/api/webhooks/12345/abcdef"),
            ).ok,
        )
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "Ops Chat",
                TeamProviderCredentials.GoogleChat("https://chat.googleapis.com/v1/spaces/AAA/messages?key=1"),
            ).ok,
        )
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "Desk Bot",
                TeamProviderCredentials.Telegram("123456:ABCDEF_token", "-1001234567890"),
            ).ok,
        )
        assertFalse(
            TeamAlertRules.validateProviderCredentials(
                "Desk Bot",
                TeamProviderCredentials.Telegram("notoken", "bad chat"),
            ).ok,
        )
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "On-call PD",
                TeamProviderCredentials.PagerDuty("0123456789abcdef0123456789abcdef", "critical"),
            ).ok,
        )
        assertFalse(
            TeamAlertRules.validateProviderCredentials(
                "Short PD",
                TeamProviderCredentials.PagerDuty("short", "critical"),
            ).ok,
        )
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "EU Opsgenie",
                TeamProviderCredentials.Opsgenie("abcdef0123456789abcdef", "eu", "P1"),
            ).ok,
        )
        assertTrue(
            TeamAlertRules.validateProviderCredentials(
                "Press List",
                TeamProviderCredentials.EmailList("alerts@example.com"),
            ).ok,
        )
        assertFalse(
            TeamAlertRules.validateProviderCredentials(
                "Bad Email",
                TeamProviderCredentials.EmailList("not-an-email"),
            ).ok,
        )

        // Channel list parsing with all 8 kinds, is_critical, verified, and extra_config
        val body =
            json(
                """{"code":1,"can_change":true,"slack_available":true,"channels":[
                  {"channel_id":1,"kind":"slack","name":"#desk","status":"active"},
                  {"channel_id":2,"kind":"webhook","name":"Wall","status":"active"},
                  {"channel_id":3,"kind":"discord","name":"Discord News","status":"active","is_critical":false,"verified":true},
                  {"channel_id":4,"kind":"telegram","name":"TG Alerts","status":"active","extra_config":{"chat_id":"-100999"}},
                  {"channel_id":5,"kind":"google_chat","name":"Space","status":"active"},
                  {"channel_id":6,"kind":"pagerduty","name":"PD On-call","status":"active","is_critical":true,"extra_config":{"severity":"critical"}},
                  {"channel_id":7,"kind":"opsgenie","name":"OG EU","status":"active","is_critical":true,"extra_config":{"region":"eu","priority":"P1"}},
                  {"channel_id":8,"kind":"email_list","name":"Editors","status":"active","is_critical":false,"verified":false,"extra_config":{"verified":false}}
                ]}""",
            )
        val parsed = TeamChannelList.from(TeamApi.Answer(1, null, null, body))
        assertNotNull(parsed)
        assertEquals(8, parsed!!.shown.size)
        // Legacy webhook without explicit verified key defaults verified = true
        assertTrue(parsed.channel(2)!!.verified)
        assertTrue(parsed.channel(2)!!.isWebhook)
        assertTrue(TeamChannelActions.actions(parsed.channel(2)!!, parsed).roll)
        // Provider channels do not get webhook reconnect/roll actions, but keep test/rename/chooseFolders/remove
        val pd = parsed.channel(6)!!
        assertTrue(pd.isCriticalChannel)
        assertEquals("critical", pd.extraString("severity"))
        val pdActions = TeamChannelActions.actions(pd, parsed)
        assertTrue(pdActions.test && pdActions.rename && pdActions.chooseFolders && pdActions.remove)
        assertFalse(pdActions.reconnect)
        assertFalse(pdActions.roll)

        val og = parsed.channel(7)!!
        assertTrue(og.isCriticalChannel)
        assertEquals("eu", og.extraString("region"))
        assertEquals("P1", og.extraString("priority"))

        val emailCh = parsed.channel(8)!!
        assertTrue(emailCh.awaitingVerification)
        assertFalse(emailCh.verified)
        assertEquals("-100999", parsed.channel(4)!!.extraString("chat_id"))
    }

    @Test
    fun test_requestBuildersMatchStep19ServerEndpointsAndParams() {
        val getSettings = TeamAlertRequests.getAlertSettings(5L)
        assertEquals("/team/alerts/settings", getSettings.path)
        assertFalse(getSettings.post)
        assertTrue(("team_id" to "5") in getSettings.params)

        // Clearing broken_feed_channel_ids sends empty value so server clears the list.
        val clearSettings = TeamAlertRequests.saveAlertSettings(5L, dedupAlerts = false, brokenFeedAlerts = true, brokenFeedChannelIds = emptyList())
        assertEquals("/team/alerts/settings", clearSettings.path)
        assertTrue(clearSettings.post)
        assertTrue(("dedup_alerts" to "0") in clearSettings.params)
        assertTrue(("broken_feed_alerts" to "1") in clearSettings.params)
        assertTrue(("broken_feed_channel_ids" to "") in clearSettings.params)

        val qhGet = TeamAlertRequests.getQuietHours(5L)
        assertEquals("/team/quiet_hours", qhGet.path)
        assertFalse(qhGet.post)

        val qhTeam = TeamAlertRequests.saveTeamQuietHours(5L, 1320, 420, "America/New_York")
        assertEquals("/team/quiet_hours/team", qhTeam.path)
        assertTrue(("start_minute" to "1320") in qhTeam.params)
        assertTrue(("end_minute" to "420") in qhTeam.params)
        assertTrue(("timezone" to "America/New_York") in qhTeam.params)

        val qhClear = TeamAlertRequests.savePersonalQuietHours(5L, null, null, null)
        assertEquals("/team/quiet_hours/personal", qhClear.path)
        assertTrue(("start_minute" to "") in qhClear.params)
        assertTrue(("end_minute" to "") in qhClear.params)

        val kwList = TeamAlertRequests.listKeywordAlerts(5L)
        assertEquals("/team/keyword_alerts", kwList.path)
        assertFalse(kwList.post)

        val kwSave =
            TeamAlertRequests.saveKeywordAlert(
                5L,
                TeamKeywordAlertDraft(
                    name = "Outages",
                    query = "downtime",
                    isRegex = true,
                    matchFields = listOf("title", "tags"),
                    folderId = 9L,
                    spikeCount = 4,
                    spikeWindowMinutes = 30,
                    spikeCooldownMinutes = 60,
                    audience = "chosen",
                    userIds = listOf(10L, 11L),
                    phone = true,
                    browser = false,
                    email = true,
                    channelIds = listOf(42L),
                    activeSchedule = TeamActiveSchedule(31, 540, 1020, "UTC"),
                ),
            )
        assertEquals("/team/keyword_alerts/save", kwSave.path)
        assertFalse(kwSave.retry)
        assertTrue(("is_regex" to "1") in kwSave.params)
        assertTrue(("match_fields" to "title") in kwSave.params)
        assertTrue(("match_fields" to "tags") in kwSave.params)
        assertTrue(("folder_id" to "9") in kwSave.params)
        assertTrue(("spike_count" to "4") in kwSave.params)
        assertTrue(("spike_window_minutes" to "30") in kwSave.params)
        assertTrue(("user_ids" to "10") in kwSave.params)
        assertTrue(("channel_ids" to "42") in kwSave.params)
        assertTrue(("active_days" to "31") in kwSave.params)
        assertTrue(("active_start_minute" to "540") in kwSave.params)
        assertTrue(("active_end_minute" to "1020") in kwSave.params)
        assertTrue(("active_timezone" to "UTC") in kwSave.params)

        val kwDelete = TeamAlertRequests.deleteKeywordAlert(5L, 77L)
        assertEquals("/team/keyword_alerts/delete", kwDelete.path)
        assertTrue(("alert_id" to "77") in kwDelete.params)

        val pdReq = TeamAlertRequests.connectProvider(5L, "On-call PD", TeamProviderCredentials.PagerDuty("1234567890abcdef", "critical"))
        assertEquals("/team/channels/provider", pdReq.path)
        assertFalse(pdReq.retry)
        assertTrue(("kind" to "pagerduty") in pdReq.params)
        assertTrue(("routing_key" to "1234567890abcdef") in pdReq.params)
        assertTrue(("severity" to "critical") in pdReq.params)

        val ogReq = TeamAlertRequests.connectProvider(5L, "EU Ops", TeamProviderCredentials.Opsgenie("abcdef1234567890", "eu", "P1"))
        assertTrue(("kind" to "opsgenie") in ogReq.params)
        assertTrue(("api_key" to "abcdef1234567890") in ogReq.params)
        assertTrue(("region" to "eu") in ogReq.params)
        assertTrue(("priority" to "P1") in ogReq.params)

        val tgReq = TeamAlertRequests.connectProvider(5L, "Desk TG", TeamProviderCredentials.Telegram("123:ABC", "-10042"))
        assertTrue(("kind" to "telegram") in tgReq.params)
        assertTrue(("bot_token" to "123:ABC") in tgReq.params)
        assertTrue(("chat_id" to "-10042") in tgReq.params)

        val emailReq = TeamAlertRequests.connectProvider(5L, "Editors", TeamProviderCredentials.EmailList("Editors@Example.com"))
        assertTrue(("kind" to "email_list") in emailReq.params)
        assertTrue(("email" to "editors@example.com") in emailReq.params)

        val deliveriesReq = TeamAlertRequests.listDeliveries(5L, 42L)
        assertEquals("/team/channels/deliveries", deliveriesReq.path)
        assertFalse(deliveriesReq.post)
        assertTrue(("channel_id" to "42") in deliveriesReq.params)

        val replayReq = TeamAlertRequests.replayDelivery(5L, 42L, 900L)
        assertEquals("/team/channels/deliveries/replay", replayReq.path)
        assertTrue(replayReq.post)
        assertFalse(replayReq.retry)
        assertTrue(("channel_id" to "42") in replayReq.params)
        assertTrue(("delivery_id" to "900") in replayReq.params)
    }

    @Test
    fun test_deliveryStatusMapping() {
        val ok = TeamAlertRules.deliveryStatus(TeamChannelDelivery(id = 1, outcome = "accepted", httpStatus = 200, durationMs = 85))
        assertEquals(Tone.GOOD, ok.tone)
        assertEquals("HTTP 200", ok.httpText)
        assertEquals("85ms", ok.durationText)

        val waitUnverified = TeamAlertRules.deliveryStatus(TeamChannelDelivery(id = 2, outcome = "unverified"))
        assertEquals(Tone.WAIT, waitUnverified.tone)
        assertEquals(R.string.team_alerts_delivery_unverified, waitUnverified.labelRes)

        val waitRate = TeamAlertRules.deliveryStatus(TeamChannelDelivery(id = 3, outcome = "rate_limited", httpStatus = 429))
        assertEquals(Tone.WAIT, waitRate.tone)

        val badHttp = TeamAlertRules.deliveryStatus(TeamChannelDelivery(id = 4, outcome = "http_502", httpStatus = 502))
        assertEquals(Tone.BAD, badHttp.tone)
        assertEquals("HTTP 502", badHttp.label)
    }

    @Test
    fun test_min15FrequencyAndRuleActiveScheduleRoundTrip() {
        // Personal feed frequencies remain untouched (no min_15 in NotificationFrequency).
        assertFalse(NotificationFrequency.entries.any { it.value == "min_15" })
        // Team rule frequencies include min_15.
        assertTrue(TeamRuleEditor.FREQUENCIES.any { it.value == "min_15" })

        val listing =
            NotifyListing.from(
                json(
                    """{"code":1,"rules":[
                      {"rule_id":7,"place":{"kind":"folder","folder_id":3,"folder_path":["Courts"]},
                       "trigger":"every","audience":"everyone","user_ids":[],"phone":true,"browser":false,"email":false,
                       "frequency":"min_15","required":false,
                       "active_schedule":{"days":31,"start_minute":540,"end_minute":1020,"timezone":"America/New_York"}}
                    ],"limits":{},"can_set_limits":true}""",
                ),
            )
        val rule = listing!!.rules!!.single()
        assertEquals("min_15", rule.frequency)
        assertEquals(31, rule.activeSchedule?.days)

        val sentences = TeamNotifyRules.ruleSentences(rule) { emptyList() }.map(::say)
        assertTrue(sentences.any { it.contains("every 15 minutes") })
        assertTrue(sentences.any { it.contains("Active hours: Weekdays, 09:00–17:00 (America/New_York).") })

        // Estimate limit sentence & banner & TeamNotifyYours all support min_15
        val limitSentence = TeamRuleEditor.limitSentence(NotifyEstimateLimit("frequency", JsonParser.parseString("\"min_15\"")))
        assertEquals(R.string.team_rule_limit_min_15, limitSentence?.text)

        val fmt = TeamNotifyRules.Formats(TimeZone.getTimeZone("UTC"), Locale.US, 0L, "MMMM d", "MMMM d, yyyy", "h:mm a")
        val banner = TeamRuleEditor.bannerLine(listing, null, listOf(3L), "Courts", TeamNotifyRules.PlaceWords("A site", "Top"), { emptyList() }, fmt)
        assertEquals(R.string.team_banner_notify_every_min_15, banner.sentences.first().text)
        assertTrue(banner.sentences.any { it.text == R.string.team_notify_rule_active_hours })

        val yoursEntry = NotifyEntry(ruleId = 7L, place = rule.place, trigger = "focus", frequency = "min_15", channels = listOf("phone"))
        assertEquals("Only Focus stories in Courts, every 15 minutes.", say(TeamNotifyYours.entrySentence(yoursEntry, "Courts")))

        // Rule editor active schedule request set and clear
        val place = Place(folderId = 3L, title = "Courts")
        val sched = TeamActiveSchedule(days = 127, startMinute = 480, endMinute = 1080, timezone = "UTC")
        val setReq = TeamRuleEditor.ruleRequest(1L, place, rule, Fields(activeSchedule = sched))
        assertNotNull(setReq)
        assertTrue(("active_days" to "127") in setReq!!.params)
        assertTrue(("active_start_minute" to "480") in setReq.params)
        assertTrue(("active_end_minute" to "1080") in setReq.params)
        assertTrue(("active_timezone" to "UTC") in setReq.params)

        val clearReq = TeamRuleEditor.ruleRequest(1L, place, rule, Fields(clearActiveSchedule = true))
        assertNotNull(clearReq)
        assertTrue(("active_start_minute" to "") in clearReq!!.params)
        assertTrue(("active_end_minute" to "") in clearReq.params)
        assertNull(TeamRuleEditor.Shown.of(rule).applying(Fields(clearActiveSchedule = true)).activeSchedule)
    }

    @Test
    fun test_step19NoticeKindsAndCopy() {
        assertTrue(TeamScheduleRules.isScheduleNoticeKind("keyword_alert"))
        assertTrue(TeamScheduleRules.isScheduleNoticeKind("spike_alert"))
        assertTrue(TeamScheduleRules.isScheduleNoticeKind("broken_feed"))
        assertTrue(TeamAlertRules.isAlertNoticeKind("keyword_alert"))
        assertTrue(TeamAlertRules.isAlertNoticeKind("spike_alert"))
        assertTrue(TeamAlertRules.isAlertNoticeKind("broken_feed"))
        assertFalse(TeamAlertRules.isAlertNoticeKind("mention"))

        val kw = TeamAlertRules.alertNoticeCopy("keyword_alert", alertName = "Outage watch", storyTitle = "API latency spike")
        assertEquals("Keyword alert: Outage watch", kw.title)
        assertEquals("API latency spike", kw.body)

        val spike = TeamAlertRules.alertNoticeCopy("spike_alert", alertName = "Outage watch", count = 8, windowMinutes = 30, storyTitle = "Major outage")
        assertEquals("Spike on Outage watch (8 stories in 30 min)", spike.title)
        assertEquals("Major outage", spike.body)

        val silent = TeamAlertRules.alertNoticeCopy("broken_feed", feedTitle = "City Wire", reason = "silent", text = "No stories for 10 days")
        assertEquals("City Wire has gone quiet", silent.title)
        assertEquals("No stories for 10 days", silent.body)

        val failing = TeamAlertRules.alertNoticeCopy("broken_feed", feedTitle = "City Wire", reason = "exception")
        assertEquals("City Wire is failing to fetch", failing.title)
        assertEquals("Check this feed in your team folders.", failing.body)
    }

    @OptIn(ExperimentalCoroutinesApi::class)
    @Test
    fun test_personalQuietHoursSourceAndRuleEditorActiveScheduleSource() =
        runTest {
            val sent = mutableListOf<TeamRequests.Request>()
            val yoursHost =
                object : TeamNotifyYoursSource.Host {
                    override fun teamId(): Long? = 1L

                    override fun viewerId(): Long? = 9L

                    override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
                        sent += request
                        val body =
                            when (request.path) {
                                "/team/quiet_hours" ->
                                    json(
                                        """{"code":1,"team":{"start_minute":1320,"end_minute":420,"timezone":"UTC"},
                                            "personal":null,"can_edit_team":true}""",
                                    )
                                "/team/quiet_hours/personal" -> {
                                    val start = request.params.firstOrNull { it.first == "start_minute" }?.second.orEmpty()
                                    if (start.isEmpty()) {
                                        json("""{"code":1,"team":{"start_minute":1320,"end_minute":420,"timezone":"UTC"},"personal":null,"can_edit_team":true}""")
                                    } else {
                                        json(
                                            """{"code":1,"team":{"start_minute":1320,"end_minute":420,"timezone":"UTC"},
                                                "personal":{"start_minute":1380,"end_minute":450,"timezone":"America/New_York"},"can_edit_team":true}""",
                                        )
                                    }
                                }
                                else -> json("""{"code":1}""")
                            }
                        return TeamApi.Answer(1, null, null, body)
                    }

                    override suspend fun lay(map: JsonObject) = Unit

                    override fun changed() = Unit
                }
            val yours = TeamNotifyYoursSource(this, yoursHost)
            yours.loadPersonalQuietHoursIfNeeded()
            runCurrent()
            assertEquals(1320, yours.quietHours?.team?.startMinute)
            assertNull(yours.quietHours?.personal)

            yours.savePersonalQuietHours(1380, 450, "America/New_York")
            runCurrent()
            assertEquals("/team/quiet_hours/personal", sent.last().path)
            assertEquals(1380, yours.quietHours?.personal?.startMinute)
            assertEquals("America/New_York", yours.quietHours?.personal?.timezone)

            // Clear personal quiet hours sends empty start/end
            yours.savePersonalQuietHours(null, null, null)
            runCurrent()
            assertTrue(("start_minute" to "") in sent.last().params)
            assertNull(yours.quietHours?.personal)

            // TeamRuleEditorSource blocks invalid active schedule before sending
            val ruleListing =
                NotifyListing.from(
                    json(
                        """{"code":1,"rules":[{"rule_id":7,"place":{"kind":"folder","folder_id":3,"folder_path":["Courts"]},
                            "trigger":"every","audience":"everyone","user_ids":[],"phone":true,"browser":false,"email":false,
                            "frequency":"immediately","required":false}],"limits":{},"can_set_limits":true}""",
                    ),
                )
            val ruleSent = mutableListOf<TeamRequests.Request>()
            val ruleEditor =
                TeamRuleEditorSource(
                    this,
                    object : TeamRuleEditorSource.Host {
                        override fun teamId(): Long? = 1L

                        override suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
                            ruleSent += request
                            return TeamApi.Answer(1, null, null, json("""{"code":1,"rules":[]}"""))
                        }

                        override fun refusal(answer: TeamApi.Answer): String = "refused"

                        override fun changed() = Unit

                        override fun listing(): NotifyListing? = ruleListing

                        override fun checkup(): NotifyCheckup? = null

                        override fun folders(): TeamFolderListing? = null

                        override fun ruleChangeSent() = Unit

                        override fun ruleChangeAnswered(listing: NotifyListing?) = Unit

                        override fun readRules() = Unit

                        override fun showStatus(text: Int?) = Unit

                        override fun takeFeedNotifications(map: JsonObject) = Unit

                        override fun rulesChanged() = Unit
                    },
                )
            val place = Place(folderId = 3L, title = "Courts")
            ruleEditor.saveActiveSchedule(place, TeamActiveSchedule(days = 0, startMinute = 540, endMinute = 1020, timezone = "UTC"))
            runCurrent()
            assertTrue("Invalid day bitmask must not hit the server", ruleSent.isEmpty())
            assertEquals(R.string.team_alerts_error_invalid_days, ruleEditor.refusal(place, "active_hours")?.text)

            ruleEditor.saveActiveSchedule(place, TeamActiveSchedule(days = 31, startMinute = 540, endMinute = 1020, timezone = "America/New_York"))
            runCurrent()
            assertEquals(1, ruleSent.size)
            assertEquals("/team/notifications/rule", ruleSent.single().path)
            assertTrue(("active_days" to "31") in ruleSent.single().params)
            assertTrue(("active_start_minute" to "540") in ruleSent.single().params)
            assertTrue(("active_end_minute" to "1020") in ruleSent.single().params)
            assertTrue(("active_timezone" to "America/New_York") in ruleSent.single().params)
        }
}
