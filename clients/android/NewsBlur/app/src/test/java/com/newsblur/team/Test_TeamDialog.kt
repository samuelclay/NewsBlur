package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.design.AiClassifierPalette
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.NetworkClient
import com.newsblur.preference.PrefsRepo
import com.newsblur.team.TeamDialogActivity.Section
import com.newsblur.team.TeamDialogActivity.Tab
import com.newsblur.team.TeamDialogRules.InviteOpening
import com.newsblur.team.TeamDialogRules.JoinLinkAction
import com.newsblur.team.TeamDialogRules.JoinState
import com.newsblur.util.PrefConstants.ThemeValue
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

// Test_TeamDialog.kt: what each viewer of the team dialog may do (TeamDialogRules.kt, the web's reader_team.js
// team_sections and seat_controls), what each control sends (TeamDialogRequests.kt), and the join screen's states from
// what invite_preview and accept_invite answer, in the web's words (common/team_join.js).
class Test_TeamDialog {
    // Test_TeamDialog.kt: the demo team as GET /team/ sends it to each account, with the viewer's role.
    private fun team(
        role: String,
        status: String = "active",
        transfer: String = "null",
        billing: String = """{"provider": "comp", "comped": true}""",
        joinLink: String = "null",
    ): TeamPayload =
        requireNotNull(
            TeamPayload.from(
                JsonParser
                    .parseString(
                        """{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch", "plan": "team", "status": "$status",
                        "seat_limit": 10, "seats_used": 5, "role": "$role", "transfer": $transfer, "billing": $billing, "join_link": $joinLink,
                        "members": [{"user_id": 23, "username": "maya", "role": "owner"},
                                    {"user_id": 24, "username": "devon", "role": "manager"},
                                    {"user_id": 25, "username": "priya", "role": "member"}]}}""",
                    ).asJsonObject,
            ),
        )

    private val maya = 23L
    private val devon = 24L
    private val priya = 25L

    private fun TeamPayload.member(name: String) = members.first { it.username == name }

    @Test
    fun test_the_owner_manages_everything_but_their_own_seat_and_never_leaves() {
        val team = team("owner")
        val sections = TeamDialogRules.sections(team)
        assertTrue(sections.rename && sections.invite && sections.handOver && sections.fullActivity)
        assertFalse(sections.inviteManagers || sections.leave)
        assertEquals(
            TeamDialogRules.SeatControls(changeRole = false, remove = true, leave = false),
            TeamDialogRules.seatControls("owner", maya, team.member("devon")),
        )
        assertEquals(
            TeamDialogRules.SeatControls(changeRole = false, remove = false, leave = false),
            TeamDialogRules.seatControls("owner", maya, team.member("maya")),
        )
        assertEquals(listOf("devon", "priya"), TeamDialogRules.handOverCandidates(team).map { it.username })
    }

    @Test
    fun test_a_teammate_renames_invites_and_removes_other_non_owner_teammates() {
        val team = team("member")
        val sections = TeamDialogRules.sections(team)
        assertTrue(sections.rename && sections.invite && sections.fullActivity && sections.leave)
        assertFalse(sections.inviteManagers || sections.handOver)
        assertTrue(TeamDialogRules.seatControls("member", devon, team.member("priya")).remove)
        assertFalse(TeamDialogRules.seatControls("member", devon, team.member("maya")).remove)
        assertTrue(TeamDialogRules.seatControls("member", devon, TeamPayloadMember(27, "noor", "member")).remove)
        assertFalse(TeamDialogRules.seatControls("member", devon, team.member("priya")).changeRole)
        assertTrue(TeamDialogRules.seatControls("member", devon, team.member("devon")).leave)
        // Test_TeamDialog.kt: an ended team takes no invites (apps/team/models.py Team.invite_by_email).
        assertFalse(TeamDialogRules.sections(team("member", status = "inactive")).invite)
    }

    @Test
    fun test_a_member_has_full_team_sections_and_cannot_remove_self_or_owner() {
        val team = team("member")
        val sections = TeamDialogRules.sections(team)
        assertEquals(TeamDialogRules.Sections(true, true, false, false, true, true), sections)
        assertEquals(TeamDialogRules.SeatControls(false, false, false), TeamDialogRules.seatControls("member", priya, team.member("maya")))
        assertEquals(TeamDialogRules.SeatControls(false, true, false), TeamDialogRules.seatControls("member", priya, team.member("devon")))
        assertTrue(TeamDialogRules.seatControls("member", priya, team.member("priya")).leave)
    }

    @Test
    fun test_a_take_over_is_accepted_in_the_app_only_when_the_server_says_it_is_free() {
        fun asked(terms: String) =
            requireNotNull(
                team(
                    "member",
                    transfer =
                        """{"pending_owner_id": 25, "pending_owner": "priya", "expire_date": "2026-12-08 10:00:00",
                        "is_pending_owner": true, "plan": "team", $terms}""",
                ).transfer,
            )
        val comp = asked(""""currency": "usd", "base_cents": 0, "teammate_cents": 0, "rate_version": null, "seat_limit": 10""")
        val paid = asked(""""currency": "usd", "base_cents": 5500, "teammate_cents": 700, "rate_version": 2, "seat_limit": 10""")
        assertEquals(TeamDialogRules.TransferAcceptance.ACCEPT, TeamDialogRules.transferAcceptance(comp))
        assertNull(TeamDialogRules.takeOverMostCents(comp))
        assertEquals(TeamDialogRules.TransferAcceptance.ON_WEB, TeamDialogRules.transferAcceptance(paid))
        // Test_TeamDialog.kt: the base and the nine other places of a team of 10 filled by teammates who read.
        assertEquals(5500L + 9 * 700, TeamDialogRules.takeOverMostCents(paid))
        // Test_TeamDialog.kt: a server that sent no prices didn't say the team is free, so it goes to the web; one that
        // sent a null rate_version did.
        val unpriced = asked(""""monthly_price": 79""")
        assertEquals(TeamDialogRules.TransferAcceptance.ON_WEB, TeamDialogRules.transferAcceptance(unpriced))
        assertNull(TeamDialogRules.takeOverMostCents(unpriced))
        assertEquals(TeamDialogRules.TransferAcceptance.ACCEPT, TeamDialogRules.transferAcceptance(asked(""""rate_version": null""")))
    }

