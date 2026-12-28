package com.newsblur.util

import com.google.gson.JsonParser
import com.newsblur.design.TimelessPalette
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import com.newsblur.util.PrefConstants.ThemeValue
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * TimelessReadsFeedSetTest.kt protects FeedSet routing/equality for Timeless Reads and its theme
 * sub-views, multi-theme palette coverage (Light, Sepia/Sapia, Dark, Black), and JSON metadata capture.
 */
class TimelessReadsFeedSetTest {
    @Test
    fun timelessReadsBuildsRootAndThemeFeedSetsDistinctly() {
        val root = FeedSet.timelessReads()
        val ai = FeedSet.timelessTheme("ai")
        val science = FeedSet.timelessTheme("science")

        assertTrue(root.isTrending)
        assertTrue(root.isTimelessReads)
        assertNull(root.timelessThemeSlug)
        assertEquals("timeless_reads", root.trendingType)
        assertEquals("trending:timeless_reads", root.trendingFeedId)
        assertEquals(PrefConstants.TIMELESS_READS_FOLDER_NAME, root.trendingPreferenceName)

        assertTrue(ai.isTimelessReads)
        assertEquals("ai", ai.timelessThemeSlug)
        assertEquals("timeless:ai", ai.trendingFeedId)
        assertNotEquals(root, ai)
        assertNotEquals(ai, science)
        assertEquals(ai, FeedSet.timelessTheme("ai"))
    }

    @Test
    fun sidebarTaxonomyCoversDeweyThemesAndThreeFormatShortcuts() {
        val themes = TimelessReadsState.SIDEBAR_ITEMS.filterNot { it.isFormat }
        val formats = TimelessReadsState.SIDEBAR_ITEMS.filter { it.isFormat }

        assertEquals(25, themes.size)
        assertEquals(3, formats.size)
        assertTrue(TimelessReadsState.isFirstFormatItem(3))
        assertFalse(TimelessReadsState.isFirstFormatItem(0))
        assertEquals("AI & Machine Learning", TimelessReadsState.themeNameForSlug("ai"))
        assertEquals("Deep Dives", TimelessReadsState.themeNameForSlug("deep-dives"))
        assertEquals("History & Biography", TimelessReadsState.themeNameForSlug("history"))
    }

    @Test
    fun paletteProvidesDistinctSurfacesAcrossLightSepiaDarkAndBlackThemes() {
        val light = TimelessPalette.colors(ThemeValue.LIGHT)
        val sepia = TimelessPalette.colors(ThemeValue.SEPIA)
        val dark = TimelessPalette.colors(ThemeValue.DARK)
        val black = TimelessPalette.colors(ThemeValue.BLACK)

        assertNotEquals(light.barBackground, dark.barBackground)
        assertNotEquals(dark.barBackground, black.barBackground)
        assertNotEquals(light.barBackground, sepia.barBackground)
        assertNotEquals(light.seamBackground, sepia.seamBackground)
        assertNotEquals(light.seamBackground, dark.seamBackground)
        assertNotEquals(dark.seamBackground, black.seamBackground)
        assertNotEquals(light.tagUpBackground, light.tagDownBackground)
        assertNotEquals(dark.tagUpBackground, dark.tagDownBackground)
        assertNotEquals(light.moreActiveBackground, light.lessActiveBackground)
        assertNotEquals(dark.moreActiveBackground, dark.lessActiveBackground)
    }

    @Test
    fun captureFromStoriesResponsePopulatesStoryMetaAndProfileState() {
        val raw =
            """
            {
              "is_archive": false,
              "archive_required": true,
              "archive_feature": "timeless_semantic_search",
              "profile": {
                "boosted_themes": ["AI"],
                "muted_themes": ["Business"],
                "custom_interests": ["urbanism"]
              },
              "stories": [
                {
                  "story_hash": "99999:abc123",
                  "timeless": {
                    "theme": "ai",
                    "theme_name": "AI",
                    "reading_minutes": 11,
                    "saves_count": 420,
                    "hook": "A classic essay on intelligence.",
                    "style_tags": ["Deep Dive", "Firsthand"],
                    "subtopics": ["AI Safety"],
                    "vote": 1
                  }
                }
              ]
            }
            """.trimIndent()

        TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(raw).asJsonObject)

