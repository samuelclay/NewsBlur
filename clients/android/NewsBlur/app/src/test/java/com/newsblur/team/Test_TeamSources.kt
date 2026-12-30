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
 * Test_TeamSources.kt: unit tests for Step 21 (Sources, Section 15) Android models, parsers,
 * source classification & normalization rules, watcher & CSS/URL validation, Google Alerts & OPML
 * import/export helpers, starter folders & folder suggestions, transcript search & timestamp
 * formatting, flat-team tab visibility, and all 15 Step 21 activity log sentences.
 *
 * Ways it can fail:
 * - Reddit/YouTube/podcast URLs misclassified or normalized wrong compared to apps/team/media_sources.py
 * - Private/loopback/internal URLs pass client validation or preview normalization
 * - Invalid CSS selectors or unsupported watcher intervals slip past validatePageWatcher
 * - Rotating a newsletter address, checking a watcher, creating a suggestion/watcher, or importing
 *   enables automatic retry (causing duplicate mutations or double token rotation)
 * - Google Alerts counter misses OPML XML entries, duplicates, or XXE DOCTYPE payloads
 * - OPML export URL/filename breaks on trailing slashes, folder scoping, or punctuation
 * - newsletter_address_changed treats omitted enabled as turned off instead of updated
 * - Any of the 15 Step 21 activity actions falls through to generic "changed the team"
 */
