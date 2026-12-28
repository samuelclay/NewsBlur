package com.newsblur.organize.ai

import com.newsblur.R
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.ZoneId
import java.util.Locale

// Test_ReorganizeText.kt: the words ReorganizeText.kt works out on the app's side rather than reading from the review:
// the folder size slider's context line (computed by each client from setup.folders, per the contract), the names
// of a skipped item, and the dates the server sends as UTC.
class Test_ReorganizeText {
    private fun folder(
        vararg path: String,
        sites: Int,
        lock: String? = null,
    ) = SetupFolder(path.toList(), path.last(), path.size - 1, sites, lock)

    private fun named(
        path: String,
        sites: Int,
    ) = UiText.Res(R.string.organize_ai_folder_with_count, listOf(path, ReorganizeText.count(sites)))

    // Rule: the slider's line names the largest folders over the limit, largest first and at most three, counts the
    // rest, and leaves out folders the AI won't touch because they or a parent are locked. Breaks if locked folders
    // are counted, the order is the setup's alphabetical one, or every folder over is named.
    @Test
    fun test_folder_size_context_names_the_three_largest_open_folders_and_counts_the_rest() {
        val folders =
            listOf(
                folder("Archive", sites = 300, lock = "own"),
                folder("Archive", "Old", sites = 120, lock = "inherited"),
                folder("Blogs", sites = 55),
                folder("Blogs", "People", sites = 80),
                folder("News", sites = 90),
                folder("Tech", sites = 60),
                folder("Travel", sites = 10),
            )

        val line = ReorganizeText.folderSizeContext(folders, sites = 50)

        val head = UiText.Plural(R.plurals.organize_ai_folders_over, 4, listOf(ReorganizeText.count(4), ReorganizeText.count(50)))
        val names =
            UiText.Names(
                listOf(
                    named("News", 90),
                    named("Blogs › People", 80),
                    named("Tech", 60),
                    UiText.Plural(R.plurals.organize_ai_more, 1, listOf(ReorganizeText.count(1))),
                ),
            )
        assertEquals(UiText.Res(R.string.organize_ai_two_parts, listOf(head, names)), line)
    }

    // Rule: with no limit the line names the largest open folder, and says nothing when the reader has no folders the
    // AI may change. Breaks if "no limit" (0) is treated as a limit every folder is over.
    @Test
    fun test_folder_size_context_without_a_limit_names_the_largest_open_folder() {
        val folders = listOf(folder("Archive", sites = 300, lock = "own"), folder("News", sites = 90), folder("Tech", sites = 60))

        assertEquals(UiText.Res(R.string.organize_ai_largest_folder, listOf(named("News", 90))), ReorganizeText.folderSizeContext(folders, sites = 0))
        assertNull(ReorganizeText.folderSizeContext(listOf(folder("Archive", sites = 300, lock = "own")), sites = 0))
    }

    // Rule: in an applied screen's skipped list a folder name of null is the top level and "" is a folder the proposal
    // doesn't know (contract CHANGELOG). Breaks if "" is read as the top level, which names the wrong place.
    @Test
    fun test_a_skipped_items_empty_folder_name_is_a_folder_not_the_top_level() {
        assertEquals(UiText.Res(R.string.organize_ai_top_level), ReorganizeText.skippedFolderName(null))
        assertEquals(UiText.Res(R.string.organize_ai_a_folder), ReorganizeText.skippedFolderName(""))
        assertEquals(UiText.Raw("Tech"), ReorganizeText.skippedFolderName("Tech"))
    }

    // Rule: the server's dates are UTC instants and show as the reader's own day. Breaks if the date part of the string
    // is read as a local date, which puts an evening apply in California on the next day.
    @Test
    fun test_dates_show_in_the_readers_zone() {
        val pacific = ZoneId.of("America/Los_Angeles")

        assertEquals("December 4, 2026", ReorganizeText.formatDate("2026-12-05T03:56:33Z", withTime = false, Locale.US, pacific))
        assertNull(ReorganizeText.formatDate("next week", withTime = false, Locale.US, pacific))
    }
}
