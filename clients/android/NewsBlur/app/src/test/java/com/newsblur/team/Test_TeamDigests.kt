package com.newsblur.team

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_TeamDigests.kt: unit tests for Step 20 (Digests and reports) Android models, parsers,
 * validation rules, formatting helpers, request builders, Enterprise white-label gating,
 * flat-team tab visibility, and all 7 Step 20 activity log sentences.
 *
 * Ways it can fail:
 * - Non-Enterprise team slips white_label=1 into POST /team/branding or passes validation
 * - Saving accent color or sender name accidentally wipes an existing uploaded data-URI logo
 * - Executive layout omits include_ai_summary=1 in save or draft preview requests
 * - Recipient parser fails on "Name <email>" entries, duplicates, bad addresses, or >200 cap
 * - Send digest, generate briefing, or rotate publish link enables automatic retry (duplicate sends/rotations)
 * - Weekly report export URL fails to clamp days (1..90) or produces malformed URLs with trailing slash
 * - Folder publishing toggles clobber sibling surfaces or expose snippets when widget is disabled
 * - Any of the 7 Step 20 activity actions falls through to generic "changed the team"
 */
class Test_TeamDigests {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 100L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-16 12:00:00",
        )

    @Test
    fun test_brandingParsingValidationHexNormalizationAndEnterpriseWhiteLabelGating() {
        val teamBranding =
            TeamBranding.fromBody(
                json(
                    """{"code":1,"branding":{
                      "logo_url":"data:image/png;base64,iVBORw0KGgo=",
                      "accent_color":"#2f855a",
                      "sender_name":"Desk Dispatch",
                      "white_label":false,
                      "white_label_active":false,
                      "white_label_eligible":false,
                      "can_edit":true
                    }}""",
                ),
            )
        assertNotNull(teamBranding)
        assertEquals("#2F855A", teamBranding!!.accentColor)
        assertTrue(teamBranding.hasLogo)
        assertTrue(teamBranding.hasUploadedLogo)
        assertTrue(teamBranding.canEdit)
        assertFalse(TeamDigestRules.canEnableWhiteLabel(teamBranding))

        // Draft preserves uploaded data URL as null so saving accent/sender does not overwrite it.
        val unchangedDraft = teamBranding.toDraft()
        assertNull(unchangedDraft.logoUrl)
        val saveUnchanged = TeamDigestRequests.saveBranding(7L, unchangedDraft, whiteLabelEligible = false)
        assertEquals("/team/branding", saveUnchanged.path)
        assertTrue(saveUnchanged.post)
        assertFalse(saveUnchanged.params.any { it.first == "logo_url" })
        assertFalse(saveUnchanged.params.any { it.first == "clear_logo" })
        assertTrue(("accent_color" to "#2F855A") in saveUnchanged.params)
        assertTrue(("sender_name" to "Desk Dispatch") in saveUnchanged.params)
        assertTrue(("white_label" to "0") in saveUnchanged.params)

        // Hex color validation & ARGB parsing.
        assertTrue(TeamDigestRules.isValidHexColor("#3b6b46"))
        assertEquals("#3B6B46", TeamDigestRules.normalizeHexColor(" #3b6b46 "))
        assertEquals(0xFF3B6B46.toInt(), TeamDigestRules.parseHexColorArgb("#3b6b46"))
        assertFalse(TeamDigestRules.isValidHexColor("3B6B46"))
        assertFalse(TeamDigestRules.isValidHexColor("#123"))
        assertFalse(TeamDigestRules.isValidHexColor("#GGGGGG"))
        assertNull(TeamDigestRules.parseHexColorArgb("not-a-color"))

        // Logo URL validation accepts https and data:image; rejects http and javascript schemes.
        assertTrue(TeamDigestRules.isValidLogoUrl(""))
        assertTrue(TeamDigestRules.isValidLogoUrl("https://cdn.example.com/logo.png"))
        assertTrue(TeamDigestRules.isValidLogoUrl("data:image/png;base64,iVBORw0KGgo="))
        assertFalse(TeamDigestRules.isValidLogoUrl("http://cdn.example.com/logo.png"))
        assertFalse(TeamDigestRules.isValidLogoUrl("javascript:alert(1)"))
        assertFalse(TeamDigestRules.isValidLogoUrl("https:///missing-host.png"))

        // Enterprise white label gating: rejected on Team plan, allowed on Enterprise.
        val wantWhiteLabel = TeamBrandingDraft(accentColor = "#112233", senderName = "Acme Wire", whiteLabel = true)
        assertEquals(
            TeamDigestRules.ValidationError.ENTERPRISE_ONLY,
            TeamDigestRules.validateBrandingDraft(wantWhiteLabel, whiteLabelEligible = false).error,
        )
        assertTrue(TeamDigestRules.validateBrandingDraft(wantWhiteLabel, whiteLabelEligible = true).ok)

        // Even if called directly, saveBranding never sends white_label=1 when not eligible.
        val nonEntReq = TeamDigestRequests.saveBranding(7L, wantWhiteLabel, whiteLabelEligible = false)
        assertFalse(("white_label" to "1") in nonEntReq.params)

        val entReq = TeamDigestRequests.saveBranding(7L, wantWhiteLabel, whiteLabelEligible = true)
        assertTrue(("white_label" to "1") in entReq.params)

        // Clearing logo sends clear_logo=1 and omits logo_url.
        val clearReq =
            TeamDigestRequests.saveBranding(
                7L,
                TeamBrandingDraft(logoUrl = "https://cdn.example.com/old.png", clearLogo = true, accentColor = "#3B6B46"),
                whiteLabelEligible = true,
            )
        assertTrue(("clear_logo" to "1") in clearReq.params)
        assertFalse(clearReq.params.any { it.first == "logo_url" })
    }

    @Test
    fun test_digestParsingRecipientsValidationScheduleAndRequests() {
        val payload =
            TeamDigestsPayload.from(
                json(
                    """{"code":1,
                      "branding":{"logo_url":"","accent_color":"#3B6B46","sender_name":"","white_label":true,"white_label_active":true,"white_label_eligible":true,"can_edit":true},
                      "digests":[
                        {"id":12,"name":"Morning Brief","folder_id":44,"folder_title":"Policy","layout":"executive",
                         "cadence":"weekdays","send_day":0,"send_hour":8,"timezone":"America/New_York","max_stories":15,
                         "intro_note":"Top headlines for leadership.","include_ai_summary":true,"track_opens_clicks":true,
                         "enabled":true,"active_recipient_count":2,"last_sent_at":1780010000,"last_send_id":99,"send_count":4,
                         "recipients":[
                           {"id":1,"email":"exec@example.com","name":"Alex Rivera","unsubscribed":false},
                           {"id":2,"email":"ops@example.com","name":"","unsubscribed":false},
                           {"id":3,"email":"former@example.com","name":"Sam","unsubscribed":true}
                         ]}
                      ]}""",
                ),
            )
        assertNotNull(payload)
        assertEquals(1, payload!!.digests.size)
        assertTrue(TeamDigestRules.canEnableWhiteLabel(payload.branding))
        val digest = payload.digests.single()
        assertEquals(12L, digest.id)
        assertEquals(44L, digest.folderId)
        assertEquals("Policy", digest.folderTitle)
        assertEquals("executive", digest.layout)
        assertEquals(2, digest.activeRecipientCount)
        assertEquals(1, digest.unsubscribedCount)
        assertEquals("Weekdays at 08:00 (America/New_York)", TeamDigestRules.scheduleSummary(digest))
        assertEquals("Daily at 07:00 (UTC)", TeamDigestRules.scheduleSummary("daily", 0, 7, "UTC"))
        assertEquals("Weekly on Wed at 16:00 (Europe/London)", TeamDigestRules.scheduleSummary("weekly", 2, 16, "Europe/London"))

        // Recipient parsing & round-trip formatting.
        val formatted = TeamDigestRules.formatRecipientsForInput(digest.recipients)
        assertTrue(formatted.contains("Alex Rivera <exec@example.com>"))
        assertTrue(formatted.contains("ops@example.com"))
        val parsed = TeamDigestRules.parseRecipients("Alice <ALICE@Example.com>, bob@example.com; alice@example.com\n\"Carol\" <carol@example.com>")
        assertTrue(parsed.ok)
        assertEquals(3, parsed.recipients.size)
        assertEquals("alice@example.com", parsed.recipients[0].email)
        assertEquals("Alice", parsed.recipients[0].name)
        assertEquals("Carol", parsed.recipients[2].name)

        val badRecip = TeamDigestRules.parseRecipients("good@example.com, not-an-email")
        assertFalse(badRecip.ok)
        assertEquals(TeamDigestRules.ValidationError.INVALID_EMAIL, badRecip.error)

        val tooMany = (1..201).joinToString(",") { "user$it@example.com" }
        assertEquals(TeamDigestRules.ValidationError.TOO_MANY_RECIPIENTS, TeamDigestRules.parseRecipients(tooMany).error)

        // Validation rules.
        val baseDraft =
            TeamDigestDraft(
                name = "Policy Weekly",
                folderId = 44L,
                layout = "executive",
                cadence = "weekly",
                sendDay = 4,
                sendHour = 9,
                timezone = "America/New_York",
                maxStories = 20,
                introNote = "Highlights",
                includeAiSummary = false, // executive forces true on wire
                trackOpensClicks = true,
                enabled = true,
                recipientsText = "alice@example.com",
            )
        assertTrue(TeamDigestRules.validateDigestDraft(baseDraft).ok)
        assertEquals(TeamDigestRules.ValidationError.NAME_REQUIRED, TeamDigestRules.validateDigestDraft(baseDraft.copy(name = "  ")).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_LAYOUT, TeamDigestRules.validateDigestDraft(baseDraft.copy(layout = "grid")).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_CADENCE, TeamDigestRules.validateDigestDraft(baseDraft.copy(cadence = "hourly")).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_SCHEDULE, TeamDigestRules.validateDigestDraft(baseDraft.copy(sendDay = 7)).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_SCHEDULE, TeamDigestRules.validateDigestDraft(baseDraft.copy(sendHour = 24)).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_TIMEZONE, TeamDigestRules.validateDigestDraft(baseDraft.copy(timezone = "Mars/Phobos")).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_MAX_STORIES, TeamDigestRules.validateDigestDraft(baseDraft.copy(maxStories = 0)).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_MAX_STORIES, TeamDigestRules.validateDigestDraft(baseDraft.copy(maxStories = 51)).error)
        assertEquals(TeamDigestRules.ValidationError.INVALID_EMAIL, TeamDigestRules.validateDigestDraft(baseDraft.copy(recipientsText = "bad")).error)

        // Request builders: create uses retry=false, update uses retry=true, executive forces include_ai_summary=1.
        val createReq = TeamDigestRequests.saveDigest(5L, baseDraft)
        assertEquals("/team/digests/save", createReq.path)
        assertTrue(createReq.post)
        assertFalse(createReq.retry)
        assertFalse(createReq.params.any { it.first == "digest_id" })
        assertTrue(("include_ai_summary" to "1") in createReq.params)
        assertTrue(("track_opens_clicks" to "1") in createReq.params)
        assertTrue(("send_day" to "4") in createReq.params)
        assertTrue(("send_hour" to "9") in createReq.params)

        val updateReq = TeamDigestRequests.saveDigest(5L, baseDraft.copy(digestId = 12L))
        assertTrue(updateReq.retry)
        assertTrue(("digest_id" to "12") in updateReq.params)

        val previewDraftReq = TeamDigestRequests.previewDigestDraft(5L, baseDraft)
        assertEquals("/team/digests/preview", previewDraftReq.path)
        assertTrue(("include_ai_summary" to "1") in previewDraftReq.params)

        val sendReq = TeamDigestRequests.sendDigest(5L, 12L)
        assertEquals("/team/digests/send", sendReq.path)
        assertFalse("Sending a digest email must never auto-retry", sendReq.retry)
        assertTrue(("digest_id" to "12") in sendReq.params)

        val deleteReq = TeamDigestRequests.deleteDigest(5L, 12L)
        assertEquals("/team/digests/delete", deleteReq.path)
        assertTrue(("digest_id" to "12") in deleteReq.params)

        // Preview, send summary, and stats parsing + rate formatting.
        val preview =
            TeamDigestPreview.from(
                json("""{"code":1,"html":"<html>Digest</html>","plain":"Digest\n==","story_count":6,"ai_summary":"Key developments."}"""),
            )
        assertNotNull(preview)
        assertEquals(6, preview!!.storyCount)
        assertEquals("Key developments.", preview.aiSummary)

        val sendSummary =
            TeamDigestSendSummary.fromBody(
                json("""{"code":1,"send":{"id":99,"subject":"Morning Brief — Dec 16, 2026","story_count":6,"recipient_count":2,"sent_at":1780020000}}"""),
            )
        assertNotNull(sendSummary)
        assertEquals(99L, sendSummary!!.id)
        assertEquals(2, sendSummary.recipientCount)

        val stats =
            TeamDigestStats.fromBody(
                json(
                    """{"code":1,"stats":{"digest_id":12,"name":"Morning Brief","track_opens_clicks":true,
                      "sends":[{"id":99,"subject":"Issue #1","sent_at":1780020000,"story_count":6,"recipient_count":4,
                                "opens":5,"unique_opens":3,"open_rate":75.0,"clicks":3,"unique_clicks":2,"click_rate":50.0}],
                      "recipients":[
                        {"id":1,"email":"exec@example.com","name":"Alex","unsubscribed":false,"opens":3,"clicks":2},
                        {"id":2,"email":"gone@example.com","name":"","unsubscribed":true,"opens":0,"clicks":0}
                      ]}}""",
                ),
            )
        assertNotNull(stats)
        assertEquals(1, stats!!.sends.size)
        assertEquals("75%", TeamDigestRules.formatRate(stats.sends[0].openRate))
        assertEquals("62.5%", TeamDigestRules.formatRate(62.5))
        assertEquals("0%", TeamDigestRules.formatRate(0.0))
        assertEquals("0%", TeamDigestRules.formatRate(Double.NaN))
        assertEquals("50%", TeamDigestRules.formatCountRate(2, 4))
        assertEquals("0%", TeamDigestRules.formatCountRate(1, 0))
        assertTrue(stats.recipients[1].unsubscribed)
    }

    @Test
    fun test_briefingParsingValidationAndRequestBuilders() {
        val payload =
            TeamBriefingPayload.from(
                json(
                    """{"code":1,
                      "settings":{"enabled":true,"folder_ids":[10,20],"hour":7,"timezone":"America/Los_Angeles","email_teammates":true,"can_edit":true},
                      "latest":{"id":55,"date":"2026-12-16","title":"Harbor Dispatch Daily Briefing — Dec 16, 2026",
                        "summary_html":"<p>Overview</p><h3>Courts</h3><ul><li>Story A</li></ul>",
                        "story_count":9,"folder_ids":[10,20],"model":"claude-haiku-4-5","created_at":1780030000,
                        "sections":[{"folder_id":10,"folder_title":"Courts","stories":[
                          {"story_hash":"1:abc","feed_id":1,"feed_title":"City Wire","title":"Story A","permalink":"https://example.com/a","excerpt":"Summary","published_at":1780025000}
                        ]}]},
                      "briefings":[{"id":55,"date":"2026-12-16","title":"Harbor Dispatch Daily Briefing — Dec 16, 2026",
                        "summary_html":"<p>Overview</p>","story_count":9,"folder_ids":[10,20],"model":"claude-haiku-4-5","created_at":1780030000,"sections":[]}]}""",
                ),
            )
        assertNotNull(payload)
        assertTrue(payload!!.settings.enabled)
        assertEquals(listOf(10L, 20L), payload.settings.folderIds)
        assertEquals(7, payload.settings.hour)
        assertTrue(payload.settings.emailTeammates)
        assertEquals("Daily at 07:00 (America/Los_Angeles)", TeamDigestRules.briefingScheduleSummary(payload.settings))
        assertEquals(55L, payload.latest?.id)
        assertEquals(1, payload.latest?.sections?.size)
        assertEquals("Story A", payload.latest?.sections?.first()?.stories?.first()?.title)

        // Validation
        assertTrue(TeamDigestRules.validateBriefingSettings(payload.settings).ok)
        assertEquals(
            TeamDigestRules.ValidationError.INVALID_SCHEDULE,
            TeamDigestRules.validateBriefingSettings(payload.settings.copy(hour = 24)).error,
        )
        assertEquals(
            TeamDigestRules.ValidationError.INVALID_TIMEZONE,
            TeamDigestRules.validateBriefingSettings(payload.settings.copy(timezone = "Invalid/Zone")).error,
        )

        // Requests: folder_ids[] repeated when set, omitted when empty (all folders); generate is retry=false.
        val scopedReq = TeamDigestRequests.saveBriefingSettings(3L, payload.settings)
        assertEquals("/team/briefing/settings", scopedReq.path)
        assertTrue(("folder_ids[]" to "10") in scopedReq.params)
        assertTrue(("folder_ids[]" to "20") in scopedReq.params)
        assertTrue(("email_teammates" to "1") in scopedReq.params)

        val allFoldersReq = TeamDigestRequests.saveBriefingSettings(3L, payload.settings.copy(folderIds = emptyList()))
        assertFalse(allFoldersReq.params.any { it.first == "folder_ids[]" })

        val genReq = TeamDigestRequests.generateBriefing(3L, sendEmail = true)
        assertEquals("/team/briefing/generate", genReq.path)
        assertFalse(genReq.retry)
        assertTrue(("send_email" to "1") in genReq.params)
    }

    @Test
    fun test_weeklyReportParsingAndExportUrlBuilder() {
        val report =
            TeamWeeklyReport.fromBody(
                json(
                    """{"code":1,"report":{
                      "team_name":"Harbor Dispatch","period_start":"2026-12-09","period_end":"2026-12-16","days":7,
                      "branding":{"white_label":true,"show_newsblur_branding":false,"accent_color":"#2B6CB0","logo_url":""},
                      "summary":{"folders":3,"feeds":18,"teammates":5,"stories_received":120,"stories_read":84,
                                 "read_pct":70.0,"broken_feed_alerts":1,"digests_sent":2,"digest_opens":14,"digest_clicks":6},
                      "folders":[{"folder_id":10,"title":"Courts","feed_count":6,"stories_received":40,"stories_read":32,"read_pct":80.0,"read_mode":"shared"}],
                      "top_feeds":[{"feed_id":900,"title":"City Wire","stories":28}],
                      "teammates":[{"user_id":23,"username":"maya","actions":15,"claims":4,"comments":6,"saves":5}]
                    }}""",
                ),
            )
        assertNotNull(report)
        assertEquals("Harbor Dispatch", report!!.teamName)
        assertTrue(report.branding.whiteLabel)
        assertFalse(report.branding.showNewsblurBranding)
        assertEquals(120, report.summary.storiesReceived)
        assertEquals(84, report.summary.storiesRead)
        assertEquals(70.0, report.summary.readPct, 0.01)
        assertEquals(1, report.folders.size)
        assertEquals("Courts", report.folders[0].title)
        assertEquals("City Wire", report.topFeeds[0].title)
        assertEquals("maya", report.teammates[0].username)

        // Export paths, full URLs, clamping, and filenames for PDF, Excel, and CSV.
        assertEquals(
            "https://newsblur.com/team/reports/weekly/export?team_id=8&format=pdf&days=7",
            TeamDigestRules.weeklyReportExportUrl("https://newsblur.com/", 8L, TeamReportExportFormat.PDF, 7),
        )
        assertEquals(
            "https://newsblur.com/team/reports/weekly/export?team_id=8&format=xlsx&days=30",
            TeamDigestRules.weeklyReportExportUrl("https://newsblur.com", 8L, TeamReportExportFormat.XLSX, 30),
        )
        assertEquals(
            "/team/reports/weekly/export?team_id=8&format=csv&days=90",
            TeamDigestRules.weeklyReportExportPath(8L, TeamReportExportFormat.CSV, 365),
        )
        assertEquals(
            "/team/reports/weekly/export?team_id=8&format=pdf&days=1",
            TeamDigestRules.weeklyReportExportPath(8L, TeamReportExportFormat.PDF, 0),
        )
        assertEquals(
            "harbor-dispatch-report-2026-12-16.xlsx",
            TeamDigestRules.weeklyReportFilename("Harbor Dispatch!", "2026-12-16", TeamReportExportFormat.XLSX),
        )

        val reportReq = TeamDigestRequests.getWeeklyReport(8L, 14)
        assertEquals("/team/reports/weekly", reportReq.path)
        assertFalse(reportReq.post)
        assertTrue(("days" to "14") in reportReq.params)
    }

    @Test
    fun test_folderPublishingIndependentTogglesSnippetsRotateAndFlatTeamVisibility() {
        val publishes =
            TeamFolderPublish.listFrom(
                json(
                    """{"code":1,"publishes":[
                      {"folder_id":10,"folder_title":"Courts",
                       "public_page_enabled":true,"public_page_url":"https://newsblur.com/team/public/tok_page",
                       "public_page_slug":"courts-wire","public_page_title":"Courts Watch","public_page_description":"Daily filings",
                       "feed_enabled":true,"rss_url":"https://newsblur.com/team/feed/tok_feed/rss","json_url":"https://newsblur.com/team/feed/tok_feed/json",
                       "widget_enabled":false,"widget_url":null,"widget_theme":"dark","widget_max_stories":12,"widget_show_summaries":false,
                       "iframe_snippet":null,"script_snippet":null},
                      {"folder_id":11,"folder_title":"Transit",
                       "public_page_enabled":false,"feed_enabled":false,"widget_enabled":true,
                       "widget_url":"https://newsblur.com/team/widget/tok_w","widget_theme":"auto","widget_max_stories":10,"widget_show_summaries":true}
                    ]}""",
                ),
            )
        assertEquals(2, publishes.size)
        val courts = publishes[0]
        assertEquals(2, TeamDigestRules.activeSurfaceCount(courts))
        assertTrue(courts.publicPageEnabled)
        assertTrue(courts.feedEnabled)
        assertFalse(courts.widgetEnabled)
        assertNull("Disabled widget must never emit iframe snippet", TeamDigestRules.iframeSnippet(courts))
        assertNull("Disabled widget must never emit script snippet", TeamDigestRules.scriptSnippet(courts))

        // Enabled widget with URL synthesizes iframe & script snippets even if server omitted prebuilt strings.
        val transit = publishes[1]
        assertEquals(1, TeamDigestRules.activeSurfaceCount(transit))
        val iframe = TeamDigestRules.iframeSnippet(transit)
        val script = TeamDigestRules.scriptSnippet(transit)
        assertNotNull(iframe)
        assertNotNull(script)
        assertTrue(iframe!!.contains("""src="https://newsblur.com/team/widget/tok_w""""))
        assertTrue(script!!.contains("""src="https://newsblur.com/team/widget/tok_w/embed.js""""))

        // Toggling one surface preserves sibling surface flags cleanly.
        val toggleFeedOff = courts.toDraft().copy(feedEnabled = false)
        assertTrue(TeamDigestRules.validateFolderPublish(toggleFeedOff).ok)
        val saveReq = TeamDigestRequests.saveFolderPublish(9L, toggleFeedOff)
        assertEquals("/team/folders/publish", saveReq.path)
        assertTrue(("folder_id" to "10") in saveReq.params)
        assertTrue(("public_page_enabled" to "1") in saveReq.params)
        assertTrue(("feed_enabled" to "0") in saveReq.params)
        assertTrue(("widget_enabled" to "0") in saveReq.params)
        assertTrue(("widget_theme" to "dark") in saveReq.params)
        assertTrue(("widget_max_stories" to "12") in saveReq.params)
        assertTrue(("widget_show_summaries" to "0") in saveReq.params)

        // Validation catches bad theme, out-of-range stories, and bad slug.
        assertEquals(
            TeamDigestRules.ValidationError.INVALID_PUBLISH,
            TeamDigestRules.validateFolderPublish(toggleFeedOff.copy(widgetTheme = "sepia")).error,
        )
        assertEquals(
            TeamDigestRules.ValidationError.INVALID_PUBLISH,
            TeamDigestRules.validateFolderPublish(toggleFeedOff.copy(widgetMaxStories = 51)).error,
        )
        assertEquals(
            TeamDigestRules.ValidationError.INVALID_PUBLISH,
            TeamDigestRules.validateFolderPublish(toggleFeedOff.copy(publicPageSlug = "BAD SLUG!")).error,
        )

        // Rotate link uses retry=false for all 3 surfaces.
        for (surface in TeamPublishSurface.entries) {
            val rotReq = TeamDigestRequests.rotateFolderPublish(9L, 10L, surface)
            assertEquals("/team/folders/publish/rotate", rotReq.path)
            assertFalse("Rotating token must never auto-retry", rotReq.retry)
            assertTrue(("surface" to surface.wireValue) in rotReq.params)
        }

        // Flat-team principle: Digests & reports tab is visible to owner, manager, and member alike.
        for (role in listOf("owner", "manager", "member")) {
            assertTrue("DIGESTS tab must be visible to $role", TeamDialogRules.tabShown("DIGESTS", TeamPayload(role = role)))
        }
    }

    @Test
    fun test_allSevenStep20ActivitySentencesRenderInWebWords() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        assertEquals(
            "maya updated the team branding",
            say(TeamActivityText.sentence(activityEntry("branding_changed", """{"white_label":false}"""), members, "member")),
        )
        assertEquals(
            "maya updated the team branding with White Label",
            say(TeamActivityText.sentence(activityEntry("branding_changed", """{"white_label":true}"""), members, "member")),
        )
        assertEquals(
            "maya created the digest Morning Brief",
            say(TeamActivityText.sentence(activityEntry("digest_created", """{"digest_id":1,"name":"Morning Brief"}"""), members, "member")),
        )
        assertEquals(
            "maya created the digest Untitled",
            say(TeamActivityText.sentence(activityEntry("digest_created", """{}"""), members, "member")),
        )
        assertEquals(
            "maya updated the digest Morning Brief",
            say(TeamActivityText.sentence(activityEntry("digest_changed", """{"digest_id":1,"name":"Morning Brief"}"""), members, "member")),
        )
        assertEquals(
            "maya removed the digest Morning Brief",
            say(TeamActivityText.sentence(activityEntry("digest_deleted", """{"digest_id":1,"name":"Morning Brief"}"""), members, "member")),
        )
        assertEquals(
            "maya sent the digest Morning Brief",
            say(TeamActivityText.sentence(activityEntry("digest_sent", """{"digest_id":1,"name":"Morning Brief","recipient_count":4}"""), members, "member")),
        )
        assertEquals(
            "maya updated the daily team briefing settings",
            say(TeamActivityText.sentence(activityEntry("briefing_settings_changed", """{"enabled":true,"folder_count":2}"""), members, "member")),
        )
        assertEquals(
            "maya turned off the daily team briefing",
            say(TeamActivityText.sentence(activityEntry("briefing_settings_changed", """{"enabled":false,"folder_count":0}"""), members, "member")),
        )
        assertEquals(
            "maya updated publishing settings for Courts",
            say(TeamActivityText.sentence(activityEntry("folder_publish_changed", """{"folder_id":10,"folder_title":"Courts"}"""), members, "member")),
        )
        assertEquals(
            "maya updated publishing settings for a folder",
            say(TeamActivityText.sentence(activityEntry("folder_publish_changed", """{}"""), members, "member")),
        )
    }
}
