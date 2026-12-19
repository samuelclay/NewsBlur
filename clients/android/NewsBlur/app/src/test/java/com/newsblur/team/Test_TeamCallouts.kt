package com.newsblur.team

import android.content.Context
import android.content.Intent
import android.view.Menu
import android.view.MenuItem
import androidx.fragment.app.FragmentManager
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.delegate.FeedMenuPopover
import com.newsblur.domain.Folder
import com.newsblur.service.SyncServiceState
import com.newsblur.team.TeamMenus.Key
import com.newsblur.team.TeamMenus.Kind
import com.newsblur.team.TeamMenus.Menu.Extra
import com.newsblur.team.TeamMenus.Place
import com.newsblur.util.FeedUtils
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.unmockkConstructor
import io.mockk.verify
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// Test_TeamCallouts.kt: the callouts that lead an account on no team to the premium screen's "For teams" row
// (TeamCallouts.kt, the web's common/team_plans.js shows_callouts): the line under the Premium Pro card and "Share this
// folder with a team" in a folder's menu (TeamMenuActions.kt addCallout, FolderListFragment.java).
//
// The ways it can fail, listed before its code: the owner, a manager or a member of a team sees a callout; an account
// whose team facts aren't known yet (before the first feed list after a sign in, or signed out), or one on a server
// without team plans, sees one; a row that is no folder has the item; a team folder has it, or an editor's own folder
// has it beside Move to team; pressing it does nothing on no team, where the team menu's actions read a team first, or
// opens the premium screen without the "For teams" row in view; the feed list's popover never draws it; and the
// F-Droid build's callout leads to the plain premium page (Test_FdroidTeamCallout.kt).
class Test_TeamCallouts {
    // Test_TeamCallouts.kt: the profile's team fields as the feed list sends them (apps/team/models.py
    // team_plan_fields), read back as the app keeps them between loads (PrefsRepo.kt).
    private fun viewer(
        plan: String? = null,
        role: String? = null,
        ownedInactive: String? = null,
    ): TeamPlanViewer {
        fun quoted(value: String?) = value?.let { "\"$it\"" } ?: "null"
        val profile =
            JsonParser.parseString(
                """{"is_pro": ${plan != null}, "team_plan": ${quoted(plan)}, "team_role": ${quoted(role)},
                "team_owned_inactive_plan": ${quoted(ownedInactive)},
                "team_rates": {"version": 1, "currency": "usd", "team": {"base_cents": 4900, "teammate_cents": 600}},
                "team_plans_url": "https://newsblur.example/?next=premium&plan=teams"}""",
            ) as JsonObject
        return TeamPlanViewer.parse(TeamPlanViewer.from(profile).toJson())
    }

    private val onNoTeam = viewer()
    private val owner = TeamFixture.team()

    private fun folder(
        name: String,
        vararg parents: String,
    ) = Folder().apply {
        this.name = name
        this.parents = listOf(com.newsblur.util.AppConstants.ROOT_FOLDER) + parents
    }

    @Before fun setUp() = TeamStateStore.clear()

    @After fun tearDown() = TeamStateStore.clear()

    @Test fun test_the_owner_a_manager_or_a_member_of_a_team_sees_no_callout() {
        assertTrue("An account on no team sees them", TeamCallouts.shown(onNoTeam, teamInFeedList = false))
        for (role in listOf("owner", "manager", "member")) {
            assertFalse(role, TeamCallouts.shown(viewer("team", role), teamInFeedList = false))
            assertFalse(role, TeamCallouts.shown(viewer("team_enterprise", role), teamInFeedList = false))
        }
        // Test_TeamCallouts.kt: the owner of a team whose plan ended has no team plan, and sees them, as on the web.
        assertTrue(TeamCallouts.shown(viewer(ownedInactive = "team"), teamInFeedList = false))
    }

    @Test fun test_no_callout_shows_before_a_feed_list_has_said_or_from_a_server_without_team_plans() {
        // Test_TeamCallouts.kt: nothing kept, as before the first feed list after a sign in, and after a sign out.
        assertFalse(TeamCallouts.shown(TeamPlanViewer.parse(null), teamInFeedList = false))
        // Test_TeamCallouts.kt: a server without team plans sends none of their fields.
        val older = TeamPlanViewer.parse(TeamPlanViewer.from(JsonParser.parseString("""{"is_pro": false}""") as JsonObject).toJson())
        assertFalse(TeamCallouts.shown(older, teamInFeedList = false))
        assertTrue(TeamCallouts.shown(onNoTeam, teamInFeedList = false))
    }

    @Test fun test_the_folder_item_is_on_a_folder_of_ones_own_and_never_on_a_row_that_is_no_folder() {
        assertTrue(TeamCallouts.inFolderMenu(onNoTeam, team = null, folder = folder("Reading")))
        assertTrue(TeamCallouts.inFolderMenu(onNoTeam, team = null, folder = folder("Local", "Reading")))
        assertFalse("A row that is no folder", TeamCallouts.inFolderMenu(onNoTeam, team = null, folder = null))
    }

    @Test fun test_on_a_team_no_folder_has_the_callout_so_it_never_shows_beside_move_to_team() {
        val reading = folder("Reading")
        val cityHall = folder("City Hall", "Harbor Dispatch")
        assertNotNull("City Hall is a team folder", TeamFeedList.teamFolder(owner, cityHall))
        // Test_TeamCallouts.kt: the owner's own folder has Move to team, from the feed list's team keys.
        assertEquals(Extra(listOf(Key.MOVE_TO_TEAM)), TeamMenus.menu(Kind.FOLDER, Place(owner, TeamFeedList.teamFolder(owner, reading))))

        // Test_TeamCallouts.kt: whatever the profile says, a feed list with a team gives no folder the callout: an
        // owner whose profile still reads as on no team gets Move to team alone.
        for (profile in listOf(viewer("team", "owner"), onNoTeam)) {
            assertFalse(TeamCallouts.inFolderMenu(profile, owner, reading))
            assertFalse(TeamCallouts.inFolderMenu(profile, owner, cityHall))
        }
    }

    @Test fun test_pressing_the_item_on_no_team_opens_the_premium_screen_at_the_for_teams_row() {
        mockkConstructor(Intent::class)
        try {
            every { anyConstructed<Intent>().putExtra(any<String>(), any<Boolean>()) } answers { self as Intent }
            val context = mockk<Context>(relaxed = true)

            assertTrue("The feed list hands the item to TeamMenuActions.kt", TeamMenuActions.handles(R.id.menu_team_callout))
            TeamMenuActions.perform(
                context,
                mockk<FragmentManager>(relaxed = true),
                R.id.menu_team_callout,
                folder("Reading"),
                null,
                mockk<FeedUtils>(relaxed = true),
                mockk<SyncServiceState>(relaxed = true),
            )

            verify { anyConstructed<Intent>().putExtra(TeamCallouts.EXTRA_SHOW_TEAM_PLANS, true) }
            verify(exactly = 1) { context.startActivity(any()) }
        } finally {
            unmockkConstructor(Intent::class)
        }
    }

    @Test fun test_the_feed_lists_popover_draws_the_item() {
        // Test_TeamCallouts.kt: the popover draws only the items it knows (FeedMenuPopover.kt), so a menu holding the
        // callout alone must still have something to show.
        val item = mockk<MenuItem> { every { isVisible } returns true }
        val menu =
            mockk<Menu> {
                every { findItem(any()) } returns null
                every { findItem(R.id.menu_team_callout) } returns item
            }
        assertTrue(FeedMenuPopover.hasVisibleActions(menu))
    }
}
