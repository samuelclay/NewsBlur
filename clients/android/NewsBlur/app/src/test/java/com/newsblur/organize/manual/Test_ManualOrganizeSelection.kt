package com.newsblur.organize.manual

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_ManualOrganizeSelection.kt: picking sites in ManualOrganizeModel.kt, which follows the web organizer's
// folder_view.js and feed_title_view.js.
class Test_ManualOrganizeSelection {
    private fun site(
        id: String,
        title: String = "Site $id",
    ) = OrganizerSite(id, title, null, subscribers = 0, storiesPerMonth = 0, lastStorySecondsAgo = 0, opens = 0)

    // Test_ManualOrganizeSelection.kt: site 1 sits at the top level and in Tech; Tech holds Gadgets.
    private val gadgets = OrganizerFolder(listOf("Tech", "Gadgets"), listOf("4"), emptyList())
    private val tech = OrganizerFolder(listOf("Tech"), listOf("1", "3"), listOf(gadgets))
    private val tree = OrganizerFolder(emptyList(), listOf("1", "2"), listOf(tech))
    private val sites = listOf("1", "2", "3", "4").associateWith { site(it) }

    private fun rows(hierarchy: OrganizerHierarchy) = organizerRows(tree, sites, hierarchy, OrganizerSorting())

    private fun siteRow(
        hierarchy: OrganizerHierarchy,
        id: String,
        folder: List<String> = emptyList(),
    ) = rows(hierarchy).filterIsInstance<OrganizerRow.SiteRow>().first {
        it.site.id == id && (hierarchy == OrganizerHierarchy.FLAT || it.placement.folder == folder)
    }

    // Rule: a folder picks everything inside it, subfolders too, until all of it is picked; only then does it drop it
    // all. Breaks if the folder toggles on "any picked" or skips its subfolders.
    @Test
    fun test_folder_picks_the_rest_until_all_are_picked_then_drops_all() {
        val partly = OrganizerSelection().toggleSite(siteRow(OrganizerHierarchy.NESTED, "3", listOf("Tech")), tree)
        assertEquals(FolderCheck.SOME, partly.folderCheck(tech, sites))

        val all = partly.toggleFolder(tech, sites)
        assertEquals(setOf(Placement("1", listOf("Tech")), Placement("3", listOf("Tech")), Placement("4", listOf("Tech", "Gadgets"))), all.placements)
        assertEquals(FolderCheck.ALL, all.folderCheck(tech, sites))

        assertEquals(emptySet<Placement>(), all.toggleFolder(tech, sites).placements)
    }

    // Rule: in Nested a row is the site in that folder only, and the count is one per folder a site is picked in.
    // Breaks if picks are keyed by site id alone.
    @Test
    fun test_nested_picks_one_folder_and_counts_each_folder() {
        val topLevelOnly = OrganizerSelection().toggleSite(siteRow(OrganizerHierarchy.NESTED, "1"), tree)
        assertTrue(topLevelOnly.isPicked(siteRow(OrganizerHierarchy.NESTED, "1")))
        assertFalse(topLevelOnly.isPicked(siteRow(OrganizerHierarchy.NESTED, "1", listOf("Tech"))))
        assertEquals(1, topLevelOnly.count(OrganizerHierarchy.NESTED))

        val both = topLevelOnly.toggleSite(siteRow(OrganizerHierarchy.NESTED, "1", listOf("Tech")), tree)
        assertEquals(2, both.count(OrganizerHierarchy.NESTED))
        assertEquals(1, both.count(OrganizerHierarchy.FLAT))
    }

    // Rule: Flat lists each site once, and its row picks or drops the site in every folder, including a pick made
    // in Nested. Breaks if Flat toggles a single placement.
    @Test
    fun test_flat_row_picks_and_drops_the_site_everywhere() {
        val flatRows = rows(OrganizerHierarchy.FLAT)
        assertEquals(listOf("1", "2", "3", "4"), flatRows.filterIsInstance<OrganizerRow.SiteRow>().map { it.site.id })
        assertTrue(flatRows.none { it is OrganizerRow.FolderRow })

        val picked = OrganizerSelection().toggleSite(siteRow(OrganizerHierarchy.FLAT, "1"), tree)
        assertEquals(setOf(Placement("1", emptyList()), Placement("1", listOf("Tech"))), picked.placements)

        val nestedPick = OrganizerSelection().toggleSite(siteRow(OrganizerHierarchy.NESTED, "1", listOf("Tech")), tree)
        assertTrue(nestedPick.isPicked(siteRow(OrganizerHierarchy.FLAT, "1")))
        assertEquals(emptySet<Placement>(), nestedPick.toggleSite(siteRow(OrganizerHierarchy.FLAT, "1"), tree).placements)
    }

    // Rule: after the folders load again, picks of sites or folders that are gone don't count. Breaks if a reload
    // keeps stale picks, which would leave "1 selected" after that site was deleted elsewhere.
    @Test
    fun test_reload_drops_picks_that_no_longer_exist() {
        val picked = OrganizerSelection.all(tree, sites)
        val withoutTech = OrganizerFolder(emptyList(), listOf("1", "2"), emptyList())

        val kept = picked.within(withoutTech, sites - "2")

        assertEquals(setOf(Placement("1", emptyList())), kept.placements)
    }
}
