package com.newsblur.relevance

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.preference.PrefsRepo
import com.newsblur.relevance.RelevanceLearned.AddDraft
import com.newsblur.relevance.RelevanceLearned.EditorDraft
import com.newsblur.relevance.RelevanceLearned.InterestRow
import com.newsblur.relevance.RelevanceLearned.Kind
import com.newsblur.relevance.RelevanceLearned.Offer
import com.newsblur.relevance.RelevanceLearned.PERSONAL
import com.newsblur.relevance.RelevanceLearned.Status
import com.newsblur.relevance.RelevanceLearned.TEAM
import com.newsblur.relevance.RelevanceLearned.Tab
import com.newsblur.relevance.RelevanceText.Part
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamRequests
import com.newsblur.team.TeamStringsXml
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.Job
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.text.NumberFormat
import java.util.Locale
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

// Test_RelevanceLearned.kt: "Why it's here" (RelevanceWhy.kt), "What relevance has learned" (RelevanceLearned.kt and
// RelevanceLearnedModel.kt) and what sits above a list in relevance order (RelevanceList.kt intro), against the web's
// relevance_why.js and reader_relevance.js: each reason's words in the server's order with one link to the Interests tab,
// who is offered either, the header's rule, an interest's row by its state and who made it, one edit at a time with the
// revision, what each refusal does, the rewrite note, the empty states, AI matching at rest and the credits, a press
// made on the screen with its side through the store the story list shares, a removed contribution, Reset, and the
// first run card.
@OptIn(ExperimentalCoroutinesApi::class)
class Test_RelevanceLearned {
    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun ok(body: JsonObject) = TeamApi.Answer(1, null, null, body)

    private fun interest(
        id: String,
        label: String = "Harbor automation",
        description: String = "Cranes and terminal software at container ports",
        direction: Int = 1,
        strength: Int = 2,
        source: String = "learned",
        addedBy: Long? = null,
    ) = """{"id": "$id", "label": "$label", "description": "$description", "direction": $direction, "strength": $strength,
            "source": "$source", "paused": false, "removed": false, "counts": true, "added_by": ${addedBy ?: "null"}}"""

    private fun interests(
        revision: Int,
        vararg rows: String,
    ) = json(
        """{"code": 1, "revision": $revision, "interests": [${rows.joinToString(",")}],
            "learning": {"available": true, "presses_since": 0, "learns_after": 3},
            "matching": {"available": true, "resting": false}}""",
    )

    private val profile = json("""{"code": 1, "exists": true, "learned": true, "presses": 4, "totals": {"presses": 4}}""")

    /**
     * The server the screen talks to: lists answer at once (a list the test answers with null waits too), changes wait
     * until the test answers them, in order or by path.
     */
    private class Server(
        private val lists: (TeamRequests.Request) -> TeamApi.Answer?,
    ) {
        val requests = mutableListOf<TeamRequests.Request>()
        private val waiting = ArrayDeque<Pair<String, CompletableDeferred<TeamApi.Answer>>>()

        suspend fun send(request: TeamRequests.Request): TeamApi.Answer {
            requests += request
            if (!request.post) lists(request)?.let { return it }
            val answer = CompletableDeferred<TeamApi.Answer>()
            waiting.addLast(request.path to answer)
            return answer.await()
        }

        fun reply(answer: TeamApi.Answer) = waiting.removeFirst().second.complete(answer)

        fun reply(
            path: String,
            answer: TeamApi.Answer,
        ) {
            val held = waiting.first { it.first == path }
            waiting.remove(held)
            held.second.complete(answer)
        }

        fun posts() = requests.filter { it.post }

        fun asked(path: String) = requests.count { !it.post && it.path == path }
    }

    /** The screen's model: screen runs its own requests (the test's by default), presses run in the test's scope. */
    private fun TestScope.model(
        server: Server,
        teamName: String? = null,
        isTeamSite: (String) -> Boolean = { false },
        tab: Tab = Tab.INTERESTS,
        scope: String = PERSONAL,
        screen: CoroutineScope = backgroundScope,
    ) = RelevanceLearnedModel(server::send, screen, VIEWER, "maya", teamName, isTeamSite, {}, {}, tab, scope, pressScope = backgroundScope)

    private fun press(
        storyHash: String,
        value: Int,
    ) = """{"story_hash": "$storyHash", "story_feed_id": 69, "story_title": "Dock vote", "story_permalink": "https://example.com",
            "date": "2026-12-01T10:00:00Z", "value": $value, "user_id": $VIEWER, "username": "maya"}"""

    private fun history(
        vararg presses: String,
        own: Int? = null,
    ) = json("""{"code": 1, ${own?.let { "\"own_press_count\": $it," } ?: ""} "presses": [${presses.joinToString(",")}]}""")

    private fun contributions(excluded: Boolean) =
        json(
            """{"code": 1, "contributions": [{"story_hash": "69:def", "story_feed_id": 69, "story_title": "Long read",
                "story_permalink": "https://example.com", "date": "2026-12-01T10:00:00Z", "kind": "read", "seconds": 95,
                "excluded": $excluded}]}""",
        )

    @Before
    fun forgetPresses() = RelevanceLists.clear()

    @After
    fun forgetPressesAfter() = RelevanceLists.clear()

    // ===== Why it's here =====