    @Test
    fun test_the_most_a_take_over_costs_at_the_largest_team_size_the_server_takes_is_counted_whole() {
        // Test_TeamDialog.kt: max_seat_limit, the largest size the server takes; the base and every other place
        // filled by a teammate who reads come to far more cents than an Int holds.
        val transfer =
            requireNotNull(
                team(
                    "member",
                    transfer =
                        """{"pending_owner_id": 25, "pending_owner": "priya", "expire_date": "2026-12-08 10:00:00",
                        "is_pending_owner": true, "plan": "team", "currency": "usd", "base_cents": 5500,
                        "teammate_cents": 700, "rate_version": 2, "seat_limit": 2147483647}""",
                ).transfer,
            )
        val most = requireNotNull(TeamDialogRules.takeOverMostCents(transfer))
        assertEquals(5500L + 2147483646L * 700L, most)
        assertEquals("$15,032,385,577", TeamMoney.text(most, transfer.currency, java.util.Locale.US))
    }

    @Test
    fun test_the_hand_over_note_says_who_pays_for_what_by_who_bills_the_team() {
        assertEquals(
            "The team stays comped, so they have nothing to pay, and you stay on as a member.",
            TeamStringsXml.string(TeamDialogRules.handOverNote(team("owner"))),
        )
        assertEquals(
            "They pay for the team from the day they take it over, and you stay on as a member. The unused part of this month's base " +
                "is refunded to you, and the teammates who read a story before then are charged to you.",
            TeamStringsXml.string(TeamDialogRules.handOverNote(team("owner", billing = """{"provider": "stripe", "comped": false}"""))),
        )
    }

    @Test
    fun test_an_account_on_no_team_has_no_team_to_draw() {
        assertNull(TeamPayload.from(JsonParser.parseString("""{"code": 1, "team": null}""").asJsonObject))
    }

    @Test
    fun test_each_control_sends_what_the_server_reads() {
        val owner = team("owner")
        val manager = team("manager")
        val devon = owner.member("devon")
        assertEquals(
            TeamRequests.Request(
                "/team/invite",
                listOf(
                    "team_id" to "1",
                    "emails" to "a@example.invalid, b@example.invalid",
                    "role" to "member",
                ),
            ),
            TeamDialogRequests.invite(owner, " a@example.invalid, b@example.invalid ", "manager"),
        )
        // Test_TeamDialog.kt: flat-team principle — every invite always sends member.
        assertEquals("member", TeamDialogRequests.invite(manager, "a@example.invalid", "manager").params.toMap()["role"])
        assertEquals(emptyList<String>(), TeamDialogRequests.emails(" ,\n ; "))
        assertEquals(
            listOf("team_id" to "1", "user_id" to "24", "role" to "member"),
            TeamDialogRequests.changeRole(owner, devon, "member").params,
        )
        assertEquals(listOf("team_id" to "1", "user_id" to "24"), TeamDialogRequests.remove(owner, devon).params)
        assertEquals(listOf("team_id" to "1", "user_id" to "24"), TeamDialogRequests.handOver(owner, devon).params)
        assertEquals("/team/transfer_ownership", TeamDialogRequests.handOver(owner, devon).path)
        assertEquals(
            TeamRequests.Request("/team/activity", listOf("team_id" to "1", "page" to "2"), post = false),
            TeamDialogRequests.activity(owner, 2),
        )

        // Test_TeamDialog.kt: Undo of the team's reorganization names the reorganization its entry logs, never the
        // entry's own id, and is sent once; the entry saying it was undone names the same one and sends nothing.
        fun logged(action: String) =
            TeamActivityEntry(
                id = 922964,
                action = action,
                details = JsonParser.parseString("""{"reorganization_id": 1143, "moved": 3}""").asJsonObject,
                undoable = true,
            )
        assertEquals(
            TeamRequests.Request("/team/undo_reorganize", listOf("team_id" to "1", "reorganization_id" to "1143"), retry = false),
            TeamDialogRequests.undoReorganize(manager, logged("folders_reorganized")),
        )
        assertNull(TeamDialogRequests.undoReorganize(manager, logged("folders_reorganization_undone")))
        assertEquals(
            TeamRequests.Request("/team/rename", listOf("team_id" to "1", "name" to "Desk")),
            TeamDialogRequests.rename(owner, "  Desk "),
        )
        assertEquals(
            TeamRequests.Request("/team/invite_preview", listOf("token" to "abcdEFGH1234"), post = false),
            TeamDialogRequests.invitePreview("abcdEFGH1234"),
        )
        assertEquals(
            TeamRequests.Request("/team/accept_invite", listOf("token" to "abcdEFGH1234")),
            TeamDialogRequests.acceptInvite("abcdEFGH1234"),
        )
    }

