package com.newsblur.team

import com.google.gson.JsonParser
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamActivityText.kt: every action the server logs reads as its own sentence in the team's Activity tab
// (TeamActivityText.kt, the web's reader_team.js activity_message), with every name filled in, and Undo is offered
// only on a bulk read whose undo record lasts.
class Test_TeamActivityText {
    private val members =
        listOf(
            TeamPayloadMember(23, "maya", "owner"),
            TeamPayloadMember(24, "devon", "manager"),
            TeamPayloadMember(5, "casey", "member"),
        )

    private fun entry(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
        undoable: Boolean? = null,
        actorId: Long? = 23,
    ) = TeamActivityEntry(1, action, actor, JsonParser.parseString(details).asJsonObject, "2026-12-01 08:00:00", undoable, actorId)

    private fun said(
        action: String,
        details: String = "{}",
        actor: String? = "maya",
        viewer: String = "owner",
        actorId: Long? = 23,
    ) = TeamStringsXml.sentence(TeamActivityText.sentence(entry(action, details, actor, actorId = actorId), members, viewer))

    // Test_TeamActivityText.kt: every action apps/team logs, each TeamActivity.log and Team._end_transfer call, as the
    // web's node/tests/team_dialog.test.js finds them. When the server logs a new action, add it here and give it a
    // sentence in TeamActivityText.kt.
    private val serverActions =
        listOf(
            "comp_ended",
            "comp_started",
            "coverage_stale_days_changed",
            "folder_assignees_changed",
            "folder_audience_changed",
            "folder_created",
            "folder_deleted",
            "folder_icon_changed",
            "folder_moved",
            "folder_read_mode_changed",
            "folder_renamed",
            "invite_revoked",
            "invite_sent",
            "join_link_created",
            "join_link_revoked",
            "member_joined",
            "member_left",
            "member_removed",
            "members_edit_folders_changed",
            "moved_to_team",
            "ownership_transferred",
            "plan_changed",
            "relevance_reset",
            "role_changed",
            "seat_limit_changed",
            "site_added",
            "site_moved",
            "site_muted",
            "site_removed",
            "site_renamed",
            "site_unmuted",
            "sites_marked_read",
            "sites_marked_unread",
            "sites_read_undone",
            "stories_marked_read",
            "team_activated",
            "team_created",
            "team_deactivated",
            "team_renamed",
            "transfer_cancelled",
            "transfer_declined",
            "transfer_expired",
            "transfer_requested",
        )

    @Test
    fun test_every_action_the_server_logs_reads_as_its_own_sentence_with_every_name_filled_in() {
        val details =
            """{"name": "Desk", "old_name": "Newsroom", "email": "casey@example.com", "role": "manager", "user_id": 5,
            "username": "casey", "plan": "team_enterprise", "seat_limit": 25, "old_seat_limit": 10, "seats": 25, "via": "email",
            "replaced": true, "feed_title": "Bayport Ledger", "folder_path": ["City Hall", "Budget"], "old_path": ["Courts"],
            "from_path": [], "audience": "chosen", "user_ids": [1, 5], "usernames": ["maya", "casey"], "icon_type": "emoji",
            "days": 14, "sites": 2, "stories": 3, "teammates": 3, "allowed": true, "undo_id": 40}"""
        val fallback = said("not_an_action", details)
        for (action in serverActions) {
            val sentence = said(action, details)
            assertNotEquals("$action has no sentence of its own", fallback, sentence)
            assertFalse(action, sentence.contains("%") || sentence.contains("null"))
        }
    }

    @Test
    fun test_sentences_read_as_the_web_says_them() {
        assertEquals("maya made the folder Budget inside City Hall", said("folder_created", """{"folder_path": ["City Hall", "Budget"]}"""))
        assertEquals("maya moved the folder Courts to the team's top level folder", said("folder_moved", """{"folder_path": ["Courts"]}"""))
        assertEquals(
            "maya assigned devon, noor to Schools",
            said("folder_assignees_changed", """{"folder_path": ["Schools"], "usernames": ["devon", "noor"]}"""),
        )
        assertEquals(
            "maya muted Bayport Ledger for the team for 1 day",
            said("site_muted", """{"feed_title": "Bayport Ledger", "days": 1}"""),
        )
        assertEquals("maya muted a site for the team", said("site_muted"))
        assertEquals("maya made devon a manager", said("role_changed", """{"role": "manager", "user_id": 24}"""))
        assertEquals("maya removed a teammate", said("member_removed", """{"user_id": 99}"""))
        assertEquals("The request for casey to take over the team ran out", said("transfer_expired", """{"user_id": 5}""", actor = null))
        // Test_TeamActivityText.kt: the owner who changed the team's maximum size is named; staff, or someone who has
        // since left the team, are not.
        assertEquals(
            "maya raised the team's maximum size to 25",
            said("seat_limit_changed", """{"seat_limit": 25, "old_seat_limit": 10}"""),
        )
        assertEquals(
            "The team's maximum size was lowered to 8",
            said("seat_limit_changed", """{"seat_limit": 8, "old_seat_limit": 10}""", actor = null, actorId = null),
        )
        assertEquals(
            "The team's maximum size was raised to 25",
            said("seat_limit_changed", """{"seat_limit": 25, "old_seat_limit": 10}""", actor = "noor", actorId = 99),
        )
        assertEquals("maya marked 3 team sites as read", said("sites_marked_read", """{"sites": 3, "undo_id": 9}"""))
        assertEquals(
            "maya marked 3 stories in 2 team sites as read",
            said("stories_marked_read", """{"stories": 3, "sites": 2, "undo_id": 9}"""),
        )
        assertEquals("Someone left the team", said("member_left", actor = null))
        assertEquals("The team was changed", said("not_an_action", actor = null))
    }

    @Test
    fun test_a_member_reads_what_an_undo_did_to_the_sites_they_see() {
        val details = """{"undo_id": 40, "kind": "read", "sites": 0, "left": 2}"""
        assertEquals(
            "devon undid a mark as read, but the 2 team sites you see were read again since, so they stayed read",
            said("sites_read_undone", details, actor = "devon", viewer = "member"),
        )
        assertEquals(
            "devon tried to undo a change to what was read, but every site had changed again since",
            said("sites_read_undone", details, actor = "devon", viewer = "owner"),
        )
        assertEquals(
            "devon undid marking MetaFilter as read",
            said("sites_read_undone", """{"feed_title": "MetaFilter", "kind": "read"}""", "devon"),
        )
    }

    @Test
    fun test_undo_is_offered_only_on_a_bulk_read_whose_record_lasts_and_asks_by_its_kind() {
        val read = entry("sites_marked_read", """{"undo_id": 36, "sites": 1}""", undoable = true)
        assertTrue(TeamActivityText.offersUndo(read))
        assertEquals(36L, TeamActivityText.undoId(read))
        assertFalse(TeamActivityText.offersUndo(entry("sites_marked_read", """{"undo_id": 36}""", undoable = false)))
        // Test_TeamActivityText.kt: the entry saying it was undone names the same record and offers nothing.
        assertNull(TeamActivityText.undoId(entry("sites_read_undone", """{"undo_id": 36}""", undoable = true)))
        assertEquals(
            "Undo this? Those stories are read again for everyone.",
            TeamStringsXml.string(TeamActivityText.undoQuestion(entry("sites_marked_unread", """{"undo_id": 3}"""))),
        )
        assertEquals(
            "Undo this? Those stories are unread again for everyone, except any read since.",
            TeamStringsXml.string(TeamActivityText.undoQuestion(read)),
        )
    }
}