        val meta = TimelessReadsState.getStoryMeta("99999:abc123")
        assertEquals("ai", meta?.theme)
        assertEquals("AI", meta?.themeName)
        assertEquals(11, meta?.readingMinutes)
        assertEquals(420, meta?.saveCount)
        assertEquals(1, meta?.userVote)
        assertEquals(listOf("Deep Dive", "Firsthand"), meta?.styleTags)
        assertTrue(TimelessReadsState.profile.value.archiveRequired)
        assertEquals(listOf("AI"), TimelessReadsState.profile.value.boostedThemes)
        assertEquals(listOf("urbanism"), TimelessReadsState.profile.value.customInterests)
    }

    @Test
    fun paginationTracksDeliveredStoryHashesAndResetsOnPageOneOrFilterChange() {
        TimelessReadsState.clearLoadedHashes()
        TimelessReadsState.recordLoadedHashes(1, listOf("1:aaa", "2:bbb"))
        assertEquals(listOf("1:aaa", "2:bbb"), TimelessReadsState.snapshotLoadedHashes())

        TimelessReadsState.recordLoadedHashes(2, listOf("2:bbb", "3:ccc"))
        assertEquals(listOf("1:aaa", "2:bbb", "3:ccc"), TimelessReadsState.snapshotLoadedHashes())

        TimelessReadsState.setSort("shuffle")
        assertTrue(TimelessReadsState.snapshotLoadedHashes().isEmpty())

        TimelessReadsState.recordLoadedHashes(1, listOf("4:ddd"))
        TimelessReadsState.recordLoadedHashes(1, listOf("5:eee"))
        assertEquals(listOf("5:eee"), TimelessReadsState.snapshotLoadedHashes())
    }

    @Test
    fun snapshotFiltersAlwaysTracksActiveFeedSetThemeAcrossInPlaceSwitches() {
        TimelessReadsState.initializeForFeedSet(themeSlug = "ai", isArchive = true)
        assertEquals("ai", TimelessReadsState.snapshotFilters("ai").theme)
        assertEquals("design", TimelessReadsState.snapshotFilters("design").theme)
        assertEquals("", TimelessReadsState.snapshotFilters(null).theme)

        TimelessReadsState.setQuery("compilers")
        TimelessReadsState.initializeForFeedSet(themeSlug = "design", isArchive = true)
        assertEquals("design", TimelessReadsState.filters.value.theme)
        assertEquals("", TimelessReadsState.filters.value.query)
    }

    @Test
    fun captureFromStoriesResponseTracksUnreadContinuationCursorAndHasMore() {
        TimelessReadsState.clearLoadedHashes()
        assertFalse(TimelessReadsState.snapshotHasMore())
        assertEquals(0, TimelessReadsState.snapshotNextScanOffset())

        val emptyContinuation =
            """
            {
              "is_archive": true,
              "archive_required": false,
              "has_more": true,
              "next_scan_offset": 4800,
              "stories": []
            }
            """.trimIndent()
        TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(emptyContinuation).asJsonObject)
        assertTrue(TimelessReadsState.snapshotHasMore())
        assertEquals(4800, TimelessReadsState.snapshotNextScanOffset())

        val terminalResponse =
            """
            {
              "is_archive": true,
              "archive_required": false,
              "has_more": false,
              "next_scan_offset": null,
              "stories": []
            }
            """.trimIndent()
        TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(terminalResponse).asJsonObject)
        assertFalse(TimelessReadsState.snapshotHasMore())
        assertEquals(0, TimelessReadsState.snapshotNextScanOffset())

        TimelessReadsState.clearLoadedHashes()
        assertFalse(TimelessReadsState.snapshotHasMore())
        assertEquals(0, TimelessReadsState.snapshotNextScanOffset())
    }

    @Test
    fun updateInterestRemovesCustomInterestCaseInsensitivelyWhenMutingAndReconcilesServerProfile() =
        runTest {
            val seed =
                """
                {
                  "is_archive": true,
                  "archive_required": false,
                  "profile": {
                    "boosted_themes": ["Systems"],
                    "muted_themes": [],
                    "custom_interests": ["Urbanism"]
                  },
                  "stories": []
                }
                """.trimIndent()
            TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(seed).asJsonObject)
            assertEquals(listOf("Urbanism"), TimelessReadsState.profile.value.customInterests)

            // Capture the optimistic transition in-flight while the network request is running,
            // and verify an error response rolls the optimistic mutation back cleanly.
            var inFlightCustom: List<String>? = null
            var inFlightMuted: List<String>? = null
            val failingClient = mockk<NetworkClient>()
            val errorResponse =
                mockk<APIResponse> {
                    every { isError } returns true
                    every { responseBody } returns ""
                }
            coEvery { failingClient.post(any(), any<ValueMultimap>()) } answers {
                inFlightCustom = TimelessReadsState.profile.value.customInterests
                inFlightMuted = TimelessReadsState.profile.value.mutedThemes
                errorResponse
            }

            assertFalse(TimelessReadsState.updateInterest(failingClient, "mute", "urbanism"))
            assertEquals(emptyList<String>(), inFlightCustom)
            assertEquals(listOf("urbanism"), inFlightMuted)
            assertEquals(listOf("Urbanism"), TimelessReadsState.profile.value.customInterests)
            assertTrue(TimelessReadsState.profile.value.mutedThemes.isEmpty())

            // Now reconcile with an authoritative server profile payload.
            val reconcilingClient = mockk<NetworkClient>()
            val serverResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { responseBody } returns
                        """
                        {
                          "code": 1,
                          "profile": {
                            "boosted_themes": ["Systems"],
                            "muted_themes": ["Urbanism"],
                            "custom_interests": []
                          }
                        }
                        """.trimIndent()
                }
            coEvery { reconcilingClient.post(any(), any<ValueMultimap>()) } returns serverResponse

            assertTrue(TimelessReadsState.updateInterest(reconcilingClient, "mute", "Urbanism"))
            assertEquals(listOf("Urbanism"), TimelessReadsState.profile.value.mutedThemes)
            assertTrue(TimelessReadsState.profile.value.customInterests.isEmpty())
        }

    @Test
    fun sendTelemetryIncludesClampedScrollDepth() =
        runTest {
            val captured = mutableListOf<ValueMultimap>()
            val client = mockk<NetworkClient>()
            val okResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { responseBody } returns """{"code": 1}"""
                }
            coEvery { client.post(any(), any<ValueMultimap>()) } answers {
                captured.add(secondArg())
                okResponse
            }

            TimelessReadsState.sendTelemetry(client, "99999:depth1", dwellMs = 2400L, depth = 0.75f, opened = true)
            TimelessReadsState.sendTelemetry(client, "99999:depth2", dwellMs = 2400L, depth = 1.4f, opened = true)

            assertEquals(2, captured.size)
            val fields0 =
                (captured[0].asFormEncodedRequestBody() as okhttp3.FormBody).let { form ->
                    (0 until form.size).associate { i -> form.name(i) to form.value(i) }
                }
            val fields1 =
                (captured[1].asFormEncodedRequestBody() as okhttp3.FormBody).let { form ->
                    (0 until form.size).associate { i -> form.name(i) to form.value(i) }
                }
            assertEquals("0.750", fields0["depth"])
            assertEquals("1.000", fields1["depth"])
        }

    @Test
    fun readingTimerAccumulatesActiveTimeAcrossTemporaryPausesAndExcludesBackgroundTime() {
        val timer = TimelessReadingTimer()
        timer.start("99999:essay1", nowMs = 1_000L)
        timer.recordDepth(0.25f)

        // Pause after 2s (would be a premature bounce if flushed immediately), stay backgrounded 60s.
        timer.pause(nowMs = 3_000L)
        timer.resume(nowMs = 63_000L)
        timer.recordDepth(0.85f)

        // Finish after another 25s of active reading -> single combined 27s observation, depth 0.85.
        val completed = timer.finish(nowMs = 88_000L)
        assertEquals("99999:essay1", completed?.storyHash)
        assertEquals(27_000L, completed?.elapsedMs)
        assertEquals(0.85f, completed?.maxDepth ?: 0f, 0.001f)

        // Finishing a second time (e.g. onDestroy after onStop) is a no-op.
        assertNull(timer.finish(nowMs = 89_000L))
    }

    @Test
    fun readingTimerSnapshotAndRestoreSurviveProcessRecreation() {
        val timer = TimelessReadingTimer()
        timer.start("99999:essay2", nowMs = 5_000L)
        timer.recordDepth(0.4f)
        timer.pause(nowMs = 17_000L) // 12s read before backgrounding

        val snap = timer.snapshot(nowMs = 20_000L)
        assertEquals("99999:essay2", snap?.storyHash)
        assertEquals(12_000L, snap?.accumulatedMs)
        assertEquals(0.4f, snap?.maxDepth ?: 0f, 0.001f)

        // Activity recreated in new process 10 minutes later; away time is excluded.
        val recreated = TimelessReadingTimer()
        recreated.restore(
            hash = snap!!.storyHash,
            savedAccumulatedMs = snap.accumulatedMs,
            savedMaxDepth = snap.maxDepth,
            nowMs = 620_000L,
        )
        recreated.recordDepth(0.9f)
        val completed = recreated.finish(nowMs = 635_000L)
        assertEquals("99999:essay2", completed?.storyHash)
        assertEquals(27_000L, completed?.elapsedMs)
        assertEquals(0.9f, completed?.maxDepth ?: 0f, 0.001f)
    }

    @Test
    fun readingTimerIdentifiesSameStoryAcrossConfigurationChangeReselect() {
        val timer = TimelessReadingTimer()
        timer.start("99999:essay3", nowMs = 1_000L)
        timer.recordDepth(0.35f)
        timer.pause(nowMs = 4_000L)

        // Configuration change calls onPageSelected with the same story hash: must not flush/reset.
        assertTrue(timer.isTracking("99999:essay3"))
        assertFalse(timer.isTracking("99999:other"))
        timer.resume(nowMs = 4_500L)
        timer.recordDepth(0.8f)

        val completed = timer.finish(nowMs = 19_500L)
        assertEquals("99999:essay3", completed?.storyHash)
        assertEquals(18_000L, completed?.elapsedMs)
        assertEquals(0.8f, completed?.maxDepth ?: 0f, 0.001f)
    }

    @Test
    fun sendTelemetryIncludesSaveAndShareSignalsAndAllowsBriefNewActions() =
        runTest {
            val captured = mutableListOf<Map<String, String>>()
            val client = mockk<NetworkClient>()
            val okResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { responseBody } returns """{"code": 1}"""
                }
            coEvery { client.post(any(), any<ValueMultimap>()) } answers {
                val form = secondArg<ValueMultimap>().asFormEncodedRequestBody() as okhttp3.FormBody
                captured.add((0 until form.size).associate { i -> form.name(i) to form.value(i) })
                okResponse
            }

            // Brief session with no save/share is ignored.
            TimelessReadsState.sendTelemetry(client, "99999:brief0", dwellMs = 200L, saved = false, shared = false)
            // Brief session on an already-saved story (newlyActed=false) is ignored.
            TimelessReadsState.sendTelemetry(
                client,
                "99999:brief1",
                dwellMs = 200L,
                saved = true,
                shared = false,
                newlyActed = false,
            )
            // Brief save-and-leave and brief share-and-leave ARE sent.
            TimelessReadsState.sendTelemetry(client, "99999:save1", dwellMs = 200L, saved = true, shared = false, newlyActed = true)
            TimelessReadsState.sendTelemetry(client, "99999:share1", dwellMs = 150L, saved = false, shared = true, newlyActed = true)

            assertEquals(2, captured.size)
            assertEquals("99999:save1", captured[0]["story_hash"])
            assertEquals("true", captured[0]["saved"])
            assertEquals("false", captured[0]["shared"])
            assertEquals("99999:share1", captured[1]["story_hash"])
            assertEquals("false", captured[1]["saved"])
            assertEquals("true", captured[1]["shared"])
        }

    @Test
    fun readingTimerTracksSaveAndShareActionsAcrossBriefSessionsUnsavesAndRestore() {
        val timer = TimelessReadingTimer()
        TimelessReadsState.attachReadingTimer(timer)
        try {
            // Brief save-and-leave (< 800ms) emits saved=true, newlyActed=true even if a stale Story copy says starred=false.
            timer.start("99999:act1", nowMs = 1_000L, initialSaved = false, initialShared = false)
            TimelessReadsState.recordStorySaved("99999:act1", true)
            timer.syncObservedState("99999:act1", observedSaved = false, observedShared = false)
            val savedBrief = timer.finish(nowMs = 1_250L)
            assertEquals("99999:act1", savedBrief?.storyHash)
            assertTrue(savedBrief?.saved == true)
            assertFalse(savedBrief?.shared == true)
            assertTrue(savedBrief?.newlyActed == true)

            // Save then unsave before leaving briefly cancels the flush.
            timer.start("99999:act2", nowMs = 2_000L, initialSaved = false, initialShared = false)
            TimelessReadsState.recordStorySaved("99999:act2", true)
            TimelessReadsState.recordStorySaved("99999:act2", false)
            assertNull(timer.finish(nowMs = 2_250L))

            // Already-saved essay opened briefly (< 800ms) is ignored, while >= 800ms reports saved=true.
            timer.start("99999:act3", nowMs = 3_000L)
            timer.hydrateBaseline("99999:act3", initialSaved = true, initialShared = false)
            assertNull(timer.finish(nowMs = 3_250L))

            timer.start("99999:act3", nowMs = 4_000L, initialSaved = true, initialShared = false)
            val savedDwell = timer.finish(nowMs = 5_500L)
            assertTrue(savedDwell?.saved == true)
            assertFalse(savedDwell?.newlyActed == true)

            // Share action survives snapshot/restore across process recreation and flushes on brief exit.
            timer.start("99999:act4", nowMs = 6_000L, initialSaved = false, initialShared = false)
            TimelessReadsState.recordStoryShared("99999:act4", true)
            val snap = timer.snapshot(nowMs = 6_200L)!!
            val restored = TimelessReadingTimer()
            restored.restore(
                hash = snap.storyHash,
                savedAccumulatedMs = snap.accumulatedMs,
                savedMaxDepth = snap.maxDepth,
                nowMs = 20_000L,
                savedStartedSaved = snap.startedSaved,
                savedStartedShared = snap.startedShared,
                savedCurrentSaved = snap.saved,
                savedCurrentShared = snap.shared,
                savedBaselineHydrated = snap.baselineHydrated,
            )
            val sharedBrief = restored.finish(nowMs = 20_100L)
            assertEquals("99999:act4", sharedBrief?.storyHash)
            assertTrue(sharedBrief?.shared == true)
            assertTrue(sharedBrief?.newlyActed == true)
        } finally {
            TimelessReadsState.detachReadingTimer(timer)
        }
    }

    @Test
    fun readingTimerSkipsDestroyFlushDuringActivityRecreation() {
        assertFalse(TimelessReadingTimer.shouldFlushOnDestroy(isChangingConfigurations = true, isRecreating = false))
        assertFalse(TimelessReadingTimer.shouldFlushOnDestroy(isChangingConfigurations = false, isRecreating = true))
        assertFalse(TimelessReadingTimer.shouldFlushOnDestroy(isChangingConfigurations = true, isRecreating = true))
        assertTrue(TimelessReadingTimer.shouldFlushOnDestroy(isChangingConfigurations = false, isRecreating = false))
    }

    @Test
    fun timelessReadsExemptsFreeAccountsFromPremiumStorySearchGate() {
        assertFalse(TimelessReadsState.requiresPremiumForStorySearch(FeedSet.timelessReads(), hasSubscription = false))
        assertFalse(TimelessReadsState.requiresPremiumForStorySearch(FeedSet.timelessTheme("ai"), hasSubscription = false))
        assertTrue(TimelessReadsState.requiresPremiumForStorySearch(FeedSet.singleFeed("123"), hasSubscription = false))
        assertFalse(TimelessReadsState.requiresPremiumForStorySearch(FeedSet.singleFeed("123"), hasSubscription = true))
    }

    @Test
    fun coldArchiveRootVisitDefaultsToForYouAndPreservesExplicitTopSelection() {
        try {
            TimelessReadsState.resetForTests()
            // Cold launch: Archive user opens root Timeless Reads (themeSlug == null -> "").
            TimelessReadsState.initializeForFeedSet(null, isArchive = true)
            assertEquals("for_you", TimelessReadsState.filters.value.sort)

            // Explicit Top Saved choice survives subsequent theme and root switches.
            TimelessReadsState.setSort("top")
            TimelessReadsState.initializeForFeedSet("ai", isArchive = true)
            assertEquals("top", TimelessReadsState.filters.value.sort)
            TimelessReadsState.initializeForFeedSet(null, isArchive = true)
            assertEquals("top", TimelessReadsState.filters.value.sort)

            // Cold launch for non-Archive account defaults to Top Saved, and upgrades to For You if
            // account archive status arrives before the user manually picks a sort.
            TimelessReadsState.resetForTests()
            TimelessReadsState.initializeForFeedSet(null, isArchive = false)
            assertEquals("top", TimelessReadsState.filters.value.sort)
            TimelessReadsState.initializeForFeedSet(null, isArchive = true)
            assertEquals("for_you", TimelessReadsState.filters.value.sort)
        } finally {
            TimelessReadsState.resetForTests()
        }
    }

    @Test
    fun initializeForFeedSetPreservesPaginationOnlyOnSameSessionRecreation() {
        try {
            TimelessReadsState.resetForTests()
            TimelessReadsState.initializeForFeedSet("design", isArchive = true, initialQuery = "systems")
            TimelessReadsState.setSort("shuffle")
            TimelessReadsState.recordLoadedHashes(1, listOf("10:aaa", "10:bbb"))
            TimelessReadsState.recordLoadedHashes(2, listOf("10:ccc"))
            val response =
                JsonParser
                    .parseString(
                        """
                        {
                          "is_archive": true,
                          "archive_required": false,
                          "has_more": true,
                          "next_scan_offset": 4800,
                          "stories": []
                        }
                        """.trimIndent(),
                    ).asJsonObject
            TimelessReadsState.captureFromStoriesResponse(response)

            // Theme-change Activity recreation on the same session must preserve continuation state.
            TimelessReadsState.initializeForFeedSet(
                themeSlug = "design",
                isArchive = true,
                initialQuery = "systems",
                preservePagination = true,
            )
            assertEquals(listOf("10:aaa", "10:bbb", "10:ccc"), TimelessReadsState.snapshotLoadedHashes())
            assertEquals(4800, TimelessReadsState.snapshotNextScanOffset())
            assertTrue(TimelessReadsState.snapshotHasMore())

            // Starting a fresh session on the same theme clears continuation state.
            TimelessReadsState.initializeForFeedSet(
                themeSlug = "design",
                isArchive = true,
                initialQuery = "systems",
                preservePagination = false,
            )
            assertTrue(TimelessReadsState.snapshotLoadedHashes().isEmpty())
            assertEquals(0, TimelessReadsState.snapshotNextScanOffset())
            assertFalse(TimelessReadsState.snapshotHasMore())

            // Even with preservePagination=true, switching theme clears stale continuation state.
            TimelessReadsState.recordLoadedHashes(1, listOf("20:ddd"))
            TimelessReadsState.captureFromStoriesResponse(response)
            TimelessReadsState.initializeForFeedSet(
                themeSlug = "ai",
                isArchive = true,
                initialQuery = "systems",
                preservePagination = true,
            )
            assertTrue(TimelessReadsState.snapshotLoadedHashes().isEmpty())
            assertEquals(0, TimelessReadsState.snapshotNextScanOffset())
            assertFalse(TimelessReadsState.snapshotHasMore())
        } finally {
            TimelessReadsState.resetForTests()
        }
    }

    @Test
    fun storyTopicSteeringGatesNonArchiveAndRollsBackOnServerRejection() =
        runTest {
            try {
                TimelessReadsState.resetForTests()
                assertFalse(
                    TimelessReadsState.canSteerStoryTopics(
                        TimelessReadsState.ProfileState(isArchive = false),
                        prefsIsArchive = false,
                    ),
                )
                assertTrue(
                    TimelessReadsState.canSteerStoryTopics(
                        TimelessReadsState.ProfileState(isArchive = false),
                        prefsIsArchive = true,
                    ),
                )
                assertFalse(
                    TimelessReadsState.canSteerStoryTopics(
                        TimelessReadsState.ProfileState(isArchive = false, archiveRequired = true),
                        prefsIsArchive = true,
                    ),
                )

                val networkClient = mockk<NetworkClient>()
                val rejectedResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns """{"code":-1,"archive_required":true,"archive_feature":"interests"}"""
                    }
                coEvery { networkClient.post(any(), any<ValueMultimap>()) } returns rejectedResponse

                val updated = TimelessReadsState.updateInterest(networkClient, "boost", "Systems")
                assertFalse(updated)
                assertTrue(TimelessReadsState.profile.value.boostedThemes.isEmpty())
                assertTrue(TimelessReadsState.profile.value.archiveRequired)
                assertFalse(TimelessReadsState.profile.value.isArchive)
            } finally {
                TimelessReadsState.resetForTests()
            }
        }

    @Test
    fun captureAndDeleteSearchHistoryUpdatesStateAndRollsBackOnError() =
        runTest {
            try {
                TimelessReadsState.resetForTests()
                val seed =
                    """
                    {
                      "is_archive": true,
                      "archive_required": false,
                      "recent_searches": [
                        {"query": "why housing became unaffordable", "semantic_active": true, "result_count": 12},
                        {"query": "Why Housing Became Unaffordable", "semantic_active": true, "result_count": 12},
                        {"query": "typography and book craft", "semantic_active": true, "result_count": 8}
                      ],
                      "stories": []
                    }
                    """.trimIndent()
                TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(seed).asJsonObject)
                assertEquals(
                    listOf("why housing became unaffordable", "typography and book craft"),
                    TimelessReadsState.profile.value.recentSearches,
                )

                val failingClient = mockk<NetworkClient>()
                val errorResponse =
                    mockk<APIResponse> {
                        every { isError } returns true
                        every { responseBody } returns ""
                    }
                coEvery { failingClient.post(any(), any<ValueMultimap>()) } returns errorResponse

                assertFalse(TimelessReadsState.deleteSearchHistory(failingClient, query = "typography and book craft"))
                assertEquals(
                    listOf("why housing became unaffordable", "typography and book craft"),
                    TimelessReadsState.profile.value.recentSearches,
                )

                val okClient = mockk<NetworkClient>()
                val okResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns
                            """{"code":1,"recent_searches":[{"query":"why housing became unaffordable"}]}"""
                    }
                coEvery { okClient.post(any(), any<ValueMultimap>()) } returns okResponse

                assertTrue(TimelessReadsState.deleteSearchHistory(okClient, query = "typography and book craft"))
                assertEquals(
                    listOf("why housing became unaffordable"),
                    TimelessReadsState.profile.value.recentSearches,
                )

                val clearClient = mockk<NetworkClient>()
                val clearResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns """{"code":1,"recent_searches":[]}"""
                    }
                coEvery { clearClient.post(any(), any<ValueMultimap>()) } returns clearResponse

                assertTrue(TimelessReadsState.deleteSearchHistory(clearClient, clearAll = true))
                assertTrue(TimelessReadsState.profile.value.recentSearches.isEmpty())
            } finally {
                TimelessReadsState.resetForTests()
            }
        }

    @Test
    fun setQueryPreservesPaginationWhenNormalizedQueryIsUnchanged() {
        try {
            TimelessReadsState.resetForTests()
            TimelessReadsState.setQuery("cities")
            TimelessReadsState.recordLoadedHashes(1, listOf("10:aaa", "10:bbb"))
            TimelessReadsState.captureFromStoriesResponse(
                JsonParser.parseString(
                    """{"is_archive":true,"archive_required":false,"has_more":true,"next_scan_offset":192,"stories":[]}""",
                ).asJsonObject,
            )

            TimelessReadsState.setQuery("  cities  ")
            assertEquals(listOf("10:aaa", "10:bbb"), TimelessReadsState.snapshotLoadedHashes())
            assertEquals(192, TimelessReadsState.snapshotNextScanOffset())
            assertTrue(TimelessReadsState.snapshotHasMore())

            TimelessReadsState.setQuery("architecture")
            assertTrue(TimelessReadsState.snapshotLoadedHashes().isEmpty())
            assertEquals(0, TimelessReadsState.snapshotNextScanOffset())
            assertFalse(TimelessReadsState.snapshotHasMore())
        } finally {
            TimelessReadsState.resetForTests()
        }
    }

    @Test
    fun resetForAccountChangeClearsPrivateStateAndDiscardsInFlightMutations() =
        runTest {
            try {
                TimelessReadsState.resetForAccountChange()
                val seed =
                    """
                    {
                      "is_archive": true,
                      "archive_required": false,
                      "recent_searches": [{"query": "private search"}],
                      "profile": {
                        "boosted_themes": ["Cities"],
                        "muted_themes": ["Sports"],
                        "custom_interests": ["urbanism"]
                      },
                      "stories": [
                        {
                          "story_hash": "42:abc123",
                          "timeless": {
                            "theme": "cities",
                            "theme_name": "Cities",
                            "reading_minutes": 9,
                            "saves_count": 30,
                            "hook": "How cities grow.",
                            "vote": 1
                          }
                        }
                      ]
                    }
                    """.trimIndent()
                TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(seed).asJsonObject)
                assertEquals(listOf("private search"), TimelessReadsState.profile.value.recentSearches)
                assertEquals(listOf("urbanism"), TimelessReadsState.profile.value.customInterests)
                assertEquals("cities", TimelessReadsState.getStoryMeta("42:abc123")?.theme)

                // Simulate logout/Login As happening while an old delete request is in flight.
                val staleClient = mockk<NetworkClient>()
                val staleResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns """{"code":1,"recent_searches":[{"query":"leaked search"}]}"""
                    }
                coEvery { staleClient.post(any(), any<ValueMultimap>()) } answers {
                    TimelessReadsState.resetForAccountChange()
                    staleResponse
                }

                assertFalse(TimelessReadsState.deleteSearchHistory(staleClient, query = "private search"))
                assertTrue(TimelessReadsState.profile.value.recentSearches.isEmpty())
                assertTrue(TimelessReadsState.profile.value.customInterests.isEmpty())
                assertTrue(TimelessReadsState.profile.value.boostedThemes.isEmpty())
                assertTrue(TimelessReadsState.profile.value.mutedThemes.isEmpty())
                assertFalse(TimelessReadsState.profile.value.isArchive)
                assertNull(TimelessReadsState.getStoryMeta("42:abc123"))

                // A late /timeless/stories response from the old generation must also be dropped.
                val oldGen = TimelessReadsState.currentAccountGeneration()
                TimelessReadsState.resetForAccountChange()
                TimelessReadsState.withStoriesResponseGeneration(oldGen) {
                    TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(seed).asJsonObject)
                }
                assertTrue(TimelessReadsState.profile.value.recentSearches.isEmpty())
                assertTrue(TimelessReadsState.profile.value.customInterests.isEmpty())
                assertNull(TimelessReadsState.getStoryMeta("42:abc123"))
            } finally {
                TimelessReadsState.resetForAccountChange()
            }
        }

    @Test
    fun sendFeedbackRollsBackOptimisticVoteOnNetworkErrorOrException() =
        runTest {
            TimelessReadsState.resetForAccountChange()
            try {
                TimelessReadsState.setLocalVote("55:err1", 0)
                val failClient = mockk<NetworkClient>()
                val errorResponse =
                    mockk<APIResponse> {
                        every { isError } returns true
                        every { responseBody } returns ""
                    }
                coEvery { failClient.post(any(), any<ValueMultimap>()) } returns errorResponse

                assertFalse(TimelessReadsState.sendFeedback(failClient, "55:err1", 1))
                assertEquals(0, TimelessReadsState.getStoryMeta("55:err1")?.userVote)

                val throwingClient = mockk<NetworkClient>()
                coEvery { throwingClient.post(any(), any<ValueMultimap>()) } throws RuntimeException("offline")

                assertFalse(TimelessReadsState.sendFeedback(throwingClient, "55:err1", -1))
                assertEquals(0, TimelessReadsState.getStoryMeta("55:err1")?.userVote)

                val okClient = mockk<NetworkClient>()
                val okResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns """{"code": 1}"""
                    }
                coEvery { okClient.post(any(), any<ValueMultimap>()) } returns okResponse

                assertTrue(TimelessReadsState.sendFeedback(okClient, "55:err1", 1))
                assertEquals(1, TimelessReadsState.getStoryMeta("55:err1")?.userVote)

                // If real story metadata (including a server vote from another device) arrives
                // while a vote POST is in flight, a failed POST must leave the arrived metadata and vote intact.
                val hydratedClient = mockk<NetworkClient>()
                coEvery { hydratedClient.post(any(), any<ValueMultimap>()) } answers {
                    val arrived =
                        """{"stories":[{"story_hash":"55:in_flight","timeless":{"theme":"ai","theme_name":"AI","reading_minutes":12,"saves_count":9,"hook":"Great essay","vote":-1}}]}"""
                    TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(arrived).asJsonObject)
                    errorResponse
                }
                assertFalse(TimelessReadsState.sendFeedback(hydratedClient, "55:in_flight", 1))
                val keptMeta = TimelessReadsState.getStoryMeta("55:in_flight")
                assertEquals("ai", keptMeta?.theme)
                assertEquals(12, keptMeta?.readingMinutes)
                assertEquals(-1, keptMeta?.userVote)
            } finally {
                TimelessReadsState.resetForAccountChange()
            }
        }

    @Test
    fun fetchThemesAndStoriesResponsesPopulateCountsRespectThrottleAndClearOnReset() =
        runTest {
            TimelessReadsState.resetForAccountChange()
            var fakeNowMs = 1_000_000L
            TimelessReadsState.nowMsProvider = { fakeNowMs }
            var listenerCalls = 0
            val listener = Runnable { listenerCalls += 1 }
            TimelessReadsState.addThemeCountsListener(listener)
            try {
                // Non-staff or disabled pref must never invoke /timeless/themes.
                val gatedClient = mockk<NetworkClient>()
                var getCalls = 0
                coEvery { gatedClient.get(any()) } answers {
                    getCalls += 1
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { responseBody } returns
                            """
                            {
                              "code": 1,
                              "themes": [
                                {"slug": "ai", "count": 306},
                                {"slug": "society", "count": 6736},
                                {"slug": "games", "count": 0}
                              ],
                              "formats": [
                                {"slug": "deep-dives", "count": 2379},
                                {"slug": "short-reads", "count": 3710}
                              ]
                            }
                            """.trimIndent()
                    }
                }

                TimelessReadsState.fetchThemesIfNeeded(this, gatedClient, isStaff = false, enabled = true, force = true)
                TimelessReadsState.fetchThemesIfNeeded(this, gatedClient, isStaff = true, enabled = false, force = true)
                assertEquals(0, getCalls)

                assertTrue(TimelessReadsState.fetchThemes(gatedClient, force = false))
                assertEquals(1, getCalls)
                assertEquals(1, listenerCalls)
                assertEquals(306, TimelessReadsState.themeCountForSlug("ai"))
                assertEquals(6736, TimelessReadsState.themeCountForSlug("society"))
                assertEquals(2379, TimelessReadsState.themeCountForSlug("deep-dives"))
                assertEquals("306", TimelessReadsState.formattedThemeCount("ai", java.util.Locale.US))
                assertEquals("6,736", TimelessReadsState.formattedThemeCount("society", java.util.Locale.US))
                assertEquals("2,379", TimelessReadsState.formattedThemeCount("deep-dives", java.util.Locale.US))
                assertNull(TimelessReadsState.formattedThemeCount("games", java.util.Locale.US))

                // Non-forced check inside throttle window does not refetch.
                fakeNowMs += 20_000L
                assertFalse(TimelessReadsState.fetchThemes(gatedClient, force = false))
                assertEquals(1, getCalls)

                // Nested themes payload from /timeless/stories also updates sidebar counts.
                val storiesJson =
                    """
                    {
                      "is_archive": true,
                      "themes": {
                        "total": 10122,
                        "themes": [
                          {"slug": "ai", "count": 412}
                        ],
                        "formats": [
                          {"slug": "deep-dives", "count": 2400}
                        ]
                      },
                      "stories": []
                    }
                    """.trimIndent()
                TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(storiesJson).asJsonObject)
                assertEquals(412, TimelessReadsState.themeCountForSlug("ai"))
                assertEquals(2400, TimelessReadsState.themeCountForSlug("deep-dives"))
                assertEquals(2, listenerCalls)

                // Resetting account clears sidebar counts cleanly.
                TimelessReadsState.resetForAccountChange()
                assertEquals(0, TimelessReadsState.themeCountForSlug("ai"))
                assertNull(TimelessReadsState.formattedThemeCount("ai", java.util.Locale.US))
                assertEquals(3, listenerCalls)
            } finally {
                TimelessReadsState.removeThemeCountsListener(listener)
                TimelessReadsState.nowMsProvider = { System.currentTimeMillis() }
                TimelessReadsState.resetForAccountChange()
            }
        }

    @Test
    fun themeCountColorResCoversLightSepiaDarkAndBlack() {
        val colors =
            setOf(
                TimelessReadsState.themeCountColorRes(ThemeValue.LIGHT),
                TimelessReadsState.themeCountColorRes(ThemeValue.SEPIA),
                TimelessReadsState.themeCountColorRes(ThemeValue.DARK),
                TimelessReadsState.themeCountColorRes(ThemeValue.BLACK),
            )
        assertEquals(4, colors.size)
    }
}