    private fun answer(json: String): TeamApi.Answer {
        val body = JsonParser.parseString(json).asJsonObject
        return TeamApi.Answer(
            body.get("code")?.asInt,
            body.get("reason")?.takeIf { it.isJsonPrimitive }?.asString,
            body.get("message")?.takeIf { it.isJsonPrimitive }?.asString,
            body,
        )
    }

    private fun preview(
        relation: String = """{"kind": "none"}""",
        kind: String = "link",
        otherEmail: Boolean = false,
    ) = answer(
        """{"code": 1, "invite": {"team_name": "Harbor Dispatch", "member_count": 5, "inviter": "maya", "role": "member",
            "kind": "$kind", "sent_to_other_email": $otherEmail, "relation": $relation,
            "own_plan": {"message": "The team covers Premium Pro.", "manage_url": "https://play.google.com/store/account/subscriptions", "subscription": "play"}}}""",
    )

    @Test
    fun test_the_join_screen_says_where_the_viewer_stands_with_the_team() {
        val ready = TeamDialogRules.previewState(preview()) as JoinState.Ready
        assertEquals("Harbor Dispatch", ready.invite.teamName)
        assertEquals("The team covers Premium Pro.", ready.invite.ownPlan?.message)
        assertFalse(ready.otherEmail)
        assertTrue((TeamDialogRules.previewState(preview(kind = "email", otherEmail = true)) as JoinState.Ready).otherEmail)

        val member = TeamDialogRules.previewState(preview("""{"kind": "this_team", "role": "manager"}"""))
        assertEquals(JoinState.AlreadyMember("Harbor Dispatch", "manager"), member)
        assertEquals(
            "You're a manager on it, and its folders are at the top of your feed list.",
            TeamStringsXml.string(requireNotNull(TeamDialogRules.standing(member)).text),
        )
        assertEquals(JoinState.Refused("removed_by_team", null), TeamDialogRules.previewState(preview("""{"kind": "removed"}""")))
        val owner =
            TeamDialogRules.previewState(
                preview("""{"kind": "owns_team", "role": "owner", "team_name": "Desk", "team_active": false}"""),
            )
        assertEquals(JoinState.OnOtherTeam("Desk", owner = true, teamActive = false, message = null), owner)
        assertEquals(
            "Its plan has ended, but it is still your team, and each account can be on one team. To join this one, hand Desk to a teammate from its Members tab, leave it, then open this invite again.",
            TeamStringsXml.string(requireNotNull(TeamDialogRules.standing(owner)).text, "Desk"),
        )
    }

    @Test
    fun test_each_refusal_has_its_own_screen_and_anything_else_offers_to_try_again() {
        val revoked =
            TeamDialogRules.previewState(
                answer("""{"code": -1, "reason": "invite_revoked", "message": "This invite was cancelled. Ask the team for a new one."}"""),
            )
        assertEquals("invite_revoked", (revoked as JoinState.Refused).reason)
        assertEquals("This invite was cancelled", TeamStringsXml.string(TeamDialogRules.refusalTitle(revoked.reason)))
        assertEquals(
            "A manager cancelled it, or made a new join link in its place. Ask the team for a new one.",
            TeamStringsXml.string(requireNotNull(TeamDialogRules.refusalText(revoked.reason))),
        )
        val broken = TeamDialogRules.previewState(TeamApi.Answer(null, null, null, null)) as JoinState.Refused
        assertEquals("failed", broken.reason)
        assertNull(TeamDialogRules.refusalText(broken.reason))
        assertEquals(
            "failed",
            (TeamDialogRules.previewState(answer("""{"code": -1, "reason": "something_new"}""")) as JoinState.Refused).reason,
        )
    }

    @Test
    fun test_joining_a_team_that_requires_single_sign_on_carries_its_sentence_as_sent() {
        // Test_TeamDialog.kt: accept_invite's sso_message (the single sign-on contract, "Joining a team that requires
        // it"); only a non empty string shows, so an older server, null or an empty string leave the join as it was.
        val ready = TeamDialogRules.previewState(preview())
        val sentence =
            "Harbor Dispatch requires single sign-on, so from now on you sign in with \"Sign in with single sign-on\" and your work email."
        val team = """"team": {"id": 1, "name": "Harbor Dispatch"}"""
        val joined = TeamDialogRules.acceptState(answer("""{"code": 1, $team, "sso_message": ${Gson().toJson(sentence)}}"""), ready)
        assertEquals(JoinState.Joined("Harbor Dispatch", sentence), joined)
        for (sso in listOf("", "\"sso_message\": null,", "\"sso_message\": \"\",", "\"sso_message\": \"  \",", "\"sso_message\": 7,")) {
            assertEquals(
                sso,
                JoinState.Joined("Harbor Dispatch", null),
                TeamDialogRules.acceptState(answer("""{"code": 1, $sso "team": {"id": 1, "name": "Harbor Dispatch"}}"""), ready),
            )
        }
    }

