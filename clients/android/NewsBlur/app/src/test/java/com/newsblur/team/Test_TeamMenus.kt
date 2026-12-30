package com.newsblur.team

import com.newsblur.R
import com.newsblur.team.TeamMenus.Key
import com.newsblur.team.TeamMenus.Kind
import com.newsblur.team.TeamMenus.Menu
import com.newsblur.team.TeamMenus.Place
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

// Test_TeamMenus.kt: which menu each feed list row gets on a team (TeamMenus.kt, the web's team_feed_list.js menu) for
// the owner, a manager, a member while the team lets members edit and while it doesn't, and an account on no team; and
// the texts those menus show.
class Test_TeamMenus {
    // Test_TeamMenus.kt: the feed list as each demo account reads it. Who may change the folders is the server's
    // can_edit, never the role: a member edits while the team lets members edit.
    private fun teamAs(
        role: String,
        canEdit: Boolean,
    ): TeamState =
        TeamFixture.team(
            TeamFixture.feedList(
                teamFolders =
                    TeamFixture.TEAM_FOLDERS
                        .replace("\"role\": \"owner\"", "\"role\": \"$role\"")
                        .replace("\"can_edit\": true, \"root\": true", "\"can_edit\": $canEdit, \"root\": true"),
            ),
        )

    private val owner = teamAs("owner", canEdit = true)
    private val manager = teamAs("manager", canEdit = true)
    private val memberEditing = teamAs("member", canEdit = true)
    private val memberReading = teamAs("member", canEdit = false)

    private fun TeamState.folder(title: String?): TeamFolder = requireNotNull(folderAtPath(listOfNotNull("Harbor Dispatch", title)))

    private val editorFolderMenu =
        Menu.Items(
            listOf(
                Key.MARK_READ,
                Key.TEAM_ADD_SITE,
                Key.TEAM_ADD_FOLDER,
                Key.SEPARATOR,
                Key.FOLDER_SETTINGS,
                Key.TEAM_SETTINGS,
                Key.TEAM_NOTIFICATIONS,
                Key.SEPARATOR,
                Key.TEAM_MOVE,
                Key.TEAM_RENAME,
                Key.TEAM_DELETE,
            ),
        )

    private val siteReadItems =
        listOf(
            Key.MARK_READ,
            Key.RELOAD,
            Key.SEPARATOR,
            Key.STATS,
            Key.SITE_SETTINGS,
            Key.TEAM_NOTIFICATIONS,
            Key.NOTIFICATIONS,
            Key.SEPARATOR,
            Key.TEAM_NOTE,
            Key.TRAIN,
            Key.MUTE,
            Key.RENAME,
            Key.SEPARATOR,
        )

    @Test
    fun test_an_account_on_no_team_keeps_every_menu_as_it_is() {
        assertNull(TeamMenus.menu(Kind.FOLDER, Place(team = null, folder = null)))
        assertNull(TeamMenus.menu(Kind.SITE, Place(team = null, folder = null)))
        assertNull(TeamMenus.menu(Kind.SITE, Place(team = null, folder = null, teamSite = true)))
    }

    @Test
    fun test_editors_change_team_folders_but_never_move_rename_or_delete_the_top_level_folder() {
        for (team in listOf(owner, manager, memberEditing)) {
            assertEquals(editorFolderMenu, TeamMenus.menu(Kind.FOLDER, Place(team, team.folder("City Hall"))))
            assertEquals(
                Menu.Items(editorFolderMenu.keys.take(7)),
                TeamMenus.menu(Kind.FOLDER, Place(team, team.folder(null))),
            )
        }
    }

    @Test
    fun test_a_member_who_cant_edit_reads_team_folders_and_is_told_who_manages_them() {
        val expected = Menu.Items(listOf(Key.MARK_READ, Key.SEPARATOR, Key.FOLDER_SETTINGS, Key.TEAM_NOTIFICATIONS, Key.SEPARATOR, Key.MANAGED))
        assertEquals(expected, TeamMenus.menu(Kind.FOLDER, Place(memberReading, memberReading.folder("City Hall"))))
        assertEquals(expected, TeamMenus.menu(Kind.FOLDER, Place(memberReading, memberReading.folder(null))))

        val managed =
            TeamMenus
                .entries(
                    expected.keys,
                    Kind.FOLDER,
                    Place(memberReading, memberReading.folder(null)),
                    true,
                    true,
                    null,
                ).last()
        assertEquals(R.string.team_menu_managed_folders, managed.subtitle)
        // Test_TeamMenus.kt: it opens the team dialog, which says who manages the team's folders.
        assertEquals(true, managed.enabled)
    }

    @Test
    fun test_only_editors_get_move_to_team_on_their_own_folders_and_sites() {
        for (team in listOf(owner, manager, memberEditing)) {
            assertEquals(Menu.Extra(listOf(Key.MOVE_TO_TEAM)), TeamMenus.menu(Kind.FOLDER, Place(team, folder = null)))
            assertEquals(Menu.Extra(listOf(Key.MOVE_TO_TEAM)), TeamMenus.menu(Kind.SITE, Place(team, folder = null, teamSite = false)))
        }
        assertNull(TeamMenus.menu(Kind.FOLDER, Place(memberReading, folder = null)))
        assertNull(TeamMenus.menu(Kind.SITE, Place(memberReading, folder = null, teamSite = false)))

        val folderEntry = TeamMenus.entries(listOf(Key.MOVE_TO_TEAM), Kind.FOLDER, Place(owner, null), false, true, null).single()
        assertEquals(R.string.team_menu_move_folder_to_team_detail, folderEntry.subtitle)
        assertEquals(listOf("Harbor Dispatch"), folderEntry.subtitleArgs)
    }

