package com.newsblur.organize.manual

import org.junit.Assert.assertEquals
import org.junit.Test

// Test_ManualOrganizeSort.kt: the sorts in ManualOrganizeModel.kt, which follow models/folders.js's comparator and
// reader_organizer.js's change_sort.
class Test_ManualOrganizeSort {
    private fun site(
        id: String,
        title: String,
        subscribers: Int = 0,
        storiesPerMonth: Int = 0,
        lastStorySecondsAgo: Long = 0,
        opens: Int = 0,
    ) = OrganizerSite(id, title, null, subscribers, storiesPerMonth, lastStorySecondsAgo, opens)

    private fun order(
        sites: List<OrganizerSite>,
        sorting: OrganizerSorting,
    ) = sites.sortedWith(sorting.comparator()).map { it.title }

    // Rule: tapping the sort in use turns it around, and a different sort starts the right way up again. Breaks if
    // inverse carries over to the next sort or a second tap does nothing.
    @Test
    fun test_second_tap_inverts_and_a_new_sort_resets() {
        val inverted = OrganizerSorting().tap(OrganizerSort.SUBSCRIBERS).tap(OrganizerSort.SUBSCRIBERS)
        assertEquals(OrganizerSorting(OrganizerSort.SUBSCRIBERS, inverse = true), inverted)
        assertEquals(OrganizerSorting(OrganizerSort.OPENS), inverted.tap(OrganizerSort.OPENS))
    }

    // Rule: Name ignores case and a leading "The" (but not a title that is only "The"), and inverse runs Z to A.
    // Breaks if the article is kept or the compare is case sensitive.
    @Test
    fun test_name_ignores_case_and_leading_the() {
        val sites = listOf(site("1", "the Verge"), site("2", "apple"), site("3", "Wired"), site("4", "The"), site("5", "Theatre"))

        assertEquals(listOf("apple", "The", "Theatre", "the Verge", "Wired"), order(sites, OrganizerSorting()))
        assertEquals(listOf("Wired", "the Verge", "Theatre", "The", "apple"), order(sites, OrganizerSorting(inverse = true)))
    }

    // Rule: a number sort puts the biggest first and breaks ties by name; inverse turns both around. Breaks if ties
    // fall back to the server's order or inverse only flips the number.
    @Test
    fun test_number_sorts_biggest_first_with_ties_by_name() {
        val sites = listOf(site("1", "Bravo", subscribers = 5), site("2", "Alpha", subscribers = 5), site("3", "Charlie", subscribers = 90))
        val subscribers = OrganizerSorting(OrganizerSort.SUBSCRIBERS)

        assertEquals(listOf("Charlie", "Alpha", "Bravo"), order(sites, subscribers))
        assertEquals(listOf("Bravo", "Alpha", "Charlie"), order(sites, subscribers.copy(inverse = true)))
    }

    // Rule: each number sort reads its own stat. Breaks if a sort is wired to the wrong field.
    @Test
    fun test_each_sort_reads_its_own_stat() {
        val busy = site("1", "Busy", storiesPerMonth = 300, lastStorySecondsAgo = 60, opens = 1, subscribers = 1)
        val loved = site("2", "Loved", storiesPerMonth = 1, lastStorySecondsAgo = 120, opens = 500, subscribers = 2)
        val stale = site("3", "Stale", storiesPerMonth = 2, lastStorySecondsAgo = 90_000_000, opens = 2, subscribers = 3)
        val sites = listOf(busy, loved, stale)

        assertEquals("Busy", order(sites, OrganizerSorting(OrganizerSort.FREQUENCY)).first())
        assertEquals("Loved", order(sites, OrganizerSorting(OrganizerSort.OPENS)).first())
        assertEquals("Stale", order(sites, OrganizerSorting(OrganizerSort.SUBSCRIBERS)).first())
    }

    // Rule: Recency orders by time since the last story as the web does, the longest silent first, and a site with
    // no story yet (0 seconds) last. Breaks if Recency is turned into "newest first" here but not on the web.
    @Test
    fun test_recency_puts_the_longest_silent_first_and_never_last() {
        val sites =
            listOf(
                site("1", "Fresh", lastStorySecondsAgo = 300),
                site("2", "Never", lastStorySecondsAgo = 0),
                site("3", "Silent", lastStorySecondsAgo = 9_000_000),
            )

        assertEquals(listOf("Silent", "Fresh", "Never"), order(sites, OrganizerSorting(OrganizerSort.RECENCY)))
    }

    // Rule: Nested shows a folder's sites above its subfolders, and folders stay alphabetical whatever the sort or
    // direction. Breaks if folders get sorted by the site sort or inverted with it.
    @Test
    fun test_nested_rows_keep_sites_above_alphabetical_folders() {
        val tree =
            OrganizerFolder(
                emptyList(),
                listOf("1", "2"),
                listOf(
                    OrganizerFolder(listOf("news"), listOf("3"), emptyList()),
                    OrganizerFolder(listOf("Blogs"), emptyList(), emptyList()),
                ),
            )
        val sites = mapOf("1" to site("1", "Alpha"), "2" to site("2", "Zulu"), "3" to site("3", "Times"))

        val rows = organizerRows(tree, sites, OrganizerHierarchy.NESTED, OrganizerSorting(inverse = true))

        val labels =
            rows.map {
                when (it) {
                    is OrganizerRow.FolderRow -> "folder ${it.folder.name} @${it.depth}"
                    is OrganizerRow.SiteRow -> "${it.site.title} @${it.depth}"
                }
            }
        assertEquals(listOf("Zulu @0", "Alpha @0", "folder Blogs @0", "folder news @0", "Times @1"), labels)
    }
}