    @Test
    fun test_joining_answers_with_the_team_or_why_not() {
        val ready = TeamDialogRules.previewState(preview())
        assertEquals(
            JoinState.Joined("Harbor Dispatch"),
            TeamDialogRules.acceptState(answer("""{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch"}}"""), ready),
        )
        assertEquals(
            JoinState.AlreadyMember("Harbor Dispatch", null),
            TeamDialogRules.acceptState(
                answer("""{"code": -1, "reason": "already_member", "message": "You're already on this team."}"""),
                ready,
            ),
        )
        val other =
            TeamDialogRules.acceptState(
                answer("""{"code": -1, "reason": "already_on_team", "message": "You can only be on one team at a time."}"""),
                ready,
            )
        assertEquals(
            JoinState.OnOtherTeam(null, owner = false, teamActive = true, message = "You can only be on one team at a time."),
            other,
        )
        val full =
            TeamDialogRules.acceptState(
                answer(
                    """{"code": -1, "reason": "seat_limit",
                    "message": "This team is at its maximum size. Ask maya, its owner, to raise it."}""",
                ),
                ready,
            )
        assertEquals(JoinState.Refused("seat_limit", "This team is at its maximum size. Ask maya, its owner, to raise it."), full)
        // Test_TeamDialog.kt: a full team is refused in the server's words, which name the owner who can raise its size.
        assertEquals(
            "This team is at its maximum size. Ask maya, its owner, to raise it.",
            TeamDialogRules.refusalWords(full as JoinState.Refused) { TeamStringsXml.string(it) },
        )
        assertEquals(
            "It is at its maximum size. Ask the team's owner to raise it.",
            TeamDialogRules.refusalWords(JoinState.Refused("seat_limit", null)) { TeamStringsXml.string(it) },
        )
        assertEquals(
            "Check your connection and try again.",
            TeamDialogRules.refusalWords(JoinState.Refused("failed", null)) { TeamStringsXml.string(it) },
        )
    }

    @Test
    fun test_an_invite_link_is_found_in_whatever_was_pasted_or_opened() {
        val token = "ZkOeKF5uL2SPabc_d-12"
        assertEquals(token, TeamDialogRules.inviteToken("https://www.newsblur.com/team/join/$token"))
        assertEquals(token, TeamDialogRules.inviteToken("  https://localhost/team/join/$token/ \n"))
        assertEquals(token, TeamDialogRules.inviteToken("newsblur://team/join/$token"))
        assertEquals(token, TeamDialogRules.inviteToken("https://www.newsblur.com/?next=team_join&team_invite=$token"))
        assertEquals(token, TeamDialogRules.inviteToken(token))
        assertNull(TeamDialogRules.inviteToken("https://blog.newsblur.com/2026/12/01/teams/"))
        // Test_TeamDialog.kt: a team link that is not an invite, though its last part looks like a token.
        assertNull(TeamDialogRules.inviteToken("https://www.newsblur.com/team/activity/$token"))
        assertNull(TeamDialogRules.inviteToken("https://www.newsblur.com/team/join/"))
        assertNull(TeamDialogRules.inviteToken(""))
    }

    @Test
    fun test_the_servers_dates_are_read_as_utc() {
        assertEquals(1_797_024_354_000L, TeamDialogRules.parseDate("2026-12-11 21:25:54.590255"))
        assertNull(TeamDialogRules.parseDate("soon"))
    }

    @Test
    fun test_an_invite_links_token_goes_only_to_the_server_that_made_it() {
        val token = "ZkOeKF5uL2SPabc_d-12"

        fun open(
            text: String,
            server: String,
        ) = TeamDialogRules.opening(TeamDialogRules.inviteLink(text), server)
        // Test_TeamDialog.kt: a newsblur.com invite opened in an app that uses another server sends it nothing.
        assertEquals(
            InviteOpening.OtherServer("www.newsblur.com", "localhost:8586"),
            open("https://www.newsblur.com/team/join/$token", "https://localhost:8586"),
        )
        // Test_TeamDialog.kt: NewsBlur's own two names are one server, written either way on either side.
        assertEquals(InviteOpening.Invite(token), open("https://www.newsblur.com/team/join/$token", "https://newsblur.com"))
        assertEquals(InviteOpening.Invite(token), open("https://newsblur.com/team/join/$token", "https://www.newsblur.com"))
        assertEquals(InviteOpening.Invite(token), open("www.newsblur.com/team/join/$token", "https://newsblur.com"))
        // Test_TeamDialog.kt: any other server's host and port must match exactly; www. is another site there.
        assertEquals(
            InviteOpening.OtherServer("www.nb.example.com", "nb.example.com"),
            open("https://www.nb.example.com/team/join/$token", "https://nb.example.com"),
        )
        assertEquals(
            InviteOpening.OtherServer("localhost", "localhost:8586"),
            open("https://localhost/team/join/$token", "https://localhost:8586"),
        )
        assertEquals(InviteOpening.Invite(token), open("https://localhost:8586/team/join/$token", "https://localhost:8586"))
        // Test_TeamDialog.kt: the app's own link and a token alone name no server, so they go to the app's.
        assertEquals(InviteOpening.Invite(token), open("newsblur://team/join/$token", "https://localhost:8586"))
        assertEquals(InviteOpening.Invite(token), open(token, "https://localhost:8586"))
        assertEquals(InviteOpening.NotInvite, open("https://www.newsblur.com/team/activity/$token", "https://newsblur.com"))
    }

