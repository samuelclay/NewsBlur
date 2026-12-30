package com.newsblur.team

import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.design.AiClassifierPalette
import com.newsblur.team.TeamFixture.DEVON
import com.newsblur.team.TeamFixture.MAYA
import com.newsblur.team.TeamReadStatus.Ago
import com.newsblur.team.TeamReadStatus.CompactMode
import com.newsblur.team.TeamReadStatus.Sentence
import com.newsblur.util.PrefConstants.ThemeValue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale
import java.util.TimeZone

/**
 * Test_TeamQuietStream.kt: JVM unit tests for F4 ("Quiet Status Bar + Conditional Alert Line"),
 * S10 ("Quiet Stream" story header, must-read line, and 0-comment collapse vs >=1 inline comments),
 * and 4-theme AiClassifierPalette resolution across light, sepia, dark, and black.
 */
class Test_TeamQuietStream {
    private val team = TeamFixture.team()

    @Test
    fun test_f4_compact_read_mode_maps_every_sentence_and_title_exposes_team_name() {
        assertEquals(CompactMode.SHARED, TeamReadStatus.compactMode(Sentence.Shared(5)))
        assertEquals(CompactMode.SHARED, TeamReadStatus.compactMode(Sentence.SharedBySite))
        assertEquals(CompactMode.RECEIPTS, TeamReadStatus.compactMode(Sentence.Receipts(3)))
        assertEquals(CompactMode.PERSONAL, TeamReadStatus.compactMode(Sentence.Personal(5)))
        assertEquals(CompactMode.MIXED, TeamReadStatus.compactMode(Sentence.Mixed(2)))
        assertEquals(CompactMode.MIXED, TeamReadStatus.compactMode(Sentence.MixedFolders))
        assertEquals(CompactMode.OWN, TeamReadStatus.compactMode(Sentence.Own(4)))

        assertEquals("Shared", TeamStringsXml.string(TeamText.compactReadModeRes(Sentence.Shared(4))))
        assertEquals("Read receipts", TeamStringsXml.string(TeamText.compactReadModeRes(Sentence.Receipts(4))))
        assertEquals("Personal", TeamStringsXml.string(TeamText.compactReadModeRes(Sentence.Personal(4))))
        assertEquals("Mixed", TeamStringsXml.string(TeamText.compactReadModeRes(Sentence.Mixed(1))))
        assertEquals("Individual", TeamStringsXml.string(TeamText.compactReadModeRes(Sentence.Own(4))))

        val folderBanner = TeamBanners.forFolder(team, listOf("Harbor Dispatch", "City Hall"), MAYA)!!
        assertEquals("Harbor Dispatch", folderBanner.title.team)
        val siteBanner = TeamBanners.forSite(team, "84", MAYA)!!
        assertEquals("Harbor Dispatch", siteBanner.title.team)
    }

    @Test
    fun test_f4_explainer_preserves_full_sentence_assignees_and_schedule_and_skips_blanks() {
        val full =
            TeamBanners.Content(
                title = "Team folder of Harbor Dispatch.",
                sentence = "Training, saved stories and settings here are the team's. You each keep your own read status here.",
                assigned = "Assigned to maya and devon.",
                assignees = team.members.take(2),
                dutyText = "On duty: maya",
                teamName = "Harbor Dispatch",
                compactMode = "Read receipts",
            )
        assertEquals(
            listOf(
                "Training, saved stories and settings here are the team's. You each keep your own read status here.",
                "Assigned to maya and devon.",
                "On duty: maya",
            ),
            TeamBanners.explainerParagraphs(full),
        )

        val quiet =
            full.copy(
                assigned = null,
                dutyText = "   ",
            )
        assertEquals(
            listOf("Training, saved stories and settings here are the team's. You each keep your own read status here."),
            TeamBanners.explainerParagraphs(quiet),
        )
    }

