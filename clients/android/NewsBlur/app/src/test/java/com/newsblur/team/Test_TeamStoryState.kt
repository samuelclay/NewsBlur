package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonArray
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.domain.Story
import com.newsblur.realtime.RealtimeMessage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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

    @Test
    fun test_mergeTeamStoryJsonPreservesCommentThreadWhenIncomingOmitsIt() {
        val stored =
            """{"claimed_by":1,"comments":1,"comment_thread_more":true,"comment_thread":[{"id":"c1","user_id":1,"text":"First note","created_at":100}]}"""
        val incoming = """{"claimed_by":2,"comments":1}"""

        val merged = TeamStoryRules.mergeTeamStoryJson(stored, incoming)
        val state = TeamStoryState.fromJsonString(merged)
        assertNotNull(state)
        assertEquals(2L, state!!.claimedBy)
        assertEquals(1, state.comments)
        assertTrue(state.commentThreadMore)
        assertEquals(listOf("c1"), state.commentThread.map { it.id })
        assertEquals("First note", state.commentThread.first().text)

        // Comment endpoint returns both team_story (without comment_thread) and comment.
        val addedMerged =
            TeamStoryRules.mergeTeamStoryJson(
                existingJson = merged,
                incomingJson = """{"claimed_by":2,"comments":2}""",
                commentJson = """{"id":"c2","user_id":2,"text":"Reply","created_at":200}""",
            )
        val afterAdd = TeamStoryState.fromJsonString(addedMerged)!!
        assertEquals(2, afterAdd.comments)
        assertTrue(afterAdd.commentThreadMore)
        assertEquals(listOf("c1", "c2"), afterAdd.commentThread.map { it.id })

        val editedMerged =
            TeamStoryRules.mergeTeamStoryJson(
                existingJson = addedMerged,
                incomingJson = """{"claimed_by":2,"comments":2}""",
                commentJson = """{"id":"c2","user_id":2,"text":"Reply edited","created_at":200,"edited_at":250}""",
            )
        val afterEdit = TeamStoryState.fromJsonString(editedMerged)!!
        assertEquals(2, afterEdit.comments)
        assertEquals("Reply edited", afterEdit.commentThread.last().text)

        val deletedMerged =
            TeamStoryRules.mergeTeamStoryJson(
                existingJson = editedMerged,
                incomingJson = """{"claimed_by":2,"comments":1}""",
                commentJson = """{"id":"c2","user_id":2,"text":"","created_at":200,"removed":true}""",
            )
        val afterDelete = TeamStoryState.fromJsonString(deletedMerged)!!
        assertEquals(1, afterDelete.comments)
        assertTrue(afterDelete.commentThread.last().removed)
    }

    @Test
    fun test_earlierCommentsPassesBeforeOldestIdPrependsAndKeepsTotalCount() {
        val existingJson =
            """{"comments":30,"comment_thread_more":true,"comment_thread":[
                {"id":"c11","user_id":1,"text":"Eleventh","created_at":110},
                {"id":"c12","user_id":2,"text":"Twelfth","created_at":120}
            ]}"""
        val existingState = TeamStoryState.fromJsonString(existingJson)

        val req = TeamStoryRules.earlierCommentsRequest("42:abc", existingState)
        assertEquals("/team/stories/comments", req.path)
        assertTrue(("story_hash" to "42:abc") in req.params)
        assertTrue(("before" to "c11") in req.params)

        // Empty thread omits `before`.
        val emptyReq = TeamStoryRules.earlierCommentsRequest("42:abc", TeamStoryState(comments = 5))
        assertFalse(emptyReq.params.any { it.first == "before" })

        val olderPage =
            JsonParser
                .parseString(
                    """[
                        {"id":"c9","user_id":1,"text":"Ninth","created_at":90},
                        {"id":"c10","user_id":2,"text":"Tenth","created_at":100},
                        {"id":"c11","user_id":1,"text":"Eleventh dup","created_at":110}
                    ]""",
                ).asJsonArray
        val updatedJson = TeamStoryRules.prependCommentsIntoJson(existingJson, olderPage, hasMore = false)
        val updated = TeamStoryState.fromJsonString(updatedJson)!!
        assertEquals("Total comment count must stay 30 rather than shrinking to page size", 30, updated.comments)
        assertFalse(updated.commentThreadMore)
        assertEquals(listOf("c9", "c10", "c11", "c12"), updated.commentThread.map { it.id })
    }

    @Test
    fun test_saveNoteRequestPreservesTagsAndHighlightsAndStoryParsesUserNotes() {
        val story =
            Gson().fromJson(
                """{"story_hash":"10:xyz","story_feed_id":"10","user_notes":"Check Q4 numbers","user_tags":["Follow up","Urgent"],"highlights":["Key quote"]}""",
                Story::class.java,
            )
        assertEquals("Check Q4 numbers", story.userNotes)
        assertEquals(listOf("Follow up", "Urgent"), story.userTags.toList())
        assertEquals(listOf("Key quote"), story.highlights.toList())

        val req =
            TeamStoryRules.saveNoteRequest(
                storyHash = story.storyHash,
                feedId = story.feedId,
                note = "Updated note",
                userTags = story.userTags,
                highlights = story.highlights,
            )
        assertEquals("/reader/mark_story_as_starred", req.path)
        assertTrue(("story_id" to "10:xyz") in req.params)
        assertTrue(("feed_id" to "10") in req.params)
        assertTrue(("user_notes" to "Updated note") in req.params)
        assertTrue(("user_tags[]" to "Follow up") in req.params)
        assertTrue(("user_tags[]" to "Urgent") in req.params)
        assertTrue(("highlights[]" to "Key quote") in req.params)
    }

    @Test
    fun test_readingTogetherCopyUsesStringsXmlAndSupportsNonEnglishLookup() {
        val xmlStrings =
            object : TeamStoryStrings {
                override fun string(
                    id: Int,
                    vararg args: Any,
                ): String = TeamStringsXml.string(id, *args)

                override fun plural(
                    id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String = TeamStringsXml.plural(id, quantity, *args)
            }

        assertEquals("In review", TeamStoryRules.statusLabel("in_review", xmlStrings))
        assertEquals("Someone is on it", TeamStoryRules.statusHint("in_review", xmlStrings))
        assertEquals("devon has this", TeamStoryRules.claimWords(TeamStoryState(claimedBy = 2L), members, 1L, strings = xmlStrings))
        assertEquals(
            "Sent to devon",
            TeamStoryRules.assignmentWords(TeamStoryState(assignee = 2L, assignedBy = 1L, handed = true), members, 1L, strings = xmlStrings)?.short,
        )
        assertEquals(
            "You, due today",
            TeamStoryRules.assignmentWords(
                TeamStoryState(assignee = 1L, due = "2026-12-16"),
                members,
                1L,
                todayYmd = "2026-12-16",
                locale = Locale.US,
                strings = xmlStrings,
            )?.short,
        )
        assertEquals(
            "1 of 3 got it",
            TeamStoryRules.mustReadInfo(
                TeamStoryState(mustRead = TeamMustRead(by = 1L, acks = listOf(TeamMustReadAck(1L)), audience = 3)),
                members,
                2L,
                strings = xmlStrings,
            )?.countWords,
        )
        assertEquals(
            "Must read, you got it",
            TeamStoryRules.rowSummary(
                TeamStoryState(mustRead = TeamMustRead(by = 2L, acks = listOf(TeamMustReadAck(1L)), audience = 2)),
                members,
                1L,
                strings = xmlStrings,
            )?.words?.first()?.text,
        )
        assertEquals("devon is reading this folder now.", TeamStoryRules.presenceLineText(listOf(2L), members, strings = xmlStrings))
        assertEquals(
            "devon and alex are reading City Hall now",
            TeamStoryRules.presenceLineText(listOf(2L, 3L), members, folderName = "City Hall", strings = xmlStrings),
        )
        assertEquals(
            "Nothing was sent to you or flagged for you since earlier. The team read 1 story meanwhile.",
            TeamStoryRules.whileAwayEmptyText(TeamStringsXml.string(R.string.team_while_away_earlier), 1, xmlStrings),
        )
        assertEquals(
            "Nothing was sent to you or flagged for you since earlier. The team read 4 stories meanwhile.",
            TeamStoryRules.whileAwayEmptyText(TeamStringsXml.string(R.string.team_while_away_earlier), 4, xmlStrings),
        )
        assertEquals("Nothing new for you since earlier.", TeamStoryRules.whileAwayEmptyText(TeamStringsXml.string(R.string.team_while_away_earlier), 0, xmlStrings))
        assertEquals(listOf("Editorial", "Faces", "Hands", "Symbols"), TeamStoryRules.EMOJI_GROUPS.map { it.label(xmlStrings) })

        // Verify custom localized lookup actually replaces English output.
        val fakeSpanish =
            object : TeamStoryStrings {
                override fun string(
                    id: Int,
                    vararg args: Any,
                ): String =
                    when (id) {
                        R.string.team_story_status_in_review -> "En revisión"
                        R.string.team_story_claimed_by -> "%1\$s tiene esto".format(args[0])
                        R.string.team_story_emoji_group_work -> "Editorial ES"
                        else -> xmlStrings.string(id, *args)
                    }

                override fun plural(
                    id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String = xmlStrings.plural(id, quantity, *args)
            }
        assertEquals("En revisión", TeamStoryRules.statusLabel("in_review", fakeSpanish))
        assertEquals("devon tiene esto", TeamStoryRules.claimWords(TeamStoryState(claimedBy = 2L), members, 1L, strings = fakeSpanish))
        assertEquals("Editorial ES", TeamStoryRules.EMOJI_GROUPS.first().label(fakeSpanish))
    }
}