    @Test
    fun test_an_invite_opened_signed_out_waits_for_the_next_sign_in_with_its_server_and_signs_nothing_out() {
        val link = requireNotNull(TeamDialogRules.inviteLink("https://www.newsblur.com/team/join/ZkOeKF5uL2SPabc_d-12"))
        assertEquals(TeamDialogRules.Arrival.WAIT_FOR_SIGN_IN, TeamDialogRules.arrival(signedIn = false, link = link))
        assertEquals(TeamDialogRules.Arrival.OPEN, TeamDialogRules.arrival(signedIn = true, link = link))
        assertEquals(TeamDialogRules.Arrival.IGNORE, TeamDialogRules.arrival(signedIn = false, link = null))
        // Test_TeamDialog.kt: the invite keeps the server its link names until the sign in, and is taken once.
        val stored = mutableMapOf<String, Any>()
        val prefs = mockk<PrefsRepo>()
        every { prefs.putString(any(), any()) } answers { stored[firstArg()] = secondArg<String>() }
        every { prefs.putLong(any(), any()) } answers { stored[firstArg()] = secondArg<Long>() }
        every { prefs.getString(any(), any()) } answers { stored[firstArg()] as? String ?: secondArg() }
        every { prefs.getLong(any(), any()) } answers { stored[firstArg()] as? Long ?: secondArg() }
        TeamJoinActivity.rememberLink(prefs, link, now = 1_000L)
        assertEquals(link, TeamJoinActivity.takeLink(prefs, now = 2_000L))
        assertNull(TeamJoinActivity.takeLink(prefs, now = 3_000L))
        TeamJoinActivity.rememberLink(prefs, link, now = 1_000L)
        assertNull(TeamJoinActivity.takeLink(prefs, now = 1_000L + 25 * 60 * 60 * 1000L))
    }

    @Test
    fun test_the_activity_log_is_read_again_after_every_team_load_and_from_scratch_when_the_viewers_role_changes() {
        fun entry(id: Long) = TeamActivityEntry(id = id, action = "folder_created")

        fun page(vararg ids: Long) = TeamActivityPage(ids.map(::entry), hasMore = true)

        val manager = team("manager")
        var log = TeamActivityLog().afterTeam(manager)
        log = requireNotNull(log.begin(1))
        log = log.answered(log.read, 1, page(1, 2), null)
        assertEquals(listOf(1L, 2L), log.entries.map { it.id })
        // Test_TeamDialog.kt: another team load of the same role reads the log again, and so does showing the tab.
        assertTrue(log.afterTeam(manager).stale)
        log = requireNotNull(log.begin(2))
        val showMore = log.read
        // Test_TeamDialog.kt: made a member while Show more was out: the manager's entries go, and so does that page.
        log = log.afterTeam(team("member"))
        assertTrue(log.entries.isEmpty() && log.stale && !log.loading)
        log = log.answered(showMore, 2, page(3), null)
        assertTrue(log.entries.isEmpty())
        // Test_TeamDialog.kt: Show more leaves out an entry already shown that a newer one pushed onto its page.
        log = requireNotNull(log.begin(1))
        log = log.answered(log.read, 1, page(5, 4), null)
        log = requireNotNull(log.begin(2))
        log = log.answered(log.read, 2, page(4, 3), null)
        assertEquals(listOf(5L, 4L, 3L), log.entries.map { it.id })
    }

    @Test
    fun test_a_new_join_link_is_sent_once_and_a_lost_answer_reads_the_team_before_another_can_be_made() =
        runBlocking {
            val network = mockk<NetworkClient>()
            val lost = mockk<APIResponse>()
            every { lost.isError } returns true
            coEvery { network.post(any(), any<ValueMultimap>()) } returns lost
            coEvery { network.postWithoutRetry(any(), any(), any()) } returns lost
            val answer = TeamApi(network).send(TeamDialogRequests.makeJoinLink(team("owner")))
            coVerify(exactly = 0) { network.post(any(), any<ValueMultimap>()) }
            coVerify(exactly = 1) { network.postWithoutRetry(any(), any(), any()) }
            assertEquals(TeamDialogRules.JoinLinkAnswer.UNKNOWN, TeamDialogRules.joinLinkAnswer(answer))
            val refused = TeamApi.Answer(-1, "team_inactive", "This team's plan has ended.", JsonParser.parseString("{}").asJsonObject)
            assertEquals(TeamDialogRules.JoinLinkAnswer.REFUSED, TeamDialogRules.joinLinkAnswer(refused))
            val made = JsonParser.parseString("""{"code": 1, "team": {"id": 1, "role": "owner", "join_link": {"url": "x"}}}""").asJsonObject
            assertEquals(TeamDialogRules.JoinLinkAnswer.MADE, TeamDialogRules.joinLinkAnswer(TeamApi.Answer(1, null, null, made)))
        }

    @Test
    fun test_a_failed_read_of_the_activity_log_is_offered_again_for_its_own_page() {
        fun page(
            hasMore: Boolean,
            vararg ids: Long,
        ) = TeamActivityPage(ids.map { TeamActivityEntry(id = it, action = "folder_created") }, hasMore)

        var log = TeamActivityLog().afterTeam(team("manager"))
        log = requireNotNull(log.begin(1))
        log = log.answered(log.read, 1, page(true, 3, 2), null)
        log = requireNotNull(log.begin(2))
        log = log.answered(log.read, 2, page(false, 1), null)
        assertNull(log.nextRead())
        // Test_TeamDialog.kt: a pull to refresh reads the first page again, and it fails with every page on screen.
        log = requireNotNull(log.begin(1))
        log = log.answered(log.read, 1, null, "That didn't work. Please try again.")
        assertEquals(listOf(3L, 2L, 1L), log.entries.map { it.id })
        assertEquals(TeamActivityLog.NextRead(1, retry = true), log.nextRead())
        log = requireNotNull(log.begin(1))
        log = log.answered(log.read, 1, page(true, 4, 3), null)
        assertEquals(TeamActivityLog.NextRead(2, retry = false), log.nextRead())
        // Test_TeamDialog.kt: Show more that fails is offered again for the same page.
        log = requireNotNull(log.begin(2))
        log = log.answered(log.read, 2, null, "That didn't work. Please try again.")
        assertEquals(TeamActivityLog.NextRead(2, retry = true), log.nextRead())
    }

