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
 * Test_TeamSearchAI.kt: unit tests for Step 22 (Search and AI, Section 16) Android models,
 * defensive JSON parsers, validation/alias/formatting rules (TeamSearchAIRules), request builders
 * (TeamSearchAIRequests), flat-team tab visibility, and all 12 Step 22 activity log sentences.
 *
 * Ways it can fail:
 * - Prompt filter validation accepts missing folder, blank/>500-char prompt, or invalid classifier_type
 * - Folder Ask AI or Story Translation enables automatic retry (causing duplicate LLM calls/charges)
 * - Cached translation flag (`cached: true`) or citations / BYOK badges get dropped during parsing
 * - Archive search fails to parse both stories and transcripts or drops `include_transcripts`
 * - Creating a saved search or tracker enables auto-retry (causing duplicates on transient errors)
 * - Alias parser misses delimiters, duplicates differing by case, >80-char aliases, or the 20-alias cap
 * - Usage formatters mishandle 0, negative/NaN, sub-cent USD, hours+mins rounding, or K/M tokens
 * - BYOK validation rejects blank key on update (breaking metadata-only edits) or accepts blank/short/spaced keys on create
 * - `last_test_ok: null` (untested) gets coerced to `false` (failed) in TeamAIKey.fromJson
 * - SEARCH_AI tab is hidden for non-owner roles (violating the flat-team principle)
 * - Any of the 12 Step 22 activity sentences diverges from web reader_team.js or falls through to generic fallback
 */
class Test_TeamSearchAI {
    private fun json(raw: String): JsonObject = JsonParser.parseString(raw).asJsonObject

    private fun say(sentence: TeamActivityText.Sentence): String = TeamStringsXml.sentence(sentence)

