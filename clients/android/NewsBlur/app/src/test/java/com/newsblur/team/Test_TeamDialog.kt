package com.newsblur.team

import com.google.gson.JsonParser
import com.newsblur.team.TeamDialogRules.JoinState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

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
    ): TeamPayload =
        requireNotNull(
            TeamPayload.from(
                JsonParser
                    .parseString(
                        """{"code": 1, "team": {"id": 1, "name": "Harbor Dispatch", "plan": "team", "status": "$status",
                        "seat_limit": 10, "seats_used": 5, "role": "$role", "transfer": $transfer, "billing": $billing,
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
        assertTrue(sections.rename && sections.invite && sections.inviteManagers && sections.handOver && sections.fullActivity)
        assertFalse(sections.leave)
        assertEquals(
            TeamDialogRules.SeatControls(changeRole = true, remove = true, leave = false),
            TeamDialogRules.seatControls("owner", maya, team.member("devon")),
        )
        assertEquals(
            TeamDialogRules.SeatControls(changeRole = false, remove = false, leave = false),
            TeamDialogRules.seatControls("owner", maya, team.member("maya")),
        )
        assertEquals(listOf("devon", "priya"), TeamDialogRules.handOverCandidates(team).map { it.username })
    }

    @Test
    fun test_a_manager_invites_members_and_removes_only_members() {
        val team = team("manager")
        val sections = TeamDialogRules.sections(team)
        assertTrue(sections.invite && sections.fullActivity && sections.moreSeats && sections.leave)
        assertFalse(sections.rename || sections.inviteManagers || sections.handOver)
        assertTrue(TeamDialogRules.seatControls("manager", devon, team.member("priya")).remove)
        assertFalse(TeamDialogRules.seatControls("manager", devon, team.member("maya")).remove)
        // Test_TeamDialog.kt: nor another manager (apps/team/models.py TeamMembership.can_remove).
        assertFalse(TeamDialogRules.seatControls("manager", devon, TeamPayloadMember(27, "noor", "manager")).remove)
        assertFalse(TeamDialogRules.seatControls("manager", devon, team.member("priya")).changeRole)
        assertTrue(TeamDialogRules.seatControls("manager", devon, team.member("devon")).leave)
        // Test_TeamDialog.kt: an ended team takes no invites (apps/team/models.py Team.invite_by_email).
        assertFalse(TeamDialogRules.sections(team("manager", status = "inactive")).invite)
    }

    @Test
    fun test_a_member_reads_the_team_and_its_bulk_marks_and_can_leave() {
        val team = team("member")
        val sections = TeamDialogRules.sections(team)
        assertEquals(TeamDialogRules.Sections(false, false, false, false, true, false, false), sections)
        for (other in team.members.filter { it.userId != priya }) {
            assertEquals(TeamDialogRules.SeatControls(false, false, false), TeamDialogRules.seatControls("member", priya, other))
        }
        assertTrue(TeamDialogRules.seatControls("member", priya, team.member("priya")).leave)
    }

    @Test
    fun test_the_teammate_asked_to_take_over_accepts_a_comped_team_here_and_a_paid_one_on_the_web() {
        val asked =
            """{"pending_owner_id": 25, "pending_owner": "priya", "expire_date": "2026-12-08 10:00:00",
            "is_pending_owner": true, "plan": "team", "monthly_price": %d}"""
        val comped = requireNotNull(team("member", transfer = asked.format(0)).transfer)
        val paid = requireNotNull(team("member", transfer = asked.format(48)).transfer)
        assertEquals(TeamDialogRules.TransferAcceptance.ACCEPT, TeamDialogRules.transferAcceptance(comped))
        assertEquals(TeamDialogRules.TransferAcceptance.ON_THE_WEB, TeamDialogRules.transferAcceptance(paid))
        assertEquals(
            "The team stays comped, so they have nothing to pay, and you stay on as a manager.",
            TeamStringsXml.string(TeamDialogRules.handOverNote(team("owner"))),
        )
        assertEquals(
            "They pay for the team's plan from then on, and you stay on as a manager. You get an email with a link to cancel your store subscription.",
            TeamStringsXml.string(TeamDialogRules.handOverNote(team("owner", billing = """{"provider": "play", "comped": false}"""))),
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
                    "role" to "manager",
                ),
            ),
            TeamDialogRequests.invite(owner, " a@example.invalid, b@example.invalid ", "manager"),
        )
        // Test_TeamDialog.kt: only the owner invites managers; a manager's invite is a member's whatever was chosen.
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
        assertEquals(
            JoinState.Refused("seat_limit", "Full."),
            TeamDialogRules.acceptState(answer("""{"code": -1, "reason": "seat_limit", "message": "Full."}"""), ready),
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
}
