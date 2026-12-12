package com.newsblur.organize.ai

import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.MainDispatcherRule
import com.newsblur.R
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import com.newsblur.team.TeamReorganizeOutcome
import com.newsblur.team.TeamStringsXml
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/*
 * Test_ReorganizeTeam.kt: Reorganize with AI on a team (ReorganizeViewModel.kt, ReorganizeApi.kt, ReorganizeTeamText.kt),
 * driven by answers shaped as apps/reorganize/views.py gives them. ReorganizeApi, or the NetworkClient under it, is
 * mocked: no test sends a request.
 *
 * The ways this can fail, listed before the tests:
 * 1. The team's band shows for an account on no team, is saved as a lock, is counted among the sites sent, or
 *    disappears after a lock save.
 * 2. A member, or an account on no team, or an answer from an older server without team_run, gets the switch.
 * 3. A request on Team folders goes without scope=team, or one on My folders with it; the team's keep locks are
 *    cleared by a save; set_aside or decisions_version go where they shouldn't.
 * 4. One scope's proposal, locks or choices show under the other, as when an answer sent before a switch lands after.
 * 5. A refusal of the contract's section 4, or a run error of its section 5, shows the general line or the personal
 *    run's sentence; a team undo's own sentence (message) is lost; losing the seat leaves the team's run showing.
 * 6. A second manager applies a version of the choices other than the one on screen, or a stale refusal isn't drawn
 *    again from its answer.
 * 7. A new start sets aside the team's ready proposal without asking.
 * 8. The room on a team leaves out what the apply frees, or reads an older answer's room wrongly.
 * 9. The confirm, applied and undone screens of the team's proposal say a reader's own words.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class Test_ReorganizeTeam {
    @get:Rule val main = MainDispatcherRule()

    private val api = mockk<ReorganizeApi>()

    private fun json(text: String): JsonObject = JsonParser.parseString(text).asJsonObject

    private fun done(text: String) = ReorganizeAnswer.Done(json(text))

    private fun model() = ReorganizeViewModel(api, mockk(relaxed = true), mockk(relaxed = true), mockk(relaxed = true), mockk(relaxed = true))

    /** A sentence as a reader sees it in English, from res/values/strings.xml. */
    private fun say(text: UiText?): String? =
        when (text) {
            null -> null
            is UiText.Res -> TeamStringsXml.string(text.id, *text.args.map(::value).toTypedArray())
            is UiText.Plural -> TeamStringsXml.plural(text.id, text.count, *text.args.map(::value).toTypedArray())
            is UiText.Raw -> text.text
            is UiText.Names -> TeamStringsXml.names(text.names.map { say(it).orEmpty() })
        }

    private fun value(arg: Any): Any = if (arg is UiText) say(arg).orEmpty() else arg

    // Test_ReorganizeTeam.kt: maya (user 7) is the team's owner; devon (user 2) a manager.
    private val limits =
        """{"can_apply": true, "period": "day", "limit": 10, "remaining": 9, "next_date": null, "running": false,
            "sites_left": 0, "team_name": "Harbor Dispatch"}"""
    private val teamRun = """{"team_id": 939500, "team_name": "Harbor Dispatch"}"""

    /** A review whose tally's approved count marks the answer it came from. */
    private fun review(marker: Int) =
        """{"moves": [{"id": "m1", "feed_id": 1, "source_id": "[]", "destination_id": "[\"City Hall\"]", "offered": true,
                       "turned_down": false, "filters": ["all"]}],
            "tally": {"approved": $marker}}"""

    private fun teamProposal(
        id: String,
        status: String = "ready",
        version: Int = 3,
        more: String = "",
    ) = """{"id": "$id", "status": "$status", "scope": "team", "team_id": 939500, "can_undo": ${status == "applied"},
            "made_by": {"user_id": 2, "username": "devon"}, "made_date": "2026-12-01T10:00:00Z",
            "decided_by": {"user_id": 2, "username": "devon"}, "decisions_version": $version, "review": ${review(version)}$more}"""

    private fun personalStatus(
        proposal: String = "null",
        run: String? = teamRun,
    ) = """{"code": 1, "user_id": 7, "limits": $limits, "locks": {"keep": [], "skip": []},
            "setup": {"folders": [{"path": ["Desk"], "name": "Desk", "depth": 0, "sites": 2, "lock": null}], "sites_sent": 2, "total_sites": 2},
            "proposal": $proposal${run?.let { ", \"team_run\": $it" }.orEmpty()}}"""

    private fun teamStatus(proposal: String = "null") =
        """{"code": 1, "user_id": 7, "scope": "team", "team_run": $teamRun, "limits": $limits,
            "tree": [{"path": [], "feed_ids": [1], "left_out": null}, {"path": ["City Hall"], "feed_ids": [2], "left_out": null},
                     {"path": ["Metro"], "feed_ids": [3], "left_out": null}, {"path": ["Tips"], "feed_ids": [4], "left_out": "audience"}],
            "pinned_feed_ids": [4], "locks": {"keep": [["City Hall"]], "skip": []},
            "setup": {"folders": [{"path": ["City Hall"], "name": "City Hall", "depth": 0, "sites": 1, "lock": "own"},
                                  {"path": ["Metro"], "name": "Metro", "depth": 0, "sites": 1, "lock": null},
                                  {"path": ["Tips"], "name": "Tips", "depth": 0, "sites": 1, "lock": "own"}],
                      "sites_sent": 2, "total_sites": 4},
            "proposal": $proposal, "superseded_undo": null}"""

    /** Every status request, with the scope it asked for and the answer the test gives it when it chooses. */
    private val statuses = mutableListOf<Pair<ReorganizeScope, CompletableDeferred<ReorganizeAnswer>>>()

    private fun holdStatuses() {
        coEvery { api.status(any(), any()) } coAnswers {
            val answer = CompletableDeferred<ReorganizeAnswer>()
            statuses += secondArg<ReorganizeScope>() to answer
            answer.await()
        }
    }

    private fun answerStatus(
        index: Int,
        text: String,
    ) = statuses[index].second.complete(done(text))

    // Rule: a teammate's own Set up lists the team's folder apart from their own rows: never a lock they save, never
    // among the sites sent, kept through a lock save's answer (which reads no seat and so has no team_folder), and gone
    // once a status says the reader holds no seat. Breaks if a lock save's setup replaces the band's, which drops it.
    @Test
    fun test_a_teammates_own_set_up_keeps_the_team_folder_out_of_its_rows_and_locks_and_through_a_lock_save() =
        runTest(main.dispatcher) {
            val rows =
                """[{"path": ["News"], "name": "News", "depth": 0, "sites": 1, "lock": null},
                    {"path": ["Tech"], "name": "Tech", "depth": 0, "sites": 1, "lock": null}]"""
            coEvery { api.status(any(), any()) } returnsMany
                listOf(
                    done(
                        """{"code": 1, "team_run": null, "proposal": null,
                            "setup": {"folders": $rows, "sites_sent": 2, "total_sites": 2,
                                      "team_folder": {"name": "Harbor Dispatch", "sites": 4}}}""",
                    ),
                    done("""{"code": 1, "team_run": null, "proposal": null, "setup": {"folders": $rows, "sites_sent": 2, "total_sites": 2}}"""),
                )
            val skips = mutableListOf<List<List<String>>>()
            coEvery { api.saveLocks(capture(skips), any(), any(), any(), any()) } returns
                done(
                    """{"code": 1, "locks": {"keep": [], "skip": [["News"]]},
                        "setup": {"folders": [{"path": ["News"], "name": "News", "depth": 0, "sites": 1, "lock": "own"},
                                              {"path": ["Tech"], "name": "Tech", "depth": 0, "sites": 1, "lock": null}],
                                  "sites_sent": 1, "total_sites": 2}}""",
                )
            val model = model()
            model.load()
            advanceUntilIdle()

            assertEquals(ReorganizeTeamFolder("Harbor Dispatch", 4), model.state.value.setup?.teamFolder)
            assertEquals(listOf(listOf("News"), listOf("Tech")), model.state.value.setupFolders.map { it.path })
            assertEquals(2, model.state.value.setup?.sitesSent)

            model.toggleSetupLock(model.state.value.setupFolders.first())
            advanceUntilIdle()

            assertEquals(listOf(listOf(listOf("News"))), skips)
            assertEquals(ReorganizeTeamFolder("Harbor Dispatch", 4), model.state.value.setup?.teamFolder)
            assertEquals("own", model.state.value.setupFolders.first().lock)

            model.load()
            advanceUntilIdle()

            assertNull(model.state.value.setup?.teamFolder)
        }

    // Rule: only a status naming team_run (an owner or manager of an active team) offers Team folders. A member's status
    // (team_run null, though its limits name the team) and an older server's (no team_run at all) leave the tab as it
    // always was: no switch, and nothing team shaped sent. Breaks if switchScope moves to the team's folders without
    // team_run, which sends a member's requests with scope=team.
    @Test
    fun test_only_an_owner_or_manager_gets_the_switch_and_an_answer_without_the_team_keys_changes_nothing() =
        runTest(main.dispatcher) {
            coEvery { api.status(any(), any()) } returnsMany listOf(done(personalStatus(run = "null")), done(personalStatus(run = null)))
            val model = model()
            model.load()
            advanceUntilIdle()

            assertNull(model.state.value.teamRun)
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            assertEquals(ReorganizeScope.PERSONAL, model.state.value.scope)

            model.load()
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()

            assertNull(model.state.value.teamRun)
            assertEquals(ReorganizeScope.PERSONAL, model.state.value.scope)
            coVerify(exactly = 0) { api.status(any(), ReorganizeScope.TEAM) }
        }

    // Rule: on Team folders every request carries scope=team, and a reader's own carry no scope at all, as they always
    // went. The team's keep locks still locked go back as keep (the server clears a list sent empty), set_aside goes
    // only on the team's start, and decisions_version only when given. Breaks if a request leaves the scope out, or
    // adds it on My folders.
    @Test
    fun test_every_request_on_team_folders_carries_scope_team_and_none_on_my_folders() =
        runTest {
            val network = mockk<NetworkClient>()
            val sent = mutableListOf<Map<String, String>>()
            val response = mockk<APIResponse>()
            every { response.responseBody } returns """{"code": 1}"""

            fun record(values: ValueMultimap): APIResponse {
                val body = values.asFormEncodedRequestBody() as FormBody
                sent += (0 until body.size).associate { body.name(it) to body.value(it) }
                return response
            }
            coEvery { network.get(any<String>(), any<ValueMultimap>()) } answers { record(secondArg()) }
            coEvery { network.post(any<String>(), any<ValueMultimap>()) } answers { record(secondArg()) }
            coEvery { network.postWithoutRetry(any(), any(), any()) } answers { record(secondArg()) }
            val requests = ReorganizeApi(network)

            suspend fun everyRequest(scope: ReorganizeScope) {
                requests.status(scope = scope)
                requests.saveLocks(listOf(listOf("Metro")), "t1", keep = listOf(listOf("City Hall")), scope = scope)
                requests.propose(ProposeForm(), scope, setAside = "t1")
                requests.decide("t1", listOf(ReorganizeIntent.toggleMove("m1")), scope = scope)
                requests.revise("t1", "Put the harbor with the city.", scope)
                requests.apply("t1", decisionsVersion = 4, scope = scope)
                requests.undo("t1", scope)
            }
            everyRequest(ReorganizeScope.TEAM)
            assertEquals(7, sent.size)
            assertTrue(sent.all { it["scope"] == "team" })
            assertEquals("""[["City Hall"]]""", sent[1]["keep"])
            assertEquals("""[["Metro"]]""", sent[1]["skip"])
            assertEquals("t1", sent[2]["set_aside"])
            assertEquals("4", sent[5]["decisions_version"])

            sent.clear()
            everyRequest(ReorganizeScope.PERSONAL)
            assertTrue(sent.none { it.containsKey("scope") })
            assertFalse(sent[2].containsKey("set_aside"))

            sent.clear()
            requests.apply("p1")
            assertEquals(mapOf("proposal_id" to "p1"), sent.single())
        }

    // Rule: a switch drops what is still out for the scope left. An apply of the team's proposal refused, whose status
    // read answers after the reader moved to My folders, must not put the team's proposal on My folders; each scope's
    // status brings its own run back as the server holds it. Breaks if showServerState takes an answer from before the
    // switch.
    @Test
    fun test_switching_scopes_never_mixes_one_runs_proposal_into_the_other() =
        runTest(main.dispatcher) {
            holdStatuses()
            coEvery { api.apply(any(), any(), any()) } returns
                ReorganizeAnswer.Refused("already_applied", json("""{"code": -1, "reason": "already_applied", "limits": $limits}"""))
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            assertEquals(ReorganizeScope.TEAM, statuses[1].first)
            answerStatus(1, teamStatus(teamProposal("t1")))
            advanceUntilIdle()
            assertEquals("t1", model.state.value.proposal?.id)
            assertEquals(listOf(listOf("City Hall")), model.state.value.teamLocks?.keep)

            model.apply()
            advanceUntilIdle()
            assertEquals(ReorganizeScope.TEAM, statuses[2].first)
            model.switchScope(ReorganizeScope.PERSONAL)
            advanceUntilIdle()
            answerStatus(3, personalStatus(proposal = """{"id": "p1", "status": "ready", "review": ${review(1)}}"""))
            advanceUntilIdle()
            answerStatus(2, teamStatus(teamProposal("t1", status = "applied")))
            advanceUntilIdle()

            assertEquals(ReorganizeScope.PERSONAL, model.state.value.scope)
            assertEquals("p1", model.state.value.proposal?.id)
            assertFalse(model.state.value.teamProposal)
            assertNull(model.state.value.teamLocks)
            assertNull(model.state.value.notice)

            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(4, teamStatus(teamProposal("t1", status = "applied")))
            advanceUntilIdle()
            assertEquals(ReorganizeScreen.APPLIED, model.state.value.screen)
        }

    // Rule: the version an apply of the team's proposal sends is the one of the choices on screen. A status sent before
    // a save and answering after it is left out, and an apply refused decisions_changed draws the review again from the
    // refusal's proposal, says who changed it, and sends that version next. Breaks if any status answer replaces the
    // review and its version, which applies choices the reader never saw.
    @Test
    fun test_a_second_managers_apply_sends_the_version_on_screen_and_redraws_choices_a_teammate_changed() =
        runTest(main.dispatcher) {
            holdStatuses()
            coEvery { api.decide(any(), any(), any(), any()) } returns
                done("""{"code": 1, "decisions_version": 4, "review": ${review(4)}}""")
            val versions = mutableListOf<Int?>()
            coEvery { api.apply(any(), captureNullable(versions), ReorganizeScope.TEAM) } returnsMany
                listOf(
                    ReorganizeAnswer.Refused(
                        "decisions_changed",
                        json("""{"code": -1, "reason": "decisions_changed", "limits": $limits, "proposal": ${teamProposal("t1", version = 6)}}"""),
                    ),
                    done("""{"code": 1, "proposal": ${teamProposal("t1", status = "applied", version = 6)}}"""),
                )
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(1, teamStatus(teamProposal("t1")))
            advanceUntilIdle()
            assertEquals(3, model.state.value.decisionsVersion)

            model.load(quiet = true)
            advanceUntilIdle()
            model.toggleMove(model.state.value.review!!.movesById.getValue("m1"))
            advanceUntilIdle()
            answerStatus(2, teamStatus(teamProposal("t1", version = 3)))
            advanceUntilIdle()

            assertEquals(4, model.state.value.decisionsVersion)
            assertEquals(4, model.state.value.review?.tally?.approved)

            model.confirmApply()
            advanceUntilIdle()
            model.apply()
            advanceUntilIdle()

            assertEquals(6, model.state.value.decisionsVersion)
            assertEquals(6, model.state.value.review?.tally?.approved)
            assertEquals(ReorganizeScreen.REVIEW, model.state.value.screen)
            assertEquals(
                "devon changed some choices since you looked. Check them and apply again.",
                say(model.state.value.notice?.text),
            )

            model.apply()
            advanceUntilIdle()
            assertEquals(listOf(4, 6), versions)
        }

    // Rule: the team has one proposal at a time, so a new start while it is ready asks first, naming whose it is, and
    // sends set_aside with its id only after "Start a new proposal". Breaks if Propose sends at once, which sets aside a
    // teammate's choices nobody agreed to lose.
    @Test
    fun test_a_new_start_on_the_team_asks_before_setting_aside_the_ready_proposal() =
        runTest(main.dispatcher) {
            holdStatuses()
            val asides = mutableListOf<String?>()
            coEvery { api.propose(any(), ReorganizeScope.TEAM, captureNullable(asides)) } returns
                done("""{"code": 1, "proposal": ${teamProposal("t2", status = "working")}, "limits": $limits}""")
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(1, teamStatus(teamProposal("t1")))
            advanceUntilIdle()

            model.visitStep(ReorganizeStep.SETUP)
            model.propose()
            advanceUntilIdle()

            assertTrue(asides.isEmpty())
            val offer = model.state.value.setAsideOffer!!
            assertEquals(
                "Start a new proposal? The one devon made, with the choices made on it, will be set aside.",
                say(ReorganizeTeamText.setAsideQuestion(offer, model.state.value.userId)),
            )

            model.confirmSetAside()
            advanceUntilIdle()

            assertEquals(listOf<String?>("t1"), asides)
            assertEquals(ReorganizeScreen.PROGRESS, model.state.value.screen)
            assertNull(model.state.value.setAsideOffer)
        }

    // Rule: the question about setting aside the team's ready proposal names that proposal, so it goes once a status
    // (the quiet load a teammate's change makes) brings another one, and stays while the same one is still ready.
    // Breaks if the question outlives its proposal, which keeps Propose off and would set aside an id no longer ready.
    @Test
    fun test_the_set_aside_question_goes_once_a_teammate_replaces_the_proposal_and_stays_for_the_same_one() =
        runTest(main.dispatcher) {
            holdStatuses()
            val asides = mutableListOf<String?>()
            coEvery { api.propose(any(), ReorganizeScope.TEAM, captureNullable(asides)) } returns
                done("""{"code": 1, "proposal": ${teamProposal("t3", status = "working")}, "limits": $limits}""")
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(1, teamStatus(teamProposal("t1")))
            advanceUntilIdle()
            model.visitStep(ReorganizeStep.SETUP)
            model.propose()
            advanceUntilIdle()
            assertEquals("t1", model.state.value.setAsideOffer?.id)

            model.load(quiet = true)
            advanceUntilIdle()
            answerStatus(2, teamStatus(teamProposal("t1", version = 4)))
            advanceUntilIdle()
            assertEquals("t1", model.state.value.setAsideOffer?.id)
            assertEquals(ReorganizeScreen.SETUP, model.state.value.screen)

            model.load(quiet = true)
            advanceUntilIdle()
            answerStatus(3, teamStatus(teamProposal("t2")))
            advanceUntilIdle()
            assertNull(model.state.value.setAsideOffer)
            model.visitStep(ReorganizeStep.SETUP)
            model.propose()
            advanceUntilIdle()
            assertTrue(asides.isEmpty())
            assertEquals("t2", model.state.value.setAsideOffer?.id)
            model.confirmSetAside()
            advanceUntilIdle()
            assertEquals(listOf<String?>("t2"), asides)
        }

    // Rule: every code the contract's section 4 and 5 name has a sentence of its own on the team's run, never the general
    // line, and the team's where a reader's own would be wrong. A team undo's refusal shows the sentence the server
    // sent, as sent; one refused for the reader's seat, with none, leaves the team's run for My folders with why.
    // Breaks if the server's sentence is dropped for the app's own.
    @Test
    fun test_a_team_refusal_says_the_teams_sentence_or_the_servers_and_losing_the_seat_goes_back_to_my_folders() =
        runTest(main.dispatcher) {
            val general = say(UiText.Res(R.string.organize_ai_error_generic))
            val refusals =
                listOf(
                    "not_allowed", "not_found", "team_inactive", "team_moving", "already_running", "proposal_waiting", "nothing_to_organize",
                    "unknown_level", "unknown_site_amount", "unknown_folder_size", "monthly_limit", "daily_cap", "daily_revisions", "run_failed",
                    "empty_request", "invalid_locks", "invalid_decisions", "proposal_expired", "replaced", "not_ready", "already_applied",
                    "decisions_changed", "proposal_outdated", "undo_not_found", "already_undone", "undo_expired", "superseded", "handed_over",
                )
            refusals.forEach { code -> assertNotEquals(code, general, say(ReorganizeTeamText.errorMessage(code, "Harbor Dispatch"))) }
            val failed = ReorganizeProposal.parse(json(teamProposal("t1", status = "failed")))!!
            listOf(
                "model_declined", "model_failed", "run_failed", "stalled", "no_api_key", "nothing_to_organize", "proposal_expired",
                "not_started", "not_queued", "not_found", "not_allowed", "team_inactive", "team_moving",
            ).forEach { code -> assertNotEquals(code, general, say(ReorganizeTeamText.runErrorMessage(code, failed, "Harbor Dispatch", 7))) }
            listOf("superseded", "nothing_to_organize", "already_running", "locks_failed", "model_declined").forEach { code ->
                assertNotEquals(code, say(ReorganizeText.errorMessage(code)), say(ReorganizeTeamText.errorMessage(code, "Harbor Dispatch")))
            }

            holdStatuses()
            val sentence = "A later reorganization of the team's folders stands, so this one can't be undone."
            coEvery { api.undo("t1", ReorganizeScope.TEAM) } returnsMany
                listOf(
                    ReorganizeAnswer.Refused("superseded", json("""{"code": -1, "reason": "superseded", "message": "$sentence"}""")),
                    ReorganizeAnswer.Refused("not_allowed", json("""{"code": -1, "reason": "not_allowed"}""")),
                )
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(1, teamStatus(teamProposal("t1", status = "applied")))
            advanceUntilIdle()

            model.undo()
            advanceUntilIdle()
            answerStatus(2, teamStatus(teamProposal("t1", status = "applied")))
            advanceUntilIdle()
            assertEquals(sentence, say(model.state.value.notice?.text))

            model.undo()
            advanceUntilIdle()

            assertEquals(ReorganizeScope.PERSONAL, model.state.value.scope)
            assertNull(model.state.value.teamRun)
            assertEquals("Only the team's owner and managers can reorganize the team's folders.", say(model.state.value.notice?.text))
            assertEquals(ReorganizeScope.PERSONAL, statuses.last().first)
        }

    // Rule: on a team the room for suggested sites is the limits' sites_left, the team's, plus what this apply frees
    // (the review's frees); an older answer's room without frees is read as it is; a reader who can't apply has none.
    // The line says what may happen, never what will. Breaks if frees is left out, which says there's no room when there is.
    @Test
    fun test_the_teams_room_adds_what_the_apply_frees_and_reads_an_older_room_as_it_is() {
        fun suggest(
            room: Int?,
            frees: Int?,
        ) = SuggestModule(shown = true, total = 3, add = 3, skip = 0, level = "some", room = room, adding = 3, frees = frees)
        val team = ReorganizeLimits(canApply = true, period = "day", limit = 10, remaining = 9, nextDate = null, running = false, sitesLeft = 0)

        assertEquals(2, ReorganizeTeamText.room(suggest(room = null, frees = 2), team))
        assertEquals(4, ReorganizeTeamText.room(suggest(room = 4, frees = null), team))
        assertNull(ReorganizeTeamText.room(suggest(room = null, frees = 2), team.copy(canApply = false)))
        assertEquals(
            "Harbor Dispatch has room for 2 more sites. Some suggested sites may be left out.",
            say(ReorganizeTeamText.roomSentence(2, adding = 3, team = "Harbor Dispatch")),
        )
        assertEquals(
            "Harbor Dispatch has no room for more sites, so suggested sites may not be added.",
            say(ReorganizeTeamText.roomSentence(0, adding = 3, team = "Harbor Dispatch")),
        )
        assertNull(ReorganizeTeamText.roomSentence(3, adding = 3, team = "Harbor Dispatch"))
    }

    // Rule: the confirm, applied and undone screens of the team's proposal speak of the team: its changes are everyone's
    // with the team's 7 day undo and the reorganization it ends the undo of, the team follows sites, its room ran out,
    // and who undid it. Breaks if the confirm's summary keeps the reader's own "You unsubscribe" on a team.
    @Test
    fun test_the_teams_confirm_applied_and_undone_screens_speak_of_the_team() {
        val tally = Review.parse(json("""{"tally": {"approved": 3, "unsubscribed": 1, "added": 2}}""")).tally
        assertEquals(
            listOf("The team stops following 1 dead site", "The team starts following 2 new sites"),
            ReorganizeText.confirmLines(tally, team = true).map(::say),
        )
        val superseded = ReorganizeSupersededUndo(ReorganizePerson(7, "maya"), "2026-12-02T20:00:00Z")
        val date = ReorganizeText.formatDate("2026-12-02T20:00:00Z", withTime = false)
        assertEquals(
            listOf(
                "These changes apply for everyone on Harbor Dispatch. You or any manager can undo them from the team's Activity for 7 days.",
                "Once this is applied, your reorganization from $date can no longer be undone.",
            ),
            ReorganizeTeamText.confirmLines("Harbor Dispatch", superseded, userId = 7).map(::say),
        )
        assertEquals(
            "Once this is applied, maya's reorganization from $date can no longer be undone.",
            say(ReorganizeTeamText.confirmLines("Harbor Dispatch", superseded, userId = 2)[1]),
        )

        val applied = AppliedResult(mapOf("added" to 2), mapOf("site_limit" to 1, "already_subscribed" to 1), emptyList())
        assertEquals(
            listOf(
                "The team started following 2 new sites",
                "1 suggested site wasn't added because Harbor Dispatch has no room for more sites.",
                "1 suggested site wasn't added because it's already in one of the team's folders.",
            ),
            ReorganizeText.appliedLines(applied, team = "Harbor Dispatch").map(::say),
        )

        val undone =
            ReorganizeProposal.parse(
                json(teamProposal("t1", status = "undone", more = """, "undone_date": "2026-12-05T20:57:35Z", "undone_by": {"user_id": 7, "username": "maya"}""")),
            )!!
        assertEquals("You undid it on ${ReorganizeText.formatDate("2026-12-05T20:57:35Z", withTime = true)}.", say(ReorganizeTeamText.undoneBy(undone, 7)))
        val outcome = TeamReorganizeOutcome(putBack = 6, replaced = 1, left = 1, leftFor = mapOf("left_team" to 1), renamed = listOf("Wire (2)"))
        assertEquals(
            listOf(
                "6 folders and sites went back to how they were",
                "1 of them went back over a change a teammate made since",
                "1 site wasn't put back, since the team stopped following it or it is gone",
                "A folder came back as “Wire (2)”, since its old name is taken now.",
            ),
            ReorganizeTeamText.undoLines(outcome).map(::say),
        )
    }

    // Rule: the team's undo opens the undone screen with what it put back, from its own answer while the summary carries
    // none, and without a reader's own "Your folders are back" line. Breaks if the undo's answer isn't kept, which
    // leaves the screen saying nothing of what went back.
    @Test
    fun test_the_teams_undo_shows_what_it_put_back_on_the_undone_screen() =
        runTest(main.dispatcher) {
            holdStatuses()
            coEvery { api.undo("t1", ReorganizeScope.TEAM) } returns
                done(
                    """{"code": 1, "put_back": 6, "replaced": 1, "left": 0, "left_items": [], "renamed": [],
                        "proposal": ${teamProposal("t1", status = "undone")}}""",
                )
            val model = model()
            model.load()
            advanceUntilIdle()
            answerStatus(0, personalStatus())
            advanceUntilIdle()
            model.switchScope(ReorganizeScope.TEAM)
            advanceUntilIdle()
            answerStatus(1, teamStatus(teamProposal("t1", status = "applied")))
            advanceUntilIdle()

            model.undo()
            advanceUntilIdle()

            assertEquals(ReorganizeScreen.UNDONE, model.state.value.screen)
            assertEquals(6, model.state.value.undoOutcome?.putBack)
            assertEquals(1, model.state.value.undoOutcome?.replaced)
            assertNull(model.state.value.notice)
        }
}
