import XCTest

@testable import NewsBlur

/// TeamDialogTests.swift checks the team dialog (TeamDialog.swift, TeamDialogView.swift, TeamActivityLog.swift) and the
/// join screen (TeamJoin.swift): what each viewer may do, what each control sends and asks first, what a refusal says,
/// how the dialog follows changes, every Activity sentence and Undo, and every screen an invite can lead to. The rules
/// are the web's (media/js/newsblur/reader/reader_team.js, common/team_join.js), whose node tests
/// (node/tests/team_dialog.test.js, team_join.test.js) say them in words. Payloads have the shapes apps/team/views.py
/// sends for the demo team.
@MainActor final class Test_TeamDialog: XCTestCase {
    private var previousLanguage: Any?

    override func setUp() {
        super.setUp()
        previousLanguage = UserDefaults.standard.object(forKey: NBLocalization.preferenceKey)
        UserDefaults.standard.set("en", forKey: NBLocalization.preferenceKey)
    }

    override func tearDown() {
        UserDefaults.standard.set(previousLanguage, forKey: NBLocalization.preferenceKey)
        super.tearDown()
    }

    @MainActor private final class Requests: TeamRequesting {
        struct Sent {
            let method: String
            let path: String
            let parameters: [String: String]
            let done: (Any?) -> Void
        }

        var sent: [Sent] = []