    @Test
    fun test_why_says_each_reason_in_the_servers_order_with_one_link_to_the_interests_a_hidden_one_never_gets() {
        val answer =
            json(
                """{"code": 1, "story_hash": "69:abc", "tier": 1, "ranked_by": {"scope": "team", "team_name": "Harbor Desk"},
                    "feeds": {"69": {"feed_title": "Port News"}},
                    "reasons": [
                      {"kind": "press", "value": 1, "user_id": 202, "username": "priya"},
                      {"kind": "training", "sign": "dislike", "trained": "title", "value": "crypto", "decided": false},
                      {"kind": "training", "sign": "dislike", "trained": "author", "value": "Bob", "decided": false},
                      {"kind": "site", "feed_id": "69", "stories": 10, "read": 8, "measured": true, "direction": 1},
                      {"kind": "interest", "label": null, "description": null, "direction": 1},
                      {"kind": "interest", "label": "Harbor automation", "description": "Cranes", "direction": 1},
                      {"kind": "interest", "label": "Shipping rates", "description": "Freight prices", "direction": -1},
                      {"kind": "interests_unasked"},
                      {"kind": "nothing", "cause": "no_interest_match"}
                    ]}""",
            )
        val explained = RelevanceWhy.explained(answer, VIEWER) { null }
        val lines = explained.lines
        assertEquals(
            listOf("press", "training", "training", "site", "interest", "interest", "interest", "interests_unasked", "nothing"),
            lines.map { it.kind },
        )
        // Test_RelevanceLearned.kt: on the team's, a teammate's press names them; the team's words follow.
        assertEquals(
            RelevanceText.of(R.string.relevance_why_press_teammate, Part.Text("priya", true), Part.Res(R.string.relevance_more, true)),
            lines[0].phrase,
        )
        // Test_RelevanceLearned.kt: only the first training a press overruled offers the trainer.
        assertEquals(listOf(true, false), lines.subList(1, 3).map { it.editTraining })
        // Test_RelevanceLearned.kt: an interest the person can't see names no label or description, and gets no link.
        assertEquals(RelevanceText.of(R.string.relevance_why_interest_hidden_more_team), lines[4].phrase)
        assertNull(lines[4].description)
        assertEquals(listOf(null, R.string.relevance_why_edit_interests_team, null), lines.subList(4, 7).map { it.interestsLink })
        assertEquals(
            RelevanceText.of(R.string.relevance_why_interest_less_team, Part.Text("Shipping rates", bold = true)),
            lines[6].phrase,
        )
        assertEquals(RelevanceText.of(R.string.relevance_why_unasked_team), lines[7].phrase)
        assertEquals(RelevanceText.of(R.string.relevance_why_no_interest_match_team), lines[8].phrase)
        // Test_RelevanceLearned.kt: the sheet says the team's taste placed it, and its foot opens the team's side.
        assertEquals("Harbor Desk", explained.teamName)
        assertEquals(TEAM, explained.scope)
        assertEquals(R.string.relevance_learned_title_team, explained.learned)
    }

    @Test
    fun test_why_and_the_learned_screen_are_offered_only_with_the_plan_and_the_teams_side_only_on_a_team() {
        assertTrue(RelevanceWhy.offersWhy(hasPlan = true, listOffersRelevance = true, storyHash = "69:abc"))
        assertFalse(RelevanceWhy.offersWhy(hasPlan = false, listOffersRelevance = true, storyHash = "69:abc"))
        assertFalse(RelevanceWhy.offersWhy(hasPlan = true, listOffersRelevance = false, storyHash = "69:abc"))
        assertTrue(RelevanceLearned.offersLearned(hasPlan = true))
        assertFalse(RelevanceLearned.offersLearned(hasPlan = false))
        assertEquals(Tab.INTERESTS to TEAM, RelevanceLearned.opening(null, TEAM, onTeam = true))
        assertEquals(Tab.VOTES to PERSONAL, RelevanceLearned.opening("VOTES", TEAM, onTeam = false))
    }

    // ===== The header =====

    @Test
    fun test_the_header_has_nothing_to_go_on_only_when_nothing_was_learned_and_no_interest_ranks_while_reset_and_rebuild_still_show() {
        val day = { date: java.time.LocalDate -> date.toString() }
        val unlearned =
            RelevanceLearned.Profile(
                answer = json("""{"exists": true, "learned": false, "reset_date": "2026-11-20T10:00:00Z", "rebuilding": true}"""),
                loaded = true,
            )
        val reset = RelevanceText.of(R.string.relevance_reset_on, Part.Text("2026-11-20"))
        val waiting = RelevanceLearned.header(unlearned, PERSONAL, rankedByInterests = false, day = day)
        assertTrue(waiting.nothing)
        assertEquals(RelevanceText.of(R.string.relevance_nothing_title), waiting.title)
        assertEquals(listOf(reset), waiting.meta)
        assertEquals(RelevanceLearned.StatusKind.REBUILDING, waiting.status)
        // Test_RelevanceLearned.kt: an interest that ranks stories means there is something to go on.
        val ranked = RelevanceLearned.header(unlearned, PERSONAL, rankedByInterests = true, day = day)
        assertFalse(ranked.nothing)
        assertNull(ranked.title)
        assertEquals(listOf(reset), ranked.meta)
        assertEquals(RelevanceLearned.StatusKind.REBUILDING, ranked.status)
    }

    // ===== Interests =====

    private fun row(
        id: String = "i1",
        removed: Boolean = false,
        paused: Boolean = false,
        counts: Boolean = true,
        source: String = "learned",
        addedBy: Long? = null,
        addedByUsername: String? = null,
        editedBy: Long? = null,
        editedByUsername: String? = null,
        evidence: List<RelevanceLearned.Evidence> = emptyList(),
    ) = InterestRow(
        id, id, "Harbor automation", "Cranes", 1, 2, source, false, paused, removed, counts, addedBy, addedByUsername, editedBy,
        editedByUsername, evidence,
    )

    @Test
    fun test_an_interests_row_says_and_offers_by_its_state() {
        val removed = RelevanceLearned.interestView(row(removed = true, paused = true), VIEWER, PERSONAL)
        assertEquals(Status.REMOVED, removed.status)
        assertEquals(listOf(Offer.RESTORE), removed.offers)
        val paused = RelevanceLearned.interestView(row(paused = true), VIEWER, PERSONAL)
        assertEquals(Status.PAUSED, paused.status)
        assertEquals(listOf(Offer.DIRECTION, Offer.STRENGTH, Offer.EDIT, Offer.RESUME, Offer.REMOVE), paused.offers)
        val idle = RelevanceLearned.interestView(row(counts = false), VIEWER, PERSONAL)
        assertEquals(Status.NOT_COUNTING, idle.status)
        assertEquals(R.string.relevance_interest_not_counting_note, idle.note)
        assertTrue(Offer.PAUSE in idle.offers)
        val counting = RelevanceLearned.interestView(row(), VIEWER, PERSONAL)
        assertTrue(counting.counts)
        assertNull(counting.note)
    }

