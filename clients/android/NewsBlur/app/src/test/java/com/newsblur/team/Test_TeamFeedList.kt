package com.newsblur.team

import com.newsblur.domain.FolderHierarchy
import com.newsblur.realtime.RealtimeMessage
import com.newsblur.team.TeamFixture.DEVON
import com.newsblur.util.AppConstants
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_TeamFeedList.kt: how the feed list treats the team's folders (TeamFeedList.kt, FolderHierarchy.kt), the web's
// common/team_feed_list.js, and how the live team:read message is read (RealtimeMessage.kt).
class Test_TeamFeedList {
    private val response = TeamFixture.response(TeamFixture.feedList(rootTitle = "Zebra Desk"))
    private val team = requireNotNull(response.teamState)
    private val folders = response.folders.associateBy { it.flatName() }

    @Test
    fun test_the_teams_folder_is_drawn_above_the_persons_own_whatever_its_name_and_on_no_team_the_order_is_as_before() {
        val pinned = FolderHierarchy(response.folders, team.rootTitle).ordered.map { it.flatName() }
        assertEquals(
            listOf(AppConstants.ROOT_FOLDER, "Zebra Desk", "Zebra Desk ▸ City Hall", "Zebra Desk ▸ Competitors", "Zebra Desk ▸ Schools", "Reading"),
            pinned,
        )
        assertEquals(
            listOf(AppConstants.ROOT_FOLDER, "Reading", "Zebra Desk", "Zebra Desk ▸ City Hall", "Zebra Desk ▸ Competitors", "Zebra Desk ▸ Schools"),
            FolderHierarchy(response.folders, null).ordered.map { it.flatName() },
        )
    }

    @Test
    fun test_the_band_holds_the_teams_folders_and_only_a_team_site_outside_it_carries_the_badge() {
        assertTrue(TeamFeedList.inBand(team, folders.getValue("Zebra Desk")))
        assertTrue(TeamFeedList.inBand(team, folders.getValue("Zebra Desk ▸ Schools")))
        assertFalse(TeamFeedList.inBand(team, folders.getValue("Reading")))
        assertFalse(TeamFeedList.inBand(team, folders.getValue(AppConstants.ROOT_FOLDER)))
        assertFalse(TeamFeedList.inBand(null, folders.getValue("Zebra Desk")))

        assertTrue("MakeUseOf kept in the person's own Reading", TeamFeedList.privateCopy(team, "84", folders.getValue("Reading")))
        assertTrue("Slate at the top of the person's list", TeamFeedList.privateCopy(team, "9", null))
        assertTrue("A personal team site is the team's too", TeamFeedList.privateCopy(team, "103", folders.getValue("Reading")))
        assertFalse(TeamFeedList.privateCopy(team, "84", folders.getValue("Zebra Desk ▸ City Hall")))
        assertFalse(TeamFeedList.privateCopy(team, "373", folders.getValue("Reading")))
        assertFalse(TeamFeedList.privateCopy(null, "84", folders.getValue("Reading")))
    }

    @Test
    fun test_a_team_folder_shows_who_is_assigned_and_a_muted_team_site_who_muted_it() {
        val cityHall = TeamFeedList.teamFolder(team, folders.getValue("Zebra Desk ▸ City Hall"))!!
        assertEquals(listOf("maya", "devon"), TeamFeedList.assignees(team, cityHall).map { it.username })
        assertTrue(TeamFeedList.teamFolder(team, folders.getValue("Zebra Desk"))!!.root)
        assertNull(TeamFeedList.teamFolder(team, folders.getValue("Reading")))

        assertEquals("devon", TeamFeedList.mutedBy(team, "9", active = false))
        assertNull("A site that plays again names nobody", TeamFeedList.mutedBy(team, "9", active = true))
    }

    @Test
    fun test_a_live_team_read_names_its_reader_time_and_stories_whose_hashes_hold_colons() {
        val heard = RealtimeMessage.parse("user:update", listOf("maya", "team:read:24:1796075000:84:55cc21,84:70056a"))
        assertEquals(RealtimeMessage.TeamReader(DEVON, 1796075000L, listOf("84:55cc21", "84:70056a"), unread = false), heard)
        assertEquals(
            true,
            (RealtimeMessage.parse("user:update", listOf("maya", "team:unread:24:1:84:55cc21")) as RealtimeMessage.TeamReader).unread,
        )
        assertNull(RealtimeMessage.parse("user:update", listOf("maya", "team:read:devon:1:84:55cc21")))
        assertEquals(
            "story:read beside it still turns the story read",
            RealtimeMessage.StoryReadState("84:55cc21", true),
            RealtimeMessage.parse("user:update", listOf("maya", "story:read:84:55cc21")),
        )
    }
}
