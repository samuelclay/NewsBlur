package com.newsblur.organize.manual

import com.newsblur.MainDispatcherRule
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import java.net.URLDecoder

// Test_ManualOrganizeViewModel.kt: moving and deleting in ManualOrganizeViewModel.kt, and what ManualOrganizeApi.kt
// sends to and reads from apps/reader/views.py. No request reaches a server.
@OptIn(ExperimentalCoroutinesApi::class)
class Test_ManualOrganizeViewModel {
    @get:Rule val main = MainDispatcherRule()

    private fun site(id: String) = OrganizerSite(id, "Site $id", null, subscribers = 0, storiesPerMonth = 0, lastStorySecondsAgo = 0, opens = 0)

    // Test_ManualOrganizeViewModel.kt: site 1 sits at the top level and in Tech.
    private val tech = OrganizerFolder(listOf("Tech"), listOf("1", "3"), emptyList())
    private val tree = OrganizerFolder(emptyList(), listOf("1", "2"), listOf(tech))
    private val sites = listOf("1", "2", "3").associateWith { site(it) }

    private val source = mockk<ManualOrganizeSource> { every { load() } returns OrganizerData(tree, sites) }
    private val api = mockk<ManualOrganizeApi>()

    private fun loadedModel() =
        ManualOrganizeViewModel(source, api, mockk(relaxed = true)).apply {
            workerDispatcher = main.dispatcher
            reload()
        }

    private fun ManualOrganizeViewModel.row(
        id: String,
        folder: List<String> = emptyList(),
    ): OrganizerRow.SiteRow {
        val state = state.value
        return organizerRows(state.tree, state.sites, state.hierarchy, state.sorting)
            .filterIsInstance<OrganizerRow.SiteRow>()
            .first { it.site.id == id && (it.flat || it.placement.folder == folder) }
    }

    // Rule: a Flat delete takes the site out of every folder it sits in, one pair per folder, since the server removes
    // one placement per pair. Breaks if Flat sends [id, null] once (the site would stay in Tech) or only the row's
    // own folder.
    @Test
    fun test_flat_delete_sends_every_folder_the_site_sits_in() =
        runTest(main.dispatcher) {
            coEvery { api.delete(any()) } returns OrganizerFolder(emptyList(), listOf("2"), listOf(tech.copy(siteIds = listOf("3"))))
            val model = loadedModel()
            advanceUntilIdle()

            model.setHierarchy(OrganizerHierarchy.FLAT)
            model.toggleSite(model.row("1"))
            var changed = 0
            model.delete { changed++ }
            advanceUntilIdle()

            coVerify { api.delete(listOf(Placement("1", emptyList()), Placement("1", listOf("Tech")))) }
            assertEquals(1, changed)
            assertEquals(OrganizeAction.DONE, model.state.value.delete)
            assertEquals(0, model.state.value.count)
        }

    // Rule: a move shows the folders the server answers with, clears the picks, closes and empties the new folder
    // field and tells the screen the folders changed. Breaks if the list waits for the next sync, or the picks survive
    // and "Move N sites" points at sites that already moved.
    @Test
    fun test_move_shows_the_server_folders_and_clears_the_picks() =
        runTest(main.dispatcher) {
            val moved = OrganizerFolder(emptyList(), listOf("1"), listOf(tech, OrganizerFolder(listOf("Tech", "Later"), listOf("2"), emptyList())))
            coEvery { api.move(any(), any(), any()) } returns moved
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleSite(model.row("2"))
            model.chooseMoveTarget(listOf("Tech"))
            model.toggleAddFolder()
            model.editNewFolder("  Later ")
            var changed = 0
            model.move { changed++ }
            advanceUntilIdle()

            coVerify { api.move(listOf(Placement("2", emptyList())), listOf("Tech"), "Later") }
            val state = model.state.value
            assertEquals(moved, state.tree)
            assertEquals(0, state.count)
            assertEquals(OrganizeAction.DONE, state.move)
            assertFalse(state.addingFolder)
            assertEquals("", state.newFolderName)
            assertEquals(1, changed)
        }

    // Rule: with the new folder field closed, a typed name is not sent, as the web drops it (_open_folder). Breaks if
    // a stale name creates a folder the reader closed.
    @Test
    fun test_closed_new_folder_field_sends_no_new_folder() =
        runTest(main.dispatcher) {
            coEvery { api.move(any(), any(), any()) } returns tree
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleSite(model.row("3", listOf("Tech")))
            model.toggleAddFolder()
            model.editNewFolder("Abandoned")
            model.toggleAddFolder()
            model.move {}
            advanceUntilIdle()

            coVerify { api.move(listOf(Placement("3", listOf("Tech"))), emptyList(), null) }
        }

    // Rule: a failed move keeps the picks and shows the error; the next change to the picks clears it. Breaks if a
    // failure clears the picks or the error sticks after the reader picks again.
    @Test
    fun test_failed_move_keeps_picks_and_error_clears_on_next_pick() =
        runTest(main.dispatcher) {
            coEvery { api.move(any(), any(), any()) } throws ManualOrganizeException()
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleSite(model.row("2"))
            var changed = 0
            model.move { changed++ }
            advanceUntilIdle()

            assertTrue(model.state.value.moveFailed)
            assertEquals(OrganizeAction.IDLE, model.state.value.move)
            assertEquals(1, model.state.value.count)
            assertEquals(0, changed)

            model.selectAll()
            assertFalse(model.state.value.moveFailed)
        }

    // Rule: the endpoints get feeds_by_folder as [[id, "folder"]] with "" for the top level and the web's "river:"
    // folder value, and the answer's nested folders come back as paths. Breaks if the top level is sent as null or a
    // subfolder loses its parent in the parsed tree.
    @Test
    fun test_api_sends_web_fields_and_reads_nested_folders() =
        runTest {
            val client = mockk<NetworkClient>()
            val urls = mutableListOf<String>()
            val bodies = mutableListOf<ValueMultimap>()
            val response = mockk<APIResponse>()
            every { response.isError } returns false
            every { response.responseBody } returns """{"code": 1, "folders": [7, {"News": [8, {"Local": [9, 9]}]}, null]}"""
            coEvery { client.postWithoutRetry(capture(urls), capture(bodies), any()) } returns response

            val answer = ManualOrganizeApi(client).move(listOf(Placement("7", emptyList()), Placement("8", listOf("News"))), listOf("News", "Local"), null)

            assertEquals(APIConstants.buildUrl("/reader/move_feeds_by_folder_to_folder"), urls.single())
            val form = form(bodies.single())
            assertEquals("""[[7,""],[8,"News"]]""", form["feeds_by_folder"])
            assertEquals("river:Local", form["to_folder"])
            assertFalse("new_folder" in form)
            val local = OrganizerFolder(listOf("News", "Local"), listOf("9"), emptyList())
            assertEquals(OrganizerFolder(emptyList(), listOf("7"), listOf(OrganizerFolder(listOf("News"), listOf("8"), listOf(local)))), answer)
        }

    private fun form(values: ValueMultimap): Map<String, String> {
        val encoded = Buffer().also { values.asFormEncodedRequestBody().writeTo(it) }.readUtf8()
        return encoded.split("&").associate { pair ->
            val (key, value) = pair.split("=", limit = 2)
            URLDecoder.decode(key, "UTF-8") to URLDecoder.decode(value, "UTF-8")
        }
    }
}