    @Test
    fun test_the_who_lines_name_whoever_added_changed_or_pressed() {
        fun who(row: InterestRow) = RelevanceLearned.interestWho(row, VIEWER, TEAM)
        assertEquals(listOf(RelevanceText.of(R.string.relevance_added_by_you)), who(row(source = "added", addedBy = VIEWER, editedBy = VIEWER)))
        assertEquals(
            listOf(RelevanceText.of(R.string.relevance_added_by, Part.Text("priya")), RelevanceText.of(R.string.relevance_changed_by_you)),
            who(row(source = "added", addedBy = 202, addedByUsername = "priya", editedBy = VIEWER)),
        )
        assertEquals(
            listOf(RelevanceText.of(R.string.relevance_learned_from_team), RelevanceText.of(R.string.relevance_changed_by_former)),
            who(row(editedBy = 303)),
        )
        // Test_RelevanceLearned.kt: on the team's each story an interest came from says who pressed it, and one pressed
        // the other way is against it; on the person's own every press is theirs.
        val pressed = RelevanceLearned.Evidence("69:abc", "69", "Dock vote", "https://example.com", -1, false, 202, "priya")
        val team = RelevanceLearned.interestEvidence(row(evidence = listOf(pressed)), VIEWER, TEAM).single()
        assertEquals(RelevanceText.of(R.string.relevance_teammate_said_less, Part.Text("priya")), team.said)
        assertTrue(team.against)
        assertEquals(
            RelevanceText.of(R.string.relevance_you_said_less),
            RelevanceLearned.interestEvidence(row(evidence = listOf(pressed)), VIEWER, PERSONAL).single().said,
        )
        val press = { userId: Long?, username: String? ->
            RelevanceLearned.whoPressed(RelevanceLearned.PressRow("h", "h", "69", "", "", null, null, 1, 1, userId, username, false), VIEWER)
        }
        assertEquals(RelevanceText.of(R.string.relevance_pressed_by_you), press(VIEWER, "maya"))
        assertEquals(RelevanceText.of(R.string.relevance_pressed_by_former), press(303, null))
        assertEquals(RelevanceText.of(R.string.relevance_pressed_by, Part.Text("priya")), press(202, "priya"))
    }

    @Test
    fun test_each_interest_edit_is_one_request_naming_the_revision_and_waits_for_the_one_before() =
        runTest {
            var revision = 7
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> ok(interests(revision, interest("i1")))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.editInterestField("i1", direction = -1)
            learned.editInterestField("i1", strength = 3)
            runCurrent()
            assertEquals(
                listOf("scope" to PERSONAL, "revision" to "7", "action" to "edit", "interest_id" to "i1", "direction" to "-1"),
                server.posts().single().params,
            )
            // Test_RelevanceLearned.kt: the edit shows at once while it waits.
            assertEquals(-1, RelevanceLearned.interestGroups(learned.page(Kind.INTERESTS).rowsOf(), learned.interestState().pending).first.single().direction)
            revision = 8
            server.reply(ok(interests(8, interest("i1", direction = -1))))
            runCurrent()
            learned.editInterestField("i1", strength = 3)
            runCurrent()
            assertEquals(
                listOf("scope" to PERSONAL, "revision" to "8", "action" to "edit", "interest_id" to "i1", "strength" to "3"),
                server.posts()[1].params,
            )
        }

