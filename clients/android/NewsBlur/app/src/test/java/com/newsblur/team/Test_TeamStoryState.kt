package com.newsblur.team

import com.google.gson.JsonParser
import com.newsblur.realtime.RealtimeMessage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Locale

/**
 * Test_TeamStoryState.kt: JVM unit tests for Reading together (Step 17 A1–A3) — story row summaries, due states,
 * must-read acknowledgement counts, @mention parsing/extraction/autocomplete, comment merging (including JSON merge
 * for cached SQLite stories), presence window + personal-folder suppression, while-away empty state, realtime
 * parsers, and Activity log sentences for must-read flags.
 */
class Test_TeamStoryState {
    private val members =
        listOf(
            TeamMember(1L, "maya", null),
            TeamMember(2L, "devon", null),
            TeamMember(3L, "alex", null),
        )

    @Test
    fun test_rowSummaryOrdersWordsAndAppendsCounts() {
        val state =
            TeamStoryState(
                claimedBy = 2L,
                assignee = 1L,
                assignedBy = 2L,
                due = "2026-12-16",
                status = "in_review",
                mustRead = TeamMustRead(by = 2L, at = 1000L, acks = listOf(TeamMustReadAck(2L, 1000L)), audience = 3),
                reactions = mapOf("👍" to listOf(1L, 2L), "🔥" to listOf(3L)),
                comments = 2,
                commentThread = listOf(TeamStoryComment(id = "c1", userId = 2L, text = "Check @maya", mentions = listOf(1L), createdAt = 100L)),
            )

        val summary = TeamStoryRules.rowSummary(state, members, viewerId = 1L, todayYmd = "2026-12-16", locale = Locale.US)
        assertNotNull(summary)
        assertEquals(listOf("Must read", "devon has this", "You, due today", "In review"), summary!!.words.map { it.text })
        assertEquals(TeamStoryRules.WordTone.MUST, summary.words.first().tone)
        assertEquals(3, summary.counts.size)
        assertEquals("👍", summary.counts[0].emoji)
        assertEquals(2, summary.counts[0].count)
        assertTrue(summary.counts[2].isComments)
        assertTrue(summary.counts[2].mentioned)
        assertEquals(2, summary.counts[2].count)
    }

    @Test
    fun test_dueStateDetectsOverdueTodayTomorrowLaterAndDone() {
        assertEquals(TeamStoryRules.DueState.OVERDUE, TeamStoryRules.dueState("2026-12-15", null, "2026-12-16"))
        assertEquals(TeamStoryRules.DueState.TODAY, TeamStoryRules.dueState("2026-12-16", null, "2026-12-16"))
        assertEquals(TeamStoryRules.DueState.TOMORROW, TeamStoryRules.dueState("2026-12-17", null, "2026-12-16"))
        assertEquals(TeamStoryRules.DueState.LATER, TeamStoryRules.dueState("2026-12-20", null, "2026-12-16"))
        assertEquals(TeamStoryRules.DueState.DONE, TeamStoryRules.dueState("2026-12-15", 1700000000L, "2026-12-16"))
    }

    @Test
    fun test_mustReadCountsAcksAndWaitingViewers() {
        val state =
            TeamStoryState(
                mustRead = TeamMustRead(by = 1L, at = 100L, acks = listOf(TeamMustReadAck(1L, 100L)), audience = 3),
            )
        val info = TeamStoryRules.mustReadInfo(state, members, viewerId = 2L, siteViewerIds = listOf(1L, 2L, 3L))
        assertNotNull(info)
        assertEquals(false, info!!.acked)
        assertEquals(1, info.count)
        assertEquals(3, info.total)
        assertEquals("1 of 3 got it", info.countWords)
        assertEquals(listOf(2L, 3L), info.waitingIds)
    }

    @Test
    fun test_mentionsParsingExtractionAndActiveAutocompleteQuery() {
        val segs = TeamStoryRules.parseMentions("Ping @maya, @unknown and @devon!", members, viewerId = 1L)
        val active = segs.filter { it.isMention && it.isActive }
        assertEquals(listOf("@maya", "@devon"), active.map { it.text })
        assertTrue(active.first().isYou)
        assertEquals(listOf(1L, 2L), TeamStoryRules.extractMentionIds("Hi @maya and @devon and @maya", members, viewerId = 2L))

        val query = TeamStoryRules.activeMentionQuery("Looking at this @ma")
        assertNotNull(query)
        assertEquals("ma", query!!.query)
        assertEquals(16, query.start)
        assertNull(TeamStoryRules.activeMentionQuery("email@example.com"))
    }