        func get(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "GET", path: path, parameters: parameters, done: done))
        }

        func post(_ path: String, _ parameters: [String: String], done: @escaping (Any?) -> Void) {
            sent.append(Sent(method: "POST", path: path, parameters: parameters, done: done))
        }
    }

    private func member(_ userId: Int, _ username: String, _ role: String) -> [String: Any] {
        ["user_id": userId, "username": username, "role": role, "joined_date": "2026-11-27 21:25:43.823725", "photo_url": NSNull()]
    }

    /// GET /team/ as a role reads it (apps/team/models.py Team.canonical): billing only for the owner, the invites and
    /// the join link only for the owner and managers.
    private func teamJSON(_ role: String, name: String = "Harbor Dispatch", status: String = "active", transfer: Any = NSNull(),
                          provider: String = "comp", extraMembers: [[String: Any]] = []) -> [String: Any] {
        let members = [member(23, "maya", "owner"), member(24, "devon", "manager"), member(25, "priya", "member"),
                       member(26, "jordan", "member")] + extraMembers
        var json: [String: Any] = [
            "id": 1, "name": name, "name_needs_confirming": false, "slug": "harbor-dispatch", "plan": "team", "status": status,
            "seat_limit": 10, "seats_used": members.count, "role": role, "members": members, "transfer": transfer,
            "members_edit_folders": true, "can_change_members_edit_folders": role != "member", "can_edit_folders": true,
        ]
        if role == "owner" {
            json["billing"] = ["provider": provider, "comped": provider == "comp", "paid_through": NSNull(),
                               "pending_plan": NSNull(), "monthly_price": provider == "comp" ? 0 : 79]
        }
        if role != "member" {
            json["invites"] = [["id": 2, "email": "casey@example.invalid", "role": "member", "invited_by": "maya",
                                "created_date": "2026-11-27 21:25:54.590255", "expire_date": "2026-12-11 21:25:54.590255"]]
            json["join_link"] = ["url": "https://localhost/team/join/ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G",
                                 "created_date": "2026-11-27 21:25:43.846609"]
        }
        return json
    }

    private func team(_ role: String, status: String = "active", transfer: Any = NSNull(), provider: String = "comp",
                      extraMembers: [[String: Any]] = []) -> TeamDialogTeam {
        TeamDialogTeam(json: teamJSON(role, status: status, transfer: transfer, provider: provider, extraMembers: extraMembers))!
    }

    private func viewer(_ userId: Int) -> TeamDialogViewer { TeamDialogViewer(userId: userId, username: nil) }

    /// A dialog that has read GET /team/ as this role.
    private func loadedModel(_ role: String, viewerId: Int, requests: Requests, tab: TeamDialogTab = .members) -> TeamDialogModel {
        let model = TeamDialogModel(tab: tab, viewer: viewer(viewerId), requests: requests)
        model.reload()
        requests.sent.last?.done(["code": 1, "team": teamJSON(role)])
        return model
    }

    // MARK: - What each viewer may do

    func test_eachViewerGetsOnlyWhatTheServerLetsThemDo() throws {
        let owner = team("owner"), manager = team("manager"), memberTeam = team("member")
        XCTAssertEqual(TeamDialogRules.abilities(owner), TeamDialogAbilities(rename: true, invite: true, inviteManagers: true,
                                                                            handOver: true, leave: false, fullActivity: true, moreSeats: true))
        XCTAssertEqual(TeamDialogRules.abilities(manager), TeamDialogAbilities(rename: false, invite: true, inviteManagers: false,
                                                                              handOver: false, leave: true, fullActivity: true, moreSeats: true))
        XCTAssertEqual(TeamDialogRules.abilities(memberTeam), TeamDialogAbilities(leave: true))
        XCTAssertFalse(TeamDialogRules.abilities(team("owner", status: "inactive")).invite,
                       "A team whose plan ended takes no invites (Team.invite_by_email)")
        var withoutInvites = teamJSON("manager")
        withoutInvites["invites"] = nil
        XCTAssertFalse(TeamDialogRules.abilities(try XCTUnwrap(TeamDialogTeam(json: withoutInvites))).invite,
                       "Inviting follows the answer listing invites, never the role's name")
        XCTAssertNil(TeamDialogTeam(json: NSNull()), "An account on no team gets no team, and nothing to do with one")

        // TeamDialogTests.swift: apps/team/views.py change_role and TeamMember.can_remove, seat by seat.
        let otherManager = member(28, "casey", "manager")
        let five = team("manager", extraMembers: [otherManager])
        func controls(_ team: TeamDialogTeam, _ viewerId: Int, _ userId: Int) -> TeamSeatControls {
            TeamDialogRules.seatControls(team, viewer: viewer(viewerId), member: team.members.first { $0.userId == userId }!)
        }
        XCTAssertEqual(controls(owner, 23, 23), TeamSeatControls())
        XCTAssertEqual(controls(owner, 23, 24), TeamSeatControls(changeRole: true, remove: true, leave: false))
        XCTAssertEqual(controls(owner, 23, 25), TeamSeatControls(changeRole: true, remove: true, leave: false))
        XCTAssertEqual(controls(five, 24, 25), TeamSeatControls(changeRole: false, remove: true, leave: false))
        XCTAssertEqual(controls(five, 24, 28), TeamSeatControls(), "A manager can't remove another manager")
        XCTAssertEqual(controls(five, 24, 23), TeamSeatControls(), "Nobody removes the owner")
        XCTAssertEqual(controls(five, 24, 24), TeamSeatControls(changeRole: false, remove: false, leave: true))
        XCTAssertEqual(controls(memberTeam, 25, 26), TeamSeatControls())
        XCTAssertEqual(controls(memberTeam, 25, 25), TeamSeatControls(changeRole: false, remove: false, leave: true))
        XCTAssertTrue(TeamDialogViewer(userId: nil, username: "priya").isSelf(memberTeam.members[2]),
                      "Before the feed list gives the viewer's id, they are known by their username")

        // TeamDialogTests.swift: the hand over goes to anyone but the owner, and only a comped team is accepted with nothing
        // to pay.
        XCTAssertEqual(TeamDialogRules.handOverCandidates(owner).map(\.username), ["devon", "priya", "jordan"])
        let asked: [String: Any] = ["pending_owner_id": 24, "pending_owner": "devon", "expire_date": "2026-12-07 10:00:00",
                                    "is_pending_owner": true, "plan": "team", "monthly_price": 0]
        let comped = try XCTUnwrap(team("manager", transfer: asked).transfer)
        XCTAssertTrue(comped.isPendingOwner)
        XCTAssertTrue(TeamDialogRules.acceptsHandOverInApp(comped))
        var paid = asked
        paid["monthly_price"] = 79
        XCTAssertFalse(TeamDialogRules.acceptsHandOverInApp(try XCTUnwrap(team("manager", transfer: paid).transfer)),
                       "Taking over a team that is paid for is buying its plan")
    }

    // MARK: - What each control sends

    func test_eachControlSendsItsOwnEndpointWithTheTeam() {
        let expected: [(TeamDialogChange, String, [String: String])] = [
            (.rename(name: "Harbor Desk"), "/team/rename", ["name": "Harbor Desk"]),
            (.invite(emails: "a@example.invalid", role: "manager"), "/team/invite", ["emails": "a@example.invalid", "role": "manager"]),
            (.revokeInvite(inviteId: 2), "/team/revoke_invite", ["invite_id": "2"]),
            (.makeJoinLink, "/team/join_link", [:]),
            (.turnOffJoinLink, "/team/revoke_join_link", [:]),
            (.changeRole(userId: 24, role: "member"), "/team/change_role", ["user_id": "24", "role": "member"]),
            (.remove(userId: 25), "/team/remove_member", ["user_id": "25"]),
            (.leave, "/team/leave", [:]),
            (.handOver(userId: 24), "/team/transfer_ownership", ["user_id": "24"]),
            (.cancelHandOver, "/team/cancel_transfer", [:]),
            (.declineHandOver, "/team/decline_transfer", [:]),
            (.acceptHandOver, "/team/accept_transfer", [:]),
            (.undo(undoId: 35), "/team/undo_mark_read", ["undo_id": "35"]),
            (.moreSeats(teamName: "Harbor", seats: "12", note: "Soon"), "/team/contact", ["team_name": "Harbor", "seats": "12", "note": "Soon"]),
        ]
        for (change, path, parameters) in expected {
            let request = TeamDialogRules.request(change, teamId: 1)
            XCTAssertEqual(request.path, path)
            XCTAssertEqual(request.parameters, parameters.merging(["team_id": "1"]) { $1 }, path)
        }

        // TeamDialogTests.swift: a manager invites members only, whatever was picked, and nothing goes out without an
        // address or a name.
        let requests = Requests()
        let model = loadedModel("manager", viewerId: 24, requests: requests)
        model.send(.invite(emails: "  ", role: "member"))
        XCTAssertEqual(model.errors["invite"], "Add at least one email address.")
        model.send(.rename(name: " "))
        XCTAssertEqual(model.errors["name"], "Give the team a name.")
        XCTAssertEqual(requests.sent.count, 1, "Only the first read of the team went out")
        model.send(.invite(emails: " one@example.invalid, two@example.invalid\n", role: "manager"))
        XCTAssertEqual(requests.sent.last?.parameters["role"], "member")
        XCTAssertEqual(requests.sent.last?.parameters["emails"], "one@example.invalid, two@example.invalid")
        model.send(.invite(emails: "three@example.invalid", role: "member"))
        XCTAssertEqual(requests.sent.count, 2, "A control whose change is out sends nothing more")
    }

    func test_removingLeavingAndHandingOverAreAskedFirstInTheWebsWords() throws {
        let requests = Requests()
        let owner = loadedModel("owner", viewerId: 23, requests: requests)
        owner.ask(.remove(userId: 25))
        XCTAssertEqual(owner.question?.title, "Remove priya from the team? Their account goes back to its own plan right away.")
        XCTAssertEqual(requests.sent.count, 1, "Nothing is sent before the answer")
        owner.cancelQuestion()
        XCTAssertNil(owner.question)
        XCTAssertEqual(requests.sent.count, 1)

        owner.ask(.handOver(userId: 24))
        XCTAssertEqual(owner.question?.title, "Ask devon to take over Harbor Dispatch?")
        XCTAssertEqual(owner.question?.message, "The team stays comped, so they have nothing to pay, and you stay on as a manager.")
        owner.cancelQuestion()

        owner.ask(.remove(userId: 25))
        owner.confirm()
        XCTAssertEqual(requests.sent.last?.path, "/team/remove_member")
        XCTAssertEqual(requests.sent.last?.parameters["user_id"], "25")

        owner.ask(.changeRole(userId: 24, role: "member"))
        XCTAssertNil(owner.question, "A role is changed with its cards, as on the web")
        XCTAssertEqual(requests.sent.last?.path, "/team/change_role")

        let member = loadedModel("member", viewerId: 25, requests: requests)
        member.ask(.leave)
        XCTAssertEqual(member.question?.title, "Leave Harbor Dispatch now?")
        XCTAssertEqual(member.question?.message,
                       "Your account goes back to its own plan right away. On the free plan, your sites are muted until you pick the 64 to keep.")
        XCTAssertEqual(requests.sent.last?.method, "GET", "Leaving waits for the answer")
    }

    // MARK: - What the server answers

    func test_aRefusalShowsTheServersWords_andAPickedRoleGoesBack() throws {
        let requests = Requests()
        let model = loadedModel("owner", viewerId: 23, requests: requests)
        model.send(.changeRole(userId: 24, role: "member"))
        XCTAssertEqual(model.pendingRoles[24], "member", "The role picked shows at once")
        requests.sent.last?.done(["code": -1, "reason": "not_allowed", "message": "Your role on this team can't do that."])
        XCTAssertEqual(model.errors["role:24"], "Your role on this team can't do that.")
        XCTAssertNil(model.pendingRoles[24])
        XCTAssertEqual(model.team?.members[1].role, "manager")

        model.send(.invite(emails: "casey@example.invalid, nope", role: "member"))
        requests.sent.last?.done(["code": -1, "reason": "invalid_email", "message": "Check the email addresses and try again.",
                                  "invalid_emails": ["nope"]])
        XCTAssertEqual(model.errors["invite"], "Check the email addresses and try again. These don't look like addresses: nope")

        model.send(.makeJoinLink)
        requests.sent.last?.done(nil)
        XCTAssertEqual(model.errors["join_link"], "That didn't go through. Check your connection and try again.")
    }

    func test_onlyTheNewestChangesAnswerIsDrawn_andAnOverlapReadsTheTeamAgain() throws {
        let requests = Requests()
        let model = loadedModel("owner", viewerId: 23, requests: requests)
        model.send(.changeRole(userId: 24, role: "member"))
        let first = try XCTUnwrap(requests.sent.last)
        model.send(.rename(name: "Harbor Desk"))
        let second = try XCTUnwrap(requests.sent.last)

        second.done(["code": 1, "team": teamJSON("owner", name: "Harbor Desk")])
        XCTAssertEqual(model.team?.name, "Harbor Desk")
        // TeamDialogTests.swift: the role change's answer comes in last but was sent first, so it may not hold the rename.
        first.done(["code": 1, "team": teamJSON("owner")])
        XCTAssertEqual(model.team?.name, "Harbor Desk", "An older change's answer is not drawn over a newer one")
        XCTAssertEqual(requests.sent.last?.path, "/team/", "Once both are in, the team is read again")
    }

    func test_theDialogFollowsTheFeedList_andLeavingSaysTheAccountIsBackOnItsPlan() throws {
        let requests = Requests()
        let model = loadedModel("member", viewerId: 25, requests: requests)
        XCTAssertEqual(model.load, .loaded)
        XCTAssertEqual(model.nameDraft, "Harbor Dispatch")

        // TeamDialogTests.swift: a teammate renamed the team; the realtime reload:feeds reloads the feed list.
        let before = requests.sent.count
        model.teamFeedListChanged()
        XCTAssertEqual(requests.sent.count, before + 1, "The team is read again")
        XCTAssertEqual(requests.sent.last?.path, "/team/")
        requests.sent.last?.done(["code": 1, "team": teamJSON("member", name: "Harbor Desk")])
        XCTAssertEqual(model.team?.name, "Harbor Desk")
        XCTAssertEqual(model.nameDraft, "Harbor Desk", "A name nobody was typing follows the rename")

        model.ask(.leave)
        model.confirm()
        XCTAssertEqual(requests.sent.last?.path, "/team/leave")
        requests.sent.last?.done(["code": 1])
        XCTAssertEqual(model.load, .noTeam)
        XCTAssertNil(model.team)
        XCTAssertEqual(model.leftTeam, "Harbor Desk")
        XCTAssertEqual(TeamDialogText.leftNotice("Harbor Desk"), "You left Harbor Desk. Your account is back on its own plan.")

        // TeamDialogTests.swift: someone removed elsewhere reads no team the next time the team is read.
        let removed = loadedModel("member", viewerId: 25, requests: requests)
        let sent = requests.sent.count
        removed.teamFeedListChanged()
        XCTAssertEqual(requests.sent.count, sent + 1)
        requests.sent.last?.done(["code": 1, "team": NSNull()])
        XCTAssertEqual(removed.load, .noTeam)
    }

    // MARK: - Activity

    /// Every action the server logs (TeamActivity.log and Team._end_transfer in apps/team/models.py, billing.py,
    /// coverage.py, folder_edits.py, grants.py, move_to_team.py, reads.py, relevance.py, site_settings.py, sites.py and
    /// views.py). When the server logs a new action, add it here and give it a sentence in TeamActivityLog.swift.
    private let loggedActions = [
        "team_created", "team_renamed", "seat_limit_changed", "plan_changed", "invite_sent", "invite_revoked",
        "join_link_created", "join_link_revoked", "role_changed", "members_edit_folders_changed", "member_removed",
        "member_joined", "member_left", "transfer_requested", "transfer_cancelled", "transfer_declined", "transfer_expired",
        "ownership_transferred", "comp_started", "comp_ended", "team_deactivated", "team_activated",
        "coverage_stale_days_changed", "folder_created", "folder_renamed", "folder_moved", "folder_deleted",
        "folder_audience_changed", "folder_read_mode_changed", "folder_assignees_changed", "folder_icon_changed",
        "site_added", "site_removed", "site_moved", "site_muted", "site_unmuted", "site_renamed", "moved_to_team",
        "sites_marked_read", "sites_marked_unread", "stories_marked_read", "sites_read_undone", "more_seats_requested",
        "relevance_reset",
    ]

    private func entry(_ action: String, actor: String? = "maya", details: [String: Any]) -> TeamActivityEntry {
        TeamActivityEntry(json: ["id": 1, "action": action, "actor": actor as Any, "details": details,
                                 "date": "2026-11-30 18:04:00.000000"])!
    }

    func test_everyActionTheServerLogsReadsAsASentenceOfItsOwnWithEveryNameFilledIn() {
        let details: [String: Any] = [
            "name": "Desk", "old_name": "Newsroom", "email": "casey@example.invalid", "role": "manager", "user_id": 24,
            "username": "devon", "plan": "team_enterprise", "old_plan": "team", "seat_limit": 25, "old_seat_limit": 10,
            "seats": 25, "via": "email", "replaced": true, "feed_title": "Bayport Ledger",
            "folder_path": ["City Hall", "Budget"], "old_path": ["Courts"], "from_path": [String](), "audience": "chosen",
            "usernames": ["maya", "devon"], "icon_type": "emoji", "days": 14, "old_days": 7, "sites": 2, "stories": 3,
            "teammates": 3, "allowed": true, "read_mode": "receipts", "kind": "site",
        ]
        let fallback = TeamActivityLog.sentence(entry("not_an_action", details: [:]), members: [], viewerRole: "owner").text
        for action in loggedActions {
            let sentence = TeamActivityLog.sentence(entry(action, details: details), members: [], viewerRole: "owner").text
            XCTAssertNotEqual(sentence, fallback, "\(action) has no sentence of its own")
            XCTAssertFalse(sentence.contains("%") || sentence.contains("(null)"), "\(action): \(sentence)")
        }
        let members = [TeamDialogMember(json: member(24, "devon", "manager"))!]
        func say(_ action: String, _ details: [String: Any], actor: String? = "maya") -> String {
            TeamActivityLog.sentence(entry(action, actor: actor, details: details), members: members, viewerRole: "owner").text
        }
        XCTAssertEqual(say("folder_created", ["folder_path": ["City Hall", "Budget"]]), "maya made the folder Budget inside City Hall")
        XCTAssertEqual(say("site_moved", ["feed_title": "Bayport Ledger", "from_path": [String](), "folder_path": ["Courts"]]),
                       "maya moved Bayport Ledger from the team's top level folder to Courts")
        XCTAssertEqual(say("site_muted", ["feed_title": "Bayport Ledger", "days": 1]), "maya muted Bayport Ledger for the team for 1 day")
        XCTAssertEqual(say("role_changed", ["user_id": 24, "role": "member"]), "maya made devon a member",
                       "A teammate logged by id is named from the team's members")
        XCTAssertEqual(say("sites_marked_read", ["sites": 3, "undo_id": 9]), "maya marked 3 team sites as read")
        XCTAssertEqual(say("stories_marked_read", ["stories": 1, "sites": 2]), "maya marked 1 story in 2 team sites as read")
        XCTAssertEqual(say("transfer_expired", ["user_id": 24], actor: nil), "The request for devon to take over the team ran out")
        XCTAssertEqual(say("member_left", [:], actor: nil), "Someone left the team")
    }

    func test_aMembersLogSaysAnUndoThatPutBackOnlySitesTheyDontSeeChangedNoneOfTheirs() {
        func text(_ details: [String: Any], _ role: String) -> String {
            TeamActivityLog.sentence(entry("sites_read_undone", actor: "devon", details: details), members: [], viewerRole: role).text
        }
        XCTAssertEqual(text(["undo_id": 40, "kind": "read", "sites": 0, "left": 1], "member"),
                       "devon undid a mark as read, but the team site you see was read again since, so it stayed read")
        XCTAssertEqual(text(["undo_id": 40, "kind": "read", "sites": 0, "left": 3], "member"),
                       "devon undid a mark as read, but the 3 team sites you see were read again since, so they stayed read")
        XCTAssertEqual(text(["undo_id": 41, "kind": "unread_days", "sites": 0, "left": 2], "member"),
                       "devon undid marking recent stories unread, but the 2 team sites you see had changed again since, so they stayed as they were")
        XCTAssertEqual(text(["undo_id": 40, "kind": "read", "sites": 1, "left": 1], "member"), "devon undid marking 1 team site as read")
        XCTAssertEqual(text(["undo_id": 40, "kind": "read", "sites": 0, "left": 2], "owner"),
                       "devon tried to undo a change to what was read, but every site had changed again since")
    }

    private func activityJSON(_ entries: [[String: Any]], hasMore: Bool) -> [String: Any] {
        ["code": 1, "activities": entries, "has_more": hasMore]
    }

    func test_activityPagesAsTheWebPages_andUndoAsksThenSaysWhatItDid() throws {
        let requests = Requests()
        let model = loadedModel("member", viewerId: 25, requests: requests)
        model.select(.activity)
        XCTAssertEqual(requests.sent.last?.path, "/team/activity")
        XCTAssertEqual(requests.sent.last?.parameters, ["team_id": "1", "page": "1"])
        let unread: [String: Any] = ["id": 240, "action": "sites_marked_unread", "actor": "maya",
                                     "details": ["undo_id": 35, "kind": "unread_days", "sites": 2], "date": "2026-11-30 18:00:00",
                                     "undoable": true]
        let undone: [String: Any] = ["id": 239, "action": "sites_read_undone", "actor": "devon",
                                     "details": ["undo_id": 34, "kind": "read", "sites": 1], "date": "2026-11-30 17:00:00"]
        requests.sent.last?.done(activityJSON([unread, undone], hasMore: true))
        XCTAssertEqual(model.activity.map(\.id), [240, 239])
        XCTAssertTrue(model.activityHasMore)
        XCTAssertTrue(model.offersUndo(model.activity[0]))
        XCTAssertFalse(model.offersUndo(model.activity[1]), "The entry saying a mark was undone offers no Undo of its own")

        model.loadMoreActivity()
        XCTAssertEqual(requests.sent.last?.parameters["page"], "2")
        let older: [String: Any] = ["id": 200, "action": "sites_marked_read", "actor": "priya",
                                    "details": ["undo_id": 20, "sites": 1, "feed_title": "MetaFilter"], "date": "2026-11-29 10:00:00",
                                    "undoable": false]
        requests.sent.last?.done(activityJSON([older], hasMore: false))
        XCTAssertEqual(model.activity.map(\.id), [240, 239, 200])
        XCTAssertFalse(model.offersUndo(model.activity[2]), "A mark past its 7 days offers no Undo")

        model.ask(.undo(undoId: 35))
        XCTAssertEqual(model.question?.title, "Undo this? Those stories are read again for everyone.")
        model.confirm()
        XCTAssertEqual(requests.sent.last?.path, "/team/undo_mark_read")
        XCTAssertEqual(requests.sent.last?.parameters, ["team_id": "1", "undo_id": "35"])
        requests.sent.last?.done(nil)
        XCTAssertEqual(model.undoResults[35]?.text, "That didn't go through. Check your connection and try again.")
        XCTAssertTrue(model.offersUndo(model.activity[0]), "An Undo that got no answer can be pressed again")

        model.ask(.undo(undoId: 35))
        model.confirm()
        let undo = try XCTUnwrap(requests.sent.last(where: { $0.path == "/team/undo_mark_read" }))
        undo.done(["code": 1, "restored_feed_ids": [12, 84], "unchanged_feed_ids": [Int]()])
        XCTAssertEqual(model.undoResults[35]?.text, "Undone. Those stories are read again for everyone.")
        XCTAssertFalse(model.offersUndo(model.activity[0]))
        XCTAssertEqual(requests.sent.last?.parameters["page"], "1", "The log is read again from its first page")

        let refused = loadedModel("member", viewerId: 25, requests: requests)
        refused.select(.activity)
        requests.sent.last?.done(activityJSON([unread], hasMore: false))
        refused.ask(.undo(undoId: 35))
        refused.confirm()
        requests.sent.last?.done(["code": -1, "reason": "already_undone", "message": "That change was already undone."])
        XCTAssertEqual(refused.undoResults[35]?.text, "That change was already undone.")
        XCTAssertFalse(refused.offersUndo(refused.activity[0]))
    }

    // MARK: - The join screen

    private func preview(_ relation: [String: Any]? = nil, invite: [String: Any] = [:]) -> [String: Any] {
        var details: [String: Any] = ["team_name": "Harbor Dispatch", "member_count": 5, "inviter": "maya", "role": "member",
                                      "kind": "email", "sent_to_other_email": false,
                                      "own_plan": ["subscription": NSNull(), "on_join": NSNull(), "paid_through": NSNull(),
                                                   "manage_url": NSNull(), "message": NSNull()]]
        if let relation { details["relation"] = relation }
        details.merge(invite) { $1 }
        return ["code": 1, "invite": details]
    }

    func test_everyAnswerAnInviteCanGetHasAScreenOfItsOwn() throws {
        guard case let .ready(invite) = TeamJoinRules.previewState(preview(["kind": "none"])) else { return XCTFail("ready") }
        XCTAssertEqual(TeamJoinRules.invitedTitle(invite).text, "maya invited you to join Harbor Dispatch")
        XCTAssertEqual(TeamJoinRules.invitedText(invite), "5 people are on the team now. You'd join as a member.")
        XCTAssertFalse(invite.sentToOtherEmail)
        guard case let .ready(store) = TeamJoinRules.previewState(preview(["kind": "none"], invite: [
            "sent_to_other_email": true,
            "own_plan": ["subscription": "app_store", "on_join": "cancel_in_store", "manage_url": "https://apps.apple.com/account/subscriptions",
                         "message": "The team covers Premium Pro, so you can cancel your App Store subscription to NewsBlur."]])) else {
            return XCTFail("ready")
        }
        XCTAssertTrue(store.sentToOtherEmail)
        XCTAssertEqual(store.ownPlanStore, "app_store")
        guard case let .ready(link) = TeamJoinRules.previewState(preview(["kind": "none"], invite: ["kind": "link", "sent_to_other_email": true])) else {
            return XCTFail("ready")
        }
        XCTAssertFalse(link.sentToOtherEmail, "Only an email invite is sent to anyone")

        XCTAssertEqual(TeamJoinRules.previewState(preview(["kind": "this_team", "role": "member"])),
                       .alreadyMember(teamName: "Harbor Dispatch", role: "member"))
        XCTAssertEqual(TeamJoinRules.previewState(preview(["kind": "removed"])), .refused(reason: "removed_by_team", message: nil))
        let owns = TeamJoinRules.previewState(preview(["kind": "owns_team", "role": "owner", "team_name": "Lantern Works", "team_active": false]))
        XCTAssertEqual(owns, .onOtherTeam(teamName: "Lantern Works", owner: true, active: false, message: nil))
        XCTAssertEqual(TeamJoinRules.standing(owns)?.title, "You still own Lantern Works")
        let seat = TeamJoinRules.previewState(preview(["kind": "other_team", "role": "member", "team_name": "Lantern Works", "team_active": true]))
        XCTAssertEqual(TeamJoinRules.standing(seat)?.text,
                       "Each account can be on one team. To join this one, leave Lantern Works from its Members tab, then open this invite again.")

        // TeamDialogTests.swift: every refusal apps/team/models.py TeamInvite.refusal_reason and accept can give.
        for reason in ["invite_not_found", "invite_expired", "invite_revoked", "invite_used", "team_inactive", "seat_limit", "removed_by_team"] {
            let state = TeamJoinRules.previewState(["code": -1, "reason": reason, "message": "Server words."])
            XCTAssertEqual(state, .refused(reason: reason, message: "Server words."))
            XCTAssertNotEqual(TeamJoinRules.refusalTitle(reason), TeamJoinRules.refusalTitle("failed"), reason)
        }
        XCTAssertEqual(TeamJoinRules.previewState(nil), .refused(reason: "failed", message: nil))
        XCTAssertEqual(TeamJoinRules.refusalText("failed", message: nil), "Check your connection and try again.")
        XCTAssertEqual(TeamJoinRules.previewState(["code": -1, "reason": "brand_new", "message": "New words."]),
                       .refused(reason: "failed", message: "New words."))
        XCTAssertEqual(TeamJoinRules.refusalText("failed", message: "New words."), "New words.", "A reason it doesn't know shows the server's words")

        let ready = TeamJoinRules.previewState(preview(["kind": "none"]))
        XCTAssertEqual(TeamJoinRules.acceptState(["code": 1, "team": teamJSON("member")], previous: ready), .joined(teamName: "Harbor Dispatch"))
        XCTAssertEqual(TeamJoinRules.acceptState(["code": -1, "reason": "already_member", "message": "x"], previous: ready),
                       .alreadyMember(teamName: "Harbor Dispatch", role: nil))
        XCTAssertEqual(TeamJoinRules.acceptState(["code": -1, "reason": "already_on_team", "message": "Leave your current team first."], previous: ready),
                       .onOtherTeam(teamName: nil, owner: false, active: true, message: "Leave your current team first."))
        XCTAssertEqual(TeamJoinRules.acceptState(["code": -1, "reason": "seat_limit", "message": "Full."], previous: ready),
                       .refused(reason: "seat_limit", message: "Full."))
        XCTAssertNil(TeamJoinRules.acceptState(nil, previous: ready), "No answer keeps the screen, with an error")
    }

    func test_joiningSendsTheTokenOnce_andAFailedRequestKeepsTheScreen() throws {
        let requests = Requests()
        let model = TeamJoinModel(token: "ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G", server: "https://www.newsblur.com", requests: requests)
        var joined = 0
        model.joined = { joined += 1 }
        model.load()
        XCTAssertEqual(requests.sent.last?.path, "/team/invite_preview")
        XCTAssertEqual(requests.sent.last?.parameters, ["token": "ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G"])
        requests.sent.last?.done(preview(["kind": "none"]))
        model.join()
        model.join()
        XCTAssertEqual(requests.sent.filter { $0.path == "/team/accept_invite" }.count, 1, "Pressed twice, it joins once")
        requests.sent.last?.done(nil)
        XCTAssertEqual(model.error, "That didn't go through. Check your connection and try again.")
        guard case .ready = model.state else { return XCTFail("The invite stays to try again") }
        model.join()
        requests.sent.last?.done(["code": 1, "team": teamJSON("member")])
        XCTAssertEqual(model.state, .joined(teamName: "Harbor Dispatch"))
        XCTAssertEqual(joined, 1, "Joining reloads the feed list once")

        let pasted = TeamJoinModel(token: nil, server: "https://www.newsblur.com", requests: requests)
        pasted.pasted = "https://newsblur.com/blog/"
        pasted.openPasted()
        XCTAssertEqual(pasted.pasteProblem, "That isn't a team invite link. Check that the whole link was copied.")
        XCTAssertNil(pasted.token)
        pasted.pasted = "  https://www.newsblur.com/team/join/ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G\n"
        pasted.openPasted()
        XCTAssertEqual(pasted.token, "ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G")
        XCTAssertEqual(requests.sent.last?.path, "/team/invite_preview")
    }

    func test_anInviteLinkOpensTheJoinScreenWhereverItCameFrom() {
        let token = "ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G"
        func link(_ text: String) -> TeamInviteLink? { TeamJoinRules.link(in: text) }
        let site = TeamInviteOrigin(host: "www.newsblur.com")
        XCTAssertEqual(link("https://www.newsblur.com/team/join/\(token)"), TeamInviteLink(token: token, origin: site))
        XCTAssertEqual(link("https://localhost:8586/team/join/\(token)/"),
                       TeamInviteLink(token: token, origin: TeamInviteOrigin(host: "localhost", port: 8586)))
        XCTAssertEqual(link("http://Reader.Example.invalid/team/join/\(token)"),
                       TeamInviteLink(token: token, origin: TeamInviteOrigin(host: "reader.example.invalid", port: 80)),
                       "The scheme's own port when none is written")
        XCTAssertEqual(link("www.newsblur.com/team/join/\(token)"), TeamInviteLink(token: token, origin: site),
                       "A link pasted without its scheme")
        XCTAssertEqual(link("newsblur://team/join/\(token)"), TeamInviteLink(token: token, origin: nil), "The app's own scheme")
        XCTAssertEqual(link("https://www.newsblur.com/?next=team_join&team_invite=\(token)"),
                       TeamInviteLink(token: token, origin: site), "A link sent before invites had their own path")
        XCTAssertEqual(link(" \(token) "), TeamInviteLink(token: token, origin: nil), "The token alone")
        XCTAssertNil(link("https://www.newsblur.com/briefing?story=abc"))
        XCTAssertNil(link("newsblur://subscribe?url=https://example.invalid/feed"))
        XCTAssertNil(link("https://www.newsblur.com/team/join/"))
        XCTAssertNil(link("feed://team/join/\(token)"))
        XCTAssertNil(link("not a link"))
    }

    /// Rule: an invite link's token goes only to the server that made it. One made on another server than the one the app
    /// uses is said to be so and sends nothing; the app's own link and a token alone name no server and go to the app's.
    /// Only newsblur.com and www.newsblur.com are one server; any other must match by host and port.
    func test_anInviteLinkFromAnotherServerSendsItsTokenNowhere() {
        let token = "ZkOeKF5uL2SPq2e7MBRPfXqvvz_INN-G"
        func opening(_ text: String, _ server: String?) -> TeamInviteOpening {
            TeamJoinRules.opening(TeamJoinRules.link(in: text), server: server)
        }
        XCTAssertEqual(opening("https://newsblur.com/team/join/\(token)", "https://www.newsblur.com"), .invite(token: token),
                       "newsblur.com with or without www is one server")
        XCTAssertEqual(opening("https://www.newsblur.com:443/team/join/\(token)", "https://newsblur.com"), .invite(token: token))
        XCTAssertEqual(opening("https://localhost:8586/team/join/\(token)", "https://localhost:8586"), .invite(token: token),
                       "The same host and port")
        XCTAssertEqual(opening("https://localhost/team/join/\(token)", "https://localhost:8586"), .otherServer(host: "localhost"),
                       "Another port on the same host can be another installation")
        XCTAssertEqual(opening("https://reader.example.invalid:8443/team/join/\(token)", "https://reader.example.invalid:9443"),
                       .otherServer(host: "reader.example.invalid:8443"))
        XCTAssertEqual(opening("https://www.reader.example.invalid/team/join/\(token)", "https://reader.example.invalid"),
                       .otherServer(host: "www.reader.example.invalid"), "www. is one server only for newsblur.com")
        XCTAssertEqual(opening("https://www.newsblur.com:8443/team/join/\(token)", "https://www.newsblur.com"),
                       .otherServer(host: "www.newsblur.com:8443"))
        XCTAssertEqual(opening("https://www.newsblur.com/team/join/\(token)", "https://reader.example.invalid"),
                       .otherServer(host: "www.newsblur.com"))
        XCTAssertEqual(opening("https://www.newsblur.com.example.invalid/team/join/\(token)", "https://www.newsblur.com"),
                       .otherServer(host: "www.newsblur.com.example.invalid"))
        XCTAssertEqual(opening("https://www.newsblur.com/team/join/\(token)", nil), .otherServer(host: "www.newsblur.com"))
        XCTAssertEqual(opening("newsblur://team/join/\(token)", "https://reader.example.invalid"), .invite(token: token))
        XCTAssertEqual(opening(token, "https://reader.example.invalid"), .invite(token: token))
        XCTAssertEqual(opening("https://www.newsblur.com/blog/", "https://www.newsblur.com"), .notInvite)

        let requests = Requests()
        let pasted = TeamJoinModel(token: nil, server: "https://reader.example.invalid", requests: requests)
        pasted.pasted = "https://www.newsblur.com/team/join/\(token)"
        pasted.openPasted()
        XCTAssertTrue(requests.sent.isEmpty, "Nothing is sent to a server the invite wasn't made on")
        XCTAssertNil(pasted.token)
        XCTAssertEqual(pasted.pasteProblem,
                       "This invite was made on www.newsblur.com, and this app uses reader.example.invalid, so it wasn't opened and nothing was sent. Open it on www.newsblur.com.")
        let opened = TeamJoinModel(otherServer: "www.newsblur.com", server: "https://reader.example.invalid", requests: requests)
        opened.load()
        XCTAssertEqual(opened.state, .otherServer(host: "www.newsblur.com"))
        XCTAssertTrue(requests.sent.isEmpty, "A link opened from elsewhere asks nothing either")

        let otherPort = TeamJoinModel(token: nil, server: "https://localhost:8586", requests: requests)
        otherPort.pasted = "https://localhost:8587/team/join/\(token)"
        otherPort.openPasted()
        XCTAssertTrue(requests.sent.isEmpty, "No preview goes to a server on another port")
        XCTAssertNil(otherPort.token)
        XCTAssertEqual(otherPort.pasteProblem,
                       "This invite was made on localhost:8587, and this app uses localhost:8586, so it wasn't opened and nothing was sent. Open it on localhost:8587.")
    }

    /// Rule: a dismissed dialog or join screen keeps nothing alive. Its buttons reach their sheet weakly, so with the
    /// sheet gone its model goes too, and the model's feed list observer with it, so no closed dialog reads the team again.
    func test_aClosedDialogOrJoinScreenLetsGoOfItsModel() {
        weak var dialogModel: TeamDialogModel?
        weak var dialog: UIViewController?
        weak var joinModel: TeamJoinModel?
        weak var join: UIViewController?
        let requests = Requests()
        autoreleasepool {
            let model = TeamDialogModel(tab: .members, viewer: viewer(23), requests: requests)
            let host = TeamDialogPresenter.makeDialog(model: model, account: "maya")
            dialogModel = model
            dialog = host
            let joining = TeamJoinModel(token: nil, server: nil, requests: requests)
            let screen = TeamJoinScreen.makeScreen(model: joining)
            joinModel = joining
            join = screen
        }
        XCTAssertNil(dialog)
        XCTAssertNil(dialogModel)
        XCTAssertNil(join)
        XCTAssertNil(joinModel)
        NotificationCenter.default.post(name: TeamFeedList.didUpdateNotification, object: nil)
        XCTAssertTrue(requests.sent.isEmpty, "No closed dialog reads the team when the feed list loads")
    }

    /// Rule: a read of the team asked before a change went through never draws the team as it was before that change.
    func test_aTeamReadAskedBeforeAChangeWentThroughNeverUndoesIt() throws {
        let requests = Requests()
        let model = loadedModel("owner", viewerId: 23, requests: requests)
        model.teamFeedListChanged()
        let olderRead = try XCTUnwrap(requests.sent.last)
        XCTAssertEqual(olderRead.path, "/team/")
        model.send(.rename(name: "Harbor Desk"))
        requests.sent.last?.done(["code": 1, "team": teamJSON("owner", name: "Harbor Desk")])
        XCTAssertEqual(model.team?.name, "Harbor Desk")
        olderRead.done(["code": 1, "team": teamJSON("owner")])
        XCTAssertEqual(model.team?.name, "Harbor Desk", "The read that left before the rename answered is dropped")

        model.teamFeedListChanged()
        requests.sent.last?.done(["code": 1, "team": teamJSON("owner", name: "Harbor Desk")])
        XCTAssertEqual(model.team?.name, "Harbor Desk", "A read asked after it is drawn")
    }

    /// Rule: Show more leaves out entries already shown, since the log pages newest first by offset and an entry logged
    /// between pages pushes the last ones shown onto the next, and a page that adds nothing asks for the one after it.
    func test_showMoreLeavesOutEntriesAlreadyShown_andAsksOnUntilAPageAddsOne() throws {
        func entry(_ id: Int) -> [String: Any] {
            ["id": id, "action": "member_left", "actor": "jordan", "details": [String: Any](), "date": "2026-11-30 10:00:00"]
        }
        let requests = Requests()
        let model = loadedModel("owner", viewerId: 23, requests: requests)
        model.select(.activity)
        requests.sent.last?.done(activityJSON([entry(10), entry(9)], hasMore: true))

        model.loadMoreActivity()
        requests.sent.last?.done(activityJSON([entry(9), entry(8)], hasMore: true))
        XCTAssertEqual(model.activity.map(\.id), [10, 9, 8], "An entry shown already isn't listed twice")

        model.loadMoreActivity()
        XCTAssertEqual(requests.sent.last?.parameters["page"], "3")
        requests.sent.last?.done(activityJSON([entry(8)], hasMore: true))
        XCTAssertEqual(requests.sent.last?.parameters["page"], "4", "A page that adds nothing asks for the next")
        requests.sent.last?.done(activityJSON([entry(7)], hasMore: false))
        XCTAssertEqual(model.activity.map(\.id), [10, 9, 8, 7])
        XCTAssertFalse(model.activityHasMore)
        let asked = requests.sent.count
        model.loadMoreActivity()
        requests.sent.last?.done(activityJSON([entry(7)], hasMore: false))
        XCTAssertEqual(requests.sent.count, asked + 1, "With no more, a page that adds nothing asks no further")
    }

    // MARK: - More seats

    func test_aRequestForMoreSeatsIsCheckedWithTheServersOwnLimitsBeforeItIsSent() {
        let name = "Give the team a name of up to 100 characters."
        let seats = "Ask for more than 10 seats. Both team plans come with up to 10."
        let note = "That note is too long. Shorten it and send it again."
        XCTAssertEqual(TeamDialogRules.moreSeatsProblem(teamName: " ", seats: "12", note: ""), name)
        XCTAssertEqual(TeamDialogRules.moreSeatsProblem(teamName: "Harbor\nDesk", seats: "12", note: ""), name)
        XCTAssertEqual(TeamDialogRules.moreSeatsProblem(teamName: String(repeating: "h", count: 101), seats: "12", note: ""), name)
        XCTAssertNil(TeamDialogRules.moreSeatsProblem(teamName: String(repeating: "h", count: 100), seats: "12", note: ""))
        for wanted in ["10", "", "12.5", "twelve", "-12", "١٢"] {
            XCTAssertEqual(TeamDialogRules.moreSeatsProblem(teamName: "Harbor", seats: wanted, note: ""), seats, wanted)
        }
        XCTAssertNil(TeamDialogRules.moreSeatsProblem(teamName: "Harbor", seats: "11", note: String(repeating: "n", count: 2000)))
        XCTAssertEqual(TeamDialogRules.moreSeatsProblem(teamName: "Harbor", seats: "11", note: String(repeating: "n", count: 2001)), note)

        let requests = Requests()
        let model = loadedModel("owner", viewerId: 23, requests: requests)
        model.send(.moreSeats(teamName: "Harbor", seats: "8", note: ""))
        XCTAssertEqual(model.errors["contact"], seats)
        XCTAssertEqual(requests.sent.count, 1, "A request that breaks a limit sends nothing")
        model.send(.moreSeats(teamName: "Harbor", seats: "12", note: ""))
        requests.sent.last?.done(["code": 1, "message": "Thanks, your request was sent. You'll get a reply by email."])
        XCTAssertEqual(model.moreSeatsSent, "Thanks, your request was sent. You'll get a reply by email.")
    }
}