    @Test
    fun test_f4_conditional_alert_strip_stays_hidden_when_calm_and_opens_for_each_active_signal() {
        val calm =
            TeamBanners.Content(
                title = "Team folder of Harbor Dispatch.",
                sentence = "Reads, training and saved stories here are the team's.",
                assigned = null,
                assignees = emptyList(),
                teamName = "Harbor Dispatch",
                compactMode = "Shared",
            )

        assertFalse("Calm folder hides conditional alert strip", TeamBanners.evaluateAlerts(calm).visible)
        assertFalse("Negative count never opens strip", TeamBanners.evaluateAlerts(calm, unackedMustReads = -2).visible)

        val mustRead = TeamBanners.evaluateAlerts(calm, unackedMustReads = 2)
        assertTrue(mustRead.visible)
        assertEquals(2, mustRead.unackedMustReads)
        assertFalse(mustRead.hasScheduleGap)

        val gapNow = TeamBanners.evaluateAlerts(calm.copy(scheduleGapNow = true))
        assertTrue(gapNow.visible)
        assertTrue(gapNow.hasScheduleGap)

        val gapWeekly = TeamBanners.evaluateAlerts(calm.copy(scheduleGapHours = 12.5))
        assertTrue(gapWeekly.visible)
        assertTrue(gapWeekly.hasScheduleGap)

        val shiftEnd = TeamBanners.evaluateAlerts(calm.copy(shiftEndPromptText = "Your shift ends in 15 min · Leave a handoff note"))
        assertTrue(shiftEnd.visible)
        assertTrue(shiftEnd.hasShiftEndPrompt)

        val handoff =
            TeamBanners.evaluateAlerts(
                calm.copy(handoffNote = TeamHandoffNote(id = 7L, folderId = 2L, authorId = DEVON, author = "devon", text = "Watch city budget vote")),
            )
        assertTrue(handoff.visible)
        assertTrue(handoff.hasHandoffNote)

        val rotation = TeamBanners.evaluateAlerts(calm.copy(canHandItOn = true))
        assertTrue(rotation.visible)
        assertTrue(rotation.hasRotationHandOn)

        val presence = TeamBanners.evaluateAlerts(calm.copy(presenceText = "devon is reading this folder now."))
        assertTrue(presence.visible)
        assertTrue(presence.hasPresence)

        val ranked = TeamBanners.evaluateAlerts(calm, rankedForTeam = true)
        assertTrue(ranked.visible)
        assertTrue(ranked.rankedForTeam)
    }

    @Test
    fun test_f4_banner_line_exposes_compact_reach_counts_and_failure_state() {
        val listing =
            NotifyListing.from(
                JsonParser.parseString(
                    """
                    {
                      "rules": [
                        {
                          "rule_id": 42,
                          "place": {"kind": "folder", "folder_id": 2, "folder_path": ["City Hall"]},
                          "trigger": "focus",
                          "audience": "everyone",
                          "phone": true,
                          "browser": false,
                          "email": false,
                          "frequency": "immediately"
                        }
                      ]
                    }
                    """.trimIndent(),
                ).asJsonObject,
            )!!
        val healthyCheckup =
            NotifyCheckup.from(
                JsonParser.parseString(
                    """
                    {
                      "people": [
                        {"user_id": 1, "username": "maya", "cells": {"42": {"cell": "reached", "state": "ok"}}},
                        {"user_id": 2, "username": "devon", "cells": {"42": {"cell": "reached", "state": "ok"}}}
                      ]
                    }
                    """.trimIndent(),
                ).asJsonObject,
            )!!
        val failingCheckup =
            NotifyCheckup.from(
                JsonParser.parseString(
                    """
                    {
                      "people": [
                        {"user_id": 1, "username": "maya", "cells": {"42": {"cell": "reached", "state": "ok"}}},
                        {
                          "user_id": 2,
                          "username": "devon",
                          "cells": {
                            "42": {
                              "cell": "reached",
                              "state": "problem",
                              "channels": {"phone": {"state": "problem", "reason": "no_device"}}
                            }
                          }
                        }
                      ]
                    }
                    """.trimIndent(),
                ).asJsonObject,
            )!!
        val words = TeamNotifyRules.PlaceWords("A site", "Top")
        val now = requireNotNull(TeamDialogRules.parseDate("2026-12-16T15:00:00Z"))
        val fmt = TeamNotifyRules.Formats(TimeZone.getTimeZone("America/Los_Angeles"), Locale.US, now, "MMMM d", "MMMM d, yyyy", "h:mm a")

        val withoutCheckup = TeamRuleEditor.bannerLine(listing, null, listOf(2L, 1L), "City Hall", words, { emptyList() }, fmt)
        assertTrue(withoutCheckup.sends)
        assertNull(withoutCheckup.compactReach)
        assertFalse(withoutCheckup.failing)

        val okLine = TeamRuleEditor.bannerLine(listing, healthyCheckup, listOf(2L, 1L), "City Hall", words, { emptyList() }, fmt)
        assertEquals(2 to 2, okLine.compactReach)
        assertFalse(okLine.failing)

        val failLine = TeamRuleEditor.bannerLine(listing, failingCheckup, listOf(2L, 1L), "City Hall", words, { emptyList() }, fmt)
        assertEquals(1 to 2, failLine.compactReach)
        assertTrue(failLine.failing)
    }