    @Test
    fun test_mergeCommentIntoJsonUpdatesThreadAndCount() {
        val initial = """{"claimed_by":2,"comments":0,"comment_thread":[]}"""
        val added = TeamStoryRules.mergeCommentIntoJson(initial, """{"id":"c1","user_id":1,"text":"Look","created_at":100}""")
        val state1 = TeamStoryState.fromJsonString(added)
        assertNotNull(state1)
        assertEquals(1, state1!!.comments)
        assertEquals(listOf("c1"), state1.commentThread.map { it.id })

        val edited = TeamStoryRules.mergeCommentIntoJson(added, """{"id":"c1","user_id":1,"text":"Look closer","created_at":100,"edited_at":120}""")
        val state2 = TeamStoryState.fromJsonString(edited)
        assertEquals(1, state2!!.comments)
        assertEquals("Look closer", state2.commentThread.first().text)

        val deleted = TeamStoryRules.mergeCommentIntoJson(edited, """{"id":"c1","user_id":1,"text":"","created_at":100,"removed":true}""")
        val state3 = TeamStoryState.fromJsonString(deleted)
        assertEquals(0, state3!!.comments)
        assertTrue(state3.commentThread.first().removed)
    }

    @Test
    fun test_presenceWindowViewerAndPersonalFolderSuppression() {
        val now = 1000L
        val presence =
            mapOf(
                1L to TeamPresenceEntry("folder:42", now - 10L),
                2L to TeamPresenceEntry("folder:42", now - 60L),
                3L to TeamPresenceEntry("folder:42", now - 400L),
            )
        assertEquals(listOf(2L), TeamStoryRules.presenceForFolder(42L, presence, viewerId = 1L, nowSeconds = now, readMode = TeamState.MODE_SHARED))
        assertEquals(emptyList<Long>(), TeamStoryRules.presenceForFolder(42L, presence, viewerId = 1L, nowSeconds = now, readMode = TeamState.MODE_PERSONAL))
        assertEquals("devon is reading this folder now.", TeamStoryRules.presenceLineText(listOf(2L), members))
    }

    @Test
    fun test_realtimeMessageParsesAllSixReadingTogetherEvents() {
        val story = RealtimeMessage.parse("user:update", listOf("sam", """team:story:123:abc:{"claimed_by":2}"""))
        assertEquals(RealtimeMessage.TeamStory("123:abc", """{"claimed_by":2}"""), story)

        val comment = RealtimeMessage.parse("user:update", listOf("sam", """team:comment:123:abc:{"id":"c1","user_id":2}"""))
        assertEquals(RealtimeMessage.TeamComment("123:abc", """{"id":"c1","user_id":2}"""), comment)

        val notice = RealtimeMessage.parse("user:update", listOf("sam", """team:notice:{"kind":"mention"}"""))
        assertEquals(RealtimeMessage.TeamNotice("""{"kind":"mention"}"""), notice)

        val seen = RealtimeMessage.parse("user:update", listOf("sam", "team:notices_seen"))
        assertEquals(RealtimeMessage.TeamNoticesSeen, seen)

        val presence = RealtimeMessage.parse("user:update", listOf("sam", "team:presence:2:folder:9:1700000500"))
        assertEquals(RealtimeMessage.TeamPresence(2L, "folder:9", 1700000500L), presence)

        val awaySome = RealtimeMessage.parse("user:update", listOf("sam", "team:away:1700000100"))
        assertEquals(RealtimeMessage.TeamAway(1700000100L), awaySome)

        val awayNone = RealtimeMessage.parse("user:update", listOf("sam", "team:away:none"))
        assertEquals(RealtimeMessage.TeamAway(null), awayNone)
    }

    @Test
    fun test_activityTextReadsMustReadSentences() {
        val flagged =
            TeamActivityEntry(
                1L,
                "story_must_read",
                "maya",
                JsonParser.parseString("""{"story_title":"Budget vote"}""").asJsonObject,
                "2026-12-16 08:00:00",
            )
        val cleared =
            TeamActivityEntry(
                2L,
                "story_must_read_cleared",
                "maya",
                JsonParser.parseString("""{"story_title":"Budget vote"}""").asJsonObject,
                "2026-12-16 08:05:00",
            )
        assertEquals("maya marked Budget vote as must read", TeamStringsXml.sentence(TeamActivityText.sentence(flagged, emptyList(), "owner")))
        assertEquals("maya cleared the must read flag on Budget vote", TeamStringsXml.sentence(TeamActivityText.sentence(cleared, emptyList(), "owner")))
    }
}