class Test_TeamSources {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 200L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-17 06:00:00",
        )

    @Test
    fun test_sourceClassificationNormalizationAndUnsafeUrlRejection() {
        // Reddit shorthand and full URLs normalize to .rss.
        val shortReddit = TeamSourceRules.classifyAndNormalizePreview("r/netsec")
        assertNotNull(shortReddit)
        assertEquals("https://www.reddit.com/r/netsec/.rss", shortReddit!!.normalizedUrl)
        assertEquals(TeamSourceRules.KIND_REDDIT, shortReddit.sourceKind)
        assertEquals("r/netsec", shortReddit.defaultTitle)

        val fullReddit = TeamSourceRules.classifyAndNormalizePreview("https://old.reddit.com/r/MachineLearning/top")
        assertNotNull(fullReddit)
        assertEquals("https://www.reddit.com/r/MachineLearning/.rss", fullReddit!!.normalizedUrl)
        assertEquals(TeamSourceRules.KIND_REDDIT, fullReddit.sourceKind)

        // YouTube channel, playlist, and @handle.
        val ytChannel = TeamSourceRules.classifyAndNormalizePreview("https://www.youtube.com/channel/UC_x5XG1OV2P6uZZ5FSM9Ttw")
        assertNotNull(ytChannel)
        assertEquals(
            "https://www.youtube.com/feeds/videos.xml?channel_id=UC_x5XG1OV2P6uZZ5FSM9Ttw",
            ytChannel!!.normalizedUrl,
        )
        assertEquals(TeamSourceRules.KIND_YOUTUBE, ytChannel.sourceKind)

        val ytPlaylist = TeamSourceRules.classifyAndNormalizePreview("https://www.youtube.com/playlist?list=PL1234567890abcd")
        assertNotNull(ytPlaylist)
        assertEquals(
            "https://www.youtube.com/feeds/videos.xml?playlist_id=PL1234567890abcd",
            ytPlaylist!!.normalizedUrl,
        )
        assertEquals(TeamSourceRules.KIND_YOUTUBE, ytPlaylist.sourceKind)

        val ytHandle = TeamSourceRules.classifyAndNormalizePreview("youtube.com/@veritasium")
        assertNotNull(ytHandle)
        assertEquals("https://www.youtube.com/@veritasium", ytHandle!!.normalizedUrl)
        assertEquals(TeamSourceRules.KIND_YOUTUBE, ytHandle.sourceKind)
        assertEquals("@veritasium", ytHandle.defaultTitle)

        // Podcast detection via Apple Podcasts and hosting domains.
        val applePod = TeamSourceRules.classifyAndNormalizePreview("https://podcasts.apple.com/us/podcast/acquired/id1050462261")
        assertNotNull(applePod)
        assertEquals(TeamSourceRules.KIND_PODCAST, applePod!!.sourceKind)
        assertEquals("Podcast #1050462261", applePod.defaultTitle)

        assertEquals(TeamSourceRules.KIND_PODCAST, TeamSourceRules.detectSourceKind("https://feeds.transistor.fm/my-show"))
        assertEquals(TeamSourceRules.KIND_PODCAST, TeamSourceRules.detectSourceKind("https://example.com/feed.xml", "Security Podcast"))
        assertEquals(TeamSourceRules.KIND_NEWSLETTER, TeamSourceRules.detectSourceKind("newsletter:team:4:abc"))
        assertEquals(TeamSourceRules.KIND_WEBFEED, TeamSourceRules.detectSourceKind("webfeed:https://example.com"))
        assertEquals(TeamSourceRules.KIND_PAGE_WATCHER, TeamSourceRules.detectSourceKind("pagewatch://team/4/9"))
        assertEquals(TeamSourceRules.KIND_RSS, TeamSourceRules.detectSourceKind("https://krebsonsecurity.com/feed/"))

        // Validation accepts public sites and Reddit shorthand; rejects blank, bad schemes, and internal addresses.
        assertTrue(TeamSourceRules.validateSourceUrl("r/netsec").ok)
        assertTrue(TeamSourceRules.validateSourceUrl("https://krebsonsecurity.com/feed/").ok)
        assertTrue(TeamSourceRules.validateSourceUrl("arstechnica.com").ok)
        assertEquals(TeamSourceRules.ValidationError.URL_REQUIRED, TeamSourceRules.validateSourceUrl("   ").error)
        assertEquals(TeamSourceRules.ValidationError.INVALID_URL, TeamSourceRules.validateSourceUrl("javascript:alert(1)").error)
        assertEquals(TeamSourceRules.ValidationError.INVALID_URL, TeamSourceRules.validateSourceUrl("file:///etc/passwd").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://localhost:8000/feed").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://127.0.0.1/rss").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://10.0.0.1/rss").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://192.168.1.5/rss").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://169.254.169.254/latest").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("http://172.20.1.4/rss").error)
        assertEquals(TeamSourceRules.ValidationError.UNSAFE_URL, TeamSourceRules.validateSourceUrl("https://metadata.internal/feed").error)
        assertNull(TeamSourceRules.classifyAndNormalizePreview("http://127.0.0.1/rss"))
    }

    @Test
    fun test_librarySuggestionsPayloadsRequestsAndFlatTeamVisibility() {
        val payload =
            TeamLibraryPayload.from(
                json(
                    """{"code":1,
                      "library":{
                        "can_edit":true,
                        "categories":["Policy","Security"],
                        "items":[
                          {"entry_id":null,"feed_id":501,"feed_address":"https://krebsonsecurity.com/feed/",
                           "feed_link":"https://krebsonsecurity.com/","title":"Krebs on Security",
                           "description":"","category":"","source_kind":"rss",
                           "in_team_folders":[{"folder_id":10,"title":"Security"}],
                           "submitted_by":null,"can_remove":false},
                          {"entry_id":77,"feed_id":null,"feed_address":"https://www.reddit.com/r/netsec/.rss",
                           "feed_link":"","title":"r/netsec","description":"Infosec community",
                           "category":"Security","source_kind":"reddit","in_team_folders":[],
                           "submitted_by":"maya","can_remove":true}
                        ]
                      },
                      "suggestions":[
                        {"id":31,"url":"https://www.404media.co/rss/","title":"404 Media",
                         "note":"Great investigative reporting","status":"pending",
                         "folder_id":10,"folder_title":"Security","feed_id":null,"source_kind":"rss",
                         "suggested_by":"devon","resolved_by":null,"created_at":1780010000,"resolved_at":null},
                        {"id":32,"url":"https://www.sec.gov/news/pressreleases.rss","title":"SEC Press Releases",
                         "note":"","status":"approved","folder_id":12,"folder_title":"Policy","feed_id":602,
                         "source_kind":"rss","suggested_by":"priya","resolved_by":"maya",
                         "created_at":1780005000,"resolved_at":1780009000}
                      ]}""",
                ),
            )
        assertNotNull(payload)
        assertTrue(payload!!.library.canEdit)
        assertEquals(listOf("Policy", "Security"), payload.library.categories)
        assertEquals(2, payload.library.items.size)
        assertFalse(payload.library.items[0].canRemove)
        assertEquals("Security", payload.library.items[0].inTeamFolders.single().title)
        assertTrue(payload.library.items[1].canRemove)
        assertEquals(77L, payload.library.items[1].entryId)
        assertEquals("maya", payload.library.items[1].submittedBy)

        assertEquals(2, payload.suggestions.size)
        assertTrue(payload.suggestions[0].isPending)
        assertEquals("devon", payload.suggestions[0].suggestedBy)
        assertTrue(payload.suggestions[1].isApproved)
        assertEquals("maya", payload.suggestions[1].resolvedBy)

        // Request builders.
        val getReq = TeamSourceRequests.getLibrary(4L, query = "sec", category = "Security", status = "pending")
        assertEquals("/team/library", getReq.path)
        assertFalse(getReq.post)
        assertTrue(("q" to "sec") in getReq.params)
        assertTrue(("category" to "Security") in getReq.params)
        assertTrue(("status" to "pending") in getReq.params)

        val submitReq = TeamSourceRequests.submitToLibrary(4L, "r/netsec", title = "NetSec", description = "Alerts", category = "Security")
        assertEquals("/team/library/submit", submitReq.path)
        assertTrue(submitReq.post)
        assertTrue(("url" to "r/netsec") in submitReq.params)
        assertTrue(("category" to "Security") in submitReq.params)

        val removeReq = TeamSourceRequests.removeFromLibrary(4L, 77L)
        assertEquals("/team/library/remove", removeReq.path)
        assertTrue(("entry_id" to "77") in removeReq.params)

        val addToFolderReq = TeamSourceRequests.addLibrarySiteToFolder(4L, folderId = 10L, feedId = 501L, entryId = 77L)
        assertEquals("/team/library/add_to_folder", addToFolderReq.path)
        assertTrue(("folder_id" to "10") in addToFolderReq.params)
        assertTrue(("feed_id" to "501") in addToFolderReq.params)
        assertTrue(("entry_id" to "77") in addToFolderReq.params)

        val createSuggReq = TeamSourceRequests.createSuggestion(4L, "https://404media.co/rss/", folderId = 10L, title = "404 Media", note = "Check this")
        assertEquals("/team/suggestions/create", createSuggReq.path)
        assertFalse("Creating a suggestion must never auto-retry", createSuggReq.retry)
        assertTrue(("note" to "Check this") in createSuggReq.params)

        val approveReq = TeamSourceRequests.resolveSuggestion(4L, 31L, TeamSourceRules.DECISION_APPROVE, folderId = 10L)
        assertEquals("/team/suggestions/resolve", approveReq.path)
        assertTrue(("suggestion_id" to "31") in approveReq.params)
        assertTrue(("decision" to "approve") in approveReq.params)
        assertTrue(("folder_id" to "10") in approveReq.params)

        val dismissReq = TeamSourceRequests.resolveSuggestion(4L, 31L, TeamSourceRules.DECISION_DISMISS)
        assertTrue(("decision" to "dismiss") in dismissReq.params)
        assertFalse(dismissReq.params.any { it.first == "folder_id" })

        // Flat-team principle: SOURCES tab is visible to owner, manager, and member alike.
        for (role in listOf("owner", "manager", "member")) {
            assertTrue("SOURCES tab must be visible to $role", TeamDialogRules.tabShown("SOURCES", TeamPayload(role = role)))
        }
    }

    @Test
    fun test_newsletterAddressesParsingAndRequestBuilders() {
        val addresses =
            TeamNewsletterAddress.listFrom(
                json(
                    """{"code":1,"addresses":[
                      {"id":1,"is_default":true,"folder_id":null,"default_folder_id":10,"target_folder_id":10,
                       "target_folder_title":"Policy","email":"team-harbor+tok1234567890ab@newsletters.newsblur.com",
                       "label":"Harbor Newsletters","enabled":true,"received_count":14,"last_received_at":1780020000},
                      {"id":2,"is_default":false,"folder_id":11,"default_folder_id":null,"target_folder_id":11,
                       "target_folder_title":"Security","email":"team-harbor+tok9876543210cd@newsletters.newsblur.com",
                       "label":"Security Bulletins","enabled":false,"received_count":0,"last_received_at":null}
                    ]}""",
                ),
            )
        assertEquals(2, addresses.size)
        assertTrue(addresses[0].isDefault)
        assertEquals(10L, addresses[0].defaultFolderId)
        assertEquals(14, addresses[0].receivedCount)
        assertFalse(addresses[1].isDefault)
        assertEquals(11L, addresses[1].folderId)
        assertFalse(addresses[1].enabled)

        val listReq = TeamSourceRequests.listNewsletters(5L)
        assertEquals("/team/newsletters", listReq.path)
        assertFalse(listReq.post)

        val saveDefaultReq = TeamSourceRequests.saveNewsletter(5L, defaultFolderId = 10L, label = "Main Inbox", enabled = true)
        assertEquals("/team/newsletters/save", saveDefaultReq.path)
        assertTrue(("default_folder_id" to "10") in saveDefaultReq.params)
        assertTrue(("label" to "Main Inbox") in saveDefaultReq.params)
        assertTrue(("enabled" to "1") in saveDefaultReq.params)
        assertFalse(saveDefaultReq.params.any { it.first == "folder_id" })

        val saveFolderReq = TeamSourceRequests.saveNewsletter(5L, folderId = 11L, label = "Sec Inbox", enabled = false)
        assertTrue(("folder_id" to "11") in saveFolderReq.params)
        assertTrue(("enabled" to "0") in saveFolderReq.params)
        assertFalse(saveFolderReq.params.any { it.first == "default_folder_id" })

        val rotateReq = TeamSourceRequests.rotateNewsletter(5L, 1L)
        assertEquals("/team/newsletters/rotate", rotateReq.path)
        assertFalse("Rotating newsletter token must never auto-retry", rotateReq.retry)
        assertTrue(("address_id" to "1") in rotateReq.params)

        val deleteReq = TeamSourceRequests.deleteNewsletter(5L, 2L)
        assertEquals("/team/newsletters/delete", deleteReq.path)
        assertTrue(("address_id" to "2") in deleteReq.params)
    }

    @Test
    fun test_pageWatchersWebFeedsValidationAndRequests() {
        val payload =
            TeamWatchersPayload.from(
                json(
                    """{"code":1,
                      "watchers":[
                        {"id":8,"name":"Competitor Pricing","url":"https://acme.example.com/pricing",
                         "css_selector":"main > .pricing-table","folder_id":10,"folder_title":"Competitors",
                         "feed_id":901,"check_interval_minutes":360,"min_change_chars":25,"enabled":true,
                         "has_baseline":true,"change_count":3,"last_checked_at":1780021000,
                         "last_changed_at":1780020500,"last_error":""}
                      ],
                      "webfeeds":[
                        {"feed_id":950,"title":"Agency Releases","url":"https://agency.example.gov/press",
                         "feed_address":"webfeed:https://agency.example.gov/press","mark_unread_on_change":true,
                         "staleness_days":14,"folders":[{"folder_id":10,"title":"Policy"}]}
                      ]}""",
                ),
            )
        assertNotNull(payload)
        val watcher = payload!!.watchers.single()
        assertEquals("Competitor Pricing", watcher.name)
        assertEquals("main > .pricing-table", watcher.cssSelector)
        assertEquals(360, watcher.checkIntervalMinutes)
        assertEquals(3, watcher.changeCount)
        assertTrue(watcher.hasBaseline)

        val wf = payload.webfeeds.single()
        assertEquals(950L, wf.feedId)
        assertTrue(wf.markUnreadOnChange)
        assertEquals(14, wf.stalenessDays)
        assertEquals("Policy", wf.folders.single().title)

        // CSS selector and watcher validation rules.
        assertTrue(TeamSourceRules.isValidCssSelector(""))
        assertTrue(TeamSourceRules.isValidCssSelector("main > section.pricing, #changelog"))
        assertTrue(TeamSourceRules.isValidCssSelector("""a[href^="https://example.com"]"""))
        assertTrue(TeamSourceRules.isValidCssSelector("table tr:nth-child(2)"))
        assertFalse(TeamSourceRules.isValidCssSelector("div[unclosed"))
        assertFalse(TeamSourceRules.isValidCssSelector("div { color: red }"))
        assertFalse(TeamSourceRules.isValidCssSelector("main >"))
        assertFalse(TeamSourceRules.isValidCssSelector("> main"))
        assertFalse(TeamSourceRules.isValidCssSelector("div,,span"))
        assertFalse(TeamSourceRules.isValidCssSelector("."))

        val validDraft = watcher.toDraft()
        assertTrue(TeamSourceRules.validatePageWatcher(validDraft).ok)
        assertEquals(
            TeamSourceRules.ValidationError.WATCHER_NAME_REQUIRED,
            TeamSourceRules.validatePageWatcher(validDraft.copy(name = "  ")).error,
        )
        assertEquals(
            TeamSourceRules.ValidationError.UNSAFE_URL,
            TeamSourceRules.validatePageWatcher(validDraft.copy(url = "http://127.0.0.1/pricing")).error,
        )
        assertEquals(
            TeamSourceRules.ValidationError.INVALID_CSS_SELECTOR,
            TeamSourceRules.validatePageWatcher(validDraft.copy(cssSelector = "div[bad")).error,
        )
        assertEquals(
            TeamSourceRules.ValidationError.INVALID_WATCHER_INTERVAL,
            TeamSourceRules.validatePageWatcher(validDraft.copy(checkIntervalMinutes = 120)).error,
        )
        assertEquals(
            TeamSourceRules.ValidationError.INVALID_MIN_CHANGE_CHARS,
            TeamSourceRules.validatePageWatcher(validDraft.copy(minChangeChars = 5001)).error,
        )
        for (allowed in listOf(60, 360, 1440, 10080)) {
            assertTrue(TeamSourceRules.validatePageWatcher(validDraft.copy(checkIntervalMinutes = allowed)).ok)
        }

        // Request builders: create is retry=false, edit is retry=true, manual check is retry=false.
        val createReq = TeamSourceRequests.saveWatcher(6L, validDraft.copy(watcherId = null))
        assertEquals("/team/watchers/save", createReq.path)
        assertFalse(createReq.retry)
        assertFalse(createReq.params.any { it.first == "watcher_id" })

        val editReq = TeamSourceRequests.saveWatcher(6L, validDraft)
        assertTrue(editReq.retry)
        assertTrue(("watcher_id" to "8") in editReq.params)
        assertTrue(("check_interval_minutes" to "360") in editReq.params)

        val checkReq = TeamSourceRequests.checkWatcher(6L, 8L)
        assertEquals("/team/watchers/check", checkReq.path)
        assertFalse(checkReq.retry)

        val checkResult =
            TeamPageWatcherCheckResult.fromBody(
                json("""{"code":1,"result":{"checked":true,"changed":true,"baseline_set":false,"story_hash":"901:abc","error":""}}"""),
            )
        assertNotNull(checkResult)
        assertTrue(checkResult!!.checked)
        assertTrue(checkResult.changed)
        assertEquals("901:abc", checkResult.storyHash)

        val shareWfReq = TeamSourceRequests.shareWebFeed(6L, 950L, folderId = 12L)
        assertEquals("/team/webfeeds/share", shareWfReq.path)
        assertTrue(("feed_id" to "950") in shareWfReq.params)
        assertTrue(("folder_id" to "12") in shareWfReq.params)
    }

    @Test
    fun test_googleAlertsCounterOpmlValidationExportUrlAndImports() {
        val mixedText =
            """
            Competitor: https://www.google.com/alerts/feeds/11111/22222
            https://google.co.uk/alerts/feeds/33333/44444
            https://www.google.com/alerts/feeds/11111/22222
            https://example.com/not-a-google-alert.xml
            """.trimIndent()
        val summary = TeamSourceRules.countGoogleAlertsInput(mixedText)
        assertFalse(summary.isOpml)
        assertEquals(2, summary.validCount)
        assertEquals(1, summary.invalidCount)

        val opmlAlerts =
            """
            <opml version="2.0"><body>
              <outline xmlUrl="https://www.google.com/alerts/feeds/111/222" text="A" />
              <outline xmlUrl="https://www.google.com/alerts/feeds/333/444" text="B" />
            </body></opml>
            """.trimIndent()
        val opmlSummary = TeamSourceRules.countGoogleAlertsInput(opmlAlerts)
        assertTrue(opmlSummary.isOpml)
        assertEquals(2, opmlSummary.validCount)
        assertEquals(0, opmlSummary.invalidCount)

        // XXE DOCTYPE/ENTITY rejected in both Google Alerts OPML and OPML import validator.
        val xxeOpml = """<!DOCTYPE opml [<!ENTITY xxe "bad">]><opml><body><outline xmlUrl="https://www.google.com/alerts/feeds/1/2"/></body></opml>"""
        assertEquals(0, TeamSourceRules.countGoogleAlertsInput(xxeOpml).validCount)
        assertEquals(TeamSourceRules.ValidationError.INVALID_OPML, TeamSourceRules.validateOpmlInput(xxeOpml).error)
        assertEquals(TeamSourceRules.ValidationError.OPML_REQUIRED, TeamSourceRules.validateOpmlInput("   ").error)
        assertEquals(TeamSourceRules.ValidationError.INVALID_OPML, TeamSourceRules.validateOpmlInput("<html></html>").error)
        assertTrue(TeamSourceRules.validateOpmlInput(opmlAlerts).ok)

        // OPML export URL and filename builder.
        assertEquals(
            "https://newsblur.com/team/opml/export?team_id=9",
            TeamSourceRules.opmlExportUrl("https://newsblur.com/", 9L, null),
        )
        assertEquals(
            "https://newsblur.com/team/opml/export?team_id=9&folder_id=42",
            TeamSourceRules.opmlExportUrl("https://newsblur.com", 9L, 42L),
        )
        assertEquals("harbor-dispatch-team-feeds.opml", TeamSourceRules.opmlExportFilename("Harbor Dispatch!"))
        assertEquals("security-policy-team-feeds.opml", TeamSourceRules.opmlExportFilename("Harbor Dispatch", "Security & Policy"))

        // Import request builders & result parsing.
        val alertsReq = TeamSourceRequests.importGoogleAlerts(9L, 42L, mixedText)
        assertEquals("/team/imports/google_alerts", alertsReq.path)
        assertFalse(alertsReq.retry)
        assertTrue(("folder_id" to "42") in alertsReq.params)

        val opmlReq = TeamSourceRequests.importOpml(9L, 42L, opmlAlerts)
        assertEquals("/team/opml/import", opmlReq.path)
        assertFalse(opmlReq.retry)
        assertTrue(opmlReq.params.any { it.first == "opml_xml" })

        val alertsRes =
            TeamGoogleAlertsImportResult.fromBody(
                json("""{"code":1,"result":{"added_count":2,"existing_count":1,"invalid_count":1,"invalid":["https://example.com"],"folder_id":42}}"""),
            )
        assertEquals(2, alertsRes?.addedCount)
        assertEquals(1, alertsRes?.existingCount)

        val opmlRes =
            TeamOpmlImportResult.fromBody(
                json("""{"code":1,"result":{"folders_created":2,"feeds_added":8,"feeds_existing":1,"errors":0,"folder_id":42}}"""),
            )
        assertEquals(2, opmlRes?.foldersCreated)
        assertEquals(8, opmlRes?.feedsAdded)
    }

    @Test
    fun test_starterFoldersFolderSuggestionsAndInstallRequests() {
        val packs =
            TeamStarterPack.listFrom(
                json(
                    """{"code":1,"packs":[
                      {"slug":"security_advisories","title":"Security Advisories",
                       "description":"Vulnerability alerts","category":"Security","site_count":2,
                       "sites":[
                         {"title":"CISA","url":"https://www.cisa.gov/cybersecurity-advisories/all.xml","description":"CISA","source_kind":"rss"},
                         {"title":"r/netsec","url":"https://www.reddit.com/r/netsec/.rss","description":"Netsec","source_kind":"reddit"}
                       ]}
                    ]}""",
                ),
            )
        assertEquals(1, packs.size)
        assertEquals("security_advisories", packs[0].slug)
        assertEquals(2, packs[0].sites.size)
        assertEquals(TeamSourceRules.KIND_REDDIT, packs[0].sites[1].sourceKind)

        val installReq =
            TeamSourceRequests.installStarterFolder(
                teamId = 7L,
                packSlug = "security_advisories",
                parentFolderId = 10L,
                folderTitle = "SecOps",
                feedUrls = listOf("https://www.cisa.gov/cybersecurity-advisories/all.xml"),
            )
        assertEquals("/team/starter_folders/install", installReq.path)
        assertFalse(installReq.retry)
        assertTrue(("pack_slug" to "security_advisories") in installReq.params)
        assertTrue(("parent_folder_id" to "10") in installReq.params)
        assertTrue(("folder_title" to "SecOps") in installReq.params)
        assertTrue(("feed_urls[]" to "https://www.cisa.gov/cybersecurity-advisories/all.xml") in installReq.params)

        val installed =
            TeamStarterInstallResult.fromBody(
                json("""{"code":1,"installed":{"pack_slug":"security_advisories","folder_id":55,"folder_title":"SecOps","added_count":1}}"""),
            )
        assertEquals(55L, installed?.folderId)
        assertEquals("SecOps", installed?.folderTitle)
        assertEquals(1, installed?.addedCount)

        val folderSugg =
            TeamFolderSuggestionsPayload.from(
                json(
                    """{"code":1,"folder_id":55,"folder_title":"SecOps",
                      "suggestions":[
                        {"title":"Schneier on Security","url":"https://www.schneier.com/feed/atom/",
                         "description":"Cryptography","category":"Security","source_kind":"rss",
                         "reason":"Matches Security sources in SecOps"}
                      ]}""",
                ),
            )
        assertNotNull(folderSugg)
        assertEquals(55L, folderSugg!!.folderId)
        assertEquals("Matches Security sources in SecOps", folderSugg.suggestions.single().reason)

        val suggReq = TeamSourceRequests.getFolderSuggestions(7L, 55L, limit = 50)
        assertEquals("/team/folders/suggestions", suggReq.path)
        assertFalse(suggReq.post)
        assertTrue(("folder_id" to "55") in suggReq.params)
        assertTrue(("limit" to "25") in suggReq.params)
    }

    @Test
    fun test_transcriptSearchTimestampFormattingAndMediaRequests() {
        assertEquals("00:00", TeamSourceRules.formatTimestamp(0))
        assertEquals("00:00", TeamSourceRules.formatTimestamp(-15))
        assertEquals("01:05", TeamSourceRules.formatTimestamp(65))
        assertEquals("1:01:01", TeamSourceRules.formatTimestamp(3661))
        assertEquals("02:05", TeamSourceRules.formatTimestamp(125.8))

        val searchPayload =
            TeamTranscriptSearchPayload.from(
                json(
                    """{"code":1,"query":"tariff",
                      "results":[
                        {"id":4,"feed_id":801,"feed_title":"Macro Weekly","story_hash":"801:xyz",
                         "story_title":"Ep 42: Trade Shifts","story_permalink":"https://example.com/ep42",
                         "media_kind":"podcast","media_url":"https://cdn.example.com/ep42.mp3",
                         "transcript_text":"New tariff rules take effect Friday.",
                         "segments":[{"start":125.0,"text":"New tariff rules take effect Friday."}],
                         "duration_seconds":2410,"duration_label":"40:10","model":"whisper-1",
                         "snippet":"New tariff rules take effect Friday.","matched_start":125.0,
                         "matched_timestamp":"02:05","created_at":1780025000}
                      ]}""",
                ),
            )
        assertNotNull(searchPayload)
        assertEquals("tariff", searchPayload!!.query)
        val tr = searchPayload.results.single()
        assertEquals("Macro Weekly", tr.feedTitle)
        assertEquals("02:05", tr.matchedTimestamp)
        assertEquals("40:10", tr.durationLabel)
        assertEquals(1, tr.segments.size)

        val addMediaReq = TeamSourceRequests.addMediaSource(3L, folderId = 20L, url = "r/netsec", title = "NetSec")
        assertEquals("/team/sources/add_media", addMediaReq.path)
        assertFalse(addMediaReq.retry)
        assertTrue(("folder_id" to "20") in addMediaReq.params)
        assertTrue(("url" to "r/netsec") in addMediaReq.params)

        val transcribeReq =
            TeamSourceRequests.transcribeStory(
                teamId = 3L,
                storyHash = "801:xyz",
                feedId = 801L,
                storyTitle = "Ep 42",
                mediaKind = "podcast",
                transcriptText = "Hello world",
                segmentsJson = """[{"start":0,"text":"Hello world"}]""",
                durationSeconds = 90,
            )
        assertEquals("/team/transcripts/transcribe", transcribeReq.path)
        assertFalse(transcribeReq.retry)
        assertTrue(("story_hash" to "801:xyz") in transcribeReq.params)
        assertTrue(("duration_seconds" to "90") in transcribeReq.params)

        val searchReq = TeamSourceRequests.searchTranscripts(3L, query = "tariff", folderId = 20L, mediaKind = "video", limit = 200)
        assertEquals("/team/transcripts/search", searchReq.path)
        assertFalse(searchReq.post)
        assertTrue(("q" to "tariff") in searchReq.params)
        assertTrue(("folder_id" to "20") in searchReq.params)
        assertTrue(("media_kind" to "video") in searchReq.params)
        assertTrue(("limit" to "100") in searchReq.params)
    }

    @Test
    fun test_allFifteenStep21ActivitySentencesRenderInWebWords() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        assertEquals(
            "maya added Krebs on Security to the team library",
            say(TeamActivityText.sentence(activityEntry("library_site_added", """{"title":"Krebs on Security"}"""), members, "member")),
        )
        assertEquals(
            "maya added a site to the team library",
            say(TeamActivityText.sentence(activityEntry("library_site_added", """{}"""), members, "member")),
        )
        assertEquals(
            "maya removed Krebs on Security from the team library",
            say(TeamActivityText.sentence(activityEntry("library_site_removed", """{"title":"Krebs on Security"}"""), members, "member")),
        )
        assertEquals(
            "maya suggested 404 Media for the team",
            say(TeamActivityText.sentence(activityEntry("site_suggested", """{"title":"404 Media"}"""), members, "member")),
        )
        assertEquals(
            "maya approved and added 404 Media",
            say(TeamActivityText.sentence(activityEntry("site_suggestion_approved", """{"title":"404 Media"}"""), members, "member")),
        )
        assertEquals(
            "maya approved and added a suggested site",
            say(TeamActivityText.sentence(activityEntry("site_suggestion_approved", """{}"""), members, "member")),
        )
        assertEquals(
            "maya dismissed the suggestion for 404 Media",
            say(TeamActivityText.sentence(activityEntry("site_suggestion_dismissed", """{"title":"404 Media"}"""), members, "member")),
        )
        assertEquals(
            "maya updated a team newsletter address",
            say(TeamActivityText.sentence(activityEntry("newsletter_address_changed", """{"enabled":true}"""), members, "member")),
        )
        assertEquals(
            "maya updated a team newsletter address",
            say(TeamActivityText.sentence(activityEntry("newsletter_address_changed", """{}"""), members, "member")),
        )
        assertEquals(
            "maya turned off a team newsletter address",
            say(TeamActivityText.sentence(activityEntry("newsletter_address_changed", """{"enabled":false}"""), members, "member")),
        )
        assertEquals(
            "maya rotated a team newsletter address",
            say(TeamActivityText.sentence(activityEntry("newsletter_address_rotated", """{}"""), members, "member")),
        )
        assertEquals(
            "maya started watching Pricing Page for changes",
            say(TeamActivityText.sentence(activityEntry("page_watcher_created", """{"name":"Pricing Page"}"""), members, "member")),
        )
        assertEquals(
            "maya started watching a page for changes",
            say(TeamActivityText.sentence(activityEntry("page_watcher_created", """{}"""), members, "member")),
        )
        assertEquals(
            "maya updated page watcher Pricing Page",
            say(TeamActivityText.sentence(activityEntry("page_watcher_changed", """{"name":"Pricing Page"}"""), members, "member")),
        )
        assertEquals(
            "maya removed page watcher Pricing Page",
            say(TeamActivityText.sentence(activityEntry("page_watcher_deleted", """{"name":"Pricing Page"}"""), members, "member")),
        )
        assertEquals(
            "maya imported 1 Google Alert into the team",
            say(TeamActivityText.sentence(activityEntry("google_alerts_imported", """{"added_count":1}"""), members, "member")),
        )
        assertEquals(
            "maya imported 5 Google Alerts into the team",
            say(TeamActivityText.sentence(activityEntry("google_alerts_imported", """{"added_count":5}"""), members, "member")),
        )
        assertEquals(
            "maya imported 1 site from OPML",
            say(TeamActivityText.sentence(activityEntry("team_opml_imported", """{"feeds_added":1}"""), members, "member")),
        )
        assertEquals(
            "maya imported 12 sites from OPML",
            say(TeamActivityText.sentence(activityEntry("team_opml_imported", """{"feeds_added":12}"""), members, "member")),
        )
        assertEquals(
            "maya installed the Security Advisories starter folder",
            say(TeamActivityText.sentence(activityEntry("starter_folder_installed", """{"folder_title":"Security Advisories"}"""), members, "member")),
        )
        assertEquals(
            "maya installed the Starter starter folder",
            say(TeamActivityText.sentence(activityEntry("starter_folder_installed", """{}"""), members, "member")),
        )
        assertEquals(
            "maya added r/netsec to the team",
            say(TeamActivityText.sentence(activityEntry("media_source_added", """{"feed_title":"r/netsec"}"""), members, "member")),
        )
        assertEquals(
            "maya added a media source to the team",
            say(TeamActivityText.sentence(activityEntry("media_source_added", """{}"""), members, "member")),
        )
        assertEquals(
            "maya saved a transcript for Ep 42: Trade Shifts",
            say(TeamActivityText.sentence(activityEntry("story_transcribed", """{"story_title":"Ep 42: Trade Shifts"}"""), members, "member")),
        )
        assertEquals(
            "maya saved a transcript for a story",
            say(TeamActivityText.sentence(activityEntry("story_transcribed", """{}"""), members, "member")),
        )
    }
}