    @Test
    fun test_a_team_site_in_a_team_folder_is_moved_and_removed_by_editors_and_managed_for_everyone_else() {
        for (team in listOf(owner, manager, memberEditing)) {
            assertEquals(
                Menu.Items(siteReadItems + listOf(Key.TEAM_CHANGE_FOLDERS, Key.TEAM_REMOVE)),
                TeamMenus.menu(Kind.SITE, Place(team, team.folder("City Hall"), teamSite = true)),
            )
        }
        assertEquals(
            Menu.Items(siteReadItems + Key.MANAGED),
            TeamMenus.menu(Kind.SITE, Place(memberReading, memberReading.folder("City Hall"), teamSite = true)),
        )

        val keys = (TeamMenus.menu(Kind.SITE, Place(owner, owner.folder("City Hall"), teamSite = true)) as Menu.Items).keys
        val remove = TeamMenus.entries(keys, Kind.SITE, Place(owner, owner.folder("City Hall"), teamSite = true), true, true, null).last()
        assertEquals(R.string.team_menu_remove_from, remove.title)
        assertEquals(listOf("City Hall"), remove.titleArgs)
        assertEquals(R.string.team_menu_for_everyone, remove.subtitle)
    }

    @Test
    fun test_a_team_site_placed_in_ones_own_folder_is_changed_and_deleted_there_by_anyone() {
        for (team in listOf(owner, memberReading)) {
            assertEquals(
                Menu.Items(siteReadItems + listOf(Key.CHANGE_FOLDERS, Key.DELETE)),
                TeamMenus.menu(Kind.SITE, Place(team, folder = null, teamSite = true)),
            )
        }
    }

    @Test
    fun test_mark_as_read_says_for_the_team_only_where_the_team_shares_read_status() {
        val keys = siteReadItems
        val schools = Place(owner, owner.folder("Schools"), teamSite = true)
        val personal = TeamMenus.entries(keys, Kind.SITE, schools, shared = false, active = true, mutedBy = null).first()
        assertEquals(R.string.menu_mark_feed_as_read, personal.title)
        val cityHall = Place(owner, owner.folder("City Hall"), teamSite = true)
        val shared = TeamMenus.entries(keys, Kind.SITE, cityHall, shared = true, active = true, mutedBy = null).first()
        assertEquals(R.string.team_menu_mark_read_team, shared.title)

        val folder =
            TeamMenus
                .entries(
                    editorFolderMenu.keys,
                    Kind.FOLDER,
                    Place(owner, owner.folder("City Hall")),
                    true,
                    true,
                    null,
                ).first()
        assertEquals(R.string.team_menu_mark_folder_read_team, folder.title)
    }

    @Test
    fun test_a_site_muted_for_the_team_offers_un_mute_and_says_who_muted_it() {
        val place = Place(owner, owner.folder("Competitors"), teamSite = true)
        val muted =
            TeamMenus.entries(siteReadItems, Kind.SITE, place, shared = false, active = false, mutedBy = "devon").single {
                it.key ==
                    Key.MUTE
            }
        assertEquals(R.string.team_menu_unmute, muted.title)
        assertEquals(R.string.team_muted_by, muted.subtitle)
        assertEquals(listOf("devon"), muted.subtitleArgs)

        val active =
            TeamMenus.entries(siteReadItems, Kind.SITE, place, shared = false, active = true, mutedBy = null).single {
                it.key ==
                    Key.MUTE
            }
        assertEquals(R.string.team_menu_mute, active.title)
    }

    @Test
    fun test_items_android_has_no_screen_for_are_left_out_and_separators_start_a_new_group() {
        val entries = TeamMenus.entries(editorFolderMenu.keys, Kind.FOLDER, Place(owner, owner.folder("City Hall")), true, true, null)
        assertEquals(
            listOf(
                Key.MARK_READ to 1,
                Key.TEAM_ADD_SITE to 1,
                Key.TEAM_ADD_FOLDER to 1,
                Key.TEAM_SETTINGS to 2,
                Key.TEAM_NOTIFICATIONS to 2,
                Key.TEAM_MOVE to 3,
                Key.TEAM_RENAME to 3,
                Key.TEAM_DELETE to 3,
            ),
            entries.map { it.key to it.group },
        )
    }

    @Test
    fun test_a_folder_moves_only_outside_itself_and_destinations_read_as_the_teams_tree() {
        val team =
            TeamFixture.team(
                TeamFixture.feedList(
                    teamFolders =
                        TeamFixture.TEAM_FOLDERS.trimEnd().removeSuffix("}") +
                            """,
                          "Harbor Dispatch - City Hall - Zoning": {"id": 11, "path": ["Harbor Dispatch", "City Hall", "Zoning"],
                            "read_mode": "shared", "audience": "everyone", "assignees": [], "can_edit": true},
                          "Harbor Dispatch - courts": {"id": 3, "path": ["Harbor Dispatch", "courts"], "read_mode": "shared",
                            "audience": "everyone", "assignees": [], "can_edit": true}
                        }""",
                ),
            )
        assertEquals(
            listOf("Harbor Dispatch", "City Hall", "Zoning", "Competitors", "courts", "Schools"),
            TeamMenus.destinations(team).map { it.title },
        )
        assertEquals(
            listOf("Harbor Dispatch", "Competitors", "courts", "Schools"),
            TeamMenus.destinations(team, moving = team.folder("City Hall"), forFolder = true).map { it.title },
        )
    }
}