    @Test
    fun test_a_join_link_neither_made_nor_read_again_offers_only_to_read_the_team_until_it_is_read() {
        val linked = team("owner", joinLink = """{"url": "https://www.newsblur.com/team/join/abc"}""")
        val shown = listOf(JoinLinkAction.COPY, JoinLinkAction.SHARE, JoinLinkAction.NEW, JoinLinkAction.OFF)
        assertEquals(shown, TeamDialogRules.JoinLinkRow().actions(linked))
        assertEquals(listOf(JoinLinkAction.MAKE), TeamDialogRules.JoinLinkRow().actions(team("owner")))
        // Test_TeamDialog.kt: a new link got no answer and the team read after it got none either: the link on screen
        // may be one the server replaced, so nothing copies, shares or makes one.
        var row = TeamDialogRules.JoinLinkRow().afterMake(TeamDialogRules.JoinLinkAnswer.UNKNOWN, teamRead = false)
        assertEquals(listOf(JoinLinkAction.READ_AGAIN), row.actions(linked))
        assertEquals(listOf(JoinLinkAction.READ_AGAIN), row.actions(team("owner")))
        assertEquals(row, row.afterMake(TeamDialogRules.JoinLinkAnswer.REFUSED, teamRead = false))
        // Test_TeamDialog.kt: any answer with the team brings the row back, saying it shows the team's link now.
        row = row.afterTeamRead()
        assertEquals(shown, row.actions(linked))
        assertTrue(row.unsure)
        val unknown = TeamDialogRules.JoinLinkAnswer.UNKNOWN
        assertEquals(TeamDialogRules.JoinLinkRow(unsure = true), TeamDialogRules.JoinLinkRow().afterMake(unknown, teamRead = true))
        assertEquals(TeamDialogRules.JoinLinkRow(), row.afterMake(TeamDialogRules.JoinLinkAnswer.MADE, teamRead = true))
    }

    // Test_TeamDialog.kt: the Leave question's words (the single sign-on contract, "GET /team/ gains two keys"). It fails
    // if the button reads "Leave and close it" without the server's sentence or "Leave" with it, if the sentence is lost,
    // or if a value that isn't text breaks reading the team.
    @Test
    fun test_leaving_an_account_single_sign_on_made_says_it_closes_and_anyone_elses_leave_reads_as_before() {
        fun leaving(value: String?): TeamPayload? {
            val key = value?.let { ""","leaving_closes_account": $it""" }.orEmpty()
            val body = """{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch", "plan": "team_enterprise", "role": "member"$key}}"""
            return TeamPayload.from(JsonParser.parseString(body).asJsonObject)
        }
        val sentence = "This account was made by Harbor Dispatch's single sign-on, so leaving closes it. Your sites and folders are kept."
        val closing = requireNotNull(leaving("\"$sentence\""))
        assertEquals("The server's sentence, as sent", sentence, TeamDialogRules.leaveClosing(closing))
        assertEquals(R.string.team_leave_close_button, TeamDialogRules.leaveButton(closing))
        assertEquals("Leave and close it", TeamStringsXml.string(TeamDialogRules.leaveButton(closing)))
        listOf(null, "null", "\"\"", "{\"message\": \"x\"}", "42").forEach { value ->
            val team = leaving(value)
            assertTrue("$value still reads the team", team != null)
            assertNull("$value says nothing more", TeamDialogRules.leaveClosing(requireNotNull(team)))
            assertEquals("$value keeps the button Leave", R.string.team_leave_button, TeamDialogRules.leaveButton(team))
        }
    }

    // Test_TeamDialog.kt: GET /team/ as the server sends it to the owner or a manager of a team where a removal closes
    // priya's account, which single sign-on made, and signs anyone removed out (contract "Closed accounts" and "Signing
    // out at a removal"). keys is the rest of the team's object after its role.
    private fun removing(
        role: String,
        keys: String,
    ): TeamPayload =
        requireNotNull(
            TeamPayload.from(
                JsonParser
                    .parseString(
                        """{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch", "plan": "team_enterprise", "status": "active",
                        "role": "$role"$keys, "members": [{"user_id": 23, "username": "maya", "role": "owner"},
                        {"user_id": 24, "username": "devon", "role": "manager"}, {"user_id": 25, "username": "priya", "role": "member"},
                        {"user_id": 26, "username": "noor", "role": "member"}]}}""",
                    ).asJsonObject,
            ),
        )

    private fun said(question: TeamDialogRules.RemoveQuestion, name: String): List<String> =
        listOf(TeamStringsXml.string(question.question, name)) + question.sentences