    @Test
    fun test_interests_changed_redraws_from_the_refusal_keeps_what_was_typed_and_saves_again_only_that_with_the_new_revision() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> ok(interests(3, interest("i1")))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.openEditor("i1")
            val draft = EditorDraft("Port automation", "Cranes and terminal software at container ports")
            learned.editDraft("i1", draft)
            learned.saveEditor("i1")
            runCurrent()
            assertEquals(
                listOf("scope" to PERSONAL, "revision" to "3", "action" to "edit", "interest_id" to "i1", "label" to "Port automation"),
                server.posts().single().params,
            )
            // Test_RelevanceLearned.kt: meanwhile a teammate changed the strength and the description the reader left alone.
            val theirs = "Cranes, quays and terminal software"
            server.reply(
                TeamApi.Answer(-1, "interests_changed", "Someone changed these interests.", interests(4, interest("i1", description = theirs, strength = 3))),
            )
            runCurrent()
            assertEquals(4, learned.page(Kind.INTERESTS).revision)
            assertEquals(3, learned.page(Kind.INTERESTS).rowsOf<InterestRow>().single().strength)
            // Test_RelevanceLearned.kt: the label typed stays; the description, untouched, now shows the teammate's.
            assertEquals(EditorDraft("Port automation", theirs), learned.interestState().editing["i1"])
            val key = learned.interestNoteKey(PERSONAL, "i1")
            assertEquals("Someone changed these interests.", learned.note(key)?.message)
            assertEquals(R.string.relevance_save_again, learned.note(key)?.action)
            learned.noteAction(key)
            runCurrent()
            assertEquals(
                listOf("scope" to PERSONAL, "revision" to "4", "action" to "edit", "interest_id" to "i1", "label" to "Port automation"),
                server.posts()[1].params,
            )
        }

    @Test
    fun test_try_again_on_a_direction_that_got_no_answer_sends_that_direction_again_even_with_the_editor_open() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> ok(interests(2, interest("i1")))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.openEditor("i1")
            val draft = EditorDraft("Port automation", "Cranes and terminal software at container ports")
            learned.editDraft("i1", draft)
            learned.editInterestField("i1", direction = -1)
            runCurrent()
            server.reply(TeamApi.Answer(null, null, null, null))
            runCurrent()
            val key = learned.interestNoteKey(PERSONAL, "i1")
            assertEquals(R.string.relevance_try_again, learned.note(key)?.action)
            learned.noteAction(key)
            runCurrent()
            assertEquals(
                listOf("scope" to PERSONAL, "revision" to "2", "action" to "edit", "interest_id" to "i1", "direction" to "-1"),
                server.posts()[1].params,
            )
            // Test_RelevanceLearned.kt: the label typed waits in its editor for its own Save.
            assertEquals(draft, learned.interestState().editing["i1"])
        }

    @Test
    fun test_an_interest_no_longer_there_asks_for_the_list_again_and_any_other_refusal_says_the_servers_words() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> ok(interests(2, interest("i1")))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.changeInterest("i1", "pause")
            runCurrent()
            assertEquals(listOf("scope" to PERSONAL, "revision" to "2", "action" to "pause", "interest_id" to "i1"), server.posts().single().params)
            server.reply(TeamApi.Answer(-1, "not_found", "That interest is gone.", json("""{"code": -1}""")))
            runCurrent()
            assertEquals(2, server.asked("/relevance/interests"))
            assertEquals("That interest is gone.", learned.note(learned.interestNoteKey(PERSONAL, "i1"))?.message)
            learned.changeInterest("i1", "remove")
            runCurrent()
            server.reply(TeamApi.Answer(-1, "too_many", "You have too many interests.", json("""{"code": -1}""")))
            runCurrent()
            val note = learned.note(learned.interestNoteKey(PERSONAL, "i1"))
            assertEquals("You have too many interests.", note?.message)
            assertNull(note?.action)
            assertEquals(2, server.asked("/relevance/interests"))
        }

    @Test
    fun test_an_added_interest_says_when_the_server_rewrote_its_words_and_nothing_typed_sends_nothing() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> ok(interests(5, interest("i1")))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.addDraft(AddDraft("   "))
            assertFalse(learned.addInterest())
            learned.addDraft(AddDraft("  container   ports ", direction = -1, strength = 3))
            assertTrue(learned.addInterest())
            runCurrent()
            assertEquals(
                listOf(
                    "scope" to PERSONAL,
                    "revision" to "5",
                    "action" to "add",
                    "text" to "container ports",
                    "direction" to "-1",
                    "strength" to "3",
                ),
                server.posts().single().params,
            )
            val added = interest("i2", "Container ports", "News about container shipping ports", direction = -1, strength = 3, source = "added", addedBy = VIEWER)
            server.reply(ok(interests(6, interest("i1"), added)))
            runCurrent()
            assertEquals(RelevanceText.of(R.string.relevance_added_rewritten), learned.note(learned.interestNoteKey(PERSONAL, "i2"))?.phrase)
            assertEquals(AddDraft(), learned.interestState().add)
            // Test_RelevanceLearned.kt: words kept as typed, spaces aside, say only that it was added.
            assertEquals(R.string.relevance_added, RelevanceLearned.addedNote(row().copy(description = "Cranes and ports"), " Cranes  and ports"))
        }

    @Test
    fun test_with_no_interest_the_tab_says_where_learning_stands() {
        fun empty(
            available: Boolean?,
            made: Int,
            since: String? = null,
        ) = RelevanceLearned.interestsEmpty(RelevanceLearned.Learning(available, since, made, 3), PERSONAL)
        assertEquals(listOf(RelevanceText.of(R.string.relevance_interests_none_unavailable)), empty(false, 5))
        assertEquals(listOf(RelevanceText.of(R.string.relevance_interests_none_soon)), empty(true, 3))
        val after = RelevanceText.plural(R.plurals.relevance_interests_none_after, 3, Part.Number(3))
        assertEquals(listOf(after), empty(true, 0))
        assertEquals(
            listOf(after, RelevanceText.plural(R.plurals.relevance_interests_made_since, 2, Part.Number(2))),
            empty(true, 2, "2026-11-30T09:00:00Z"),
        )
    }

    // Test_RelevanceLearned.kt: a phrase as English reads it, from res/values/strings.xml, its numbers grouped as
    // RelevanceText.text groups them.
    private fun english(phrase: RelevanceText.Phrase?): String? {
        phrase ?: return null
        val args =
            phrase.args.map { part ->
                when (part) {
                    is Part.Text -> part.value
                    is Part.Res -> TeamStringsXml.string(part.id)
                    is Part.Number -> NumberFormat.getIntegerInstance(Locale.US).format(part.value)
                    else -> error("No English for $part here")
                }
            }
        return if (phrase.plural != 0) {
            TeamStringsXml.plural(phrase.plural, phrase.quantity, *args.toTypedArray())
        } else {
            TeamStringsXml.string(phrase.text, *args.toTypedArray())
        }
    }

    @Test
    fun test_ai_matching_at_rest_shows_only_for_credits_and_the_credits_rows_hide_for_a_plan_without_them() {
        val day = { _: java.time.LocalDate -> "January 1, 2027" }
        val resting = RelevanceLearned.Matching(true, true, "credits", "2027-01-01", 12.35)
        fun said(
            matching: RelevanceLearned.Matching,
            scope: String,
        ) = english(RelevanceLearned.interestsResting(matching, scope, day))
        // Learning interests is free, so it carries on while matching rests and the lines don't say it stops.
        assertEquals(
            "AI matching is paused until January 1, 2027. Stories are still ranked from your reading and training.",
            said(resting, PERSONAL),
        )
        assertEquals(
            "AI matching is paused until January 1, 2027. Stories are still ranked from the team's reading and training.",
            said(resting, TEAM),
        )
        assertEquals(
            "AI matching is paused for the rest of the month. Stories are still ranked from your reading and training.",
            said(resting.copy(until = null), PERSONAL),
        )
        assertEquals(
            "AI matching is paused for the rest of the month. Stories are still ranked from the team's reading and training.",
            said(resting.copy(until = null), TEAM),
        )
        assertNull(RelevanceLearned.interestsResting(resting.copy(reason = "plan"), PERSONAL, day))
        assertNull(RelevanceLearned.interestsResting(resting.copy(available = false), PERSONAL, day))
        assertNull(RelevanceLearned.interestsResting(resting.copy(resting = false), PERSONAL, day))
        val team = RelevanceLearned.interestsCredits(resting, onTeam = true)!!
        assertEquals(R.string.relevance_credits_team_note, team.note)
        assertEquals("12 credits", english(team.matching))
        assertNull(RelevanceLearned.interestsCredits(resting.copy(resting = false), onTeam = false)!!.note)
        assertNull(RelevanceLearned.interestsCredits(resting.copy(reason = "plan"), onTeam = false))
        assertNull(RelevanceLearned.interestsCredits(resting.copy(available = false), onTeam = false))
    }

    @Test
    fun test_the_month_s_matching_credits_read_as_the_credits_screen_reads_them_whatever_else_the_answer_carries() {
        // Matching spends 0.05 credit a story (apps/analyzer/ai_credits.py RELEVANCE_STORIES_PER_CREDIT), and an answer from
        // before learning was free still carries relevance_interests.
        fun amount(used: String?): String? {
            val sent = used?.let { ", \"used\": $it" }.orEmpty()
            val answer = json("""{"code": 1, "revision": 1, "interests": [], "matching": {"available": true, "resting": false$sent}}""")
            val page = RelevanceLearned.pageLoaded(RelevanceLearned.Page(), Kind.INTERESTS, answer)
            return english(RelevanceLearned.interestsCredits(page.matching, onTeam = false)?.matching)
        }
        assertEquals("Less than 1 credit", amount("""{"relevance_matching": 0.35}"""))
        assertEquals("Less than 1 credit", amount("""{"relevance_matching": 0.05}"""))
        assertEquals("1 credit", amount("""{"relevance_matching": 1}"""))
        assertEquals("12 credits", amount("""{"relevance_matching": 12.35}"""))
        assertEquals("1,241 credits", amount("""{"relevance_matching": 1240.5}"""))
        assertEquals("0 credits", amount("""{"relevance_matching": 0}"""))
        assertEquals("3 credits", amount("""{"relevance_matching": 3.2, "relevance_interests": 135}"""))
        for (missing in listOf("{}", "null", """{"relevance_matching": null}""", """{"relevance_matching": "nan"}""", null)) {
            assertEquals("$missing", "0 credits", amount(missing))
        }
    }

    // ===== Presses, contributions and Reset =====

    @Test
    fun test_a_press_made_on_the_screen_carries_its_side_and_waits_in_the_store_the_story_list_shares() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" ->
                            ok(
                                json(
                                    """{"code": 1, "own_press_count": 0, "presses": [{"story_hash": "69:abc", "story_feed_id": 69,
                                        "story_title": "Dock vote", "story_permalink": "https://example.com", "date": "2026-12-01T10:00:00Z",
                                        "value": 1, "user_id": 202, "username": "priya"}]}""",
                                ),
                            )
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, teamName = "Harbor Desk", isTeamSite = { it == "69" }, tab = Tab.VOTES, scope = TEAM)
            learned.open()
            runCurrent()
            learned.pressFromList("69:abc", RelevancePress.LESS)
            runCurrent()
            assertEquals(
                listOf("story_hash" to "69:abc", "value" to "-1", "scope" to TEAM),
                server.posts().single().params,
            )
            // Test_RelevanceLearned.kt: the team's side ranks a team site in the story list, so the story's rows there
            // show this press while it waits; the person's own side keeps its presses of that story apart.
            assertEquals(-1, RelevanceLists.shownVote("69:abc"))
            assertEquals("personal:69:abc", learned.storeKey(PERSONAL, "69:abc"))
            server.reply(ok(json("""{"code": 1, "value": -1}""")))
            runCurrent()
            val row = learned.page(Kind.HISTORY).rowsOf<RelevanceLearned.PressRow>().single()
            assertEquals(-1, row.value)
            assertEquals(VIEWER, row.userId)
            assertEquals(-1, RelevanceLists.shownVote("69:abc"))
        }

    @Test
    fun test_removing_a_contribution_sends_its_story_kind_and_side_and_undo_made_while_it_is_out_goes_after_its_answer() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" -> ok(json("""{"code": 1, "own_press_count": 0, "presses": []}"""))
                        "/relevance/contributions" ->
                            ok(
                                json(
                                    """{"code": 1, "contributions": [{"story_hash": "69:def", "story_feed_id": 69, "story_title": "Long read",
                                        "story_permalink": "https://example.com", "date": "2026-12-01T10:00:00Z", "kind": "read",
                                        "seconds": 95, "excluded": false}]}""",
                                ),
                            )
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, tab = Tab.TAUGHT)
            learned.open()
            runCurrent()
            fun excluded() = learned.page(Kind.CONTRIBUTIONS).rowsOf<RelevanceLearned.ContributionRow>().single().excluded
            learned.changeContribution("69:def:read", restore = false)
            runCurrent()
            assertTrue(excluded())
            assertEquals(listOf("story_hash" to "69:def", "kind" to "read", "scope" to PERSONAL), server.posts().single().params)
            // Test_RelevanceLearned.kt: a page that comes while the removal waits shows the row removed.
            learned.loadList(Kind.CONTRIBUTIONS, false, PERSONAL)
            runCurrent()
            assertTrue(excluded())
            // Test_RelevanceLearned.kt: Undo shows at once but waits for Remove's answer, so the server takes them in order.
            learned.changeContribution("69:def:read", restore = true)
            runCurrent()
            assertFalse(excluded())
            assertEquals(1, server.posts().size)
            server.reply(ok(json("""{"code": 1, "excluded": true}""")))
            runCurrent()
            assertEquals(2, server.asked("/relevance/profile"))
            assertEquals(listOf("story_hash" to "69:def", "kind" to "read", "scope" to PERSONAL, "restore" to "1"), server.posts()[1].params)
            assertFalse(excluded())
            server.reply(ok(json("""{"code": 1, "excluded": false}""")))
            runCurrent()
            assertFalse(excluded())
            assertEquals(2, server.posts().size)
        }

    @Test
    fun test_two_quick_presses_on_the_screen_go_one_after_the_other_and_are_settled_after_the_screen_closes() =
        runTest {
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" -> ok(history(press("69:abc", 1)))
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val closing = Job()
            val learned = model(server, tab = Tab.VOTES, screen = CoroutineScope(backgroundScope.coroutineContext + closing))
            learned.open()
            runCurrent()
            learned.pressFromList("69:abc", RelevancePress.LESS)
            runCurrent()
            // Test_RelevanceLearned.kt: More pressed again before Less is answered shows at once and waits for that answer.
            learned.pressFromList("69:abc", RelevancePress.MORE)
            runCurrent()
            val key = learned.storeKey(PERSONAL, "69:abc")
            assertEquals(1, RelevanceLists.presses.shown(key))
            assertEquals(listOf("story_hash" to "69:abc", "value" to "-1", "scope" to PERSONAL), server.posts().single().params)
            // Test_RelevanceLearned.kt: the screen closes while Less is out; its answer sends More, whose answer settles it.
            closing.cancel()
            server.reply(ok(json("""{"code": 1, "value": -1}""")))
            runCurrent()
            assertEquals(listOf("story_hash" to "69:abc", "value" to "1", "scope" to PERSONAL), server.posts()[1].params)
            server.reply(ok(json("""{"code": 1, "value": 1}""")))
            runCurrent()
            assertNull(RelevanceLists.presses.shown(key))
            assertEquals(1, RelevanceLists.held("69:abc").value)
        }

    @Test
    fun test_a_page_of_contributions_asked_before_a_changes_answer_shows_what_it_confirmed_and_one_asked_after_wins() =
        runTest {
            // Test_RelevanceLearned.kt: each page of contributions in turn: answered at once with excluded, or held (null).
            val pages = ArrayDeque(listOf(false, null, false, null))
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/contributions" -> pages.removeFirst()?.let { ok(contributions(it)) }
                        "/relevance/history" -> ok(history())
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, tab = Tab.TAUGHT)
            learned.open()
            runCurrent()
            fun excluded() = learned.page(Kind.CONTRIBUTIONS).rowsOf<RelevanceLearned.ContributionRow>().single().excluded
            learned.changeContribution("69:def:read", restore = false)
            runCurrent()
            learned.loadList(Kind.CONTRIBUTIONS, false, PERSONAL)
            runCurrent()
            server.reply("/relevance/remove_contribution", ok(json("""{"code": 1, "excluded": true}""")))
            runCurrent()
            // Test_RelevanceLearned.kt: the page asked before the answer, arriving after it, still lists the row as it was.
            server.reply("/relevance/contributions", ok(contributions(false)))
            runCurrent()
            assertTrue(excluded())
            // Test_RelevanceLearned.kt: a page asked after the answer is newer (Undo on another device) and wins.
            learned.loadList(Kind.CONTRIBUTIONS, false, PERSONAL)
            runCurrent()
            assertFalse(excluded())
            // Test_RelevanceLearned.kt: a Remove that gets no answer changes nothing on the server, so a page asked
            // before the failure and arriving after it wins too.
            learned.changeContribution("69:def:read", restore = false)
            runCurrent()
            learned.loadList(Kind.CONTRIBUTIONS, false, PERSONAL)
            runCurrent()
            server.reply("/relevance/remove_contribution", TeamApi.Answer(null, null, null, null))
            runCurrent()
            assertFalse(excluded())
            server.reply("/relevance/contributions", ok(contributions(true)))
            runCurrent()
            assertTrue(excluded())
        }

    @Test
    fun test_a_page_of_presses_asked_before_a_presss_answer_shows_what_it_confirmed_and_one_asked_after_wins() =
        runTest {
            // Test_RelevanceLearned.kt: each page of More and less in turn: the story's value answered at once, or held.
            val pages = ArrayDeque(listOf(1, 1, null, 0))
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" -> pages.removeFirst()?.let { ok(history(press("69:abc", it))) }
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, tab = Tab.VOTES)
            learned.open()
            runCurrent()
            fun value() = learned.page(Kind.HISTORY).rowsOf<RelevanceLearned.PressRow>().single().value
            learned.pressFromList("69:abc", RelevancePress.LESS)
            runCurrent()
            // Test_RelevanceLearned.kt: a page that arrives while the press is out shows the press.
            learned.loadList(Kind.HISTORY, false, PERSONAL)
            runCurrent()
            assertEquals(-1, value())
            learned.loadList(Kind.HISTORY, false, PERSONAL)
            runCurrent()
            server.reply("/relevance/feedback", ok(json("""{"code": 1, "value": -1}""")))
            runCurrent()
            // Test_RelevanceLearned.kt: the page asked before the answer shows what it confirmed, and a press that fails
            // afterwards goes back to that, not to the page's older value.
            server.reply("/relevance/history", ok(history(press("69:abc", 1))))
            runCurrent()
            assertEquals(-1, value())
            learned.pressFromList("69:abc", RelevancePress.MORE)
            runCurrent()
            server.reply("/relevance/feedback", TeamApi.Answer(null, null, null, null))
            runCurrent()
            assertEquals(-1, value())
            // Test_RelevanceLearned.kt: a page asked after the answer is newer (cleared on another device) and wins.
            learned.loadList(Kind.HISTORY, false, PERSONAL)
            runCurrent()
            assertEquals(0, value())
        }

    @Test
    fun test_each_list_of_presses_keeps_its_own_confirmed_press_so_a_newer_page_of_one_leaves_the_other_alone() =
        runTest {
            // Test_RelevanceLearned.kt: More and less, and the person's own presses, on the team's side: each page in turn.
            val more = ArrayDeque(listOf(1, 0))
            val mine = ArrayDeque(listOf(1, null))
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" -> {
                            val pages = if ("mine" to "1" in request.params) mine else more
                            pages.removeFirst()?.let { ok(history(press("69:abc", it))) }
                        }
                        "/relevance/contributions" -> ok(json("""{"code": 1, "contributions": []}"""))
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, teamName = "Harbor Desk", isTeamSite = { it == "69" }, tab = Tab.VOTES, scope = TEAM)
            learned.open()
            runCurrent()
            learned.switchTab(Tab.TAUGHT)
            runCurrent()
            fun value(kind: Kind) = learned.page(kind, TEAM).rowsOf<RelevanceLearned.PressRow>().single().value
            learned.pressFromList("69:abc", RelevancePress.LESS)
            runCurrent()
            learned.loadList(Kind.MINE, false, TEAM)
            runCurrent()
            server.reply("/relevance/feedback", ok(json("""{"code": 1, "value": -1}""")))
            runCurrent()
            // Test_RelevanceLearned.kt: a newer page of More and less (cleared elsewhere) wins in More and less only.
            learned.loadList(Kind.HISTORY, false, TEAM)
            runCurrent()
            assertEquals(0, value(Kind.HISTORY))
            // Test_RelevanceLearned.kt: the person's own list, asked before the answer, still shows what it confirmed.
            server.reply("/relevance/history", ok(history(press("69:abc", 1))))
            runCurrent()
            assertEquals(-1, value(Kind.MINE))
        }

    @Test
    fun test_the_persons_own_press_count_keeps_a_press_saved_while_a_page_was_on_its_way_and_takes_a_newer_pages_count() =
        runTest {
            val pages = ArrayDeque(listOf<Int?>(5, null, 6))
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/history" -> pages.removeFirst()?.let { ok(history(press("69:abc", 0), own = it)) }
                        "/relevance/contributions" -> ok(json("""{"code": 1, "contributions": []}"""))
                        "/relevance/interests" -> ok(interests(1))
                        "/relevance/profile" -> ok(profile)
                        else -> null
                    }
                }
            val learned = model(server, tab = Tab.TAUGHT)
            learned.open()
            runCurrent()
            fun count() = RelevanceLearned.taughtPresses(learned.page(Kind.HISTORY), VIEWER, PERSONAL).count
            assertEquals(5, count())
            learned.loadList(Kind.HISTORY, false, PERSONAL)
            runCurrent()
            learned.pressFromList("69:abc", RelevancePress.MORE)
            runCurrent()
            server.reply("/relevance/feedback", ok(json("""{"code": 1, "value": 1}""")))
            runCurrent()
            // Test_RelevanceLearned.kt: the page asked before the press reached the server counts 5 without it.
            server.reply("/relevance/history", ok(history(press("69:abc", 0), own = 5)))
            runCurrent()
            assertEquals(6, count())
            // Test_RelevanceLearned.kt: a page asked after it counts it already.
            learned.loadList(Kind.HISTORY, false, PERSONAL)
            runCurrent()
            assertEquals(6, count())
        }

    @Test
    fun test_the_site_names_a_page_lacks_are_read_together_and_drawn_once() =
        runTest {
            val reads = mutableListOf<List<String>>()
            var drawn = 0
            val titles =
                SiteTitles(backgroundScope, { ids ->
                    reads += ids
                    ids.associateWith { if (it == "3") null else "Site $it" }
                }) { drawn += 1 }
            listOf("1", "2", "1", "3").forEach { assertNull(titles.title(it)) }
            titles.askMissing()
            runCurrent()
            assertEquals(listOf(listOf("1", "2", "3")), reads)
            assertEquals(1, drawn)
            assertEquals("Site 2", titles.title("2"))
            assertTrue(titles.known("1"))
            assertFalse(titles.followed("3"))
            titles.askMissing()
            runCurrent()
            assertEquals(1, reads.size)
        }

    @Test
    fun test_turning_the_device_keeps_the_screens_model_with_its_drafts_and_draws_on_the_new_screen_only() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            try {
                val server =
                    Server { request ->
                        when (request.path) {
                            "/relevance/interests" -> ok(interests(1, interest("i1")))
                            "/relevance/profile" -> ok(profile)
                            else -> null
                        }
                    }
                val holder = RelevanceLearnedHolder()
                var made = 0
                val make = { scope: CoroutineScope, changed: () -> Unit ->
                    made += 1
                    RelevanceLearnedModel(server::send, scope, VIEWER, "maya", null, { false }, {}, changed)
                }
                var firstDrawn = 0
                val first = { firstDrawn += 1 }
                val learned = holder.attach(first, make)
                runCurrent()
                learned.openEditor("i1")
                val draft = EditorDraft("Port autom", "Cranes and terminal software at container ports")
                learned.editDraft("i1", draft)
                learned.addDraft(AddDraft("container po", direction = -1))
                // Test_RelevanceLearned.kt: the device turns, and the screen is made again with half typed drafts.
                holder.detach(first)
                var secondDrawn = 0
                val second = { secondDrawn += 1 }
                val again = holder.attach(second, make)
                assertEquals(1, made)
                assertEquals(draft, again.interestState().editing["i1"])
                assertEquals(AddDraft("container po", direction = -1), again.interestState().add)
                val drawnBefore = firstDrawn
                again.toggleRemoved()
                assertEquals(drawnBefore, firstDrawn)
                assertEquals(1, secondDrawn)
            } finally {
                Dispatchers.resetMain()
            }
        }

    @Test
    fun test_reset_sends_the_word_as_typed_for_the_side_shown_and_a_load_from_before_it_never_lands() =
        runTest {
            // Test_RelevanceLearned.kt: the side's first header and interests are still on their way when Reset is made.
            val fresh = json("""{"code": 1, "exists": false, "learned": false, "presses": 0, "totals": {"presses": 0}}""")
            var asked = 0
            val server =
                Server { request ->
                    when (request.path) {
                        "/relevance/interests" -> if (asked++ < 2) null else ok(interests(9))
                        "/relevance/profile" -> if (asked++ < 2) null else ok(fresh)
                        else -> null
                    }
                }
            val learned = model(server)
            learned.open()
            runCurrent()
            learned.askReset()
            learned.confirmReset("rest")
            runCurrent()
            assertTrue(server.posts().isEmpty())
            assertEquals(R.string.relevance_reset_mistyped, learned.reset().failure?.text)
            learned.confirmReset(" Reset ")
            runCurrent()
            assertEquals(TeamRequests.Request("/relevance/reset", listOf("scope" to PERSONAL, "confirm" to "Reset"), retry = false), server.posts().single())
            server.reply("/relevance/reset", ok(json("""{"code": 1}""")))
            runCurrent()
            assertEquals(R.string.relevance_reset_done, learned.reset().done)
            assertEquals(2, server.asked("/relevance/profile"))
            assertEquals(2, server.asked("/relevance/interests"))
            // Test_RelevanceLearned.kt: the answers asked for before the reset come last, and the side keeps its new ones.
            server.reply("/relevance/profile", ok(profile))
            server.reply("/relevance/interests", ok(interests(3, interest("i1"))))
            runCurrent()
            assertEquals(fresh, learned.profile().answer)
            assertEquals(9, learned.page(Kind.INTERESTS).revision)
            assertTrue(learned.page(Kind.INTERESTS).rowsOf<InterestRow>().isEmpty())
        }

    // ===== Above a list in relevance order =====

    @Test
    fun test_got_it_keeps_the_dismissal_on_the_account_as_the_web_does_and_one_kept_only_on_this_device_is_sent_once() =
        runTest {
            val kept = mutableMapOf<String, Boolean>()
            val prefs = mockk<PrefsRepo>()
            every { prefs.getBoolean(any(), any()) } answers { kept[firstArg()] ?: secondArg() }
            every { prefs.putBoolean(any(), any()) } answers { kept[firstArg()] = secondArg() }
            val sent = mutableListOf<Pair<String, String>>()
            var saves = true
            val send: suspend (String, String) -> Boolean = { key, value ->
                sent += key to value
                saves
            }
            // Test_RelevanceLearned.kt: put away on the web, which keeps "true" as text, and brought back there.
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": "true"}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertTrue(RelevanceIntroPreference.dismissed(prefs))
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": false}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertFalse(RelevanceIntroPreference.dismissed(prefs))
            assertTrue(sent.isEmpty())
            // Test_RelevanceLearned.kt: Got it here puts it away at once; a save that doesn't go through waits on this
            // device and goes with the next feed list load, once.
            saves = false
            RelevanceIntroPreference.dismiss(prefs, backgroundScope, send)
            assertTrue(RelevanceIntroPreference.dismissed(prefs))
            runCurrent()
            assertEquals(listOf("relevance_intro_dismissed" to "true"), sent)
            saves = true
            RelevanceIntroPreference.accountLoaded(prefs, json("""{}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertEquals(2, sent.size)
            assertTrue(RelevanceIntroPreference.dismissed(prefs))
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": "true"}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertEquals(2, sent.size)
            // Test_RelevanceLearned.kt: once sent, this device holds nothing of its own: the account alone decides.
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": false}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertFalse(RelevanceIntroPreference.dismissed(prefs))
            assertEquals(2, sent.size)
        }

    @Test
    fun test_a_feed_list_asked_before_got_it_was_saved_never_brings_the_card_back_and_one_asked_after_decides() =
        runTest {
            val kept = mutableMapOf<String, Boolean>()
            val prefs = mockk<PrefsRepo>()
            every { prefs.getBoolean(any(), any()) } answers { kept[firstArg()] ?: secondArg() }
            every { prefs.putBoolean(any(), any()) } answers { kept[firstArg()] = secondArg() }
            val send: suspend (String, String) -> Boolean = { _, _ -> true }
            // Test_RelevanceLearned.kt: a feed list request is out when Got it is saved, and its answer comes after.
            val before = RelevanceIntroPreference.feedListAsked()
            RelevanceIntroPreference.dismiss(prefs, backgroundScope, send)
            runCurrent()
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": false}"""), before, send)
            assertTrue(RelevanceIntroPreference.dismissed(prefs))
            // Test_RelevanceLearned.kt: a request started after the save is newer, and what it says stands.
            RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": false}"""), RelevanceIntroPreference.feedListAsked(), send)
            assertFalse(RelevanceIntroPreference.dismissed(prefs))
        }

    @Test
    fun test_got_it_saved_between_a_feed_list_answers_check_and_its_write_leaves_the_card_away() =
        runTest {
            val kept = java.util.concurrent.ConcurrentHashMap<String, Boolean>()
            val prefs = mockk<PrefsRepo>()
            every { prefs.getBoolean(any(), any()) } answers { kept[firstArg()] ?: secondArg() }
            every { prefs.putBoolean(any(), any()) } answers { kept[firstArg()] = secondArg() }
            val asked = RelevanceIntroPreference.feedListAsked()
            val answered = CountDownLatch(1)
            var saver: Thread? = null
            // Test_RelevanceLearned.kt: Got it's answer comes on another thread once the feed list answer has passed its
            // check and before it is written, the hook standing the test between the two. The writer is let go only once
            // the saver, past its answer, either waits on the lock or has written; neither within the time fails the test.
            RelevanceIntroPreference.betweenCheckAndWrite = {
                val thread =
                    Thread {
                        RelevanceIntroPreference.dismiss(prefs, CoroutineScope(Dispatchers.Unconfined)) { _, _ ->
                            answered.countDown()
                            true
                        }
                    }
                saver = thread
                thread.start()
                assertTrue("Got it's answer never came", answered.await(5, TimeUnit.SECONDS))
                val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(5)
                while (thread.isAlive && thread.state != Thread.State.BLOCKED) {
                    assertTrue("the saver neither waited on the lock nor wrote", System.nanoTime() < deadline)
                    Thread.sleep(1)
                }
            }
            try {
                RelevanceIntroPreference.accountLoaded(prefs, json("""{"relevance_intro_dismissed": false}"""), asked) { _, _ -> true }
            } finally {
                RelevanceIntroPreference.betweenCheckAndWrite = null
            }
            saver?.join(5_000)
            assertTrue(RelevanceIntroPreference.dismissed(prefs))
        }

    @Test
    fun test_the_first_run_card_shows_until_dismissed_and_says_when_there_is_nothing_to_go_on() {
        fun list(
            counts: Map<String, Int>,
            ranking: Int,
            tiers: Map<String, Int>,
        ): Pair<RelevanceList, List<RelevanceList.Shown>> {
            val list = RelevanceList("feed:69")
            list.takeAnswer(RelevanceList.Answer("relevance", "snap1", null, counts, 0, false, null, ranking = ranking, unranked = 0))
            list.noteStories(tiers.map { (hash, tier) -> RelevanceList.PageStory(hash, tier, (tier + 2) * RelevanceRules.TIER_SPAN + 1, false, false) })
            return list to tiers.keys.map { RelevanceList.Shown(it, false) }
        }
        val (neutral, shown) = list(mapOf("0" to 2), 0, mapOf("a" to 0, "b" to 0))
        assertEquals(RelevanceList.Intro(RelevanceList.Intro.Card.NOTHING, null), neutral.intro(shown, dismissed = false))
        assertEquals(RelevanceList.Intro(null, RelevanceList.Intro.Line(RelevanceList.Intro.LineKind.NOTHING)), neutral.intro(shown, dismissed = true))
        // Test_RelevanceLearned.kt: stories still being ranked aren't "nothing to go on"; the line counts them.
        val (ranking, rankingShown) = list(mapOf("0" to 2), 4, mapOf("a" to 0, "b" to 0))
        assertEquals(
            RelevanceList.Intro(RelevanceList.Intro.Card.FIRST, RelevanceList.Intro.Line(RelevanceList.Intro.LineKind.RANKING, 4)),
            ranking.intro(rankingShown, dismissed = false),
        )
        val (sorted, sortedShown) = list(mapOf("2" to 1, "0" to 1), 0, mapOf("a" to 2, "b" to 0))
        assertEquals(RelevanceList.Intro(RelevanceList.Intro.Card.FIRST, null), sorted.intro(sortedShown, dismissed = false))
        assertTrue(sorted.intro(sortedShown, dismissed = true).empty)
    }

    private companion object {
        const val VIEWER = 101L
    }
}
