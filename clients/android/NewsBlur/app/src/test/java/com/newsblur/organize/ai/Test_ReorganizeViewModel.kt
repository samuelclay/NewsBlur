package com.newsblur.organize.ai

import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.MainDispatcherRule
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.mockk
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

// Test_ReorganizeViewModel.kt: how ReorganizeViewModel.kt sends the reader's taps on a review (the contract's intents)
// and when it draws the server's answers. ReorganizeApi is mocked; every answer is held until the test releases it,
// so a request in flight stays in flight while more taps arrive.
@OptIn(ExperimentalCoroutinesApi::class)
class Test_ReorganizeViewModel {
    @get:Rule val main = MainDispatcherRule()

    private val api = mockk<ReorganizeApi>()

    // Test_ReorganizeViewModel.kt: each decisions request's intents, and the answer the test hands back for it.
    private val sent = mutableListOf<List<ReorganizeIntent>>()
    private val pending = ArrayDeque<CompletableDeferred<ReorganizeAnswer>>()

    private fun move(
        id: String,
        turnedDown: Boolean = false,
    ) = JsonObject().apply {
        addProperty("id", id)
        addProperty("feed_id", id.drop(1).toInt())
        addProperty("source_id", "[]")
        addProperty("destination_id", "[\"Tech\"]")
        addProperty("offered", true)
        addProperty("turned_down", turnedDown)
        add("filters", JsonArray().apply { add("all") })
    }

    /** A review whose tally's `approved` marks which answer it came from, with [turnedDown] moves turned down. */
    private fun review(
        approved: Int,
        turnedDown: Set<String> = emptySet(),
        preview: Boolean = false,
    ) = JsonObject().apply {
        add("moves", JsonArray().apply { listOf("m1", "m2", "m3").forEach { add(move(it, it in turnedDown)) } })
        add("tally", JsonObject().apply { addProperty("approved", approved) })
        if (preview) add("preview", JsonObject().apply { add("folders", JsonArray()) })
    }

    private fun status(review: JsonObject) =
        JsonObject().apply {
            addProperty("code", 1)
            add(
                "proposal",
                JsonObject().apply {
                    addProperty("id", "p1")
                    addProperty("status", "ready")
                    add("review", review)
                },
            )
        }

    private fun answer(review: JsonObject) = ReorganizeAnswer.Done(JsonObject().apply { add("review", review) })

    private fun loadedModel(): ReorganizeViewModel {
        coEvery { api.status(any()) } answers { ReorganizeAnswer.Done(status(review(approved = 3, preview = firstArg()))) }
        coEvery { api.decide("p1", any(), any()) } coAnswers {
            sent += secondArg<List<ReorganizeIntent>>()
            val answer = CompletableDeferred<ReorganizeAnswer>()
            pending += answer
            answer.await()
        }
        return ReorganizeViewModel(api, mockk(relaxed = true), mockk(relaxed = true), mockk(relaxed = true), mockk(relaxed = true)).apply {
            load()
        }
    }

    private fun ReorganizeViewModel.move(id: String) = state.value.review!!.movesById.getValue(id)

    private fun ReorganizeViewModel.turnedDown(id: String) = state.value.overlay.moveTurnedDown(move(id))

    // Rule: one decisions request is in flight at a time, and every tap made while it is goes out in the next request as
    // one actions list, in the order tapped. Breaks if each tap sends its own request (answers can then land out of
    // order and undo a later tap) or if only the last queued tap is sent.
    @Test
    fun test_taps_made_while_a_request_is_in_flight_go_out_together_in_the_next_one() =
        runTest(main.dispatcher) {
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleMove(model.move("m1"))
            advanceUntilIdle()
            model.toggleMove(model.move("m2"))
            model.toggleMove(model.move("m3"))
            advanceUntilIdle()
            assertEquals(1, sent.size)

            pending.removeFirst().complete(answer(review(approved = 2, turnedDown = setOf("m1"))))
            advanceUntilIdle()

            assertEquals(2, sent.size)
            assertEquals(listOf(ReorganizeIntent.toggleMove("m2"), ReorganizeIntent.toggleMove("m3")), sent[1])
        }

    // Rule: an answer is drawn only once nothing newer waits; until then the screen keeps its taps as drawn. Breaks if
    // the first answer replaces the review while m2's tap is still on its way, which flips m2 back for a moment.
    @Test
    fun test_an_answer_is_drawn_only_when_no_newer_tap_is_waiting() =
        runTest(main.dispatcher) {
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleMove(model.move("m1"))
            advanceUntilIdle()
            model.toggleMove(model.move("m2"))
            pending.removeFirst().complete(answer(review(approved = 2, turnedDown = setOf("m1"))))
            advanceUntilIdle()

            assertEquals(3, model.state.value.review!!.tally.approved)
            assertTrue(model.turnedDown("m1"))
            assertTrue(model.turnedDown("m2"))

            pending.removeFirst().complete(answer(review(approved = 1, turnedDown = setOf("m1", "m2"))))
            advanceUntilIdle()

            assertEquals(1, model.state.value.review!!.tally.approved)
            assertTrue(model.state.value.overlay.values.isEmpty())
            assertTrue(model.turnedDown("m2"))
        }

    // Rule: a refused tap isn't left drawn as if it worked: the optimistic flip goes, the review the refusal carries is
    // drawn, and the refusal's code is shown above it. Breaks if the overlay outlives the refusal.
    @Test
    fun test_a_refused_tap_shows_the_servers_review_and_the_reason() =
        runTest(main.dispatcher) {
            val model = loadedModel()
            advanceUntilIdle()

            model.toggleMove(model.move("m1"))
            advanceUntilIdle()
            assertTrue(model.turnedDown("m1"))

            val refusal = JsonObject().apply { add("review", review(approved = 3)) }
            pending.removeFirst().complete(ReorganizeAnswer.Refused("not_ready", refusal))
            advanceUntilIdle()

            assertFalse(model.turnedDown("m1"))
            assertTrue(model.state.value.overlay.values.isEmpty())
            assertEquals("not_ready", model.state.value.reviewError)
        }

    // Rule: the server sends the Final preview only to a request with preview=1, so switching to that view fetches it
    // and every tap made there asks for it. Breaks if the flag is left off, which leaves the Final preview blank.
    @Test
    fun test_the_final_preview_is_asked_for_while_it_shows() =
        runTest(main.dispatcher) {
            val model = loadedModel()
            advanceUntilIdle()
            assertFalse(model.state.value.review!!.hasPreview)

            model.setView("preview")
            advanceUntilIdle()
            coVerify { api.status(true) }
            assertTrue(model.state.value.review!!.hasPreview)

            model.toggleMove(model.move("m1"))
            advanceUntilIdle()
            coVerify { api.decide("p1", listOf(ReorganizeIntent.toggleMove("m1")), true) }
        }
}