    private fun activityEntry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
    ): TeamActivityEntry =
        TeamActivityEntry(
            id = 300L,
            action = action,
            actor = actor,
            details = json(details),
            date = "2026-12-17 09:30:00",
        )

    @Test
    fun test_promptFiltersParsingValidationAndRequests() {
        val payload =
            TeamPromptFiltersPayload.from(
                json(
                    """{"code":1,"can_edit":true,"filters":[
                      {"id":"67a1b2c3d4e5f60718293a4b","folder_id":10,"folder_title":"Competitors",
                       "folder_key":"Harbor - Competitors","prompt":"Pricing changes and product launches",
                       "classifier_type":"focus","include_images":true,"created_at":1780010000},
                      {"id":"67a1b2c3d4e5f60718293a4c","folder_id":11,"folder_title":"Press",
                       "folder_key":"Harbor - Press","prompt":"Sponsored advertorials",
                       "classifier_type":"hidden","include_images":false,"created_at":1780011000}
                    ]}""",
                ),
            )
        assertNotNull(payload)
        assertTrue(payload!!.canEdit)
        assertEquals(2, payload.filters.size)
        assertTrue(payload.filters[0].isFocus)
        assertFalse(payload.filters[0].isHidden)
        assertTrue(payload.filters[0].includeImages)
        assertEquals("Competitors", payload.filters[0].folderTitle)
        assertTrue(payload.filters[1].isHidden)
        assertFalse(payload.filters[1].includeImages)

        // Validation rules.
        assertTrue(TeamSearchAIRules.validatePromptFilter(10L, "Pricing changes", "focus").ok)
        assertTrue(TeamSearchAIRules.validatePromptFilter(10L, "Press releases", "hidden").ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.FOLDER_REQUIRED,
            TeamSearchAIRules.validatePromptFilter(null, "Pricing", "focus").error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.PROMPT_REQUIRED,
            TeamSearchAIRules.validatePromptFilter(10L, "   \n ", "focus").error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.PROMPT_TOO_LONG,
            TeamSearchAIRules.validatePromptFilter(10L, "a".repeat(501), "focus").error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.INVALID_CLASSIFIER_TYPE,
            TeamSearchAIRules.validatePromptFilter(10L, "Pricing", "neutral").error,
        )

        // Request builders.
        val listReq = TeamSearchAIRequests.listPromptFilters(4L, folderId = 10L)
        assertEquals("/team/ai/prompts", listReq.path)
        assertFalse(listReq.post)
        assertTrue(("folder_id" to "10") in listReq.params)

        val saveReq =
            TeamSearchAIRequests.savePromptFilter(
                teamId = 4L,
                folderId = 10L,
                prompt = "  Pricing   changes ",
                classifierType = "hidden",
                includeImages = true,
            )
        assertEquals("/team/ai/prompts/save", saveReq.path)
        assertTrue(saveReq.post)
        assertTrue(("prompt" to "Pricing changes") in saveReq.params)
        assertTrue(("classifier_type" to "hidden") in saveReq.params)
        assertTrue(("include_images" to "1") in saveReq.params)

        val deleteReq = TeamSearchAIRequests.deletePromptFilter(4L, "67a1b2c3d4e5f60718293a4b")
        assertEquals("/team/ai/prompts/delete", deleteReq.path)
        assertTrue(("filter_id" to "67a1b2c3d4e5f60718293a4b") in deleteReq.params)
    }

    @Test
    fun test_folderAskCitationsValidationAndRequests() {
        val body =
            json(
                """{"code":1,
                  "ask":{
                    "id":42,"folder_id":10,"folder_title":"Competitors",
                    "question":"What happened with competitors this week?","days":7,
                    "answer_html":"<p>Acme cut prices [1].</p>","answer_text":"Acme cut prices [1].",
                    "citations":[
                      {"story_hash":"501:abc","title":"Acme cuts enterprise pricing",
                       "feed_title":"TechNews","permalink":"https://technews.example.com/acme","published_at":1780015000}
                    ],
                    "story_count":14,"model":"claude-haiku-4-5","used_byok":true,
                    "asked_by":"maya","created_at":1780016000
                  },
                  "history":[
                    {"id":42,"folder_id":10,"folder_title":"Competitors",
                     "question":"What happened with competitors this week?","days":7,
                     "answer_html":"<p>Acme cut prices [1].</p>","answer_text":"Acme cut prices [1].",
                     "citations":[],"story_count":14,"model":"claude-haiku-4-5","used_byok":true,
                     "asked_by":"maya","created_at":1780016000}
                  ]}""",
            )
        val ask = TeamFolderAskEntry.fromBody(body)
        assertNotNull(ask)
        assertEquals(42L, ask!!.id)
        assertTrue(ask.usedByok)
        assertEquals(14, ask.storyCount)
        assertEquals("claude-haiku-4-5", ask.model)
        assertEquals(1, ask.citations.size)
        assertEquals("501:abc", ask.citations.single().storyHash)
        assertEquals("TechNews", ask.citations.single().feedTitle)
        assertEquals(1, TeamFolderAskEntry.listFrom(body).size)

        // Validation.
        assertTrue(TeamSearchAIRules.validateAskQuestion("What changed this week?").ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.QUESTION_REQUIRED,
            TeamSearchAIRules.validateAskQuestion("   ").error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.QUESTION_TOO_LONG,
            TeamSearchAIRules.validateAskQuestion("q".repeat(1001)).error,
        )

        // Requests: runFolderAsk must never auto-retry and clamps days 1..30.
        val listReq = TeamSearchAIRequests.listFolderAskHistory(7L, folderId = 10L)
        assertEquals("/team/ai/ask", listReq.path)
        assertFalse(listReq.post)
        assertTrue(("folder_id" to "10") in listReq.params)

        val runReq = TeamSearchAIRequests.runFolderAsk(7L, "  What   happened? ", folderId = 10L, days = 99)
        assertEquals("/team/ai/ask/run", runReq.path)
        assertTrue(runReq.post)
        assertFalse("Running folder Ask AI must never auto-retry", runReq.retry)
        assertTrue(("question" to "What happened?") in runReq.params)
        assertTrue(("days" to "30") in runReq.params)
        assertTrue(("folder_id" to "10") in runReq.params)

        val delReq = TeamSearchAIRequests.deleteFolderAsk(7L, 42L)
        assertEquals("/team/ai/ask/delete", delReq.path)
        assertTrue(("ask_id" to "42") in delReq.params)
    }

    @Test
    fun test_storyTranslationCachingValidationAndRequests() {
        val listPayload =
            TeamStoryTranslationListPayload.from(
                json(
                    """{"code":1,
                      "languages":[{"code":"en","name":"English"},{"code":"es","name":"Spanish"},{"code":"ja","name":"Japanese"}],
                      "translations":[
                        {"id":9,"story_hash":"501:abc","feed_id":501,"target_language":"es",
                         "target_language_name":"Spanish","source_language":"en",
                         "translated_title":"Acme baja precios","translated_html":"<p>Detalles...</p>",
                         "model":"claude-haiku-4-5","used_byok":false,"translated_by":"devon","created_at":1780017000}
                      ]}""",
                ),
            )
        assertNotNull(listPayload)
        assertEquals(3, listPayload!!.languages.size)
        assertEquals(1, listPayload.translations.size)
        assertEquals("Spanish", listPayload.translations.single().targetLanguageName)
        assertEquals("devon", listPayload.translations.single().translatedBy)

        // Cached translation run response.
        val runResult =
            TeamStoryTranslationRunResult.from(
                json(
                    """{"code":1,"cached":true,
                      "translation":{
                        "id":9,"story_hash":"501:abc","feed_id":501,"target_language":"es",
                        "target_language_name":"Spanish","source_language":"en",
                        "translated_title":"Acme baja precios","translated_html":"<p>Detalles...</p>",
                        "model":"claude-haiku-4-5","used_byok":true,"translated_by":"devon","created_at":1780017000
                      }}""",
                ),
            )
        assertNotNull(runResult)
        assertTrue(runResult!!.cached)
        assertTrue(runResult.translation.usedByok)
        assertEquals("Acme baja precios", runResult.translation.translatedTitle)

        // Validation.
        assertEquals(20, TeamSearchAIRules.DEFAULT_LANGUAGES.size)
        assertTrue(TeamSearchAIRules.validateTranslationRequest("501:abc", "zh-Hans").ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.STORY_HASH_REQUIRED,
            TeamSearchAIRules.validateTranslationRequest("  ", "es").error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.INVALID_LANGUAGE,
            TeamSearchAIRules.validateTranslationRequest("501:abc", "klingon").error,
        )

        // Requests.
        val listReq = TeamSearchAIRequests.listTranslations(7L, storyHash = "501:abc")
        assertEquals("/team/ai/translate", listReq.path)
        assertFalse(listReq.post)
        assertTrue(("story_hash" to "501:abc") in listReq.params)

        val runReq = TeamSearchAIRequests.runTranslation(7L, "501:abc", "es", feedId = 501L, force = true)
        assertEquals("/team/ai/translate/run", runReq.path)
        assertTrue(runReq.post)
        assertFalse("Running translation must never auto-retry", runReq.retry)
        assertTrue(("story_hash" to "501:abc") in runReq.params)
        assertTrue(("target_language" to "es") in runReq.params)
        assertTrue(("feed_id" to "501") in runReq.params)
        assertTrue(("force" to "1") in runReq.params)
    }

    @Test
    fun test_archiveSearchSavedSearchesFlatTeamVisibilityAndRequests() {
        val searchPayload =
            TeamArchiveSearchPayload.from(
                json(
                    """{"code":1,"query":"tariff","folder_id":10,"total_stories":1,"total_transcripts":1,
                      "stories":[
                        {"story_hash":"501:xyz","feed_id":501,"feed_title":"Policy Wire",
                         "title":"New tariff guidelines","permalink":"https://policy.example.com/1",
                         "author":"Jane Doe","snippet":"…new tariff guidelines…","published_at":1780018000}
                      ],
                      "transcripts":[
                        {"id":4,"feed_id":801,"story_hash":"801:ep42","story_title":"Ep 42: Trade Shifts",
                         "story_permalink":"https://pod.example.com/42","media_kind":"podcast",
                         "media_url":"","transcript_text":"New tariff rules take effect.",
                         "segments":[{"start":125.0,"text":"New tariff rules take effect."}],
                         "duration_seconds":2400,"duration_label":"40:00","model":"whisper-1",
                         "snippet":"New tariff rules take effect.","matched_start":125.0,
                         "matched_timestamp":"02:05","created_at":1780019000}
                      ]}""",
                ),
            )
        assertNotNull(searchPayload)
        assertEquals(2, searchPayload!!.totalHits)
        assertEquals("Policy Wire", searchPayload.stories.single().feedTitle)
        assertEquals("02:05", searchPayload.transcripts.single().matchedTimestamp)

        val saved =
            TeamSavedSearch.listFrom(
                json(
                    """{"code":1,"saved_searches":[
                      {"id":1,"name":"Tariff alerts","query":"tariff","folder_id":10,"folder_title":"Policy",
                       "include_transcripts":true,"pinned":true,"created_by":"maya","created_at":1780018000}
                    ]}""",
                ),
            )
        assertEquals(1, saved.size)
        assertTrue(saved.single().pinned)
        assertTrue(saved.single().includeTranscripts)
        assertEquals("Policy", saved.single().folderTitle)

        // Validation.
        assertTrue(TeamSearchAIRules.validateSavedSearch(TeamSavedSearchDraft(name = "Tariffs", query = "tariff")).ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.SAVED_SEARCH_NAME_REQUIRED,
            TeamSearchAIRules.validateSavedSearch(TeamSavedSearchDraft(name = "  ", query = "tariff")).error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.SAVED_SEARCH_QUERY_REQUIRED,
            TeamSearchAIRules.validateSavedSearch(TeamSavedSearchDraft(name = "Tariffs", query = "")).error,
        )

        // Requests.
        val searchReq =
            TeamSearchAIRequests.searchArchive(
                teamId = 4L,
                query = "  tariff   policy ",
                folderId = 10L,
                days = 30,
                includeTranscripts = false,
                limit = 200,
            )
        assertEquals("/team/search", searchReq.path)
        assertFalse(searchReq.post)
        assertTrue(("q" to "tariff policy") in searchReq.params)
        assertTrue(("folder_id" to "10") in searchReq.params)
        assertTrue(("days" to "30") in searchReq.params)
        assertTrue(("include_transcripts" to "0") in searchReq.params)
        assertTrue(("limit" to "100") in searchReq.params)

        val createSavedReq =
            TeamSearchAIRequests.saveSavedSearch(
                4L,
                TeamSavedSearchDraft(name = "Tariffs", query = "tariff", folderId = 10L, includeTranscripts = true, pinned = true),
            )
        assertEquals("/team/saved_searches/save", createSavedReq.path)
        assertFalse("Creating a saved search must never auto-retry", createSavedReq.retry)
        assertTrue(("pinned" to "1") in createSavedReq.params)

        val editSavedReq =
            TeamSearchAIRequests.saveSavedSearch(
                4L,
                TeamSavedSearchDraft(searchId = 1L, name = "Tariffs", query = "tariff", pinned = false),
            )
        assertTrue("Updating an existing saved search is idempotent", editSavedReq.retry)
        assertTrue(("search_id" to "1") in editSavedReq.params)

        val deleteSavedReq = TeamSearchAIRequests.deleteSavedSearch(4L, 1L)
        assertEquals("/team/saved_searches/delete", deleteSavedReq.path)
        assertTrue(("search_id" to "1") in deleteSavedReq.params)

        // Flat-team principle: SEARCH_AI tab is visible to owner, manager, and member alike.
        for (role in listOf("owner", "manager", "member")) {
            assertTrue("SEARCH_AI tab must be visible to $role", TeamDialogRules.tabShown("SEARCH_AI", TeamPayload(role = role)))
        }
    }

    @Test
    fun test_entityTrackersAliasesParsingMatchesAndRequests() {
        // Alias parsing: delimiters, case-insensitive dedup, whitespace collapsing, 80-char trim, 20-item cap.
        val parsed = TeamSearchAIRules.parseAliases("AAPL, Apple Inc; aapl\n  Apple   Computer , , ")
        assertEquals(listOf("AAPL", "Apple Inc", "Apple Computer"), parsed)

        val manyRaw = (1..30).joinToString(",") { "alias$it" }
        assertEquals(20, TeamSearchAIRules.parseAliases(manyRaw).size)

        val longAlias = "x".repeat(120)
        assertEquals(80, TeamSearchAIRules.parseAliases(longAlias).single().length)

        val trackers =
            TeamEntityTracker.listFrom(
                json(
                    """{"code":1,"trackers":[
                      {"id":5,"name":"Apple","kind":"company","aliases":["AAPL","Apple Inc"],
                       "notes":"Watch earnings","folder_id":10,"folder_title":"Tech","enabled":true,
                       "created_by":"maya","created_at":1780010000,"recent_matches":4}
                    ]}""",
                ),
            )
        assertEquals(1, trackers.size)
        val tr = trackers.single()
        assertEquals("Apple", tr.name)
        assertEquals(listOf("AAPL", "Apple Inc"), tr.aliases)
        assertEquals(4, tr.recentMatches)

        val matchesPayload =
            TeamEntityMatchesPayload.from(
                json(
                    """{"code":1,"days":30,"match_count":1,
                      "tracker":{"id":5,"name":"Apple","kind":"company","aliases":["AAPL"],"notes":"","folder_id":10,"enabled":true,"recent_matches":1},
                      "matches":[
                        {"story_hash":"501:m1","feed_id":501,"feed_title":"Markets","title":"AAPL rises after report",
                         "permalink":"https://markets.example.com/1","matched_term":"AAPL",
                         "snippet":"Shares of AAPL gained 3%","published_at":1780020000}
                      ]}""",
                ),
            )
        assertNotNull(matchesPayload)
        assertEquals(1, matchesPayload!!.matchCount)
        assertEquals("AAPL", matchesPayload.matches.single().matchedTerm)

        // Validation.
        assertTrue(TeamSearchAIRules.validateEntityTracker(TeamEntityTrackerDraft(name = "Apple", kind = "company")).ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.ENTITY_NAME_REQUIRED,
            TeamSearchAIRules.validateEntityTracker(TeamEntityTrackerDraft(name = "  ", kind = "person")).error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.INVALID_ENTITY_KIND,
            TeamSearchAIRules.validateEntityTracker(TeamEntityTrackerDraft(name = "Apple", kind = "ticker")).error,
        )

        // Requests.
        val createReq =
            TeamSearchAIRequests.saveEntityTracker(
                4L,
                TeamEntityTrackerDraft(name = "Apple", kind = "company", aliasesText = "AAPL, Apple Inc, aapl", folderId = 10L),
            )
        assertEquals("/team/trackers/save", createReq.path)
        assertFalse("Creating a tracker must never auto-retry", createReq.retry)
        assertEquals(listOf("AAPL", "Apple Inc"), createReq.params.filter { it.first == "aliases[]" }.map { it.second })

        val clearAliasesReq =
            TeamSearchAIRequests.saveEntityTracker(
                4L,
                TeamEntityTrackerDraft(trackerId = 5L, name = "Apple", kind = "company", aliasesText = ""),
            )
        assertTrue(clearAliasesReq.retry)
        assertTrue(("aliases" to "") in clearAliasesReq.params)

        val matchesReq = TeamSearchAIRequests.getEntityTrackerMatches(4L, 5L, days = 30)
        assertEquals("/team/trackers/matches", matchesReq.path)
        assertFalse(matchesReq.post)
        assertTrue(("tracker_id" to "5") in matchesReq.params)
        assertTrue(("days" to "30") in matchesReq.params)

        val delReq = TeamSearchAIRequests.deleteEntityTracker(4L, 5L)
        assertEquals("/team/trackers/delete", delReq.path)
        assertTrue(("tracker_id" to "5") in delReq.params)
    }

    @Test
    fun test_pooledUsageParsingFormattersAndRequest() {
        // Duration, token, USD, and percentage formatters.
        assertEquals("0m", TeamSearchAIRules.formatHoursMinutes(0))
        assertEquals("0m", TeamSearchAIRules.formatHoursMinutes(-120))
        assertEquals("45m", TeamSearchAIRules.formatHoursMinutes(2700))
        assertEquals("2h 30m", TeamSearchAIRules.formatHoursMinutes(9000))
        assertEquals("10h 0m", TeamSearchAIRules.formatHoursMinutes(36000))

        assertEquals("0", TeamSearchAIRules.formatTokens(0))
        assertEquals("950", TeamSearchAIRules.formatTokens(950))
        assertEquals("1K", TeamSearchAIRules.formatTokens(1_000))
        assertEquals("1.5K", TeamSearchAIRules.formatTokens(1_500))
        assertEquals("124.5K", TeamSearchAIRules.formatTokens(124_500))
        assertEquals("1.25M", TeamSearchAIRules.formatTokens(1_250_000))

        assertEquals("$0.00", TeamSearchAIRules.formatUsd(0.0))
        assertEquals("$0.00", TeamSearchAIRules.formatUsd(-1.5))
        assertEquals("$0.0042", TeamSearchAIRules.formatUsd(0.0042))
        assertEquals("$0.42", TeamSearchAIRules.formatUsd(0.4215))
        assertEquals("$12.50", TeamSearchAIRules.formatUsd(12.5))

        assertEquals("50%", TeamSearchAIRules.formatSharePct(50.0))
        assertEquals("66.7%", TeamSearchAIRules.formatSharePct(66.7))
        assertEquals("100%", TeamSearchAIRules.formatSharePct(150.0))

        val usage =
            TeamUsageBreakdown.fromBody(
                json(
                    """{"code":1,"usage":{
                      "days":30,"byok_active":true,"byok_providers":["anthropic"],
                      "ai":{
                        "daily_limit":100,"today_used":12,"window_requests":84,
                        "window_transcriptions":5,"window_tokens":124500,"window_cost_usd":0.4215,
                        "credits":{"included":5000,"used":1200,"remaining":3800,"is_paused":false},
                        "by_feature":[{"feature":"team_ask","calls":18,"tokens":45000,"cost_usd":0.15}],
                        "teammates":[
                          {"user_id":23,"username":"maya","ask_ai_requests":42,"ask_ai_today":6,
                           "transcriptions":3,"transcription_minutes":48.5,"llm_calls":50,
                           "tokens":68000,"cost_usd":0.24,"share_pct":50.0}
                        ]
                      },
                      "listen":{
                        "weekly_allowance_seconds":36000,"weekly_allowance_label":"10h 0m",
                        "weekly_used_seconds":9000,"weekly_used_label":"2h 30m",
                        "weekly_remaining_seconds":27000,"weekly_remaining_label":"7h 30m",
                        "weekly_pct":25.0,"window_fresh_seconds":18000,"window_cached_seconds":3600,
                        "window_total_label":"6h 0m",
                        "teammates":[
                          {"user_id":23,"username":"maya","stories":15,"fresh_seconds":12000,
                           "cached_seconds":2400,"total_seconds":14400,"total_label":"4h 0m",
                           "fresh_label":"3h 20m","week_fresh_seconds":5400,"share_pct":66.7}
                        ]
                      }
                    }}""",
                ),
            )
        assertNotNull(usage)
        assertEquals(30, usage!!.days)
        assertTrue(usage.byokActive)
        assertEquals(listOf("anthropic"), usage.byokProviders)
        assertEquals(84, usage.ai.windowRequests)
        assertEquals(124500L, usage.ai.windowTokens)
        assertEquals(3800, usage.ai.credits.remaining)
        assertEquals("maya", usage.ai.teammates.single().username)
        assertEquals("2h 30m", usage.listen.weeklyUsedLabel)
        assertEquals(25.0, usage.listen.weeklyPct, 0.01)
        assertEquals("4h 0m", usage.listen.teammates.single().totalLabel)

        val req = TeamSearchAIRequests.getUsageBreakdown(4L, days = 180)
        assertEquals("/team/usage", req.path)
        assertFalse(req.post)
        assertTrue(("days" to "90") in req.params)
    }

    @Test
    fun test_byokWriteOnlyValidationNullTestStatusAndRequests() {
        val payload =
            TeamAIKeysPayload.fromBody(
                json(
                    """{"code":1,"ai_keys":{
                      "available":true,"can_edit":true,
                      "providers":[
                        {"provider":"anthropic","display_name":"Anthropic","default_model":"claude-haiku-4-5"},
                        {"provider":"openai","display_name":"OpenAI","default_model":"gpt-4o-mini"},
                        {"provider":"google","display_name":"Google Gemini","default_model":"gemini-2.0-flash"},
                        {"provider":"xai","display_name":"xAI","default_model":"grok-3-mini"}
                      ],
                      "keys":[
                        {"id":1,"provider":"anthropic","provider_name":"Anthropic","key_hint":"sk-ant...9a4f",
                         "label":"Production Claude","enabled":true,"is_default":true,
                         "last_tested_at":1780010000,"last_test_ok":true,"last_test_error":"","updated_by":"maya"},
                        {"id":2,"provider":"openai","provider_name":"OpenAI","key_hint":"sk-pro...1234",
                         "label":"OpenAI","enabled":true,"is_default":false,
                         "last_tested_at":null,"last_test_ok":null,"last_test_error":"","updated_by":"devon"}
                      ]
                    }}""",
                ),
            )
        assertNotNull(payload)
        assertEquals(4, payload!!.providers.size)
        val anthropic = payload.keyFor("anthropic")
        assertNotNull(anthropic)
        assertEquals("sk-ant...9a4f", anthropic!!.keyHint)
        assertEquals(true, anthropic.lastTestOk)
        assertTrue(anthropic.isDefault)

        val openai = payload.keyFor("openai")
        assertNotNull(openai)
        assertNull("Untested key must preserve null lastTestOk", openai!!.lastTestOk)

        // Masking preview matches server mask_key_hint.
        assertEquals("••••", TeamSearchAIRules.maskKeyHint("shortkey"))
        assertEquals("sk-ant...9a4f", TeamSearchAIRules.maskKeyHint("sk-ant-api03-12345678909a4f"))

        // Write-only validation.
        assertTrue(TeamSearchAIRules.validateByokKey("anthropic", "sk-ant-api03-1234567890", isExisting = false).ok)
        assertTrue("Updating metadata without re-entering key must be allowed", TeamSearchAIRules.validateByokKey("anthropic", "", isExisting = true).ok)
        assertEquals(
            TeamSearchAIRules.ValidationError.AI_KEY_REQUIRED,
            TeamSearchAIRules.validateByokKey("anthropic", "", isExisting = false).error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.AI_KEY_INVALID,
            TeamSearchAIRules.validateByokKey("openai", "short", isExisting = false).error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.AI_KEY_INVALID,
            TeamSearchAIRules.validateByokKey("openai", "sk-has spaces inside key", isExisting = true).error,
        )
        assertEquals(
            TeamSearchAIRules.ValidationError.INVALID_AI_PROVIDER,
            TeamSearchAIRules.validateByokKey("bedrock", "sk-123456789012345", isExisting = false).error,
        )

        // Requests: never auto-retry secret mutations or live provider tests.
        val saveNewReq =
            TeamSearchAIRequests.saveAIKey(
                teamId = 4L,
                provider = "anthropic",
                apiKey = "sk-ant-api03-secret1234",
                label = "Prod",
                enabled = true,
                isDefault = true,
            )
        assertEquals("/team/ai/keys/save", saveNewReq.path)
        assertTrue(saveNewReq.post)
        assertFalse(saveNewReq.retry)
        assertTrue(("provider" to "anthropic") in saveNewReq.params)
        assertTrue(("api_key" to "sk-ant-api03-secret1234") in saveNewReq.params)
        assertTrue(("is_default" to "1") in saveNewReq.params)

        val updateMetaReq =
            TeamSearchAIRequests.saveAIKey(
                teamId = 4L,
                provider = "anthropic",
                apiKey = "",
                label = "Renamed",
                enabled = false,
                isDefault = false,
            )
        assertFalse(updateMetaReq.params.any { it.first == "api_key" })
        assertTrue(("enabled" to "0") in updateMetaReq.params)

        val testReq = TeamSearchAIRequests.testAIKey(4L, "anthropic")
        assertEquals("/team/ai/keys/test", testReq.path)
        assertFalse(testReq.retry)
        assertTrue(("provider" to "anthropic") in testReq.params)

        val deleteReq = TeamSearchAIRequests.deleteAIKey(4L, "anthropic")
        assertEquals("/team/ai/keys/delete", deleteReq.path)
        assertFalse(deleteReq.retry)
        assertTrue(("provider" to "anthropic") in deleteReq.params)
    }

    @Test
    fun test_allTwelveStep22ActivitySentencesRenderInWebWords() {
        val members = listOf(TeamPayloadMember(23L, "maya", "owner"))

        assertEquals(
            "maya added an AI focus filter on Competitors",
            say(
                TeamActivityText.sentence(
                    activityEntry("ai_prompt_filter_saved", """{"folder_title":"Competitors","classifier_type":"focus"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya added an AI hide filter on Competitors",
            say(
                TeamActivityText.sentence(
                    activityEntry("ai_prompt_filter_saved", """{"folder_title":"Competitors","classifier_type":"hidden"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya added an AI focus filter on a team folder",
            say(TeamActivityText.sentence(activityEntry("ai_prompt_filter_saved", """{}"""), members, "member")),
        )
        assertEquals(
            "maya removed an AI prompt filter from Competitors",
            say(
                TeamActivityText.sentence(
                    activityEntry("ai_prompt_filter_deleted", """{"folder_title":"Competitors"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya removed an AI prompt filter from a team folder",
            say(TeamActivityText.sentence(activityEntry("ai_prompt_filter_deleted", """{}"""), members, "member")),
        )
        assertEquals(
            "maya asked AI about Competitors",
            say(
                TeamActivityText.sentence(
                    activityEntry("team_folder_asked", """{"folder_title":"Competitors"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya asked AI about the team",
            say(TeamActivityText.sentence(activityEntry("team_folder_asked", """{}"""), members, "member")),
        )
        assertEquals(
            "maya translated Acme cuts prices to Spanish",
            say(
                TeamActivityText.sentence(
                    activityEntry(
                        "story_translated",
                        """{"story_title":"Acme cuts prices","target_language":"es","target_language_name":"Spanish"}""",
                    ),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya translated a story to another language",
            say(TeamActivityText.sentence(activityEntry("story_translated", """{}"""), members, "member")),
        )
        assertEquals(
            "maya saved the team search Tariff alerts",
            say(
                TeamActivityText.sentence(
                    activityEntry("saved_search_created", """{"name":"Tariff alerts"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya saved the team search Untitled",
            say(TeamActivityText.sentence(activityEntry("saved_search_created", """{}"""), members, "member")),
        )
        assertEquals(
            "maya updated the team search Tariff alerts",
            say(
                TeamActivityText.sentence(
                    activityEntry("saved_search_changed", """{"name":"Tariff alerts"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya removed the team search Tariff alerts",
            say(
                TeamActivityText.sentence(
                    activityEntry("saved_search_deleted", """{"name":"Tariff alerts"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya started tracking Apple",
            say(
                TeamActivityText.sentence(
                    activityEntry("entity_tracker_created", """{"name":"Apple","kind":"company"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya started tracking an entity",
            say(TeamActivityText.sentence(activityEntry("entity_tracker_created", """{}"""), members, "member")),
        )
        assertEquals(
            "maya updated tracker Apple",
            say(
                TeamActivityText.sentence(
                    activityEntry("entity_tracker_changed", """{"name":"Apple"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya stopped tracking Apple",
            say(
                TeamActivityText.sentence(
                    activityEntry("entity_tracker_deleted", """{"name":"Apple"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya saved a custom Anthropic AI key",
            say(
                TeamActivityText.sentence(
                    activityEntry("ai_key_saved", """{"provider":"anthropic","provider_name":"Anthropic"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya saved a custom AI AI key",
            say(TeamActivityText.sentence(activityEntry("ai_key_saved", """{}"""), members, "member")),
        )
        assertEquals(
            "maya removed the custom OpenAI AI key",
            say(
                TeamActivityText.sentence(
                    activityEntry("ai_key_removed", """{"provider":"openai","provider_name":"OpenAI"}"""),
                    members,
                    "member",
                ),
            ),
        )
        assertEquals(
            "maya removed the custom AI AI key",
            say(TeamActivityText.sentence(activityEntry("ai_key_removed", """{}"""), members, "member")),
        )
    }
}