    @Test
    fun test_s10_zero_comments_collapses_and_one_or_more_streams_inline_with_folder_name() {
        val zero = TeamStoryState(comments = 0, commentThread = emptyList(), commentThreadMore = false)
        assertFalse(TeamStoryRules.hasCommentsToStream(zero))

        val allDeleted =
            TeamStoryState(
                comments = 0,
                commentThread = listOf(TeamStoryComment(id = "c1", userId = MAYA, text = "", removed = true)),
            )
        assertFalse(TeamStoryRules.hasCommentsToStream(allDeleted))

        val oneVisible =
            TeamStoryState(
                comments = 1,
                commentThread = listOf(TeamStoryComment(id = "c2", userId = DEVON, text = "Worth a follow-up", createdAt = 1000L)),
            )
        assertTrue(TeamStoryRules.hasCommentsToStream(oneVisible))

        val earlierOnly = TeamStoryState(comments = 0, commentThread = emptyList(), commentThreadMore = true)
        assertTrue(TeamStoryRules.hasCommentsToStream(earlierOnly))

        assertEquals("City Hall", TeamStoryRules.commentFolderLabel(team, "84"))
        assertEquals("Competitors", TeamStoryRules.commentFolderLabel(team, "295"))
        assertEquals("Harbor Dispatch", TeamStoryRules.commentFolderLabel(team, "999999"))
        assertEquals(
            "Comment for City Hall…",
            TeamStringsXml.string(R.string.team_story_comment_for_folder, TeamStoryRules.commentFolderLabel(team, "84")!!),
        )
    }

    @Test
    fun test_s10_must_read_timestamp_ack_flip_and_claim_words() {
        val state =
            TeamStoryState(
                claimedBy = DEVON,
                mustRead = TeamMustRead(by = MAYA, at = 1_700_000_000L, acks = listOf(TeamMustReadAck(MAYA, 1_700_000_000L)), audience = 4),
            )
        assertEquals("devon has this", TeamStoryRules.claimWords(state, team.members, viewerId = MAYA))
        assertEquals("You have this", TeamStoryRules.claimWords(state, team.members, viewerId = DEVON))

        val unacked = TeamStoryRules.mustReadInfo(state, team.members, viewerId = DEVON)!!
        assertFalse(unacked.acked)
        assertEquals(1_700_000_000L, unacked.at)
        assertEquals("1 of 4 got it", unacked.countWords)
        assertEquals("Must read by maya", TeamStringsXml.string(R.string.team_story_must_read_by, unacked.byName))

        val ackedState =
            state.copy(
                mustRead =
                    state.mustRead!!.copy(
                        acks = state.mustRead!!.acks + TeamMustReadAck(DEVON, 1_700_003_120L),
                    ),
            )
        val acked = TeamStoryRules.mustReadInfo(ackedState, team.members, viewerId = DEVON)!!
        assertTrue(acked.acked)
        assertEquals("2 of 4 got it", acked.countWords)

        val elapsed = TeamReadStatus.ago(52 * 60L)
        assertEquals(Ago.Minutes(52), elapsed)
        assertEquals("52m ago", TeamStringsXml.string(R.string.team_time_ago_minutes, (elapsed as Ago.Minutes).count))
        assertEquals("just now", TeamStringsXml.string(R.string.team_time_ago_just_now))
        assertEquals("3h ago", TeamStringsXml.string(R.string.team_time_ago_hours, 3L))
        assertEquals("2d ago", TeamStringsXml.string(R.string.team_time_ago_days, 2L))
    }

    @Test
    fun test_all_four_android_themes_resolve_distinct_f4_and_s10_palette_tokens() {
        val themes = listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)
        val palettes = themes.map { it to AiClassifierPalette.colors(it) }

        assertEquals(4, palettes.map { it.second.statusBarBackground }.toSet().size)
        assertEquals(4, palettes.map { it.second.alertStripBackground }.toSet().size)
        assertEquals(4, palettes.map { it.second.hairline }.toSet().size)
        assertEquals(4, palettes.map { it.second.mustReadAccent }.toSet().size)
        assertEquals(4, palettes.map { it.second.mustReadBorder }.toSet().size)

        for ((theme, colors) in palettes) {
            assertNotNull(colors)
            assertNotEquals("Status bar background and hairline must differ on $theme", colors.statusBarBackground, colors.hairline)
            assertNotEquals("Status bar background and primary text must differ on $theme", colors.statusBarBackground, colors.textPrimary)
            assertNotEquals("Alert strip and must-read accent must differ on $theme", colors.alertStripBackground, colors.mustReadAccent)
            assertNotEquals("Must-read border must be set on $theme", 0, colors.mustReadBorder)
            assertNotEquals("Destructive button background must be set on $theme", 0, colors.destructiveBackground)
            assertNotEquals("Destructive button ink must be set on $theme", 0, colors.destructiveText)
            assertNotEquals("Destructive background and ink must contrast on $theme", colors.destructiveBackground, colors.destructiveText)
        }
    }
}