    // Test_TeamDialog.kt: the ways the Remove question can fail: the closing sentence shows for a teammate not in
    // user_ids, or the plan sentence stays for one who is; the signing out sentence comes before the closing one; either
    // is reworded rather than shown as sent; a manager, who is sent the keys too, reads something else.
    @Test
    fun test_removing_a_teammate_whose_account_single_sign_on_made_says_it_closes_and_signing_out_comes_last() {
        val closes = "Their account was made by your single sign-on, so removing them also closes it. Their sites and folders are kept."
        val signsOut =
            "Removing them also signs them out of NewsBlur on every device they signed in on since NewsBlur added single sign-on, " +
                "and disconnects the apps they connected to their account."
        for (role in listOf("owner", "manager")) {
            val team =
                removing(
                    role,
                    """, "removal_closes_account": {"user_ids": [25], "message": "$closes"}, "removal_signs_out": "$signsOut"""",
                )
            assertEquals(
                "$role, priya",
                listOf("Remove priya from the team?", closes, signsOut),
                said(TeamDialogRules.removeQuestion(team, team.member("priya")), "priya"),
            )
            assertEquals(
                "$role, noor",
                listOf("Remove noor from the team? Their account goes back to its own plan right away.", signsOut),
                said(TeamDialogRules.removeQuestion(team, team.member("noor")), "noor"),
            )
        }
        // Test_TeamDialog.kt: sentences that read nothing like the app's own are shown exactly as they came.
        val french = "Leur compte a été créé par votre authentification unique : le retirer le ferme aussi."
        val team =
            removing("owner", """, "removal_closes_account": {"user_ids": [26, 25], "message": "$french"}, "removal_signs_out": null""")
        assertEquals(listOf("Remove noor from the team?", french), said(TeamDialogRules.removeQuestion(team, team.member("noor")), "noor"))
        val signingOutOnly = removing("manager", """, "removal_closes_account": null, "removal_signs_out": "$signsOut"""")
        assertEquals(
            listOf("Remove priya from the team? Their account goes back to its own plan right away.", signsOut),
            said(TeamDialogRules.removeQuestion(signingOutOnly, signingOutOnly.member("priya")), "priya"),
        )
    }

    // Test_TeamDialog.kt: a team answer without the keys (an older server, a Premium Team), with null, or with values of
    // another shape asks exactly today's question and reads the team as before.
    @Test
    fun test_a_team_answer_without_the_removal_keys_or_with_odd_values_asks_as_before() {
        val asBefore = listOf("Remove priya from the team? Their account goes back to its own plan right away.")
        listOf(
            "",
            """, "removal_closes_account": null, "removal_signs_out": null""",
            """, "removal_closes_account": {"user_ids": [25], "message": ""}, "removal_signs_out": "  """",
            """, "removal_closes_account": {"user_ids": [25], "message": 42}, "removal_signs_out": 7""",
            """, "removal_closes_account": {"message": "Closes it."}, "removal_signs_out": {"message": "Signs out."}""",
            """, "removal_closes_account": {"user_ids": ["25"], "message": "Closes it."}""",
            """, "removal_closes_account": "Closes it.", "removal_signs_out": ["Signs out."]""",
        ).forEach { keys ->
            val team = removing("owner", keys)
            assertEquals(keys, asBefore, said(TeamDialogRules.removeQuestion(team, team.member("priya")), "priya"))
        }
    }

    // Test_TeamDialog.kt: "Your team signs in with single sign-on." under the team's name is a member's alone, and only
    // when GET /team/ sends personal_email as an object (the web's requires_sso), asked or not; a missing or null key,
    // another shape, the owner and managers get nothing.
    @Test
    fun test_a_member_of_a_team_that_requires_single_sign_on_reads_so_under_the_teams_name_and_nobody_else() {
        val asked = """, "personal_email": {"asked": true, "message": "Add a personal email.", "email": null, "confirmed": false}"""
        val notAsked = """, "personal_email": {"asked": false, "message": null, "email": null, "confirmed": false, "pending_email": null}"""
        for (keys in listOf(asked, notAsked)) {
            assertEquals(
                "Your team signs in with single sign-on.",
                TeamDialogRules.ssoMemberLine(removing("member", keys))?.let { TeamStringsXml.string(it) },
            )
            assertNull("A manager has the Security tab", TeamDialogRules.ssoMemberLine(removing("manager", keys)))
            assertNull("So does the owner", TeamDialogRules.ssoMemberLine(removing("owner", keys)))
        }
        listOf("", """, "personal_email": null""", """, "personal_email": "asked"""", """, "personal_email": true""").forEach { keys ->
            assertNull("$keys: a team that doesn't require it", TeamDialogRules.ssoMemberLine(removing("member", keys)))
        }
    }

    // Test_TeamDialog.kt: the 4 grouped sidebar sections and 13 first-class screens in exact section order, each with
    // an existing string resource and an existing drawable icon file in res/drawable/.
    @Test
    fun test_sidebar_groups_all_13_screens_into_4_sections_with_existing_labels_and_icons() {
        val grouped = TeamDialogRules.navSections(team("owner"))
        assertEquals(
            listOf(
                Section.TEAM to listOf(Tab.MEMBERS, Tab.GROUPS, Tab.ACTIVITY),
                Section.CONTENT to listOf(Tab.FOLDERS, Tab.SOURCES, Tab.SEARCH_AI, Tab.DIGESTS),
                Section.MONITORING to listOf(Tab.COVERAGE, Tab.NOTIFICATIONS, Tab.USAGE),
                Section.SETTINGS to listOf(Tab.INTEGRATIONS, Tab.SECURITY, Tab.BILLING),
            ),
            grouped.map { it.section to it.tabs },
        )
        assertEquals(13, Tab.entries.size)
        assertEquals(
            listOf("Team", "Content", "Monitoring", "Settings"),
            Section.entries.map { TeamStringsXml.string(it.label) },
        )
        assertEquals(
            listOf(
                "Members",
                "Groups & Workspaces",
                "Activity",
                "Folders",
                "Sources",
                "Search & AI",
                "Digests & reports",
                "Coverage",
                "Notifications",
                "Usage",
                "Integrations",
                "Security",
                "Billing",
            ),
            Tab.entries.map { TeamStringsXml.string(it.label) },
        )

        val drawableDir =
            listOf("src/main/res/drawable", "app/src/main/res/drawable")
                .map(::File)
                .first { it.isDirectory }
        val drawableNamesById = R.drawable::class.java.fields.associate { it.getInt(null) to it.name }
        val iconIds = Tab.entries.map { it.icon } + R.drawable.ic_team_nav_menu
        for (iconId in iconIds) {
            val drawableName = requireNotNull(drawableNamesById[iconId]) { "Missing R.drawable entry for $iconId" }
            assertTrue(
                "Missing drawable file for $drawableName",
                File(drawableDir, "$drawableName.xml").isFile || File(drawableDir, "$drawableName.png").isFile,
            )
        }
    }

    // Test_TeamDialog.kt: intent extra / saved-state tab parsing handles enum names, lowercase names, legacy
    // "admin_security" -> GROUPS compatibility, and safe fallback to MEMBERS on unknown or empty extras.
    @Test
    fun test_intent_tab_parsing_handles_case_legacy_admin_security_and_fallback() {
        assertEquals(Tab.GROUPS, TeamDialogRules.parseTab("admin_security"))
        assertEquals(Tab.GROUPS, TeamDialogRules.parseTab("ADMIN_SECURITY"))
        assertEquals(Tab.GROUPS, TeamDialogRules.parseTab("  admin_security "))
        assertEquals(Tab.GROUPS, TeamDialogRules.parseTab("groups"))
        assertEquals(Tab.GROUPS, TeamDialogRules.parseTab("GROUPS"))
        assertEquals(Tab.USAGE, TeamDialogRules.parseTab("usage"))
        assertEquals(Tab.USAGE, TeamDialogRules.parseTab("USAGE"))
        assertEquals(Tab.SECURITY, TeamDialogRules.parseTab("security"))
        assertEquals(Tab.SECURITY, TeamDialogRules.parseTab("SECURITY"))
        assertEquals(Tab.SEARCH_AI, TeamDialogRules.parseTab("search_ai"))
        assertEquals(Tab.DIGESTS, TeamDialogRules.parseTab("digests"))
        assertEquals(Tab.BILLING, TeamDialogRules.parseTab("billing"))
        assertEquals(Tab.MEMBERS, TeamDialogRules.parseTab(null))
        assertEquals(Tab.MEMBERS, TeamDialogRules.parseTab(""))
        assertEquals(Tab.MEMBERS, TeamDialogRules.parseTab("nonexistent_tab"))
        for (tab in Tab.entries) {
            assertEquals(tab, TeamDialogRules.parseTab(tab.name))
            assertEquals(tab, TeamDialogRules.parseTab(tab.name.lowercase()))
        }
    }

    // Test_TeamDialog.kt: flat-team visibility shows all 4 sections and all 13 screens to every active role when
    // billing is present (12 when billing is absent), and the permanent sidebar breakpoint triggers at >= 680dp.
    @Test
    fun test_flat_team_visibility_responsive_breakpoint_and_theme_tokens() {
        for (role in listOf("owner", "manager", "member")) {
            val withBilling = TeamDialogRules.navSections(team(role))
            assertEquals(4, withBilling.size)
            assertEquals(13, withBilling.sumOf { it.tabs.size })

            val withoutBilling = TeamDialogRules.navSections(team(role, billing = "null"))
            assertEquals(4, withoutBilling.size)
            assertEquals(12, withoutBilling.sumOf { it.tabs.size })
            assertFalse(withoutBilling.flatMap { it.tabs }.contains(Tab.BILLING))
            assertTrue(withoutBilling.flatMap { it.tabs }.containsAll(listOf(Tab.GROUPS, Tab.USAGE, Tab.SECURITY)))
        }

        assertFalse(TeamDialogRules.usePermanentSidebar(360))
        assertFalse(TeamDialogRules.usePermanentSidebar(679))
        assertTrue(TeamDialogRules.usePermanentSidebar(680))
        assertTrue(TeamDialogRules.usePermanentSidebar(1024))

        // Every NewsBlur theme resolves distinct sidebar tokens and every tab's icon accent badge + tint.
        val palettes =
            listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK).map { theme ->
                theme to AiClassifierPalette.colors(theme)
            }
        assertEquals(4, palettes.map { it.second.sidebarBackground }.toSet().size)
        for ((theme, palette) in palettes) {
            assertNotEquals("Sidebar active pill should stand out on $theme", palette.sidebarBackground, palette.sidebarActiveBackground)
            for (tab in Tab.entries) {
                val accent = palette.navAccent(tab.accent)
                assertNotEquals("$theme ${tab.name} badge fill", 0, accent.badgeBackground)
                assertNotEquals("$theme ${tab.name} icon tint", 0, accent.iconTint)
            }
        }
    }
}
